"""Compile protocol-compatible work conclusions before model expression.

Offline G6.5 boundary over existing retrieved evidence, not a second retriever.
No crop thresholds are introduced here. Unknown observations stay unknown;
forecast amounts never become dry-hour, soil, flood or action permissions.
"""
from copy import deepcopy
import hashlib
import json
import re


VERSION = 'protocol-compatible-work-conclusion-v3-question-outlook'


def _object(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except ValueError:
            pass
    return {}


def _protocol(claim):
    # Same document is a provenance boundary, not proof that every statement
    # in a multi-crop manual belongs to the same agronomic procedure.
    card = claim['source_card']
    return (card.get('document_id') or card.get('source_url'),
            claim.get('crop_id'), claim.get('production_system'))


def _context(prepared):
    entry = next(e for e in prepared['context']['evidence'] if e['id'] == 'C')
    return _object(entry['text'])


def _compatible(claim, context):
    if claim.get('crop_id') not in {None, context.get('crop')}:
        return False
    system = claim.get('production_system')
    # Several records carry descriptive source scope in this column. Unknown
    # scope is conditional applicability, not a fabricated hydroponic mismatch.
    if system in {'upland', 'aquatic', 'hydroponic', 'greenhouse'} and system != context.get('production_system'):
        return False
    trigger = _object(claim.get('trigger'))
    for key in ('planting_method', 'production_goal'):
        if trigger.get(key) and context.get(key) and trigger[key] != context[key]:
            return False
    return True


def _observation_only(claim):
    trigger = _object(claim.get('trigger'))
    return bool(trigger.get('flood_observed') or trigger.get('weather_hazard') == 'observed_flood')


def _soil_condition_text(text):
    return bool(re.search(r'độ ẩm đất|ẩm độ đất|đất[^,;.!?]{0,35}(?:khô|ướt|đọng|ẩm)|'
                          r'(?:kiểm tra|xác nhận)[^;.!?]{0,55}đất|soil moisture',text,re.I))


def _source_fragments(text):
    """Exact source spans, with soil context separated from main work prose.

    This changes the model projection only. Full original statements and
    applicability remain in canonical source cards, with original checksums.
    No fragment is a new scientific statement or an observed field condition.
    """
    # A governing conditional/negative clause also governs its comma-separated
    # list. Splitting "không phun khi X, Y, Z" into independent statements
    # changes the evidence offered to the generator.
    if re.search(r'\b(?:nếu|không[^.!?]{0,60}khi)\b',text,re.I):
        return [dict(start=0,end=len(text),text=text,role='CONDITIONAL_SOURCE_INFORMATION')]
    # Never delete an if-soil precondition while leaving its action behind.
    # Such a source stays conditional as a whole; absence of a soil input is
    # not evidence that the agronomic precondition can be waived.
    if _soil_condition_text(text) and re.search(r'\b(?:nếu|khi|if|when)\b[^;.!?]{0,90}(?:đất|soil)',text,re.I):
        return [dict(start=0,end=len(text),text=text,role='CONDITIONAL_SOURCE_INFORMATION')]
    result=[];start=0
    for match in [*re.finditer(r'[,;](?!\d)|(?<!\d)\.(?!\d)',text),None]:
        end=match.start() if match else len(text)
        left=start
        while left<end and text[left].isspace():left+=1
        right=end
        while right>left and text[right-1].isspace():right-=1
        if right>left:
            fragment=text[left:right]
            result.append(dict(start=left,end=right,text=fragment,
                role='SUPPLEMENTARY_SOIL_CONTEXT' if _soil_condition_text(fragment) else 'SOURCE_WORK_INFORMATION'))
        start=match.end() if match else len(text)
    return result


def _focused_fragments(text, work):
    """Project exact work-relevant spans, retaining canonical source/cards.

    Never remove a conditional premise to turn its consequent into permission.
    Clause selection is not a general semantic or agronomic correctness judge.
    """
    fragments = _source_fragments(text)
    if re.search(r'\b(?:nếu|khi|if|when)\b', text, re.I) and _soil_condition_text(text):
        return fragments
    missing_table = bool(re.search(r'(?:như|theo|trong|ở)\s+bảng|table\s+(?:above|below)', text, re.I))
    result = []
    for fragment in fragments:
        item = dict(fragment)
        if missing_table and work == 'FERTILIZATION':
            recipe = re.search(r'\s+bằng cách\b', item['text'], re.I)
            if recipe:
                end = item['start'] + recipe.start()
                result.append(dict(item, end=end, text=text[item['start']:end]))
                result.append(dict(start=end, end=item['end'], text=text[end:item['end']],
                                   role='UNAVAILABLE_TABLE_RECIPE_NOT_ACTION'))
                continue
            if re.search(r'\bbảng\b|\btable\b', item['text'], re.I):
                item['role'] = 'UNAVAILABLE_TABLE_RECIPE_NOT_ACTION'
        if (work == 'DRAINAGE' and not re.search(r'\b(?:nếu|khi|if|when|không|trước|sau)\b', text, re.I)
                and re.search(r'vệ sinh|tàn dư', item['text'], re.I)
                and not re.search(r'rãnh|mương|thoát|tiêu nước', item['text'], re.I)):
            item['role'] = 'OTHER_WORK_CONTEXT_NOT_MAIN_ANSWER'
        result.append(item)
    return result


def _outlook_evidence(prepared, original):
    """Expose saved day summaries inside a sowing question's horizon.

    Old projection only carried first-day rain blocks. Other days are context,
    never a selected sowing date, invented forecast or a flood threshold.
    """
    if not any(op['work'] == 'SOWING' for op in original.get('operations', [])):
        return []
    entries = {e['id']: e for e in prepared['context']['evidence']}
    result = []
    for option in prepared['context'].get('checked_work_contract', {}).get('checked_options', []):
        id = option.get('token_id')
        if (option.get('kind') != 'NATIVE_DAY_BLOCK' or option.get('outside_requested_window') is not False
                or id not in original['claims'] or id not in entries):
            continue
        claim, entry = original['claims'][id], entries[id]
        proof = entry.get('checked_proof', {})
        if (claim['kind'] != 'WINDOW_CLOCK_AND_AVAILABLE_RAIN' or claim.get('text') != entry['text']
                or proof.get('candidate_id') != option['candidate_id'] or proof.get('exact_rain_total') is None):
            raise ValueError('OUTLOOK_UNVERIFIED_DAY_BLOCK')
        result.append(dict(id=id, candidate_id=option['candidate_id'], text=claim['text'],
            proof_sha256=claim['proof_sha256'], role='HORIZON_INFORMATION_NOT_SELECTED_WORK_DATE',
            can_authorize_work=False))
    return result


def _question_contract(question, work):
    """Response obligations, not keyword-based agronomic decision rules."""
    time_question = bool(re.search(r'lúc nào|giờ nào|thời điểm nào|khoảng .*giờ', question, re.I))
    return dict(requested_outcome=('RAIN_OUTLOOK_AND_SOWING_RISK' if work == 'SOWING' else
        'WORK_TIME_ADVICE' if time_question else 'WORK_METHOD' if work == 'DRAINAGE' else 'WORK_SUITABILITY'),
        answer_work_before_general_care=True, explain_weather_relevance=True,
        source_conditions_are_not_observations=True, no_new_weather_or_agronomic_threshold=True,
        missing_timing_source_is_not_permission_to_invent_hours=True,
        only_material_or_action_changing_unknowns_in_followup=True)


def _age_check(claim, option, context):
    """Compare only matching time origins; never turn ages into leaf counts."""
    trigger = _object(claim.get('trigger'))
    low = trigger.get('age_min_days', trigger.get('age_min'))
    high = trigger.get('age_max_days', trigger.get('age_max'))
    if low is None and high is None:
        return 'NO_COMPARABLE_AGE_WINDOW'
    if not trigger.get('age_basis') or trigger['age_basis'] != context.get('age_basis'):
        return 'AGE_ORIGIN_UNKNOWN_OR_DIFFERENT'
    start, end = option['age_start_days'], option['age_end_days']
    if start is None or end is None:
        return 'AGE_UNKNOWN'
    if low is not None and end < low:
        return 'BEFORE_SOURCE_WINDOW'
    if high is not None and start > high:
        return 'AFTER_SOURCE_WINDOW'
    if (low is None or start >= low) and (high is None or end <= high):
        return 'WITHIN_SOURCE_WINDOW'
    return 'PARTIAL_SOURCE_WINDOW'


def compile_work_conclusions(prepared, original):
    """Return a derived plan/selection, with all exclusions and parent retained.

    Requested time is preserved: lesser rain alone never moves a farm job.
    Choose one primary action source per operation; alternative protocols are
    archived, not spliced into the same recommendation. Independent mandatory
    constraints remain and are labelled separately. This conservative source
    choice is explicit and measurable, not claimed as an optimal RAG policy.
    """
    from .reference_rag import digest, validate_operation_choice
    if original.get('source_only_unchanged'):
        return dict(source_only_unchanged=True, plan=deepcopy(original), selection=None,
                    conclusions=[], serving_changed=False)
    if digest({k:v for k,v in original.items() if k != 'plan_sha256'}) != original['plan_sha256']:
        raise ValueError('CONCLUSION_PARENT_PLAN_CHANGED')
    if (digest(prepared['context']) != original['ledger_sha256'] or
            digest(prepared['sources']) != original['sources_sha256']):
        raise ValueError('CONCLUSION_CONTEXT_CHANGED')
    plan = deepcopy(original)
    context = _context(prepared)
    option = next(o for o in plan['options'] if o['requested'])
    choices, conclusions, changes = [], [], []
    entries = {e['id']:e for e in prepared['context']['evidence']}
    for op in plan['operations']:
        rel = option['relations'][op['operation_id']]
        # Sowing risk evidence explains suitability; drainage guidance does
        # not become a source permitting sowing. Use metadata, not case IDs.
        if op['work'] == 'SOWING':
            for id, claim in plan['claims'].items():
                if claim['kind'] != 'SOURCE_CONDITIONAL_REFERENCE':
                    continue
                entry = entries.get(id, {})
                body = _object(entry.get('text'))
                use = entry.get('answer_use', {})
                if (body.get('care_group') == 'rain_wind_protection' and
                        use.get('role') == 'DIRECT_WORK_REFERENCE' and
                        _compatible(claim, context) and not _observation_only(claim)):
                    if id not in rel['explanation_ids']:
                        rel['explanation_ids'].append(id)
                        changes.append(dict(operation_id=op['operation_id'], id=id,
                                            change='RAIN_RISK_INFORMATION_FOR_SOWING_NOT_PERMISSION'))
        guidance, excluded = [], []
        for id in rel['conditional_guidance_ids']:
            claim = plan['claims'][id]
            age = _age_check(claim, option, context)
            trigger = _object(claim.get('trigger'))
            body = _object(entries.get(id, {}).get('text'))
            reason = ('SOURCE_CONTEXT_MISMATCH' if not _compatible(claim, context) else
                      'OBSERVED_EVENT_NOT_ESTABLISHED' if _observation_only(claim) else
                      'SOURCE_EVENT_NOT_REQUESTED_OPERATION' if trigger.get('event')=='after_direct_sowing' and op['work']!='SOWING' else
                      'RESEARCH_PROTOCOL_NOT_GENERAL_ACTION_GUIDANCE' if trigger.get('research_protocol_only') else
                      'DESCRIPTIVE_SOURCE_NOT_WORK_ACTION' if not body.get('practice_type') and not trigger.get('phase') else
                      age if age in {'BEFORE_SOURCE_WINDOW', 'AFTER_SOURCE_WINDOW',
                                     'AGE_ORIGIN_UNKNOWN_OR_DIFFERENT', 'PARTIAL_SOURCE_WINDOW'} else None)
            if reason:
                excluded.append(dict(id=id, reason=reason))
            else:
                guidance.append(id)
        # Stable tie break is source order, not an alleged quality score.
        # Explicit age match is stronger applicability evidence than an
        # unanchored observation threshold, but remains conditional guidance.
        ranked = sorted(guidance, key=lambda id: (
            _age_check(plan['claims'][id], option, context) != 'WITHIN_SOURCE_WINDOW',
            sum(k in _object(plan['claims'][id].get('trigger')) for k in
                ('observed_condition','symptoms_required','weather_hazard','growth_condition')),
            rel['conditional_guidance_ids'].index(id)))
        primary = ranked[:1]
        for id in ranked[1:]:
            excluded.append(dict(id=id, reason=('ALTERNATIVE_PROTOCOL_NOT_MERGED'
                if _protocol(plan['claims'][id]) != _protocol(plan['claims'][primary[0]])
                else 'ALTERNATIVE_ACTION_STATEMENT_NOT_MERGED')))
        # No competing action source is offered to the prose model. The full
        # parent pool, explanations and candidate grid remain in this plan.
        rel['conditional_guidance_ids'] = primary
        constraints = list(rel['mandatory_constraint_ids'])
        calendars=[]
        for id,claim in plan['claims'].items():
            if claim['kind']!='SOURCE_CONDITIONAL_REFERENCE' or not _compatible(claim,context):
                continue
            body=_object(entries.get(id,{}).get('text'))
            # Explicit structured lifecycle metadata, not a number extracted
            # from a sentence or an inferred local maturity date. Another
            # document may supply the calendar without supplying the action.
            if (body.get('variable')!='harvest_age' or body.get('age_basis')!=context.get('age_basis')
                or body.get('age_min_days') is None or body.get('age_max_days') is None):
                continue
            proof=dict(age_basis=body['age_basis'],age_min_days=body['age_min_days'],age_max_days=body['age_max_days'])
            signature=(proof['age_basis'],proof['age_min_days'],proof['age_max_days'],claim['source_statement'])
            if any(c['_signature']==signature for c in calendars):continue
            calendars.append(dict(id=id,role='HARVEST_CALENDAR_NOT_READINESS_OR_PHI',
                source_statement=claim['source_statement'],source_statement_sha256=claim['source_statement_sha256'],
                **proof,age_start_days=option['age_start_days'],age_end_days=option['age_end_days'],
                relation=_age_check(dict(trigger=proof),option,context),
                conditions_verified=False,can_authorize_work=False,_signature=signature))
        for calendar in calendars:calendar.pop('_signature')
        info = [id for id in rel['explanation_ids']
                if plan['claims'][id]['kind'] == 'SOURCE_CONDITIONAL_REFERENCE'
                and _compatible(plan['claims'][id], context)
                and not _observation_only(plan['claims'][id])]
        # INFO has no application permission; keep one relevant risk/window
        # source rather than filling the response with the entire pool.
        unusable = {x['id'] for x in excluded if x['reason'] not in {
            'DESCRIPTIVE_SOURCE_NOT_WORK_ACTION', 'BEFORE_SOURCE_WINDOW', 'AFTER_SOURCE_WINDOW'}}
        information = [id for id in info if id not in unusable][:1]
        mode = rel['required_mode'] or ('CONDITIONAL_GUIDANCE' if primary else 'INFORMATION_ONLY')
        # An independently sourced calendar is explanatory context, not an
        # alternate action protocol; it is retained only for harvest work.
        calendar_ids=[c['id'] for c in calendars] if op['work']=='HARVEST' else []
        # Independent explanatory premises complement the action protocol;
        # they do not replace it or inherit permission to perform the work.
        completion_ids=[id for id in rel['context_only_ids'] if id in info
            and _object(plan['claims'][id].get('trigger')).get('reasoning_predicate') in {
                'IRRIGATION_DAY_PERIOD_INFORMATION','FERTILIZER_RAIN_LOSS_INFORMATION'}]
        source_ids = [] if mode == 'CLARIFY_MATERIAL' else list(dict.fromkeys(
            [*(primary if primary else information), *constraints, *calendar_ids, *completion_ids]))
        fact_ids = list(option['numeric_ids'])
        # Facts referencing excluded protocols stay in the audit, not the
        # expression packet. Keep matched-source comparisons and forecast.
        kept_sources = set(source_ids)
        fact_ids = [id for id in fact_ids if not id.startswith('A') or
                    set(plan['claims'][id].get('dependencies', [])) <= kept_sources]
        choice = dict(operation_id=op['operation_id'], candidate_id=option['candidate_id'],
                      mode=mode, source_ids=source_ids, fact_ids=fact_ids)
        choices.append(choice)
        observed_unknown = {}
        for id in primary:
            trigger = _object(plan['claims'][id].get('trigger'))
            observed_unknown[id] = {k:v for k,v in trigger.items() if k in {
                'true_leaf_count', 'healthy_roots_required', 'pests_absent_required',
                'growth_condition', 'previous_fertilization_required', 'days_after_first_topdress_min',
                'days_after_first_topdress_max', 'balanced_growth_required'}}
        age = _age_check(plan['claims'][primary[0]], option, context) if primary else 'NO_ACTION_SOURCE'
        weather = [id for id in option['weather_fact_ids'] if id in fact_ids]
        numeric = [dict(id=id, text=plan['claims'][id]['text'], kind=plan['claims'][id]['kind'],
                        dependencies=plan['claims'][id].get('dependencies', [])) for id in fact_ids]
        conclusions.append(dict(operation_id=op['operation_id'], work=op['work'], candidate_id=choice['candidate_id'],
            verdict=('CLARIFY_MATERIAL' if mode == 'CLARIFY_MATERIAL' else
                     'CONDITIONAL_WORK_OPTION' if primary else 'RISK_INFORMATION_NOT_WORK_PERMISSION'),
            primary_source_ids=primary, information_source_ids=information if not primary else [],
            mandatory_constraint_ids=constraints, excluded_action_sources=excluded,
            calendar_relations=calendars, supplementary_information_ids=calendar_ids+completion_ids,
            age_relation=age, age_is_not_observed_stage=True,
            age_start_days=option['age_start_days'], age_end_days=option['age_end_days'],
            unverified_application_predicates=observed_unknown,
            weather_fact_ids=weather, checked_facts=numeric,
            weather_fit='NOT_PROVEN_BY_AMOUNT_OR_POINT_VALUES',
            weather_relation='KEEP_SOURCE_WEATHER_CONDITIONS_NO_DRY_HOUR_INFERENCE',
            date_choice_reason='KEEP_REQUESTED_WINDOW_NO_PROVED_ALTERNATIVE_SUPERIORITY',
            soil_input_required=False, action_authorized=False))
    plan.update(version=VERSION, parent_plan_sha256=original['plan_sha256'],
                work_conclusions=conclusions, conclusion_lane_changes=changes,
                horizon_evidence=_outlook_evidence(prepared, original))
    plan.pop('plan_sha256')
    plan['plan_sha256'] = digest(plan)
    validate_operation_choice(plan, choices)
    return dict(version=VERSION, source_only_unchanged=False, plan=plan,
                selection=dict(choices=choices), conclusions=conclusions, serving_changed=False)


CONCLUSION_EXPRESSION_POLICY = '''
checked_work_conclusion là kết luận có cấu trúc do máy chủ lập TRƯỚC diễn đạt.
Giữ verdict/candidate/primary_source_ids; không chọn lại quy trình hoặc thêm mốc lá.
Chỉ dùng primary source cho phương án; constraints là ràng buộc riêng, không đổi thành
quy trình chính. WITHIN_SOURCE_WINDOW chỉ chứng minh khớp mốc tuổi trong nguồn, không
chứng minh số lá, rễ, giai đoạn hay mọi điều kiện đã đạt. Giải thích mốc lá là điều kiện
của tài liệu, không là dữ kiện đã biết về cây người hỏi. Không ghép quy trình khác nhau.
RISK_INFORMATION_NOT_WORK_PERMISSION: giải thích rủi ro liên quan và nguồn, không nói
đã phải hoãn gieo, đã ngập, đã ráo hay đã được phép làm. Không từ chối rỗng.
Không biến ngày sau gieo thành giai đoạn established/establishing khi chưa biết.
Không gọi ngừng bón đạm là thời gian cách ly thuốc; ngược lại PHI không là ngày thu
hoạch tự suy ra. Đất chỉ nhắc thêm trong soil_note, không điều kiện chính.
Phương án phải trả lời công việc và khung hỏi, chỉ nhắc điều kiện nguồn liên quan;
không tự nói phun/tưới được nếu verdict chỉ thông tin. Câu sau giải thích ích lợi,
không chép dài toàn bộ tài liệu. Weather/độ lệch do máy chủ xuất, không bịa nóng/mưa lớn.
source_statement trong view là các đoạn nguyên văn được chọn cho lời đáp chính,
không phải bản đầy đủ; server giữ bản đầy đủ/trang/link. supplementary_source_fragments
chỉ dùng soil_note nếu hữu ích; không chép vào proposal/source_explanation. Các chú giải
kiểm tra đất do server giữ, không là yêu cầu đầu vào. Không nói dùng lượng trong bảng
khi bảng/liều không được cung cấp. Chỉ nêu mốc và điều kiện có dữ liệu.
So tuổi đúng A đã có trong question_context_prose_ids có thể dùng trong proposal;
không biến so tuổi thành xác nhận lá/giai đoạn. Nếu hỏi rõ vật tư trong proposal thì
không cần lặp ở follow_up_question; taxonomy nước/phân lá/thuốc do server sở hữu.
question_contract xác định điều người hỏi cần được giải đáp. Hỏi giờ thì trả lời
về thời điểm, không chỉ kể cách tưới; nếu nguồn thiếu hướng dẫn giờ, nêu rõ phần
có thể tư vấn và đúng chỗ còn thiếu, không bịa một giờ tốt hoặc chỉ từ chối.
Không yêu cầu xác nhận đã đọc bao bì; trình bày lưu ý dùng theo nhãn trực tiếp.
checked_horizon_evidence là các khối ngày đã kiểm, server sẽ xuất nguyên văn.
Khi hỏi nhiều ngày, giải thích nguy cơ và phạm vi dữ liệu đó, không chỉ nói mưa
của ngày đầu. Không suy úng thực tế hoặc giờ khô từ tổng mưa. Không gọi toàn bộ
khoảng đã phủ đủ nếu còn khoảng trống. Thuật ngữ nông học trong nguồn (ví dụ úng,
thoát nước, cách ly) phải đúng nghĩa và chính tả; không thay bằng từ gần âm.
'''


ANSWER_FIRST_POLICY = '''
YÊU CẦU DIỄN ĐẠT CHO NGƯỜI TRỒNG (answer-first-v1):
proposal phải trả lời trực tiếp CÔNG VIỆC họ hỏi ngay câu đầu, không mở bằng
"Theo tài liệu", "Tài liệu nêu", "Với cây..." hoặc một danh sách mốc kỹ thuật.
Nếu có phương án có điều kiện, nói phương án đó và đúng điều kiện làm thay đổi
quyết định trong cùng câu. Không mở bằng lời từ chối chung rồi kể tài liệu.
Nếu chưa có nguồn cho thao tác cụ thể, nói đúng điều chưa quyết được, đồng thời
cung cấp thông tin hữu ích đã có; không bịa một lựa chọn để làm câu nghe chắc chắn.
Hỏi nhiều việc thì trả lời đủ từng việc, không gộp phun thuốc với phun nước/phân lá.
source_explanation giải thích ngắn vì sao phương án phù hợp/đáng cân nhắc theo
nguồn đã chọn. Các con số tuổi, khoảng và ordinal chỉ được dùng với đúng evidence.
Không lặp đề xuất, toàn bộ điều kiện, hay các mốc thu không liên quan ở phần này.
Máy chủ chèn tên cây, tuổi đúng ngày hỏi, số Weather và độ lệch sau đề xuất, trước
căn cứ nguồn. Bạn không diễn đạt lại Weather: không tự gọi hanh khô, ít ẩm, mưa nhỏ,
mưa lớn, giờ ráo, hoặc suy ra đất thiếu nước từ nhiệt độ/RH/tổng mưa.
Chỉ nói đang trong mốc công việc khi age_relation=WITHIN_SOURCE_WINDOW và cùng
gốc tuổi. Không đổi ngày sau lần bón trước thành tuổi sau gieo. Nếu nguồn chỉ nêu
lá/rễ, giữ đó là điều kiện, không nhận cây đã có lá/rễ ấy. Không tự xác nhận giai đoạn.
Giữ mốc ngừng bón và cách ly đúng loại công việc; không nhắc lặp ở nhiều đoạn.
Không thêm ngưỡng, liều, ngày dời lịch hay thời gian chờ không có nguồn.
'''


def _answer_first_publication(checked, prepared, plan, packet, value, *, revision='v1'):
    """Compose validated roles; preserve exact detailed facts outside the lead.

    This is an opt-in presentation of the same checked conclusion, not a new
    agronomic decision or permission inferred from amount/point forecasts.
    """
    from decimal import Decimal
    from zoneinfo import ZoneInfo
    from .reference_rag import OPERATION_LABELS, source_cards_markdown, digest
    from .work_feasibility import _number, _time
    concise_availability=revision=='v9'
    source_bound=revision in {'v8','v9'}
    recommendations_enabled=revision in {'v7','v8','v9'}
    compact_weather=revision in {'v6','v7','v8','v9'}
    if compact_weather:revision='v5'
    recommendations={}
    if recommendations_enabled:
        from .work_decision import compile_work_recommendations
        recommendations={r['operation_id']:r for r in compile_work_recommendations(prepared,plan,sowing_preparation=source_bound)}
    source_claims={};dependency_followup=None
    if source_bound:
        from .work_decision import compile_source_bound_claims,compile_decision_followup
        translations=None
        if concise_availability:
            from pathlib import Path
            path=Path(__file__).resolve().parents[4]/'configs/rag_sources/source_display_translations_v1.json'
            translations=json.loads(path.read_text(encoding='utf8'))
        source_claims={r['operation_id']:r for r in compile_source_bound_claims(prepared,plan,display_translations=translations)}
        dependency_followup=compile_decision_followup(prepared,plan)
    entries={e['id']:e for e in prepared['context']['evidence']}
    context=_context(prepared)
    def cited(paragraph):
        refs=sorted({entries[id]['citation'] for id in paragraph.evidence_ids if entries[id].get('citation')})
        return paragraph.text+''.join(' ['+str(n)+']' for n in refs)
    proposals=[];reasons=[];notes=[];bound_leads=[];reason_ownership=[];plain_terms=[]
    source_window_context=[]
    omitted={n['operation_id'] for n in checked['omitted_optional_notes']}
    for section in value.sections:
        if re.match(r'\s*(?:theo\s+(?:tài liệu|nguồn)|tài liệu\s+(?:nêu|cho biết)|với\s+cây)\b',section.proposal.text,re.I):
            raise ValueError('ANSWER_FIRST_SOURCE_PREAMBLE')
        op=next(o for o in plan['operations'] if o['operation_id']==section.operation_id)
        text=('Bạn định phun nước, phân bón lá hay thuốc bảo vệ thực vật?'
            if section.operation_id in checked['server_material_clarification_operations'] else cited(section.proposal))
        conclusion=next(c for c in plan['work_conclusions'] if c['operation_id']==section.operation_id)
        completion=next((a for a in plan.get('source_completion_assessments',[])
            if a['operation_id']==section.operation_id and a['predicate']=='FERTILIZER_RAIN_LOSS_INFORMATION'),None)
        # A reviewed conditional option already exists. Publish that exact
        # server-owned clause plus the exact primary timing fragments instead
        # of trusting a model to paraphrase "after first TOPDRESS" as "after
        # first fertilization". This applies by typed premise, never case ID.
        bound=None
        recommendation=recommendations.get(section.operation_id)
        if recommendation:
            refs=sorted({entries[id]['citation'] for id in recommendation['source_ids'] if entries[id].get('citation')})
            bound=recommendation['proposal']
            text=bound+''.join(' ['+str(n)+']' for n in refs)
            bound_leads.append(dict(operation_id=section.operation_id,text=bound,
                primary_source_ids=conclusion['primary_source_ids'],source_completion_id=None,
                owner=recommendation['owner'],recommendation_sha256=recommendation['recommendation_sha256'],
                replaced_model_proposal=cited(section.proposal)))
            weather_conditions=[x for x in recommendation['source_weather_conditions']
                                if x['predicate'] in {'AVOID_RAIN_NEAR_APPLICATION','WATERLOGGING_SUSCEPTIBILITY'}]
            reasons.extend('Điều kiện theo nguồn: '+x['text']+' ['+str(x['citation'])+']' for x in weather_conditions)
            reasons.extend('Thời điểm theo nguồn: '+m['text']+' ['+str(m['citation'])+']'
                           for m in recommendation['method_information']
                           if not any(m['text'] in x['text'] for x in weather_conditions))
            reason_ownership.append(dict(operation_id=section.operation_id,text=cited(section.proposal),
                evidence_ids=list(section.proposal.evidence_ids),reason='MODEL_PROPOSAL_ARCHIVED_SOURCE_WEATHER_RECOMMENDATION_OWNS_MAIN'))
        if (not recommendation and revision!='v4' and completion and completion['rain']['positive_periods'] and
                conclusion['verdict']=='CONDITIONAL_WORK_OPTION' and conclusion['primary_source_ids']):
            brief=next(b for b in checked['server_source_completion'] if b['citation']==completion['citation'])
            sentence=re.search(r'Nếu cây đã đến lần bón[^.]*\.',brief['text'])
            if sentence:
                refs=sorted({entries[id]['citation'] for id in conclusion['primary_source_ids']
                    if entries[id].get('citation')} | {completion['citation']})
                bound=(('Với các khoảng có mưa dự báo này, bạn có thể cân nhắc tưới phân khi trời tạnh '
                    'và cây đã đến lần bón; tránh tưới khi đang mưa để hạn chế phân bị nước mưa cuốn trôi.')
                    if revision=='v5' else ('Bạn có thể cân nhắc tưới phân lúc trời tạnh nếu đã đến đợt bón; '
                    'tránh tưới khi đang mưa để hạn chế phân gặp mưa.') if revision=='v3' else sentence.group())
                text='**'+OPERATION_LABELS[op['work']]+'** '+bound+''.join(' ['+str(n)+']' for n in refs)
                bound_leads.append(dict(operation_id=section.operation_id,text=bound,
                    primary_source_ids=conclusion['primary_source_ids'],source_completion_id=completion['evidence_id'],
                    owner=('SERVER_WEATHER_BOUND_CONDITIONAL_OPTION' if revision=='v5' else
                        'SERVER_CHECKED_CONDITIONAL_OPTION_EXPLAINED' if revision=='v3' else
                        'SERVER_EXISTING_CHECKED_CONDITIONAL_OPTION'),replaced_model_proposal=cited(section.proposal)))
                for id in conclusion['primary_source_ids']:
                    claim=plan['claims'][id]
                    spans=[f['text'] for f in _focused_fragments(claim['source_statement'],op['work'])
                           if f['role'] in {'SOURCE_WORK_INFORMATION','CONDITIONAL_SOURCE_INFORMATION'}]
                    n=entries[id].get('citation')
                    trigger=_object(claim.get('trigger'))
                    if revision in {'v2','v3','v5'} and trigger.get('event')=='after_first_topdress' and all(
                            trigger.get(k) is not None for k in ('days_after_first_topdress_min','days_after_first_topdress_max')):
                        source_reason=('Theo tài liệu, lần bón thúc thứ hai được tính từ lần bón thúc thứ nhất: '
                            +str(trigger['days_after_first_topdress_min'])+'–'+str(trigger['days_after_first_topdress_max'])
                             +' ngày sau lần đó. Đây không phải số ngày sau gieo.')
                    else:source_reason='Theo tài liệu: '+'; '.join(spans)
                    reasons.append(source_reason+(' ['+str(n)+']' if n else ''))
        if source_bound and bound is None and section.operation_id in source_claims:
            claim=source_claims[section.operation_id]
            # Exact, selected evidence replaces unverified paraphrase, rather
            # than a keyword blacklist of the last two observed hallucinations.
            bound='Hướng dẫn '+OPERATION_LABELS[op['work']].lower()+' theo tài liệu: '
            bound+='; '.join(s.get('display_text',s['text'])+(' ['+str(s['citation'])+']' if s['citation'] else '') for s in claim['spans'])
            text=bound
            bound_leads.append(dict(operation_id=section.operation_id,text=bound,
                owner=claim['owner'],claim_sha256=claim['claim_sha256'],
                primary_source_ids=conclusion['primary_source_ids'],source_completion_id=None,
                replaced_model_proposal=cited(section.proposal)))
            reason_ownership.append(dict(operation_id=section.operation_id,text=cited(section.proposal),
                evidence_ids=list(section.proposal.evidence_ids),reason='MODEL_PROPOSAL_ARCHIVED_EXACT_SOURCE_OWNS_MAIN'))
        proposals.append(('**'+OPERATION_LABELS[op['work']]+'** '+text) if len(value.sections)>1 and bound is None else text)
        if revision=='v5' and bound is not None and section.source_explanation:
            reason_ownership.append(dict(operation_id=section.operation_id,
                evidence_ids=list(section.source_explanation.evidence_ids),text=cited(section.source_explanation),
                reason=('SOURCE_WEATHER_RECOMMENDATION_OWNS_REASON_MODEL_EXPLANATION_IN_DETAIL' if recommendation else
                    'FERTIGATION_OPTION_AND_EVENT_CLOCK_OWNED_BY_SERVER_MODEL_EXPLANATION_IN_DETAIL')))
        if section.source_explanation and bound is None:
            if revision in {'v2','v3'}:
                reason_ownership.append(dict(operation_id=section.operation_id,
                    evidence_ids=list(section.source_explanation.evidence_ids),
                    text=cited(section.source_explanation),
                    reason='OPTIONAL_MODEL_EXPLANATION_ARCHIVED_SOURCE_AND_CHECKED_RELATIONS_PUBLISHED_ONCE'))
            else:reasons.append(cited(section.source_explanation))
        if section.soil_note and section.operation_id not in omitted:notes.append(cited(section.soil_note))
    option=next(o for o in plan['options'] if o['requested'])
    left=_time(prepared['context']['requested_start']);right=_time(prepared['context']['requested_end'])
    age=option.get('age_start_days');end_age=option.get('age_end_days')
    origin={'DAS':'sau gieo','DAT':'sau cấy'}.get(context.get('age_basis'))
    farm='Cây '+str(context.get('crop_name') or context.get('crop'))
    if age is not None and end_age is not None and origin and not context.get('prospective_sowing_not_completed'):
        farm+=', '+(str(age) if age==end_age else str(age)+'–'+str(end_age))+' ngày '+origin+' trong khoảng hỏi'
    farm+=' ('+left.strftime('%H:%M %d/%m/%Y')+'–'+right.strftime('%H:%M %d/%m/%Y')+').'
    calendar_context=[entries[id]['text'] for id in checked['published_fact_ids']
        if plan['claims'][id]['kind']=='REPORTED_CALENDAR_NOT_PHI']
    weather=[];rain_seen=set();zone=ZoneInfo('Asia/Ho_Chi_Minh')
    for a in plan.get('work_weather_assessments',[]):
        if digest({k:v for k,v in a.items() if k!='assessment_sha256'})!=a['assessment_sha256']:
            raise ValueError('FEASIBILITY_ASSESSMENT_CHANGED')
        rain=a['rain'];periods=rain['periods'];signature=digest(rain)
        if signature in rain_seen:continue
        rain_seen.add(signature)
        if periods:
            clock=lambda t:_time(t).astimezone(zone).strftime('%H:%M %d/%m')
            if compact_weather:
                dates={_time(p[k]).astimezone(zone).date() for p in periods for k in ('start','end')}
                if dates=={left.date()}:clock=lambda t:_time(t).astimezone(zone).strftime('%H:%M')
            if revision in {'v3','v4','v5'}:
                weather.append(('Tổng mưa '+clock(periods[0]['start'])+'–'+clock(periods[-1]['end'])+': '
                    if compact_weather else 'Từ '+clock(periods[0]['start'])+' đến '+clock(periods[-1]['end'])+
                    ', tổng lượng mưa dự báo là ')+_number(rain['total_of_known_periods_mm'])+' mm.')
                if len(periods)<=4:
                    weather.append('Mưa dự báo theo từng khoảng: '+'; '.join(
                        clock(p['start'])+'–'+clock(p['end'])+': '+_number(p['amount_mm'])+' mm' for p in periods)+'.')
                qualification='Các số trên là tổng mưa theo khoảng, chưa chỉ ra giờ tạnh để chọn một giờ làm cụ thể.'
                if revision=='v5':checked['deferred_weather_details'].append(qualification)
                else:weather.append(qualification)
            else:
                weather.append('Dự báo từ '+clock(periods[0]['start'])+' đến '+clock(periods[-1]['end'])+
                    ': tổng '+_number(rain['total_of_known_periods_mm'])+' mm mưa trong '+_number(rain['covered_hours'])+' giờ có dữ liệu.'+
                    (' Phần còn lại của khoảng hỏi chưa đủ dữ liệu mưa.' if not rain['complete_requested_window'] else '')+
                    ' Chưa xác định được giờ mưa hay tạnh bên trong các khoảng dự báo.')
            if Decimal(rain['requested_hours'])>24:
                weather.append('Trong '+str(len(periods))+' khoảng dự báo có dữ liệu, '
                    +str(rain['positive_periods'])+' khoảng có mưa dự báo. Số khoảng có mưa không cho biết mưa rơi liên tục hoặc cường độ mưa.')
        elif not concise_availability:weather.append('Dự báo mưa chưa bao phủ trọn khung giờ bạn hỏi; chưa xác định được lúc ráo để làm việc.')
    works={o['work'] for o in plan['operations']}
    fact_ids=checked['published_fact_ids']
    # Point ranges and reference deviations retain their original qualifiers.
    # Do not call point values a period mean, or a general crop range stage-specific.
    for prefix in ('T','H','U'):
        if prefix=='U' and 'SPRAY' not in works:continue
        if prefix in {'T','H'} and not works & ({'IRRIGATION','SPRAY','TRANSPLANTING','SHADING'} |
                ({'FERTILIZATION'} if revision=='v5' else set())):continue
        weather.extend(entries[id]['text'] for id in fact_ids if id.startswith(prefix))
    weather_first=revision=='v5' and not checked['server_material_clarification_operations']
    if weather_first:
        point_weather=[entries[id]['text'] for prefix in ('T','H','U') for id in fact_ids
                       if id.startswith(prefix) and entries[id]['text'] in weather]
        weather=list(dict.fromkeys([*point_weather,*weather]))
    if compact_weather:
        point_prefix='Ở các mốc đã có dự báo trong khoảng hỏi, '
        points=[s for s in weather if s.startswith(point_prefix)]
        remaining=[s for s in weather if s not in points]
        summary=('Tại các mốc dự báo, '+', '.join(s[len(point_prefix):].removesuffix('.') for s in points)+'.') if points else ''
        if remaining and remaining[0].startswith('Tổng mưa '):summary+=(' ' if summary else '')+remaining.pop(0)
        weather=([summary] if summary else [])+remaining
    if 'SHADING' in works:
        weather.extend(entries[id]['text'] for id in fact_ids if id.startswith('X'))
    # These are already source-/forecast-checked relations, not new advice
    # composed from a keyword. Display the reason once here; exact totals and
    # full relation wording remain in the detailed section below.
    checked_reasons=[]
    for brief in checked['server_source_completion']:
        if recommendations_enabled and any(a['citation']==brief['citation'] and a['operation_id'] in recommendations
                for a in plan.get('source_completion_assessments',[])):
            reason_ownership.append(dict(text=brief['text'],citation=brief['citation'],reason='SOURCE_COMPLETION_OWNED_BY_CHECKED_RECOMMENDATION'))
            continue
        if revision=='v5' and any(lead['source_completion_id']==a['evidence_id']
                and a['citation']==brief['citation'] for lead in bound_leads
                for a in plan.get('source_completion_assessments',[])):
            reason_ownership.append(dict(text=brief['text'],citation=brief['citation'],
                reason='RAIN_LOSS_REASON_ALREADY_IN_WEATHER_BOUND_CONDITIONAL_OPTION'))
            continue
        text=brief['text'].split(' Phần dự báo có dữ liệu từ ',1)[0]
        text=text.split(' Đây là phương án theo thời tiết',1)[0]
        if concise_availability:
            # Availability diagnostics are already in the structured Weather
            # trace. Keep the source's actual timing instruction public.
            text=text.split(' Chưa có khoảng mưa trọn vẹn nằm trong khung hỏi để tính tổng;',1)[0]
        for lead in bound_leads:text=text.replace(' '+lead['text'],'')
        if revision in {'v2','v3','v4'} and any(a['predicate']=='IRRIGATION_DAY_PERIOD_INFORMATION'
                and a['citation']==brief['citation'] for a in plan.get('source_completion_assessments',[])):
            # Proposal/source card own timing; the additional reason connects
            # the forecast to excess watering without repeating clock advice.
            text='Nước mưa cũng góp vào lượng nước cây nhận; vì vậy cần tính đến phần mưa dự báo khi tưới bổ sung, tránh tưới quá nhiều theo nguồn ['+str(brief['citation'])+'].'
        if revision=='v4' and any(a['predicate']=='FERTILIZER_RAIN_LOSS_INFORMATION'
                and a['citation']==brief['citation'] for a in plan.get('source_completion_assessments',[])):
            text='Khi bố trí bón, cần tránh để phân gặp mưa vì nguồn nêu nguy cơ nước mưa làm rửa trôi phân bón ['+str(brief['citation'])+'].'
        checked_reasons.append(text)
    for bridge in checked['server_work_weather_reasoning']:
        if bridge['operation_id'] in recommendations:
            reason_ownership.append(dict(text=bridge['text'],operation_id=bridge['operation_id'],reason='WEATHER_BRIDGE_OWNED_BY_CHECKED_RECOMMENDATION'))
            continue
        text=bridge['text'].split(' Tổng của các khoảng dự báo có dữ liệu từ ',1)[0]
        if revision in {'v2','v3','v4','v5'}:
            assessment=next(a for a in plan['work_weather_assessments'] if a['operation_id']==bridge['operation_id'])
            rule=next(x for x in assessment['source_rules'] if x['rule_id']==bridge['source_rule_id'])
            citation=' ['+str(rule['citation'])+']' if rule['citation'] else ''
            predicate=rule['predicate']
            if predicate=='PRODUCT_PHI_REQUIRED':
                reason_ownership.append(dict(operation_id=bridge['operation_id'],source_rule_id=rule['rule_id'],
                    text=bridge['text'],reason='PHI_OWNED_BY_MANDATORY_SOURCE_CONSTRAINT_AND_REPORTED_CALENDAR'))
                continue
            if predicate=='PREPARE_DRAINAGE':
                text='Dự báo có mưa trong phần thời gian đã nêu; việc chuẩn bị mương rãnh theo nguồn giúp chủ động thoát nước khi mưa đến'+citation+'. Dự báo chưa xác nhận ruộng đang ngập.'
            elif predicate=='AVOID_RAIN_NEAR_APPLICATION':
                text='Các khoảng dự báo trên vẫn có mưa; điều này cần được đối chiếu với yêu cầu tránh mưa khi phun của tài liệu'+citation+'. Chưa có dữ liệu để chọn chính xác giờ tạnh trong từng khoảng.'
            elif predicate=='WATERLOGGING_SUSCEPTIBILITY':
                text='Mưa được dự báo lặp lại trong phần thời gian đã nêu. Do nguồn cho biết cây chịu úng kém'+citation+', khả năng thoát nước là điểm cần lưu ý khi chuẩn bị gieo; dự báo chưa chứng minh ruộng sẽ úng.'
        checked_reasons.append(text)
    reasons.extend(checked_reasons)
    if revision in {'v2','v3','v4','v5'}:
        # Archiving a secondary explanation must not hide the source's useful
        # day-period guidance. Retain its exact sentence, including conditions;
        # it is a source recommendation, not proof of a dry forecast hour.
        visible=' '.join([*proposals,*reasons])
        for conclusion in plan['work_conclusions']:
            for id in conclusion['primary_source_ids']:
                claim=plan['claims'][id]
                if _object(claim.get('trigger')).get('phase')!='WEATHER_SELECTION':continue
                for sentence in re.split(r'(?<=[.!?;])\s+',claim['source_statement']):
                    periods=re.findall(r'buổi sáng|sáng sớm|chiều mát',sentence,re.I)
                    if periods and not all(term.casefold() in visible.casefold() for term in periods):
                        n=entries[id].get('citation')
                        reasons.append('Về thời điểm theo nguồn: '+sentence+(' ['+str(n)+']' if n else ''))
                        visible+=' '+sentence
                        reason_ownership.append(dict(operation_id=conclusion['operation_id'],
                            evidence_ids=[id],text=sentence,
                            reason='EXACT_SOURCE_DAY_PERIOD_RETAINED_NOT_FORECAST_HOUR_PERMISSION'))
    if revision in {'v3','v4','v5'}:
        # These references were already retrieved and explicitly classified as
        # window INFORMATION in the frozen option. Restore their checked age
        # comparisons without adopting a competing action protocol.
        for conclusion in plan['work_conclusions']:
            rel=option['relations'][conclusion['operation_id']]
            for id in rel.get('source_window_information_ids',[])[:1]:
                claim=plan['claims'][id]
                if (claim['kind']!='SOURCE_CONDITIONAL_REFERENCE' or not _compatible(claim,context)
                        or _age_check(claim,option,context) not in {
                            'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','WITHIN_SOURCE_WINDOW'}):continue
                comparisons=[fid for fid in option['numeric_ids'] if
                    plan['claims'][fid]['kind']=='AGE_COMPARISON_ONLY' and
                    plan['claims'][fid].get('dependencies')==[id]]
                if not comparisons:continue
                card=deepcopy(claim['source_card'])
                if (card['quote']!=claim['source_statement'] or
                        digest(card['quote'])!=card['quote_sha256']):
                    raise ValueError('CONCLUSION_WINDOW_QUOTE_CHANGED')
                n=card.get('citation');citation=' ['+str(n)+']' if n else ''
                relation=_age_check(claim,option,context)
                status={'BEFORE_SOURCE_WINDOW':'còn trước mốc này',
                    'AFTER_SOURCE_WINDOW':'đã qua mốc này','WITHIN_SOURCE_WINDOW':'nằm trong mốc này'}[relation]
                age_text=str(option['age_start_days'])+(('–'+str(option['age_end_days']))
                    if option['age_end_days']!=option['age_start_days'] else '')
                origin={'DAS':'sau gieo','DAT':'sau cấy'}[context['age_basis']]
                text=('Một lịch công việc khác trong tài liệu ghi: '+claim['source_statement']+citation+
                    ' Cây '+age_text+' ngày '+origin+' '+status+
                    '. Đây là mốc đối chiếu của quy trình riêng, chưa xác nhận cây đã đến đợt theo lịch đang áp dụng.')
                if revision=='v5':reasons.append(text)
                else:reasons.insert(0,text)
                source_window_context.append(dict(operation_id=conclusion['operation_id'],source_id=id,
                    comparison_fact_ids=comparisons,relation=_age_check(claim,option,context),text=text,
                    role='RETRIEVED_WINDOW_INFORMATION_NOT_SELECTED_ACTION_PROTOCOL',can_authorize_work=False))
                if not any(c['evidence_id']==id for c in checked['source_cards']):checked['source_cards'].append(card)
                for fid in comparisons:
                    if entries[fid]['text']!=plan['claims'][fid]['text']:
                        raise ValueError('CONCLUSION_WINDOW_COMPARISON_CHANGED')
                    if fid not in checked['published_fact_ids']:checked['published_fact_ids'].append(fid)
    pertinent_age_sources={id for c in plan['work_conclusions'] for id in c['primary_source_ids']}
    pertinent_age_sources.update(x['id'] for c in plan['work_conclusions'] if c['work']=='HARVEST'
                                 for x in c.get('calendar_relations',[]))
    reasons.extend(entries[id]['text'] for id in fact_ids if id.startswith('A') and
                   set(plan['claims'][id].get('dependencies',[]))<=pertinent_age_sources)
    if revision=='v1':reasons.extend(checked['server_calendar_statements'])
    constraints=[]
    already=' '.join([*proposals,*reasons])
    for text in checked['server_published_constraints']:
        if text not in already:constraints.append(text)
    follow=checked.get('published_follow_up_question')
    if source_bound:
        if follow:reason_ownership.append(dict(text=follow,reason='MODEL_FOLLOWUP_ARCHIVED_TYPED_DEPENDENCY_OWNS_MAIN'))
        follow=dependency_followup['question'] if dependency_followup else None
        checked['published_follow_up_question']=follow
        relation=checked['checked_work_decision']['cross_work']
        relation_note=None
        if relation['kind']=='JOINT' and not relation['verified_joint_instruction_ids']:
            relation_note=('Các nguồn trên hướng dẫn từng việc riêng, chưa chỉ dẫn thứ tự hoặc khoảng chờ '
                'khi làm chung. Vì vậy đây chưa phải một lịch phối hợp các việc đã được kiểm.')
        elif relation['kind']=='ALTERNATIVES' and relation['preferred_operation_id'] is None:
            relation_note=('Các nguồn trên cung cấp thông tin cho từng lựa chọn; chưa có căn cứ trong '
                'các nguồn này để kết luận lựa chọn nào phù hợp hơn trong khoảng bạn hỏi.')
        if relation_note:proposals.append(relation_note)
        checked['source_bound_relationship_note']=relation_note
    if recommendations_enabled and follow and all(s.operation_id in recommendations for s in value.sections) and not any(
            r['follow_up_needed'] for r in recommendations.values()):
        reason_ownership.append(dict(text=follow,reason='FOLLOWUP_NOT_LINKED_TO_ANY_DECISION_CHANGING_DEPENDENCY'))
        follow=None
    if weather_first:
        clock_label=(left.strftime('%d/%m/%Y') if left.hour==right.hour==0 and (right-left).total_seconds()==86400
            else left.strftime('%H:%M %d/%m')+'–'+right.strftime('%H:%M %d/%m'))
        parts=['**Thời tiết '+clock_label+'**',*dict.fromkeys(weather),'**Khuyến cáo**',*proposals,
               '**Đối chiếu cây và tài liệu**',farm,*calendar_context]
        if reasons:parts+=list(dict.fromkeys(reasons))
    else:
        parts=[*proposals,'**Cây và thời tiết**',farm,*calendar_context,*dict.fromkeys(weather)]
        if reasons:parts+=['**Vì sao**',*dict.fromkeys(reasons)]
    if constraints or notes:parts+=['**Lưu ý khi thực hiện**',*dict.fromkeys([*constraints,*notes])]
    if follow and follow not in ' '.join(proposals):parts.append(follow)
    main='\n\n'.join(parts)
    if revision in {'v2','v3','v4','v5'}:
        if 'bón thúc' in main.lower() or re.search(r'\bthúc\s*[12]\b',main,re.I):
            plain_terms.append(dict(term='bón thúc',text='Bón thúc là các lần bón bổ sung trong quá trình chăm sóc; số lần và mốc áp dụng vẫn theo quy trình được trích.',
                scope='PLAIN_LANGUAGE_NAME_FOR_EXISTING_FEEDING_EVENTS_NOT_NEW_TIMING_OR_DOSE',
                source_ids=list(dict.fromkeys(id for c in plan['work_conclusions'] for id in c['primary_source_ids']
                    if 'thúc' in plan['claims'][id].get('source_statement','').lower()))))
        if 'lá thật' in main.lower():
            plain_terms.append(dict(term='lá thật',text='Lá thật là lá phát triển sau lá mầm; khi đếm lá thật thì không tính lá mầm.',
                scope='BOTANICAL_TERM_ONLY_NOT_LEAF_COUNT_FROM_CROP_AGE_OR_WORK_PERMISSION',
                source_url='https://ucanr.edu/blog/under-solano-sun/article/tiny-garden-surprise',
                source_title='University of California Agriculture and Natural Resources — A Tiny Garden Surprise',
                reviewed_excerpt='Cotyledons are not considered “true” leaves of the plant because they are actually part of the seed or embryo.'))
        if plain_terms:
            main+='\n\n**Giải thích từ trong tài liệu**\n\n'+'\n\n'.join(x['text']+
                (' [Đọc giải thích lá mầm và lá thật]('+x['source_url']+').' if x.get('source_url') else '') for x in plain_terms)
    # Full numeric/source/relationship evidence remains readable, with its old
    # IDs/proofs. Selecting the lead does not erase inconvenient facts or limits.
    details=list(dict.fromkeys([*[entries[id]['text'] for id in fact_ids],
        *[x['text'] for x in checked['server_outlook_statements']],
        *[x['text'] for x in checked['server_work_weather_reasoning']],
        *[x['text'] for x in checked['server_source_completion']],
        *checked['deferred_weather_details'],*[x['text'] for x in reason_ownership if not source_bound or
            ('MODEL_' not in x['reason'] and not x.get('evidence_ids'))],
        *checked['server_calendar_statements'],*[x['text'] for x in source_window_context]]))
    if concise_availability:
        # Keep every selected source record, including distinct scope aliases
        # that share a citation/quote. Never silently discard their metadata.
        card_ids={card['evidence_id'] for card in checked['source_cards']}
        for conclusion in plan['work_conclusions']:
            for id in conclusion['primary_source_ids']+conclusion['mandatory_constraint_ids']:
                if id not in card_ids:
                    checked['source_cards'].append(deepcopy(plan['claims'][id]['source_card']));card_ids.add(id)
    public_details=([entries[id]['text'] for id in fact_ids
                     if plan['claims'][id]['kind']=='REFERENCE_COMPARISON_ONLY']
                    if concise_availability else details)
    checked.update(main_answer=main,answer=main+
        '\n\n**Trích tài liệu — đọc thêm**\n\n'+source_cards_markdown(checked['source_cards'],distinguish_scope_metadata=source_bound)+
        ('\n\n**Đối chiếu môi trường với tài liệu**\n\n'+'\n\n'.join(public_details) if concise_availability and public_details else
         '' if concise_availability else '\n\n**Chi tiết dự báo và đối chiếu**\n\n'+'\n\n'.join(public_details)),
        presentation_order=('WEATHER_THEN_CONDITIONAL_WORK_THEN_CROP_SOURCE' if weather_first
            else 'DIRECT_WORK_THEN_FARM_WEATHER_THEN_SOURCE_REASON'),
        presentation_version=('weather-first-v9' if concise_availability else 'weather-first-v8' if source_bound else 'weather-first-v7' if recommendations_enabled else 'weather-first-v6' if compact_weather else
            ('weather-first-' if revision=='v5' else 'answer-first-')+revision),detailed_fact_statements=details,
        source_constrained_leads=bound_leads,
        explanation_ownership=reason_ownership,plain_language_terms=plain_terms,
        source_window_context=source_window_context,
        diagnostic_detail_location='STRUCTURED_TRACE_NOT_FARMER_ANSWER' if concise_availability else 'PUBLIC_DETAIL_SECTION',
        source_prose_owner=('SERVER_CHECKED_FERTIGATION_OPTION_EVENT_CLOCK_AND_MODEL_OTHER_WORK' if revision=='v5' else
            'GEMINI_VALIDATED_PROPOSAL_SERVER_CHECKED_REASON_OPTIONAL_EXPLANATION_IN_DETAIL'
            if revision in {'v2','v3'} else 'GEMINI_VALIDATED_PROPOSAL_AND_SOURCE_EXPLANATION'))
    if recommendations_enabled:
        checked['checked_work_recommendations']=list(recommendations.values())
        checked['source_prose_owner']='SERVER_CHECKED_SOURCE_WEATHER_RECOMMENDATIONS_MODEL_UNMATCHED_OPERATIONS'
    if source_bound:
        checked['source_bound_claims']=list(source_claims.values())
        checked['dependency_followup']=dependency_followup
        checked['source_prose_owner']='SERVER_EXACT_SOURCE_SPANS_AND_CHECKED_WEATHER_JOINS_MODEL_GAPS_ONLY'
    return checked


def conclusion_expression_view(packet, plan, *, prepared=None, decision_first=False):
    from .reference_rag import role_checked_expression_view
    view = role_checked_expression_view(packet, plan, revision='v2')
    conclusions = {c['operation_id']:c for c in plan['work_conclusions']}
    for item in view['selected_operations']:
        item['checked_work_conclusion'] = deepcopy(conclusions[item['operation']['operation_id']])
        item['question_contract'] = _question_contract(view['question'], item['operation']['work'])
        for source in item['source_references']:
            original=source['source_statement'];fragments=_focused_fragments(original, item['operation']['work'])
            main=[f for f in fragments if f['role'] in {'SOURCE_WORK_INFORMATION','CONDITIONAL_SOURCE_INFORMATION'}]
            source['source_statement']='; '.join(f['text'] for f in main)
            source['source_fragments']=main
            source['supplementary_source_fragments']=[f for f in fragments if f['role']=='SUPPLEMENTARY_SOIL_CONTEXT']
            source['other_context_fragments']=[f for f in fragments if f['role'] not in {
                'SOURCE_WORK_INFORMATION','CONDITIONAL_SOURCE_INFORMATION','SUPPLEMENTARY_SOIL_CONTEXT'}]
            source['canonical_source_statement_sha256']=hashlib.sha256(original.encode()).hexdigest()
            source['projection']='EXACT_FRAGMENTS_FULL_SOURCE_AT_SERVER'
            restrictions=source['source_restrictions']
            source['source_restrictions']=[r for r in restrictions if not _soil_condition_text(str(r))]
            source['server_only_restriction_count']=len(restrictions)-len(source['source_restrictions'])
        selected=item['choice']['source_ids']
        item['question_context_prose_ids']+= [id for id,claim in next(
            x for x in packet['selected_operations'] if x['operation']['operation_id']==item['operation']['operation_id'])['claims'].items()
            if claim['kind']=='AGE_COMPARISON_ONLY' and claim.get('dependencies') and set(claim['dependencies'])<=set(selected)]
    view['checked_horizon_evidence'] = deepcopy(plan.get('horizon_evidence', []))
    view['horizon_publication_owner'] = 'SERVER_VERBATIM_NOT_WORK_DATE_SELECTION'
    view['source_completion_publication_owner']='SERVER_CHECKED_BRIEF_AFTER_NEW_GENERATION'
    view['checked_source_completion']=[dict(operation_id=a['operation_id'],source_id=a['evidence_id'],
        quote=a['quote'],scope=a['scope'],conditions=a['conditions'],action_authorized=False)
        for a in plan.get('source_completion_assessments',[])]
    view['version'] = VERSION
    if decision_first:
        if prepared is None:raise ValueError('WORK_DECISION_CONTEXT_REQUIRED')
        from .work_decision import build_work_decision
        decision=build_work_decision(prepared,plan)
        projected=deepcopy(decision)
        for section in projected['sections']:
            section.pop('candidate_checks')
            for path in section['source_paths']:
                # Do not reintroduce full recipes/soil clauses that the
                # existing source-reference projection intentionally excludes.
                for key in ('source_statement','conditions','restrictions'):path.pop(key)
            weather=section.pop('weather')
            section['weather_relation']={
                'reviewed_source_predicates':[r['predicate'] for r in weather['source_rules']] if weather else [],
                'positive_rain_in_known_periods':bool(weather and weather['rain']['positive_periods']),
                'exact_dry_hours_verified':False,'numeric_publication_owner':'SERVER'}
            section.pop('source_completion')
        view['checked_work_decision']=projected
        view['decision_context_projection']='ROLES_AND_CHECKED_STATUS_SOURCE_TEXT_FROM_EXISTING_REFERENCES'
    return view


def render_source_reference_fallback(prepared,plan,packet,*,reason):
    """Use the same source/constraint validators when provider prose is absent.

    This is a server reference response, explicitly not a successful LLM
    generation or evidence that work is permitted. No new source selection.
    """
    from .reference_rag import OPERATION_LABELS
    if plan.get('source_only_unchanged'):raise ValueError('FALLBACK_NOT_FOR_SOURCE_ONLY_CONTROL')
    choices={c['operation_id']:c for c in packet['checked_selection']['choices']}
    sections=[]
    for operation in plan['operations']:
        choice=choices[operation['operation_id']]
        if not choice['source_ids']:raise ValueError('FALLBACK_HAS_NO_SELECTED_SOURCE')
        sections.append(dict(operation_id=operation['operation_id'],proposal=dict(
            text='Bạn có thể tham khảo hướng dẫn '+OPERATION_LABELS[operation['work']].lower()+
                 ' theo đúng điều kiện của nguồn được trích.',evidence_ids=choice['source_ids']),
            source_explanation=None,soil_note=None))
    envelope=dict(sections=sections,follow_up_question=None)
    rendered=render_conclusion_expression(prepared,plan,packet,envelope,presentation='weather-first-v9')
    rendered.update(generation_origin='SERVER_SELECTED_SOURCE_REFERENCE_FALLBACK',
        fallback_reason=reason,provider_generation_succeeded=False,
        source_prose_owner='SERVER_CHECKED_SOURCE_REFERENCES_NOT_PROVIDER_PROSE')
    return rendered


def render_conclusion_expression(prepared, plan, packet, generated, *, presentation=None):
    """Keep conclusion/prose agreement separate from source/numeric identity."""
    from .reference_rag import render_role_checked_expression, RoleCheckedWorkExpression
    value = RoleCheckedWorkExpression.model_validate(generated)
    conclusions = {c['operation_id']:c for c in plan['work_conclusions']}
    for section in value.sections:
        c = conclusions[section.operation_id]
        if c['primary_source_ids'] and not set(c['primary_source_ids']) & set(section.proposal.evidence_ids):
            raise ValueError('CONCLUSION_PRIMARY_SOURCE_DROPPED')
        prose = ' '.join(p.text for p in [section.proposal, section.source_explanation] if p)
        if presentation in {'answer-first-v4','weather-first-v5','weather-first-v6','weather-first-v7','weather-first-v8','weather-first-v9'} and any(
                f['role']=='UNAVAILABLE_TABLE_RECIPE_NOT_ACTION' for id in c['primary_source_ids']
                for f in _focused_fragments(plan['claims'][id]['source_statement'],c['work'])):
            for match in re.finditer(r'\bpha\s+(?:loãng|phân)|\btrộn\s+phân',prose,re.I):
                prefix=re.split(r'[.!?;]',prose[:match.start()])[-1]
                if not re.search(r'\b(?:không|chưa)\b[^.!?;]*$',prefix,re.I):
                    raise ValueError('DECISION_INCOMPLETE_TABLE_RECIPE')
        if presentation in {'answer-first-v4','weather-first-v5','weather-first-v6','weather-first-v7','weather-first-v8','weather-first-v9'} and any(_object(plan['claims'][id].get('trigger')).get('event')=='after_first_topdress'
                for id in c['primary_source_ids']) and re.search(r'sau[^.!?;]{0,25}(?:lần bón phân đầu|lần bón đầu)',prose,re.I):
            raise ValueError('DECISION_FIRST_TOPDRESS_ORIGIN_CHANGED')
        phi_sources=[plan['claims'][id]['source_statement'] for id in c['mandatory_constraint_ids']
                     if 'thời gian cách ly' in plan['claims'][id]['source_statement'].lower()]
        if (c['work']=='SPRAY' and phi_sources and not any('hoặc' in s.lower() for s in phi_sources)
                and re.search(r'(?:sắp|gần)[^.!?;]{0,40}thu hoạch[^.!?;]{0,40}\bhoặc\b'
                              r'[^.!?;]{0,40}(?:không|chưa)[^.!?;]{0,25}(?:đảm bảo|đủ)',prose,re.I)):
            raise ValueError('CONCLUSION_PHI_DISJUNCTION_NOT_SUPPORTED')
        if _soil_condition_text(prose) or re.search(r'(?:tình trạng|điều kiện)[^.!?;]{0,55}\bđất\b',prose,re.I):
            raise ValueError('CONCLUSION_SOIL_ONLY_SUPPLEMENTARY')
        if c['work'] == 'FERTILIZATION' and re.search(r'cách ly', prose, re.I):
            raise ValueError('CONCLUSION_NITROGEN_CUTOFF_NOT_PESTICIDE_PHI')
        # A requested clock is context, not evidence that its work is feasible.
        # This narrow guard catches explicit numeric-clock permission; it is
        # not a general semantic judge or a ban on source-backed timing advice.
        if not c['action_authorized']:
            clock=r'\d{1,2}(?::\d{2}|\s+giờ)'
            command=(r'(?:có thể|nên|hãy|được phép)\s+(?:cân nhắc\s+)?(?:bố trí\s+|tiến hành\s+|thực hiện\s+)?'
                r'(?:tưới|phun|bón|gieo|cấy|thu hoạch)\b[^.!?\n]{0,200}'+clock+
                r'|việc\s+bố trí\s+(?:tưới|phun|bón|gieo|cấy|thu hoạch)\b[^.!?\n]{0,200}'+clock+
                r'[^.!?\n]{0,200}\b(?:áp dụng|thực hiện|phù hợp)\b')
            for match in re.finditer(command,section.proposal.text,re.I):
                preceding=section.proposal.text[max(0,match.start()-12):match.start()]
                if not re.search(r'(?:không|chưa)\s*$',preceding,re.I):
                    raise ValueError('CONCLUSION_REQUESTED_CLOCK_NOT_ACTION_PERMISSION')
        # Unknown establishment/leaf observations cannot be affirmed from age.
        # Conditional quotations remain allowed; these guards are narrow
        # counterexamples, not a claim of general entailment/semantic gold.
        for match in re.finditer(r'cây (?:đã|đang) (?:ổn định|có\s+\d+\s*(?:–|-)?\s*\d*\s*lá)', prose, re.I):
            prefix=re.split(r'[.!?;]',prose[:match.start()])[-1]
            if not re.search(r'\b(?:nếu|khi)\b',prefix,re.I):
                raise ValueError('CONCLUSION_UNKNOWN_OBSERVATION_ASSERTED')
    projected=deepcopy(generated)
    # The state machine, not model prose, owns the material taxonomy. This
    # carrier supplies the legacy follow-up requirement without overwriting
    # the archived original response or claiming it asked all three choices.
    clarification=any(c['verdict']=='CLARIFY_MATERIAL' for c in conclusions.values())
    if clarification:projected['follow_up_question']='Bạn định phun nước, phân bón lá hay thuốc bảo vệ thực vật?'
    checked = render_role_checked_expression(prepared, plan, packet, projected, view_revision='v2',allow_bound_age_prose=True)
    # A reported harvest date is the calendar to check against the product's
    # PHI. Alternative maturity guides are background, not additional PHIs or
    # replacement harvest schedules. Retain every exact source card below.
    calendar_background=[]
    if any(claim['kind']=='REPORTED_CALENDAR_NOT_PHI' for claim in plan['claims'].values()):
        entries_by_id={e['id']:e for e in prepared['context']['evidence']}
        for c in conclusions.values():
            if c['work']!='SPRAY':continue
            for id in c['mandatory_constraint_ids']:
                body=_object(entries_by_id[id]['text'])
                if (body.get('care_group')=='harvest' or str(body.get('variable','')).startswith('harvest_age')):
                    n=entries_by_id[id].get('citation')
                    text=plan['claims'][id]['source_statement']+(' ['+str(n)+']' if n else '')
                    previous=checked['main_answer'];checked['main_answer']=previous.replace('\n\n'+text,'',1)
                    checked['answer']=checked['answer'].replace(previous,checked['main_answer'],1)
                    calendar_background.append(id)
        checked['server_published_constraints']=[s for s in checked['server_published_constraints']
            if s in checked['main_answer']]
    checked['calendar_background_in_source_cards']=calendar_background
    # Proposal and server-owned reasons are the main answer. Keep the model's
    # optional secondary paraphrase in the audit; the complete original source
    # and conditions remain visible in source cards. Mandatory constraints are
    # independently published above, never entrusted to this paraphrase.
    source_entries={e['id']:e for e in prepared['context']['evidence']}
    archived_explanations=[]
    for section in value.sections:
        paragraph=section.source_explanation
        if not paragraph:continue
        ns=sorted({source_entries[id]['citation'] for id in paragraph.evidence_ids if source_entries[id].get('citation')})
        text=paragraph.text+''.join(' ['+str(n)+']' for n in ns)
        previous=checked['main_answer']
        checked['main_answer']=previous.replace('\n\n'+text,'',1)
        checked['answer']=checked['answer'].replace(previous,checked['main_answer'],1)
        archived_explanations.append(dict(operation_id=section.operation_id,text=text,evidence_ids=list(paragraph.evidence_ids)))
    checked['archived_secondary_explanations']=archived_explanations
    # Keep unrelated numeric evidence in the readable detail section and
    # immutable ledger. Drainage/harvest advice should not be interrupted by
    # several generic temperature-reference comparisons.
    works={c['work'] for c in conclusions.values()}
    allowed={'N','R','A','L'}
    if works & {'IRRIGATION','SPRAY','SOWING','TRANSPLANTING','SHADING'}:allowed.update({'T','H','X'})
    if 'SPRAY' in works:allowed.add('U')
    if 'SHADING' in works:allowed.add('B')
    entries_for_focus={e['id']:e for e in prepared['context']['evidence']}
    deferred=list(dict.fromkeys(entries_for_focus[id]['text'] for id in checked['published_fact_ids']
        if id[0] not in allowed))
    for text in deferred:
        checked['main_answer']=checked['main_answer'].replace('\n\n'+text,'')
        checked['answer']=checked['answer'].replace('\n\n'+text,'')
    if deferred:checked['answer']+='\n\n**Số liệu đối chiếu bổ sung**\n\n'+'\n\n'.join(deferred)
    checked['deferred_weather_details']=deferred
    base_main=checked['main_answer']
    checked['generated']=deepcopy(generated)
    checked['server_material_validation_carrier_supplied']=clarification
    calendar_lines=[]
    entries={e['id']:e for e in prepared['context']['evidence']}
    for c in conclusions.values():
        for calendar in c.get('calendar_relations',[]):
            if c['work']!='HARVEST' or calendar['relation']!='WITHIN_SOURCE_WINDOW':continue
            n=entries[calendar['id']].get('citation')
            calendar_lines.append('Cây '+str(calendar['age_start_days'])+' ngày sau gieo, nằm trong khoảng thu hoạch '
                +str(calendar['age_min_days'])+'–'+str(calendar['age_max_days'])+' ngày sau gieo mà tài liệu nêu'
                +(' ['+str(n)+']' if n else '')+'. Đây là mốc tham khảo, chưa xác nhận rau đã đạt độ thu hoạch hoặc đủ thời gian cách ly.')
    if calendar_lines:
        # New server-owned statement over the same frozen structured source;
        # not attributed to the original provider or used to authorize harvest.
        addition='\n\n'.join(dict.fromkeys(calendar_lines))
        checked['main_answer']=addition+'\n\n'+checked['main_answer']
        checked['answer']=addition+'\n\n'+checked['answer']
    outlook = _outlook_evidence(prepared, plan)
    if outlook != plan.get('horizon_evidence', []):
        raise ValueError('OUTLOOK_PLAN_EVIDENCE_CHANGED')
    if outlook:
        addition='**Các khoảng ngày có dữ liệu trong khoảng hỏi**\n\n'+'\n\n'.join(x['text'] for x in outlook)
        addition+='\n\nCác khối ngày trên không xác nhận ruộng sẽ úng hoặc toàn bộ khoảng hỏi đã đủ dữ liệu.'
        checked['main_answer']+='\n\n'+addition
        checked['answer']+='\n\n'+addition
    bridges=[]
    completions=plan.get('source_completion_assessments',[])
    completed_timing={a['operation_id'] for a in completions if a['predicate']=='IRRIGATION_DAY_PERIOD_INFORMATION'}
    for assessment in plan.get('work_weather_assessments', []):
        from .work_feasibility import render_work_weather
        for rule in assessment['source_rules']:
            source=plan['claims'][rule['source_id']]
            if hashlib.sha256(source['source_statement'].encode()).hexdigest()!=rule['source_statement_sha256']:
                raise ValueError('FEASIBILITY_PUBLISHED_SOURCE_CHANGED')
        rendered=render_work_weather(assessment)
        obsolete={r['rule_id'] for r in assessment['source_rules'] if r['predicate']=='AVOID_EXCESS_IRRIGATION'
                  and assessment['operation_id'] in completed_timing}
        bridges.extend(b for b in rendered if b['source_rule_id'] not in obsolete)
    completion_lines=[]
    for assessment in completions:
        from .work_feasibility import render_source_completion
        id=assessment['evidence_id'];claim=plan['claims'].get(id,{})
        if (claim.get('source_statement')!=assessment['quote']
                or entries.get(id,{}).get('citation')!=assessment['citation']
                or assessment['native_plan_sha256']!=plan['native_plan_sha256']):
            raise ValueError('COMPLETION_PUBLICATION_SOURCE_CHANGED')
        section=next(s for s in value.sections if s.operation_id==assessment['operation_id'])
        completion_lines.append(render_source_completion(assessment,
            source_already_in_proposal=id in section.proposal.evidence_ids))
    if completion_lines:
        addition='\n\n'.join(dict.fromkeys(b['text'] for b in completion_lines))
        checked['main_answer']=addition+'\n\n'+checked['main_answer']
        checked['answer']=addition+'\n\n'+checked['answer']
    if bridges:
        # New checked server inference, never attributed to cached model prose.
        # The original model response, full source cards and numeric ledger stay.
        addition='\n\n'.join(dict.fromkeys(b['text'] for b in bridges))
        checked['main_answer']=addition+'\n\n'+checked['main_answer']
        checked['answer']=addition+'\n\n'+checked['answer']
    # The answer starts with the requested work, followed by checked reasons
    # and Weather. Do not let accumulated server prefixes bury the proposal.
    lead,marker,weather_tail=base_main.partition('**Thời tiết và đối chiếu đã kiểm**')
    if marker:
        previous=checked['main_answer']
        remaining=previous.replace(base_main,marker+weather_tail,1)
        checked['main_answer']=lead.rstrip()+'\n\n'+remaining.lstrip()
        checked['answer']=checked['answer'].replace(previous,checked['main_answer'],1)
    checked.update(conclusion_version=VERSION, checked_work_conclusions=deepcopy(plan['work_conclusions']),
                   server_calendar_statements=calendar_lines,
                   server_outlook_statements=outlook,
                   server_work_weather_reasoning=bridges,
                   server_source_completion=completion_lines,
                   presentation_order='WORK_PROPOSAL_THEN_SOURCE_WEATHER_REASONING',
                   validation_scope='CONCLUSION_SOURCE_AND_NUMERIC_BOUNDARIES_NOT_EXPERT_ENTAILMENT')
    # A server-published constraint/calendar/bridge needs a readable source
    # card even when the model did not cite that mandatory ID itself.
    from .reference_rag import work_source_cards,source_cards_markdown,digest
    source_ids=list(dict.fromkeys(id for item in packet['selected_operations']
        for id,claim in item['claims'].items() if claim['kind']=='SOURCE_CONDITIONAL_REFERENCE'))
    present={(c['citation'],c['quote_sha256'],digest(c['conditions']),digest(c['restrictions'])) for c in checked['source_cards']}
    extra=[]
    for card in work_source_cards(prepared['context'],prepared['sources'],source_ids):
        key=(card['citation'],card['quote_sha256'],digest(card['conditions']),digest(card['restrictions']))
        if key not in present:extra.append(card);present.add(key)
    if extra:
        checked['source_cards'].extend(extra)
        checked['answer']+='\n\n**Nguồn cho các điều kiện được giữ**\n\n'+source_cards_markdown(extra)
    if presentation is not None:
        if presentation not in {'answer-first-v1','answer-first-v2','answer-first-v3','answer-first-v4','weather-first-v5','weather-first-v6','weather-first-v7','weather-first-v8','weather-first-v9'}:raise ValueError('UNKNOWN_CONCLUSION_PRESENTATION')
        if presentation in {'answer-first-v4','weather-first-v5','weather-first-v6','weather-first-v7','weather-first-v8','weather-first-v9'}:
            from .work_decision import build_work_decision
            checked['checked_work_decision']=build_work_decision(prepared,plan)
        checked=_answer_first_publication(checked,prepared,plan,packet,value,revision=presentation.rsplit('-',1)[1])
    return checked
