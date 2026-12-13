"""Continue a frozen retrieval grid from saved candidates, without repeating retrieval.

This is a research adapter, not a serving pipeline. Original results stay immutable.
Every BGE pair and completed trace is checkpointed; shared K settings reuse logits.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import gzip
import inspect
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import time
import zipfile

from pipelines.knowledge import retrieval_experiment as original

SCHEMA = 'retrieval_missing_only_v1'


def rows(path):
    with gzip.open(path, 'rt', encoding='utf8') as stream:
        return [json.loads(line) for line in stream]


def pair_id(question, passage, model_proof):
    return original.canonical.digest([model_proof, question, passage])


def missing_plan(configs, baseline_rows, query_ids):
    """Require a matching recorded non-reranked pool for each missing trace."""
    def signature(config):
        return original.canonical.digest({k: v for k, v in config.items()
            if k not in {'configuration_id', 'rerank'}})
    config_map = {c['configuration_id']: c for c in configs}
    indexed = {}
    for row in baseline_rows:
        key = row['qid'], row['configuration_id']
        if key in indexed or row['configuration_id'] not in config_map:
            raise ValueError('Duplicate or unknown baseline trace')
        if any(row.get(k) != v for k, v in config_map[key[1]].items()):
            raise ValueError('Baseline configuration changed')
        indexed[key] = row
    anchors = {signature(c): c['configuration_id'] for c in configs if not c['rerank']}
    jobs = []
    for qid in query_ids:
        for config in configs:
            key = qid, config['configuration_id']
            if key in indexed:
                continue
            anchor = anchors.get(signature(config))
            if not config['rerank'] or (qid, anchor) not in indexed:
                raise ValueError('Missing saved candidate pool; retrieval must not run implicitly')
            jobs.append(dict(qid=qid, configuration_id=config['configuration_id'],
                baseline_configuration_id=anchor))
    return jobs


class PairCache:
    """SQLite commits each request intent and response, with one exclusive writer.

    An interrupted in-flight batch is retained for reconciliation, never resent.
    Invalid model output is retained as FAILED, not sampled again for a better score.
    """
    def __init__(self, path, binding):
        self.db = sqlite3.connect(path, timeout=0)
        self.db.execute('PRAGMA locking_mode=EXCLUSIVE')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS meta (binding TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS pairs '
            '(id TEXT PRIMARY KEY, question TEXT, passage TEXT, model TEXT, state TEXT, score REAL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS traces (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS model_config (body TEXT NOT NULL)')
        saved = self.db.execute('SELECT binding FROM meta').fetchall()
        if saved and saved != [(binding,)]:
            self.db.close(); raise ValueError('Checkpoint belongs to another frozen plan')
        if not saved:
            self.db.execute('INSERT INTO meta VALUES (?)', (binding,))
        self.db.commit()

    def close(self):
        self.db.close()

    def score(self, question, records, model_proof, backend):
        wanted = {}
        for row in records:
            key = pair_id(question, row['text'], model_proof)
            wanted[key] = row['text']
        pending = []
        for key, passage in wanted.items():
            old = self.db.execute('SELECT question,passage,model,state,score FROM pairs WHERE id=?', (key,)).fetchone()
            if old:
                if old[:3] != (question, passage, model_proof) or old[3] != 'DONE' or not math.isfinite(old[4]):
                    raise ValueError('Unresolved/failed pair or changed cache identity; reconcile before continuing')
            else:
                pending.append((key, passage))
        for start in range(0, len(pending), 2):
            batch = pending[start:start+2]
            self.db.executemany('INSERT INTO pairs VALUES (?,?,?,?,?,NULL)',
                [(key, question, passage, model_proof, 'ATTEMPT') for key, passage in batch])
            self.db.commit()  # durable before GPU dispatch
            try:
                scores = list(backend([(question, passage) for _, passage in batch]))
                if len(scores) != len(batch) or any(isinstance(s, bool) or not math.isfinite(float(s)) for s in scores):
                    raise ValueError('Nonfinite or incomplete BGE response')
            except Exception:
                self.db.executemany("UPDATE pairs SET state='FAILED' WHERE id=?", [(key,) for key, _ in batch])
                self.db.commit(); raise
            self.db.executemany("UPDATE pairs SET state='DONE',score=? WHERE id=?",
                [(float(s), key) for s, (key, _) in zip(scores, batch)])
            self.db.commit()  # durable after EVERY two-pair model batch, before next dispatch
        scores = {key: self.db.execute('SELECT score FROM pairs WHERE id=?', (key,)).fetchone()[0] for key in wanted}
        return [dict(row, score=scores[pair_id(question, row['text'], model_proof)]) for row in records]

    def trace(self, key):
        saved = self.db.execute('SELECT body FROM traces WHERE id=?', (key,)).fetchone()
        return json.loads(saved[0]) if saved else None

    def save_trace(self, key, row):
        self.db.execute('INSERT INTO traces VALUES (?,?)', (key, json.dumps(row, ensure_ascii=False, allow_nan=False)))
        self.db.commit()

    def model_config(self, value=None):
        old = self.db.execute('SELECT body FROM model_config').fetchone()
        if value is not None:
            if old and json.loads(old[0]) != value: raise ValueError('Checkpoint model configuration changed')
            if not old:
                self.db.execute('INSERT INTO model_config VALUES (?)', (json.dumps(value, sort_keys=True),))
                self.db.commit()
        return json.loads(old[0]) if old else value


def derive_trace(baseline, config, query, payload, records, scored, token_counter, rerank_seconds=0):
    """Same frozen context selection and evidence binding, using recorded candidates."""
    from backend.app.services.unified_retrieval import select_context, understand
    canonical = original.canonical
    tick = time.perf_counter()
    plan = understand(query['question'], crop_id=query['crop_id'], age_basis=query.get('age_basis'),
        age_days=query.get('age_days'), expand=config['expansion'])
    expected = baseline['candidate_chunk_ids']
    scores = {r['chunk_id']: float(r['score']) for r in scored}
    if len(scores) != len(scored) or set(scores) != set(expected) or any(not math.isfinite(s) for s in scores.values()):
        raise ValueError('Scores differ from frozen candidate pool')
    pool = sorted([dict(records[cid], score=scores[cid]) for cid in expected],
        key=lambda r: (-r['score'], r['chunk_id']))
    selected = select_context(pool, plan, config['context_k'], research=True)
    views = canonical.research_parent_context(selected, records, config['parent_expansion'])
    text = '\n\n'.join(r['text'] for r in views)
    result = deepcopy(baseline)
    result.update(config)
    result.update(candidate_chunk_ids=[r['chunk_id'] for r in pool],
        selected_chunk_ids=[r['chunk_id'] for r in selected], context_view_ids=[r['chunk_id'] for r in views],
        ranked_canonical_fact_ids=canonical.fully_supported_fact_ranking(payload, views),
        returned=len(views), context_e5_tokens=token_counter(text) if text else 0,
        locator_valid=sum(bool(r['locator']) for r in views),
        duplicate_contexts=len(views)-len({canonical.digest(r['text'].split()) for r in views}),
        rerank_seconds=rerank_seconds, context_seconds=time.perf_counter()-tick,
        baseline_configuration_id=baseline['configuration_id'],
        continuation_latency_scope='Inherited baseline parse/search plus new cache-aware rerank/context; not a fresh end-to-end latency comparison')
    result['latency_seconds'] = sum(result[k] for k in ('parse_seconds', 'search_seconds', 'rerank_seconds', 'context_seconds'))
    return result


def validate_package(root):
    root = Path(root)
    seal = original.load(root/'bundle_manifest.json')
    original.verify_files(root, seal['files'], exempt=('bundle_manifest.json',))
    bundle, baseline = root/'frozen', root/'baseline'
    original.verify_result(bundle, baseline)
    manifest, payload, chunks, _ = original.verify_bundle(bundle)
    plan = original.load(root/'continuation_plan.json')
    configs = original.load(bundle/'design.json')['groups']['development_grid']['configurations']
    old_rows = rows(baseline/'traces.jsonl.gz')
    queries = [q for q in payload['queries'] if q['split'] == 'development']
    if (plan['schema'] != SCHEMA or plan['bundle_manifest_sha256'] != original.sha(bundle/'bundle_manifest.json')
        or plan['baseline_manifest_sha256'] != original.sha(baseline/'result_manifest.json')
        or plan['jobs'] != missing_plan(configs, old_rows, [q['qid'] for q in queries])):
        raise ValueError('Continuation plan differs from frozen missing scope')
    for name in original.CODE_FILES[1:]:
        if original.sha(original.ROOT/name) != manifest['files'][name]:
            raise ValueError('Execute with the frozen helper modules')
    return payload, chunks, configs, old_rows, plan


def execute(root, output, *, execution_allowed=False, snapshot=None):
    if not execution_allowed:
        raise RuntimeError('Explicit GPU execution flag required')
    root, output = Path(root), Path(output)
    payload, chunks, configs, baseline_rows, plan = validate_package(root)
    output.mkdir(parents=True, exist_ok=True)
    binding = original.sha(root/'bundle_manifest.json')
    cache = PairCache(output/'checkpoint.sqlite', binding)
    try:
        config_map = {c['configuration_id']: c for c in configs}
        baseline = {(r['qid'], r['configuration_id']): r for r in baseline_rows}
        queries = {q['qid']: q for q in payload['queries']}
        records = original.canonical.research_chunk_records(payload, chunks)
        proof = original.load(root/'frozen/reranker_model_proof.json')
        proof_hash = original.sha(root/'frozen/reranker_model_proof.json')
        model = tokenizer = None
        for job in plan['jobs']:
            key = original.canonical.digest(job)
            if cache.trace(key) is not None:
                continue
            anchor = baseline[job['qid'], job['baseline_configuration_id']]
            candidates = [records[cid] for cid in anchor['candidate_chunk_ids']]
            if candidates and model is None:
                import torch
                if not torch.cuda.is_available(): raise ValueError('CUDA required; no CPU bulk fallback')
                from backend.app.services.unified_retrieval import BgeCrossEncoder
                from huggingface_hub import snapshot_download
                if snapshot is None:
                    snapshot = Path(snapshot_download(proof['model'], revision=proof['revision'],
                        allow_patterns=[r['relative_path'] for r in proof['files']]))
                model = BgeCrossEncoder.from_snapshot(snapshot, revision=proof['revision'], file_proofs=proof['files'],
                    execution_allowed=True, device='cuda:0', batch_size=2)
                cache.model_config(model.config)
            tick = time.perf_counter()
            scored = cache.score(queries[job['qid']]['question'], candidates, proof_hash, model.score_pairs) if candidates else []
            elapsed = time.perf_counter()-tick
            if candidates and tokenizer is None:
                from transformers import AutoTokenizer
                tokenizer = AutoTokenizer.from_pretrained(str(root/'frozen/tokenizer'/original.canonical.REVISION),
                    local_files_only=True, trust_remote_code=False)
            def count(text):
                return original.canonical.token_count(tokenizer, text)
            trace = derive_trace(anchor, config_map[job['configuration_id']], queries[job['qid']],
                payload, records, scored, count, elapsed)
            cache.save_trace(key, trace)
            print(json.dumps(dict(completed_traces=cache.db.execute('SELECT COUNT(*) FROM traces').fetchone()[0],
                total_traces=len(plan['jobs']), completed_pairs=cache.db.execute("SELECT COUNT(*) FROM pairs WHERE state='DONE'").fetchone()[0])), flush=True)
        # Re-entering a completed run returns the sealed result without new model calls.
        if (output/'result_manifest.json').exists():
            result = verify(root, output)
            return result | dict(archive=str(export_result(output)))
        traces = [cache.trace(original.canonical.digest(j)) for j in plan['jobs']]
        with gzip.open(output/'traces.partial.gz', 'wt', encoding='utf8') as stream:
            for row in traces: stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n')
        os.replace(output/'traces.partial.gz', output/'traces.jsonl.gz')
        pairs = [dict(pair_id=r[0], question=r[1], passage=r[2], model_proof_sha256=r[3], score=r[4])
            for r in cache.db.execute("SELECT id,question,passage,model,score FROM pairs WHERE state='DONE' ORDER BY id")]
        atomic_json(output/'pair_scores.json', pairs)
        atomic_json(output/'summary.json', dict(schema=SCHEMA, status='EXECUTED_TECHNICAL_NO_RELEVANCE_LABELS',
            package_manifest_sha256=binding, adapter_sha256=original.sha(root/'resume_worker.py'),
            original_rows_reused=len(baseline_rows), new_traces=len(traces), unique_bge_pairs=len(pairs),
            e5_new_embeddings=0, repeated_baseline_retrievals=0, provider_calls=0,
            new_model_config=cache.model_config(), human_labels=0, selected_configuration=None))
        original.save(output/'result_manifest.json', dict(schema=SCHEMA, package_manifest_sha256=binding,
            files={name:original.sha(output/name) for name in ('traces.jsonl.gz', 'pair_scores.json', 'summary.json')}))
        result = verify(root, output)
        archive = export_result(output)
        return result | dict(archive=str(archive))
    finally:
        cache.close()


def atomic_json(path, value):
    """Replace unsealed finalization files only; expensive results live in SQLite."""
    path = Path(path)
    temp = path.with_suffix('.partial')
    with temp.open('w', encoding='utf8') as stream:
        json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temp, path)


def export_result(output):
    archive = output.parent/(output.name+'_results.zip')
    if not archive.exists():
        temporary = archive.with_suffix('.partial')
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as z:
            for name in ('traces.jsonl.gz', 'pair_scores.json', 'summary.json', 'result_manifest.json'):
                z.write(output/name, name)
        os.replace(temporary, archive)
    return archive


def verify(root, output):
    """Replay selection from saved finite logits; never infer new relevance labels."""
    root, output = Path(root), Path(output)
    payload, chunks, configs, baseline_rows, plan = validate_package(root)
    seal, summary = original.load(output/'result_manifest.json'), original.load(output/'summary.json')
    expected_files = {'traces.jsonl.gz', 'pair_scores.json', 'summary.json'}
    if (seal['schema'] != SCHEMA or set(seal['files']) != expected_files
        or seal['package_manifest_sha256'] != original.sha(root/'bundle_manifest.json')):
        raise ValueError('Result belongs to another continuation')
    original.verify_files(output, seal['files'], strict=False)
    pairs = original.load(output/'pair_scores.json')
    model_hash = original.sha(root/'frozen/reranker_model_proof.json')
    scores = {}
    for row in pairs:
        key = pair_id(row['question'], row['passage'], model_hash)
        if (row['model_proof_sha256'] != model_hash or row['pair_id'] != key or key in scores
            or isinstance(row['score'], bool) or not math.isfinite(float(row['score']))):
            raise ValueError('Invalid or duplicate model-pair identity')
        scores[key] = row['score']
    configs = {c['configuration_id']: c for c in configs}
    queries = {q['qid']: q for q in payload['queries']}
    baseline = {(r['qid'], r['configuration_id']): r for r in baseline_rows}
    records = original.canonical.research_chunk_records(payload, chunks)
    traces = rows(output/'traces.jsonl.gz')
    if len(traces) != len(plan['jobs']): raise ValueError('Incomplete missing-only cohort')
    needed = set()
    for job, trace in zip(plan['jobs'], traces):
        anchor = baseline[job['qid'], job['baseline_configuration_id']]
        question = queries[job['qid']]['question']
        candidates = []
        for cid in anchor['candidate_chunk_ids']:
            key = pair_id(question, records[cid]['text'], model_hash)
            needed.add(key)
            if key not in scores: raise ValueError('Missing pair score')
            candidates.append(dict(records[cid], score=scores[key]))
        expected = derive_trace(anchor, configs[job['configuration_id']], queries[job['qid']],
            payload, records, candidates, lambda _: trace['context_e5_tokens'], trace['rerank_seconds'])
        for name in expected:
            if name in {'context_seconds', 'latency_seconds'}: continue
            if expected[name] != trace.get(name): raise ValueError('Trace differs from frozen candidates/logits: '+name)
        if (type(trace['context_e5_tokens']) is not int or trace['context_e5_tokens'] < 0
            or any(not math.isfinite(trace[k]) or trace[k] < 0 for k in ('context_seconds', 'rerank_seconds'))
            or not math.isclose(trace['latency_seconds'], sum(trace[k] for k in
                ('parse_seconds', 'search_seconds', 'rerank_seconds', 'context_seconds')), rel_tol=1e-9)):
            raise ValueError('Invalid trace measurement')
    if needed != set(scores): raise ValueError('Scored pairs outside the missing scope')
    if (summary['new_traces'] != len(traces) or summary['unique_bge_pairs'] != len(scores)
        or summary['original_rows_reused'] != len(baseline_rows)
        or summary['adapter_sha256'] != original.sha(root/'resume_worker.py')
        or any(summary[k] != 0 for k in ('e5_new_embeddings', 'repeated_baseline_retrievals', 'provider_calls', 'human_labels'))
        or summary['selected_configuration'] is not None):
        raise ValueError('Invalid continuation summary')
    if scores:
        model = summary.get('new_model_config') or {}
        proof = original.load(root/'frozen/reranker_model_proof.json')
        expected_artifacts = {r['relative_path']:r['sha256'] for r in proof['files']}
        if (model.get('model') != proof['model'] or model.get('revision') != proof['revision']
            or model.get('artifact_sha256') != expected_artifacts or model.get('dtype') != 'float32'
            or model.get('device') != 'cuda:0' or model.get('maximum_pair_tokens') != 512
            or model.get('truncation') != 'REJECT'):
            raise ValueError('Model execution contract changed')
    return dict(verified=True, baseline_rows=len(baseline_rows), new_traces=len(traces),
        unique_bge_pairs=len(scores), quality_metrics=None, selected_configuration=None)


def prepare(bundle, baseline, output):
    """Seal old results + new adapter separately, without changing the frozen bundle."""
    bundle, baseline, output = map(Path, (bundle, baseline, output))
    original.verify_result(bundle, baseline)
    _, payload, chunks, _ = original.verify_bundle(bundle)
    configs = original.load(bundle/'design.json')['groups']['development_grid']['configurations']
    old_rows = rows(baseline/'traces.jsonl.gz')
    jobs = missing_plan(configs, old_rows, [q['qid'] for q in payload['queries'] if q['split']=='development'])
    output.mkdir(parents=True, exist_ok=False)
    root = output/'package';root.mkdir()
    shutil.copytree(bundle, root/'frozen', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(baseline, root/'baseline')
    shutil.copyfile(Path(__file__), root/'resume_worker.py')
    original.save(root/'continuation_plan.json', dict(schema=SCHEMA,
        bundle_manifest_sha256=original.sha(bundle/'bundle_manifest.json'),
        baseline_manifest_sha256=original.sha(baseline/'result_manifest.json'), jobs=jobs))
    original.save(root/'bundle_manifest.json', dict(schema=original.SCHEMA, files=original.files(root)))
    validate_package(root)
    # Reuse the proven ZIP/expanded-gzip bootstrap and fresh-process worker launcher.
    import io
    gzip_proofs = {}
    for path in root.rglob('*.gz'):
        raw = path.read_bytes();end = raw.index(b'\0', 10);content = gzip.decompress(raw)
        spec = dict(raw_sha256=__import__('hashlib').sha256(content).hexdigest(),
            mtime=int.from_bytes(raw[4:8], 'little'), filename=raw[10:end].decode('latin1'))
        matches = []
        for level in (1, 6, 9):
            for flush in (False, True):
                buf = io.BytesIO()
                with gzip.GzipFile(filename=spec['filename'], mode='wb', fileobj=buf,
                    compresslevel=level, mtime=spec['mtime']) as stream:
                    stream.write(content)
                    if flush: stream.flush()
                if buf.getvalue() == raw: matches.append(dict(compresslevel=level, flush=flush))
        if not matches: raise ValueError('Cannot reconstruct original gzip')
        gzip_proofs[path.relative_to(root).as_posix()] = spec | matches[0]
    from pipelines.knowledge.view_retrieval import worker_environment_requirements, run_worker_process, worker_import_probe
    setup = ('from pathlib import Path\nimport sys,subprocess,json\n'
        +inspect.getsource(original.bootstrap_frozen)+'\n'+inspect.getsource(worker_environment_requirements)+'\n'
        +'root=bootstrap_frozen(Path("/kaggle/input"),Path("/kaggle/working/retrieval_resume_package"),'
        +repr(original.sha(root/'bundle_manifest.json'))+','+repr(gzip_proofs)+')\n'
        +'environment_dir=Path("/kaggle/working/retrieval_resume_environment")\n'
        +'requirements=worker_environment_requirements(root/"frozen",environment_dir)\n'
        +'subprocess.run([sys.executable,"-m","pip","install","--only-binary=:all:","-r",str(requirements)],check=True)\n')
    worker = ('from pathlib import Path\nimport sys,importlib.util,json\n'
        'root=Path("/kaggle/working/retrieval_resume_package")\n'
        'sys.path.insert(0,str(root/"frozen"))\n'
        'spec=importlib.util.spec_from_file_location("resume_worker",root/"resume_worker.py")\n'
        'adapter=importlib.util.module_from_spec(spec);spec.loader.exec_module(adapter)\n'
        'result=adapter.execute(root,Path("/kaggle/working/retrieval_missing_only"),execution_allowed=True)\n'
        'print(json.dumps(result),flush=True)\n')
    execute_cell = inspect.getsource(run_worker_process)+'\n'
    execute_cell += 'from datetime import datetime,timezone\nattempt=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")\n'
    execute_cell += 'probe_code='+repr(inspect.getsource(worker_import_probe)+'\nworker_import_probe('+repr('/kaggle/working/retrieval_resume_package/frozen')+','+repr('/kaggle/working/retrieval_resume_environment')+')\n')+'\n'
    execute_cell += 'run_worker_process(probe_code,root/"frozen",environment_dir,"import_probe_"+attempt)\n'
    execute_cell += 'run_worker_process('+repr(worker)+',root/"frozen",environment_dir,"missing_only_"+attempt)\n'
    export = ('from IPython.display import display,FileLink\n'
        'display(FileLink("/kaggle/working/retrieval_missing_only_results.zip"))\n'
        'display(FileLink("/kaggle/working/retrieval_missing_only/checkpoint.sqlite"))\n'
        'print("Keep checkpoint.sqlite to resume this exact plan in another session; never change the frozen inputs.")\n')
    def cell(kind, text):
        return dict(cell_type=kind, metadata={}, source=text.splitlines(True),
            **dict(outputs=[], execution_count=None) if kind=='code' else {})
    title = '# Missing-only BGE continuation\n\nNo E5/BM25/Qdrant rerun. Same saved candidates; pair scores shared across K. Re-running uses checkpoint.sqlite. GPU + Internet required. No Groq requests. Download results; keep the checkpoint if interrupted.\n'
    original.save(output/'retrieval_missing_only.ipynb', dict(nbformat=4, nbformat_minor=5,
        cells=[cell('markdown', title), cell('code', setup), cell('code', execute_cell), cell('code', export)],
        metadata={'kernelspec':{'display_name':'Python 3', 'language':'python', 'name':'python3'}}))
    with zipfile.ZipFile(output/'retrieval_experiment_input.zip', 'x', zipfile.ZIP_DEFLATED) as z:
        for path in sorted(root.rglob('*')):
            if path.is_file(): z.write(path, path.relative_to(root).as_posix())
    records = original.canonical.research_chunk_records(payload, chunks)
    queries = {q['qid']:q for q in payload['queries']}
    baseline_map = {(r['qid'],r['configuration_id']):r for r in old_rows}
    pairs = {(queries[j['qid']]['question'], records[cid]['text']) for j in jobs
        for cid in baseline_map[j['qid'], j['baseline_configuration_id']]['candidate_chunk_ids']}
    receipt = dict(status='PREPARED_NOT_GPU_EXECUTED', missing_traces=len(jobs),
        missing_configurations=len({j['configuration_id'] for j in jobs}), maximum_unique_new_bge_pairs=len(pairs),
        old_traces_reused=len(old_rows), provider_calls=0, e5_new_embeddings=0,
        package_manifest_sha256=original.sha(root/'bundle_manifest.json'))
    original.save(output/'package_receipt.json', receipt)
    return receipt


def import_result(package, archive, output):
    """Verify before publishing a combined trace file; no old result is overwritten."""
    package, archive, output = map(Path, (package, archive, output))
    output.mkdir(parents=True, exist_ok=False)
    result = output/'result';result.mkdir()
    with zipfile.ZipFile(archive) as z:
        required = {'traces.jsonl.gz','pair_scores.json','summary.json','result_manifest.json'}
        entries = z.infolist()
        if (len(entries)!=4 or {p.filename for p in entries}!=required
            or sum(p.file_size for p in entries)>128*1024**2
            or any(p.is_dir() or ((p.external_attr>>16)&0o170000)==0o120000 for p in entries)):
            raise ValueError('Unexpected continuation archive')
        z.extractall(result)
    receipt = verify(package, result)
    old, new = rows(package/'baseline/traces.jsonl.gz'), rows(result/'traces.jsonl.gz')
    identities = [(r['qid'],r['configuration_id']) for r in old+new]
    if len(identities)!=len(set(identities)):raise ValueError('Continuation overlaps completed work')
    with gzip.open(output/'combined_traces.jsonl.gz','wt',encoding='utf8') as stream:
        for row in old+new:stream.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')
    original.save(output/'import_receipt.json', receipt | dict(archive_sha256=original.sha(archive),
        baseline_manifest_sha256=original.sha(package/'baseline/result_manifest.json'),
        combined_traces_sha256=original.sha(output/'combined_traces.jsonl.gz'),
        old_rows_unchanged=True, semantic_quality_certified=False))
    return receipt


def main():
    parser=argparse.ArgumentParser(__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('--bundle',type=Path,required=True);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p=sub.add_parser('import');p.add_argument('--package',type=Path,required=True);p.add_argument('--archive',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p=sub.add_parser('verify');p.add_argument('--package',type=Path,required=True);p.add_argument('--result',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='prepare':result=prepare(args.bundle,args.baseline,args.output)
    elif args.command=='import':result=import_result(args.package,args.archive,args.output)
    else:result=verify(args.package,args.result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
