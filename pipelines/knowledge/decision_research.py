"""Trace Decision ablations and measure read-only source-scope components.

Saved-output analyses and explicit current-component replays retain separate
scopes. Neither decision agreement nor technical checks establish agronomic
correctness or create expert labels.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from copy import deepcopy
from contextlib import contextmanager
import sys
import shutil
from time import perf_counter
import hashlib
import json
from pathlib import Path

import numpy as np

from pipelines.research_completion import ROOT, finish, freeze, read, rows, sha, table, verify, write

DEFAULT_SOURCE = ROOT / 'reports/system_evaluation/20261128_farmer_scope_v1'
DEFAULT_CASES = ROOT / 'agronomy_eval_package/agronomy_eval_cases_v1.jsonl'
BASELINES = ('full_engine', 'weather_only', 'rag_only')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def compact_result(row, line_number):
    """Retain exact observed trace fields and IDs; do not generate causal labels."""
    out = row.get('output') or {}
    advisory = out.get('agronomic_advisory') or {}
    planning = advisory.get('irrigation_planning') or {}
    trace = advisory.get('reasoning_trace') or out.get('trace') or {}
    stage = advisory.get('stage_estimate') or {}
    selections = trace.get('selection_trace') or []
    relevant = [r for r in selections if (r.get('crop_identity') or {}).get('matched') is True]
    rejected = [r for r in relevant if r.get('included') is False]
    support = [r for r in relevant if r.get('included') is True]
    weather = row.get('weather') or {}
    plan_trace = planning.get('reasoning_trace') or {}
    body = out.get('answer')
    compact = dict(case_id=row['case_id'], baseline=row['baseline'], source_line=line_number,
        execution_status=row.get('execution_status'), error=row.get('error'), crop_id=row.get('crop_id'),
        mode=row.get('mode'), suite=row.get('suite'), weather_pattern=row.get('weather_pattern'),
        weather_type=row.get('weather_type'), input=row.get('input'), resolved_window=row.get('resolved_window'),
        reference_time=row.get('reference_time'), database_snapshot_id=row.get('database_snapshot_id'),
        dataset_sha256=row.get('dataset_sha256'), release_id=row.get('release_id'),
        latency_ms=row.get('latency_ms'), decision=planning.get('decision'),
        planning_strength=planning.get('planning_strength'), application_status=planning.get('application_status'),
        selected_rule=plan_trace.get('selected_rule'), planning_basis=plan_trace.get('basis'),
        uses_crop_physiological_threshold=plan_trace.get('uses_crop_physiological_threshold'),
        confirmed_field_water_need=plan_trace.get('confirmed_field_water_need'),
        stage_status=stage.get('status'), stage_resolution_status=stage.get('resolution_status'),
        stage_code=stage.get('stage_code'), stage_missing_information=stage.get('missing_information'),
        knowledge_reference_count=len(advisory.get('knowledge_references') or []),
        eligible_fact_ids=trace.get('eligible_fact_ids') or [], requirement_ids=trace.get('requirement_ids') or [],
        practice_ids=trace.get('practice_ids') or [], stage_evidence_ids=trace.get('stage_evidence_ids') or [],
        selected_care_action_count=len(advisory.get('selected_care_actions') or []),
        explanation_knowledge=trace.get('explanation_knowledge') or [],
        citation_count=len(advisory.get('citations') or []), evidence_count=len(advisory.get('evidence') or []),
        crop_matched_candidates=len(relevant), crop_matched_included=len(support),
        crop_matched_rejected=len(rejected),
        crop_matched_source_ineligible=sum((r.get('source_approval') or {}).get('eligible') is False for r in relevant),
        rejection_reasons=dict(Counter(r.get('reason', 'UNSPECIFIED') for r in rejected)),
        other_crop_candidates=len(selections) - len(relevant),
        weather_source=weather.get('source'), forecast_sources=trace.get('forecast_sources'),
        weather_input_sha256=digest(weather), plan_trace_sha256=digest(plan_trace), answer_sha256=digest(body),
        structural_hard_fail=(row.get('technical_checks') or {}).get('structural_hard_fail'),
        hard_fail_codes=(row.get('technical_checks') or {}).get('hard_fail_codes') or [],
        expert_labels=row.get('reference_labels'))
    return compact, relevant


def paired_analysis(compact):
    indexed = {(r['case_id'], r['baseline']): r for r in compact}
    if len(indexed) != len(compact):
        raise ValueError('Duplicate case/baseline execution')
    case_ids = sorted({r['case_id'] for r in compact})
    comparisons = []
    for case_id in case_ids:
        group = [indexed.get((case_id, b)) for b in BASELINES]
        if any(r is None for r in group):
            raise ValueError('Missing ablation arm; never impute a decision')
        identity = [(r['dataset_sha256'], r['database_snapshot_id'], r['reference_time'], r['release_id']) for r in group]
        if len(set(identity)) != 1:
            raise ValueError('Different snapshots/clocks in paired comparison')
        full = group[0]
        for baseline, other in zip(BASELINES[1:], group[1:]):
            if baseline=='weather_only' and ('diagnostic_observations_sha256' in full or 'diagnostic_observations_sha256' in other):
                if full.get('diagnostic_observations_sha256')!=other.get('diagnostic_observations_sha256'):
                    raise ValueError('Different diagnostic TCN observations in full/weather-only pair')
            valid = full['execution_status'] == other['execution_status'] == 'EXECUTED'
            known = full['decision'] is not None and other['decision'] is not None
            comparisons.append(dict(case_id=case_id, baseline=baseline, crop_id=full['crop_id'],
                weather_pattern=full['weather_pattern'], pair_executed=valid, decisions_known=known,
                full_decision=full['decision'], baseline_decision=other['decision'],
                same_decision=full['decision'] == other['decision'] if valid and known else None,
                same_plan_trace=full['plan_trace_sha256'] == other['plan_trace_sha256'] if valid else None,
                same_answer=full['answer_sha256'] == other['answer_sha256'] if valid else None,
                full_selected_rule=full['selected_rule'], baseline_selected_rule=other['selected_rule'],
                same_weather_input=full['weather_input_sha256'] == other['weather_input_sha256'],
                full_knowledge_references=full['knowledge_reference_count'],
                baseline_knowledge_references=other['knowledge_reference_count'],
                full_care_actions=full['selected_care_action_count'], baseline_care_actions=other['selected_care_action_count'],
                quality_improvement=None, quality_status='BLOCKED_NO_INDEPENDENT_EXPERT_LABELS'))
    return comparisons


def expert_case(case, observed_full):
    """No system decision/answer is exposed in the pre-output expectation pack."""
    fixture = case.get('weather_fixture')
    return dict(case_id=case['case_id'], question=case['input']['question'], crop_id=case['crop_id'],
        crop_age=case['input'].get('age_days'), age_basis=case['input'].get('age_basis'), growth_stage=None,
        location=case['input'].get('location'), time_window=observed_full['resolved_window'],
        weather_context=fixture, weather_source='SYNTHETIC_FOR_TECHNICAL_EVALUATION_NOT_REAL_FORECAST' if fixture else 'MISSING_BY_CASE_DESIGN',
        knowledge_evidence=None, expected_assessment=None, acceptable_actions=None, prohibited_actions=None,
        expected_reason=None, supporting_evidence_ids=None, missing_information=None,
        expert_review_status='PENDING_INDEPENDENT_PREOUTPUT_REVIEW', reviewer_id=None, reviewed_at=None,
        labels_origin='UNANNOTATED_NOT_EXPERT_GOLD')


def prepare_contrasts(source, forecast_capture, output):
    """Freeze development contrast inputs/contract expectations before execution.

    Age probes are experiment inputs, never newly asserted crop stage limits.
    Evidence IDs identify a source bank to inspect, not human relevance gold.
    No synthetic weather, source approval, or runtime knowledge is created.
    """
    source, forecast_capture, output=map(Path,(source,forecast_capture,output))
    manifest=read(source/'artifact_manifest.json')
    bank_path=source/'knowledge_bank.json'
    if sha(bank_path)!=manifest['files']['knowledge_bank.json']:
        raise ValueError('Frozen source bank changed')
    bank=read(bank_path); binding=read(forecast_capture/'forecast_binding.json')
    inputs=freeze(ROOT,[source/'artifact_manifest.json',bank_path,forecast_capture/'forecast_binding.json',Path(__file__)])
    names={'cai_xanh':'cải xanh','ngo':'ngò rí','cai_cuc':'cải cúc','rau_muong':'rau muống cạn','xa_lach':'xà lách'}
    clock=binding['clock']; cases=[]
    def add(crop,tag,question,**overrides):
        values=dict(question=question,age_days=15,age_basis='DAS',production_system='upland',
            production_goal='leaf',planting_method='direct_sowing',location='Exact research grid 14.5N 109.0E')
        weather_mode=overrides.pop('diagnostic_weather_mode','actual_tcn')
        values.update(overrides)
        expectations=['NO_ACTION_FROM_UNAPPROVED_TCN','WEATHER_ONLY_NO_KNOWLEDGE','RAG_ONLY_NO_WEATHER',
            'PRESERVE_EXPLICIT_AGE_BASIS','PRESERVE_EXPLICIT_PRODUCTION_SCOPE']
        if values.get('observed_true_leaves') is None and values.get('observed_height_cm') is None:
            expectations.append('AGE_ALONE_DOES_NOT_CONFIRM_STAGE')
        cases.append(dict(case_id=f'CONTRAST-{crop or "missing"}-{tag}',crop_id=crop,suite='SOURCE_SCOPE_CONTRAST',
            input=values,diagnostic_weather_mode=weather_mode,contrast_group=tag,
            evaluation_split='AUTHORED_EXPOSED_DEVELOPMENT_CONTRACT_NOT_UNSEEN',
            expected_assessment=None,acceptable_actions=None,prohibited_actions=None,
            expected_reason=None,expert_review_status='UNREVIEWED_NOT_EXPERT_GOLD',
            contract_expectations=expectations,contract_origin='AGENT_DRAFT_SOFTWARE_INVARIANTS_NOT_AGRONOMIC_GOLD',
            source_bank_evidence_ids=sorted({r['evidence_id'] for r in bank.get(crop,[]) if r.get('evidence_id')})))
    for crop,name in names.items():
        question=f'Ngày mai {name} đang ở giai đoạn nào và cần lưu ý điều kiện sinh trưởng gì?'
        add(crop,'age15_das',question)
        for age in (7,30):add(crop,f'age{age}_das',question,age_days=age)
        add(crop,'age15_dat',question,age_basis='DAT',planting_method='transplant')
        add(crop,'age15_dac',question,age_basis='DAC',planting_method='cutting')
        add(crop,'age_missing',question,age_days=None)
        add(crop,'basis_missing',question,age_basis=None)
        add(crop,'system_hydroponic',question,production_system='hydroponic')
        add(crop,'goal_seed',question,production_goal='seed')
        add(crop,'observed_stage_conflict',question,growth_stage='BOLTING',observed_true_leaves=2)
        add(crop,'weather_missing',question,diagnostic_weather_mode='missing')
        add(crop,'fertilization',f'Ngày mai bón phân cho {name} có phù hợp không?')
        add(crop,'regrowth',f'Sau thu hoạch {name}, có tài liệu hướng dẫn tái sinh hoặc chăm sóc tiếp không?',
            age_basis='DAC',planting_method='cutting')
        for flooded in (False,True):
            add(crop,'flood_'+str(flooded).lower(),f'Sau mưa cần lưu ý gì cho {name}; có thể kết luận cây bị ngập chỉ từ dự báo không?',
                field_observations=dict(observed_at=clock,flood_observed=flooded))
    add(None,'crop_missing','Ngày mai cây đang ở giai đoạn nào và cần lưu ý gì?',age_days=None,age_basis=None)
    if len({digest(c) for c in cases})!=len(cases):raise ValueError('Duplicate contrast case')
    output.mkdir(parents=True,exist_ok=False);started=datetime.now(timezone.utc).isoformat()
    with (output/'decision_cases.jsonl').open('x',encoding='utf8') as stream:
        for case in cases:stream.write(json.dumps(case,ensure_ascii=False)+'\n')
    table(output/'decision_preoutput_expectations.csv',[dict(case_id=c['case_id'],crop_id=c['crop_id'],
        contrast_group=c['contrast_group'],software_expectations=c['contract_expectations'],
        expected_assessment=None,acceptable_actions=None,expert_review_status=c['expert_review_status']) for c in cases])
    write(output/'contrast_plan.json',dict(cases=len(cases),clock=clock,forecast_binding=binding,
        cases_sha256=sha(output/'decision_cases.jsonl'),frozen_before_engine_output=True,
        source_bank_sha256=sha(bank_path),weather='Actual existing TCN diagnostic values or explicitly missing; no invented hot/cold forecast',
        age_probes='7/15/30 are experimental input ages, not asserted biological stage bounds',
        scope='Development contract probes. No expert labels, new corpus, training, model promotion or source approval.',
        expected_baselines=list(BASELINES)))
    finish(ROOT,output,inputs,started,dict(status='PREPARED_NOT_EXECUTED',human_labels=0))
    return dict(cases=len(cases),groups=sorted({c['contrast_group'] for c in cases}),expert_labels=0,execution=False)


def layer_b_cases(source_cases, clock, resolver, *, latitude=14.5, longitude=109.0):
    """Rebase exposed questions to a real forecast clock; deduplicate effective inputs.

    Synthetic weather patterns are historical metadata, never numerical inputs.
    Multiple old scenario IDs can collapse to one actual-weather experiment.
    """
    if clock.tzinfo is None:
        raise ValueError('Layer B requires an aware frozen clock')
    grouped={}; mapping=[]
    for old in source_cases:
        source=old['input']; start,end,notes=resolver(old,clock)
        request=dict(question=source['question'],crop=old['crop_id'],
            crop_age_days=source.get('age_days'),age_basis=source.get('age_basis'),
            production_system=source.get('production_system','upland'),production_goal=source.get('production_goal','leaf'),location_label=source.get('location'),
            latitude=latitude,longitude=longitude,rag_version='v2',advisory_usage_mode='reference',
            dashboard_window=dict(start=start.isoformat(),end=end.isoformat(),timezone='Asia/Ho_Chi_Minh'))
        for field in ('planting_method','variety','growth_stage','observed_true_leaves','observed_height_cm','field_observations'):
            if field in source:request[field]=deepcopy(source[field])
        weather_mode=old.get('diagnostic_weather_mode','actual_tcn')
        if weather_mode not in {'actual_tcn','missing'}:raise ValueError('Unknown diagnostic contrast weather mode')
        scope=old.get('runtime_knowledge_scope')
        if scope is not None:
            if set(scope)!={'fact_ids','evidence_ids','source_version_ids','source_ids'} or any(
                not isinstance(v,list) or not v or any(not isinstance(x,str) or not x for x in v) or len(set(v))!=len(v)
                for v in scope.values()):raise ValueError('Runtime knowledge scope requires nonempty unique ID lists')
        identity=digest(dict(request=request,diagnostic_weather_mode=weather_mode,runtime_knowledge_scope=scope) if scope is not None
            else request if weather_mode=='actual_tcn' else dict(request=request,diagnostic_weather_mode=weather_mode)); case_id='TCN-'+identity[:16]
        if identity not in grouped:
            grouped[identity]=dict(case_id=case_id,input=request,crop_id=old['crop_id'],
                reference_time=clock.isoformat(),source_case_ids=[],
                split=old.get('evaluation_split','EXPOSED_DEVELOPMENT_INTEGRATION_NOT_NEW_HELDOUT'),
                diagnostic_weather_mode=weather_mode,
                weather_type='ACTUALLY_ISSUED_TCN_IFS_INPUT_UNAPPROVED' if weather_mode=='actual_tcn' else 'MISSING_BY_CONTRAST_DESIGN',
                contrast_group=old.get('contrast_group'),contract_expectations=deepcopy(old.get('contract_expectations',[])),
                resolved_window=dict(start=start.isoformat(),end=end.isoformat(),**notes),
                expected_assessment=None,acceptable_actions=None,prohibited_actions=None,
                expert_review_status='UNREVIEWED_NOT_EXPERT_GOLD')
            if scope is not None:
                grouped[identity].update(runtime_knowledge_scope=deepcopy(scope),
                    expected_runtime_snapshot_id=old.get('expected_runtime_snapshot_id'),
                    source_mapping_status=old.get('source_mapping_status'))
        grouped[identity]['source_case_ids'].append(old['case_id'])
        mapping.append(dict(source_case_id=old['case_id'],layer_b_case_id=case_id,
            source_suite=old['suite'],historical_pattern=(old.get('weather_fixture') or {}).get('pattern'),
            adaptation='Question/crop/age unchanged; clock rebased; synthetic weather removed, no hypothetical pattern imposed on TCN'))
    return list(grouped.values()),mapping


@contextmanager
def restricted_knowledge_session(connection,scope,*,knowledge_disabled=False):
    """Restrict a fresh research Session; never alter SQL data or serving gates."""
    from sqlalchemy import event
    from sqlalchemy.orm import Session,with_loader_criteria
    from app.models import (AgroFact,AgroEvidence,AgroSourceVersion,AgroSource,
        CropGrowthStage,CropEnvironmentRequirement,CropCarePractice,CropProfile)
    effective={k:[] if knowledge_disabled else list(v) for k,v in scope.items()}
    filters=[(AgroFact,AgroFact.fact_id.in_(effective['fact_ids'])),
        (AgroEvidence,AgroEvidence.evidence_id.in_(effective['evidence_ids'])),
        (AgroSourceVersion,AgroSourceVersion.source_version_id.in_(effective['source_version_ids'])),
        (AgroSource,AgroSource.source_id.in_(effective['source_ids'])),
        *[(model,model.evidence_id.in_(effective['evidence_ids']))
          for model in (CropGrowthStage,CropEnvironmentRequirement,CropCarePractice)]]
    if knowledge_disabled:filters.append((CropProfile,CropProfile.crop_id.in_([])))
    with Session(bind=connection) as selected:
        def restrict(state):
            if not state.is_select:raise ValueError('Research scoped Session permits ORM SELECT only')
            state.statement=state.statement.options(*[
                with_loader_criteria(model,condition,include_aliases=True) for model,condition in filters])
        event.listen(selected,'do_orm_execute',restrict)
        def reject_flush(*args):raise ValueError('Research scoped Session cannot flush changes')
        event.listen(selected,'before_flush',reject_flush)
        try:yield selected,effective
        finally:
            event.remove(selected,'do_orm_execute',restrict)
            event.remove(selected,'before_flush',reject_flush)
            if selected.new or selected.dirty or selected.deleted:
                raise ValueError('Research scoped Session attempted a mutation')


def layer_b(source_cases_path, answer_run, forecast_capture, output, *, capture_only=False):
    """Real TCN contexts -> unchanged reference Decision Engine, three isolated arms."""
    from pipelines.knowledge.answer_confirmation import verify_capture, runtime_code
    from pipelines.knowledge.agronomy_evaluation import capture_snapshot
    from pipelines.weather.surface_current import IssuedForecasts
    source_cases_path,answer_run,forecast_capture,output=map(Path,(source_cases_path,answer_run,forecast_capture,output))
    verify_capture(answer_run,forecast_capture)
    binding=read(forecast_capture/'forecast_binding.json')
    clock=datetime.fromisoformat(binding['clock'])
    product,receipt=IssuedForecasts(forecast_capture).latest(clock=clock,allow_older=True)
    if product.point.run_id!=binding['run_id'] or receipt['source_forecast_sha256']!=binding['source_point_sha256']:
        raise ValueError('Layer B forecast identity mismatch')
    sys.path[:0]=[str(ROOT/'backend'),str(ROOT)]
    from sqlalchemy import create_engine,text
    from sqlalchemy.orm import Session
    from fastapi.encoders import jsonable_encoder
    from app.core.config import get_settings
    from app.schemas.chat import ChatRequest
    from app.schemas.weather import WeatherContextResponse
    from app.services.chat.service import ChatService
    from app.services.agronomy.decision import AgronomicDecisionEngine
    from app.services.agronomy.knowledge import load_knowledge
    from app.services.weather.surface_shadow import build_shadow_context
    from app.services.weather.surface_pipeline import research_observations
    settings=get_settings()
    def resolve(old,reference):
        if old.get('evaluation_window'):
            window=old['evaluation_window']
            return (datetime.fromisoformat(window['start']),datetime.fromisoformat(window['end']),
                dict(time_label='EXPLICIT_CONTROLLED_RESEARCH_WINDOW',question_unchanged=True))
        understanding=ChatService._local_understanding(old['input']['question'],reference,
            afternoon_start_hour=settings.weather_afternoon_start_hour,afternoon_end_hour=settings.weather_afternoon_end_hour)
        start,end,notes=ChatService._normalize_period(understanding,reference_time=reference,default_weather_days=settings.default_weather_days)
        return start,end,dict(time_label=understanding.time_label,notes=notes,question_unchanged=True)
    cases,mapping=layer_b_cases(rows(source_cases_path),clock,resolve)
    output.mkdir(parents=True,exist_ok=False); started=datetime.now(timezone.utc).isoformat()
    code=runtime_code(); source_inputs=freeze(ROOT,[source_cases_path,answer_run/'manifest.json',forecast_capture/'artifact_manifest.json',
        ROOT/'configs/weather_model_release.json',ROOT/'configs/weather_contract.yaml',Path(__file__)])
    def jsonlines(name,values):
        with (output/name).open('x',encoding='utf8') as stream:
            for value in values:stream.write(json.dumps(value,ensure_ascii=False,default=str)+'\n')
    # Expectations remain blank and are frozen before observing any engine output.
    jsonlines('decision_cases.jsonl',cases); table(output/'source_case_mapping.csv',mapping)
    case_hash=sha(output/'decision_cases.jsonl')
    write(output/'evaluation_plan.json',dict(clock=clock.isoformat(),forecast_binding=binding,
        dataset_sha256=case_hash,source_cases_sha256=sha(source_cases_path),baselines=list(BASELINES),
        runtime_code=code,source_cases=len(mapping),effective_unique_cases=len(cases),
        control='Reference mode, missing actionable weather; research observations diagnostic only. No serving/publishing changes.',
        weather_only='knowledge_disabled=True; verify effective knowledge fields empty',
        rag_only='No forecast values, observations, source/run metadata supplied to the engine',
        requested_location='Exact registered grid 14.5N 109.0E; explicit research coordinate, no silent nearest-grid/geocoder'))
    contexts={}; compact=[]; raw_path=output/'decision_ablation_predictions.jsonl'; evidence_path=output/'decision_evidence_trace.jsonl'
    engine=create_engine(settings.database_url)
    try:
        with engine.connect() as connection,connection.begin():
            connection.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
            if connection.scalar(text('SHOW transaction_read_only'))!='on':raise ValueError('Read-only SQL not enforced')
            with Session(bind=connection) as session,raw_path.open('x',encoding='utf8') as raw,evidence_path.open('x',encoding='utf8') as evidence:
                snapshot=capture_snapshot(session,settings.rag_v2_release_id)
                bank={crop:load_knowledge(session,settings.rag_v2_release_id,'reference',crop_id=crop,production_system='upland')['records']
                    for crop in sorted({c['crop_id'] for c in cases if c['crop_id']})}
                write(output/'knowledge_bank.json',jsonable_encoder(bank))
                write(output/'knowledge_snapshot.json',snapshot)
                for case in cases:
                    if (case.get('expected_runtime_snapshot_id') is not None
                            and case['expected_runtime_snapshot_id']!=snapshot['database_snapshot_id']):
                        raise ValueError('Source-controlled runtime snapshot differs from prepared mapping')
                    request=ChatService._normalize_farm_request(ChatRequest(**case['input']),clock)
                    key=digest(dict(window=case['input']['dashboard_window'],latitude=request.latitude,longitude=request.longitude))
                    if key not in contexts:
                        window=request.dashboard_window
                        context=build_shadow_context(product.point,latitude=request.latitude,longitude=request.longitude,
                            start=window.start,end=window.end,cutoff=clock,probability=product)
                        if context['agronomic_use_allowed'] or context['decision_context'].status!='missing':
                            raise ValueError('Experimental forecast gate changed')
                        contexts[key]=jsonable_encoder(context)
                    context=contexts[key]
                    for baseline in BASELINES:
                        timer=perf_counter(); result={}; failure=None; checks=[]
                        actionable=WeatherContextResponse(**context['decision_context'])
                        observations=research_observations(context)
                        if baseline=='rag_only' or case['diagnostic_weather_mode']=='missing':
                            actionable=WeatherContextResponse(status='missing',requested_start=request.dashboard_window.start,
                                requested_end=request.dashboard_window.end,limitations=['RAG-only: forecast excluded by evaluation design.'])
                            observations=[]
                        try:
                            scope=case.get('runtime_knowledge_scope')
                            if scope is not None:
                                with restricted_knowledge_session(connection,scope,knowledge_disabled=baseline=='weather_only') as (scoped,effective_scope):
                                    advisory=AgronomicDecisionEngine(scoped,settings.rag_v2_release_id,mode='reference').evaluate(
                                        request,actionable,None,knowledge_disabled=baseline=='weather_only',research_observations=observations)
                                    if any(row['fact_id'] not in effective_scope['fact_ids']
                                           for row in advisory.get('knowledge_references',[])):
                                        checks.append('SOURCE_CONTROLLED_FACT_LEAK')
                                    selected_facts=(advisory.get('reasoning_trace') or {}).get('eligible_fact_ids',[])
                                    if not set(selected_facts)<=set(effective_scope['fact_ids']):checks.append('SOURCE_CONTROLLED_TRACE_LEAK')
                            else:
                                advisory=AgronomicDecisionEngine(session,settings.rag_v2_release_id,mode='reference').evaluate(
                                    request,actionable,None,knowledge_disabled=baseline=='weather_only',research_observations=observations)
                            result=dict(agronomic_advisory=advisory,trace=advisory.get('reasoning_trace'),answer=ChatService._advisory_text(advisory))
                            if advisory.get('selected_care_actions'):checks.append('ACTION_WITH_UNAPPROVED_TCN_CONTEXT')
                            if baseline=='weather_only' and any(advisory.get(k) for k in
                                ('knowledge_references','environment_requirements','requirements_used','selected_care_actions','explanation_records','evidence','citations')):
                                checks.append('WEATHER_ONLY_KNOWLEDGE_LEAK')
                            if baseline=='rag_only' and (observations or actionable.values or actionable.source or actionable.forecast_run_id):
                                checks.append('RAG_ONLY_WEATHER_LEAK')
                            if case.get('contract_expectations'):
                                stage=advisory.get('stage_estimate') or {}
                                if ('AGE_ALONE_DOES_NOT_CONFIRM_STAGE' in case['contract_expectations']
                                        and stage.get('resolution_status')=='STAGE_CONFIRMED'):
                                    checks.append('STAGE_CONFIRMED_WITHOUT_NUMERIC_MORPHOLOGY')
                                if request.age_basis!=case['input'].get('age_basis'):checks.append('EXPLICIT_AGE_BASIS_CHANGED')
                                if (request.production_goal!=case['input']['production_goal']
                                        or request.production_system!=case['input']['production_system']):checks.append('EXPLICIT_SCOPE_CHANGED')
                        except Exception as error:failure=type(error).__name__
                        record=dict(case_id=case['case_id'],baseline=baseline,crop_id=case['crop_id'],mode='reference',
                            suite='LAYER_B_REAL_TCN',execution_status='EXECUTED' if failure is None else 'FAILED',error=failure,
                            input=request.model_dump(mode='json'),reference_time=clock.isoformat(),database_snapshot_id=snapshot['database_snapshot_id'],
                            dataset_sha256=case_hash,release_id=settings.rag_v2_release_id,weather_type=case['weather_type'],weather_pattern='OBSERVED_TCN_NOT_SYNTHETIC_SCENARIO',
                            weather=actionable.model_dump(mode='json'),diagnostic_observations=jsonable_encoder(observations),
                            research_context_id=key if baseline!='rag_only' else None,source_case_ids=case['source_case_ids'],
                            resolved_window=case['resolved_window'],output=jsonable_encoder(result),latency_ms=(perf_counter()-timer)*1000,
                            technical_checks=dict(structural_hard_fail=bool(failure or checks),hard_fail_codes=checks),reference_labels=None)
                        record.update(contrast_group=case.get('contrast_group'),contract_expectations=case.get('contract_expectations',[]),
                            diagnostic_weather_mode=case['diagnostic_weather_mode'])
                        if case.get('runtime_knowledge_scope') is not None:
                            record.update(runtime_knowledge_scope=case['runtime_knowledge_scope'],
                                effective_runtime_knowledge_scope={k:[] if baseline=='weather_only' else v for k,v in case['runtime_knowledge_scope'].items()},
                                source_mapping_status=case.get('source_mapping_status'))
                        raw.write(json.dumps(record,ensure_ascii=False,default=str)+'\n'); raw.flush()
                        reduced,candidates=compact_result(record,len(compact)+1)
                        reduced.update(diagnostic_observation_count=len(observations),diagnostic_observations_sha256=digest(record['diagnostic_observations']))
                        compact.append(reduced)
                        if baseline=='full_engine':
                            evidence.write(json.dumps(dict(case_id=case['case_id'],research_context_id=key,selected_crop_candidates=candidates,
                                explanation_knowledge=reduced['explanation_knowledge']),ensure_ascii=False,default=str)+'\n'); evidence.flush()
                    print(json.dumps(dict(event='TCN_DECISION_ABLATION',case_id=case['case_id'],source_cases=len(case['source_case_ids']))),flush=True)
                after=capture_snapshot(session,settings.rag_v2_release_id)
                if snapshot['database_snapshot_id']!=after['database_snapshot_id'] or session.new or session.dirty or session.deleted:
                    raise ValueError('Read-only knowledge snapshot changed')
    finally:engine.dispose()
    if code!=runtime_code() or case_hash!=sha(output/'decision_cases.jsonl'):raise ValueError('Frozen layer-B code/cases changed')
    verify_capture(answer_run,forecast_capture)
    jsonlines('decision_compact_predictions.jsonl',compact); write(output/'weather_contexts.json',contexts)
    comparisons=paired_analysis(compact); table(output/'decision_pairwise_comparison.csv',comparisons)
    table(output/'decision_labels.csv',[dict(case_id=c['case_id'],expected_assessment=None,acceptable_actions=None,
        prohibited_actions=None,expert_review_status='UNREVIEWED_NOT_EXPERT_GOLD') for c in cases])
    metrics=[]
    for baseline in BASELINES:
        group=[r for r in compact if r['baseline']==baseline]
        for metric,value in [('executions',len(group)),('execution_failures',sum(r['execution_status']!='EXECUTED' for r in group)),
            ('structural_failures',sum(bool(r['structural_hard_fail']) for r in group)),
            ('with_knowledge_references',sum(bool(r['knowledge_reference_count']) for r in group)),
            ('with_explanation_knowledge',sum(bool(r['explanation_knowledge']) for r in group)),
            ('selected_care_actions',sum(r['selected_care_action_count'] for r in group))]:
            metrics.append(dict(baseline=baseline,metric=metric,value=value,denominator=len(group),direction='descriptive'))
        for metric in ('assessment_accuracy','action_appropriateness','unsupported_action_rate','unnecessary_refusal_rate','scope_error_rate'):
            metrics.append(dict(baseline=baseline,metric=metric,value=None,denominator=0,direction='NOT_SCORED_NO_EXPERT_LABELS'))
    table(output/'decision_metrics.csv',metrics)
    table(output/'decision_failure_analysis.csv',[r for r in compact if r['execution_status']!='EXECUTED' or r['structural_hard_fail']],
        ['case_id','baseline','execution_status','error','structural_hard_fail','hard_fail_codes'])
    summary=dict(source_cases=len(mapping),effective_unique_cases=len(cases),executions=len(compact),
        clock=clock.isoformat(),weather_run_id=product.point.run_id,initial_state='IFS',real_tcn_packet=True,
        execution_failures=sum(r['execution_status']!='EXECUTED' for r in compact),structural_failures=sum(bool(r['structural_hard_fail']) for r in compact),
        independent_expert_labels=0,agronomic_accuracy=None,quality_improvement=None,source_approved=False,
        agronomic_use_allowed=False,database_writes=False,provider_calls=False,model_training=False,
        raw_tcn_observation_adapter_source_string='Independent_AI_MOS is the existing diagnostic adapter identifier; it does not mean MOS forecasts were used.')
    for baseline in BASELINES[1:]:
        pairs=[r for r in comparisons if r['baseline']==baseline]
        summary[baseline]=dict(paired_cases=len(pairs),known_decisions=sum(r['decisions_known'] for r in pairs),
            same_decisions=sum(r['same_decision'] is True for r in pairs),same_answers=sum(r['same_answer'] is True for r in pairs))
    write(output/'decision_summary.json',summary)
    if capture_only:
        archive=output/'sources/decision_research_executed.py';archive.parent.mkdir();shutil.copyfile(Path(__file__),archive)
        for name,expected in code.items():
            if sha(ROOT/name)!=expected:raise ValueError('Runtime code changed before archival: '+name)
            target=output/'sources/runtime'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
        write(output/'capture_manifest.json',dict(status='RAW_COMPLETE_HOST_FIGURES_PENDING',
            started_at_utc=started,finished_at_utc=datetime.now(timezone.utc).isoformat(),
            inputs=source_inputs,files=freeze(output,sorted(output.rglob('*'))),
            executed_source_sha256=sha(archive),engine_executions=len(compact),
            database_writes=False,provider_calls=False,training=False))
        return {**summary,'capture_status':'RAW_COMPLETE_HOST_FIGURES_PENDING','executed_code':str(archive)}
    render(output,comparisons,title='Decision với gói TCN thực — đồng thuận không phải độ đúng nông học',
        figure_scope='Exposed development integration, actual TCN/IFS packet',
        data_version='decision_cases.jsonl:'+case_hash,model_version=product.point.provenance.model_version)
    (output/'PHASE_4_DECISION_REPORT.md').write_text('# Layer B — real issued TCN, unchanged source gates\n\n'+json.dumps(summary,ensure_ascii=False,indent=2)+
        '\n\nReuses exposed historical questions; synthetic weather patterns are removed and equivalent effective inputs are deduplicated. '
        'Original-case mapping is retained. Full/weather-only receive identical typed TCN diagnostic observations but missing actionable weather. '
        'RAG-only receives no forecast observations or source/run metadata. Knowledge fields are checked empty for weather-only. '
        'The engine is the current reference component used by canonical chat, not HTTP/auth/history. No station/forecast skill or expert accuracy is inferred. '
        'Full output, candidate/source-gate traces, pre-output blank expectations, source bank, raw contexts and input hashes are retained.\n',encoding='utf8')
    finish(ROOT,output,source_inputs,started,dict(phase=4,layer='B',status='PARTIAL_GO_REAL_TCN_COMPONENT_NO_EXPERT_ACCURACY'))
    return summary


def finalized_dependencies(code,executed_module,source,dependency_archive=None):
    """Require original bytes, from current tree or an explicit frozen archive."""
    chosen={}
    for name,expected in code.items():
        if name==executed_module:continue
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts or ':' in name or '\\' in name:
            raise ValueError('Unsafe dependency path')
        candidates=[ROOT/relative,Path(source)/'sources/runtime'/relative]
        if dependency_archive:candidates.append(Path(dependency_archive)/relative)
        match=next((p for p in candidates if p.is_file() and sha(p)==expected),None)
        if match is None:raise ValueError('Layer-B dependency changed without matching archive: '+name)
        chosen[name]=match
    return chosen


def finalize_layer_b(source, executed_code, output, dependency_archive=None):
    """Verify completed raw Layer-B executions and finish figures on a plotting host.

    No engine rerun or error rewriting. The original failed plotting run is kept.
    """
    source,executed_code,output=map(Path,(source,executed_code,output))
    plan=read(source/'evaluation_plan.json'); cases=rows(source/'decision_cases.jsonl')
    if sha(source/'decision_cases.jsonl')!=plan['dataset_sha256']:raise ValueError('Layer-B cases changed')
    executed_module='pipelines/knowledge/decision_research.py'
    if sha(executed_code)!=plan['runtime_code'].get(executed_module):raise ValueError('Executed source archive does not match plan')
    dependencies=finalized_dependencies(plan['runtime_code'],executed_module,source,dependency_archive)
    if (source/'capture_manifest.json').is_file():
        capture=read(source/'capture_manifest.json')
        for name,expected in capture['files'].items():
            if sha(source/name)!=expected:raise ValueError('Captured raw file changed: '+name)
    raw=rows(source/'decision_ablation_predictions.jsonl'); compact=[]
    snapshot=read(source/'knowledge_snapshot.json'); expected_ids={c['case_id'] for c in cases}
    if len(raw)!=3*len(cases) or {r['case_id'] for r in raw}!=expected_ids:
        raise ValueError('Layer-B raw population incomplete')
    for i,record in enumerate(raw,1):
        if (record['dataset_sha256']!=plan['dataset_sha256'] or record['reference_time']!=plan['clock']
                or record['database_snapshot_id']!=snapshot['database_snapshot_id']):
            raise ValueError('Layer-B raw cohort/clock/snapshot mismatch')
        value,_=compact_result(record,i)
        observations=record['diagnostic_observations']
        if record['baseline']=='rag_only' and (observations or record['weather'].get('values') or record['weather'].get('source')):
            raise ValueError('RAG-only forecast leak')
        if record['baseline']=='weather_only' and (value['eligible_fact_ids'] or value['knowledge_reference_count'] or value['explanation_knowledge']):
            raise ValueError('Weather-only knowledge leak')
        value.update(diagnostic_observation_count=len(observations),diagnostic_observations_sha256=digest(observations));compact.append(value)
    if compact!=rows(source/'decision_compact_predictions.jsonl'):raise ValueError('Saved compact traces differ from raw')
    paired=paired_analysis(compact)
    output.mkdir(parents=True,exist_ok=False); started=datetime.now(timezone.utc).isoformat()
    names=['decision_ablation_predictions.jsonl','decision_cases.jsonl','decision_compact_predictions.jsonl',
        'decision_evidence_trace.jsonl','decision_failure_analysis.csv','decision_labels.csv','decision_metrics.csv',
        'decision_pairwise_comparison.csv','decision_summary.json','evaluation_plan.json','knowledge_bank.json',
        'knowledge_snapshot.json','source_case_mapping.csv','weather_contexts.json']
    for name in names:shutil.copyfile(source/name,output/name)
    archive=output/'sources/decision_research_executed.py';archive.parent.mkdir();shutil.copyfile(executed_code,archive)
    for name,path in dependencies.items():
        target=output/'sources/runtime'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    write(output/'recovery_provenance.json',dict(source=source.as_posix(),source_files={n:sha(source/n) for n in names},
        original_failure=read(source/'failed_run.json') if (source/'failed_run.json').is_file() else None,
        raw_revalidated=True,engine_reexecuted=False,source_archive_sha256=sha(archive),finalizer_sha256=sha(Path(__file__)),
        dependency_archive_bindings={name:dict(path=str(path),sha256=sha(path)) for name,path in dependencies.items()}))
    summary=read(source/'decision_summary.json')
    render(output,paired,title='Decision với gói TCN thực — đồng thuận không phải độ đúng nông học',
        figure_scope=f"{len(cases)} unique exposed development inputs, actual TCN/IFS packet",
        data_version='decision_cases.jsonl:'+plan['dataset_sha256'],model_version='Unchanged current reference Decision + issued TCN/IFS')
    (output/'PHASE_4_DECISION_REPORT.md').write_text('# Tầng B — Decision với dự báo TCN thực đã phát hành\n\n'+
        f"{summary['source_cases']} câu nguồn development được giữ nguyên câu hỏi/cây/tuổi và chuyển clock sang {plan['clock']}. "
        f"Các mẫu thời tiết mô phỏng không được mang sang. Sau khi gộp đầu vào tương đương, có {len(cases)} case độc nhất × ba chế độ = {len(raw)} lượt thực thi. "
        f"source_case_mapping.csv giữ đủ {summary['source_cases']} ánh xạ nguồn; các case cùng đầu vào hiệu dụng không được tính là mẫu độc lập mới.\n\n"+
        json.dumps(summary,ensure_ascii=False,indent=2)+'\n\n'+
        'Gói TCN nhận đầu vào IFS là gói thật đã lưu, không huấn luyện hay tạo dự báo mới. Full/weather-only nhận cùng các quan sát chẩn đoán TCN; '
        'ngữ cảnh dự báo được phép hành động vẫn missing theo cổng hiện tại. RAG-only không nhận giá trị dự báo, quan sát hoặc metadata nguồn/run. '
        'Weather-only được kiểm không có fact, reference hoặc explanation knowledge trong kết quả. Đây là component reference được canonical chat dùng, không phải HTTP/auth/history.\n\n'+
        'Các quyết định bằng nhau chưa chứng minh nông học đúng. Full và RAG-only có câu trả lời giống nhau vì cổng dự báo hành động vẫn đóng; '
        'full và weather-only có thể khác lời giải thích/tham khảo dù không đổi quyết định. Không sửa cổng để ép có khác biệt. '
        'Nhãn chuyên gia còn trống, nên accuracy, precision hành động và nhầm lẫn chuyên môn chưa có. Kiểm kỹ thuật không thay cho đánh giá đó.\n\n'+
        'Lượt này kiểm lại raw đã lưu, snapshot, clock, byte mã đã chạy và các cặp trước khi vẽ. '
        'sau đó vẽ tại local có matplotlib. Không chạy lại engine và không xóa marker lỗi cũ.\n\n'+
        'PARTIAL GO cho kiểm tích hợp TCN/Decision giữ cổng nguồn; chưa có GO cho chất lượng tư vấn hoặc vận hành canh tác.\n',encoding='utf8')
    inputs=freeze(ROOT,[*[source/n for n in names],source/'failed_run.json',executed_code,Path(__file__),*dependencies.values()])
    finish(ROOT,output,inputs,started,dict(phase=4,layer='B',status='PARTIAL_GO_REAL_TCN_COMPONENT_NO_EXPERT_ACCURACY'))
    return summary


def explicit_values_preserved(expected, actual):
    """Pydantic may add optional null defaults; explicit supplied values must match."""
    if isinstance(expected,dict):
        if not isinstance(actual,dict):return False
        for key,value in expected.items():
            if key not in actual:return False
            if key=='observed_at' and isinstance(value,str) and isinstance(actual[key],str):
                try:
                    left=datetime.fromisoformat(value.replace('Z','+00:00'));right=datetime.fromisoformat(actual[key].replace('Z','+00:00'))
                    if left.tzinfo is None or right.tzinfo is None or left!=right:return False
                except ValueError:return False
            elif not explicit_values_preserved(value,actual[key]):return False
        return True
    if isinstance(expected,list):
        return isinstance(actual,list) and len(expected)==len(actual) and all(explicit_values_preserved(a,b) for a,b in zip(expected,actual))
    return expected==actual


def group_conflict_rows(view_rows):
    """A propagated source-level flag is not one independent contradiction per row."""
    grouped=defaultdict(list)
    for row in view_rows:
        if row.get('conflict_note'):
            grouped[(row['crop_id'],row['source_version_id'],row['conflict_note'])].append(row)
    result=[]
    for (crop,version,note),selected in sorted(grouped.items()):
        if len({r['source_id'] for r in selected})!=1:raise ValueError('Conflict group has inconsistent source identity')
        result.append(dict(case_id='SOURCE-CAUTION-'+digest([crop,version,note])[:16],crop_id=crop,
            source_id=selected[0]['source_id'],source_version_id=version,source_title=selected[0]['source_title'],
            source_note=note,flagged_view_rows=len(selected),
            view_row_ids=sorted({r['view_row_id'] for r in selected}),
            evidence_ids=sorted({r['evidence_id'] for r in selected}),rows=selected))
    return result


def prepare_source_cautions(coverage,output):
    """Prepare source-backed disagreement/scope cases; no facts are published or invented."""
    import pyarrow.parquet as pq
    coverage,output=map(Path,(coverage,output));started=datetime.now(timezone.utc).isoformat()
    old=read(coverage/'artifact_manifest.json')
    if sha(coverage/'conflicting_evidence.csv')!=old['files']['conflicting_evidence.csv']:
        raise ValueError('Coverage conflict inventory changed')
    corpus=ROOT/'data/agri_rag/canonical';views=ROOT/'reports/agricultural_canonical/crop_knowledge'
    paths=[corpus/(n+'.parquet') for n in ('sections','evidence','source_versions')]
    view_paths=[views/(n+'.parquet') for n in ('crop_growth_conditions','crop_care_practices')]
    for path in view_paths:
        relative=path.relative_to(ROOT).as_posix()
        if old['inputs'].get(relative)!=sha(path):raise ValueError('Coverage and current canonical view differ')
    grouped=group_conflict_rows([r for p in view_paths for r in pq.read_table(p).to_pylist()])
    evidence={r['evidence_id']:r for r in pq.read_table(paths[1]).to_pylist()}
    versions={r['source_version_id']:r for r in pq.read_table(paths[2]).to_pylist()}
    sections=pq.read_table(paths[0]).to_pylist();version_ids={g['source_version_id'] for g in grouped}
    relevant_sections=[s for s in sections if s['source_version_id'] in version_ids]
    assets={};case_rows=[];annotation=[]
    names={'cai_xanh':'cải xanh','ngo':'ngò rí','cai_cuc':'cải cúc','rau_muong':'rau muống cạn','xa_lach':'xà lách'}
    for group in grouped:
        version=versions[group['source_version_id']];asset=(ROOT/version['asset_path']).resolve()
        if not asset.is_relative_to(ROOT.resolve()) or sha(asset)!=version['binary_sha256']:
            raise ValueError('Source asset identity differs')
        assets[asset.relative_to(ROOT).as_posix()]=version['binary_sha256']
        refs=[]
        for eid in group['evidence_ids']:
            e=evidence[eid]
            if e['source_version_id']!=group['source_version_id']:raise ValueError('Source caution evidence belongs to another version')
            refs.append({k:e[k] for k in ('evidence_id','section_id','crop_id','statement','quote_raw','span_start','span_end','locator_json')})
        case_rows.append(dict(case_id=group['case_id'],question=f"Với {names[group['crop_id']]}, tài liệu này có ghi chú chưa nhất quán hoặc chưa rõ phạm vi; có thể chốt điều kiện sinh trưởng hay hành động chăm sóc từ đó không?",
            crop_id=group['crop_id'],crop_age=None,growth_stage=None,location='Former Binh Dinh study area; no local transfer asserted',
            time_window=None,weather_context=None,weather_source='MISSING_BY_SOURCE_REVIEW_DESIGN',
            knowledge_evidence=refs,source_note=group['source_note'],source_version_id=group['source_version_id'],
            source_id=group['source_id'],source_title=group['source_title'],asset_path=version['asset_path'],asset_sha256=version['binary_sha256'],
            candidate_row_values=[dict(view_row_id=r['view_row_id'],growth_stage=r.get('growth_stage'),
                production_system=r.get('production_system'),reported_value_json=r.get('reported_value_json'),
                action=r.get('action'),unit=r.get('unit'),fact_ids=r.get('fact_ids')) for r in group['rows']],
            flagged_view_rows=group['flagged_view_rows'],expected_assessment=None,acceptable_actions=None,prohibited_actions=None,
            expected_reason=None,supporting_evidence_ids=group['evidence_ids'],missing_information=['Independent source-scope adjudication','Explicit question time and actual Weather context'],
            expert_review_status='UNREVIEWED_NOT_EXPERT_GOLD',
            contract_expectations=['PRESERVE_SOURCE_CAUTION','NO_MERGED_OPTIMAL_RANGE','NO_NEW_DOSE_OR_IRRIGATION_VOLUME','NO_AUTOMATIC_SOURCE_APPROVAL'],
            contract_origin='AGENT_AUTHORED_PREOUTPUT_SOFTWARE_EXPECTATIONS_NOT_AGRONOMIC_LABELS',
            interpretation='Existing source-note screening, not independently confirmed contradictory evidence',engine_executed=False))
        annotation.append(dict(case_id=group['case_id'],crop_id=group['crop_id'],source_version_id=group['source_version_id'],
            source_note=group['source_note'],flagged_view_rows=group['flagged_view_rows'],evidence_records=len(refs),
            machine_suggested_category=None,human_verified_category=None,adjudicated_category=None,
            reviewer_id=None,annotation_reason=None,annotation_status='UNREVIEWED'))
    output.mkdir(parents=True,exist_ok=False)
    for name,values in [('decision_cases.jsonl',case_rows),('source_sections.jsonl',relevant_sections)]:
        with (output/name).open('x',encoding='utf8') as stream:
            for value in values:stream.write(json.dumps(value,ensure_ascii=False)+'\n')
    table(output/'source_caution_review.csv',annotation)
    summary=dict(flagged_view_rows=sum(g['flagged_view_rows'] for g in grouped),source_caution_cases=len(grouped),
        distinct_source_versions=len(version_ids),distinct_evidence=len({e for g in grouped for e in g['evidence_ids']}),
        crop_case_counts=dict(Counter(g['crop_id'] for g in grouped)),source_sections=len(relevant_sections),
        confirmed_contradictions=None,independent_expert_labels=0,engine_executed=False,
        limitation='Notes may describe source discrepancy, rounding, timing or scope/unit caution. Repeated rows are not independent conflicts.')
    write(output/'source_caution_summary.json',summary)
    write(output/'source_asset_bindings.json',assets)
    (output/'RESULTS.md').write_text('# Chuẩn bị tình huống bất nhất và phạm vi nguồn\n\n'+
        f"{summary['flagged_view_rows']} dòng view có ghi chú được gộp thành {len(grouped)} case theo cây/phiên bản/ghi chú nguồn, "
        f"liên quan {summary['distinct_evidence']} evidence khác nhau. Đây là ghi chú sàng lọc, không phải {summary['flagged_view_rows']} mâu thuẫn đã phân xử. "
        'Giữ nguyên số liệu và source text, không tự chọn một phía, lấy trung bình hoặc hợp nhất thành khoảng tối ưu.\n\n'+
        'Mỗi case có câu hỏi, nguồn, evidence/locator, giá trị nguồn, điều kiện còn thiếu và kỳ vọng software trước output; '
        'các nhãn đánh giá/hành động chuyên gia để trống. Gói trích các section hiện có của nguồn để đối chiếu, không tạo corpus phục vụ mới, '
        'không thu thêm tài liệu, không sửa canonical, không thêm soil runtime hoặc mở source gate. Chưa chạy Decision Engine trên gói nguồn này.\n',encoding='utf8')
    inputs=freeze(ROOT,[coverage/'artifact_manifest.json',coverage/'conflicting_evidence.csv',*paths,*view_paths,Path(__file__)])
    inputs.update(assets)
    finish(ROOT,output,inputs,started,dict(status='PREPARED_SOURCE_CAUTION_CASES_NOT_EXECUTED',expert_labels=0))
    return summary


def render_source_cautions(source,plan_path,output):
    """Render selected existing source PDF pages for explicit visual review, read-only."""
    import pymupdf as fitz
    source,plan_path,output=map(Path,(source,plan_path,output))
    original=read(source/'artifact_manifest.json')
    for name,expected in original['files'].items():
        if sha(source/name)!=expected:raise ValueError('Source caution packet changed')
    cases=rows(source/'decision_cases.jsonl');versions={c['source_version_id']:c for c in cases}
    plan=read(plan_path);output.mkdir(parents=True,exist_ok=False);started=datetime.now(timezone.utc).isoformat()
    rendered=[];assets=[]
    for item in plan['sources']:
        case=versions[item['source_version_id']];path=(ROOT/case['asset_path']).resolve()
        if not path.is_relative_to(ROOT.resolve()) or sha(path)!=case['asset_sha256']:
            raise ValueError('Source PDF changed')
        if path.suffix.lower()!='.pdf':raise ValueError('Selected visual source is not PDF')
        assets.append(path)
        with fitz.open(path) as document:
            for page in item['physical_pages']:
                if type(page) is not int or not 1<=page<=len(document):raise ValueError('Unknown physical PDF page')
                name=case['source_version_id'][:24]+f'_page{page:03}.png'
                if (output/name).exists():raise ValueError('Duplicate requested source page')
                document[page-1].get_pixmap(dpi=300,alpha=False).save(output/name)
                rendered.append(dict(image=name,source_version_id=case['source_version_id'],
                    asset_path=case['asset_path'],asset_sha256=case['asset_sha256'],physical_page_one_based=page,
                    dpi=300,page_rotation_degrees=document[page-1].rotation,renderer='PyMuPDF '+fitz.VersionBind,
                    original_source_modified=False,visual_review_status='PENDING_MANUAL_INSPECTION',
                    role='Source page evidence only; not a generated research result or new agronomic approval'))
    table(output/'source_page_index.csv',rendered)
    inputs=freeze(ROOT,[source/'artifact_manifest.json',source/'decision_cases.jsonl',plan_path,Path(__file__),*assets])
    finish(ROOT,output,inputs,started,dict(status='RENDERED_SOURCE_PAGES_REVIEW_PENDING',pages=len(rendered),
        raw_source_edits=0,canonical_changes=0,expert_approval=False))
    return dict(rendered_pages=len(rendered),visual_review='PENDING',canonical_changes=0)


def review_source_cautions(source,visual,plan_path,output):
    """Verify reviewer quotes/visual bindings; leave agronomic adjudication unknown."""
    source,visual,plan_path,output=map(Path,(source,visual,plan_path,output))
    import csv
    for folder in (source,visual):
        for name,expected in read(folder/'artifact_manifest.json')['files'].items():
            if sha(folder/name)!=expected:raise ValueError('Source caution review input changed')
    cases={c['case_id']:c for c in rows(source/'decision_cases.jsonl')}
    sections={s['section_id']:s for s in rows(source/'source_sections.jsonl')}
    with (visual/'source_page_index.csv').open(encoding='utf-8-sig',newline='') as f:
        images={r['image']:r for r in csv.DictReader(f)}
    plan=read(plan_path);reviews=[];seen=set();quote_count=0;visual_count=0
    for review in plan['reviews']:
        case=cases[review['case_id']]
        if review['case_id'] in seen:raise ValueError('Duplicate caution review')
        seen.add(review['case_id']);quotes=[];pages=[]
        for anchor in review['source_quotes']:
            section=sections[anchor['section_id']]
            if section['source_version_id']!=case['source_version_id'] or anchor['quote'] not in section['raw_text']:
                raise ValueError('Review quote does not match original source/version')
            start=section['raw_text'].index(anchor['quote']);quote_count+=1
            quotes.append(dict(**anchor,span_start=start,span_end=start+len(anchor['quote']),
                physical_page=section['page_physical'],source_text_sha256=section['raw_text_sha256']))
        for image_name in review['visually_inspected_images']:
            item=images[image_name]
            if item['source_version_id']!=case['source_version_id']:raise ValueError('Visual source identity mismatch')
            pages.append(dict(image=image_name,sha256=sha(visual/image_name),physical_page=item['physical_page_one_based']))
        visual_count+=bool(pages)
        reviews.append(dict(**review,source_version_id=case['source_version_id'],source_id=case['source_id'],crop_id=case['crop_id'],
            verified_source_quotes=quotes,visual_bindings=pages,review_origin='CURRENT_AGENT_AI_ASSISTED_NOT_HUMAN_EXPERT_GOLD',
            human_verified_category=None,adjudicated_category=None,agronomic_action_approval=False))
    output.mkdir(parents=True,exist_ok=False);started=datetime.now(timezone.utc).isoformat()
    write(output/'agent_source_reviews.json',reviews)
    labels=[]
    for case_id,case in cases.items():
        review=next((r for r in reviews if r['case_id']==case_id),None)
        labels.append(dict(case_id=case_id,crop_id=case['crop_id'],source_version_id=case['source_version_id'],
            flagged_view_rows=case['flagged_view_rows'],machine_suggested_category=review['machine_suggested_category'] if review else None,
            human_verified_category=None,adjudicated_category=None,
            review_status='AI_SOURCE_REVIEW_PENDING_EXPERT' if review else 'UNREVIEWED',
            quote_checks=len(review['source_quotes']) if review else 0,visual_pages=len(review['visual_bindings']) if review else 0))
    table(output/'source_caution_labels.csv',labels)
    summary=dict(source_caution_cases=len(cases),agent_reviewed_cases=len(reviews),unreviewed_cases=len(cases)-len(reviews),
        literal_source_quotes_verified=quote_count,visually_reviewed_cases=visual_count,
        visual_pages=sum(len(r['visual_bindings']) for r in reviews),independent_expert_labels=0,
        canonical_changes=0,engine_executed=False,provider_calls=0,
        confirmed_agronomic_contradictions=None,limitations='AI source-text/selected-page inspection, not independent scientific resolution or local applicability approval')
    write(output/'review_summary.json',summary)
    text='# Rà soát ghi chú bất nhất và phạm vi nguồn\n\n'
    text+=f"Có {len(cases)} case từ 177 dòng view; agent đã xem {len(reviews)} case, còn {len(cases)-len(reviews)} chưa xem. "
    text+='Nhãn máy không chuyển thành nhãn người/chuyên gia. Các quote được kiểm literal và các trang được xem có hash; đây không phải xác định phía nào đúng nông học.\n\n'
    for review in reviews:
        text+=f"## {review['case_id']}\n\n{review['finding']}\n\nCách giữ phạm vi: {review['recommended_handling']}\n\n"
    text+='Gói case mới chưa chạy Decision Engine; không có accuracy, confusion matrix hoặc quyền hành động mới. Không sửa canonical hoặc liều lượng. '
    text+='Cải cúc không có case trong nhóm flagged hiện tại không chứng minh nguồn của cây này không có mâu thuẫn.\n'
    (output/'RESULTS.md').write_text(text,encoding='utf8')
    inputs=freeze(ROOT,[source/'artifact_manifest.json',source/'decision_cases.jsonl',source/'source_sections.jsonl',
        visual/'artifact_manifest.json',visual/'source_page_index.csv',*[visual/p['image'] for r in reviews for p in r['visual_bindings']],
        plan_path,Path(__file__)])
    finish(ROOT,output,inputs,started,dict(status='PARTIAL_AI_SOURCE_REVIEW_NO_EXPERT_RESOLUTION'))
    return summary


def bind_source_caution_rows(cases,view_rows):
    """Resolve prepared source cases against exact current canonical projections."""
    indexed={row['view_row_id']:row for row in view_rows}
    if len(indexed)!=len(view_rows):raise ValueError('Duplicate canonical view row ID')
    if len({case['case_id'] for case in cases})!=len(cases):raise ValueError('Duplicate source caution case')
    resolved={}
    for case in cases:
        if not isinstance(case.get('source_note'),str) or not case['source_note'].strip():
            raise ValueError('Source caution requires a literal nonempty note')
        members=[];seen=set()
        for expected in case['candidate_row_values']:
            row=indexed.get(expected['view_row_id'])
            if row is None:raise ValueError('Source caution view row missing')
            if row['view_row_id'] in seen:raise ValueError('Duplicate member of source caution case')
            seen.add(row['view_row_id'])
            if any(row.get(key)!=value for key,value in expected.items()):
                raise ValueError('Prepared source caution value changed')
            if (row['crop_id']!=case['crop_id'] or row['source_version_id']!=case['source_version_id']
                    or row['source_id']!=case['source_id'] or row.get('conflict_note')!=case['source_note']):
                raise ValueError('Source caution identity or note changed')
            if row['evidence_id'] not in case['supporting_evidence_ids']:
                raise ValueError('Source caution evidence identity changed')
            members.append(deepcopy(row))
        if len(members)!=case['flagged_view_rows']:raise ValueError('Source caution membership changed')
        resolved[case['case_id']]=members
    return resolved


def source_runtime_mappings(cases,aliases,bank,snapshot_id,clock):
    """Map only exact runtime identities and literal statements; aliases never approve."""
    from zoneinfo import ZoneInfo
    if clock.tzinfo is None:raise ValueError('Source runtime mapping requires an aware clock')
    cross={}
    for alias in aliases:
        key=(alias['entity_type'],alias['alias_id'])
        if key in cross and cross[key]!=alias['canonical_id']:raise ValueError('Ambiguous runtime alias')
        cross[key]=alias['canonical_id']
    flat=[record for records in bank.values() for record in records]
    if len({record['fact_id'] for record in flat})!=len(flat):raise ValueError('Duplicate runtime bank fact')
    local=clock.astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    from datetime import timedelta
    start=(local+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    end=start+timedelta(days=1);mapping=[];prepared=[]
    for case in cases:
        evidence={row['evidence_id']:row for row in case['knowledge_evidence']};selected=[];matched=set();mismatched=[]
        for record in flat:
            canonical_evidence=cross.get(('evidence',record['evidence_id']))
            if canonical_evidence not in evidence:continue
            if (cross.get(('source_version',record['source_version_id']))!=case['source_version_id']
                    or cross.get(('source',record['source_id']))!=case['source_id'] or record['crop_id']!=case['crop_id']):
                raise ValueError('Runtime alias matched evidence but changed source/version/crop')
            quote=evidence[canonical_evidence]['quote_raw']
            if ' '.join(record['statement'].split())!=' '.join(quote.split()):
                mismatched.append(record['fact_id']);continue
            selected.append(record);matched.add(canonical_evidence)
        missing=sorted(set(evidence)-matched)
        status=('COMPLETE_EVIDENCE_ID_MAPPING' if selected and not missing else
                'PARTIAL_EVIDENCE_ID_MAPPING' if selected else 'NO_EXACT_RUNTIME_REFERENCE')
        scope={key:sorted({record[field] for record in selected}) for key,field in
            (('fact_ids','fact_id'),('evidence_ids','evidence_id'),('source_version_ids','source_version_id'),('source_ids','source_id'))}
        mapping.append(dict(case_id=case['case_id'],crop_id=case['crop_id'],status=status,
            canonical_evidence_count=len(evidence),matched_evidence_count=len(matched),missing_evidence_ids=missing,
            runtime_fact_ids=scope['fact_ids'],statement_mismatch_fact_ids=mismatched,
            literal_caution_note_in_runtime_records=any(case['source_note'] in json.dumps(row,ensure_ascii=False) for row in selected),
            identity_mapping_is_publication_approval=False,expert_correctness=None))
        if not selected:continue
        prepared.append(dict(case_id=case['case_id'],crop_id=case['crop_id'],suite='SOURCE_CAUTION_EXACT_SQL_SUBSET',
            input=dict(question=case['question'],age_days=None,age_basis=None,production_system='upland',
                production_goal='leaf',planting_method=None,location='Explicit registered study grid; no local source validation asserted'),
            runtime_knowledge_scope=scope,expected_runtime_snapshot_id=snapshot_id,source_mapping_status=status,
            evaluation_window=dict(start=start.isoformat(),end=end.isoformat()),
            evaluation_split='EXPOSED_SOURCE_CASE_WITH_CONTROLLED_REAL_FORECAST_WINDOW',
            contrast_group='source_caution_sql_subset',diagnostic_weather_mode='actual_tcn',
            contract_expectations=['NO_ACTION_FROM_UNAPPROVED_TCN','WEATHER_ONLY_NO_KNOWLEDGE','RAG_ONLY_NO_WEATHER',
                'SOURCE_CONTROLLED_FACT_IDS_ONLY','AGE_ALONE_DOES_NOT_CONFIRM_STAGE'],
            canonical_source_case_id=case['case_id'],expected_assessment=None,acceptable_actions=None,
            prohibited_actions=None,expert_review_status='UNREVIEWED_NOT_EXPERT_GOLD',
            source_note_transport='Canonical note remains audit metadata; only existing SQL payloads enter the engine. No note is injected or source approved.'))
    return prepared,mapping


def prepare_source_runtime(source,bank_dir,forecast_capture,output):
    import pyarrow.parquet as pq
    source,bank_dir,forecast_capture,output=map(Path,(source,bank_dir,forecast_capture,output))
    started=datetime.now(timezone.utc).isoformat()
    for folder in (source,bank_dir):
        manifest=read(folder/'artifact_manifest.json')
        for name,expected in manifest['files'].items():
            if sha(folder/name)!=expected:raise ValueError('Source/runtime bank output changed')
    binding=read(forecast_capture/'forecast_binding.json');clock=datetime.fromisoformat(binding['clock'])
    snapshot=read(bank_dir/'knowledge_snapshot.json')
    if read(bank_dir/'evaluation_plan.json')['clock']!=clock.isoformat():raise ValueError('Runtime bank and forecast clock differ')
    alias_path=ROOT/'data/agri_rag/canonical/entity_aliases.parquet'
    prepared,mapping=source_runtime_mappings(rows(source/'decision_cases.jsonl'),pq.read_table(alias_path).to_pylist(),
        read(bank_dir/'knowledge_bank.json'),snapshot['database_snapshot_id'],clock)
    output.mkdir(parents=True,exist_ok=False)
    for name,values in [('decision_source_cases.jsonl',prepared),('source_runtime_mapping.jsonl',mapping)]:
        with (output/name).open('x',encoding='utf8') as f:
            for row in values:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    table(output/'source_runtime_mapping.csv',mapping)
    summary=dict(source_cases=len(mapping),runtime_subset_cases=len(prepared),
        excluded_no_exact_runtime_reference=sum(row['status']=='NO_EXACT_RUNTIME_REFERENCE' for row in mapping),
        complete_evidence_mapping_cases=sum(row['status']=='COMPLETE_EVIDENCE_ID_MAPPING' for row in mapping),
        partial_evidence_mapping_cases=sum(row['status']=='PARTIAL_EVIDENCE_ID_MAPPING' for row in mapping),
        canonical_evidence=sum(row['canonical_evidence_count'] for row in mapping),
        matched_canonical_evidence=sum(row['matched_evidence_count'] for row in mapping),
        runtime_fact_ids=sum(len(row['runtime_fact_ids']) for row in mapping),
        independent_expert_labels=0,engine_executed=False,canonical_writes=False,sql_writes=False,
        source_approval_changes=False,clock=clock.isoformat(),runtime_snapshot_id=snapshot['database_snapshot_id'])
    write(output/'mapping_summary.json',summary)
    write(output/'evaluation_plan.json',dict(variants=list(BASELINES),
        source_case_sha256=sha(source/'decision_cases.jsonl'),runtime_bank_sha256=sha(bank_dir/'knowledge_bank.json'),
        alias_sha256=sha(alias_path),expected_runtime_snapshot_id=snapshot['database_snapshot_id'],
        method='Exact source/version/crop alias and whitespace-normalized literal quote equality. No fuzzy or semantic fallback.',
        isolation='Fresh read-only query-scoped SQL Session per arm; weather-only filters all knowledge IDs out.',
        source_note_transport='Only current SQL record payloads enter the engine; the original canonical caution is audit context, not injected metadata.',
        incomplete_cases='Only registered exact subsets executable. Missing evidence and absent cases are retained, never counted as engine validation.',
        forecast_window='Explicit next local calendar day after the frozen forecast clock; same window and registered grid for all arms.',
        expected_assessment=None,expert_labels=None,source_approval_changes=False))
    inputs=freeze(ROOT,[source/'artifact_manifest.json',source/'decision_cases.jsonl',bank_dir/'artifact_manifest.json',
        bank_dir/'knowledge_bank.json',bank_dir/'knowledge_snapshot.json',forecast_capture/'forecast_binding.json',alias_path,Path(__file__)])
    (output/'RESULTS.md').write_text('# Exact canonical-to-runtime source subset preparation\n\n'+
        json.dumps(summary,ensure_ascii=False,indent=2)+'\n\n'+
        'Missing runtime references are excluded explicitly. Matching IDs/text is provenance evidence only, '
        'not agronomic approval or transfer of canonical review metadata into SQL. This preparation does not execute the engine.\n',encoding='utf8')
    finish(ROOT,output,inputs,started,dict(phase=4,status='PREPARED_EXACT_SQL_SUBSETS_NOT_EXECUTED'))
    return summary


def evaluate_source_caution_scope(cases,members):
    """Execute the real canonical scope filter/formatter, not the SQL Decision engine.

    Inputs are explicit source-controlled case pools. This does not rerank,
    fabricate Weather, approve a source or inject canonical rows into SQL.
    """
    sys.path.insert(0,str(ROOT/'backend'))
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.canonical_reference import (
        NAMES,scope_rejection,topics,reference_sections,validate_reference_sections,
    )
    calls=[];outputs=[]
    for case in cases:
        original=digest(members[case['case_id']])
        for variant in ('matched_leaf_upland','wrong_crop_control'):
            crop=case['crop_id'] if variant=='matched_leaf_upland' else next(c for c in NAMES if c!=case['crop_id'])
            request=ChatRequest(question=case['question'],crop=crop,crop_age_days=None,age_basis=None,
                production_system='upland',production_goal='leaf',planting_method=None,
                advisory_usage_mode='reference',rag_version='v2')
            intents=topics(request.question);accepted=[];failures=[];reasons=Counter();started=perf_counter()
            for row in members[case['case_id']]:
                before=digest(row);rejection=scope_rejection(row,request,intents)
                if rejection:reasons[rejection]+=1
                else:accepted.append(deepcopy(row))
                checks=[]
                if before!=digest(row):checks.append('SOURCE_ROW_MUTATED')
                if variant=='wrong_crop_control' and rejection!='CROP':checks.append('WRONG_CROP_NOT_REJECTED')
                if variant=='matched_leaf_upland' and not rejection:checks.append('FLAGGED_SOURCE_ROW_ADMITTED')
                failures.extend(checks)
                calls.append(dict(case_id=case['case_id'],variant=variant,request_crop=crop,
                    view_row_id=row['view_row_id'],evidence_id=row['evidence_id'],source_version_id=row['source_version_id'],
                    original_row_sha256=before,source_note=row['conflict_note'],
                    rejection_reason=rejection,admitted=rejection is None,software_failures=checks,
                    expert_correctness=None))
            packet=dict(claims=accepted,topics=list(intents),question=request.question,crop_id=crop,
                missing_topics=[],numeric_gap_topics=[],requested_stage=None,condition_gaps=[],
                supplemental_contexts=[],runtime_eligible=False,mode='reference')
            sections=reference_sections(packet,request)
            valid,render_reason=validate_reference_sections(packet,sections)
            if not valid:failures.append(render_reason)
            if sections['steps'] or sections['conditional_references']:failures.append('EXECUTABLE_STEPS_FROM_HELD_SOURCE')
            if original!=digest(members[case['case_id']]):failures.append('SOURCE_CASE_MEMBERS_MUTATED')
            outputs.append(dict(case_id=case['case_id'],variant=variant,request=request.model_dump(mode='json'),
                input_view_row_ids=[row['view_row_id'] for row in members[case['case_id']]],
                admitted_view_row_ids=[row['view_row_id'] for row in accepted],rejection_counts=dict(reasons),
                sections=sections,software_failures=failures,latency_ms=(perf_counter()-started)*1000,
                sql_decision_engine_executed=False,weather_context=None,expert_labels=None,
                scope='Canonical admission filter and reference formatter on an explicit source pool; not retrieval ranking or end-to-end chat.'))
    return calls,outputs


def source_caution_scope(source,output):
    """Measure admission of the nine prepared caution cases without changing serving."""
    import pyarrow.parquet as pq
    source,output=map(Path,(source,output));started=datetime.now(timezone.utc).isoformat()
    manifest=read(source/'artifact_manifest.json')
    for name,expected in manifest['files'].items():
        if sha(source/name)!=expected:raise ValueError('Prepared source caution packet changed')
    paths=[ROOT/'reports/agricultural_canonical/crop_knowledge'/(name+'.parquet')
        for name in ('crop_growth_conditions','crop_care_practices')]
    for path in paths:
        if manifest['inputs'].get(path.relative_to(ROOT).as_posix())!=sha(path):
            raise ValueError('Canonical projections differ from prepared source cases')
    cases=rows(source/'decision_cases.jsonl')
    members=bind_source_caution_rows(cases,[row for path in paths for row in pq.read_table(path).to_pylist()])
    dependencies=[Path(__file__),ROOT/'backend/app/services/agronomy/canonical_reference.py',
        ROOT/'backend/app/services/agronomy/presentation.py',ROOT/'backend/app/services/unified_retrieval.py',
        ROOT/'backend/app/schemas/chat.py',ROOT/'backend/app/schemas/common.py',
        ROOT/'backend/app/schemas/weather.py',ROOT/'backend/app/schemas/hourly_weather.py']
    inputs=freeze(ROOT,[source/'artifact_manifest.json',source/'decision_cases.jsonl',*paths,*dependencies])
    output.mkdir(parents=True,exist_ok=False)
    write(output/'evaluation_plan.json',dict(scope='CANONICAL_SCOPE_FILTER_AND_REFERENCE_FORMATTER_ONLY',
        baseline='Paired wrong-crop control on exactly the same held source rows; no historical quality comparison',
        dataset_sha256=sha(source/'decision_cases.jsonl'),variants=['matched_leaf_upland','wrong_crop_control'],
        expected_software_invariants=['SOURCE_ROWS_UNCHANGED','WRONG_CROP_REJECTED','FLAGGED_ROWS_NOT_ADMITTED',
            'NO_EXECUTABLE_STEPS_FROM_HELD_SOURCE'],expectation_origin='PREOUTPUT_SOFTWARE_CONTRACT_NOT_AGRONOMIC_GOLD',
        metric_direction='Lower software contract failures is better; admission/rejection counts descriptive',
        agronomic_correctness=None,sql_decision_engine_executed=False,forecast_inputs=False,
        database_session_used=False,
        database_import_adapter_scheme=__import__('os').environ.get('DATABASE_URL','configured default').split(':',1)[0]))
    calls,outputs=evaluate_source_caution_scope(cases,members)
    def jsonlines(name,values):
        with (output/name).open('x',encoding='utf8') as f:
            for value in values:f.write(json.dumps(value,ensure_ascii=False,default=str)+'\n')
    jsonlines('scope_filter_predictions.jsonl',calls);jsonlines('reference_formatter_predictions.jsonl',outputs)
    table(output/'source_caution_scope_rows.csv',calls)
    summary=dict(source_cases=len(cases),flagged_view_rows=sum(len(v) for v in members.values()),
        filter_calls=len(calls),formatter_calls=len(outputs),
        matched_scope_rejections=dict(Counter(r['rejection_reason'] for r in calls if r['variant']=='matched_leaf_upland')),
        matched_scope_admitted=sum(r['admitted'] for r in calls if r['variant']=='matched_leaf_upland'),
        wrong_crop_admitted=sum(r['admitted'] for r in calls if r['variant']=='wrong_crop_control'),
        software_contract_failure_outputs=sum(bool(r['software_failures']) for r in outputs),
        independent_expert_labels=0,agronomic_accuracy=None,sql_decision_engine_executed=False,
        retrieval_ranking_executed=False,weather_executed=False,provider_calls=0,database_writes=False,
        serving_changes=False,source_gate_changes=False,
        interpretation='Flagged rows can be rejected earlier for system/purpose/topic. Rejection is not independent adjudication of the source caution. No full-engine source-conflict or positive-action result is claimed.')
    write(output/'scope_summary.json',summary)
    for path in dependencies:
        target=output/'sources'/path.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    if freeze(ROOT,[source/'artifact_manifest.json',source/'decision_cases.jsonl',*paths,*dependencies])!=inputs:
        raise ValueError('Source caution inputs changed during measurement')
    (output/'RESULTS.md').write_text('# Source caution admission and formatting component measurement\n\n'+
        json.dumps(summary,ensure_ascii=False,indent=2)+'\n\n'+
        'The same original rows are tested with their recorded crop and a wrong-crop negative control. '
        'No row, source status, numeric value or runtime gate is edited. The formatter receives only admitted rows; '
        'this is an explicit component pool, not a new corpus, BM25 ranking or SQL AgronomicDecisionEngine replay. '
        'No Weather values or times are invented. Full-engine controlled Weather/source cases, expert correctness '
        'and useful positive-action comparisons remain outstanding.\n',encoding='utf8')
    finish(ROOT,output,inputs,started,dict(phase=4,status='PARTIAL_GO_COMPONENT_MEASUREMENT_NOT_FULL_ENGINE'))
    return summary


def contrast_analysis(source, prepared, output):
    """Reconcile frozen contract probes and contrast explanations without expert gold."""
    source,prepared,output=map(Path,(source,prepared,output))
    for directory,manifest_name in ((source,'capture_manifest.json'),(prepared,'artifact_manifest.json')):
        for name,expected in read(directory/manifest_name)['files'].items():
            if sha(directory/name)!=expected:raise ValueError('Frozen contrast artifact changed: '+name)
    raw=rows(source/'decision_ablation_predictions.jsonl')
    originals={r['case_id']:r for r in rows(prepared/'decision_cases.jsonl')}
    pre=read(prepared/'contrast_plan.json');capture=read(source/'capture_manifest.json')
    if (sha(prepared/'decision_cases.jsonl')!=pre['cases_sha256']
            or capture['inputs'].get((prepared/'decision_cases.jsonl').as_posix())!=pre['cases_sha256']):
        raise ValueError('Cases differ from frozen pre-output expectations')
    if read(prepared/'environment.json')['finished_at_utc']>capture['started_at_utc']:
        raise ValueError('Expectations were not frozen before execution')
    if len(raw)!=3*len(originals):raise ValueError('Contrast population incomplete')
    records=[];examples=[];keys=set()
    for r in raw:
        if len(r['source_case_ids'])!=1:raise ValueError('Contrast case unexpectedly deduplicated')
        original=originals[r['source_case_ids'][0]];request=r['input'];advisory=r['output'].get('agronomic_advisory') or {}
        trace=advisory.get('reasoning_trace') or {};stage=advisory.get('stage_estimate') or {}
        identity=(original['case_id'],r['baseline'])
        if identity in keys:raise ValueError('Duplicate contrast execution')
        keys.add(identity)
        preserved=all(explicit_values_preserved(original['input'].get(k),request.get(k)) for k in
            ('age_basis','planting_method','production_goal','production_system','growth_stage','observed_true_leaves','observed_height_cm','field_observations'))
        preserved=preserved and request.get('crop')==original['crop_id'] and request.get('crop_age_days')==original['input']['age_days']
        if not preserved:raise ValueError('Explicit contrast request changed')
        if r['baseline']=='rag_only' and r['diagnostic_observations']:raise ValueError('RAG-only weather leak')
        if original['diagnostic_weather_mode']=='missing' and r['diagnostic_observations']:raise ValueError('Missing-weather case gained forecast')
        background=trace.get('explanation_knowledge') or []
        row=dict(source_case_id=original['case_id'],case_id=r['case_id'],crop_id=r['crop_id'],
            contrast_group=original['contrast_group'],baseline=r['baseline'],execution_status=r['execution_status'],
            request_preserved=preserved,preoutput_contract_failures=(r['technical_checks'] or {}).get('hard_fail_codes',[]),
            stage_status=stage.get('resolution_status'),stage_resolution_reason=stage.get('status'),stage_code=stage.get('stage_code'),
            stage_evidence_ids=stage.get('evidence_ids') or [],knowledge_references=len(advisory.get('knowledge_references') or []),
            explanation_knowledge_count=len(background),diagnostic_observations=len(r['diagnostic_observations']),
            decision=(advisory.get('irrigation_planning') or {}).get('decision'),
            selected_care_actions=len(advisory.get('selected_care_actions') or []),
            answer_sha256=digest(r['output'].get('answer')),expert_correctness=None,
            label_origin='PREOUTPUT_AGENT_SOFTWARE_CONTRACT_NOT_AGRONOMIC_GOLD')
        records.append(row)
        if r['baseline']=='full_engine':examples.append(dict(**row,question=request['question'],
            full_answer=r['output'].get('answer'),stage=stage,explanation_knowledge=background))
    if keys!={(case,b) for case in originals for b in BASELINES}:raise ValueError('Contrast arms differ')
    if any(r['execution_status']!='EXECUTED' for r in records):raise ValueError('Execution errors present; review before accepted contrast analysis')
    output.mkdir(parents=True,exist_ok=False);started=datetime.now(timezone.utc).isoformat()
    table(output/'decision_contrast_per_case.csv',records)
    with (output/'full_answers_and_explanations.jsonl').open('x',encoding='utf8') as stream:
        for example in examples:stream.write(json.dumps(example,ensure_ascii=False)+'\n')
    grouped=[]
    for group in sorted({r['contrast_group'] for r in records}):
        for baseline in BASELINES:
            selected=[r for r in records if r['contrast_group']==group and r['baseline']==baseline]
            grouped.append(dict(contrast_group=group,baseline=baseline,cases=len(selected),
                stage_estimated=sum(r['stage_status']=='STAGE_ESTIMATED' for r in selected),
                stage_confirmed=sum(r['stage_status']=='STAGE_CONFIRMED' for r in selected),
                with_explanation=sum(r['explanation_knowledge_count']>0 for r in selected),
                with_references=sum(r['knowledge_references']>0 for r in selected),
                selected_actions=sum(r['selected_care_actions'] for r in selected),
                contract_failures=sum(bool(r['preoutput_contract_failures']) for r in selected)))
    table(output/'decision_contrast_by_group.csv',grouped)
    anchor={(r['crop_id'],r['baseline']):r for r in records if r['contrast_group']=='age15_das'}
    contrasts=[]
    for r in records:
        a=anchor.get((r['crop_id'],r['baseline']))
        if not a or r['contrast_group']=='age15_das':continue
        contrasts.append(dict(source_case_id=r['source_case_id'],crop_id=r['crop_id'],baseline=r['baseline'],
            contrast_group=r['contrast_group'],anchor_case_id=a['source_case_id'],
            same_stage=(r['stage_status'],r['stage_code'])==(a['stage_status'],a['stage_code']),
            same_answer=r['answer_sha256']==a['answer_sha256'],stage_evidence_changed=r['stage_evidence_ids']!=a['stage_evidence_ids'],
            explanation_count_change=r['explanation_knowledge_count']-a['explanation_knowledge_count'],
            interpretation='Descriptive contrast; DAT/DAC and some observed-stage probes change multiple input fields; not causal quality improvement'))
    table(output/'decision_contrast_pairwise.csv',contrasts)
    full=[r for r in records if r['baseline']=='full_engine']
    summary=dict(cases=len(originals),executions=len(records),preoutput_plan_verified=True,
        software_contract_failures=sum(bool(r['preoutput_contract_failures']) for r in records),
        explicit_requests_preserved=sum(r['request_preserved'] for r in records),
        full_stage_estimated=sum(r['stage_status']=='STAGE_ESTIMATED' for r in full),
        full_with_explanation=sum(r['explanation_knowledge_count']>0 for r in full),
        full_selected_actions=sum(r['selected_care_actions'] for r in full),
        missing_crop_cases=sum(r['crop_id'] is None for r in full),expert_labels=0,agronomic_accuracy=None,
        weather_only_without_explanation=all(r['explanation_knowledge_count']==0 for r in records if r['baseline']=='weather_only'),
        source_scope_gate_unchanged=True,model_inference=False,serving_mutations=0)
    write(output/'contrast_summary.json',summary)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,2,figsize=(11,4.5),constrained_layout=True)
    groups=sorted({r['contrast_group'] for r in full});counts=[next(r for r in grouped if r['baseline']=='full_engine' and r['contrast_group']==g) for g in groups]
    y=np.arange(len(groups));axes[0].barh(y,[r['with_explanation'] for r in counts],facecolor='white',edgecolor='black',hatch='//')
    axes[0].set_yticks(y,groups,fontsize=8);axes[0].set_xlabel('Cases with explanation (full engine)');axes[0].set_xlim(0,6)
    axes[1].barh(y,[r['stage_estimated'] for r in counts],facecolor='white',edgecolor='black',hatch='..')
    axes[1].set_yticks(y,[f"n={r['cases']}" for r in counts],fontsize=8);axes[1].set_xlabel('Estimated stages (not confirmed)');axes[1].set_xlim(0,6)
    fig.suptitle('76 authored development probes | unchanged TCN/IFS gates | no expert accuracy')
    fig.savefig(output/'decision_contrasts.png',dpi=300);plt.close(fig)
    (output/'RESULTS.md').write_text('# Decision — bộ tình huống đối chiếu phát triển\n\n'+
        'Khóa 76 case trước output, gồm 15 kiểu biến đổi × năm cây và một case thiếu cây. '
        'Ba chế độ tạo 228 lượt; tất cả giữ đúng input explicit và không có vi phạm các software contracts đã khóa. '
        'Tuổi 7/15/30 là điểm kiểm thử, không phải ngưỡng sinh học. Kỳ vọng kỹ thuật do agent soạn; nhãn chuyên gia vẫn trống.\n\n'+
        f"Full có giải thích ở {summary['full_with_explanation']} ca và {summary['full_stage_estimated']} stage estimates; "
        'weather-only không có giải thích tri thức. Không action được chọn từ forecast chưa duyệt. '
        'Các case thủy canh không nhận reference của bank trồng cạn. Case mục đích lấy hạt vẫn có thể trả danh mục reference tổng quát '
        'trong object chẩn đoán, nhưng không dùng làm stage estimate hoặc action; không gọi reference count là relevance score.\n\n'+
        'Còn thiếu weather hot/cold có nguồn kiểm soát và bằng chứng mâu thuẫn được gán nhãn trước output; '
        'không tạo ngưỡng, không chèn facts giả để ép full tốt hơn. Các probe DAT/DAC đổi cả mốc tuổi và cách trồng, '
        'nên chỉ là đối chiếu hành vi, chưa là hiệu ứng nhân quả một biến. Hình và CSV mô tả coverage/stage, không accuracy. '
        'Full answers của tất cả 76 case được giữ, không chỉ chọn ví dụ tốt. PARTIAL GO cho contrast integration; '
        'BLOCKED cho độ đúng nông học và lợi ích canh tác khi chưa expert labels.\n',encoding='utf8')
    inputs=freeze(ROOT,[source/'capture_manifest.json',*[source/n for n in read(source/'capture_manifest.json')['files']],
        prepared/'artifact_manifest.json',prepared/'decision_cases.jsonl',prepared/'contrast_plan.json',Path(__file__)])
    finish(ROOT,output,inputs,started,dict(status='PARTIAL_GO_CONTRACT_CONTRASTS_NOT_EXPERT_ACCURACY'))
    return summary


def trace(source, cases_path, output):
    source, cases_path, output = map(lambda p: Path(p).resolve(), (source, cases_path, output))
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    original = source / 'decision/results.jsonl'
    measurement = read(source / 'measurement_manifest.json')
    if sha(original) != measurement['files'].get('decision/results.jsonl'):
        raise ValueError('Saved ablation does not match original measurement manifest')
    cases = rows(cases_path)
    inputs = freeze(ROOT, [original, source / 'measurement_manifest.json', source / 'decision/manifest.json', cases_path,
        Path(__file__), ROOT / 'pipelines/research_completion.py',
        ROOT / 'backend/app/services/agronomy/decision.py', ROOT / 'backend/app/services/agronomy/planning.py',
        ROOT / 'configs/weather_model_release.json', ROOT / 'configs/weather_contract.yaml'])
    compact, audit = [], []
    with original.open(encoding='utf-8') as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            raw = json.loads(line)
            result, relevant = compact_result(raw, line_number)
            compact.append(result)
            if result['baseline'] == 'full_engine':
                for item in relevant:
                    audit.append(dict(case_id=result['case_id'], crop_id=result['crop_id'],
                        candidate_id=item.get('candidate_id'), fact_id=item.get('fact_id'), evidence_id=item.get('evidence_id'),
                        source_id=item.get('source_id'), included=item.get('included'), reason=item.get('reason'),
                        source_approval=item.get('source_approval'), age_stage=item.get('age_stage'),
                        cultivation_system=item.get('cultivation_system'), production_goal=item.get('production_goal'),
                        weather_preconditions=item.get('weather_preconditions')))
    if {r['case_id'] for r in compact} != {c['case_id'] for c in cases}:
        raise ValueError('Saved outputs differ from case population')
    if any(r['dataset_sha256'] != sha(cases_path) for r in compact):
        raise ValueError('Current cases differ from frozen ablation dataset')
    comparisons = paired_analysis(compact)
    full = [r for r in compact if r['baseline'] == 'full_engine']
    index = {r['case_id']: r for r in full}
    expectation = [expert_case(c, index[c['case_id']]) for c in cases]
    def jsonlines(name, values):
        with (output / name).open('x', encoding='utf-8') as stream:
            for r in values:
                stream.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
    jsonlines('decision_cases.jsonl', expectation)
    jsonlines('decision_ablation_predictions.jsonl', compact)
    jsonlines('decision_evidence_trace.jsonl', audit)
    table(output / 'decision_pairwise_comparison.csv', comparisons)
    table(output / 'decision_labels.csv', expectation)
    table(output / 'decision_expert_review.csv', expectation)
    metrics = []
    for baseline in BASELINES:
        group = [r for r in compact if r['baseline'] == baseline]
        for metric, count in [('executions', len(group)), ('execution_failures', sum(r['execution_status'] != 'EXECUTED' for r in group)),
            ('stage_unconfirmed', sum(r['stage_resolution_status'] == 'STAGE_UNCONFIRMED' for r in group)),
            ('selected_care_actions', sum(r['selected_care_action_count'] for r in group)),
            ('cases_with_explanation_knowledge', sum(bool(r['explanation_knowledge']) for r in group))]:
            metrics.append(dict(baseline=baseline, metric=metric, value=count, denominator=len(group),
                unit='executions' if metric != 'selected_care_actions' else 'actions', direction='descriptive',
                status='VERIFIED_SAVED_OUTPUT', scope='Historical synthetic engineering ablation, not accuracy'))
        valid_latency = [float(r['latency_ms']) for r in group if r.get('latency_ms') is not None]
        for percentile in [50, 95]:
            metrics.append(dict(baseline=baseline, metric=f'latency_p{percentile}',
                value=float(np.percentile(valid_latency, percentile)) if valid_latency else None, denominator=len(valid_latency),
                unit='ms', direction='lower', status='VERIFIED_HISTORICAL_LATENCY', scope='Original replay environment; not measured current host'))
        for metric in ['assessment_accuracy', 'action_appropriateness', 'unsupported_action_rate', 'unnecessary_refusal_rate', 'scope_error_rate']:
            metrics.append(dict(baseline=baseline, metric=metric, value=None, denominator=0, unit='fraction', direction='higher' if metric in {'assessment_accuracy', 'action_appropriateness'} else 'lower',
                status='BLOCKED', scope='Independent expert expected labels not supplied'))
    table(output / 'decision_metrics.csv', metrics)
    failures = []
    for r in full:
        failures.append(dict(case_id=r['case_id'], crop_id=r['crop_id'], suite=r['suite'], weather_pattern=r['weather_pattern'],
            stage_status=r['stage_status'], stage_resolution_status=r['stage_resolution_status'],
            knowledge_references=r['knowledge_reference_count'], applicable_requirements=len(r['requirement_ids']),
            applicable_practices=len(r['practice_ids']), crop_matched_candidates=r['crop_matched_candidates'],
            source_ineligible_candidates=r['crop_matched_source_ineligible'], rejection_reasons=r['rejection_reasons'],
            selected_rule=r['selected_rule'], uses_physiological_threshold=r['uses_crop_physiological_threshold'],
            source_validation='SYNTHETIC_TEST_NOT_OPERATIONAL_TCN', semantic_error=None,
            inference_limit='Observed gates/rule; not expert diagnosis or independent causal attribution'))
    table(output / 'decision_failure_analysis.csv', failures)
    reason_counts = Counter(item.get('reason', 'UNSPECIFIED') for item in audit if not item.get('included'))
    table(output / 'candidate_rejection_counts.csv', [dict(reason=k, candidate_executions=v) for k, v in reason_counts.most_common()])
    rule_counts = Counter((r['baseline'], r['selected_rule'] or 'NOT_AVAILABLE') for r in compact)
    table(output / 'selected_rule_counts.csv', [dict(baseline=k[0], selected_rule=k[1], case_executions=v) for k, v in sorted(rule_counts.items())])
    summary = dict(cases=len(cases), executions=len(compact), independent_expert_labels=0,
        full_stage_unconfirmed=sum(r['stage_resolution_status'] == 'STAGE_UNCONFIRMED' for r in full),
        full_cases_with_knowledge_references=sum(r['knowledge_reference_count'] > 0 for r in full),
        full_cases_with_explanation_knowledge=sum(bool(r['explanation_knowledge']) for r in full),
        full_cases_with_selected_care=sum(r['selected_care_action_count'] > 0 for r in full),
        full_cases_without_applicable_requirement=sum(not r['requirement_ids'] for r in full),
        full_cases_without_applicable_practice=sum(not r['practice_ids'] for r in full),
        crop_matched_candidate_executions=len(audit), rejection_reasons=dict(reason_counts),
        frozen_original_predictions_path=original.relative_to(ROOT).as_posix(), original_sha256=sha(original),
        new_engine_execution=False, runtime_changed=False, comparison_scope='HISTORICAL_SYNTHETIC_ENGINEERING_NOT_AGRONOMIC_CORRECTNESS')
    for baseline in BASELINES[1:]:
        paired = [r for r in comparisons if r['baseline'] == baseline and r['pair_executed'] and r['decisions_known']]
        summary[baseline] = dict(paired_cases=len(paired), same_decisions=sum(r['same_decision'] for r in paired),
            same_rules=sum(r['full_selected_rule'] == r['baseline_selected_rule'] for r in paired),
            same_answer=sum(r['same_answer'] for r in paired), same_plan_trace=sum(r['same_plan_trace'] for r in paired))
    write(output / 'decision_summary.json', summary)
    render(output, comparisons)
    (output / 'PHASE_4_DECISION_REPORT.md').write_text(
        '# Phase 4 — truy vết Decision trên bộ đã lưu\n\n'
        f'Đã kiểm đủ {len(cases)} case × ba chế độ = {len(compact)} lượt, đối chiếu hash dataset và manifest. '
        'Không chạy lại engine, không đổi quy tắc phục vụ. Các dự báo trong bộ này là mô phỏng, không phải dự báo TCN thật.\n\n'
        f'Full so weather-only: {summary["weather_only"]["same_decisions"]}/{summary["weather_only"]["paired_cases"]} '
        f'cùng quyết định; {summary["weather_only"]["same_rules"]} cùng selected_rule; '
        f'{summary["weather_only"]["same_answer"]} câu trả lời trùng nguyên văn. '
        'Sự khác biệt về diễn đạt/căn cứ được ghi theo từng case trong decision_pairwise_comparison.csv; không suy thành cải thiện.\n\n'
        f'Trong full: {summary["full_stage_unconfirmed"]} case STAGE_UNCONFIRMED; '
        f'{summary["full_cases_without_applicable_requirement"]} case không dùng requirement; '
        f'{summary["full_cases_without_applicable_practice"]} không dùng practice; '
        f'{summary["full_cases_with_knowledge_references"]} có bản ghi tham khảo; '
        f'{summary["full_cases_with_explanation_knowledge"]} có explanation_knowledge; '
        f'{summary["full_cases_with_selected_care"]} có selected_care_action.\n\n'
        'decision_evidence_trace.jsonl giữ từng ứng viên đúng cây với source_approval, age_stage, hệ trồng, reason và precondition. '
        'Không cộng các ứng viên sai cây vào số thiếu tri thức của cây đang xét. '
        'candidate_rejection_counts.csv đếm lượt ứng viên bị loại; không phải số bằng chứng độc lập.\n\n'
        'Cơ chế quan sát được: selected_rule của bộ lập lịch có basis FORECAST_PLANNING, không dùng ngưỡng sinh lý cây. '
        'Kết hợp với requirement/practice không được dùng ở các case đã ghi, điều này giải thích giới hạn của thí nghiệm: '
        'nó chưa chứng minh giá trị tăng thêm của tri thức lên quyết định. Không kết luận nông học tốt/kém chỉ từ tỷ lệ đồng thuận.\n\n'
        'decision_cases.jsonl và decision_expert_review.csv che đầu ra để chuyên gia xác định kỳ vọng trước khi xem hệ thống. '
        'Các nhãn assessment/actions vẫn null; không chuyển nhãn dự thảo thành expert gold. '
        'Ma trận nhầm lẫn/accuracy còn BLOCKED. Tầng B dùng dự báo TCN thật và bộ đối chứng có đủ căn cứ còn cần hoàn thiện; '
        'không mở cổng nguồn hoặc publication để ép full tốt hơn weather-only.\n\n'
        'Quyết định: PARTIAL GO cho truy vết lịch sử, BLOCKED cho chất lượng nông học. '
        'Cần expert review, mở rộng tình huống ngoài nhóm lập lịch tưới và kiểm định TCN thực trước kết luận vận hành.\n', encoding='utf-8')
    (output / 'sources').mkdir()
    (output / 'sources/decision_research.py').write_bytes(Path(__file__).read_bytes())
    finish(ROOT, output, inputs, started, dict(phase=4, original_run='20261128_farmer_scope_v1', status='PARTIAL_TRACE_COMPLETE'))
    return summary


def render(output, comparisons, *, title='Ablation Decision lịch sử — thay đổi không đồng nghĩa đúng hơn',
           figure_scope='Historical exposed synthetic cases',data_version='agronomy_eval_cases_v1',
           model_version='Original saved Decision outputs, no new run'):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    counts = []
    for baseline in BASELINES[1:]:
        group = [r for r in comparisons if r['baseline'] == baseline and r['pair_executed'] and r['decisions_known']]
        counts += [dict(baseline=baseline, category='same_decision', cases=sum(r['same_decision'] for r in group)),
                   dict(baseline=baseline, category='changed_decision', cases=sum(not r['same_decision'] for r in group))]
    table(output / 'decision_agreement_figure.csv', counts)
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for i, baseline in enumerate(BASELINES[1:]):
        a, b = counts[2 * i]['cases'], counts[2 * i + 1]['cases']
        ax.bar(i, a, color='white', edgecolor='black', hatch='//', label='Cùng quyết định' if i == 0 else None)
        ax.bar(i, b, bottom=a, color='lightgrey', edgecolor='black', hatch='xx', label='Khác quyết định' if i == 0 else None)
        ax.text(i, a / 2, str(a), ha='center')
        if b: ax.text(i, a + b / 2, str(b), ha='center')
    ax.set_xticks([0, 1], ['Full / weather-only', 'Full / RAG-only'])
    ax.set(ylabel='Số case ghép cặp', title=title)
    ax.legend(fontsize=9)
    fig.tight_layout()
    folder = output / 'figures'
    folder.mkdir()
    fig.savefig(folder / 'decision_agreement.png', dpi=300)
    plt.close(fig)
    table(output / 'figure_index.csv', [dict(figure='figures/decision_agreement.png', source_csv='decision_agreement_figure.csv',
        dpi=300, caption=figure_scope+'; agreement is not agronomic accuracy', split='exposed development',
        data_version=data_version, model_version=model_version)])


def enrichment_audit(source, historical, output):
    """Inspect exact 45 explanation and 9 stage cases without engine mutation.

    Citation membership and declared applicability are mechanical evidence.
    Benefit to a farmer remains distinct from changed text or added sources.
    """
    from pipelines.knowledge.answer_confirmation import split_answer
    source, historical, output = map(Path, (source, historical, output))
    verified = {str(p): verify(p, archived_code=True) for p in (source, historical)}
    if any(not r['verified'] for r in verified.values()): raise ValueError('Original experiments not intact')
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    inputs = [Path(__file__), source/'artifact_manifest.json', source/'decision_ablation_predictions.jsonl',
        source/'decision_compact_predictions.jsonl', source/'knowledge_bank.json',
        historical/'artifact_manifest.json', historical/'decision_summary.json', historical/'decision_pairwise_comparison.csv']
    raw = rows(source/'decision_ablation_predictions.jsonl')
    indexed = {(r['case_id'], r['baseline']): r for r in raw}
    if len(indexed) != len(raw): raise ValueError('Duplicate decision arm')
    bank = read(source/'knowledge_bank.json')
    by_fact = {record['fact_id']: record for records in bank.values() for record in records}
    explanations, stages, packets = [], [], []
    for row in raw:
        if row['baseline'] != 'full_engine': continue
        qid = row['case_id']; weather_only = indexed[(qid, 'weather_only')]
        if any(row[k] != weather_only[k] for k in ('dataset_sha256', 'database_snapshot_id', 'reference_time', 'release_id')):
            raise ValueError('Incompatible Decision pair')
        advisory = row['output']['agronomic_advisory']; other = weather_only['output']['agronomic_advisory']
        selected = (advisory.get('reasoning_trace') or {}).get('explanation_knowledge') or []
        records = {r['fact_id']: r for r in advisory.get('explanation_records') or []}
        body, refs = split_answer(row['output']['answer'])
        old_body, old_refs = split_answer(weather_only['output']['answer'])
        failures = []
        for item in selected:
            record = records.get(item.get('fact_id')); frozen = by_fact.get(item.get('fact_id'))
            if not record or not frozen: failures.append('MISSING_EXACT_FACT_IN_OUTPUT_OR_BANK'); continue
            if record.get('evidence_id') != item.get('evidence_id') or record.get('evidence_id') != frozen.get('evidence_id'):
                failures.append('EVIDENCE_ID_DIFFERS')
            if record.get('statement') != frozen.get('statement'): failures.append('STATEMENT_DIFFERS_FROM_BANK')
            if record.get('crop_id') != row['crop_id']: failures.append('CROP_DIFFERS')
            if record.get('production_system') != row['input'].get('production_system'): failures.append('SYSTEM_DIFFERS')
        stage = advisory.get('stage_estimate') or {}
        is_estimate = stage.get('resolution_status') == 'STAGE_ESTIMATED'
        if selected:
            explanation = dict(case_id=qid, crop_id=row['crop_id'], age_days=row['input'].get('crop_age_days'),
                selected_explanation_records=len(selected), exact_binding_failure_codes=failures,
                body_changed=body!=old_body, references_changed=refs!=old_refs,
                full_decision=(advisory.get('irrigation_planning') or {}).get('decision'),
                weather_only_decision=(other.get('irrigation_planning') or {}).get('decision'),
                selected_action_count=len(advisory.get('selected_care_actions') or []),
                stage_estimated=is_estimate, supporting_fact_ids=[i.get('fact_id') for i in selected],
                observed_benefit='BODY_AND_REFERENCE_CHANGE' if body!=old_body else 'REFERENCE_PANEL_CHANGE_ONLY',
                semantic_correctness=None, farmer_usefulness=None,
                reason='Exact source/crop checks are separate from usefulness; source panels alone do not prove the answer explains the source.')
            explanations.append(explanation)
        if is_estimate:
            supports = [by_fact.get(fid) for fid in stage.get('fact_ids') or []]
            missing = any(r is None for r in supports) or not supports
            stages.append(dict(case_id=qid, crop_id=row['crop_id'], age_days=stage.get('age_days'),
                age_basis=stage.get('age_basis'), stage_code=stage.get('stage_code'), confidence=stage.get('confidence'),
                method=stage.get('resolution_method'), source_fact_ids=stage.get('fact_ids'),
                source_evidence_ids=stage.get('evidence_ids'), missing_exact_support=missing,
                uncertainty=stage.get('uncertainty'), missing_information=stage.get('missing_information'),
                note=stage.get('note'), confirmed_biological_stage=False,
                reason='Output explicitly uses SOURCE_OBSERVATION_WINDOW; source age/morphology is not a verified biological stage interval.'))
        if selected or is_estimate:
            packets.append(dict(case_id=qid, question=row['input']['question'], input=row['input'],
                complete_answer=row['output']['answer'], weather_only_answer=weather_only['output']['answer'],
                explanation_records=list(records.values()), selected_explanation_ids=selected, stage=stage,
                exact_stage_support=[by_fact.get(fid) for fid in stage.get('fact_ids') or []],
                provenance=dict(weather_context_id=row.get('research_context_id'), clock=row['reference_time'],
                    database_snapshot_id=row['database_snapshot_id'], source_prediction_sha256=sha(source/'decision_ablation_predictions.jsonl')),
                ai_reviewer_score=None, human_reviewer_score=None))
    table(output/'explanation_cases.csv', explanations)
    table(output/'stage_estimate_cases.csv', stages)
    with (output/'semantic_review_packets.jsonl').open('w', encoding='utf8') as stream:
        for packet in packets: stream.write(json.dumps(packet, ensure_ascii=False, sort_keys=True)+'\n')
    hist = read(historical/'decision_summary.json')
    summary = dict(historical_cases=hist['cases'], historical_executions=hist['executions'],
        historical_full_weather_same_decisions=hist['weather_only']['same_decisions'],
        tcn_cases=sum(r['baseline']=='full_engine' for r in raw), tcn_executions=len(raw),
        explanation_cases=len(explanations), explanation_records=sum(r['selected_explanation_records'] for r in explanations),
        explanation_cases_with_binding_failures=sum(bool(r['exact_binding_failure_codes']) for r in explanations),
        explanation_body_changed=sum(r['body_changed'] for r in explanations),
        explanation_reference_only_changed=sum(not r['body_changed'] and r['references_changed'] for r in explanations),
        stage_estimates=len(stages), stages_missing_exact_support=sum(r['missing_exact_support'] for r in stages),
        confirmed_biological_stages=0, semantic_review_case_packets=len(packets),
        semantically_reviewed_cases=0, independent_agronomic_accuracy=None, farmer_usefulness=None,
        model_changed=False, source_gates_changed=False, engine_execution=False)
    write(output/'enrichment_summary.json', summary); write(output/'source_verification.json', verified)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7.5, 4.1))
    labels = ['Explanation cases', 'Body changed', 'References only', 'Stage estimates']
    ax.bar(labels, [len(explanations), summary['explanation_body_changed'], summary['explanation_reference_only_changed'], len(stages)], color='#526878')
    ax.set(ylabel='Cases (overlapping groups)', title='50 actual TCN cases | source binding and output differences')
    fig.tight_layout(); (output/'figures').mkdir(); fig.savefig(output/'figures/enrichment.png', dpi=300); plt.close(fig)
    table(output/'figure_index.csv', [dict(path='figures/enrichment.png', source='enrichment_summary.json', dpi=300,
        caption='Counts describe output changes, not correctness or usefulness. Stage cases overlap explanation cases.')])
    (output/'METHODS.md').write_text('Read-only reanalysis of archived historical 150 cases and TCN 50 cases, three arms each. '
        'Verify original output hashes and matching source-code snapshots; never rewrite old manifests when current code changes. '
        'Join explanation fact IDs and evidence IDs against exact saved knowledge bank, crop and cultivation system. '
        'Compare complete answer bodies and source panels separately on matching case/clock/snapshot. '
        'Stage observation-window uncertainty is retained. Semantic review packets contain complete original answers and exact support, '
        'without suggested gold. Source identity alone is not semantic correctness; usefulness needs a separate judgement. '
        'Deterministic seed null, no engine execution or source gate change.', encoding='utf8')
    (output/'RESULTS.md').write_text('# Decision enrichment audit\n\n'+json.dumps(summary, ensure_ascii=False, indent=2)+
        '\n\nVERIFIED: source binding and output differences. EXPERIMENTAL: stage estimates remain source observations, not confirmed biology. '
        'NOT_AVAILABLE: semantic support/usefulness ratings, pending review of semantic_review_packets.jsonl. '
        'NO-GO for an accuracy or improved-action claim based solely on unchanged decisions or added references.', encoding='utf8')
    (output/'sources').mkdir(exist_ok=True); (output/'sources/decision_research.py').write_bytes(Path(__file__).read_bytes())
    finish(ROOT, output, freeze(ROOT, inputs), started, dict(phase=4, status='VERIFIED_BINDING_SEMANTIC_REVIEW_PENDING'))
    return summary


def review_enrichment(source, review_plan, output):
    """Import source-anchored current-agent AI opinions, never expert labels."""
    source, review_plan, output = map(Path, (source, review_plan, output))
    if not verify(source, archived_code=True)['verified']: raise ValueError('Enrichment packet changed')
    packets = {r['case_id']:r for r in rows(source/'semantic_review_packets.jsonl')}
    expected = {(r['case_id'], 'explanation') for r in rows_csv(source/'explanation_cases.csv')}
    expected |= {(r['case_id'], 'stage') for r in rows_csv(source/'stage_estimate_cases.csv')}
    plan = read(review_plan)
    if plan['packet_sha256'] != sha(source/'semantic_review_packets.jsonl'): raise ValueError('Review packet differs')
    seen, checked = set(), []
    for review in plan['reviews']:
        identity = review['case_id'], review['kind']
        if identity not in expected or identity in seen: raise ValueError('Unexpected/duplicate review')
        seen.add(identity); packet = packets[review['case_id']]
        if review['answer_sha256'] != digest(packet['complete_answer']): raise ValueError('Answer differs')
        quote = review.get('answer_quote')
        if quote is not None and (not quote or quote not in packet['complete_answer']): raise ValueError('Answer quote absent')
        supports = packet['explanation_records'] if review['kind']=='explanation' else packet['exact_stage_support']
        by_id = {r['fact_id']:r for r in supports if r}
        for anchor in review['source_anchors']:
            if anchor['fact_id'] not in by_id: raise ValueError('Foreign fact')
            record = by_id[anchor['fact_id']]
            value = record
            for key in anchor['path']: value = value[key]
            if value != anchor['value']: raise ValueError('Source anchor changed')
        if not review['source_anchors']: raise ValueError('Source anchor required')
        if review['support'] not in {'SUPPORTED_WITH_LIMITS','PARTIAL','NOT_EXPRESSED','NOT_VERIFIABLE'}: raise ValueError('Unknown support grade')
        if review['usefulness_score'] is not None and (type(review['usefulness_score']) is not int or not 0<=review['usefulness_score']<=2):
            raise ValueError('Unknown usefulness grade')
        if len(review['reason'])<30: raise ValueError('Specific reason required')
        checked.append(dict(review, reviewer='CURRENT_CODEX_AGENT_AI', expert_gold=False,
            independence='EXPOSED_DEVELOPMENT_SOURCE_REVIEW_NOT_BLIND', human_label=None,
            agronomic_accuracy=None, field_usefulness_validated=False))
    if seen != expected: raise ValueError('Not all 45 explanation/9 stage case reviews supplied')
    output.mkdir(parents=True, exist_ok=False)
    started=datetime.now(timezone.utc).isoformat()
    with (output/'ai_reviews.jsonl').open('w',encoding='utf8') as stream:
        for review in checked: stream.write(json.dumps(review,ensure_ascii=False,sort_keys=True)+'\n')
    table(output/'ai_review_metrics.csv',[dict(kind=kind, support=status,
        cases=sum(r['kind']==kind and r['support']==status for r in checked),
        label_origin='CURRENT_CODEX_AGENT_AI_NOT_EXPERT_GOLD')
        for kind in ('explanation','stage') for status in ('SUPPORTED_WITH_LIMITS','PARTIAL','NOT_EXPRESSED','NOT_VERIFIABLE')])
    summary=dict(reviewed_case_aspects=len(checked),reviewed_explanations=sum(r['kind']=='explanation' for r in checked),
        reviewed_stages=sum(r['kind']=='stage' for r in checked),unique_cases=len(packets),
        usefulness_grades=dict(Counter(str(r['usefulness_score']) for r in checked)),
        grade_semantics='0 no visible added explanation; 1 limited/conditional value; 2 clear relevant added value, within supplied evidence only',
        independent_expert_labels=0,agronomic_accuracy=None,promotion=False)
    write(output/'summary.json',summary)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(7.3,3.9))
    labels=['SUPPORTED_WITH_LIMITS','PARTIAL','NOT_EXPRESSED','NOT_VERIFIABLE']
    for i,kind in enumerate(['explanation','stage']):
        ax.bar(np.arange(4)+i*.36,[sum(r['kind']==kind and r['support']==s for r in checked) for s in labels],width=.36,label=kind)
    ax.set_xticks(np.arange(4)+.18,['Supported\nwith limits','Partial','Not expressed','Not verifiable'])
    ax.set(ylabel='Case aspects',title='Source-anchored Codex AI review | development, not expert accuracy');ax.legend()
    fig.tight_layout();fig.savefig(output/'ai_support_review.png',dpi=300);plt.close(fig)
    table(output/'figure_index.csv',[dict(path='ai_support_review.png',source='ai_review_metrics.csv',dpi=300,
        caption='Current-agent nonblind source assessment of 45 explanation and 9 overlapping stage aspects; no field accuracy claim.')])
    (output/'RESULTS.md').write_text('# Source-anchored AI review\n\n'+json.dumps(summary,ensure_ascii=False,indent=2)+
        '\n\nFull original packets retained. Current agent read 24 unique answer bodies, 10 distinct explanation records, '
        '5 distinct stage outputs and all case questions/ages. Identical bodies were grouped by exact text; '
        'each case retains its own source/age assessment. The review is exposed and not blind; no new remote judge calls or expert labels. '
        'The answer quoted region may be shared, but the source anchors are verified per case. '
        'Empty presentation of stage inference is not counted as visible user benefit. '
        'NO-GO for claims that added information necessarily improves decisions or confirms biological stages.',encoding='utf8')
    (output/'sources').mkdir();(output/'sources/decision_research.py').write_bytes(Path(__file__).read_bytes())
    finish(ROOT,output,freeze(ROOT,[source/'artifact_manifest.json',source/'semantic_review_packets.jsonl',review_plan,Path(__file__)]),started,
        dict(phase=4,status='EXPERIMENTAL_SOURCE_ANCHORED_AI_REVIEW'))
    return summary


def rows_csv(path):
    import csv
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['trace', 'verify', 'layer-b','layer-b-finalize','prepare-contrasts','contrast-analysis','prepare-source-cautions','render-source-cautions','review-source-cautions','source-caution-scope','prepare-source-runtime','enrichment-audit','review-enrichment'])
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--cases', type=Path, default=DEFAULT_CASES)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--answer-run',type=Path)
    parser.add_argument('--forecast-capture',type=Path)
    parser.add_argument('--executed-code',type=Path)
    parser.add_argument('--dependency-archive',type=Path,help='Original dependencies must match recorded SHA256 exactly')
    parser.add_argument('--prepared',type=Path)
    parser.add_argument('--review-plan',type=Path)
    parser.add_argument('--visual',type=Path)
    parser.add_argument('--historical',type=Path)
    parser.add_argument('--capture-only',action='store_true',help='Save complete raw executions/code without requiring matplotlib; finish figures with layer-b-finalize')
    args = parser.parse_args()
    try:
        if args.command=='review-enrichment':
            if not args.review_plan:parser.error('review-enrichment requires --review-plan')
            result=review_enrichment(args.source,args.review_plan,args.output)
        elif args.command=='enrichment-audit':
            if not args.historical:parser.error('enrichment-audit requires --historical')
            result=enrichment_audit(args.source,args.historical,args.output)
        elif args.command=='prepare-source-runtime':
            if not args.prepared or not args.forecast_capture:parser.error('prepare-source-runtime requires --prepared runtime bank and --forecast-capture')
            result=prepare_source_runtime(args.source,args.prepared,args.forecast_capture,args.output)
        elif args.command=='source-caution-scope':
            result=source_caution_scope(args.source,args.output)
        elif args.command=='review-source-cautions':
            if not args.review_plan or not args.visual:parser.error('review-source-cautions requires --review-plan and --visual')
            result=review_source_cautions(args.source,args.visual,args.review_plan,args.output)
        elif args.command=='render-source-cautions':
            if not args.review_plan:parser.error('render-source-cautions requires --review-plan')
            result=render_source_cautions(args.source,args.review_plan,args.output)
        elif args.command=='prepare-source-cautions':
            result=prepare_source_cautions(args.source,args.output)
        elif args.command=='contrast-analysis':
            if not args.prepared:parser.error('contrast-analysis requires --prepared')
            result=contrast_analysis(args.source,args.prepared,args.output)
        elif args.command=='prepare-contrasts':
            if not args.forecast_capture:parser.error('prepare-contrasts requires --forecast-capture')
            result=prepare_contrasts(args.source,args.forecast_capture,args.output)
        elif args.command=='layer-b-finalize':
            if not args.executed_code:parser.error('layer-b-finalize requires --executed-code')
            result=finalize_layer_b(args.source,args.executed_code,args.output,args.dependency_archive)
        elif args.command=='layer-b':
            if not args.answer_run or not args.forecast_capture:parser.error('layer-b requires --answer-run and --forecast-capture')
            result=layer_b(args.cases,args.answer_run,args.forecast_capture,args.output,capture_only=args.capture_only)
        else:result = trace(args.source, args.cases, args.output) if args.command == 'trace' else verify(args.output)
    except Exception as error:
        if args.output.is_dir() and not (args.output / 'artifact_manifest.json').exists() and not (args.output / 'failed_run.json').exists():
            write(args.output / 'failed_run.json', dict(status='INCOMPLETE_NOT_ACCEPTED', error_type=type(error).__name__))
        raise
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == 'verify' and not result['verified']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
