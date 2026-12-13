"""Reproducible, read-only research evidence audit. Never trains or publishes.

Keep measurement, independent annotation and operational approval separate.
Run audit before knowledge; all output directories are immutable.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import gzip
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CANONICAL = Path('data/agri_rag/canonical')
VIEWS = Path('reports/agricultural_canonical/crop_knowledge')
CROPS = ('cai_xanh', 'ngo', 'cai_cuc', 'rau_muong', 'xa_lach')
KEYS = dict(sources='source_id', source_versions='source_version_id', sections='section_id',
            evidence='evidence_id', facts='fact_id', chunks='chunk_id',
            growth_stages='stage_id', environmental_requirements='requirement_id',
            care_practices='practice_id', entity_aliases='alias_id',
            experimental_observations='observation_id', fact_semantic_mappings='mapping_id')
REFERENCES = {'source_versions': {'source_id': 'sources'},
    'sections': {'source_id': 'sources', 'source_version_id': 'source_versions'},
    'evidence': {'source_id': 'sources', 'source_version_id': 'source_versions', 'section_id': 'sections'},
    'facts': {'evidence_id': 'evidence', 'source_version_id': 'source_versions'},
    'chunks': {'source_id': 'sources', 'source_version_id': 'source_versions', 'section_id': 'sections'},
    'experimental_observations': {'fact_id': 'facts', 'evidence_id': 'evidence'},
    'fact_semantic_mappings': {'fact_id': 'facts', 'evidence_id': 'evidence'}}


def sha(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def rows(path):
    with Path(path).open(encoding='utf-8-sig') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, default=str, allow_nan=False)


def table(path, data, fields=None):
    fields = fields or list(dict.fromkeys(k for row in data for k in row))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in data:
            writer.writerow({k: json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list, tuple)) else v
                             for k, v in row.items()})


def pk_check(frame, key):
    return dict(rows=len(frame), missing=int(frame[key].isna().sum()),
                duplicates=int(frame[key].duplicated().sum()))


def exact_span(evidence, section):
    """Offsets are relative to raw section, not to the normalized claim."""
    a, b = evidence.get('span_start'), evidence.get('span_end')
    if pd.isna(a) or pd.isna(b) or not isinstance(section.get('raw_text'), str):
        return False
    return 0 <= int(a) < int(b) <= len(section['raw_text']) and section['raw_text'][int(a):int(b)] == evidence['quote_raw']


def freeze(root, paths):
    root = Path(root).resolve()
    return {Path(p).resolve().relative_to(root).as_posix(): sha(p) for p in paths if p.is_file()}


def finish(root, output, inputs, started, extra=None):
    changed = [name for name, expected in inputs.items() if not (root / name).is_file() or sha(root / name) != expected]
    if changed:
        raise ValueError('Input changed during audit: ' + ', '.join(changed))
    write(output / 'environment.json', dict(started_at_utc=started, finished_at_utc=datetime.now(timezone.utc).isoformat(),
        python=sys.version, platform=platform.platform(), packages={n: importlib.metadata.version(n) for n in ['pandas', 'numpy', 'pyarrow']},
        random_seed=None, seed_reason='Deterministic file audit; no inference or sampling',
        command=sys.argv, database_writes=False, provider_calls=False, training=False, promotion=False))
    source = output / 'sources/research_completion.py'
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(Path(__file__).read_bytes())
    write(output / 'artifact_manifest.json', dict(schema='research_completion_v1', inputs=inputs,
        files=freeze(output, sorted(output.rglob('*'))), input_unchanged=True, **(extra or {})))


def verify(output, root=ROOT, archived_code=False):
    manifest = read(output / 'artifact_manifest.json')
    failures = [name for name, value in manifest['files'].items() if not (output / name).is_file() or sha(output / name) != value]
    changed = [name for name, value in manifest['inputs'].items() if not (root / name).is_file() or sha(root / name) != value]
    archived = {}
    if archived_code:
        # Historical code is allowed only when a sealed, byte-identical source
        # copy exists. Never substitute a snapshot for changed input data.
        candidates = {name: output/name for name in manifest['files']
                      if name.startswith('sources/') and name.endswith('.py') and name not in failures}
        for name in changed:
            if not name.endswith('.py'): continue
            matches = [path for path, source in candidates.items()
                       if sha(source) == manifest['inputs'][name]]
            if matches: archived[name] = sorted(matches)[0]
    unresolved = [name for name in changed if name not in archived]
    return dict(output_files_checked=len(manifest['files']), input_files_checked=len(manifest['inputs']),
                corrupt_outputs=failures, changed_inputs=changed, archived_code_matches=archived,
                unresolved_inputs=unresolved, current_workspace_matches_run=not changed,
                verified=not failures and not unresolved)


def runtime_probe(output):
    """Sanitized SQL/Qdrant read audit; no accounts, credentials or vector writes."""
    from sqlalchemy import create_engine,text,select,func
    from sqlalchemy.orm import Session
    from qdrant_client import QdrantClient
    from app.core.config import get_settings
    from app.models import AgroFact
    from pipelines.knowledge.agronomy_evaluation import capture_snapshot
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    started=datetime.now(timezone.utc).isoformat();settings=get_settings()
    index_path=ROOT/'reports/agricultural_canonical/qdrant_evaluation_index.json'; index=read(index_path)
    inputs=freeze(ROOT,[Path(__file__),index_path,ROOT/'configs/weather_model_release.json'])
    engine=create_engine(settings.database_url)
    try:
        with engine.connect() as connection,connection.begin():
            connection.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
            if connection.scalar(text('SHOW transaction_read_only'))!='on':raise ValueError('Read-only SQL not enforced')
            with Session(bind=connection) as session:
                snapshot=capture_snapshot(session,settings.rag_v2_release_id)
                published=session.scalar(select(func.count()).select_from(AgroFact).where(
                    AgroFact.release_id==settings.rag_v2_release_id,AgroFact.review_status=='PUBLISHED',AgroFact.published_at.is_not(None)))
                weather_counts={name:connection.scalar(text('SELECT count(*) FROM '+name)) for name in ('forecast_runs','forecast_values','weather_grids')}
                after=capture_snapshot(session,settings.rag_v2_release_id)
                if snapshot['database_snapshot_id']!=after['database_snapshot_id'] or session.new or session.dirty or session.deleted:
                    raise ValueError('SQL snapshot changed')
    finally:engine.dispose()
    write(output/'sql_snapshot.json',snapshot)
    client=QdrantClient(url=settings.qdrant_url,timeout=60)
    collection=index['collection'];before=client.get_collection(collection)
    scanned=0;vector_count=0;names=Counter();dims=Counter();invalid_vectors=0;offset=None;point_ids=[]
    try:
        while True:
            points,offset=client.scroll(collection_name=collection,offset=offset,limit=128,with_payload=False,with_vectors=True)
            for point in points:
                point_ids.append(str(point.id));scanned+=1
                bank=point.vector if isinstance(point.vector,dict) else {'default':point.vector}
                for name,vector in bank.items():
                    array=np.asarray(vector,dtype=np.float32)
                    vector_count+=1;names[name]+=1;dims[str(array.shape)]+=1
                    invalid_vectors+=int(array.shape!=(768,) or not np.isfinite(array).all())
            if offset is None:break
        current=client.get_collection(collection)
        if len(set(point_ids))!=scanned or before.points_count!=current.points_count or current.points_count!=scanned:
            raise ValueError('Qdrant collection changed or scan incomplete')
    finally:client.close()
    probe=dict(schema='live_research_runtime_probe_v1',observed_at_utc=datetime.now(timezone.utc).isoformat(),
        status='VERIFIED_SQL_REPEATABLE_READ_AND_QDRANT_SCAN',sql_snapshot_id=snapshot['database_snapshot_id'],
        sql_table_counts={name:r['count'] for name,r in snapshot['table_fingerprints'].items()},
        sql_declared_published_facts=int(published),published_scope='Row status/published_at in active release, not independent semantic/agronomic approval',
        weather_sql_counts=weather_counts,qdrant=dict(collection=collection,actual_points=scanned,actual_named_vectors=vector_count,
            vector_names=dict(names),vector_shapes=dict(dims),invalid_vectors=invalid_vectors,
            expected_index_points=index['points'],expected_index_vectors=index['named_vectors'],
            point_ids_sha256=hashlib.sha256(json.dumps(sorted(point_ids)).encode()).hexdigest(),
            scan_consistency='Sequential full scan with stable before/after point count; no cross-store atomic snapshot or vector-value equality claimed'),
        source_release=settings.rag_v2_release_id,database_writes=False,index_writes=False,
        model_inference=False,provider_calls=False,credentials_exported=False,accounts_exported=False)
    write(output/'runtime_snapshot.json',probe)
    table(output/'live_data_inventory.csv',[
        dict(dataset='sql_facts',rows=snapshot['table_fingerprints']['agro_facts']['count'],status='VERIFIED_CURRENT_READ'),
        dict(dataset='sql_declared_published_facts',rows=published,status='VERIFIED_ROW_STATUS_NOT_EXPERT_APPROVAL'),
        dict(dataset='qdrant_points',rows=scanned,status='VERIFIED_FULL_SCAN'),
        dict(dataset='qdrant_named_vectors',rows=vector_count,status='VERIFIED_ACTUAL_VECTOR_PRESENCE')])
    finish(ROOT,output,inputs,started,dict(phase=1,status='LIVE_READ_SUPPLEMENT_NO_OPERATIONAL_SKILL_CLAIM'))
    return probe


def serving_probe_counts(probe):
    """Accept actual recorded scans; Docker status alone never supplies data counts."""
    if (probe.get('schema')!='live_research_runtime_probe_v1'
            or probe.get('status')!='VERIFIED_SQL_REPEATABLE_READ_AND_QDRANT_SCAN'):
        return {}
    sql=probe.get('sql_table_counts') or {}; qdrant=probe.get('qdrant') or {}
    counts=dict(sql_facts=sql.get('agro_facts'),sql_published_facts=probe.get('sql_declared_published_facts'),
        qdrant_points=qdrant.get('actual_points'),qdrant_vectors=qdrant.get('actual_named_vectors'))
    if any(type(v) is not int or v<0 for v in counts.values()):raise ValueError('Live probe has missing/invalid counts')
    if (not probe.get('observed_at_utc') or not probe.get('sql_snapshot_id')
            or sum((qdrant.get('vector_names') or {}).values())!=counts['qdrant_vectors']):
        raise ValueError('Live probe lacks snapshot/time/actual vector presence')
    return counts


def audit(output, runtime_probe=None, root=ROOT):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    corpus = root / CANONICAL
    paths = sorted(corpus.glob('*.parquet')) + [corpus / 'corpus_manifest.json']
    paths += sorted((root / VIEWS).glob('*.parquet')) + [root / VIEWS / 'view_receipt.json']
    paths += [root / p for p in ['configs/weather_model_release.json', 'configs/weather_contract.yaml',
        'configs/weather_surface_operations.json', 'backend/app/core/config.py',
        'backend/app/services/chat/service.py', 'backend/app/services/agronomy/decision.py',
        'backend/app/services/agronomy/presentation.py', 'pipelines/knowledge/canonical_retrieval.py']]
    inputs = freeze(root, paths)
    frames = {p.stem: pd.read_parquet(p) for p in sorted(corpus.glob('*.parquet'))}
    data, checks = [], []
    manifest = read(corpus / 'corpus_manifest.json')
    view_receipt = read(root / VIEWS / 'view_receipt.json')
    for name, frame in frames.items():
        p = corpus / (name + '.parquet')
        declared = manifest['files'].get(p.name, {}).get('sha256')
        # rejections is deliberately outside the canonical data-table manifest.
        # Its bytes are bound in the separately versioned view input receipt.
        hash_authority = 'canonical manifest'
        if declared is None:
            declared = view_receipt.get('input_parquet_sha256', {}).get(p.name)
            hash_authority = 'derived-view input receipt'
        correct = sha(p) == declared
        checks.append(dict(check='manifest:' + name, passed=correct, numerator=int(correct), denominator=1, details=hash_authority))
        if name in KEYS:
            key = KEYS[name]
            profile = pk_check(frame, key)
            checks.append(dict(check='primary_key:' + name, passed=not profile['missing'] and not profile['duplicates'],
                               numerator=profile['missing'] + profile['duplicates'], denominator=len(frame), details=profile))
        data.append(dict(component='canonical', dataset=name, rows=len(frame), historical_count=manifest['counts'].get(name),
            status='VERIFIED' if correct else 'PARTIAL', path=p.relative_to(root).as_posix(), sha256=sha(p),
            interpretation='File rows; projections are not independent evidence or studies'))
    for name, relations in REFERENCES.items():
        for key, target in relations.items():
            missing = int((~frames[name][key].dropna().isin(frames[target][KEYS[target]])).sum())
            checks.append(dict(check=f'foreign_key:{name}:{key}', passed=missing == 0, numerator=missing,
                               denominator=len(frames[name]), details=target))
    sections = frames['sections'].set_index('section_id').to_dict('index')
    invalid = []
    for e in frames['evidence'].to_dict('records'):
        s = sections.get(e['section_id'], {})
        if not exact_span(e, s) or e['source_id'] != s.get('source_id') or e['source_version_id'] != s.get('source_version_id'):
            invalid.append(e['evidence_id'])
    checks.append(dict(check='evidence_exact_span_and_source_identity', passed=not invalid, numerator=len(invalid),
                       denominator=len(frames['evidence']), details=invalid))
    assets = []
    for v in frames['source_versions'].to_dict('records'):
        p = root / v['asset_path'] if v.get('asset_path') else None
        valid = bool(p and p.is_file() and sha(p) == v['binary_sha256'])
        if p and p.is_file(): inputs[p.relative_to(root).as_posix()] = sha(p)
        assets.append(dict(source_version_id=v['source_version_id'], path=v.get('asset_path'),
            bytes=p.stat().st_size if p and p.is_file() else None, sha256=v['binary_sha256'],
            status='VERIFIED' if valid else 'MISSING', web_availability='NOT_CHECKED_LIVE',
            reason='Local snapshot checksum; URL liveness is not proved'))
    checks.append(dict(check='original_assets_sha256', passed=all(x['status'] == 'VERIFIED' for x in assets),
        numerator=sum(x['status'] != 'VERIFIED' for x in assets), denominator=len(assets), details='source_asset_audit.csv'))
    receipt = read(root / VIEWS / 'view_receipt.json')
    bound = receipt['canonical_manifest_sha256'] == sha(corpus / 'corpus_manifest.json')
    for name in ['crop_growth_conditions', 'crop_care_practices']:
        p = root / VIEWS / (name + '.parquet')
        valid = bound and sha(p) == receipt['outputs_sha256'][p.name]
        data.append(dict(component='derived_view', dataset=name, rows=len(pd.read_parquet(p)),
            historical_count=1717 if name == 'crop_growth_conditions' else 299, status='VERIFIED' if valid else 'PARTIAL',
            path=p.relative_to(root).as_posix(), sha256=sha(p), interpretation='Regenerable view, not another corpus'))
        checks.append(dict(check='view_binding:' + name, passed=valid, numerator=int(valid), denominator=1, details='canonical and view SHA256'))
    runtime = read(runtime_probe) if runtime_probe else dict(status='MISSING', reason='No current sanitized runtime probe')
    live_counts=serving_probe_counts(runtime)
    # Historical counts and Docker process status do not establish live data counts.
    for name, historical in [('sql_facts', 309), ('sql_published_facts', 14), ('qdrant_points', 2982), ('qdrant_vectors', 5964)]:
        data.append(dict(component='serving', dataset=name, rows=live_counts.get(name), historical_count=historical,
            status='VERIFIED_AT_PROBE_TIME' if live_counts else 'BLOCKED',path=str(runtime_probe) if runtime_probe else 'docker runtime probe',
            sha256=sha(Path(runtime_probe)) if runtime_probe else None,
            interpretation='Actual read at '+str(runtime.get('observed_at_utc'))+'; publication status is not expert approval' if live_counts
                else 'Live read unavailable; historical count not reused as current'))
    bench, exposure = benchmark_audit(root, inputs)
    experiments = experiment_audit(root, inputs)
    training = training_audit(root, inputs)
    if runtime_probe:
        probe_path = Path(runtime_probe).resolve()
        if probe_path.is_relative_to(root): inputs[probe_path.relative_to(root).as_posix()] = sha(probe_path)
    runtime.update(source_defaults_are_not_runtime_confirmation=True,
        source_config_sha256={n: h for n, h in inputs.items() if n.startswith(('configs/', 'backend/'))},
        runtime_sql_counts=runtime.get('sql_table_counts') if live_counts else None,
        runtime_qdrant_counts=runtime.get('qdrant') if live_counts else None,
        inference_readiness='NOT_ESTABLISHED_BY_READ_ONLY_DATA_COUNTS' if live_counts else 'BLOCKED_WHILE_SERVICES_UNAVAILABLE',active_release_changed=False)
    missing = ([] if live_counts else [dict(component='runtime', requirement='Fresh SQL and Qdrant snapshot', status='BLOCKED',
        reason='Current sanitized SQL/Qdrant data read not supplied',next_action='Run runtime-probe; never import historical counts as current')]) + [
        dict(component='retrieval', requirement='Independent relevance labels', status='BLOCKED',
        reason='Inspect qrels and annotation workbook; empty labels are not zero accuracy', next_action='Blind human pilot on development families, then adjudicate'),
        dict(component='decision', requirement='Independent agronomic expected actions', status='BLOCKED',
        reason='150-case synthetic technical ablation is not expert gold', next_action='Prepare expert packet and source-bound labels before scoring'),
        dict(component='answer', requirement='Unseen confirmation and judge stability', status='MISSING',
        reason='Existing answers and splits already judged/reviewed for repairs', next_action='New family confirmation protocol; include full source panel and repeated/reversed judging'),
        dict(component='weather', requirement='Mature operational TCN/ERA5 matched cohort', status='PARTIAL',
        reason='Historical test skill does not establish IFS-input transfer skill', next_action='Inventory issued packets and ERA5 availability per target/interval')]
    table(output / 'data_inventory.csv', data)
    table(output / 'integrity_checks.csv', checks)
    table(output / 'source_asset_audit.csv', assets)
    table(output / 'benchmark_inventory.csv', bench)
    table(output / 'experiment_inventory.csv', experiments)
    table(output / 'dataset_exposure_audit.csv', exposure)
    table(output / 'weather_training_cohort.csv', training)
    table(output / 'missing_evidence.csv', missing)
    write(output / 'runtime_configuration_audit.json', runtime)
    fails = [r['check'] for r in checks if not r['passed']]
    (output / 'PHASE_1_AUDIT_REPORT.md').write_text(
        '# Phase 1 — kiểm tra bằng chứng hiện có\n\n'
        f'Thời điểm bắt đầu UTC: {started}. Chỉ đọc, không huấn luyện, không gọi LLM, không đổi release.\n\n'
        'Dữ liệu đã kiểm: canonical Parquet, view dẫn xuất, asset gốc, bộ câu hỏi, qrels, dự báo/xếp hạng đã lưu, manifest thực nghiệm và probe Docker hiện tại. '
        'Các đường dẫn và SHA256 có trong artifact_manifest.json; không sao chép lại toàn bộ corpus.\n\n'
        f'Đếm trực tiếp: {len(frames["sources"])} nguồn; {len(frames["source_versions"])} phiên bản; '
        f'{len(frames["sections"])} phần; {len(frames["evidence"])} bằng chứng; {len(frames["facts"])} phát biểu. '
        'Các projection/view không được cộng thành số nghiên cứu độc lập.\n\n'
        f'Kiểm tính toàn vẹn: {len(checks) - len(fails)}/{len(checks)} phép kiểm đạt; lỗi: {fails}. '
        'Kiểm này xác nhận cấu trúc/nguồn, không xác nhận tối ưu sinh học hoặc tính đúng nông học.\n\n'
        'Số 309/14 của SQL và 2.982/5.964 của Qdrant là mốc lịch sử. Dịch vụ hiện dừng nên giá trị hiện tại để trống. '
        'Không mở rộng tính năng và không khởi động/thay cấu hình dịch vụ trong audit.\n\n'
        'Đã đối chiếu exposure bằng file xếp hạng và câu trả lời, không xem tên test là bằng chứng chưa tiếp xúc. '
        'Nhãn agent/LLM và nhãn người thật được giữ riêng. Benchmark thiếu nhãn không có Precision/Recall giả.\n\n'
        'Chi tiết kết quả, cohort huấn luyện theo năm, hash và số ứng viên chưa chấm nằm trong các CSV. '
        'Thực nghiệm cũ chỉ có manifest được kiểm kê là PARTIAL; chưa mặc nhiên tái lập toàn bộ mô hình.\n\n'
        f'Quyết định: {"NO-GO: cần sửa tính toàn vẹn" if fails else "PARTIAL GO: tiếp tục EDA và chuẩn bị annotation từ snapshot"}. '
        'NO-GO cho kết luận chất lượng vận hành và nông học khi thiếu reference/nhãn.\n\n'
        'Bước tiếp: Phase 2 trên view hiện có; Phase 3 chuẩn bị pilot che tên phương pháp và kiểm soát nhập nhãn; '
        'Phase 4 truy vết 150/450; Phase 5 bộ xác nhận mới; Phase 6 ghép reference đã trưởng thành. '
        'Chưa hoàn tất toàn bộ nhiệm vụ nhiều phase.\n', encoding='utf-8')
    finish(root, output, inputs, started, dict(phase=1, integrity_failures=fails))
    return dict(output=str(output), integrity_checks=len(checks), integrity_failures=fails,
                benchmark_datasets=len(bench), experiment_records=len(experiments), task_complete=False)


def benchmark_audit(root, inputs):
    specs = [('retrieval_questions', 'reports/rag_benchmark/dataset/queries_v1.jsonl', 300),
        ('reference_qrels', 'reports/rag_benchmark/dataset/qrels_reference_v1.jsonl', 300),
        ('published_qrels', 'reports/rag_benchmark/dataset/qrels_published_v1.jsonl', 300),
        ('candidate_annotation', 'reports/rag_benchmark/dataset/annotation_pack.csv', 10040),
        ('canonical_regression', 'configs/rag_sources/canonical_chat_cases_v1.jsonl', 50),
        ('decision_cases', 'agronomy_eval_package/agronomy_eval_cases_v1.jsonl', 150),
        ('decision_saved_executions', 'reports/system_evaluation/20261128_farmer_scope_v1/decision/results.jsonl', 450),
        ('prompt_pilot_ratings', 'reports/answer_quality/20261128_run03/report_final01/ratings.jsonl', 48),
        ('answer_paired_development_metric_rows', 'reports/answer_quality/20261128_farmer_product_delivery/paired_development.csv', 96)]
    specs += [('answer:' + p.parent.name, p.relative_to(root).as_posix(), 80)
              for p in sorted((root / 'reports/answer_quality').glob('*/cases.jsonl'))]
    result, exposure = [], []
    ranked_path = root / 'reports/rag_benchmark/runs/technical_20261122_v2_no_soil/ranked_results.jsonl'
    ranked = rows(ranked_path) if ranked_path.exists() else []
    if ranked_path.exists(): inputs[ranked_path.relative_to(root).as_posix()] = sha(ranked_path)
    executed = {r.get('qid') for r in ranked}
    for kind, name, old in specs:
        p = root / name
        if not p.exists():
            result.append(dict(dataset=kind, rows=None, historical_count=old, status='MISSING', path=name))
            continue
        items = rows(p) if p.suffix == '.jsonl' else pd.read_csv(p, keep_default_na=False).to_dict('records')
        inputs[name] = sha(p)
        annotated = sum(bool(r.get('reviewer_id')) and bool(r.get('grades')) for r in items)
        if 'qrels' in kind:
            annotation_status = 'BLOCKED' if not annotated else 'PARTIAL'
        else:
            annotation_status = 'VERIFIED'
        result.append(dict(dataset=kind, rows=len(items), historical_count=old, status=annotation_status, path=name,
            sha256=sha(p), completed_label_records=annotated,
            notes='Count/read integrity only; question quality and independence not inferred'))
        if kind == 'candidate_annotation':
            for mode, subset in pd.DataFrame(items).groupby('mode'):
                result.append(dict(dataset='candidate_pool:' + mode, rows=len(subset), historical_count=9440 if mode == 'reference' else 600,
                    status='PARTIAL', path=name, completed_label_records=int(subset['grade'].astype(bool).sum()),
                    notes='Blind review required; pool grades currently not independently confirmed'))
        if kind == 'retrieval_questions':
            for q in items:
                exposure.append(dict(dataset=kind, question_id=q['qid'], family_id=q['family_id'], original_split=q['split'],
                    execution_observed=q['qid'] in executed, current_role='HISTORICAL_EXPOSED_NOT_CERTIFIED_UNSEEN' if q['qid'] in executed else 'INDEPENDENCE_NOT_CONFIRMED',
                    label_origin=q.get('question_source'), independent_human_label=False,
                    evidence=ranked_path.relative_to(root).as_posix()))
        if kind.startswith('answer:'):
            answers = p.parent / 'system_answers.jsonl'
            known = {r.get('case_id') for r in rows(answers)} if answers.exists() else set()
            if answers.exists(): inputs[answers.relative_to(root).as_posix()] = sha(answers)
            for q in items:
                exposure.append(dict(dataset=kind, question_id=q.get('case_id'), family_id=q.get('family_id', q.get('intent')),
                    original_split=q.get('split'), execution_observed=q.get('case_id') in known,
                    current_role='PREVIOUSLY_REVIEWED_DEVELOPMENT_OR_HISTORICAL', label_origin=q.get('label_status', 'AUTHORED_NOT_EXPERT_GOLD'),
                    independent_human_label=False, evidence=answers.relative_to(root).as_posix()))
    for name in ['reports/agricultural_canonical/chunking_embedding_result.json', 'reports/agricultural_canonical/qdrant_evaluation_index.json']:
        p = root / name
        if p.exists():
            inputs[name] = sha(p)
            obj = read(p)
            result.append(dict(dataset=p.stem, rows=len(obj['strategies']) if 'strategies' in obj else obj['points'],
                historical_count=9 if 'strategies' in obj else 2982, status='PARTIAL', path=name,
                notes='Saved technical evidence; live index contents/algorithm quality not established'))
    pair_path = root / 'reports/answer_quality/20261128_farmer_product_delivery/paired_development.csv'
    if pair_path.exists():
        pairs = pd.read_csv(pair_path)
        result.append(dict(dataset='answer_paired_development_cases', rows=int(pairs['case_id'].nunique()),
            historical_count=16, status='VERIFIED', path=pair_path.relative_to(root).as_posix(),
            notes='Distinct case IDs; six rubric dimensions per pair, not 96 independent cases'))
    return result, exposure


def experiment_audit(root, inputs):
    selected = ('experiment_manifest.json', 'measurement_manifest.json', 'COMPLETE.json', 'failed_run.json')
    result = []
    roots = ['reports/weather_ai', 'reports/rag_benchmark', 'reports/answer_quality', 'reports/system_evaluation']
    for folder in roots:
        for p in sorted((root / folder).rglob('*.json')):
            if p.name not in selected:
                continue
            name = p.relative_to(root).as_posix()
            try:
                obj = read(p)
                status = 'PARTIAL' if p.name != 'failed_run.json' else 'BLOCKED'
                result.append(dict(path=name, marker=p.name, status=status, sha256=sha(p),
                    declared_status=obj.get('status', obj.get('decision')), files_declared=len(obj.get('files', {})),
                    verification_scope='Manifest parsed and hashed; full replay not performed'))
                inputs[name] = sha(p)
            except (ValueError, OSError) as error:
                result.append(dict(path=name, marker=p.name, status='MISSING', error=type(error).__name__))
    return result


def training_audit(root, inputs):
    # Inspect actual frozen origins used by the common L28/H60 cohort; never rewrite historical years.
    p = root / 'reports/weather_ai/phase3/phase3_kaggle_v1_20261122/phase3_frozen/origins_train.parquet'
    result = []
    if p.exists():
        inputs[p.relative_to(root).as_posix()] = sha(p)
        frame = pd.read_parquet(p)
        column = next((k for k in ['origin_hour', 'origin', 'origin_time'] if k in frame), None)
        if column:
            dates = pd.to_datetime(frame[column], unit='h', utc=True) if pd.api.types.is_numeric_dtype(frame[column]) else pd.to_datetime(frame[column], utc=True)
            for year, n in dates.dt.year.value_counts().sort_index().items():
                result.append(dict(scope='FROZEN_COMMON_TRAIN_ORIGINS', split='train', year=int(year), origins=int(n),
                    first_origin=dates[dates.dt.year == year].min(), last_origin=dates[dates.dt.year == year].max(),
                    path=p.relative_to(root).as_posix(), status='VERIFIED', interpretation='Origin rows; not independent grid/lead samples'))
    p = root / 'data/weather/research/era5_state/era5_surface_6h_v1_20261121/valid_hour.npy'
    if p.exists():
        inputs[p.relative_to(root).as_posix()] = sha(p)
        hours = np.load(p, allow_pickle=False, mmap_mode='r')
        dates = pd.to_datetime(hours, unit='h', utc=True)
        result.append(dict(scope='AVAILABLE_BASE_ERA5_STATES_NOT_ALL_USED_IN_TRAINING', split=None, year=None,
            origins=len(hours), first_origin=dates.min(), last_origin=dates.max(), path=p.relative_to(root).as_posix(), status='VERIFIED'))
    return result or [dict(scope='TRAIN_ORIGINS', status='MISSING', reason='Actual origin artifact absent; metadata alone not substituted')]


def present(value):
    return value is not None and not (isinstance(value, float) and np.isnan(value)) and str(value).strip() not in ('', '{}', 'null', 'None')


def coverage_status(row):
    """Disposition for direct-sown upland leaf use, not source truth grading.

    Research-only and technical reviews never establish local applicability.
    A source scope mismatch remains valuable as a research reference.
    """
    if present(row.get('conflict_note')):
        return 'CONFLICTING'
    system = str(row.get('production_system', '')).casefold().replace(' ', '')
    if any(word in system for word in ('hydroponic', 'dwc', 'nft', 'water-grown', 'paddy_field')):
        return 'SCOPE_MISMATCH'
    status = str(row.get('review_status', ''))
    if any(word in status for word in ('REVIEW_REQUIRED', 'HELD', 'PENDING', 'REJECTED')):
        return 'REVIEW_REQUIRED'
    # Current canonical views explicitly disallow automatic runtime use. Even a
    # future runtime flag is insufficient by itself for expert/local validation.
    return 'REFERENCE_ONLY'


def knowledge(output, audit_path, root=ROOT):
    audit_path = Path(audit_path).resolve()
    if not verify(audit_path, root)['verified']:
        raise ValueError('Phase 1 input or output changed; create a new audit first')
    prior = read(audit_path / 'artifact_manifest.json')
    if prior.get('integrity_failures'):
        raise ValueError('Resolve Phase 1 integrity failures before EDA')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    paths = sorted((root / CANONICAL).glob('*.parquet')) + sorted((root / VIEWS).glob('*'))
    paths += [audit_path / 'artifact_manifest.json', audit_path / 'source_asset_audit.csv']
    inputs = freeze(root, paths)
    growth = pd.read_parquet(root / VIEWS / 'crop_growth_conditions.parquet').copy()
    care = pd.read_parquet(root / VIEWS / 'crop_care_practices.parquet').copy()
    sources = pd.read_parquet(root / CANONICAL / 'sources.parquet')
    evidence = pd.read_parquet(root / CANONICAL / 'evidence.parquet')
    versions = pd.read_parquet(root / CANONICAL / 'source_versions.parquet')
    for frame, group, variable, value in [(growth, 'condition_group', 'variable', 'value_text'),
                                          (care, 'care_group', 'practice_type', 'action')]:
        frame['group'] = frame[group]
        frame['dimension'] = frame[variable]
        frame['source_value'] = frame[value]
        frame['coverage_status'] = [coverage_status(r) for r in frame.to_dict('records')]
    common = ['crop_id', 'growth_stage', 'group', 'dimension', 'production_system', 'coverage_status',
              'evidence_id', 'source_id', 'source_version_id', 'source_value', 'review_status', 'source_locator_json', 'interpretation']
    combined = pd.concat([growth[common], care[common]], ignore_index=True)
    # Observed combinations only. GENERAL is not copied into missing life stages.
    dims = ['crop_id', 'growth_stage', 'group', 'dimension', 'production_system', 'coverage_status']
    matrix = []
    for keys, group in combined.groupby(dims, dropna=False, sort=True):
        r = dict(zip(dims, (None if pd.isna(x) else x for x in keys)))
        r.update(view_rows=len(group), unique_evidence=int(group['evidence_id'].nunique()),
                 unique_sources=int(group['source_id'].nunique()), evidence_ids=sorted(group['evidence_id'].unique()),
                 source_versions=sorted(group['source_version_id'].unique()), source_value_example=group['source_value'].iloc[0],
                 source_locator_example=group['source_locator_json'].iloc[0], source_interpretation=group['interpretation'].iloc[0])
        matrix.append(r)
    table(output / 'knowledge_coverage_matrix.csv', matrix)
    by_crop = []
    for crop in CROPS:
        subset = combined[combined['crop_id'] == crop]
        source_count = sum(crop in list(ids) for ids in sources['crop_ids'])
        by_crop.append(dict(crop_id=crop, canonical_sources=source_count, view_sources=int(subset['source_id'].nunique()),
            view_unique_evidence=int(subset['evidence_id'].nunique()), growth_rows=int((growth['crop_id'] == crop).sum()),
            care_rows=int((care['crop_id'] == crop).sum()), verified_applicable_rows=0,
            interpretation='Counts do not measure complete agronomic knowledge; expert/local transfer pending'))
    table(output / 'knowledge_coverage_by_crop.csv', by_crop)
    for name, dims in [('stage', ['crop_id', 'growth_stage']), ('variable', ['crop_id', 'group', 'dimension'])]:
        items = []
        for keys, subset in combined.groupby(dims, dropna=False, sort=True):
            items.append(dict(zip(dims, keys), view_rows=len(subset), unique_evidence=int(subset['evidence_id'].nunique()),
                              sources=int(subset['source_id'].nunique())))
        table(output / f'knowledge_coverage_by_{name}.csv', items)
    missing = []
    # Existing source-supported stage registry and missing-information receipt.
    # No synthetic days, common-stage taxonomy or Cartesian expansion.
    for item in read(root / VIEWS / 'missing_information.json'):
        for stage in item.get('stages', []):
            for group in stage['missing_stage_specific_groups']:
                missing.append(dict(crop_id=item['crop_id'], growth_stage=stage['stage'], missing_quantity=group,
                    status='MISSING', scope='STAGE_SPECIFIC_RECORD_IN_CURRENT_VIEW', reason=stage['meaning'],
                    general_reference_may_exist=group in stage.get('general_reference_groups_available', [])))
        for group in item.get('missing_care_categories', []):
            missing.append(dict(crop_id=item['crop_id'], growth_stage='GENERAL', missing_quantity=group,
                status='MISSING', scope='CARE_RECORD_IN_CURRENT_VIEW', reason='No current view record; not a claim of literature absence'))
    table(output / 'missing_knowledge.csv', missing)
    conflicts = combined[combined['coverage_status'] == 'CONFLICTING'].to_dict('records')
    table(output / 'conflicting_evidence.csv', conflicts, list(combined.columns))
    source_map = sources.set_index('source_id').to_dict('index')
    review_queue = []
    for e in evidence.to_dict('records'):
        review_queue.append(dict(evidence_id=e['evidence_id'], crop_id=e['crop_id'], source_id=e['source_id'],
            source_version_id=e['source_version_id'], source_title=source_map[e['source_id']]['title'],
            statement=e['statement'], quote_raw=e['quote_raw'], source_locator=e['locator_json'],
            technical_verification=e['verification_status'], technical_review_status=e['review_status'],
            machine_suggested_label=None, human_verified_label=None, adjudicated_label=None,
            reviewer_id=None, annotation_status='PENDING_INDEPENDENT_SCOPE_REVIEW'))
    table(output / 'evidence_review_queue.csv', review_queue)
    assets = pd.read_csv(audit_path / 'source_asset_audit.csv', keep_default_na=False).set_index('source_version_id')
    quality = []
    for v in versions.to_dict('records'):
        s = source_map[v['source_id']]
        quality.append(dict(source_id=v['source_id'], source_version_id=v['source_version_id'], source_title=s['title'],
            source_type=s['source_type'], doi=s['doi'], urls=list(s['canonical_urls']),
            source_review_status=s['review_status'], rights_status=v['rights_status'],
            local_snapshot_status=assets.loc[v['source_version_id'], 'status'], web_availability='NOT_CHECKED_LIVE',
            evidence_count=int((evidence['source_version_id'] == v['source_version_id']).sum()),
            local_agronomic_approval='NOT_ESTABLISHED_BY_TECHNICAL_AUDIT'))
    table(output / 'source_quality_audit.csv', quality)
    table(output / 'candidate_sources.csv', [], ['candidate_id', 'crop_id', 'gap_id', 'url_or_doi', 'status', 'reason'])
    table(output / 'group_distribution.csv', [dict(group=k, rows=int(v)) for k, v in combined['group'].value_counts().items()])
    table(output / 'review_status_distribution.csv', [dict(status=k, rows=int(v)) for k, v in combined['coverage_status'].value_counts().items()])
    figure_index = knowledge_figures(output, combined, by_crop)
    table(output / 'figure_index.csv', figure_index)
    status_counts = combined['coverage_status'].value_counts().to_dict()
    stats = dict(growth_rows=len(growth), care_rows=len(care), observed_matrix_rows=len(matrix), missing_rows=len(missing),
        unique_evidence_in_views=int(combined['evidence_id'].nunique()), canonical_evidence=len(evidence),
        disposition_counts={k: int(v) for k, v in status_counts.items()}, independent_verified_applicable=0,
        conflicts_flagged_view_rows=len(conflicts), conflicts_semantically_adjudicated=None,
        image_transcription_evidence=int(evidence['verification_status'].str.contains('IMAGE').sum()),
        classification_scope='Direct-sown upland leaf applicability screening; not a truth or optimum label',
        new_sources_acquired=0, canonical_changes=0, runtime_changes=0)
    write(output / 'knowledge_summary.json', stats)
    (output / 'PHASE_2_KNOWLEDGE_REPORT.md').write_text(
        '# Phase 2 — tri thức từ canonical hiện có\n\n'
        'Mục tiêu: xác định nội dung đã có và chỗ thiếu theo cây, stage của nguồn, đại lượng và hệ trồng. '
        'Đã dùng hai view đã khóa hash, không tạo corpus mới và không gán một lịch tuổi chung cho năm cây.\n\n'
        f'Kết quả: {len(growth)} dòng sinh trưởng; {len(care)} dòng chăm sóc; '
        f'{combined["evidence_id"].nunique()} bằng chứng khác nhau trong hai view; {len(matrix)} tổ hợp thực có. '
        f'Danh sách thiếu gồm {len(missing)} mục từ receipt hiện có, không tạo tích Descartes.\n\n'
        f'Trạng thái sàng lọc trên dòng view: {json.dumps(status_counts, ensure_ascii=False)}. '
        'Không có dòng nào được nâng thành VERIFIED_APPLICABLE bởi audit này. '
        'SCOPE_MISMATCH chỉ có nghĩa không áp trực tiếp cho rau lấy lá gieo cạn ở hệ đang xét; vẫn giữ nguồn để nghiên cứu.\n\n'
        'knowledge_coverage_matrix.csv có giá trị diễn đạt thực từ nguồn, vị trí, evidence ID và phạm vi. '
        'Giá trị nhiệt độ hay ẩm được giữ trong vai trò nguồn gốc; điều kiện cố định trong thí nghiệm không trở thành khoảng tối ưu. '
        'missing_knowledge.csv chỉ nói chưa được biểu diễn trong view stage tương ứng, không nói tài liệu toàn cầu không có.\n\n'
        f'Đã chuẩn bị {len(review_queue)} bằng chứng cho người kiểm tra; trong đó {stats["image_transcription_evidence"]} '
        'là bản chép bảng/ảnh do agent. Khớp span của văn bản lưu không chứng minh chép ảnh chính xác hay có xác nhận chuyên gia. '
        'Các cột nhãn người thật và phân xử đều để trống.\n\n'
        'conflicting_evidence.csv chỉ phản ánh conflict_note đã lưu; không có cờ không chứng minh không có mâu thuẫn ngữ nghĩa. '
        'source_quality_audit.csv kiểm snapshot và metadata, chưa kiểm URL trực tuyến. '
        'candidate_sources.csv còn trống: chưa thu nguồn mới; ưu tiên hoàn tất scope review và khai thác phần đã có trước.\n\n'
        'Các PNG 300 DPI lấy từ CSV có trong figure_index.csv. Không dùng số lượng phát biểu làm độ đầy đủ nông học.\n\n'
        'Quyết định: PARTIAL GO cho khảo sát và chuẩn bị review; BLOCKED cho xác nhận khả dụng nông học theo stage. '
        'Tiếp theo: pilot nhãn retrieval che phương pháp, kiểm tra các nhóm thiếu và rà soát mâu thuẫn trước công bố.\n', encoding='utf-8')
    finish(root, output, inputs, started, dict(phase=2, parent_audit_sha256=sha(audit_path / 'artifact_manifest.json')))
    return stats


def knowledge_figures(output, combined, by_crop):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    items = []
    def bars(name, labels, values, title, source, ylabel='Số dòng view'):
        horizontal = len(labels) > 8 or max(map(len, labels)) > 20
        fig, ax = plt.subplots(figsize=(10, max(5, .4 * len(labels) + 1.8) if horizontal else 5))
        positions = np.arange(len(labels))
        if horizontal:
            ax.barh(positions, values, color='white', edgecolor='black', hatch='//')
            ax.set_yticks(positions, labels, fontsize=9)
            ax.invert_yaxis()
            ax.set_xlabel(ylabel)
        else:
            ax.bar(positions, values, color='white', edgecolor='black', hatch='//')
            ax.set_xticks(positions, labels, rotation=35, ha='right', fontsize=9)
            ax.set_ylabel(ylabel)
        ax.set_title(title, fontsize=12)
        ax.spines[['top', 'right']].set_visible(False)
        fig.text(.01, .01, 'Canonical snapshot | 02/12/2026 | counts are not agronomic correctness', fontsize=8)
        fig.tight_layout(rect=(0, .04, 1, 1))
        folder = output / 'figures'
        folder.mkdir(exist_ok=True)
        fig.savefig(folder / name, dpi=300)
        plt.close(fig)
        items.append(dict(figure='figures/' + name, data_csv=source, dpi=300, caption=title,
            source_version='Canonical hashes in artifact_manifest.json', interpretation='Descriptive counts, not quality scores'))
    bars('sources_by_crop.png', [r['crop_id'] for r in by_crop], [r['canonical_sources'] for r in by_crop],
         'Nguồn theo cây (nguồn nhiều cây được tính ở mỗi cây)', 'knowledge_coverage_by_crop.csv', 'Nguồn khác nhau')
    stage = combined.groupby('growth_stage')['evidence_id'].nunique()
    table(output / 'stage_evidence_distribution.csv', [dict(stage=k, unique_evidence=int(v)) for k, v in stage.items()])
    bars('evidence_by_stage.png', list(stage.index), list(stage.values), 'Bằng chứng theo giai đoạn được ghi trong nguồn',
         'stage_evidence_distribution.csv', 'Bằng chứng khác nhau trong từng stage')
    groups = combined['group'].value_counts()
    bars('knowledge_by_group.png', list(groups.index), list(groups.values), 'Nội dung sinh trưởng và chăm sóc đã biểu diễn', 'group_distribution.csv')
    statuses = combined['coverage_status'].value_counts()
    bars('review_status.png', list(statuses.index), list(statuses.values), 'Trạng thái sàng lọc phạm vi dòng view', 'review_status_distribution.csv')
    grid = pd.crosstab(combined['crop_id'], combined['group']).reindex(CROPS, fill_value=0)
    grid.to_csv(output / 'coverage_heatmap.csv', encoding='utf-8-sig')
    fig, ax = plt.subplots(figsize=(12, 4.2))
    image = ax.imshow(grid.to_numpy(), cmap='Greys', aspect='auto')
    ax.set_xticks(np.arange(len(grid.columns)), grid.columns, rotation=40, ha='right', fontsize=8)
    ax.set_yticks(np.arange(len(grid)), grid.index)
    ax.set_title('Ma trận số dòng view: cây × nhóm nội dung (không phải độ đầy đủ)')
    for i in range(len(grid)):
        for j in range(len(grid.columns)):
            ax.text(j, i, str(grid.iloc[i, j]), ha='center', va='center', fontsize=8,
                    color='white' if grid.iloc[i, j] > grid.to_numpy().max() / 2 else 'black')
    fig.colorbar(image, ax=ax, label='Số dòng view')
    fig.tight_layout()
    fig.savefig(output / 'figures/coverage_heatmap.png', dpi=300)
    plt.close(fig)
    items.append(dict(figure='figures/coverage_heatmap.png', data_csv='coverage_heatmap.csv', dpi=300,
        caption='Observed crop/content counts; zeros are not literature absence', source_version='Canonical hashes in artifact_manifest.json',
        interpretation='Descriptive counts, not quality scores'))
    return items


def blind_annotation_row(candidate, question, crosswalk):
    """Explicit allowlist: no method, rank, score or review-status suggestion."""
    result = dict(query_id=question['qid'], family_id=question['family_id'], question=question['question'],
        crop_id=question['crop_id'], crop_age=question['age_days'], age_basis=question['age_basis'], growth_stage=None,
        cultivation_scope='upland leaf; confirm source scope', corpus_mode=candidate['mode'],
        document_id=candidate['fact_id'], source_id=None, source_version_id=candidate['source_version_id'],
        evidence_id=candidate['evidence_id'], evidence_text=candidate['statement'],
        source_title=candidate['source_title'], source_url=candidate['source_url'], source_locator=candidate['locator'],
        canonical_fact_id=crosswalk.get(('fact', candidate['fact_id'])),
        canonical_evidence_id=crosswalk.get(('evidence', candidate['evidence_id'])),
        canonical_source_version_id=crosswalk.get(('source_version', candidate['source_version_id'])),
        relevance_grade=None, crop_match=None, stage_match=None, cultivation_match=None, answerability=None,
        annotation_reason=None, reviewer_id=None, reviewed_at=None, annotation_status='UNANNOTATED',
        machine_suggested_label=None, human_verified_label=None, adjudicated_label=None)
    return result


def retrieval_prepare(output, audit_path, root=ROOT):
    audit_path = Path(audit_path).resolve()
    if not verify(audit_path, root)['verified'] or read(audit_path / 'artifact_manifest.json').get('integrity_failures'):
        raise ValueError('Require completed, unchanged Phase 1 before annotation preparation')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    base = root / 'reports/rag_benchmark/dataset'
    index = root / '.runtime/canonical_retrieval/review_complete'
    result_path = root / 'reports/agricultural_canonical/chunking_embedding_result.json'
    paths = [base / n for n in ['queries_v1.jsonl', 'annotation_pack.csv', 'corpus_catalog.csv',
                                'qrels_reference_v1.jsonl', 'qrels_published_v1.jsonl', 'split_manifest.json']]
    paths += [root / CANONICAL / n for n in ['entity_aliases.parquet', 'source_versions.parquet', 'evidence.parquet']]
    paths += [result_path, audit_path / 'artifact_manifest.json']
    stored = read(result_path)
    paths += [index / n for n in stored['artifact_checksums']]
    inputs = freeze(root, paths)
    for name, value in stored['artifact_checksums'].items():
        if sha(index / name) != value:
            raise ValueError('Frozen embedding/chunk artifact changed: ' + name)
    questions = rows(base / 'queries_v1.jsonl')
    question_map = {q['qid']: q for q in questions}
    pilot = {q['qid'] for q in questions if q['split'] == 'development'}
    aliases = pd.read_parquet(root / CANONICAL / 'entity_aliases.parquet')
    crosswalk = {}
    for a in aliases.to_dict('records'):
        key = (a['entity_type'], a['alias_id'])
        if key in crosswalk and crosswalk[key] != a['canonical_id']:
            raise ValueError('Ambiguous canonical alias; do not choose arbitrary source')
        crosswalk[key] = a['canonical_id']
    pool = pd.read_csv(base / 'annotation_pack.csv', keep_default_na=False).to_dict('records')
    review = [blind_annotation_row(c, question_map[c['qid']], crosswalk) for c in pool]
    source_versions = pd.read_parquet(root / CANONICAL / 'source_versions.parquet').set_index('source_version_id').to_dict('index')
    evidence_map = pd.read_parquet(root / CANONICAL / 'evidence.parquet').set_index('evidence_id').to_dict('index')
    for r in review:
        version = source_versions.get(r['canonical_source_version_id'], {})
        evidence = evidence_map.get(r['canonical_evidence_id'], {})
        r.update(source_id=version.get('source_id'), source_quote=evidence.get('quote_raw'), local_source_asset=version.get('asset_path'))
    identities = [(r['corpus_mode'], r['query_id'], r['document_id']) for r in review]
    if len(set(identities)) != len(identities):
        raise ValueError('Duplicate pooled annotation identity')
    def jsonlines(path, values):
        with path.open('x', encoding='utf-8') as stream:
            for r in values:
                stream.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
    jsonlines(output / 'retrieval_questions.jsonl', questions)
    jsonlines(output / 'candidate_pool.jsonl', review)
    pilot_rows = [r for r in review if r['query_id'] in pilot]
    # Deterministic blinded order, independent of retrieval rankings.
    pilot_rows.sort(key=lambda r: hashlib.sha256((r['query_id'] + r['corpus_mode'] + r['document_id']).encode()).hexdigest())
    table(output / 'annotation_pilot.csv', pilot_rows)
    for name in ['machine', 'human', 'adjudicated']:
        table(output / f'qrels_{name}.csv', [], ['query_id', 'corpus_mode', 'document_id', 'canonical_evidence_id',
            'relevance_grade', 'annotation_reason', 'reviewer_id', 'reviewed_at', 'annotation_status'])
    # Recompute descriptive chunk metrics from the hash-verified frozen chunks.
    with gzip.open(index / 'worker_chunks.json.gz', 'rt', encoding='utf-8') as stream:
        chunks = json.load(stream)
    profiles = []
    for strategy, group in pd.DataFrame(chunks).groupby('strategy', sort=True):
        counts = group['raw_token_count'].astype(int).to_numpy()
        profiles.append(dict(strategy=strategy, chunks=len(group), sources=int(group['source_id'].nunique()),
            sections=int(group['section_id'].nunique()), tokens_p50=float(np.quantile(counts, .5)),
            tokens_p95=float(np.quantile(counts, .95)), tokens_max=int(counts.max()),
            duplicate_text_rate=float(group['raw_text'].duplicated().mean()),
            parent_context_only=strategy == 'parent_1024_64', token_unit='Saved pinned E5 tokenizer count; SHA-verified artifact',
            retrieval_quality=None, quality_status='BLOCKED_NO_INDEPENDENT_SOURCE_SPAN_QRELS'))
    table(output / 'chunking_metrics.csv', profiles)
    with np.load(index / 'embedding_cache.npz', allow_pickle=False) as cache:
        vectors = cache['vectors']
        norms = np.linalg.norm(vectors, axis=1)
        embedding = [dict(metric='vector_count', value=len(vectors), status='VERIFIED_CACHE', direction='descriptive'),
            dict(metric='dimensions', value=vectors.shape[1], status='VERIFIED_CACHE', direction='must_equal_768'),
            dict(metric='norm_min', value=float(norms.min()), status='VERIFIED_CACHE', direction='near_1'),
            dict(metric='norm_max', value=float(norms.max()), status='VERIFIED_CACHE', direction='near_1'),
            dict(metric='nonfinite_values', value=int((~np.isfinite(vectors)).sum()), status='VERIFIED_CACHE', direction='lower'),
            dict(metric='contextual_retrieval_improvement', value=None, status='BLOCKED_NO_INDEPENDENT_QRELS', direction='higher')]
    table(output / 'embedding_metrics.csv', embedding)
    methods = ['BM25', 'E5_original', 'E5_contextual', 'BM25_E5_RRF', 'BM25_E5_RRF_BGE',
               'canonical_reference', 'canonical_reference_hybrid_supplement']
    unavailable = [dict(method=m, metric=k, value=None, status='BLOCKED', reason='No independent reviewed qrels; different corpus/unit comparisons also require aligned source-span mapping')
        for m in methods for k in ['Precision@1', 'Precision@3', 'Precision@5', 'Recall@3', 'Recall@5', 'Recall@10',
                                  'HitRate', 'MRR', 'nDCG@5', 'nDCG@10']]
    table(output / 'retrieval_metrics.csv', unavailable)
    write(output / 'selection_manifest.json', dict(status='NOT_SELECTED_NO_QUALITY_LABELS',
        frozen_question_sha256=sha(base / 'queries_v1.jsonl'), dataset_exposure='LEGACY_EXECUTED_NOT_UNSEEN',
        pilot_questions=len(pilot), pilot_rows=len(pilot_rows), pilot_original_split='development',
        pilot_topic_counts=dict(Counter(q['intent'] for q in questions if q['qid'] in pilot)),
        pilot_limitation='Existing development families cover four of eight intents; expert sampling across other exposed families still needed',
        binary_relevance_threshold=2, graded_ndcg='2^grade-1, grades 0..3', recall_scope='Independently reviewed candidate pool; full-corpus recall not implied',
        labels='Machine, human and adjudicated outputs remain separate and empty',
        parent_1024_policy='Context expansion only, never pass 1024 tokens directly to E5',
        top_k_grid=[1, 3, 5, 10], reranking_candidates=[6, 10, 20], final_contexts=[1, 3, 6],
        selection_split='development or independently approved validation; never final test',
        inference_executed=False, qdrant_mutated=False, kaggle_executed=False))
    (output / 'PHASE_3_RETRIEVAL_REPORT.md').write_text(
        '# Phase 3 — chuẩn bị nhãn và đo hiện vật đã có\n\n'
        f'Đã tái sử dụng {len(questions)} câu, {len(review)} ứng viên pooled reference/published; '
        f'pilot {len(pilot)} câu development, {len(pilot_rows)} dòng chấm. Không dùng thứ hạng làm nhãn. '
        'annotation_pilot.csv che method/rank/score và review-status nguồn, cho phép nhãn chưa biết. '
        'Candidate pool đầy đủ nằm ở JSONL; không phải corpus mới.\n\n'
        'Pilot hiện chỉ phủ bốn nhóm intent của split development cũ, chưa đại diện tám nhóm. '
        'Các family của validation/test cũ không tự trở thành holdout mới; cần reviewer xác nhận thiết kế pilot mở rộng. '
        'Mỗi dòng có nguồn, vị trí, phạm vi và ánh xạ canonical khi có alias chính xác; chỗ chưa ánh xạ để trống.\n\n'
        f'Đã kiểm hash {len(stored["artifact_checksums"])} hiện vật worker và đo lại {len(profiles)} cấu hình từ chunks lưu. '
        'Token count là số của tokenizer E5 phiên bản đã khóa trong artifact, không phải đếm từ. '
        'Số nguồn/section giữa evidence-based và các phương án khác không bằng nhau; chưa được dùng để tuyên bố cấu hình tốt nhất.\n\n'
        'embedding_metrics.csv đo trực tiếp hình dạng, hữu hạn và norm vectơ lưu. Không chạy inference mới hay huấn luyện embedding. '
        'Kiểm thuật toán pooling cũ vẫn là bằng chứng lịch sử; norm không chứng minh embedding có chất lượng ngữ nghĩa.\n\n'
        'Precision/Recall/MRR/nDCG còn BLOCKED, giá trị để trống. Nhị phân grade >=2 được khai báo trước; '
        'nhãn span/bằng chứng độc lập còn thiếu nên chưa chọn chunking, contextual embedding, hybrid hay reranker tốt hơn. '
        'Workbook Excel, importer nhãn, benchmark thuật toán cùng đơn vị và gói Kaggle còn cần hoàn thiện; CSV pilot đã có thể giao reviewer.\n\n'
        'Quyết định: PARTIAL GO cho đo cấu trúc và pilot; BLOCKED cho chất lượng retrieval. '
        'Không tuyên bố đã chạy Kaggle, không đổi chỉ mục phục vụ, không dùng test để chọn cấu hình.\n', encoding='utf-8')
    finish(root, output, inputs, started, dict(phase=3, status='PARTIAL_ANNOTATION_PREPARATION',
        completed_human_labels=0, pilot_questions=len(pilot), pilot_candidate_rows=len(pilot_rows)))
    return dict(questions=len(questions), candidate_rows=len(review), pilot_questions=len(pilot), pilot_candidate_rows=len(pilot_rows),
                chunking_configurations=len(profiles), embedding_vectors=len(vectors), quality_status='BLOCKED_NO_INDEPENDENT_QRELS')


def knowledge_digest(source, output, root=ROOT):
    """Small crop/topic synthesis with literal values and source-stage scope.

    This is a reporting view over existing canonical views, not a new corpus.
    General references are never copied into missing source-specific stages.
    """
    source, output = Path(source).resolve(), Path(output).resolve()
    if not verify(source, root, archived_code=True)['verified']: raise ValueError('Coverage source changed')
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    growth_path = root/VIEWS/'crop_growth_conditions.parquet'
    care_path = root/VIEWS/'crop_care_practices.parquet'
    growth = pd.read_parquet(growth_path); care = pd.read_parquet(care_path)
    expected = read(source/'knowledge_summary.json')
    if len(growth)!=expected['growth_rows'] or len(care)!=expected['care_rows']: raise ValueError('View population changed; build a new complete audit')
    groups = ['temperature','air_humidity','light_radiation','water','adverse_conditions']
    digest_rows=[]
    for crop in CROPS:
        for group in groups:
            subset=growth[(growth.crop_id==crop)&(growth.condition_group==group)]
            values=[]
            for record in subset.to_dict('records'):
                values.append(dict(stage=record['growth_stage'], variable=record['variable'],
                    value=record['value_text'], production_system=record['production_system'],
                    interpretation=record['interpretation'], review_status=record['review_status'],
                    evidence_id=record['evidence_id'], source_version_id=record['source_version_id'],
                    source_id=record['source_id'], applicability=record.get('applicability_json'),
                    source_locator=record.get('source_locator_json'), conflict_note=record.get('conflict_note')))
            digest_rows.append(dict(crop_id=crop,group=group,source_records=len(values),
                stages=sorted({v['stage'] for v in values}),
                status='SOURCE_REFERENCES_AVAILABLE_NOT_LOCAL_OPTIMA' if values else 'MISSING_IN_CURRENT_GROWTH_VIEW',
                literal_source_values=values))
    # Five crops x five growth topics only. All care practices stay separately
    # in their existing derived view; link them without manufacturing stages.
    table(output/'crop_topic_digest.csv',digest_rows)
    care_rows=[]
    for crop in CROPS:
        selected=care[care.crop_id==crop]
        for group,subset in selected.groupby('care_group',dropna=False):
            care_rows.append(dict(crop_id=crop,care_group=group,source_records=len(subset),
                values=[dict(action=r['action'],stage=r['growth_stage'],preconditions=r.get('preconditions_json'),
                    restrictions=r.get('restrictions_json'),source_id=r['source_id'],evidence_id=r['evidence_id'],
                    production_system=r['production_system'],interpretation=r['interpretation']) for r in subset.to_dict('records')]))
    table(output/'care_topic_digest.csv',care_rows)
    for name in ['knowledge_coverage_matrix.csv','missing_knowledge.csv','review_status_distribution.csv']:
        shutil.copyfile(source/name,output/name)
    summary=dict(growth_topic_rows=len(digest_rows),care_topic_rows=len(care_rows),growth_source_rows=len(growth),
        care_source_rows=len(care),stage_gap_rows=expected['missing_rows'],canonical_changed=False,runtime_changed=False,
        local_optima_inferred=False,soil_runtime_added=False,old_matrix_reused=True)
    write(output/'summary.json',summary)
    text='# Tổng hợp tri thức thực có theo cây\n\n'
    text+='Giá trị dưới đây giữ phạm vi giai đoạn/hệ trồng của nguồn, không xác nhận khoảng tối ưu hay áp dụng địa phương. '
    text+='CSV chứa toàn bộ giá trị literal và điều kiện; ví dụ ngắn dưới đây không đại diện đầy đủ từng nhóm.\n\n'
    for crop in CROPS:
        text+=f'## {crop}\n\n'
        for row in digest_rows:
            if row['crop_id']!=crop:continue
            # Prefer general or source reference statements for display, not an
            # experimental constant relabelled as an optimal recommendation.
            records=row['literal_source_values']
            examples=sorted([r for r in records if len(str(r['value']))<=500],
                key=lambda r:(r['stage']!='GENERAL',len(str(r['value'])),str(r['value'])))[:2]
            text+=f'- **{row["group"]}**: '
            text+='; '.join(f'{r["value"]} [stage={r["stage"]}; system={r["production_system"]}; evidence={r["evidence_id"]}]' for r in examples) if examples else ('Có đoạn nguồn dài; giữ nguyên trong CSV để đọc theo trang, chưa rút thành ngưỡng.' if records else 'Chưa có trong view hiện tại.')
            text+='\n'
        missing=pd.read_csv(source/'missing_knowledge.csv',keep_default_na=False)
        entries=missing[missing.crop_id==crop]
        text+='\nThiếu theo giai đoạn: '+ '; '.join(f'{r["growth_stage"]}: {r["missing_quantity"]}' for r in entries.to_dict('records'))+'\n\n'
    text+='\nPhương pháp: 25 nhóm cây/đại lượng và các nhóm chăm sóc thực có; không tạo tích hàng nghìn tổ hợp. '
    text+='Không sửa cảnh báo/mâu thuẫn hoặc nâng trạng thái nguồn. Giá trị cố định trong thí nghiệm vẫn là số liệu thí nghiệm. '
    text+='GO cho tra cứu source-bound; NO-GO cho suy ra ngưỡng tối ưu, tính nước thiếu, liều hoặc giới hạn sinh học chưa được nguồn chứng minh.'
    (output/'RESULTS.md').write_text(text,encoding='utf8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    grid=np.array([[r['source_records'] for r in digest_rows if r['crop_id']==crop] for crop in CROPS])
    fig,ax=plt.subplots(figsize=(7.5,4.4));image=ax.imshow(grid,aspect='auto',cmap='Greys')
    ax.set_xticks(range(5),groups,rotation=20,ha='right');ax.set_yticks(range(5),list(CROPS))
    ax.set_title('Source records by crop/topic | count is not agronomic completeness')
    for i in range(5):
        for j in range(5):ax.text(j,i,str(grid[i,j]),ha='center',va='center',color='white' if grid[i,j]>grid.max()/2 else 'black')
    fig.colorbar(image,ax=ax,label='Source records');fig.tight_layout();fig.savefig(output/'crop_topics.png',dpi=300);plt.close(fig)
    table(output/'figure_index.csv',[dict(path='crop_topics.png',source='crop_topic_digest.csv',dpi=300,
        caption='Source rows, including references/review-required/conflicting scopes; not coverage percentage or locally verified optima.')])
    finish(root,output,freeze(root,[source/'artifact_manifest.json',source/'knowledge_summary.json',source/'knowledge_coverage_matrix.csv',
        source/'missing_knowledge.csv',source/'review_status_distribution.csv',growth_path,care_path,Path(__file__)]),started,
        dict(status='VERIFIED_EXISTING_SOURCE_SYNTHESIS_NOT_LOCAL_APPROVAL'))
    return summary


def phase_checkpoint(config, output, root=ROOT):
    """Render seven explicit acceptance rows with metrics read from evidence.

    Status is authored conservatively; the renderer cannot turn missing metrics
    into successful completion. All evidence inputs are locked for this snapshot.
    """
    config,output=Path(config).resolve(),Path(output).resolve()
    protocol=read(config)
    if sorted(p['phase'] for p in protocol['phases'])!=list(range(1,8)): raise ValueError('Seven unique objective phases required')
    output.mkdir(parents=True,exist_ok=False);started=datetime.now(timezone.utc).isoformat()
    inputs=[config,Path(__file__)];summaries=[];measurements=[]
    for phase in protocol['phases']:
        measured={}
        for metric in phase['metrics']:
            path=root/metric['path'];value=read(path)
            for key in metric['keys']:value=value[key]
            measured[metric['name']]=value;inputs.append(path)
            measurements.append(dict(phase=phase['phase'],metric=metric['name'],value=value,
                source=metric['path'],source_keys=metric['keys'],direction=metric.get('direction','descriptive'),
                evidence_status='VERIFIED_FILE_VALUE_NOT_FULL_COMPLETION'))
        for path in phase['evidence']:
            candidate=root/path
            if not candidate.is_file():raise ValueError('Missing checkpoint evidence: '+path)
            inputs.append(candidate)
        summaries.append(dict(phase=phase['phase'],name=phase['name'],status=phase['status'],
            completed_work=phase['completed_work'],actual_metrics=measured,evidence=phase['evidence'],
            unfinished_work=phase['unfinished_work'],blocker=phase['blocker'],acceptance=phase['acceptance'],
            user_action=phase['user_action']))
    table(output/'seven_phase_scorecard.csv',summaries)
    table(output/'measured_values.csv',measurements)
    write(output/'checkpoint.json',dict(at_utc=started,full_objective_complete=False,
        objective_scope='All seven user objectives retained; no Word editing or serving promotion',phases=summaries))
    text='# Bảy phase — kết quả và điều kiện nghiệm thu\n\n'
    text+=f'Checkpoint UTC: {started}. Các số đọc từ bằng chứng có checksum, không phải ước lượng tiến độ phần trăm. Không chỉnh Word, không thay trọng số/active release.\n\n'
    text+='| Phase | Đã làm / số liệu | Chưa xong / nguyên nhân | Điều kiện nghiệm thu | Bạn cần làm |\n|---|---|---|---|---|\n'
    for row in summaries:
        metrics='; '.join(f'{k}: {v}' for k,v in row['actual_metrics'].items())
        esc=lambda v:str(v).replace('|','/').replace('\n',' ')
        text+='| '+ ' | '.join(map(esc,[f'{row["phase"]}. {row["name"]}',row['completed_work']+' '+metrics,
            row['unfinished_work']+' '+row['blocker'],row['acceptance'],row['user_action']]))+' |\n'
    text+='\n## Bằng chứng\n\n'
    for row in summaries:
        text+=f'**{row["phase"]}. {row["name"]} — {row["status"]}**\n\n'
        for path in row['evidence']:text+=f'- `{path}`\n'
        text+='\n'
    text+='NO-GO cho tuyên bố hoàn tất toàn bộ. Các nhận xét AI tách nguồn gốc với nhãn chuyên gia; mục thiếu giữ thiếu. '
    text+='Lượt trước là PROGRESS: đã tạo phép đo mới, không chỉ lặp lại trạng thái. Worker chờ quota được kiểm PID trực tiếp tại mốc snapshot, không suy đang chạy từ lock/state file đơn lẻ.'
    (output/'CURRENT_PROGRESS.md').write_text(text,encoding='utf8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(9.4,4.6));ax.axis('off')
    chart=ax.table(cellText=[[r['phase'],r['name'],r['status']] for r in summaries],
        colLabels=['Phase','Objective component','Evidence status'],loc='center',cellLoc='left',colWidths=[.08,.35,.57])
    chart.auto_set_font_size(False);chart.set_fontsize(8);chart.scale(1,2.5)
    ax.set_title('Seven-phase evidence checkpoint | no fabricated completion percentages')
    fig.tight_layout();fig.savefig(output/'seven_phase_status.png',dpi=300);plt.close(fig)
    table(output/'figure_index.csv',[dict(path='seven_phase_status.png',source='seven_phase_scorecard.csv',dpi=300,
        caption='Qualitative evidence status, not a quantitative scientific score or completion percentage.')])
    finish(root,output,freeze(root,list(dict.fromkeys(inputs))),started,dict(status='INCOMPLETE_OBJECTIVE_PROGRESS_CHECKPOINT'))
    return dict(phases=7,complete=False,metrics=len(measurements),evidence_files=len(set(inputs)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['audit', 'knowledge', 'knowledge-digest', 'checkpoint', 'retrieval-prepare', 'verify','runtime-probe'])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--runtime-probe', type=Path)
    parser.add_argument('--audit', type=Path)
    parser.add_argument('--source', type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--archived-code', action='store_true', help='Verify sealed byte-identical historical Python snapshots; data still must match')
    args = parser.parse_args()
    if args.command in ['knowledge', 'retrieval-prepare'] and not args.audit:
        parser.error('This command requires --audit with the completed immutable Phase 1 path')
    try:
        if args.command=='checkpoint':
            if args.config is None:parser.error('checkpoint requires --config')
            result=phase_checkpoint(args.config,args.output)
        elif args.command=='knowledge-digest':
            if args.source is None:parser.error('knowledge-digest requires --source')
            result=knowledge_digest(args.source,args.output)
        else: result = (runtime_probe(args.output) if args.command=='runtime-probe' else audit(args.output, args.runtime_probe) if args.command == 'audit' else
                  knowledge(args.output, args.audit) if args.command == 'knowledge' else
                  retrieval_prepare(args.output, args.audit) if args.command == 'retrieval-prepare' else verify(args.output, archived_code=args.archived_code))
    except Exception as error:
        # Preserve a terminal error marker; never overwrite an accepted/old run.
        if args.output.is_dir() and not (args.output / 'artifact_manifest.json').exists() and not (args.output / 'failed_run.json').exists():
            write(args.output / 'failed_run.json', dict(status='INCOMPLETE_NOT_ACCEPTED', error_type=type(error).__name__))
        raise
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == 'verify' and not result['verified']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
