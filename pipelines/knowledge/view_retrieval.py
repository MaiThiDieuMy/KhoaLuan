"""Frozen, common-view retrieval benchmark; no serving or canonical writes.

A-E search the same source-bound view fragments with the same default scope
mask; scores aggregate to their original view row. F is the actual saved default
ranking over those same view rows. Chunking research on original CC sections
remains a separate experiment. GPU embedding/reranking is explicit and never
silently moved to local CPU. Unknown relevance is not a negative judgment.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter,defaultdict
from copy import deepcopy
from datetime import datetime,timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import platform
import shutil
import sys
import time
from types import SimpleNamespace
from uuid import NAMESPACE_URL,uuid5
import zipfile

import numpy as np

from pipelines.knowledge.retrieval_experiment import load,save,sha,files,verify_files,safe_path

ROOT=Path(__file__).resolve().parents[2]
SCHEMA='common_canonical_view_retrieval_v1'
SEED=20261202
CODE=('pipelines/knowledge/view_retrieval.py','pipelines/knowledge/retrieval_experiment.py',
      'pipelines/knowledge/canonical_retrieval.py','pipelines/knowledge/research_scoring.py',
      'backend/app/services/unified_retrieval.py')
META=('crop_name','crop_id','growth_stage','age_basis','age_min_days','age_max_days',
      'production_system','cultivar','condition_group','care_group','unit','source_title')


def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()).hexdigest()
def read_gz(path):
    with gzip.open(path,'rt',encoding='utf8') as f:return json.load(f)
def write_gz(path,value):
    with gzip.open(path,'xt',encoding='utf8') as f:json.dump(value,f,ensure_ascii=False,allow_nan=False)


def row_text(row):
    return (row.get('value_text') or row.get('action') or '')+' '+str(row.get('variable') or row.get('practice_type') or '')


def request_for(query):
    return SimpleNamespace(question=query['question'],crop=query['crop_id'],crop_age_days=query.get('age_days'),
        age_basis=query.get('age_basis'),production_system='upland',production_goal='leaf',
        planting_method=None,variety=None,growth_stage=None,observed_true_leaves=None,observed_height_cm=None)


def eligible_rows(rows,query):
    """Same topic/scope functions as the actual default component, no new gate."""
    sys.path.insert(0,str(ROOT/'backend'))
    from app.services.agronomy.canonical_reference import topics,TOPIC_GROUPS,CARE_TOPICS,scope_rejection,check_request
    request=request_for(query);check_request(request);intents=topics(request.question)
    groups=set().union(*(TOPIC_GROUPS.get(i,set()) for i in intents))
    care=set().union(*(CARE_TOPICS.get(i,set()) for i in intents))
    if 'FERTILIZATION' in intents:care.add('fertilization')
    if 'PEST' in intents:care.add('pest_disease')
    return [r['view_row_id'] for r in rows if r['crop_id']==request.crop
        and (r.get('condition_group') or r.get('care_group')) in (groups if r['view']=='crop_growth_conditions' else care)
        and scope_rejection(r,request,intents) is None]


def fragment_rows(rows,tokenizer):
    from pipelines.knowledge.canonical_retrieval import token_windows
    nodes=[]
    for row in rows:
        text=row_text(row)
        metadata=' | '.join(f'{k}: {row[k]}' for k in META if row.get(k) is not None)
        spans=token_windows(metadata,tokenizer,96,0) if metadata else []
        used=metadata[spans[0][0]:spans[0][1]] if spans else ''
        windows=token_windows(text,tokenizer,384,32)
        if not windows or windows[0][0]!=0 or windows[-1][1]!=len(text) or any(a>windows[i-1][1] for i,(a,b) in enumerate(windows) if i):
            raise ValueError('View text not completely represented: '+row['view_row_id'])
        for number,(start,end) in enumerate(windows):
            raw=text[start:end]; contextual=used+'\n'+raw if used else raw
            lengths={mode:len(tokenizer.encode('passage: '+value,add_special_tokens=True,truncation=False))
                for mode,value in [('raw',raw),('contextual',contextual)]}
            if max(lengths.values())>512:raise ValueError('E5 input budget exceeded without truncation')
            nodes.append(dict(chunk_id='view-fragment-'+digest([row['view_row_id'],number,start,end,raw])[:24],
                view_row_id=row['view_row_id'],source_id=row['source_id'],source_version_id=row['source_version_id'],
                evidence_id=row['evidence_id'],crop_id=row['crop_id'],span_start=start,span_end=end,
                raw_text=raw,embedding_text=contextual,model_input_tokens=lengths,
                context_prefix_used=used,context_prefix_full=metadata,metadata_prefix_limited=used!=metadata))
    return nodes


def prepare(output,*,reference_bundle,runtime_F,pilot_packet):
    """Export regenerable research inputs from current canonical; no model calls."""
    from pipelines.knowledge.retrieval_experiment import verify_bundle,TOKENIZER_FILES
    from transformers import AutoTokenizer
    source_manifest,payload,_,e5=verify_bundle(reference_bundle)
    reference_bundle,runtime_F,pilot_packet,output=map(Path,(reference_bundle,runtime_F,pilot_packet,output))
    fm=load(runtime_F/'runtime_manifest.json');verify_files(runtime_F,fm['files'],exempt=('runtime_manifest.json',))
    for name,h in fm['inputs'].items():
        relative=name.removeprefix('/workspace/'); p=ROOT/relative
        if Path(relative).is_absolute() or sha(p)!=h:raise ValueError('Runtime F canonical input changed')
    for name,h in fm['source_code'].items():
        if name.startswith('backend/') and sha(ROOT/name)!=h:raise ValueError('Runtime F backend dependency changed')
    pm=load(pilot_packet/'artifact_manifest.json')
    if sha(pilot_packet/'retrieval_questions.jsonl')!=pm['files'].get('retrieval_questions.jsonl'):
        raise ValueError('Pilot questions changed')
    pilot={json.loads(line)['qid'] for line in (pilot_packet/'retrieval_questions.jsonl').read_text(encoding='utf8').splitlines() if line.strip()}
    sys.path.insert(0,str(ROOT/'backend'))
    from app.services.agronomy.canonical_reference import _load,_fingerprint
    corpus=ROOT/'data/agri_rag/canonical';views=ROOT/'reports/agricultural_canonical/crop_knowledge'
    tables,identity=_load(str(corpus),str(views),_fingerprint(corpus,views))
    rows=[{**row,'view':table} for table,values in tables.items() for row in values]
    if len({r['view_row_id'] for r in rows})!=len(rows):raise ValueError('Duplicate source view ID')
    fp=[json.loads(line) for line in (runtime_F/'runtime_predictions.jsonl').read_text(encoding='utf8').splitlines() if line.strip()]
    actual={r['qid']:r for r in fp}
    if set(actual)!={q['qid'] for q in payload['queries']}:raise ValueError('F and algorithm question cohorts differ')
    tokenizer_path=reference_bundle/'tokenizer'/e5['model_config']['revision']
    tokenizer=AutoTokenizer.from_pretrained(str(tokenizer_path),local_files_only=True,trust_remote_code=False)
    if not tokenizer.is_fast:raise ValueError('Exact offsets require pinned fast tokenizer')
    nodes=fragment_rows(rows,tokenizer);questions=[]
    for q in payload['queries']:
        q=deepcopy(q);q['effective_role']='development_pilot' if q['qid'] in pilot else 'legacy_exposed_other'
        q['eligible_view_ids']=sorted(eligible_rows(rows,q));q['runtime_F_view_ids']=actual[q['qid']]['ranked_view_ids']
        q['runtime_F_latency_ms']=actual[q['qid']]['latency_ms']
        if not set(q['runtime_F_view_ids'])<=set(q['eligible_view_ids']):raise ValueError('Actual F output not in common scope mask: '+q['qid'])
        if q['question']!=actual[q['qid']]['question']:raise ValueError('Actual F question differs')
        if len(tokenizer.encode('query: '+q['question'],add_special_tokens=True,truncation=False))>512:raise ValueError('Query too long')
        questions.append(q)
    output.mkdir(parents=True,exist_ok=False);bundle=output/'bundle';bundle.mkdir()
    write_gz(bundle/'input.json.gz',dict(schema=SCHEMA,canonical_manifest_sha256=identity,rows=rows,nodes=nodes,queries=questions))
    e5_proof=dict(model=e5['model_config']['model'],revision=e5['model_config']['revision'],files=e5['model_file_proofs'])
    save(bundle/'e5_model_proof.json',e5_proof)
    save(bundle/'bge_model_proof.json',load(reference_bundle/'reranker_model_proof.json'))
    for filename in TOKENIZER_FILES:
        target=bundle/'tokenizer'/e5_proof['revision']/filename;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(tokenizer_path/filename,target)
    for name in CODE:
        target=bundle/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
    save(bundle/'protocol.json',dict(seed=SEED,unit='source-bound canonical view row',algorithm_unit='shared exact-offset fragments; max score then parent-row ranking',
        fragment_tokens=384,overlap_tokens=32,metadata_prefix_tokens=96,e5_tokens=512,e5_dimensions=768,
        metadata_limiting='Declared prefix budget; full metadata and raw text retained. Raw text fully covered across fragments.',
        methods={'A':'BM25 raw fragments','B':'E5 raw fragments','C':'E5 contextual fragments','D':'A+C row-rank RRF','E':'D + pinned BGE raw-fragment pairs','F':'Actual saved default whole-view component, top 6'},
        candidate_k=20,context_k=6,rrf_constant=60,selection_role='development_pilot only; all other old questions exposed, not new heldout',
        primary_quality_depth=6,secondary_depth_10_scope='A-E only; actual default F returns at most 6. Do not invent F ranks 7-10.',
        quality_labels=None,quality_status='NOT_AVAILABLE_NO_INDEPENDENT_ROW_OR_EVIDENCE_QRELS',
        scope='A-E algorithm comparison; F whole-pipeline comparison at exact view-row IDs over the same canonical population and query scope masks.',
        latency='F was measured in original runtime environment; worker A-E latency is not a paired environment comparison.',
        source_authority='References only. No rights/publication/action approval or serving change implied.'))
    (bundle/'requirements_worker.txt').write_text('numpy==1.26.4\nqdrant-client==1.14.2\ntransformers==4.57.6\ntokenizers==0.22.2\nsafetensors==0.6.2\n',encoding='utf8')
    save(bundle/'manifest.json',dict(schema=SCHEMA,files=files(bundle),rows=len(rows),fragments=len(nodes),queries=len(questions),pilot_queries=len(pilot),
        source_manifests={str(p):sha(p) for p in (reference_bundle/'bundle_manifest.json',runtime_F/'runtime_manifest.json',pilot_packet/'artifact_manifest.json')},
        model_execution=False,training=False,serving_mutations=0,code_sha256={p:sha(ROOT/p) for p in CODE}))
    archive=output/'common_view_retrieval_input.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(bundle.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(bundle).as_posix())
    notebook(output)
    result=dict(status='PREPARED_NOT_EXECUTED_ON_KAGGLE',rows=len(rows),fragments=len(nodes),questions=len(questions),pilot_questions=len(pilot),
        raw_text_complete=True,actual_F_ranks_within_same_scope=True,archive_sha256=sha(archive),archive_bytes=archive.stat().st_size,
        bundle_manifest_sha256=sha(bundle/'manifest.json'),kaggle_executed=False)
    save(output/'package_receipt.json',result);return result


def verify_bundle(bundle):
    bundle=Path(bundle);manifest=load(bundle/'manifest.json')
    if manifest['schema']!=SCHEMA:raise ValueError('Unknown common-view schema')
    verify_files(bundle,manifest['files'],exempt=('manifest.json',))
    payload=read_gz(bundle/'input.json.gz');parent={r['view_row_id']:r for r in payload['rows']}
    if len(parent)!=len(payload['rows']):raise ValueError('Duplicate view row')
    covered=defaultdict(list);node_ids=set()
    for node in payload['nodes']:
        row=parent[node['view_row_id']]
        if node['chunk_id'] in node_ids:raise ValueError('Duplicate fragment identity')
        node_ids.add(node['chunk_id']);covered[node['view_row_id']].append((node['span_start'],node['span_end']))
        if row_text(row)[node['span_start']:node['span_end']]!=node['raw_text']:raise ValueError('Fragment span changed')
        if node['evidence_id']!=row['evidence_id'] or node['source_version_id']!=row['source_version_id']:raise ValueError('Fragment source changed')
        expected=node['context_prefix_used']+'\n'+node['raw_text'] if node['context_prefix_used'] else node['raw_text']
        if node['embedding_text']!=expected or not node['context_prefix_full'].startswith(node['context_prefix_used']):raise ValueError('Context prefix changed')
    if set(covered)!=set(parent):raise ValueError('View row missing from fragment population')
    for key,spans in covered.items():
        spans.sort()
        if spans[0][0]!=0 or spans[-1][1]!=len(row_text(parent[key])) or any(a>spans[i-1][1] for i,(a,b) in enumerate(spans) if i):
            raise ValueError('View text coverage incomplete')
    for q in payload['queries']:
        if not set(q['eligible_view_ids'])<=set(parent) or not set(q['runtime_F_view_ids'])<=set(q['eligible_view_ids']):raise ValueError('Unknown/out-of-scope F view row')
    return manifest,payload,load(bundle/'protocol.json')


def aggregate_rows(nodes,scores):
    """Max-fragment ranking with stable ties, preserving exact parent view IDs."""
    if len(nodes)!=len(scores):raise ValueError('Node/score cardinality mismatch')
    best={}
    for node,value in zip(nodes,scores):
        value=float(value)
        if not np.isfinite(value):raise ValueError('Nonfinite retrieval score')
        row=node['view_row_id'];previous=best.get(row)
        if previous is None or (-value,node['chunk_id'])<(-previous[0],previous[1]['chunk_id']):best[row]=(value,node)
    order=sorted(best,key=lambda key:(-best[key][0],key))
    return order,{key:best[key][1] for key in order}


def model_proof(snapshot,proof):
    snapshot=Path(snapshot)
    if snapshot.name!=proof['revision']:raise ValueError('Pinned model revision differs')
    for p in proof['files']:
        name=Path(p['relative_path'])
        if name.is_absolute() or '..' in name.parts:raise ValueError('Unsafe model proof path')
        target=snapshot/name
        if target.stat().st_size!=p['bytes'] or sha(target)!=p['sha256']:raise ValueError('Model file differs from pinned proof')


def encode_e5(snapshot,proof,texts):
    """Explicit CUDA inference only: masked mean pooling, float32 normalized 768D."""
    import torch
    from transformers import AutoTokenizer,AutoModel
    if not torch.cuda.is_available():raise ValueError('GPU required; no silent CPU bulk inference')
    model_proof(snapshot,proof);torch.manual_seed(SEED);np.random.seed(SEED)
    tokenizer=AutoTokenizer.from_pretrained(str(snapshot),local_files_only=True,trust_remote_code=False)
    model=AutoModel.from_pretrained(str(snapshot),local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float32).to('cuda:0').eval()
    bank=[];started=time.perf_counter()
    for start in range(0,len(texts),16):
        batch=texts[start:start+16]
        if any(len(tokenizer.encode(t,add_special_tokens=True,truncation=False))>512 for t in batch):raise ValueError('E5 budget exceeded; text not silently truncated')
        data=tokenizer(batch,padding=True,truncation=False,return_tensors='pt');data={k:v.to('cuda:0') for k,v in data.items()}
        with torch.inference_mode():
            hidden=model(**data).last_hidden_state;mask=data['attention_mask'].unsqueeze(-1)
            mean=(hidden*mask).sum(1)/mask.sum(1).clamp(min=1)
            bank.append(torch.nn.functional.normalize(mean,p=2,dim=1).float().cpu().numpy())
    result=np.concatenate(bank)
    if result.shape!=(len(texts),768) or not np.isfinite(result).all() or not np.allclose(np.linalg.norm(result,axis=1),1,atol=1e-5):
        raise ValueError('Invalid measured E5 vectors')
    elapsed=time.perf_counter()-started;del model;torch.cuda.empty_cache()
    return result,dict(encoder_seconds=elapsed,texts=len(texts),device='cuda:0',dtype='float32',pooling='masked_mean',dimensions=768,normalized=True)


def run(bundle,output,*,methods=('A','F'),cohort='pilot',execution_allowed=False,e5_snapshot=None,bge_snapshot=None):
    if not execution_allowed:raise RuntimeError('Explicit experiment execution required')
    if not methods or set(methods)-set('ABCDEF') or len(set(methods))!=len(methods):raise ValueError('Unknown/duplicate method')
    manifest,payload,protocol=verify_bundle(bundle);bundle,output=Path(bundle),Path(output)
    if any(sha(ROOT/p)!=manifest['code_sha256'][p] for p in CODE):raise ValueError('Execute the frozen bundled worker source')
    queries=[q for q in payload['queries'] if cohort=='legacy_all' or q['effective_role']=='development_pilot']
    if cohort not in {'pilot','legacy_all'} or not queries:raise ValueError('Unknown/empty cohort')
    gpu=bool(set(methods)&set('BCDE'))
    if gpu and not e5_snapshot:raise ValueError('Actual E5 snapshot required; no synthetic vectors')
    if 'E' in methods and not bge_snapshot:raise ValueError('Actual BGE snapshot required; no substitute ranker')
    from backend.app.services.unified_retrieval import BM25,rrf,BgeCrossEncoder
    output.mkdir(parents=True,exist_ok=False);started=datetime.now(timezone.utc).isoformat()
    nodes=payload['nodes'];by_id={r['chunk_id']:r for r in nodes};rows={r['view_row_id']:r for r in payload['rows']}
    encoder=None;client=None;reranker=None;query_vectors={};vector_receipt=None
    if gpu:
        texts=[*['passage: '+r['raw_text'] for r in nodes],*['passage: '+r['embedding_text'] for r in nodes],*['query: '+q['question'] for q in queries]]
        vectors,vector_receipt=encode_e5(e5_snapshot,load(bundle/'e5_model_proof.json'),texts)
        np.savez_compressed(output/'measured_e5_vectors.npz',vectors=vectors)
        from qdrant_client import QdrantClient,models
        client=QdrantClient(':memory:');collection='research_view_'+sha(bundle/'manifest.json')[:16]
        client.create_collection(collection,vectors_config={m:models.VectorParams(size=768,distance=models.Distance.COSINE) for m in ('raw','contextual')})
        point_ids={r['chunk_id']:str(uuid5(NAMESPACE_URL,collection+':'+r['chunk_id'])) for r in nodes}
        for start in range(0,len(nodes),128):
            client.upsert(collection,points=[models.PointStruct(id=point_ids[r['chunk_id']],vector={'raw':vectors[i].tolist(),'contextual':vectors[i+len(nodes)].tolist()},payload={'chunk_id':r['chunk_id']}) for i,r in enumerate(nodes[start:start+128],start)])
        query_vectors={q['qid']:vectors[2*len(nodes)+i] for i,q in enumerate(queries)}
    if 'E' in methods:
        proof=load(bundle/'bge_model_proof.json')
        reranker=BgeCrossEncoder.from_snapshot(bge_snapshot,revision=proof['revision'],file_proofs=proof['files'],execution_allowed=True,device='cuda:0',batch_size=2)
    executions=[]
    try:
        with (output/'rankings.jsonl').open('x',encoding='utf8') as stream:
            for q in queries:
                mask=set(q['eligible_view_ids']);eligible=[r for r in nodes if r['view_row_id'] in mask]
                timer=time.perf_counter();rankings={};representatives={}
                if set(methods)&set('ADE'):
                    rankings['A'],representatives['A']=aggregate_rows(eligible,BM25([r['raw_text'] for r in eligible]).score(q['question']))
                for method,mode in [('B','raw'),('C','contextual')]:
                    if method not in methods and not(method=='C' and set(methods)&set('DE')):continue
                    hits=[]
                    if eligible:
                        limit=min(len(eligible),20*max(Counter(r['view_row_id'] for r in eligible).values()))
                        result=client.query_points(collection_name=collection,query=query_vectors[q['qid']].tolist(),using=mode,
                            query_filter=models.Filter(must=[models.HasIdCondition(has_id=[point_ids[r['chunk_id']] for r in eligible])]),limit=limit,with_payload=True)
                        hits=[(by_id[h.payload['chunk_id']],h.score) for h in result.points]
                    rankings[method],best=aggregate_rows([r for r,_ in hits],[s for _,s in hits]);representatives[method]=best
                if set(methods)&set('DE'):rankings['D']=[rid for rid,_ in rrf([rankings['A'][:20],rankings['C'][:20]],constant=60)]
                error=None;reranked=[]
                if 'E' in methods:
                    candidates=[]
                    for rid in rankings['D'][:20]:
                        node=representatives['C'].get(rid) or representatives['A'][rid]
                        candidates.append({**node,'text':node['raw_text']})
                    try:
                        reranked=reranker(q['question'],candidates) if candidates else []
                        rankings['E']=[by_id[r['chunk_id']]['view_row_id'] for r in reranked]
                    except ValueError as exc:
                        if 'TOKEN_BUDGET' not in str(exc):raise
                        error=str(exc);rankings['E']=[]
                rankings['F']=q['runtime_F_view_ids']
                elapsed=(time.perf_counter()-timer)*1000
                for method in methods:
                    ranked=rankings[method][:20]
                    record=dict(qid=q['qid'],family_id=q['family_id'],crop_id=q['crop_id'],intent=q['intent'],method=method,
                        original_split=q['split'],effective_role=q['effective_role'],ranked_view_row_ids=ranked,
                        selected_context_view_row_ids=ranked[:6],ranked_evidence_ids=[rows[r]['evidence_id'] for r in ranked],
                        ranked_source_version_ids=[rows[r]['source_version_id'] for r in ranked],
                        status='EXCLUDED_RERANKER_PAIR_BUDGET' if method=='E' and error else 'EXECUTED',error=error if method=='E' else None,
                        reranker_outputs=reranked if method=='E' else None,
                        latency_ms=q['runtime_F_latency_ms'] if method=='F' else None,
                        algorithm_group_elapsed_ms=elapsed if method!='F' else None,
                        latency_scope='F original runtime' if method=='F' else 'Shared A-E group runtime; per-method latency not isolated',
                        independent_relevance=None,agronomic_accuracy=None)
                    stream.write(json.dumps(record,ensure_ascii=False)+'\n');stream.flush();executions.append(record)
    finally:
        if client:client.close()
    summary=dict(questions=len(queries),executions=len(executions),methods=list(methods),
        status_counts=dict(Counter(r['status'] for r in executions)),cohort=cohort,independent_labels=0,
        quality_metrics=None,source_unit='exact original view_row_id',e5_actual_execution=gpu,bge_actual_execution='E' in methods,
        encoder=vector_receipt,model_training=False,serving_mutations=0,
        environment='KAGGLE' if Path('/kaggle/working').is_dir() else 'LOCAL',python=sys.version,platform=platform.platform())
    metrics=[]
    indexed={q['qid']:q for q in queries}
    for method in methods:
        group=[r for r in executions if r['method']==method];overlap=[]
        for r in group:
            a=set(r['selected_context_view_row_ids']);b=set(indexed[r['qid']]['runtime_F_view_ids'])
            if a or b:overlap.append(len(a&b)/len(a|b))
        metrics.append(dict(method=method,queries=len(group),executed=sum(r['status']=='EXECUTED' for r in group),
            excluded=sum(r['status']!='EXECUTED' for r in group),with_context=sum(bool(r['selected_context_view_row_ids']) for r in group),
            selected_row_jaccard_with_F=float(np.mean(overlap)) if overlap else None,
            overlap_scope='Descriptive row-set agreement, not relevance or improvement',
            precision_at_1=None,precision_at_3=None,precision_at_5=None,recall_at_5=None,mrr=None,ndcg_at_5=None,
            quality_status='NOT_AVAILABLE_NO_INDEPENDENT_QRELS'))
    with (output/'metrics.csv').open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(metrics[0]));writer.writeheader();writer.writerows(metrics)
    save(output/'summary.json',summary)
    save(output/'result_manifest.json',dict(schema=SCHEMA,bundle_manifest_sha256=sha(bundle/'manifest.json'),files=files(output),
        started_at_utc=started,finished_at_utc=datetime.now(timezone.utc).isoformat(),seed=SEED,
        e5_proof_sha256=sha(bundle/'e5_model_proof.json'),bge_proof_sha256=sha(bundle/'bge_model_proof.json'),
        runtime_F_reexecuted=False,quality_labels=0))
    return summary


def verify_result(bundle,result):
    manifest,payload,protocol=verify_bundle(bundle);bundle,result=Path(bundle),Path(result)
    measured=load(result/'result_manifest.json')
    if measured['schema']!=SCHEMA or measured['bundle_manifest_sha256']!=sha(bundle/'manifest.json'):
        raise ValueError('Result belongs to another common-view population')
    verify_files(result,measured['files'],exempt=('result_manifest.json',))
    summary=load(result/'summary.json');records=[json.loads(s) for s in (result/'rankings.jsonl').read_text(encoding='utf8').splitlines() if s.strip()]
    questions={q['qid']:q for q in payload['queries'] if summary['cohort']=='legacy_all' or q['effective_role']=='development_pilot'}
    rows={r['view_row_id']:r for r in payload['rows']}; methods=summary['methods']
    keys={(r['qid'],r['method']) for r in records}
    if len(keys)!=len(records) or keys!={(q,m) for q in questions for m in methods}:raise ValueError('Result execution population differs')
    for record in records:
        q=questions[record['qid']];ranked=record['ranked_view_row_ids']
        if record['family_id']!=q['family_id'] or record['crop_id']!=q['crop_id'] or len(set(ranked))!=len(ranked):raise ValueError('Query identity/ranking duplicated')
        if not set(ranked)<=set(q['eligible_view_ids']):raise ValueError('Unknown or out-of-scope view returned')
        if record['selected_context_view_row_ids']!=ranked[:6]:raise ValueError('Context does not match ranking')
        if record['ranked_evidence_ids']!=[rows[r]['evidence_id'] for r in ranked] or record['ranked_source_version_ids']!=[rows[r]['source_version_id'] for r in ranked]:
            raise ValueError('Result evidence/source identity differs')
        if record['method']=='F' and ranked!=q['runtime_F_view_ids']:raise ValueError('Actual default ranking changed')
        if record['independent_relevance'] is not None or record['agronomic_accuracy'] is not None:raise ValueError('Worker cannot invent relevance labels')
    if summary['executions']!=len(records) or summary['questions']!=len(questions) or summary['independent_labels']!=0:
        raise ValueError('Summary population/label count differs')
    gpu=bool(set(methods)&set('BCDE'))
    if summary['e5_actual_execution']!=gpu or summary['bge_actual_execution']!=('E' in methods):raise ValueError('Model execution declaration differs from methods')
    if gpu:
        with np.load(result/'measured_e5_vectors.npz',allow_pickle=False) as data:
            vectors=data['vectors']
            if vectors.shape!=(2*len(payload['nodes'])+len(questions),768) or not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors,axis=1),1,atol=1e-5):
                raise ValueError('Measured encoder vector bank differs')
    return dict(verified=True,executions=len(records),rows=len(rows),independent_labels=0,semantic_accuracy=None,
        scope='Artifact/identity checks; not forensic proof of hardware execution or semantic correctness')


def import_result(bundle,archive,output):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    try:
        with zipfile.ZipFile(archive) as z:
            infos=z.infolist()
            if len({i.filename for i in infos})!=len(infos) or sum(i.file_size for i in infos)>128*1024**2:
                raise ValueError('Duplicate/oversized returned archive')
            for info in infos:
                safe_path(output,info.filename)
                if info.is_dir() or (info.external_attr>>16)&0o170000==0o120000:raise ValueError('Unexpected archive directory/link')
            for info in infos:
                target=safe_path(output,info.filename);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(info))
        result=verify_result(bundle,output)
        # The receipt is outside the sealed worker folder to keep its file set intact.
        save(output.with_name(output.name+'_import_receipt.json'),dict(**result,archive_sha256=sha(archive),worker_manifest_sha256=sha(output/'result_manifest.json')))
        return result
    except Exception:
        save(output.with_name(output.name+'_import_failure.json'),dict(status='NOT_ACCEPTED',archive_sha256=sha(archive)))
        raise


def evaluate_topic_fix(before_source, protocol_path, output):
    """Paired real reader replay; route contracts are not agronomic gold."""
    import importlib.util
    before_source,protocol_path,output=map(Path,(before_source,protocol_path,output))
    protocol=load(protocol_path);bundle=ROOT/protocol['frozen_bundle']
    if sha(before_source)!=protocol['baseline_sha256']:raise ValueError('Baseline revision changed')
    if sha(bundle/'manifest.json')!=protocol['frozen_bundle_manifest_sha256']:raise ValueError('Routing cohort changed')
    _,payload,_=verify_bundle(bundle)
    sys.path.insert(0,str(ROOT/'backend'))
    from app.services.agronomy import canonical_reference as after
    spec=importlib.util.spec_from_file_location('routing_before_'+sha(before_source)[:12],before_source)
    before=importlib.util.module_from_spec(spec);spec.loader.exec_module(before)
    corpus=ROOT/'data/agri_rag/canonical';views=ROOT/'reports/agricultural_canonical/crop_knowledge'
    tables,identity=after._load(str(corpus),str(views),after._fingerprint(corpus,views))
    frozen={r['view_row_id']:r for r in payload['rows']}
    live={r['view_row_id']:{**r,'view':name} for name,rows in tables.items() for r in rows}
    if digest(frozen)!=digest(live):raise ValueError('Canonical views differ from frozen evaluation population')
    repairs=set(protocol['repair_cases']);cases=[];raw=[]
    qs=[q for q in payload['queries'] if q['effective_role']=='development_pilot']
    if len(qs)!=60 or not repairs<={q['qid'] for q in qs}:raise ValueError('Routing evaluation case population differs')
    for q in qs:
        request=request_for(q);pair={}
        for arm,module in [('before',before),('after',after)]:
            packet=module.CanonicalReferenceRetriever(corpus,views).search(request,limit=6)
            sections=module.reference_sections(packet,request)
            valid,reason=module.validate_reference_sections(packet,sections)
            binding=all(r['view_row_id'] in frozen and all(r.get(k)==frozen[r['view_row_id']].get(k)
                for k in ('evidence_id','source_id','source_version_id','source_statement','fact_ids')) for r in packet['claims'])
            gate=packet['runtime_eligible'] is False and sections['steps']==[]
            if not valid or not binding or not gate:raise ValueError('Reference source/gate validation failed: '+q['qid']+':'+arm)
            groups=sorted({r.get('condition_group') or r.get('care_group') for r in packet['claims']})
            pair[arm]=dict(topics=packet['topics'],selected_ids=[r['view_row_id'] for r in packet['claims']],groups=groups,
                source_binding=binding,source_render_valid=valid,gate_preserved=gate,sections=sections)
            raw.append(dict(qid=q['qid'],family_id=q['family_id'],crop_id=q['crop_id'],question=q['question'],
                arm=arm,packet=packet,sections=sections,source_binding=binding,source_render_result=reason,gate_preserved=gate))
        cases.append(dict(qid=q['qid'],family_id=q['family_id'],crop_id=q['crop_id'],repair_case=q['qid'] in repairs,
            before_topics=pair['before']['topics'],after_topics=pair['after']['topics'],
            before_selected_ids=pair['before']['selected_ids'],after_selected_ids=pair['after']['selected_ids'],
            before_groups=pair['before']['groups'],after_groups=pair['after']['groups'],
            before_routing_pass=('PEST' in pair['before']['topics'] and 'CARE' not in pair['before']['topics']) if q['qid'] in repairs else None,
            after_routing_pass=('PEST' in pair['after']['topics'] and 'CARE' not in pair['after']['topics']) if q['qid'] in repairs else None,
            topics_changed=pair['before']['topics']!=pair['after']['topics'],
            ranking_changed=pair['before']['selected_ids']!=pair['after']['selected_ids'],
            answer_changed=pair['before']['sections']!=pair['after']['sections'],
            before_claims=len(pair['before']['selected_ids']),after_claims=len(pair['after']['selected_ids'])))
    design=[]
    for case in protocol['design_checks']:
        a=before.topics(case['question']);b=after.topics(case['question'])
        design.append({**case,'before_topics':a,'after_topics':b,'before_pass':('PEST' in a)==case['requires_pest'],
            'after_pass':('PEST' in b)==case['requires_pest'],'label_origin':'AUTHORED_TASK_CONTRACT_NOT_EXPERT_GOLD'})
    repair_rows=[r for r in cases if r['repair_case']];other=[r for r in cases if not r['repair_case']]
    summary=dict(questions=len(cases),actual_reader_executions=len(raw),repair_questions=len(repair_rows),
        repair_routing_before=sum(r['before_routing_pass'] for r in repair_rows),
        repair_routing_after=sum(r['after_routing_pass'] for r in repair_rows),unrelated_questions=len(other),
        unrelated_topic_changes=sum(r['topics_changed'] for r in other),unrelated_ranking_changes=sum(r['ranking_changed'] for r in other),
        unrelated_answer_changes=sum(r['answer_changed'] for r in other),
        design_checks=len(design),design_contract_before=sum(r['before_pass'] for r in design),
        design_contract_after=sum(r['after_pass'] for r in design),all_source_bindings_valid=True,
        all_reference_gates_preserved=True,repair_cases_with_context_after=sum(r['after_claims']>0 for r in repair_rows),
        independent_relevance_labels=0,semantic_accuracy=None,agronomic_accuracy=None,provider_calls=0,
        weather_inference=False,canonical_manifest_sha256=identity,serving_restarted=False,
        interpretation='Paired software routing/reference regression only; authored cases not certified unseen; more health references do not prove diagnosis or advice correctness')
    output.mkdir(parents=True,exist_ok=False)
    for name,values in [('paired_cases.json',cases),('authored_contract_checks.json',design),('summary.json',summary)]:save(output/name,values)
    with (output/'raw_reference_outputs.jsonl').open('x',encoding='utf8') as stream:
        for row in raw:stream.write(json.dumps(row,ensure_ascii=False)+'\n')
    with (output/'paired_cases.csv').open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(cases[0]));writer.writeheader();writer.writerows(cases)
    shutil.copyfile(before_source,output/'canonical_reference_before.py')
    shutil.copyfile(Path(after.__file__),output/'canonical_reference_after.py')
    shutil.copyfile(protocol_path,output/'protocol.json');shutil.copyfile(Path(__file__),output/'evaluator_source.py')
    import importlib.metadata
    save(output/'experiment_environment.json',dict(python=sys.version,platform=platform.platform(),
        packages={name:importlib.metadata.version(name) for name in ('numpy','pyarrow','pydantic','SQLAlchemy')},
        database='No SQL queries; DATABASE_URL=sqlite:// used only for formatter import-time engine construction',
        randomness='No stochastic model calls or random sampling; same deterministic BM25 and fixed corpus/views',
        forecast_clock='Not applicable: topic/reference-only evaluation, no weather requests',
        started_and_finished_scope='Single local read-only paired replay; per-query retrieval_seconds retained in raw packets, not a speed benchmark'))
    input_files=[before_source,protocol_path,bundle/'manifest.json',Path(after.__file__),Path(__file__),
        corpus/'corpus_manifest.json',views/'view_receipt.json',
        ROOT/'backend/app/services/unified_retrieval.py',ROOT/'backend/app/services/agronomy/presentation.py']
    save(output/'artifact_manifest.json',dict(inputs={str(p):sha(p) for p in input_files},files=files(output),independent_labels=0))
    return summary


def import_machine_review(pool, plan, output):
    """Bind explicit AI observations to exact pooled evidence; never human gold."""
    pool,plan,output=map(Path,(pool,plan,output))
    proposal=load(plan)
    if proposal['pool_sha256']!=sha(pool):raise ValueError('Review pool changed')
    if proposal['label_origin']!='AI_AGENT_REVIEW_NOT_INDEPENDENT':raise ValueError('Machine labels must remain explicit')
    records=[json.loads(line) for line in pool.read_text(encoding='utf8').splitlines() if line.strip()]
    by_id={r['annotation_id']:r for r in records}
    if len(by_id)!=len(records):raise ValueError('Duplicate pool identity')
    families=set(proposal['complete_families'])
    if not families or not families<={r['family_id'] for r in records}:raise ValueError('Unknown or empty review families')
    selected={key:r for key,r in by_id.items() if r['family_id'] in families}
    observations=proposal['reviews'];identities=[r['annotation_id'] for r in observations]
    if len(set(identities))!=len(identities) or set(identities)!=set(selected):
        raise ValueError('Review must cover every pooled candidate of the declared families exactly once')
    result=[]
    for review in observations:
        source=selected[review['annotation_id']]
        grade=review['machine_suggested_label']
        if grade is not None and (type(grade) is not int or grade not in range(4)):
            raise ValueError('Machine relevance grade must be 0-3 or unknown')
        quote=review['evidence_quote'];reason=review['annotation_reason']
        if not quote or quote not in source['evidence_text']:raise ValueError('Review quote absent from original evidence')
        if not isinstance(reason,str) or not reason.strip():raise ValueError('Missing review rationale')
        for key in ('crop_match','stage_match','cultivation_match'):
            if review[key] not in ('MATCH','MISMATCH','UNDETERMINED','NOT_APPLICABLE'):
                raise ValueError('Scope review must preserve unknown status')
        result.append(dict(annotation_id=source['annotation_id'],query_id=source['query_id'],family_id=source['family_id'],
            view_row_id=source['view_row_id'],evidence_id=source['evidence_id'],source_id=source['source_id'],
            source_version_id=source['source_version_id'],evidence_sha256=digest(source['evidence_text']),
            machine_suggested_label=grade,human_verified_label=None,adjudicated_label=None,
            evidence_quote=quote,annotation_reason=reason,issue=review['issue'],
            crop_match=review['crop_match'],stage_match=review['stage_match'],cultivation_match=review['cultivation_match'],
            annotation_status='AI_AGENT_REVIEW_NOT_INDEPENDENT',reviewer_id='codex_same_research_agent',
            source_claim_accuracy=None,local_agronomic_approval=False))
    output.mkdir(parents=True,exist_ok=False)
    with (output/'qrels_machine.csv').open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(result[0]));writer.writeheader();writer.writerows(result)
    with (output/'reviewed_evidence.jsonl').open('x',encoding='utf8') as stream:
        for row in result:stream.write(json.dumps(row,ensure_ascii=False)+'\n')
    coverage=[]
    for qid in sorted({r['query_id'] for r in records}):
        candidates=[r for r in records if r['query_id']==qid];reviewed=[r for r in result if r['query_id']==qid]
        coverage.append(dict(query_id=qid,family_id=candidates[0]['family_id'],candidate_pairs=len(candidates),
            machine_reviewed=len(reviewed),unreviewed=len(candidates)-len(reviewed),human_labels=0))
    save(output/'label_coverage.json',coverage)
    summary=dict(pool_pairs=len(records),reviewed_pairs=len(result),unreviewed_pairs=len(records)-len(result),
        complete_families=sorted(families),reviewed_questions=len({r['query_id'] for r in result}),
        grade_counts=dict(Counter(str(r['machine_suggested_label']) for r in result)),quote_checks=len(result),
        human_labels=0,adjudicated_labels=0,precision=None,recall=None,mrr=None,ndcg=None,
        status='PARTIAL_AI_REVIEW_NOT_INDEPENDENT_QUALITY_SCORE',serving_changes=0)
    save(output/'summary.json',summary)
    shutil.copyfile(plan,output/'review_plan.json');shutil.copyfile(Path(__file__),output/'evaluator_source.py')
    save(output/'artifact_manifest.json',dict(inputs={str(p):sha(p) for p in (pool,plan,Path(__file__))},files=files(output)))
    return summary


def machine_rank_metrics(ranked, grades, k):
    """AI-labelled pooled metrics; missing judgments never become negatives."""
    if type(k) is not int or k < 1:
        raise ValueError('Positive integer cutoff required')
    if len(ranked) != len(set(ranked)):
        raise ValueError('Duplicate ranked view identity')
    if any(type(g) is not int or not 0 <= g <= 3 for g in grades.values()):
        raise ValueError('Complete integer AI grades 0-3 required')
    top = ranked[:k]
    if any(v not in grades for v in top):
        raise ValueError('Unjudged ranked candidate; cannot score as negative')
    positive = sum(g >= 2 for g in grades.values())
    hits = [i for i, v in enumerate(top, 1) if grades[v] >= 2]
    gain = lambda g: 2 ** g - 1
    dcg = sum(gain(grades[v]) / math.log2(i + 1) for i, v in enumerate(top, 1))
    ideal = sum(gain(g) / math.log2(i + 1) for i, g in enumerate(sorted(grades.values(), reverse=True)[:k], 1))
    return dict(k=k, returned=len(top), pooled_candidates=len(grades), pooled_positives=positive,
        precision=len(hits) / k if grades else None,
        pool_recall=len(hits) / positive if positive else None,
        hit=int(bool(hits)) if positive else None,
        mrr_at_k=1 / hits[0] if hits else (0.0 if positive else None),
        pool_ndcg=dcg / ideal if ideal else None,
        exclusion='NO_REVIEWED_CANDIDATES' if not grades else 'NO_POOLED_GRADE_GE_2' if not positive else None)


def score_machine_review(bundle, result, pool, review, output):
    """Score frozen development rankings against explicit AI labels, never gold."""
    bundle, result, pool, review, output = map(Path, (bundle, result, pool, review, output))
    verify_result(bundle, result)
    manifest = load(review / 'artifact_manifest.json')
    verify_files(review, manifest['files'], exempt=('artifact_manifest.json',))
    proposal = load(review / 'review_plan.json')
    if proposal['pool_sha256'] != sha(pool) or proposal['label_origin'] != 'AI_AGENT_REVIEW_NOT_INDEPENDENT':
        raise ValueError('Exact AI pool provenance required')
    if proposal.get('binary_threshold_if_scored_later', 2) != 2:
        raise ValueError('Frozen positive threshold is grade >= 2')
    candidates = [json.loads(s) for s in pool.read_text(encoding='utf8').splitlines() if s.strip()]
    labels = [json.loads(s) for s in (review / 'reviewed_evidence.jsonl').read_text(encoding='utf8').splitlines() if s.strip()]
    payload = read_gz(bundle/'input.json.gz')
    frozen_rows = {r['view_row_id']:r for r in payload['rows']}
    frozen_queries = {r['qid']:r for r in payload['queries']}
    for row in candidates:
        parent, query = frozen_rows.get(row['view_row_id']), frozen_queries.get(row['query_id'])
        if (not parent or not query or row['view_row_id'] not in query['eligible_view_ids']
            or row['family_id'] != query['family_id']
            or any(row[key] != parent[key] for key in ('evidence_id','source_id','source_version_id'))):
            raise ValueError('Review pool differs from frozen source/query population')
    by_id = {r['annotation_id']: r for r in candidates}
    if len(by_id) != len(candidates) or len({r['annotation_id'] for r in labels}) != len(labels) or set(by_id) != {r['annotation_id'] for r in labels}:
        raise ValueError('Full pool must be reviewed exactly once before scoring')
    qrels = defaultdict(dict)
    for label in labels:
        source = by_id[label['annotation_id']]
        if (label['annotation_status'] != 'AI_AGENT_REVIEW_NOT_INDEPENDENT'
            or label['human_verified_label'] is not None or label['adjudicated_label'] is not None):
            raise ValueError('AI review must not masquerade as independent gold')
        if (label['evidence_sha256'] != digest(source['evidence_text'])
            or label['evidence_quote'] not in source['evidence_text']
            or any(label[key] != source[key] for key in ('query_id','view_row_id','evidence_id','source_id','source_version_id'))):
            raise ValueError('AI label evidence identity changed')
        qid, vid = source['query_id'], source['view_row_id']
        if vid in qrels[qid]:
            raise ValueError('Duplicate query/view relevance unit')
        qrels[qid][vid] = label['machine_suggested_label']
    rankings = [json.loads(s) for s in (result / 'rankings.jsonl').read_text(encoding='utf8').splitlines() if s.strip()]
    queries = {r['qid'] for r in rankings}
    if not set(qrels) <= queries:
        raise ValueError('Pool questions absent from frozen rankings')
    measurements = []
    for row in rankings:
        for k in (1, 3, 6):
            measured = machine_rank_metrics(row['ranked_view_row_ids'], qrels.get(row['qid'], {}), k)
            measurements.append(dict(query_id=row['qid'], family_id=row['family_id'], method=row['method'],
                label_origin='AI_AGENT_REVIEW_NOT_INDEPENDENT', **measured))
    metrics = ('precision','pool_recall','hit','mrr_at_k','pool_ndcg')
    aggregates, paired = [], []
    methods = sorted({r['method'] for r in measurements})
    for method in methods:
        for k in (1, 3, 6):
            group = [r for r in measurements if r['method'] == method and r['k'] == k]
            for name in metrics:
                valid = [r[name] for r in group if r[name] is not None]
                aggregates.append(dict(method=method, k=k, metric=name, value=sum(valid)/len(valid) if valid else None,
                    included_questions=len(valid), excluded_questions=len(group)-len(valid), direction='higher',
                    label_origin='AI_AGENT_REVIEW_NOT_INDEPENDENT'))
    lookup = {(r['method'],r['k'],r['query_id']):r for r in measurements}
    for baseline, candidate in (('A','B'),('B','C'),('C','D'),('D','E'),('F','E')):
        if not {baseline,candidate} <= set(methods):
            continue
        for k in (1, 3, 6):
            for name in metrics:
                differences = []
                for qid in sorted(queries):
                    a, b = lookup[(baseline,k,qid)][name], lookup[(candidate,k,qid)][name]
                    if a is not None and b is not None:
                        differences.append(b-a)
                paired.append(dict(baseline=baseline, candidate=candidate, k=k, metric=name,
                    paired_questions=len(differences), excluded_questions=len(queries)-len(differences),
                    mean_difference=sum(differences)/len(differences) if differences else None,
                    improved=sum(d>1e-12 for d in differences), tied=sum(abs(d)<=1e-12 for d in differences),
                    regressed=sum(d < -1e-12 for d in differences), independent_accuracy=False))
    output.mkdir(parents=True,exist_ok=False)
    for name, records in (('per_query_metrics.csv',measurements),('aggregate_metrics.csv',aggregates),('paired_comparisons.csv',paired)):
        with (output/name).open('x',encoding='utf-8-sig',newline='') as stream:
            fields=list(records[0]) if records else ['baseline','candidate','k','metric','paired_questions','excluded_questions','mean_difference','improved','tied','regressed','independent_accuracy']
            writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(records)
    exclusions = [r for r in measurements if r['method']==methods[0] and r['k']==6 and r['exclusion']]
    save(output/'exclusions.json',exclusions)
    summary = dict(status='COMPLETE_AI_LABELLED_DEVELOPMENT_RETRIEVAL_MEASUREMENT',questions=len(queries),
        ranked_executions=len(rankings),reviewed_pairs=len(labels),methods=methods,cutoffs=[1,3,6],positive_grade_threshold=2,
        independent_labels=0,independent_accuracy=None,production_promotion=False,provider_calls=0,
        questions_with_pooled_positive=sum(any(g>=2 for g in rows.values()) for rows in qrels.values()),
        metric_directions='higher',unit='query/view row; repeated evidence across rows is not independent evidence',
        limitations=['Same research agent labels exposed development questions; no expert or held-out correctness claim.',
            'Pool recall/nDCG denominators cover pooled candidates only, not all corpus relevance.',
            'No-positive queries are excluded from binary recall/hit/MRR; empty unreviewed pools are not scored.',
            'Precision uses fixed k, including vacant ranks. F has at most six ranks; no invented tail.',
            'These are pre-routing-fix frozen rankings. No new GPU run or chunking comparison is implied.',
            'Relevance assesses support from supplied evidence; not truth of agronomic claims or answerability/refusal accuracy.'])
    save(output/'summary.json',summary)
    shutil.copyfile(Path(__file__),output/'evaluator_source.py')
    save(output/'artifact_manifest.json',dict(inputs={str(p):sha(p) for p in
        (bundle/'manifest.json',result/'result_manifest.json',pool,review/'artifact_manifest.json',Path(__file__))},files=files(output)))
    return summary


def bootstrap_input(input_root, root, expected_manifest_sha256, expanded_gzip=None):
    """Stage an exact frozen bundle from a ZIP or Kaggle-expanded dataset."""
    import gzip
    import hashlib
    import io
    import json
    from pathlib import Path
    import shutil
    import zipfile

    input_root,root=Path(input_root),Path(root)
    def checksum(path):return hashlib.sha256(path.read_bytes()).hexdigest()
    def child(base,name):
        if not name or '\\' in name or ':' in name or Path(name).is_absolute():
            raise ValueError('Unsafe bundle path: '+name)
        p=base/name
        if not p.resolve().is_relative_to(base.resolve()):raise ValueError('Bundle path escapes root')
        return p
    def validate(base):
        manifest=base/'manifest.json'
        if checksum(manifest)!=expected_manifest_sha256:raise ValueError('Different frozen bundle manifest')
        proof=json.loads(manifest.read_text(encoding='utf8'))
        if proof['schema']!='common_canonical_view_retrieval_v1':raise ValueError('Different bundle schema')
        for name,expected in proof['files'].items():
            if checksum(child(base,name))!=expected:raise ValueError('Bundle file checksum differs: '+name)
        return proof
    if root.exists():
        validate(root)
        return root
    expanded=[]
    for manifest in input_root.rglob('manifest.json'):
        if checksum(manifest)==expected_manifest_sha256:expanded.append(manifest.parent)
    archives=sorted(input_root.rglob('common_view_retrieval_input.zip'))
    if len(expanded)>1 or (not expanded and len(archives)>1):
        raise ValueError('Multiple benchmark inputs attached; keep one matching dataset')
    if not expanded and not archives:
        raise FileNotFoundError('No benchmark ZIP or matching expanded manifest found under '+str(input_root))
    # A failed copy/extract may leave a directory; rerunning validates it and never
    # silently reuses partial or altered research inputs.
    root.mkdir(parents=True,exist_ok=False)
    if expanded:
        source=expanded[0];proof=json.loads((source/'manifest.json').read_text(encoding='utf8'))
        shutil.copyfile(source/'manifest.json',root/'manifest.json')
        for name,expected in proof['files'].items():
            src=child(source,name);target=child(root,name);target.parent.mkdir(parents=True,exist_ok=True)
            if src.is_file():shutil.copyfile(src,target)
            elif expanded_gzip and name==expanded_gzip['relative_path']:
                # Kaggle may expand a nested .gz too. Restore only when both the
                # decompressed bytes AND reconstructed original gzip match.
                raw=child(source,name.removesuffix('.gz')).read_bytes()
                if hashlib.sha256(raw).hexdigest()!=expanded_gzip['uncompressed_sha256']:
                    raise ValueError('Expanded input content changed')
                buf=io.BytesIO()
                with gzip.GzipFile(filename=expanded_gzip['filename'],mode='wb',fileobj=buf,
                                   compresslevel=9,mtime=expanded_gzip['mtime']) as stream:
                    stream.write(raw)
                    stream.flush()  # Match the original gzip text writer's close/flush.
                restored=buf.getvalue()
                if hashlib.sha256(restored).hexdigest()!=expected:
                    raise ValueError('Cannot restore exact original gzip; attach the original ZIP with compression disabled')
                target.write_bytes(restored)
            else:raise FileNotFoundError('Missing frozen input file: '+name)
    else:
        with zipfile.ZipFile(archives[0]) as archive:
            entries=archive.infolist()
            if len(entries)!=len({e.filename for e in entries}):raise ValueError('Duplicate archive path')
            if sum(e.file_size for e in entries)>=128*1024**2:raise ValueError('Benchmark archive too large')
            for entry in entries:
                child(root,entry.filename)
                if entry.is_dir() or ((entry.external_attr>>16)&0o170000)==0o120000:
                    raise ValueError('Unexpected directory or symlink in archive')
            archive.extractall(root)
    validate(root)
    return root


def worker_environment_requirements(root, output, python_version=None):
    """Adapt the legacy NumPy pin outside the immutable research bundle."""
    import hashlib
    import json
    from pathlib import Path
    import sys
    root,output=Path(root),Path(output)
    version=tuple(python_version or sys.version_info[:2])[:2]
    if version<(3,10) or version>=(3,14):
        raise RuntimeError('This worker environment supports Python 3.10 through 3.13')
    original=(root/'requirements_worker.txt').read_text(encoding='utf8')
    lines=original.splitlines(keepends=True)
    legacy=[i for i,line in enumerate(lines) if line.strip()=='numpy==1.26.4']
    numpy_version='2.2.6' if version>=(3,13) else '1.26.4'
    if version>=(3,13):
        if len(legacy)!=1:raise ValueError('Unexpected worker NumPy pin; review this new environment explicitly')
        lines[legacy[0]]='numpy==2.2.6\n'
    output.mkdir(parents=True,exist_ok=True)
    requirements=output/'requirements_worker_runtime.txt'
    requirements.write_text(''.join(lines),encoding='utf8')
    proof=dict(python_major_minor=list(version),requested_numpy=numpy_version,
        original_requirements_sha256=hashlib.sha256((root/'requirements_worker.txt').read_bytes()).hexdigest(),
        runtime_requirements_sha256=hashlib.sha256(requirements.read_bytes()).hexdigest(),
        reason='qdrant-client 1.14.2 requires numpy>=2.1.0 on Python 3.13; NumPy 1.26.4 has no CPython 3.13 wheel',
        frozen_bundle_modified=False,installed_versions=None)
    (output/'setup_environment.json').write_text(json.dumps(proof,indent=2)+'\n',encoding='utf8')
    return requirements


def run_worker_process(code, root, environment_dir, name):
    """Use a fresh interpreter, retaining complete diagnostics on failure."""
    import os
    from pathlib import Path
    import subprocess
    import sys
    root,environment_dir=Path(root),Path(environment_dir)
    env=dict(os.environ,USE_TORCH='1',USE_TF='0',USE_FLAX='0',PYTHONUNBUFFERED='1')
    log=environment_dir/(name+'.log')
    print('Starting '+name+' in a fresh Python process. Log: '+str(log),flush=True)
    with log.open('x',encoding='utf8') as stream:
        result=subprocess.run([sys.executable,'-u','-c',code],cwd=str(root),env=env,
            stdout=stream,stderr=subprocess.STDOUT,text=True)
    tail=log.read_text(encoding='utf8',errors='replace')[-12000:]
    print(tail,flush=True)
    if result.returncode:
        raise RuntimeError(name+' failed before completion; full traceback retained at '+str(log))
    return log


def worker_import_probe(root, environment_dir):
    """Check real text-model imports in the fresh GPU process, before encoding."""
    import importlib.metadata
    import json
    import os
    from pathlib import Path
    import sys
    import torch
    import transformers
    from transformers.generation import GenerationMixin
    from transformers import AutoTokenizer,AutoModel,AutoModelForSequenceClassification
    from transformers.models.xlm_roberta.modeling_xlm_roberta import XLMRobertaModel,XLMRobertaForSequenceClassification
    from qdrant_client import QdrantClient
    if not torch.cuda.is_available():raise RuntimeError('Enable Kaggle GPU before the benchmark')
    environment_dir=Path(environment_dir)
    proof=json.loads((environment_dir/'setup_environment.json').read_text())
    proof.update(python=sys.version,transformers_file=transformers.__file__,imports_verified=True,
        cuda_available=True,cuda_device=torch.cuda.get_device_name(0),
        framework_flags={name:os.environ.get(name) for name in ('USE_TORCH','USE_TF','USE_FLAX')},
        installed_versions={name:importlib.metadata.version(name) for name in
            ('numpy','qdrant-client','transformers','tokenizers','safetensors','torch')})
    if proof['installed_versions']['numpy']!=proof['requested_numpy']:
        raise RuntimeError('Installed NumPy differs from the declared runtime plan')
    for name,version in [('transformers','4.57.6'),('tokenizers','0.22.2'),('safetensors','0.6.2'),('qdrant-client','1.14.2')]:
        if proof['installed_versions'][name]!=version:raise RuntimeError('Installed '+name+' differs from frozen pin')
    (environment_dir/'worker_environment.json').write_text(json.dumps(proof,indent=2),encoding='utf8')
    print(json.dumps(proof,indent=2))


def notebook(output,*,bundle=None):
    import gzip
    import inspect
    bundle=Path(bundle) if bundle is not None else Path(output)/'bundle'
    compressed=bundle/'input.json.gz';raw=compressed.read_bytes()
    if raw[:4]!=b'\x1f\x8b\x08\x08':raise ValueError('Unsupported input gzip header')
    end=raw.index(b'\x00',10)
    expanded_gzip=dict(relative_path='input.json.gz',uncompressed_sha256=hashlib.sha256(gzip.decompress(raw)).hexdigest(),
        mtime=int.from_bytes(raw[4:8],'little'),filename=raw[10:end].decode('latin1'))
    bootstrap=("from pathlib import Path\nimport os, subprocess, sys\nfrom datetime import datetime, timezone\n"+inspect.getsource(bootstrap_input)+'\n'+
        inspect.getsource(worker_environment_requirements)+'\n'+
        "root=bootstrap_input(Path('/kaggle/input'), Path('/kaggle/working/common_view_bundle'), "+
        repr(sha(bundle/'manifest.json'))+", "+repr(expanded_gzip)+")\n"+
        "os.chdir(root)\nrun_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')\n"+
        "environment_dir=root.parent/('common_view_environment_'+run_id)\n"+
        "runtime_requirements=worker_environment_requirements(root,environment_dir)\n"+
        "subprocess.run([sys.executable,'-m','pip','install','--only-binary=:all:','-r',str(runtime_requirements)],check=True)\n")
    probe=inspect.getsource(run_worker_process)+'\n'
    probe+="probe_code="+repr(inspect.getsource(worker_import_probe)+'\n')+"\n"
    probe+="probe_code+='worker_import_probe('+repr(str(root))+', '+repr(str(environment_dir))+')\\n'\n"
    probe+="run_worker_process(probe_code,root,environment_dir,'import_probe')\n"
    worker="""from pathlib import Path
import gc, json
import numpy as np
import torch
from huggingface_hub import snapshot_download
from pipelines.knowledge.view_retrieval import verify_bundle, run, encode_e5
from backend.app.services.unified_retrieval import BgeCrossEncoder
manifest,payload,protocol=verify_bundle(Path('.'))
models={}
for label,file in [('e5','e5_model_proof.json'),('bge','bge_model_proof.json')]:
    p=json.loads(Path(file).read_text())
    models[label]=Path(snapshot_download(p['model'],revision=p['revision'],allow_patterns=[r['relative_path'] for r in p['files']],cache_dir='/kaggle/working/model_cache'))
print('Checking one E5 vector and one BGE score before full encoding',flush=True)
vectors,receipt=encode_e5(models['e5'],json.loads(Path('e5_model_proof.json').read_text()),['query: crop'])
proof=json.loads(Path('bge_model_proof.json').read_text())
reranker=BgeCrossEncoder.from_snapshot(models['bge'],revision=proof['revision'],file_proofs=proof['files'],execution_allowed=True,device='cuda:0',batch_size=1)
scores=reranker.score_pairs([('crop','crop')])
assert len(scores)==1 and np.isfinite(scores).all()
smoke=dict(e5_shape=list(vectors.shape),e5_vector_unit_norm=bool(np.allclose(np.linalg.norm(vectors,axis=1),1,atol=1e-5)),bge_finite_score=True,scope='Software GPU smoke check; no relevance or agronomic label')
(environment_dir/'gpu_smoke.json').write_text(json.dumps(smoke,indent=2))
del reranker,vectors
gc.collect();torch.cuda.empty_cache()
print('GPU smoke passed; starting the unchanged 60-question benchmark',flush=True)
result=run(Path('.'),result_dir,methods=tuple('ABCDEF'),cohort='pilot',execution_allowed=True,e5_snapshot=models['e5'],bge_snapshot=models['bge'])
print(json.dumps(result),flush=True)
"""
    execution="result_dir=root.parent/('common_view_results_'+run_id)\n"
    execution+="worker_code='from pathlib import Path\\nenvironment_dir=Path('+repr(str(environment_dir))+')\\nresult_dir=Path('+repr(str(result_dir))+')\\n'+"+repr(worker)+"\n"
    execution+="run_worker_process(worker_code,root,environment_dir,'gpu_benchmark')\n"
    export="""import hashlib, shutil
proof=json.loads((result_dir/'result_manifest.json').read_text())
for source in sorted(environment_dir.iterdir()):
    if source.is_file():
        target=result_dir/('worker_'+source.name)
        shutil.copyfile(source,target)
        proof['files'][target.name]=hashlib.sha256(target.read_bytes()).hexdigest()
(result_dir/'result_manifest.json').write_text(json.dumps(proof,indent=2))
archive=result_dir.with_suffix('.zip')
with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
    for p in sorted(result_dir.rglob('*')):
        if p.is_file():z.write(p,p.relative_to(result_dir).as_posix())
from IPython.display import display, FileLink
display(FileLink(str(archive)))
"""
    def cell(kind,text):return dict(cell_type=kind,id=digest([kind,text])[:12],metadata={},source=text.splitlines(keepends=True),**({'outputs':[],'execution_count':None} if kind=='code' else {}))
    cells=[cell('markdown','# Common canonical-view retrieval benchmark\n\nAttach the prepared ZIP privately; a Kaggle-expanded dataset is also accepted. Setup checks the exact frozen manifest and every input file. Enable GPU and Internet for actual E5/BGE inference and pinned model downloads. This is an offline research snapshot of the current canonical views, not a second serving corpus. No training, publication or agronomic gold is created.\n'),
        cell('code',bootstrap+'\nimport json, zipfile\n'),
        cell('code',probe),cell('code',execution),cell('code',export)]
    save(Path(output)/'common_view_kaggle.ipynb',dict(nbformat=4,nbformat_minor=5,cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'}}))


def score_primary_release(run,reviews,pool,output):
    """Same60, reused544 + explicit new AI grades; recompute both controls."""
    from pipelines.development_evaluation import sealed,seal_output
    from app.services.agronomy.reference_rag import digest as view_digest
    run,reviews,pool,output=map(Path,(run,reviews,pool,output))
    if output.exists():raise ValueError('Use new immutable quality output')
    summary=load(sealed(run,'manifest.json','summary.json'))
    if summary['label_pairs_verified']!=544 or summary['label_pairs_rejected']:raise ValueError('Original labels not verified')
    binding=load(run/'binding.json')
    for path,h in binding['inputs'].items():
        if sha(ROOT/path)!=h:raise ValueError('Frozen input changed')
    old_labels=ROOT/'reports/research_completion/20261202_common_view_machine_review03/qrels_machine.csv'
    old_rankings=ROOT/'reports/research_completion/20261202_common_view_kaggle_import01/rankings.jsonl'
    with old_labels.open(encoding='utf8',newline='') as f:
        grades={(r['query_id'],r['view_row_id']):int(r['machine_suggested_label']) for r in csv.DictReader(f)}
    if len(grades)!=544:raise ValueError('Original544label pool required')
    candidates={(r['qid'],r['view']['view_row_id']):r for r in [json.loads(s) for s in pool.read_text(encoding='utf8').splitlines()]}
    judged=[json.loads(s) for s in reviews.read_text(encoding='utf8').splitlines()]
    if len(judged)!=len(candidates):raise ValueError('New judgments incomplete')
    used=set()
    for r in judged:
        key=(r['qid'],r['view_row_id']);candidate=candidates[key];v=candidate['view']
        if key in used or key in grades:raise ValueError('Duplicate or changed prior label')
        if r['pool_sha256']!=sha(pool) or r['view_sha256']!=view_digest(v):raise ValueError('New source binding changed')
        if r['label_origin']!='AI_AGENT_REVIEW_NOT_INDEPENDENT' or not r.get('reason') or type(r['grade']) is not int or not 0<=r['grade']<=3:
            raise ValueError('Explicit AI review required')
        value=v[r['anchor_field']]
        if r['anchor_field'].endswith('_json'):value=json.dumps(json.loads(value),ensure_ascii=False)
        if not r['quote'] or r['quote'] not in value:raise ValueError('New relevance anchor not literal')
        grades[key]=r['grade'];used.add(key)
    prior=[json.loads(s) for s in old_rankings.read_text(encoding='utf8').splitlines()];pilot={r['qid'] for r in prior}
    current={qid:load(sealed(run,'manifest.json','cases/'+qid+'.json')) for qid in pilot}
    records=[]
    def score(qid,variant,ranked):
        cohort={vid:g for (q,vid),g in grades.items() if q==qid}
        for k in (1,3,6):records.append(dict(qid=qid,variant=variant,**machine_rank_metrics(ranked,cohort,k)))
    for qid,r in current.items():
        score(qid,'current_canonical',r.get('canonical_ids',[]))
        score(qid,'primary_RRF_before_BGE',r.get('trace',{}).get('rrf_ids',[]))
        score(qid,'primary_BGE',r['ranked_ids'])
    for r in prior:score(r['qid'],'historical_'+r['method'],r['ranked_view_row_ids'])
    output.mkdir(parents=True)
    columns=['qid','variant','k','returned','pooled_candidates','pooled_positives','precision','pool_recall','hit','mrr_at_k','pool_ndcg','exclusion']
    with (output/'per_query.csv').open('x',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(sorted(records,key=lambda r:(r['variant'],r['k'],r['qid'])))
    aggregates=[]
    for variant in sorted({r['variant'] for r in records}):
        for k in (1,3,6):
            selected=[r for r in records if r['variant']==variant and r['k']==k]
            for metric in ('precision','pool_recall','hit','mrr_at_k','pool_ndcg'):
                values=[r[metric] for r in selected if r[metric] is not None]
                aggregates.append(dict(variant=variant,k=k,metric=metric,value=sum(values)/len(values) if values else None,
                    included=len(values),excluded=len(selected)-len(values),label_origin='AI_AGENT_REVIEW_NOT_INDEPENDENT',pool='EXPANDED578PAIRS_SAME60QUERIES'))
    with (output/'metrics.csv').open('x',encoding='utf8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(aggregates[0]));writer.writeheader();writer.writerows(aggregates)
    result=dict(queries=len(pilot),prior_labels=544,new_explicit_ai_labels=len(judged),total_labels=len(grades),
        all_ranked_top6_judged=True,expert_gold=False,serving_changed=False,
        scope='Same exposed60development questions; all variants recomputed on identical expanded pool. Not independent/expert accuracy.',
        warning='Historical544pair metrics have different pooled denominators; use recomputed controls, not old0.68 numbers.')
    save(output/'summary.json',result)
    seal_output(output,{str(run/'manifest.json'):sha(run/'manifest.json'),str(reviews):sha(reviews),str(pool):sha(pool),str(Path(__file__)):sha(Path(__file__))})
    return result


def main():
    p=argparse.ArgumentParser(__doc__);sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('score-primary-release');a.add_argument('--run',type=Path,required=True);a.add_argument('--reviews',type=Path,required=True);a.add_argument('--pool',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('prepare');a.add_argument('--reference-bundle',type=Path,required=True);a.add_argument('--runtime-F',dest='runtime_F',type=Path,required=True);a.add_argument('--pilot-packet',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('verify');a.add_argument('--bundle',type=Path,required=True)
    a.add_argument('--result',type=Path)
    a=sub.add_parser('import');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--archive',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('import-machine-review');a.add_argument('--pool',type=Path,required=True);a.add_argument('--plan',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('score-machine-review');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--result',type=Path,required=True);a.add_argument('--pool',type=Path,required=True);a.add_argument('--review',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('evaluate-topic-fix');a.add_argument('--before-source',type=Path,required=True);a.add_argument('--protocol',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    a=sub.add_parser('run');a.add_argument('--bundle',type=Path,required=True);a.add_argument('--output',type=Path,required=True);a.add_argument('--methods',default='AF');a.add_argument('--cohort',choices=('pilot','legacy_all'),default='pilot');a.add_argument('--allow-execution',action='store_true');a.add_argument('--e5-snapshot',type=Path);a.add_argument('--bge-snapshot',type=Path)
    args=p.parse_args()
    if args.command=='score-primary-release':result=score_primary_release(args.run,args.reviews,args.pool,args.output)
    elif args.command=='prepare':result=prepare(args.output,reference_bundle=args.reference_bundle,runtime_F=args.runtime_F,pilot_packet=args.pilot_packet)
    elif args.command=='verify':result=verify_result(args.bundle,args.result) if args.result else dict(verified=bool(verify_bundle(args.bundle)))
    elif args.command=='import':result=import_result(args.bundle,args.archive,args.output)
    elif args.command=='import-machine-review':result=import_machine_review(args.pool,args.plan,args.output)
    elif args.command=='score-machine-review':result=score_machine_review(args.bundle,args.result,args.pool,args.review,args.output)
    elif args.command=='evaluate-topic-fix':result=evaluate_topic_fix(args.before_source,args.protocol,args.output)
    else:result=run(args.bundle,args.output,methods=tuple(args.methods),cohort=args.cohort,execution_allowed=args.allow_execution,e5_snapshot=args.e5_snapshot,bge_snapshot=args.bge_snapshot)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
