"""Operational composition from typed work, one Weather source and quoted RAG.

One source protocol per work; other protocols remain in the trace. Numeric
Weather, age/event arithmetic and source excerpts are server-owned atoms. The
LLM can arrange these checked sentences, not manufacture a dose or threshold.
"""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from functools import lru_cache
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from app.services.agronomy.reference_rag import digest
from app.services.unified_retrieval import fold

LOCAL=ZoneInfo('Asia/Ho_Chi_Minh')
TYPES={'IRRIGATION':{'WATERING','WATERING_CHECK'},'DRAINAGE':{'DRAINAGE'},
 'FERTILIZATION':{'FERTILIZATION'},'SPRAY':{'SPRAY_WEATHER_GUIDANCE'},
 'SOWING':{'SOWING'},'TRANSPLANTING':{'TRANSPLANTING','TRANSPLANT_LEAF_CRITERION'},
 'HARVEST':{'HARVEST','HARVEST_PRACTICE','HARVEST_AGE','HARVEST_WEATHER_HANDLING_REFERENCE'},
 'SHADING':{'SHADING'}}
TASK={'IRRIGATION':'WATER','DRAINAGE':'RAIN','FERTILIZATION':'FERTILIZATION','SPRAY':'SPRAY',
 'SOWING':'CARE','TRANSPLANTING':'CARE','HARVEST':'HARVEST','SHADING':'LIGHT'}
LABEL={'IRRIGATION':'Tưới nước','DRAINAGE':'Tiêu nước','FERTILIZATION':'Bón / tưới phân',
 'SPRAY':'Phun','SOWING':'Gieo trồng','TRANSPLANTING':'Cấy cây con','HARVEST':'Thu hoạch','SHADING':'Che nắng'}

# Reviewed language equivalents for metadata, never replacements inside quotes.
# Unknown conditions remain verbatim rather than being freely paraphrased.
SOURCE_SCOPE_VI={
 'Confirm upland leaf/tender-shoot water spinach and actual field conditions.':
 'Áp dụng cho rau muống cạn lấy lá hoặc ngọn non; đối chiếu với tình trạng ruộng thực tế.',
 'Do not infer field condition, disease or fertilizer/water amount from forecast.':
 'Dự báo không xác định tình trạng ruộng, bệnh của cây hoặc lượng phân, nước cần dùng.',
 'Source observation only; cultivar and local transfer require review; not a stage interval.':
 'Đây là thông tin tham khảo từ nguồn; cần đối chiếu giống và điều kiện địa phương trước khi áp dụng. Thông tin này không xác định khoảng tuổi của giai đoạn sinh trưởng.'}


def source_scope_display(text):
    return _source_reading_config()['scope_equivalents'].get(text,SOURCE_SCOPE_VI.get(text,text))


@lru_cache(maxsize=1)
def _source_reading_config():
    """Reviewed language data; never ask the generator to shorten evidence."""
    path=Path(__file__).resolve().parents[4]/'configs/work_source_presentations_v1.json'
    config=json.loads(path.read_text(encoding='utf8'))
    if config['version']!='farmer-source-reading-v1':raise ValueError('UNKNOWN_SOURCE_READING_VERSION')
    return config


def _reviewed_work_action(row):
    """Translate only an exact reviewed source/action identity; keep originals."""
    import hashlib
    sha=hashlib.sha256(row['source_statement'].encode()).hexdigest()
    matches=[v for v in _source_reading_config().get('action_presentations',[]) if
        v['quote_sha256']==sha and v['url']==row.get('source_url') and v['original_action']==row.get('action')]
    if len(matches)>1:raise ValueError('DUPLICATE_WORK_ACTION_PRESENTATION')
    return matches[0]['display_vi'] if matches else None


def _source_reading(source,config,atoms=()):
    """Exact excerpt plus explicitly labelled explanation; originals stay in sources.

    Both quote identity and URL must match. An unknown source or condition is
    retained verbatim, so a new exception cannot disappear through truncation.
    """
    import hashlib
    quote=source['quote'];sha=hashlib.sha256(quote.encode()).hexdigest()
    matches=[r for r in config['sources'] if r['quote_sha256']==sha and source['url'] in r['urls']]
    if len(matches)>1:raise ValueError('DUPLICATE_SOURCE_READING_IDENTITY')
    row=matches[0] if matches else {}
    excerpt=row.get('excerpt',quote)
    if not excerpt or excerpt not in quote:raise ValueError('SOURCE_READING_NOT_AN_EXACT_EXCERPT')
    covered=[]
    for field in ('conditions','restrictions'):
        for text in source[field]:
            clauses=config.get('scope_coverage_phrases',{}).get(text)
            if not clauses:continue
            matches=[[a['id'] for a in atoms if any(p in a['text'] for p in alternatives)] for alternatives in clauses]
            if all(matches):covered.append(dict(field=field,original=text,atom_ids=sorted({i for ids in matches for i in ids})))
    covered_keys={(c['field'],c['original']) for c in covered}
    return dict(citation=source['citation'],original_quote_sha256=sha,excerpt=excerpt,
        explanation_vi=row.get('explanation_vi'),
        conditions=list(dict.fromkeys(source_scope_display(t) for t in source['conditions'] if ('conditions',t) not in covered_keys)),
        restrictions=list(dict.fromkeys(source_scope_display(t) for t in source['restrictions']
            if t not in config.get('audit_only_scope',{}) and ('restrictions',t) not in covered_keys)),
        covered_scope=covered,
        audit_scope=[dict(field=key,original=t,reason=config['audit_only_scope'][t])
            for key in ('restrictions',) for t in source[key] if t in config.get('audit_only_scope',{})])


def _compact_spray_reading(atoms,spray_windows,span):
    """Show the same two options used by the checked comparison, once.

    This is not another ranking or suitability decision. Intermediate options
    stay in the complete candidate evidence and the original sentence ledger.
    An unfamiliar paragraph is left intact instead of being loosely shortened.
    """
    comparison=(spray_windows or {}).get('presentation',{}).get('reader_comparison')
    if not comparison:return atoms,[]
    starts={comparison['earlier_start'],comparison['later_start']}
    candidates={c['start']:c for c in spray_windows['candidates']}
    if len(starts)!=2 or not starts<=candidates.keys():return atoms,[]
    allowed={'• '+span(c)+':' for c in candidates.values()}
    wanted={'• '+span(candidates[start])+':' for start in starts}
    edits=[];result=deepcopy(atoms)
    for a in result:
        if a['kind']!='WEATHER_CANDIDATES':continue
        blocks=a['text'].split('\n\n');bullets=[s for s in blocks if s.startswith('• ')]
        if len(bullets)<=2 or any(not any(s.startswith(p) for p in allowed) for s in bullets):continue
        selected=[s for s in bullets if any(s.startswith(p) for p in wanted)]
        if len(selected)!=2:continue
        original=deepcopy(a)
        kept=[s for s in blocks if not s.startswith('• ') or s in selected]
        kept=[re.sub(r'^Danh sách hiển thị \d+ trong ','Danh sách hiển thị 2 trong ',s) for s in kept]
        a['text']='\n\n'.join(kept)
        edits.append(dict(kind='SAME_TWO_COMPARED_SPRAY_OPTIONS',original_atoms=[original],
            retained_atom_id=a['id'],display=a['text'],display_starts=sorted(starts),
            full_candidates_in='spray_rain_availability.candidates',action_authorized=False))
    return result,edits


def _adjacent_window_groups(windows):
    """Compact a proposal only; a gap, date change or missing hour stays visible.

    Each returned range is exactly the union of already shown work candidates,
    never the enclosing weather dry window. Detailed weather/rainfast values
    remain attached to their individual candidates in the answer and packet.
    """
    from .weather_reference import _time
    groups=[]
    for window in windows:
        if groups and _time(groups[-1]['end'])==_time(window['start']):
            groups[-1]['end']=window['end']
        else:groups.append(dict(start=window['start'],end=window['end']))
    return groups


def _cooler_spray_comparison(first,last):
    """A conditional comparison, not a suitability score or rainfast threshold.

    A longer dry tail never cancels the other weather dimensions. Prefer a
    comparison only when temperature, wind, gust and radiation all agree;
    leave humidity, leaf wetness and product compliance to their own checks.
    """
    keys=('temperature_c','wind_m_s','gust_m_s','incoming_shortwave_mean_w_m2')
    changes=[Decimal(last['weather'][k])-Decimal(first['weather'][k]) for k in keys]
    preferred=last if all(d<=0 for d in changes) and any(d<0 for d in changes) else (
        first if all(d>=0 for d in changes) and any(d>0 for d in changes) else None)
    if preferred is None or Decimal(preferred['forecast_dry_hours_after_end'])<=0:return None
    return preferred


def _clarify_irrigation_atoms(atoms,works):
    """Reviewed same-operation equivalents; retain originals and citation union.

    No similarity threshold or model decides which condition is dispensable.
    Only the exact reviewed pairs below can be combined.
    """
    edits=[]
    if 'IRRIGATION' not in works:return atoms,edits
    pairs=[(
        'Khi ruộng thực sự cần tưới, kiểm tra phương pháp tưới và lực nước để tránh làm dập lá xà lách.',
        'Tưới xà lách nhẹ bằng ô doa; tưới mạnh dễ làm dập lá mỏng.',
        'Nếu cần tưới, dùng ô doa tưới nhẹ để tránh làm dập lá xà lách.'),(
        'Kiểm tra ẩm đất, cây và thoát nước; nếu cần tưới thì đối chiếu thời điểm sáng sớm hoặc chiều mát của nguồn.',
        'Tưới rau muống vào sáng sớm hoặc chiều mát; điều chỉnh số lần theo mùa vụ, thời tiết và tuổi cây.',
        'Trước khi tưới, xem đất và cây có cần thêm nước, đồng thời kiểm tra thoát nước. Ưu tiên sáng sớm hoặc chiều mát; điều chỉnh số lần theo mùa vụ, thời tiết và tuổi cây.')]
    result=deepcopy(atoms)
    for first,second,display in pairs:
        a=next((a for a in result if a['kind']=='SOURCE_GUIDANCE' and a['text']==first),None)
        b=next((a for a in result if a['kind']=='AFTERCARE' and a['text']==second),None)
        if a and b:
            edits.append(dict(kind='SAME_OPERATION_GUIDANCE_MERGE',original_atoms=deepcopy([a,b]),
                retained_atom_id=a['id'],display=display))
            a['text']=display;a['citations']=list(dict.fromkeys(a['citations']+b['citations']))
            result.remove(b)
    original='Kiểm tra độ ẩm ruộng cải xanh và nhu cầu giữ ẩm theo quy trình hữu cơ; xác định nước sẵn có và điều kiện thoát nước trước khi tưới.'
    for a in result:
        if a['kind']=='SOURCE_GUIDANCE' and a['text']==original:
            display='Với cải xanh theo quy trình hữu cơ, trước khi tưới hãy xem đất còn ẩm hay đọng nước, kiểm tra nước tưới sẵn có và rãnh thoát nước.'
            edits.append(dict(kind='PLAIN_LANGUAGE_EQUIVALENT',original_atoms=[deepcopy(a)],retained_atom_id=a['id'],display=display))
            a['text']=display
    return result,edits


def _clarify_harvest_atoms(atoms,works,crop_name):
    """Combine only the checked in-range harvest age and its own conditions."""
    if works!=['HARVEST']:return atoms,[]
    result=deepcopy(atoms)
    proposal=next((a for a in result if a['kind']=='RECOMMENDATION' and a['text']==
        'Nếu cây đã đến lúc thu hoạch theo tài liệu và tình trạng thực tế, nên chọn giờ dự báo không mưa để thu.'),None)
    if proposal is None:return atoms,[]
    for guidance in result:
        match=re.fullmatch(r'Tài liệu nêu thu hoạch ở (\d+)–(\d+) ngày sau gieo; cây được (\d+) ngày vào thời gian bạn hỏi\. Vẫn cần kiểm tra cây thực tế đã đến lúc thu chưa; không thu non chỉ để tránh mưa\.',guidance['text']) if guidance['kind']=='SOURCE_GUIDANCE' else None
        if not match:continue
        low,high,age=map(int,match.groups())
        if not low<=age<=high or not set(proposal['citations'])&set(guidance['citations']):continue
        original=deepcopy([proposal,guidance])
        name=crop_name[:1].upper()+crop_name[1:]
        proposal['text']=(name+' '+str(age)+' ngày sau gieo đã nằm trong khoảng thu '+str(low)+'–'+str(high)+
            ' ngày sau gieo của tài liệu. Có thể thu nếu cây thực tế đã đến độ thu; chọn giờ dự báo không mưa. Không thu non chỉ để tránh mưa.')
        proposal['citations']=list(dict.fromkeys(proposal['citations']+guidance['citations']))
        result.remove(guidance)
        duplicate='Vào thời gian bạn hỏi, cây '+crop_name+' được '+str(age)+' ngày sau gieo.'
        repeats=[a for a in result if a['kind']=='CROP_CONTEXT' and not a['citations'] and a['text']==duplicate]
        original+=deepcopy(repeats);result=[a for a in result if a not in repeats]
        return result,[dict(kind='HARVEST_AGE_AND_CONDITIONAL_PROPOSAL_MERGE',original_atoms=original,
            retained_atom_id=proposal['id'],display=proposal['text'])]
    return atoms,[]


def _connect_work_decisions(atoms,works,selections,weather,comparisons,catalog,sources):
    """Join checked facts and existing care, without creating action permission.

    Applicability still comes from the selected row, age relation and quoted
    source. In particular a general heat comparison is only a reason to prepare
    conditional aftercare, never a hot-weather threshold or a transplant ban.
    """
    result=deepcopy(atoms);edits=[];links=[]
    proposals=[a for a in result if a['kind']=='RECOMMENDATION']
    if len(proposals)!=len(works):return atoms,edits,links
    rows={x['row']['view_row_id']:x['row'] for x in catalog['rows']}
    rainy=any(p.get('rain_mm') is not None and Decimal(str(p['rain_mm']))>0
        for p in weather['checked_hourly']['intervals'])
    for work,proposal in zip(works,proposals):
        selection=next((s for s in selections if s['work']==work),None)
        row=rows.get(selection['selected_row_id']) if selection else None
        if not row:continue
        trigger=obj(row.get('trigger_conditions_json'));original=deepcopy([proposal]);kind=None
        if (work=='DRAINAGE' and rainy and trigger.get('field_check')=='drainage_channels'
                and not trigger.get('flood_observed') and not trigger.get('symptoms_required')):
            proposal['text']=('Trong khoảng hỏi có mưa dự báo. '+proposal['text']+
                ' Trước mắt đây là việc chuẩn bị đường thoát nước; có cần tiêu nước ngay hay không phải xem ruộng thực tế có nước đọng hay ngập. Không tháo nước chỉ vì thấy dự báo mưa.')
            if original[0]['text']=='Kiểm tra, giữ thông mương rãnh cấp và thoát nước; điều chỉnh theo quan sát ruộng và khả năng thoát nước.':
                proposal['text']=('Trong khoảng hỏi có mưa dự báo, nên kiểm tra và giữ thông mương rãnh cấp, thoát nước. '
                    'Có cần tiêu ngay hay không phải xem ruộng có nước đọng hay ngập và khả năng thoát nước; không tháo nước chỉ vì có dự báo mưa.')
            kind='RAIN_AND_DRAINAGE_PREPARATION_NOT_OBSERVED_FLOOD'
        elif (work=='FERTILIZATION' and selection['age_relation']=='BEFORE_SOURCE_WINDOW'
                and trigger.get('fertilizer_phase') in {'topdress_1','topdress_2'}):
            prefix,separator,rest=proposal['text'].partition(': ')
            if separator and prefix.startswith('Riêng '):
                proposal['text']=prefix+': chưa nên tưới phân cho đợt này; '+rest
                proposal['text']+=' Nếu hỏi một lần bón khác, cần đối chiếu nhật ký bón.'
                reason=next((a for a in result if a['kind']=='WEATHER_REASON' and
                    a['text']=='Mưa có thể làm phân bón bị cuốn trôi; tính đến thời tiết khi bố trí bón.'),None)
                if rainy and reason:
                    original.append(deepcopy(reason))
                    proposal['text']+=' Khi đã đến lịch bón, tránh các giờ dự báo mưa để hạn chế phân bị cuốn trôi.'
                    proposal['citations']=list(dict.fromkeys(proposal['citations']+reason['citations']))
                    result.remove(reason)
                kind='FERTILIZER_PHASE_SCOPE_AND_WEATHER_NOT_EARLY_APPLICATION'
        elif work=='TRANSPLANTING' and selection['age_relation']=='WITHIN_SOURCE_WINDOW':
            care=(catalog.get('environment_relations') or {}).get('new_transplant_heat_care')
            warm=next((c for c in comparisons if c['reference']['metric']=='AIR_TEMPERATURE'
                and c['reference'].get('scope') in (None,'GENERAL','PROTOCOL_GENERAL_INHERITED')
                and Decimal(c['above_upper'])>0),None)
            guidance=next((a for a in result if a['kind']=='AFTERCARE' and a['text']==
                'Nếu sau cấy gặp nắng nóng, dùng lưới che cho cây mới trồng để hạn chế héo theo hướng dẫn khuyến nông.'),None)
            if (care and warm and guidance and care.get('condition')=='NEWLY_TRANSPLANTED_AND_HOT_WEATHER'
                    and warm['reference']['crop'] in care['crops']):
                reference_ids=[s['citation'] for s in sources if s['quote']==warm['reference']['quote']]
                if reference_ids:
                    proposal['text']+=(' Dự báo có mốc nhiệt cao hơn khoảng phù hợp chung của cây như phần đối chiếu bên dưới. '+guidance['text'])
                    proposal['citations']=list(dict.fromkeys(proposal['citations']+reference_ids+guidance['citations']))
                    original.append(deepcopy(guidance));result.remove(guidance)
                    kind='WARM_CROP_REFERENCE_AND_CONDITIONAL_TRANSPLANT_CARE'
        if kind:
            edits.append(dict(kind=kind,original_atoms=original,retained_atom_id=proposal['id'],display=proposal['text']))
            links.append(dict(work=work,kind=kind,selected_row_id=row['view_row_id'],
                recommendation_atom_id=proposal['id'],source_citations=proposal['citations'],
                weather_packet_sha256=weather['packet_sha256'],action_authorized=False))
    # This exact source statement repeats the waterlogging premise already
    # explained in the sourced sowing proposal. No arbitrary similarity filter.
    if works==['SOWING']:
        proposal=proposals[0]
        repeated=next((a for a in result if a['kind']=='SOURCE_GUIDANCE' and a['text']==
            'Vì đây là cây chịu úng rất kém, nên cần phải có hệ thống thoát nước tốt để kịp thời thoát nước mỗi khi có mưa lớn và kéo dài.'),None)
        if repeated and 'vì cây chịu úng kém' in proposal['text'] and set(repeated['citations'])<=set(proposal['citations']):
            edits.append(dict(kind='SOWING_WATERLOGGING_PREMISE_ALREADY_IN_PROPOSAL',original_atoms=[deepcopy(repeated)],
                retained_atom_id=proposal['id'],display=proposal['text']))
            result.remove(repeated)
    # Merge the exact repeated fertilizer history instruction. Its source and
    # every remaining dependency stay visible; unfamiliar guidance is unchanged.
    if works==['FERTILIZATION']:
        proposal=next((a for a in result if a['kind']=='RECOMMENDATION' and
            'Nếu hỏi một lần bón khác, cần đối chiếu nhật ký bón.' in a['text']),None)
        history=next((a for a in result if a['kind']=='SOURCE_GUIDANCE' and a['text']==
            'Kiểm tra lần bón trước và ngày thu hoạch dự kiến để xem xét lịch thúc lần hai của nguồn với cán bộ kỹ thuật.'),None)
        if proposal and history:
            original=deepcopy([proposal,history])
            proposal['text']=proposal['text'].replace('Nếu hỏi một lần bón khác, cần đối chiếu nhật ký bón.',
                'Nếu hỏi một lần bón khác, đối chiếu lần bón trước và ngày thu hoạch dự kiến với cán bộ kỹ thuật.')
            proposal['citations']=list(dict.fromkeys(proposal['citations']+history['citations']))
            result.remove(history)
            edits.append(dict(kind='FERTILIZER_HISTORY_MERGED_WITH_PHASE_SCOPE',original_atoms=original,
                retained_atom_id=proposal['id'],display=proposal['text']))
    return result,edits,links


def _compact_joint_work_atoms(atoms,works):
    """Reviewed sentence merges for water + spray; keep every original in ledger."""
    if set(works)!={'IRRIGATION','SPRAY'}:return atoms,[]
    result=deepcopy(atoms);edits=[]
    original_water=('Khi cây thiếu nước, nên tưới bổ sung; ưu tiên buổi sáng, nhưng nếu cây đang héo do thiếu nước thì tưới kịp thời, không đợi đến sáng hôm sau. '
        'Có lúc nhiệt độ dự báo cao hơn khoảng sinh trưởng trong tài liệu, nên chú ý giữ đủ nước; tính đến lượng mưa dự báo để tránh tưới thừa.')
    for a in result:
        if a['kind']=='RECOMMENDATION' and a['text']==original_water:
            old=deepcopy(a)
            a['text']=('Chỉ tưới bổ sung khi cây thiếu nước; ưu tiên buổi sáng và tưới kịp thời nếu cây héo do thiếu nước. '
                'Nhiệt độ có lúc vượt khoảng sinh trưởng trong tài liệu, nên giữ đủ nước và tính cả lượng mưa để tránh tưới thừa.')
            edits.append(dict(kind='JOINT_WATER_GUIDANCE_COMPACT',original_atoms=[old],retained_atom_id=a['id'],display=a['text']))
    compatibility=next((a for a in result if a['kind']=='WORK_COMPATIBILITY' and a['text']==
        'Nếu tưới làm ướt bề mặt cây vừa phun, nước có thể làm loãng hoặc rửa trôi thuốc. Không nên tưới kiểu này ngay sau phun; đối chiếu khoảng chờ trên nhãn của đúng thuốc trước khi ghép hai việc.'),None)
    ordering=next((a for a in result if a['kind']=='CONSTRAINT' and a['text']==
        'Với các việc làm cùng nhau, vẫn cần kiểm tra nhãn để biết phải làm trước, sau và chờ bao lâu; không tự chọn khoảng chờ từ các hướng dẫn trên.'),None)
    if compatibility and ordering:
        original=deepcopy([compatibility,ordering])
        compatibility['text']=('Không tưới làm ướt cây ngay sau phun vì nước có thể làm loãng hoặc rửa trôi thuốc. '
            'Thứ tự hai việc và khoảng chờ phải theo nhãn của đúng thuốc; không tự chọn khoảng chờ.')
        compatibility['citations']=list(dict.fromkeys(compatibility['citations']+ordering['citations']))
        result.remove(ordering)
        edits.append(dict(kind='JOINT_ORDER_AND_WASHOFF_MERGED',original_atoms=original,
            retained_atom_id=compatibility['id'],display=compatibility['text']))
    spray=next((a for a in result if a['kind']=='RECOMMENDATION' and 'nhãn sản phẩm' in a['text'] and
        'khung' in a['text']),None)
    guidance=next((a for a in result if a['kind']=='SOURCE_GUIDANCE' and a['text']==
        'Khi bố trí phun thuốc, tránh lúc gió quá mạnh, sắp mưa hoặc nắng gắt.'),None)
    if spray and guidance:
        original=deepcopy([spray,guidance]);spray['text']+=' Tránh gió quá mạnh, sắp mưa hoặc nắng gắt.'
        spray['citations']=list(dict.fromkeys(spray['citations']+guidance['citations']))
        result.remove(guidance)
        edits.append(dict(kind='JOINT_SPRAY_CONDITIONS_MERGED',original_atoms=original,retained_atom_id=spray['id'],display=spray['text']))
    return result,edits


def obj(value,default=None):
    result=json.loads(value) if isinstance(value,str) and value else value
    return result if result is not None else (default if default is not None else {})


def requested_work(request):
    """Small task vocabulary, not an enumeration of farmer question cases."""
    from app.services.agronomy.canonical_reference import question_plan
    text=fold(request.question);topics=set(question_plan(request.question)['topics']);works=[]
    material=('foliar_fertilizer' if re.search(r'\bphun\b.*\bphan\b|\bphan(?:\s+bon)?\s+la\b',text) else
              'pesticide' if re.search(r'thuoc|tru sau|phong tru',text) else
              'water' if re.search(r'phun.*nuoc|phun suong',text) else 'unspecified')
    drainage=bool(re.search(r'tieu nuoc|thoat nuoc|chong ung|\branh\b|\bmuong\b',re.sub(r'rau muong','',text)))
    if drainage:works.append('DRAINAGE')
    if 'WATER' in topics and not drainage and not re.search(r'tuoi phan',text):works.append('IRRIGATION')
    if 'FERTILIZATION' in topics and material!='foliar_fertilizer':works.append('FERTILIZATION')
    if re.search(r'\bphun\b',text):works.append('IRRIGATION' if material=='water' else 'SPRAY')
    from app.services.chat.context import without_crop_age
    intent_question=re.sub(r'\b(?:(?:sau(?:\s+khi)?|đã|vừa)\s+cấy|cấy\s+hôm\s+qua|(?:after|since|already)\s+transplant\w*)\b',
        ' ',without_crop_age(request.question),flags=re.I)
    sowing_intent=re.sub(r'\bgieo\s+(?:duoc\s+)?\d+\s+ngay\b',' ',fold(without_crop_age(request.question)))
    if re.search(r'\b(?:cấy|transplant\w*)\b',intent_question,re.I):works.append('TRANSPLANTING')
    elif re.search(r'\bgieo\b',sowing_intent) and re.search(r'nen gieo|dinh gieo|gieo.*(?:duoc|khong)|chuan bi gieo|\bde gieo\b',sowing_intent):works.append('SOWING')
    if 'HARVEST' in topics and not ('SPRAY' in works or 'FERTILIZATION' in works):works.append('HARVEST')
    if re.search(r'che nang|luoi che|bong ram',text):works.append('SHADING')
    return list(dict.fromkeys(works)),material


@lru_cache(maxsize=4)
def _catalog(path,stamp):
    root=Path(path);data=json.loads((root/'catalog.json').read_text(encoding='utf8'))
    manifest=json.loads((root/'manifest.json').read_text(encoding='utf8'))
    import hashlib
    if hashlib.sha256((root/'catalog.json').read_bytes()).hexdigest()!=manifest['files']['catalog.json']:
        raise ValueError('WORK_RUNTIME_CATALOG_CHANGED')
    for row in data['rows']:
        if row['row_sha256']!=digest(row['row']):raise ValueError('WORK_RUNTIME_SOURCE_ROW_CHANGED')
    return data


def load_catalog(path,canonical_manifest):
    path=Path(path);data=_catalog(str(path),(path/'manifest.json').stat().st_mtime_ns)
    import hashlib
    if data['canonical_manifest_sha256']!=hashlib.sha256(Path(canonical_manifest).read_bytes()).hexdigest():
        raise ValueError('WORK_RUNTIME_CANONICAL_PARENT_CHANGED')
    return data


def validate_work_runtime(settings):
    """Reject a partial rollout before accepting requests, without provider calls.

    A missing volume or disabled hourly route previously left an enabled work
    flag silently serving the legacy answer. Validate the same catalog/parent
    binding used by ChatService; model/index readiness is checked separately.
    """
    required=('rag_v2_enabled','rag_canonical_reference_enabled',
              'rag_reference_hourly_primary_enabled','hourly_weather_enabled')
    missing=[name for name in required if not getattr(settings,name,False)]
    if missing:raise ValueError('WORK_RUNTIME_DISABLED_DEPENDENCIES:'+','.join(missing))
    return load_catalog(settings.rag_work_answer_catalog_path,
                        settings.rag_canonical_corpus_path/'corpus_manifest.json')


def compile_work_answer(request,response,catalog):
    """All choices retain an audit; source applicability is never field truth."""
    from .canonical_reference import NAMES,scope_rejection,vietnamese_statement
    from .work_dossier import _age,resolve_work_context
    from .weather_reference import _display,_time
    weather=(response.advisory_sections or {}).get('hourly_primary_weather')
    if not weather or digest({k:v for k,v in weather.items() if k!='packet_sha256'})!=weather['packet_sha256']:
        raise ValueError('WORK_RUNTIME_REQUIRES_CHECKED_HOURLY')
    works,material=requested_work(request)
    if not works:return None
    clock=_time(weather['request_reference']);left,right=map(_time,[weather['requested_start'],weather['requested_end']])
    age=_age(request,left,clock);age_end=_age(request,right-timedelta(microseconds=1),clock)
    field=request.field_observations
    cut_reported=(request.age_basis=='DAC' and age is not None) or bool(field and field.observed_at<=clock and
        any(e.work_type=='HARVEST' and e.occurred_on<=min(field.observed_at,clock,left).astimezone(LOCAL).date()
            for e in field.work_history))
    prospective_sowing=('SOWING' in works and request.crop_age_days==0 and request.crop_start_date is None)
    if prospective_sowing:age=age_end=None
    primary_packet=(response.agronomic_advisory or {}).get('canonical_retrieval',{})
    hybrid_ids={r.get('view_row_id') for r in primary_packet.get('claims',[])}
    work_retrieval=primary_packet.get('operational_work_retrieval')
    work_ranks={lane['work']:{cid:i for i,cid in enumerate(lane['ranked_ids'])}
        for lane in (work_retrieval or {}).get('lanes',[])}
    rows=[x['row'] for x in catalog['rows']];sources=[];atoms=[];selections=[];excluded=[];comparisons=[];supplements=[]
    def cite(row):
        key=(row.get('evidence_id'),row.get('source_version_id'),row['source_statement'])
        found=next((s for s in sources if s['identity']==list(key)),None)
        if found:
            # The stage lookup may cite this exact excerpt before the work
            # lookup brings its applicability metadata. Deduplication must
            # not erase the latter's conditions or source identity.
            for target,field in [('conditions','preconditions_json'),('restrictions','restrictions_json')]:
                for value in obj(row.get(field),[]):
                    if value not in found[target]:found[target].append(value)
            if found['source_id'] is None and row.get('source_id'):found['source_id']=row['source_id']
            return found['citation']
        locator=obj(row.get('source_locator_json') or row.get('locator'),{})
        page=locator.get('page_physical') if isinstance(locator,dict) else None
        pages=list(dict.fromkeys(p for p in (page if isinstance(page,list) else [page]) if type(p) is int and p>0))
        page_label=', '.join(map(str,pages))
        url=row.get('source_url') or '';url+=('#page='+str(pages[0])) if pages and '#' not in url else ''
        s=dict(identity=list(key),citation=len(sources)+1,source_id=row.get('source_id'),
            source_version_id=row.get('source_version_id'),evidence_id=row.get('evidence_id'),
            title=('Tài liệu kỹ thuật trồng rau — trích trang '+page_label if pages and 'sonnmt.hungyen.gov.vn' in url else
                   row.get('source_title') or row.get('source_card_title') or 'Tài liệu nông nghiệp'),
            url=url,quote=row['source_statement'],quote_sha256=__import__('hashlib').sha256(row['source_statement'].encode()).hexdigest(),
            conditions=obj(row.get('preconditions_json'),[]),restrictions=obj(row.get('restrictions_json'),[]))
        sources.append(s);return s['citation']
    def atom(kind,text,ids=(),*,role=None):
        n='A'+str(len(atoms)+1);entry=dict(id=n,kind=kind,text=text,citations=list(dict.fromkeys(ids)))
        if role:entry['presentation_role']=role
        atoms.append(entry);return n
    joint_relations=[r for r in catalog.get('work_relations',[]) if request.crop in r['crops']
        and set(r['requires_works']).issubset(works) and r['material']==material]
    planting_method=request.planting_method or ('transplant' if request.age_basis=='DAT' else None)
    atom('WEATHER_OPENING',weather['narrative'])
    rainy=[]
    for p in sorted(weather['checked_hourly']['intervals'],key=lambda p:_time(p['start'])):
        if p['rain_mm']<=0:continue
        if rainy and _time(rainy[-1]['end'])==_time(p['start']):rainy[-1]['end']=p['end'];rainy[-1]['mm']+=Decimal(str(p['rain_mm']))
        else:rainy.append(dict(start=p['start'],end=p['end'],mm=Decimal(str(p['rain_mm']))))
    def span(p):
        a,b=map(_time,[p['start'],p['end']]);fmt='%H:%M' if (right-left)<=timedelta(days=1) and a.astimezone(LOCAL).date()==b.astimezone(LOCAL).date() else '%H:%M %d/%m'
        return a.astimezone(LOCAL).strftime(fmt)+'–'+b.astimezone(LOCAL).strftime(fmt)
    if rainy and len(rainy)<=6:atom('WEATHER','Mưa dự báo: '+'; '.join(span(p)+': '+_display(p['mm'])+' mm' for p in rainy)+'.')
    elif not rainy:atom('WEATHER','Các giờ có dữ liệu trong khoảng hỏi không có lượng mưa dự báo.')
    from .weather_reference import _reference_band,explain_rain_amount
    hours=Decimal(str((right-left).total_seconds()))/3600
    rain_ref=catalog.get('weather_reference')
    magnitude=None
    rain_outlook=None
    if rain_ref and weather['exact_requested_rain_coverage']:
        total=sum((Decimal(str(p['rain_mm'])) for p in weather['checked_hourly']['intervals']),Decimal(0))
        bands=[b for b in rain_ref['reference_tables']['rain'] if Decimal(str(b['period_hours']))==hours]
        classification=_reference_band(total,bands,rain_ref) if total>0 else None
        if classification:
            public=catalog.get('rain_public_source');url=public.get('url') if isinstance(public,dict) else public
            atom('WEATHER',explain_rain_amount(dict(duration_hours=str(hours),total_mm=str(total),complete=True,
                blockers=[],classification=classification),rain_ref,source_url=url))
    if rain_ref and hours>48:
        from .weather_reference import hourly_rain_outlook
        rain_outlook=hourly_rain_outlook(weather,rain_ref)
        if rain_outlook:
            peak=rain_outlook['peak_window'];a,b=(_time(peak[k]).astimezone(LOCAL).strftime('%H:%M %d/%m') for k in ('start','end'))
            atom('WEATHER','Cao nhất trong các khung 24 giờ có đủ dự báo: '+_display(peak['total_mm'])+
                ' mm ('+a+'–'+b+'). '+explain_rain_amount(peak,rain_ref))
    if rain_ref:
        from .weather_reference import hourly_magnitude_descriptions
        magnitude=hourly_magnitude_descriptions(weather,rain_ref)
        for key in ('temperature','wind'):
            # Keep the rain classification beside its amount; preserve the
            # quoted NOAA source for spray where its short table covers all.
            if (key=='wind' and 'SPRAY' in works and material in {'pesticide','foliar_fertilizer'}
                    and magnitude[key] and not magnitude[key]['unclassified_sample_count']
                    and Decimal(magnitude[key]['max'])<=Decimal('5.4')):continue
            if magnitude[key] and magnitude[key]['text']:
                atom('WEATHER',magnitude[key]['text'],role=(
                    'weather_wind' if key=='wind' else
                    'weather_heat'))
    from .weather_reference import hourly_sky_descriptions
    sky=hourly_sky_descriptions(weather,catalog['sky_reference']) if catalog.get('sky_reference') else None
    if sky and sky['text']:
        s=sky['source']
        n=cite(dict(source_statement=s['quote'],source_url=s['url'],source_title=s['title'],
            evidence_id=s['quote_sha256'],source_version_id=s['quote_sha256']))
        atom('WEATHER',sky['text'],[n],role='weather_sky')
        if sky.get('physical_meaning'):
            meaning=sky['physical_meaning'];s=meaning['source']
            n=cite(dict(source_statement=s['quote'],source_url=s['url'],source_title=s['title'],
                evidence_id=s['quote_sha256'],source_version_id=s['quote_sha256']))
            atom('WEATHER',meaning['text'],[n],role='weather_solar_effect')
    zeros=weather['checked_hourly'].get('zero_rain_windows',[])
    # Bounds come from provider hours, never from a six-hour disaggregation.
    if zeros and set(works)&{'IRRIGATION','FERTILIZATION','SPRAY','SOWING','TRANSPLANTING','HARVEST'}:
        atom('WEATHER_CANDIDATES',('Một số giờ dự báo không mưa: ' if len(zeros)>6 else 'Giờ dự báo không mưa: ')+
            '; '.join(span(p) for p in zeros[:6])+'. Lá hoặc đất vẫn có thể còn ướt.',role='forecast_dry_overview')
    basis={'DAS':'sau gieo','DAT':'sau cấy','DAC':'sau cắt'}.get(request.age_basis,'theo mốc bạn nhập')
    age_atom=None
    if age is not None and 'SOWING' not in works:
        age_atom=atom('CROP_CONTEXT','Vào thời gian bạn hỏi, cây '+NAMES.get(request.crop,request.crop)+' được '+str(age)+(('–'+str(age_end)) if age_end!=age else '')+' ngày '+basis+'.')
    stage_updates={'crop_age_days':age}
    if (request.growth_stage or '').strip().upper()=='LEAF_DEVELOPMENT':stage_updates['growth_stage']='VEGETATIVE_GROWTH'
    # DAT explicitly names transplanting as the date origin. Do not infer a
    # transplant date from a DAS nursery schedule or alter work inputs.
    if request.age_basis=='DAT' and request.planting_method is None:stage_updates['planting_method']='transplant'
    # A planned transplant identifies the nursery protocol to consult. This
    # does not assert a past transplant or change DAS into DAT. Preserve an
    # explicitly supplied method rather than silently overriding the farmer.
    planned_transplant_reference=(request.age_basis=='DAS' and 'TRANSPLANTING' in works
        and request.planting_method is None)
    if planned_transplant_reference:stage_updates['planting_method']='transplant'
    stage_request=request.model_copy(update=stage_updates)
    from .canonical_reference import reference_stage_context
    stage=reference_stage_context(stage_request,catalog.get('stages',[])) if catalog.get('stages') and not prospective_sowing else None
    stage_end=reference_stage_context(stage_request.model_copy(update={'crop_age_days':age_end}),catalog['stages']) if stage else None
    from .weather_reference import select_stage_environment_references
    stage_selection=select_stage_environment_references(request,stage,stage_end,catalog.get('stage_environment_references',[]))
    if prospective_sowing:
        stage_selection.update(selected=[],excluded=[dict(profile_id=p['id'],reason='NOT_YET_SOWN')
            for p in catalog.get('stage_environment_references',[])],stage_code=None,binding=None)
    if stage and stage['status']=='RESOLVED':
        stage_ids=[]
        for s in stage.get('citations',[]):
            stage_ids.append(cite(dict(source_statement=s['source_excerpt'],source_url=s['source_url'],
                source_title=s['source_title'],source_locator_json=s.get('locator'),
                evidence_id=s['evidence_id'],source_version_id=s['source_version_id'])))
        stage_name={'SEEDLING':'cây con','VEGETATIVE_GROWTH':'phát triển thân lá','GERMINATION':'nảy mầm',
            'HARVEST':'thu hoạch','REGROWTH':'tái sinh sau cắt'}.get(stage.get('stage_code'))
        if stage_ids and stage_name:
            atom('CROP_CONTEXT',(' '.join(stage['source_contexts']) if stage.get('source_contexts') else
                'Theo mốc tuổi trong tài liệu, cây có thể đang ở giai đoạn '+stage_name+'.'),[*stage_ids])
    # Existing accepted general source ranges; never relabel as stage-specific.
    scoped=[]
    for binding in stage_selection['selected']:
        p=binding['profile'];s=p['source'];url=s['url']+('#page='+str(s['page']) if s.get('page') and '#' not in s['url'] else '')
        scoped.append(dict(crop=p['crop'],metric=p['metric'],lower=p['lower'],upper=p['upper'],url=url,quote=s['quote'],
            parent_comparison_sha256=s['quote_sha256'],scope=p['scope'],profile_id=p['id'],source_title=s['title'],
            source_version_id=s['document_sha256'],conditions=p['conditions'],restrictions=p['restrictions'],
            source_unit=p['source_unit'],stage=p['stage'],binding=binding['binding'],stage_fact_ids=binding['stage_fact_ids']))
    preferred={p['metric'] for p in scoped}
    stage_selection['general_fallbacks_retained_in_trace']=[r for r in catalog['references'] if r['crop']==request.crop and r['metric'] in preferred]
    reference_citations=[];crop_meanings=[]
    for ref in [*[r for r in catalog['references'] if r['metric'] not in preferred or r['crop']!=request.crop],*scoped]:
        if ref['crop']!=request.crop:continue
        key={'AIR_TEMPERATURE':'temperature_c','AIR_RH':'rh_percent'}.get(ref['metric'])
        values=[p[key] for p in weather['checked_hourly']['point_samples'] if key and p[key] is not None]
        if not values:continue
        lo,hi=map(Decimal,[ref['lower'],ref['upper']]);mx,mn=Decimal(str(max(values))),Decimal(str(min(values)))
        label='nhiệt độ không khí' if key=='temperature_c' else 'độ ẩm không khí';unit='°C' if key=='temperature_c' else '%'
        deltaunit='°C' if key=='temperature_c' else ' điểm phần trăm'
        differences=[]
        if mx>hi:differences.append('dự báo cao nhất '+_display(mx)+unit+', cao hơn mức '+_display(hi)+unit+' là '+_display(mx-hi)+deltaunit)
        if mn<lo:differences.append('dự báo thấp nhất '+_display(mn)+unit+', thấp hơn mức '+_display(lo)+unit+' là '+_display(lo-mn)+deltaunit)
        difference='; '.join(differences) or 'các giá trị dự báo đều nằm trong khoảng này'
        special=ref.get('scope') in {'STAGE_ENVIRONMENT_REFERENCE','PROTOCOL_GENERAL_INHERITED','CROP_GENERAL_LINKED_TO_STAGE'}
        comparisons.append(dict(reference=ref,sample_min=str(mn),sample_max=str(mx),lower=str(lo),upper=str(hi),
            above_upper=str(max(Decimal(0),mx-hi)),below_lower=str(max(Decimal(0),lo-mn)),
            meaning='STAGE_OR_PROTOCOL_REFERENCE_POSITION_NOT_STRESS_OR_PERMISSION' if special else 'GENERAL_REFERENCE_POSITION_NOT_STAGE_STRESS_OR_WATER_DEMAND'))
        n=cite(dict(source_statement=ref['quote'],source_url=ref['url'],source_title=ref.get('source_title') or 'Tham chiếu môi trường của cây',
            evidence_id=ref['parent_comparison_sha256'],source_version_id=ref.get('source_version_id') or ref['parent_comparison_sha256'],
            preconditions_json=ref.get('conditions'),restrictions_json=ref.get('restrictions')))
        reference_citations.append(n)
        from .weather_reference import crop_environment_meaning
        description=crop_environment_meaning(comparisons[-1])
        crop_meanings.append(dict(description,citation=n))
        judgment='Với '+NAMES.get(request.crop,request.crop)+', '+description['text']+'. '
        if special:
            from .lifecycle import STAGE_NAMES
            lead=('Một tài liệu khác nêu khoảng ' if ref['scope']=='CROP_GENERAL_LINKED_TO_STAGE' else
                'Nếu cây đang '+STAGE_NAMES[ref['stage']].lower()+', tài liệu nêu khoảng ' if ref['scope']=='STAGE_ENVIRONMENT_REFERENCE' else
                'Tài liệu mô tả mốc tuổi trên cũng nêu khoảng ')
            qualification=(' Khoảng này áp dụng chung cho cây, không được xác định riêng cho giai đoạn hiện tại.' if ref['scope']=='CROP_GENERAL_LINKED_TO_STAGE' else '')
            # Keep stage-specific judgments conditional on the same stage;
            # general/protocol ranges never silently become stage thresholds.
            if ref['scope']=='STAGE_ENVIRONMENT_REFERENCE':
                judgment='Nếu cây đang '+STAGE_NAMES[ref['stage']].lower()+', '+description['text']+'. '
                lead='Tài liệu nêu khoảng '
            atom('CROP_REFERENCE',judgment+lead+label+(' chung ' if ref['scope']=='PROTOCOL_GENERAL_INHERITED' else ' ')+
                _display(lo)+'–'+_display(hi)+unit+'; '+difference+'.'+qualification,[n])
        else:
            atom('CROP_REFERENCE',judgment+'Tham chiếu chung cho cây: '+label+' '+_display(lo)+'–'+_display(hi)+unit+'; '+difference+'.',[n])
    # Meteorological sampled-temperature meaning and crop-range comparison
    # answer different questions. Keep both, including below-first-threshold
    # wording, without declaring a daily heat class or sunlight severity.
    # The typed comparison keeps its limited meaning in the packet. Do not
    # append the same generic negative disclaimer to every farmer answer.
    # Source conditions and conditional actions below express the real limits.
    if 'SHADING' in works and not (sky and sky['radiation_peak']):
        daytime=[p for p in weather['checked_hourly']['intervals'] if p.get('incoming_shortwave_mean_w_m2') is not None and p['incoming_shortwave_mean_w_m2']>0]
        if daytime:
            peak=max(daytime,key=lambda p:p['incoming_shortwave_mean_w_m2'])
            atom('WEATHER_CANDIDATES','Bức xạ mặt trời trung bình cao nhất ở '+span(peak)+': '+
                _display(peak['incoming_shortwave_mean_w_m2'])+' W/m². Cần xem cùng nhiệt độ; riêng số này chưa cho biết lá sẽ bị cháy.')
    for work in works:
        work_planting_method=planting_method or ('transplant' if work=='TRANSPLANTING' else None)
        candidates=[]
        for row in rows:
            if row.get('crop_id') not in {None,request.crop}:continue
            typ=str(row.get('practice_type') or '').upper();tr=obj(row.get('trigger_conditions_json'))
            if work=='HARVEST' and str(row.get('variable') or '').startswith('harvest_age') and row.get('age_basis')=='DAS':typ='HARVEST_AGE'
            if typ not in TYPES[work]:continue
            reason=None
            if tr.get('material') and work=='SPRAY' and tr['material']!=material:reason='DIFFERENT_APPLICATION_MATERIAL'
            if tr.get('research_protocol_only'):reason='RESEARCH_PROTOCOL_NOT_GENERAL_GUIDANCE'
            if tr.get('event') in {'after_direct_sowing','after_sowing','nursery_sowing'} and work!='SOWING':reason='DIFFERENT_WORK_EVENT'
            if tr.get('event')=='after_transplanting' and work!='TRANSPLANTING':reason='DIFFERENT_WORK_EVENT'
            if tr.get('flood_observed') and not (request.field_observations and request.field_observations.flood_observed):reason='OBSERVED_FLOOD_NOT_ESTABLISHED'
            if row.get('production_system') in {'upland','aquatic','greenhouse','hydroponic'} and row['production_system']!=request.production_system:reason='DIFFERENT_SYSTEM'
            if row.get('production_goal') and row['production_goal']!=request.production_goal:reason='DIFFERENT_PRODUCTION_GOAL'
            if tr.get('planting_method') and work_planting_method and tr['planting_method']!=work_planting_method:reason='DIFFERENT_PLANTING_METHOD'
            low=next((v for v in (row.get('age_min_days'),tr.get('age_min_days'),tr.get('age_min')) if v is not None),None)
            high=next((v for v in (row.get('age_max_days'),tr.get('age_max_days'),tr.get('age_max')) if v is not None),None)
            source_basis=row.get('age_basis') or tr.get('age_basis')
            status=('NO_COMPARABLE_AGE_WINDOW' if low is None and high is None else
                'AGE_ORIGIN_UNKNOWN_OR_DIFFERENT' if source_basis!=request.age_basis or age is None else
                'BEFORE_SOURCE_WINDOW' if low is not None and age_end<low else
                'AFTER_SOURCE_WINDOW' if high is not None and age>high else
                'CROSSES_SOURCE_WINDOW' if (low is not None and age<low) or (high is not None and age_end>high) else 'WITHIN_SOURCE_WINDOW')
            if row.get('canonical_work_record'):
                from .work_dossier import _reference
                reference,problem=_reference(row['canonical_work_record'],request,{TASK[work]})
                if not reference:reason=reason or 'CANONICAL_WORK_SCOPE_REJECTED'
            elif not row.get('supplemental_reviewed'):
                rejection=scope_rejection(row,request,{TASK[work]})
                if rejection not in {None,'OTHER_WEATHER_HAZARD'}:reason=reason or rejection
            if reason:excluded.append(dict(work=work,row_id=row['view_row_id'],reason=reason));continue
            if tr.get('event')=='pre_harvest' and work=='FERTILIZATION':continue
            method_supported=not tr.get('planting_method') or tr['planting_method']==work_planting_method
            # Known crop-age evidence takes priority over an unanchored event
            # interval. A window outside the current age is still conditional,
            # never permission to feed early or repeat an application.
            comparable_age=status in {'WITHIN_SOURCE_WINDOW','BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','CROSSES_SOURCE_WINDOW'}
            distance=(max(0,(low if low is not None else age)-(age_end or 0),
                (age or 0)-(high if high is not None else age)) if comparable_age else 0)
            event_known=False
            if work=='FERTILIZATION' and tr.get('event')=='after_first_topdress':
                event_context=resolve_work_context(request,[dict(fact_id=row['view_row_id'],triggers=tr,source_event=tr['event'])],
                    reference_time=clock,start=left,end=right)['comparisons'][0]['event_comparison']
                event_known=bool(event_context and event_context['reported_date'] and event_context['status']!='EVENT_AFTER_CANDIDATE')
            post_cut=work=='FERTILIZATION' and tr.get('event') in {'after_cut_with_stump_retained','after_harvest'}
            event_support=(1 if cut_reported else -1) if post_cut else 0
            rank=(method_supported,event_support,event_known,status=='WITHIN_SOURCE_WINDOW',
                comparable_age if work=='FERTILIZATION' else status=='NO_COMPARABLE_AGE_WINDOW',
                -distance if work=='FERTILIZATION' else 0,
                not bool(tr.get('observed_condition') or tr.get('symptoms_required')),
                not bool(work=='FERTILIZATION' and tr.get('true_leaf_count')),not bool(tr.get('safety_check')),
                (-work_ranks[work].get(row['view_row_id'],1_000_000) if work in work_ranks else row['view_row_id'] in hybrid_ids),
                bool(row.get('source_url') and '.vn/' in row['source_url']),len(row.get('source_statement',''))<500)
            candidates.append((rank,row,status))
        candidates.sort(key=lambda x:x[0],reverse=True)
        chosen=candidates[0] if candidates else None
        selections.append(dict(work=work,selected_row_id=chosen[1]['view_row_id'] if chosen else None,
            age_relation=chosen[2] if chosen else None,candidates=[dict(row_id=r['view_row_id'],age_relation=a,rank=list(rank)) for rank,r,a in candidates],
            one_primary_protocol=True,action_authorized=False))
        if work=='SPRAY' and material=='unspecified':atom('RECOMMENDATION','Bạn định phun thuốc bảo vệ thực vật, phân bón lá hay nước? Cần xác định loại vật tư để đối chiếu đúng hướng dẫn.');continue
        if not chosen:
            atom('RECOMMENDATION',LABEL[work]+': có thể đối chiếu thời tiết ở trên; chưa có hướng dẫn đúng cây và công việc trong các nguồn đã kiểm để khẳng định thao tác.');continue
        _,row,status=chosen;tr=obj(row.get('trigger_conditions_json'));n=cite(row)
        from .farmer_answer import farmer_terms
        action=farmer_terms(_reviewed_work_action(row) or vietnamese_statement(row) or row.get('action') or row['source_statement'])
        # A reviewed shade instruction can carry a separate planting-method
        # aside. Keep its complete source quote, but not that unrelated aside
        # in a shade-only answer. Other shade instructions stay untouched.
        if work=='SHADING':
            action=action.replace(' Có thể gieo trực tiếp hoặc dùng cây giống; rễ cọc dài khiến việc cấy khó khăn.','')
        if work=='FERTILIZATION' and tr.get('event') in {'after_cut_with_stump_retained','after_harvest'}:
            action='Nếu đã thu/cắt và giữ gốc để lấy lứa tiếp theo: '+action[:1].lower()+action[1:]
        if tr.get('planting_method') and work_planting_method is None:
            method_label={'transplant':'cấy cây con','direct_sowing':'gieo trực tiếp','cutting':'trồng bằng cành'}.get(tr['planting_method'],tr['planting_method'])
            action='Nếu cây được trồng theo cách '+method_label+', '+action[:1].lower()+action[1:]
        quantified_fertilizer_window=(work=='FERTILIZATION' and status in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','CROSSES_SOURCE_WINDOW'}
            and any(v is not None for v in (row.get('age_min_days'),tr.get('age_min_days'),tr.get('age_min')))
            and any(v is not None for v in (row.get('age_max_days'),tr.get('age_max_days'),tr.get('age_max'))))
        if status in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','CROSSES_SOURCE_WINDOW','AGE_ORIGIN_UNKNOWN_OR_DIFFERENT'} and not quantified_fertilizer_window:
            action=('Mốc tuổi của nguồn này '+('chưa tới' if status=='BEFORE_SOURCE_WINDOW' else 'đã qua' if status=='AFTER_SOURCE_WINDOW' else 'chưa khớp hoàn toàn')+
                ' so với tuổi cây trong khoảng hỏi. Không áp lịch này thành một đợt công việc mới. '+action)
        lead={'IRRIGATION':'Có thể cân nhắc tưới bổ sung ngoài giờ mưa khi cây cần nước; tính đến lượng mưa để tránh tưới thừa.',
            'DRAINAGE':'Nên kiểm tra và giữ thông đường thoát nước trước giờ mưa; chưa có cơ sở nói ruộng sẽ bị úng chỉ từ dự báo.',
            'FERTILIZATION':'Có thể cân nhắc tưới phân ngoài giờ dự báo mưa nếu đã đến lần bón; không tưới trong lúc mưa để hạn chế phân bị cuốn trôi.',
            'SPRAY':'Có thể xem xét phun trong giờ dự báo không mưa; chỉ thực hiện khi đáp ứng thời gian tránh mưa và các điều kiện trên nhãn.',
            'SOWING':'Có thể chuẩn bị gieo theo hướng dẫn của tài liệu; chọn giờ thực hiện dựa trên các khung dự báo không mưa bên dưới.',
            'TRANSPLANTING':'Có thể cân nhắc cấy nếu cây đã đến tuổi và đủ khỏe theo hướng dẫn trong tài liệu.',
            'HARVEST':'Nếu cây đã đến lúc thu hoạch theo tài liệu và tình trạng thực tế, nên chọn giờ dự báo không mưa để thu.',
            'SHADING':'Dựa vào nhiệt độ và bức xạ dự báo, cân nhắc che cho cây theo hướng dẫn trong tài liệu.'}[work]
        if work=='TRANSPLANTING' and status=='WITHIN_SOURCE_WINDOW':
            low=next((v for v in (row.get('age_min_days'),tr.get('age_min_days'),tr.get('age_min')) if v is not None),None)
            high=next((v for v in (row.get('age_max_days'),tr.get('age_max_days'),tr.get('age_max')) if v is not None),None)
            if low is not None and high is not None:
                lead=('Về tuổi, cây '+NAMES.get(request.crop,request.crop)+' '+str(age)+(('–'+str(age_end)) if age_end!=age else '')+' ngày '+basis+
                    ' đã nằm trong khoảng '+str(low)+'–'+str(high)+' ngày của hướng dẫn cấy; có thể cân nhắc cấy nếu cây con đủ khỏe.')
                # The age window is now stated in the answer to the question.
                # Keep the source's morphology/health check without restating
                # its age introduction. The original quote remains unchanged.
                action=re.sub(r'^Ở mốc [^,]+, kiểm tra ', 'Kiểm tra ',action)
        support=[n]
        # A method passage need not also contain its weather-risk premise.
        # Keep the chosen protocol and add only a separately reviewed,
        # crop/system/goal-compatible source; never let a risk replace it.
        sowing_risk=next((rule for rule in catalog.get('predicates',[])
            if work=='SOWING' and rule.get('predicate')=='WATERLOGGING_SUSCEPTIBILITY'
            and rule.get('source_role')=='WORK_RISK_PREMISE' and request.crop in rule.get('crops',[])
            and request.production_system==rule.get('production_system')
            and request.production_goal==rule.get('production_goal')),None)
        if sowing_risk:
            proof=sowing_risk['source_proof']
            support.append(cite(dict(source_statement=sowing_risk['source_statement'],
                source_url=sowing_risk['source_url'],source_title=sowing_risk['source_title'],
                source_id=sowing_risk['rule_id'],source_version_id=proof['document_sha256'],
                source_locator_json={'page_physical':proof.get('page')},
                evidence_id=proof['quote_sha256'],preconditions_json=sowing_risk['conditions'],
                restrictions_json=sowing_risk['restrictions'])))
        sowing_drainage_premise=(work=='SOWING' and any(
            rule.get('predicate')=='WATERLOGGING_SUSCEPTIBILITY' and request.crop in rule.get('crops',[])
            and rule['source_statement']==row['source_statement'] for rule in catalog.get('predicates',[]))) or bool(sowing_risk)
        if sowing_drainage_premise:
            lead='Có thể cân nhắc chuẩn bị gieo; lưu ý thoát nước vì dự báo mưa chưa cho biết ruộng sẽ bị úng.'
        if sowing_risk:
            lead='Có thể cân nhắc gieo trong các khung dự báo không mưa; chuẩn bị đường thoát nước để tránh nước đọng trên luống.'
        elif work=='SOWING' and not zeros:
            lead='Có thể chuẩn bị vật tư và tham khảo cách gieo trong tài liệu; hiện chưa có khung giờ dự báo không mưa để bố trí gieo.'
        if sowing_drainage_premise and rain_outlook:
            peak=rain_outlook['peak_window'];heavy=peak['classification']['label'] in {'Mưa to','Mưa rất to'}
            lead=('Có khung 24 giờ đạt mức mưa to trong khoảng hỏi; tránh bố trí gieo trùng khung này và chuẩn bị đường thoát nước theo nguồn.' if heavy else
                'Các khung 24 giờ đủ dữ liệu chưa đạt mức mưa to. Có thể cân nhắc chuẩn bị gieo, nhưng vẫn cần đường thoát nước; lượng mưa này không bảo đảm ruộng sẽ không bị úng.')
            if not rain_outlook['exact_requested_rain_coverage']:
                lead+=' Nhận xét mưa này chỉ áp dụng cho các khung đủ dự báo; phần thời gian thiếu chưa được đánh giá để chốt lịch cho cả khoảng hỏi.'
        # Work-weather effects must have their own source; the selected age
        # passage alone cannot establish wash-off or a spraying prohibition.
        guidance=[r for r in rows if r.get('supplemental_reviewed') and r.get('crop_id')==request.crop
            and {work,TASK[work]}.intersection(obj(r.get('source_scope_json')).get('operation_tasks',[]))
            and obj(r.get('trigger_conditions_json')).get('phase')=='WEATHER_SELECTION'
            and (work!='SPRAY' or obj(r.get('trigger_conditions_json')).get('material')==material)]
        for r in guidance[:1]:
            support.append(cite(r))
        if not zeros and rainy and work in {'FERTILIZATION','SPRAY','HARVEST'}:
            lead='Chưa nên '+LABEL[work].lower()+' trong các giờ dự báo mưa; hiện chưa có giờ dự báo không mưa để chọn thay thế.'
        if status not in {'WITHIN_SOURCE_WINDOW','NO_COMPARABLE_AGE_WINDOW'}:lead=LABEL[work]+': cần cân nhắc lại mốc công việc của quy trình này.'
        if work=='FERTILIZATION' and status in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','CROSSES_SOURCE_WINDOW'}:
            low=next((v for v in (row.get('age_min_days'),tr.get('age_min_days'),tr.get('age_min')) if v is not None),None)
            high=next((v for v in (row.get('age_max_days'),tr.get('age_max_days'),tr.get('age_max')) if v is not None),None)
            if low is not None and high is not None:
                if status=='CROSSES_SOURCE_WINDOW':
                    lead=('Trong khoảng hỏi, cây từ '+str(age)+' đến '+str(age_end)+' ngày '+basis+
                        ', chỉ một phần khớp mốc bón '+str(low)+'–'+str(high)+' ngày của quy trình này; không coi cả khoảng đã đến mốc bón.')
                else:
                    lead=('Cây '+str(age)+' ngày '+basis+' '+('chưa tới' if status=='BEFORE_SOURCE_WINDOW' else 'đã qua')+
                        ' mốc bón '+str(low)+'–'+str(high)+' ngày '+basis+' của quy trình này; '+
                        ('không cần bón sớm chỉ để tranh giờ ráo.' if status=='BEFORE_SOURCE_WINDOW' else 'không tự bón bù hoặc tăng liều.'))
                # A missed window belongs to the selected operation, not to
                # every fertilizer application for this crop. In particular,
                # a second-topdress date cannot decide whether a first dose
                # was missed when the farmer has not supplied that history.
                phase={'topdress_1':'bón thúc lần một','topdress_2':'bón thúc lần hai'}.get(tr.get('fertilizer_phase'))
                if phase:lead='Riêng '+phase+' trong nguồn: '+lead[0].lower()+lead[1:]
                # The proposal already states this exact source age window.
                # Retain the remaining history/harvest checks of the source.
                action=re.sub(r'^Đối chiếu tuổi [^,]+, lần bón trước',
                    'Kiểm tra lần bón trước',action)
        if work=='FERTILIZATION' and not guidance and status in {'WITHIN_SOURCE_WINDOW','NO_COMPARABLE_AGE_WINDOW'}:
            lead='Trước khi tưới phân, kiểm tra cây đã đến lần bón trong tài liệu chưa; có giờ không mưa chưa có nghĩa là đã đến lúc bón.'
        context=resolve_work_context(request,[dict(fact_id=row['view_row_id'],triggers=tr,source_event=tr.get('event'))],
            reference_time=clock,start=left,end=right)
        if work=='SPRAY' and material=='pesticide' and context.get('reported_harvest_date'):
            lead=('Chưa nên chốt phun trước khi đối chiếu thời gian cách ly trên nhãn: bạn dự kiến thu ngày '+
                _time(context['reported_harvest_date']+'T00:00:00+07:00').strftime('%d/%m')+', cách ngày định phun '+
                str(context['days_to_reported_harvest_start'])+' ngày theo lịch. Thời tiết thuận lợi không thay thế yêu cầu cách ly.')
            label_rows=[r for r in rows if r.get('crop_id')==request.crop and r.get('practice_type')=='PRODUCT_LABEL_DEPENDENCY'
                and obj(r.get('trigger_conditions_json')).get('material')=='pesticide']
            support+=[cite(r) for r in label_rows[:1]]
        if work=='FERTILIZATION' and context.get('days_to_reported_harvest_start') is not None:
            limits=[r for r in rows if r.get('crop_id')==request.crop and r.get('source_version_id')==row.get('source_version_id')
                and isinstance(obj(r.get('trigger_conditions_json')).get('days_to_harvest'),int)]
            if limits and context['days_to_reported_harvest_start']<=obj(limits[0]['trigger_conditions_json'])['days_to_harvest']:
                lead='Theo ngày thu đã nhập, đã vào mốc ngừng đạm của quy trình này; chưa nên tưới thêm phân đạm dù có giờ dự báo không mưa.'
                support.append(cite(limits[0]))
        for r in guidance[:1]:
            # The wash-off explanation is already carried by this proposal
            # and cites the same source. Keep it when the proposal instead
            # explains an age/cutoff mismatch; do not lose that source fact.
            covered=(work=='FERTILIZATION' and 'phân bị cuốn trôi' in lead and
                'cuốn trôi' in (r.get('action') or r['source_statement']))
            if work!='SPRAY' and not covered:
                explanation=r.get('action') or r['source_statement']
                if work=='IRRIGATION' and 'tránh tưới thừa' in lead:
                    explanation=explanation.replace('; tránh tưới quá nhiều.','.')
                atom('WEATHER_REASON',explanation,[cite(r)],
                    role='weather_mechanism' if work=='FERTILIZATION' and
                    obj(r.get('trigger_conditions_json')).get('reasoning_predicate')=='FERTILIZER_RAIN_LOSS_INFORMATION' else None)
        if work=='DRAINAGE':
            # Use the selected source's actual instruction once, including
            # its timing/conditions. A response to observed ponding must not
            # be moved to "before rain" by a generic presentation prefix.
            lead=action
        atom('RECOMMENDATION',lead,list(dict.fromkeys(support)))
        if work=='HARVEST' and row.get('age_min_days') is not None and row.get('age_max_days') is not None:
            action=('Tài liệu nêu thu hoạch ở '+str(row['age_min_days'])+'–'+str(row['age_max_days'])+' ngày sau gieo; cây được '+str(age)+
                ' ngày vào thời gian bạn hỏi. Vẫn cần kiểm tra cây thực tế đã đến lúc thu chưa; không thu non chỉ để tránh mưa.')
        if work!='DRAINAGE':atom('SOURCE_GUIDANCE',action,[n])
        if work=='HARVEST':
            handling=[r for r in rows if r.get('crop_id')==request.crop and r.get('source_version_id')==row.get('source_version_id')
                and str(r.get('practice_type') or '').upper()=='HARVEST'
                and obj(r.get('trigger_conditions_json')).get('event')=='planned_leaf_harvest'
                and r['view_row_id']!=row['view_row_id'] and scope_rejection(r,request,{'HARVEST'}) is None]
            for r in handling[:1]:atom('AFTERCARE',vietnamese_statement(r) or r.get('action') or r['source_statement'],[cite(r)])
        if work in {'FERTILIZATION','SPRAY'} and age is not None:
            # A same-document crop-age reference is useful without making it
            # the farm's actual harvest plan or a pesticide PHI.
            harvest_refs=[r for r in rows if r.get('crop_id')==request.crop and r.get('source_version_id')==row.get('source_version_id')
                and str(r.get('variable') or '').startswith('harvest_age') and r.get('age_basis')=='DAS'
                and r.get('age_min_days') is not None and r.get('age_max_days') is not None
                and scope_rejection(r,request,{'HARVEST'}) is None]
            if harvest_refs:
                hr=harvest_refs[0];a,b=hr['age_min_days'],hr['age_max_days']
                relation=('còn '+str(a-age)+' ngày mới tới tuổi thu sớm nhất trong tài liệu' if age<a else
                    'đang trong khoảng tuổi thu của tài liệu' if age<=b else 'đã qua khoảng tuổi thu của tài liệu')
                atom('CROP_CONTEXT','Cùng tài liệu nêu thu ở '+str(a)+'–'+str(b)+' ngày sau gieo; cây '+str(age)+' ngày '+relation+
                    '. Tuổi này không xác nhận ngày thu thực tế'+
                    (' và không thay thời gian phải chờ trước thu hoạch theo nhãn thuốc.' if work=='SPRAY' else '.'),[cite(hr)])
        # Match the same protocol when adding an age/harvest restriction. Do
        # not merge two different topdressing or true-leaf procedures.
        constraints=[r for r in rows if r.get('crop_id') in {None,request.crop} and (
            str(r.get('practice_type')).upper()=='PRODUCT_LABEL_DEPENDENCY' and obj(r.get('trigger_conditions_json')).get('material')==material and work=='SPRAY' or
            work=='FERTILIZATION' and r['view_row_id']!=row['view_row_id'] and r.get('source_version_id')==row.get('source_version_id') and
            (obj(r.get('trigger_conditions_json')).get('event')=='pre_harvest'
             or 'days_to_harvest' in obj(r.get('trigger_conditions_json'))))]
        for r in constraints[:1]:
            cutoff=obj(r.get('trigger_conditions_json')).get('days_to_harvest')
            text=('Quy trình này yêu cầu ngừng bón đạm ít nhất '+str(cutoff)+' ngày trước thu hoạch.' if isinstance(cutoff,int) else
                vietnamese_statement(r) or r.get('action') or r['source_statement'])
            if work=='FERTILIZATION' and isinstance(cutoff,int) and context.get('days_to_reported_harvest_start') is not None:
                days=context['days_to_reported_harvest_start']
                text+=' Theo kế hoạch thu đã nhập, còn '+str(days)+' ngày; '+('đã vào mốc cần ngừng đạm của quy trình này.' if days<=cutoff else 'chưa vào mốc ngừng đạm này.')
            atom('CONSTRAINT',text,[cite(r)])
        if tr.get('event')=='after_first_topdress':
            ctx=resolve_work_context(request,[dict(fact_id=row['view_row_id'],triggers=tr,source_event=tr['event'])],reference_time=clock,start=left,end=right)
            check=ctx['comparisons'][0]['event_comparison']
            detail=(' Lần một được ghi ngày '+check['reported_date']+', tới khoảng hỏi là '+str(check['elapsed_days_start'])+' ngày.'
                if check and check['reported_date'] else ' Bạn đã bón thúc lần thứ nhất ngày nào?')
            atom('DEPENDENCY','Mốc này tính từ lần bón thúc thứ nhất, không phải ngày sau gieo.'+detail,[n])
            selections[-1]['event_context']=ctx
        for extra in catalog['aftercare']:
            if extra['crop']==request.crop and extra['work']==work:atom('AFTERCARE',extra['display'],[cite(extra['row'])])
        # A bounded method/need-to-act reference supplements the chosen work;
        # it cannot introduce another calendar, dose or product permission.
        care_rows=[r for r in rows if r.get('practice_type')=='WORK_CARE'
            and r.get('crop_id')==request.crop and r.get('production_system')==request.production_system
            and r.get('production_goal')==request.production_goal
            and work in obj(r.get('source_scope_json')).get('operation_tasks',[])
            and obj(r.get('trigger_conditions_json')).get('phase')=='WORK_CARE'
            and (not obj(r.get('trigger_conditions_json')).get('material')
                 or obj(r['trigger_conditions_json'])['material']==material)]
        for r in care_rows[:1]:
            n=cite(r)
            if not any(a['text']==r['action'] for a in atoms):atom('AFTERCARE',r['action'],[n])
            supplements.append(dict(work=work,row_id=r['view_row_id'],citation=n,
                material=obj(r.get('trigger_conditions_json')).get('material'),
                meaning='WORK_METHOD_OR_NECESSITY_REFERENCE_NOT_CALENDAR_OR_PERMISSION'))
            if work=='SOWING' and r.get('supplemental_reviewed') and zeros and not rain_outlook:
                for a in atoms:
                    if a['kind']=='RECOMMENDATION' and a['text']=='Có thể cân nhắc chuẩn bị gieo; lưu ý thoát nước vì dự báo mưa chưa cho biết ruộng sẽ bị úng.':
                        original=deepcopy(a)
                        a['text']='Có thể cân nhắc gieo vào các giờ dự báo không mưa bên dưới nếu luống thoát nước tốt; thực hiện theo cách gieo trong tài liệu vì cây chịu úng kém.'
                        a['citations']=list(dict.fromkeys(a['citations']+[n]))
                        supplements[-1]['proposal_clarification']=dict(original_atom=original,
                            reason='MATCHING_REVIEWED_SOWING_METHOD_AND_SEPARATE_WATERLOGGING_PREMISE',
                            action_authorized=False)
                        break
    relations=catalog.get('environment_relations');environment=None
    if relations:
        from .weather_reference import hourly_work_environment_relations
        environment=hourly_work_environment_relations(weather,relations,works,material)
    adverse_spray={_time(p['at']) for p in (environment or {}).get('paired_temperature_rh',[]) if p['hot_dry_trigger']} if material=='pesticide' else set()
    # Compare all supported daylight hours before summarising tradeoffs.
    spray_windows=None;spray_presentation_edits=[];spray_overview_ids=set()
    if 'SPRAY' in works and material!='unspecified':
        from .work_feasibility import compare_hourly_spray_options
        spray_windows=compare_hourly_spray_options(weather,excluded_instants=[t.isoformat() for t in adverse_spray])
        candidates=spray_windows['candidates']
        from .work_feasibility import summarize_hourly_spray_choices
        summary=summarize_hourly_spray_choices(spray_windows)
        spray_windows['presentation']=summary
        shown=[c for c in candidates if c['start'] in summary['shown_starts']]
        shown.sort(key=lambda c:_time(c['start']))
        choice_reason=None;comparison_preference=None
        if shown:
            lines=[]
            if works==['SPRAY']:
                # Raw dry windows can include night hours and omit the work's
                # duration/rainfast check. Show the checked work candidates
                # once; keep the complete weather overview in the audit.
                overviews=[a for a in atoms if a.get('presentation_role')=='forecast_dry_overview']
                for a in overviews:
                    spray_presentation_edits.append(dict(kind='DRY_OVERVIEW_REPLACED_BY_CHECKED_SPRAY_CHOICES',
                        original_atoms=[deepcopy(a)],retained_atom_id=None,
                        preserved_in='hourly_primary_weather.checked_hourly.zero_rain_windows'))
                # Defer deletion until all atoms have IDs. Removing an early
                # atom here would let len(atoms)-based IDs overwrite later
                # care instructions in the renderer's ID lookup.
                spray_overview_ids.update(a['id'] for a in overviews)
                lines.append('Giờ dự báo không mưa; lá có thể còn ướt.')
            elif 'IRRIGATION' in works:
                for a in atoms:
                    if a.get('presentation_role')=='forecast_dry_overview':
                        original=deepcopy(a)
                        a['text']='Về tưới nước: '+a['text'][0].lower()+a['text'][1:]
                        spray_presentation_edits.append(dict(kind='DRY_OVERVIEW_ASSIGNED_TO_IRRIGATION',
                            original_atoms=[original],retained_atom_id=a['id'],display=a['text']))
            for c in shown:
                v=c['weather']
                lines.append('• '+span(c)+': '+_display(v['temperature_c'])+'°C; ẩm '+_display(v['rh_percent'])+
                    '%; gió '+_display(v['wind_m_s'])+' m/s (giật '+_display(v['gust_m_s'])+'); bức xạ '+
                    _display(v['incoming_shortwave_mean_w_m2'])+' W/m²; còn '+_display(c['forecast_dry_hours_after_end'])+' giờ ráo sau khung.')
            # Each candidate already has a post-window dry lower bound. Bind
            # rain warnings to its own option, not one detached next-rain list
            # which could be mistaken for all afternoon options.
            tradeoff=summary['tradeoff']
            if tradeoff or len(shown)>1:
                first=next((c for c in shown if tradeoff and c['start']==tradeoff['earlier_start']),shown[0])
                last=next((c for c in shown if tradeoff and c['start']==tradeoff['later_start']),shown[-1])
                # If rain separates morning and afternoon options, compare one
                # representative from each contiguous dry window rather than
                # explaining only two adjacent morning hours. This is a
                # descriptive comparison, never a product suitability score.
                window_examples={}
                for c in shown:window_examples.setdefault(c['dry_window_start'],c)
                if len(window_examples)>1:
                    examples=list(window_examples.values())
                    first,last=examples[0],examples[-1]
                comparison_preference=_cooler_spray_comparison(first,last)
                spray_windows['presentation']['conditional_comparison_preference']=(dict(
                    start=comparison_preference['start'],end=comparison_preference['end'],
                    forecast_dry_hours_after_end=comparison_preference['forecast_dry_hours_after_end'],
                    basis='COMPARED_TEMPERATURE_WIND_GUST_RADIATION_AGREE',
                    product_compliance_checked=False,action_authorized=False)
                    if comparison_preference else None)
                reader_comparison=dict(earlier_start=first['start'],later_start=last['start'],
                    differences={k:str(Decimal(last['weather'][k])-Decimal(first['weather'][k]))
                        for k in ['temperature_c','rh_percent','wind_m_s','gust_m_s','incoming_shortwave_mean_w_m2']})
                spray_windows['presentation']['reader_comparison']=reader_comparison
                labels={'temperature_c':('mát hơn','nóng hơn','°C'),
                    'wind_m_s':('gió nhẹ hơn','gió mạnh hơn',None),
                    'gust_m_s':('gió giật nhẹ hơn','gió giật mạnh hơn',None),
                    'incoming_shortwave_mean_w_m2':('bức xạ thấp hơn','bức xạ cao hơn',None)}
                differences=[]
                for key,(lower,higher,unit) in labels.items():
                    delta=Decimal(reader_comparison['differences'][key])
                    if delta:
                        phrase=lower if delta<0 else higher
                        # Numeric values already appear once in each option;
                        # keep the crop-relevant temperature difference, express
                        # the other measured comparisons without repeating them.
                        if unit:phrase+=' '+_display(abs(delta))+unit
                        differences.append(phrase)
                if differences:
                    choice_reason=('So với '+span(first)+', khung '+span(last)+' '+', '.join(differences)+
                        '; cả hai còn '+_display(first['forecast_dry_hours_after_end'])+' giờ ráo sau phun.'
                        if last['forecast_dry_hours_after_end']==first['forecast_dry_hours_after_end'] else
                        'So với '+span(first)+', khung '+span(last)+' '+', '.join(differences)+
                        '; thời gian ráo sau phun còn '+_display(last['forecast_dry_hours_after_end'])+
                        ' giờ thay vì '+_display(first['forecast_dry_hours_after_end'])+' giờ.')
            immediate=[c for c in candidates if c['start'] in summary['immediate_rain_starts']]
            if immediate:
                lines.append('Khung '+', '.join(span(c) for c in immediate[:3])+
                    ' có mưa dự báo ngay khi kết thúc; nên tránh nếu sản phẩm cần thời gian không mưa sau phun.')
            lines.append('Hoàn thành phun trong khung; số giờ ráo tính từ cuối khung. Nhiệt độ, ẩm và gió ở cuối giờ; bức xạ là trung bình giờ.')
            if summary['omitted_positive_count']:
                lines.append('Danh sách hiển thị '+str(len(shown))+' trong '+str(summary['positive_coverage_count'])+
                    ' khung có dự báo ráo sau khung; không xếp các giờ còn lại là không phù hợp.')
            atom('WEATHER_CANDIDATES','\n\n'.join(lines))
        for a in atoms:
            if a['kind']=='RECOMMENDATION' and a['text'].startswith('Có thể xem xét phun trong giờ dự báo không mưa'):
                if shown:
                    original=deepcopy(a)
                    if comparison_preference:
                        a['text']=('Trong hai khung đang so, có thể chọn '+span(comparison_preference)+
                            ' nếu nhãn sản phẩm cho phép khoảng '+_display(comparison_preference['forecast_dry_hours_after_end'])+
                            ' giờ dự báo không mưa sau khi phun xong, đồng thời đáp ứng các điều kiện khác trên nhãn.'+
                            (' '+choice_reason if choice_reason else ''))
                    else:
                        a['text']=('Các khung '+', '.join(span(c) for c in _adjacent_window_groups(shown))+
                            ' có dự báo ráo sau khi làm để đối chiếu thời gian tránh mưa của sản phẩm. '+
                            'Khi chọn giờ phun, vẫn cần tránh nắng gắt, gió mạnh và đáp ứng điều kiện trên nhãn.'+
                            (' '+choice_reason if choice_reason else ''))
                    spray_presentation_edits.append(dict(kind='RAIN_ONLY_WINDOWS_NOT_SPRAY_PERMISSION',
                        original_atoms=[original],retained_atom_id=a['id'],display=a['text']))
                elif candidates and all(c['next_rain_start'] and Decimal(c['forecast_dry_hours_after_end'])==0 for c in candidates):
                    a['text']='Ngay sau các khung ban ngày đang xét đều có mưa dự báo. Chưa có khoảng ráo sau khung để đối chiếu yêu cầu tránh mưa của sản phẩm; không chọn chỉ vì lúc bắt đầu chưa mưa.'
    if len(works)>1:atom('CONSTRAINT',
        'Với các việc làm cùng nhau, vẫn cần kiểm tra nhãn để biết phải làm trước, sau và chờ bao lâu; không tự chọn khoảng chờ từ các hướng dẫn trên.' if joint_relations else
        'Các nguồn trên hướng dẫn từng công việc riêng; chưa xác nhận thứ tự hay khoảng chờ khi phối hợp các việc.')
    # Relations already reviewed in the evidence catalog must survive the
    # runtime composition boundary. A non-trigger never becomes permission.
    if relations:
        environment['applied']=[]
        source_map={s['id']:s for s in relations['sources']}
        def relation_cite(source_id):
            s=source_map[source_id]
            title={'fao56':'FAO56 — Các yếu tố ảnh hưởng đến bốc thoát hơi',
                'spray_drift':'Health Canada — Hạn chế trôi dạt khi phun',
                'wind_scale':'NOAA — Bảng tốc độ gió',
                'seedling_care':'Khuyến nông Đà Nẵng — Chăm sóc rau ăn lá'}[source_id]
            return cite(dict(source_statement=' '.join(a['quote'] for a in s['anchors']),source_url=s['url'],
                source_title=title,source_id=source_id,
                source_version_id=s['snapshot_sha256'],evidence_id=digest(s['anchors']),
                restrictions_json=['Hướng dẫn tham chiếu; không thay nhãn sản phẩm hoặc quy trình canh tác tại ruộng.']))
        if 'SPRAY' in works and material=='pesticide':
            fired=[p for p in environment['paired_temperature_rh'] if p['hot_dry_trigger']]
            if fired:
                ref=relations['spray_evaporation'];n=relation_cite(ref['source_id'])
                times=', '.join(_time(p['at']).astimezone(LOCAL).strftime('%H:%M %d/%m') for p in fired[:4])
                atom('WEATHER_REASON','Tại '+times+(' và các mốc khác' if len(fired)>4 else '')+
                    ', nhiệt độ trên '+_display(ref['temperature_above_c'])+'°C đồng thời độ ẩm dưới '+
                    _display(ref['rh_below_percent'])+'%: tổ hợp này làm giọt thuốc dễ bay hơi và trôi dạt hơn; nên tránh phun ở các mốc đó. '+
                    'Đây là hướng dẫn hạn chế trôi dạt, không phải giới hạn cho mọi sản phẩm.',[n])
                # Never present the same adverse instant as an opportunity.
                environment['excluded_spray_candidate_instants']=[p['at'] for p in fired]
                for a in atoms:
                    if a['kind']=='RECOMMENDATION' and a['text'].startswith('Có thể xem xét phun trong giờ dự báo không mưa'):
                        a['text']='Tránh các mốc nóng–khô nêu dưới đây khi phun thuốc; các giờ không mưa còn lại vẫn phải đối chiếu nhãn sản phẩm.'
                        a['citations']=list(dict.fromkeys([*a['citations'],n]))
                environment['applied'].append('SAME_INSTANT_T_RH_PESTICIDE_DRIFT')
        if ('SPRAY' in works and material in {'pesticide','foliar_fertilizer'} and
                (not magnitude or magnitude['wind'] and Decimal(magnitude['wind']['max'])<=Decimal('5.4'))):
            wind=environment['wind_magnitude_analogies']
            if wind and all(p['numerical_reference_code'] is not None for p in wind):
                lo=min(Decimal(p['km_h']) for p in wind);hi=max(Decimal(p['km_h']) for p in wind)
                codes=sorted({p['numerical_reference_code'] for p in wind})
                labels={b['code']:b['label'] for b in relations['wind_analogy']['bands']}
                description=labels[min(codes)]+((' đến '+labels[max(codes)]) if min(codes)!=max(codes) else '')
                atom('WEATHER','Về tốc độ, gió tương ứng '+description+' ('+_display(lo)+'–'+_display(hi)+
                    ' km/h); gió giật xét riêng. Khi phun, kiểm tra gió tại ruộng và hướng dẫn trên nhãn của đúng sản phẩm.',
                    [relation_cite(relations['wind_analogy']['source_id'])],role='weather_wind')
                environment['applied'].append('WIND_MAGNITUDE_NOT_PRODUCT_PERMISSION')
        if 'IRRIGATION' in works and environment['paired_temperature_rh']:
            atom('WEATHER_REASON','Nhiệt độ, độ ẩm không khí, gió và bức xạ cùng ảnh hưởng đến sự bốc hơi nước; cần xem cùng lượng mưa khi giữ nước cho cây.',
                [relation_cite(relations['water_balance']['source_id'])],role='weather_mechanism')
            environment['applied'].append('JOINT_WEATHER_NOT_IRRIGATION_DOSE')
            care=relations.get('conditional_water_care')
            warm=[c for c in comparisons if c['reference']['metric']=='AIR_TEMPERATURE' and Decimal(c['above_upper'])>0]
            if care and warm and 'IRRIGATION' in care['works']:
                s=source_map[care['source_id']]
                n=cite(dict(source_statement=' '.join(a['quote'] for a in s['anchors']),source_url=s['url'],
                    source_title=s['title'],source_id=s['id'],source_version_id=s['snapshot_sha256'],
                    evidence_id=digest(s['anchors']),preconditions_json=care['conditions'],restrictions_json=care['restrictions']))
                # Exceeding a crop reference makes this care advice relevant;
                # it does not diagnose drought or compute an irrigation dose.
                for a in atoms:
                    if a['kind']=='RECOMMENDATION' and a['text'].startswith('Có thể cân nhắc tưới bổ sung'):
                        a['text']=(care['display']+' Có lúc nhiệt độ dự báo cao hơn khoảng sinh trưởng trong tài liệu, nên chú ý giữ đủ nước; '+
                            'tính đến lượng mưa dự báo để tránh tưới thừa.')
                        a['citations']=list(dict.fromkeys([*a['citations'],n]))
                        break
                else:atom('SOURCE_GUIDANCE',care['display'],[n])
                environment['conditional_water_care']=dict(source_id=s['id'],
                    trigger='ABOVE_CROP_REFERENCE_INFORMATION_RELEVANCE_ONLY',
                    comparisons=[digest(c) for c in warm],drought_observed=False,
                    irrigation_dose=None,conditional_only=True)
                environment['applied'].append('WARM_CROP_REFERENCE_CONDITIONAL_WATER_CARE')
        care=relations.get('new_transplant_heat_care')
        if care and 'TRANSPLANTING' in works and request.crop in care['crops']:
            atom('AFTERCARE','Nếu sau cấy gặp nắng nóng, dùng lưới che cho cây mới trồng để hạn chế héo theo hướng dẫn khuyến nông.',
                [relation_cite(care['source_id'])])
            environment['applied'].append('CONDITIONAL_POST_TRANSPLANT_HEAT_CARE')
        environment['packet_sha256']=digest({k:v for k,v in environment.items() if k!='packet_sha256'})
    for relation in joint_relations:
        s=relation['source']
        n=cite(dict(source_statement=s['quote'],source_url=s['url'],source_title=s['title'],
            source_id=relation['id'],source_version_id=s['document_sha256'],evidence_id=s['quote_sha256'],
            preconditions_json=relation['conditions'],restrictions_json=relation['restrictions']))
        atom('WORK_COMPATIBILITY',relation['display'],[n])
    shade_context=None;shade_presentation_edits=[]
    shade=(relations or {}).get('cilantro_leaf_heat_shade')
    if (shade and 'SHADING' in works and request.crop in shade['crops']
        and request.production_goal in (None,shade['production_goal'])
        and request.production_system in (None,shade['production_system'])):
        ref=shade['source_temperature']
        if ref['unit']!='degF' or ref['operator']!='ABOVE':raise ValueError('UNSUPPORTED_SHADE_REFERENCE_UNIT')
        threshold=(Decimal(str(ref['value']))-32)*5/9
        points=[p for p in weather['checked_hourly']['point_samples'] if p.get('temperature_c') is not None
            and left<=_time(p['valid_time'])<right]
        warm=[p for p in points if Decimal(str(p['temperature_c']))>threshold]
        shade_context=dict(source_temperature=ref,converted_temperature_c=str(threshold),
            matching_sample_times=[p['valid_time'] for p in warm],crop_damage_observed=False,
            sun_severity=None,shade_percentage=None,reference_only=True)
        if warm:
            ids=[]
            for key in ('temperature_source_id','shade_source_id'):
                s=next(s for s in relations['sources'] if s['id']==shade[key])
                ids.append(cite(dict(source_statement=' '.join(a['quote'] for a in s['anchors']),
                    source_url=s['url'],source_title=s['title'],source_id=s['id'],
                    source_version_id=s['snapshot_sha256'],evidence_id=digest(s['anchors']),
                    preconditions_json=shade['conditions'],restrictions_json=shade['restrictions'])))
            peak=max(Decimal(str(p['temperature_c'])) for p in warm)
            for a in atoms:
                if a['kind']=='RECOMMENDATION' and a['text'].startswith('Dựa vào nhiệt độ và bức xạ dự báo'):
                    old_proposal=deepcopy(a)
                    a['text']=(shade['display']+' Nhiệt độ dự báo cao nhất '+_display(peak)+
                        '°C; tài liệu OSU ghi ngò dễ lên ngồng khi nhiệt độ trên 80°F (khoảng 26,7°C).')
                    a['citations']=list(dict.fromkeys(a['citations']+ids))
                    # The existing warm-season shade guidance is already
                    # expressed in this sourced proposal; preserve its original
                    # unit and ownership in the same reversible edit ledger.
                    repeated=[g for g in atoms if g['kind']=='SOURCE_GUIDANCE' and
                        g['text']=='Nếu trồng ngò để lấy lá, nguồn gợi ý nơi mát hoặc có bóng râm một phần vào mùa nóng.']
                    for g in repeated:
                        shade_presentation_edits.append(dict(kind='SHADE_GUIDANCE_IN_SOURCED_PROPOSAL',
                            original_atoms=[old_proposal,deepcopy(g)],added_source_citations=ids,
                            retained_atom_id=a['id'],display=a['text']))
                        a['citations']=list(dict.fromkeys(a['citations']+g['citations']))
                    atoms=[g for g in atoms if g not in repeated]
                    break
    # A known crop/age already answered in a proposal need not be repeated in
    # a separate paragraph. Keep it for other work, uncertain windows and any
    # source-bound stage context; only the citation-free duplicate is removed.
    age_label=str(age)+(('–'+str(age_end)) if age_end!=age else '')+' ngày '+basis
    if age_atom and any(a['kind']=='RECOMMENDATION' and NAMES.get(request.crop,request.crop) in a['text']
            and age_label in a['text'] for a in atoms):
        atoms=[a for a in atoms if a['id']!=age_atom]
    atoms=[a for a in atoms if a['id'] not in spray_overview_ids]
    atoms,presentation_edits=_clarify_irrigation_atoms(atoms,works)
    atoms,harvest_edits=_clarify_harvest_atoms(atoms,works,NAMES.get(request.crop,request.crop or 'cây'))
    presentation_edits+=harvest_edits
    presentation_edits+=shade_presentation_edits+spray_presentation_edits
    atoms,decision_edits,decision_links=_connect_work_decisions(atoms,works,selections,weather,comparisons,catalog,sources)
    presentation_edits+=decision_edits
    atoms,candidate_reading_edits=_compact_spray_reading(atoms,spray_windows,span)
    presentation_edits+=candidate_reading_edits
    atoms,joint_edits=_compact_joint_work_atoms(atoms,works)
    presentation_edits+=joint_edits
    packet=dict(version='operational-work-answer-v1',question=request.question,crop=request.crop,works=works,material=material,
        age_start=age,age_end=age_end,age_basis=request.age_basis,weather_packet_sha256=weather['packet_sha256'],
        retrieval_trace=primary_packet.get('primary_hybrid_trace'),catalog_sha256=digest(catalog),atoms=atoms,sources=sources,
        selections=selections,excluded=excluded,work_decision_links=decision_links,
        stage_context=stage,stage_context_end=stage_end,stage_environment_selection=stage_selection,
        presentation_edits=presentation_edits,shade_context=shade_context,
        source_scope_presentations=[dict(citation=s['citation'],field=key,original=text,display=source_scope_display(text))
            for s in sources for key in ('conditions','restrictions') for text in s[key] if source_scope_display(text)!=text],
        work_supplementations=supplements,
        environment_comparisons=comparisons,environment_relations=environment,rain_outlook=rain_outlook,
        weather_magnitude_descriptions=magnitude,crop_environment_meanings=crop_meanings,
        sky_descriptions=sky,stage_reference_method_from_planned_work=planned_transplant_reference,
        spray_rain_availability=spray_windows,
        work_relation_ids=[r['id'] for r in joint_relations],
        source_protocols_not_merged=True,soil_input_required=False,
        action_authorized=False,independent_agronomic_validation=False)
    packet['three_layer_reading']=dict(
        layer1_weather=dict(atom_ids=[a['id'] for a in atoms if a['kind'] in {'WEATHER_OPENING','WEATHER'}],
            temperature_measurement='INSTANT_SAMPLES_NOT_DAILY_MAX',
            sunlight_severity=dict(status='NOT_AVAILABLE',reason='NO_REVIEWED_COMPATIBLE_SUNLIGHT_SEVERITY_THRESHOLD',
                inferred_from_temperature=False),
            sky_evidence_sha256=sky['packet_sha256'] if sky else None),
        layer2_crop=dict(atom_ids=[a['id'] for a in atoms if a['kind'] in {'CROP_CONTEXT','CROP_REFERENCE'}],
            comparison_hashes=[digest(c) for c in comparisons],meaning_hashes=[digest(c) for c in crop_meanings],
            stage_status=stage['status'] if stage else 'NOT_RESOLVED'),
        layer3_work=dict(atom_ids=[a['id'] for a in atoms if a['kind'] in {'RECOMMENDATION','SOURCE_GUIDANCE','WEATHER_REASON','CONSTRAINT','DEPENDENCY','AFTERCARE','WORK_COMPATIBILITY'}],
            action_authorized=False,conditions_in_source_cards=True))
    reading_config=_source_reading_config()
    reading_cards=[_source_reading(s,reading_config,atoms) for s in sources]
    seen={}
    for s,c in zip(sources,reading_cards):
        identity=(s['url'],c['excerpt'],c['explanation_vi'])
        c['shared_excerpt_citation']=seen.get(identity)
        seen.setdefault(identity,s['citation'])
    packet['source_reading']=dict(version=reading_config['version'],config_sha256=digest(reading_config),
        cards=reading_cards,original_evidence_in='sources')
    if work_retrieval is not None:
        packet['operational_work_retrieval']=work_retrieval
        packet['retrieved_work_use']=[dict(work=s['work'],selected_row_id=s['selected_row_id'],
            bge_rank=work_ranks.get(s['work'],{}).get(s['selected_row_id']),
            source_citations=[v['citation'] for v in sources for c in work_retrieval['claims']
                if c['work']==s['work'] and c['row']['view_row_id']==s['selected_row_id'] and
                c['row'].get('evidence_id')==v['evidence_id'] and c['row'].get('source_version_id')==v['source_version_id'] and
                c['row']['source_statement']==v['quote']],action_authorized=False) for s in selections]
    packet['packet_sha256']=digest(packet);return packet


def render_work_answer(packet,atom_order=None):
    if digest({k:v for k,v in packet.items() if k!='packet_sha256'})!=packet['packet_sha256']:raise ValueError('WORK_ANSWER_PACKET_CHANGED')
    atoms={a['id']:a for a in packet['atoms']}
    rank={'WEATHER_OPENING':-1,'WEATHER':0,'WORK_COMPATIBILITY':0.5,'RECOMMENDATION':1,'WEATHER_REASON':2,'CROP_CONTEXT':2,'WEATHER_CANDIDATES':3,'CROP_REFERENCE':4,
          'SOURCE_GUIDANCE':5,'CONSTRAINT':6,'DEPENDENCY':7,'AFTERCARE':8}
    order=atom_order or sorted(atoms,key=lambda id:rank[atoms[id]['kind']])
    if len(order)!=len(atoms) or set(order)!=set(atoms):raise ValueError('WORK_ANSWER_OMITTED_OR_INVENTED_ATOMS')
    # Group checked atoms by their reader-facing role. All atom IDs are still
    # required, including provider orders, and each citation stays attached to
    # its sentence. This changes presentation, never applicability or values.
    groups={k:[] for k in ('weather','proposal','crop','reason','timing','weather_windows','care','meaning')}
    bands={'WEATHER_OPENING':'weather','WEATHER':'weather','WORK_COMPATIBILITY':'proposal',
        'RECOMMENDATION':'proposal','SOURCE_GUIDANCE':'proposal',
        'CROP_CONTEXT':'crop','CROP_REFERENCE':'crop','WEATHER_REASON':'timing',
        'WEATHER_CANDIDATES':'timing','CONSTRAINT':'care','DEPENDENCY':'care','AFTERCARE':'care'}
    for id in order:
        a=atoms[id]
        group=('meaning' if a.get('presentation_role')=='weather_context' else
            'reason' if a.get('presentation_role')=='weather_mechanism' else
            'weather_windows' if a.get('presentation_role')=='forecast_dry_overview' else bands[a['kind']])
        groups[group].append(a['text']+(' '+' '.join('['+str(n)+']' for n in a['citations']) if a['citations'] else ''))
    def paragraphs(items):
        # Keep multi-work proposals and multiple T/RH comparisons readable;
        # never truncate a sentence to satisfy a length target.
        chunks=[];current=[];words=0
        for text in items:
            size=len(text.split())
            if current and words+size>80:chunks.append(' '.join(current));current=[];words=0
            current.append(text);words+=size
        if current:chunks.append(' '.join(current))
        return '\n\n'.join(chunks)
    body=[paragraphs(groups['weather'])] if groups['weather'] else []
    if len(packet['works'])>1:
        # Keep joint-work warnings first, then each proposal beside its own
        # source instruction. Citation intersection links the checked units;
        # it does not infer compatibility or a waiting interval.
        proposals=[atoms[id] for id in order if atoms[id]['kind']=='RECOMMENDATION']
        guidance=[atoms[id] for id in order if atoms[id]['kind']=='SOURCE_GUIDANCE']
        # Work ownership follows compilation, not the provider's presentation
        # order. A valid permutation must never relabel spraying as watering.
        compiled_proposals=[a for a in packet['atoms'] if a['kind']=='RECOMMENDATION']
        proposal_labels=({a['id']:LABEL[work] for work,a in zip(packet['works'],compiled_proposals)}
                         if len(compiled_proposals)==len(packet['works']) else {})
        def sentence(a):return a['text']+(' '+' '.join('['+str(n)+']' for n in a['citations']) if a['citations'] else '')
        used=set()
        for id in order:
            if atoms[id]['kind']=='WORK_COMPATIBILITY':body.append(sentence(atoms[id]))
        for i,a in enumerate(proposals):
            matched=[g for g in guidance if g['id'] not in used and set(g['citations'])&set(a['citations'])]
            used.update(g['id'] for g in matched)
            label=proposal_labels.get(a['id'],'Công việc')
            body.append('**'+label+':** '+paragraphs([sentence(a),*[sentence(g) for g in matched]]))
        for g in guidance:
            if g['id'] not in used:body.append(sentence(g))
    elif groups['proposal']:body.append(paragraphs(groups['proposal']))
    if groups['crop']:body.append('**Đối chiếu với cây**\n\n'+paragraphs(groups['crop']))
    if groups['reason']:body.append('**Ảnh hưởng đến công việc**\n\n'+paragraphs(groups['reason']))
    if groups['timing']:body.append('**Chọn giờ làm**\n\n'+'\n\n'.join(groups['timing']))
    if groups['weather_windows']:body.append('**Khoảng dự báo không mưa**\n\n'+'\n\n'.join(groups['weather_windows']))
    if groups['care']:body.append('**Lưu ý**\n\n'+paragraphs(groups['care']))
    if groups['meaning']:body.append('**Hiểu thêm về nhiệt độ và gió**\n\n'+paragraphs(groups['meaning']))
    body.append('[Nguồn dự báo giờ](https://open-meteo.com/en/docs).')
    cards=[];scope={}
    reading={s['citation']:s for s in packet.get('source_reading',{}).get('cards',[])}
    for s in packet['sources']:
        display=reading.get(s['citation'],s)
        excerpt=display.get('excerpt',s['quote'])
        text='['+str(s['citation'])+'] ['+s['title']+']('+s['url']+')'
        if display.get('shared_excerpt_citation'):
            text+=' — dùng chung trích đoạn với ['+str(display['shared_excerpt_citation'])+'].'
        else:
            if display.get('explanation_vi'):text+='\n\nDiễn giải tiếng Việt: '+display['explanation_vi']
            text+='\n\n> '+excerpt.replace('\n','\n> ')
        cards.append(text)
        for kind,key in [('Điều kiện dùng nguồn','conditions'),('Giới hạn áp dụng','restrictions')]:
            for text in display[key]:
                ids=scope.setdefault((kind,text if reading else source_scope_display(text)),[])
                if s['citation'] not in ids:ids.append(s['citation'])
    if scope:
        cards.append('**Khi áp dụng hướng dẫn**')
        grouped={}
        for (kind,text),ids in scope.items():
            texts=grouped.setdefault(tuple(ids),[])
            if text not in texts:texts.append(text)
        cards.extend('- '+''.join('['+str(n)+']' for n in ids)+' '+
            ' '.join(t.rstrip('; .')+'.' for t in texts) for ids,texts in grouped.items())
    return '\n\n'.join(body)+'\n\n**Trích nguồn để đọc thêm**\n\n'+'\n\n'.join(cards)


def publish_work_response(response,packet,answer):
    """One rendering for API, saved conversations and the existing client."""
    from app.schemas.chat import SourceCitation
    result=response.model_copy(deep=True)
    if not answer.startswith('Dự báo'):
        raise ValueError('WORK_ANSWER_WEATHER_OPENING_CHANGED')
    # A provider can arrange immutable atoms only. It cannot bypass their
    # content-addressed packet or make the UI retain an obsolete legacy answer.
    render_work_answer(packet)
    body=answer.split('\n\n**Trích nguồn để đọc thêm**',1)[0]
    # Keep Weather-reference links as well as the numbered agricultural cards;
    # the client renders these finite Markdown links without accepting HTML.
    result.answer=answer
    reading={s['citation']:s for s in packet.get('source_reading',{}).get('cards',[])}
    cards=[dict(source_id=s['source_id'] or s['evidence_id'],source_version_id=s['source_version_id'],
        evidence_id=s['evidence_id'],title=s['title'],source_url=s['url'],
        quote=('' if reading.get(s['citation'],{}).get('shared_excerpt_citation') else
               reading.get(s['citation'],{}).get('excerpt',s['quote'])),original_quote=s['quote'],
        original_quote_sha256=s['quote_sha256'],
        explanation_vi=reading.get(s['citation'],{}).get('explanation_vi'),
        audit_scope=reading.get(s['citation'],{}).get('audit_scope',[]),
        covered_scope=reading.get(s['citation'],{}).get('covered_scope',[]),
        shared_excerpt_citation=reading.get(s['citation'],{}).get('shared_excerpt_citation'),
        conditions=([('Trích đoạn chung với nguồn ['+str(reading[s['citation']]['shared_excerpt_citation'])+'].')]
                    if reading.get(s['citation'],{}).get('shared_excerpt_citation') else
                    [('Diễn giải tiếng Việt: '+reading[s['citation']]['explanation_vi'])]
                    if reading.get(s['citation'],{}).get('explanation_vi') else [])+
            reading.get(s['citation'],{}).get('conditions',[source_scope_display(t) for t in s['conditions']]),
        restrictions=reading.get(s['citation'],{}).get('restrictions',[source_scope_display(t) for t in s['restrictions']]),
        original_conditions=s['conditions'],original_restrictions=s['restrictions'],
        verification_status='EXACT_SNAPSHOT_VERIFIED',advisory_tier='reference') for s in packet['sources']]
    result.advisory_sections=dict(hourly_primary_weather=result.advisory_sections['hourly_primary_weather'],
        work_answer_packet=packet,presentation='source_bound_analysis',concise=True,main_answer=body,
        reasons=[],steps=[],notes=[],conditional_references=[],sources=cards)
    result.sources=[SourceCitation(source_id=c['source_id'],document_id=c['source_version_id'],chunk_id=c['evidence_id'],
        title=c['title'],source_org=None,source_url=c['source_url'],published_date=None,page_or_section=None,
        verification_status=c['verification_status'],advisory_tier='reference') for c in cards]
    result.agronomic_advisory['work_answer_packet']=packet
    result.status='answered';result.follow_up_question=None
    return result


async def arrange_work_answer(packet,*,client,cache,timeout_seconds=None):
    """One cached call; finite atom order, no free-form factual publication."""
    import asyncio
    from .reference_rag import digest
    cache=Path(cache)/packet['packet_sha256'];cache.mkdir(parents=True,exist_ok=True)
    path=cache/'result.json'
    if path.exists():result={**json.loads(path.read_text(encoding='utf8')),'provider_called':False,'cache_hit':True}
    elif (cache/'attempt.json').exists():return render_work_answer(packet),dict(status='INTERRUPTED_NOT_RETRIED',provider_called=False)
    else:
        # This is arrangement after source/condition computation, not a prompt
        # used to fill absent agricultural knowledge or weather thresholds.
        context_data=dict(question=packet['question'],atoms=packet['atoms'])
        if packet.get('operational_work_retrieval'):
            selected={s['selected_row_id'] for s in packet['selections']}
            context_data['retrieved_sources']=[dict(work=c['work'],row_id=c['row']['view_row_id'],
                source_excerpt=c['row']['source_statement'],source_url=c['row'].get('source_url'))
                for c in packet['operational_work_retrieval']['claims'] if c['row']['view_row_id'] in selected]
        context=json.dumps(context_data,ensure_ascii=False)
        (cache/'attempt.json').write_text(json.dumps(dict(packet_sha256=packet['packet_sha256'],context=context),ensure_ascii=False),encoding='utf8')
        # A client can also have understood the question before this call.
        # Count only arrangement attempts, including the failed fallback path.
        attempt_start=len(getattr(client,'attempt_log',[]))
        def call_trace():
            log=getattr(client,'attempt_log',None)
            return dict(attempt_log=deepcopy(log[attempt_start:]) if isinstance(log,list) else None,
                attempt_log_available=isinstance(log,list),attempt_log_scope='ARRANGEMENT_CALL_ONLY')
        try:
            # The SDK's per-attempt timeout does not bound the complete
            # arrangement operation (including the fallback model). Keep the
            # same total budget as ChatService._call_llm, below the gateway.
            deadline=(getattr(getattr(client,'settings',None),'gemini_timeout_seconds',25)+2
                if timeout_seconds is None else timeout_seconds)
            value=await asyncio.wait_for(client.arrange_advisory(context),timeout=deadline)
            result=dict(status='PROVIDER_RESPONDED',order=value.reason_ids,model=client.model_used,
                provider_called=True,**call_trace())
        except asyncio.TimeoutError:
            result=dict(status='PROVIDER_DEADLINE_SOURCE_FALLBACK',error_type='TimeoutError',
                error_code='LLM_TIMEOUT',deadline_exceeded=True,deadline_seconds=deadline,
                provider_called=True,**call_trace())
        except asyncio.CancelledError:
            # Request deadlines cancel rather than raise an ordinary provider
            # error. Retain observed attempts without swallowing cancellation
            # or pretending an in-flight SDK request completed successfully.
            result=dict(status='PROVIDER_CANCELLED',provider_called=True,**call_trace())
            path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
            raise
        except Exception as exc:
            result=dict(status='PROVIDER_FAILED_SOURCE_FALLBACK',error_type=type(exc).__name__,
                error_code=getattr(exc,'code',None),provider_called=True,**call_trace())
        path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    try:
        order=result.get('order')
        if order is None:raise ValueError('NO_PROVIDER_ORDER')
        # Weather first, then direct proposals, source conditions and references.
        # The provider can order within these ownership bands without hiding
        # an inconvenient source condition or placing background before advice.
        rank={'WEATHER_OPENING':-1,'WEATHER':0,'WORK_COMPATIBILITY':0.5,'RECOMMENDATION':1,'WEATHER_REASON':2,'CROP_CONTEXT':2,'WEATHER_CANDIDATES':3,'CROP_REFERENCE':4,
              'SOURCE_GUIDANCE':5,'CONSTRAINT':6,'DEPENDENCY':7,'AFTERCARE':8}
        lookup={a['id']:a for a in packet['atoms']}
        if len(order)!=len(lookup) or set(order)!=set(lookup):raise ValueError('INVALID_ATOM_ORDER')
        order=sorted(order,key=lambda id:rank[lookup[id]['kind']])
        return render_work_answer(packet,order),{**result,'status':'PROVIDER_ARRANGEMENT_VALIDATED','factual_prose_owner':'SERVER_CHECKED_SOURCE_ATOMS'}
    except (ValueError,KeyError):return render_work_answer(packet),{**result,'status':'SOURCE_FALLBACK_NOT_GENERATION_SUCCESS'}
