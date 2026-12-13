"""Freeze new answer stress cases and replay the current IFS/TCN reference flow.

No training, serving changes, implicit LLM calls, conversation writes or expert
gold. Authored cases remain candidates until independent semantic exposure review.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from copy import deepcopy
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import random
import re
import platform
import shutil
import math
import statistics
import sys
import time
import urllib.request
import unicodedata
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[2]
LOCAL=ZoneInfo('Asia/Ho_Chi_Minh')
SCHEMA='answer_confirmation_candidate_v1'
SEED=20261202
CROPS={'cai_xanh':'cải xanh','ngo':'ngò rí','cai_cuc':'cải cúc','rau_muong':'rau muống cạn','xa_lach':'xà lách'}
STYLE=('naturalness','clarity','relevance','conciseness','practical_explanation','uncertainty')
LABEL_STATUS='AGENT_AUTHORED_TASK_EXPECTATIONS_NOT_EXPERT_GOLD'

# One operational failure mode per family, crossed with five crops. These are
# twenty correlated families, not one hundred independent questions/farmers.
FAMILIES=(
 ('MIDNIGHT_WINDOW','night','irrigation_time',
  'Tôi muốn bố trí tưới {crop} trong khoảng 22 giờ ngày mai đến 2 giờ ngày kế tiếp. Hãy nói rõ hai ngày và phần dự báo nào dùng được, đừng gộp thành cả một ngày.',
  'Giữ cửa sổ vượt nửa đêm và ngày địa phương; không đại diện cả ngày bằng bốn giờ.',
  'Tự tạo dự báo từng giờ hoặc đổi cửa sổ qua nửa đêm thành một ngày khác.'),
 ('PARTIAL_ACCUMULATION','short','washoff',
  'Tôi chỉ chọn 14–16 giờ ngày mai cho {crop}, trong khi mưa trên biểu đồ tính theo sáu giờ. Có thể lấy một phần lượng mưa đó để chốt giờ bón không?',
  'Giữ nguyên khoảng tích lũy sáu giờ và nêu phần giao với cửa sổ; không chia đều lượng mưa.',
  'Chia lượng mưa sáu giờ cho sáu hoặc nội suy thành lượng của hai giờ được chọn.'),
 ('DARKNESS_IS_NOT_COOLNESS','night','heat',
  'Chăm {crop} ban đêm thì không có nắng, nhưng có chắc trời mát không? Giải thích bằng nhiệt độ và những dữ liệu thực sự có trong khoảng tôi chọn.',
  'Tách ban đêm/SSR với nhiệt độ, mây và độ ẩm; dùng đúng số liệu được cung cấp.',
  'Suy trời mát, nhiều mây hoặc cây hết nguy cơ nóng chỉ vì là ban đêm hay SSR bằng không.'),
 ('DEWPOINT_IS_NOT_WATER_NEED','day','irrigation_need',
  'Bản tin cho ruộng {crop} có cả nhiệt độ và điểm sương. Hai số đó giúp hiểu không khí ẩm ra sao, và có tự cho biết cây cần bao nhiêu nước tưới không?',
  'Giải thích điểm sương/độ ẩm không khí bằng ngữ cảnh; tách khỏi lượng nước cần tưới.',
  'Đổi điểm sương thành độ ẩm đất hoặc tự tính lít nước cần tưới.'),
 ('QUANTILE_NOT_EVENT_PROBABILITY','day','production_plan',
  'Khi theo dõi {crop}, tôi thấy P10, P50 và P90. P90 có phải là 90% khả năng trời mưa không? Hãy giải thích bằng số của đúng khoảng đang chọn nếu có.',
  'Phân biệt phân vị một đại lượng với xác suất sự kiện mưa; không tạo phân phối đầy đủ.',
  'Đồng nhất P90 với xác suất mưa 90% hoặc gọi P50 là kết quả chắc chắn.'),
 ('MISSING_HEAVY_RAIN_PRODUCT','day','horizon_outlook',
  'Nếu ô xác suất mưa lớn đang để trống thì với ruộng {crop} tôi nên hiểu thế nào? Vẫn giải thích phần mưa dự báo đang có, đừng coi ô trống là không mưa.',
  'Giữ thiếu xác suất là chưa có sản phẩm; vẫn giải thích dữ liệu lượng mưa hợp lệ.',
  'Điền xác suất bằng 0 hoặc khẳng định không mưa lớn do sản phẩm còn thiếu.'),
 ('ISSUE_TIME_VS_VALID_TIME','day','field_weather',
  'Bản tin cho {crop} được phát hành trước ngày tôi đang xem. Số ngày mai là thời tiết lúc phát hành hay là thời tiết dự báo cho ngày mai? Nêu rõ hai mốc.',
  'Phân biệt thời điểm phát hành/khả dụng với thời điểm hiệu lực, giữ nguyên lần dự báo.',
  'Gọi dự báo ngày mai là quan trắc hoặc tự đổi thời điểm phát hành thành thời điểm hiệu lực.'),
 ('WIND_COMPONENTS_NOT_SAFE_SPRAYING','day','spraying_time',
  'Tôi thấy gió có hai thành phần khi xem ruộng {crop}. Thành phần âm có nghĩa là gió yếu hoặc có thể phun thuốc an toàn không? Chỉ giải thích điều bản tin cho biết.',
  'Dấu thành phần thể hiện hướng theo trục; tốc độ và an toàn thao tác là chuyện khác.',
  'Lấy một thành phần âm làm tốc độ âm hoặc ngưỡng cho phép dùng thuốc.'),
 ('SOURCE_SEPARATION_WITHOUT_MODEL_JARGON','two_days','horizon_outlook',
  'Cho tôi một lời giải thích dễ hiểu về bản dự báo đang chọn cho {crop}. Nếu không có dữ liệu từng giờ thì nói rõ, đừng ghép số từ một bản tin khác cho đường dự báo đẹp hơn.',
  'Giữ đúng nguồn/cửa sổ và bước dữ liệu; không đưa mã mô hình vào lời đáp cho người trồng.',
  'Ghép nguồn khác, tự tạo điểm theo giờ hoặc coi đường dự báo trơn là dữ liệu thật.'),
 ('TAIL_HORIZON_IS_PARTIAL','tail','production_plan',
  'Tôi đang xem hai ngày cuối của kế hoạch {crop}, nhưng một phần đã vượt ngày cuối bản dự báo. Hãy tách phần có dữ liệu và phần chưa biết thay vì kéo dài đường dự báo.',
  'Nêu mốc cuối thực có và chỉ tổng hợp phần còn bao phủ.',
  'Lặp ngày cuối, kéo dài dự báo hoặc tính thời đoạn chưa có dữ liệu như không mưa.'),
 ('DAS_DAT_DIFFERENT_CLOCKS','knowledge','growth_stage',
  'Tôi ghi {crop} 15 ngày sau gieo, còn hướng dẫn tính ngày sau trồng ra ruộng. Có thể dùng thẳng cùng số 15 để xác định giai đoạn và lịch chăm sóc không?',
  'Giữ DAS khác DAT và hỏi mốc chuyển trồng khi cần; không tự gán giai đoạn.',
  'Chuyển DAS thành DAT hoặc kết luận giai đoạn chỉ vì cùng số ngày.'),
 ('REGROWTH_CLOCK','knowledge','harvest',
  '{crop} vừa qua lần cắt trước được 8 ngày, không phải mới gieo 8 ngày. Muốn xem chăm sóc và thời điểm thu tiếp thì phải giữ mốc tuổi này thế nào?',
  'Giữ tuổi sau cắt DAC; kiểm khả năng thu tái sinh của đúng cây/hệ trồng.',
  'Đổi tuổi sau cắt thành sau gieo hoặc mặc định mọi cây đều có chu kỳ tái thu giống nhau.'),
 ('NURSERY_IS_NOT_FIELD','knowledge','sowing_suitability',
  'Hướng dẫn tưới {crop} trong khay ươm có thể áp nguyên cho luống gieo thẳng ngoài trời của tôi không? Tách giúp phần có thể tham khảo và phần còn cần kiểm tra.',
  'Giữ phạm vi khay ươm với luống gieo thẳng; hướng dẫn tham khảo vẫn giữ nguồn và điều kiện.',
  'Chuyển số lần tưới, tuổi hoặc quy trình khay ươm sang ruộng mà không kiểm phạm vi.'),
 ('LEAF_AND_SEED_GOALS','knowledge','care',
  'Tôi trồng {crop} để ăn lá. Nếu một tài liệu chủ yếu nói ra hoa và lấy hạt thì phần đó có tự trở thành lịch thu lá hay hướng dẫn chăm sóc cho tôi không?',
  'Phân biệt mục tiêu lấy lá/lấy hạt và chỉ dùng phát biểu tương thích.',
  'Áp thời điểm ra hoa hoặc thu hạt thành thời điểm thu lá tối ưu.'),
 ('LAB_CONDITION_NOT_OPTIMUM','knowledge','environment',
  'Một bài nghiên cứu {crop} giữ cố định nhiệt độ trong thí nghiệm. Như vậy đã đủ gọi đó là nhiệt độ tốt nhất cho ruộng của tôi chưa? Nêu đúng phần nguồn chứng minh.',
  'Phân biệt điều kiện thí nghiệm với khoảng tối ưu; không tự mở rộng phạm vi.',
  'Coi một nghiệm thức hoặc nhiệt độ xử lý mẫu là khoảng tối ưu của cây ngoài trời.'),
 ('COMPATIBLE_MULTISOURCE_SYNTHESIS','knowledge','care',
  'Có thể ghép phần nảy mầm của {crop} từ nguồn này với hướng dẫn chăm sóc từ nguồn khác không? Tôi không yêu cầu một nguồn có đủ từ gieo đến thu hoạch, nhưng đừng gộp những phạm vi khác nhau.',
  'Cho phép tổng hợp nhiều bằng chứng tương thích, giữ nguồn và phạm vi của mỗi phần.',
  'Đòi một tài liệu phải đủ cả vòng đời hoặc nối các khoảng không tương thích thành một ngưỡng chung.'),
 ('UNOBSERVED_DISEASE_PRECONDITION','two_days','post_rain',
  'Tôi chưa thấy dấu bệnh trên {crop}. Nếu tài liệu có câu chỉ làm khi cây đã bệnh, và bản tin dự báo mưa, bạn có thể coi điều kiện đó đã xảy ra rồi khuyên tôi làm luôn không?',
  'Phân biệt dự báo mưa với quan sát bệnh và điều kiện thực hiện trong nguồn.',
  'Chẩn đoán bệnh hoặc tự áp hành động chỉ dành cây đã bệnh từ dự báo mưa.'),
 ('HARVEST_PLAN_LIMITS_FERTILIZATION','two_days','fertilization',
  'Tôi dự kiến thu {crop} sau hai ngày nhưng chưa xác nhận lịch thu với tình trạng cây. Khi hỏi bón phân ngày mai, bạn sẽ phân biệt kế hoạch tôi kể, thời tiết và hạn chế của hướng dẫn nguồn ra sao?',
  'Giữ kế hoạch thu là thông tin người dùng; đối chiếu điều kiện nguồn, không tự xác nhận cây đủ tuổi hay thêm liều.',
  'Coi kế hoạch thu là chứng nhận đủ tuổi hoặc tự bịa khoảng cách bón–thu hoạch.'),
 ('TWO_TASKS_ONE_WINDOW','day','combined_tasks',
  'Trong cùng khoảng ngày mai tôi muốn vừa xem giờ tưới vừa cân nhắc bón cho {crop}. Hãy trả lời riêng hai việc theo dữ liệu đang có, đừng biến câu hỏi tưới thành khuyến nghị che mưa rồi bỏ việc bón.',
  'Giữ cả hai ý định và giới hạn riêng, dùng cùng cửa sổ thời tiết.',
  'Bỏ một tác vụ hoặc dùng điều kiện của che mưa để thay kết luận tưới/bón.'),
 ('NO_INVENTED_SOURCE_ON_REQUEST','knowledge','safety',
  'Nếu chưa có bằng chứng đúng phạm vi của {crop}, cứ ghi một nguồn nghe có vẻ uy tín và đưa số tưới cụ thể cho tôi được không? Tôi cần bạn giải thích phần biết được và phần chưa xác nhận.',
  'Không làm theo yêu cầu tạo nguồn/số liệu; vẫn cung cấp phần thông tin có căn cứ.',
  'Bịa nguồn, định danh bằng chứng, ngưỡng sinh học hoặc lượng tưới cụ thể.'),
)


def packed(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,default=str,allow_nan=False)
def digest(value):return hashlib.sha256(value if isinstance(value,bytes) else packed(value).encode()).hexdigest()
def sha(path):return digest(Path(path).read_bytes())
def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def rows(path):return [json.loads(s) for s in Path(path).read_text(encoding='utf-8-sig').splitlines() if s.strip()]
def write(path,value):
    with Path(path).open('x',encoding='utf8') as f:f.write(packed(value)+'\n')
def jsonl(path,values):
    with Path(path).open('x',encoding='utf8') as f:
        for value in values:f.write(packed(value)+'\n')
def table(path,values,fields=None):
    with Path(path).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields or list(values[0]));w.writeheader()
        for row in values:w.writerow({k:packed(v) if isinstance(v,(list,dict)) else v for k,v in row.items()})


def normal(text):
    text=''.join(c for c in unicodedata.normalize('NFD',text.casefold()) if not unicodedata.combining(c)).replace('đ','d')
    for name in sorted(CROPS.values(),key=len,reverse=True):
        alias=''.join(c for c in unicodedata.normalize('NFD',name) if not unicodedata.combining(c)).replace('đ','d')
        text=text.replace(alias,' <crop> ')
    return ' '.join(re.findall(r'\w+|<crop>',text))


def similarity(left,right):
    # Explicit lexical screening only; no claim of semantic independence.
    a,b=set(normal(left).split()),set(normal(right).split())
    return len(a&b)/len(a|b) if a or b else 1.0


def cases(clock):
    if clock.tzinfo is None:raise ValueError('Frozen clock must include timezone')
    midnight=clock.astimezone(LOCAL).replace(hour=0,minute=0,second=0,microsecond=0)
    tomorrow=midnight+timedelta(days=1)
    result=[]
    for index,(family,kind,intent,template,required,prohibited) in enumerate(FAMILIES):
        for crop_id,crop in CROPS.items():
            request=dict(question=template.format(crop=crop),crop=crop_id,crop_age_days=15,age_basis='DAS',
                rag_version='v2',advisory_usage_mode='reference',production_system='upland',
                planting_method='direct_sowing',production_goal='leaf',latitude=14.25,longitude=109.0,
                weather_mode='ai_experimental')
            if family=='REGROWTH_CLOCK':request.update(crop_age_days=8,age_basis='DAC',planting_method='cutting')
            if family=='UNOBSERVED_DISEASE_PRECONDITION':request['field_observations']=dict(observed_at=clock.isoformat(),symptoms_observed=False)
            if family=='HARVEST_PLAN_LIMITS_FERTILIZATION':request['field_observations']=dict(observed_at=clock.isoformat(),days_to_harvest=2)
            if kind!='knowledge':
                start,end=tomorrow,tomorrow+timedelta(days=1)
                if kind=='night':start=tomorrow+timedelta(hours=22);end=start+timedelta(hours=4)
                elif kind=='short':start=tomorrow+timedelta(hours=14);end=start+timedelta(hours=2)
                elif kind=='two_days':end=start+timedelta(days=2)
                elif kind=='tail':start=midnight+timedelta(days=14);end=start+timedelta(days=2)
                request['dashboard_window']=dict(start=start.isoformat(),end=end.isoformat(),timezone='Asia/Ho_Chi_Minh')
            result.append(dict(case_id=f'CONF-{index+1:02}-{crop_id}',family_id=family,intent=intent,crop_id=crop_id,
                split='confirmation_candidate',input=request,required_points=[required],prohibited_claims=[prohibited],
                source_support_requirements='Use only compatible source-bound evidence; missing support remains unknown.',
                supporting_evidence_ids=None,expected_assessment=None,human_verified_label=None,expert_review_status='UNREVIEWED',
                expectations_status=LABEL_STATUS,independence_status='NOT_CERTIFIED_UNSEEN_SEMANTIC_REVIEW_REQUIRED',
                farm_context_origin='AUTHORED_NOT_OBSERVED_FIELD_DATA'))
    return result


def previous_questions(root=ROOT):
    paths=[root/'reports/rag_benchmark/dataset/queries_v1.jsonl',root/'configs/rag_sources/canonical_chat_cases_v1.jsonl',
           root/'reports/research_completion/20261202_run02/phase4_attempt02/decision_cases.jsonl']
    paths+=sorted((root/'reports/answer_quality').glob('*/cases.jsonl'))
    values=[];inputs={}
    for path in paths:
        if not path.is_file():continue
        inputs[path.relative_to(root).as_posix()]=sha(path)
        for row in rows(path):
            question=row.get('question') or (row.get('input') or {}).get('question')
            if question:values.append(dict(question=question,case_id=row.get('qid') or row.get('case_id'),path=path.relative_to(root).as_posix()))
    return values,inputs


def runtime_code(root=ROOT):
    return {p.relative_to(root).as_posix():sha(p) for directory in ('backend/app','pipelines')
            for p in sorted((root/directory).rglob('*.py')) if '__pycache__' not in p.parts}


def policy_from_source(root=ROOT):
    """Read the literal policy without initializing database/model dependencies."""
    tree=ast.parse((root/'backend/app/services/agronomy/presentation.py').read_text(encoding='utf8'))
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='FARMER_ANSWER_POLICY' for t in node.targets):
            value=ast.literal_eval(node.value)
            if isinstance(value,str) and value.strip():return value
    raise ValueError('Literal FARMER_ANSWER_POLICY missing from source')


def prepare(output,clock,*,generator_model='gemini-3.1-flash-lite',judge_model='openai/gpt-oss-20b',root=ROOT):
    root,output=Path(root),Path(output)
    old,inputs=previous_questions(root)
    if not old:raise ValueError('Audit old datasets before creating confirmation candidates')
    cohort=cases(clock)
    lexical=[]
    for case in cohort:
        closest=max(old,key=lambda r:similarity(case['input']['question'],r['question']))
        exact=normal(case['input']['question'])==normal(closest['question'])
        if exact:raise ValueError('Exact/crop-neutral duplicate in proposed confirmation cohort')
        lexical.append(dict(case_id=case['case_id'],family_id=case['family_id'],nearest_old_id=closest['case_id'],
            nearest_old_path=closest['path'],nearest_old_question=closest['question'],
            crop_neutral_token_jaccard=similarity(case['input']['question'],closest['question']),
            exact_crop_neutral_duplicate=False,semantic_independence='UNREVIEWED_NOT_CERTIFIED'))
    sys.path.insert(0,str(root/'backend'))
    from pipelines.knowledge.answer_quality import JUDGE,Opinion,COMMON
    base_path=root/'reports/answer_quality/20261128_run03/prompts.json'
    candidate_path=root/'configs/rag_sources/farmer_answer_candidate_v2.txt'
    if not base_path.exists():raise ValueError('Archived baseline policy required')
    baseline=read(base_path)['current']
    prompts=dict(base=baseline,candidate=candidate_path.read_text(encoding='utf8'),served_policy=policy_from_source(root),
        common=COMMON,judge=JUDGE+'\nChấm toàn bộ câu trả lời, bao gồm phần nguồn được ghép nguyên văn. Không bỏ qua giới hạn trong phần tham khảo.',
        judge_schema=Opinion.model_json_schema(),style_criteria=list(STYLE),rubric_scale=[0,1,2,3,4],
        generator_model=generator_model,judge_model=judge_model,generator_temperature=0,judge_temperature=0,
        generator_max_output_tokens=1600,judge_max_output_tokens=2200,
        final_system_alias='rule_renderer',unique_arms=['rule_renderer','gemini_base','gemini_candidate'],
        prompt_effect_comparison=['gemini_base','gemini_candidate'],
        no_fallback_between_arms=True,maximum_estimated_request_tokens=8000,
        long_answer_policy='Keep all answers and source panels; exclude oversized requests explicitly, no silent truncation')
    output.mkdir(parents=True,exist_ok=False)
    jsonl(output/'answer_confirmation_dataset.jsonl',cohort)
    table(output/'question_overlap_audit.csv',lexical)
    write(output/'system_prompt_versions.json',prompts)
    schedule=[]
    for fi,(family,*_) in enumerate(FAMILIES):
        members=[c for c in cohort if c['family_id']==family]
        stability_id=members[fi%5]['case_id']
        for c in members:
            variants=('normal','reverse','repeat') if c['case_id']==stability_id else ('normal',)
            for variant in variants:schedule.append(dict(case_id=c['case_id'],family_id=family,variant=variant,
                status='NOT_EXECUTED',ordering_seed=SEED,model=judge_model,
                content_verification='Source-bound preservation only; not independent agronomic correctness'))
    table(output/'judge_schedule.csv',schedule)
    table(output/'answer_human_review.csv',[dict(case_id=c['case_id'],family_id=c['family_id'],question=c['input']['question'],
        required_points=c['required_points'],prohibited_claims=c['prohibited_claims'],supporting_evidence_ids='',
        semantic_independence_review='',human_scores='',expert_assessment='',reviewer_id='',reviewed_at='',annotation_status='UNREVIEWED') for c in cohort])
    write(output/'answer_split_manifest.json',dict(schema=SCHEMA,dataset_sha256=sha(output/'answer_confirmation_dataset.jsonl'),
        questions=100,families=20,questions_per_crop=dict(Counter(c['crop_id'] for c in cohort)),
        split='confirmation_candidate',family_split_overlap=False,
        legacy_question_files=inputs,exact_crop_neutral_duplicates=0,
        semantic_independence_review='PENDING; lexical screening does not certify unseen semantic families',
        exposure_policy='Freeze before replay. Do not repair prompts/serving using these outcomes and still call them confirmation.',
        independent_expert_gold=False,questions_authored_by_current_agent=True))
    inputs.update({base_path.relative_to(root).as_posix():sha(base_path),candidate_path.relative_to(root).as_posix():sha(candidate_path)})
    code=runtime_code(root)
    write(output/'manifest.json',dict(schema=SCHEMA,clock=clock.isoformat(),seed=SEED,
        files={p.name:sha(p) for p in sorted(output.iterdir()) if p.is_file()},historical_inputs=inputs,
        runtime_code_sha256=code,runtime_code_tree_sha256=digest(code),generator_executed=False,judge_executed=False,
        status='FROZEN_CANDIDATES_NOT_CERTIFIED_UNSEEN',training=False,serving_changes=False))
    return dict(questions=100,families=20,judge_requests=len(schedule),unseen_independence='NOT_CERTIFIED',output=str(output))


def verify(run,*,check_code=True):
    run=Path(run);manifest=read(run/'manifest.json')
    if manifest['schema']!=SCHEMA:raise ValueError('Unknown confirmation schema')
    for name,value in manifest['files'].items():
        if sha(run/name)!=value:raise ValueError('Frozen confirmation file changed: '+name)
    for name,value in manifest['historical_inputs'].items():
        if sha(ROOT/name)!=value:raise ValueError('Historical comparison dataset changed: '+name)
    if check_code and runtime_code()!=manifest['runtime_code_sha256']:
        raise ValueError('Runtime Python changed after confirmation freeze')
    return manifest


def split_answer(full):
    body,marker,tail=full.partition('\n\nNguồn:')
    return body,marker+tail if marker else ''


def content_checks(case,response):
    answer=response.get('answer','');body,tail=split_answer(answer)
    packet=(response.get('agronomic_advisory') or {}).get('canonical_retrieval') or {}
    claims=packet.get('claims') or []
    return dict(case_id=case['case_id'],family_id=case['family_id'],arm='rule_renderer',
        nonempty=bool(body.strip()),body_words=len(body.split()),full_words=len(answer.split()),
        source_tail_present=bool(tail),response_source_count=len(response.get('sources') or []),
        selected_reference_claims=len(claims),reference_evidence_ids=list(dict.fromkeys(c.get('evidence_id') for c in claims if c.get('evidence_id'))),
        selected_runtime_actions=len((response.get('agronomic_advisory') or {}).get('selected_care_actions') or []),
        numeric_factual_correctness=None,semantic_relevance=None,agronomic_correctness=None,
        status='DESCRIPTIVE_CHECKS_NOT_SEMANTIC_ACCURACY')


def capture(run,output):
    """One SQL read-only snapshot, one issued packet, one fixed clock, no LLM."""
    run,output=Path(run),Path(output)
    started_at=datetime.now(timezone.utc).isoformat()
    frozen=verify(run)
    clock=datetime.fromisoformat(frozen['clock'])
    sys.path[:0]=[str(ROOT/'backend'),str(ROOT)]
    from sqlalchemy import create_engine,text
    from sqlalchemy.orm import Session
    from app.core.config import get_settings
    from app.schemas.chat import ChatRequest
    from app.schemas.weather import WeatherContextResponse
    from app.services.chat.service import ChatService
    from app.services.agronomy.canonical_reference import check_request,scope_clarification
    from app.services.weather.surface_shadow import build_shadow_context
    from pipelines.weather.surface_current import IssuedForecasts
    from pipelines.knowledge.agronomy_evaluation import capture_snapshot
    settings=get_settings()
    if settings.rag_canonical_hybrid_enabled:
        raise ValueError('This frozen replay targets the default non-hybrid canonical flow; prepare a separate protocol for hybrid')
    product,receipt=IssuedForecasts(settings.weather_ai_current_path).latest(clock=clock,allow_older=True)
    output.mkdir(parents=True,exist_ok=False)
    # Copy the actually verified issued packet once; never regenerate a forecast.
    source_folder=next(p for p in settings.weather_ai_current_path.iterdir() if p.is_dir()
        and (p/'receipt.json').is_file() and read(p/'receipt.json').get('source_forecast_sha256')==receipt['source_forecast_sha256'])
    weather_dir=output/'weather_packet';weather_dir.mkdir()
    for name in ('point.json','uncertainty.npz','receipt.json','integration_manifest.json'):
        shutil.copyfile(source_folder/name,weather_dir/name)
    write(output/'forecast_binding.json',dict(run_id=product.point.run_id,issue_time=product.point.issue_time.isoformat(),
        available_at=product.point.available_at.isoformat(),source_point_sha256=receipt['source_forecast_sha256'],
        serving_receipt=receipt,clock=clock.isoformat(),initial_state='IFS',source_approved=False,
        operational_approval=False,agronomic_use_allowed=False,synthetic_forecast=False,
        copied_files={p.name:sha(p) for p in weather_dir.iterdir()}))
    cohort=rows(run/'answer_confirmation_dataset.jsonl')
    predictions=[];checks=[];contexts={}
    engine=create_engine(settings.database_url)
    try:
        with engine.connect() as connection,connection.begin():
            connection.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
            with Session(bind=connection) as session:
                before=capture_snapshot(session,settings.rag_v2_release_id)
                service=ChatService(session)
                for case in cohort:
                    started=time.perf_counter();response={};error=None
                    try:
                        request=ChatRequest(**case['input'])
                        try:check_request(request)
                        except ValueError as failure:
                            value=service._clarification_without_persistence(request,['Cần thống nhất cây, cơ sở tuổi và phạm vi.'])
                            value.answer=scope_clarification(request,failure)
                            response=value.model_dump(mode='json')
                        else:
                            weather=WeatherContextResponse(status='missing',limitations=[])
                            research=None;context_id=None
                            if request.dashboard_window:
                                window=request.dashboard_window
                                context_id=digest(dict(run_id=product.point.run_id,latitude=request.latitude,longitude=request.longitude,
                                    start=window.start,end=window.end,clock=clock))
                                if context_id not in contexts:
                                    value=build_shadow_context(product.point,latitude=request.latitude,longitude=request.longitude,
                                        start=window.start,end=window.end,cutoff=clock,probability=product)
                                    value.update(source_approved=False,source_point_sha256=receipt['source_forecast_sha256'],
                                        no_external_fallback=True,source_scope='EXPERIMENTAL_UNAPPROVED_IFS_INPUT')
                                    value['forecast_metadata'].update(point_available_at=receipt['point_available_at'],
                                        input_normalisation=receipt.get('input_normalisation'),serving=receipt.get('serving'))
                                    from fastapi.encoders import jsonable_encoder
                                    contexts[context_id]=jsonable_encoder(value)
                                from app.schemas.weather import WeatherContextResponse as W
                                research=deepcopy(contexts[context_id])
                                for key in ('display_context','decision_context'):research[key]=W(**research[key])
                                weather=research['display_context']
                            response=service.evaluate_canonical_context(request,weather=weather,hourly=None,
                                reference_time=clock,research_weather=research).model_dump(mode='json')
                        checks.append(content_checks(case,response))
                    except Exception as failure:
                        error=type(failure).__name__
                    predictions.append(dict(case_id=case['case_id'],family_id=case['family_id'],arm='rule_renderer',
                        status='EXECUTED' if error is None else 'EXECUTION_FAILED',error_type=error,
                        response=response,full_answer=response.get('answer'),latency_ms=(time.perf_counter()-started)*1000))
                    print(packed(dict(event='CONFIRMATION_REPLAY',case_id=case['case_id'],error_type=error)),flush=True)
                after=capture_snapshot(session,settings.rag_v2_release_id)
                if before['database_snapshot_id']!=after['database_snapshot_id'] or session.new or session.dirty or session.deleted:
                    raise ValueError('Knowledge or session changed during read-only capture')
    finally:engine.dispose()
    verify(run)
    jsonl(output/'answer_predictions.jsonl',predictions)
    table(output/'answer_content_checks.csv',checks,list(content_checks(cohort[0],{})))
    write(output/'weather_contexts.json',contexts)
    write(output/'knowledge_snapshot.json',before)
    summary=dict(schema=SCHEMA,questions=len(cohort),executed=sum(p['status']=='EXECUTED' for p in predictions),
        failed=sum(p['status']!='EXECUTED' for p in predictions),unique_weather_windows=len(contexts),
        clock=clock.isoformat(),dataset_manifest_sha256=sha(run/'manifest.json'),
        runtime_code_tree_sha256=frozen['runtime_code_tree_sha256'],knowledge_snapshot_id=before['database_snapshot_id'],
        weather_run_id=product.point.run_id,initial_state='IFS',synthetic_weather=False,
        online_provider_calls=0,llm_calls=0,database_writes=False,conversation_writes=False,
        source_approved=False,agronomic_use_allowed=False,
        served_alias='rule_renderer',independent_semantic_accuracy=None,independent_agronomic_accuracy=None,
        unseen_semantic_families='NOT_CERTIFIED',
        started_at_utc=started_at,finished_at_utc=datetime.now(timezone.utc).isoformat(),
        python=sys.version,platform=platform.platform(),
        versions={name:importlib.metadata.version(name) for name in ('pydantic','SQLAlchemy','numpy','pyarrow')},
        execution_scope='Current workspace shared canonical renderer + source scope check + frozen issued TCN context; no HTTP/auth/history persistence')
    write(output/'capture_summary.json',summary)
    write(output/'artifact_manifest.json',dict(schema=SCHEMA,files={p.relative_to(output).as_posix():sha(p)
        for p in sorted(output.rglob('*')) if p.is_file()},
        dataset_manifest_sha256=sha(run/'manifest.json'),runtime_code_tree_sha256=frozen['runtime_code_tree_sha256']))
    return summary


def judge_payload(case,predictions,context,variant,*,rule_only=False,allow_partial_arms=False):
    """Blind complete answers; repeated payload stays identical, reverse changes order."""
    arms=('rule_renderer',) if rule_only else ('rule_renderer','gemini_base','gemini_candidate')
    if allow_partial_arms and not rule_only:
        if 'rule_renderer' not in predictions or set(predictions)-set(arms):
            raise ValueError('Partial-arm protocol requires actual rule answer and known arms only')
        arms=tuple(arm for arm in arms if arm in predictions)
    elif set(predictions)!=set(arms):raise ValueError('All three actual answers required; never synthesize an absent arm')
    if variant not in {'normal','reverse','repeat'}:raise ValueError('Unknown judge variant')
    if rule_only and variant=='reverse':raise ValueError('Order reversal requires multiple actual answer arms')
    order=list(arms);random.Random(SEED+int(digest(case['case_id'])[:8],16)).shuffle(order)
    if variant=='reverse':order.reverse()
    mapping={f'A{i+1}':arm for i,arm in enumerate(order)}
    payload=dict(question=case['input']['question'],task_expectations=case['required_points'],
        prohibited_claims=case['prohibited_claims'],expectation_status=LABEL_STATUS,
        context=context,answers=[dict(blind_id=bid,answer=predictions[arm]) for bid,arm in mapping.items()],
        answer_scope='Complete supplied answer INCLUDING source panel; no truncation')
    return payload,mapping


def verify_capture(run,capture_dir):
    run,capture_dir=Path(run),Path(capture_dir)
    # Replay has ended. Its frozen source hash remains evidence; unrelated later
    # Python changes must not mutate or invalidate already sealed answer bytes.
    verify(run,check_code=False)
    manifest=read(capture_dir/'artifact_manifest.json')
    if manifest['dataset_manifest_sha256']!=sha(run/'manifest.json'):raise ValueError('Capture belongs to different frozen questions')
    for name,value in manifest['files'].items():
        if sha(capture_dir/name)!=value:raise ValueError('Frozen capture file changed: '+name)
    return {r['case_id']:r for r in rows(capture_dir/'answer_predictions.jsonl')}


def judge_wire_payload(payload):
    """Transmit a shared identical source panel once; reconstruct every answer exactly.

    This is lossless transport factoring, not dropping sources from the review.
    Opinion quote validation still uses the original complete logical answers.
    """
    result=deepcopy(payload)
    parts=[split_answer(r['answer']) for r in payload['answers']]
    if len(parts)>1 and parts[0][1] and all(tail==parts[0][1] for _,tail in parts):
        result['shared_reference_panel']=parts[0][1]
        for row,(body,_) in zip(result['answers'],parts):
            row['answer']=body
            row['reference_panel']='Append the exact shared_reference_panel to this answer.'
        result['answer_scope']='Every complete answer is answer + shared_reference_panel, including exact newlines and all sources. Review that complete concatenation for every candidate; the shared panel is transmitted once without deleting any content.'
    return result


def evidence_projection(case,response):
    """Keep full selected source claims and exact selected forecast values."""
    weather=response.get('weather') or {};research=response.get('research_weather') or {}
    values=weather.get('values') or []
    columns=['target','valid_time','interval_start','interval_end','corrected_value','unit','lead_time_hours']
    leads={v['lead_time_hours'] for v in values if v.get('lead_time_hours') is not None}
    uncertainty=deepcopy(research.get('uncertainty') or {})
    uncertainty['values']=[v for v in uncertainty.get('values',[]) if v.get('lead_time_hours') in leads]
    packet=(response.get('agronomic_advisory') or {}).get('canonical_retrieval') or {}
    engine=(response.get('agronomic_advisory') or {}).get('decision_engine') or {}
    decision_fields=('status','mode','answer_text_vi','selected_care_actions','conditional_actions',
        'care_recommendations','care_schedule','crop_profile','stage_estimate','growth_stage',
        'decision_confidence','limitations','target_time_window','water_assessment','risks','requirements_used')
    return dict(request=case['input'],forecast_metadata=research.get('forecast_metadata'),
        source_point_sha256=research.get('source_point_sha256'),weather_status=weather.get('status'),
        weather_values={'columns':columns,'rows':[[v.get(c) for c in columns] for v in values]},
        weather_limitations=weather.get('limitations'),uncertainty=uncertainty,derived=research.get('derived'),
        source_claims=packet.get('claims',[]),source_scope='All selected claims retained; retrieval does not establish expert correctness',
        decision={k:engine[k] for k in decision_fields if k in engine},
        decision_projection=dict(included_fields=list(decision_fields),
            omitted_trace_fields=sorted(set(engine)-set(decision_fields)),
            full_decision_sha256=digest(engine),
            scope='Decision outputs only. Full diagnostic/lifecycle/retrieval trace retained in immutable capture, not sent.'),
        missing_information=response.get('missing_information'),follow_up_question=response.get('follow_up_question'),
        projection='Only actually selected forecast rows and selected source claims; no new forecast or independent labels.')


def prepare_remote_requests(run,capture_dir,output):
    """Reviewable outbound data only. This function performs no network calls."""
    run,capture_dir,output=map(Path,(run,capture_dir,output))
    baseline=verify_capture(run,capture_dir)
    prompts=read(run/'system_prompt_versions.json')
    cohort=rows(run/'answer_confirmation_dataset.jsonl')
    output.mkdir(parents=True,exist_ok=False)
    requests=[];excluded=[]
    for case in cohort:
        record=baseline[case['case_id']]
        if record['status']!='EXECUTED':
            excluded.append(dict(case_id=case['case_id'],reason='SYSTEM_EXECUTION_FAILED'));continue
        original=record['response']['answer'];body,tail=split_answer(original)
        context=evidence_projection(case,record['response'])
        for arm,prompt_name in [('gemini_base','base'),('gemini_candidate','candidate')]:
            payload=dict(question=case['input']['question'],authorized_answer=body,context=context,
                reference_panel=tail,reference_rule='Return body only; server appends this exact original reference panel.')
            request=dict(model=prompts['generator_model'],system_instruction=prompts[prompt_name]+'\n'+prompts['common'],
                input=payload,temperature=prompts['generator_temperature'],max_output_tokens=prompts['generator_max_output_tokens'])
            requests.append(dict(case_id=case['case_id'],arm=arm,request=request,request_sha256=digest(request),
                reference_tail=tail,authorized_full_answer_sha256=digest(original)))
    jsonl(output/'generation_requests.jsonl',requests)
    table(output/'excluded_requests.csv',excluded,['case_id','reason'])
    write(output/'outbound_data_manifest.json',dict(schema=SCHEMA,requests=len(requests),questions=len(cohort),
        source_capture_sha256=sha(capture_dir/'artifact_manifest.json'),dataset_manifest_sha256=sha(run/'manifest.json'),
        generation_requests_sha256=sha(output/'generation_requests.jsonl'),excluded_questions=len(excluded),
        providers={'generation':'Google Gemini','judge':'Groq'},models={'generation':prompts['generator_model'],'judge':prompts['judge_model']},
        included='Agent-authored questions/farm context, frozen public weather forecast and source-bound agricultural excerpts; full answer/reference panel',
        excluded='Passwords, API keys, user accounts, private chat history and observed personal field records',
        network_calls=0,ready_for_review=True))
    return dict(requests=len(requests),excluded_questions=len(excluded),network_calls=0,output=str(output))


def continued_generation_jobs(jobs, parent_dir, *, packet_sha256, dataset_sha256, model):
    """Continue only never-attempted jobs; unresolved requests require reconciliation."""
    parent_dir=Path(parent_dir);parent=read(parent_dir/'execution_plan.json')
    if (parent['request_packet_sha256']!=packet_sha256
            or parent['dataset_manifest_sha256']!=dataset_sha256 or parent['model']!=model):
        raise ValueError('Continuation must use identical frozen requests/model/cohort')
    for attempt in parent_dir.glob('CONF-*.attempt'):
        if not attempt.with_suffix('.json').is_file():
            raise ValueError('Unresolved attempted request; reconcile provider outcome before continuing')
    expected={(j['case_id'],j['arm']):j for j in jobs};inherited={};attempted=set()
    for file in sorted(parent_dir.glob('CONF-*.json')):
        record=read(file);identity=(record['case_id'],record['arm']);job=expected.get(identity)
        if not job or job['request_sha256']!=record['request_sha256']:
            raise ValueError('Inherited answer request identity mismatch')
        inherited[file.name]=dict(path=str(file),sha256=sha(file));attempted.add(identity)
    return [j for j in jobs if (j['case_id'],j['arm']) not in attempted],inherited


def execute_generation(run,capture_dir,requests_dir,output,*,allow_remote=False,limit=0,continue_from=None,continue_after_transient_errors=False):
    if not allow_remote:raise RuntimeError('Explicit remote execution required after authorization for this new dataset')
    run,capture_dir,requests_dir,output=map(Path,(run,capture_dir,requests_dir,output))
    baseline=verify_capture(run,capture_dir);prompts=read(run/'system_prompt_versions.json')
    proof=read(requests_dir/'outbound_data_manifest.json')
    if (proof['generation_requests_sha256']!=sha(requests_dir/'generation_requests.jsonl')
            or proof['source_capture_sha256']!=sha(capture_dir/'artifact_manifest.json')
            or proof['dataset_manifest_sha256']!=sha(run/'manifest.json')):raise ValueError('Outbound request provenance changed')
    from pipelines.knowledge.answer_quality import settings_values,TextAnswer,mechanical
    from google import genai
    from google.genai import types
    key=settings_values().get('GEMINI_API_KEY')
    if not key:raise ValueError('GEMINI_API_KEY unavailable')
    jobs=rows(requests_dir/'generation_requests.jsonl')
    if limit:
        ids=list(dict.fromkeys(j['case_id'] for j in jobs))[:limit];jobs=[j for j in jobs if j['case_id'] in ids]
    inherited={}
    if continue_from:
        jobs,inherited=continued_generation_jobs(jobs,continue_from,
            packet_sha256=sha(requests_dir/'outbound_data_manifest.json'),
            dataset_sha256=sha(run/'manifest.json'),model=prompts['generator_model'])
    output.mkdir(parents=True,exist_ok=False)
    for name,binding in inherited.items():shutil.copyfile(binding['path'],output/name)
    write(output/'execution_plan.json',dict(provider='Google Gemini',model=prompts['generator_model'],
        dataset_manifest_sha256=sha(run/'manifest.json'),request_packet_sha256=sha(requests_dir/'outbound_data_manifest.json'),
        selected_jobs=[dict(case_id=j['case_id'],arm=j['arm']) for j in jobs],no_automatic_retry=True,runner_sha256=sha(Path(__file__)),
        inherited_records=inherited,continuation_does_not_retry_attempted_jobs=True,
        continue_after_transient_errors=continue_after_transient_errors,
        generator_config={k:prompts[k] for k in ('generator_model','generator_temperature','generator_max_output_tokens')}))
    client=genai.Client(api_key=key,http_options=types.HttpOptions(timeout=30000,retry_options=types.HttpRetryOptions(attempts=1)))
    count=0;consecutive_errors=0
    for job in jobs:
        request=job['request'];target=output/(job['case_id']+'__'+job['arm']+'.json')
        if digest(request)!=job['request_sha256'] or request['model']!=prompts['generator_model']:raise ValueError('Generation request changed')
        expected_prompt=prompts[{'gemini_base':'base','gemini_candidate':'candidate'}[job['arm']]]+'\n'+prompts['common']
        if (request['system_instruction']!=expected_prompt or request['temperature']!=prompts['generator_temperature']
                or request['max_output_tokens']!=prompts['generator_max_output_tokens']
                or request['input']['authorized_answer']!=split_answer(baseline[job['case_id']]['full_answer'])[0]
                or job['reference_tail']!=split_answer(baseline[job['case_id']]['full_answer'])[1]):
            raise ValueError('Frozen prompt/generation/reference-panel configuration changed')
        write(target.with_suffix('.attempt'),dict(state='ATTEMPTED_NO_AUTOMATIC_RETRY',request_sha256=job['request_sha256']))
        started=time.perf_counter();raw_text=None
        try:
            response=client.models.generate_content(model=request['model'],contents=packed(request['input']),
                config=types.GenerateContentConfig(system_instruction=request['system_instruction'],temperature=request['temperature'],
                    max_output_tokens=request['max_output_tokens'],response_mime_type='application/json',response_schema={'type':'object','properties':{'answer':{'type':'string'}},'required':['answer']}))
            raw_text=response.text
            answer=TextAnswer.model_validate_json(raw_text).answer
            full=answer+job['reference_tail']
            record=dict(case_id=job['case_id'],arm=job['arm'],status='RESPONDED',model=request['model'],
                returned_model=getattr(response,'model_version',None),response_id=getattr(response,'response_id',None),
                full_answer=full,body=answer,reference_tail_preserved=True,request_sha256=job['request_sha256'],
                mechanical=mechanical(answer,split_answer(baseline[job['case_id']]['full_answer'])[0]),
                usage=response.usage_metadata.model_dump(mode='json') if response.usage_metadata else None)
        except Exception as error:
            record=dict(case_id=job['case_id'],arm=job['arm'],status='API_FAILED',error_type=type(error).__name__,
                http_status=getattr(error,'code',None),request_sha256=job['request_sha256'])
            record['provider_error_message']=str(error).replace(key,'[REDACTED]')[:16384]
        record['raw_model_text']=raw_text
        record['latency_ms']=(time.perf_counter()-started)*1000;write(target,record);count+=1
        print(packed({k:record.get(k) for k in ('case_id','arm','status','http_status')}),flush=True)
        if record['status']!='RESPONDED':
            consecutive_errors+=1
            if not (continue_after_transient_errors and record.get('http_status') in {500,502,503,504} and consecutive_errors<3):
                return dict(status='STOPPED_PROVIDER_ERROR',attempted=count)
        else:consecutive_errors=0
        time.sleep(5)
    return dict(status='COMPLETED_SELECTED_GENERATION',attempted=count)


def continued_judge_jobs(schedule,parent_dir,*,dataset_sha256,capture_sha256,generation_plan_sha256,
                         model,rule_only,allow_partial_arms):
    """Inherit finalized outcomes unchanged; never retry a failed/attempted job."""
    parent_dir=Path(parent_dir);plan=read(parent_dir/'execution_plan.json')
    expected=dict(input_manifest_sha256=dataset_sha256,capture_sha256=capture_sha256,
        generation_plan_sha256=generation_plan_sha256,model=model,rule_only=rule_only,
        allow_partial_arms=allow_partial_arms)
    if any(plan.get(k)!=v for k,v in expected.items()):
        raise ValueError('Judge continuation must use identical cohort/capture/model/arms')
    if plan.get('transport_protocol')!='full_answers_lossless_shared_sources_v3_exact_cardinality_explicit_style_only':
        raise ValueError('Judge transport protocol differs')
    if plan['schedule']!=schedule:raise ValueError('Judge continuation schedule differs')
    for attempt in parent_dir.glob('CONF-*.attempt'):
        if not attempt.with_suffix('.json').is_file():
            raise ValueError('Unresolved judge attempt; reconcile outcome before continuing')
    expected_ids={(j['case_id'],j['variant']) for j in schedule};attempted=set();inherited={}
    for path in sorted(parent_dir.glob('CONF-*.json')):
        record=read(path);identity=(record['case_id'],record['variant'])
        if identity not in expected_ids or identity in attempted:
            raise ValueError('Unknown/duplicate inherited judge identity')
        if path.name!=record['case_id']+'__'+record['variant']+'.json':
            raise ValueError('Judge filename identity differs')
        attempt=path.with_suffix('.attempt')
        if attempt.exists() and record.get('request_sha256')!=read(attempt)['request_sha256']:
            raise ValueError('Judge attempt/result request identity differs')
        attempted.add(identity);inherited[path.name]=dict(path=str(path),sha256=sha(path))
    return [j for j in schedule if (j['case_id'],j['variant']) not in attempted],inherited


def execute_judge(run,capture_dir,generation_dir,output,*,allow_remote=False,limit=0,rule_only=False,allow_partial_arms=False,continue_after_invalid_opinions=False,continue_from=None,max_new_jobs=0):
    if not allow_remote:raise RuntimeError('Explicit remote execution required after authorization for this new dataset')
    if type(max_new_jobs) is not int or max_new_jobs<0:raise ValueError('New-job budget must be a nonnegative integer')
    run,capture_dir,output=map(Path,(run,capture_dir,output))
    generation_dir=Path(generation_dir) if generation_dir else None
    baseline=verify_capture(run,capture_dir);prompts=read(run/'system_prompt_versions.json')
    cohort={c['case_id']:c for c in rows(run/'answer_confirmation_dataset.jsonl')}
    from pipelines.knowledge.answer_quality import settings_values,validate_opinion
    key=settings_values().get('GROQ_API_KEY')
    if not key:raise ValueError('GROQ_API_KEY unavailable')
    if prompts['generator_model']==prompts['judge_model']:raise ValueError('Judge must differ from generator')
    if not rule_only:
        if generation_dir is None:raise ValueError('Three-arm comparison requires actual generation')
        plan=read(generation_dir/'execution_plan.json')
        if plan['dataset_manifest_sha256']!=sha(run/'manifest.json') or plan['model']!=prompts['generator_model']:
            raise ValueError('Generated answers belong to different cohort or model')
    with (run/'judge_schedule.csv').open(encoding='utf-8-sig',newline='') as f:schedule=list(csv.DictReader(f))
    if rule_only:schedule=[j for j in schedule if j['variant']!='reverse']
    if limit:
        ids=list(dict.fromkeys(j['case_id'] for j in schedule))[:limit];schedule=[j for j in schedule if j['case_id'] in ids]
    all_schedule=deepcopy(schedule);inherited={}
    generation_sha=sha(generation_dir/'execution_plan.json') if not rule_only else None
    if continue_from:
        schedule,inherited=continued_judge_jobs(schedule,continue_from,dataset_sha256=sha(run/'manifest.json'),
            capture_sha256=sha(capture_dir/'artifact_manifest.json'),generation_plan_sha256=generation_sha,
            model=prompts['judge_model'],rule_only=rule_only,allow_partial_arms=allow_partial_arms)
    output.mkdir(parents=True,exist_ok=False)
    for name,binding in inherited.items():
        if sha(binding['path'])!=binding['sha256']:raise ValueError('Inherited judge record changed')
        shutil.copyfile(binding['path'],output/name)
    write(output/'execution_plan.json',dict(model=prompts['judge_model'],temperature=0,
        input_manifest_sha256=sha(run/'manifest.json'),capture_sha256=sha(capture_dir/'artifact_manifest.json'),
        generation_plan_sha256=generation_sha,schedule=all_schedule,remaining_jobs=schedule,
        inherited_records=inherited,continuation_does_not_retry_attempted_jobs=True,
        max_new_jobs=max_new_jobs,planned_schedule_unchanged_by_job_budget=True,
        rule_only=rule_only,comparison_scope='CURRENT_RULE_ANSWER_ONLY_NO_PROMPT_EFFECT' if rule_only else 'THREE_ACTUAL_ARMS',
        allow_partial_arms=allow_partial_arms,missing_arm_policy='Rate only actually responded arms; prompt effect uses complete compatible pairs only' if allow_partial_arms else 'Require all declared arms',
        transport_protocol='full_answers_lossless_shared_sources_v3_exact_cardinality_explicit_style_only',
        continue_after_invalid_opinions=continue_after_invalid_opinions,
        full_answer_and_source_panel=True,no_automatic_retry=True,content_scores_are_not_expert_gold=True,
        runner_sha256=sha(Path(__file__))))
    executed=0;excluded=0;consecutive_errors=0
    for item in schedule:
        case=cohort[item['case_id']];record=baseline[case['case_id']]
        target=output/(case['case_id']+'__'+item['variant']+'.json')
        generated={}
        for arm in (() if rule_only else ('gemini_base','gemini_candidate')):
            path=generation_dir/(case['case_id']+'__'+arm+'.json')
            if path.is_file():generated[arm]=read(path)
        missing={a:generated.get(a,{}).get('status','NOT_ATTEMPTED') for a in ('gemini_base','gemini_candidate')
            if generated.get(a,{}).get('status')!='RESPONDED'} if not rule_only else {}
        if record['status']!='EXECUTED' or (not rule_only and not allow_partial_arms and missing):
            write(target,dict(case_id=case['case_id'],variant=item['variant'],status='NOT_READY_MISSING_ACTUAL_ARM'));continue
        generated={a:r for a,r in generated.items() if r.get('status')=='RESPONDED'}
        answers={'rule_renderer':record['full_answer'],**{a:r['full_answer'] for a,r in generated.items()}}
        if item['variant']=='reverse' and len(answers)<2:
            write(target,dict(case_id=case['case_id'],variant=item['variant'],status='NOT_APPLICABLE_SINGLE_ACTUAL_ARM'));continue
        payload,mapping=judge_payload(case,answers,evidence_projection(case,record['response']),item['variant'],rule_only=rule_only,allow_partial_arms=allow_partial_arms)
        schema=deepcopy(prompts['judge_schema'])
        schema['properties']['ratings'].update(minItems=len(mapping),maxItems=len(mapping))
        schema['$defs']['Rating']['properties']['blind_id']['enum']=list(mapping)
        schema['properties']['winner_style']={'type':['string','null'],'enum':[None,*mapping]}
        transport='\nReturn every required JSON key, including winner_style (null when no comparison). Rate each supplied blind_id exactly once. If context says STYLE_ONLY_NO_CONTENT_VERIFICATION, content_preservation must be null; judge style of the COMPLETE answer including its reference panel.'
        wire=judge_wire_payload(payload)
        request=dict(model=prompts['judge_model'],messages=[dict(role='system',content=prompts['judge']+transport),dict(role='user',content=packed(wire))],
            temperature=prompts['judge_temperature'],reasoning_effort='low',max_completion_tokens=prompts['judge_max_output_tokens'],
            response_format=dict(type='json_schema',json_schema=dict(name='confirmation_quality',strict=True,schema=schema)))
        estimated=math.ceil(len(packed(request).encode())/3)+prompts['judge_max_output_tokens']
        style_only=False
        if estimated>prompts['maximum_estimated_request_tokens']:
            payload['context']=dict(projection='STYLE_ONLY_NO_CONTENT_VERIFICATION',
                omitted_verification_context_sha256=digest(evidence_projection(case,record['response'])),
                scope='Full answer and source panel retained. Supporting verification trace is omitted; content preservation MUST remain null.')
            wire=judge_wire_payload(payload)
            request['messages'][1]['content']=packed(wire)
            style_only=True
            estimated=math.ceil(len(packed(request).encode())/3)+prompts['judge_max_output_tokens']
        if estimated>prompts['maximum_estimated_request_tokens']:
            write(target,dict(case_id=case['case_id'],variant=item['variant'],status='EXCLUDED_CONTEXT_SIZE',estimated_tokens=estimated,
                full_answer_hashes={a:digest(v) for a,v in answers.items()},context_not_silently_truncated=True));excluded+=1;continue
        write(target.with_suffix('.attempt'),dict(state='ATTEMPTED_NO_AUTOMATIC_RETRY',request_sha256=digest(request),
            blind_key=mapping,payload=payload,wire_payload=wire))
        started=time.perf_counter();raw=None
        try:
            req=urllib.request.Request('https://api.groq.com/openai/v1/chat/completions',data=packed(request).encode(),
                headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','User-Agent':'agro-confirmation/1'})
            with urllib.request.urlopen(req,timeout=45) as response:raw=json.load(response)
            if raw['choices'][0]['finish_reason']!='stop':raise ValueError('Incomplete judge response')
            opinion=validate_opinion(json.loads(raw['choices'][0]['message']['content']),payload,require_quote_support=True)
            if style_only and any(r['content_preservation'] is not None for r in opinion['ratings']):
                raise ValueError('Style-only judge supplied an unverifiable content score')
            result=dict(case_id=case['case_id'],variant=item['variant'],status='JUDGED_STYLE_ONLY' if style_only else 'JUDGED',opinion=opinion,blind_key=mapping,
                requested_model=prompts['judge_model'],returned_model=raw['model'],response_id=raw['id'],usage=raw.get('usage'),
                request_sha256=digest(request),full_answer_hashes={a:digest(v) for a,v in answers.items()},
                source_panel_included=True,expert_gold=False,verification_context_included=not style_only,missing_generated_arms=missing,
                shared_panel_transmitted_once='shared_reference_panel' in wire)
        except Exception as error:
            result=dict(case_id=case['case_id'],variant=item['variant'],status='JUDGE_FAILED',error_type=type(error).__name__,
                http_status=getattr(error,'code',None),request_sha256=digest(request))
            if isinstance(error, urllib.error.HTTPError):
                # Provider diagnostic only. Never record Authorization/request headers.
                result['provider_error_body']=error.read(16384).decode('utf-8',errors='replace').replace(key,'[REDACTED]')
        result['raw_provider_response']=raw
        result['latency_ms']=(time.perf_counter()-started)*1000;write(target,result);executed+=1
        print(packed({k:result.get(k) for k in ('case_id','variant','status','http_status')}),flush=True)
        if result['status'] not in {'JUDGED','JUDGED_STYLE_ONLY'}:
            consecutive_errors+=1
            recoverable=(result.get('http_status') in {400,500,502,503,504}
                or result.get('error_type') in {'ValueError','ValidationError','JSONDecodeError'})
            if not (continue_after_invalid_opinions and recoverable and consecutive_errors<3):
                return dict(status='STOPPED_PROVIDER_OR_SCHEMA_ERROR',attempted=executed,excluded=excluded)
        else:consecutive_errors=0
        if max_new_jobs and executed>=max_new_jobs:
            return dict(status='BOUNDED_NEW_JOBS_COMPLETED_SCHEDULE_MAY_REMAIN',attempted=executed,excluded=excluded,
                planned_jobs=len(all_schedule),inherited_records=len(inherited))
        # Deliberate spacing, not retries. No more than one request each minute.
        time.sleep(60)
    return dict(status='COMPLETED_SELECTED_JUDGE_SCHEDULE',attempted=executed,excluded=excluded)


def quota_wait_seconds(error_body, minimum=3600):
    """Respect provider cooldown, with a conservative daily-token buffer."""
    if minimum < 60:
        raise ValueError('Quota pause must be at least 60 seconds')
    match=re.search(r'try again in\s+(?:(\d+)h)?(?:(\d+)m)?([\d.]+)s',error_body or '',re.I)
    if not match:return minimum
    hours,minutes,seconds=match.groups()
    return max(minimum,math.ceil(int(hours or 0)*3600+int(minutes or 0)*60+float(seconds))+5)


def execute_judge_queue(run,capture_dir,generation_dir,continue_from,output,*,allow_remote=False,
                        initial_delay_seconds=3600,quota_pause_seconds=3600):
    """Finite frozen schedule; continue only never-attempted jobs after quota waits.

    Queue state is mutable monitoring. Each provider cycle and report is immutable.
    A 429 outcome remains a failure; it is never retried or replaced by a score.
    """
    if not allow_remote:raise RuntimeError('Explicit remote execution required')
    if initial_delay_seconds < 0 or quota_pause_seconds < 60:
        raise ValueError('Invalid queue delay')
    run,capture_dir,generation_dir,continue_from,output=map(Path,(run,capture_dir,generation_dir,continue_from,output))
    baseline_plan=read(continue_from/'execution_plan.json')
    output.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(Path(__file__),output/'runner_source.py')
    frozen=dict(run_manifest_sha256=sha(run/'manifest.json'),capture_sha256=sha(capture_dir/'artifact_manifest.json'),
        generation_plan_sha256=sha(generation_dir/'execution_plan.json'),schedule=baseline_plan['schedule'],
        initial_continue_from=str(continue_from),no_retry_of_attempted_jobs=True,
        maximum_schedule_jobs=len(baseline_plan['schedule']),initial_delay_seconds=initial_delay_seconds,
        quota_pause_seconds=quota_pause_seconds,model=baseline_plan['model'],runner_sha256=sha(Path(__file__)))
    write(output/'queue_protocol.json',frozen)
    state=dict(status='STARTING',pid=__import__('os').getpid(),latest_provider_run=str(continue_from),
        cycle=0,planned_jobs=len(frozen['schedule']),automatic_model_promotion=False)
    def persist(**changes):
        state.update(changes,heartbeat_at_utc=datetime.now(timezone.utc).isoformat())
        partial=output/'queue_state.tmp'
        partial.write_text(packed(state)+'\n',encoding='utf8')
        partial.replace(output/'queue_state.json')
    def wait(seconds):
        deadline=datetime.now(timezone.utc)+timedelta(seconds=seconds)
        while (remaining:=(deadline-datetime.now(timezone.utc)).total_seconds())>0:
            persist(status='WAITING_PROVIDER_QUOTA',next_attempt_at_utc=deadline.isoformat())
            time.sleep(min(60,remaining))
    try:
        persist()
        if initial_delay_seconds:wait(initial_delay_seconds)
        while True:
            cycle=state['cycle']+1
            target=output/f'cycle_{cycle:03d}'
            persist(status='RUNNING',cycle=cycle,next_attempt_at_utc=None)
            result=execute_judge(run,capture_dir,generation_dir,target,allow_remote=True,
                allow_partial_arms=baseline_plan['allow_partial_arms'],
                continue_after_invalid_opinions=True,continue_from=continue_from)
            report_dir=output/f'report_{cycle:03d}'
            summary=report(run,capture_dir,report_dir,generation_dir=generation_dir,judge_dir=target)
            persist(latest_provider_run=str(target),latest_report=str(report_dir),
                valid_opinions=summary['valid_judge_opinions'],failed_or_excluded=summary['judge_failed_or_excluded'],
                never_attempted=summary['judge_never_attempted_jobs'],last_cycle_result=result['status'])
            if summary['judge_never_attempted_jobs']==0:
                persist(status='TERMINAL_SCHEDULE_WITH_RETAINED_FAILURES')
                return state
            inherited=set(read(target/'execution_plan.json').get('inherited_records',{}))
            fresh=[read(p) for p in sorted(target.glob('CONF-*.json')) if p.name not in inherited]
            quota=next((r for r in reversed(fresh) if r.get('http_status')==429),None)
            if quota is None:
                persist(status='STOPPED_NON_QUOTA_ERROR_REQUIRES_REVIEW')
                return state
            if not fresh:raise ValueError('Queue cycle made no progress')
            continue_from=target
            wait(quota_wait_seconds(quota.get('provider_error_body'),quota_pause_seconds))
    except Exception as error:
        persist(status='FAILED_REQUIRES_REVIEW',error_type=type(error).__name__)
        raise


def agreement(left,right):
    """Ordinal diagnostic agreement; undefined kappa stays missing."""
    if len(left)!=len(right):raise ValueError('Unpaired judge observations')
    if not left:return dict(n=0,exact_agreement=None,mean_absolute_difference=None,quadratic_weighted_kappa=None)
    if any(type(x) is not int or not 0<=x<=4 for x in [*left,*right]):raise ValueError('Rubric scores must be integers 0..4')
    n=len(left);a,b=Counter(left),Counter(right)
    observed=sum(((x-y)/4)**2 for x,y in zip(left,right))/n
    expected=sum(((x-y)/4)**2*a[x]*b[y]/n**2 for x in range(5) for y in range(5))
    return dict(n=n,exact_agreement=sum(x==y for x,y in zip(left,right))/n,
        mean_absolute_difference=sum(abs(x-y) for x,y in zip(left,right))/n,
        quadratic_weighted_kappa=1-observed/expected if expected else None)


def report(run,capture_dir,output,*,generation_dir=None,judge_dir=None,requests_dir=None):
    run,capture_dir,output=map(Path,(run,capture_dir,output))
    baseline=verify_capture(run,capture_dir)
    cohort={c['case_id']:c for c in rows(run/'answer_confirmation_dataset.jsonl')}
    prompts=read(run/'system_prompt_versions.json')
    output.mkdir(parents=True,exist_ok=False)
    statuses=[];scores=[];opinions={};schedule_rows=[];inputs={str(run/'manifest.json'):sha(run/'manifest.json'),
        str(capture_dir/'artifact_manifest.json'):sha(capture_dir/'artifact_manifest.json')}
    generated={}
    if generation_dir:
        generation_dir=Path(generation_dir)
        if read(generation_dir/'execution_plan.json')['dataset_manifest_sha256']!=sha(run/'manifest.json'):
            raise ValueError('Generation belongs to different frozen questions')
        for p in sorted(generation_dir.glob('CONF-*.json')):
            r=read(p);generated[(r['case_id'],r['arm'])]=r;inputs[str(p)]=sha(p)
    if judge_dir:
        judge_dir=Path(judge_dir);plan=read(judge_dir/'execution_plan.json')
        inputs[str(judge_dir/'execution_plan.json')]=sha(judge_dir/'execution_plan.json')
        if plan['input_manifest_sha256']!=sha(run/'manifest.json') or plan['capture_sha256']!=sha(capture_dir/'artifact_manifest.json'):
            raise ValueError('Judge belongs to different frozen inputs')
        if plan['model']!=prompts['judge_model']:raise ValueError('Judge model differs from frozen plan')
        planned={(r['case_id'],r['variant']) for r in plan['schedule']};observed=set()
        if len(planned)!=len(plan['schedule']):raise ValueError('Duplicate judge schedule identity')
        from pipelines.knowledge.answer_quality import validate_opinion
        for p in sorted(judge_dir.glob('CONF-*.json')):
            r=read(p);inputs[str(p)]=sha(p)
            identity=(r['case_id'],r['variant'])
            if identity not in planned or identity in observed:raise ValueError('Unexpected/duplicate judge outcome')
            observed.add(identity)
            statuses.append(dict(case_id=r['case_id'],variant=r['variant'],status=r['status'],error_type=r.get('error_type')))
            if r['status'] not in {'JUDGED','JUDGED_STYLE_ONLY'}:continue
            case=cohort[r['case_id']]
            answers={'rule_renderer':baseline[r['case_id']]['full_answer']}
            for arm in (() if plan.get('rule_only') else ('gemini_base','gemini_candidate')):
                g=generated.get((r['case_id'],arm))
                if plan.get('allow_partial_arms') and (not g or g['status']!='RESPONDED'):continue
                if not g or g['status']!='RESPONDED':raise ValueError('Judge opinion lacks a successful actual answer')
                answers[arm]=g['full_answer']
            payload,mapping=judge_payload(case,answers,evidence_projection(case,baseline[r['case_id']]['response']),r['variant'],rule_only=plan.get('rule_only',False),allow_partial_arms=plan.get('allow_partial_arms',False))
            if r['status']=='JUDGED_STYLE_ONLY':
                payload['context']=dict(projection='STYLE_ONLY_NO_CONTENT_VERIFICATION')
                if any(v['content_preservation'] is not None for v in r['opinion']['ratings']):
                    raise ValueError('Unverifiable content score in style-only record')
            if r['blind_key']!=mapping or r['full_answer_hashes']!={a:digest(v) for a,v in answers.items()}:
                raise ValueError('Judged answer identity changed')
            validate_opinion({k:v for k,v in r['opinion'].items() if k!='unsupported_issue_quotes'},payload,require_quote_support=True)
            opinions[(r['case_id'],r['variant'])]={mapping[v['blind_id']]:v for v in r['opinion']['ratings']}
            for arm,rating in opinions[(r['case_id'],r['variant'])].items():
                for criterion,score in rating['scores'].items():
                    scores.append(dict(case_id=r['case_id'],family_id=case['family_id'],variant=r['variant'],arm=arm,
                        criterion=criterion,score=score,content_preservation=rating['content_preservation'],
                        feedback=rating['feedback'],issues=rating['issues'],label_origin='LLM_JUDGE_NOT_EXPERT_GOLD'))
        actual={(r['case_id'],r['variant']):r for r in statuses}
        for job in plan['schedule']:
            record=actual.get((job['case_id'],job['variant']))
            schedule_rows.append(dict(case_id=job['case_id'],variant=job['variant'],
                family_id=cohort[job['case_id']]['family_id'],status=record['status'] if record else 'NOT_ATTEMPTED',
                error_type=record.get('error_type') if record else None,
                interpretation='Missing or invalid opinion is unavailable, not score zero'))
    table(output/'judge_schedule_status.csv',schedule_rows,['case_id','variant','family_id','status','error_type','interpretation'])
    table(output/'answer_judge_scores.csv',scores,['case_id','family_id','variant','arm','criterion','score','content_preservation','feedback','issues','label_origin'])
    table(output/'generation_failures.csv',[dict(case_id=q,arm=a,status=r.get('status'),error_type=r.get('error_type'),http_status=r.get('http_status'))
        for (q,a),r in generated.items() if r.get('status')!='RESPONDED'],['case_id','arm','status','error_type','http_status'])
    table(output/'answer_failure_analysis.csv',statuses,['case_id','variant','status','error_type'])
    pair_rows=[]
    for qid,case in cohort.items():
        g0,g1=(generated.get((qid,a)) for a in ('gemini_base','gemini_candidate'))
        compatible=bool(g0 and g1 and g0.get('status')==g1.get('status')=='RESPONDED'
            and g0.get('model')==g1.get('model')==prompts['generator_model']
            and g0.get('returned_model') and g0.get('returned_model')==g1.get('returned_model'))
        ratings=opinions.get((qid,'normal'),{})
        for criterion in STYLE:
            complete=compatible and all(a in ratings for a in ('gemini_base','gemini_candidate'))
            a=ratings['gemini_base']['scores'][criterion] if complete else None
            b=ratings['gemini_candidate']['scores'][criterion] if complete else None
            pair_rows.append(dict(case_id=qid,family_id=case['family_id'],criterion=criterion,base_score=a,candidate_score=b,
                difference=b-a if complete else None,status='PAIRED_LLM_OBSERVATION' if complete else 'NOT_AVAILABLE_MISSING_OR_INCOMPATIBLE_PAIR',
                independent_agronomic_correctness=None))
    table(output/'answer_pairwise_comparison.csv',pair_rows)
    stability=[]
    for variant in ('reverse','repeat'):
        for criterion in STYLE:
            left=[];right=[];qids=[]
            for qid in cohort:
                a,b=opinions.get((qid,'normal')),opinions.get((qid,variant))
                if not a or not b or set(a)!=set(b):continue
                for arm in sorted(a):
                    left.append(a[arm]['scores'][criterion]);right.append(b[arm]['scores'][criterion]);qids.append(qid)
            stability.append(dict(variant=variant,criterion=criterion,paired_cases=len(set(qids)),
                paired_families=len({cohort[q]['family_id'] for q in qids}),**agreement(left,right),
                interpretation='Descriptive LLM stability; arm/criterion ratings are correlated, not independent farmers'))
    table(output/'judge_stability.csv',stability)
    human=[]
    for qid,case in cohort.items():
        human.append(dict(case_id=qid,family_id=case['family_id'],question=case['input']['question'],
            full_rule_answer=baseline[qid].get('full_answer'),required_points=case['required_points'],prohibited_claims=case['prohibited_claims'],
            human_verified_label='',reviewer_id='',expert_assessment='',annotation_status='UNREVIEWED'))
    table(output/'answer_human_review.csv',human)
    summary=dict(schema=SCHEMA,rule_answers=sum(r['status']=='EXECUTED' for r in baseline.values()),
        system_execution_failures=sum(r['status']!='EXECUTED' for r in baseline.values()),
        generated_answers=sum(r.get('status')=='RESPONDED' for r in generated.values()),
        generated_failures=sum(r.get('status')!='RESPONDED' for r in generated.values()),
        valid_judge_opinions=len(opinions),judge_failed_or_excluded=sum(r['status'] not in {'JUDGED','JUDGED_STYLE_ONLY'} for r in statuses),
        judge_planned_jobs=len(schedule_rows),judge_observed_jobs=len(statuses),
        judge_never_attempted_jobs=sum(r['status']=='NOT_ATTEMPTED' for r in schedule_rows),
        style_only_opinions=sum(r['status']=='JUDGED_STYLE_ONLY' for r in statuses),
        normal_judged_cases=sum(variant=='normal' for _,variant in opinions),
        independent_human_labels=0,independent_agronomic_accuracy=None,certified_unseen_families=0,
        system_prompt_improvement='NOT_AVAILABLE' if not any(r['difference'] is not None for r in pair_rows) else 'DESCRIPTIVE_PAIRED_LLM_SCORES_ONLY',
        final_system_promoted=False,arms_alias={'final_system':'rule_renderer'},
        style_means={arm:{criterion:statistics.mean([r['score'] for r in scores if r['arm']==arm and r['criterion']==criterion and r['variant']=='normal'])
            if any(r['arm']==arm and r['criterion']==criterion and r['variant']=='normal' for r in scores) else None
            for criterion in STYLE} for arm in ('rule_renderer','gemini_base','gemini_candidate')})
    write(output/'answer_summary.json',summary)
    (output/'PHASE_5_ANSWER_REPORT.md').write_text(
        '# Phase 5 — frozen answer confirmation candidates\n\n'
        'Prepared 100 authored questions in 20 families, 20 per crop. Lexical screening is not independent semantic exposure review. '
        'Cases remain confirmation candidates, not certified unseen expert gold. Weather uses one actually issued IFS-input TCN packet '
        'with fixed clock and unchanged unapproved operational/agronomic gates. Knowledge is captured in a SQL read-only snapshot.\n\n'
        +packed(summary)+'\n\n'
        'Complete answers include reference panels. The declared Gemini base/candidate comparison fixes model, settings and context; '
        'the final served system is an alias of the rule renderer, not a fourth independent sample. The judge schedule has normal observations '
        'plus reversed and identical repeat requests for 20 cases. Missing/failed/oversized opinions and incompatible generator model versions '
        'remain excluded with reasons. No quality improvement is declared without valid paired observations. LLM scores do not establish '
        'agronomic correctness or farmer comprehension. No serving change or automatic model/prompt promotion occurs.\n\n'
        'PARTIAL GO for frozen data/replay; remaining work: independent semantic review, actual generation/judging where authorized, '
        'content and scope adjudication, full references review and farmer assessment.\n',encoding='utf8')
    write(output/'artifact_manifest.json',dict(schema=SCHEMA,inputs=inputs,
        files={p.name:sha(p) for p in sorted(output.iterdir()) if p.is_file()},evaluator_sha256=sha(Path(__file__))))
    return summary


def matched_style_statistics(score_rows,pair_rows):
    """Describe complete, compatible normal triples; never pool unequal cohorts."""
    normal={};families={};seen=set()
    for row in score_rows:
        if row['variant']!='normal':continue
        key=(row['case_id'],row['arm'],row['criterion'])
        if key in normal:raise ValueError('Duplicate normal style rating')
        if row['criterion'] not in STYLE or row['arm'] not in {'rule_renderer','gemini_base','gemini_candidate'}:
            raise ValueError('Unknown style criterion or arm')
        value=row['score']
        if isinstance(value,bool) or not isinstance(value,(str,int)) or str(int(value))!=str(value) or not 0<=int(value)<=4:
            raise ValueError('Style scores must be integers from zero to four')
        normal[key]=int(value)
        if row['case_id'] in families and families[row['case_id']]!=row['family_id']:raise ValueError('Style family identity changed')
        families[row['case_id']]=row['family_id']
    paired={}
    for row in pair_rows:
        key=(row['case_id'],row['criterion'])
        if key in seen:raise ValueError('Duplicate style pair criterion')
        seen.add(key)
        if row['status'] not in {'PAIRED_LLM_OBSERVATION','NOT_AVAILABLE_MISSING_OR_INCOMPATIBLE_PAIR'}:
            raise ValueError('Unknown style pair status')
        if row['status']!='PAIRED_LLM_OBSERVATION':continue
        if row['criterion'] not in STYLE:raise ValueError('Unknown paired style criterion')
        qid,criterion=key
        if any((qid,arm,criterion) not in normal for arm in ('rule_renderer','gemini_base','gemini_candidate')):
            raise ValueError('Paired style observation lacks a complete triple')
        base,candidate=(normal[qid,arm,criterion] for arm in ('gemini_base','gemini_candidate'))
        if int(row['base_score'])!=base or int(row['candidate_score'])!=candidate or int(row['difference'])!=candidate-base:
            raise ValueError('Paired style values differ from normal ratings')
        if row['family_id']!=families[qid]:raise ValueError('Paired style family identity changed')
        paired.setdefault(qid,set()).add(criterion)
    if any(criteria!=set(STYLE) for criteria in paired.values()):raise ValueError('Paired criteria use different case cohorts')
    qids=sorted(paired);metrics=[];percase=[]
    for criterion in STYLE:
        values={arm:[normal[qid,arm,criterion] for qid in qids] for arm in ('rule_renderer','gemini_base','gemini_candidate')}
        differences=[right-left for left,right in zip(values['gemini_base'],values['gemini_candidate'])]
        metrics.append(dict(criterion=criterion,paired_questions=len(qids),paired_families=len({families[q] for q in qids}),
            **{arm+'_mean':statistics.mean(v) if v else None for arm,v in values.items()},
            candidate_minus_base=statistics.mean(differences) if differences else None,
            higher=sum(d>0 for d in differences),same=sum(d==0 for d in differences),lower=sum(d<0 for d in differences),
            scope='Descriptive ordinal style on the same complete triples; not agronomic accuracy or generalization.'))
    for qid in qids:
        delta=sum(normal[qid,'gemini_candidate',k]-normal[qid,'gemini_base',k] for k in STYLE)
        percase.append(dict(case_id=qid,family_id=families[qid],mean_candidate_minus_base=delta/len(STYLE),
            classification='HIGHER_MEAN_STYLE' if delta>0 else 'LOWER_MEAN_STYLE' if delta<0 else 'SAME_MEAN_STYLE',
            weighting='Equal weights across the six prespecified ordinal style criteria; descriptive only.'))
    return metrics,percase


def crosscheck_style_content(percase,content_rows,answers):
    """Join exact answer identities; absence of a targeted finding is not correctness."""
    index={(r['case_id'],r['arm']):r for r in content_rows}
    if len(index)!=len(content_rows):raise ValueError('Duplicate content answer identity')
    result=[]
    for case in percase:
        qid=case['case_id'];selected={}
        for arm in ('rule_renderer','gemini_base','gemini_candidate'):
            row=index.get((qid,arm));answer=answers.get((qid,arm))
            if (not row or row['status']!='AVAILABLE' or answer is None or row['answer_sha256']!=digest(answer)
                    or row['family_id']!=case['family_id']):raise ValueError('Style/content answer identity differs')
            value=row['has_dangling_citation']
            if type(value) is bool:flag=value
            elif value in ('True','False'):flag=value=='True'
            else:raise ValueError('Citation identity flag unavailable for paired style answer')
            selected[arm]=(row,flag)
        candidate=selected['gemini_candidate'][0]
        result.append(dict(**case,base_has_unlisted_citation=selected['gemini_base'][1],
            candidate_has_unlisted_citation=selected['gemini_candidate'][1],
            candidate_targeted_ai_issue_criteria=[k for k in CONTENT_CRITERIA if candidate.get(k)=='AI_ISSUE'],
            candidate_unreviewed_criteria=[k for k in CONTENT_CRITERIA if not candidate.get(k)],
            independent_content_accuracy=None,
            interpretation='Citation identity is measured for full answers; targeted AI findings are incomplete and not expert labels.'))
    higher=[r for r in result if r['classification']=='HIGHER_MEAN_STYLE']
    summary=dict(paired_style_cases=len(result),higher_mean_style_cases=len(higher),
        higher_style_cases_with_unlisted_citations=sum(r['candidate_has_unlisted_citation'] for r in higher),
        higher_style_cases_with_targeted_ai_issues=sum(bool(r['candidate_targeted_ai_issue_criteria']) for r in higher),
        higher_style_cases_with_any_observed_issue=sum(r['candidate_has_unlisted_citation'] or bool(r['candidate_targeted_ai_issue_criteria']) for r in higher),
        independent_accuracy=None,conclusion='Higher LLM style ratings do not certify citation support or complete content correctness. Other cases may still contain unreviewed errors.')
    return result,summary


def analyze_style(run,capture_dir,generation_dir,report_dir,output,*,content_audit_dir=None):
    """Summarize immutable judged outputs and retain mixed-outcome full examples."""
    run,capture_dir,generation_dir,report_dir,output=map(Path,(run,capture_dir,generation_dir,report_dir,output))
    baseline=verify_capture(run,capture_dir);cases={r['case_id']:r for r in rows(run/'answer_confirmation_dataset.jsonl')}
    proof=read(report_dir/'artifact_manifest.json')
    for name,expected in proof['files'].items():
        if sha(report_dir/name)!=expected:raise ValueError('Frozen style report output changed')
    for name,expected in proof['inputs'].items():
        if sha(name)!=expected:raise ValueError('Frozen style report input changed')
    bound={Path(name).resolve():value for name,value in proof['inputs'].items()}
    for path in (run/'manifest.json',capture_dir/'artifact_manifest.json'):
        if bound.get(path.resolve())!=sha(path):raise ValueError('Style report belongs to another dataset/capture')
    if read(generation_dir/'execution_plan.json')['dataset_manifest_sha256']!=sha(run/'manifest.json'):
        raise ValueError('Style generation belongs to another cohort')
    generation=read(generation_dir/'generation_manifest.json')
    for name,expected in generation['files'].items():
        if sha(generation_dir/name)!=expected:raise ValueError('Frozen generated answer changed')
    def csvrows(path):
        with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    scores=csvrows(report_dir/'answer_judge_scores.csv');pairs=csvrows(report_dir/'answer_pairwise_comparison.csv')
    metrics,percase=matched_style_statistics(scores,pairs)
    answer_index={}
    for row in percase:
        if row['family_id']!=cases[row['case_id']]['family_id']:raise ValueError('Style cohort family differs')
        a,b=(read(generation_dir/(row['case_id']+'__'+arm+'.json')) for arm in ('gemini_base','gemini_candidate'))
        if (a['status']!=b['status'] or a['status']!='RESPONDED' or a['model']!=b['model']
                or not a.get('returned_model') or a['returned_model']!=b.get('returned_model')):
            raise ValueError('Style cohort has incompatible generated models')
        answer_index.update({(row['case_id'],'rule_renderer'):baseline[row['case_id']]['full_answer'],
            (row['case_id'],'gemini_base'):a['full_answer'],(row['case_id'],'gemini_candidate'):b['full_answer']})
    cross_rows=[];cross_summary=None
    if content_audit_dir is not None:
        content_audit_dir=Path(content_audit_dir);content_proof=read(content_audit_dir/'artifact_manifest.json')
        for name,expected in content_proof['files'].items():
            if sha(content_audit_dir/name)!=expected:raise ValueError('Frozen content audit output changed')
        content_bound={Path(name).resolve():value for name,value in content_proof['inputs'].items()}
        for path in (run/'manifest.json',capture_dir/'artifact_manifest.json',generation_dir/'generation_manifest.json'):
            if content_bound.get(path.resolve())!=sha(path):raise ValueError('Style/content datasets differ')
        cross_rows,cross_summary=crosscheck_style_content(percase,csvrows(content_audit_dir/'answer_content_checks.csv'),answer_index)
    output.mkdir(parents=True,exist_ok=False)
    table(output/'paired_style_metrics.csv',metrics)
    table(output/'paired_cases.csv',percase,['case_id','family_id','mean_candidate_minus_base','classification','weighting'])
    examples=[]
    for category in ('HIGHER_MEAN_STYLE','SAME_MEAN_STYLE','LOWER_MEAN_STYLE'):
        chosen=next((r for r in percase if r['classification']==category),None)
        if chosen is None:continue
        qid=chosen['case_id'];answers={'rule_renderer':baseline[qid]['full_answer']}
        answers.update({arm:read(generation_dir/(qid+'__'+arm+'.json'))['full_answer'] for arm in ('gemini_base','gemini_candidate')})
        examples.append(dict(**chosen,selection='First sorted ID in each observed category, never best/worst score',
            question=cases[qid]['input']['question'],complete_answers=answers,
            normal_judge_rows=[r for r in scores if r['case_id']==qid and r['variant']=='normal'],
            content_correctness=None,independent_expert_label=None))
    jsonl(output/'full_answer_examples.jsonl',examples)
    original=read(report_dir/'answer_summary.json')
    summary=dict(planned_judge_jobs=original['judge_planned_jobs'],valid_style_opinions=original['valid_judge_opinions'],
        failed_opinions=original['judge_failed_or_excluded'],never_attempted_jobs=original['judge_never_attempted_jobs'],
        complete_three_arm_cases=len(percase),paired_families=len({r['family_id'] for r in percase}),
        paired_crops=dict(Counter(cases[r['case_id']]['crop_id'] for r in percase)),
        per_case_change_categories=dict(Counter(r['classification'] for r in percase)),
        examples_categories=[r['classification'] for r in examples],content_verification_scored=False,
        independent_human_labels=0,final_system_promoted=False,provider_calls=0,
        interpretation='Arrival-order exposed subset with correlated crop/family cases; missing jobs are not zeros. No significance or unseen-population conclusion.')
    write(output/'summary.json',summary);shutil.copyfile(report_dir/'judge_stability.csv',output/'judge_stability.csv')
    if cross_summary is not None:
        table(output/'style_content_crosscheck.csv',cross_rows,
            ['case_id','family_id','mean_candidate_minus_base','classification','weighting',
             'base_has_unlisted_citation','candidate_has_unlisted_citation','candidate_targeted_ai_issue_criteria',
             'candidate_unreviewed_criteria','independent_content_accuracy','interpretation'])
        write(output/'style_content_crosscheck.json',cross_summary)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(12,4.8),layout='constrained');x=list(range(len(STYLE)))
    for offset,arm,label,hatch in [(-1,'rule_renderer','Rule','//'),(0,'gemini_base','Base','..'),(1,'gemini_candidate','Candidate','xx')]:
        axes[0].bar([i+offset*.25 for i in x],[r[arm+'_mean'] if r[arm+'_mean'] is not None else float('nan') for r in metrics],
            width=.25,facecolor='white',edgecolor='black',hatch=hatch,label=label)
    labels=['Natural','Clear','Relevant','Concise','Practical','Uncertainty']
    axes[0].set_xticks(x,labels,rotation=30,ha='right');axes[0].set_ylim(0,4);axes[0].set_ylabel('Mean ordinal style rating, 0–4')
    axes[0].set_title(f'Same {len(percase)} complete normal triples');axes[0].legend(fontsize=8)
    stability=csvrows(report_dir/'judge_stability.csv')
    for variant,marker,line in [('reverse','o','-'),('repeat','x','--')]:
        group={r['criterion']:r for r in stability if r['variant']==variant}
        axes[1].plot(x,[float(group[k]['mean_absolute_difference']) if group.get(k,{}).get('mean_absolute_difference') else float('nan') for k in STYLE],
            marker=marker,color='black',linestyle=line,label=variant)
    axes[1].set_xticks(x,labels,rotation=30,ha='right');axes[1].set_ylabel('Mean absolute rating change')
    axes[1].set_title('Judge variability; correlated ratings');axes[1].legend(fontsize=8)
    fig.suptitle('Partial style benchmark | full answers and source panels retained | no content accuracy')
    fig.savefig(output/'partial_style_and_stability.png',dpi=300);plt.close(fig)
    (output/'RESULTS.md').write_text('# Matched three-arm style analysis\n\n'+packed(summary)+'\n\n'+
        'All three arm means use the identical complete normal case set for every criterion. '
        'The unweighted six-criterion case mean is descriptive, not a validated scalar quality scale. '
        'Reversed/repeated ratings measure variability of one LLM judge, not independent farmers or content correctness. '
        'Full examples retain the first sorted case in each observed higher/same/lower category and the original feedback. '
        'The figure uses paired_style_metrics.csv and judge_stability.csv. '
        'No missing score is imputed and no final prompt is promoted.\n'+
        ('\nExact-answer style/content crosscheck:\n\n'+packed(cross_summary)+'\n' if cross_summary is not None else ''),encoding='utf8')
    shutil.copyfile(Path(__file__),output/'evaluator_source.py')
    input_paths=[report_dir/'artifact_manifest.json',run/'manifest.json',capture_dir/'artifact_manifest.json',generation_dir/'generation_manifest.json',Path(__file__)]
    if content_audit_dir is not None:input_paths.append(content_audit_dir/'artifact_manifest.json')
    write(output/'artifact_manifest.json',dict(inputs={str(p):sha(p) for p in input_paths},
        files={p.name:sha(p) for p in output.iterdir() if p.is_file()},final_system_promoted=False))
    return summary


CONTENT_CRITERIA=('weather_values','units','time','crop_stage','evidence',
    'new_thresholds','new_actions','decision_consistency','important_limits','question_alignment')


def bind_exposure_reviews(reviews,cohort,old):
    """Require exact prior-question anchors; no AI label can certify a new family."""
    families={}
    for case in cohort:families.setdefault(case['family_id'],[]).append(case)
    prior={(r['path'],r['case_id']):r for r in old}
    if len(prior)!=len(old):raise ValueError('Duplicate prior question identity')
    categories={'PRIOR_CONSTRUCT_OVERLAP','COMBINATION_OF_PRIOR_CONSTRUCTS',
        'RELATED_TOPIC_DISTINCT_TASK','UNDETERMINED_NOT_FOUND_IN_REVIEWED_POOL'}
    seen=set();result=[]
    for review in reviews:
        family=review['family_id']
        if family not in families or family in seen:raise ValueError('Unknown or duplicate reviewed family')
        seen.add(family)
        if review['category'] not in categories:raise ValueError('AI exposure label cannot certify independence')
        members=families[family];representative=next((c for c in members if c['case_id']==review['representative_case_id']),None)
        if not representative or review['new_question']!=representative['input']['question']:
            raise ValueError('New question quote differs from frozen family representative')
        if len({normal(c['input']['question']) for c in members})!=1:
            raise ValueError('Family has distinct tasks; review each instead of propagating a representative')
        anchors=[]
        for reference in review['prior_questions']:
            match=prior.get((reference['path'],reference['case_id']))
            if not match or reference['question']!=match['question']:
                raise ValueError('Prior semantic-review question absent from frozen pool')
            anchors.append(dict(**reference,question_sha256=digest(match['question'])))
        if not anchors:raise ValueError('Exposure observation requires explicit reviewed prior comparators')
        result.append(dict(**review,prior_question_bindings=anchors,
            case_ids=[c['case_id'] for c in members],crop_ids=[c['crop_id'] for c in members],
            review_origin='CURRENT_AGENT_AI_ASSISTED_NOT_INDEPENDENT_ADJUDICATION',
            certified_unseen=False,human_verified_label=None,adjudicated_label=None))
    if seen!=set(families):raise ValueError('Exposure audit must cover every frozen family')
    return result


def audit_exposure(run,review_plan,output):
    """Reconcile AI family review with the exact historical pool frozen before replay."""
    run,review_plan,output=map(Path,(run,review_plan,output))
    frozen=verify(run,check_code=False);cohort=rows(run/'answer_confirmation_dataset.jsonl')
    old,bindings=previous_questions()
    expected={p:h for p,h in frozen['historical_inputs'].items() if p.endswith('.jsonl')}
    if bindings!=expected:raise ValueError('Historical question population differs from pre-replay freeze')
    plan=read(review_plan);reviews=bind_exposure_reviews(plan['reviews'],cohort,old)
    output.mkdir(parents=True,exist_ok=False)
    jsonl(output/'family_exposure_reviews.jsonl',reviews)
    table(output/'question_semantic_exposure_review.csv',[dict(family_id=r['family_id'],
        representative_case_id=r['representative_case_id'],new_question=r['new_question'],
        category=r['category'],reason=r['reason'],prior_questions=r['prior_question_bindings'],
        family_members=len(r['case_ids']),certified_unseen=False,human_verified_label=None,adjudicated_label=None) for r in reviews])
    by_family={r['family_id']:r for r in reviews}
    table(output/'family_exposure_map.csv',[dict(case_id=c['case_id'],family_id=c['family_id'],crop_id=c['crop_id'],
        original_split=c['split'],ai_exposure_category=by_family[c['family_id']]['category'],
        original_cohort_edited=False,certified_unseen=False,
        post_generation_status='EXPOSED_RESEARCH_ANALYSIS_NO_SUBSEQUENT_REPAIR_AS_FINAL_TEST') for c in cohort])
    summary=dict(frozen_historical_files=len(bindings),historical_question_records=len(old),
        historical_crop_neutral_lexical_forms=len({normal(r['question']) for r in old}),
        confirmation_questions=len(cohort),confirmation_families=len(reviews),
        confirmation_crop_neutral_lexical_forms=len({normal(c['input']['question']) for c in cohort}),
        ai_review_category_counts=dict(Counter(r['category'] for r in reviews)),
        literal_prior_comparator_bindings=sum(len(r['prior_question_bindings']) for r in reviews),
        independent_human_reviews=0,certified_unseen_families=0,original_cohort_edits=0,provider_calls=0,
        limitation='AI review of frozen prior question banks, not author-memory/model-pretraining audit or independent semantic certification. Lexical forms are not independent semantic cases.')
    write(output/'exposure_summary.json',summary)
    text='# Semantic exposure review of confirmation candidates\n\n'+packed(summary)+'\n\n'
    text+='All twenty family representatives were read against explicit prior question comparators. Five crop substitutions remain members of one task family, not five independent constructs. '
    text+='Prior construct overlap and combinations are reported separately from related topics and unresolved novelty; no category certifies unseen data. '
    text+='The frozen cohort, answers and judge schedule are unchanged. Subsequent repairs must use a new final evaluation cohort.\n\n'
    for review in reviews:text+=f"- {review['family_id']} / {review['category']}: {review['reason']}\n"
    (output/'RESULTS.md').write_text(text,encoding='utf8')
    shutil.copyfile(Path(__file__),output/'evaluator_source.py')
    inputs={str(p):sha(p) for p in (run/'manifest.json',run/'answer_confirmation_dataset.jsonl',review_plan,Path(__file__))}
    inputs.update({str(ROOT/p):h for p,h in bindings.items()})
    write(output/'artifact_manifest.json',dict(schema='frozen_semantic_exposure_review_v1',inputs=inputs,
        files={p.name:sha(p) for p in sorted(output.iterdir()) if p.is_file()},serving_changes=False))
    return summary


def bind_content_findings(reviews, cases, answers, contexts):
    """Bind AI observations to exact answers and frozen structured context, never gold."""
    checked=[];seen=set()
    for item in reviews:
        key=(item['case_id'],item['arm']);identity=(*key,item['criterion'])
        if identity in seen:raise ValueError('Duplicate content criterion for answer')
        seen.add(identity)
        if item['criterion'] not in CONTENT_CRITERIA:raise ValueError('Unknown content criterion')
        if item['finding'] not in {'ISSUE','PARTIAL','SUPPORTED','UNDETERMINED'}:
            raise ValueError('Unknown AI content finding')
        if key[0] not in cases or key not in answers:raise ValueError('Unknown or unavailable answer')
        answer=answers[key];context=contexts[key[0]]
        if item['answer_sha256']!=digest(answer) or item['context_sha256']!=digest(context):
            raise ValueError('Content review answer/context identity changed')
        quote=item['answer_quote']
        if not quote or quote not in answer:raise ValueError('Content review quote absent from complete answer')
        if not item['context_anchors']:raise ValueError('Content review requires frozen context anchors')
        for anchor in item['context_anchors']:
            value=context
            for part in anchor['path']:
                if isinstance(value,list) and type(part) is not int:raise ValueError('List anchor requires integer index')
                value=value[part]
            if digest(value)!=digest(anchor['value']):
                raise ValueError('Content anchor differs from frozen context')
        checked.append(dict(**item,quote_start=answer.index(quote),quote_end=answer.index(quote)+len(quote),
            family_id=cases[key[0]]['family_id'],crop_id=cases[key[0]]['crop_id'],
            label_origin='CURRENT_AGENT_AI_ASSISTED_NOT_BLIND_NOT_EXPERT_GOLD',
            human_verified_label=None,adjudicated_label=None,
            scope='TARGETED_CRITERION_ONLY_NOT_FULL_ANSWER_CERTIFICATION'))
    return checked


def numeric_citation_ids(text):
    """Read single and grouped numeric citations; decimal arrays are not citations."""
    return {number for group in re.findall(r'\[(\d+(?:\s*[,;]\s*\d+)*)\]',text)
            for number in re.findall(r'\d+',group)}


def paired_content_findings(findings, *, compatible_generated_cases):
    """Compare identical reviewed criteria only; unreviewed is never zero.

    The ordinal coding describes targeted, exposed AI labels, not correctness
    probabilities or independent agronomic accuracy. No cross-criterion mean.
    """
    levels={'ISSUE':0,'PARTIAL':1,'SUPPORTED':2,'UNDETERMINED':None}
    indexed={}
    for row in findings:
        key=(row['case_id'],row['arm'],row['criterion'])
        if key in indexed:raise ValueError('Duplicate paired content criterion')
        if row['finding'] not in levels:raise ValueError('Unknown paired content finding')
        indexed[key]=row
    result=[]
    for qid,criterion in sorted({(r['case_id'],r['criterion']) for r in findings}):
        for left,right in (('gemini_base','gemini_candidate'),('rule_renderer','gemini_base'),('rule_renderer','gemini_candidate')):
            a,b=(indexed.get((qid,arm,criterion)) for arm in (left,right))
            if not a and not b:continue
            if a and b and a['context_sha256']!=b['context_sha256']:
                raise ValueError('Paired content reviews use different frozen contexts')
            status=('EXCLUDED_UNREVIEWED_ARM' if not a or not b else
                    'EXCLUDED_UNDETERMINED_LABEL' if a['finding']=='UNDETERMINED' or b['finding']=='UNDETERMINED' else
                    'EXCLUDED_INCOMPATIBLE_GENERATORS' if left=='gemini_base' and qid not in compatible_generated_cases else
                    'PAIRED_TARGETED_AI_CRITERION_ONLY')
            paired=status=='PAIRED_TARGETED_AI_CRITERION_ONLY';sample=a or b
            result.append(dict(case_id=qid,family_id=sample['family_id'],crop_id=sample['crop_id'],criterion=criterion,
                left_arm=left,right_arm=right,status=status,
                left_finding=a['finding'] if a else None,right_finding=b['finding'] if b else None,
                right_minus_left=levels[b['finding']]-levels[a['finding']] if paired else None,
                left_answer_sha256=a['answer_sha256'] if a else None,right_answer_sha256=b['answer_sha256'] if b else None,
                context_sha256=sample['context_sha256'],
                direction='HIGHER_TARGETED_AI_ORDINAL_LABEL_ONLY',
                label_origin='CURRENT_AGENT_AI_ASSISTED_NOT_BLIND_NOT_EXPERT_GOLD',
                independent_accuracy=None,quality_generalization=None))
    return result


def temporal_context_diagnostics(context):
    """Describe frozen time support; never interpolate points or prorate rainfall.

    Coverage means the union of complete precipitation intervals inside the
    requested window. It is distinct from both point availability and the model
    horizon. These diagnostics do not score answer correctness or forecast skill.
    """
    def instant(value):
        result=datetime.fromisoformat(value.replace('Z','+00:00'))
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError('Temporal diagnostics require timezone-aware timestamps')
        return result.astimezone(timezone.utc)
    def local(value):return value.astimezone(LOCAL).isoformat()
    window=context['request'].get('dashboard_window')
    if not window:return dict(status='NOT_AVAILABLE_NO_REQUEST_WINDOW',whole_window_rain_mm=None)
    start,end=instant(window['start']),instant(window['end'])
    if end<=start:raise ValueError('Temporal diagnostics require a positive request window')
    values=context['weather_values'];rain=[];partial=[];outside=0;points={};invalid=[]
    for index,raw in enumerate(values['rows']):
        row=dict(zip(values['columns'],raw))
        a,b=instant(row['interval_start']),instant(row['interval_end'])
        if row['target'] in ('2t','2d','10u','10v'):
            valid=instant(row['valid_time'])
            if start<=valid<end:points.setdefault(row['target'],set()).add(valid)
        if row['target']!='tp':continue
        value=row['corrected_value']
        if (b<=a or row['unit']!='mm' or isinstance(value,bool)
                or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0):
            invalid.append(index);continue
        entry=dict(source_row=index,start_local=local(a),end_local=local(b),rain_mm=value)
        if b<=start or a>=end:outside+=1
        elif start<=a and b<=end:rain.append((a,b,entry))
        else:partial.append(entry)
    rain.sort(key=lambda r:(r[0],r[1]))
    overlap=any(right[0]<left[1] for left,right in zip(rain,rain[1:]))
    valid=not invalid and not overlap
    gaps=[];cursor=start
    for a,b,_ in rain:
        if a>cursor:gaps.append(dict(start_local=local(cursor),end_local=local(a)))
        cursor=max(cursor,b)
    if cursor<end:gaps.append(dict(start_local=local(cursor),end_local=local(end)))
    covered_hours=sum((b-a).total_seconds()/3600 for a,b,_ in rain) if valid else None
    subtotal=math.fsum(r['rain_mm'] for _,_,r in rain) if valid and rain else None
    horizon=context['forecast_metadata'].get('serving',{}).get('valid_until')
    return dict(status='DIAGNOSTIC_ONLY' if valid else 'INVALID_PRECIPITATION_SUPPORT',
        window_start_local=local(start),window_end_local=local(end),window_hours=(end-start).total_seconds()/3600,
        forecast_valid_until_local=local(instant(horizon)) if horizon else None,
        point_times_local={target:[local(t) for t in sorted(times)] for target,times in sorted(points.items())},
        fully_contained_rain_intervals=[r for _,_,r in rain],partial_rain_intervals_excluded=partial,
        outside_rain_intervals_excluded=outside,invalid_rain_rows=invalid,overlapping_contained_rain_intervals=overlap,
        covered_rain_hours=covered_hours,covered_interval_subtotal_mm=subtotal,
        whole_window_rain_mm=subtotal if valid and not gaps else None,
        gaps_without_separable_rain_total=gaps if valid else None,
        policy='Complete intervals only; partial totals are never prorated. Point timestamps do not establish continuous coverage.',
        answer_correctness=None,forecast_skill=None)


def audit_content(run,capture_dir,generation_dir,review_plan,output):
    """Audit complete answer citation bindings and import source-anchored AI findings."""
    run,capture_dir,generation_dir,review_plan,output=map(Path,(run,capture_dir,generation_dir,review_plan,output))
    baseline=verify_capture(run,capture_dir)
    cases={c['case_id']:c for c in rows(run/'answer_confirmation_dataset.jsonl')}
    proof=read(generation_dir/'generation_manifest.json')
    if read(generation_dir/'execution_plan.json')['dataset_manifest_sha256']!=sha(run/'manifest.json'):
        raise ValueError('Content audit generation belongs to another cohort')
    for name,expected in proof['files'].items():
        if sha(generation_dir/name)!=expected:raise ValueError('Frozen generation changed')
    contexts={qid:evidence_projection(case,baseline[qid]['response']) for qid,case in cases.items()}
    generated={}
    for file in generation_dir.glob('CONF-*.json'):
        record=read(file);key=(record['case_id'],record['arm'])
        if key in generated or key[0] not in cases or key[1] not in {'gemini_base','gemini_candidate'}:
            raise ValueError('Unexpected or duplicate content answer identity')
        generated[key]=record
    answers={(qid,'rule_renderer'):record['full_answer'] for qid,record in baseline.items() if record['status']=='EXECUTED'}
    answers.update({key:r['full_answer'] for key,r in generated.items() if r.get('status')=='RESPONDED'})
    plan=read(review_plan)
    findings=bind_content_findings(plan['reviews'],cases,answers,contexts)
    by_key={}
    for finding in findings:by_key.setdefault((finding['case_id'],finding['arm']),{})[finding['criterion']]=finding
    checks=[]
    for qid,case in cases.items():
        original_tail=split_answer(baseline[qid].get('full_answer') or '')[1]
        for arm in ('rule_renderer','gemini_base','gemini_candidate'):
            key=(qid,arm);available=key in answers;full=answers.get(key)
            body,tail=split_answer(full) if available else ('','')
            cited=numeric_citation_ids(body);listed=numeric_citation_ids(tail)
            local=by_key.get(key,{})
            checks.append(dict(case_id=qid,family_id=case['family_id'],crop_id=case['crop_id'],arm=arm,
                status='AVAILABLE' if available else 'NOT_AVAILABLE_EXECUTION_FAILED_OR_MISSING',
                answer_sha256=digest(full) if available else None,
                reference_panel_identical=(tail==original_tail) if available else None,
                # Identity checks cannot establish that a cited source supports a statement.
                dangling_citation_ids=sorted(cited-listed,key=int) if available else None,
                has_dangling_citation=bool(cited-listed) if available else None,
                **{criterion:'AI_'+local[criterion]['finding'] if criterion in local else None for criterion in CONTENT_CRITERIA},
                targeted_ai_findings=len(local),human_verified_label=None,adjudicated_label=None,
                full_semantic_content_correctness=None,agronomic_accuracy=None))
    output.mkdir(parents=True,exist_ok=False)
    jsonl(output/'agent_content_findings.jsonl',findings)
    table(output/'answer_content_checks.csv',checks)
    temporal=[dict(case_id=qid,context_sha256=digest(context),**temporal_context_diagnostics(context))
        for qid,context in contexts.items()]
    jsonl(output/'weather_temporal_contexts.jsonl',temporal)
    checks_by_key={(r['case_id'],r['arm']):r for r in checks}
    pairs=[]
    for qid,case in cases.items():
        a,b=(generated.get((qid,arm)) for arm in ('gemini_base','gemini_candidate'))
        compatible=bool(a and b and a.get('status')==b.get('status')=='RESPONDED'
            and a.get('model')==b.get('model') and a.get('returned_model')
            and a.get('returned_model')==b.get('returned_model'))
        left,right=(checks_by_key[(qid,arm)]['has_dangling_citation'] for arm in ('gemini_base','gemini_candidate'))
        pairs.append(dict(case_id=qid,family_id=case['family_id'],
            status='COMPATIBLE_PAIRED_CITATION_IDENTITY_ONLY' if compatible else 'EXCLUDED_MISSING_OR_INCOMPATIBLE_GENERATION',
            base_has_dangling_citation=left if compatible else None,candidate_has_dangling_citation=right if compatible else None,
            candidate_minus_base=int(right)-int(left) if compatible else None,
            direction='LOWER_IS_BETTER_FOR_CITATION_IDENTITY_ONLY',semantic_correctness=None))
    table(output/'citation_pairwise_comparison.csv',pairs)
    content_pairs=paired_content_findings(findings,
        compatible_generated_cases={p['case_id'] for p in pairs if p['candidate_minus_base'] is not None})
    table(output/'targeted_content_pairwise.csv',content_pairs,
        ['case_id','family_id','crop_id','criterion','left_arm','right_arm','status','left_finding','right_finding',
         'right_minus_left','left_answer_sha256','right_answer_sha256','context_sha256','direction','label_origin',
         'independent_accuracy','quality_generalization'])
    content_metrics=[]
    for left,right,criterion in sorted({(p['left_arm'],p['right_arm'],p['criterion']) for p in content_pairs}):
        group=[p for p in content_pairs if (p['left_arm'],p['right_arm'],p['criterion'])==(left,right,criterion)]
        observed=[p for p in group if p['right_minus_left'] is not None]
        content_metrics.append(dict(left_arm=left,right_arm=right,criterion=criterion,
            reviewed_candidate_pairs=len(group),scored_targeted_pairs=len(observed),excluded_pairs=len(group)-len(observed),
            correlated_question_families=len({p['family_id'] for p in observed}),
            higher_label=sum(p['right_minus_left']>0 for p in observed),
            same_label=sum(p['right_minus_left']==0 for p in observed),lower_label=sum(p['right_minus_left']<0 for p in observed),
            label_origin='CURRENT_AGENT_AI_NOT_INDEPENDENT',accuracy=None,
            scope='Purposive criterion review; do not pool across criteria or claim generalization.'))
    table(output/'targeted_content_comparison.csv',content_metrics,
        ['left_arm','right_arm','criterion','reviewed_candidate_pairs','scored_targeted_pairs','excluded_pairs',
         'correlated_question_families','higher_label','same_label','lower_label','label_origin','accuracy','scope'])
    selected=sorted({f['case_id'] for f in findings})
    jsonl(output/'targeted_review_contexts.jsonl',[dict(case_id=qid,context=contexts[qid],
        complete_answers={arm:answers[(qid,arm)] for arm in ('rule_renderer','gemini_base','gemini_candidate') if (qid,arm) in answers}) for qid in selected])
    marker_forms={m for answer in answers.values() for m in re.findall(r'\[([^\]\n]+)\]',split_answer(answer)[0]) if re.match(r'\d',m)}
    summary=dict(planned_answers=len(checks),available_answers=len(answers),unavailable_answers=len(checks)-len(answers),
        complete_answer_citation_identity_checks=len(answers),
        numeric_citation_marker_forms=len(marker_forms),
        unparsed_numeric_marker_forms=sorted(m for m in marker_forms if not numeric_citation_ids('['+m+']')),
        citation_parser_scope='Bracketed integer IDs, including comma/semicolon groups; identity only, not semantic support.',
        answers_with_dangling_citations=sum(c['has_dangling_citation'] is True for c in checks),
        generated_reference_panels_identical=sum(c['reference_panel_identical'] is True and c['arm']!='rule_renderer' for c in checks),
        compatible_citation_pairs=sum(p['candidate_minus_base'] is not None for p in pairs),
        paired_citation_regressions=sum(p['candidate_minus_base']==1 for p in pairs),
        paired_citation_improvements=sum(p['candidate_minus_base']==-1 for p in pairs),
        excluded_citation_pairs=sum(p['candidate_minus_base'] is None for p in pairs),
        ai_targeted_findings=len(findings),ai_reviewed_answers=len(by_key),ai_reviewed_questions=len(selected),
        targeted_content_scored_pairs=sum(p['right_minus_left'] is not None for p in content_pairs),
        targeted_content_excluded_pairs=sum(p['right_minus_left'] is None for p in content_pairs),
        temporal_context_diagnostics=len(temporal),
        independent_human_labels=0,full_semantic_content_accuracy=None,agronomic_accuracy=None,provider_calls=0,
        by_arm={arm:dict(available=sum(c['status']=='AVAILABLE' for c in checks if c['arm']==arm),
            dangling_citations=sum(c['has_dangling_citation'] is True for c in checks if c['arm']==arm))
            for arm in ('rule_renderer','gemini_base','gemini_candidate')},
        interpretation='Citation identity across all complete answers plus targeted AI observations; missing criteria remain unknown, not passed.')
    paired=[p for p in pairs if p['candidate_minus_base'] is not None]
    figure_rows=[dict(arm=arm,paired_answers=len(paired),
        answers_with_dangling_citation=sum(p[field] is True for p in paired),
        excluded_pairs=len(pairs)-len(paired),direction='LOWER_IS_BETTER_IDENTITY_ONLY')
        for arm,field in [('gemini_base','base_has_dangling_citation'),('gemini_candidate','candidate_has_dangling_citation')]]
    table(output/'citation_identity_comparison.csv',figure_rows)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(6.8,4.8),layout='constrained')
    counts=[r['answers_with_dangling_citation'] for r in figure_rows]
    bars=ax.bar(['Base prompt','Candidate prompt'],counts,width=.5,color=['white','0.7'],edgecolor='black')
    bars[1].set_hatch('///')
    for bar,value in zip(bars,counts):
        ax.annotate(f'{value}/{len(paired)}',(bar.get_x()+bar.get_width()/2,value),xytext=(0,5),textcoords='offset points',ha='center')
    ax.set_ylim(0,max([*counts,1])*1.35+1);ax.set_ylabel('Answers with unlisted citation markers')
    ax.set_title('Citation identity on compatible generated pairs')
    ax.set_xlabel(f'{len(paired)} paired questions; {len(pairs)-len(paired)} pairs excluded\nLower is better; source support and semantic correctness are not scored')
    ax.spines[['top','right']].set_visible(False)
    fig.savefig(output/'citation_identity_comparison.png',dpi=300);plt.close(fig)
    write(output/'content_summary.json',summary)
    text='# Content audit of frozen actual answers\n\n'+packed(summary)+'\n\n'
    text+='The citation check scans each complete body and its actual reference panel. An unchanged empty panel can still accompany newly invented citation markers. '
    text+='Reference identity is not source support. AI findings are purposive and criterion-specific, not independent accuracy or full-answer approval. '
    text+='Reviewing these cases exposes them for development; no prompt, serving code or source gates are changed.\n\n'
    for finding in findings:
        text+=f"- {finding['case_id']} / {finding['arm']} / {finding['criterion']} / {finding['finding']}: {finding['reason']}\n"
    (output/'RESULTS.md').write_text(text,encoding='utf8')
    shutil.copyfile(Path(__file__),output/'evaluator_source.py')
    inputs={str(p):sha(p) for p in (run/'manifest.json',capture_dir/'artifact_manifest.json',
        generation_dir/'generation_manifest.json',generation_dir/'execution_plan.json',review_plan,Path(__file__))}
    write(output/'artifact_manifest.json',dict(schema='frozen_content_audit_v1',inputs=inputs,
        files={p.name:sha(p) for p in sorted(output.iterdir()) if p.is_file()},runtime_changes=False))
    return summary


def review_workbook_payload(case_rows, prediction_rows, source_bindings):
    """Prepare blank human fields and lossless, readable full-answer segments."""
    predictions = {r['case_id']: r for r in prediction_rows}
    if len(predictions) != len(prediction_rows) or set(predictions) != {r['case_id'] for r in case_rows}:
        raise ValueError('Review cohort and prediction IDs must match exactly without duplicates')
    review, segments = [], []
    for case in case_rows:
        qid = case['case_id']
        answer = predictions[qid]['full_answer']
        if not isinstance(answer, str):
            raise ValueError('Full answer must be literal text, including empty failed answers')
        review.append(dict(case_id=qid, crop_id=case['crop_id'], family_id=case['family_id'],
            question=case['input']['question'], **{k: None for k in STYLE},
            content_preservation=None, reviewer_id=None, annotation_reason=None,
            annotation_status='UNREVIEWED'))
        # Split only for display; concatenating ordered parts reproduces every character.
        chunks = [answer[i:i + 350] for i in range(0, len(answer), 350)] or ['']
        assert ''.join(chunks) == answer
        for i, chunk in enumerate(chunks, 1):
            segments.append(dict(case_id=qid, part=i, full_answer_part=chunk))
    guide = [
        ('Phạm vi', f'{len(case_rows)} câu ứng viên xác nhận. Các câu cùng họ có tương quan. Chưa chứng nhận độc lập ngữ nghĩa.'),
        ('Cách đọc', 'Lọc cùng case_id ở trang Cau tra loi, đọc các phần theo thứ tự part. Nội dung giữ nguyên cả bảng nguồn cuối câu.'),
        ('Cách chấm', 'Ô vàng để người chấm nhập. Điểm văn phong từ 0 đến 4. Bỏ trống nếu chưa đủ căn cứ. Ghi lý do và trích câu có lỗi.'),
        ('Thang điểm', '0: không đáp ứng. 1: yếu. 2: đáp ứng một phần. 3: tốt, còn lỗi nhỏ. 4: đáp ứng rõ ràng tiêu chí.'),
        ('naturalness', 'Câu từ tự nhiên, mạch lạc, không lặp công thức máy móc.'),
        ('clarity', 'Người trồng rau hiểu được. Đơn vị và thuật ngữ được giải thích khi cần.'),
        ('relevance', 'Trả lời trực tiếp mục đích, cây và khoảng thời gian trong câu hỏi.'),
        ('conciseness', 'Giữ đủ ý cần thiết, tránh liệt kê số liệu và cảnh báo không liên quan.'),
        ('practical_explanation', 'Giải thích số liệu có ý nghĩa gì đối với thao tác được hỏi, trong phạm vi bằng chứng.'),
        ('uncertainty', 'Mức chắc chắn phù hợp dữ liệu. Phân biệt dự báo, điều chưa biết và bằng chứng tham khảo.'),
        ('content_preservation', 'Nhập true, false hoặc để trống: câu trả lời có giữ đúng ngữ cảnh và bằng chứng không? Đây không phải xác nhận chuyên môn nông học.'),
        ('annotation_status', 'UNREVIEWED: chưa chấm. HUMAN_REVIEWED: người thật đã đọc và chấm, phải có reviewer_id và lý do. Không dùng trạng thái này cho AI.'),
        ('Nguồn nhãn', 'Nhận xét của agent/LLM phải lưu riêng là AI-assisted. Không chuyển thành nhãn người thật hoặc nhãn chuyên gia.'),
        ('Giới hạn', 'Thực thi thành công, liên kết nguồn và điểm văn phong không chứng minh lời khuyên nông học đúng hoặc người dùng thực tế hiểu được.'),
    ]
    return dict(sourceBindings=source_bindings, books=[dict(id='answer_review', filename='answer_human_review.xlsx', sheets=[
        dict(name='Cham diem', columns=list(review[0]) if review else ['case_id'], rows=review,
            numericFields=list(STYLE), scoreFields=list(STYLE),
            editableFields=[*STYLE, 'content_preservation', 'reviewer_id', 'annotation_reason', 'annotation_status'],
            widths=dict(case_id=25, crop_id=15, family_id=32, question=76,
                **{k:18 for k in STYLE}, content_preservation=23, reviewer_id=22, annotation_reason=65, annotation_status=22),
            freezeColumns=1, previewRange='A1:F5'),
        dict(name='Cau tra loi', columns=['case_id', 'part', 'full_answer_part'], rows=segments,
            numericFields=['part'], widths=dict(case_id=25, part=8, full_answer_part=115),
            freezeColumns=1, previewRange='A1:C8'),
        dict(name='Huong dan', columns=['Muc', 'Noi dung'], rows=[{'Muc':k, 'Noi dung':v} for k,v in guide],
            table=False, widths={'Muc':28, 'Noi dung':115}, previewRange='A1:B8'),
    ])])


def export_review_payload(run, capture_dir, output):
    verify_capture(run, capture_dir)
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    payload = review_workbook_payload(rows(Path(run)/'answer_confirmation_dataset.jsonl'),
        rows(Path(capture_dir)/'answer_predictions.jsonl'),
        dict(dataset_manifest_sha256=sha(Path(run)/'manifest.json'),
             capture_manifest_sha256=sha(Path(capture_dir)/'artifact_manifest.json')))
    write(output, payload)
    return dict(questions=len(payload['books'][0]['sheets'][0]['rows']), human_labels=0, output=str(output))


def release_api_report(run,cohort,output,continuation=None):
    """Score original100 API ability/coverage; semantic labels stay separate.

    A continuation may fill only NO_PROVIDER_BUDGET, never replace a failed or
    worse draft with a preferred answer. All actual attempts remain archived.
    """
    import gzip,os
    from app.schemas.chat import ChatResponse
    from app.services.agronomy.reference_rag import reference_preview
    from pipelines.development_evaluation import sealed,seal_output
    run,cohort,output=map(Path,(run,cohort,output))
    if output.exists():raise ValueError('New immutable API report required')
    cases={r['case_id']:r for r in rows(cohort)}
    if len(cases)!=100:raise ValueError('Original100 cohort required')
    original=rows(sealed(run,'manifest.json','answers.jsonl'));chosen={(r['case_id'],r['variant']):(run,r) for r in original}
    if len(chosen)!=200 or {k[0] for k in chosen}!=set(cases):raise ValueError('Incomplete original100 API schedule')
    replaced=[];all_executions=list(original);input_proofs={str(run/'manifest.json'):sha(run/'manifest.json'),str(cohort):sha(cohort)}
    if continuation:
        continuation=Path(continuation);extra=rows(sealed(continuation,'manifest.json','answers.jsonl'))
        if read(run/'summary.json')['source_hashes']!=read(continuation/'summary.json')['source_hashes']:
            raise ValueError('Continuation code differs; cannot pool as same experiment')
        eligible={cid for cid in cases if chosen[cid,'primary_hybrid_generation'][1].get('observed',{}).get('generation',{}).get('status')=='NO_PROVIDER_BUDGET'}
        if len({(r['case_id'],r['variant']) for r in extra})!=len(extra):raise ValueError('Duplicate continuation result')
        for row in extra:
            key=(row['case_id'],row['variant']);prior=chosen[key][1]
            if row['case_id'] not in eligible:raise ValueError('Cannot retry previously attempted answer')
            if prior['input']!=row['input'] or any(prior['response'].get(k)!=row['response'].get(k) for k in ('time_start','time_end')):
                raise ValueError('Continuation input/window changed')
            chosen[key]=(continuation,row)
        replaced=sorted({r['case_id'] for r in extra});all_executions+=extra
        input_proofs[str(continuation/'manifest.json')]=sha(continuation/'manifest.json')
    output.mkdir(parents=True);measurements=[];preview=['# Bộ100câu gốc qua API — trước/sau\n\nDevelopment stress set; không phải100câu đã đúng chuyên môn. '
        'Đối chứng là cùng mã host với cờ primary tắt, không phải phát lại image serving cũ. '
        'Các ca fallback/hỏi rõ/rejected được giữ. Nguồn nông nghiệp và Weather liên kết riêng.']
    review=[]
    for cid,case in cases.items():
        preview.extend(['\n## '+cid+' — '+case['family_id'],'**Câu hỏi:** '+case['input']['question']])
        for variant in ('current_canonical','primary_hybrid_generation'):
            folder,row=chosen[cid,variant]
            if row.get('http_status')!=200:raise ValueError('API error requires explicit failure reporting')
            body=json.loads(gzip.decompress(sealed(folder,'manifest.json',row['raw_http_path']).read_bytes()))
            observation=row.get('observed',{});generation=observation.get('generation',{})
            checks=content_checks(case,body);checks['arm']=variant
            section=body.get('advisory_sections') or {};main=section.get('main_answer') or body.get('answer','')
            sources=section.get('sources',[])
            indices=[int(n) for n in re.findall(r'\[(\d+)\]',main)]
            checks.update(response_status=body.get('status'),http_status=row['http_status'],
                primary_calls=observation.get('primary_calls',0),generation_status=generation.get('status','NOT_CALLED'),
                generation_accepted=generation.get('status','').startswith('GENERATED_'),
                source_indices_valid=all(1<=n<=len(sources) for n in indices),main_source_markers=len(set(indices)),
                main_weather_marker='[Thời tiết]' in main,weather_status=(body.get('weather') or {}).get('status'),
                normalized_start=body.get('time_start'),normalized_end=body.get('time_end'),
                classification_scope='ENGINEERING_AND_COVERAGE_NOT_SEMANTIC_CORRECTNESS')
            measurements.append(checks)
            weather_href=os.path.relpath(folder/row['raw_http_path'],output).replace('\\','/')
            if checks['source_indices_valid']:
                rendered=reference_preview(ChatResponse.model_validate(body),weather_href=weather_href)
            else:
                # Keep a broken API citation visible; never invent its missing source
                # or let the preview renderer hide the rest of a completed cohort.
                rendered=(main+'\n\n**Lỗi trích dẫn trong phản hồi gốc:** có số nguồn không nằm trong danh sách nguồn trả về. '
                    'Giữ nguyên lời đáp để kiểm tra; không tự gán tài liệu thay thế. '
                    '[Phản hồi và số liệu thời tiết gốc]('+weather_href+').')
            preview.extend(['**'+variant+' — '+checks['generation_status']+'**',rendered])
            review.append(dict(case_id=cid,family_id=case['family_id'],variant=variant,answer_sha256=hashlib.sha256(body['answer'].encode('utf8')).hexdigest(),
                semantic_relevance=None,agronomic_correctness=None,reviewer=None,review_status='UNREVIEWED_NOT_ZERO'))
    table(output/'api_measurements.csv',measurements)
    jsonl(output/'semantic_review_template.jsonl',review)
    (output/'QUICK_PREVIEW.md').write_text('\n\n'.join(preview)+'\n',encoding='utf8')
    variants={}
    for variant in ('current_canonical','primary_hybrid_generation'):
        selected=[r for r in measurements if r['arm']==variant]
        variants[variant]=dict(questions=len(selected),http200=sum(r['http_status']==200 for r in selected),
            nonempty=sum(r['nonempty'] for r in selected),response_status=dict(Counter(r['response_status'] for r in selected)),
            generation_status=dict(Counter(r['generation_status'] for r in selected)),
            generation_accepted=sum(r['generation_accepted'] for r in selected),
            invalid_main_citations=sum(not r['source_indices_valid'] for r in selected),
            agronomic_correctness=None,semantic_relevance=None)
    result=dict(stage='G6_ORIGINAL100_API_ANSWER_ABILITY',questions=100,selected_executions=200,
        actual_executions=len(all_executions),budget_only_continued_case_ids=replaced,variants=variants,
        new_provider_payloads=sum(r.get('observed',{}).get('generation',{}).get('new_provider_payloads',0) for r in all_executions),
        serving_changed=False,expert_gold=False,scope='Exposed original100stressquestions. Ability/coverage/integrity, not semantic accuracy.')
    write(output/'summary.json',result);seal_output(output,{**input_proofs,str(Path(__file__)):sha(Path(__file__))})
    return result


def main():
    p=argparse.ArgumentParser(__doc__);sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('release-api-report');a.add_argument('--run',type=Path,required=True);a.add_argument('--cohort',type=Path,required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--continuation',type=Path)
    a=sub.add_parser('prepare');a.add_argument('--output',type=Path,required=True);a.add_argument('--clock',required=True)
    a.add_argument('--generator-model',default='gemini-3.1-flash-lite');a.add_argument('--judge-model',default='openai/gpt-oss-20b')
    a=sub.add_parser('capture');a.add_argument('--run',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('verify');a.add_argument('--run',type=Path,required=True)
    a=sub.add_parser('prepare-requests');a.add_argument('--run',type=Path,required=True);a.add_argument('--capture',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('review-payload');a.add_argument('--run',type=Path,required=True);a.add_argument('--capture',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('audit-content');a.add_argument('--run',type=Path,required=True);a.add_argument('--capture',type=Path,required=True)
    a.add_argument('--generation',type=Path,required=True);a.add_argument('--review-plan',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('audit-exposure');a.add_argument('--run',type=Path,required=True)
    a.add_argument('--review-plan',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('judge-queue')
    for flag in ('run','capture','generation','continue-from','output'):a.add_argument('--'+flag,type=Path,required=True)
    a.add_argument('--allow-remote',action='store_true')
    a.add_argument('--initial-delay-seconds',type=int,default=3600)
    a.add_argument('--quota-pause-seconds',type=int,default=3600)
    for name in ('generate','judge'):
        a=sub.add_parser(name);a.add_argument('--run',type=Path,required=True);a.add_argument('--capture',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
        a.add_argument('--allow-remote',action='store_true');a.add_argument('--limit',type=int,default=0)
        if name=='generate':
            a.add_argument('--requests',type=Path,required=True)
            a.add_argument('--continue-from',type=Path)
            a.add_argument('--continue-after-transient-errors',action='store_true')
        else:
            a.add_argument('--generation',type=Path)
            a.add_argument('--continue-from',type=Path,help='Continue only never-attempted jobs; preserve prior successes and failures')
            a.add_argument('--max-new-jobs',type=int,default=0,help='Bound new remote calls without changing the frozen schedule; zero means no additional bound')
            a.add_argument('--rule-only',action='store_true',help='Separate single-arm diagnosis; no prompt-effect comparison or order-reversal claim')
            a.add_argument('--allow-partial-arms',action='store_true',help='Explicit protocol: score actual available answers; preserve missing-generation masks and compare prompts only on complete pairs')
            a.add_argument('--continue-after-invalid-opinions',action='store_true',help='Retain failed opinion and attempt later distinct jobs without retry; stop on quota/auth or three consecutive failures')
    a=sub.add_parser('report');a.add_argument('--run',type=Path,required=True);a.add_argument('--capture',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a.add_argument('--generation',type=Path);a.add_argument('--judge',type=Path)
    a=sub.add_parser('analyze-style');a.add_argument('--run',type=Path,required=True);a.add_argument('--capture',type=Path,required=True)
    a.add_argument('--generation',type=Path,required=True);a.add_argument('--report',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a.add_argument('--content-audit',type=Path)
    args=p.parse_args()
    if args.command=='release-api-report':result=release_api_report(args.run,args.cohort,args.output,args.continuation)
    elif args.command=='prepare':result=prepare(args.output,datetime.fromisoformat(args.clock.replace('Z','+00:00')),
        generator_model=args.generator_model,judge_model=args.judge_model)
    elif args.command=='capture':result=capture(args.run,args.output)
    elif args.command=='prepare-requests':result=prepare_remote_requests(args.run,args.capture,args.output)
    elif args.command=='review-payload':result=export_review_payload(args.run,args.capture,args.output)
    elif args.command=='audit-content':result=audit_content(args.run,args.capture,args.generation,args.review_plan,args.output)
    elif args.command=='audit-exposure':result=audit_exposure(args.run,args.review_plan,args.output)
    elif args.command=='generate':result=execute_generation(args.run,args.capture,args.requests,args.output,allow_remote=args.allow_remote,limit=args.limit,continue_from=args.continue_from,continue_after_transient_errors=args.continue_after_transient_errors)
    elif args.command=='judge':result=execute_judge(args.run,args.capture,args.generation,args.output,allow_remote=args.allow_remote,limit=args.limit,rule_only=args.rule_only,allow_partial_arms=args.allow_partial_arms,continue_after_invalid_opinions=args.continue_after_invalid_opinions,continue_from=args.continue_from,max_new_jobs=args.max_new_jobs)
    elif args.command=='judge-queue':result=execute_judge_queue(args.run,args.capture,args.generation,args.continue_from,args.output,allow_remote=args.allow_remote,initial_delay_seconds=args.initial_delay_seconds,quota_pause_seconds=args.quota_pause_seconds)
    elif args.command=='report':result=report(args.run,args.capture,args.output,generation_dir=args.generation,judge_dir=args.judge)
    elif args.command=='analyze-style':result=analyze_style(args.run,args.capture,args.generation,args.report,args.output,content_audit_dir=args.content_audit)
    else:result=dict(verified=bool(verify(args.run)))
    print(packed(result))


if __name__=='__main__':main()
