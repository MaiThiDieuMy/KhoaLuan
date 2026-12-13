"""Portable frozen-cache retrieval experiment: prepare, execute, verify and import.

Uses the existing canonical evaluator and actual E5 vectors. It does not train,
publish, call providers or accept machine labels as independent human judgments.
Kaggle is the intended worker for the full grid and optional BGE GPU inference.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import csv
import gzip
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path, PurePosixPath
import platform
import shutil
import sys
import time
from uuid import NAMESPACE_URL, uuid5
import zipfile

from pipelines.knowledge import canonical_retrieval as canonical

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = 'portable_retrieval_experiment_v1'
CODE_FILES = ('pipelines/knowledge/retrieval_experiment.py',
              'pipelines/knowledge/canonical_retrieval.py',
              'pipelines/knowledge/research_scoring.py',
              'backend/app/services/unified_retrieval.py')
WORKER_FILES = ('worker_input.json.gz', 'worker_chunks.json.gz',
                'worker_query_keys.json', 'embedding_cache.npz', 'chunking_embedding_result.json')
TOKENIZER_FILES = ('tokenizer.json', 'tokenizer_config.json', 'special_tokens_map.json',
                   'sentencepiece.bpe.model', 'config.json')
QUALITY = ('precision_at_k', 'recall_at_k', 'mrr', 'ndcg')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)


def sha(path):
    return canonical.file_sha256(path)


def files(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob('*'))
            if p.is_file() and '__pycache__' not in p.relative_to(root).parts}


def safe_path(root, name):
    if not isinstance(name,str):
        raise ValueError('Unsafe manifest path')
    relative = PurePosixPath(name)
    if ('\\' in name or ':' in name or relative.is_absolute()
            or not relative.parts or any(p in {'.', '..'} for p in relative.parts)
            or relative.as_posix() != name):
        raise ValueError('Unsafe manifest path')
    target = (root / name).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError('Path leaves experiment root')
    return target


def verify_files(root, proofs, *, strict=True, exempt=()):
    root = Path(root)
    if not proofs:
        raise ValueError('Empty file manifest')
    for name, expected in proofs.items():
        path = safe_path(root, name)
        if path.is_symlink() or not path.is_file() or sha(path) != expected:
            raise ValueError('File checksum mismatch: ' + name)
    if strict and set(files(root)) - set(exempt) != set(proofs):
        raise ValueError('Unexpected or missing experiment files')


def configuration(**changes):
    row = dict(strategy='hierarchical_256_32', method='HYBRID_RRF', embedding_mode='contextual',
               expansion=False, candidate_k=20, context_k=6, rerank=False, parent_expansion=False)
    row.update(changes)
    return row | {'configuration_id': 'ablation-' + canonical.digest(row)[:16]}


def experiment_design(chunks):
    by_strategy = {}
    for row in chunks:
        if not row['strategy'].startswith('parent_'):
            by_strategy.setdefault(row['strategy'], set()).add(row['section_id'])
    if 'hierarchical_256_32' not in by_strategy or len(by_strategy) != 8:
        raise ValueError('Expected frozen eight child strategies and parent expansion')
    shared = sorted(set.intersection(*by_strategy.values()))
    if not shared:
        raise ValueError('No common original-section cohort')
    fixed = [configuration(method='BM25', embedding_mode=None),
             configuration(method='E5_DENSE', embedding_mode='raw'),
             configuration(method='E5_DENSE', embedding_mode='contextual'),
             configuration(), configuration(rerank=True)]
    chunk_configs = [configuration(strategy=s) for s in sorted(by_strategy)]
    chunk_configs.append(configuration(parent_expansion=True))
    return dict(schema=SCHEMA, seed=canonical.SEED,
        groups={
            'algorithm': dict(configurations=fixed, section_ids=None,
                variable='BM25 vs raw/contextual E5 vs RRF vs RRF+BGE; identical child IDs and query text',
                represented_scope='Fixed hierarchical_256_32, all frozen eligible sections'),
            'chunking': dict(configurations=chunk_configs, section_ids=shared,
                variable='Only chunk strategy, plus one paired parent-context expansion arm',
                represented_scope='Intersection of original section IDs across all eight child strategies',
                caveat='Evidence-based representations may cover fewer spans within a shared section; report evidence coverage separately'),
            'development_grid': dict(configurations=canonical.ablation_configurations(by_strategy), section_ids=None,
                variable='Existing declared candidate/context/query-expansion grid; development only',
                caveat='Different-source evidence baseline is descriptive here; use chunking group for shared-section comparisons')},
        arms={'A':'BM25', 'B':'E5 raw', 'C':'E5 contextual', 'D':'BM25 + contextual E5 + RRF',
              'E':'D + BGE reranker', 'F':'BLOCKED: actual canonical runtime requires separate SQL/context capture',
              'G':'BLOCKED: actual canonical supplemental runtime requires separate SQL/context capture'},
        labels='No relevance labels bundled. AI draft labels are never imported into quality metrics.',
        selection='No automatic winner or production promotion; no test-set configuration selection',
        latency='Warm cached E5 queries; does not include online query encoding; local Qdrant is not server latency',
        production_mutations=0, training=False)


def selected_payload(payload, group, cohort, smoke=False):
    result = deepcopy(payload)
    if cohort not in {'development', 'validation', 'legacy_all'}:
        raise ValueError('Unknown cohort')
    result['queries'] = [q for q in result['queries'] if cohort == 'legacy_all' or q['split'] == cohort]
    if not result['queries']:
        raise ValueError('No queries in selected cohort')
    if smoke:
        if cohort != 'development':
            raise ValueError('Smoke cannot expose held-out questions')
        by_crop = {}
        for q in sorted(result['queries'], key=lambda q: q['qid']):
            by_crop.setdefault(q['crop_id'], q)
        result['queries'] = list(by_crop.values())
    section_ids = group.get('section_ids')
    if section_ids is not None:
        allowed = set(section_ids)
        result['sections'] = [s for s in result['sections'] if s['section_id'] in allowed]
        result['evidence'] = [e for e in result['evidence'] if e['section_id'] in allowed]
        evidence_ids = {e['evidence_id'] for e in result['evidence']}
        result['facts'] = [f for f in result['facts'] if f['evidence_id'] in evidence_ids]
    return result


def verify_bundle(bundle):
    bundle = Path(bundle)
    manifest = load(bundle / 'bundle_manifest.json')
    if manifest.get('schema') != SCHEMA:
        raise ValueError('Unknown bundle schema')
    verify_files(bundle, manifest['files'], exempt=('bundle_manifest.json',))
    worker = bundle / 'worker'
    result = load(worker / 'chunking_embedding_result.json')
    canonical.verify_worker_artifacts(worker, result)
    payload = canonical.read_gz(worker / 'worker_input.json.gz')
    chunks = canonical.read_gz(worker / 'worker_chunks.json.gz')
    canonical.research_chunk_records(payload, chunks)
    if load(bundle / 'design.json') != experiment_design(chunks):
        raise ValueError('Experiment design changed')
    if result['frozen_input_id'] != payload['frozen_input_id']:
        raise ValueError('Worker identity changed')
    for proof in result['model_file_proofs']:
        if proof['relative_path'] in TOKENIZER_FILES:
            p = bundle / 'tokenizer' / canonical.REVISION / proof['relative_path']
            if p.stat().st_size != proof['bytes'] or sha(p) != proof['sha256']:
                raise ValueError('Pinned E5 tokenizer mismatch')
    return manifest, payload, chunks, result


def prepare(worker, tokenizer, output, root=ROOT):
    worker, tokenizer, output, root = map(Path, (worker, tokenizer, output, root))
    result = load(worker / 'chunking_embedding_result.json')
    canonical.verify_worker_artifacts(worker, result)
    payload = canonical.read_gz(worker / 'worker_input.json.gz')
    chunks = canonical.read_gz(worker / 'worker_chunks.json.gz')
    canonical.research_chunk_records(payload, chunks)
    design = experiment_design(chunks)
    output.mkdir(parents=True, exist_ok=False)
    bundle = output / 'bundle'
    bundle.mkdir()
    origins = {}
    for name in WORKER_FILES:
        source = worker / name
        target = bundle / 'worker' / name
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, target)
        origins[str(source.resolve())] = sha(source)
    proofs = {p['relative_path']: p for p in result['model_file_proofs']}
    for name in TOKENIZER_FILES:
        source = tokenizer / name
        if source.stat().st_size != proofs[name]['bytes'] or sha(source) != proofs[name]['sha256']:
            raise ValueError('E5 tokenizer differs from archived model proof: ' + name)
        target = bundle / 'tokenizer' / canonical.REVISION / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        origins[str(source.resolve())] = sha(source)
    for name in CODE_FILES:
        source, target = root / name, bundle / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        origins[name] = sha(source)
    # Namespace-package parents need no repository-wide settings or credentials.
    save(bundle / 'design.json', design)
    save(bundle / 'reranker_model_proof.json', load(worker / 'reranker_model_proof.json'))
    (bundle / 'requirements_worker.txt').write_text(
        'numpy==1.26.4\nqdrant-client==1.14.2\ntransformers==4.57.6\n'
        'tokenizers==0.22.2\nsafetensors==0.6.2\n', encoding='utf8')
    (bundle / 'RUN.md').write_text(
        '# Frozen retrieval worker\n\nRun from this directory. No application services or credentials are needed.\n'
        'Install requirements_worker.txt in an isolated environment; keep Kaggle GPU torch when using BGE.\n'
        'The included vectors are actual archived multilingual-e5-base outputs, not newly generated embeddings.\n'
        'python -m pipelines.knowledge.retrieval_experiment run --bundle . --output ../result '
        '--group algorithm --cohort development --allow-execution\n\n'
        'Full GPU BGE: provide --reranker-snapshot <pinned_snapshot> --allow-reranker. '
        'No model download occurs in the worker. Use the notebook download cell if needed.\n'
        'Quality metrics remain null without independent labels. F/G runtime arms remain unexecuted.\n', encoding='utf8')
    save(bundle / 'bundle_manifest.json', dict(schema=SCHEMA, created_at=datetime.now(timezone.utc).isoformat(),
        files=files(bundle), inputs=origins, design_sha256=sha(bundle/'design.json'),
        frozen_input_id=payload['frozen_input_id'], query_cohort_sha256=payload['query_cohort_sha256'],
        secrets_included=False, runtime_configuration_included=False, raw_downloaded_documents_included=False,
        training=False, inference_executed=False, kaggle_executed=False))
    verify_bundle(bundle)
    archive = output / 'retrieval_experiment_input.zip'
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(bundle.rglob('*')):
            if p.is_file():
                z.write(p, p.relative_to(bundle).as_posix())
    save(output/'package_receipt.json', dict(schema=SCHEMA, archive_sha256=sha(archive),
        archive_bytes=archive.stat().st_size, bundle_manifest_sha256=sha(bundle/'bundle_manifest.json'),
        status='PREPARED_NOT_EXECUTED_ON_KAGGLE',
        questions=len(payload['queries']), child_chunks=sum(not r['strategy'].startswith('parent_') for r in chunks),
        common_chunking_sections=len(design['groups']['chunking']['section_ids'])))
    notebook(output)
    save(output/'artifact_manifest.json', dict(schema=SCHEMA,
        files={name:sha(output/name) for name in ('retrieval_experiment_input.zip','package_receipt.json','retrieval_kaggle.ipynb')},
        bundle_manifest_sha256=sha(bundle/'bundle_manifest.json'),prepared_only=True,
        source_sha256={name:sha(root/name) for name in CODE_FILES}))
    return load(output/'package_receipt.json')


def cache_vectors(worker):
    import numpy as np
    with np.load(worker/'embedding_cache.npz', allow_pickle=False) as data:
        keys, vectors = data['keys'], data['vectors']
    if (vectors.ndim != 2 or vectors.shape != (len(keys),768) or len(set(map(str, keys))) != len(keys)
            or not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors,axis=1),1,atol=1e-5)):
        raise ValueError('Invalid actual E5 cache')
    return {str(k): v for k,v in zip(keys,vectors)}


def local_dense(payload, chunks, result, vectors):
    from qdrant_client import QdrantClient, models
    from backend.app.services.unified_retrieval import QdrantSearcher
    records = canonical.research_chunk_records(payload,chunks)
    collection = canonical.evaluation_collection_name(payload['frozen_input_id'],result['model_config'])
    client = QdrantClient(':memory:')
    client.create_collection(collection, vectors_config={
        name:models.VectorParams(size=768,distance=models.Distance.COSINE) for name in ('raw','contextual')})
    points = []
    for c in chunks:
        if c['strategy'].startswith('parent_'):
            continue
        p = json.loads(c['provenance_json'])
        row = records[c['chunk_id']] | {'corpus_manifest_id':payload['frozen_input_id']}
        points.append(models.PointStruct(id=str(uuid5(NAMESPACE_URL,payload['frozen_input_id']+c['chunk_id'])),
            vector={name:vectors[p[name+'_embedding_key']].tolist() for name in ('raw','contextual')},payload=row))
    for start in range(0,len(points),64):
        client.upsert(collection,points=points[start:start+64],wait=True)
    class CachedQuery:
        def encode_query(self,text):
            key = canonical.digest([result['model_config'],'query: '+text])
            if key not in vectors:
                raise ValueError('Query outside actual E5 cache')
            return vectors[key].tolist()
    adapters = {}
    def search(plan,strategy,mode,limit):
        key = strategy,mode
        if key not in adapters:
            adapters[key] = QdrantSearcher(client,CachedQuery(),collection,research=True,
                corpus_manifest_id=payload['frozen_input_id'],strategy=strategy,vector_name=mode)
        return adapters[key](plan,limit)
    return client,search,len(points)


def run(bundle, output, *, group='algorithm', cohort='development', smoke=False,
        execution_allowed=False, reranker_snapshot=None, reranker_allowed=False):
    if execution_allowed is not True:
        raise RuntimeError('Explicit research execution flag required')
    bundle, output = Path(bundle), Path(output)
    manifest,payload,chunks,result = verify_bundle(bundle)
    if any(sha(ROOT/name)!=manifest['files'][name] for name in CODE_FILES):
        raise ValueError('Executing source differs from bundled code; run the frozen bundle module')
    if group not in load(bundle/'design.json')['groups']:
        raise ValueError('Unknown experiment group')
    if group == 'development_grid' and cohort != 'development':
        raise ValueError('Configuration grid is development-only')
    if reranker_snapshot and not reranker_allowed:
        raise RuntimeError('Explicit BGE execution flag required')
    if reranker_allowed and (not reranker_snapshot or not sys.platform.startswith('linux')):
        raise ValueError('BGE worker requires pinned snapshot and Linux GPU environment')
    group_spec = load(bundle/'design.json')['groups'][group]
    selected = selected_payload(payload,group_spec,cohort,smoke)
    section_ids = {s['section_id'] for s in selected['sections']}
    selected_chunks = [c for c in chunks if c['section_id'] in section_ids]
    output.mkdir(parents=True,exist_ok=False)
    started = time.perf_counter()
    client = None
    try:
        vectors = cache_vectors(bundle/'worker')
        from transformers import AutoTokenizer
        tokenizer = AutoTokenizer.from_pretrained(str(bundle/'tokenizer'/canonical.REVISION),
            local_files_only=True,trust_remote_code=False)
        if not tokenizer.is_fast:
            raise ValueError('Pinned fast E5 tokenizer required')
        reranker = None
        if reranker_allowed:
            from backend.app.services.unified_retrieval import BgeCrossEncoder
            proof = load(bundle/'reranker_model_proof.json')
            reranker = BgeCrossEncoder.from_snapshot(reranker_snapshot,revision=proof['revision'],
                file_proofs=proof['files'],execution_allowed=True,device='cuda:0',batch_size=2)
        client,dense,points = local_dense(selected,selected_chunks,result,vectors)
        with gzip.open(output/'traces.jsonl.gz','wt',encoding='utf8') as f:
            def emit(row):
                f.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')
            summary = canonical.run_ablations(selected,selected_chunks,dense,
                lambda text:canonical.token_count(tokenizer,text),emit,
                configurations=group_spec['configurations'],reranker=reranker,qrels=())
        metrics = summary.pop('metrics')
        with (output/'retrieval_metrics.csv').open('x',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(metrics[0]));w.writeheader();w.writerows(metrics)
        save(output/'experiment_manifest.json', dict(schema=SCHEMA,
            status='TECHNICAL_EXECUTION_ONLY_NO_INDEPENDENT_QUALITY_LABELS',
            bundle_manifest_sha256=sha(bundle/'bundle_manifest.json'),group=group,cohort=cohort,smoke=smoke,
            query_ids=[q['qid'] for q in selected['queries']],sections=sorted(section_ids),
            query_split_counts=dict(Counter(q['split'] for q in selected['queries'])),
            qdrant_backend='QdrantClient local in-memory; exact local search, not deployed server timing',
            qdrant_points=points,model_config=result['model_config'],
            reranker_config=getattr(reranker,'config',None),e5_new_embeddings=0,
            elapsed_seconds=time.perf_counter()-started,platform=platform.platform(),python=sys.version,
            packages={name:importlib.metadata.version(name) for name in ('numpy','qdrant-client','transformers','tokenizers')},
            execution_environment='KAGGLE' if Path('/kaggle/working').is_dir() else 'LOCAL',
            source_code_sha256={name:sha(ROOT/name) for name in CODE_FILES},
            human_labels=0, machine_labels_used_as_human=False, selected_configuration=None,
            publication_or_serving_changes=0, summary=summary))
        save(output/'result_manifest.json',dict(schema=SCHEMA,files=files(output),
            bundle_manifest_sha256=sha(bundle/'bundle_manifest.json')))
        verification = verify_result(bundle,output)
        # A result archive contains only declared immutable outputs, never caches/models.
        archive = output.parent/(output.name+'_results.zip')
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
            for p in sorted(output.iterdir()):
                if p.is_file():z.write(p,p.name)
        return verification | dict(output=str(output),archive=str(archive))
    except Exception as error:
        if not (output/'failure.json').exists():
            save(output/'failure.json',dict(status='FAILED_NOT_A_COMPLETED_EXPERIMENT',
                error_type=type(error).__name__,reason=str(error),elapsed_seconds=time.perf_counter()-started))
        raise
    finally:
        if client is not None:client.close()


def verify_result(bundle, output):
    bundle,output = Path(bundle),Path(output)
    bundle_manifest,payload,chunks,_ = verify_bundle(bundle)
    seal = load(output/'result_manifest.json')
    if seal.get('schema') != SCHEMA or seal['bundle_manifest_sha256'] != sha(bundle/'bundle_manifest.json'):
        raise ValueError('Returned result belongs to another bundle')
    verify_files(output,seal['files'],exempt=('result_manifest.json',))
    experiment=load(output/'experiment_manifest.json')
    if experiment['bundle_manifest_sha256'] != seal['bundle_manifest_sha256']:
        raise ValueError('Result receipt mismatch')
    if experiment.get('source_code_sha256')!={name:bundle_manifest['files'][name] for name in CODE_FILES}:
        raise ValueError('Executed code differs from frozen bundle')
    group=load(bundle/'design.json')['groups'][experiment['group']]
    if experiment['group']=='development_grid' and experiment['cohort']!='development':
        raise ValueError('Grid must not select using a non-development cohort')
    selected=selected_payload(payload,group,experiment['cohort'],experiment['smoke'])
    queries={q['qid']:q for q in selected['queries']}
    if experiment['query_ids'] != list(queries):raise ValueError('Query cohort changed')
    configs={c['configuration_id']:c for c in group['configurations']
             if not c['rerank'] or experiment['reranker_config'] is not None}
    allowed_sections={s['section_id'] for s in selected['sections']}
    records=canonical.research_chunk_records(selected,[r for r in chunks if r['section_id'] in allowed_sections])
    expected={(q,c) for q in queries for c in configs}
    actual=set()
    fact_ids={f['fact_id'] for f in selected['facts']}
    trace_by_config={cid:[] for cid in configs}
    with gzip.open(output/'traces.jsonl.gz','rt',encoding='utf8') as f:
        for line in f:
            r=json.loads(line);key=r['qid'],r['configuration_id']
            if key not in expected or key in actual:raise ValueError('Duplicate, omitted or unexpected query/configuration')
            actual.add(key)
            if any(r[k]!=v for k,v in configs[r['configuration_id']].items()):raise ValueError('Trace configuration changed')
            q=queries[r['qid']]
            if r['family_id']!=q['family_id'] or r['split']!=q['split']:raise ValueError('Question family/split changed')
            if r['query_trace']['original']!=q['question']:raise ValueError('Question text changed')
            from dataclasses import asdict
            from backend.app.services.unified_retrieval import understand, hard_filter
            plan=understand(q['question'],crop_id=q['crop_id'],age_basis=q.get('age_basis'),
                age_days=q.get('age_days'),expand=r['expansion'])
            # JSON serializes tuple fields as lists; compare the serialized forms.
            if json.loads(json.dumps(asdict(plan),ensure_ascii=False))!=r['query_trace']:
                raise ValueError('Query scope/expansion changed')
            if any(r.get(k) is not None for k in QUALITY):raise ValueError('Quality metric without independent labels')
            for field in ('candidate_chunk_ids','selected_chunk_ids','context_view_ids'):
                ids=r[field]
                if len(ids)!=len(set(ids)) or any(cid not in records for cid in ids):raise ValueError('Unknown or duplicated source chunk')
            if not set(r['selected_chunk_ids'])<=set(r['candidate_chunk_ids']):raise ValueError('Selection outside candidates')
            for cid in r['context_view_ids']:
                if hard_filter(records[cid],plan,research=True) is not None:raise ValueError('Returned context scope violation')
            if not set(r['ranked_canonical_fact_ids'])<=fact_ids:raise ValueError('Unknown canonical fact')
            views=[records[cid] for cid in r['context_view_ids']]
            if canonical.fully_supported_fact_ranking(selected,views)!=r['ranked_canonical_fact_ids']:
                raise ValueError('Returned fact/evidence coverage differs from original spans')
            if (r['returned']!=len(views) or len(r['candidate_chunk_ids'])>r['candidate_k']
                    or len(r['selected_chunk_ids'])>r['context_k'] or r['scope_violations']!=0):
                raise ValueError('Context/candidate count or scope mismatch')
            if any(not math.isfinite(r[k]) or r[k]<0 for k in ('latency_seconds','parse_seconds','search_seconds','rerank_seconds','context_seconds')):
                raise ValueError('Invalid latency')
            trace_by_config[r['configuration_id']].append(r)
    if actual!=expected:raise ValueError('Incomplete query/configuration Cartesian cohort')
    if experiment['summary']['trace_rows']!=len(actual):raise ValueError('Trace count mismatch')
    if experiment.get('human_labels') != 0 or experiment.get('machine_labels_used_as_human') is not False:
        raise ValueError('Unsupported labels in no-label experiment')
    if experiment.get('selected_configuration') is not None:raise ValueError('Automatic configuration selection is prohibited')
    with (output/'retrieval_metrics.csv').open(encoding='utf-8-sig',newline='') as f:
        metrics=list(csv.DictReader(f))
    expected_metrics={(cid,split) for cid in configs for split in {'ALL',*[q['split'] for q in selected['queries']]}}
    if len(metrics)!=len(expected_metrics) or {(r['configuration_id'],r['split']) for r in metrics}!=expected_metrics:
        raise ValueError('Metric cohort mismatch')
    for r in metrics:
        traces=[t for t in trace_by_config[r['configuration_id']] if r['split']=='ALL' or t['split']==r['split']]
        if int(r['queries'])!=len(traces) or int(r['nonempty_queries'])!=sum(t['returned']>0 for t in traces):
            raise ValueError('Metric query count mismatch')
        if any(r[k] or int(r[k+'_queries'])!=0 for k in QUALITY):raise ValueError('Unlabeled metric CSV contains quality score')
        import numpy as np
        for percentile in (50,95):
            expected_latency=float(np.percentile([t['latency_seconds'] for t in traces],percentile)*1000)
            if not math.isclose(float(r[f'latency_p{percentile}_ms']),expected_latency,rel_tol=1e-9):
                raise ValueError('Metric latency does not match raw traces')
    return dict(verified=True,trace_rows=len(actual),queries=len(queries),configurations=len(configs),
        skipped_reranker_configurations=sum(c['rerank'] for c in group['configurations']) if experiment['reranker_config'] is None else 0,
        independent_quality_metrics='BLOCKED',semantic_correctness_certified=False,
        execution_environment=experiment['execution_environment'])


def import_results(bundle, archive, output):
    bundle,archive,output=Path(bundle),Path(archive),Path(output)
    verify_bundle(bundle)
    output.mkdir(parents=True,exist_ok=False)
    target=output/'result'
    target.mkdir()
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or len(names)>10 or sum(i.file_size for i in z.infolist())>512*1024**2:
            raise ValueError('Unexpected result archive size or duplicate entries')
        for item in z.infolist():
            if item.is_dir() or (item.external_attr>>16)&0o170000==0o120000:
                raise ValueError('Unexpected directory/symlink in result archive')
            path=safe_path(target,item.filename)
            path.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as src,path.open('xb') as dest:shutil.copyfileobj(src,dest)
    result=verify_result(bundle,target)
    save(output/'import_receipt.json',dict(schema=SCHEMA,archive_sha256=sha(archive),
        bundle_manifest_sha256=sha(bundle/'bundle_manifest.json'),verification=result,
        imported_at=datetime.now(timezone.utc).isoformat(),applied_to_serving=False,
        warning='Checksums/provenance/shape checks do not prove independent semantic correctness or actual GPU use'))
    return result


def bootstrap_frozen(input_root, root, manifest_sha256, gzip_proofs):
    """Stage the sealed worker without importing its optional ML dependencies."""
    import gzip
    import hashlib
    import io
    import json
    from pathlib import Path, PurePosixPath
    import shutil
    import zipfile
    input_root, root = Path(input_root), Path(root)
    def checksum(path): return hashlib.sha256(path.read_bytes()).hexdigest()
    def child(base, name):
        relative = PurePosixPath(name)
        if (not name or '\\' in name or ':' in name or relative.is_absolute()
                or relative.as_posix() != name or '..' in relative.parts):
            raise ValueError('Unsafe frozen input path: ' + name)
        target = base / name
        if not target.resolve().is_relative_to(base.resolve()) or target.is_symlink():
            raise ValueError('Frozen input leaves bundle root')
        return target
    def validate(base):
        manifest = base / 'bundle_manifest.json'
        if checksum(manifest) != manifest_sha256: raise ValueError('Different frozen manifest')
        proof = json.loads(manifest.read_text(encoding='utf8'))
        if proof['schema'] != 'portable_retrieval_experiment_v1': raise ValueError('Different worker schema')
        for name, expected in proof['files'].items():
            if checksum(child(base, name)) != expected: raise ValueError('Changed frozen input: ' + name)
        return proof
    if root.exists():
        validate(root)
        return root
    expanded = [p.parent for p in input_root.rglob('bundle_manifest.json') if checksum(p) == manifest_sha256]
    archives = sorted(input_root.rglob('retrieval_experiment_input.zip'))
    if len(expanded) > 1 or (not expanded and len(archives) > 1):
        raise ValueError('Attach exactly one matching benchmark dataset')
    if not expanded and not archives:
        raise FileNotFoundError('Attach retrieval_experiment_input.zip or its expanded Kaggle dataset')
    root.mkdir(parents=True, exist_ok=False)
    if expanded:
        source = expanded[0]
        shutil.copyfile(source/'bundle_manifest.json', root/'bundle_manifest.json')
        proof = json.loads((root/'bundle_manifest.json').read_text(encoding='utf8'))
        for name, expected in proof['files'].items():
            src, target = child(source, name), child(root, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            if src.is_file(): shutil.copyfile(src, target)
            elif name in gzip_proofs:
                spec = gzip_proofs[name]
                raw = child(source, name.removesuffix('.gz')).read_bytes()
                if hashlib.sha256(raw).hexdigest() != spec['raw_sha256']:
                    raise ValueError('Changed expanded gzip: ' + name)
                buf = io.BytesIO()
                with gzip.GzipFile(filename=spec['filename'], mode='wb', fileobj=buf,
                                   compresslevel=spec['compresslevel'], mtime=spec['mtime']) as stream:
                    stream.write(raw)
                    if spec['flush']: stream.flush()
                target.write_bytes(buf.getvalue())
                if checksum(target) != expected:
                    raise ValueError('Cannot reconstruct exact gzip; upload ZIP without expansion')
            else: raise FileNotFoundError('Missing frozen input: ' + name)
    else:
        with zipfile.ZipFile(archives[0]) as archive:
            entries = archive.infolist()
            if (len(entries) != len({e.filename for e in entries})
                    or sum(e.file_size for e in entries) >= 128*1024**2):
                raise ValueError('Duplicate or oversized benchmark archive')
            for entry in entries:
                child(root, entry.filename)
                if entry.is_dir() or ((entry.external_attr >> 16) & 0o170000) == 0o120000:
                    raise ValueError('Directory or symlink in frozen archive')
            sealed = archive.read('bundle_manifest.json')
            if hashlib.sha256(sealed).hexdigest() != manifest_sha256:
                raise ValueError('Different frozen manifest')
            expected = set(json.loads(sealed)['files']) | {'bundle_manifest.json'}
            if {e.filename for e in entries} != expected:
                raise ValueError('Unexpected or missing archive files')
            archive.extractall(root)
    validate(root)
    return root


def notebook(output, *, bundle=None, group='algorithm'):
    """Launch unchanged archived code in fresh Python processes on Kaggle."""
    import inspect
    import io
    from pipelines.knowledge.view_retrieval import (
        worker_environment_requirements, run_worker_process, worker_import_probe)
    output = Path(output)
    bundle = Path(bundle) if bundle is not None else output/'bundle'
    manifest, payload, _, _ = verify_bundle(bundle)
    design = load(bundle/'design.json')
    if group not in design['groups']: raise ValueError('Unknown notebook group')
    gzip_proofs = {}
    for name in manifest['files']:
        if not name.endswith('.gz'): continue
        raw = (bundle/name).read_bytes()
        if raw[:4] != b'\x1f\x8b\x08\x08': raise ValueError('Unsupported frozen gzip header')
        end = raw.index(b'\0',10)
        content=gzip.decompress(raw)
        spec=dict(raw_sha256=hashlib.sha256(content).hexdigest(),
            mtime=int.from_bytes(raw[4:8],'little'), filename=raw[10:end].decode('latin1'))
        matches=[]
        for level in (1,6,9):
            for flush in (False,True):
                buf=io.BytesIO()
                with gzip.GzipFile(filename=spec['filename'],mode='wb',fileobj=buf,
                                   compresslevel=level,mtime=spec['mtime']) as stream:
                    stream.write(content)
                    if flush:stream.flush()
                if buf.getvalue()==raw:matches.append(dict(compresslevel=level,flush=flush))
        if not matches:raise ValueError('Cannot reconstruct archived gzip exactly: '+name)
        gzip_proofs[name]=spec|matches[0]
    setup = ('from pathlib import Path\nimport os, sys, subprocess, json\n'
        'from datetime import datetime, timezone\n' + inspect.getsource(bootstrap_frozen) + '\n'
        + inspect.getsource(worker_environment_requirements) + '\n'
        + 'root=bootstrap_frozen(Path("/kaggle/input"), Path("/kaggle/working/retrieval_bundle"), '
        + repr(sha(bundle/'bundle_manifest.json')) + ', ' + repr(gzip_proofs) + ')\n'
        + 'run_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")\n'
        + 'environment_dir=root.parent/("retrieval_environment_"+run_id)\n'
        + 'runtime_requirements=worker_environment_requirements(root,environment_dir)\n'
        + 'subprocess.run([sys.executable,"-m","pip","install","--only-binary=:all:",'
          '"-r",str(runtime_requirements)],check=True)\n')
    probe = inspect.getsource(run_worker_process) + '\n'
    probe += 'probe_code=' + repr(inspect.getsource(worker_import_probe)) + '\n'
    probe += 'probe_code+="\\nworker_import_probe("+repr(str(root))+", "+repr(str(environment_dir))+")\\n"\n'
    probe += 'run_worker_process(probe_code,root,environment_dir,"import_probe")\n'
    worker = '''from pathlib import Path
import gc, json, numpy as np, torch
from huggingface_hub import snapshot_download
from pipelines.knowledge.retrieval_experiment import verify_bundle, run
from backend.app.services.unified_retrieval import BgeCrossEncoder
verify_bundle(Path('.'))
proof=json.loads(Path('reranker_model_proof.json').read_text())
snapshot=Path(snapshot_download(proof['model'],revision=proof['revision'],
    allow_patterns=[f['relative_path'] for f in proof['files']],cache_dir='/kaggle/working/model_cache'))
reranker=BgeCrossEncoder.from_snapshot(snapshot,revision=proof['revision'],file_proofs=proof['files'],
    execution_allowed=True,device='cuda:0',batch_size=1)
scores=reranker.score_pairs([('crop','crop')])
assert len(scores)==1 and np.isfinite(scores).all(), 'BGE GPU smoke failed'
(environment_dir/'gpu_smoke.json').write_text(json.dumps(dict(bge_finite_score=True,
    e5_new_embeddings=0,scope='Software smoke, not a relevance label'),indent=2))
del reranker
gc.collect();torch.cuda.empty_cache()
result=run(Path('.'),result_dir,group=GROUP,cohort='development',execution_allowed=True,
    reranker_snapshot=snapshot,reranker_allowed=True)
print(json.dumps(result),flush=True)
'''.replace('group=GROUP', 'group='+repr(group))
    execute = 'result_dir=root.parent/("retrieval_'+group+'_"+run_id)\n'
    execute += "worker_code='from pathlib import Path\\nenvironment_dir=Path('+repr(str(environment_dir))+')\\nresult_dir=Path('+repr(str(result_dir))+')\\n'+" + repr(worker) + '\n'
    execute += 'run_worker_process(worker_code,root,environment_dir,"gpu_benchmark")\n'
    export = '''import hashlib, zipfile
archive=result_dir.parent/(result_dir.name+'_results.zip')
diagnostics=environment_dir.with_suffix('.zip')
with zipfile.ZipFile(diagnostics,'x',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(environment_dir.iterdir()):
        if p.is_file(): z.write(p,p.name)
for p in (archive,diagnostics):
    checksum=hashlib.sha256(p.read_bytes()).hexdigest()
    p.with_suffix(p.suffix+'.sha256').write_text(checksum+'  '+p.name+'\\n')
    print(p.name,checksum)
from IPython.display import FileLink,display
for p in (archive,diagnostics): display(FileLink(str(p)))
'''
    def cell(kind,text):
        return dict(cell_type=kind,id=canonical.digest([kind,text])[:12],metadata={},source=text.splitlines(keepends=True),
            **({'outputs':[],'execution_count':None} if kind=='code' else {}))
    count=len([q for q in payload['queries'] if q['split']=='development'])
    configs=design['groups'][group]['configurations']
    title=(f'# Retrieval GPU benchmark: {group}\n\n{count} frozen development questions x {len(configs)} configurations. '
        'Enable GPU T4 and Internet, attach the supplied private dataset, then Run All. '
        'Both ZIP and Kaggle-expanded layouts are checked against the exact original manifest. '
        'E5 vectors are reused; only BGE inference runs on GPU. No credentials are included. '
        'Quality scores require separate AI qrels; this notebook does not invent labels or promote a configuration. '
        'Download BOTH result and environment ZIPs. Runtime requirements adapt NumPy for Python 3.13 outside the sealed bundle.\n')
    save(output/'retrieval_kaggle.ipynb',dict(nbformat=4,nbformat_minor=5,
        cells=[cell('markdown',title),cell('code',setup),cell('code',probe),cell('code',execute),cell('code',export)],
        metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'}}))


def prepare_kaggle(bundle, output, *, group='development_grid'):
    """Package an existing frozen experiment; never rebuild its data or source."""
    bundle, output = Path(bundle), Path(output)
    manifest, payload, _, _ = verify_bundle(bundle)
    configs=load(bundle/'design.json')['groups'][group]['configurations']
    output.mkdir(parents=True,exist_ok=False)
    notebook(output,bundle=bundle,group=group)
    archive=output/'retrieval_experiment_input.zip'
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
        for name in sorted([*manifest['files'],'bundle_manifest.json']): z.write(bundle/name,name)
    receipt=dict(schema=SCHEMA,status='PREPARED_GPU_NOT_EXECUTED',group=group,
        questions=sum(q['split']=='development' for q in payload['queries']),configurations=len(configs),
        reranker_configurations=sum(c['rerank'] for c in configs),e5_new_embeddings=0,
        frozen_bundle_manifest_sha256=sha(bundle/'bundle_manifest.json'),archive_sha256=sha(archive),
        notebook_sha256=sha(output/'retrieval_kaggle.ipynb'),launcher_source_sha256=sha(Path(__file__)),
        helper_source_sha256=sha(ROOT/'pipelines/knowledge/view_retrieval.py'),production_mutations=0)
    save(output/'package_receipt.json',receipt)
    (output/'RUN_VI.md').write_text(
        '# Chạy benchmark BGE trên Kaggle\n\n'
        '1. Tạo dataset **Private**, tải `retrieval_experiment_input.zip` lên. Kaggle tự giải nén cũng được.\n'
        '2. Import `retrieval_kaggle.ipynb`, Add Input dataset trên, bật Internet và GPU T4, chọn Run All.\n'
        '3. Cuối notebook tải **hai ZIP**: `retrieval_development_grid_*_results.zip` và `retrieval_environment_*.zip`. '
        'Gửi đường dẫn hai file đã tải về để nhập và kiểm checksum. Nếu lỗi, giữ log, không sửa manifest.\n\n'
        f'Gói này chạy {receipt["questions"]} câu development × {len(configs)} cấu hình đã khóa. '
        f'Trong đó {receipt["reranker_configurations"]} cấu hình BGE còn thiếu. '
        'Chạy lại phần đã có trong cùng grid để bộ kiểm chứng gốc xác nhận đủ cohort; '
        'không tạo lại vectơ E5, không đổi corpus, trọng số TCN hoặc cấu hình phục vụ. '
        'Chỉ so thứ hạng trên cấu hình trùng; độ trễ giữa hai máy không phải cải thiện chất lượng.\n\n'
        'Notebook kiểm imports trong tiến trình Python mới để tránh lỗi GenerationMixin cũ; '
        'Python 3.13 dùng NumPy 2.2.6 bên ngoài bundle. Bản ghi môi trường đi riêng, không sửa kết quả gốc. '
        'Đã kiểm thử bootstrap cục bộ; kết quả GPU chỉ có sau khi chạy Kaggle. '
        'Nhãn liên quan và việc chọn K được chấm riêng bằng LLM-as-a-judge, không gọi là nhãn chuyên gia.\n',encoding='utf8')
    save(output/'artifact_manifest.json',dict(files=files(output),prepared_only=True,
        original_bundle_manifest_sha256=receipt['frozen_bundle_manifest_sha256']))
    return receipt


def runtime_trace(query, packet, elapsed_ms, *, algorithm_fact_ids=()):
    """Keep actual canonical ranking and flag population differences, not quality."""
    claims=packet.get('claims') or []; ranked=[]
    for claim in claims:
        for fact in claim.get('fact_ids') or []:
            if fact not in ranked:ranked.append(fact)
    return dict(qid=query['qid'],family_id=query['family_id'],intent=query['intent'],crop_id=query['crop_id'],
        original_split=query['split'],exposure='LEGACY_EXPOSED_NOT_NEW_HELDOUT',arm='F_CANONICAL_DEFAULT_COMPONENT',
        question=query['question'],packet=packet,ranked_view_ids=[r['view_row_id'] for r in claims],
        ranked_evidence_ids=list(dict.fromkeys(r['evidence_id'] for r in claims)),ranked_fact_ids=ranked,
        returned_claims=len(claims),metadata_crop_mismatches=sum(r['crop_id']!=query['crop_id'] for r in claims),
        algorithm_population_fact_ids=[f for f in ranked if f in set(algorithm_fact_ids)],
        algorithm_population_alignment='F uses all canonical views; A-E use a rights-filtered child-span population. No direct quality comparison.',
        latency_ms=elapsed_ms,semantic_relevance=None,independent_agronomic_correctness=None)


def capture_runtime(bundle, output, *, cohort='development', execution_allowed=False):
    """Call the actual default retriever on frozen queries; no alternative proxy or models."""
    if not execution_allowed:raise ValueError('Explicit execution flag required')
    manifest,payload,_,_=verify_bundle(bundle)
    selected=selected_payload(payload,{'section_ids':None},cohort,False)
    from pipelines.knowledge.answer_confirmation import runtime_code
    from pipelines.research_completion import table as write_table
    sys.path[:0]=[str(ROOT/'backend'),str(ROOT)]
    from app.core.config import get_settings
    from app.schemas.chat import ChatRequest
    from app.services.agronomy.canonical_reference import CanonicalReferenceRetriever
    settings=get_settings();output=Path(output);output.mkdir(parents=True,exist_ok=False)
    code=runtime_code();started=datetime.now(timezone.utc).isoformat()
    source_paths=[settings.rag_canonical_corpus_path/'corpus_manifest.json',
        settings.rag_canonical_corpus_path/'chunks.parquet',settings.rag_canonical_views_path/'view_receipt.json',
        settings.rag_canonical_views_path/'crop_growth_conditions.parquet',settings.rag_canonical_views_path/'crop_care_practices.parquet']
    source_hashes={p.as_posix():sha(p) for p in source_paths}
    retriever=CanonicalReferenceRetriever(settings.rag_canonical_corpus_path,settings.rag_canonical_views_path)
    save(output/'runtime_plan.json',dict(schema=SCHEMA,arm='F_CANONICAL_DEFAULT_COMPONENT',cohort=cohort,
        input_bundle_sha256=sha(Path(bundle)/'bundle_manifest.json'),frozen_input_id=manifest['frozen_input_id'],
        selected_query_ids=[q['qid'] for q in selected['queries']],query_cohort_sha256=canonical.digest(selected['queries']),
        runtime_code=code,canonical_files=source_hashes,limit=6,supplement=None,
        model_inference=False,provider_calls=False,database_writes=False,index_writes=False,
        G_status='NOT_RUN_OPTIONAL_HYBRID_REQUIRES_MODEL_EXECUTION_SEPARATE_PROTOCOL',
        scope='Actual CanonicalReferenceRetriever.search component; not HTTP/auth/end-to-end chat latency; no new held-out claims'))
    traces=[];failures=[];algorithm_ids={r['fact_id'] for r in payload['facts']}
    with (output/'runtime_predictions.jsonl').open('x',encoding='utf8') as stream:
        for query in selected['queries']:
            timer=time.perf_counter()
            try:
                request=ChatRequest(question=query['question'],crop=query['crop_id'],
                    crop_age_days=query.get('age_days'),age_basis=query.get('age_basis'),
                    production_system='upland',production_goal='leaf',rag_version='v2',advisory_usage_mode='reference')
                packet=retriever.search(request,limit=6)
                trace=runtime_trace(query,packet,(time.perf_counter()-timer)*1000,algorithm_fact_ids=algorithm_ids)
                trace['status']='EXECUTED'
            except Exception as error:
                trace=dict(qid=query['qid'],family_id=query['family_id'],crop_id=query['crop_id'],intent=query['intent'],
                    original_split=query['split'],status='FAILED',error_type=type(error).__name__,latency_ms=(time.perf_counter()-timer)*1000)
                failures.append(trace)
            stream.write(json.dumps(trace,ensure_ascii=False,default=str)+'\n');stream.flush();traces.append(trace)
    if code!=runtime_code() or any(sha(Path(p))!=h for p,h in source_hashes.items()):
        raise ValueError('Runtime code or canonical inputs changed')
    import numpy as np
    metrics=[]
    for intent in sorted({r['intent'] for r in traces}):
        group=[r for r in traces if r['intent']==intent];valid=[r for r in group if r['status']=='EXECUTED']
        latency=[r['latency_ms'] for r in valid]
        metrics.append(dict(intent=intent,queries=len(group),executions=len(valid),failed=len(group)-len(valid),
            with_claims=sum(bool(r['returned_claims']) for r in valid),
            with_missing_topic_flags=sum(bool(r['packet'].get('missing_topics')) for r in valid),
            metadata_crop_mismatches=sum(r['metadata_crop_mismatches'] for r in valid),
            latency_p50_ms=float(np.percentile(latency,50)) if latency else None,
            latency_p95_ms=float(np.percentile(latency,95)) if latency else None,
            precision_at_1=None,recall_at_5=None,mrr=None,ndcg_at_10=None,
            quality_status='NOT_AVAILABLE_NO_INDEPENDENT_QRELS'))
    write_table(output/'runtime_metrics.csv',metrics)
    write_table(output/'runtime_failures.csv',[{k:r.get(k) for k in ('qid','status','error_type')} for r in failures],['qid','status','error_type'])
    summary=dict(questions=len(traces),executed=len(traces)-len(failures),failures=len(failures),
        intents=len(metrics),with_claims=sum(r.get('returned_claims',0)>0 for r in traces),
        returned_fact_occurrences=sum(len(r.get('ranked_fact_ids',[])) for r in traces),
        algorithm_population_matched_occurrences=sum(len(r.get('algorithm_population_fact_ids',[])) for r in traces),
        semantic_accuracy=None,independent_human_labels=0,model_inference=False,provider_calls=False,
        scope='F default retrieval component. Results are source-bound references, not executable actions or independent correctness.')
    save(output/'runtime_summary.json',summary)
    (output/'PHASE_3_RUNTIME_REPORT.md').write_text('# Actual default retrieval component F\n\n'+json.dumps(summary,ensure_ascii=False,indent=2)+
        '\n\nUses the same CanonicalReferenceRetriever.search class and six-claim limit as default chat. '
        'The fixed legacy queries/canonical views are preserved, including old split labels; no configuration selection or unseen-test claim. '
        'Each selected claim keeps full source, evidence, scope and original fact IDs. A-E and F use different content populations; '
        'the fact-ID crosswalk reports overlap without treating absent crosswalk entries as irrelevant gold. '
        'Claim presence/crop metadata checks are not Precision/Recall or agronomic correctness. G remains unexecuted rather than copied from F.\n',encoding='utf8')
    save(output/'runtime_manifest.json',dict(schema=SCHEMA,started_at_utc=started,finished_at_utc=datetime.now(timezone.utc).isoformat(),
        python=sys.version,platform=platform.platform(),files=files(output),inputs=source_hashes,source_code=code,
        quality_labels=0,selected_query_ids=[q['qid'] for q in selected['queries']]))
    return summary


def main():
    p=argparse.ArgumentParser(__doc__);sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('prepare');a.add_argument('--worker',type=Path,required=True);a.add_argument('--tokenizer',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('prepare-kaggle');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a.add_argument('--group',choices=('algorithm','chunking','development_grid'),default='development_grid')
    a=sub.add_parser('verify');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--result',type=Path)
    a=sub.add_parser('run');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a.add_argument('--group',choices=('algorithm','chunking','development_grid'),default='algorithm')
    a.add_argument('--cohort',choices=('development','validation','legacy_all'),default='development');a.add_argument('--smoke',action='store_true')
    a.add_argument('--allow-execution',action='store_true');a.add_argument('--reranker-snapshot',type=Path);a.add_argument('--allow-reranker',action='store_true')
    a=sub.add_parser('import');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--archive',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('capture-runtime');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a.add_argument('--cohort',choices=('development','validation','legacy_all'),default='development');a.add_argument('--allow-execution',action='store_true')
    args=p.parse_args()
    if args.command=='prepare':result=prepare(args.worker,args.tokenizer,args.output)
    elif args.command=='prepare-kaggle':result=prepare_kaggle(args.bundle,args.output,group=args.group)
    elif args.command=='verify':
        result=verify_result(args.bundle,args.result) if args.result else dict(verified=bool(verify_bundle(args.bundle)))
    elif args.command=='run':result=run(args.bundle,args.output,group=args.group,cohort=args.cohort,smoke=args.smoke,
        execution_allowed=args.allow_execution,reranker_snapshot=args.reranker_snapshot,reranker_allowed=args.allow_reranker)
    elif args.command=='capture-runtime':result=capture_runtime(args.bundle,args.output,cohort=args.cohort,execution_allowed=args.allow_execution)
    else:result=import_results(args.bundle,args.archive,args.output)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
