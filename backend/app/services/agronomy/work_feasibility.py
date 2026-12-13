"""Join reviewed source predicates to frozen native Weather, without new thresholds.

G6.4 offline reasoning. Review data supplies the agronomic premises; code checks
identity, interval arithmetic and the scope of the inference. A rain amount is
not intensity, observed flooding, soil moisture, a dose or a dry-hour schedule.
"""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from zoneinfo import ZoneInfo

from .reference_rag import digest

VERSION = 'source-weather-conditional-reasoning-v1'
PREDICATES = {'AVOID_RAIN_NEAR_APPLICATION', 'AVOID_EXCESS_IRRIGATION',
              'PREPARE_DRAINAGE', 'WATERLOGGING_SUSCEPTIBILITY','PRODUCT_PHI_REQUIRED'}


def hourly_rain_availability(weather):
    """Contiguous forecast rain context, never a product-approved work window.

    Zero rainfall is exact forecast zero, not an invented agronomic cutoff.
    A missing hour, the requested boundary, or a non-hourly interval ends the
    proof. A later rain beyond a missing hour does not extend dry coverage.
    No application duration, rainfastness or soil condition is inferred.
    """
    if digest({k:v for k,v in weather.items() if k!='packet_sha256'})!=weather['packet_sha256']:
        raise ValueError('RAIN_AVAILABILITY_WEATHER_CHANGED')
    left,right=map(_time,[weather['requested_start'],weather['requested_end']])
    periods=[]
    for p in sorted(weather['checked_hourly']['intervals'],key=lambda p:_time(p['start'])):
        start,end=map(_time,[p['start'],p['end']])
        if not left<=start<end<=right:raise ValueError('RAIN_AVAILABILITY_INTERVAL_OUTSIDE_REQUEST')
        value=Decimal(str(p['rain_mm'])) if p.get('rain_mm') is not None else None
        if value is not None and (not value.is_finite() or value<0):raise ValueError('RAIN_AVAILABILITY_INVALID_RAIN')
        periods.append(dict(start=start,end=end,value=value,
            usable=value is not None and (end-start).total_seconds()==3600))
    periods.sort(key=lambda p:p['start'])
    if any(a['end']>b['start'] for a,b in zip(periods,periods[1:])):
        raise ValueError('RAIN_AVAILABILITY_OVERLAPPING_INTERVALS')
    runs=[];windows=[]
    for i,p in enumerate(periods):
        if not p['usable'] or p['value']!=0:continue
        if runs and runs[-1][-1]['end']==p['start']:runs[-1].append(dict(p,index=i))
        else:runs.append([dict(p,index=i)])
    for run in runs:
        last=run[-1];following=periods[last['index']+1] if last['index']+1<len(periods) else None
        adjacent=following is not None and following['start']==last['end']
        next_rain=following['start'].isoformat() if adjacent and following['usable'] and following['value']>0 else None
        stop='RAIN' if next_rain else 'REQUEST_BOUNDARY' if last['end']==right else 'MISSING_OR_NON_HOURLY'
        windows.append(dict(start=run[0]['start'].isoformat(),end=last['end'].isoformat(),
            forecast_zero_rain_hours=len(run),next_rain_start=next_rain,
            next_rain_end=following['end'].isoformat() if next_rain else None,coverage_ends_because=stop,
            periods=[dict(start=p['start'].isoformat(),end=p['end'].isoformat()) for p in run]))
    return dict(version='hourly-rain-availability-v1',weather_packet_sha256=weather['packet_sha256'],
        windows=windows,product_rainfast_hours=None,product_label_checked=False,
        work_duration_minutes=None,action_authorized=False)


def compare_hourly_spray_options(weather, *, excluded_instants=()):
    """Numerical tradeoffs over every daylight, forecast-zero hourly period.

    The Pareto front is descriptive: more verified time before rain versus
    lower temperature/radiation/wind/gust. It is not an agronomic utility
    score. RH is retained and source-based joint T/RH exclusions are passed
    by the caller; higher RH is never assumed universally better. Neither
    low wind nor a longer dry lower bound grants product permission.
    """
    result=hourly_rain_availability(weather)
    result.update(candidates=[],excluded=[],comparison_method='NUMERICAL_PARETO_NOT_PRODUCT_SUITABILITY',
        humidity_use='SAME_INSTANT_SOURCE_RULE_AND_DISPLAY_NO_MONOTONIC_PREFERENCE')
    excluded_times={_time(t) for t in excluded_instants}
    keys=['temperature_c','rh_percent','wind_m_s','gust_m_s','incoming_shortwave_mean_w_m2']
    for p in sorted(weather['checked_hourly']['intervals'],key=lambda p:_time(p['start'])):
        reason=None;values={}
        if p.get('rain_mm')!=0:reason='RAIN_OR_MISSING_RAIN'
        elif _time(p['end']) in excluded_times:reason='SOURCE_JOINT_CONDITION'
        else:
            for key in keys:
                v=p.get(key)
                if v is None or isinstance(v,bool):reason='MISSING_OR_INVALID_WEATHER';break
                value=Decimal(str(v))
                if not value.is_finite() or (key=='rh_percent' and not 0<=value<=100) or (key not in {'temperature_c','rh_percent'} and value<0):
                    reason='MISSING_OR_INVALID_WEATHER';break
                values[key]=value
            if reason is None and values['incoming_shortwave_mean_w_m2']==0:reason='NO_POSITIVE_DAYLIGHT_RADIATION'
        window=next((w for w in result['windows'] if _time(w['start'])<=_time(p['start'])<_time(p['end'])<=_time(w['end'])),None)
        if reason is None and window is None:reason='NO_CONTIGUOUS_HOURLY_PROOF'
        if reason:
            result['excluded'].append(dict(start=p['start'],end=p['end'],reason=reason));continue
        remaining=Decimal(str((_time(window['end'])-_time(p['end'])).total_seconds()))/3600
        result['candidates'].append(dict(start=p['start'],end=p['end'],
            dry_window_start=window['start'],dry_window_end=window['end'],
            forecast_dry_hours_after_end=str(remaining.normalize()),next_rain_start=window['next_rain_start'],
            next_rain_end=window['next_rain_end'],coverage_ends_because=window['coverage_ends_because'],
            weather={k:str(v) for k,v in values.items()},verdict='PRODUCT_INTERVAL_NOT_CHECKED',action_authorized=False))
    def operands(c):
        v=c['weather']
        return (-Decimal(c['forecast_dry_hours_after_end']),*[Decimal(v[k]) for k in
            ['temperature_c','incoming_shortwave_mean_w_m2','wind_m_s','gust_m_s']])
    for p in result['candidates']:
        # Compare equal RH and equal evidence termination: neither humidity
        # preference nor missing future coverage silently breaks a tie.
        comparable=[q for q in result['candidates'] if q['weather']['rh_percent']==p['weather']['rh_percent']
            and q['coverage_ends_because']==p['coverage_ends_because']]
        p['dominated_by']=[q['start'] for q in comparable if
            all(a<=b for a,b in zip(operands(q),operands(p))) and any(a<b for a,b in zip(operands(q),operands(p)))]
        p['pareto_front']=not p['dominated_by']
    front=[c for c in result['candidates'] if c['pareto_front']]
    front.sort(key=lambda c:(operands(c),_time(c['start'])))
    # A finite display sample represents the named tradeoffs; all eligible
    # hours, exclusions and domination reasons remain in the checked packet.
    shown=[]
    for key in [lambda c:-Decimal(c['forecast_dry_hours_after_end']),
            lambda c:Decimal(c['weather']['temperature_c']),lambda c:Decimal(c['weather']['wind_m_s']),
            lambda c:Decimal(c['weather']['incoming_shortwave_mean_w_m2'])]:
        if front:
            c=min(front,key=lambda c:(key(c),_time(c['start'])))
            if c not in shown:shown.append(c)
    for c in front:
        if len(shown)>=4:break
        if c not in shown:shown.append(c)
    result['display_starts']=[c['start'] for c in sorted(shown,key=lambda c:_time(c['start']))]
    result['omitted_front_count']=len(front)-len(shown)
    result['front_count']=len(front)
    return result


def _time(text):
    result = datetime.fromisoformat(text.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('FEASIBILITY_NAIVE_CLOCK')
    return result


def summarize_hourly_spray_choices(comparison, *, display_limit=6):
    """Describe conditional options without selecting a rain-first winner.

    All candidates and source exclusions stay in the comparison. Display
    positive post-window rain coverage, including intermediate tradeoffs;
    zero-coverage hours remain explicit context, not equivalent alternatives.
    This is a bounded list of facts, not a product rainfastness requirement,
    utility score or an inference that less wind/RH/temperature is always best.
    """
    if type(display_limit) is not int or display_limit<2:
        raise ValueError('SPRAY_DISPLAY_LIMIT')
    candidates=comparison['candidates']
    positive=sorted([c for c in candidates if Decimal(c['forecast_dry_hours_after_end'])>0],
                    key=lambda c:(_time(c['start']),_time(c['end'])))
    if len(positive)<=display_limit:shown=positive
    else:
        # Even coverage of the chronological list; no agronomic score is
        # invented to remove an inconvenient intermediate option.
        indices=[i*(len(positive)-1)//(display_limit-1) for i in range(display_limit)]
        shown=[positive[i] for i in indices]
    pairs=[]
    for first in shown:
        same=[c for c in shown if c['start']!=first['start']
              and c['dry_window_start']==first['dry_window_start']
              and c['dry_window_end']==first['dry_window_end']
              and _time(c['start'])>_time(first['start'])]
        if same:
            last=max(same,key=lambda c:_time(c['start']))
            pairs.append(dict(earlier_start=first['start'],later_start=last['start'],
                differences={k:str(Decimal(last['weather'][k])-Decimal(first['weather'][k]))
                    for k in ['temperature_c','rh_percent','wind_m_s','gust_m_s','incoming_shortwave_mean_w_m2']},
                dry_hours_difference=str(Decimal(last['forecast_dry_hours_after_end'])-
                    Decimal(first['forecast_dry_hours_after_end']))))
    return dict(policy='CONDITIONAL_MULTIWEATHER_OPTIONS_NO_SINGLE_BEST',
        shown_starts=[c['start'] for c in shown],retained_candidate_count=len(candidates),
        positive_coverage_count=len(positive),omitted_positive_count=len(positive)-len(shown),
        immediate_rain_starts=[c['start'] for c in candidates if c['next_rain_start']
            and _time(c['next_rain_start'])==_time(c['end'])],
        no_post_window_coverage_starts=[c['start'] for c in candidates
            if Decimal(c['forecast_dry_hours_after_end'])==0],
        tradeoff=pairs[0] if pairs else None,
        product_rainfast_hours=None,action_authorized=False)


def _rain(native, option, as_of):
    facts = {f['fact_id']: f for f in native['native_facts']}
    if len(facts) != len(native['native_facts']):
        raise ValueError('FEASIBILITY_DUPLICATE_NATIVE_FACT')
    left, right = _time(option['start']), _time(option['end'])
    rain = [];excluded_past=0
    for id in option['native_fact_ids']:
        f = facts[id]
        if digest({k:v for k,v in f.items() if k != 'fact_id'}) != id:
            raise ValueError('FEASIBILITY_WEATHER_FACT_CHANGED')
        if (f['forecast_run_id'], f['forecast_sha256']) != (native['forecast_run_id'], native['forecast_sha256']):
            raise ValueError('FEASIBILITY_FORECAST_MISMATCH')
        if f['metric'] != 'RAINFALL':
            continue
        qc=f.get('qc',f.get('quality_flags',{}).get('qc'))
        if (type(qc) is not int or qc != 0 or f.get('quality_flags',{}).get('qc',qc)!=qc
                or f['unit'] != 'mm' or f['statistic'] != 'SUM'):
            raise ValueError('FEASIBILITY_RAIN_CONTRACT')
        start, end = _time(f['interval_start']), _time(f['interval_end'])
        value = Decimal(str(f['value']))
        if not value.is_finite() or value < 0 or end <= start:
            raise ValueError('FEASIBILITY_INVALID_RAIN')
        if start < as_of:
            excluded_past+=1
            continue
        if left <= start < end <= right:
            rain.append(dict(fact_id=id,start=f['interval_start'],end=f['interval_end'],amount_mm=str(value)))
    rain.sort(key=lambda r:_time(r['start']))
    for a,b in zip(rain,rain[1:]):
        if _time(a['end']) > _time(b['start']):
            raise ValueError('FEASIBILITY_OVERLAPPING_RAIN')
    total=sum((Decimal(r['amount_mm']) for r in rain),Decimal(0))
    hours=sum((Decimal(str((_time(r['end'])-_time(r['start'])).total_seconds()))/3600 for r in rain),Decimal(0))
    complete=bool(rain) and _time(rain[0]['start'])==left and _time(rain[-1]['end'])==right and all(
        _time(a['end'])==_time(b['start']) for a,b in zip(rain,rain[1:]))
    return dict(periods=rain,total_of_known_periods_mm=str(total),covered_hours=str(hours),
        requested_hours=str(Decimal(str((right-left).total_seconds()))/3600),
        positive_periods=sum(Decimal(r['amount_mm'])>0 for r in rain),
        zero_forecast_periods=sum(Decimal(r['amount_mm'])==0 for r in rain),
        complete_requested_window=complete,observed_flooding=None,soil_moisture=None,intensity=None,
        periods_starting_before_question_excluded=excluded_past,
        individual_dry_hours_not_established=True)


def assess_work_weather(prepared, plan, native, catalog):
    """Every relation cites a selected source and the exact input forecast.

    The same input snapshot was already an ancestor of the proposition plan.
    No date is selected by lower rainfall and no new corpus facts are inserted.
    """
    if plan.get('source_only_unchanged'):
        return []
    if digest(native) != plan['native_plan_sha256']:
        raise ValueError('FEASIBILITY_NATIVE_PARENT_CHANGED')
    if catalog.get('schema') != 'reviewed-source-weather-predicates-v1':
        raise ValueError('FEASIBILITY_REVIEW_SCHEMA')
    entries={e['id']:e for e in prepared['context']['evidence']}
    choices={c['operation_id']:c for c in plan['work_conclusions']}
    option=next(o for o in native['options'] if o['kind']=='REQUESTED_WINDOW')
    if (_time(option['start']),_time(option['end'])) != tuple(_time(prepared['context'][key]) for key in ('requested_start','requested_end')):
        raise ValueError('FEASIBILITY_REQUEST_CLOCK_CHANGED')
    farm=json.loads(entries['C']['text'])
    rain=_rain(native,option,_time(farm['age_reference_time']))
    result=[]
    for operation in plan['operations']:
        conclusion=choices[operation['operation_id']]
        ids=list(dict.fromkeys([*conclusion['primary_source_ids'],*conclusion['information_source_ids'],
                                *conclusion['mandatory_constraint_ids']]))
        rules=[]
        for id in ids:
            claim=plan['claims'][id]; quote=claim['source_statement']
            for rule in catalog['rules']:
                if rule['source_statement_sha256'] != hashlib.sha256(quote.encode()).hexdigest():
                    continue
                if (rule['source_statement'] != quote or rule['predicate'] not in PREDICATES
                        or rule['premise_quote'] not in quote):
                    raise ValueError('FEASIBILITY_SOURCE_PREMISE_CHANGED')
                if operation['work'] not in rule['operations'] or claim.get('crop_id') not in rule['crops']:
                    continue
                if rule.get('materials') and operation.get('material') not in rule['materials']:
                    continue
                rules.append(dict(rule_id=rule['rule_id'],predicate=rule['predicate'],source_id=id,
                    citation=entries[id].get('citation'),premise_quote=rule['premise_quote'],
                    source_statement_sha256=rule['source_statement_sha256'],
                    permission='CONDITIONAL_ADVICE_NOT_VERIFIED_APPLICATION',
                    review_scope=rule['review_scope']))
        assessment=dict(version=VERSION,operation_id=operation['operation_id'],work=operation['work'],
            candidate_id=conclusion['candidate_id'],native_plan_sha256=digest(native),catalog_sha256=digest(catalog),
            source_rules=rules,rain=deepcopy(rain),
            verdict='CONDITIONAL_WEATHER_REASONING' if rules and rain['positive_periods'] else
                    'SOURCE_RULE_WITHOUT_POSITIVE_RAIN_EVIDENCE' if rules else 'NO_REVIEWED_WEATHER_ACTION_PREMISE',
            missing_dependencies=[] if rules else ['WEATHER_ACTION_PREMISE_NOT_IN_REVIEWED_SELECTED_SOURCES'],
            age_relation=conclusion['age_relation'],action_authorized=False,soil_input_required=False,
            source_conditions_verified=False,requested_candidate_retained=True)
        assessment['assessment_sha256']=digest(assessment);result.append(assessment)
    return result


def _number(value):
    return format(Decimal(value).quantize(Decimal('.01')),'f').rstrip('0').rstrip('.').replace('.',',')


def assess_source_completion(prepared, plan, native, components):
    """Bind newly retrieved source premises separately from old model answers.

    This is an offline generation brief, not permission to reuse a provider
    output with a different knowledge snapshot. Existing source IDs, mandatory
    constraints, clocks and forecasts remain unchanged. Each addition retains
    its whole reviewed scope and exact quote, including the raw-document hash.
    """
    from .work_dossier import supplement_work_context, WORK_NEEDS

    if plan.get('source_only_unchanged'):
        if plan.get('context')!=prepared['context']:
            raise ValueError('COMPLETION_SOURCE_ONLY_CONTEXT_CHANGED')
        return dict(overlay=None,assessments=[],source_only_unchanged=True)
    if (prepared['context_sha256']!=digest(prepared['context'])
            or prepared['sources_sha256']!=digest(prepared['sources'])):
        raise ValueError('COMPLETION_PREPARED_BINDING_CHANGED')
    if digest({k:v for k,v in plan.items() if k!='plan_sha256'})!=plan['plan_sha256']:
        raise ValueError('COMPLETION_PLAN_CHANGED')
    if digest(native)!=plan['native_plan_sha256']:
        raise ValueError('COMPLETION_NATIVE_PARENT_CHANGED')
    option=next(o for o in native['options'] if o['kind']=='REQUESTED_WINDOW')
    context=prepared['context']
    if tuple(_time(option[k]) for k in ('start','end'))!=tuple(
            _time(context[k]) for k in ('requested_start','requested_end')):
        raise ValueError('COMPLETION_REQUEST_CLOCK_CHANGED')
    farm=json.loads(next(e['text'] for e in context['evidence'] if e['id']=='C'))
    rain=_rain(native,option,_time(farm['age_reference_time']))
    overlay=supplement_work_context(context,prepared['sources'],components)
    indexed={c['component_id']:c for c in components}
    entries={e['id']:e for e in overlay['context']['evidence']}
    conclusions={c['operation_id']:c for c in plan['work_conclusions']}
    assessments=[]
    allowed={'IRRIGATION_DAY_PERIOD_INFORMATION':'IRRIGATION',
             'FERTILIZER_RAIN_LOSS_INFORMATION':'FERTILIZATION'}
    for addition in overlay['selected']:
        component=indexed[addition['component_id']];review=component['review']
        predicate=review.get('reasoning_predicate')
        if predicate not in allowed:
            raise ValueError('COMPLETION_UNREVIEWED_PREDICATE')
        entry=entries[addition['evidence_id']];body=json.loads(entry['text'])
        if body['source_statement']!=review['quote']:
            raise ValueError('COMPLETION_STATEMENT_CHANGED')
        for operation in plan['operations']:
            if operation['work']!=allowed[predicate]:continue
            if not WORK_NEEDS[operation['work']][2].intersection(review['tasks']):
                raise ValueError('COMPLETION_TASK_SCOPE_CHANGED')
            item=dict(version='source-completion-brief-v1',predicate=predicate,
                operation_id=operation['operation_id'],work=operation['work'],
                evidence_id=entry['id'],citation=entry['citation'],
                component_id=addition['component_id'],source=deepcopy(component['source']),
                quote=review['quote'],conditions=deepcopy(review['conditions']),
                review_sha256=digest(review),reviewer=review['reviewer'],
                original_prepared_sha256=digest(prepared),parent_plan_sha256=plan['plan_sha256'],
                native_plan_sha256=digest(native),rain=deepcopy(rain),
                requested_start=option['start'],requested_end=option['end'],
                candidate_id=conclusions[operation['operation_id']]['candidate_id'],
                mandatory_constraint_ids=deepcopy(conclusions[operation['operation_id']]['mandatory_constraint_ids']),
                age_relation=deepcopy(conclusions[operation['operation_id']]['age_relation']),
                action_authorized=False,soil_input_required=False,model_answer_revalidated=False,
                scope='ADDITIONAL_INFORMATION_NOT_A_COMPLETE_WORK_CONCLUSION',serving_changed=False)
            item['assessment_sha256']=digest(item);assessments.append(item)
    return dict(overlay=overlay,assessments=assessments,source_only_unchanged=False)


def render_source_completion(assessment, *, source_already_in_proposal=False):
    """Actual source/Weather brief; never relabel it as a new Gemini answer."""
    if digest({k:v for k,v in assessment.items() if k!='assessment_sha256'})!=assessment['assessment_sha256']:
        raise ValueError('COMPLETION_ASSESSMENT_CHANGED')
    citation=' ['+str(assessment['citation'])+']'
    rain=assessment['rain'];periods=rain['periods'];zone=ZoneInfo('Asia/Ho_Chi_Minh')
    def clock(value):return _time(value).astimezone(zone).strftime('%H:%M ngày %d/%m')
    if assessment['predicate']=='IRRIGATION_DAY_PERIOD_INFORMATION':
        advice=('Về thời điểm tưới ngò rí, tài liệu hướng dẫn tưới vào buổi sáng hay buổi chiều'
                +citation+'. Đây là hướng dẫn chung về thời điểm, không phải giờ tưới đã được '
                'chọn từ dự báo cho khoảng '+clock(assessment['requested_start'])+'–'
                +clock(assessment['requested_end'])+'.')
        if rain['positive_periods']:
            advice+=' Khi cân nhắc tưới bổ sung, cần tính đến nước mưa; cùng đoạn hướng dẫn lưu ý không tưới quá nhiều.'
        if source_already_in_proposal:
            advice=('Khi quyết định tưới bổ sung, cần tính đến nước mưa để tránh tưới quá nhiều theo lưu ý của nguồn'
                    +citation+'.' if rain['positive_periods'] else
                    'Hướng dẫn thời điểm trong nguồn'+citation+' chưa xác nhận thời tiết của khung giờ bạn hỏi.')
    elif assessment['predicate']=='FERTILIZER_RAIN_LOSS_INFORMATION':
        advice=('Khi chọn thời điểm bón, cần tính đến nguy cơ phân bị nước mưa cuốn trôi; '
                'tài liệu nêu mưa ảnh hưởng đến hiệu quả phân bón'+citation+'.')
        if rain['positive_periods']:
            advice+=(' Nếu cây đã đến lần bón, có thể cân nhắc lúc trời ráo để hạn chế phân gặp mưa. '
                     'Đây là phương án theo thời tiết, chưa xác nhận lịch bón, liều hoặc giờ ráo cụ thể.')
    else:
        raise ValueError('COMPLETION_RENDER_PREDICATE')
    if periods:
        advice+=(' Phần dự báo có dữ liệu từ '+clock(periods[0]['start'])+' đến '+clock(periods[-1]['end'])
                 +' có tổng '+_number(rain['total_of_known_periods_mm'])+' mm mưa trong '
                 +_number(rain['covered_hours'])+' giờ có dữ liệu.')
        if not rain['complete_requested_window']:
            advice+=' Tổng này chưa bao phủ trọn khoảng bạn hỏi.'
        advice+=' Tổng theo khoảng không chỉ ra chính xác giờ mưa hoặc giờ tạnh.'
    else:
        advice+=' Chưa có khoảng mưa trọn vẹn nằm trong khung hỏi để tính tổng; không coi phần thiếu là trời khô.'
    return dict(text=advice,source_quote=assessment['quote'],source_url=assessment['source']['source_url'],
        locator=assessment['source']['locator'],citation=assessment['citation'],
        source_conditions=deepcopy(assessment['conditions']),
        weather_fact_ids=[p['fact_id'] for p in periods],assessment_sha256=assessment['assessment_sha256'],
        owner='SERVER_SOURCE_COMPLETION_BRIEF',action_authorized=False)


def render_work_weather(assessment):
    """Verifiable server reasoning, explicitly distinct from cached model prose."""
    if digest({k:v for k,v in assessment.items() if k!='assessment_sha256'}) != assessment['assessment_sha256']:
        raise ValueError('FEASIBILITY_ASSESSMENT_CHANGED')
    if assessment['verdict'] != 'CONDITIONAL_WEATHER_REASONING':
        return []
    rain=assessment['rain'];periods=rain['periods']
    zone=ZoneInfo('Asia/Ho_Chi_Minh')
    def clock(text):return _time(text).astimezone(zone).strftime('%H:%M ngày %d/%m')
    weather=('Tổng của các khoảng dự báo có dữ liệu từ '+clock(periods[0]['start'])+' đến '
        +clock(periods[-1]['end'])+' là '+_number(rain['total_of_known_periods_mm'])+' mm mưa.')
    if not rain['complete_requested_window']:
        weather+=' Đây là tổng của phần có dữ liệu, chưa phải tổng toàn bộ khoảng bạn hỏi.'
    parts=[]
    for rule in sorted(assessment['source_rules'],key=lambda r:r['predicate']!='PRODUCT_PHI_REQUIRED'):
        citation=' ['+str(rule['citation'])+']' if rule['citation'] else ''
        kind=rule['predicate']
        if kind=='PRODUCT_PHI_REQUIRED':
            advice=('Trước khi chọn thời điểm phun, cần đối chiếu thời gian cách ly của đúng thuốc với ngày '
                'thu hoạch theo tài liệu'+citation+'. Nếu không bảo đảm thời gian cách ly thì không phun; '
                'thời tiết thuận lợi cũng không thay thế điều kiện này.')
        elif kind=='AVOID_RAIN_NEAR_APPLICATION':
            advice=('Khi bố trí phun, nên chọn thời điểm đáp ứng điều kiện tránh mưa của tài liệu'+citation
                +'. '+weather+' Vì các khoảng này vẫn có mưa dự báo, cần chọn lúc trời ráo khi thực hiện; '
                'số liệu hiện có chưa xác định được giờ tạnh bên trong mỗi khoảng.')
        elif kind=='AVOID_EXCESS_IRRIGATION':
            advice=('Với dự báo có mưa, nên cân nhắc nước mưa khi quyết định tưới bổ sung; tài liệu lưu ý '
                'tránh tưới quá nhiều cho cây'+citation+'. '+weather
                +' Nguồn đang dùng chưa chỉ ra một giờ tưới cụ thể cho khoảng bạn hỏi.')
        elif kind=='PREPARE_DRAINAGE':
            advice=('Nên chuẩn bị hệ thống mương rãnh để chủ động thoát nước theo hướng dẫn'+citation+'. '
                +weather+' Đây là việc chuẩn bị trước mưa; dự báo chưa xác nhận ruộng đang ngập.')
        else:
            advice=('Khi chuẩn bị gieo, cần chú ý khả năng thoát nước vì nguồn cho biết cây chịu úng kém'
                +citation+'. '+weather+' Có mưa dự báo trong '+str(rain['positive_periods'])+' trên '
                +str(len(periods))+' khoảng có dữ liệu. Điều này giúp lưu ý mưa lặp lại khi chuẩn bị gieo; '
                'chưa chứng minh mưa lớn hoặc ruộng sẽ úng.')
        parts.append(dict(text=advice,operation_id=assessment['operation_id'],source_id=rule['source_id'],
            source_rule_id=rule['rule_id'],weather_fact_ids=[r['fact_id'] for r in periods],
            assessment_sha256=assessment['assessment_sha256'],owner='SERVER_CHECKED_SOURCE_WEATHER_REASONING'))
    return parts
