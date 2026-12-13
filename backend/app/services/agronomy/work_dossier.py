"""Source-bound work context and finite temporal alternatives for reference review.

This module calculates and exposes evidence; it does not publish agronomic rules,
approve application rates, or replace the maintained Decision Engine. The same
typed source-window checks apply across work types and candidate dates.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta
from math import isfinite
from pathlib import Path
from zoneinfo import ZoneInfo

from app.services.agronomy.lifecycle import _eligible_record, resolve_lifecycle
from app.services.agronomy.planning import _hourly_period, _mos_summary, _window


VERSION = "source_bound_work_dossier_v2"
LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")
TASKS = {
    "WATER": {"WATERING", "WATERING_CHECK"},
    "FERTILIZATION": {"FERTILIZATION"},
    "SPRAY": {"IPM", "PEST_DISEASE_MONITORING"},
    "PEST": {"IPM", "PEST_DISEASE_MONITORING"},
    "PLANTING": {"SOWING", "PLANTING", "TRANSPLANTING"},
    "SOWING": {"SOWING", "PLANTING", "TRANSPLANTING"},
    "HARVEST": {"HARVEST"},
    "RAIN": {"RAIN_PROTECTION", "DRAINAGE"},
    "WIND": {"WIND_PROTECTION", "NET_PROTECTION"},
    "HEAT": {"SHADING", "WATERING_CHECK"},
    "CARE": {"SOWING", "PLANTING", "TRANSPLANTING", "THINNING"},
}
# Metadata vocabulary, not case-by-case farmer-question rules. A relative event
# never becomes a crop age or proof that the event already happened.
AFTER_EVENTS = {
    'after_sowing': {'CARE', 'PLANTING', 'SOWING'},
    'after_transplanting': {'CARE', 'PLANTING'},
    'after_fertilization': {'FERTILIZATION'},
    'after_spraying': {'SPRAY'},
}
PROVENANCE = ("fact_id", "evidence_id", "source_id", "source_version_id", "source_url",
              "source_title", "locator", "content_hash", "rights_status", "review_status")

# Index vocabulary, not instructions or source-to-source compatibility rules.
WORK_FAMILIES = {
    'WATER': {'WATERING', 'WATERING_CHECK', 'DRAINAGE', 'FLOOD_RECOVERY'},
    'FERTILIZER': {'FERTILIZATION'},
    'PEST': {'IPM', 'PEST_DISEASE_MONITORING'},
    'HARVEST': {'HARVEST', 'POST_HARVEST', 'REGROWTH_CARE'},
    'ESTABLISHMENT': {'SOWING', 'PLANTING', 'TRANSPLANTING', 'THINNING'},
}
FAMILY_TASKS = {
    'WATER': {'WATER', 'RAIN'}, 'FERTILIZER': {'FERTILIZATION'},
    'PEST': {'PEST', 'SPRAY'}, 'HARVEST': {'HARVEST'},
    'ESTABLISHMENT': {'CARE', 'SOWING', 'PLANTING'},
}
EVIDENCE_ROLES = ('GUIDANCE', 'PRECONDITIONS', 'AGE_ANCHOR', 'EVENT_RELATION',
                  'FIELD_READINESS', 'AFTERCARE', 'APPLICATION_METHOD')

# Operation vocabulary, independent of question wording. An IPM record does
# not establish pesticide application instructions; sowing is not transplanting.
WORK_OPERATIONS = {
    'WATERING': 'IRRIGATION', 'WATERING_CHECK': 'IRRIGATION', 'IRRIGATION': 'IRRIGATION',
    'DRAINAGE': 'DRAINAGE', 'FLOOD_RECOVERY': 'FLOOD_RECOVERY',
    'FERTILIZATION': 'FERTILIZATION', 'IPM': 'PEST_MONITORING',
    'PEST_DISEASE_MONITORING': 'PEST_MONITORING',
    'SPRAYING': 'SPRAY_APPLICATION', 'SPRAY_APPLICATION': 'SPRAY_APPLICATION',
    'SOWING': 'SOWING', 'PLANTING': 'TRANSPLANTING', 'TRANSPLANTING': 'TRANSPLANTING',
    'TRANSPLANT_LEAF_CRITERION': 'TRANSPLANTING', 'THINNING': 'THINNING',
    'HARVEST': 'HARVEST', 'HARVEST_PRACTICE': 'HARVEST',
    'HARVEST_AGE': 'HARVEST_WINDOW', 'SHADING': 'SHADING', 'RAIN_PROTECTION': 'RAIN_PROTECTION',
    'HARVEST_WEATHER_HANDLING_REFERENCE': 'HARVEST',
    'POST_PLANTING_HARVEST_GUIDE_REFERENCE': 'HARVEST_WINDOW',
    'RAIN_DRAINAGE_CAUTION_REFERENCE': 'DRAINAGE',
}
OPERATION_WEATHER = {
    'IRRIGATION': {'RAINFALL','AIR_TEMPERATURE','AIR_RH','WIND_SPEED','NET_SHORTWAVE_RADIATION'},
    'COMPOUND_STAGE_IRRIGATION': {'RAINFALL','AIR_TEMPERATURE','AIR_RH','WIND_SPEED','NET_SHORTWAVE_RADIATION'},
    'SOWING_AFTERCARE': {'RAINFALL','AIR_TEMPERATURE','AIR_RH'},
    'DRAINAGE': {'RAINFALL'}, 'FLOOD_RECOVERY': {'RAINFALL'},
    'FERTILIZATION': {'RAINFALL','WIND_SPEED','AIR_TEMPERATURE'},
    'SPRAY_APPLICATION': {'RAINFALL','WIND_SPEED','AIR_TEMPERATURE','AIR_RH','NET_SHORTWAVE_RADIATION'},
    'PEST_MONITORING': {'RAINFALL','AIR_RH','AIR_TEMPERATURE'},
    'SOWING': {'RAINFALL','AIR_TEMPERATURE','AIR_RH','WIND_SPEED'},
    'TRANSPLANTING': {'RAINFALL','AIR_TEMPERATURE','AIR_RH','WIND_SPEED'},
    'THINNING': {'RAINFALL'}, 'HARVEST': {'RAINFALL','AIR_TEMPERATURE','WIND_SPEED'},
    'HARVEST_WINDOW': set(), 'SHADING': {'AIR_TEMPERATURE','NET_SHORTWAVE_RADIATION'},
    'RAIN_PROTECTION': {'RAINFALL','WIND_SPEED'},
}


def link_weather_work(request, context, weather_facts, *, comparisons=(), profiles=(), source_reviews=(), sources=(), source_claims=()):
    """G6.4 source/instruction links, with original conditions retained.

    Weather adjacency is contextual evidence, never proof that source conditions
    happened or that work is feasible. This is an offline planner input, not a
    source-free rule library or automatic answer publication.
    """
    import json
    from app.services.agronomy.weather_reference import digest, verify_comparison
    def obj(value):
        return json.loads(value) if isinstance(value,str) and value else value
    farm = json.loads(next(e['text'] for e in context['evidence'] if e['id']=='C'))
    if farm['crop'] != request.crop:
        raise ValueError('Work-link crop differs from frozen request')
    contract = context.get('work_answer_contract') or {}
    tasks, material = set(contract.get('requested_tasks',[])), contract.get('spray_kind')
    info_only = context['request_focus']=='AGRONOMIC_INFORMATION'
    for fact in weather_facts:
        if fact.get('fact_id')!=digest({k:v for k,v in fact.items() if k!='fact_id'}):
            raise ValueError('Weather work fact changed after binding')
    forecasts={(f.get('forecast_run_id'),f.get('forecast_sha256')) for f in weather_facts}
    if len(forecasts)>1:raise ValueError('Different Weather runs in one work link')
    wanted = set()
    for task,operations in {'WATER':{'IRRIGATION'},'RAIN':{'DRAINAGE','RAIN_PROTECTION'},
            'FERTILIZATION':{'FERTILIZATION'},'HARVEST':{'HARVEST','HARVEST_WINDOW'},
            'LIGHT':{'SHADING'},'PEST':{'PEST_MONITORING'},'SPRAY':{'SPRAY_APPLICATION'}}.items():
        if task in tasks:wanted.update(operations)
    if 'SPRAY' in tasks and material=='foliar_fertilizer':wanted.discard('FERTILIZATION')
    if 'CARE' in tasks or tasks & {'PLANTING','SOWING'}:
        wanted.add('SOWING' if farm.get('prospective_sowing_not_completed') else
            'TRANSPLANTING' if request.planting_method=='transplant' else 'ESTABLISHMENT_UNSPECIFIED')
    reviews={}
    for review in source_reviews:
        for fingerprint in review['source_body_sha256']:
            if fingerprint in reviews:raise ValueError('Duplicate work source review')
            reviews[fingerprint]=review
    profile_index={p['profile_id']:p for p in profiles}
    checked=[]
    for item in comparisons:
        packet=item['packet'];profile=profile_index[packet['reference_profile_id']]
        verify_comparison(packet,profile,packet['observation'],item['crop_context_at_observation'],tasks)
        if item['crop_context_at_observation']['crop'] != request.crop:
            raise ValueError('Comparison crop differs from work context')
        if not any(f.get('observation_id')==packet['observation']['observation_id'] and
            all(f.get(k)==v for k,v in packet['observation'].items()) for f in weather_facts):
            raise ValueError('Comparison observation missing from work Weather facts')
        checked.append(packet)
    if info_only:
        return dict(version='weather_work_links_v1',context_sha256=digest(context),
            requested_operations=[],links=[],groups={},comparison_packet_ids=[],
            source_only_unchanged=True,action_authorized=False,serving_changed=False)
    left,right=(datetime.fromisoformat(context[k]) for k in ('requested_start','requested_end'))
    clock=_aware(datetime.fromisoformat(farm['age_reference_time']))
    for fact in weather_facts:
        a,b=(_aware(datetime.fromisoformat(fact[k].replace('Z','+00:00'))) for k in ('interval_start','interval_end'))
        if (fact['statistic'] not in {'INSTANT','SUM'} or
                fact['statistic']=='INSTANT' and not left<=a==b<right or
                fact['statistic']=='SUM' and not (a<b and b>left and a<right)):
            raise ValueError('Weather work fact outside requested window')
    ages=(None,None) if farm.get('prospective_sowing_not_completed') else (
        _age(request,left,clock),_age(request,right-timedelta(microseconds=1),clock))
    links,refs=[],[]
    for entry in context['evidence']:
        if entry['kind']!='CONDITIONAL_SOURCE_REFERENCE':continue
        body=json.loads(entry['text']);fingerprint=digest(body)
        if body.get('crop_id') != request.crop:raise ValueError('Retrieved work source has different crop')
        trigger=obj(body.get('trigger_conditions_json')) or {}
        scope=obj(body.get('source_scope_json')) or {}
        event=trigger.get('event')
        practice=str(body.get('practice_type') or '').upper()
        age_fact=(body.get('condition_group')=='age_morphology' and
            str(body.get('variable') or '').startswith(('harvest_age','regrowth_harvest')))
        operation='HARVEST_WINDOW' if age_fact else WORK_OPERATIONS.get(practice,'UNMAPPED_SOURCE_CONTEXT')
        if event=='nursery_sowing':operation='SOWING'
        if event=='after_sowing':operation='SOWING_AFTERCARE'
        review=reviews.get(fingerprint)
        if review:
            if review['crop_id']!=request.crop or review['quote'] not in body.get('source_statement',''):
                raise ValueError('Work source review quote or crop changed')
        if review and review.get('operation'):
            if review['operation'] not in {'COMPOUND_STAGE_IRRIGATION','SHADING'}:
                raise ValueError('Unsupported reviewed work operation')
            operation=review['operation']
        role='CORE_REFERENCE' if operation in wanted else 'OTHER_OPERATION'
        if operation=='FERTILIZATION' and event=='after_first_topdress':
            role='EVENT_CONDITIONAL_INFORMATION'
        if operation=='FERTILIZATION' and trigger.get('true_leaf_count'):
            role='OBSERVATION_CONDITIONAL_INFORMATION'
        if operation=='FERTILIZATION' and event=='pre_harvest':
            role='PREHARVEST_RESTRICTION'
        if operation=='HARVEST_WINDOW' and tasks & {'FERTILIZATION','SPRAY','PEST'}:
            role='HARVEST_DEPENDENCY'
        if operation=='PEST_MONITORING' and 'SPRAY' in tasks:
            role='MONITORING_NOT_APPLICATION'
        if event in AFTER_EVENTS and set(AFTER_EVENTS[event]) & tasks:
            role='AFTERCARE_REFERENCE'
        if trigger.get('growth_condition') or operation=='COMPOUND_STAGE_IRRIGATION':
            role='PHASE_CONDITIONAL_INFORMATION'
        if trigger.get('flood_observed') or operation=='FLOOD_RECOVERY':
            role='CONTINGENCY_REQUIRES_OBSERVED_EVENT'
        if trigger.get('weather_hazard') in {'heavy_rain_forecast','rainy_season_context_only'}:
            role='WEATHER_CONDITIONAL_NOT_TRIGGERED_BY_ANY_RAIN'
        if operation=='SPRAY_APPLICATION' and (material in {None,'unspecified'} or trigger.get('material')!=material):
            role='APPLICATION_MATERIAL_UNCONFIRMED'
        if body.get('production_system') in {'upland','aquatic','hydroponic','greenhouse'} and body['production_system']!=request.production_system:
            role='DIFFERENT_PRODUCTION_SYSTEM'
        if trigger.get('planting_method') and request.planting_method and trigger['planting_method']!=request.planting_method:
            role='OTHER_PLANTING_METHOD'
        low=body.get('age_min_days',trigger.get('age_min_days',trigger.get('age_min')))
        high=body.get('age_max_days',trigger.get('age_max_days',trigger.get('age_max')))
        basis=body.get('age_basis') or trigger.get('age_basis')
        if basis=='DAT_TRANSPLANT':basis='DAT'
        if any(v is not None and (not _number(v) or v<0) for v in (low,high)) or low is not None and high is not None and low>high:
            raise ValueError('Invalid source age window in work link')
        citation=entry.get('citation')
        source=deepcopy(sources[citation-1]) if citation and 0<citation<=len(sources) else None
        if source is None:raise ValueError('Work source citation is not bound to saved source list')
        claims=[c for c in source_claims if c.get('source_id')==source['source_id'] and
            c.get('source_version_id')==source['document_id'] and source['chunk_id'] in c.get('fact_ids',[]) and
            c.get('crop_id')==request.crop]
        if not claims:raise ValueError('Work source citation has no matching saved canonical claim')
        ref=dict(fact_id=entry['id'],kind='HARVEST_REFERENCE' if operation=='HARVEST_WINDOW' else 'WORK_REFERENCE',
            practice_type=practice,age_basis=basis,age_min_days=low,age_max_days=high,pending_scope=[],
            triggers=deepcopy(trigger),source_conditions=obj(body.get('preconditions_json')) or [],
            contraindications=obj(body.get('restrictions_json')) or [],source_instruction=body.get('action'),
            source_stage_id=None,aftercare_status='SOURCE_LINKED' if scope.get('aftercare') else 'NOT_STRUCTURED_IN_SOURCE_RECORD',
            aftercare=deepcopy(scope.get('aftercare') or []))
        timing=_check(ref,request,*ages)
        if (low is not None or high is not None) and timing['status']!='WITHIN_SOURCE_WINDOW' and role=='CORE_REFERENCE':
            role='SOURCE_WINDOW_COMPARISON_ONLY'
        metrics=OPERATION_WEATHER.get(operation,set())
        associated=[f['fact_id'] for f in weather_facts if f['metric'] in metrics]
        packet_ids=[p['packet_sha256'] for p in checked if p['observation']['metric'] in metrics]
        links.append(dict(evidence_id=entry['id'],source_body_sha256=fingerprint,source_body=deepcopy(body),
            source=source,canonical_claim_bindings=deepcopy(claims),original_evidence=deepcopy(entry),operation=operation,role=role,
            timing=timing,source_event=event,source_conditions=ref['source_conditions'],
            restrictions=ref['contraindications'],aftercare=ref['aftercare'],aftercare_status=ref['aftercare_status'],
            weather_fact_ids=associated,comparison_packet_ids=packet_ids,
            relation='WEATHER_CONTEXT_FOR_SOURCE_REFERENCE_NOT_CAUSAL_TRIGGER',
            source_review=deepcopy(review),weather_does_not_verify_source_conditions=True,
            action_authorized=False))
        refs.append(ref)
    groups={role:[r['evidence_id'] for r in links if r['role']==role] for role in sorted({r['role'] for r in links})}
    event_context=resolve_work_context(request,refs,reference_time=clock,start=left,end=right)
    missing=[]
    if 'SPRAY' in tasks:
        if material in {None,'unspecified'}:missing.append('SPRAY_MATERIAL_OR_PURPOSE')
        if not any(r['operation']=='SPRAY_APPLICATION' and r['role']=='CORE_REFERENCE' for r in links):
            missing.append('MATERIAL_SPECIFIC_APPLICATION_GUIDANCE')
    if 'ESTABLISHMENT_UNSPECIFIED' in wanted:missing.append('SOWING_VERSUS_TRANSPLANTING_OPERATION')
    return dict(version='weather_work_links_v1',context_sha256=digest(context),requested_operations=sorted(wanted),
        material=material,links=links,groups=groups,weather_facts_sha256=digest(weather_facts),
        comparison_packet_ids=[p['packet_sha256'] for p in checked],event_context=event_context,
        missing_dependencies=missing,source_only_unchanged=False,soil_measurement_inputs_requested=[],
        conditions_verified_by_weather=False,chosen_candidate=None,action_authorized=False,serving_changed=False)


def plan_native_work_candidates(request, context, original_snapshot, donors, *, profiles=(),
        source_reviews=(), sources=(), source_claims=(), components=(), following_days=2):
    """G6.4: finite native alternatives with the same forecast and source clocks.

    The requested window is retained. Other windows are exploratory alternatives,
    never a recommendation or an inferred work/rainfast duration. Only equal-
    duration complete periods are compared; lower rain does not select a plan.
    """
    import json
    from decimal import Decimal
    from app.services.agronomy.weather_reference import (digest, _time, work_weather_facts,
        summarize_work_weather, select_reference_profiles, compare_reference)
    if type(following_days) is not int or not 0<=following_days<=2:
        raise ValueError('Native candidate exploration budget must be 0..2 days')
    original_hash=digest(context)
    if context['request_focus']=='AGRONOMIC_INFORMATION':
        return dict(version='native-work-candidates-v1',original_context_sha256=original_hash,
            options=[],rainfall_comparisons=[],source_only_unchanged=True,chosen_candidate=None,
            action_authorized=False,serving_changed=False)
    farm=json.loads(next(e['text'] for e in context['evidence'] if e['id']=='C'))
    clock=_time(farm['age_reference_time']);left,right=(_time(context[k]) for k in ('requested_start','requested_end'))
    if right<=left:raise ValueError('Candidate requested window must be positive')
    tasks=set(context['work_answer_contract']['requested_tasks'])
    def identity(snapshot):
        weather=snapshot['weather'];meta=snapshot['research_weather']['forecast_metadata']
        values=[weather.get(k) for k in ('forecast_run_id','model_version','grid_id','grid_latitude','grid_longitude','run_time','source')]
        values+=[meta.get(k) for k in ('forecast_sha256','issue_time','produced_at','available_at','served_cutoff','source_provenance')]
        if any(v is None for v in values):raise ValueError('Forecast identity metadata incomplete')
        if any(_time(meta[k])>clock for k in ('issue_time','produced_at','available_at','served_cutoff')):
            raise ValueError('Forecast not available at frozen request clock')
        ordered=[_time(meta[k]) for k in ('issue_time','produced_at','available_at','served_cutoff')]
        if ordered!=sorted(ordered) or _time(weather['run_time'])!=ordered[0]:
            raise ValueError('Inconsistent forecast issue/availability chronology')
        if (weather['grid_latitude'],weather['grid_longitude'])!=(request.latitude,request.longitude):
            raise ValueError('Forecast grid differs from request location')
        return digest(values)
    own_identity=identity(original_snapshot);eligible=[];rejected=[]
    def physical(row):
        # This flag describes the HTTP projection, not a forecast value.
        row=deepcopy(row)
        if 'quality_flags' in row:row['quality_flags'].pop('interval_fully_within_request',None)
        return row
    def covers_original(snapshot):
        lookup={(_time(r['valid_time']),r['target']):physical(r) for r in snapshot['weather']['values']}
        if len(lookup)!=len(snapshot['weather']['values']):
            raise ValueError('Duplicate native forecast values in donor')
        for r in original_snapshot['weather']['values']:
            if lookup.get((_time(r['valid_time']),r['target']))!=physical(r):
                raise ValueError('Donor omits or conflicts with original forecast value')
        derived={_time(r['valid_time']):r for r in snapshot['research_weather'].get('derived',{}).get('values',[])}
        if len(derived)!=len(snapshot['research_weather'].get('derived',{}).get('values',[])):
            raise ValueError('Duplicate derived forecast values in donor')
        for row in original_snapshot['research_weather'].get('derived',{}).get('values',[]):
            if derived.get(_time(row['valid_time']))!=row:
                raise ValueError('Donor derived value differs from original forecast')
    for snapshot in [original_snapshot,*donors]:
        try:
            if identity(snapshot)!=own_identity:raise ValueError('Different forecast/model/grid/cutoff binding')
            covers_original(snapshot)
            eligible.append(snapshot)
        except (KeyError,TypeError,ValueError) as exc:
            rejected.append(dict(snapshot_id=snapshot.get('snapshot_id'),reason=str(exc)))
    # No union of inconsistent projections. Choose a proved superset by coverage.
    if not eligible:raise ValueError('No consistent saved forecast projection')
    donor=max(eligible,key=lambda s:(len(s['weather']['values']),s.get('snapshot_id','')))
    long_outlook=right-left>timedelta(days=3)
    horizon=right if long_outlook else max(right,left+timedelta(days=following_days+1))
    facts,exclusions=work_weather_facts(donor['weather'],donor['research_weather'],min(left,clock).isoformat(),horizon.isoformat())
    rain=sorted([f for f in facts if f['metric']=='RAINFALL' and
        _time(f['interval_start'])>=max(left,clock) and _time(f['interval_end'])<=horizon],key=lambda f:_time(f['interval_start']))
    width=4 if long_outlook else 1
    windows=[(left,right,'REQUESTED_WINDOW')];used=set();dropped=[]
    for offset in range(0,len(rain),width):
        group=rain[offset:offset+width]
        if len(group)!=width or any(_time(a['interval_end'])!=_time(b['interval_start']) for a,b in zip(group,group[1:])):
            dropped += [f['fact_id'] for f in group];continue
        a,b=_time(group[0]['interval_start']),_time(group[-1]['interval_end'])
        if (a,b)!=(left,right):windows.append((a,b,'NATIVE_DAY_BLOCK' if long_outlook else 'NATIVE_INTERVAL_OPTION'))
        used.update(f['fact_id'] for f in group)
    if len(windows)>32:raise ValueError('Finite native candidate budget exceeded')
    catalog={f['fact_id']:f for f in facts};packets={};options=[]
    selected_profiles,profile_exclusions=select_reference_profiles(profiles,farm)
    for a,b,kind in windows:
        a,b=a.astimezone(LOCAL),b.astimezone(LOCAL)
        native,excluded=work_weather_facts(donor['weather'],donor['research_weather'],a.isoformat(),b.isoformat())
        catalog.update({f['fact_id']:f for f in native})
        prospective=bool(farm.get('prospective_sowing_not_completed'))
        ages=(None,None) if prospective else (_age(request,a,clock),_age(request,b-timedelta(microseconds=1),clock))
        candidate_farm={**deepcopy(farm),'age_at_requested_start':ages[0],'age_at_requested_end':ages[1]}
        # Never carry original W text/daily coverage notes onto a shifted date.
        candidate_context=dict(question=context['question'],request_focus=context['request_focus'],
            requested_start=a.isoformat(),requested_end=b.isoformat(),
            evidence=[{**deepcopy(e),'text':json.dumps(candidate_farm,ensure_ascii=False)} if e['id']=='C' else deepcopy(e)
                for e in context['evidence'] if e['id']=='C' or e['kind']=='CONDITIONAL_SOURCE_REFERENCE'],
            work_answer_contract={**deepcopy(context['work_answer_contract']),'requested_start':a.isoformat(),'requested_end':b.isoformat()})
        comparisons=[]
        for observation in native:
            if observation['metric'] not in {'AIR_TEMPERATURE','AIR_RH'}:continue
            at=_time(observation['valid_time']);age=None if prospective else _age(request,at,clock)
            at_context={**candidate_farm,'age_at_requested_start':age,'age_at_requested_end':age}
            # Facts add hash/window interpretation fields to a G6.3 observation.
            observation={k:v for k,v in observation.items() if k not in {'fact_id','interval_relation','interpretation'}}
            for profile in selected_profiles:
                if profile['quantity']!=observation['metric']:continue
                packet=compare_reference(profile,observation,at_context,tasks)
                item=dict(packet=packet,crop_context_at_observation=at_context)
                comparisons.append(item);packets[packet['packet_sha256']]=item
        linked=link_weather_work(request,candidate_context,native,comparisons=comparisons,profiles=profiles,
            source_reviews=source_reviews,sources=sources,source_claims=source_claims)
        supplemented=supplement_work_context(candidate_context,sources,components)
        summary=summarize_work_weather(native,a.isoformat(),b.isoformat())
        event=linked['event_context'];flags=[]
        if a<clock:flags.append('REQUEST_INCLUDES_TIME_BEFORE_REFERENCE_CLOCK')
        if event['days_to_reported_harvest_start'] is not None and event['days_to_reported_harvest_start']<=0 and tasks & {'SPRAY','FERTILIZATION'}:
            flags.append('ON_OR_AFTER_REPORTED_HARVEST_PLAN')
        timing={e['evidence_id']:e['timing']['status'] for e in linked['links']}
        mismatches=[k for k,v in timing.items() if v in {'BEFORE_SOURCE_WINDOW','AFTER_SOURCE_WINDOW','CROSSES_SOURCE_WINDOW'}]
        options.append(dict(candidate_id='option-'+str(len(options)+1),kind=kind,start=a.isoformat(),end=b.isoformat(),
            duration_hours=(b-a).total_seconds()/3600,age_start_days=ages[0],age_end_days=ages[1],age_basis=request.age_basis,
            hypothetical_sowing_origin=a.astimezone(LOCAL).date().isoformat() if prospective and kind!='REQUESTED_WINDOW' else None,
            hypothetical_age_at_sowing=0 if prospective and kind!='REQUESTED_WINDOW' else None,
            hypothetical_age_at_window_end=((b-timedelta(microseconds=1)).date()-a.date()).days if prospective and kind!='REQUESTED_WINDOW' else None,
            hypothetical_sowing_followup=[dict(fact_id=f['fact_id'],start=f['interval_start'],end=f['interval_end'],
                age_start_days=(_time(f['interval_start']).astimezone(LOCAL).date()-a.date()).days,
                age_end_days=((_time(f['interval_end'])-timedelta(microseconds=1)).astimezone(LOCAL).date()-a.date()).days,
                meaning='HYPOTHETICAL_AGE_IF_SOWN_ON_CANDIDATE_DATE_NOT_OBSERVED_STAGE')
                for f in rain if _time(f['interval_start'])>=a] if prospective and kind!='REQUESTED_WINDOW' else [],
            native_fact_ids=[f['fact_id'] for f in native],weather_summary=summary,
            comparison_packet_ids=linked['comparison_packet_ids'],timing_statuses=timing,source_mismatch_ids=mismatches,
            source_roles=linked['groups'],event_context=event,calendar_flags=flags,
            source_conditions=[dict(evidence_id=e['evidence_id'],source_body_sha256=e['source_body_sha256'],
                conditions=e['source_conditions'],restrictions=e['restrictions']) for e in linked['links']],
            overlay_components=[dict(component_id=s['component_id'],phase=s['phase'],conditions=s['conditions']) for s in supplemented['selected']],
            candidate_context_has_no_inherited_weather_text=True,
            outside_requested_window=a<left or b>right,weather_exclusions=excluded,
            application_conditions_verified=False,product_label_established=False,
            status='EXPLORATORY_SOURCE_CONDITIONAL_OPTION',action_authorized=False))
    rain_comparisons=[]
    for i,a in enumerate(options):
        for b in options[i+1:]:
            av=a['weather_summary']['rain']['exact_requested_total_mm'];bv=b['weather_summary']['rain']['exact_requested_total_mm']
            if av is None or bv is None or a['duration_hours']!=b['duration_hours']:continue
            delta=Decimal(av)-Decimal(bv)
            rain_comparisons.append(dict(a=a['candidate_id'],b=b['candidate_id'],difference_mm=str(delta),
                lower_rain_candidate=a['candidate_id'] if delta<0 else b['candidate_id'] if delta>0 else None,
                source_mismatch_ids_a=a['source_mismatch_ids'],source_mismatch_ids_b=b['source_mismatch_ids'],
                meaning='EQUAL_DURATION_RAIN_AMOUNT_ONLY_NOT_WORK_FEASIBILITY',action_authorized=False))
    if digest(context)!=original_hash:raise ValueError('Native planner changed original context')
    return dict(version='native-work-candidates-v1',original_context_sha256=original_hash,source_only_unchanged=False,
        donor_snapshot_id=donor.get('snapshot_id'),donor_binding=own_identity,rejected_donors=rejected,
        forecast_run_id=donor['weather']['forecast_run_id'],forecast_sha256=donor['research_weather']['forecast_metadata']['forecast_sha256'],
        horizon_end=horizon.isoformat(),exploration_following_days=following_days,long_outlook=long_outlook,
        forecast_rain_envelope_end=max((_time(f['interval_end']) for f in facts if f['metric']=='RAINFALL'),default=left).isoformat(),
        options=options,rainfall_comparisons=rain_comparisons,native_facts=list(catalog.values()),
        comparison_packets=list(packets.values()),profile_exclusions=profile_exclusions,
        native_adapter_exclusions=exclusions,uncombined_tail_rain_fact_ids=dropped,
        original_weather_text_never_shifted=True,chosen_candidate=None,automatic_optimization=False,
        forecast_skill=None,action_authorized=False,serving_changed=False)


def compile_work_components(source_texts, reviews):
    """Compile author-reviewed exact source spans; no automatic publication.

    General weather guidance and product labels are different evidence needs.
    A general vegetable source cannot create a crop-age threshold or PHI value.
    """
    import hashlib
    from app.services.agronomy.weather_reference import digest
    components=[];seen=set()
    for review in reviews:
        if review['review_id'] in seen:raise ValueError('Duplicate work component review')
        seen.add(review['review_id']);source=source_texts[review['source_key']]
        for text_key,hash_key in [('text','text_sha256'),('scope_text','scope_sha256')]:
            if hashlib.sha256(source[text_key].encode()).hexdigest()!=source[hash_key]:
                raise ValueError('Work component source text hash changed')
        quote=review['quote'];start=source['text'].find(quote)
        if start<0 or source['text'].count(quote)!=1 or review['scope_quote'] not in source['scope_text']:
            raise ValueError('Work component quote or scope proof changed')
        if review['phase'] not in {'WEATHER_SELECTION','LABEL_DEPENDENCY','AFTERCARE'}:
            raise ValueError('Unsupported work component phase')
        if (not review['no_product_label'] or not review['no_numeric_weather_threshold'] or
                not review['conditions'] or not review['crop_ids']):
            raise ValueError('Work component cannot promote product labels or invented thresholds')
        value=dict(review=deepcopy(review),source=deepcopy(source),
            source_span=dict(start=start,end=start+len(quote),text_sha256=source['text_sha256']),
            review_status='AUTHOR_REVIEWED_EXACT_SPAN_NOT_EXPERT_OR_CANONICAL_PUBLICATION',
            action_authorized=False,serving_eligible=False)
        value['component_id']='work-span-'+digest(value)[:24]
        components.append(value)
    return components


def supplement_work_context(context, sources, components):
    """Finite typed retrieval for missing work roles over a reviewed overlay.

    Offline only. Original context/source entries stay unchanged. New references
    retain their staging provenance; they are never fabricated canonical claims.
    Full source/conditions remain bound for later generation and citation checks.
    """
    import json
    from app.services.agronomy.weather_reference import digest
    result=deepcopy(context);source_list=deepcopy(sources);selected=[];excluded=[]
    farm=json.loads(next(e['text'] for e in context['evidence'] if e['id']=='C'))
    contract=deepcopy(context.get('work_answer_contract') or {})
    tasks=set(contract.get('requested_tasks',[]));material=contract.get('spray_kind')
    info_only=context['request_focus']=='AGRONOMIC_INFORMATION'
    if len(components)>32:raise ValueError('Finite work component budget exceeded')
    seen=set()
    for component in components:
        expected='work-span-'+digest({k:v for k,v in component.items() if k!='component_id'})[:24]
        if component['component_id']!=expected or expected in seen:
            raise ValueError('Work component binding changed or duplicated')
        seen.add(expected);review=component['review'];reasons=[]
        if info_only:reasons.append('SOURCE_ONLY_CONTROL_NO_ADDITION')
        if not tasks.intersection(review['tasks']):reasons.append('DIFFERENT_REQUESTED_WORK')
        if farm['crop'] not in review['crop_ids']:reasons.append('DIFFERENT_CROP')
        if 'SPRAY' in review['tasks'] and material!=review['material']:reasons.append('DIFFERENT_OR_UNSPECIFIED_SPRAY_MATERIAL')
        if review['production_system'] and farm.get('production_system')!=review['production_system']:
            reasons.append('DIFFERENT_OR_UNKNOWN_PRODUCTION_SYSTEM')
        if review['planting_method'] and farm.get('planting_method')!=review['planting_method']:
            reasons.append('DIFFERENT_OR_UNKNOWN_PLANTING_METHOD')
        if 'FERTILIZATION' in review['tasks'] and 'SPRAY' in tasks and material=='foliar_fertilizer':
            reasons.append('ROOT_FERTIGATION_IS_NOT_FOLIAR_APPLICATION')
        if reasons:
            excluded.append(dict(component_id=expected,reasons=reasons));continue
        source=component['source'];phase=review['phase']
        # Stable component IDs avoid pretending this new source is a row in the
        # old canonical snapshot. It is a separate, explicitly reviewed overlay.
        # A reviewed overlay may follow an earlier reviewed overlay. Existing
        # references are immutable; allocate after their largest G suffix.
        suffixes=[int(e['id'][1:]) for e in result['evidence']
                  if e['id'].startswith('G') and e['id'][1:].isdigit()]
        new_id='G'+str(max(suffixes,default=0)+1)
        if any(e['id']==new_id for e in result['evidence']):
            raise ValueError('Work supplement evidence ID already exists; do not append twice')
        source_list.append(dict(source_id='reviewed-source-'+source['raw_sha256'][:24],
            document_id='reviewed-version-'+source['raw_sha256'],chunk_id=expected,
            title=source['source_title'],source_url=source['source_url'],page_or_section=source['locator'],
            verification_status='AUTHOR_REVIEWED_SOURCE_SPAN_NOT_CANONICAL_PUBLICATION',
            advisory_tier='reference',rights_status=source['rights_status']))
        body=dict(crop_id=farm['crop'],growth_stage='GENERAL',production_system=review['production_system'],
            practice_type='SPRAY_WEATHER_GUIDANCE' if phase=='WEATHER_SELECTION' else
                'PRODUCT_LABEL_DEPENDENCY' if phase=='LABEL_DEPENDENCY' else 'AFTERCARE',
            care_group='work_guidance',source_statement=review['quote'],action=review['summary_vi'],
            preconditions_json=json.dumps(review['conditions'],ensure_ascii=False),
            restrictions_json=json.dumps(['Không tự tạo ngưỡng, liều hoặc khẳng định chắc chắn phù hợp.'],ensure_ascii=False),
            trigger_conditions_json=json.dumps(dict(material=review['material'],phase=phase,
                reasoning_predicate=review.get('reasoning_predicate'),
                application_method_required='FERTIGATION_IN_THIS_SOURCE_PROTOCOL' if review['material']=='fertigation' else None),ensure_ascii=False),
            source_scope_json=json.dumps(dict(scope_kind=review['scope_kind'],source_crop_scope=review['crop_ids'],
                operation_tasks=review['tasks'],not_age_specific=True,not_product_label=True,
                provenance='EXACT_SPAN_REVIEW_OVERLAY_NOT_CANONICAL_PROMOTION'),ensure_ascii=False),
            component_id=expected,source_span=component['source_span'],source_raw_sha256=source['raw_sha256'],
            source_url=source['source_url'],source_locator=source['locator'],rights_status=source['rights_status'])
        role='WORK_DEPENDENCY' if phase=='LABEL_DEPENDENCY' else 'AFTERCARE_REFERENCE' if phase=='AFTERCARE' else 'DIRECT_WORK_REFERENCE'
        entry=dict(id=new_id,kind='CONDITIONAL_SOURCE_REFERENCE',text=json.dumps(body,ensure_ascii=False),citation=len(source_list),
            answer_use=dict(role=role,related_tasks=[] if phase=='LABEL_DEPENDENCY' else sorted(tasks.intersection(review['tasks'])),
                dependency_for_tasks=sorted(tasks.intersection(review['tasks'])) if phase=='LABEL_DEPENDENCY' else [],
                measurement_use='GENERAL_GUIDANCE_NO_NUMERIC_THRESHOLD',reported_unit=None))
        result['evidence'].append(entry)
        for task in tasks.intersection(review['tasks']):
            per_task=contract.setdefault('task_evidence',{}).setdefault(task,dict(primary_evidence_ids=[],dependency_evidence_ids=[]))
            bucket='dependency_evidence_ids' if phase=='LABEL_DEPENDENCY' else 'primary_evidence_ids'
            per_task[bucket].append(new_id)
            contract.setdefault(bucket,[]).append(new_id)
        selected.append(dict(evidence_id=new_id,component_id=expected,phase=phase,
            conditional_application_method=review['material']=='fertigation',
            general_guidance_not_application_approval=True,source=deepcopy(source),conditions=deepcopy(review['conditions'])))
    if selected:
        contract['source_component_overlay_version']='work-source-span-overlay-v1'
        result['work_answer_contract']=contract
    return dict(context=result,sources=source_list,selected=selected,excluded=excluded,
        original_context_sha256=digest(context),augmented_context_sha256=digest(result),
        source_only_unchanged=info_only and result==context and source_list==sources,
        product_label_coverage=False,numeric_weather_limits_added=False,serving_changed=False)


def build_work_evidence_map(records):
    """Index existing facts into five work families without promoting evidence.

    Every edge retains the original fact. A family link means discoverability,
    not an applicable action. Missing typed fields do not prove missing prose.
    Biological stages, Weather thresholds and cross-document joins are never
    inferred from work-age windows or matching keywords.
    """
    crops = ('cai_xanh', 'ngo', 'cai_cuc', 'rau_muong', 'xa_lach')
    nodes = ([dict(node_id='crop:'+c, kind='CROP', crop_id=c) for c in crops] +
             [dict(node_id='work:'+f, kind='WORK_FAMILY', family=f) for f in WORK_FAMILIES])
    edges, indexed, excluded, seen = [], [], [], set()
    for record in records:
        fid = record.get('fact_id')
        if not fid or fid in seen:
            raise ValueError('Missing or duplicate fact ID in work evidence map')
        seen.add(fid)
        payload = record.get('fact_payload') or {}
        practice = payload.get('structured_practice') or {}
        ptype = practice.get('practice_type')
        family = next((f for f, types in WORK_FAMILIES.items() if ptype in types), None)
        if record.get('record_kind') == 'HARVEST_WINDOW':family = 'HARVEST'
        if family is None:
            excluded.append(dict(fact_id=fid, crop_id=record.get('crop_id'), practice_type=ptype,
                reason='SUPPORTING_WEATHER_CONTEXT' if ptype in {'SHADING','RAIN_PROTECTION','WIND_PROTECTION','NET_PROTECTION'}
                       else 'CONTEXT_OR_UNMAPPED_RECORD_NOT_WORK_GUIDANCE'))
            continue
        if record.get('crop_id') not in crops or not _eligible_record(record, 'reference'):
            excluded.append(dict(fact_id=fid, reason='CROP_OR_REVIEW_NOT_ELIGIBLE'));continue
        required = ('evidence_id','source_id','source_version_id','source_url','locator','content_hash','source_excerpt')
        if not all(record.get(k) for k in required):
            excluded.append(dict(fact_id=fid, reason='MISSING_PROVENANCE'));continue
        observation = payload.get('normalized_observation') or {}
        triggers = practice.get('trigger_conditions') or {}
        roles = []
        if practice.get('recommended_action'):roles.append('GUIDANCE')
        if practice.get('preconditions') or practice.get('contraindications'):roles.append('PRECONDITIONS')
        if any(observation.get(k) is not None for k in ('age_min_days','age_max_days')) or any(
                triggers.get(k) is not None for k in ('age_min_days','age_max_days','age_min','age_max')):
            roles.append('AGE_ANCHOR')
        if triggers.get('event'):roles.append('EVENT_RELATION')
        if any(triggers.get(k) for k in ('field_readiness_required','seedling_quality_observation_required')):
            roles.append('FIELD_READINESS')
        if practice.get('aftercare'):roles.append('AFTERCARE')
        if practice.get('application_method'):roles.append('APPLICATION_METHOD')
        node = dict(node_id='fact:'+fid, kind='SOURCE_ASSERTION', fact_id=fid,
            crop_id=record['crop_id'], family=family, practice_type=ptype,
            roles=roles, record=deepcopy(record), applicability='NOT_ASSESSED', runtime_eligible=False)
        nodes.append(node);indexed.append(node)
        for origin, relation in (('crop:'+record['crop_id'],'HAS_SOURCE_ASSERTION'),
                                 ('work:'+family,'INDEXES_REFERENCE_CANDIDATE')):
            edges.append(dict(from_node=origin,to_node=node['node_id'],relation=relation,
                fact_id=fid,provenance={k:deepcopy(record.get(k)) for k in PROVENANCE},
                source_excerpt=record['source_excerpt'],applicability='NOT_ASSESSED',runtime_eligible=False))
    # Existing milestones/context can share the exact source span with a work
    # fact. This is a provenance link only, never a stage/action equivalence.
    unlinked = []
    span_keys = ('crop_id','evidence_id','source_id','source_version_id','content_hash','locator','source_excerpt')
    for record in records:
        if record.get('record_kind') not in {'MANAGEMENT_MILESTONE','CARE_ACTION','WEATHER_CARE_GUIDANCE'}:
            continue
        if ((record.get('fact_payload') or {}).get('structured_practice') or {}).get('practice_type'):
            continue
        if record.get('crop_id') not in crops or not _eligible_record(record,'reference'):
            continue
        if not all(record.get(k) for k in ('fact_id','evidence_id','source_id','source_version_id',
                                          'content_hash','locator','source_excerpt','source_url')):
            continue
        matches=[n['fact_id'] for n in indexed if all(n['record'].get(k)==record.get(k) for k in span_keys)]
        fid=record['fact_id']
        nodes.append(dict(node_id='fact:'+fid,kind='SOURCE_CONTEXT_ASSERTION',fact_id=fid,
            crop_id=record['crop_id'],record=deepcopy(record),applicability='NOT_ASSESSED',runtime_eligible=False))
        base=dict(fact_id=fid,provenance={k:deepcopy(record.get(k)) for k in PROVENANCE},
            source_excerpt=record['source_excerpt'],applicability='NOT_ASSESSED',runtime_eligible=False)
        edges.append(dict(from_node='crop:'+record['crop_id'],to_node='fact:'+fid,
            relation='HAS_SOURCE_CONTEXT',**base))
        for target in matches:
            edges.append(dict(from_node='fact:'+fid,to_node='fact:'+target,
                relation='SAME_SOURCE_SPAN_NOT_EQUIVALENT_CLAIM',**deepcopy(base)))
        unlinked.append(dict(fact_id=fid,crop_id=record['crop_id'],record_kind=record['record_kind'],
            same_span_work_fact_ids=matches,
            status='SOURCE_SPAN_ALREADY_INDEXED' if matches else 'PRESENT_NOT_LINKED',
            next_check='Review semantic role, scope and duplicate claims before using as work evidence',
            runtime_eligible=False))
    matrix = []
    for crop in crops:
        for family in WORK_FAMILIES:
            items = [n for n in indexed if n['crop_id']==crop and n['family']==family]
            matrix.append(dict(crop_id=crop,family=family,fact_ids=[n['fact_id'] for n in items],
                indexed_facts=len(items),applicability='NOT_ASSESSED',roles={role:dict(
                    count=sum(role in n['roles'] for n in items),
                    fact_ids=[n['fact_id'] for n in items if role in n['roles']],
                    availability=('PRESENT_IN_CHECKED_STRUCTURED_INVENTORY' if any(role in n['roles'] for n in items)
                                  else 'MISSING_FROM_CHECKED_STRUCTURED_INVENTORY')) for role in EVIDENCE_ROLES}))
    return dict(version='source_bound_work_evidence_map_v1',input_records=len(records),
        nodes=nodes,edges=edges,matrix=matrix,excluded_records=excluded,
        unlinked_source_candidates=unlinked,runtime_eligible=False,
        limitations=['Index membership is not applicability or action permission.',
            'Missing typed fields do not prove the original documents lack information.',
            'No biological stage, source conflict or cross-document compatibility is inferred.',
            'Supporting Weather/shading facts stay in the existing dossier, not discarded from the corpus.'])


def lookup_work_evidence(evidence_map, request, family, role=None):
    """Find source candidates, then reuse maintained crop/scope guards.

    The caller supplies a work family, not a keyword or case ID. This returns
    reference information; age/field/Weather checks remain separate obligations.
    """
    if family not in WORK_FAMILIES or role is not None and role not in EVIDENCE_ROLES:
        raise ValueError('Unknown work family or evidence role')
    candidates = [n for n in evidence_map['nodes'] if n['kind']=='SOURCE_ASSERTION'
        and n['crop_id']==request.crop and n['family']==family and (role is None or role in n['roles'])]
    references, rejected = [], []
    for node in candidates:
        ref, error = _reference(node['record'],request,FAMILY_TASKS[family])
        if ref:references.append(ref)
        else:rejected.append(error or dict(fact_id=node['fact_id'],reason='NOT_APPLICABLE_TO_REFERENCE_REQUEST'))
    return dict(family=family,role=role,indexed_fact_ids=[n['fact_id'] for n in candidates],
        references=references,rejected_references=rejected,
        availability='PRESENT_IN_CHECKED_STRUCTURED_INVENTORY' if candidates else 'MISSING_FROM_CHECKED_STRUCTURED_INVENTORY',
        applicability='SOURCE_SCOPE_CHECKED_FIELD_AND_TIME_NOT_VERIFIED',runtime_eligible=False)


WORK_NEEDS = {
    'IRRIGATION': ('WATER', {'WATERING','WATERING_CHECK'}, {'WATER'}),
    'DRAINAGE': ('WATER', {'DRAINAGE','FLOOD_RECOVERY'}, {'RAIN'}),
    'FERTILIZATION': ('FERTILIZER', {'FERTILIZATION'}, {'FERTILIZATION'}),
    'SPRAY': ('PEST', {'IPM','PEST_DISEASE_MONITORING'}, {'SPRAY','PEST'}),
    'PEST_MANAGEMENT': ('PEST', {'IPM','PEST_DISEASE_MONITORING'}, {'PEST'}),
    'SOWING': ('ESTABLISHMENT', {'SOWING','PLANTING','TRANSPLANTING'}, {'CARE'}),
    'TRANSPLANTING': ('ESTABLISHMENT', {'TRANSPLANTING'}, {'CARE'}),
    'SHADING': (None, {'SHADING'}, {'HEAT'}),
    'WEATHER_PROTECTION': (None, {'RAIN_PROTECTION','DRAINAGE','WIND_PROTECTION','NET_PROTECTION'}, {'RAIN','WIND'}),
}


def validate_work_interpretation(request, interpretation):
    """Validate binding/shape only; not semantic or agronomic correctness."""
    from app.services.agronomy.canonical_reference import json_digest
    fields={'requested_work','contextual_work','decision_goal','work_relation','material','time_target','outlook_days'}
    intent=interpretation.get('intent')
    if interpretation.get('input_sha256')!=json_digest(request.model_dump(mode='json')):
        raise ValueError('Work interpretation belongs to different request')
    quotes=interpretation.get('evidence_quotes')
    if not isinstance(quotes,list) or not quotes or any(not isinstance(q,str) or not q or q not in request.question for q in quotes):
        raise ValueError('Work interpretation requires original question quotes')
    if not isinstance(intent,dict) or set(intent)!=fields:
        raise ValueError('Incomplete work interpretation')
    works=intent['requested_work']
    if (not isinstance(works,list) or not works or any(not isinstance(w,str) or w not in WORK_NEEDS for w in works)
        or len(set(works))!=len(works)):
        raise ValueError('Unknown or duplicate requested work')
    if not isinstance(intent['work_relation'],str) or intent['work_relation'] not in {'SINGLE','JOINT','ALTERNATIVES'} or (len(works)==1)!=(intent['work_relation']=='SINGLE'):
        raise ValueError('Work relation does not match action population')
    if not isinstance(intent['material'],(str,type(None))) or intent['material'] not in {None,'unspecified','water','foliar_fertilizer','pesticide'}:
        raise ValueError('Unknown application material')
    if 'SPRAY' in works and intent['material'] is None:
        raise ValueError('Spray material must be explicit or unspecified')
    if (not isinstance(intent['contextual_work'],list) or any(not isinstance(w,str) or w!='HARVEST' for w in intent['contextual_work'])
        or len(intent['contextual_work'])!=len(set(intent['contextual_work']))):
        raise ValueError('Unsupported contextual-work interpretation')
    if not isinstance(intent['decision_goal'],str) or intent['decision_goal'] not in {'ASSESS_FEASIBILITY','ASSESS_TREATMENT','SELECT_TIME',
            'HOW_TO_PREPARE','ASSESS_WEATHER_RISK','COMPARE_ACTIONS'}:
        raise ValueError('Unknown decision goal')
    horizon=intent['outlook_days']
    if not isinstance(intent['time_target'],str) or intent['time_target'] not in {'TOMORROW','INPUT_AGE','UNSPECIFIED','OUTLOOK'} or (
        horizon is not None and (type(horizon) is not int or horizon<=0)):
        raise ValueError('Invalid requested time horizon')
    if (intent['time_target']=='OUTLOOK') != (horizon is not None):
        raise ValueError('Outlook needs its explicitly requested horizon')
    if interpretation.get('schema_version')=='work_roles_v2':
        from app.services.agronomy.work_interpretation import project_roles
        projected=project_roles(request.model_dump(mode='json'),dict(status='WORK_REQUEST',
            relation=intent['work_relation'],works=interpretation.get('work_details'),
            dependencies=interpretation.get('dependencies'),evidence_quotes=quotes))
        if projected['intent']!=intent:raise ValueError('Role projection differs from adapter intent')
    return intent


def bind_explicit_work_context(request, interpretation, *, reference_time):
    """Bind literal calendar input and confirmed farm dates outside model guesses.

    Narrow compilation, not an agronomic decision: only one numeric forward
    duration, one requested work, no competing clock or harvest-date context.
    Preserve model output separately and never invent a missing weather value.
    Confirmed harvest context stays a separate authority, not a fabricated model
    quote/dependency. Neither date availability nor age establishes maturity/PHI.
    """
    import re
    intent=validate_work_interpretation(request,interpretation)
    result=deepcopy(interpretation)
    context=resolve_work_context(request,[],reference_time=reference_time)
    q=request.question
    horizons=list(re.finditer(r'\b(\d+)\s+(?:ngày|ngay)\s+(?:tới|toi|tiếp theo|tiep theo|sắp tới|sap toi)\b',q,re.I))
    competing=bool(re.search(r'ngày mai|ngay mai|ngày kia|ngay kia|hôm nay|hom nay|sáng mai|sang mai|chiều mai|chieu mai|tối mai|toi mai|\d{1,2}/\d{1,2}',q,re.I))
    report=dict(model_intent=deepcopy(intent),literal_horizon_compiled=False,
        context_dependencies=[],action_authorized=False,model_semantically_correct=None)
    if context['reported_harvest_date'] and set(intent['requested_work']) & {'SPRAY','FERTILIZATION'}:
        report['context_dependencies'].append(dict(work='HARVEST',
            reported_date=context['reported_harvest_date'],
            origin='CONFIRMED_USER_FIELD_OBSERVATION',inferred_from_age=False))
    eligible=(len(horizons)==1 and int(horizons[0][1])>0 and len(intent['requested_work'])==1
        and not competing and not context['reported_harvest_date']
        and not intent['contextual_work'] and result.get('schema_version')=='work_roles_v2')
    if eligible:
        match=horizons[0];days=int(match[1])
        if (intent['time_target'],intent['outlook_days'])!=('OUTLOOK',days):
            from app.services.agronomy.work_interpretation import project_roles
            details=deepcopy(result['work_details'])
            details[0]['time']=dict(target='OUTLOOK',days=days,quote=match[0])
            projected=project_roles(request.model_dump(mode='json'),dict(status='WORK_REQUEST',
                relation=intent['work_relation'],works=details,dependencies=result['dependencies'],
                evidence_quotes=result['evidence_quotes']))
            result.update(projected)
            report.update(literal_horizon_compiled=True,literal_quote=match[0],outlook_days=days,
                temporal_authority='EXPLICIT_UNAMBIGUOUS_QUESTION_DURATION_NOT_MODEL_PREDICTION')
    report['effective_intent']=deepcopy(result['intent'])
    result['explicit_context_binding']=report
    validate_work_interpretation(request,result)
    return result,report


def retrieve_work_needs(request, dossier, primary_packet, evidence_map, interpretation, *, source_records=()):
    """Resolve an externally supplied interpretation into source-bound evidence.

    This is the evidence adapter, not a natural-language interpreter. It never
    reads case IDs, author labels or keywords to infer the requested work. The
    serving router stays unchanged until a separate intent and answer evaluation.
    """
    intent=validate_work_interpretation(request, interpretation)
    works=intent['requested_work'];quotes=interpretation['evidence_quotes']
    allowed_sources={(r.get('source_id'),r.get('source_version_id')) for r in dossier['references']}
    allowed_sources.update((r.get('source_id'),r.get('source_version_id')) for r in primary_packet.get('claims',[]))
    primary_ids={fid for claim in primary_packet.get('claims',[]) for fid in claim.get('fact_ids',[])}
    pool={r['fact_id']:deepcopy(r) for r in dossier['references']}
    tasks=set()
    for work in works:
        if work=='WEATHER_PROTECTION' and interpretation.get('schema_version')=='work_roles_v2':
            tasks.update(next(x['hazards'] for x in interpretation['work_details'] if x['work']==work))
        else:tasks.update(WORK_NEEDS[work][2])
    tasks.update(set(dossier['tasks']) & {'RAIN','WIND'})
    requests=[];eligible_ids=set();omitted={};preparation_ids=set()
    duplicate_history_ids={n['fact_id'] for n in dossier.get('supplement_selection_notes',[])
        if n.get('reason')=='HISTORY_DEPENDENCY_ALREADY_PRESENT'}
    for work in works:
        family,types,query_tasks=WORK_NEEDS[work]
        if work=='WEATHER_PROTECTION' and interpretation.get('schema_version')=='work_roles_v2':
            details=next(x for x in interpretation['work_details'] if x['work']==work)
            query_tasks=set(details['hazards']);types=set().union(*(TASKS[t] for t in query_tasks))
        result=lookup_work_evidence(evidence_map,request,family) if family else dict(references=[],rejected_references=[])
        refs=list(result['references'])
        # Weather-supporting records remain in the maintained source pool; they
        # are deliberately not mislabelled as core work facts by the map.
        if family is None:
            for record in source_records:
                ref,error=_reference(record,request,query_tasks)
                if ref:refs.append(ref)
        candidates=[];reasons=[]
        combined={r['fact_id']:r for r in [*pool.values(),*refs]}
        for ref in combined.values():
            if ref['practice_type'] not in types:continue
            if ref['fact_id'] in duplicate_history_ids:
                omitted[ref['fact_id']]='HISTORY_DEPENDENCY_ALREADY_PRESENT';continue
            if (ref.get('source_id'),ref.get('source_version_id')) not in allowed_sources:
                reasons.append(dict(fact_id=ref['fact_id'],reason='OUTSIDE_RETRIEVED_SOURCE_VERSIONS'));continue
            event=ref.get('source_event') or ref['triggers'].get('event')
            if work=='TRANSPLANTING' and event=='nursery_sowing':
                omitted[ref['fact_id']]='NURSERY_SOWING_IS_NOT_TRANSPLANT_WORK';continue
            if work=='SOWING' and ref['practice_type']=='TRANSPLANTING' and event!='nursery_sowing':
                omitted[ref['fact_id']]='TRANSPLANT_WORK_IS_NOT_SOWING';continue
            if work=='SPRAY' and (intent['material']!='pesticide' or ref['fact_id'] not in primary_ids):
                omitted[ref['fact_id']]='IPM_SUPPORT_IS_NOT_THIS_SPRAY_APPLICATION';continue
            if work=='PEST_MANAGEMENT' and primary_ids and ref['fact_id'] not in primary_ids:
                omitted[ref['fact_id']]='PEST_SUPPORT_NOT_IN_PRIMARY_RETRIEVAL';continue
            pool[ref['fact_id']]=deepcopy(ref);eligible_ids.add(ref['fact_id']);candidates.append(ref['fact_id'])
            if work=='TRANSPLANTING' and event=='lifting_seedlings_for_transplant':
                preparation_ids.add(ref['fact_id'])
        requests.append(dict(work=work,family=family,source_fact_ids=candidates,
            availability='SOURCE_REFERENCE_CANDIDATES' if candidates else 'NO_MATCH_IN_CHECKED_RETRIEVED_SOURCE_POOL',
            source_scope_rejections=deepcopy(result['rejected_references']),source_boundary_rejections=reasons,
            role=('OBSERVATION_SUPPORT_NOT_PRODUCT_APPLICATION' if work in {'SPRAY','PEST_MANAGEMENT'}
                  else 'CONDITIONAL_WORK_GUIDANCE'),conditions_verified=False))
    # Preserve dependencies/support; neither their presence nor the word harvest
    # creates a request to perform that work. Product PHI is never fertilizer cutoff.
    dependency_types=set().union(*(TASKS[t] for t in tasks & {'RAIN','WIND'})) if tasks & {'RAIN','WIND'} else set()
    harvest_needed='FERTILIZATION' in works or 'SPRAY' in works and intent['material']=='pesticide'
    for ref in pool.values():
        if ref['practice_type'] in dependency_types or harvest_needed and ref['kind']=='HARVEST_REFERENCE':
            eligible_ids.add(ref['fact_id'])
        if ref['fact_id'] not in eligible_ids and ref['fact_id'] not in omitted:
            omitted[ref['fact_id']]='NOT_REQUESTED_WORK_OR_ITS_SOURCE_DEPENDENCY'
    # A reference can serve a second work in a multi-work request.
    omitted={fid:reason for fid,reason in omitted.items() if fid not in eligible_ids}
    references=[ref for fid,ref in pool.items() if fid in eligible_ids]
    return dict(references=references,tasks=sorted(tasks),intent=deepcopy(intent),
        evidence_quotes=deepcopy(quotes),requests=requests,omitted_references=omitted,
        added_reference_ids=[r['fact_id'] for r in references if r['fact_id'] not in {x['fact_id'] for x in dossier['references']}],
        source_boundary='Existing retrieved source IDs and versions only',runtime_eligible=False,
        preparation_reference_ids=sorted(preparation_ids),
        interpretation_origin=interpretation.get('origin','EXTERNALLY_SUPPLIED_NOT_VALIDATED_SEMANTICALLY'),
        schema_version=interpretation.get('schema_version','work_intent_v1'),
        semantic_intent_verified=False,action_authorized=False)


def load_work_inventory(corpus, views):
    """Read sealed canonical guidance/projections; never promote review status.

    View rows provide the maintained purpose/scope guards. Environment projection
    IDs are canonical transport IDs; legacy IDs in definition_json are not used.
    """
    import pyarrow.parquet as pq
    from app.services.agronomy.canonical_reference import (
        _CACHE_LOCK, _fingerprint, _load, _load_source_records, digest, parse)
    corpus, views = Path(corpus), Path(views)
    with _CACHE_LOCK:
        fingerprint = _fingerprint(corpus, views)
        tables, _ = _load(str(corpus), str(views), fingerprint)
        records = deepcopy(_load_source_records(str(corpus), fingerprint))
        manifest = parse((corpus / 'corpus_manifest.json').read_text(encoding='utf-8'), {})
        name = 'environmental_requirements.parquet'
        if digest(corpus / name) != manifest['files'][name]['sha256']:
            raise ValueError('Environment projection binding changed')
        projected = pq.read_table(corpus / name).to_pylist()
    care_views = {}
    for row in tables['crop_care_practices']:
        for fid in row['fact_ids']:
            care_views.setdefault(fid, []).append(row)
    by_evidence = {}
    for record in records:
        record['care_views'] = care_views.get(record['fact_id'], [])
        by_evidence.setdefault(record['evidence_id'], []).append(record)
    requirements = []
    for row in projected:
        if row['review_status'] in {'REJECTED', 'SUPERSEDED'}:
            continue
        bound = [r for r in by_evidence.get(row['evidence_id'], [])
                 if r['crop_id'] == row['crop_id'] and r['source_version_id'] == row['source_version_id']]
        if not bound:
            raise ValueError('Environment projection has no accepted source binding')
        definition = parse(row['definition_json'], {})
        requirements.append(dict(**{key: deepcopy(bound[0].get(key)) for key in PROVENANCE},
            source_excerpt=bound[0]['source_excerpt'], crop_id=row['crop_id'],
            requirement_id=row['requirement_id'], definition=definition,
            review_status_projection=row['review_status'], runtime_eligible=False))
    return records, requirements


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _aware(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Work dossier clocks and windows must include a timezone")
    return value


def _age(request, at, clock):
    day = at.astimezone(LOCAL).date()
    if request.crop_start_date is not None:
        return (day - request.crop_start_date).days
    if request.crop_age_days is None:
        return None
    return request.crop_age_days + (day - clock.astimezone(LOCAL).date()).days


def _scope(record, request):
    payload = record.get("fact_payload") or {}
    observation = payload.get("normalized_observation") or {}
    practice = payload.get("structured_practice") or {}
    trigger = practice.get("trigger_conditions") or {}
    pending, rejected = [], []
    # A descriptive label on a generic training document is not a typed crop
    # production system. Retain its material check only as reference context,
    # explicitly unresolved; never convert it into local/crop-specific evidence.
    generic_check = (payload.get('source_document_kind') == 'TRAINING_REFERENCE_NOT_FIELD_EXPERIMENT'
        and trigger.get('safety_check') and practice.get('cultivation_system') is None
        and record.get('production_system') not in {'upland','aquatic','hydroponic','greenhouse'})
    for key, actual, expected in (
        ("production_system", request.production_system, record.get("production_system") or practice.get("cultivation_system")),
        ("production_goal", request.production_goal, observation.get("production_goal") or payload.get("production_goal") or trigger.get("production_goal")),
        ("planting_method", request.planting_method, observation.get("planting_method") or payload.get("planting_method") or trigger.get("planting_method")),
        ("variety", request.variety, observation.get("variety") or payload.get("variety") or practice.get("variety")),
    ):
        if expected is not None:
            if key=='production_system' and generic_check:
                pending.append('generic_source_context');continue
            if actual is None:
                pending.append(key)
            elif actual != expected:
                rejected.append(key)
    # A group label is not proof that the selected variety belongs to that group.
    if trigger.get("cultivar_group") or payload.get("cultivar_group"):
        pending.append("cultivar_group_transfer")
    if trigger.get("research_protocol_only"):
        pending.append("research_protocol_transfer")
    return sorted(set(pending)), sorted(set(rejected))


def _reference(record, request, tasks):
    if request.production_goal != "leaf":
        return None, None  # This source inventory is explicitly for leaf crops.
    if record.get("crop_id") != request.crop or not _eligible_record(record, "reference"):
        return None, None
    if not all(record.get(key) for key in ("fact_id", "evidence_id", "source_id", "source_version_id", "source_url", "locator", "content_hash", "source_excerpt")):
        return None, {"fact_id": record.get("fact_id"), "reason": "MISSING_PROVENANCE"}
    payload = record.get("fact_payload") or {}
    practice = payload.get("structured_practice") or {}
    event = (practice.get('trigger_conditions') or {}).get('event')
    aftercare_for = sorted(tasks & AFTER_EVENTS.get(event, set()))
    kind = record.get("record_kind")
    relevant_types = set().union(*(TASKS.get(task, set()) for task in tasks)) if tasks else set()
    harvest = kind == "HARVEST_WINDOW"
    # Harvest is a dependency of fertilization/spraying, not only a harvest query.
    if harvest and not tasks & {"FERTILIZATION", "SPRAY", "PEST", "HARVEST", "PLANTING", "SOWING"}:
        return None, None
    if not harvest and not aftercare_for and practice.get("practice_type") not in relevant_types:
        return None, None
    # Use the same purpose/scope exclusions as maintained reference retrieval.
    # Broadening the inventory must not turn experiments or storage instructions
    # into field-care recommendations. Age is checked separately on every date.
    if record.get('care_views'):
        from app.services.agronomy.canonical_reference import scope_rejection, row_context
        source_topics = tasks | ({'WATER'} if aftercare_for and practice.get('practice_type') in {'WATERING', 'WATERING_CHECK'} else set())
        reasons=[]
        for row in record['care_views']:
            reason=scope_rejection(row,request,source_topics)
            projected=row_context(row).get('structured_practice') or {}
            # Offline work selection can use an explicit drainage-channel role
            # even without the word "rain" in the action. Only the final topic
            # mismatch is waived; crop/system/stage/purpose guards still apply.
            if (reason=='OTHER_WEATHER_HAZARD' and 'RAIN' in tasks
                and practice.get('practice_type')==row.get('practice_type')=='DRAINAGE'
                and (practice.get('trigger_conditions') or {}).get('field_check')=='drainage_channels'
                and (projected.get('trigger_conditions') or {}).get('field_check')=='drainage_channels'):
                reason=None
            reasons.append(reason)
        if all(reasons):
            return None, dict(fact_id=record['fact_id'], reason='REFERENCE_SCOPE_REJECTED',
                              fields=sorted(set(reasons)))
    pending, rejected = _scope(record, request)
    if rejected:
        return None, {"fact_id": record["fact_id"], "reason": "SOURCE_SCOPE_MISMATCH", "fields": rejected}
    observation = payload.get("normalized_observation") or {}
    trigger = practice.get("trigger_conditions") or {}
    # Only supplied anchors; never parse prose, harvest durations, or a prior
    # fertilization interval into an age-after-sowing constraint.
    basis = observation.get("age_basis") or trigger.get("age_basis")
    low = observation.get("age_min_days", trigger.get("age_min_days", trigger.get("age_min")))
    high = observation.get("age_max_days", trigger.get("age_max_days", trigger.get("age_max")))
    for observed, declared in ((observation.get("age_basis"), trigger.get("age_basis")),
                               (observation.get("age_min_days"), trigger.get("age_min_days", trigger.get("age_min"))),
                               (observation.get("age_max_days"), trigger.get("age_max_days", trigger.get("age_max")))):
        if observed is not None and declared is not None and observed != declared:
            return None, {"fact_id": record["fact_id"], "reason": "CONFLICTING_SOURCE_AGE_METADATA"}
    if (any(value is not None and (not _number(value) or value < 0) for value in (low, high))
            or low is not None and high is not None and low > high):
        return None, {"fact_id": record["fact_id"], "reason": "INVALID_SOURCE_AGE_BOUNDS"}
    return dict(**{key: deepcopy(record.get(key)) for key in PROVENANCE},
                source_excerpt=record["source_excerpt"], kind=("HARVEST_REFERENCE" if harvest else
                    'AFTERCARE_REFERENCE' if aftercare_for else "WORK_REFERENCE"),
                aftercare_for_tasks=aftercare_for, source_event=event,
                practice_type=practice.get("practice_type"), age_basis=basis,
                age_min_days=low, age_max_days=high, pending_scope=pending,
                source_conditions=deepcopy(practice.get("preconditions") or []),
                source_instruction=deepcopy(practice.get("recommended_action")),
                source_timing=deepcopy(practice.get("timing")),
                # No NLP guess that an instruction is an aftercare dependency.
                # Only an explicit structured relationship can establish it.
                aftercare=deepcopy(practice.get("aftercare") or []),
                aftercare_status="SOURCE_LINKED" if practice.get("aftercare") else "NOT_STRUCTURED_IN_SOURCE_RECORD",
                source_stage_id=practice.get("stage_id"),
                triggers=deepcopy(trigger), limitations=deepcopy(payload.get("limitations")),
                contraindications=deepcopy(practice.get("contraindications") or []),
                **({'source_context':dict(production_system=record.get('production_system'),
                    document_kind=payload.get('source_document_kind'),crop_scope=payload.get('source_crop_scope'))}
                   if 'generic_source_context' in pending else {}),
                runtime_eligible=False), None


def supplement_work_references(request, dossier, primary_packet, records):
    """Add typed checks from the same knowledge snapshot, never arbitrary prose.

    The caller supplies sealed source records. Additional source selection is
    bounded by already retrieved documents and explicit prerequisite/prevention
    roles. Original dossier, clocks, candidates and Weather are left untouched.
    """
    result=deepcopy(dossier);existing={r['fact_id'] for r in result['references']}
    retrieved_sources={r['source_id'] for r in primary_packet.get('claims',[]) if r.get('source_id')}
    for record in records:
        if record['fact_id'] in existing or record.get('source_id') not in retrieved_sources:continue
        practice=(record.get('fact_payload') or {}).get('structured_practice') or {}
        trigger=practice.get('trigger_conditions') or {}
        if not (trigger.get('safety_check') or practice.get('practice_type')=='DRAINAGE'
                and trigger.get('field_check')=='drainage_channels'):continue
        if trigger.get('safety_check')=='fertilizer_records':
            covered=[r['fact_id'] for r in result['references'] if r['triggers'].get('previous_fertilization_required')]
            if covered:
                result.setdefault('supplement_selection_notes',[]).append(dict(fact_id=record['fact_id'],
                    reason='HISTORY_DEPENDENCY_ALREADY_PRESENT',covered_by_fact_ids=covered))
                continue
        ref,error=_reference(record,request,set(dossier['tasks']))
        if ref:
            result['references'].append(ref);existing.add(ref['fact_id'])
    return result


def spray_evidence_context(request, references, primary_packet, *, reference_time, start=None, end=None, work_intent=None):
    """Bind spraying purpose to evidence roles; IPM is not a product label.

    This inventory contains no typed product-application method. Do not create
    rainfast, wind, dosage or preharvest rules from unrelated care schedules.
    Missing application evidence does not make measured Weather unavailable.
    """
    from app.services.agronomy.canonical_reference import question_plan, plant_health_question
    from app.services.unified_retrieval import fold
    import re
    kind=(work_intent['material'] if work_intent is not None else question_plan(request.question)['spray_kind']) or 'unspecified'
    primary_ids={fid for c in primary_packet.get('claims',[]) for fid in c.get('fact_ids',[])}
    field=request.field_observations
    reported_symptoms=field is not None and field.observed_at<=reference_time and field.symptoms_observed is True
    symptom_question=plant_health_question(request.question) or reported_symptoms
    root_text=re.sub(r'phan bon la','',fold(request.question))
    root_fertilization=('FERTILIZATION' in work_intent['requested_work'] if work_intent is not None else
        bool(re.search(r'\bbon\b|\btuoi phan\b',root_text)))
    harvest_request=bool(re.search(r'co nen thu|thu (?:som|muon|luc|khi nao)|san sang thu|can cu.*thu|'
        r'cach thu|thu hoach nhu the nao',fold(request.question)))
    context=resolve_work_context(request,[],reference_time=reference_time,start=start,end=end)
    exclusions={}
    for ref in references:
        practice=ref['practice_type'];trigger=ref['triggers'];reason=None
        if practice in {'IPM','PEST_DISEASE_MONITORING'}:
            if kind!='pesticide':reason='IPM_IS_NOT_THIS_SPRAY_MATERIAL'
            elif ref['fact_id'] not in primary_ids:reason='NOT_QUERY_RETRIEVED_SPRAY_SUPPORT'
            elif not symptom_question and any(trigger.get(k) for k in (
                'symptoms_observed','symptoms_required','symptom','suspected_disease','observed_condition',
                'pest_observation_required','pest_observed','pest_identified','eggs_or_larvae_observed',
                'low_density_observed','pest_density_observed','observed_density','humid_field_conditions_observed',
                'suspected_root_collar_damage')):
                reason='SYMPTOM_BRANCH_NOT_REQUESTED_OR_REPORTED'
        elif practice=='FERTILIZATION' and kind=='foliar_fertilizer' and not root_fertilization:
            reason='SOIL_SCHEDULE_IS_NOT_FOLIAR_APPLICATION_EVIDENCE'
        elif practice=='HARVEST' and not harvest_request and context['reported_harvest_date']:
            reason='HARVEST_PLAN_CONTEXT_IS_NOT_HARVEST_HANDLING_REQUEST'
        if reason:exclusions[ref['fact_id']]=reason
    return dict(spray_kind=kind,independent_root_fertilization=root_fertilization,excluded_references=exclusions,
        application_evidence_status='NOT_STRUCTURED_IN_CURRENT_INVENTORY',
        ipm_role='OBSERVATION_AND_MANAGEMENT_SUPPORT_NOT_PRODUCT_APPLICATION_RULE',
        required_information=(['SPRAY_MATERIAL_AND_PURPOSE'] if kind=='unspecified' else
            ['PRODUCT_APPLICATION_INSTRUCTIONS','RAINFAST_INTERVAL','APPLICATION_WIND_CONDITIONS','PRODUCT_PREHARVEST_INTERVAL']
            if kind=='pesticide' else ['FOLIAR_APPLICATION_INSTRUCTIONS','PRODUCT_WEATHER_CONDITIONS']
            if kind=='foliar_fertilizer' else ['LEAF_WATER_SPRAY_INSTRUCTIONS_AND_PURPOSE']),
        reported_harvest_date=context['reported_harvest_date'],
        days_to_reported_harvest=context['days_to_reported_harvest_start'],
        harvest_status=context['reported_harvest_status'],action_authorized=False)


def work_focus_context(request, tasks, references):
    """Resolve explicit work-purpose conflicts without crop-specific rules."""
    from app.services.unified_retrieval import fold
    import re
    text=fold(request.question)
    without_age=re.sub(r'\b\d+\s+ngay tuoi\b','',text)
    irrigation=bool(re.search(r'\btuoi\b|irrigat',without_age))
    drainage_text=re.sub(r'\brau\s+muong\b','',text)
    drainage=bool(re.search(r'thoat nuoc|tieu nuoc|chong ung|\branh\b|\bmuong\b',drainage_text))
    before_sowing=bool(re.search(r'dinh gieo|nen gieo|bat dau (?:gieo|trong)|chuan bi gieo',text))
    outlook=re.search(r'\b(\d+)\s+ngay\s+(?:toi|tiep theo|sap toi)\b',text)
    selected_tasks=set(tasks);excluded={}
    if drainage:selected_tasks.add('RAIN')
    if drainage and not irrigation:
        selected_tasks.discard('WATER')
        excluded.update({r['fact_id']:'DRAINAGE_IS_NOT_ADDITIONAL_IRRIGATION_REQUEST' for r in references
                         if r['practice_type'] in {'WATERING','WATERING_CHECK'}})
    if before_sowing:
        excluded.update({r['fact_id']:'THINNING_IS_NOT_PRE_SOWING_WORK' for r in references if r['practice_type']=='THINNING'})
    return dict(selected_tasks=sorted(selected_tasks),excluded_references=excluded,
        irrigation_explicitly_requested=irrigation,before_sowing=before_sowing,
        requested_outlook_days=int(outlook[1]) if outlook else None)


def _check(reference, request, age_start, age_end):
    low, high, basis = (reference[key] for key in ("age_min_days", "age_max_days", "age_basis"))
    if age_start is None or age_end is None:
        status = "AGE_UNKNOWN"
    elif basis not in {"DAS", "DAT", "DAC"} or request.age_basis != basis:
        status = "AGE_ORIGIN_NOT_COMPARABLE"
    elif age_start < 0:
        status = "BEFORE_CROP_START"
    elif low is None and high is None:
        status = "NO_NUMERIC_AGE_WINDOW"
    elif high is not None and age_start > high:
        status = "AFTER_SOURCE_WINDOW"
    elif low is not None and age_end < low:
        status = "BEFORE_SOURCE_WINDOW"
    elif low is not None and age_start < low or high is not None and age_end > high:
        status = "CROSSES_SOURCE_WINDOW"
    else:
        status = "WITHIN_SOURCE_WINDOW"
    comparable = status in {"AFTER_SOURCE_WINDOW", "BEFORE_SOURCE_WINDOW", "CROSSES_SOURCE_WINDOW", "WITHIN_SOURCE_WINDOW"}
    return {"fact_id": reference["fact_id"], "kind": reference["kind"], "status": status,
            "days_to_source_start": low - age_start if comparable and low is not None else None,
            "days_to_source_end": high - age_end if comparable and high is not None else None,
            "pending_scope": reference["pending_scope"],
            "field_conditions_verified": False, "runtime_eligible": False}


def _conditions(reference, timing, request):
    """Expose obligations individually, without treating absent field data as true."""
    checks = [dict(kind='PRECONDITION', condition=deepcopy(value), status='NOT_VERIFIED')
              for value in reference['source_conditions']]
    checks += [dict(kind='CONTRAINDICATION', condition=deepcopy(value), status='NOT_VERIFIED')
               for value in reference['contraindications']]
    for key, value in sorted(reference['triggers'].items()):
        if key in {'age_basis', 'age_min', 'age_max', 'age_min_days', 'age_max_days'}:
            continue  # These are already evaluated together in timing_checks.
        actual = {'production_goal': request.production_goal, 'production_system': request.production_system,
                  'planting_method': request.planting_method, 'variety': request.variety}.get(key)
        status = ('NOT_REQUIRED_BY_SOURCE' if value is False else
                  'MATCHES_REQUEST' if actual is not None and actual == value else 'NOT_VERIFIED')
        checks.append(dict(kind='SOURCE_TRIGGER', field=key, condition=deepcopy(value), status=status))
    checks += [dict(kind='SCOPE', field=key, status='NOT_VERIFIED') for key in reference['pending_scope']]
    if reference['source_stage_id']:
        checks.append(dict(kind='SOURCE_STAGE', condition=reference['source_stage_id'], status='NOT_VERIFIED'))
    return dict(fact_id=reference['fact_id'], timing_status=timing['status'], checks=checks,
                instruction_available=bool(reference['source_instruction']),
                aftercare_status=reference['aftercare_status'],
                status='REFERENCE_INFORMATION_NOT_ACTION_APPROVAL', runtime_eligible=False)


def resolve_work_context(request, references, *, reference_time, start=None, end=None):
    """Compare reported work/harvest dates to typed source clocks per candidate.

    Historical events remain historical on later candidates; field state does
    not. Missing logs never mean no work occurred. A shared source document or
    matching interval does not establish a farm protocol or application approval.
    Fresh harvest statements use the shared bounded date grammar with explicit
    precedence. No database lookup or inference call occurs here.
    """
    clock = _aware(reference_time)
    left = _aware(start) if start is not None else clock
    right = _aware(end) if end is not None else left
    if right < left:
        raise ValueError('Context window end must not precede start')
    first_day = left.astimezone(LOCAL).date()
    last_day = (right - timedelta(microseconds=1) if right > left else right).astimezone(LOCAL).date()
    field = request.field_observations
    valid_report = field is not None and field.observed_at <= clock
    issues, events = [], []
    if field is not None and not valid_report:
        issues.append('OBSERVATION_REPORTED_AFTER_REFERENCE_CLOCK')
    if valid_report:
        report_day = field.observed_at.astimezone(LOCAL).date()
        for event in field.work_history:
            if event.occurred_on > report_day:
                issues.append('EVENT_AFTER_REPORT:' + event.event_id)
            else:
                events.append(event)
    fertilizer = [event for event in events if event.work_type == 'FERTILIZATION']
    first_dates = {event.occurred_on for event in fertilizer if event.fertilizer_phase == 'topdress_1'}
    from app.services.chat.context import current_harvest_context
    harvest_resolution=current_harvest_context(request,reference_time=clock)
    harvest_status=harvest_resolution['status']
    harvest_date=date.fromisoformat(harvest_resolution['selected_date']) if harvest_resolution['selected_date'] else None
    if len(first_dates) > 1: issues.append('CONFLICTING_FIRST_TOPDRESS_DATES')
    issues=list(dict.fromkeys(issues+harvest_resolution['context_issues']))

    def bounds(value):
        pair = value if isinstance(value, list) and len(value) == 2 else [value, value]
        return pair if all(_number(v) and v >= 0 for v in pair) and pair[0] <= pair[1] else None

    comparisons = []
    for ref in references:
        trigger = ref['triggers']
        event = ref.get('source_event') or trigger.get('event')
        intervals = []
        for a,b in (('days_after_first_topdress_min','days_after_first_topdress_max'),
                    ('days_since_first_topdress_min','days_since_first_topdress_max')):
            if a in trigger or b in trigger: intervals.append(bounds([trigger.get(a), trigger.get(b)]))
        previous_interval = trigger.get('days_after_previous_fertilization')
        if previous_interval is not None: intervals.append(bounds(previous_interval))
        first_anchor = (event == 'after_first_topdress' or
                        any(k.startswith(('days_after_first_topdress_', 'days_since_first_topdress_')) for k in trigger) or
                        previous_interval is not None and trigger.get('fertilizer_phase') == 'topdress_2')
        event_check = None
        if first_anchor or previous_interval is not None:
            key = 'FIRST_TOPDRESS_DATE' if first_anchor else 'PREVIOUS_FERTILIZATION_DATE'
            dates = first_dates if first_anchor else {e.occurred_on for e in fertilizer}
            # "Previous" is the most recent reported fertilization; a first
            # application requires an explicit first-phase record, not earliest.
            event_date = (next(iter(dates)) if len(dates) == 1 else None) if first_anchor else (max(dates) if dates else None)
            interval = intervals[0] if intervals and all(v == intervals[0] for v in intervals) else None
            status = ('CONFLICTING_EVENT_DATES' if first_anchor and len(dates) > 1 else
                      'MISSING_EVENT_DATE' if event_date is None else
                      'INVALID_OR_CONFLICTING_SOURCE_INTERVAL' if interval is None else
                      'EVENT_AFTER_CANDIDATE' if first_day < event_date else
                      'AFTER_SOURCE_EVENT_WINDOW' if (first_day-event_date).days > interval[1] else
                      'BEFORE_SOURCE_EVENT_WINDOW' if (last_day-event_date).days < interval[0] else
                      'CROSSES_SOURCE_EVENT_WINDOW' if (first_day-event_date).days < interval[0] or (last_day-event_date).days > interval[1] else
                      'WITHIN_SOURCE_EVENT_WINDOW')
            event_check = dict(anchor=key, status=status, source_interval_days=interval,
                reported_date=event_date.isoformat() if event_date else None,
                elapsed_days_start=(first_day-event_date).days if event_date else None,
                elapsed_days_end=(last_day-event_date).days if event_date else None,
                event_ids=[e.event_id for e in fertilizer if e.occurred_on == event_date and
                           (not first_anchor or e.fertilizer_phase == 'topdress_1')],
                source_clock_uses_first_phase=first_anchor)
        harvest_check = None
        if event == 'pre_harvest':
            interval = bounds(trigger.get('days_to_harvest'))
            days_start = (harvest_date-first_day).days if harvest_date else None
            days_end = (harvest_date-last_day).days if harvest_date else None
            status = (harvest_status if harvest_date is None else
                      'INVALID_SOURCE_HARVEST_INTERVAL' if interval is None else
                      'PLANNED_HARVEST_DATE_PASSED' if days_end < 0 else
                      'BEFORE_SOURCE_PREHARVEST_RANGE' if days_end > interval[1] else
                      'CLOSER_THAN_SOURCE_PREHARVEST_RANGE' if days_start < interval[0] else
                      'CROSSES_SOURCE_PREHARVEST_RANGE' if days_end < interval[0] or days_start > interval[1] else
                      'WITHIN_SOURCE_PREHARVEST_RANGE')
            harvest_check = dict(status=status, reported_date=harvest_date.isoformat() if harvest_date else None,
                days_remaining_start=days_start, days_remaining_end=days_end, source_interval_days=interval,
                origin='REPORTED_PLAN_NOT_OBSERVED_MATURITY')
        known = []
        if valid_report and (field.fertilization_history_known is True or fertilizer): known.append('FERTILIZATION_HISTORY')
        if event_check and event_check['reported_date'] and event_check['status'] != 'EVENT_AFTER_CANDIDATE':
            known.append(event_check['anchor'])
        if harvest_date: known.append('PLANNED_HARVEST_DATE')
        comparisons.append(dict(fact_id=ref['fact_id'], event_comparison=event_check,
            harvest_comparison=harvest_check, known_inputs=known, context_issues=list(issues),
            conditions_verified=False, action_authorized=False))
    return dict(version='reported_work_context_v1', reference_time=clock.isoformat(),
        reported_harvest_date=harvest_date.isoformat() if harvest_date else None,
        reported_harvest_status=harvest_status,
        harvest_resolution=harvest_resolution,
        days_to_reported_harvest_start=(harvest_date-first_day).days if harvest_date else None,
        observation_report_usable=valid_report, context_issues=issues, comparisons=comparisons)


def _environment_audit(requirements, request):
    """Preserve source ranges and explain why they cannot yet drive comparisons.

    This reference component deliberately does not bypass publication or turn an
    unspecified optimum, experimental condition or soil value into a forecast
    stress threshold. Numeric comparison remains the maintained Engine's job.
    """
    result = []
    for item in requirements:
        if item['crop_id'] != request.crop:
            continue
        definition = item['definition']
        conditions = definition.get('applicability_conditions') or {}
        reasons = []
        if conditions.get('forecast_comparison_eligible') is not True:
            reasons.append('SOURCE_NOT_ELIGIBLE_FOR_FORECAST_COMPARISON')
        if item['review_status_projection'] != 'PUBLISHED' or item['review_status'] != 'PUBLISHED':
            reasons.append('SOURCE_REVIEW_PENDING')
        if not any(_number(definition.get(key)) for key in ('value_min', 'value_max')):
            reasons.append('NO_NUMERIC_RANGE')
        if any(definition.get(key) in {None, 'UNSPECIFIED'} for key in ('statistic', 'temporal_basis', 'unit')):
            reasons.append('INCOMPLETE_MEASUREMENT_CONTRACT')
        for key, actual in (('cultivation_system', request.production_system), ('variety', request.variety)):
            if definition.get(key) and definition[key] != actual:
                reasons.append('UNCONFIRMED_OR_DIFFERENT_' + key.upper())
        if definition.get('stage_id'):
            reasons.append('SOURCE_STAGE_ID_NOT_BOUND_TO_CANDIDATE')
        result.append(dict(**deepcopy(item), blockers=reasons,
            comparison_status='BLOCKED' if reasons else 'REQUIRES_ENGINE_OBSERVATION_MATCH',
            numeric_comparison_performed=False))
    return result


def compare_work_candidates(request, dossier, references, interpretation):
    """Offline G5: recheck every saved option; compare rain, never authorize work.

    Uses the same source-clock/leaf/event checks as the answer adapter. A lower
    rainfall total is one weather comparison, not a global utility score. All
    source conditions, unavailable weather and product-label gaps remain visible.
    """
    from datetime import datetime,timedelta
    from app.services.agronomy.farmer_answer import _work_schedule_choices,_select_work_evidence
    intent=validate_work_interpretation(request,interpretation)
    clock=_aware(datetime.fromisoformat(dossier['reference_time']))
    if len(dossier['candidates'])>32:raise ValueError('Finite candidate comparison budget exceeded')
    if len({r['fact_id'] for r in references})!=len(references):raise ValueError('Duplicate planner reference')
    prospective_sowing=('SOWING' in intent['requested_work'] and request.crop_start_date is None
        and request.crop_age_days==0 and work_focus_context(request,[],[])['before_sowing'])
    options=[]
    def at(value):return _aware(datetime.fromisoformat(value))
    def rain_check(candidate):
        weather=candidate['weather'];rain=weather.get('rain') or {}
        if rain.get('unit')!='mm' or rain.get('statistic')!='SUM':return 'INVALID_RAIN_UNIT_OR_STATISTIC'
        if (weather.get('provenance') or {}).get('source_errors'):return 'UNUSABLE_WEATHER_PROVENANCE'
        if rain.get('coverage')!='complete' or rain.get('coverage_fraction')!=1:return 'RAIN_COVERAGE_INCOMPLETE'
        left,right=at(candidate['start']),at(candidate['end']);cursor=left;total=0.0
        try:
            for interval in sorted(rain.get('intervals',[]),key=lambda x:x['start']):
                a,b=at(interval['start']),at(interval['end']);value=interval['value']
                if (a!=cursor or b<=a or b>right or interval.get('unit')!='mm'
                    or not _number(value) or value<0):return 'INVALID_OR_DISCONTINUOUS_RAIN_INTERVALS'
                total+=value;cursor=b
            if cursor!=right or not _number(rain.get('total')) or abs(total-rain['total'])>1e-6:
                return 'INVALID_RAIN_TOTAL_OR_COVERAGE'
        except (ValueError,KeyError,TypeError):return 'INVALID_RAIN_INTERVAL_METADATA'
        return 'VERIFIED_COMPLETE_RAINFALL_TOTAL'
    for candidate in dossier['candidates']:
        left,right=at(candidate['start']),at(candidate['end'])
        if right<=left:raise ValueError('Invalid candidate clock')
        ages=(_age(request,left,clock),_age(request,right-timedelta(microseconds=1),clock))
        if ages!=(candidate['age_start_days'],candidate['age_end_days']):
            raise ValueError('Stored candidate age differs from request/clock arithmetic')
        stored_ages=ages
        if prospective_sowing:ages=(None,None)
        checks={r['fact_id']:_check(r,request,*ages) for r in references}
        choices=_work_schedule_choices(request,dossier,references,checks,candidate,allow_discrete_leaf_counts=True)
        selected=_select_work_evidence(choices)
        mismatches=[x['fact_id'] for x in selected if x['rendering']=='COMPARISON_ONLY']
        context=resolve_work_context(request,references,reference_time=clock,start=left,end=right)
        blockers=[]
        if context['days_to_reported_harvest_start'] is not None and context['days_to_reported_harvest_start']<=0:
            blockers.append('ON_OR_AFTER_REPORTED_HARVEST_PLAN_RECHECK_PLAN')
        if intent['time_target']=='INPUT_AGE':blockers.append('FUTURE_OPTION_NOT_A_CURRENT_AGE_REQUEST')
        if intent['time_target']=='OUTLOOK' and right>clock+timedelta(days=intent['outlook_days']):
            blockers.append('OUTSIDE_EXPLICIT_REQUEST_HORIZON')
        rain_status=rain_check(candidate)
        if rain_status!='VERIFIED_COMPLETE_RAINFALL_TOTAL':blockers.append(rain_status)
        gaps=[]
        if 'SPRAY' in intent['requested_work']:
            gaps.append('APPLICATION_INSTRUCTIONS_AND_WEATHER_LIMITS_NOT_ESTABLISHED_BY_IPM')
            if intent['material']=='pesticide':gaps.append('PRODUCT_PREHARVEST_INTERVAL_REQUIRED')
        if set(intent['requested_work']) & {'IRRIGATION','FERTILIZATION'}:
            gaps.append('AIR_HUMIDITY_AND_RAIN_DO_NOT_ESTABLISH_SOIL_WATER_OR_APPLICATION_AMOUNT')
        native_dry=[]
        if rain_status=='VERIFIED_COMPLETE_RAINFALL_TOTAL':
            for interval in candidate['weather']['rain']['intervals']:
                if interval['value']!=0:continue
                if native_dry and native_dry[-1]['end']==interval['start']:
                    native_dry[-1]['end']=interval['end']
                else:native_dry.append(dict(start=interval['start'],end=interval['end']))
            for window in native_dry:
                a,b=at(window['start']),at(window['end'])
                window_ages=(_age(request,a,clock),_age(request,b-timedelta(microseconds=1),clock))
                if prospective_sowing:window_ages=(None,None)
                narrow=dict(start=window['start'],end=window['end'])
                narrow_checks={r['fact_id']:_check(r,request,*window_ages) for r in references}
                narrow_choices=_work_schedule_choices(request,dossier,references,narrow_checks,narrow,allow_discrete_leaf_counts=True)
                window.update(rain_mm=0,age_start_days=window_ages[0],age_end_days=window_ages[1],
                    source_selection=_select_work_evidence(narrow_choices),
                    context=resolve_work_context(request,references,reference_time=clock,start=a,end=b),
                    meaning='ZERO_FORECAST_RAIN_AT_NATIVE_INTERVALS_NOT_WORK_FEASIBILITY',
                    other_weather_at_this_window='NOT_RESOLVED_FROM_DAILY_SUMMARIES',
                    work_duration_or_rainfast_interval='NOT_INFERRED',action_authorized=False)
        weather=candidate['weather']
        profile={k:{a:b for a,b in v.items() if a not in {'intervals'}}
            for k,v in weather.items() if isinstance(v,dict) and k!='provenance'}
        options.append(dict(candidate_id=candidate['candidate_id'],start=candidate['start'],end=candidate['end'],
            age_start_days=ages[0],age_end_days=ages[1],age_basis=request.age_basis,
            stored_input_age_arithmetic=dict(start_days=stored_ages[0],end_days=stored_ages[1]),
            age_status='PROSPECTIVE_SOWING_NOT_COMPLETED_EVENT' if prospective_sowing else 'RECOMPUTED_FROM_REPORTED_CROP_ANCHOR',
            schedule_choices=choices,source_selection=selected,source_mismatch_ids=mismatches,
            condition_checks=[_conditions(ref,checks[ref['fact_id']],request) for ref in references],
            context=context,weather_profile=profile,weather_provenance=deepcopy(weather.get('provenance')),
            rain_status=rain_status,rain_mm=weather['rain'].get('total') if rain_status=='VERIFIED_COMPLETE_RAINFALL_TOTAL' else None,
            native_zero_rain_windows=native_dry,
            comparison_blockers=blockers,unverified_application_conditions=gaps,
            status='SOURCE_CONDITIONAL_INFORMATION_ONLY',action_authorized=False))
    comparisons=[]
    for i,a in enumerate(options):
        for b in options[i+1:]:
            if a['comparison_blockers'] or b['comparison_blockers']:continue
            comparisons.append(dict(a=a['candidate_id'],b=b['candidate_id'],
                rainfall_difference_mm=a['rain_mm']-b['rain_mm'],
                lower_rain_candidate=a['candidate_id'] if a['rain_mm']<b['rain_mm'] else
                    b['candidate_id'] if b['rain_mm']<a['rain_mm'] else None,
                meaning='RAINFALL_AMOUNT_COMPARISON_ONLY_NOT_FEASIBILITY_OR_RECOMMENDATION',
                source_timing_recheck_required=bool(a['source_mismatch_ids'] or b['source_mismatch_ids']),
                action_authorized=False))
    return dict(stage='G5_OFFLINE_CANDIDATE_COMPARISON',input_work_intent=deepcopy(intent),options=options,
        prospective_sowing_anchor=prospective_sowing,
        rainfall_comparisons=comparisons,references=[dict(fact_id=r['fact_id'],source_id=r.get('source_id'),
            source_version_id=r.get('source_version_id'),locator=deepcopy(r.get('locator'))) for r in references],
        chosen_candidate=None,automatic_optimization=False,action_authorized=False,serving_changed=False)


def build_work_dossier(request, weather, hourly, *, reference_time, records, topics,
                       candidate_windows=None, following_days=2, requirements=()):
    """Create reference-only candidates from explicit clocks and trusted records.

    Caller loads source-bound records via the canonical loader. Horizons are an
    exploration budget, not agronomic deadlines. No candidate means no invented
    weather window; unknown conditions remain unknown on each source reference.
    """
    clock = _aware(reference_time)
    if request.advisory_usage_mode != "reference":
        raise ValueError("Work dossiers do not grant published action authority")
    if not isinstance(following_days, int) or isinstance(following_days, bool) or not 0 <= following_days <= 14:
        raise ValueError("Following-days budget must be an integer from 0 to 14")
    tasks = set(topics) & set(TASKS)
    references, rejected = [], []
    seen = set()
    for record in records:
        ref, error = _reference(record, request, tasks)
        if error:
            rejected.append(error)
        if ref and ref["fact_id"] not in seen:
            references.append(ref); seen.add(ref["fact_id"])
    references.sort(key=lambda ref: ref["fact_id"])
    if candidate_windows is None:
        left, right = _window(request, weather, None, None)
        candidate_windows = ([(left + timedelta(days=i), right + timedelta(days=i))
                              for i in range(following_days + 1)] if left and right and tasks else [])
    if len(candidate_windows) > 32:
        raise ValueError("Finite work dossier budget exceeded")
    weather_errors = []
    if hourly:
        if hourly.status not in {"available", "partial"} or hourly.cache_status == "stale":
            weather_errors.append("HOURLY_NOT_USABLE")
        if hourly.expires_at and hourly.expires_at <= clock:
            weather_errors.append("HOURLY_EXPIRED_AT_REFERENCE_CLOCK")
        if hourly.fetched_at and hourly.fetched_at > clock:
            weather_errors.append("HOURLY_FETCHED_AFTER_REFERENCE_CLOCK")
        if request.latitude != hourly.requested_latitude or request.longitude != hourly.requested_longitude:
            weather_errors.append("HOURLY_LOCATION_MISMATCH")
    points = hourly.points if hourly and not weather_errors else []
    # Declared missing variables cannot be resurrected by leftover values in a
    # partially populated transport. Other valid variables remain available.
    missing_fields = {
        "temperature_c": {"temperature", "temperature_c"},
        "relative_humidity_percent": {"humidity", "relative_humidity", "relative_humidity_percent"},
        "wind_speed_m_s": {"wind", "wind_speed", "wind_speed_m_s"},
        "wind_gust_m_s": {"gust", "wind_gust", "wind_gust_m_s"},
        "precipitation_mm": {"precipitation", "precipitation_mm"},
        "shortwave_radiation_w_m2": {"radiation", "shortwave_radiation", "shortwave_radiation_w_m2"},
        "et0_mm": {"et0", "et0_mm"},
    }
    declared_missing = set(hourly.missing_variables) if hourly else set()
    clear = {field: None for field, aliases in missing_fields.items() if aliases & declared_missing}
    if clear:
        points = [point.model_copy(update=clear) for point in points]
    candidates, windows_seen = [], set()
    for left, right in candidate_windows:
        _aware(left); _aware(right)
        if right <= left:
            raise ValueError("Candidate end must follow start")
        if (left, right) in windows_seen:
            continue
        windows_seen.add((left, right))
        age_start, age_end = _age(request, left, clock), _age(request, right - timedelta(microseconds=1), clock)
        shifted = request.model_copy(update={"crop_age_days": age_start,
            # Morphology observed today cannot confirm a future stage.
            **({"observed_true_leaves": None, "observed_height_cm": None, "growth_stage": None}
               if left.astimezone(LOCAL).date() != clock.astimezone(LOCAL).date() else {})})
        stage = resolve_lifecycle(shifted, {"mode": "reference", "records": records})
        summary = _hourly_period(points, left, right)
        summary["provenance"] = {"provider": hourly.provider if hourly else None,
            "fetched_at": hourly.fetched_at.isoformat() if hourly and hourly.fetched_at else None,
            "requested_latitude": hourly.requested_latitude if hourly else None,
            "requested_longitude": hourly.requested_longitude if hourly else None,
            "source_errors": weather_errors, "declared_missing_variables": sorted(declared_missing),
            "mos_separate": _mos_summary(weather, left, right)}
        checks = [_check(ref, shifted, age_start, age_end) for ref in references]
        candidates.append(dict(candidate_id="window-" + str(len(candidates) + 1),
            start=left.isoformat(), end=right.isoformat(), age_start_days=age_start, age_end_days=age_end,
            age_basis=request.age_basis, stage=stage, timing_checks=checks, weather=summary,
            condition_checks=[_conditions(ref, check, shifted) for ref, check in zip(references, checks)],
            runtime_eligible=False, status="REFERENCE_CANDIDATE_NOT_AUTHORIZED"))
        if request.field_observations is not None:
            candidates[-1]['reported_work_context'] = resolve_work_context(request, references,
                reference_time=clock, start=left, end=right)
    alternatives = []
    for ref in references:
        if ref["kind"] != "WORK_REFERENCE":
            continue
        matching = [c["candidate_id"] for c in candidates if any(check["fact_id"] == ref["fact_id"]
                    and check["status"] == "WITHIN_SOURCE_WINDOW" for check in c["timing_checks"])]
        if matching:
            alternatives.append(dict(fact_id=ref["fact_id"], candidate_ids=matching,
                meaning="AGE_WINDOW_MATCH_ONLY_OTHER_SOURCE_CONDITIONS_STILL_REQUIRED"))
    return dict(version=VERSION, mode="reference", crop_id=request.crop, tasks=sorted(tasks),
        reference_time=clock.isoformat(), references=references, excluded_references=rejected,
        candidates=candidates, age_window_alternatives=alternatives,
        environment_references=_environment_audit(requirements, request),
        primary_answer_changed=False, runtime_eligible=False,
        capabilities={"source_bound_age_arithmetic": True, "harvest_dependency_lookup": True,
            "source_instructions_and_conditions": True, "explicit_aftercare_only": True,
            "candidate_weather_summaries": True, "agronomic_weather_threshold_comparison": False,
            "best_window_selection": False, "dosage": False},
        limitations=["Matching a source age window does not confirm field readiness, dose, or a safe work window.",
                     "Harvest references are source-specific; no fixed near-harvest cutoff is invented.",
                     "Weather summaries retain native intervals and are not a water-balance calculation."])
