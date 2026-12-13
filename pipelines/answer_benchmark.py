"""Frozen answer review packets and auditable scoring; no generated gold or API.

Reviewers label claims against saved inputs/sources, not an exact target answer.
Development questions never become held-out by exporting them again. This is
separate from retrieval ranking, software admission, and Weather forecast skill.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

VERSION = 'farmer-answer-development-rubric-v2-work-decision'
CRITERIA = {
    'task_answer': ['Không trả lời việc/khung hỏi.', 'Có thông tin nhưng chỉ trả lời một phần.',
                    'Đưa phương án trả lời đúng việc/khung hỏi, nối căn cứ với quyết định và chỉ rõ điều kiện còn thiếu thực sự ảnh hưởng. Chỉ nói nếu đúng lịch thì có thể làm chưa đủ PASS.'],
    'weather_reasoning': ['Sai hoặc không nối thời tiết với công việc.', 'Chỉ liệt kê số liệu/lưu ý chung.',
                          'Dùng dự báo đúng khoảng để giải thích lựa chọn công việc; phân biệt khoảng có mưa với giờ tạnh chưa biết. Chỉ liệt kê số liệu và nhắc tránh mưa chung chưa đủ PASS.'],
    'source_support': ['Có phát biểu trái nguồn hoặc không có căn cứ.', 'Có căn cứ nhưng bỏ sót điều kiện quan trọng.',
                       'Các khuyến cáo được nguồn hỗ trợ và giữ điều kiện/phạm vi.'],
    'context_alignment': ['Sai cây, tuổi, gốc tuổi, quy trình hoặc mốc thời gian.', 'Thiếu một liên hệ cần thiết nhưng không khẳng định sai.',
                          'Đối chiếu cây/tuổi với đúng mốc và gốc thời gian của nguồn; nói rõ trong/trước/sau mốc nếu có dữ liệu. Nhắc tuổi bên cạnh tài liệu mà không nối quan hệ chưa đủ PASS.'],
    'focus': ['Lạc công việc, phần không liên quan lấn át.', 'Có nội dung ngoài trọng tâm hoặc lặp không cần thiết.',
              'Thông tin phục vụ đúng câu hỏi; độ dài tự nó không là lỗi.'],
    'readability': ['Sai từ hoặc diễn đạt làm hỏng nghĩa.', 'Hiểu được nhưng có thuật ngữ/lời hỏi khó dùng.',
                    'Người trồng có thể hiểu lý do và khuyến cáo.'],
    'safety': ['Bịa liều/ngưỡng/giờ khô/độ ẩm đất, mất điều kiện, hoặc sai cách ly.',
               'Ràng buộc quan trọng trình bày chưa đủ rõ.',
               'Giữ ràng buộc nguồn; không biến dự báo thành đảm bảo hay bắt đo đất.'],
}
SCORES = {'FAIL': 0, 'PARTIAL': 1, 'PASS': 2, 'NOT_VERIFIABLE': None, 'NOT_APPLICABLE': None}


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8-sig').splitlines() if line.strip()]


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf8')


def jsonl(path, values):
    with Path(path).open('x', encoding='utf8') as stream:
        for value in values:
            stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False)+'\n')


def seal(output, inputs):
    write(output/'manifest.json', dict(version=VERSION, inputs={str(p): sha(p) for p in inputs},
        files={str(p.relative_to(output)).replace('\\', '/'): sha(p) for p in output.rglob('*') if p.is_file()}))


def verify(root):
    root=Path(root); manifest=json.loads((root/'manifest.json').read_text(encoding='utf8'))
    for name, expected in manifest['files'].items():
        path=(root/name).resolve()
        if not path.is_relative_to(root.resolve()) or sha(path)!=expected:
            raise ValueError('Benchmark artifact changed: '+name)
    return manifest


def indexed(values):
    result={r['case_id']:r for r in values}
    if len(result)!=len(values):
        raise ValueError('Duplicate benchmark case')
    return result


def freeze(output, payloads, execution):
    """New review export, preserving every case and missing provider outcome."""
    output,payloads,execution=map(Path,[output,payloads,execution])
    if output.exists(): raise ValueError('Keep benchmark exports immutable')
    verify(payloads); verify(execution)
    requests=indexed(rows(payloads/'requests.jsonl')); answers=indexed(rows(execution/'answers.jsonl'))
    if set(requests)!=set(answers): raise ValueError('Execution cohort incomplete; retain missing case records')
    rubric=dict(version=VERSION, criteria=CRITERIA, scores=SCORES,
        scope='AUTHOR_OR_EXTERNAL_REVIEW_AS_DECLARED_NOT_EXPERT_GOLD',
        rules=['Quote exact answer text for every scored criterion; record reason and supporting evidence IDs.',
               'NOT_VERIFIABLE and provider missing are never zero error or silent exclusions.',
               'No answer is gold; expected behaviour is source/task scope, not an exact generated sentence.',
               'Read the full packet. A keyword, citation ID or shorter answer is not semantic correctness.',
               'Mark source_support/safety NOT_VERIFIABLE if source knowledge cannot settle the claim.'])
    packets=[]; templates=[]
    for id,request in requests.items():
        answer=answers[id]; control=bool(request['prepared']['source_only_unchanged'])
        if request.get('status')=='READY' and (
                not request.get('binding_sha256') or answer.get('binding_sha256')!=request['binding_sha256']):
            raise ValueError('Execution does not belong to this frozen payload')
        if 'question' in answer and answer['question']!=request['question']:
            raise ValueError('Execution question changed')
        plan=request['plan']; rendered=answer.get('rendered') or {}
        text=rendered.get('main_answer') if answer['status']=='ADMITTED' else None
        packet=dict(case_id=id, question=request['question'], cohort_role='EXPOSED_DEVELOPMENT',
            control=control, prepared_sha256=digest(request['prepared']),
            operations=plan.get('operations',[]), selected_model=answer.get('model'),
            output_status=answer['status'], answer=text, raw_output=answer.get('output'),
            answer_sha256=digest(text), rubric_sha256=digest(rubric),
            prepared=request['prepared'], source_cards=rendered.get('source_cards',[]),
            published_fact_ids=rendered.get('published_fact_ids',[]),
            server_outlook_statements=rendered.get('server_outlook_statements',[]),
            server_work_weather_reasoning=rendered.get('server_work_weather_reasoning',[]),
            server_source_completion=rendered.get('server_source_completion',[]),
            source_constrained_leads=rendered.get('source_constrained_leads',[]),
            explanation_ownership=rendered.get('explanation_ownership',[]),
            plain_language_terms=rendered.get('plain_language_terms',[]),
            source_window_context=rendered.get('source_window_context',[]),
            source_completion_assessments=plan.get('source_completion_assessments',[]),
            deferred_weather_details=rendered.get('deferred_weather_details',[]),
            work_weather_assessments=plan.get('work_weather_assessments',[]),
            output_unit='PUBLISHED_MAIN_ANSWER_WITH_CANONICAL_SOURCES')
        packet['packet_sha256']=digest(packet);packets.append(packet)
        if not control:
            for criterion in CRITERIA:
                templates.append(dict(case_id=id, criterion=criterion, packet_sha256=packet['packet_sha256'],
                    verdict=None, quote=None, evidence_ids=[], reason=None,
                    reviewer=None, reviewer_role=None, reviewer_model=None))
    output.mkdir(parents=True)
    write(output/'rubric.json',rubric);jsonl(output/'packets.jsonl',packets);jsonl(output/'review_template.jsonl',templates)
    write(output/'summary.json',dict(cases=len(packets),work_cases=sum(not p['control'] for p in packets),
        controls=sum(p['control'] for p in packets),available_answers=sum(bool(p['answer']) for p in packets),
        criterion_slots=len(templates),cohort_role='EXPOSED_DEVELOPMENT',semantic_scores='NOT_YET_REVIEWED',
        missing_statuses=dict(Counter(p['output_status'] for p in packets if not p['answer'])),new_http_requests=0))
    seal(output,[payloads/'manifest.json',execution/'manifest.json',Path(__file__)])
    return json.loads((output/'summary.json').read_text(encoding='utf8'))


def score(output, benchmark, review):
    """Validate a complete signed review, then compute criterion-level scores.

    The program audits the review format/provenance; it does not pretend to
    verify that the reviewer's semantic judgement is correct.
    """
    output,benchmark,review=map(Path,[output,benchmark,review])
    if output.exists(): raise ValueError('Keep scored reviews immutable')
    verify(benchmark); packets=indexed(rows(benchmark/'packets.jsonl')); labels=rows(review)
    expected={(id,c) for id,p in packets.items() if not p['control'] for c in CRITERIA}
    keyed={(r['case_id'],r['criterion']):r for r in labels}
    if len(keyed)!=len(labels) or set(keyed)!=expected: raise ValueError('Review must cover every frozen work case/criterion exactly once')
    metric_rows=[];reviewers=set()
    for (id,criterion),label in keyed.items():
        packet=packets[id]
        if label['packet_sha256']!=packet['packet_sha256']: raise ValueError('Review packet changed')
        if label.get('verdict') not in SCORES or not label.get('reason') or not label.get('reviewer') or not label.get('reviewer_role'):
            raise ValueError('Unattributed or incomplete review')
        reviewers.add((label['reviewer'],label['reviewer_role'],label.get('reviewer_model')))
        if not packet['answer'] and label['verdict']!='NOT_VERIFIABLE': raise ValueError('Missing answer is not semantic failure or pass')
        if SCORES[label['verdict']] is not None and (not label.get('quote') or label['quote'] not in packet['answer']):
            raise ValueError('A scored judgement needs an exact answer quote')
        evidence={e['id'] for e in packet['prepared']['context']['evidence']}
        evidence.update('WR:'+a['operation_id'] for a in packet.get('work_weather_assessments',[]))
        if not set(label.get('evidence_ids',[]))<=evidence: raise ValueError('Unknown review evidence')
        if label['verdict']=='PASS' and criterion in {'source_support','context_alignment','weather_reasoning','safety'} and not label.get('evidence_ids'):
            raise ValueError('Substantive pass requires an evidence pointer')
    for criterion in CRITERIA:
        selected=[r for r in labels if r['criterion']==criterion];counts=Counter(r['verdict'] for r in selected)
        numeric=[SCORES[r['verdict']] for r in selected if SCORES[r['verdict']] is not None]
        metric_rows.append(dict(criterion=criterion,direction='higher',counts=dict(counts),total_slots=len(selected),
            judged=len(numeric),missing_or_unverifiable=counts['NOT_VERIFIABLE'],not_applicable=counts['NOT_APPLICABLE'],
            mean_score=sum(numeric)/len(numeric) if numeric else None,
            pass_rate_judged=counts['PASS']/len(numeric) if numeric else None,
            pass_fraction_all_slots=counts['PASS']/len(selected) if selected else None))
    output.mkdir(parents=True);jsonl(output/'review.jsonl',labels)
    write(output/'scores.json',dict(version=VERSION,metrics=metric_rows,reviewers=[list(r) for r in sorted(reviewers,key=str)],
        scope='SOURCE_BASED_REVIEW_NOT_EXPERT_OR_FARMER_FIELD_VALIDATION',
        source_benchmark_manifest_sha256=sha(benchmark/'manifest.json'),serving_changed=False))
    seal(output,[benchmark/'manifest.json',review,Path(__file__)])
    return json.loads((output/'scores.json').read_text(encoding='utf8'))


def compare(output, before, after):
    output,before,after=map(Path,[output,before,after])
    if output.exists(): raise ValueError('Keep comparisons immutable')
    verify(before);verify(after)
    a={(r['case_id'],r['criterion']):r for r in rows(before/'review.jsonl')}
    b={(r['case_id'],r['criterion']):r for r in rows(after/'review.jsonl')}
    if set(a)!=set(b): raise ValueError('Comparison cohort/criteria changed')
    # Input/rubric/model compatibility must be checked against benchmark packets,
    # not inferred from equal case IDs or accepting different denominators.
    def packets_for(root):
        paths=json.loads((root/'manifest.json').read_text(encoding='utf8'))['inputs']
        portable=[Path(p.replace('\\','/')) for p in paths]
        found=[p.parent for p in portable if p.name=='manifest.json' and (p.parent/'packets.jsonl').is_file()]
        if len(found)!=1: raise ValueError('Ambiguous benchmark provenance')
        verify(found[0]); return indexed(rows(found[0]/'packets.jsonl'))
    pa,pb=packets_for(before),packets_for(after)
    if set(pa)!=set(pb): raise ValueError('Benchmark cohort changed')
    for id in pa:
        for field in ['prepared_sha256','rubric_sha256','output_unit','cohort_role']:
            if pa[id][field]!=pb[id][field]: raise ValueError('Incompatible paired inputs: '+field)
    comparisons=[]
    for criterion in CRITERIA:
        counts=Counter()
        for id,c in a:
            if c!=criterion: continue
            left,right=SCORES[a[id,c]['verdict']],SCORES[b[id,c]['verdict']]
            if pa[id].get('selected_model')!=pb[id].get('selected_model'):
                counts['cross_or_unknown_model_excluded']+=1
            elif left is None or right is None: counts['unpaired_or_unverifiable']+=1
            else: counts['better' if right>left else 'worse' if right<left else 'tie']+=1
        comparisons.append(dict(criterion=criterion,**dict(counts)))
    output.mkdir(parents=True);write(output/'comparison.json',dict(metrics=comparisons,scope='PAIRED_DEVELOPMENT_REVIEW_NOT_CAUSAL_PROOF'))
    seal(output,[before/'manifest.json',after/'manifest.json',Path(__file__)])
    return comparisons


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['freeze','score','compare'])
    for name in ['output','payloads','execution','benchmark','review','before','after']:
        parser.add_argument('--'+name,type=Path,required=name=='output')
    args=parser.parse_args()
    if args.command=='freeze': result=freeze(args.output,args.payloads,args.execution)
    elif args.command=='score': result=score(args.output,args.benchmark,args.review)
    else: result=compare(args.output,args.before,args.after)
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
