"""Farmer-facing wording and literal weather comparisons, not new action rules.

Only complete, disjoint intervals can be summed. Comparing rainfall never
authorizes irrigation, planting, fertilizer or pesticide use.
"""
from datetime import datetime, timedelta, timezone
from copy import deepcopy
import math
import re

from app.services.unified_retrieval import fold

LOCAL=timezone(timedelta(hours=7))


def render_candidate_information(answer, plan):
    """Expose native forecast dry periods, not a safe-work decision (offline).

    Keep recommendations/conditions/citations untouched. The first saved request
    window alone may add facts; future alternatives and missing/blocked windows
    cannot be promoted to the requested day. No duration or rainfast rule inferred.
    """
    marker='Dự báo không thay thế quan sát ngoài ruộng.'
    prefix='Các khoảng dự báo không ghi nhận mưa trong phần dữ liệu đã kiểm: '
    prospective_note='Bạn đang cân nhắc gieo, chưa có ngày gieo đã xác nhận; không dùng tuổi trong hồ sơ làm tuổi cây đã gieo.'
    if marker not in answer or prefix in answer or not plan.get('options'):
        return dict(answer=answer,added_information=None)
    option=plan['options'][0]
    if option['comparison_blockers'] or option['rain_status']!='VERIFIED_COMPLETE_RAINFALL_TOTAL':
        return dict(answer=answer,added_information=None)
    windows=option['native_zero_rain_windows']
    if not windows:return dict(answer=answer,added_information=None)
    if any(w['rain_mm']!=0 or w['action_authorized'] for w in windows):
        raise ValueError('Candidate information requires unapproved zero-rain native windows')
    stamp=lambda value:dt(value).astimezone(LOCAL).strftime('%H:%M %d/%m/%Y')
    text=prefix+'; '.join(stamp(w['start'])+' – '+stamp(w['end']) for w in windows)+'.'
    rendered=answer.replace(marker,text+'\n'+marker,1)
    if plan.get('prospective_sowing_anchor'):
        rendered=re.sub(r'(?m)^Tuổi cây đang nhập: 0 ngày sau gieo\.\n*',prospective_note+'\n\n',rendered,count=1)
        rendered=re.sub(r'(?m)^Ở đầu khoảng đã chọn \([^\n]+\), cây \d+ ngày sau gieo\.\n*','',rendered,count=1)
    return dict(answer=rendered,added_information=dict(
        candidate_id=option['candidate_id'],windows=[dict(start=w['start'],end=w['end'],rain_mm=0) for w in windows],
        meaning='FORECAST_INFORMATION_NOT_WORK_APPROVAL',weather_provenance=deepcopy(option['weather_provenance']),
        prospective_sowing_anchor=bool(plan.get('prospective_sowing_anchor')),
        application_conditions=deepcopy(option['unverified_application_conditions']),action_authorized=False))


def preview_source_publication(sections, missing):
    """Offline-only restoration of source-bound public paragraphs.

    The caller supplies audited missing paragraphs from the frozen source
    renderer, never model-authored claims. Do not call from serving before
    review. Preserve source conditions and keep reference status, not approval.
    """
    result=deepcopy(sections)
    restored=[]
    for item in missing:
        text=farmer_terms(public_text(item['text']))
        if not text or text in restored:continue
        # A claim restoration may already contain the missing condition block.
        if any(text in other for other in restored):continue
        restored=[other for other in restored if other not in text]
        restored.append(text)
    if restored:
        result.setdefault('conditional_references',[]).extend(restored)
        result['source_publication_preview']=dict(version='whole_missing_source_blocks_v1',
            restored=restored,serving_enabled=False,action_authorized=False)
    return result


def preview_verbatim_source_appendix(sections, expected):
    """Offline full-source appendix, preserving the stricter old contract.

    Only the canonical renderer's source sections are accepted by the caller.
    Keep their whole text, conditions and citation owners; do not replace the
    source wording with display aliases. The original answer remains intact.
    """
    result=deepcopy(sections)
    blocks=[expected['main_answer'],*expected.get('reasons',[])]
    appendix=public_text('\n\n'.join(blocks))
    if appendix and appendix not in result.get('conditional_references',[]):
        result.setdefault('conditional_references',[]).append(appendix)
    result['source_publication_preview']=dict(version='verbatim_complete_source_appendix_v1',
        serving_enabled=False,action_authorized=False)
    return result


def preview_tcn_window_sections(sections, weather, derived, *, serving_enabled=False):
    """Source-bound projection shared by replay and the opt-in primary chat.

    Boundary overlap is not missing data. No disaggregation, mean wind, gust,
    soil-water inference, threshold or new permission to perform farm work.
    Existing source-bearing paragraphs and their conditions stay unchanged.
    """
    result=deepcopy(sections);left=dt(weather.requested_start);right=dt(weather.requested_end)
    if right<=left:raise ValueError('Ordered TCN window required')
    rain=[]
    for row in weather.values:
        if row.target!='tp':continue
        if row.quality_flags.get('qc',0):continue
        if row.unit!='mm' or not number(row.corrected_value) or row.corrected_value<0:
            raise ValueError('TCN preview requires finite nonnegative native mm')
        a,b=dt(row.interval_start),dt(row.interval_end)
        if b>a and b>left and a<right:rain.append(dict(start=a,end=b,value=row.corrected_value))
    rain.sort(key=lambda r:r['start'])
    if any(a['end']>b['start'] for a,b in zip(rain,rain[1:])):raise ValueError('Overlapping TCN rainfall intervals')
    continuous=bool(rain and rain[0]['start']<=left and rain[-1]['end']>=right
                    and all(a['end']==b['start'] for a,b in zip(rain,rain[1:])))
    boundary=any(r['start']<left or r['end']>right for r in rain)
    status='NATIVE_COMPLETE' if continuous and not boundary else 'BOUNDARY_RESOLUTION_MISMATCH' if continuous else 'MISSING_NATIVE_INTERVALS'
    winds=[]
    for row in derived.get('values',[]):
        moment=dt(row['valid_time']);value=row.get('wind_speed_10m_m_s')
        if left<=moment<=right and number(value):winds.append(dict(time=moment,value=value))
    stamp=lambda value:value.astimezone(LOCAL).strftime('%H:%M %d/%m')
    lines=[]
    if status=='NATIVE_COMPLETE':
        lines.append(f"Từ {stamp(left)} đến {stamp(right)}, tổng mưa dự báo là {n(sum(r['value'] for r in rain))} mm, tương đương {n(sum(r['value'] for r in rain))} lít/m².")
    elif status=='BOUNDARY_RESOLUTION_MISMATCH':
        lines.append('Đã có các khoảng dự báo mưa 6 giờ bao phủ thời gian bạn hỏi, nhưng ranh giới không khớp giờ bắt đầu/kết thúc đã chọn. Không chia đều mưa để tính riêng phần giờ lẻ.')
    else:lines.append('Dữ liệu mưa còn thiếu khoảng gốc hoặc có khoảng bị loại; chưa tính được tổng cho toàn thời gian bạn hỏi.')
    if status!='NATIVE_COMPLETE' or len(rain)!=1:
        lines.extend(f"Mưa từ {stamp(r['start'])} đến {stamp(r['end'])}: {n(r['value'])} mm cho nguyên khoảng này."
                     for r in rain)
    if winds:
        lines.append('Gió dự báo tại các mốc: '+'; '.join(stamp(r['time'])+': '+n(r['value'])+' m/s' for r in winds)+'.')
        lines.append('Đây là gió tại từng mốc, không phải gió trung bình cả 6 giờ hoặc gió giật.')
    else:lines.append('Chưa có giá trị gió hợp lệ tại mốc nào trong khoảng đã chọn.')
    if rain:lines.append('Tổng mưa của một khoảng 6 giờ không cho biết mưa rơi liên tục hay rơi vào giờ nào trong khoảng đó.')

    # Replace only known machine-generated diagnostics, never source paragraphs
    # or free-form advice. Keep unknown prose and all citation-bearing blocks.
    diagnostic_prefixes=('Tổng mưa dự báo trong các khoảng 6 giờ đầy đủ',
        'Gió thành phần đông–tây tại các mốc trong khoảng hỏi:', 'Gió thành phần bắc–nam tại các mốc trong khoảng hỏi:',
        'Mưa trong từng khoảng 6 giờ tại các mốc trong khoảng hỏi:',
        'Tốc độ gió:')
    removed=[]
    def project(block):
        parts=[]
        for part in block.split('\n\n'):
            if re.search(r'\[\d+\]',part):parts.append(part);continue
            if part.startswith(diagnostic_prefixes) or (part.startswith('Từ ') and 'tổng lượng mưa dự báo' in part):
                removed.append(part);continue
            if part.startswith('Các khoảng có mưa trong bản dự báo:'):
                removed.append(part)
                if 'Các số này chưa xác định lượng phân bị rửa trôi.' in part:parts.append('Các số này chưa xác định lượng phân bị rửa trôi.')
                continue
            if part=='Chưa có đủ các khoảng mưa để tính tổng.' and status=='BOUNDARY_RESOLUTION_MISMATCH':
                removed.append(part);continue
            if part.startswith('Trong các khoảng có đủ dự báo, ') and 'có lượng mưa thấp nhất' in part and len(rain)==1:
                _,separator,rest=part.partition('. ')
                if separator:part='Đây là khoảng duy nhất đang xét, chưa có khoảng khác để so sánh lịch tưới. '+rest
            if part=='Chưa chọn được khoảng có đủ dự báo không mưa và gió để đối chiếu.' and winds and rain:
                part=('Đã có dự báo gió. Chưa tìm được khoảng 6 giờ có tổng mưa bằng 0 trong phần dữ liệu đang xét.'
                      if all(r['value']>0 for r in rain) else 'Đã có dự báo gió; đối chiếu từng khoảng mưa với hướng dẫn của sản phẩm trước khi chọn lúc phun.')
            if part.startswith('Dự báo còn thiếu khoảng mưa nên chưa chọn được giờ tưới phân từ thời tiết.') and status=='BOUNDARY_RESOLUTION_MISMATCH':
                part='Dự báo mưa có độ phân giải 6 giờ; chưa xác định được giờ mưa bên trong mỗi khoảng để chọn giờ tưới phân. Vẫn cần đối chiếu lịch bón, tình trạng đất và hướng dẫn của loại phân.'
            parts.append(part)
        return '\n\n'.join(parts)
    for key in ('main_answer','reasons','steps','conditional_references','notes'):
        if key=='main_answer':result[key]=project(result[key])
        else:result[key]=[text for block in result.get(key,[]) if (text:=project(block))]
    result['main_answer']='\n\n'.join([*lines,result['main_answer']]).strip()
    result['tcn_window_preview']=dict(status=status,native_rain_intervals=[dict(start=r['start'].isoformat(),end=r['end'].isoformat(),value=r['value']) for r in rain],
        wind_instants=[dict(time=r['time'].isoformat(),value=r['value']) for r in winds],
        requested_start=left.isoformat(),requested_end=right.isoformat(),
        removed_diagnostics=removed,forecast_run_id=weather.forecast_run_id,serving_enabled=serving_enabled,action_authorized=False)
    return result


def native_tcn_window_sections(sections,weather,derived):
    """Use the same native-interval contract in the actual primary chat route."""
    return preview_tcn_window_sections(sections,weather,derived,serving_enabled=True)


def preview_farmer_work_sections(sections, question, *, field_observations=None):
    """Offline work-first presentation, using the selected TCN/source context.

    These are conditional options, not a new agronomic decision policy. No
    question/case IDs, rain thresholds, soil observations, doses or work dates
    are invented. Source paragraphs and their conditions remain public.
    """
    trace=sections.get('tcn_window_preview');kind=intent(question);text=fold(question)
    if not trace or not sections.get('sources') or kind not in {'irrigation','spraying','fertilization'}:
        return deepcopy(sections)
    if field_observations is not None or re.search(
            r'bao nhieu|may lit|may phut|may lan|luong nuoc|lieu luong|nong do|trong bao lau|thu hoach|sap thu|ngap|dong nuoc|dat bao hoa',text):
        return deepcopy(sections)
    if re.search(r'phun',text) and re.search(r'\btuoi\b|\bbon\b',text):return deepcopy(sections)
    if kind=='spraying' and not re.search(r'thuoc|thuoc sau',text):return deepcopy(sections)
    rain=trace['native_rain_intervals'];wind=trace['wind_instants'];status=trace['status']
    if not rain or status=='MISSING_NATIVE_INTERVALS':return deepcopy(sections)
    result=deepcopy(sections)
    if kind=='irrigation':
        lead='Trong khoảng giờ này, bạn hãy kiểm tra đất trước khi tưới: nếu đất còn ẩm thì chưa cần tưới thêm; nếu đất đã khô, có thể cân nhắc tưới và tránh để nước đọng trên luống.'
    elif kind=='spraying':
        if all(r['value']==0 for r in rain):
            lead='Bạn có thể cân nhắc phun trong khoảng đang dự báo không mưa, sau khi đối chiếu giới hạn gió và thời gian tránh mưa trên nhãn thuốc.'
        else:
            lead='Bạn nên chờ lúc trời ráo rồi mới cân nhắc phun, đồng thời đối chiếu thời gian tránh mưa và giới hạn gió trên nhãn thuốc.'
    elif re.search(r'\btuoi\s+phan\b',text):
        lead='Nếu cây đã đến lần bón và đất không đọng nước, bạn có thể cân nhắc tưới phân lúc trời ráo.'
    else:
        lead='Bạn có thể cân nhắc bón vào lúc trời ráo nếu cây đã đến lần bón theo quy trình đang áp dụng. Kiểm tra lần bón trước và mốc ngừng bón trước thu hoạch trước khi thực hiện.'
    stamp=lambda value:dt(value).astimezone(LOCAL).strftime('%H:%M ngày %d/%m')
    weather=[]
    if status=='NATIVE_COMPLETE':
        total=sum(r['value'] for r in rain)
        weather.append(f"Từ {stamp(trace['requested_start'])} đến {stamp(trace['requested_end'])}, dự báo có khoảng {n(total)} mm mưa, tương đương {n(total)} lít nước/m².")
    else:
        weather.append('Dự báo mưa hiện chia theo những khoảng giờ sau:')
    if len(rain)>1 or status!='NATIVE_COMPLETE':
        weather.extend(f"{stamp(r['start'])} – {stamp(r['end'])}: {n(r['value'])} mm mưa cho cả khoảng." for r in rain)
    if kind=='fertilization':
        if any(r['value']>0 for r in rain):
            reason=('Vì khoảng này có dự báo mưa, nên chọn lúc trời ráo để hạn chế phân bị nước mang đi; '
                    'không mặc định phải hoãn cả buổi. Nếu đang mưa thì chờ tạnh, rồi đối chiếu thời gian tránh mưa theo hướng dẫn của loại phân.')
        else:
            reason=('Dự báo không mưa giúp bạn cân nhắc bố trí công việc trong khoảng này; '
                    'vẫn cần giữ điều kiện đất và lịch bón nêu trên, cùng hướng dẫn của loại phân.')
        # Join the actual amount and its work implication, rather than leave a
        # detached number/list. Never classify intensity from accumulated rain.
        lead=' '.join([lead,*weather,reason]);weather=[]
    if wind:
        weather.append('Gió dự báo '+ '; '.join('lúc '+stamp(r['time'])+' khoảng '+n(r['value'])+' m/s' for r in wind)+'.')
    weather.append('Bạn xem lại dự báo gần giờ làm và quan sát trời còn mưa hay đã tạnh.')
    # Keep unknown prose and source-owned blocks. Suppress only known machine
    # scaffolds irrelevant to this feasibility question; originals stay in trace.
    source_headers=('Phạm vi và điều kiện của [','Điều kiện chung của [')
    drop_prefixes=('Mưa từ ', 'Gió dự báo tại các mốc:',
        'Đây là gió tại từng mốc,', 'Tổng mưa của một khoảng 6 giờ',
        'Đây là khoảng duy nhất đang xét,', 'Trong các khoảng có đủ dự báo,',
        'Đã có dự báo gió.', 'Chưa chọn được khoảng có đủ dự báo không mưa và gió',
        'Chưa chốt lượng hoặc lịch tưới cho ruộng này', 'Chưa chốt lượng hoặc lịch bón phân cho ruộng này',
        'Chỉ từ lượng mưa dự báo, chưa thể chốt', 'Thông tin cần bổ sung:',
        'Chưa xác định lượng hoặc số giờ tưới/bón từ các tham khảo này',
        'Các khoảng đang có đều dự báo có mưa;', 'Dự báo mưa có độ phân giải 6 giờ;',
        'Đã có các khoảng dự báo mưa 6 giờ bao phủ',
        'Điểm sương tại các mốc trong khoảng hỏi:',
        'Năng lượng sóng ngắn thuần trong từng khoảng 6 giờ',
        'Năng lượng sóng dài thuần trong từng khoảng 6 giờ',
        'Chưa có dữ liệu phù hợp về điều kiện phun đúng sản phẩm/mục đích')
    removed=[];retained=[]
    for key in ('main_answer','reasons','steps','conditional_references','notes'):
        values=[sections[key]] if key=='main_answer' else sections.get(key,[])
        kept=[]
        for block in values:
            paragraphs=[]
            for part in block.split('\n\n'):
                if re.search(r'\[\d+\]',part) or part.startswith(source_headers):
                    paragraphs.append(part);continue
                if part.startswith(drop_prefixes) or (part.startswith('Từ ') and 'tổng mưa dự báo là' in part):
                    removed.append(dict(section=key,text=part));continue
                paragraphs.append(part)
            if paragraphs:kept.append('\n\n'.join(paragraphs))
        if key=='main_answer':retained=kept
        else:result[key]=kept
    result['main_answer']='\n\n'.join([lead,*weather,*retained])
    result['farmer_work_preview']=dict(version='work_first_rain_reason_v2',work=kind,
        lead_origin='CONDITIONAL_PRESENTATION_OF_EXISTING_SOURCE_PREREQUISITES',
        removed_machine_scaffolds=removed,original_sections=deepcopy(sections),
        serving_enabled=False,automatic_work_approval=False)
    return result


def _work_schedule_choices(request, dossier, references, checks, anchor, calendar_observations=None,
                           allow_discrete_leaf_counts=False):
    """Keep evidence units independent; source co-location is not a protocol join.

    These are comparison/dependency records, not permission to perform work.
    An input observation has no validity interval that would justify carrying
    it forward to another day. Reported event dates are resolved separately by
    the work-context component, never inferred from plant age or forecast.
    """
    same_day = anchor is None or (
        dt(anchor['start']).astimezone(LOCAL).date() ==
        dt(dossier['reference_time']).astimezone(LOCAL).date())
    choices = []
    for ref in references:
        trigger = ref['triggers']
        event = ref.get('source_event') or trigger.get('event')
        phase = trigger.get('fertilizer_phase')
        relative_first = event == 'after_first_topdress' or any(
            k.startswith(('days_after_first_topdress_', 'days_since_first_topdress_')) for k in trigger)
        relative_previous = isinstance(trigger.get('days_after_previous_fertilization'), list)
        relative_first = relative_first or relative_previous and phase == 'topdress_2'
        role = ('PRE_HARVEST_RESTRICTION' if event == 'pre_harvest' else
                'MATERIAL_PREREQUISITE' if trigger.get('safety_check') else
                'FIRST_PHASE_REFERENCE' if phase == 'topdress_1' else
                'AFTER_EVENT_SCHEDULE' if relative_first or relative_previous else
                'AGE_SCHEDULE' if ref.get('age_basis') else 'WORK_INSTRUCTION')
        missing = []
        if relative_first: missing.append('FIRST_TOPDRESS_DATE')
        elif relative_previous: missing.append('PREVIOUS_FERTILIZATION_DATE')
        elif trigger.get('previous_fertilization_required'): missing.append('FERTILIZATION_HISTORY')
        if event == 'pre_harvest': missing.append('PLANNED_HARVEST_DATE')
        leaves = trigger.get('true_leaf_count')
        leaf_check = None
        if isinstance(leaves, list) and len(leaves) == 2 and all(number(v) for v in leaves):
            observed = request.observed_true_leaves
            leaf_check = dict(required=leaves, observed_at_input=observed,
                status=('UNOBSERVED' if observed is None else
                        'WORK_DATE_OBSERVATION_NOT_ESTABLISHED' if not same_day else
                        'INPUT_OBSERVATION_WITHIN_RANGE' if leaves[0] <= observed <= leaves[1] else
                        'INPUT_OBSERVATION_OUTSIDE_RANGE'))
            if observed is None or not same_day: missing.append('TRUE_LEAF_OBSERVATION_AT_WORK_TIME')
        elif allow_discrete_leaf_counts and (
            isinstance(leaves,list) and leaves and all(type(v) is int and v>=0 for v in leaves)
            or type(leaves) is int and leaves>=0):
            allowed=leaves if isinstance(leaves,list) else [leaves]
            observed=request.observed_true_leaves
            leaf_check=dict(required=deepcopy(allowed),required_kind='SOURCE_LIST_OF_COUNTS',observed_at_input=observed,
                status=('UNOBSERVED' if observed is None else 'WORK_DATE_OBSERVATION_NOT_ESTABLISHED' if not same_day else
                        'INPUT_OBSERVATION_WITHIN_RANGE' if observed in allowed else 'INPUT_OBSERVATION_OUTSIDE_RANGE'))
            if observed is None or not same_day:missing.append('TRUE_LEAF_OBSERVATION_AT_WORK_TIME')
        choices.append(dict(fact_id=ref['fact_id'], source_id=ref.get('source_id'),
            source_version_id=ref.get('source_version_id'), locator=deepcopy(ref.get('locator')),
            role=role, phase=phase, event=event,
            age_comparison=checks.get(ref['fact_id'], {}).get('status'),
            leaf_comparison=leaf_check, missing_inputs=missing,
            pending_scope=deepcopy(ref['pending_scope']),
            protocol_join='NOT_INFERRED_FROM_SHARED_DOCUMENT',
            conditions_verified=False, action_authorized=False))
    from app.services.agronomy.work_dossier import resolve_work_context
    calendar_request=request.model_copy(update={'field_observations':calendar_observations}) if calendar_observations is not None else request
    context = resolve_work_context(calendar_request, references,
        reference_time=dt(dossier['reference_time']),
        start=dt(anchor['start']) if anchor else None,
        end=dt(anchor['end']) if anchor else None)
    for choice, comparison in zip(choices, context['comparisons']):
        choice.update({k:v for k,v in comparison.items() if k != 'fact_id'})
        choice['missing_inputs']=[k for k in choice['missing_inputs'] if k not in choice['known_inputs']]
    return choices


def _select_work_evidence(choices):
    """Choose the role of evidence, without changing facts or joining protocols.

    A proved mismatch suppresses the instruction, not its timing explanation or
    citation. Unknown, crossing and scope-pending evidence remains conditional;
    no match proves that all agronomic conditions hold. Restrictions must never
    disappear merely because a schedule is too early/late.
    """
    result=[]
    for choice in choices:
        reasons=[]
        if choice['role'] != 'PRE_HARVEST_RESTRICTION':
            if choice['age_comparison'] in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW'}:
                reasons.append(choice['age_comparison'])
            event=choice['event_comparison']
            if event and event['status'] in {'BEFORE_SOURCE_EVENT_WINDOW','AFTER_SOURCE_EVENT_WINDOW'}:
                reasons.append(event['status'])
            leaf=choice['leaf_comparison']
            if leaf and leaf['status']=='INPUT_OBSERVATION_OUTSIDE_RANGE':
                reasons.append(leaf['status'])
        result.append(dict(fact_id=choice['fact_id'],
            rendering='COMPARISON_ONLY' if reasons else 'INSTRUCTION_WITH_CONDITIONS',
            reasons=reasons, role=choice['role'], action_authorized=False))
    return result


def draft_work_answer(request, dossier, primary_packet, baseline_answer, *, dialogue_state=None, source_records=(),
                      work_interpretation=None, evidence_map=None):
    """Offline, source-linked draft; never called by the serving chat route.

    Select bounded instructions, not arbitrary sentences from source excerpts.
    Full conditions remain in the trace and beside each displayed instruction.
    No selected reference or weather value constitutes application permission.
    """
    from app.services.agronomy.canonical_reference import forecast_requested, reference_note, care_timing_reference
    import json
    from app.services.agronomy.work_dossier import TASKS, _check
    trace = dict(version='work_answer_draft_v8', mode='OFFLINE_REFERENCE_DRAFT',
        changed=False, selected_references=[], omitted_references=[], weather_facts=[],
        runtime_eligible=False, final_action_authorized=False, best_window_selected=False)
    tasks = set(dossier['tasks'])
    # A disease-probability request is not a request for a forecast table.
    schedule_question = re.sub(r'(?:có\s+)?dự báo\s+(?:xác suất\s+)?bệnh', '',request.question,flags=re.I)
    needs_weather = forecast_requested(schedule_question)
    if (dossier.get('scope_gate') or not tasks or tasks=={'HARVEST'} or
        not forecast_requested(request.question) and not tasks & {'FERTILIZATION','HARVEST','SPRAY','PEST'}):
        trace['reason'] = 'PRESERVE_SCOPE_OR_NON_WORK_ANSWER'
        return dict(answer=baseline_answer, trace=trace)
    if source_records:
        from app.services.agronomy.work_dossier import supplement_work_references
        original_ids={r['fact_id'] for r in dossier['references']}
        dossier=supplement_work_references(request,dossier,primary_packet,source_records)
        trace['added_reference_ids']=[r['fact_id'] for r in dossier['references'] if r['fact_id'] not in original_ids]
        trace['supplement_selection_notes']=deepcopy(dossier.get('supplement_selection_notes',[]))
    work_needs=None
    if work_interpretation is not None:
        if evidence_map is None:raise ValueError('Structured work interpretation requires its evidence map')
        from app.services.agronomy.work_dossier import retrieve_work_needs
        work_needs=retrieve_work_needs(request,dossier,primary_packet,evidence_map,work_interpretation,
            source_records=source_records)
        dossier=deepcopy(dossier)
        dossier['references']=work_needs['references'];dossier['tasks']=work_needs['tasks']
        tasks=set(dossier['tasks']);trace['version']='work_answer_draft_v9_offline_work_needs'
        trace['work_needs_retrieval']={k:deepcopy(v) for k,v in work_needs.items() if k!='references'}
    candidates = dossier['candidates']
    first = candidates[0] if candidates else None
    checks = {c['fact_id']:c for c in first['timing_checks']} if first else {}
    if first:
        for ref in dossier['references']:
            if ref['fact_id'] not in checks:
                checks[ref['fact_id']]=_check(ref,request,first['age_start_days'],first['age_end_days'])
    if not needs_weather:
        # A question about today's supplied age is not silently moved to the
        # dashboard's future window. Reuse the same source arithmetic, no dates
        # or forecast values invented for a missing current-age candidate.
        first = None
        checks = {r['fact_id']:_check(r,request,request.crop_age_days,request.crop_age_days)
                  for r in dossier['references']}
        trace['comparison_anchor']='INPUT_AGE_NOT_DASHBOARD_FUTURE_WINDOW'
    primary_ids = {fid for claim in primary_packet.get('claims',[]) for fid in claim.get('fact_ids',[])}
    primary_order = {}
    for claim in primary_packet.get('claims',[]):
        for fid in claim.get('fact_ids',[]): primary_order.setdefault(fid,len(primary_order))
    refs = dossier['references']
    ranked = sorted(refs, key=lambda r:(primary_order.get(r['fact_id'],len(primary_order)),
        len(r['pending_scope']), bool(r['triggers'].get('research_protocol_only')), r['fact_id']))
    from app.services.agronomy.work_dossier import work_focus_context
    focus=work_focus_context(request,tasks,ranked)
    tasks=set(focus['selected_tasks']);trace['work_focus_context']=focus
    # These typed predicates require a field event; neither plant age nor a
    # future rain forecast proves them. Do not insert them as the main plan.
    def unconfirmed_branch(ref):
        trigger=ref['triggers']
        if trigger.get('flood_observed') or trigger.get('weather_hazard')=='observed_flood':
            return 'OBSERVED_FLOOD_NOT_ESTABLISHED'
        if trigger.get('event') in {'after_sowing','after_direct_sowing','new_transplant','after_transplanting'}:
            return 'ESTABLISHMENT_EVENT_NOT_ESTABLISHED'
        if trigger.get('growth_condition') in {'establishing','established'}:
            return 'GROWTH_CONDITION_NOT_ESTABLISHED'
        return None
    excluded = {r['fact_id']:unconfirmed_branch(r) for r in ranked if unconfirmed_branch(r)}
    excluded.update(focus['excluded_references'])
    spray_context=None
    if 'SPRAY' in tasks:
        from app.services.agronomy.work_dossier import spray_evidence_context
        spray_context=spray_evidence_context(request,ranked,primary_packet,
            reference_time=dt(dossier['reference_time']),start=dt(first['start']) if first else None,
            end=dt(first['end']) if first else None,
            work_intent=work_needs['intent'] if work_needs else None)
        excluded.update(spray_context['excluded_references'])
        trace['spray_evidence_context']=spray_context
    selected = []
    for task in sorted(tasks):
        eligible = [r for r in ranked if r['fact_id'] not in excluded and r['source_instruction'] and (
            r['practice_type'] in TASKS[task] or task in r.get('aftercare_for_tasks',[]))]
        if task=='PEST' and primary_ids:
            # Do not add another symptom/disease branch just because it shares
            # the PEST task; the maintained query retrieval supplies relevance.
            eligible=[r for r in eligible if r['fact_id'] in primary_ids]
        # A display budget, not a scientifically optimal number of documents.
        for ref in eligible[:2]:
            if ref not in selected: selected.append(ref)
        # Material prerequisites are independent of when an application is due.
        # A schedule display budget must not remove this useful check.
        for ref in eligible:
            if ref['triggers'].get('safety_check') and ref not in selected:selected.append(ref)
        # A display budget must not erase distinct work-phase or leaf-count
        # prerequisites. Retain one instruction per supplied structured phase.
        phases={r['triggers'].get('fertilizer_phase') for r in selected if r['practice_type']=='FERTILIZATION'}
        for ref in eligible:
            phase=ref['triggers'].get('fertilizer_phase')
            if phase and phase not in phases:
                selected.append(ref);phases.add(phase)
    if work_needs:
        # An explicit source-linked preparation step is a different role from
        # another schedule; a two-instruction display budget must not erase it.
        for ref in ranked:
            if (ref['fact_id'] in work_needs['preparation_reference_ids'] and ref['fact_id'] not in excluded
                and ref['source_instruction'] and ref not in selected):selected.append(ref)
    if not selected and 'SPRAY' not in tasks:
        trace['reason'] = 'NO_STRUCTURED_WORK_INSTRUCTION_PRESERVE_BASELINE'
        return dict(answer=baseline_answer, trace=trace)
    calendar_observations=None;acknowledged_unknown=set();absent_anchors=set();dialogue_clarifications=[]
    if dialogue_state is not None:
        from app.services.chat.context import dialogue_work_context
        dialogue=dialogue_work_context(request,dialogue_state,reference_time=dt(dossier['reference_time']))
        calendar_observations=dialogue['calendar_observations']
        trace['dialogue_context']=dialogue['trace']
        acknowledged_unknown=set(dialogue['trace']['acknowledged_unknown'])
        absent_anchors=set(dialogue['trace']['acknowledged_absent_anchors'])
        dialogue_clarifications=dialogue['trace']['clarifications']
    # Keep an explicit pre-harvest restriction even when not in the display top2.
    cutoff = next((r for r in ranked if r['fact_id'] not in excluded and r['source_instruction'] and r['triggers'].get('event')=='pre_harvest'),None)
    if cutoff and tasks & {'FERTILIZATION','SPRAY','PEST'} and cutoff not in selected: selected.append(cutoff)
    # Harvest dependency: use a compatible numeric source, never pool intervals.
    harvest = next((r for r in ranked if r['kind']=='HARVEST_REFERENCE' and
        checks.get(r['fact_id'],{}).get('days_to_source_start') is not None),None)
    cited = list(selected)
    if harvest and ('HARVEST' in tasks or
                   'FERTILIZATION' in tasks and (not spray_context or spray_context['independent_root_fertilization']) or
                   'SPRAY' in tasks and spray_context['spray_kind']=='pesticide'): cited.append(harvest)
    citations = {r['fact_id']:i+1 for i,r in enumerate(cited)}
    cite = lambda r: '['+str(citations[r['fact_id']])+']'
    choices = _work_schedule_choices(request, dossier, selected, checks, first,calendar_observations,
        allow_discrete_leaf_counts=work_needs is not None)
    choice_by_id = {r['fact_id']:r for r in choices}
    selection = _select_work_evidence(choices)
    selection_by_id = {r['fact_id']:r for r in selection}
    instruction_refs = [r for r in selected if selection_by_id[r['fact_id']]['rendering']=='INSTRUCTION_WITH_CONDITIONS']
    # Distinct phases and different clocks are alternatives/dependencies, not
    # extra applications. Retain all their source evidence without joining them
    # into a new agronomic protocol (even when a PDF contains several crops).
    fertilizer_choices = [choice_by_id[r['fact_id']] for r in instruction_refs
        if r['practice_type']=='FERTILIZATION' and choice_by_id[r['fact_id']]['role'] not in {'PRE_HARVEST_RESTRICTION','MATERIAL_PREREQUISITE'}]
    separate_schedules = len(fertilizer_choices)>1 and len({
        (c['source_version_id'], c['role'], c['phase']) for c in fertilizer_choices})>1
    stamp = lambda value: dt(value).astimezone(LOCAL).strftime('%H:%M %d/%m/%Y')
    age_names = {'DAS':'ngày sau gieo','DAT':'ngày sau cấy','DAC':'ngày sau cắt'}
    def age_window(ref):
        low,high = ref['age_min_days'],ref['age_max_days']
        span = f'{n(low)}–{n(high)}' if low is not None and high is not None else (
            f'từ {n(low)}' if low is not None else f'đến {n(high)}')
        return span+' '+age_names.get(ref['age_basis'],str(ref['age_basis']))
    def leaf_label(check):
        if check.get('required_kind')=='SOURCE_LIST_OF_COUNTS':
            return ', '.join(n(v) for v in check['required'])+' lá thật theo danh sách của nguồn'
        return n(check['required'][0])+'–'+n(check['required'][1])+' lá thật'
    lines, shared_conditions = [], {}
    if request.crop_age_days is not None:
        lines.append(f"Tuổi cây đang nhập: {request.crop_age_days} "+age_names.get(request.age_basis,'ngày tuổi, chưa rõ mốc tính')+'.')
    if first and first['age_start_days'] is not None:
        lines.append(f"Ở đầu khoảng đã chọn ({stamp(first['start'])}), cây {first['age_start_days']} "
                     +age_names.get(first['age_basis'],'ngày tuổi, chưa rõ mốc tính')+'.')
    if first and tasks & {'WATER','FERTILIZATION'}:
        rain=first['weather']['rain']
        if rain['coverage']=='complete' and number(rain['total']):
            water_ref=next((r for r in selected if r['practice_type'] in {'WATERING','WATERING_CHECK'}),None)
            if 'WATER' in tasks and water_ref:
                lines.append('Về tưới: có thể cân nhắc bố trí tưới bổ sung ngoài khoảng mưa dự báo, '
                    'sau khi kiểm tra trạng thái nước tại ruộng theo '+cite(water_ref)+
                    '; không tự ngừng mọi tưới trong ngày chỉ từ tổng mưa. Chưa xác định lượng nước cần tưới.')
    decision_lines=[]
    for ref in selected:
        status=checks.get(ref['fact_id'],{}).get('status')
        if selection_by_id[ref['fact_id']]['rendering']=='COMPARISON_ONLY' and status in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW'}:
            relation='chưa tới' if status=='BEFORE_SOURCE_WINDOW' else 'đã qua'
            decision_lines.append('Riêng hướng dẫn '+cite(ref)+', tuổi cây '+relation+' mốc '+age_window(ref)+
                '; nếu đang theo đúng lịch này, không đưa hướng dẫn đó vào phương án cho khoảng đang hỏi. '
                'Điều này không loại trừ lịch khác có căn cứ riêng và đúng điều kiện ruộng.')
    if decision_lines: lines.extend(decision_lines)
    for ref in selected:
        choice=choice_by_id[ref['fact_id']]
        event_check=choice['event_comparison']
        if event_check and event_check['reported_date'] and event_check['source_interval_days']:
            low,high=event_check['source_interval_days']
            elapsed=event_check['elapsed_days_start']
            if elapsed >= 0:
                origin='lần bón thúc đầu' if event_check['anchor']=='FIRST_TOPDRESS_DATE' else 'lần bón trước'
                relation={'WITHIN_SOURCE_EVENT_WINDOW':'khớp riêng khoảng',
                    'BEFORE_SOURCE_EVENT_WINDOW':'chưa tới khoảng',
                    'AFTER_SOURCE_EVENT_WINDOW':'đã qua khoảng',
                    'CROSSES_SOURCE_EVENT_WINDOW':'khoảng hỏi cắt qua mốc'}.get(event_check['status'])
                if relation:
                    lines.append('Theo '+origin+' đã nhập ngày '+datetime.fromisoformat(event_check['reported_date']).strftime('%d/%m/%Y')+
                        ', đầu khoảng hỏi đã '+str(elapsed)+' ngày sau lần bón đó; '+relation+' '+n(low)+'–'+n(high)+
                        ' ngày của '+cite(ref)+'. Đây là đối chiếu mốc, chưa xác nhận các điều kiện khác của hướng dẫn.')
                    if selection_by_id[ref['fact_id']]['rendering']=='COMPARISON_ONLY':
                        lines.append('Không đưa lịch '+cite(ref)+' vào phương án trong khoảng đang hỏi vì mốc này chưa khớp; không coi đây là một đợt bón bổ sung.')
        harvest_check=choice['harvest_comparison']
        if harvest_check and harvest_check['reported_date']:
            remaining=harvest_check['days_remaining_start']
            if remaining >= 0:
                comparison='đối chiếu mốc trước thu của '+cite(ref)
                span=harvest_check['source_interval_days']
                if span:
                    label=n(span[0]) if span[0]==span[1] else n(span[0])+'–'+n(span[1])
                    relation={'CLOSER_THAN_SOURCE_PREHARVEST_RANGE':'ngắn hơn',
                        'WITHIN_SOURCE_PREHARVEST_RANGE':'nằm trong',
                        'BEFORE_SOURCE_PREHARVEST_RANGE':'còn xa hơn',
                        'CROSSES_SOURCE_PREHARVEST_RANGE':'khoảng hỏi cắt qua'}.get(harvest_check['status'])
                    if relation: comparison=relation+' mốc '+label+' ngày trước thu của '+cite(ref)
                lines.append('Theo ngày thu dự kiến đã nhập '+datetime.fromisoformat(harvest_check['reported_date']).strftime('%d/%m/%Y')+
                    ', đầu khoảng hỏi còn '+str(remaining)+' ngày tới thu; '+comparison+
                    '. Đây là ngày dự kiến, không tự xác nhận cây đã đạt thu.')
        if choice['context_issues']:
            issue='Thông tin ngày công việc/thu hoạch đang mâu thuẫn hoặc được ghi sau thời điểm đối chiếu; cần xác nhận lại phần ngày đó, không tự chọn một ngày.'
            if issue not in lines: lines.append(issue)
    if separate_schedules:
        lines.append('Chọn lịch đang áp dụng; không ghép các mốc thành nhiều lần bón cùng lúc. '
            'Mốc đợt đầu để đối chiếu lịch sử, không tự thêm một lần bón.')
    context_lines=lines
    if work_needs:
        labels={'IRRIGATION':'tưới nước','DRAINAGE':'thoát nước','FERTILIZATION':'bón/tưới phân',
            'SPRAY':'phun','PEST_MANAGEMENT':'quản lý sâu bệnh','SOWING':'gieo',
            'TRANSPLANTING':'cấy','SHADING':'che nắng'}
        if work_needs['intent']['work_relation']=='ALTERNATIVES':
            context_lines.insert(0,'Bạn đang cân nhắc '+ ' hoặc '.join(labels[w] for w in work_needs['intent']['requested_work'])+
                '; cần đối chiếu từng phương án, không tự hiểu là phải thực hiện tất cả.')
        for need in work_needs['requests']:
            if need['availability']!='SOURCE_REFERENCE_CANDIDATES' and need['work']=='SHADING':
                context_lines.append('Riêng che nắng: chưa có hướng dẫn phù hợp trong các nguồn đang đối chiếu; '
                    'không tự xác định mức che từ nhiệt độ dự báo. Phần kiểm nước và thời tiết dưới đây vẫn dùng để đối chiếu việc tưới.')
    if first and focus['requested_outlook_days'] and (
            dt(first['end'])-dt(first['start'])).total_seconds()<focus['requested_outlook_days']*86400:
        context_lines.insert(0,'Bạn hỏi '+str(focus['requested_outlook_days'])+
            ' ngày tới; phần đối chiếu đang trình bày chỉ từ '+stamp(first['start'])+' đến '+stamp(first['end'])+
            '. Chưa bao quát đủ toàn bộ hạn hỏi; không suy phần ngày còn lại là không mưa hoặc đủ điều kiện gieo.')
    if spray_context:
        kind=spray_context['spray_kind']
        lead={'unspecified':'Bạn định phun thuốc bảo vệ thực vật, phân bón lá hay nước? Mỗi việc cần căn cứ khác nhau; dưới đây là thời tiết đã có để bạn đối chiếu.',
            'pesticide':'Về phun thuốc: đối chiếu các khoảng mưa và gió dưới đây với nhãn của đúng sản phẩm trước khi chọn giờ. Hướng dẫn quan sát/IPM không thay thế điều kiện phun của sản phẩm.',
            'foliar_fertilizer':'Về phun phân bón lá: dùng hướng dẫn của đúng sản phẩm để đối chiếu thời tiết dưới đây; lịch bón gốc không thay thế hướng dẫn phun lên lá.',
            'water':'Về phun nước lên lá: đây là việc khác với tưới gốc và phun thuốc. Thời tiết dưới đây giúp đối chiếu, còn cách phun cần hướng dẫn phù hợp với mục đích.'}[kind]
        context_lines.insert(0,lead)
        remaining=spray_context['days_to_reported_harvest']
        if kind=='pesticide' and remaining is not None and remaining>=0:
            context_lines.insert(1,'Ở đầu khoảng định phun, theo kế hoạch đã nhập còn '+str(remaining)+
                ' ngày tới thu. Cần đối chiếu thời gian cách ly của đúng sản phẩm với ngày thu; không lấy mốc ngừng bón phân làm thời gian cách ly thuốc.')
        elif (kind=='unspecified' and work_needs and work_needs.get('schema_version')=='work_roles_v2'
              and remaining is not None and remaining>=0):
            # A known farm date survives uncertainty about application material.
            # This is a conditional product-label check, not an invented PHI.
            context_lines.insert(1,'Ở đầu khoảng định phun, theo kế hoạch đã nhập còn '+str(remaining)+
                ' ngày tới thu. Nếu định phun thuốc bảo vệ thực vật, cần đối chiếu thời gian cách ly '
                'của đúng sản phẩm với ngày thu; chưa rõ chất phun không làm mất mốc thu đã nhập.')
    lines=[];restriction_lines=[]
    for ref in selected:
        disposition=selection_by_id[ref['fact_id']]
        if disposition['rendering']=='COMPARISON_ONLY':
            # Existing age/event comparisons above retain their numeric clocks.
            # Leaf-only mismatches need an explicit explanation too. The full
            # source and its conditions remain immutable in selected_references.
            leaf=choice_by_id[ref['fact_id']]['leaf_comparison']
            if leaf and leaf['status']=='INPUT_OBSERVATION_OUTSIDE_RANGE':
                context_lines.append('Quan sát đã nhập là '+str(leaf['observed_at_input'])+
                    ' lá thật, ngoài mốc '+leaf_label(leaf)+
                    ' của '+cite(ref)+'; không đưa hướng dẫn này vào phương án hiện tại.')
            elif leaf:
                context_lines.append('Mốc lá riêng của '+cite(ref)+': '+leaf_label(leaf)+
                    '; không suy số lá từ tuổi cây.'+
                    (' Quan sát đã nhập là '+str(leaf['observed_at_input'])+' lá thật, khớp riêng mốc lá, không làm thay đổi kết luận về mốc tuổi.'
                     if leaf['status']=='INPUT_OBSERVATION_WITHIN_RANGE' else
                     ' Hiện đã nhập '+str(leaf['observed_at_input'])+' lá thật; cần kiểm lại ở ngày định làm.'
                     if leaf['status']=='WORK_DATE_OBSERVATION_NOT_ESTABLISHED' else ''))
            disposition['comparison_citation']=cite(ref)
            continue
        status = checks.get(ref['fact_id'],{}).get('status')
        prefix = ''
        if status in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','WITHIN_SOURCE_WINDOW','CROSSES_SOURCE_WINDOW'}:
            relation = {'BEFORE_SOURCE_WINDOW':'chưa tới','AFTER_SOURCE_WINDOW':'đã qua',
                'WITHIN_SOURCE_WINDOW':'nằm trong','CROSSES_SOURCE_WINDOW':'cắt qua ranh giới'}[status]
            prefix = f"Tuổi cây trong khoảng hỏi {relation} mốc {age_window(ref)} của lịch này. "
        instruction = farmer_terms(ref['source_instruction'])
        conditions = list(dict.fromkeys(ref['source_conditions']+ref['contraindications']))
        scope_labels = {'planting_method':'cách trồng', 'production_system':'hệ canh tác',
            'production_goal':'mục tiêu thu hoạch','variety':'giống',
            'cultivar_group_transfer':'nhóm giống trong nguồn','research_protocol_transfer':'khả năng áp dụng kết quả thí nghiệm tại ruộng'}
        pending=[k for k in ref['pending_scope'] if k!='generic_source_context']
        if pending:
            conditions.append('Cần đối chiếu '+', '.join(scope_labels.get(k,k) for k in pending)+'.')
        if 'generic_source_context' in ref['pending_scope']:
            conditions.append('Đây là tài liệu hướng dẫn chung cho rau; chưa xác nhận riêng cho cây và hệ trồng tại ruộng này, không tự xác lập lịch bón hoặc chứng nhận đạt chuẩn.')
        text = prefix+instruction+' '+cite(ref)
        if separate_schedules and ref['practice_type']=='FERTILIZATION':
            role = choice_by_id[ref['fact_id']]['role']
            text = {
                'AGE_SCHEDULE':'Theo tuổi cây',
                'AFTER_EVENT_SCHEDULE':'Sau lần bón đã làm',
                'FIRST_PHASE_REFERENCE':'Mốc đợt đầu',
                'PRE_HARVEST_RESTRICTION':'Trước thu hoạch',
                'MATERIAL_PREREQUISITE':'Kiểm tra vật tư',
                'WORK_INSTRUCTION':'Điều kiện khác',
            }[role]+': '+text
        timing = care_timing_reference(dict(care_group=('fertilization' if ref['practice_type']=='FERTILIZATION' else
            'watering' if ref['practice_type'] in {'WATERING','WATERING_CHECK'} else ''),
            canonical_fact_context_json=json.dumps(dict(structured_practice=dict(
                timing=ref['source_timing'],trigger_conditions=ref['triggers'])))),request)
        if timing and not prefix:
            text+='\nMốc của nguồn: '+farmer_terms(timing).rstrip('.')+'.'
        if work_needs and ref['fact_id'] in work_needs['preparation_reference_ids']:
            before_lifting=ref['triggers'].get('hours_before_lifting')
            if isinstance(before_lifting,list) and len(before_lifting)==2 and all(number(v) for v in before_lifting):
                text+=('\nMốc chuẩn bị của nguồn: '+n(before_lifting[0])+'–'+n(before_lifting[1])+
                    ' giờ trước khi nhổ cây; tính từ giờ định nhổ, không phải khoảng hoãn chung sau mưa.')
        leaves=ref['triggers'].get('true_leaf_count')
        if isinstance(leaves,list) and len(leaves)==2 and all(number(v) for v in leaves):
            text+='\nDấu hiệu nguồn yêu cầu: '+n(leaves[0])+'–'+n(leaves[1])+' lá thật; cần đếm trên cây, không suy từ tuổi.'
            leaf_check=choice_by_id[ref['fact_id']]['leaf_comparison']
            if leaf_check['status']=='INPUT_OBSERVATION_OUTSIDE_RANGE':
                text+=' Quan sát đã nhập là '+str(leaf_check['observed_at_input'])+' lá thật, ngoài khoảng này; không coi mốc lá đã khớp.'
            elif leaf_check['status']=='INPUT_OBSERVATION_WITHIN_RANGE':
                text+=' Quan sát đã nhập là '+str(leaf_check['observed_at_input'])+' lá thật, khớp riêng dấu hiệu lá; các điều kiện khác vẫn phải đối chiếu.'
            elif leaf_check['status']=='WORK_DATE_OBSERVATION_NOT_ESTABLISHED':
                text+=' Hiện đã nhập '+str(leaf_check['observed_at_input'])+' lá thật; cần kiểm lại ở ngày định làm, không giữ nguyên số lá hiện tại cho ngày đó.'
        elif choice_by_id[ref['fact_id']]['leaf_comparison'] is not None:
            leaf_check=choice_by_id[ref['fact_id']]['leaf_comparison']
            text+='\nDấu hiệu nguồn yêu cầu: '+leaf_label(leaf_check)+'; cần kiểm trên cây ở ngày định làm, không suy từ tuổi.'
            if leaf_check['observed_at_input'] is not None:
                text+=' Đã nhập '+str(leaf_check['observed_at_input'])+' lá thật; '+(
                    'khớp riêng mốc lá, chưa xác nhận các điều kiện khác.' if leaf_check['status']=='INPUT_OBSERVATION_WITHIN_RANGE'
                    else 'cần kiểm lại ở ngày định làm, không tự giữ số lá hiện tại cho ngày đó.')
        for condition in conditions:
            display=farmer_terms(reference_note(condition))
            shared_conditions.setdefault(display,[]).append(cite(ref))
        if choice_by_id[ref['fact_id']]['role']=='PRE_HARVEST_RESTRICTION':restriction_lines.append(text)
        else:lines.append(text)
    if harvest and harvest in cited:
        lines.append('Nguồn thu hoạch tham khảo nêu '+age_window(harvest)+' '+cite(harvest)+
            '; đây là khoảng riêng của nguồn, không tự xác nhận ngày thu hoạch của ruộng.')
    weather_lines = []
    if needs_weather and first:
        w = first['weather']; rain = w['rain']
        weather_lines.append('Khoảng dự báo: '+stamp(first['start'])+' – '+stamp(first['end'])+'.')
        if rain['coverage']=='complete' and number(rain['total']):
            weather_lines.append(f"Tổng mưa dự báo {n(rain['total'])} mm, tương đương {n(rain['total'])} lít/m² trong cả khoảng.")
            trace['weather_facts'].append(dict(metric='rain_total_mm',value=rain['total'],candidate_id=first['candidate_id']))
            wet = [r for r in rain['intervals'] if number(r.get('value')) and r['value']>0]
            # Native positive intervals; do not claim every hour between them is wet.
            groups = []
            for row in wet:
                if groups and groups[-1][1]==row['start']: groups[-1][1]=row['end']
                else: groups.append([row['start'],row['end']])
            if groups: weather_lines.append('Các khoảng có mưa: '+'; '.join(stamp(a)+' – '+stamp(b) for a,b in groups)+'.')
        else: weather_lines.append('Mưa chưa phủ đủ khoảng hỏi; chưa có tổng mưa hợp lệ để chọn lịch theo mưa.')
        mos=w['provenance']['mos_separate']
        if rain['coverage']!='complete' and mos['status'] in {'available','partial'}:
            # Keep native MOS intervals separate from the incomplete hourly/day
            # total. No interpolation, day total or approval from six-hour rain.
            for row in mos['rain']['intervals']:
                if number(row.get('value')):
                    weather_lines.append('Riêng dự báo mô hình hiệu chỉnh: '+n(row['value'])+' mm trong '+
                        stamp(row['start'])+' – '+stamp(row['end'])+'; không phải tổng mưa cả ngày.')
        for key,label,unit in [('temperature','Nhiệt độ không khí','°C'),
            ('relative_humidity','Độ ẩm không khí','%'),('wind','Tốc độ gió','m/s'),('gust','Gió giật','m/s')]:
            row = w[key]
            if number(row['min']) and number(row['max']):
                weather_lines.append(f"{label} trong các mốc có dữ liệu: {n(row['min'])}–{n(row['max'])} {unit}.")
                trace['weather_facts'].append(dict(metric=key,min=row['min'],max=row['max'],candidate_id=first['candidate_id']))
        if w['relative_humidity']['sample_count']:
            weather_lines.append('Độ ẩm không khí không xác nhận độ ẩm đất.')
        if tasks & {'WATER','HEAT','LIGHT','TEMPERATURE'} and number(w['radiation']['energy_j_m2']):
            weather_lines.append('Tổng năng lượng bức xạ sóng ngắn dự báo: '+n(w['radiation']['energy_j_m2']/1e6)+' MJ/m².')
        if 'WATER' in tasks and w['et0']['coverage']=='complete' and number(w['et0']['total']):
            weather_lines.append('Bốc thoát hơi tham chiếu ET0: '+n(w['et0']['total'])+' mm; không phải lượng tưới riêng cho cây.')
        if 'WIND' in tasks and not w['wind']['sample_count'] and not mos.get('wind_samples'):
            weather_lines.append('Chưa có mẫu gió phù hợp để đối chiếu việc che chắn.')
        weather_lines.append('Dự báo không thay thế quan sát ngoài ruộng.')
    alternatives = []
    selected_ids = {r['fact_id'] for r in selected}
    for alternative in dossier['age_window_alternatives'] if needs_weather else []:
        if alternative['fact_id'] not in selected_ids: continue
        for c in candidates[1:]:
            if c['candidate_id'] in alternative['candidate_ids']:
                alternatives.append(stamp(c['start'])+f": cây {c['age_start_days']} "+age_names.get(c['age_basis'],'ngày tuổi')+
                    '; khớp riêng mốc tuổi của '+cite(next(r for r in selected if r['fact_id']==alternative['fact_id']))+
                    ('; chưa đủ tổng mưa cho khoảng này.' if c['weather']['rain']['coverage']!='complete' else
                     '; tổng mưa '+n(c['weather']['rain']['total'])+' mm.'))
    answer = '\n\n'.join(context_lines)
    if weather_lines: answer+=('\n\n' if answer else '')+'Thời tiết trong khoảng hỏi:\n'+'\n'.join(weather_lines)
    if lines: answer+=('\n\n' if answer else '')+'Đối chiếu hướng dẫn theo công việc:\n\n'+'\n\n'.join(lines)
    if restriction_lines:answer+='\n\nGiới hạn trước thu hoạch, không phải một đợt làm thêm:\n\n'+'\n\n'.join(restriction_lines)
    if shared_conditions:
        answer+='\n\nĐiều kiện của từng hướng dẫn:\n'+'\n'.join(
            ' '.join(dict.fromkeys(members))+': '+condition for condition,members in shared_conditions.items())
    if alternatives: answer+='\n\nNgày để đối chiếu thêm, chưa phải đề nghị dời lịch:\n'+'\n'.join(dict.fromkeys(alternatives))
    follow = []
    missing_inputs={key for c in choices if c['fact_id'] in {r['fact_id'] for r in instruction_refs}
                    for key in c['missing_inputs']}
    relevant_clarifications=[c['question'] for c in dialogue_clarifications if
        c['work_type']=='FERTILIZATION' and missing_inputs & {'FIRST_TOPDRESS_DATE','PREVIOUS_FERTILIZATION_DATE'} or
        c['work_type']=='HARVEST' and 'PLANNED_HARVEST_DATE' in missing_inputs]
    if relevant_clarifications:follow.extend(dict.fromkeys(relevant_clarifications))
    if 'FIRST_TOPDRESS_DATE' in missing_inputs and 'FERTILIZATION' not in acknowledged_unknown and not absent_anchors and not relevant_clarifications:
        follow.append('Bạn đã bón thúc lần đầu chưa; nếu rồi, vào ngày nào và dùng loại phân gì?')
    elif missing_inputs & {'PREVIOUS_FERTILIZATION_DATE','FERTILIZATION_HISTORY'} and 'FERTILIZATION' not in acknowledged_unknown and not absent_anchors and not relevant_clarifications:
        follow.append('Ngày bón gần nhất và loại phân đã dùng là gì?')
    if any(r['triggers'].get('soil_moisture_observation_required') for r in instruction_refs): follow.append('Đất hiện khô, còn ẩm hay đọng nước?')
    if any('planting_method' in r['pending_scope'] for r in instruction_refs): follow.append('Cây được gieo trực tiếp hay cấy cây con?')
    if work_needs and any(c['leaf_comparison'] and
        c['leaf_comparison'].get('required_kind')=='SOURCE_LIST_OF_COUNTS' and
        'TRUE_LEAF_OBSERVATION_AT_WORK_TIME' in c['missing_inputs'] for c in choices):
        follow.append('Ở ngày định làm, cần kiểm số lá thật trên cây để đối chiếu mốc của nguồn; tuổi cây chưa xác nhận số lá.')
    if 'WATER' in tasks and re.search(r'bao nhieu|\blit\b|luong nuoc',fold(request.question)):
        follow.append('Chưa xác định số lít cần tưới từ các nguồn này; cần diện tích, cách tưới và tình trạng ẩm đất.')
    if 'FERTILIZATION' in tasks and re.search(r'6\s*(?:gio|h\b)',fold(request.question)):
        follow.append('Hồ sơ chưa xác lập thời gian hoãn chung 6 giờ; cần hướng dẫn của loại phân và dự báo đúng khoảng định bón.')
    if 'SPRAY' in tasks:
        follow.append({'unspecified':'Cho biết chất định phun và mục đích để chọn đúng nguồn hướng dẫn.',
            'pesticide':'Cần tên sản phẩm/nhãn và đối tượng cần xử lý để kiểm điều kiện phun, khoảng tránh mưa và thời gian cách ly; không tự chọn thuốc hoặc liều từ dự báo.',
            'foliar_fertilizer':'Cần nhãn hoặc hướng dẫn của phân bón lá để kiểm điều kiện phun và khoảng tránh mưa.',
            'water':'Cho biết mục đích phun nước; chưa xác định lượng phun từ dự báo hoặc từ hướng dẫn tưới gốc.'}[spray_context['spray_kind']])
    elif 'PEST' in tasks:
        follow.append('Hồ sơ này chưa xác định thuốc, liều hoặc xác suất bệnh; cần xác minh nguyên nhân và hướng dẫn phù hợp trước khi chọn thuốc.')
    if follow: answer+='\n\nĐể chốt điều kiện còn thiếu: '+' '.join(follow)
    if acknowledged_unknown & {'FERTILIZATION','HARVEST'}:
        answer+='\n\nBạn đã cho biết chưa rõ '+', '.join(label for task,label in [('FERTILIZATION','ngày bón trước'),
            ('HARVEST','kế hoạch thu')] if task in acknowledged_unknown)+'. Phần mốc phụ thuộc thông tin đó vẫn chưa tính được; không tự điền ngày.'
    if 'FIRST_TOPDRESS_DATE' in absent_anchors:
        answer+='\n\nBạn cho biết chưa bón thúc đầu; lịch tính từ lần thúc đầu đã làm chưa có ngày gốc để áp dụng, không coi là cần bón thêm một đợt.'
    if cited:answer+='\n\nNguồn tham khảo:\n'+'\n'.join(cite(r)+' Tài liệu gốc; '+
        str(r['locator'].get('locator') or r['locator'])+'\n'+r['source_url'] for r in cited)
    trace.update(changed=answer!=baseline_answer,selected_references=deepcopy(cited),
        omitted_references=[dict(fact_id=r['fact_id'],reason='DISPLAY_BUDGET_OR_NOT_SELECTED_TASK_DEPENDENCY')
                            for r in refs if r not in cited],selection_budget_per_task=2,
        primary_reference_ids=sorted(primary_ids))
    for omission in trace['omitted_references']:
        if omission['fact_id'] in excluded: omission['reason']=excluded[omission['fact_id']]
    if work_needs:
        present={r['fact_id'] for r in trace['omitted_references']}
        trace['omitted_references'].extend(dict(fact_id=fid,reason=reason)
            for fid,reason in work_needs['omitted_references'].items() if fid not in present)
    trace['weather_requested_for_scheduling']=needs_weather
    trace['schedule_choices']=choices
    trace['evidence_selection']=selection
    trace['separate_fertilizer_schedules']=separate_schedules
    return dict(answer=answer,trace=trace)
def number(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
def n(value):return f'{value:.2f}'.rstrip('0').rstrip('.').replace('.',',')
def dt(value):return datetime.fromisoformat(value.replace('Z','+00:00')) if isinstance(value,str) else value

def intent(question):
    text=fold(question)
    if re.search(r'\bsau (?:dot )?mua\b|\bvua\b.*\bmua\b|\bmua\b.*\b(?:ung|mac benh)\b',text):return 'post_rain'
    if re.search(r'phun|nhan thuoc',text):return 'spraying'
    if re.search(r'gio thap|it gio|ve gio va mua',text):return 'wind_window'
    if re.search(r'rua troi|sau gio bon|phan.*bi rua',text):return 'washoff'
    if re.search(r'\bbon\b|\btuoi\s+phan\b',text):return 'fertilization'
    if re.search(r'thu hoach|thu rau|thu cay',text):return 'harvest'
    if re.search(r'\btuoi\b',text):return 'irrigation'
    if 'trồng' in question.casefold() or re.search(r'\bgieo\b|thoi diem trong|hat nay mam',text):return 'sowing'
    if re.search(r'nhiet do.*cao|nong|nhiet.*thap|lanh',text):return 'temperature'
    if re.search(r'ke hoach|can chu y|cac moc|cong viec|hai tuan|van de gi',text):return 'outlook'
    return None

def timeline(weather,hourly,research=None):
    """One source per answer; no interval splitting or cross-provider fusion."""
    points=[]
    if research is not None:
        if research.get('error') or research.get('mode')!='shadow':return [],None
        weather=research['display_context'];derived={dt(r['valid_time']):r for r in research.get('derived',{}).get('values',[]) if r.get('valid_time')}
        grouped={}
        for row in weather.values:
            item=grouped.setdefault(row.valid_time,dict(time=row.valid_time,start=None,end=None,rain=None,temperature=None,wind=None))
            if row.target=='tp':item.update(start=row.interval_start,end=row.interval_end,rain=row.corrected_value)
            if row.target=='2t':item['temperature']=row.corrected_value-(273.15 if row.unit=='K' else 0)
        for time,item in grouped.items():item['wind']=derived.get(time,{}).get('wind_speed_10m_m_s')
        points=list(grouped.values());source='selected_six_hour_forecast'
    elif hourly and hourly.status in {'available','partial'}:
        points=[dict(time=p.valid_time,start=p.precipitation_interval_start,end=p.precipitation_interval_end,
            rain=p.precipitation_mm,temperature=p.temperature_c,wind=p.wind_speed_m_s) for p in hourly.points]
        source='selected_hourly_forecast'
    else:return [],None
    left,right=weather.requested_start,weather.requested_end
    if not left or not right:return [],None
    points=[p for p in points if p['start'] is not None and p['end'] is not None and p['end']>left and p['start']<right]
    return sorted(points,key=lambda p:p['time']),source

def period(points,left,right):
    rows=[p for p in points if p['start']>=left and p['end']<=right and p['end']>p['start'] and number(p['rain']) and p['rain']>=0]
    rows.sort(key=lambda p:p['start'])
    valid=all(a['end']<=b['start'] for a,b in zip(rows,rows[1:]))
    hours=sum((p['end']-p['start']).total_seconds()/3600 for p in rows) if valid else 0
    requested=(right-left).total_seconds()/3600
    temps=[p['temperature'] for p in points if left<=p['time']<right and number(p['temperature'])]
    winds=[p['wind'] for p in points if left<=p['time']<right and number(p['wind'])]
    return dict(start=left.isoformat(),end=right.isoformat(),rain_mm=sum(p['rain'] for p in rows) if rows and valid else None,
        covered_hours=hours,requested_hours=requested,complete=bool(rows and valid and abs(hours-requested)<1e-8),
        temperature_min=min(temps) if temps else None,temperature_max=max(temps) if temps else None,
        wind_max=max(winds) if winds else None)

def weather_comparison(question,weather,hourly,research=None):
    points,source=timeline(weather,hourly,research)
    if not points:return None
    if research:weather=research['display_context']
    left,right=weather.requested_start,weather.requested_end
    days=[];day=left.astimezone(LOCAL).replace(hour=0,minute=0,second=0,microsecond=0)
    while day<right:
        start=max(day,left);end=min(day+timedelta(days=1),right)
        days.append(dict(date=day.strftime('%d/%m'),**period(points,start,end)));day+=timedelta(days=1)
    full=period(points,left,right)
    return dict(source=source,days=days,whole_window=full,points=points)

def public_text(text):
    """Known interface vocabulary only; conditions, numbers and citations stay."""
    text=text.replace('\r\n','\n').replace('\r','\n')
    text=re.sub(r'\b(?:Surface L8_neighbor/M0; trạng thái khởi tạo IFS; tham số xác suất đã khóa)\b','Bản dự báo xu hướng',text)
    replacements={'điểm lưới AI':'điểm dự báo gần vườn','Tổng mưa AI':'Tổng mưa dự báo',
        'RH suy từ T/Td':'Độ ẩm không khí','Tốc độ gió 10 m suy từ u/v':'Tốc độ gió',
        'giữ unavailable':'chưa có ước tính','cửa sổ':'khoảng thời gian','(DAS)':'','(DAT)':'','(DAC)':'','mô hình dự báo':'dự báo',
        'Chưa có đại lượng được nghiệm thu đúng với chỉ số đang hỏi; không suy hoặc điền số thay thế.':'Chưa có số liệu cho chỉ số này trong khoảng đang hỏi.'}
    for a,b in replacements.items():text=text.replace(a,b)
    text=re.sub(r'(?<=[\w,–-])\n(?=\w)',' ',text)
    text=re.sub(r' +([,.;])',r'\1',text)
    text=re.sub(r'(Với [^,\n]+, )(Kiểm tra|Theo dõi|Quan sát|Đối chiếu|Hạt|Khi|Vào|Ánh sáng)(?=\s)',
                lambda m:m[1]+m[2][0].lower()+m[2][1:],text)
    return re.sub(r' {2,}',' ',text).strip()


def compact_source_conditions(sections):
    """Factor verbatim source-bound lines, retaining all citation memberships.

    Unknown paragraphs stay intact. Different numbers, negation, age origin or
    wording never count as a match. Adopt only a shorter public projection.
    """
    result=deepcopy(sections)
    keys=('main_answer','reasons','steps','conditional_references','notes')
    original={k:deepcopy(result.get(k,'' if k=='main_answer' else [])) for k in keys}
    for key in keys:result.setdefault(key,deepcopy(original[key]))
    blocks=[];records=[]
    for key in keys:
        values=[original[key]] if key=='main_answer' else original[key]
        for index,value in enumerate(values):
            parts=value.split('\n\n');block_index=len(blocks)
            blocks.append((key,index,parts))
            for part_index,part in enumerate(parts):
                lines=part.splitlines()
                match=re.fullmatch(r'Phạm vi và điều kiện của \[(\d+)\]:',lines[0]) if lines else None
                if (match and 0<int(match[1])<=len(result.get('sources',[])) and len(lines)>1
                    and all(line.startswith('– ') for line in lines[1:])):
                    records.append(dict(block=block_index,part=part_index,citation=int(match[1]),lines=lines[1:]))
    memberships={}
    for index,record in enumerate(records):
        for line in set(record['lines']):memberships.setdefault(line,set()).add(index)
    repeated={line:indices for line,indices in memberships.items() if len(indices)>1}
    if not repeated:return result
    groups={};ledger=[]
    for line,indices in sorted(repeated.items()):
        citations=tuple(sorted({records[i]['citation'] for i in indices}))
        groups.setdefault(citations,[]).append(line)
        ledger.append(dict(condition=line,citations=list(citations),original_occurrences=len(indices)))
    for record in records:
        keep=[line for line in record['lines'] if line not in repeated]
        parts=blocks[record['block']][2]
        parts[record['part']]=('Phạm vi và điều kiện của ['+str(record['citation'])+']:\n'+'\n'.join(keep)) if keep else ''
    for key,index,parts in blocks:
        value='\n\n'.join(part for part in parts if part)
        if key=='main_answer':result[key]=value
        else:result[key][index]=value
    for key in keys[1:]:result[key]=[v for v in result[key] if v]
    common=['Điều kiện chung của '+' '.join(f'[{n}]' for n in ids)+':\n'+'\n'.join(lines)
            for ids,lines in groups.items()]
    result['reasons'].extend(common)
    def size(value):return sum(len(value[k]) if k=='main_answer' else sum(map(len,value[k])) for k in keys)
    if size(result)>=size(original):return deepcopy(sections)
    result['condition_compaction_original_sections']=original
    result['source_condition_compaction']=dict(ledger=ledger,characters_before=size(original),characters_after=size(result),
        policy='Exact line only; original citation memberships retained; no inferred equivalence')
    return result

def task_reference_groups(sections,request):
    """Group complete existing references; exact reviewed wording only.

    Changed/unknown notes stay verbatim, and the original public paragraphs
    remain in trace. Numbers are references, never new field action rules.
    """
    result=deepcopy(sections);text=fold(request.question)
    water=intent(request.question)=='irrigation'
    cover=bool(re.search(r'che chan|che mua',text) and re.search(r'\bmua\b|\bgio\b',text)
               and intent(request.question) not in {'irrigation','fertilization','spraying','washoff'})
    harvest=intent(request.question)=='harvest'
    if not (water or cover or harvest) or not result.get('sources'):return result
    original={k:deepcopy(result.get(k)) for k in ('main_answer','reasons','conditional_references','notes')}
    equivalents={
        'Điều kiện nguồn: Xác nhận ngày cấy; quan sát cây tại ruộng.':
            'Xác nhận ngày cấy và quan sát cây tại ruộng.',
        'Điều kiện nguồn: Có quan sát cây bệnh; kiểm tra độ ẩm đất và tình trạng lá trước khi điều chỉnh tưới.':
            'Chỉ điều chỉnh tưới theo hướng dẫn bệnh sau khi thấy bệnh và kiểm tra ẩm đất, lá.',
        'Hạn chế nguồn: Không suy cây bệnh từ dự báo ẩm hoặc mưa và không tự ngừng mọi tưới khi cây đang thiếu nước.':
            'Mưa/ẩm dự báo không xác nhận bệnh; không ngừng mọi tưới nếu cây thiếu nước.',
        'Xà lách ăn lá theo hướng dẫn tại Bắc Carolina; chưa có tuổi sau gieo, sau cấy hoặc giai đoạn cụ thể.':
            'Nguồn Bắc Carolina: xà lách ăn lá, chưa có tuổi từ gieo/cấy hoặc giai đoạn cụ thể.',
        'Tham khảo tại Hoa Kỳ; không suy tình trạng khô của ruộng chỉ từ dự báo, giống và mùa vụ tại Việt Nam có thể khác.':
            'Nguồn Hoa Kỳ; giống/mùa Việt Nam có thể khác, dự báo không xác nhận đất khô.',
        'Cải cúc Glebionis coronaria/Chrysanthemum coronarium; rau ăn lá trồng đất; phạm vi quy trình nguồn.':
            'Phạm vi nguồn: cải cúc (Glebionis coronaria/Chrysanthemum coronarium) trồng đất lấy lá.',
        'Không có lượng nước, ETc hoặc ngưỡng đất; dự báo khô không chứng minh cây thiếu nước.':
            'Nguồn chưa có lượng tưới, ETc (bốc thoát hơi của cây) hoặc ngưỡng ẩm đất; dự báo khô chưa xác nhận thiếu nước.',
        'Điều kiện nguồn: Quan sát đất, kiểm tra hệ thống tưới và xác nhận nhu cầu cây.':
            'Quan sát đất, kiểm tra hệ thống tưới và nhu cầu nước của cây.',
        'Điều kiện nguồn: Xác nhận ngày gieo, quan sát cây và lượng nước tại ruộng.':
            'Xác nhận ngày gieo; quan sát cây và lượng nước tại ruộng.',
        'Hạn chế nguồn: Cần kiểm tra giống, điều kiện đất và quy trình tại Hoài Nhơn trước khi áp dụng.; Không suy đất thiếu ẩm hoặc lượng tưới từ dự báo; không dùng lá nhỏ như chẩn đoán duy nhất.':
            'Kiểm tra giống, đất và quy trình tại Hoài Nhơn; không suy đất thiếu ẩm/lượng tưới từ dự báo hoặc chỉ chẩn đoán bằng lá nhỏ.',
        'Nguồn chưa xác định đây là độ ẩm không khí, độ ẩm đất, phần trăm sức chứa ẩm đồng ruộng hay đại lượng khác; không dùng làm ngưỡng đối chiếu thời tiết.':
            'Chưa rõ là ẩm không khí, ẩm đất, % sức chứa ẩm đồng ruộng hay đại lượng khác; không dùng đối chiếu thời tiết.',
    }
    result['notes']=[equivalents.get(n,n) for n in result.get('notes',[])]
    ledger=[{'original':a,'display':b} for a,b in zip(original['notes'] or [],result['notes']) if a!=b]
    if water and result.get('irrigation_reading_original_sections'):
        measured=[];care=[]
        for block in result.get('reasons',[]):
            if block.startswith(('Lượng bốc thoát hơi nước','Nguồn ghi độ ẩm đất','Nguồn ghi cải cúc ưa ẩm')):measured.append(block)
            else:care.append(block)
        if measured:
            result['reasons']=care
            result['conditional_references']=[*measured,*result.get('conditional_references',[])]
            result.setdefault('section_labels',{}).update(reasons='Chăm sóc cần đối chiếu tại ruộng',
                conditional_references='Số liệu nguồn; chưa dùng để tính lượng tưới')
        # Attach only these reviewed, unambiguous condition bundles. Do not
        # replicate generic notes under every source or guess unfamiliar links.
        bundles={
            'Quan sát xà lách mới cấy': ['Xác nhận ngày cấy và quan sát cây tại ruộng.'],
            'Khi cây có dấu bệnh tại ruộng': [
                'Chỉ điều chỉnh tưới theo hướng dẫn bệnh sau khi thấy bệnh và kiểm tra ẩm đất, lá.',
                'Mưa/ẩm dự báo không xác nhận bệnh; không ngừng mọi tưới nếu cây thiếu nước.'],
            'Nhiệt độ cao (70 đến 80 °F)': [
                'Nguồn Bắc Carolina: xà lách ăn lá, chưa có tuổi từ gieo/cấy hoặc giai đoạn cụ thể.',
                'Nguồn Hoa Kỳ; giống/mùa Việt Nam có thể khác, dự báo không xác nhận đất khô.'],
            'Kiểm tra ẩm đất và biểu hiện lá cải cúc': [
                'Nguồn chưa có lượng tưới, ETc (bốc thoát hơi của cây) hoặc ngưỡng ẩm đất; dự báo khô chưa xác nhận thiếu nước.',
                'Quan sát đất, kiểm tra hệ thống tưới và nhu cầu nước của cây.',
                'Kiểm tra giống, đất và quy trình tại Hoài Nhơn; không suy đất thiếu ẩm/lượng tưới từ dự báo hoặc chỉ chẩn đoán bằng lá nhỏ.'],
            'Theo dõi cây cải cúc mới gieo': ['Xác nhận ngày gieo; quan sát cây và lượng nước tại ruộng.'],
        }
        for prefix,conditions in bundles.items():
            indices=[i for i,b in enumerate(result['reasons']) if b.startswith(prefix)]
            if len(indices)==1 and all(n in result['notes'] for n in conditions):
                result['reasons'][indices[0]]+='\n'+'\n'.join('– '+n for n in conditions)
                result['notes']=[n for n in result['notes'] if n not in conditions]
        duplicate='Chưa rõ là ẩm không khí, ẩm đất, % sức chứa ẩm đồng ruộng hay đại lượng khác; không dùng đối chiếu thời tiết.'
        moisture='Nguồn ghi cải cúc ưa ẩm và nêu mức 70- 80%, nhưng chưa xác định là độ ẩm không khí hay đất, cũng chưa rõ cơ sở tính phần trăm. Chưa dùng mức này làm ngưỡng tưới hoặc đối chiếu dự báo.'
        merged='Nguồn mô tả cải cúc ưa ẩm và nêu 70- 80%, nhưng chưa rõ cơ sở tính hay đại lượng (ẩm không khí, ẩm đất, % sức chứa ẩm đồng ruộng hoặc đại lượng khác). Chưa dùng làm ngưỡng tưới hoặc đối chiếu thời tiết.'
        if duplicate in result['notes']:
            for i,block in enumerate(result.get('conditional_references',[])):
                match=re.fullmatch(re.escape(moisture)+r'(\s+\[\d+\].*)',block,flags=re.S)
                if match:
                    result['conditional_references'][i]=merged+match[1]
                    result['notes'].remove(duplicate)
                    ledger.append({'original':moisture+'\n'+duplicate,'display':merged})
                    break
    if cover and not result.get('steps'):
        weather=[];before=[result['main_answer']];after=[]
        for block in [*result.get('reasons',[]),*result.get('conditional_references',[])]:
            if not re.search(r'\[\d+\]',block) and block.startswith(('Dự báo mưa','Chưa có mẫu gió','Chưa đủ dữ liệu thời tiết','Trong khoảng ')):weather.append(block)
            elif re.search(r'^(?:Nếu đã quan sát|Khi quan sát).*\b(?:ngập|úng)\b',block):after.append(block)
            else:before.append(block)
        if weather:
            result['main_answer']='\n\n'.join(weather)
            result['reasons']=before;result['conditional_references']=after
            if after:
                retained=[];attached=[]
                for note in result['notes']:
                    if note.startswith('Hướng dẫn sau ngập của Lâm Đồng ') or note=='Hạn chế nguồn: Mưa dự báo không chứng minh ruộng đã ngập; không vào ruộng khi còn nguy hiểm.':attached.append(note)
                    else:retained.append(note)
                if attached:
                    result['conditional_references'][-1]+='\n\nĐiều kiện và giới hạn sau ngập:\n'+'\n'.join('– '+n.replace('. ','.\n– ') for n in attached)
                    result['notes']=retained
            result.setdefault('section_labels',{}).update(reasons='Che chắn và thoát nước trước mưa; đối chiếu điều kiện nguồn',
                conditional_references='Chỉ khi đã quan sát ruộng úng hoặc ngập')
            result['compact_sections']=['notes']
    if harvest:
        parts=result['main_answer'].split('\n\n')
        first=next((i for i,p in enumerate(parts) if re.search(r'\[\d+\]',p)),None)
        blocks=['\n\n'.join(parts[first:]),*result.get('reasons',[])] if first is not None else []
        canh=[p for p in blocks if 'Tham khảo cải canh:' in p];be=[p for p in blocks if 'Tham khảo cải bẹ:' in p]
        if canh and be and first>0:
            age='– Mốc tuổi nguồn: ngày sau gieo ; không đổi sang mốc tuổi khác hoặc tự gán khoảng giai đoạn.'
            age_forms={age,public_text(age)}
            membership=[]
            for block in blocks:
                if age_forms.intersection(block.splitlines()):
                    membership.extend(re.findall(r'\[\d+\]',block.split('\n\n',1)[0]))
            if len(membership)>1:
                result['notes'].append('Mốc tuổi của '+' '.join(dict.fromkeys(membership))+': ngày sau gieo; không đổi mốc tuổi hoặc tự gán khoảng giai đoạn.')
                blocks=[re.sub(r'(?m)^(?:'+'|'.join(re.escape(a) for a in age_forms)+r')$(?:\n)?','',b) for b in blocks]
                canh=[p for p in blocks if 'Tham khảo cải canh:' in p];be=[p for p in blocks if 'Tham khảo cải bẹ:' in p]
            rest=[p for p in blocks if p not in canh+be]
            result['main_answer']=re.sub(r' +([.;])',r'\1','\n\n'.join(parts[:first]))
            result['reasons']=['Cải canh — giữ riêng các mốc nguồn:\n'+'\n\n'.join(canh),
                'Cải bẹ — không áp dụng mốc này cho cải canh:\n'+'\n\n'.join(be),
                *(['Tham khảo khác, đúng điều kiện từng nguồn:\n'+'\n\n'.join(rest)] if rest else [])]
            result.setdefault('section_labels',{})['reasons']='Đối chiếu riêng từng dạng rau'
    if result!=sections:
        result['task_grouping_original_sections']=original
        result['reviewed_wording_equivalents']=ledger
    return result


def polish_sections(sections,request):
    """Consolidate exact repetition; never infer a new agronomic action.

    Source objects and their conditions remain. Known missing-context scaffolds
    are grouped; repeated conditional actions move with all their conditions
    and citations. Near matches are not merged.
    """
    result=deepcopy(sections)
    if result.get('wording_version')=='source_wording_v8':return result
    if result.get('wording_version')=='source_wording_v7':
        result=compact_source_conditions(result);result['wording_version']='source_wording_v8';return result
    changes=[]
    def identity(text):return re.sub(r'\s+',' ',text).strip().casefold()
    def content(text):return identity(re.sub(r'\[\d+\]','',text)).rstrip(' .;')
    crop_name={'cai_xanh':'cải xanh','xa_lach':'xà lách','rau_muong':'rau muống cạn',
        'ngo':'ngò rí','cai_cuc':'cải cúc'}.get(getattr(request,'crop',None))
    def same_action(title,paragraph):
        # Ignore the trailing citation/scope decoration, not words such as
        # "không" or a different planting method. Substring matches are unsafe.
        body=re.split(r'\s+\[\d+\]',paragraph,maxsplit=1)[0]
        options=[title]+([f'Với {crop_name}, '+title] if crop_name else [])
        return bool(content(title)) and any(content(body)==content(t) for t in options)
    main=result.get('main_answer','');reasons=list(result.get('reasons',[]));remaining=[]
    for item in result.get('conditional_references',[]):
        title,separator,tail=item.partition(' Điều kiện: ')
        paragraphs=main.split('\n\n')
        main_match=next((i for i,t in enumerate(paragraphs) if separator and same_action(title,t)),None)
        if main_match is not None:
            paragraphs[main_match]+=' Điều kiện áp dụng bổ sung: '+tail
            main='\n\n'.join(paragraphs)
            changes.append('conditional_action_merged_into_main_with_conditions')
        else:
            match=next((i for i,t in enumerate(reasons) if separator and same_action(title,t)),None)
            if match is not None:
                reasons[match]+=' Điều kiện áp dụng bổ sung: '+tail
                changes.append('conditional_action_merged_into_reason_with_conditions')
            else:remaining.append(item)
    result.update(main_answer=main,reasons=reasons,conditional_references=remaining)
    condition_text=' '.join([main,*reasons,*remaining]);steps=[]
    from app.services.agronomy.presentation import farmer_wording
    for step in result.get('steps',[]):
        body=step.removeprefix('Trước khi làm: ')
        if step.startswith('Trước khi làm: ') and identity(farmer_wording(body)) in identity(farmer_wording(condition_text)):
            changes.append('duplicate_prerequisite_step_removed')
        else:steps.append(step)
    result['steps']=steps
    text=fold(request.question)
    pest=bool(re.search(r'thuoc|xac suat benh|sau benh|chan doan',text))
    weather_task=bool(re.search(r'hom nay|ngay mai|sang mai|chieu mai|thoi tiet|nhiet do|do am|\bmua\b|\bgio\b|\d+\s*(?:h\b|gio\b)',text))
    missing_fields={
        'Vị trí canh tác để lấy dự báo cho đúng địa điểm.':'vị trí canh tác',
        'Tuổi cây và mốc tính từ gieo, cấy hay lần cắt trước.':'tuổi cây và mốc tính từ gieo, cấy hoặc lần cắt trước',
        'Cách trồng: gieo trực tiếp, cấy cây con hay trồng bằng cành.':'cách trồng (gieo trực tiếp, cấy cây con hoặc bằng cành)',
        'Cách tưới đang dùng.':'cách tưới',
        'Diện tích được tưới.':'diện tích được tưới',
        'Lần bón trước: thời điểm, loại phân và lượng đã dùng nếu có nhật ký.':'thời điểm, loại và lượng phân đã bón theo nhật ký nếu có',
        'Ngày thu hoạch dự kiến để đối chiếu quy trình bón.':'ngày thu hoạch dự kiến để đối chiếu lịch bón',
    }
    notes=[];pending=[]
    for note in result.get('notes',[]):
        if pest and not weather_task and note in {
            'Vị trí canh tác để lấy dự báo cho đúng địa điểm.',
            'Chưa có dự báo phù hợp/còn mới cho khoảng hỏi; chưa chốt lịch chăm sóc từ thời tiết.'}:
            changes.append('weather_scaffold_omitted_for_symptom_question');continue
        if note in missing_fields:pending.append(missing_fields[note]);continue
        if ('Chưa chốt lượng hoặc lịch' in main and note==
            'Chưa xác định lượng hoặc số giờ tưới/bón từ các tham khảo này; cần căn cứ phù hợp trước khi chốt lịch.'):
            changes.append('duplicate_quantity_abstention_removed');continue
        if 'Chưa có khoảng ' in main and note.startswith('Nguồn hiện có mới nêu định tính về '):
            changes.append('duplicate_numeric_gap_notice_removed');continue
        notes.append(note)
    if pending:
        notes.append('Thông tin cần bổ sung: '+'; '.join(dict.fromkeys(pending))+'.')
        changes.append('missing_context_grouped_without_new_requirements')
    result['notes']=list(dict.fromkeys(notes))
    # A question about transferring a production system is not an invitation
    # to print all of the retrieved irrigation advice. Preserve the full public
    # projection in trace, including its restrictions; no new action is granted.
    if (getattr(request,'crop',None)=='rau_muong' and 'thuy sinh' in text
            and re.search(r'rau muong can|\btrong can\b',text)
            and 'thong so' in text and re.search(r'ap dung|dung chung|chuyen',text)
            and not re.search(r'\btuoi\b|\bbon\b|\bphun\b|hom nay|ngay mai|bao nhieu',text)):
        result['scope_comparison_original_sections']={k:deepcopy(result.get(k)) for k in
            ('main_answer','reasons','steps','conditional_references','notes')}
        citations=', '.join(f'[{i+1}]' for i,_ in enumerate(result.get('sources',[])))
        result.update(main_answer='Không áp dụng nguyên thông số thủy sinh cho rau muống cạn; cần nguồn đúng hệ trồng.',
            reasons=[],steps=[],conditional_references=[],
            notes=[f'Các hướng dẫn chăm sóc trồng cạn {citations} không phải bằng chứng để chuyển nguyên thông số từ hệ thủy sinh.'.replace('  ',' ')])
        changes.append('explicit_system_scope_question_without_irrelevant_care_advice')
    # Preserve every condition verbatim; use paragraph boundaries so the
    # actual action and its prerequisites are readable separately.
    if intent(request.question) in {'harvest','fertilization'}:
        def separate_conditions(value):
            return value.replace(' Điều kiện áp dụng bổ sung: ', '\n\nĐiều kiện áp dụng bổ sung: ').replace(' Điều kiện: ', '\n\nĐiều kiện: ')
        result['main_answer']=separate_conditions(result['main_answer'])
        for key in ('reasons','steps','conditional_references'):
            result[key]=[separate_conditions(t) for t in result.get(key,[])]
        result['section_labels']={'reasons':'Các tham khảo thu hoạch khác' if intent(request.question)=='harvest' else 'Đối chiếu lịch bón'}
        changes.append('source_conditions_adjacent_and_separate_paragraphs')
    if intent(request.question)=='fertilization' and result.get('sources') and not result.get('steps'):
        # Reorder whole reference blocks only. This is reading order, not a
        # new field schedule: original actions, restrictions and citations move
        # together, and the direct weather/abstention answer remains first.
        paragraphs=result['main_answer'].split('\n\n')
        first=next((i for i,t in enumerate(paragraphs) if re.search(r'\[\d+\]',t)),None)
        if first is not None and first>0:
            original={k:deepcopy(result.get(k)) for k in ('main_answer','reasons','conditional_references','notes')}
            blocks=['\n\n'.join(paragraphs[first:]),*result.get('reasons',[]),*result.get('conditional_references',[])]
            def phase(block):
                title=fold(re.split(r'\n\n(?:Phạm vi và điều kiện|Điều kiện)',block,maxsplit=1)[0])
                if re.search(r'ngung|truoc thu hoach|truoc khi thu',title):return 3
                if re.search(r'lan (?:thuc )?(?:thu )?(?:hai|2)|dot (?:thu )?hai',title):return 2
                if re.search(r'la that|dot mot|lan (?:thu )?(?:mot|dau|1)',title):return 1
                return 0
            ordered=sorted(blocks,key=phase)
            # Only exact recurring review scaffolds may be factored. Unknown
            # clauses and crop/leaf/age/chemical conditions stay in their block.
            generic={
                'cần đối chiếu mốc tuổi hoặc dấu hiệu phát triển được nguồn nêu',
                'cần kiểm tra mốc công việc và điều kiện của lịch bón nguồn',
                'cần đối chiếu phạm vi và điều kiện áp dụng của tài liệu',
            }
            pattern=r'(?:\n\n)?Điều kiện(?: áp dụng bổ sung)?: ([^\n]+)'
            memberships={clause:set() for clause in generic}
            for index,block in enumerate(ordered):
                for match in re.finditer(pattern,block):
                    body=re.sub(r'\[\d+\]','',match[1]).strip()
                    for clause in body.split('; '):
                        if clause in generic:memberships[clause].add(index)
            shared={clause:indices for clause,indices in memberships.items() if len(indices)>1}
            shared_citations={clause:set() for clause in shared}
            revised=[]
            for index,block in enumerate(ordered):
                def factor(match):
                    tail=match[1];citations=re.findall(r'\[\d+\]',tail)
                    clauses=re.sub(r'\[\d+\]','',tail).strip().split('; ')
                    removed=[c for c in clauses if c in shared and index in shared[c]]
                    if not removed:return match[0]
                    for clause in removed:
                        shared_citations[clause].update(citations)
                        shared_citations[clause].update(re.findall(r'\[\d+\]',block.split('\n\n',1)[0]))
                    remaining=[c for c in clauses if c not in removed]
                    return '\n\nĐiều kiện: '+'; '.join(remaining)+' '+''.join(citations) if remaining else ' '+' '.join(citations)
                revised.append(re.sub(pattern,factor,block))
            groups={}
            for clause in sorted(shared):
                ids=tuple(sorted(shared_citations[clause],key=lambda s:int(s[1:-1])))
                groups.setdefault(ids,[]).append(clause)
            common=['Điều kiện chung cho các tham khảo '+' '.join(ids)+': '+'; '.join(clauses)+'.'
                    for ids,clauses in groups.items()]
            if revised!=blocks or common:
                result['presentation_order_original_sections']=original
                result.update(main_answer='\n\n'.join(paragraphs[:first]),reasons=revised,conditional_references=[])
                result['notes']=[*common,*result.get('notes',[])]
                result['section_labels']['reasons']='Các tham khảo theo mốc bón; chưa phải lịch áp dụng cho ruộng'
                changes.append('whole_fertilizer_references_ordered_without_new_schedule')
                if common:changes.append('exact_generic_conditions_shared_with_citation_binding')
    # Quantity questions should not bury the existing follow-up beneath a
    # catalogue of sources. Apply only to this explicit missing-context answer:
    # an authorized plan, an unknown lead, or a mixed fertilizer task stays as is.
    abstention='Chưa chốt lượng hoặc lịch tưới cho ruộng này vì còn thiếu thông tin canh tác.'
    paragraphs=result['main_answer'].split('\n\n')
    quantity=bool(re.search(r'\blit\b|bao nhieu|luong nuoc',text))
    if (intent(request.question)=='irrigation' and quantity and pending
            and paragraphs[0]==abstention and result.get('sources')
            and not result.get('steps') and len(paragraphs)>1
            and re.search(r'\[\d+\]',paragraphs[1])):
        original={k:deepcopy(result.get(k)) for k in ('main_answer','reasons','conditional_references','notes')}
        priority=[field for field in ('diện tích được tưới','cách tưới') if field in pending]
        other=[field for field in dict.fromkeys(pending) if field not in priority]
        grouped='Thông tin cần bổ sung: '+'; '.join(dict.fromkeys(pending))+'.'
        weather_note='Chưa có dự báo phù hợp/còn mới cho khoảng hỏi; chưa chốt lịch chăm sóc từ thời tiết.'
        # Preserve the exact existing fields and weather status. Area/method
        # are a first follow-up, never a sufficient basis for calculating litres.
        follow_up=('Bạn cho biết '+' và '.join(priority)+'.') if priority else ''
        rest=('Để đối chiếu thêm: '+'; '.join(other)+'.') if other else ''
        result['main_answer']='\n\n'.join(t for t in ('Chưa đủ thông tin để chốt lịch tưới hoặc lượng nước.',follow_up,
            weather_note if weather_note in result['notes'] else '',rest) if t)
        result['reasons']=['\n\n'.join(paragraphs[1:]),*result.get('reasons',[])]
        result['notes']=[note for note in result['notes'] if note not in {grouped,weather_note}]
        result.setdefault('section_labels',{})['reasons']='Tham khảo chăm sóc'
        result['compact_sections']=['notes']
        result['irrigation_reading_original_sections']=original
        changes.append('irrigation_follow_up_before_source_references')
    result=task_reference_groups(result,request)
    # The stage explanation is a single context paragraph. Weather-first
    # grouping can otherwise leave a copy inside a reference and cause the
    # caller to prepend the same explanation again. Keep the exact original
    # note in the lead, removing only identical standalone paragraphs below.
    stage_note=result.get('stage_context_note')
    if stage_note and not result.get('weather_explanation',{}).get('direct'):
        if stage_note not in result['main_answer']:
            result['main_answer']=stage_note+'\n\n'+result['main_answer']
        for key in ('reasons','conditional_references'):
            result[key]=['\n\n'.join(p for p in block.split('\n\n') if p.strip()!=stage_note.strip())
                         for block in result.get(key,[])]
            result[key]=[b for b in result[key] if b]
    result=compact_source_conditions(result)
    result['wording_version']='source_wording_v8'
    result['wording_changes']=dict.fromkeys(changes,True)
    return result


def organize_work_references(sections,request):
    """Change reading order, never reference content or action eligibility.

    Whole public blocks move with their citation-bound conditions. Unrecognised
    blocks remain in an explicit reference group. This uses the existing public
    analysis renderer so paragraph boundaries survive in chat as well as export.
    """
    result=deepcopy(sections)
    if result.get('work_reference_layout'):return result
    kind=intent(request.question);question=fold(request.question)
    cover=(kind not in {'irrigation','fertilization','spraying','washoff','post_rain'}
           and bool(re.search(r'che chan|che mua',question))
           and bool(re.search(r'\bmua\b|\bgio\b',question)))
    if kind not in {'fertilization','harvest'} and not cover:return result
    sources=result.get('sources',[])
    if (result.get('steps') or not sources or result.get('scope_comparison_original_sections')
            or result.get('weather_explanation',{}).get('direct')
            or not all(s.get('source_id') and s.get('source_version_id') for s in sources)):
        return result
    keys=('main_answer','reasons','steps','conditional_references','notes')
    original={k:deepcopy(result.get(k,'' if k=='main_answer' else [])) for k in keys}
    paragraphs=original['main_answer'].split('\n\n')
    stage_note=result.get('stage_context_note')
    # A source-led or unfamiliar main answer stays untouched. Never manufacture
    # an abstention or move a source's prerequisites away from its claim.
    if re.search(r'\[\d+\]',paragraphs[0]) and paragraphs[0]!=stage_note:return result
    first=next((i for i,p in enumerate(paragraphs)
                if p!=stage_note and re.search(r'\[\d+\]',p)),len(paragraphs))
    lead=paragraphs[:first]
    references=[('main_answer','\n\n'.join(paragraphs[first:]))] if first<len(paragraphs) else []
    references.extend((k,b) for k in ('reasons','conditional_references') for b in original[k])
    promoted=[];notes=[]
    for note in original['notes']:
        if note.startswith(('Thông tin cần bổ sung: ',
                            'Chưa có dự báo phù hợp/còn mới cho khoảng hỏi;')):
            promoted.append(note)
        else:notes.append(note)
    # The actual answer remains first. Existing missing context and weather
    # limitations precede the catalogue instead of getting buried beneath it.
    stage_paragraphs=[p for p in lead if p==stage_note]
    lead=[*[p for p in lead if p!=stage_note],*promoted,*stage_paragraphs]
    groups={}
    def add(label,block):groups.setdefault(label,[]).append(block)
    for origin,block in references:
        head=fold(block.split('\n\n',1)[0])
        if block.startswith(('Điều kiện chung của ','Điều kiện chung cho ','Mốc tuổi của ')):
            label='Điều kiện chung của các nguồn'
        elif kind=='fertilization':
            if re.search(r'ngung|truoc thu hoach|truoc khi thu',head):label='Đối chiếu trước ngày thu hoạch'
            elif re.search(r'lan (?:thuc )?(?:thu )?(?:hai|2)|dot (?:thu )?hai',head):label='Đối chiếu lần bón tiếp theo'
            elif re.search(r'la that|dot mot|lan (?:thu )?(?:mot|dau|1)',head):label='Đối chiếu lần bón đầu'
            elif re.search(r'phan huu co|phan chuong|phan tuoi|ho so',head):label='Kiểm tra vật tư và điều kiện trước khi bón'
            else:label='Tham khảo khác; giữ điều kiện nguồn'
        elif cover:
            if ((origin=='conditional_references' and result.get('section_labels',{}).get(origin)=='Chỉ khi đã quan sát ruộng úng hoặc ngập')
                    or re.search(r'^(?:neu da quan sat|khi quan sat).*\b(?:ngap|ung)\b',head)):
                label='Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập'
            elif head.startswith(('de bi ','muc dich su dung:','rau muong co the tien hanh',
                                  'cay chiu duoc','cay ngo ri la','cay bi anh huong')):
                label='Thông tin về cây và phạm vi của cách che'
            elif re.search(r'kiem tra|xem xet|che nilon|thoat nuoc|canh bao bao|khoi thong',head):
                label='Chuẩn bị che và thoát nước theo nguồn'
            else:label='Tham khảo khác; giữ điều kiện nguồn'
        elif block.startswith(('Cải canh —','Cải bẹ —','Tham khảo khác, đúng điều kiện')):
            label='Đối chiếu riêng từng dạng rau'
        elif re.search(r'\b\d[\d\s.,–\-()]*\s*(?:ngay|tuan|thang)\b|moc tuoi',head):
            label='Mốc thu tham khảo; giữ riêng từng nguồn'
        elif re.search(r'thu la|thu hai|hai (?:tung|la)|cat|nho|la non|ngong|ra hoa|phuong thuc thu',head):
            label='Dấu hiệu và cách thu theo nguồn'
        else:label='Tham khảo khác; giữ điều kiện nguồn'
        add(label,block)
    if not groups:return result
    if notes:add('Giới hạn và điều kiện cần đối chiếu', '\n\n'.join(notes))
    labels=(['Kiểm tra vật tư và điều kiện trước khi bón','Đối chiếu lần bón đầu',
             'Đối chiếu lần bón tiếp theo','Đối chiếu trước ngày thu hoạch'] if kind=='fertilization' else
            ['Chuẩn bị che và thoát nước theo nguồn','Thông tin về cây và phạm vi của cách che',
             'Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập'] if cover else
            ['Đối chiếu riêng từng dạng rau','Mốc thu tham khảo; giữ riêng từng nguồn','Dấu hiệu và cách thu theo nguồn'])
    labels=[*labels,'Tham khảo khác; giữ điều kiện nguồn','Điều kiện chung của các nguồn','Giới hạn và điều kiện cần đối chiếu']
    result.update(main_answer='\n\n'.join(lead),
        reasons=[label+':\n\n'+'\n\n'.join(groups[label]) for label in labels if label in groups],
        conditional_references=[],notes=[],presentation='source_bound_analysis')
    result['work_reference_layout']={'version':'work_reference_groups_v1','task':'rain_protection' if cover else kind,
        'original_sections':original,'groups':{label:groups[label] for label in labels if label in groups},
        'promoted_notes':promoted,'policy':'Whole public blocks only; no deletion, merging, new action or age conversion'}
    return result


FARMER_TERMS={
    'DAS':'ngày sau gieo', 'DAT':'ngày sau cấy', 'DAC':'ngày sau cắt',
    'RH':'độ ẩm không khí', 'ETc':'lượng bốc thoát hơi nước của cây',
    'PPFD':'chỉ số ánh sáng quang hợp',
}


def farmer_terms(text):
    """Display vocabulary only; no values, clocks, URLs or evidence edits."""
    parts=re.split(r'(https?://\S+)',text)
    for i in range(0,len(parts),2):
        parts[i]=re.sub(r'\b(?:'+ '|'.join(FARMER_TERMS)+r')\b',lambda m:FARMER_TERMS[m[0]],parts[i])
        parts[i]=parts[i].replace('mm/h','mm/giờ').replace('số giờ phơi nhiễm','số giờ cây chịu tác động')
    return ''.join(parts)


def clarify_farmer_sections(sections,request):
    """Explain jargon and separate explicit contexts, keeping all evidence.

    Group labels do not assert a field state. A disease/new-plant branch remains
    conditional; it never becomes the main instruction or an executable step.
    """
    result=deepcopy(sections)
    if result.get('farmer_clarity'):return result
    keys=('main_answer','reasons','steps','conditional_references','notes')
    original={k:deepcopy(result.get(k,'' if k=='main_answer' else [])) for k in keys}
    kind=intent(request.question);question=fold(request.question);groups={}
    # Reuse the original wording/conditions within each block. Only known,
    # explicit predicates or an existing numeric-reference label can select a
    # more specific group. Unknown content stays a reference.
    water=(kind=='irrigation' and result.get('irrigation_reading_original_sections')
           and len(result.get('reasons',[]))+len(result.get('conditional_references',[]))>=3)
    light=(not result.get('work_reference_layout') and 'che nang' in question
           and kind not in {'irrigation','fertilization','spraying','harvest'}
           and len(result.get('reasons',[]))>=2)
    if (water or light) and result.get('sources') and not result.get('steps'):
        for origin in ('reasons','conditional_references'):
            for block in result.get(origin,[]):
                head=fold(block.split('\n\n',1)[0])
                if block.startswith(('Điều kiện chung của ','Điều kiện chung cho ')):
                    label='Điều kiện dùng chung cho các tham khảo'
                elif water:
                    if origin=='conditional_references' and result.get('section_labels',{}).get(origin,'').startswith('Số liệu nguồn'):
                        label='Số liệu nguồn; chưa đủ để tính lượng tưới'
                    elif head.startswith('khi cay co dau benh'):
                        label='Chỉ khi đã quan sát dấu bệnh'
                    elif re.search(r'^(?:quan sat|theo doi).*\bmoi (?:gieo|cay)\b',head):
                        label='Riêng cây mới gieo hoặc mới cấy'
                    elif head.startswith('nhiet do cao') and 'dat kho' in head:
                        label='Tham khảo khi có nóng và đất khô'
                    else:label='Điều cần kiểm tra trước khi tưới'
                elif head.startswith('che cho vuon uom:'):label='Riêng vườn ươm'
                elif head.startswith('trong khi hau cua nguon,'):label='Tham khảo theo giống và khí hậu của nguồn'
                elif re.search(r'quan sat.*kiem tra.*che nang',head):label='Đối chiếu việc che nắng tại ruộng'
                else:label='Tham khảo khác; giữ điều kiện nguồn'
                groups.setdefault(label,[]).append(block)
        if result.get('notes'):groups['Điều kiện và giới hạn cần giữ']=list(result['notes'])
        order=(['Điều cần kiểm tra trước khi tưới','Riêng cây mới gieo hoặc mới cấy',
                'Chỉ khi đã quan sát dấu bệnh','Tham khảo khi có nóng và đất khô',
                'Số liệu nguồn; chưa đủ để tính lượng tưới'] if water else
               ['Đối chiếu việc che nắng tại ruộng','Riêng vườn ươm','Tham khảo theo giống và khí hậu của nguồn'])
        order=[*order,'Tham khảo khác; giữ điều kiện nguồn','Điều kiện dùng chung cho các tham khảo','Điều kiện và giới hạn cần giữ']
        result.update(reasons=[label+':\n\n'+'\n\n'.join(groups[label]) for label in order if label in groups],
                      conditional_references=[],notes=[],presentation='source_bound_analysis')
    elif result.get('work_reference_layout',{}).get('task')=='rain_protection':
        # General crop background follows the actual work and its prerequisites.
        # Move whole rendered groups; all after-flood conditions stay together.
        background='Thông tin về cây và phạm vi của cách che:\n\n'
        result['reasons']=[b for b in result.get('reasons',[]) if not b.startswith(background)]+[
            b for b in result.get('reasons',[]) if b.startswith(background)]
    def plain(block):
        # Preserve each source-condition line and each original paragraph.
        # Sentence line breaks in long prose remain whitespace, not new claims.
        parts=[]
        for p in block.split('\n\n'):
            # The caller uses this exact source-backed span to prevent a second
            # stage explanation. Its resolver already writes Vietnamese ages.
            if p==result.get('stage_context_note'):
                parts.append(p);continue
            expanded=farmer_terms(p)
            if '\n– ' not in p and (groups or result.get('work_reference_layout') or expanded!=p):
                expanded=re.sub(r'(?<=[.;]) +(?=[A-ZÀ-ỸĐ])','\n',expanded)
            parts.append(expanded)
        return '\n\n'.join(parts)
    result['main_answer']=plain(result.get('main_answer',''))
    for key in keys[1:]:result[key]=[plain(v) for v in result.get(key,[])]
    if any(result[k]!=original[k] for k in keys):
        result['farmer_clarity']={'version':'farmer_clarity_v1','original_sections':original,
            'groups':list(groups),'vocabulary':dict(FARMER_TERMS),
            'policy':'All paragraphs retained with declared term expansions and whitespace only; no numeric/unit conversion'}
        result['presentation']='source_bound_analysis'
    return result


def information_first_sections(sections,request):
    """Lead with an existing, bounded fact, not an unsupported yes/no decision.

    No filtering: move complete public blocks with their scope. Unknown disease,
    flood, weather or age conditions never count as satisfied by this layout.
    """
    result=deepcopy(sections)
    if (result.get('information_first') or result.get('steps') or not result.get('sources')
            or result.get('weather_explanation',{}).get('direct')
            or not result.get('farmer_clarity') and not result.get('work_reference_layout')):
        return result
    keys=('main_answer','reasons','steps','conditional_references','notes')
    original={k:deepcopy(result.get(k,'' if k=='main_answer' else [])) for k in keys}
    paragraphs=result.get('main_answer','').split('\n\n')
    kind=intent(request.question);selected=None
    # A partial forecast stays next to its coverage warning. Never present a
    # partial sum on its own or turn a missing sample into zero rainfall.
    if result.get('work_reference_layout',{}).get('task')=='rain_protection':
        rain=next((p for p in paragraphs if p.startswith('Trong khoảng ') and 'lượng mưa dự báo' in p),None)
        warning=next((p for p in paragraphs if p.startswith('Dự báo mưa trong khoảng hỏi còn thiếu giờ;')),None)
        if rain and warning:
            result['main_answer']='\n\n'.join([rain,warning,*[p for p in paragraphs if p not in (rain,warning)]])
            selected={'kind':'MEASURED_FORECAST_WITH_EXISTING_COVERAGE_WARNING','text':rain,'scope':warning}
    elif kind=='irrigation' and paragraphs[0].startswith('Chưa đủ thông tin để chốt'):
        # Preserve the full condition-qualified group. In particular, a disease
        # or numerical-reference branch is not a general answer to watering.
        preferred=('Điều cần kiểm tra trước khi tưới:\n\n','Riêng cây mới gieo hoặc mới cấy:\n\n')
        block=next((b for prefix in preferred for b in result.get('reasons',[]) if b.startswith(prefix)),None)
        if block and re.search(r'\[\d+\]',block):
            result['main_answer']=block+'\n\n'+result['main_answer']
            result['reasons'].remove(block)
            selected={'kind':'CONDITIONAL_SOURCE_GROUP','text':block,'scope':'Existing qualifier and all source conditions retained'}
    elif kind=='fertilization' and paragraphs[0].startswith('Chưa chốt lượng hoặc lịch bón phân'):
        # The group is source information, not permission to fertilize. Keep
        # relative timing, material restrictions and all in-group prerequisites.
        block=next((b for b in result.get('reasons',[]) if b.startswith((
            'Kiểm tra vật tư và điều kiện trước khi bón:\n\n','Đối chiếu lần bón đầu:\n\n',
            'Đối chiếu lần bón tiếp theo:\n\n','Đối chiếu trước ngày thu hoạch:\n\n'))),None)
        if block and re.search(r'\[\d+\]',block):
            result['main_answer']=block+'\n\n'+result['main_answer']
            result['reasons'].remove(block)
            selected={'kind':'FERTILIZER_SOURCE_NOT_APPLICATION_APPROVAL','text':block,
                'scope':'Whole group retained; no dose, date or action approval inferred'}
    elif kind=='harvest' and paragraphs[0].startswith('Chưa thể kết luận cây đã sẵn sàng thu hoạch'):
        for i,group in enumerate(result.get('reasons',[])):
            if not group.startswith(('Mốc thu tham khảo; giữ riêng từng nguồn:\n\n','Đối chiếu riêng từng dạng rau:\n\n')):continue
            parts=group.split('\n\n')
            if len(parts)<2 or not re.search(r'\[\d+\]',parts[1]):continue
            stop=2
            # A source's conditions are part of its informational block.
            if len(parts)>2 and parts[2].startswith('Phạm vi và điều kiện của ['):stop=3
            information='\n\n'.join(parts[1:stop])
            remainder=parts[stop:]
            result['main_answer']=information+'\n\n'+result['main_answer']
            if remainder:result['reasons'][i]='\n\n'.join([parts[0],*remainder])
            else:
                # Keep even the original group heading; do not silently drop a
                # public paragraph in the name of an informational lead.
                result['main_answer']=parts[0]+'\n\n'+result['main_answer']
                del result['reasons'][i]
            selected={'kind':'HARVEST_SOURCE_NOT_READINESS_DECISION','text':information,'scope':'Specific source conditions and unresolved readiness remain public'}
            break
    if any(result[k]!=original[k] for k in keys):
        result['information_first']={'version':'information_first_v1','original_sections':original,
            'selected':selected,'filtered_blocks':[],
            'policy':'Whole public paragraphs moved; no deletion, new recommendation or satisfied-condition inference'}
        result['presentation']='source_bound_analysis'
    return result


def _factor_reference_annotations(sections):
    """Factor identical display scopes, retaining their public citation owners.

    Never remove a care branch, a source-condition block or an unknown scope.
    Full repeated annotations remain public once, mapped to every citation.
    """
    result=deepcopy(sections)
    if (result.get('reference_annotation_compaction') or result.get('steps')
            or not result.get('sources') or result.get('weather_explanation',{}).get('direct')):
        return result
    keys=('main_answer','reasons','steps','conditional_references','notes')
    original={k:deepcopy(result.get(k,'' if k=='main_answer' else [])) for k in keys}
    matches={}
    pattern=r'\[(\d+)\]( (?P<annotation>\((?:Điều kiện chung cho cây|Giai đoạn/phạm vi:)[^()]*\)))'
    for key in keys:
        for index,value in enumerate([original[key]] if key=='main_answer' else original[key]):
            for match in re.finditer(pattern,value):
                citation=int(match[1])
                if 0<citation<=len(result['sources']):
                    matches.setdefault(match['annotation'],[]).append(dict(key=key,index=index,
                        start=match.start(2),end=match.end(2),citation=citation))
    groups=[dict(annotation=annotation,occurrences=occurrences) for annotation,occurrences in matches.items()
            if len(occurrences)>=2]
    if not groups:return result
    edits={}
    for group in groups:
        for span in group['occurrences']:edits.setdefault((span['key'],span['index']),[]).append(span)
    for (key,index),spans in edits.items():
        value=original[key] if key=='main_answer' else original[key][index]
        for span in sorted(spans,key=lambda s:s['start'],reverse=True):value=value[:span['start']]+value[span['end']:]
        if key=='main_answer':result[key]=value
        else:result[key][index]=value
    note='Phạm vi nguồn dùng chung:\n\n'+'\n\n'.join(
        ' '.join(f'[{n}]' for n in sorted({s['citation'] for s in g['occurrences']}))+' '+g['annotation'] for g in groups)
    result['notes'].append(note)
    size=lambda value:sum(len(value[k]) if k=='main_answer' else sum(map(len,value[k])) for k in keys)
    if size(result)>=size(original):return deepcopy(sections)
    result['reference_annotation_compaction']={'version':'exact_scope_factoring_v1','original_sections':original,
        'groups':groups,'shared_note':note,'filtered_branches':0,
        'policy':'Identical source display annotation only; all owners explicit and full text public; all other text unchanged'}
    result['presentation']='source_bound_analysis'
    return result


REFERENCE_WORDING_EQUIVALENTS={
    'Điều kiện áp dụng bổ sung: ':'Kiểm tra thêm: ',
    'cần đối chiếu phạm vi và điều kiện áp dụng của tài liệu':'kiểm tra đúng phạm vi và điều kiện nguồn',
    'Điều kiện nguồn: ':'Điều kiện: ',
    'Hạn chế nguồn: ':'Giới hạn: ',
    'Tham khảo từ nguồn; chưa được kiểm chứng riêng cho Bình Định cũ.':'Tham khảo; chưa kiểm chứng riêng tại Bình Định cũ.',
    'Chưa đủ dữ liệu thời tiết để chốt lịch; hướng dẫn chăm sóc dưới đây vẫn là tham khảo có điều kiện.':'Thời tiết còn thiếu; chưa chốt lịch. Các hướng dẫn sau chỉ dùng khi đúng điều kiện.',
    'Cần đối chiếu giống/dạng rau, cách thu và dấu hiệu thực tế với nguồn dưới đây.':'Đối chiếu giống/dạng rau, cách thu và dấu hiệu tại ruộng với nguồn.',
    'Một số mốc tuổi trong nguồn chưa xác định rõ tính từ gieo hay từ trồng/cấy; không coi các mốc này tương đương tuổi đã nhập.':'Một số mốc nguồn chưa rõ tính từ gieo hay trồng/cấy; không đồng nhất chúng với tuổi bạn nhập.',
    'Để đối chiếu thêm: vị trí canh tác; tuổi cây và mốc tính từ gieo, cấy hoặc lần cắt trước; cách trồng (gieo trực tiếp, cấy cây con hoặc bằng cành).':'Cần thêm: vị trí; tuổi tính từ gieo/cấy/lần cắt trước; cách trồng (gieo trực tiếp, cấy cây con hay bằng cành).',
    'Cần kiểm tra giống, điều kiện đất và quy trình tại Hoài Nhơn trước khi áp dụng.':'Trước khi áp dụng tại Hoài Nhơn, kiểm tra giống, đất và quy trình.',
    'Dự báo của một ngày chưa xác nhận địa phương đang trong mùa mưa và không xác định cây mắc bệnh gì.':'Dự báo một ngày không xác nhận mùa mưa hoặc bệnh của cây.',
    'hệ/phạm vi: tham khảo khuyến nông/vườn hộ Hoa Kỳ; chưa kiểm chứng áp dụng tại Gia Lai.':'hệ/phạm vi: khuyến nông/vườn hộ Hoa Kỳ, chưa kiểm chứng tại Gia Lai.',
}


def compact_reference_annotations(sections):
    """Exact scope factoring plus a published list of shorter interface prose.

    No free-form generation, no source edits, no branch selection. Replacement
    spans are recorded for independent inversion of the actual public text.
    """
    if sections.get('reference_compaction'):return deepcopy(sections)
    keys=('main_answer','reasons','steps','conditional_references','notes')
    original={k:deepcopy(sections.get(k,'' if k=='main_answer' else [])) for k in keys}
    result=_factor_reference_annotations(sections)
    total=sum(len(original[k]) if k=='main_answer' else sum(map(len,original[k])) for k in keys)
    edits=[]
    if total>=1400 and result.get('sources') and not result.get('steps') and not result.get('weather_explanation',{}).get('direct'):
        pattern=re.compile('|'.join(re.escape(old) for old in REFERENCE_WORDING_EQUIVALENTS))
        for key in keys:
            for index,value in enumerate([result[key]] if key=='main_answer' else result[key]):
                parts=value.split('\n\n');offset=0;rewritten=[]
                for part in parts:
                    pieces=[];cursor=0
                    matches=[] if part==result.get('stage_context_note') else pattern.finditer(part)
                    for match in matches:
                        before=match[0];after=REFERENCE_WORDING_EQUIVALENTS[before]
                        pieces.extend([part[cursor:match.start()],after]);cursor=match.end()
                        edits.append(dict(key=key,index=index,start=offset+match.start(),before=before,after=after))
                    pieces.append(part[cursor:]);rewritten.append(''.join(pieces));offset+=len(part)+2
                text='\n\n'.join(rewritten)
                if key=='main_answer':result[key]=text
                else:result[key][index]=text
    if edits:result['public_wording_compaction']={'version':'short_reference_scaffolds_v1','edits':edits}
    if edits or result.get('reference_annotation_compaction'):
        result['reference_compaction']={'version':'reference_compaction_v1','original_sections':original,
            'groups':result.get('reference_annotation_compaction',{}).get('groups',[]),
            'filtered_branches':0,'policy':'Declared exact prose equivalents and lossless public annotation factoring only'}
    return result


def task_focused_sections(sections,request,*,retain_source_context=False):
    """Keep future rain-preparation guidance focused on the requested phase.

    This does not assert a dry/healthy field. An observed-flood question keeps
    recovery guidance; an ambiguous task keeps the full reference answer.
    V2 retains source context and moves observed-flood recovery to conditional
    references. The final farmer renderer explicitly selects V2; the default
    here preserves V1 for reproducible historical replays.
    """
    result=deepcopy(sections)
    observations=getattr(request,'field_observations',None)
    observed=lambda key:observations.get(key) if isinstance(observations,dict) else getattr(observations,key,None)
    if (result.get('task_synthesis') or result.get('steps')
            or result.get('work_reference_layout',{}).get('task')!='rain_protection'
            or observations is not None and (observed('flood_observed') is True or observed('symptoms_observed') is True
                or any(observed(k) for k in ('event','pest','suspected_disease')))):
        return result
    question=fold(request.question)
    if (not re.search(r'\b(?:ngay mai|sang mai|chieu mai|toi mai|truoc (?:dot |con )?mua)\b',question)
            or not re.search(r'che chan|che mua',question)
            or re.search(r'\b(?:ngap|ung|sau mua|sau bao|hu hai|phuc hoi|cay benh)\b',question)):
        return result
    original={k:deepcopy(result.get(k,'' if k=='main_answer' else [])) for k in
              ('main_answer','reasons','steps','conditional_references','notes')}
    prepare='Chuẩn bị che và thoát nước theo nguồn:\n\n'
    if not any(b.startswith(prepare) and re.search(r'\[\d+\]',b) for b in result.get('reasons',[])):
        return result
    excluded=[];kept=[];deferred=[]
    for i,block in enumerate(result.get('reasons',[])):
        if block.startswith('Chỉ xử lý sau khi đã quan sát ruộng úng hoặc ngập:\n\n'):
            if retain_source_context:
                # Keep the observation and safety prerequisites beside the
                # source. Moving the whole block does not assert a flood.
                deferred.append(dict(index=i,text=block,role='OBSERVED_FLOOD_RECOVERY_ONLY'))
            else:excluded.append(dict(index=i,text=block,reason='RECOVERY_IS_A_DIFFERENT_REQUESTED_PHASE'))
        elif not retain_source_context and block.startswith('Thông tin về cây và phạm vi của cách che:\n\n'):
            excluded.append(dict(index=i,text=block,reason='BACKGROUND_NOT_A_PREPARATION_INSTRUCTION'))
        else:kept.append(block)
    if not excluded and not deferred and kept==result.get('reasons',[]):return result
    result['reasons']=kept
    if retain_source_context:
        result['conditional_references']=list(dict.fromkeys([
            *result.get('conditional_references',[]),*[b['text'] for b in deferred]]))
    result['task_synthesis']={'version':'future_rain_preparation_v2' if retain_source_context else 'future_rain_preparation_v1','task':'FUTURE_RAIN_PREPARATION',
        'original_sections':original,'excluded_blocks':excluded,
        **({'deferred_blocks':deferred,'source_context_retained':True} if retain_source_context else {}),
        'policy':('Preparation, crop susceptibility and cover limitations remain verbatim; observed-flood recovery stays public as a conditional reference, never an executable step.'
            if retain_source_context else 'All preparation, source prerequisites, safety limits and Weather remain verbatim. Other phases remain retrievable for their own questions; no field state inferred.')}
    result['presentation']='source_bound_analysis'
    return result


WEATHER_DISPLAY_DIAGNOSTICS = frozenset({
    'Dự báo mưa trong khoảng hỏi còn thiếu giờ; các giờ thiếu không chứng minh trời khô.',
    'Chưa có mẫu gió phù hợp trong khoảng hỏi để đối chiếu việc che chắn.',
    'Chưa có mẫu gió phù hợp để đối chiếu việc che chắn.',
    'Thời tiết còn thiếu; chưa chốt lịch. Các hướng dẫn sau chỉ dùng khi đúng điều kiện.',
    'Chưa đủ dữ liệu thời tiết để chốt lịch; hướng dẫn chăm sóc dưới đây vẫn là tham khảo có điều kiện.',
})


def farmer_weather_publication(sections):
    """Keep bounded facts and work advice public; archive empty diagnostics.

    Only whole, exact, source-free system paragraphs are eligible. Never erase
    source conditions, numeric coverage, no-spray limits or missing-input
    questions. Forecast completeness and decisions are unchanged underneath.
    """
    result=deepcopy(sections)
    if result.get('weather_display_audit') or (result.get('weather_explanation') or {}).get('direct'):
        return result
    removed=[]
    def project(text,key,index):
        kept=[]
        for paragraph in text.split('\n\n'):
            if paragraph.strip() in WEATHER_DISPLAY_DIAGNOSTICS:
                removed.append(dict(key=key,index=index,text=paragraph,
                    role='SYSTEM_AVAILABILITY_DIAGNOSTIC_NOT_SOURCE_OR_WORK_CONDITION'))
            else:kept.append(paragraph)
        return '\n\n'.join(kept).strip()
    result['main_answer']=project(result.get('main_answer',''),'main_answer',None)
    for key in ('reasons','steps','conditional_references','notes'):
        if key in result:
            result[key]=[visible for i,text in enumerate(result[key]) if (visible:=project(text,key,i))]
    if removed:result['weather_display_audit']=dict(version='farmer-weather-display-v1',removed=removed,
        policy='No forecast values, source clauses, action decisions or constraints changed')
    return result


def farmer_sections(sections,request,weather,hourly,research=None):
    """Keep source conditions and evidence; replace irrelevant lead scaffolds."""
    result=deepcopy(sections);kind=intent(request.question);publication_notes=[]
    if (hasattr(request,'latitude') and (request.latitude is None or request.longitude is None)
            and result.get('weather_explanation',{}).get('direct')):
        result.update(main_answer='Bạn chọn vị trí ruộng trên bản đồ để xem đúng dự báo cho ngày đang hỏi nhé.',
            reasons=[],steps=[],notes=[],concise=True,presentation='farmer_guidance')
    # Publication metadata is useful, but the answer should start with the
    # requested information. Preserve the exact metadata separately.
    if research and research.get('mode')=='shadow' and not research.get('error'):
        lead,separator,rest=result['main_answer'].partition('\n\n')
        if separator and lead.startswith('Dự báo phát hành lúc'):
            result['main_answer']=rest
            publication_notes.append(lead)
    evidence=weather_comparison(request.question,weather,hourly,research) if kind else None
    if kind and evidence:
        full=evidence['whole_window'];days=evidence['days'];text=fold(request.question)
        span=f"{dt(full['start']).astimezone(LOCAL):%H:%M ngày %d/%m}–{dt(full['end']).astimezone(LOCAL):%H:%M ngày %d/%m}"
        total=full['rain_mm'];rain=f"Từ {span}, tổng lượng mưa dự báo là {n(total)} mm, tương đương {n(total)} lít nước trên mỗi m²." if total is not None else 'Chưa có đủ các khoảng mưa để tính tổng.'
        if total is not None and not full['complete']:rain+=f" Tổng này mới bao phủ {n(full['covered_hours'])}/{n(full['requested_hours'])} giờ; phần thiếu chưa được tính."
        compare=None
        if len(days)>1 and re.search(r'hay|voi|so sanh|it mua|ngay nao|luc nao|thoi diem',text):
            a=days[0];b=days[-1] if re.search(r'ba ngay|ngay thu ba',text) else days[1]
            if a['complete'] and b['complete'] and a['requested_hours']==b['requested_hours']==24:
                compare=f"Ngày {a['date']} dự báo {n(a['rain_mm'])} mm, ngày {b['date']} {n(b['rain_mm'])} mm. "
                compare+=('Hai ngày có cùng tổng mưa dự báo.' if abs(a['rain_mm']-b['rain_mm'])<1e-8 else f"Ngày {(a if a['rain_mm']<b['rain_mm'] else b)['date']} ít mưa hơn.")
            else:compare='Dữ liệu mưa chưa phủ đủ cả hai ngày để so sánh công bằng. '+rain
        reasons=[];lead=None;follow=None
        if kind in {'spraying','wind_window'}:
            zero=[p for p in evidence['points'] if p['start']>=dt(full['start']) and p['end']<=dt(full['end']) and p['rain']==0 and number(p['wind'])]
            if kind=='spraying' and result.get('hourly_primary_weather'):
                # The legacy min-wind selector can prefer a nearly calm late
                # night. Do not carry that optimisation into hourly-primary
                # advice: no product-specific wind/rainfast limits were checked.
                windows=result['hourly_primary_weather']['checked_hourly']['zero_rain_windows']
                labels=[f"{dt(p['start']).astimezone(LOCAL):%H:%M %d/%m}–{dt(p['end']).astimezone(LOCAL):%H:%M %d/%m}" for p in windows]
                lead=('Khung dự báo không mưa để đối chiếu hướng dẫn phun: '+'; '.join(labels)+'. '
                    if labels else 'Chưa có khung dự báo không mưa trong phần dữ liệu đang xét. ')
                lead+='Đây chưa phải giờ phun được chọn; cần đối chiếu gió, thời gian tránh mưa và nhãn sản phẩm.'
                result['hourly_primary_spray_selection']={'minimum_wind_optimisation':False,'action_authorized':False}
            elif zero:
                best=min(zero,key=lambda p:(p['wind'],p['time']))
                lead=f"Trong các khoảng có đủ dự báo, {best['start'].astimezone(LOCAL):%H:%M}–{best['end'].astimezone(LOCAL):%H:%M ngày %d/%m} không có mưa và gió tại mốc cuối khoảng thấp nhất ({n(best['wind'])} m/s)."
                if kind=='spraying':lead+=' Đây là khoảng để cân nhắc, chưa xác nhận đủ điều kiện phun.'
            else:lead='Chưa chọn được khoảng có đủ dự báo không mưa và gió để đối chiếu.'
            reasons=[rain]
            if kind=='spraying':
                reasons.append('Cần đối chiếu giới hạn gió và thời gian tránh mưa trên nhãn của sản phẩm định dùng; thời tiết khô không có nghĩa mọi loại thuốc đều dùng được.')
                follow='Bạn định dùng sản phẩm nào và nhãn yêu cầu tránh mưa trong bao lâu?'
        elif kind=='sowing':
            lead=(compare or rain)+' Nếu xét riêng lượng mưa, bạn có thể ưu tiên cân nhắc ngày ít mưa hơn; khi chốt lịch vẫn cần xem điều kiện gieo trồng thực tế.' if compare and 'ít mưa hơn' in compare else (compare or rain)+' Cần xem thêm điều kiện gieo trồng thực tế trước khi chọn ngày.'
            follow='Bạn định gieo hạt trực tiếp hay trồng cây con?' if not request.planting_method else None
        elif kind=='post_rain':
            lead=rain+' Sau mưa, bạn kiểm tra ruộng còn đọng nước không và lá có biểu hiện bất thường không. Dự báo mưa chưa cho biết ruộng đã ngập hay cây đã mắc bệnh.'
            follow='Hiện ruộng còn đọng nước hoặc cây có biểu hiện bất thường nào không?'
        elif kind=='washoff':
            lead=(compare or rain)+' Mưa sau khi bón là điều cần xem xét; chưa thể tính lượng phân bị rửa trôi từ dự báo này.'
        elif kind=='fertilization':
            lead='Chỉ từ lượng mưa dự báo, chưa thể chốt có nên bón phân hay không. Cần đối chiếu lần bón trước và lịch bón đang áp dụng cho cây.'
            if re.search(r'\btuoi\s+phan\b',text):
                field=getattr(request,'field_observations',None)
                observed=lambda key:field.get(key) if isinstance(field,dict) else getattr(field,key,None)
                flood_context=bool(re.search(r'dang ngap|bi ngap|van dong nuoc|dat bao hoa',text))
                harvest_context=observed('days_to_harvest') is not None or bool(re.search(r'gan (?:ngay )?thu hoach|(?:mai|hom nay).*thu hoach|sap thu hoach',text))
                dry=any(p['start']>=dt(full['start']) and p['end']<=dt(full['end'])
                    and number(p['rain']) and p['rain']==0 for p in evidence['points'])
                if observed('flood_observed') is True:
                    lead='Bạn đã báo ruộng đang ngập; chưa nên tưới thêm phân khi nước còn đọng. Hãy kiểm tra lại tình trạng ruộng và điều kiện bón của quy trình đang dùng.'
                    option='REPORTED_FLOOD_RECHECK'
                elif flood_context:
                    lead='Bạn có nhắc ruộng ngập hoặc đất bão hòa nước: hãy kiểm tra tình trạng này trước; không tưới thêm phân khi ruộng còn đọng nước. Giờ dự báo không mưa không chứng minh đất đã ráo.'
                    option='FLOOD_CONTEXT_RECHECK'
                elif harvest_context:
                    lead='Bạn có thông tin về ngày thu hoạch: ưu tiên đối chiếu mốc ngừng bón của quy trình đang áp dụng trước khi tưới thêm phân. Nếu đã vào thời gian ngừng bón thì không bón thêm, dù trời ít mưa.'
                    option='HARVEST_CUTOFF_RECHECK'
                elif full['complete'] and dry and result.get('sources'):
                    lead='Có thể cân nhắc tưới phân trong các khoảng đang dự báo không mưa, nếu cây đã đến lịch bón, đất không đọng nước và chưa đến mốc ngừng bón trước thu hoạch của quy trình đang dùng. Giữ khoảng tránh mưa theo hướng dẫn của loại phân; không tự tăng lượng phân hoặc nước tưới.'
                    option='CONDITIONAL_PLANNING_OPTION'
                elif not full['complete']:
                    lead='Dự báo còn thiếu khoảng mưa nên chưa chọn được giờ tưới phân từ thời tiết. Bạn vẫn có thể đối chiếu lịch bón của cây và kiểm tra đất; cập nhật phần dự báo thiếu trước khi chọn giờ.'
                    option='INCOMPLETE_WEATHER'
                elif not dry:
                    lead='Các khoảng đang có đều dự báo có mưa; bạn nên giữ lịch tưới phân linh hoạt và kiểm tra bản tin gần giờ thực hiện, cùng tình trạng đất và hướng dẫn của loại phân. Không suy lượng phân mất đi chỉ từ tổng mưa.'
                    option='NO_FORECAST_DRY_INTERVAL'
                else:
                    lead='Đã có thông tin mưa để đối chiếu giờ tưới phân. Bạn cần chọn quy trình bón phù hợp cho cây và kiểm tra đất trước khi thực hiện; dự báo không thay cho hướng dẫn sử dụng phân.'
                    option='MISSING_CROP_REFERENCE'
                harvest=observed('days_to_harvest')
                if harvest is not None:
                    lead+=f' Bạn đã nhập còn {harvest} ngày tới thu hoạch; dùng mốc này để đối chiếu quy trình bón đang áp dụng.'
                result['fertigation_planning_option']=dict(status=option,forecast_complete=full['complete'],
                    forecast_dry_interval_available=dry,source_reference_available=bool(result.get('sources')),
                    flood_reported=observed('flood_observed'),days_to_harvest_reported=harvest,
                    confirms_soil_moisture=False,confirms_no_nutrient_loss=False,runtime_action_authorized=False)
            reasons=[compare or rain]
            wet=sorted((p for p in evidence['points'] if p['start']>=dt(full['start'])
                and p['end']<=dt(full['end']) and number(p['rain']) and p['rain']>0),key=lambda p:p['start'])
            if wet:
                groups=[]
                for point in wet:
                    if groups and point['start']==groups[-1][1]:groups[-1][1]=point['end']
                    else:groups.append([point['start'],point['end']])
                spans='; '.join(f'{a.astimezone(LOCAL):%H:%M ngày %d/%m}–{b.astimezone(LOCAL):%H:%M ngày %d/%m}' for a,b in groups)
                peak=max(wet,key=lambda p:p['rain'])
                reasons.append(f"Các khoảng có mưa trong bản dự báo: {spans}. Khoảng có lượng mưa lớn nhất là {peak['start'].astimezone(LOCAL):%H:%M}–{peak['end'].astimezone(LOCAL):%H:%M ngày %d/%m}: {n(peak['rain'])} mm trong khoảng này. Các số này chưa xác định lượng phân bị rửa trôi.")
            if re.search(r'\btuoi\s+phan\b',text):
                # Keep measured Weather ahead of the source catalogue. The
                # reference organizer must not hide it under "other sources".
                lead='\n\n'.join([*reasons,lead]);reasons=[]
            if not result.get('steps'):follow='Bạn đã bón lần trước khi nào, bằng loại phân nào?'
        elif kind=='harvest' and compare:
            lead=compare+' So sánh này giúp bố trí công việc; vẫn cần xác nhận rau đã đủ điều kiện thu hoạch.'
        elif kind=='irrigation' and re.search(r'may gio|luc nao|khoang (?:gio|nao)|sang hay chieu|so sanh|\d+\s*gio.*\d+\s*gio',text):
            available=[p for p in evidence['points'] if p['start']>=dt(full['start']) and p['end']<=dt(full['end']) and number(p['rain']) and p['rain']>=0]
            if available:
                best=min(available,key=lambda p:(p['rain'],p['time']))
                lead=f"Trong các khoảng có đủ dự báo, {best['start'].astimezone(LOCAL):%H:%M}–{best['end'].astimezone(LOCAL):%H:%M ngày %d/%m} có lượng mưa thấp nhất ({n(best['rain'])} mm). Chỉ cân nhắc bố trí tưới khi cây thực sự cần nước; đây chưa phải xác nhận cần tưới hay thời gian tưới."
        elif kind=='irrigation':
            # Preserve the maintained engine's decision, rather than derive a
            # water-need threshold from a rainfall total in the wording layer.
            lead=result['main_answer'].split('\n\n',1)[0]
            reasons=[rain,'Bạn kiểm tra tình trạng thực tế của ruộng trước khi tưới; mưa dự báo chưa xác nhận cây đã nhận đủ nước.']
        elif kind=='temperature':
            values=[p for p in evidence['points'] if number(p['temperature'])]
            if values:
                cold=bool(re.search(r'lanh|thap',text));point=(min if cold else max)(values,key=lambda p:p['temperature'])
                adjective='thấp nhất' if cold else 'cao nhất'
                lead=f"Trong các mốc đang có, nhiệt độ {adjective} là {n(point['temperature'])} °C lúc {point['time'].astimezone(LOCAL):%H:%M ngày %d/%m}. Để kết luận có gây hại cho rau hay không, cần đối chiếu đúng cây và giai đoạn; mốc nhiệt độ này chưa tự xác nhận mức gây hại."
        elif kind=='outlook':
            lead=rain
            for day in days:
                if day['rain_mm'] is None:continue
                detail=f"Ngày {day['date']}: {n(day['rain_mm'])} mm mưa trong {n(day['covered_hours'])}/{n(day['requested_hours'])} giờ đã có."
                if day['temperature_min'] is not None:detail+=f" Nhiệt độ {n(day['temperature_min'])}–{n(day['temperature_max'])} °C."
                reasons.append(detail)
            lead+=' Các mốc dưới đây giúp bạn theo dõi mưa và nhiệt độ; chưa phải lịch tưới, bón hay phun cố định.'
        if lead:
            # Existing action/scope paragraphs remain accessible, never promoted
            # into a new executable instruction by a weather ranking.
            related=[*result.get('conditional_references',[])]
            if result.get('sources'):
                # The UI renders every item and condition openly. Preserve
                # paragraph boundaries instead of packing the entire answer
                # into one bullet for an obsolete three-card display limit.
                original=[*result['main_answer'].split('\n\n'),*result.get('reasons',[]),
                    *result.get('steps',[]),*related]
                related=list(dict.fromkeys(t for t in original if t.strip() and t.strip()!=lead.strip()))
                # Conditions remain visible in notes; source actions remain
                # references, never new weather-authorized executable steps.
            result.update(main_answer=lead,reasons=reasons,conditional_references=related,
                concise=True,presentation='weather_values' if result.get('presentation')=='weather_values' else 'farmer_guidance')
            result['steps']=[]
            result['follow_up_question']=follow
            result['forecast_comparison']={k:v for k,v in evidence.items() if k!='points'}
    result.setdefault('notes',[]).extend(publication_notes)
    for key in ('main_answer',):result[key]=public_text(result[key])
    for key in ('reasons','steps','notes','conditional_references'):result[key]=list(dict.fromkeys(public_text(t) for t in result.get(key,[])))
    # Full provider/model identities remain in typed contexts and operator trace.
    if result.get('weather_attribution'):result['weather_attribution']=['Bản dự báo đã chọn']
    return farmer_weather_publication(task_focused_sections(compact_reference_annotations(information_first_sections(clarify_farmer_sections(organize_work_references(polish_sections(result,request),request),request),request)),request,retain_source_context=True))
