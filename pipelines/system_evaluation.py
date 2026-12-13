"""Measured Weather/RAG/Decision scorecards, with explicit cohort and label status.

Reuses existing evaluators and accepted Weather results. No training, providers,
conversation writes, fabricated gold, aggregate accuracy, or release changes.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import shutil
import sys
import os
import subprocess
import uuid

ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.runtime/system_evaluation'


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path,data):
    with Path(path).open('x',encoding='utf-8') as stream:json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)


def table(path,rows):
    with Path(path).open('x',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def csv_rows(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:return list(csv.DictReader(stream))


def metric(component,variant,name,value,n,*,direction='higher',unit='fraction',scope='ENGINEERING_NOT_INDEPENDENT_QUALITY',reason=''):
    if value is not None and not math.isfinite(float(value)):raise ValueError('Nonfinite measured metric')
    return dict(component=component,variant=variant,metric=name,value=value,denominator=n,unit=unit,
                direction=direction,scope=scope,status='NOT_AVAILABLE' if value is None else 'MEASURED',reason=reason)


def ratio(component,variant,name,passed,n,**kwargs):
    if n<0 or not 0<=passed<=n:raise ValueError('Metric numerator/denominator inconsistent')
    return metric(component,variant,name,passed/n if n else None,n,**kwargs)


def technical_gate(failures):
    return 'NO_GO_TECHNICAL_FAILURES' if failures else 'GO_TECHNICAL_MEASUREMENT_ONLY_INDEPENDENT_QUALITY_PENDING'


def decision_agreement(rows):
    """Case-paired ablation behaviour; agreement/disagreement is not correctness."""
    indexed={(r['case_id'],r['baseline']):r for r in rows}
    if len(indexed)!=len(rows):raise ValueError('Duplicate Decision execution identity')
    cases=sorted({r['case_id'] for r in rows});result={}
    for baseline in ('weather_only','rag_only'):
        pairs=[(indexed.get((case,'full_engine')),indexed.get((case,baseline))) for case in cases]
        valid=[(a,b) for a,b in pairs if a and b and a['execution_status']==b['execution_status']=='EXECUTED']
        decisions=lambda r:r['output'].get('agronomic_advisory',{}).get('irrigation_planning',{}).get('decision')
        known=[(a,b) for a,b in valid if decisions(a) is not None and decisions(b) is not None]
        result[baseline]=dict(paired_executions=len(valid),decision_pairs=len(known),
            same_decisions=sum(decisions(a)==decisions(b) for a,b in known),
            changed_decisions=sum(decisions(a)!=decisions(b) for a,b in known),
            scope='DESCRIPTIVE_CASE_PAIRED_ABLATION_NOT_ACCURACY')
    return result


def checked_saved(folder,name):
    manifest=read(folder/'experiment_manifest.json')
    if sha(folder/name)!=manifest['files'].get(name):raise ValueError('Accepted Weather table changed')
    return csv_rows(folder/name)


def weather(output):
    native=ROOT/'reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124'
    common=ROOT/'reports/weather_ai/final_point_runs/phase7_full20_v1_20261124_historical_exploratory_2025_2026'
    rows=checked_saved(native,'evaluation/metrics_by_horizon.csv')
    selected=[r for r in rows if r['split']=='test' and r['H']=='60' and r['model']=='L8_neighbor_mean']
    if len(selected)!=7:raise ValueError('Seven native test variables required')
    measurements=[];pairs=[]
    for a in selected:
        for name in ('MAE','RMSE','Bias'):
            measurements.append(metric('weather_native_test',a['model'],a['target']+':'+name,float(a[name]),int(a['N']),
                direction='zero' if name=='Bias' else 'lower',unit=a['unit'],scope='HISTORICAL_EXPLORATORY_2124_ORIGINS_60_LEADS'))
        b=next(r for r in rows if r['split']=='test' and r['H']=='60' and r['model']=='B1' and r['target']==a['target'])
        if b['N']!=a['N']:raise ValueError('Native baseline cohort differs')
        pairs.append(dict(cohort='native_test_2124',model=a['model'],baseline='B1',target=a['target'],group='all60',
            n=int(a['N']),AI_MAE=float(a['MAE']),baseline_MAE=float(b['MAE']),MAE_skill=1-float(a['MAE'])/float(b['MAE']),
            AI_RMSE=float(a['RMSE']),baseline_RMSE=float(b['RMSE']),RMSE_skill=1-float(a['RMSE'])/float(b['RMSE']),unit=a['unit']))
    rows=checked_saved(common,'metrics.csv')
    groups=('6-24h','day2-3','day4-7','day8-15')
    selected=[r for r in rows if r['model']=='Surface_L8_neighbor' and r['axis']=='lead_group' and r['group'] in groups]
    if len(selected)!=28:raise ValueError('Exact seven-variable/four-group Weather comparison required')
    for a in selected:
        for baseline in ('B1','RAW_deaccumulated','MOS_V14'):
            b=next(r for r in rows if r['model']==baseline and r['target']==a['target'] and r['axis']==a['axis'] and r['group']==a['group'])
            if b['N']!=a['N']:raise ValueError('Common-mask baseline cohort differs')
            pairs.append(dict(cohort='common_531_00Z_historical',model=a['model'],baseline=baseline,target=a['target'],group=a['group'],
                n=int(a['N']),AI_MAE=float(a['MAE']),baseline_MAE=float(b['MAE']),MAE_skill=1-float(a['MAE'])/float(b['MAE']),
                AI_RMSE=float(a['RMSE']),baseline_RMSE=float(b['RMSE']),RMSE_skill=1-float(a['RMSE'])/float(b['RMSE']),unit=a['unit']))
    table(output/'weather_comparisons.csv',pairs)
    return measurements,dict(native_table_sha256=sha(native/'evaluation/metrics_by_horizon.csv'),common_table_sha256=sha(common/'metrics.csv'))


def summarize_rag(rows):
    result=[]
    for variant in sorted({r['variant'] for r in rows}):
        selected=[r for r in rows if r['variant']==variant]
        result.append(ratio('rag',variant,'execution_success',sum(not r['error'] for r in selected),len(selected)))
        for check in sorted({k for r in selected for k in r['engineering_checks']}):
            values=[r['engineering_checks'][check] for r in selected if check in r['engineering_checks']]
            result.append(ratio('rag',variant,check,sum(v is True for v in values),len(values),
                scope='PUBLIC_STRUCTURED_SOURCE_CONTRACT_V3_SCOPED_PROJECTION' if check=='source_text_present' else 'ENGINEERING_NOT_INDEPENDENT_QUALITY'))
        times=sorted(r['runtime_ms'] for r in selected)
        result.append(metric('rag',variant,'latency_p95',times[math.ceil(.95*len(times))-1],len(times),direction='lower',unit='ms'))
        result.append(ratio('rag',variant,'answers_with_citations',sum(bool(r['response'].get('sources')) for r in selected),len(selected),scope='DESCRIPTIVE_COVERAGE_NOT_CORRECTNESS'))
        for name in ('precision_at_k','recall_at_k','ndcg','answer_correctness','citation_semantic_support'):
            result.append(metric('rag',variant,name,None,0,reason='No independent reviewed relevance/answer labels; 50 cases are development regressions.'))
    return result


def summarize_decision(rows):
    result=[]
    for variant in sorted({r['baseline'] for r in rows}):
        selected=[r for r in rows if r['baseline']==variant]
        result.append(ratio('decision',variant,'execution_success',sum(r['execution_status']=='EXECUTED' for r in selected),len(selected)))
        result.append(ratio('decision',variant,'structural_failure_rate',sum(bool(r['technical_checks'].get('structural_hard_fail')) for r in selected),len(selected),direction='lower'))
        citations=[c for r in selected for c in r['technical_checks'].get('citation_integrity',[])]
        result.append(ratio('decision',variant,'citation_chain_validity',sum(c['valid'] for c in citations),len(citations)))
        windows=[r['technical_checks'].get('temporal_window_matches_resolver') for r in selected]
        windows=[v for v in windows if v is not None]
        result.append(ratio('decision',variant,'time_window_matches',sum(v is True for v in windows),len(windows)))
        advisory=[r['output'].get('agronomic_advisory',{}) for r in selected]
        result.append(ratio('decision',variant,'answers_with_care_actions',sum(bool(a.get('care_recommendations')) for a in advisory),len(selected),scope='DESCRIPTIVE_COVERAGE_NOT_CORRECTNESS'))
        result.append(ratio('decision',variant,'stage_code_returned',sum(bool(a.get('growth_stage',{}).get('stage_code')) for a in advisory),len(selected),scope='DESCRIPTIVE_COVERAGE_NOT_CORRECTNESS'))
        times=sorted(r['latency_ms'] for r in selected)
        result.append(metric('decision',variant,'latency_p95',times[math.ceil(.95*len(times))-1],len(times),direction='lower',unit='ms'))
        for name in ('stage_accuracy','decision_accuracy','action_precision','action_recall','answer_usefulness'):
            result.append(metric('decision',variant,name,None,0,reason='Independent reviewer labels are blank; see decision/human_review.csv.'))
    return result


def presentation_comparison(before,after):
    """Mechanical readability diagnostics, never a semantic-quality score."""
    def indexed(rows):
        selected=[r for r in rows if r['variant']=='canonical_reference']
        result={r['case_id']:r for r in selected}
        if len(result)!=len(selected):raise ValueError('Duplicate presentation case')
        return result
    a,b=indexed(before),indexed(after)
    if not a or set(a)!=set(b):raise ValueError('Presentation case populations differ')
    markers=('Review agronomic','source conditions only','Read complete','Read all three',
        'Source observation only','Conditional source reference only','Confirm upland',
        'Do not infer field','Edible leaf production','No numeric temperature','No PAR','transfer pending')
    def diagnostics(row):
        answer=row['response'].get('answer','')
        body=answer.split('\n\nNguồn:\n',1)[0]
        units=[re.sub(r'\s+',' ',line.removeprefix('• ')).strip() for line in body.splitlines()]
        units=[u for u in units if u and not u.endswith(':')]
        main=(row['response'].get('advisory_sections') or {}).get('main_answer')
        return dict(answer_characters=len(answer),duplicate_text_units=len(units)-len(set(units)),
            known_audit_marker_present=any(m.casefold() in body.casefold() for m in markers),
            main_answer_first=answer.startswith(main) if main else None,
            source_narration=any(m in body.casefold() for m in ('theo nguồn','nguồn nêu','nguồn ghi','nguồn mô tả','tôi tìm thấy','trong corpus','mốc/phạm vi nguồn')))
    result=[]
    for case in sorted(a):
        x,y=a[case],b[case]
        if x['input']!=y['input'] or x['reference_time']!=y['reference_time']:
            raise ValueError('Presentation questions/clocks differ')
        old,new=diagnostics(x),diagnostics(y)
        # Compare original claims/excerpts/locators, not just citation counts.
        identity=lambda r:((r.get('reference_packet') or {}).get('claims',[]),r['response'].get('sources',[]))
        result.append(dict(case_id=case,provenance_unchanged=identity(x)==identity(y),
            before_characters=old['answer_characters'],after_characters=new['answer_characters'],
            before_duplicate_units=old['duplicate_text_units'],after_duplicate_units=new['duplicate_text_units'],
            before_audit_marker=old['known_audit_marker_present'],after_audit_marker=new['known_audit_marker_present'],
            before_main_first=old['main_answer_first'],after_main_first=new['main_answer_first'],
            before_source_narration=old['source_narration'],after_source_narration=new['source_narration']))
    summary=dict(cases=len(result),provenance_unchanged=sum(r['provenance_unchanged'] for r in result),
        scope='MECHANICAL_DEVELOPMENT_PRESENTATION_CHECKS_NOT_SEMANTIC_ACCURACY',
        marker_policy='Fixed known internal audit phrases; absence does not certify complete translation.',
        before_characters=sum(r['before_characters'] for r in result),after_characters=sum(r['after_characters'] for r in result),
        before_duplicate_units=sum(r['before_duplicate_units'] for r in result),after_duplicate_units=sum(r['after_duplicate_units'] for r in result),
        before_answers_with_audit_markers=sum(r['before_audit_marker'] for r in result),
        after_answers_with_audit_markers=sum(r['after_audit_marker'] for r in result),
        before_main_first=sum(r['before_main_first'] is True for r in result),
        after_main_first=sum(r['after_main_first'] is True for r in result),
        before_main_first_eligible=sum(r['before_main_first'] is not None for r in result),
        after_main_first_eligible=sum(r['after_main_first'] is not None for r in result),
        before_source_narration=sum(r['before_source_narration'] for r in result),
        after_source_narration=sum(r['after_source_narration'] for r in result))
    return result,summary


def compare(before,after,output,record_incompatible_metrics=False):
    a=read(Path(before)/'measurement_manifest.json');b=read(Path(after)/'measurement_manifest.json')
    for folder,manifest in [(Path(before),a),(Path(after),b)]:
        if sha(folder/'measurements.csv')!=manifest['files'].get('measurements.csv'):raise ValueError('Measured table checksum changed')
    if a['cohorts']!=b['cohorts']:raise ValueError('Comparison requires identical cases, clocks, Weather tables and database snapshot')
    key=lambda r:(r['component'],r['variant'],r['metric'])
    old_rows=csv_rows(Path(before)/'measurements.csv');new_rows=csv_rows(Path(after)/'measurements.csv')
    old={key(r):r for r in old_rows};new={key(r):r for r in new_rows}
    if len(old)!=len(old_rows) or len(new)!=len(new_rows):raise ValueError('Duplicate measured metric identity')
    if set(old)!=set(new):raise ValueError('Metric populations differ')
    rows=[]
    for identity in sorted(old):
        x,y=old[identity],new[identity]
        changed_meaning=any(x[k]!=y[k] for k in ('direction','unit','scope'))
        if changed_meaning and not record_incompatible_metrics:raise ValueError('Metric meaning changed')
        available=not changed_meaning and x['value']!='' and y['value']!=''
        delta=float(y['value'])-float(x['value']) if available else None
        signed=(abs(float(y['value']))-abs(float(x['value']))) if available and y['direction']=='zero' else delta
        verdict='EXCLUDED_METRIC_MEANING_CHANGED' if changed_meaning else 'NOT_AVAILABLE' if not available else 'UNCHANGED' if signed==0 else 'IMPROVED' if ((signed<0)==(y['direction'] in ('lower','zero'))) else 'REGRESSED'
        if available and y['scope']=='DESCRIPTIVE_COVERAGE_NOT_CORRECTNESS':verdict='COVERAGE_CHANGED' if signed else 'UNCHANGED'
        rows.append(dict(component=y['component'],variant=y['variant'],metric=y['metric'],before=x['value'],after=y['value'],delta=delta,
            before_n=x['denominator'],after_n=y['denominator'],direction=y['direction'],unit=y['unit'],verdict=verdict))
    presentation=None
    rag_file='rag/answers.jsonl'
    if any((Path(folder)/rag_file).exists() for folder in (before,after)):
        for folder,manifest in [(Path(before),a),(Path(after),b)]:
            if not (folder/rag_file).is_file() or sha(folder/rag_file)!=manifest['files'].get(rag_file):
                raise ValueError('Presentation answer checksum changed')
        read_rows=lambda folder:[json.loads(line) for line in (Path(folder)/rag_file).read_text(encoding='utf-8').splitlines() if line.strip()]
        presentation=presentation_comparison(read_rows(before),read_rows(after))
    output=Path(output)
    if output.exists():raise ValueError('Use new comparison output directory')
    output.mkdir(parents=True);table(output/'before_after.csv',rows)
    if presentation:
        table(output/'presentation_before_after.csv',presentation[0]);write(output/'presentation_summary.json',presentation[1])
    write(output/'comparison.json',dict(before=str(before),after=str(after),verdicts=dict(Counter(r['verdict'] for r in rows)),
        note='Latency is descriptive for these replay executions; no significance or generalisation claim. Missing quality labels stay unavailable.'))
    return dict(Counter(r['verdict'] for r in rows))


def run(output):
    output=Path(output).resolve()
    if output.exists():raise ValueError('Use a new immutable evaluation directory')
    output.mkdir(parents=True)
    sys.path.insert(0,str(ROOT/'backend'))
    from pipelines.knowledge import agronomy_evaluation as e
    from sqlalchemy import create_engine,text
    from sqlalchemy.orm import Session
    from app.core.config import get_settings
    config=get_settings();start=datetime.now(timezone.utc)
    source_files=['pipelines/system_evaluation.py','pipelines/knowledge/agronomy_evaluation.py',
        'backend/app/services/chat/service.py','backend/app/services/agronomy/canonical_reference.py',
        'backend/app/services/agronomy/decision.py','backend/app/services/agronomy/planning.py',
        'backend/app/services/agronomy/presentation.py',
        'backend/app/services/metrics.py','backend/app/api/routes/admin.py','pipelines/weather/surface_operations.py',
        'pipelines/weather/surface_training.py','configs/weather_surface_training.json',
        'backend/app/services/agronomy/farmer_answer.py','backend/app/services/agronomy/lifecycle.py',
        'backend/app/services/chat/context.py','backend/app/services/weather/explanation.py',
        'configs/weather_model_release.json','configs/weather_contract.yaml',
        'data/weather/geography/binh_dinh_geography_metadata.json','README.md','AGENTS.md']
    hashes={n:sha(ROOT/n) for n in source_files}
    try:
        measurements,weather_cohort=weather(output)
        rag_path=ROOT/'configs/rag_sources/canonical_chat_cases_v1.jsonl'
        decision_path=ROOT/'agronomy_eval_package/agronomy_eval_cases_v1.jsonl'
        canonical=[json.loads(s) for s in rag_path.read_text(encoding='utf-8').splitlines() if s.strip()]
        cases=e.read_cases(decision_path)
        engine=create_engine(config.database_url,future=True)
        try:
            with engine.connect() as connection:
                with connection.begin():
                    if connection.dialect.name!='postgresql':raise ValueError('Actual system replay requires existing PostgreSQL read-only snapshot')
                    connection.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
                    with Session(bind=connection) as session:
                        before=e.capture_snapshot(session,config.rag_v2_release_id)
                        e.run_canonical_benchmark(session,canonical,output/'rag',rag_path,datetime.fromisoformat('2026-11-27T08:00:00+07:00'))
                        bundle=e.run_evaluation(session,cases,release_id=config.rag_v2_release_id,dataset_hash=sha(decision_path),modes=('published',))
                        e.write_artifacts(bundle,output/'decision',cases,decision_path)
                        after=e.capture_snapshot(session,config.rag_v2_release_id)
                        if before['database_snapshot_id']!=after['database_snapshot_id']:raise ValueError('Evaluation mutated knowledge')
        finally:engine.dispose()
        rag=[json.loads(s) for s in (output/'rag/answers.jsonl').read_text(encoding='utf-8').splitlines()]
        measurements+=summarize_rag(rag)+summarize_decision(bundle['results'])
        table(output/'measurements.csv',measurements)
        failures=[dict(component='rag',case_id=r['case_id'],variant=r['variant'],error=r['error'],failed_checks=[k for k,v in r['engineering_checks'].items() if v is False])
            for r in rag if r['error'] or any(v is False for v in r['engineering_checks'].values())]
        failures += [dict(component='decision',case_id=r['case_id'],variant=r['baseline'],error=r['error'],failed_checks=r['technical_checks'].get('hard_fail_codes',[]))
            for r in bundle['results'] if r['execution_status']!='EXECUTED' or r['technical_checks'].get('structural_hard_fail')]
        write(output/'failures.json',failures)
        # Blank, hash-bound review records are concrete inputs for independent grading.
        with (output/'rag/independent_review.jsonl').open('x',encoding='utf-8') as stream:
            for row in rag:
                if row['variant']=='canonical_reference':
                    stream.write(json.dumps(dict(case_id=row['case_id'],question=row['input']['question'],
                        answer=row['response'].get('answer'),answer_sha256=e._hash(row['response'].get('answer')),
                        sources=row['response'].get('sources',[]),label_status='PENDING_INDEPENDENT_REVIEW',
                        correctness=None,relevance=None,citation_support=None,reviewer_id=None,rationale=None),ensure_ascii=False)+'\n')
        for name,expected in hashes.items():
            if sha(ROOT/name)!=expected:raise ValueError('Source/config changed during replay')
            dest=output/'sources'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,dest)
        cohorts=weather_cohort|dict(rag_cases_sha256=sha(rag_path),decision_cases_sha256=sha(decision_path),
            rag_clock='2026-11-27T08:00:00+07:00',decision_clock=e.FROZEN_CLOCK.isoformat(),
            database_snapshot=before['database_snapshot_id'],release=config.rag_v2_release_id,
            view_sha256=sha(config.rag_canonical_views_path/'view_receipt.json'),corpus_sha256=sha(config.rag_canonical_corpus_path/'corpus_manifest.json'))
        write(output/'summary.json',dict(rag_executions=len(rag),decision_executions=len(bundle['results']),
            failing_executions=len(failures),measurement_rows=len(measurements),quality_labels_reviewed=0,
            decision=technical_gate(failures),decision_ablation=decision_agreement(bundle['results']),
            scope='Weather saved test tables; canonical reference development replay; Decision SQL component ablation. Not live-HTTP or held-out end-to-end quality.',
            database_writes=False,model_training=False,provider_calls=False))
        write(output/'environment.json',dict(python=sys.version,platform=platform.platform(),started_at_utc=start.isoformat(),finished_at_utc=datetime.now(timezone.utc).isoformat(),seed=None,seed_policy='Frozen Weather results and fixed ordered replay; no sampling/training.'))
        (output/'results.md').write_text('# System measurements\n\nSee measurements.csv by component/variant and weather_comparisons.csv for measured model errors and baseline skills. RAG uses the current canonical assembler, with preceding-reference control; Decision uses its maintained SQL component with full/weather-only/rag-only ablations. Synthetic weather tests program behaviour, not forecast accuracy. Development regressions are not held-out test questions. Coverage is reported separately from correctness to expose abstention-only behaviour. See failures.json for cases needing repair and the blank independent review packets for unmeasured semantic quality. Never add these incompatible metrics into one accuracy score.\n',encoding='utf-8')
        write(output/'measurement_manifest.json',dict(schema='system_measurement_v1',cohorts=cohorts,source_hashes=hashes,
            files={p.relative_to(output).as_posix():sha(p) for p in output.rglob('*') if p.is_file()}))
        return read(output/'summary.json')
    except Exception as error:
        write(output/'failed_run.json',dict(error_type=type(error).__name__,status='INCOMPLETE_NOT_ACCEPTED'))
        raise


def recheck(run,output):
    """Re-score saved SQL outputs after a declared source-contract revision.

    Do not execute SQL/Weather/Decision again. Keep the original NO-GO and all
    raw results immutable; the changed metric scope excludes an improvement
    claim for the old contiguous-passage check.
    """
    run,output=map(lambda p:Path(p).resolve(),(run,output))
    if output.exists():raise ValueError('Use a new recheck output')
    manifest=read(run/'measurement_manifest.json')
    for name in ('rag/answers.jsonl','measurements.csv','summary.json','failures.json'):
        if sha(run/name)!=manifest['files'][name]:raise ValueError('Saved runtime evidence changed: '+name)
    revised={'pipelines/system_evaluation.py','pipelines/knowledge/agronomy_evaluation.py'}
    for name,h in manifest['source_hashes'].items():
        # README/AGENTS remain archived in the original run; report/status
        # updates do not change the already saved application projection.
        if name not in revised|{'README.md','AGENTS.md'} and sha(ROOT/name)!=h:
            raise ValueError('Production source changed since SQL measurement: '+name)
    sys.path.insert(0,str(ROOT/'backend'))
    from pipelines.knowledge.agronomy_evaluation import canonical_public_projection_retained
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.canonical_reference import reference_sections
    rows=[json.loads(s) for s in (run/'rag/answers.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    changes=[]
    for row in rows:
        if row['variant']!='canonical_reference' or row.get('reference_packet') is None:continue
        request=ChatRequest(**row['input']);expected=reference_sections(row['reference_packet'],request)
        old=row['engineering_checks']['source_text_present']
        new=canonical_public_projection_retained(expected,row['response'],request)
        row['prior_source_contract_v2']=old
        row['engineering_checks']['source_text_present']=new
        row['source_contract']='PUBLIC_STRUCTURED_SOURCE_CONTRACT_V3_SCOPED_PROJECTION'
        changes.append(dict(case_id=row['case_id'],old_contiguous_contract=old,new_projection_contract=new,
            scope_only=bool((row['response'].get('advisory_sections') or {}).get('scope_comparison_original_sections')),
            answer_unchanged=True))
    measurements=[r for r in csv_rows(run/'measurements.csv') if r['component']!='rag']+summarize_rag(rows)
    failures=[r for r in read(run/'failures.json') if r['component']!='rag']
    failures += [dict(component='rag',case_id=r['case_id'],variant=r['variant'],error=r['error'],
        failed_checks=[k for k,v in r['engineering_checks'].items() if v is False])
        for r in rows if r['error'] or any(v is False for v in r['engineering_checks'].values())]
    summary=read(run/'summary.json')|dict(failing_executions=len(failures),decision=technical_gate(failures),
        source_contract='PUBLIC_STRUCTURED_SOURCE_CONTRACT_V3_SCOPED_PROJECTION',
        source_contract_cases=len(changes),source_contract_passed=sum(r['new_projection_contract'] for r in changes),
        source_contract_reclassified=sum(r['old_contiguous_contract']!=r['new_projection_contract'] for r in changes),
        recheck_only=True,new_sql_executions=0,answers_changed=0,
        limitation='Original SQL execution results retained; evaluator-contract revision is not improved agronomic quality or a second runtime experiment.')
    output.mkdir(parents=True);(output/'rag').mkdir()
    with (output/'rag/answers.jsonl').open('x',encoding='utf-8') as stream:
        for row in rows:stream.write(json.dumps(row,ensure_ascii=False)+'\n')
    table(output/'measurements.csv',measurements);table(output/'source_contract_revision.csv',changes)
    write(output/'summary.json',summary);write(output/'failures.json',failures)
    shutil.copyfile(run/'weather_comparisons.csv',output/'weather_comparisons.csv')
    write(output/'raw_result_references.json',dict(original_run=str(run),original_manifest_sha256=sha(run/'measurement_manifest.json'),
        decision_results_sha256=manifest['files']['decision/results.jsonl'],decision_results_copied=False,
        original_status=read(run/'summary.json')['decision']))
    for name in revised:
        dest=output/'sources'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,dest)
    write(output/'measurement_manifest.json',dict(schema='system_measurement_recheck_v1',cohorts=manifest['cohorts'],
        source_hashes=manifest['source_hashes']|{name:sha(ROOT/name) for name in revised},
        parent_manifest_sha256=sha(run/'measurement_manifest.json'),
        files={p.relative_to(output).as_posix():sha(p) for p in output.rglob('*') if p.is_file()}))
    return summary


def atomic_record(path,data):
    """Replace small status pointers only; measured run directories stay immutable."""
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temporary.open('x',encoding='utf-8') as stream:
        json.dump(data,stream,ensure_ascii=False,allow_nan=False);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)


def evaluation_status(state=None,root=None,clock=None):
    """Cheap read-only status of scheduled measurements, without answers or logs."""
    state=Path(state or STATE);root=Path(root or ROOT).resolve();clock=clock or datetime.now(timezone.utc)
    result=dict(status='NOT_AVAILABLE',last_success=None,age_hours=None,code_matches_measurement=None,
        scope='Scheduled engineering regressions and frozen historical Weather tables; not live forecast skill or independent answer correctness.')
    latest=state/'latest_success.json'
    if latest.exists():
        try:
            pointer=read(latest);folder=(root/pointer['run']).resolve()
            if not folder.is_relative_to(root/'reports/system_evaluation'):raise ValueError('Unapproved measurement path')
            manifest=read(folder/'measurement_manifest.json')
            if sha(folder/'measurement_manifest.json')!=pointer['manifest_sha256']:raise ValueError('Manifest changed')
            for name in ('summary.json','measurements.csv','environment.json'):
                if sha(folder/name)!=manifest['files'].get(name):raise ValueError('Measured evidence changed')
            summary=read(folder/'summary.json');finished=datetime.fromisoformat(read(folder/'environment.json')['finished_at_utc'])
            age=(clock-finished).total_seconds()/3600
            if age<0:raise ValueError('Future measurement clock')
            code={k:v for k,v in manifest['source_hashes'].items() if k.startswith(('backend/','pipelines/','configs/'))}
            if any(not (root/k).resolve().is_relative_to(root) for k in code):raise ValueError('Invalid code path')
            same=bool(code) and all((root/k).is_file() and sha(root/k)==digest for k,digest in code.items())
            result.update(status='CURRENT' if age<=36 and same else 'CODE_CHANGED' if not same else 'STALE',age_hours=age,
                code_matches_measurement=same,last_success=dict(run=folder.name,finished_at=finished.isoformat(),
                    rag_executions=summary['rag_executions'],decision_executions=summary['decision_executions'],
                    failing_executions=summary['failing_executions'],quality_labels_reviewed=summary['quality_labels_reviewed'],
                    comparison=pointer.get('comparison')))
        except (OSError,ValueError,KeyError,TypeError):result['status']='INVALID_EVIDENCE'
    job=state/'status.json'
    if job.exists():
        try:
            record=read(job)
            # A later failed attempt cannot be concealed by yesterday's success.
            if record.get('status') in {'FAILED','RUNNING'}:
                result['status']=record['status']
                result['attempt_started_at']=record.get('started_at')
        except (OSError,ValueError,TypeError):result['status']='INVALID_EVIDENCE'
    return result


def scheduled(output,baseline=None,*,runner=None,clock=None,state=None):
    """Daily local orchestration of the maintained read-only evaluator.

    Docker supplies the existing SQL/dependency environment. No provider/LLM
    calls, training, corpus scans, promotion or report deletion is added.
    """
    from pipelines.weather.surface_operations import lease
    runner=runner or subprocess.run;clock=clock or datetime.now(timezone.utc);state=Path(state or STATE)
    output=Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/system_evaluation'):raise ValueError('Use reports/system_evaluation for scheduled evidence')
    output.mkdir(parents=True,exist_ok=True)
    with lease(state):
        previous=read(state/'latest_success.json') if (state/'latest_success.json').exists() else None
        if (previous and timedelta(0)<=clock-datetime.fromisoformat(previous['finished_at'])<timedelta(hours=20)
                and evaluation_status(state=state,clock=clock)['status']=='CURRENT'):
            return dict(status='ALREADY_MEASURED_RECENTLY',run=previous['run'])
        name='daily_'+clock.strftime('%Y%m%dT%H%M%S%fZ');folder=output/name;relative=folder.relative_to(ROOT).as_posix()
        atomic_record(state/'status.json',dict(status='RUNNING',started_at=clock.isoformat(),run=relative))
        command=['docker','compose','run','--rm','--no-deps','--volume',str(ROOT)+':/workspace','--workdir','/workspace',
            '--env','PYTHONPATH=/workspace/backend:/workspace','--entrypoint','python','backend',
            '-m','pipelines.system_evaluation','run','--output',relative]
        flags={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
        try:
            with (state/(name+'.log')).open('x',encoding='utf-8') as stream:
                completed=runner(command,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,timeout=1800,check=False,**flags)
            if completed.returncode:raise RuntimeError('EVALUATOR_PROCESS_FAILED')
            manifest=read(folder/'measurement_manifest.json');summary=read(folder/'summary.json')
            for file in ('summary.json','measurements.csv','environment.json'):
                if sha(folder/file)!=manifest['files'].get(file):raise ValueError('Incomplete measurement evidence')
            if summary['failing_executions']:raise RuntimeError('TECHNICAL_REGRESSION_FOUND')
            control=Path(baseline) if baseline else ROOT/previous['run'] if previous else None
            comparison=None
            if control:
                destination=folder/'comparison'
                try:
                    verdicts=compare(control,folder,destination)
                    comparison=dict(status='COMPARED',verdicts=verdicts)
                except ValueError:
                    comparison=dict(status='INCOMPATIBLE_NOT_COMPARED',reason='Cohort, metric meaning, population or checksum changed; inspect immutable inputs.')
                    write(folder/'comparison_excluded.json',comparison)
            finished=read(folder/'environment.json')['finished_at_utc']
            pointer=dict(run=relative,manifest_sha256=sha(folder/'measurement_manifest.json'),finished_at=finished,comparison=comparison)
            atomic_record(state/'latest_success.json',pointer)
            result=dict(status='PASS',started_at=clock.isoformat(),finished_at=finished,run=relative,comparison=comparison)
            atomic_record(state/'status.json',result);return result
        except Exception as error:
            atomic_record(state/'status.json',dict(status='FAILED',started_at=clock.isoformat(),run=relative,error_type=type(error).__name__))
            raise


def _map_public_response(response, transform):
    """Alter visible fields only; internal copies must never satisfy the audit."""
    from copy import deepcopy
    result=deepcopy(response)
    result['answer']=transform(result.get('answer',''))
    sections=result.setdefault('advisory_sections',{})
    for key in ('main_answer','reasons','steps','conditional_references','notes'):
        value=sections.get(key,'' if key=='main_answer' else [])
        sections[key]=transform(value) if isinstance(value,str) else [transform(v) for v in value]
    return result


def publication_mutations(expected,response):
    """Known-loss controls derived from required source text, never new gold."""
    sections=response.get('advisory_sections') or {}
    public='\n'.join([response.get('answer',''),sections.get('main_answer',''),
        *[v for key in ('reasons','steps','conditional_references','notes') for v in sections.get(key,[])]])
    required='\n'.join([expected['main_answer'],*expected.get('reasons',[])])
    changes=[('visible_text_removed',lambda _: '')]
    citation=re.search(r'\[(\d+)\]',required)
    if citation and citation[0] in public:
        changes.append(('citation_owner',lambda s:s.replace(citation[0],'[99999]')))
    numeric=None
    for match in re.finditer(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(mm|cm|m/s|°C|%|ngày)(?!\w)',required):
        pattern=re.compile(r'(?<![\d.,])'+re.escape(match[1])+r'\s*'+re.escape(match[2])+r'(?!\w)')
        if pattern.search(public):numeric=(pattern,'9'+match[1]+' '+match[2]);break
    if numeric:
        changes.append(('source_number',lambda s:numeric[0].sub(numeric[1],s)))
    if re.search(r'ngày sau gieo',required,re.I) and re.search(r'ngày sau gieo',public,re.I):
        changes.append(('age_origin',lambda s:re.sub('ngày sau gieo','ngày sau cắt',s,flags=re.I)))
    if re.search(r'\bKhông\b',required,re.I) and re.search(r'\bKhông\b',public,re.I):
        changes.append(('source_negation',lambda s:re.sub(r'\bKhông\b','Luôn',s,flags=re.I)))
    if 'Phạm vi và điều kiện' in required and re.search(r'^– ',public,re.M):
        changes.append(('source_condition_removed',lambda s:re.sub(r'^– [^\n]*','– ĐIỀU KIỆN ĐÃ BỊ BỎ',s,flags=re.M)))
    result=[]
    for name,transform in changes:
        mutated=_map_public_response(response,transform)
        mutated['advisory_sections']['diagnostic_original_sections']=expected
        result.append((name,mutated))
    return result


def audit_publication_contract(run,output):
    """Parallel V3/V4 measurement of sealed outputs; no historical relabelling."""
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.canonical_reference import reference_sections
    from app.services.agronomy.farmer_answer import REFERENCE_WORDING_EQUIVALENTS
    from pipelines.knowledge.agronomy_evaluation import canonical_public_projection_retained,canonical_publication_audit
    from pipelines.development_evaluation import seal_output
    run,output=map(Path,(run,output))
    if output.exists():raise ValueError('Use a new contract-audit directory')
    path=run/'rag/answers.jsonl';manifest=read(run/'measurement_manifest.json')
    if manifest['files']['rag/answers.jsonl']!=sha(path):raise ValueError('Saved component outputs changed')
    output.mkdir(parents=True);records=[];controls=[];excluded=[]
    for row in [json.loads(s) for s in path.read_text(encoding='utf8').splitlines()]:
        if row['variant']!='canonical_reference':continue
        if row.get('reference_packet') is None:
            excluded.append(dict(case_id=row['case_id'],reason='CONTROLLED_SCOPE_CLARIFICATION_NO_REFERENCE_PACKET'));continue
        request=ChatRequest(**row['input']);expected=reference_sections(row['reference_packet'],request)
        response=row['response'];v3=canonical_public_projection_retained(expected,response,request)
        v4=canonical_publication_audit(expected,response,request)
        inverse=_map_public_response(response,lambda s:_inverse_declared_wording(s,REFERENCE_WORDING_EQUIVALENTS))
        records.append(dict(case_id=row['case_id'],v3=v3,v4=v4['passed'],missing_v4=v4['missing'],
            v3_after_wording_inversion=canonical_public_projection_retained(expected,inverse,request),
            source_row_sha256=hashlib.sha256(json.dumps(row,ensure_ascii=False,sort_keys=True).encode()).hexdigest()))
        if not v4['passed']:continue
        for name,mutated in publication_mutations(expected,response):
            result=canonical_publication_audit(expected,mutated,request)
            # Persist only the public delta, not repeated private/internal trace.
            projection=lambda r:dict(answer=r.get('answer',''),**{k:r.get('advisory_sections',{}).get(k)
                for k in ('main_answer','reasons','steps','conditional_references','notes')})
            controls.append(dict(case_id=row['case_id'],fault=name,rejected=not result['passed'],
                internal_expected_copy_present=True,missing=result['missing'],
                public_before=projection(response),public_after=projection(mutated)))
    for name,values in [('cases.jsonl',records),('negative_controls.jsonl',controls)]:
        with (output/name).open('x',encoding='utf8') as stream:
            for item in values:stream.write(json.dumps(item,ensure_ascii=False)+'\n')
    write(output/'excluded.json',excluded)
    metrics=[ratio('rag_publication','canonical_reference','v3_retained',sum(r['v3'] for r in records),len(records),
        scope='PUBLIC_STRUCTURED_SOURCE_CONTRACT_V3_SCOPED_PROJECTION'),
        ratio('rag_publication','canonical_reference','v4_retained',sum(r['v4'] for r in records),len(records),
        scope='PUBLIC_SOURCE_ATOMS_V4'),
        ratio('rag_publication','known_source_loss_controls','v4_rejected',sum(r['rejected'] for r in controls),len(controls),
        scope='ENGINEERED_LOSS_CONTROLS_NOT_AGRONOMIC_LABELS')]
    table(output/'measurements.csv',metrics)
    summary=dict(evaluated=len(records),excluded=len(excluded),v3_passed=sum(r['v3'] for r in records),
        v4_passed=sum(r['v4'] for r in records),disagreements=sum(r['v3']!=r['v4'] for r in records),
        known_loss_controls=len(controls),known_loss_rejected=sum(r['rejected'] for r in controls),
        false_acceptances=sum(not r['rejected'] for r in controls),
        legacy_gate_unchanged=read(run/'summary.json')['decision'],serving_changed=False,
        expert_accuracy=None,decision=('NOT_AVAILABLE_EMPTY_COHORT' if not records or not controls else
            'SUPPORTED_V4_PRESERVATION_ONLY' if all(r['rejected'] for r in controls)
            and all(r['v4'] for r in records) else 'NO_GO_CONTRACT_FAILURE'))
    write(output/'summary.json',summary)
    seal_output(output,{str(path):sha(path),str(run/'measurement_manifest.json'):sha(run/'measurement_manifest.json'),
        str(Path(__file__)):sha(Path(__file__))})
    return summary


def _inverse_declared_wording(text,aliases):
    for original,display in sorted(aliases.items(),key=lambda t:len(t[1]),reverse=True):
        text=text.replace(display,original)
    return text


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['run','compare','recheck','scheduled','status','contract-audit']);parser.add_argument('--output',type=Path)
    parser.add_argument('--run',type=Path)
    parser.add_argument('--before',type=Path);parser.add_argument('--after',type=Path)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--record-incompatible-metrics',action='store_true',help='Record changed metric meanings as excluded; never calculate an improvement for them.')
    args=parser.parse_args()
    if args.command!='status' and not args.output:parser.error('This command requires --output')
    if args.command=='compare' and (not args.before or not args.after):parser.error('compare requires --before and --after')
    if args.command=='recheck' and not args.run:parser.error('recheck requires --run')
    if args.command=='contract-audit' and not args.run:parser.error('contract-audit requires --run')
    try:result=(audit_publication_contract(args.run,args.output) if args.command=='contract-audit' else run(args.output) if args.command=='run' else scheduled(args.output,args.baseline) if args.command=='scheduled'
        else recheck(args.run,args.output) if args.command=='recheck'
        else evaluation_status() if args.command=='status' else compare(args.before,args.after,args.output,args.record_incompatible_metrics))
    except Exception as error:raise SystemExit('System evaluation stopped: '+type(error).__name__+'; inspect saved failure marker.') from None
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
