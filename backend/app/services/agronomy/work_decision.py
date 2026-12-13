"""Source/clock-bound work decisions before prose, opt-in G6.5.

This compiler makes the unresolved decision explicit. It does not turn rain
amounts into dry hours, age into observed growth, or alternative protocols into
one recipe. No crop thresholds or product waiting times live in this module.
"""
from copy import deepcopy

VERSION = 'source-bound-work-decision-v1'


def compile_candidate_work_plan(prepared, plan, native_case, *, hourly_snapshot=None, retrospective_hourly=False,
                                weather_policy='native_with_hourly_context'):
    """Recheck calendars/ages for every finite option before selecting prose.

    A new context view supersedes old calendar claims explicitly; parent ledgers
    remain immutable. Optional hourly data are independent archived forecasts,
    never disaggregated native6h totals. No lower-rain-only action ranking.
    """
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    from app.schemas.chat import ChatRequest
    from .reference_rag import digest
    from .work_conclusion import _context,_age_check
    from .work_dossier import resolve_work_context
    from .weather_reference import _time
    if weather_policy not in {'native_with_hourly_context','hourly_primary'}:
        raise ValueError('UNKNOWN_WORK_WEATHER_POLICY')
    decision=build_work_decision(prepared,plan)
    if decision.get('source_only_unchanged'):
        return dict(version='checked-candidate-work-plan-v1',source_only_unchanged=True,serving_changed=False)
    native=native_case['plan'];farm=_context(prepared)
    if digest(native)!=plan['native_plan_sha256']:raise ValueError('CANDIDATE_NATIVE_PARENT_CHANGED')
    request=ChatRequest.model_validate(native_case['original_request'])
    if request.question!=prepared['context']['question'] or request.crop!=farm['crop']:
        raise ValueError('CANDIDATE_REQUEST_SCOPE_CHANGED')
    clock=_time(farm['age_reference_time']);zone=ZoneInfo('Asia/Ho_Chi_Minh')
    for key in ('crop_age_days','age_basis','production_system','planting_method','production_goal'):
        if getattr(request,key)!=farm.get(key):raise ValueError('CANDIDATE_FARM_CONTEXT_CHANGED:'+key)
    options=[];sections=decision['sections']
    hourly=checked_hourly_work_windows(hourly_snapshot,request,reference_time=clock,
        start=prepared['context']['requested_start'],end=prepared['context']['requested_end'],
        retrospective=retrospective_hourly)
    if weather_policy=='hourly_primary' and not hourly.get('intervals'):
        raise ValueError('HOURLY_PRIMARY_REQUIRES_ADMITTED_HOURLY_DATA_NO_NATIVE_FALLBACK')
    refs={}
    for section in sections:
        for path in section['source_paths']:
            refs[path['source_id']]=dict(fact_id=path['source_id'],triggers=deepcopy(path['trigger']),
                source_event=path['trigger'].get('event'))
        for id in section['mandatory_constraint_ids']:
            c=plan['claims'][id];trigger=c.get('trigger') or {}
            if isinstance(trigger,str):
                import json
                trigger=json.loads(trigger)
            refs[id]=dict(fact_id=id,triggers=deepcopy(trigger),source_event=trigger.get('event'))
    def age(at):
        if request.crop_start_date is not None:return (at.astimezone(zone).date()-request.crop_start_date).days
        if request.crop_age_days is None:return None
        return request.crop_age_days+(at.astimezone(zone).date()-clock.astimezone(zone).date()).days
    for window in hourly['zero_rain_windows']:
        a,b=map(_time,[window['start'],window['end']])
        current_option=dict(age_start_days=age(a),age_end_days=age(b-timedelta(microseconds=1)))
        window.update(current_option,age_basis=request.age_basis,
            context=resolve_work_context(request,list(refs.values()),reference_time=clock,start=a,end=b),
            operation_age_checks=[dict(operation_id=s['operation']['operation_id'],
                source_checks=[dict(source_id=p['source_id'],relation=_age_check(plan['claims'][p['source_id']],current_option,farm))
                    for p in s['source_paths'] if p['role']=='SELECTED_ACTION_PROTOCOL']) for s in sections],
            source_conditions_verified=False,product_weather_limits_checked=False)
    for option in native['options']:
        a,b=map(_time,[option['start'],option['end']])
        if b<=a:raise ValueError('CANDIDATE_INVALID_CLOCK')
        ages=[age(a),age(b-timedelta(microseconds=1))]
        # Prospective sowing deliberately has no completed age origin.
        prospective=farm.get('prospective_sowing_not_completed',False)
        if not prospective and ages!=[option['age_start_days'],option['age_end_days']]:
            raise ValueError('CANDIDATE_AGE_ARITHMETIC_CHANGED')
        current=resolve_work_context(request,list(refs.values()),reference_time=clock,start=a,end=b)
        old=option['event_context'];operation_checks=[]
        for section in sections:
            checks=[];unknown=[];fail=[]
            for p in section['source_paths']:
                if p['role']!='SELECTED_ACTION_PROTOCOL':continue
                status=_age_check(plan['claims'][p['source_id']],option,farm)
                checks.append(dict(source_id=p['source_id'],age_relation=status))
                if status in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','CROSSES_SOURCE_WINDOW'}:
                    fail.append('SOURCE_AGE_WINDOW:'+p['source_id'])
            event_ids={p['source_id'] for p in section['source_paths'] if p['role']=='SELECTED_ACTION_PROTOCOL'}
            event_ids.update(section['mandatory_constraint_ids'])
            for comparison in current['comparisons']:
                if comparison['fact_id'] not in event_ids:continue
                for name in ('event_comparison','harvest_comparison'):
                    c=comparison[name]
                    if c is None:continue
                    checks.append(dict(source_id=comparison['fact_id'],kind=name,comparison=deepcopy(c)))
                    if c['status'].startswith(('MISSING','CONFLICTING','INVALID')):unknown.append(c['status'])
                    elif c['status'] in {'BEFORE_SOURCE_EVENT_WINDOW','AFTER_SOURCE_EVENT_WINDOW',
                            'EVENT_AFTER_CANDIDATE','CLOSER_THAN_SOURCE_PREHARVEST_RANGE','PLANNED_HARVEST_DATE_PASSED'}:
                        fail.append(c['status'])
            known={key for c in current['comparisons'] if c['fact_id'] in event_ids for key in c['known_inputs']}
            dependency_inputs={'first_topdress_date':'FIRST_TOPDRESS_DATE'}
            unknown.extend(d['key'] for d in section['decision_changing_dependencies']
                if dependency_inputs.get(d['key']) not in known)
            op=section['operation'];is_application=op['work']=='FERTILIZATION' or (
                op['work']=='SPRAY' and op.get('material') in {'pesticide','foliar_fertilizer'})
            if is_application and not hourly['zero_rain_windows']:unknown.append('APPLICATION_HOURLY_TIMING_UNAVAILABLE')
            if weather_policy=='hourly_primary' and option['kind']!='REQUESTED_WINDOW':
                unknown.append('CANDIDATE_HOURLY_WEATHER_NOT_ASSESSED')
            if op['work']=='SPRAY' and op.get('material')=='pesticide':
                unknown.extend(['PRODUCT_RAINFAST_AND_WEATHER_LABEL','PRODUCT_PHI'])
            if op['work']=='SPRAY' and op.get('material')=='foliar_fertilizer':unknown.append('FOLIAR_PRODUCT_WEATHER_LABEL')
            if current['context_issues'] and is_application:unknown.extend(current['context_issues'])
            operation_checks.append(dict(operation=deepcopy(op),source_checks=checks,
                mandatory_constraints=[dict(claim_id=id,text=plan['claims'][id]['source_statement'],
                    citation=plan['claims'][id]['source_card']['citation']) for id in section['mandatory_constraint_ids']],
                failed_conditions=sorted(set(fail)),unresolved_conditions=sorted(set(unknown)),
                status='SOURCE_CONDITION_NOT_MET' if fail else 'CONDITIONAL_INFORMATION_ONLY',
                action_authorized=False))
        options.append(dict(candidate_id=option['candidate_id'],kind=option['kind'],start=option['start'],end=option['end'],
            age_start_days=option['age_start_days'],age_end_days=option['age_end_days'],age_basis=option['age_basis'],
            context=current,previous_context_sha256=digest(old),
            harvest_calendar_changed=(old['reported_harvest_date']!=current['reported_harvest_date'] or
                old['reported_harvest_status']!=current['reported_harvest_status']),
            operation_checks=operation_checks,action_authorized=False,
            weather_basis=('HOURLY_REQUEST_WINDOW_ONLY' if option['kind']=='REQUESTED_WINDOW' else
                'NOT_ASSESSED_OUTSIDE_REQUEST_HOURLY_SCOPE') if weather_policy=='hourly_primary' else 'NATIVE_WITH_HOURLY_CONTEXT'))
    requested=next(o for o in options if o['kind']=='REQUESTED_WINDOW')
    superseded=[]
    if requested['harvest_calendar_changed']:
        superseded=[dict(claim_id=id,old_text=c['text'],old_claim_sha256=digest(c))
            for id,c in plan['claims'].items() if c['kind']=='REPORTED_CALENDAR_NOT_PHI']
    # Match full hourly sums to each native interval. Differences are between
    # forecasts, never observation error; retain disagreements rather than
    # choosing the source with a more convenient amount.
    overlaps=[]
    from decimal import Decimal
    for f in native['native_facts']:
        if f['metric']!='RAINFALL':continue
        a,b=map(_time,[f['interval_start'],f['interval_end']])
        own=sorted([p for p in hourly.get('intervals',[]) if a<=_time(p['start'])<_time(p['end'])<=b],key=lambda p:_time(p['start']))
        if not own or _time(own[0]['start'])!=a or _time(own[-1]['end'])!=b or any(
                x['end']!=y['start'] for x,y in zip(own,own[1:])):continue
        amount=sum(Decimal(str(p['rain_mm'])) for p in own)
        overlaps.append(dict(native_fact_id=f['fact_id'],start=f['interval_start'],end=f['interval_end'],
            native_mm=str(f['value']),hourly_mm=str(amount),delta_mm=str(amount-Decimal(str(f['value']))),
            zero_nonzero_disagreement=(amount==0)!=(Decimal(str(f['value']))==0),
            meaning='FORECAST_SOURCE_AGREEMENT_NOT_FORECAST_SKILL'))
    hourly_candidates=[]
    for section in sections:
        if section['operation']['work']!='SPRAY' or section['operation'].get('material') not in {'pesticide','foliar_fertilizer'}:continue
        premise_sources=[dict(source_id=p['source_id'],citation=p['citation'],quote=p['source_statement']) for p in section['source_paths']
            if 'phun' in p['source_statement'].lower() and 'nắng' in p['source_statement'].lower()]
        if not premise_sources:continue
        candidates=[]
        for interval in hourly.get('intervals',[]):
            # Positive incoming solar energy restricts this comparison to
            # sunlit hours, not a new crop or pesticide radiation threshold.
            t,energy=interval['temperature_c'],interval['incoming_shortwave_mean_w_m2']
            if interval['rain_mm']!=0 or t is None or energy is None or energy<=0:continue
            a,b=map(_time,[interval['start'],interval['end']])
            view=dict(age_start_days=age(a),age_end_days=age(b-timedelta(microseconds=1)))
            candidates.append(dict(**deepcopy(interval),**view,age_basis=request.age_basis,
                context=resolve_work_context(request,list(refs.values()),reference_time=clock,start=a,end=b),
                source_age_checks=[dict(source_id=p['source_id'],relation=_age_check(plan['claims'][p['source_id']],view,farm))
                    for p in section['source_paths'] if p['role']=='SELECTED_ACTION_PROTOCOL'],
                conditions_verified=False,product_label_checked=False,action_authorized=False))
        # A Pareto screen exposes trade-offs instead of inventing weights or
        # calling a low-wind point safe. Wind/gust values remain available for
        # product-specific checks; dead calm is not a minimisation objective.
        front=[p for p in candidates if not any(
            q['temperature_c']<=p['temperature_c'] and q['incoming_shortwave_mean_w_m2']<=p['incoming_shortwave_mean_w_m2']
            and (q['temperature_c']<p['temperature_c'] or q['incoming_shortwave_mean_w_m2']<p['incoming_shortwave_mean_w_m2'])
            for q in candidates)]
        hourly_candidates.append(dict(operation_id=section['operation']['operation_id'],
            source_premises=premise_sources,all_comparable_hours=len(candidates),
            objective='DESCRIPTIVE_PARETO_LOWER_SAMPLED_T_AND_HOURLY_INCOMING_SOLAR',
            scope='WEATHER_TRADEOFFS_FOR_SOURCE_SUN_RAIN_PREMISE_NOT_OPTIMAL_AGRONOMIC_ACTION',
            wind_optimised=False,nondominated_hours=front,action_authorized=False))
    result=dict(version='checked-candidate-work-plan-v1',source_only_unchanged=False,
        parent_plan_sha256=plan['plan_sha256'],native_case_sha256=digest(native_case),
        question=prepared['context']['question'],reference_time=clock.isoformat(),
        requested_option_id=requested['candidate_id'],options=options,
        superseded_calendar_claims=superseded,hourly_timing=hourly,forecast_source_comparisons=overlaps,
        retrospective_weather_intervention=retrospective_hourly,hourly_comparison_candidates=hourly_candidates,
        weather_policy=weather_policy,native_weather_advice_enabled=weather_policy!='hourly_primary',
        preferred_weather_window=None,chosen_action_candidate=None,
        no_automatic_reschedule_by_rain_amount=True,serving_changed=False,action_authorized=False)
    result['packet_sha256']=digest(result)
    return result


def checked_hourly_work_windows(snapshot, request, *, reference_time, start, end, retrospective=False):
    """Read a bound as-of hourly forecast; zero rain is not application approval."""
    from datetime import timedelta
    from math import isfinite
    from app.schemas.hourly_weather import HourlyWeatherContextResponse
    from .reference_rag import digest
    from .weather_reference import _time
    result=dict(status='NO_ARCHIVED_HOURLY_SNAPSHOT',source=None,zero_rain_windows=[],
        exclusions=[],action_authorized=False,native_6h_disaggregated=False)
    if snapshot is None:return result
    if digest(snapshot['context'])!=snapshot['context_sha256']:raise ValueError('HOURLY_WORK_SNAPSHOT_CHANGED')
    result['snapshot_sha256']=digest(snapshot)
    archive_mode=snapshot.get('origin')=='ARCHIVED_SINGLE_MODEL_RUN' and retrospective
    if snapshot.get('origin')!='ARCHIVED_PROVIDER_FORECAST' and not archive_mode:
        result.update(status='HOURLY_ORIGIN_NOT_ADMITTED');return result
    hourly=HourlyWeatherContextResponse.model_validate(snapshot['context'])
    clock=reference_time;a,b=map(_time,[start,end])
    if (hourly.provider!='open_meteo' or hourly.status not in {'available','partial'} or
            hourly.requested_latitude!=request.latitude or hourly.requested_longitude!=request.longitude):
        result.update(status='HOURLY_PROVIDER_OR_LOCATION_MISMATCH');return result
    if archive_mode:
        # This mode studies an archived model run, not an operational as-of
        # snapshot. Never backdate fetched_at or invent a release timestamp.
        run=_time(snapshot['model_initialisation'])
        if run>clock:
            result.update(status='HOURLY_MODEL_INITIALISED_AFTER_REFERENCE_CLOCK');return result
        result.update(operational_available_at_reference_verified=False,
            model_initialisation=snapshot['model_initialisation'],
            retrospective_source_intervention=True)
    elif (hourly.fetched_at is None or hourly.expires_at is None or
            not hourly.fetched_at<=clock<hourly.expires_at):
        result.update(status='HOURLY_NOT_AVAILABLE_AT_REFERENCE_CLOCK');return result
    if (not snapshot.get('snapshot_id') or not snapshot.get('raw_sha256') or
            len(snapshot['raw_sha256'])!=64):raise ValueError('HOURLY_ARCHIVE_BINDING_REQUIRED')
    # Cache timestamps are not rewritten to the historical cohort clock.
    result['source']=dict(provider=hourly.provider,url=snapshot.get('verified_request_url') or hourly.provider_url,
        fetched_at=hourly.fetched_at.isoformat() if hourly.fetched_at else None,
        expires_at=hourly.expires_at.isoformat() if hourly.expires_at else None,
        raw_sha256=snapshot['raw_sha256'],snapshot_id=snapshot['snapshot_id'],
        independent_of_native_model=True,not_observed_weather=True)
    points={};result['intervals']=[];result['point_samples']=[]
    for p in hourly.points:
        if a<=p.valid_time<b:
            sample=dict(valid_time=p.valid_time.isoformat())
            for key,value in [('temperature_c',p.temperature_c),('rh_percent',p.relative_humidity_percent),
                              ('wind_m_s',p.wind_speed_m_s),('cloud_cover_percent',p.cloud_cover_percent)]:
                valid=value is not None and isfinite(value)
                if valid and key in {'rh_percent','cloud_cover_percent'}:valid=0<=value<=100
                if valid and key=='wind_m_s':valid=value>=0
                sample[key]=value if valid else None
            # Codes describe the sky at the forecast instant, not the whole
            # preceding rain/radiation hour or a plant's light exposure.
            sample['weather_code']=p.weather_code if type(p.weather_code) is int else None
            if any(s['valid_time']==sample['valid_time'] for s in result['point_samples']):
                raise ValueError('DUPLICATE_HOURLY_WORK_SAMPLE')
            result['point_samples'].append(sample)
        left,right=p.precipitation_interval_start,p.precipitation_interval_end
        if not a<=left<right<=b:continue
        if (right-left!=timedelta(hours=1) or p.valid_time!=right or
                p.precipitation_mm is None or not isfinite(p.precipitation_mm) or p.precipitation_mm<0):
            result['exclusions'].append(dict(start=left.isoformat(),end=right.isoformat(),reason='INVALID_HOURLY_RAIN'))
            continue
        key=(left,right)
        if key in points:raise ValueError('DUPLICATE_HOURLY_WORK_INTERVAL')
        points[key]=p
        result['intervals'].append(dict(start=left.isoformat(),end=right.isoformat(),rain_mm=p.precipitation_mm,
            temperature_c=p.temperature_c,rh_percent=p.relative_humidity_percent,
            wind_m_s=p.wind_speed_m_s,gust_m_s=p.wind_gust_m_s,
            incoming_shortwave_mean_w_m2=p.shortwave_radiation_w_m2))
    for (left,right),p in sorted(points.items()):
        if p.precipitation_mm!=0:continue
        if result['zero_rain_windows'] and _time(result['zero_rain_windows'][-1]['end'])==left:
            result['zero_rain_windows'][-1]['end']=right.isoformat()
        else:result['zero_rain_windows'].append(dict(start=left.isoformat(),end=right.isoformat(),
            forecast_rain_mm=0,meaning='ZERO_PROVIDER_HOURLY_TOTAL_NOT_OBSERVED_DRY_OR_PRODUCT_RAINFAST',
            action_authorized=False))
    result['status']=('RETROSPECTIVE_ARCHIVED_RUN_TIMING_AVAILABLE' if archive_mode else
        'ARCHIVED_HOURLY_TIMING_AVAILABLE') if points else 'NO_COMPLETE_HOURLY_INTERVAL_IN_REQUEST'
    result['valid_hourly_intervals']=len(points)
    return result


def operational_hourly_work_context(request, hourly, *, request_reference, evaluated_at, start, end):
    """Bind a real acquisition to evaluation time, never backdate to request start.

    This runtime source gate shares the preview interval checker. It contains
    no frozen case IDs, native-model fallback or new agricultural thresholds.
    """
    from datetime import timedelta
    from decimal import Decimal
    from math import isfinite
    from .reference_rag import digest
    from .weather_reference import _time,_display
    if evaluated_at<request_reference:raise ValueError('HOURLY_EVALUATION_PRECEDES_REQUEST')
    payload_hash=hourly.provider_payload_sha256
    if not payload_hash or len(payload_hash)!=64 or any(c not in '0123456789abcdef' for c in payload_hash):
        raise ValueError('HOURLY_ACQUISITION_IDENTITY_REQUIRED')
    context=hourly.model_dump(mode='json')
    snapshot=dict(origin='ARCHIVED_PROVIDER_FORECAST',snapshot_id=hourly.snapshot_id or digest(context),
        raw_sha256=payload_hash,context=context,context_sha256=digest(context))
    checked=checked_hourly_work_windows(snapshot,request,reference_time=evaluated_at,
        start=start.isoformat(),end=end.isoformat())
    if checked['status']!='ARCHIVED_HOURLY_TIMING_AVAILABLE':
        raise ValueError('HOURLY_RUNTIME_NOT_ADMITTED:'+checked['status'])
    intervals=sorted(checked['intervals'],key=lambda p:_time(p['start']))
    complete=(_time(intervals[0]['start'])==start and _time(intervals[-1]['end'])==end and
        all(_time(a['end'])==_time(b['start']) for a,b in zip(intervals,intervals[1:])))
    facts=[]
    metrics=[('temperature_c','temperature','°C','INSTANT'),('relative_humidity_percent','humidity','%','INSTANT'),
        ('wind_speed_m_s','wind','m/s','INSTANT'),('wind_gust_m_s','gust','m/s','PRECEDING_HOUR_MAXIMUM'),
        ('shortwave_radiation_w_m2','incoming_shortwave','W/m²','PRECEDING_HOUR_MEAN'),
        ('et0_mm','reference_et0','mm','PRECEDING_HOUR_SUM'),
        ('vapour_pressure_deficit_kpa','vapour_pressure_deficit','kPa','INSTANT')]
    for attr,metric,unit,statistic in metrics:
        own=[]
        for p in hourly.points:
            if statistic=='INSTANT':inside=start<=p.valid_time<end
            else:
                a,b=(p.radiation_interval_start,p.radiation_interval_end) if attr=='shortwave_radiation_w_m2' else (
                    (p.et0_interval_start,p.et0_interval_end) if attr=='et0_mm' else (p.valid_time-timedelta(hours=1),p.valid_time))
                inside=start<=a<b<=end and b-a==timedelta(hours=1)
            value=getattr(p,attr)
            if not inside or value is None or not isfinite(value):continue
            if metric!='temperature' and value<0:continue
            if metric=='humidity' and value>100:continue
            own.append(dict(at=p.valid_time.isoformat(),value=value))
        if own:
            facts.append(dict(metric=metric,unit=unit,statistic=statistic,source='open_meteo_hourly',
                samples=own,sample_min=min(p['value'] for p in own),sample_max=max(p['value'] for p in own),
                count=len(own),not_observed_weather=True))
    total=sum(Decimal(str(p['rain_mm'])) for p in intervals)
    facts.append(dict(metric='rain',unit='mm',statistic='SUM',source='open_meteo_hourly',
        periods=[dict(start=p['start'],end=p['end'],value=p['rain_mm']) for p in intervals],
        known_total_mm=str(total),exact_requested_coverage=complete,not_observed_weather=True))
    from zoneinfo import ZoneInfo
    zone=ZoneInfo('Asia/Ho_Chi_Minh');parts=[]
    for metric,label,unit in [('temperature','nhiệt độ không khí','°C'),('humidity','độ ẩm không khí','%'),('wind','gió',' m/s')]:
        f=next((f for f in facts if f['metric']==metric),None)
        if f:parts.append(label+' '+_display(f['sample_min'])+('–'+_display(f['sample_max']) if f['sample_min']!=f['sample_max'] else '')+unit)
    period='–'.join(t.astimezone(zone).strftime('%H:%M %d/%m/%Y') for t in (start,end))
    narrative='Dự báo '+period+': '+', '.join(parts)+('. ' if parts else '')
    narrative+=('Tổng mưa '+_display(total)+' mm.' if complete else
        'Các giờ có dữ liệu cộng '+_display(total)+' mm mưa; đây là tổng phần có dữ liệu.')
    result=dict(version='operational-hourly-work-context-v1',weather_policy='hourly_primary',
        request_reference=request_reference.isoformat(),evaluated_at=evaluated_at.isoformat(),
        fetched_at=hourly.fetched_at.isoformat(),expires_at=hourly.expires_at.isoformat(),
        payload_digest_kind='CANONICAL_JSON_PROVIDER_PAYLOAD_SHA256',provider_payload_sha256=payload_hash,
        normalized_context_sha256=digest(context),requested_start=start.isoformat(),requested_end=end.isoformat(),
        source_url='https://open-meteo.com/en/docs',checked_hourly=checked,facts=facts,narrative=narrative,
        exact_requested_rain_coverage=complete,native_weather_used=False,implicit_native_fallback=False,
        acquisition_may_follow_request_start=True,action_authorized=False)
    result['packet_sha256']=digest(result)
    return result


def publish_candidate_work_plan(rendered, checked):
    """Publish only recomputed calendar facts; preserve the obsolete view in audit."""
    import re
    from .reference_rag import digest
    from .weather_reference import _time
    if digest({k:v for k,v in checked.items() if k!='packet_sha256'})!=checked['packet_sha256']:
        raise ValueError('CHECKED_CANDIDATE_PACKET_CHANGED')
    result=deepcopy(rendered);old=result['main_answer'];main=old
    requested=next(o for o in checked['options'] if o['candidate_id']==checked['requested_option_id'])
    context=requested['context'];newdate=context['reported_harvest_date']
    if checked['superseded_calendar_claims']:
        newtext=('Bạn nêu ngày thu hoạch mới là '+_time(newdate+'T00:00:00+07:00').strftime('%d/%m/%Y')+
            '; lịch này thay cho mốc tương đối trong hồ sơ cũ.' if newdate else
            'Các ngày thu hoạch đang mâu thuẫn; chưa dùng một ngày để kiểm thời gian cách ly.')
        for claim in checked['superseded_calendar_claims']:
            if claim['old_text'] not in main:raise ValueError('STALE_CALENDAR_CLAIM_NOT_FOUND_IN_PUBLICATION')
            main=main.replace(claim['old_text'],newtext,1)
        pesticide=next((c for c in requested['operation_checks'] if c['operation']['work']=='SPRAY' and
            c['operation'].get('material')=='pesticide'),None)
        if pesticide and newdate:
            gap=context['days_to_reported_harvest_start']
            # Date arithmetic is not a24h PHI: no time-of-day is implied.
            citations=' '.join(dict.fromkeys('['+str(c['citation'])+']' for c in pesticide['mandatory_constraints']
                if 'cách ly' in c['text'].lower()))
            date_relation=('cách ngày định phun '+str(gap)+' ngày theo lịch' if gap>0 else
                'cùng ngày định phun theo lịch' if gap==0 else 'trước ngày định phun; cần xác nhận lại kế hoạch thu')
            lead=('**Chưa nên phun khi chưa kiểm tra thời gian cách ly trên nhãn.** '+
                'Bạn dự kiến thu ngày '+_time(newdate+'T00:00:00+07:00').strftime('%d/%m')+
                ', '+date_relation+'. '+
                'Cần đối chiếu đúng thuốc và thời gian phun–thu thực tế; không lấy thời tiết thuận lợi thay cho yêu cầu cách ly. '+citations)
            split=main.split('\n\n',1)
            result['superseded_context_lead']=split[0]
            main=lead+('\n\n'+split[1] if len(split)>1 else '')
            # PHI is the decisive unresolved condition for this current plan.
            # Do not bury it in unrelated environmental reference paragraphs.
            # Full evidence remains available in original/source audit fields.
            weather=re.search(r'(\*\*Thời tiết [^\n]+\*\*\n\n)(.*?)(?=\n\n\*\*|\Z)',main,re.S)
            compact_weather=''
            if weather:
                paragraphs=weather[2].split('\n\n')
                compact_weather=weather[1]+'\n\n'.join(paragraphs[:2])
            constraints='\n\n'.join(result['server_published_constraints'])
            followup=result.get('published_follow_up_question')
            if isinstance(followup,dict):followup=followup.get('question')
            if not isinstance(followup,str):followup=None
            result['candidate_deferred_general_context']=main
            main='\n\n'.join(s for s in [lead,compact_weather,newtext,constraints,followup] if s)
    if checked.get('weather_policy')=='hourly_primary':
        result['main_answer']=main
        return publish_hourly_primary_work_plan(result,checked,old_main=old)
    hourly=checked['hourly_timing'];source=hourly.get('source')
    material_clarification=all(c['operation']['work']=='SPRAY' and c['operation'].get('material')=='unspecified'
        for c in requested['operation_checks'])
    # This is an explicitly additional forecast source, not a change to the
    # native model's rain amounts or a new provider-generated answer.
    if source and hourly.get('intervals') and not checked['superseded_calendar_claims'] and not material_clarification:
        from zoneinfo import ZoneInfo
        from .weather_reference import _display
        zone=ZoneInfo('Asia/Ho_Chi_Minh');intervals=hourly['intervals']
        left,right=map(_time,[requested['start'],requested['end']])
        if (right-left).total_seconds()<=86400:
            rainy=[]
            for p in sorted(intervals,key=lambda p:_time(p['start'])):
                if p['rain_mm']<=0:continue
                if rainy and rainy[-1]['end']==p['start']:
                    rainy[-1]['end']=p['end'];rainy[-1]['mm']+=p['rain_mm']
                else:rainy.append(dict(start=p['start'],end=p['end'],mm=p['rain_mm']))
            def label(w):
                return '–'.join(_time(w[k]).astimezone(zone).strftime('%H:%M') for k in ('start','end'))
            raintext=('Mưa dự báo theo giờ: '+'; '.join(label(w)+' ('+_display(w['mm'])+' mm)' for w in rainy)+'.'
                if rainy else 'Các giờ có dữ liệu trong khoảng hỏi không có lượng mưa dự báo.')
            addition='**Dự báo giờ bổ sung — nguồn độc lập**\n\n'+raintext
            fronts=[p for group in checked['hourly_comparison_candidates'] for p in group['nondominated_hours']]
            # Show trade-offs only when bounded to a readable number; do not
            # truncate a frontier and silently call the retained rows best.
            if fronts and len(fronts)<=4:
                requested_works={c['operation']['work'] for c in requested['operation_checks']}
                if requested_works=={'SPRAY'}:
                    citations=' '.join(dict.fromkeys('['+str(s['citation'])+']'
                        for g in checked['hourly_comparison_candidates'] for s in g['source_premises']))
                    result['superseded_unresolved_timing_lead']=main.split('\n\n',1)[0]
                    proposal=('**Có khung để xem xét việc phun:** '+' hoặc '.join(label(p) for p in fronts)+
                        '. Nguồn dự báo giờ không có mưa ở các khung này; '+
                        'các lựa chọn này được so về nhiệt độ và năng lượng nắng, rồi cần đối chiếu hướng dẫn của sản phẩm. '+citations)
                    main=proposal+'\n\n'+main.split('\n\n',1)[1]
                addition+=('\n\nCác khung dưới đây không có mưa theo nguồn giờ và còn lại sau khi so nhiệt độ '+
                    'với năng lượng nắng giữa các giờ có ánh sáng. Chúng là khung để đối chiếu hướng dẫn phun, '+
                    'chưa phải xác nhận thuốc/phân lá sử dụng được.\n\n'+
                    '| Khung | Nhiệt độ | Ẩm không khí | Gió / giật | Bức xạ tới trung bình |\n'+
                    '|---|---:|---:|---:|---:|\n')
                for p in fronts:
                    wind=_display(p['wind_m_s']) if p['wind_m_s'] is not None else '—'
                    gust=_display(p['gust_m_s']) if p['gust_m_s'] is not None else '—'
                    humidity=_display(p['rh_percent'])+'%' if p['rh_percent'] is not None else '—'
                    addition+='| '+label(p)+' | '+_display(p['temperature_c'])+'°C | '+humidity+' | '+\
                        wind+' / '+gust+' m/s | '+_display(p['incoming_shortwave_mean_w_m2'])+' W/m² |\n'
            elif hourly['zero_rain_windows']:
                addition+='\n\nKhung không có mưa theo dự báo giờ: '+ '; '.join(label(w) for w in hourly['zero_rain_windows'])+'.'
            if any(c['zero_nonzero_disagreement'] for c in checked['forecast_source_comparisons']):
                addition+='\n\nNguồn giờ và model 6 giờ không thống nhất về mưa trong một số khung; không coi khung này là bảo đảm trời khô.'
            addition+='\n\n[Số liệu của lượt dự báo giờ]('+source['url']+'). '+\
                '[Cách đọc nguồn](https://open-meteo.com/en/docs/single-runs-api).'
            result['candidate_native_weather_detail']=main
            # Keep one native summary and the independent hourly table. The
            # old6h timing/energy explanation remains in audit, not repeated as
            # though it were the new hourly evidence.
            weather=re.search(r'(\*\*Thời tiết [^\n]+\*\*\n\n)(.*?)(?=\n\n\*\*|\Z)',main,re.S)
            if weather:
                main=main[:weather.start()]+weather[1]+weather[2].split('\n\n',1)[0]+main[weather.end():]
            main=re.sub(r'\*\*Nhận xét cho công việc\*\*\n\n.*?(?=\n\n\*\*|\Z)','',main,flags=re.S)
            main=main.replace('**Đối chiếu môi trường với tài liệu cây**','**Đối chiếu tài liệu cây với model 6 giờ**')
            # Replace the old purely unresolved timing paragraph by actual
            # supplemental information, leaving its whole text in audit.
            marker='**Thời tiết '
            at=main.find(marker)
            if at>=0:
                main=main[:at]+addition+'\n\n'+main[at:]
                main=main.replace('**Thời tiết ','**Model 6 giờ — thời tiết ',1)
            else:main+='\n\n'+addition
            result['supplemental_hourly_publication']=dict(source=deepcopy(source),
                native_model_unchanged=True,retrospective_intervention=checked['retrospective_weather_intervention'],
                candidate_screens_are_not_action_permission=True)
    main=re.sub(r'\n{3,}','\n\n',main).strip()
    result['main_answer']=main;result['answer']=result['answer'].replace(old,main,1)
    result['checked_candidate_plan']=deepcopy(checked)
    result['superseded_calendar_claims']=deepcopy(checked['superseded_calendar_claims'])
    result['candidate_publication']=dict(version='checked-candidate-calendar-publication-v1',
        action_authorized=False,serving_changed=False,old_main_sha256=digest(old),
        raw_provider_relabelled=False,calendar_change_published=bool(checked['superseded_calendar_claims']))
    return result


def publish_hourly_primary_work_plan(rendered, checked, *, old_main):
    """One advice forecast source; native facts remain in machine audit only.

    Rebind existing general source comparisons to actual hourly operands. Do
    not reuse native weather judgements, crop deltas or long-horizon totals.
    This is a preview publication policy, not a deployment or skill claim.
    """
    import re
    from decimal import Decimal
    from zoneinfo import ZoneInfo
    from .reference_rag import digest
    from .weather_reference import _time,_display
    if digest({k:v for k,v in checked.items() if k!='packet_sha256'})!=checked['packet_sha256']:
        raise ValueError('CHECKED_CANDIDATE_PACKET_CHANGED')
    hourly=checked['hourly_timing'];intervals=sorted(hourly.get('intervals',[]),key=lambda p:_time(p['start']))
    if not intervals or not hourly.get('source'):raise ValueError('HOURLY_PRIMARY_DATA_REQUIRED')
    result=deepcopy(rendered);main=result['main_answer'];zone=ZoneInfo('Asia/Ho_Chi_Minh')
    requested=next(o for o in checked['options'] if o['candidate_id']==checked['requested_option_id'])
    left,right=map(_time,[requested['start'],requested['end']])
    def label(w):
        same=(_time(w['start']).astimezone(zone).date()==_time(w['end']).astimezone(zone).date()
              ==left.astimezone(zone).date())
        fmt='%H:%M' if same else '%H:%M %d/%m'
        return '–'.join(_time(w[k]).astimezone(zone).strftime(fmt) for k in ('start','end'))
    total=sum(Decimal(str(p['rain_mm'])) for p in intervals)
    complete=(_time(intervals[0]['start'])==left and _time(intervals[-1]['end'])==right and
        all(_time(a['end'])==_time(b['start']) for a,b in zip(intervals,intervals[1:])))
    rainy=[]
    for p in intervals:
        if p['rain_mm']<=0:continue
        if rainy and _time(rainy[-1]['end'])==_time(p['start']):
            rainy[-1]['end']=p['end'];rainy[-1]['mm']+=Decimal(str(p['rain_mm']))
        else:rainy.append(dict(start=p['start'],end=p['end'],mm=Decimal(str(p['rain_mm']))))
    samples=hourly.get('point_samples',[]);parts=[]
    for key,name,unit in [('temperature_c','nhiệt độ không khí','°C'),
                          ('rh_percent','độ ẩm không khí','%'),('wind_m_s','gió',' m/s')]:
        values=[Decimal(str(p[key])) for p in samples if p[key] is not None]
        if values:
            parts.append(name+' '+_display(min(values))+('–'+_display(max(values)) if min(values)!=max(values) else '')+unit)
    window=dict(start=requested['start'],end=requested['end']) if complete else dict(
        start=intervals[0]['start'],end=intervals[-1]['end'])
    coverage=('Tổng mưa '+_display(total)+' mm (≈ '+_display(total)+' lít/m²).')
    if not complete:
        covered=sum((_time(p['end'])-_time(p['start'])).total_seconds() for p in intervals)/3600
        coverage='Tổng trong '+_display(covered)+' giờ có dữ liệu: '+_display(total)+' mm; không coi là tổng toàn khoảng hỏi.'
    weather='**Dự báo theo giờ '+label(window)+'**\n\n'+('Theo các mốc giờ: '+', '.join(parts)+'. ' if parts else '')+coverage
    if rainy and len(rainy)<=6:
        weather+='\n\nMưa dự báo: '+'; '.join(label(p)+': '+_display(p['mm'])+' mm' for p in rainy)+'.'
    elif rainy:
        weather+='\n\nCó '+str(len(rainy))+' đợt giờ dự báo có mưa; chưa suy ra cường độ mưa hoặc úng ruộng.'
    else:weather+='\n\nKhông có lượng mưa dự báo trong các giờ đã có dữ liệu.'
    source=hourly['source']
    weather+='\n\n[Nguồn dự báo giờ]('+source['url']+').'
    # Old weather prose is archived whole, never appended under farmer sources.
    # Explicit section boundaries keep agricultural quotations/conditions intact.
    main=re.sub(r'\*\*(?:Thời tiết[^\n]*|Model 6 giờ[^\n]*|Dự báo giờ bổ sung[^\n]*|Nhận xét cho công việc|Đối chiếu môi trường với tài liệu cây|Đối chiếu tài liệu cây với model 6 giờ)\*\*\n\n.*?(?=\n\n\*\*|\Z)',
        '',main,flags=re.S)
    if '**Cây và thời tiết**' in main:
        main=re.sub(r'(\*\*Cây và thời tiết\*\*\n\nCây [^\n]+).*?(?=\n\n\*\*|\Z)',r'\1',main,flags=re.S)
    main=main.replace('Với các khoảng có mưa dự báo này, bạn có thể cân nhắc tưới phân khi trời tạnh và cây đã đến lần bón;',
        'Nếu cây đã đến lần bón, bạn có thể cân nhắc tưới phân ngoài các giờ dự báo có mưa;')
    main=main.replace('Với mưa dự báo, bạn nên tránh phun lúc trời sắp mưa;',
        'Bạn nên tránh phun lúc trời sắp mưa;')
    main=main.replace('**Có mưa dự báo trong nhiều khoảng của đợt bạn hỏi.** ',
        '**Chuẩn bị gieo trồng:** ')
    # Recalculate only already-admitted general references. Stage-specific
    # templates require a new age/scope binding, and are not transferred here.
    parent=result.get('three_layer_evidence');view=None;comparisons=[]
    if parent:
        if digest({k:v for k,v in parent.items() if k!='packet_sha256'})!=parent['packet_sha256']:
            raise ValueError('HOURLY_REFERENCE_PARENT_CHANGED')
        templates={}
        for c in parent['layer2']['comparisons']:
            if (c['age_binding']['relation']=='CROP_GENERAL_NOT_AGE_SPECIFIC' and not c['blockers'] and
                    c.get('result') and c['operands']['lower'] is not None and c['operands']['upper'] is not None):
                templates.setdefault(c['reference_profile_id'],c)
        for template in templates.values():
            metric=template['observation']['metric'];key={'AIR_TEMPERATURE':'temperature_c','AIR_RH':'rh_percent'}.get(metric)
            if key is None:continue
            lo,hi=map(Decimal,[template['operands']['lower'],template['operands']['upper']])
            for point in samples:
                if point[key] is None:continue
                c=deepcopy(template);v=Decimal(str(point[key]));at=point['valid_time']
                c['version']='hourly-general-reference-comparison-v1';c['source_template_sha256']=template['packet_sha256']
                c['observation']=dict(metric=metric,value=point[key],unit=c['operands']['canonical_unit'],
                    valid_time=at,interval_start=at,interval_end=at,statistic='INSTANT',temporal_basis='INSTANT',
                    forecast_sha256=source['raw_sha256'],provider='open_meteo',not_observed_weather=True)
                c['observation_sha256']=digest(c['observation']);c['operands']['weather']=str(v)
                boundary=hi if v>hi else lo if v<lo else None
                c['result']=dict(position='ABOVE_UPPER_BOUND' if v>hi else 'BELOW_LOWER_BOUND' if v<lo else 'WITHIN_RANGE',
                    selected_boundary=str(boundary) if boundary is not None else None,
                    delta=str(v-boundary) if boundary is not None else '0',delta_unit='°C' if key=='temperature_c' else 'percentage_points',
                    operation='weather_minus_selected_source_boundary')
                c['packet_sha256']=digest({k:v for k,v in c.items() if k!='packet_sha256'});comparisons.append(c)
        view=deepcopy(parent);view['version']='hourly-primary-general-reference-view-v1'
        view['layer1']['rain_reference_window']=None;view['layer2']['comparisons']=comparisons
        view['layer2']['stage_window_estimate']=None
        view['packet_sha256']=digest({k:v for k,v in view.items() if k!='packet_sha256'})
    crop=render_three_layer_context(view)['crop'] if view else []
    if crop:weather+='\n\n**Đối chiếu nguồn giờ với tài liệu cây**\n\n'+'\n\n'.join(crop)
    # Candidate hours use the same selected source, including actual T/RH/wind.
    fronts=[p for g in checked['hourly_comparison_candidates'] for p in g['nondominated_hours']]
    if fronts and len(fronts)<=4 and not checked['superseded_calendar_claims']:
        works={c['operation']['work'] for c in requested['operation_checks']}
        if works=={'SPRAY'}:
            citations=' '.join(dict.fromkeys('['+str(s['citation'])+']'
                for g in checked['hourly_comparison_candidates'] for s in g['source_premises']))
            lead=('**Có khung để xem xét việc phun:** '+' hoặc '.join(label(p) for p in fronts)+
                '. Dự báo giờ không có mưa ở các khung này; cần đối chiếu gió, thời gian tránh mưa và hướng dẫn của sản phẩm. '+citations)
            rest=main.split('\n\n',1)
            main=lead+('\n\n'+rest[1] if len(rest)>1 else '')
        weather+='\n\nKhung không mưa để đối chiếu hướng dẫn phun (chưa xác nhận đủ điều kiện sản phẩm):\n\n'
        weather+='| Khung | Nhiệt độ | Ẩm không khí | Gió / giật | Bức xạ tới TB |\n|---|---:|---:|---:|---:|\n'
        for p in fronts:
            val=lambda key,unit: _display(p[key])+unit if p[key] is not None else '—'
            weather+='| '+label(p)+' | '+val('temperature_c','°C')+' | '+val('rh_percent','%')+' | '+val('wind_m_s','')+' / '+val('gust_m_s',' m/s')+' | '+val('incoming_shortwave_mean_w_m2',' W/m²')+' |\n'
    elif ((right-left).total_seconds()<=86400 and hourly['zero_rain_windows'] and
          not checked['superseded_calendar_claims'] and not all(c['operation'].get('material')=='unspecified'
              for c in requested['operation_checks'])):
        weather+='\n\nKhung dự báo không mưa: '+'; '.join(label(p) for p in hourly['zero_rain_windows'])+'.'
    main=re.sub(r'\n{3,}','\n\n',main).strip()
    paragraphs=main.split('\n\n',1)
    main=paragraphs[0]+'\n\n'+weather+('\n\n'+paragraphs[1] if len(paragraphs)>1 else '')
    # The same mandatory source constraints survive, even if deferred earlier.
    missing=[c for c in result['server_published_constraints'] if c not in main]
    if missing:main+='\n\n**Lưu ý theo nguồn**\n\n'+'\n\n'.join(missing)
    cards=[]
    for card in result['source_cards']:
        text='['+str(card['citation'])+'] ['+card['title']+']('+card.get('read_url',card.get('source_url',''))+')\n\n> '+card.get('quote','').replace('\n','\n> ')
        for key,title in [('conditions','Điều kiện dùng trong kho tri thức'),('restrictions','Giới hạn dùng trong kho tri thức')]:
            if card.get(key):text+='\n\n'+title+' (không phải trích nguyên văn): '+'; '.join(card[key])
        cards.append(text)
    result['hourly_primary_audit']=dict(previous_main=old_main,previous_answer=rendered['answer'],
        native_decision_is_not_selected_weather=True,forecast_source_comparisons=deepcopy(checked['forecast_source_comparisons']))
    result['main_answer']=main;result['answer']=main+('\n\n**Trích tài liệu — đọc thêm**\n\n'+'\n\n'.join(cards) if cards else '')
    result['hourly_primary_reference_comparisons']=comparisons
    result['weather_source_policy']=dict(version='hourly-primary-work-preview-v1',source='open_meteo_hourly',
        source_raw_sha256=source['raw_sha256'],native_weather_used_for_advice=False,
        implicit_native_fallback=False,exact_requested_rain_coverage=complete,known_rain_total_mm=str(total),
        retrospective=checked['retrospective_weather_intervention'],serving_changed=False)
    result['checked_candidate_plan']=deepcopy(checked)
    result['superseded_calendar_claims']=deepcopy(checked['superseded_calendar_claims'])
    result['candidate_publication']=dict(version='hourly-primary-work-preview-v1',action_authorized=False,
        serving_changed=False,old_main_sha256=digest(old_main),raw_provider_relabelled=False,
        calendar_change_published=bool(checked['superseded_calendar_claims']))
    return result


def compile_three_layer_evidence(prepared, plan, native, interpretation, facts, catalog, profiles, tasks=(), enrichment=None):
    """Join checked Weather, crop references and work premises before prose.

    The join exposes missing *relations*, not farmer-facing boilerplate. A
    general crop range remains general even alongside an age-matched practice.
    This does not make a physiological or product limit from a meteorological
    category. All operands and their source/clock bindings are recomputed.
    """
    from decimal import Decimal
    from .reference_rag import digest
    from .work_conclusion import _context
    from .weather_reference import verify_weather_interpretation,verify_comparison,compare_reference,_time,explain_rain_amount
    decision=build_work_decision(prepared,plan)
    if decision.get('source_only_unchanged'):
        return dict(version='three-layer-evidence-v1',source_only_unchanged=True,serving_changed=False)
    if digest(native)!=plan['native_plan_sha256']:
        raise ValueError('THREE_LAYER_NATIVE_PLAN_CHANGED')
    context=prepared['context'];farm=_context(prepared)
    start,end=context['requested_start'],context['requested_end']
    verify_weather_interpretation(interpretation,facts,catalog,start,end)
    option=next(o for o in native['options'] if o['kind']=='REQUESTED_WINDOW')
    if _time(option['start'])!=_time(start) or _time(option['end'])!=_time(end):
        raise ValueError('THREE_LAYER_REQUEST_CLOCK_CHANGED')
    requested=next(o for o in plan['options'] if o['requested'])
    if any(requested[k]!=option[k] for k in ('candidate_id','age_start_days','age_end_days')):
        raise ValueError('THREE_LAYER_REQUEST_AGE_CHANGED')
    profiles_by_id={p['profile_id']:p for p in profiles}
    if len(profiles_by_id)!=len(profiles):raise ValueError('THREE_LAYER_AMBIGUOUS_PROFILE')
    comparisons=[];verified_packets=0
    for item in native['comparison_packets']:
        packet=item['packet'];profile=profiles_by_id[packet['reference_profile_id']]
        observation=packet['observation'];crop=item['crop_context_at_observation']
        verify_comparison(packet,profile,observation,crop,tasks)
        verified_packets+=1
        if (crop['crop']!=farm['crop'] or observation['forecast_run_id']!=native['forecast_run_id']
                or observation['forecast_sha256']!=native['forecast_sha256']):
            raise ValueError('THREE_LAYER_COMPARISON_SCOPE_CHANGED')
        if not _time(start)<=_time(observation['valid_time'])<_time(end):continue
        if packet['status'] not in {'DESCRIPTIVE_REFERENCE_ONLY','QUANTITATIVE_COMPATIBLE'}:continue
        comparisons.append(deepcopy(packet))
    added=[]
    if enrichment is not None:
        from .growth_reference import component_reference_profiles,build_reference_profiles
        if enrichment.get('schema')!='work_advice_reference_enrichment_v1' or enrichment.get('serving_enabled') is not False:
            raise ValueError('THREE_LAYER_ENRICHMENT_CONTRACT_CHANGED')
        candidates=component_reference_profiles(profiles,enrichment['component_reviews'],enrichment.get('quantity_reviews',[]))
        for source in enrichment['numeric_profiles']:
            source_profile=build_reference_profiles([source['row']],[],[source['review']])[0]
            candidates.append(source_profile)
        # Retain day/night and preferred ranges in the input inventory. The
        # current point comparator cannot license either as a general range.
        candidates=[p for p in candidates if p['crop_id']==farm['crop'] and p['scope']=='CROP_GENERAL_REFERENCE'
            and p['reference_semantics']=='SOURCE_SUITABLE_RANGE'
            and p['measurement'].get('temporal_basis') in {None,'UNSPECIFIED'}]
        for profile in candidates:
            for observation in facts:
                if (observation['metric']!=profile['quantity'] or observation['statistic']!='INSTANT'
                        or not _time(start)<=_time(observation['valid_time'])<_time(end)):continue
                crop=deepcopy(farm)
                crop.update(age_at_requested_start=option['age_start_days'],age_at_requested_end=option['age_end_days'])
                # These admitted profiles are general, with no age window.
                # A long outlook must not acquire an invented per-point stage.
                packet=compare_reference(profile,observation,crop,tasks)
                verify_comparison(packet,profile,observation,crop,tasks)
                if packet['status']=='NOT_COMPARABLE':continue
                comparisons.append(packet);added.append(packet['packet_sha256'])
    # Prefer a complete24h source-table comparison; short requests may have a
    # complete12h block. Never classify a6h block with a24h table or prorate it.
    windows=[w for w in interpretation['reference_rain_windows'] if w['complete']
        and not w['blockers'] and w['classification'] is not None
        and Decimal(w['duration_hours']) in {Decimal(12),Decimal(24)}]
    preferred=[w for w in windows if Decimal(w['duration_hours'])==24] or windows
    rain=max(preferred,key=lambda w:Decimal(w['total_mm'])) if preferred else None
    age_relations=[]
    for section in decision['sections']:
        for path in section['source_paths']:
            if path['age_relation']=='NO_COMPARABLE_AGE_WINDOW':continue
            age_relations.append(dict(operation_id=section['operation']['operation_id'],
                work=section['operation']['work'],source_id=path['source_id'],
                relation=path['age_relation'],trigger=deepcopy(path['trigger']),
                source=deepcopy(plan['claims'][path['source_id']]['source_card']),
                role='WORK_CALENDAR_NOT_A_BIOLOGICAL_STAGE',biological_stage_inferred=False))
    stage=deepcopy(context.get('stage_context') or {})
    # Stage metadata belongs to the input clock. An age-window practice may
    # support an estimate at the requested clock, never an observed leaf count.
    stage_window_estimate=None
    if stage.get('resolution_method')=='SOURCE_OBSERVATION_WINDOW':
        for relation in age_relations:
            if (relation['relation']=='WITHIN_SOURCE_WINDOW' and relation['work']=='TRANSPLANTING'
                    and stage.get('estimated_stage',{}).get('stage_code')=='SEEDLING'
                    and any(c.get('source_excerpt','').rstrip('.')==relation['source']['quote'].rstrip('.')
                            for c in stage.get('citations',[]))):
                stage_window_estimate=dict(label='Cây con chuẩn bị đem trồng',
                    status='SOURCE_AGE_WINDOW_ESTIMATE_NOT_CONFIRMED_MORPHOLOGY',
                    age_start_days=option['age_start_days'],age_end_days=option['age_end_days'],
                    source=deepcopy(relation['source']),source_trigger=deepcopy(relation['trigger']))
    stage_specific=[p for p in comparisons if p['status']=='QUANTITATIVE_COMPATIBLE'
        and p['age_binding']['relation']!='CROP_GENERAL_NOT_AGE_SPECIFIC']
    recommendations=compile_work_recommendations(prepared,plan)
    result=dict(version='three-layer-evidence-v1',source_only_unchanged=False,
        parent_plan_sha256=plan['plan_sha256'],native_plan_sha256=digest(native),
        interpretation_sha256=interpretation['packet_sha256'],requested_start=start,requested_end=end,
        layer1=dict(descriptions=deepcopy(interpretation['descriptions']),
            rain_reference_window=deepcopy(rain),
            rain_amount_explanation=(explain_rain_amount(rain,catalog,source_url=enrichment['rain_public_source']['url'])
                if rain and enrichment is not None else None),
            metrics_present=sorted({f['metric'] for f in facts}),
            category_is_not_work_permission=True),
        layer2=dict(crop=farm['crop'],age_basis=option['age_basis'],
            age_start_days=option['age_start_days'],age_end_days=option['age_end_days'],
            stage_context=stage,stage_window_estimate=stage_window_estimate,
            age_work_relations=age_relations,comparisons=comparisons,
            verified_native_comparison_packets=verified_packets,additional_comparison_packets=added,
            enrichment_sha256=digest(enrichment) if enrichment is not None else None,
            stage_specific_environment_comparisons=len(stage_specific),
            stage_reference_link_complete=bool(stage_specific and stage.get('evidence_ids')),
            general_range_never_relabelled_stage_specific=True),
        layer3=dict(work_decision=decision,recommendations=recommendations,
            weather_reference_differences_used_as_action_limits=False,
            recommendation_scope='EXISTING_SOURCE_WORK_PREMISES_NOT_NEW_PHYSIOLOGICAL_RULES'),
        three_layers_complete=False,action_authorized=False,serving_changed=False,
        scope='CHECKED_RELATION_JOIN_DEVELOPMENT_NOT_AGRONOMIC_GOLD')
    # Completion additionally requires a verified source effect linking the
    # stage-specific comparison to the work. This version has no such new edge.
    result['unresolved_relation']='STAGE_ENVIRONMENT_TO_WORK_EFFECT_NOT_ESTABLISHED'
    if enrichment is not None and enrichment.get('environment_relations'):
        from .weather_reference import work_environment_relations
        result['layer3']['environment_relations']=work_environment_relations(facts,interpretation,
            enrichment['environment_relations'],{s['operation']['work'] for s in decision['sections']},
            {s['operation'].get('material') for s in decision['sections'] if s['operation']['work']=='SPRAY'})
    result['packet_sha256']=digest(result)
    return result


def verify_three_layer_evidence(packet, *bound_inputs):
    if packet!=compile_three_layer_evidence(*bound_inputs):
        raise ValueError('THREE_LAYER_RESULT_DIFFERS_FROM_BOUND_INPUTS')
    return True


def render_three_layer_context(packet):
    """Concise source-backed descriptions; unavailable joins stay in trace."""
    from decimal import Decimal
    import json
    from zoneinfo import ZoneInfo
    from .reference_rag import digest
    from .weather_reference import _display,_time
    if packet.get('source_only_unchanged'):return dict(weather=[],crop=[])
    if digest({k:v for k,v in packet.items() if k!='packet_sha256'})!=packet['packet_sha256']:
        raise ValueError('THREE_LAYER_PACKET_CHANGED')
    zone=ZoneInfo('Asia/Ho_Chi_Minh');weather=[];crop=[]
    rain=packet['layer1']['rain_reference_window']
    if rain:
        hours=_display(rain['duration_hours'])
        a,b=(_time(rain[k]).astimezone(zone).strftime('%H:%M %d/%m') for k in ('start','end'))
        classification=rain['classification']
        explanation=packet['layer1'].get('rain_amount_explanation')
        if explanation:
            local_start,local_end=(_time(rain[k]).astimezone(zone) for k in ('start','end'))
            if local_start.date()==local_end.date()==_time(packet['requested_start']).astimezone(zone).date():
                a,b=local_start.strftime('%H:%M'),local_end.strftime('%H:%M')
        weather.append('Khung '+a+'–'+b+' có '+_display(rain['total_mm'])+' mm/'+hours+
            (' giờ. '+explanation if explanation else ' giờ, thuộc mức “'+classification['label'].lower()+'” theo '+
            '[bảng phân loại mưa '+hours+' giờ]('+classification['source']['url']+').'))
    sections=packet['layer3']['work_decision']['sections']
    works={s['operation']['work'] for s in sections}
    clarify=all(s['stance']=='CLARIFY_SPRAY_MATERIAL' for s in sections)
    relevant=bool(works & {'IRRIGATION','FERTILIZATION','SPRAY','SOWING','TRANSPLANTING','SHADING'}) and not clarify
    groups={}
    for comparison in packet['layer2']['comparisons'] if relevant else []:
        key=(comparison['reference_profile_id'],comparison['status'],
            comparison['operands']['lower'],comparison['operands']['upper'])
        groups.setdefault(key,[]).append(comparison)
    for group in sorted(groups.values(),key=lambda g:0 if g[0]['observation']['metric']=='AIR_TEMPERATURE' else 1):
        first=group[0];operands=first['operands'];metric=first['observation']['metric']
        if metric not in {'AIR_TEMPERATURE','AIR_RH'} or operands['lower'] is None or operands['upper'] is None:continue
        values=[Decimal(p['operands']['weather']) for p in group]
        low,high=map(Decimal,[operands['lower'],operands['upper']])
        unit='°C' if metric=='AIR_TEMPERATURE' else '%'
        label='Nhiệt độ không khí' if metric=='AIR_TEMPERATURE' else 'Độ ẩm không khí'
        value_text=_display(min(values))+(('–'+_display(max(values))) if min(values)!=max(values) else '')+unit
        source=first['source'];locator=json.loads(source['locator']) if isinstance(source['locator'],str) else source['locator']
        page=locator.get('page_physical');url=source['url']+(('#page='+str(page)) if page and '#' not in source['url'] else '')
        if min(values)>high:
            deltas=[v-high for v in values]
            difference='cao hơn cận trên '+_display(high)+unit+' từ '+_display(min(deltas))
            if min(deltas)!=max(deltas):difference+=' đến '+_display(max(deltas))
            difference+=('°C' if metric=='AIR_TEMPERATURE' else ' điểm phần trăm')
        elif max(values)<low:
            deltas=[low-v for v in values]
            difference='thấp hơn cận dưới '+_display(low)+unit+' từ '+_display(min(deltas))
            if min(deltas)!=max(deltas):difference+=' đến '+_display(max(deltas))
            difference+=('°C' if metric=='AIR_TEMPERATURE' else ' điểm phần trăm')
        elif min(values)>=low and max(values)<=high:difference='nằm trong khoảng tham chiếu'
        else:
            outside=[p for p in group if p['result']['position'] in {'ABOVE_UPPER_BOUND','BELOW_LOWER_BOUND'}]
            peak=max(outside,key=lambda p:abs(Decimal(p['result']['delta'])))
            at=_time(peak['observation']['valid_time']).astimezone(zone).strftime('%H:%M')
            side='cao hơn' if peak['result']['position']=='ABOVE_UPPER_BOUND' else 'thấp hơn'
            difference=('có mốc nằm trong khoảng tham chiếu; tại '+at+' dự báo '+_display(peak['operands']['weather'])+
                unit+', '+side+' cận '+_display(peak['result']['selected_boundary'])+unit+' là '+
                _display(abs(Decimal(peak['result']['delta'])))+('°C' if metric=='AIR_TEMPERATURE' else ' điểm phần trăm'))
        general=first['age_binding']['relation']=='CROP_GENERAL_NOT_AGE_SPECIFIC'
        paragraph=(label+' tại các mốc dự báo là '+value_text+', '+difference+
            '. Tài liệu nêu '+('tham chiếu chung cho cây' if general else 'tham chiếu có phạm vi tuổi/giai đoạn')+
            ' '+_display(low)+'–'+_display(high)+unit+
            ('; chưa phải ngưỡng riêng cho tuổi cây hiện tại' if general else '')+
            '. [Đọc đoạn nguồn]('+url+').')
        if packet['layer2'].get('enrichment_sha256') and general:
            paragraph=('Tài liệu nêu khoảng '+label.lower()+' chung '+_display(low)+'–'+_display(high)+unit+
                '; dự báo '+difference+'. [Đọc đoạn nguồn]('+url+').')
        crop.append(paragraph)
    estimate=packet['layer2']['stage_window_estimate']
    if estimate:
        s=estimate['source'];t=estimate['source_trigger'];age=estimate['age_start_days']
        crop.insert(0,'Theo cửa sổ tuổi '+str(t['age_min_days'])+'–'+str(t['age_max_days'])+
            ' ngày sau gieo của tài liệu, cây '+str(age)+' ngày đang ở mốc cây con chuẩn bị đem trồng; '
            'đây là ước tính theo tuổi, các điều kiện về lá và sức khỏe cây vẫn theo nguồn. '+
            '[Đọc quy trình]('+s['read_url']+').')
    return dict(weather=weather,crop=crop,
        crop_reference_visibility='RELEVANT_ENVIRONMENT_CONTEXT' if relevant else
            'TRACE_ONLY_MATERIAL_CLARIFICATION_OR_DRAINAGE_METHOD_FOCUS')


def practical_work_publication(rendered, packet, enrichment):
    """Put the requested work first; preserve source conditions and raw prose.

    This is a publication of checked premises, not a yes/no classifier based on
    rain amount alone. No6h total becomes a dry clock or product rainfast time.
    """
    import re
    from .reference_rag import digest
    if packet['layer2']['enrichment_sha256']!=digest(enrichment):
        raise ValueError('PRACTICAL_PUBLICATION_REFERENCE_CHANGED')
    result=deepcopy(rendered);old=result['main_answer'];main=old
    sections=packet['layer3']['work_decision']['sections'];works={s['operation']['work'] for s in sections}
    crop=packet['layer2']['crop'];lead=None;new_sources=[]
    if 'TRANSPLANTING' in works:
        relation=next((r for r in packet['layer2']['age_work_relations']
            if r['work']=='TRANSPLANTING' and r['relation']=='WITHIN_SOURCE_WINDOW'),None)
        if relation:
            trigger=relation['trigger'];requirements=[]
            if trigger.get('true_leaf_count'):
                requirements.append(str(min(trigger['true_leaf_count']))+'–'+str(max(trigger['true_leaf_count']))+' lá thật')
            if trigger.get('healthy_roots_required'):requirements.append('rễ khỏe')
            if trigger.get('pests_absent_required'):requirements.append('không bị sâu bệnh')
            if trigger.get('balanced_growth_required'):requirements.append('phát triển cân đối')
            lead=('**Về tuổi cây, có thể cân nhắc cấy.** Trong ngày hỏi, cây '+str(packet['layer2']['age_start_days'])+
                ' ngày sau gieo nằm trong mốc '+str(trigger.get('age_min_days',trigger.get('age_min')))+'–'+
                str(trigger.get('age_max_days',trigger.get('age_max')))+' ngày của tài liệu; '+
                ('chỉ chọn cây có '+', '.join(requirements)+'. ' if requirements else 'vẫn cần đúng điều kiện cây con của nguồn. ')+
                '['+str(relation['source']['citation'])+']')
    if works=={'SOWING'}:
        section=sections[0]
        rule=next((r for r in (section.get('weather') or {}).get('source_rules',[]) if r['predicate']=='WATERLOGGING_SUSCEPTIBILITY'),None)
        if rule and section['weather']['rain']['positive_periods']>0:
            lead=('**Có mưa dự báo trong nhiều khoảng của đợt bạn hỏi.** Khi chuẩn bị gieo '+
                'ngò rí, cần bố trí đường thoát nước để hạn chế nguy cơ úng vì cây chịu úng kém. '+
                '['+str(rule['citation'])+']')
    if works=={'SPRAY'} and crop=='ngo' and sections[0]['operation'].get('material')=='water':
        source=next((r for r in enrichment['work_sources'] if r['id']=='cilantro_water_method'),None)
        if source:
            lead=('**Nên ưu tiên tưới rãnh hoặc nhỏ giọt thay cho phun nước lên lá ngò rí**, khi cây cần bổ sung nước. '+
                'Tài liệu UC lưu ý tưới quá nhiều có thể gây bệnh lá. [Đọc hướng dẫn tưới]('+source['url']+').')
            new_sources.append(source)
    # Move the original checked recommendation ahead of the numeric summary.
    # A new lead replaces only that block, not source/age/PHI/observational clauses.
    match=re.search(r'\*\*Khuyến cáo\*\*\s*\n(.*?)(?=\n\n\*\*|\Z)',main,re.S)
    if match:
        original_proposal=match.group(1).strip()
        main=main[:match.start()]+main[match.end():]
        main=(lead or original_proposal)+'\n\n'+main.strip()
    elif lead:main=lead+'\n\n'+main
    main=main.replace('Với mưa dự báo trong các khoảng trên,','Với mưa dự báo,')
    main=main.replace('phần mưa dự báo trong các khoảng trên','lượng mưa dự báo')
    if lead and 'TRANSPLANTING' in works:
        estimate=packet['layer2'].get('stage_window_estimate')
        if estimate:
            duplicate=next((s for s in render_three_layer_context(packet)['crop'] if s.startswith('Theo cửa sổ tuổi ')),None)
            if duplicate:main=main.replace(duplicate,'')
        # The checked lead already states this exact age/window and source
        # conditions. Keep the underlying fact ledger and source card intact.
        main=re.sub(r'Nguồn nêu mốc [^\n]+?Mốc tuổi không tự xác nhận các điều kiện còn lại của quy trình\.','',main)
    # Sowing outlook already has one trusted24h summary. Replace its public
    # classification sentence in place; do not publish a second identical fact.
    summary=result.get('server_outlook_rain_summary')
    if summary and packet['layer1'].get('rain_amount_explanation'):
        from .weather_reference import _display
        from .weather_reference import _time
        from zoneinfo import ZoneInfo
        rain=packet['layer1']['rain_reference_window'];zone=ZoneInfo('Asia/Ho_Chi_Minh')
        a,b=(_time(rain[k]).astimezone(zone).strftime('%H:%M %d/%m') for k in ('start','end'))
        text=('Trong các khung 24 giờ đã có số liệu, lượng mưa lớn nhất là '+_display(rain['total_mm'])+
            ' mm ('+a+'–'+b+'). '+packet['layer1']['rain_amount_explanation'])
        main=main.replace(summary['text'],text,1)
    for source in enrichment['work_sources']:
        if source['crop']!=crop or source['work'] not in works:continue
        if source in new_sources:continue
        if source['work']=='TRANSPLANTING' and not lead:continue
        care=source['display']+' [Đọc hướng dẫn]('+source['url']+').'
        if '**Giải thích từ trong tài liệu**' in main:
            main=main.replace('**Giải thích từ trong tài liệu**',
                '**Chăm sóc khi thực hiện**\n\n'+care+'\n\n**Giải thích từ trong tài liệu**',1)
        else:main+='\n\n'+care
        new_sources.append(source)
    # Timing uncertainty is explained once, where it changes the requested
    # operation, rather than marking every6h interval as an avoid-all window.
    rain=next((s['weather']['rain'] for s in sections if s.get('weather')),None)
    if rain and works & {'SPRAY','FERTILIZATION'} and rain['positive_periods']>0 and not enrichment.get('environment_relations'):
        main+=('\n\nCác số mưa trên là tổng của từng khung 6 giờ, không có nghĩa mưa suốt cả khung. '+
            'Bản dự báo này chưa chỉ ra giờ tạnh cụ thể để hẹn giờ làm.')
    for focus in enrichment.get('display_focus',[]):
        if focus['work'] not in works:continue
        main=main.replace(focus['before'],focus['after'])
    if enrichment.get('environment_relations'):
        main,relation_display=render_work_environment_relations(main,packet,enrichment['environment_relations'])
        result['environment_relation_display']=relation_display
    main=re.sub(r'\n{3,}','\n\n',main).strip()
    result['main_answer']=main;result['answer']=result['answer'].replace(old,main,1)
    result['additional_reference_sources']=deepcopy(new_sources)
    result['practical_publication']=dict(version='work-practical-publication-v1',
        reference_sha256=digest(enrichment),old_main_sha256=digest(old),lead_source='CHECKED_OPERATION_AND_SOURCE_PREMISES',
        action_authorized=False,exact_dry_hour_selected=False)
    result['practical_publication']['weather_timing_dependency']='HOURLY_FORECAST_OR_NOWCAST_NOT_6H_DISAGGREGATION'
    result['practical_publication']['conditional_three_layer_explanation']=bool(
        packet['layer2']['stage_window_estimate'] and packet['layer2']['comparisons']
        and any(s['work']=='TRANSPLANTING' for s in new_sources))
    result['practical_publication']['completeness_scope']='CONDITIONAL_SOURCE_REFERENCE_NOT_STAGE_SPECIFIC_STRESS_OR_APPROVED_ACTION'
    return result


def render_work_environment_relations(main, packet, references):
    """Explain operands and their work effect together, without dry-hour fiction."""
    import re
    from decimal import Decimal
    from zoneinfo import ZoneInfo
    from .reference_rag import digest
    from .weather_reference import _display,_time
    relation=packet['layer3']['environment_relations']
    if relation['reference_sha256']!=digest(references):raise ValueError('WORK_ENVIRONMENT_DISPLAY_CHANGED')
    works=set(relation['works']);sources={s['id']:s for s in references['sources']}
    blocks=[];applied=[];zone=ZoneInfo('Asia/Ho_Chi_Minh')
    periods=relation['native_rain_periods']
    spray=bool(set(relation['spray_materials']) & {'pesticide','foliar_fertilizer'})
    if periods and len(periods)<=4:
        # Interpret every displayed native interval, rather than attach an
        # incompatible12h category to each6h total or omit the requested one.
        snippets=[]
        for p in periods:
            a,b=(_time(p[k]).astimezone(zone).strftime('%H:%M') for k in ('start','end'))
            amount=_display(p['mm'])
            snippets.append(a+'–'+b+': '+amount+' mm (≈ '+amount+' lít/m²)')
        main=re.sub(r'Mưa dự báo theo từng khoảng: [^\n]+',
            'Lượng nước mưa theo từng khung: '+'; '.join(snippets)+'.',main,count=1)
        if spray or 'FERTILIZATION' in works:
            a=_time(periods[0]['start']).astimezone(zone).strftime('%H:%M')
            b=_time(periods[-1]['end']).astimezone(zone).strftime('%H:%M')
            blocks.append('Đây là lượng nước cộng dồn, không phải mưa liên tục cả khung. '+
                'Vì vậy, các tổng này không có nghĩa phải tránh toàn bộ '+a+'–'+b+
                '; cần phân biệt lúc đang mưa với lúc trời đã tạnh khi thực hiện.')
            applied.append('RAIN_AMOUNT_NOT_RAIN_CLOCK')
    pairs=relation['paired_temperature_rh']
    if relation['pesticide_rule_applicable'] and pairs:
        source=sources[references['spray_evaporation']['source_id']]
        t=references['spray_evaporation']['temperature_above_c'];h=references['spray_evaporation']['rh_below_percent']
        present=relation['spray_hot_dry_status']=='PRESENT_AT_SAMPLED_POINTS'
        blocks.append(('Có mốc gặp' if present else 'Các mốc dự báo không gặp')+
            ' tổ hợp trên '+str(t)+'°C và ẩm dưới '+str(h)+'%: đây là tổ hợp '+
            'làm giọt thuốc bay hơi nhanh hơn, dễ bị gió cuốn lệch mục tiêu. '+
            ('Nên tránh phun trong điều kiện này. ' if present else
             'Điều đó chỉ loại bớt một yếu tố bất lợi, chưa có nghĩa phun được. ')+
            '[Cơ chế và điều kiện phun]('+source['url']+').')
        applied.append('SAME_INSTANT_T_RH_SPRAY_EFFECT')
    wind=relation['wind_magnitude_analogies']
    if spray and wind:
        codes=sorted({w['numerical_reference_code'] for w in wind if w['numerical_reference_code'] is not None})
        if codes and all(w['numerical_reference_code'] is not None for w in wind):
            low=min(Decimal(w['km_h']) for w in wind);high=max(Decimal(w['km_h']) for w in wind)
            label=str(min(codes))+(('–'+str(max(codes))) if len(codes)>1 else '')
            blocks.append('Gió tương đương '+_display(low)+'–'+_display(high)+' km/h; so về độ lớn, '+
                'nằm trong dải tham chiếu cấp '+label+' (gió nhẹ). Đây là gió tại các mốc dự báo, '+
                'không phải cấp gió duy trì hay giới hạn phun của thuốc. '+
                '[Bảng tốc độ gió]('+sources[references['wind_analogy']['source_id']]['url']+').')
            applied.append('WIND_MAGNITUDE_NOT_PRODUCT_PERMISSION')
    if pairs and periods and works & {'IRRIGATION','SHADING'}:
        # Do not turn T alone, or highRH alone, into a water dose or soil state.
        blocks.append('Không nên tăng lượng tưới chỉ vì nhìn nhiệt độ: nhu cầu mất nước còn phụ thuộc '+
            'độ ẩm không khí, gió và năng lượng bức xạ; nước mưa cũng cần được tính đến. '+
            '[Căn cứ cân bằng nước]('+sources[references['water_balance']['source_id']]['url']+').')
        applied.append('JOINT_WEATHER_NOT_TEMPERATURE_ONLY_WATERING')
    care=references.get('new_transplant_heat_care')
    if care and 'TRANSPLANTING' in works and packet['layer2']['crop'] in care['crops']:
        blocks.append(care['display']+' [Hướng dẫn khuyến nông]('+sources[care['source_id']]['url']+').')
        applied.append('POST_TRANSPLANT_HEAT_CARE_CONDITIONAL_NOT_OBSERVED_STRESS')
    if spray and relation['radiation']:
        sw=[r for r in relation['radiation'] if r['metric']=='NET_SHORTWAVE_RADIATION']
        if sw:
            peak=max(sw,key=lambda r:Decimal(r['mean_net_w_m2']))
            a,b=(_time(peak[k]).astimezone(zone).strftime('%H:%M') for k in ('start','end'))
            radiation_source=next(d['sources']['radiation_ecmwf']['url'] for d in packet['layer1']['descriptions']
                if d['metric']=='NET_SHORTWAVE_RADIATION')
            blocks.append('Trong các khung đang xét, '+a+'–'+b+' có năng lượng bức xạ sóng ngắn thuần '+
                'trung bình cao nhất ('+_display(peak['mean_net_w_m2'])+' W/m²). '+
                'Đây là so sánh năng lượng giữa các khung, không phải kết luận nắng gắt suốt khung. '+
                '[Ý nghĩa đại lượng]('+radiation_source+').')
            applied.append('NET_RADIATION_NOT_PEAK_SUN')
    if blocks:
        paragraph='**Nhận xét cho công việc**\n\n'+'\n\n'.join(blocks)
        marker='**Đối chiếu môi trường với tài liệu cây**'
        main=main.replace(marker,paragraph+'\n\n'+marker,1) if marker in main else main+'\n\n'+paragraph
    return main,dict(applied=applied,reference_sha256=digest(references),permission_inferred=False,
        hourly_forecast_invented=False,independent_quality_judgement=False)


def compile_source_bound_claims(prepared, plan, *, display_translations=None):
    """Publishable exact spans of the selected protocol, not semantic gold.

    Clock/context citations cannot license new agronomic assertions. Preserve
    governing conditions and exclude incomplete recipes/other-work fragments.
    Independent reference protocols are deliberately not promoted to actions.
    """
    from .reference_rag import digest
    from .work_conclusion import _focused_fragments
    decision=build_work_decision(prepared,plan)
    if decision.get('source_only_unchanged'):return []
    result=[]
    for section in decision['sections']:
        spans=[]
        for path in section['source_paths']:
            if path['role']!='SELECTED_ACTION_PROTOCOL':continue
            claim=plan['claims'][path['source_id']];card=claim['source_card']
            text=path['source_statement']
            if card['quote']!=text or digest(text)!=card['quote_sha256']:
                raise ValueError('SOURCE_BOUND_CLAIM_QUOTE_CHANGED')
            for fragment in _focused_fragments(text,section['operation']['work']):
                if fragment['role'] not in {'SOURCE_WORK_INFORMATION','CONDITIONAL_SOURCE_INFORMATION'}:continue
                if text[fragment['start']:fragment['end']]!=fragment['text']:
                    raise ValueError('SOURCE_BOUND_CLAIM_OFFSETS_CHANGED')
                spans.append(dict(source_id=path['source_id'],citation=path['citation'],
                    start=fragment['start'],end=fragment['end'],text=fragment['text'],
                    quote_sha256=card['quote_sha256'],role=fragment['role']))
        merged=[]
        for span in spans:
            prior=merged[-1] if merged else None
            source=plan['claims'][span['source_id']]['source_statement']
            if (prior and prior['source_id']==span['source_id'] and
                    not source[prior['end']:span['start']].strip(' ,;.\r\n\t')):
                prior['end']=span['end'];prior['text']=source[prior['start']:span['end']]
            else:merged.append(dict(span))
        spans=merged
        if display_translations is not None:
            if (display_translations.get('schema')!='source_span_display_translations_v1'
                    or display_translations.get('serving_enabled') is not False):
                raise ValueError('SOURCE_DISPLAY_TRANSLATION_CONTRACT_CHANGED')
            for span in spans:
                claim=plan['claims'][span['source_id']]
                matches=[r for r in display_translations['records'] if
                    r['source_statement_sha256']==span['quote_sha256'] and
                    (r['start'],r['end'])==(span['start'],span['end'])]
                if len(matches)>1:raise ValueError('AMBIGUOUS_SOURCE_DISPLAY_TRANSLATION')
                if matches:
                    r=matches[0]
                    if (r['source_url']!=claim['source_card']['source_url'] or r['source_text']!=span['text']
                            or r.get('review',{}).get('status')!='AUTHOR_TRANSLATION_REVIEW_NOT_EXPERT_GOLD'
                            or not r.get('display_text_vi')):
                        raise ValueError('SOURCE_DISPLAY_TRANSLATION_BINDING_CHANGED')
                    span.update(display_text=r['display_text_vi'],translation_id=r['translation_id'],
                                translation_review=deepcopy(r['review']))
        if spans:
            record=dict(operation_id=section['operation']['operation_id'],spans=spans,
                owner='SERVER_EXACT_SELECTED_SOURCE_SPANS',action_authorized=False,
                scope='EXTRACTIVE_SOURCE_IDENTITY_NOT_INDEPENDENT_AGRONOMIC_ENTAILMENT')
            record['claim_sha256']=digest(record);result.append(record)
    return result


def compile_decision_followup(prepared, plan):
    """Ask for one decision-changing datum, never an unbound model question."""
    from .reference_rag import digest
    decision=build_work_decision(prepared,plan)
    if decision.get('source_only_unchanged'):return None
    questions={
        'product_label_and_harvest_interval':(0,'Bạn định dùng thuốc tên gì, và thời gian cách ly ghi trên nhãn là bao nhiêu ngày?'),
        'first_topdress_date':(1,'Bạn đã bón thúc lần thứ nhất vào ngày nào?'),
        'feeding_history':(2,'Cây đã được bón thúc lần nào chưa; nếu có, lần đó vào ngày nào?'),
        'observed_true_leaves':(3,'Cây hiện có bao nhiêu lá thật (không tính lá mầm)?'),
        'healthy_roots_required':(4,'Bộ rễ cây con hiện có phát triển khỏe không?'),
        'pests_absent_required':(5,'Cây con hiện có dấu hiệu sâu bệnh không?'),
        'balanced_growth_required':(6,'Cây con hiện có phát triển cân đối không?')}
    candidates=[]
    for section in decision['sections']:
        for dep in section['decision_changing_dependencies']:
            if not dep.get('changes_decision') or dep['key'] not in questions:continue
            # A recorded observation still requires checking, but is not missing.
            if dep['key']=='observed_true_leaves' and dep.get('observed') is not None:continue
            priority,question=questions[dep['key']]
            candidates.append((priority,section['operation']['operation_id'],dep,question))
    if not candidates:return None
    _,oid,dep,question=min(candidates,key=lambda x:(x[0],x[1]))
    record=dict(operation_id=oid,dependency_key=dep['key'],question=question,
        source_ids=dep.get('source_ids') or [dep['source_id']],
        owner='SERVER_TYPED_DECISION_DEPENDENCY',other_dependencies_resolved=False)
    record['followup_sha256']=digest(record)
    return record


def compile_work_recommendations(prepared, plan, *, sowing_preparation=False):
    """Join reviewed Weather/source effects into conditional advice, opt-in.

    The join is by reviewed predicate and operation, never question/case ID.
    No dry clock, irrigation quantity, spray interval or joint sequence is
    selected here. Unknown observations and mandatory constraints stay intact.
    """
    import hashlib
    import re
    from .reference_rag import digest
    from .work_conclusion import _focused_fragments

    decision=build_work_decision(prepared,plan)
    if decision.get('source_only_unchanged'):return []
    effects={'PREPARE_DRAINAGE':{'DRAINAGE'},'AVOID_EXCESS_IRRIGATION':{'IRRIGATION'},
             'AVOID_RAIN_NEAR_APPLICATION':{'SPRAY'},'PRODUCT_PHI_REQUIRED':{'SPRAY'}}
    if sowing_preparation:effects['WATERLOGGING_SUSCEPTIBILITY']={'SOWING'}
    conclusions={c['operation_id']:c for c in plan['work_conclusions']}
    result=[]
    for section in decision['sections']:
        op=section['operation'];c=conclusions[op['operation_id']];weather=section['weather']
        permitted=c['verdict']=='CONDITIONAL_WORK_OPTION' or (sowing_preparation and
            op['work']=='SOWING' and c['verdict']=='RISK_INFORMATION_NOT_WORK_PERMISSION')
        if not weather or not permitted:continue
        rules={}
        for rule in weather['source_rules']:
            if rule['predicate'] not in effects:continue
            claim=plan['claims'].get(rule['source_id'],{})
            text=claim.get('source_statement','')
            if (op['work'] not in effects[rule['predicate']] or
                    claim.get('kind')!='SOURCE_CONDITIONAL_REFERENCE' or
                    hashlib.sha256(text.encode()).hexdigest()!=rule['source_statement_sha256'] or
                    rule['premise_quote'] not in text):
                raise ValueError('WORK_RECOMMENDATION_SOURCE_SCOPE_CHANGED')
            if rule['predicate']=='PRODUCT_PHI_REQUIRED' and op.get('material')!='pesticide':
                raise ValueError('WORK_RECOMMENDATION_PHI_MATERIAL_CHANGED')
            if rule['predicate']=='AVOID_RAIN_NEAR_APPLICATION' and op.get('material') not in {'pesticide','foliar_fertilizer'}:
                raise ValueError('WORK_RECOMMENDATION_APPLICATION_MATERIAL_CHANGED')
            allowed_sources=c['primary_source_ids']+c['mandatory_constraint_ids']
            if sowing_preparation and op['work']=='SOWING':allowed_sources+=c['information_source_ids']
            if rule['source_id'] not in allowed_sources:continue
            rules[rule['predicate']]=rule
        rainy=weather['rain']['positive_periods']>0
        action=None;basis=[];methods=[]
        if rainy and 'PREPARE_DRAINAGE' in rules:
            basis=[rules['PREPARE_DRAINAGE']]
            action='Bạn nên chuẩn bị hệ thống mương rãnh cấp, thoát nước để chủ động tiêu nước khi mưa đến.'
        elif rainy and 'AVOID_EXCESS_IRRIGATION' in rules:
            basis=[rules['AVOID_EXCESS_IRRIGATION']]
            action='Khi tưới bổ sung, cần tính đến phần mưa dự báo trong các khoảng trên để tránh tưới quá nhiều; không coi lượng mưa dự báo là xác nhận cây đã nhận đủ nước.'
            for item in section['source_completion']:
                if item['predicate']!='IRRIGATION_DAY_PERIOD_INFORMATION':continue
                for fragment in _focused_fragments(item['quote'],'IRRIGATION'):
                    if fragment['role']!='SOURCE_WORK_INFORMATION':continue
                    for sentence in re.split(r'(?<=[.!?])\s+',fragment['text']):
                        if re.search(r'buổi sáng|buổi chiều',sentence,re.I):
                            methods.append(dict(text=sentence,source_id=item['evidence_id'],citation=item['citation']))
        elif rainy and 'AVOID_RAIN_NEAR_APPLICATION' in rules:
            basis=[rules['AVOID_RAIN_NEAR_APPLICATION']]
            action='Với mưa dự báo trong các khoảng trên, bạn nên tránh phun lúc trời sắp mưa; chỉ cân nhắc phun khi đáp ứng điều kiện thời tiết và hướng dẫn sử dụng của loại vật tư.'
            for sentence in re.split(r'(?<=[.!?])\s+',plan['claims'][basis[0]['source_id']]['source_statement']):
                if re.search(r'sáng sớm|chiều mát',sentence,re.I):
                    methods.append(dict(text=sentence,source_id=basis[0]['source_id'],citation=basis[0]['citation']))
        elif rainy and 'WATERLOGGING_SUSCEPTIBILITY' in rules:
            basis=[rules['WATERLOGGING_SUSCEPTIBILITY']]
            action=('Với các khoảng có mưa dự báo, khi chuẩn bị gieo bạn nên chú ý bố trí đường thoát nước '
                'theo hướng dẫn cho cây chịu úng kém. Đây là biện pháp chuẩn bị, không phải kết luận ruộng sẽ bị úng.')
        calendar_known=any(x['kind']=='REPORTED_CALENDAR_NOT_PHI' for x in c['checked_facts'])
        if calendar_known and 'PRODUCT_PHI_REQUIRED' in rules:
            phi=rules['PRODUCT_PHI_REQUIRED'];basis=[phi,*basis]
            action=('Trước khi quyết định phun, cần đối chiếu thời gian cách ly trên nhãn thuốc với ngày thu hoạch đã ghi nhận.'+
                (' '+action if action else ''))
        if not action:continue
        refs=list(dict.fromkeys(r['source_id'] for r in basis))
        recommendation=dict(operation_id=op['operation_id'],work=op['work'],material=op.get('material'),
            proposal=action,source_ids=refs,source_rule_ids=[r['rule_id'] for r in basis],
            predicates=[r['predicate'] for r in basis],method_information=methods,
            source_weather_conditions=[dict(source_id=r['source_id'],citation=r['citation'],predicate=r['predicate'],text=r['premise_quote']) for r in basis],
            weather_fact_ids=section['known_weather_fact_ids'],weather_assessment_sha256=weather['assessment_sha256'],
            mandatory_constraint_ids=c['mandatory_constraint_ids'],
            unresolved_dependencies=section['decision_changing_dependencies'],
            follow_up_needed=bool(section['decision_changing_dependencies']),
            replaces_model_source_explanation=True,owner='SERVER_REVIEWED_SOURCE_WEATHER_JOIN',
            candidate_id=c['candidate_id'],alternative_selected=False,action_authorized=False,
            relation_permission='INDIVIDUAL_CONDITIONAL_ADVICE_NOT_JOINT_SEQUENCE_OR_BEST_DATE')
        recommendation['recommendation_sha256']=digest(recommendation);result.append(recommendation)
    return result


def build_work_decision(prepared, plan):
    from .reference_rag import digest
    from .work_conclusion import _context, _object, _age_check, _compatible, _question_contract

    if plan.get('source_only_unchanged'):
        return dict(version=VERSION,source_only_unchanged=True,serving_changed=False)
    if (digest({k:v for k,v in plan.items() if k!='plan_sha256'})!=plan['plan_sha256'] or
            digest(prepared['context'])!=plan['ledger_sha256'] or
            digest(prepared['sources'])!=plan['sources_sha256']):
        raise ValueError('WORK_DECISION_INPUT_CHANGED')
    context=_context(prepared)
    entries={e['id']:e for e in prepared['context']['evidence']}
    requested=next(o for o in plan['options'] if o['requested'])
    conclusions={c['operation_id']:c for c in plan['work_conclusions']}
    assessments={a['operation_id']:a for a in plan.get('work_weather_assessments',[])}
    sections=[]
    for operation in plan['operations']:
        oid=operation['operation_id'];conclusion=conclusions[oid]
        rel=requested['relations'][oid]
        ids=list(dict.fromkeys(conclusion['primary_source_ids']+
            rel.get('source_window_information_ids',[])+conclusion['information_source_ids']))
        paths=[]
        for id in ids:
            claim=plan['claims'][id]
            if claim['kind']!='SOURCE_CONDITIONAL_REFERENCE' or not _compatible(claim,context):continue
            trigger=_object(claim.get('trigger'))
            unknown=[]
            if trigger.get('event')=='after_first_topdress':
                unknown.append(dict(key='first_topdress_date',reason='EVENT_ORIGIN_NOT_DAYS_AFTER_SOWING',
                    source_id=id,changes_decision=True))
            elif trigger.get('previous_fertilization_required'):
                unknown.append(dict(key='feeding_history',reason='SOURCE_REQUIRES_PREVIOUS_FEEDING_CONTEXT',
                    source_id=id,changes_decision=True))
            if trigger.get('true_leaf_count'):
                observed=context.get('observed_true_leaves')
                unknown.append(dict(key='observed_true_leaves',source_id=id,changes_decision=True,
                    reason='AGE_IS_NOT_LEAF_COUNT',observed=observed,
                    source_requirement=trigger['true_leaf_count'],
                    status='UNKNOWN' if observed is None else 'OBSERVATION_REQUIRES_SOURCE_CHECK'))
            for name in ('healthy_roots_required','pests_absent_required','balanced_growth_required'):
                if trigger.get(name):unknown.append(dict(key=name,source_id=id,changes_decision=True,
                    reason='SOURCE_OBSERVATION_NOT_ESTABLISHED_BY_AGE'))
            paths.append(dict(source_id=id,source_statement=claim['source_statement'],
                citation=claim['source_card'].get('citation'),
                role='SELECTED_ACTION_PROTOCOL' if id in conclusion['primary_source_ids'] else 'INDEPENDENT_INFORMATION_ONLY',
                age_relation=_age_check(claim,requested,context),trigger=deepcopy(trigger),
                age_start_days=requested['age_start_days'],age_end_days=requested['age_end_days'],
                conditions=deepcopy(claim.get('conditions',[])),restrictions=deepcopy(claim.get('restrictions',[])),
                unknowns=unknown,can_authorize_work=False))
        primary=[p for p in paths if p['role']=='SELECTED_ACTION_PROTOCOL']
        dependencies=[u for p in primary for u in p['unknowns']]
        # A single first-topdress date resolves the event clock; a generic
        # "feeding history" request must not replace that exact origin.
        assessment=assessments.get(oid)
        if assessment and digest({k:v for k,v in assessment.items() if k!='assessment_sha256'})!=assessment['assessment_sha256']:
            raise ValueError('WORK_DECISION_WEATHER_CHANGED')
        rules=deepcopy(assessment['source_rules']) if assessment else []
        completion=[a for a in plan.get('source_completion_assessments',[]) if a['operation_id']==oid]
        predicates={r['predicate'] for r in rules}|{a['predicate'] for a in completion}
        if 'PRODUCT_PHI_REQUIRED' in predicates:
            dependencies.insert(0,dict(key='product_label_and_harvest_interval',
                reason='WEATHER_CANNOT_REPLACE_PRODUCT_PHI',changes_decision=True,
                source_ids=[r['source_id'] for r in rules if r['predicate']=='PRODUCT_PHI_REQUIRED']))
        if conclusion['verdict']=='CLARIFY_MATERIAL':
            stance='CLARIFY_SPRAY_MATERIAL'
        elif not primary:
            stance='SOURCE_SUPPORTED_INFORMATION_AND_PREPARATION' if paths or rules else 'SPECIFIC_METHOD_SOURCE_GAP'
        elif dependencies:
            stance='CHECK_ACTION_CHANGING_CONDITION_THEN_CONSIDER'
        elif 'PREPARE_DRAINAGE' in predicates:
            stance='PREPARE_USING_SOURCE_METHOD'
        else:
            stance='CONSIDER_WITH_SOURCE_CONDITIONS'
        candidate_checks=[]
        for option in plan['options']:
            clock_id=option['clock_id'];entry=entries[clock_id];claim=plan['claims'][clock_id]
            if entry['text']!=claim['text']:raise ValueError('WORK_DECISION_CANDIDATE_TEXT_CHANGED')
            proof=entry.get('checked_proof',{})
            if proof and (proof.get('candidate_id')!=option['candidate_id'] or
                    any(proof.get(k)!=option[k] for k in ('age_start_days','age_end_days'))):
                raise ValueError('WORK_DECISION_CANDIDATE_AGE_CHANGED')
            candidate_checks.append(dict(candidate_id=option['candidate_id'],clock_id=clock_id,
                checked_statement=entry['text'],requested=option['requested'],
                age_start_days=option['age_start_days'],age_end_days=option['age_end_days'],
                age_relations={p['source_id']:_age_check(plan['claims'][p['source_id']],option,context) for p in paths},
                exact_rain_total=proof.get('exact_rain_total'),
                conditions_verified=False,can_authorize_work=False))
        # Do not rank unlike totals or silently move to an age-matched option.
        # A future candidate still needs its protocol, mandatory constraints,
        # Weather and real observations checked before it is recommended.
        sections.append(dict(operation=deepcopy(operation),stance=stance,source_paths=paths,
            question_contract=_question_contract(prepared['context']['question'],operation['work']),
            decision_changing_dependencies=dependencies,
            known_weather_fact_ids=conclusion['weather_fact_ids'],
            weather=deepcopy(assessment),source_completion=deepcopy(completion),
            mandatory_constraint_ids=conclusion['mandatory_constraint_ids'],
            candidate_checks=candidate_checks,recommended_alternative_id=None,
            no_automatic_lower_rain_or_age_only_rescheduling=True,
            required_answer=dict(answer_requested_work_first=True,
                connect_weather_and_applicable_source=True,
                state_before_within_after_only_for_comparable_origins=True,
                provide_supported_method_information_even_if_condition_unknown=True,
                ask_only_one_high_impact_followup=True,soil_input_required=False),
            action_authorized=False))
    relation=plan['relation']
    cross_work=dict(kind=relation,operation_ids=[s['operation']['operation_id'] for s in sections],
        separate_instructions_prove_joint_compatibility=False,
        verified_joint_instruction_ids=[],preferred_operation_id=None,
        must_answer_relationship=relation in {'JOINT','ALTERNATIVES'},
        unresolved=('JOINT_SEQUENCE_OR_MATERIAL_AFTERCARE_NOT_ESTABLISHED' if relation=='JOINT' else
            'ALTERNATIVE_PRIORITY_REQUIRES_COMPARABLE_SOURCE_WEATHER_PREMISE' if relation=='ALTERNATIVES' else None))
    result=dict(version=VERSION,parent_plan_sha256=plan['plan_sha256'],
        prepared_context_sha256=plan['ledger_sha256'],requested_option_id=requested['candidate_id'],
        sections=sections,cross_work=cross_work,serving_changed=False,action_authorized=False,
        purpose='DECISION_OBLIGATIONS_BEFORE_PROSE_NOT_EXPERT_AGRONOMIC_GOLD')
    result['decision_sha256']=digest(result)
    return result


DECISION_EXPRESSION_POLICY = '''
checked_work_decision là phương án/điều kiện đã kiểm trước diễn đạt.
Đừng trả lời bằng câu rỗng "nếu đến lịch thì làm" rồi để người đọc tự ghép.
Nêu việc có thể cân nhắc và điều kiện THỰC SỰ làm đổi lựa chọn ngay proposal;
nếu cần nhật ký thúc1 thì nói đúng mốc đó, không đòi đo đất hoặc hỏi mọi thông tin.
source_paths có SELECTED_ACTION_PROTOCOL và INDEPENDENT_INFORMATION_ONLY:
không biến lịch của nguồn riêng thành quy trình đang áp dụng. Không suy tuổi ra lá.
Khi tuổi còn trước mốc nguồn, đừng nói đang trong giai đoạn bón tốt.
PRODUCT_PHI_REQUIRED phải quyết trước khi khuyên phun gần thu; Weather không thay PHI.
JOINT phải trả lời cả quan hệ giữa các việc; hai hướng dẫn riêng không chứng minh
có thể làm liền nhau. ALTERNATIVES phải nói rõ điều chọn được/chưa chọn được và vì sao.
Không bịa thứ tự, giờ chờ, giờ tạnh, liều hoặc tự chọn candidate chỉ vì ít mưa.
Không đưa cách pha/trộn từ fragment UNAVAILABLE_TABLE_RECIPE_NOT_ACTION;
thiếu bảng liều không phải một công thức có thể khuyên người trồng thực hiện.
Đầu ra là tư vấn có điều kiện và thông tin có ích, không phải lệnh tự động.
Vẫn giữ hợp đồng nguồn/Weather của packet: source_prose_ids là các ID được phép
cho lời nguồn. Candidate clocks, Weather, tuổi và các nguồn thông tin khác do server
xuất sau; không chép chúng thành khẳng định hoặc cite ID ngoài allowed IDs.
Không nói với người trồng về compiler, packet, validator, quyền cấp phép hay server.
'''
