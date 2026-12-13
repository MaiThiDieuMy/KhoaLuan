"""Reproducible retrieval experiments on the one unpublished canonical corpus.

Prepare/finalize run on the Parquet-capable host; worker runs in an isolated
CPU container with the existing E5 cache mounted read-only. Gzip interchange is
temporary transport, not a second canonical dataset. No production writes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import time
import unicodedata

MODEL='intfloat/multilingual-e5-base'
REVISION='d128750597153bb5987e10b1c3493a34e5a4502a'
TOKEN_LIMIT=512
SEED=20261126
CHUNKING_VERSION='canonical-recursive-v2'
CROP_NAMES={'cai_xanh':'cải xanh Brassica juncea mustard',
    'ngo':'ngò rau mùi Coriandrum sativum coriander cilantro',
    'cai_cuc':'cải cúc tần ô Glebionis coronaria Chrysanthemum coronarium garland chrysanthemum',
    'rau_muong':'rau muống Ipomoea aquatica water spinach',
    'xa_lach':'xà lách Lactuca sativa lettuce'}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def file_sha256(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''): result.update(block)
    return result.hexdigest()


def verify_worker_artifacts(out,result):
    expected={'worker_input.json.gz','worker_chunks.json.gz','worker_query_keys.json','embedding_cache.npz'}
    proofs=result.get('artifact_checksums',{})
    if set(proofs)!=expected: raise ValueError('Incomplete worker artifact proofs')
    for name in sorted(expected):
        if file_sha256(out/name)!=proofs[name]: raise ValueError('Worker artifact checksum mismatch: '+name)


def write_json(path,value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf-8')


def read_gz(path):
    with gzip.open(path,'rt',encoding='utf-8') as stream: return json.load(stream)


def write_gz(path,value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with gzip.open(path,'wt',encoding='utf-8',compresslevel=6) as stream: json.dump(value,stream,ensure_ascii=False)


def prepare(corpus,out):
    import pyarrow.parquet as pq
    from pipelines.knowledge.canonical_corpus import sha
    manifest=json.loads((corpus/'corpus_manifest.json').read_text(encoding='utf-8'))
    if manifest['status']!='UNPUBLISHED_RESEARCH_CANONICAL': raise ValueError('Research corpus required')
    load=lambda name:pq.read_table(corpus/(name+'.parquet')).to_pylist()
    sources={r['source_id']:r for r in load('sources')}
    all_sections=load('sections')
    sections=[r for r in all_sections if r['retrieval_eligible'] and r['rights_status']=='VERIFIED_CC_BY_4_0'
              and r['review_status']=='REVIEWED' and r['relevance']=='RELEVANT' and len(r['raw_text'].strip())>50]
    # Alternate layouts and locator-only support views never become full-section
    # retrieval merely because a small supporting quote was checked.
    if any(r['extraction_view'] not in {'PRIMARY_STRUCTURAL','FULL_SUPPLEMENT_STRUCTURAL'} for r in sections):
        raise ValueError('Unsupported extraction view')
    eligible={r['section_id'] for r in sections}
    evidence=[r for r in load('evidence') if r['section_id'] in eligible]
    facts=[r for r in load('facts') if r['evidence_id'] in {e['evidence_id'] for e in evidence}]
    version_ids={s['source_version_id'] for s in sections}
    cohort=Path('reports/rag_benchmark/dataset/queries_v1.jsonl')
    queries=[json.loads(line) for line in cohort.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    payload={'manifest_sha256':sha(corpus/'corpus_manifest.json'),'files':manifest['files'],
        'sections':sections,'evidence':evidence,'facts':facts,
        'sources':{k:v for k,v in sources.items() if k in {s['source_id'] for s in sections}},
        'versions':[r for r in load('source_versions') if r['source_version_id'] in version_ids],
        'queries':queries,'query_cohort_sha256':sha(cohort),
        'frozen_input_id':digest({k:manifest['files'][k] for k in ['sources.parquet','sections.parquet','facts.parquet','evidence.parquet','source_versions.parquet']}),
        'created_at':datetime.now(timezone.utc).isoformat()}
    inventory=json.loads(Path('.runtime/canonical_service_before/model_cache_inventory.json').read_text(encoding='utf-8'))
    model=next(r for r in inventory['models'] if r['revision']==REVISION)
    payload['model_file_proofs']=model['files']
    write_gz(out/'worker_input.json.gz',payload)
    write_json(out/'input_receipt.json',{k:v for k,v in payload.items() if k not in {'sections','facts','evidence','sources','versions','queries'}} |
        {'eligible_sections':len(sections),'sources':len(payload['sources']),'facts':len(facts),'evidence':len(evidence),
         'crop_section_counts':dict(Counter(c for s in sections for c in s['crop_ids']))})
    print(json.dumps({'sections':len(sections),'sources':len(payload['sources']),'input':str(out/'worker_input.json.gz')}),flush=True)


def token_count(tokenizer,text):
    # Contexts can exceed one embedding window: this counts tokens without a
    # model forward pass, so suppress the tokenizer's misleading model warning.
    return len(tokenizer.encode(text,add_special_tokens=False,truncation=False,verbose=False))


def token_windows(text,tokenizer,size,overlap=0,prefer_boundaries=True):
    """Exact source character windows. Never decode/rewrite source token IDs.

    Boundaries prefer paragraph, line or sentence ends in the final 40% of a
    window. An overlong sentence falls back to tokenizer offsets and is counted
    explicitly in the quality report. Overlap is measured on actual tokens.
    """
    if size<1 or overlap<0 or overlap>=size: raise ValueError('Invalid token window')
    offsets=tokenizer(text,add_special_tokens=False,return_offsets_mapping=True,truncation=False)['offset_mapping']
    offsets=[(a,b) for a,b in offsets if b>a]
    if not offsets: return []
    spans=[]; start=0
    while start<len(offsets):
        stop=min(len(offsets),start+size)
        a=0 if start==0 else offsets[start][0]
        b=len(text) if stop==len(offsets) else offsets[stop-1][1]
        if prefer_boundaries and stop<len(offsets):
            floor=offsets[min(stop-1,start+max(1,int(size*.6)))][0]
            boundaries=[a+m.end() for m in re.finditer(r'\n\s*\n|\n|[.!?。;](?:\s+|$)',text[a:b]) if a+m.end()>=floor]
            if boundaries:
                b=boundaries[-1]
                while stop>start+1 and offsets[stop-1][1]>b: stop-=1
        # A leading space can alter SentencePiece segmentation at window edges.
        # Shrink against a fresh tokenization instead of silently truncating.
        while token_count(tokenizer,text[a:b])>size and stop>start+1:
            stop-=1; b=offsets[stop-1][1]
        if b<=a: raise ValueError('Tokenizer produced a non-progressing source window')
        spans.append((a,b))
        if stop==len(offsets): break
        next_start=max(start+1,stop-overlap)
        while next_start<len(offsets) and offsets[next_start][0]<=a: next_start+=1
        start=next_start
    return spans


def recursive_token_windows(text,tokenizer,size,overlap=0):
    """Recursively split paragraphs -> lines -> sentences -> words -> tokens.

    All windows are contiguous slices of the original Unicode text. Complete
    units are greedily packed; overlap is at most the requested token count and
    shrinks when necessary to fit the next complete unit. Overlong indivisible
    units use fresh fast-tokenizer offsets, never decoded/reconstructed text.
    """
    if size<1 or overlap<0 or overlap>=size: raise ValueError('Invalid token window')
    if not text or token_count(tokenizer,text)==0: return []
    separators=(r'\n[ \t]*\n+',r'\n',r'[.!?。;](?:\s+|$)',r'\s+')

    def split(a,b,level):
        if token_count(tokenizer,text[a:b])<=size: return [(a,b)]
        if level<len(separators):
            cuts=[a+m.end() for m in re.finditer(separators[level],text[a:b]) if a<a+m.end()<b]
            if not cuts: return split(a,b,level+1)
            atoms=[];left=a
            for right in [*cuts,b]:
                atoms.extend(split(left,right,level+1));left=right
            return atoms
        # A single word/identifier may exceed the budget. Re-tokenize each
        # remainder so SentencePiece leading-space effects cannot overflow it.
        atoms=[];left=a
        while left<b:
            remainder=text[left:b]
            if token_count(tokenizer,remainder)<=size:
                atoms.append((left,b));break
            offsets=[(x,y) for x,y in tokenizer(remainder,add_special_tokens=False,
                return_offsets_mapping=True,truncation=False)['offset_mapping'] if y>x]
            stop=min(size,len(offsets));right=left+(offsets[stop-1][1] if stop else 0)
            while stop>1 and token_count(tokenizer,text[left:right])>size:
                stop-=1;right=left+offsets[stop-1][1]
            if right<=left or token_count(tokenizer,text[left:right])>size:
                raise ValueError('Indivisible tokenizer span exceeds chunk budget')
            atoms.append((left,right));left=right
        return atoms

    atoms=split(0,len(text),0);spans=[];start=end=0
    for left,right in atoms:
        if left!=end: raise ValueError('Recursive source partition is not contiguous')
        if token_count(tokenizer,text[start:right])>size:
            if end<=start: raise ValueError('Recursive chunk cannot make progress')
            spans.append((start,end))
            offsets=[(a,b) for a,b in tokenizer(text[start:end],add_special_tokens=False,
                return_offsets_mapping=True,truncation=False)['offset_mapping'] if b>a]
            choices=[start+a for a,_ in offsets[-overlap:]] if overlap else []
            choices.append(end)
            # Keep as much overlap as possible while preserving the next unit.
            start=next(a for a in choices if a>start and token_count(tokenizer,text[a:end])<=overlap
                       and token_count(tokenizer,text[a:right])<=size)
        end=right
    if end>start: spans.append((start,end))
    if any(token_count(tokenizer,text[a:b])>size for a,b in spans):
        raise ValueError('Recursive chunk exceeded fresh tokenizer budget')
    return spans


def context_for(section,source,facts,tokenizer,row_labels=()):
    crops='; '.join(CROP_NAMES[c] for c in section['crop_ids'] if c in CROP_NAMES)
    # Only attach metadata shared by all facts in this section. Never infer the
    # treatment of one row from another row or a document-wide list of values.
    shared={}
    reviewed_study=json.loads(source.get('provenance_json') or '{}').get('priority_scope_review',{}).get('study_context',{})
    for key in ['cultivar','production_system','age_basis']:
        values={r[key] for r in facts if r.get(key)}
        if len(values)==1: shared[key]=next(iter(values))
        elif not values and reviewed_study.get(key): shared[key]=reviewed_study[key]
    heading=' > '.join(section['heading_path'])
    if not heading: heading='physical page '+str(section['page_physical'])
    title=source.get('title') or ''
    provenance=json.loads(section.get('provenance_json') or '{}')
    header=provenance.get('table_header_source_span',{}).get('header_text')
    table_rows=json.loads(section['locator_json']).get('table_rows') or provenance.get('table_rows')
    if not header and table_rows: header=' | '.join(str(value) for value in table_rows[0] if value is not None)
    fields=([('table headers',header)] if header else [])+([('table treatment rows','; '.join(row_labels))] if row_labels else [])+[('crop',crops),*shared.items(),
        ('scope','source study; local transfer unvalidated'),('study',title),('section',heading)]
    kept=[]
    for key,value in fields:
        value=re.sub(r'\s+',' ',str(value)).strip()
        if key not in {'study','section'}:
            if token_count(tokenizer,'; '.join(kept+[key+': '+value]))>400:
                raise ValueError('Source header/scope metadata exceeds context budget; use a shorter source section, never truncate semantics')
            kept.append(key+': '+value); continue
        # Context fields may be shortened; source raw_text is never changed.
        for _ in range(12):
            if token_count(tokenizer,'; '.join(kept+[key+': '+value]))<=118: break
            value=value[:max(0,int(len(value)*.75))]
        if value and token_count(tokenizer,'; '.join(kept+[key+': '+value]))<=118: kept.append(key+': '+value)
    return '['+'; '.join(kept)+']\n',shared


def table_context_spans(section):
    text=section['raw_text']; provenance=json.loads(section.get('provenance_json') or '{}')
    cells=json.loads(section['locator_json']).get('table_rows') or provenance.get('table_rows')
    spans=[]
    if cells:
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
        from pipelines.knowledge.corpus_deep_extraction import normalized_span
        group=''
        for row in cells[1:]:
            if len(row)<=2 and not any(str(v or '').strip() for v in row[1:]):
                group=str(row[0]);continue
            row_text=' | '.join(str(v) if v is not None else '' for v in row)
            start=text.find(row_text)
            span=(start,start+len(row_text)) if start>=0 else normalized_span(text,' '.join(str(v or '') for v in row))
            if span:
                label=(group+': ' if group else '')+str(row[0])
                spans.append((*span,label))
    elif provenance.get('table_header_source_span'):
        start=provenance['table_header_source_span']['end_char']
        ending=re.search(r'\n\s*\n',text[start:])
        stop=start+ending.start() if ending else len(text)
        for line in re.finditer(r'[^\n]+',text[start:stop]):
            left,right=start+line.start(),start+line.end()
            label=re.match(r'\s*(\d+\s*×\s*\d+|\d+\s*\(CK\)|\d+)(?=\s)',line.group())
            if label: spans.append((left,right,label.group(1)))
    return spans


def table_rows_for_span(section,a,b):
    return tuple(dict.fromkeys(label for left,right,label in table_context_spans(section) if max(a,left)<min(b,right)))


def build_chunks(payload,tokenizer):
    by_evidence=defaultdict(list); by_fact=defaultdict(list)
    for e in payload['evidence']: by_evidence[e['section_id']].append(e)
    for f in payload['facts']: by_fact[f['evidence_id']].append(f)
    rows=[]
    for section in payload['sections']:
        text=section['raw_text']; evidences=by_evidence[section['section_id']]
        facts=[f for e in evidences for f in by_fact[e['evidence_id']]]
        source=payload['sources'][section['source_id']]; contexts={}; row_spans=table_context_spans(section)
        def add(strategy,a,b,parent=None):
            raw=text[a:b]
            labels=tuple(dict.fromkeys(label for left,right,label in row_spans if max(a,left)<min(b,right)))
            if strategy.startswith('parent_'):
                context='';shared={}
            else:
                if labels not in contexts: contexts[labels]=context_for(section,source,facts,tokenizer,labels)
                context,shared=contexts[labels]
                actual=len(tokenizer.encode('passage: '+context+raw,add_special_tokens=True,truncation=False))
                if actual>512:
                    count=token_count(tokenizer,raw)
                    if count<=1: raise ValueError('Source semantic context alone exceeds E5 capacity')
                    budget=max(1,min(count-1,count-(actual-512)-8))
                    for left,right in token_windows(raw,tokenizer,budget,min(16,budget//4),True):
                        add(strategy,a+left,a+right,parent)
                    return None
            supports=[e for e in evidences if max(a,e['span_start'])<min(b,e['span_end'])]
            fid=[f['fact_id'] for e in supports for f in by_fact[e['evidence_id']]]
            # Partial span overlap is a retrieval link, never proof that a
            # numeric fact is fully supported by this particular child.
            provenance={'source_text_sha256':section['raw_text_sha256'],'config_seed':SEED,
                'fact_link_semantics':'OVERLAPPING_SUPPORT_SPAN; validate full evidence before any claim',
                'rights_status':section['rights_status'],'candidate_ids':section['candidate_ids'],
                'model_revision':REVISION,'tokenizer':MODEL,'chunking_version':CHUNKING_VERSION}
            row={'chunk_id':'chunk-'+digest([CHUNKING_VERSION,section['source_version_id'],section['section_id'],strategy,a,b,parent])[:32],
                'source_id':section['source_id'],'source_version_id':section['source_version_id'],
                'section_id':section['section_id'],'parent_chunk_id':parent,'strategy':strategy,
                'crop_ids':section['crop_ids'],'evidence_ids':[e['evidence_id'] for e in supports],
                'fact_ids':sorted(set(fid)),'heading_path':section['heading_path'],'raw_text':raw,
                'embedding_text':context+raw,'start_char':a,'end_char':b,
                'raw_token_count':token_count(tokenizer,raw),'embedding_token_count':token_count(tokenizer,context+raw),
                'context_json':json.dumps({'prefix':context,'shared_fact_metadata':shared,
                    'topic':' / '.join(section['heading_path'][-2:]),'parent_tokens':1024,
                    'numeric_transfer':'NOT_VALIDATED','scope':'SOURCE_STUDY_ONLY','table_treatment_row_labels':labels},ensure_ascii=False),
                'locator_json':json.dumps(json.loads(section['locator_json'])|{'chunk_start_char':a,'chunk_end_char':b},ensure_ascii=False),
                'review_status':'RESEARCH_CHUNK_FROM_REVIEWED_SECTION','eligibility':'RESEARCH_RETRIEVAL_ONLY',
                'applicability_json':section['applicability_json'],'provenance_json':json.dumps(provenance,ensure_ascii=False)}
            rows.append(row); return row['chunk_id']
        for a,b in token_windows(text,tokenizer,384,0,True): add('section_aware_384',a,b)
        for size,overlap in [(128,16),(256,32),(384,64)]:
            for a,b in recursive_token_windows(text,tokenizer,size,overlap): add(f'recursive_{size}_{overlap}',a,b)
        parents=[]
        for a,b in token_windows(text,tokenizer,1024,64,True):
            parents.append((a,b,add('parent_1024_64',a,b)))
        for a,b,parent in parents:
            for size,overlap in [(128,16),(256,32),(384,64)]:
                for ca,cb in token_windows(text[a:b],tokenizer,size,overlap,True):
                    add(f'hierarchical_{size}_{overlap}',a+ca,a+cb,parent)
        # Evidence baseline uses precisely the same rights/section/crop cohort.
        # Long evidence support views are split at384; never silently truncated.
        seen=set()
        for e in evidences:
            span=(e['span_start'],e['span_end'])
            if span in seen: continue
            seen.add(span)
            for a,b in token_windows(text[span[0]:span[1]],tokenizer,384,32,True):
                add('evidence_baseline_384_32',span[0]+a,span[0]+b)
    return rows


def memory_snapshot():
    import resource
    mem={}
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(('VmRSS:','VmHWM:')): mem[line.split(':')[0]+'_bytes']=int(line.split()[1])*1024
    mem['ru_maxrss_bytes']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024
    return mem


def encode_worker(out,model_path,*,execution_allowed=False):
    if execution_allowed is not True: raise RuntimeError('E5_MODEL_EXECUTION_GATE_CLOSED')
    import numpy as np
    import torch
    from sentence_transformers import SentenceTransformer
    torch.manual_seed(SEED); np.random.seed(SEED); torch.set_num_threads(4)
    started=time.perf_counter(); payload=read_gz(out/'worker_input.json.gz')
    if model_path.name!=REVISION: raise ValueError('Model snapshot revision mismatch')
    for proof in payload['model_file_proofs']:
        path=model_path/proof['relative_path']; actual=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''): actual.update(block)
        if path.stat().st_size!=proof['bytes'] or actual.hexdigest()!=proof['sha256']:
            raise ValueError('Pinned E5 model/tokenizer file changed: '+str(path))
    print('LOADING_EXISTING_E5_CACHE',str(model_path),flush=True)
    model=SentenceTransformer(str(model_path),device='cpu',local_files_only=True)
    model.max_seq_length=TOKEN_LIMIT; tokenizer=model.tokenizer
    if not tokenizer.is_fast: raise ValueError('Offset-preserving fast tokenizer required')
    pool=model[1]
    if not pool.pooling_mode_mean_tokens or pool.pooling_mode_cls_token: raise ValueError('Expected masked mean pooling')
    if model.get_sentence_embedding_dimension()!=768: raise ValueError('Expected768 dimensions')
    model.eval()
    print('BUILDING_REAL_SECTION_CHUNKS',len(payload['sections']),flush=True)
    rows=build_chunks(payload,tokenizer)
    embedding_config={'model':MODEL,'revision':REVISION,'maximum_sequence_length':512,
        'dimensions':768,'pooling':'masked_mean','normalization':'L2','passage_prefix':'passage: ',
        'query_prefix':'query: ','dtype':'float32','threads':4,'seed':SEED}
    cache_path=out/'embedding_cache.npz'; cache={}
    if cache_path.exists():
        with np.load(cache_path,allow_pickle=False) as saved:
            cache={str(k):v for k,v in zip(saved['keys'],saved['vectors'])}
    texts={}; truncations=[]
    passage_keys=set()
    for row in rows:
        if row['strategy'].startswith('parent_'): continue
        provenance=json.loads(row['provenance_json'])
        for mode,column in [('raw','raw_text'),('contextual','embedding_text')]:
            passage='passage: '+row[column]
            n=len(tokenizer.encode(passage,add_special_tokens=True,truncation=False))
            if n>512: truncations.append({'chunk_id':row['chunk_id'],'mode':mode,'tokens':n})
            key=digest([embedding_config,passage])
            passage_keys.add(key)
            provenance[mode+'_embedding_key']=key
            if key not in cache: texts[key]=passage
        row['provenance_json']=json.dumps(provenance,ensure_ascii=False)
    if truncations: raise ValueError('Unapproved child truncation: '+str(truncations[:3]))
    import sys
    from dataclasses import asdict
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
    from app.services.unified_retrieval import understand
    query_keys={}; all_query_keys=set()
    for query in payload['queries']:
        variants={}
        for expand in [False,True]:
            plan=understand(query['question'],crop_id=query['crop_id'],age_basis=query.get('age_basis'),
                age_days=query.get('age_days'),expand=expand)
            queries=[plan.expanded,*plan.subqueries] if expand else [plan.original]
            keys=[]
            for text in dict.fromkeys(queries):
                prefixed='query: '+text; key=digest([embedding_config,prefixed])
                tokens=len(tokenizer.encode(prefixed,add_special_tokens=True,truncation=False))
                if tokens>512: raise ValueError('Unapproved query truncation: '+query['qid'])
                keys.append(key); all_query_keys.add(key)
                if key not in cache: texts[key]=prefixed
            variants['expanded' if expand else 'original']={'keys':keys,'trace':asdict(plan)}
        query_keys[query['qid']]=variants
    new_keys=list(texts); latencies=[]
    # Compare SentenceTransformer output with explicit masked mean pooling/L2.
    check_text='passage: '+rows[0]['raw_text']
    batch=tokenizer([check_text],return_tensors='pt',padding=True,truncation=True,max_length=512)
    with torch.inference_mode():
        hidden=model[0].auto_model(**batch).last_hidden_state
        mask=batch['attention_mask'].unsqueeze(-1)
        mean=(hidden*mask).sum(1)/mask.sum(1).clamp(min=1)
        explicit=torch.nn.functional.normalize(mean,p=2,dim=1).cpu().numpy()
    actual=model.encode([check_text],normalize_embeddings=True,convert_to_numpy=True,show_progress_bar=False)
    parity=float(np.max(np.abs(explicit-actual)))
    if parity>1e-5: raise ValueError('E5 pooling parity failed')
    preflight={'at':datetime.now(timezone.utc).isoformat(),'cuda_available':torch.cuda.is_available(),
        'memory':memory_snapshot(),'explicit_mean_pooling_max_abs_error':parity,
        'new_embeddings':len(new_keys),'reused_embeddings':len(cache),'host_cpus':__import__('os').cpu_count()}
    write_json(out/'resource_preflight.json',preflight)
    print('E5_PREFLIGHT',json.dumps(preflight),flush=True)
    for start in range(0,len(new_keys),8):
        keys=new_keys[start:start+8]; tick=time.perf_counter()
        vectors=model.encode([texts[k] for k in keys],batch_size=8,normalize_embeddings=True,
            convert_to_numpy=True,show_progress_bar=False)
        latencies.append(time.perf_counter()-tick)
        for key,vector in zip(keys,vectors): cache[key]=vector.astype(np.float32)
        if start%160==0: print('EMBEDDING',start,'/',len(new_keys),'RSS',memory_snapshot()['VmRSS_bytes'],flush=True)
        if (start+8)%320==0 or start+8>=len(new_keys):
            # Atomic checkpoint permits resuming a long CPU run by content key.
            temp=out/'embedding_cache.tmp.npz'
            np.savez_compressed(temp,keys=np.array(list(cache)),vectors=np.stack(list(cache.values())))
            temp.replace(cache_path)
    vectors=np.stack(list(cache.values())) if cache else np.zeros((0,768),dtype=np.float32)
    norms=np.linalg.norm(vectors,axis=1)
    if not np.all(np.isfinite(vectors)) or not np.allclose(norms,1,atol=1e-5): raise ValueError('Invalid normalized vectors')
    write_gz(out/'worker_chunks.json.gz',rows)
    write_json(out/'worker_query_keys.json',query_keys)
    distributions={}
    for strategy in sorted({r['strategy'] for r in rows}):
        subset=[r for r in rows if r['strategy']==strategy]
        distribution=np.percentile([r['raw_token_count'] for r in subset],[0,50,95,100]).tolist()
        hashes=[digest(r['raw_text']) for r in subset]
        distributions[strategy]={'chunks':len(subset),'raw_tokens_min_p50_p95_max':distribution,
            'duplicate_text_rate':1-len(set(hashes))/len(hashes),
            'source_coverage':len({r['source_id'] for r in subset}),
            'section_coverage':len({r['section_id'] for r in subset}),
            'mid_sentence_end_rate':sum(bool(re.search(r'[\w,]$',r['raw_text'].rstrip())) for r in subset)/len(subset),
            'exact_source_char_spans':True}
    result={'frozen_input_id':payload['frozen_input_id'],'model_config':embedding_config,
        'chunking_version':CHUNKING_VERSION,
        'recursive_policy':'paragraph/line/sentence/word/token split; greedy complete-unit packing; overlap may shrink to preserve next unit',
        'input_manifest_sha256':payload['manifest_sha256'],'query_cohort_sha256':payload['query_cohort_sha256'],
        'strategies':distributions,'child_truncations':truncations,'unique_embedding_vectors':len(cache),
        'current_unique_passage_vectors':len(passage_keys),'current_unique_query_vectors':len(all_query_keys),
        'new_embeddings':len(new_keys),'previous_cache_vectors':len(cache)-len(new_keys),
        'embedding_batch_seconds_p50_p95':np.percentile(latencies,[50,95]).tolist() if latencies else [],
        'elapsed_seconds':time.perf_counter()-started,'memory':memory_snapshot(),
        'manual_mean_pooling_max_abs_error':parity,'norm_min_max':[float(norms.min()),float(norms.max())],
        'versions':{m:__import__('importlib.metadata').metadata.version(m) for m in ['torch','transformers','sentence-transformers','numpy']},
        'rights_gate':'CC_BY_4_0_REVIEWED_RELEVANT_SECTIONS_ONLY','production_mutations':0}
    result['context_overflow_policy']='Adaptively split exact child spans for512-token prefix+source budget; preserve semantic headers/row groups, never truncate; both raw/contextual embeddings use the same refined children.'
    result['model_file_proofs']=payload['model_file_proofs']
    result['artifact_checksums']={name:file_sha256(out/name) for name in
        ('worker_input.json.gz','worker_chunks.json.gz','worker_query_keys.json','embedding_cache.npz')}
    write_json(out/'chunking_embedding_result.json',result)
    print('WORKER_COMPLETE',json.dumps({'chunks':len(rows),'vectors':len(cache),'seconds':result['elapsed_seconds']}),flush=True)


def evaluation_collection_name(frozen_input_id,model_config):
    if not re.fullmatch('[0-9a-f]{64}',frozen_input_id): raise ValueError('A full frozen corpus hash is required')
    return 'research_canonical_'+frozen_input_id[:12]+'_e5_'+digest(model_config)[:8]


def qdrant_points_fingerprint(client,collection,expected_points=None):
    """Read-only fingerprint over every point payload and actual named vector."""
    rows=[];offset=None;max_error=0.0
    expected={str(point.id):point for point in expected_points} if expected_points is not None else None
    while True:
        points,offset=client.scroll(collection_name=collection,offset=offset,limit=128,
                                    with_payload=True,with_vectors=True)
        for point in points:
            if expected is not None:
                import numpy as np
                original=expected.get(str(point.id))
                if original is None or original.payload!=point.payload or set(original.vector)!=set(point.vector):
                    raise ValueError('Actual evaluation point identity/payload differs')
                for key in original.vector:
                    before=np.asarray(original.vector[key],dtype=np.float32);after=np.asarray(point.vector[key],dtype=np.float32)
                    if (before.shape!=(768,) or after.shape!=(768,) or not np.isfinite(after).all()
                        or not np.allclose(before,after,atol=1e-6,rtol=0)):
                        raise ValueError('Actual evaluation vector differs from E5 cache')
                    max_error=max(max_error,float(np.max(np.abs(before-after))))
            rows.append((str(point.id),digest([point.payload,point.vector])))
        if offset is None: break
    if len({key for key,_ in rows})!=len(rows): raise ValueError('Duplicate Qdrant point during integrity scan')
    if expected is not None and {key for key,_ in rows}!=set(expected): raise ValueError('Evaluation point ID coverage differs')
    return {'points':len(rows),'payload_vector_sha256':digest(sorted(rows)),
            'cache_comparison_max_abs_error':max_error if expected is not None else None}


def finalized_worker_transport(corpus,out):
    """Verify finalized Parquet hashes and its exact bound worker transport.

    Index containers need no Parquet dependency: finalization already validates
    the Parquet/transport row equality on the host and binds both file hashes.
    """
    result=json.loads((out/'chunking_embedding_result.json').read_text(encoding='utf-8'))
    verify_worker_artifacts(out,result)
    payload=read_gz(out/'worker_input.json.gz')
    manifest=json.loads((corpus/'corpus_manifest.json').read_text(encoding='utf-8'))
    if (manifest.get('retrieval_frozen_input_id')!=result['frozen_input_id']
        or payload['frozen_input_id']!=result['frozen_input_id']
        or manifest.get('chunking_result_sha256')!=file_sha256(out/'chunking_embedding_result.json')):
        raise ValueError('Finalize the unchanged worker corpus first')
    for name,proof in payload['files'].items():
        expected=manifest['files'][name]['sha256'] if name=='chunks.parquet' else proof['sha256']
        if file_sha256(corpus/name)!=expected:
            raise ValueError('Finalized canonical file changed: '+name)
    return payload,read_gz(out/'worker_chunks.json.gz'),result,manifest


def index_evaluation(corpus,out,report,url):
    """Only an isolated, manifest-named Qdrant collection may be created."""
    from urllib.parse import urlparse
    from uuid import NAMESPACE_URL,uuid5
    import numpy as np
    from qdrant_client import QdrantClient,models
    if urlparse(url).hostname not in {'localhost','127.0.0.1','qdrant'}: raise ValueError('Only the local evaluation service is allowed')
    payload,chunks,result,manifest=finalized_worker_transport(corpus,out)
    receipt=json.loads((out/'input_receipt.json').read_text(encoding='utf-8'))
    if result['frozen_input_id']!=receipt['frozen_input_id']: raise ValueError('Worker corpus fingerprint mismatch')
    index_manifest_id=digest([result['frozen_input_id'],manifest['files']['chunks.parquet']['sha256'],result['model_config']])
    name=evaluation_collection_name(index_manifest_id,result['model_config'])
    if not re.fullmatch(r'research_canonical_[0-9a-f]{12}_e5_[0-9a-f]{8}',name): raise ValueError('Evaluation collection guard')
    sections={r['section_id']:r for r in payload['sections']}
    selected=[r for r in chunks if not r['strategy'].startswith('parent_')]
    if not selected: raise ValueError('No actual child chunks; model execution is required')
    with np.load(out/'embedding_cache.npz',allow_pickle=False) as data:
        vectors={str(key):vector for key,vector in zip(data['keys'],data['vectors'])}
    points=[]
    for row in selected:
        section=sections[row['section_id']]; provenance=json.loads(row['provenance_json'])
        if not section['retrieval_eligible'] or section['rights_status']!='VERIFIED_CC_BY_4_0': raise ValueError('Source eligibility changed')
        if section['raw_text'][row['start_char']:row['end_char']]!=row['raw_text']: raise ValueError('Source span changed')
        named={mode:vectors[provenance[mode+'_embedding_key']] for mode in ['raw','contextual']}
        if any(v.shape!=(768,) or not np.isfinite(v).all() or not np.isclose(np.linalg.norm(v),1,atol=1e-5) for v in named.values()):
            raise ValueError('Invalid actual E5 vector')
        payload={'corpus_manifest_id':result['frozen_input_id'],'index_manifest_id':index_manifest_id,'model_config_hash':digest(result['model_config']),
            'chunk_id':row['chunk_id'],'source_id':row['source_id'],'source_version_id':row['source_version_id'],
            'section_id':row['section_id'],'parent_chunk_id':row['parent_chunk_id'],'strategy':row['strategy'],
            'text':row['raw_text'],'embedding_text':row['embedding_text'],'crop_ids':row['crop_ids'],
            'topic':json.loads(row['context_json'])['topic'],'context':json.loads(row['context_json']),
            'scope':'SOURCE_STUDY_ONLY','rights_status':'VERIFIED_CC_BY_4_0','eligibility':'RESEARCH_RETRIEVAL_ONLY',
            'locator':json.loads(row['locator_json']),'evidence_ids':row['evidence_ids'],'fact_ids':row['fact_ids'],
            'runtime_eligible':False,'review_status':row['review_status']}
        points.append(models.PointStruct(id=str(uuid5(NAMESPACE_URL,result['frozen_input_id']+':'+row['chunk_id'])),
            vector={key:value.tolist() for key,value in named.items()},payload=payload))
    client=QdrantClient(url=url,timeout=60)
    existing=client.collection_exists(name)
    if existing:
        # A previously frozen collection is read-only. Require every ID,
        # payload and vector to agree; never repair it by overwriting points.
        qdrant_points_fingerprint(client,name,points)
    else:
        client.create_collection(name,vectors_config={mode:models.VectorParams(size=768,distance=models.Distance.COSINE) for mode in ['raw','contextual']})
        for field in ['corpus_manifest_id','strategy','crop_ids','source_version_id','scope','rights_status']:
            client.create_payload_index(name,field_name=field,field_schema=models.PayloadSchemaType.KEYWORD,wait=True)
        for start in range(0,len(points),64): client.upsert(name,points=points[start:start+64],wait=True)
    count=client.count(name,exact=True).count
    if count!=len(points): raise ValueError('Evaluation point count mismatch')
    # COSINE storage may normalize already unit-length float32 vectors again.
    # Verify bounded roundoff against cache, then freeze the actual stored values.
    actual_fingerprint=qdrant_points_fingerprint(client,name,points)
    smoke=[]
    for row,point in zip(selected[:5],points[:5]):
        filtered=models.Filter(must=[models.FieldCondition(key='corpus_manifest_id',match=models.MatchValue(value=result['frozen_input_id'])),
            models.FieldCondition(key='crop_ids',match=models.MatchValue(value=row['crop_ids'][0])),
            models.FieldCondition(key='strategy',match=models.MatchValue(value=row['strategy']))])
        for mode in ['raw','contextual']:
            tick=time.perf_counter()
            hits=client.query_points(name,query=point.vector[mode],using=mode,query_filter=filtered,limit=3,with_payload=True).points
            if any(h.payload['corpus_manifest_id']!=result['frozen_input_id'] or row['crop_ids'][0] not in h.payload['crop_ids'] for h in hits):
                raise ValueError('Evaluation filter violation')
            smoke.append({'mode':mode,'query_chunk_id':row['chunk_id'],'returned':len(hits),'seconds':time.perf_counter()-tick})
    info=client.get_collection(name)
    write_json(report/'qdrant_evaluation_index.json',{'collection':name,'points':count,'named_vectors':count*2,
        'frozen_input_id':result['frozen_input_id'],'index_manifest_id':index_manifest_id,'model_config':result['model_config'],'server_version':client.info().version,
        'actual_collection_config':info.config.model_dump(mode='json'),'filtered_self_query_smoke':smoke,
        'worker_result_sha256':file_sha256(out/'chunking_embedding_result.json'),
        'chunk_corpus_sha256':file_sha256(corpus/'chunks.parquet'),
        'actual_payload_vector_fingerprint':actual_fingerprint,
        'created_new_collection':not existing,'upserted_points':0 if existing else len(points),
        'smoke_limit':'Self-query/filter integrity only, not a relevance benchmark','active_collection_mutations':0})
    print('EVALUATION_INDEX',name,count,flush=True)


def finalize(corpus,out,report):
    import pyarrow.parquet as pq
    from pipelines.knowledge.canonical_corpus import canonical_schema, parquet, refresh_manifest, sha, validate_canonical
    receipt=json.loads((out/'input_receipt.json').read_text(encoding='utf-8'))
    manifest=json.loads((corpus/'corpus_manifest.json').read_text(encoding='utf-8'))
    result=json.loads((out/'chunking_embedding_result.json').read_text(encoding='utf-8'))
    verify_worker_artifacts(out,result)
    for name,info in receipt['files'].items():
        if name=='chunks.parquet': continue
        if sha(corpus/name)!=info['sha256']: raise ValueError('Canonical changed during worker: '+name)
    rows=read_gz(out/'worker_chunks.json.gz')
    sections={r['section_id']:r for r in pq.read_table(corpus/'sections.parquet').to_pylist()}
    by_id={r['chunk_id']:r for r in rows}
    for row in rows:
        source=sections[row['section_id']]
        if source['raw_text'][row['start_char']:row['end_char']]!=row['raw_text']: raise ValueError('Chunk source drift')
        if not source['retrieval_eligible']: raise ValueError('Chunk section ineligible')
        if row['parent_chunk_id']:
            parent=by_id[row['parent_chunk_id']]
            if not(parent['start_char']<=row['start_char']<row['end_char']<=parent['end_char']): raise ValueError('Child escapes parent')
    parquet(corpus/'chunks.parquet',rows,canonical_schema('chunks'))
    refresh_manifest(corpus,['chunks'],{'chunking_status':'REAL_SECTION_CHUNKS_CREATED',
        'retrieval_frozen_input_id':receipt['frozen_input_id'],'embedding_config':result['model_config'],
        'embedding_vectors':result['unique_embedding_vectors'],'chunking_result_sha256':sha(out/'chunking_embedding_result.json')})
    report.mkdir(parents=True,exist_ok=True)
    write_json(report/'chunking_embedding_result.json',result)
    validate_canonical(Path.cwd(),corpus,report)
    print('FINALIZED_CANONICAL_CHUNKS',len(rows),flush=True)


def ablation_configurations(strategies):
    """Predeclared paired ablations; no setting is selected with the test set."""
    anchor='hierarchical_256_32'
    if anchor not in strategies: raise ValueError('Missing predeclared hierarchical anchor strategy')
    configs=[]
    def add(**changes):
        row={'strategy':anchor,'method':'HYBRID_RRF','embedding_mode':'contextual',
             'expansion':True,'candidate_k':20,'context_k':6,'rerank':False,'parent_expansion':False}|changes
        if row not in configs: configs.append(row)
    for candidate_k in (10,20,30):
        for context_k in (3,6,10):
            common={'candidate_k':candidate_k,'context_k':context_k}
            add(method='SQLITE_SCOPE',embedding_mode=None,expansion=False,**common)
            for expansion in (False,True):
                add(method='BM25',embedding_mode=None,expansion=expansion,**common)
                for mode in ('raw','contextual'):
                    for method in ('E5_DENSE','HYBRID_RRF'):
                        add(method=method,embedding_mode=mode,expansion=expansion,**common)
            add(rerank=True,**common)
    for strategy in sorted(strategies): add(strategy=strategy)
    add(parent_expansion=True)
    return [row|{'configuration_id':'ablation-'+digest(row)[:16]} for row in configs]


def pipeline_configurations(strategies):
    """One fixed operating point per adapter; no research grid or tuning."""
    all_configs=ablation_configurations(strategies)
    return [row for row in all_configs if row['strategy']=='hierarchical_256_32'
            and row['candidate_k']==20 and row['context_k']==6 and not row['parent_expansion']
            and ((row['method']=='SQLITE_SCOPE' and not row['expansion'])
                 or (row['method']=='BM25' and row['expansion'])
                 or (row['method'] in {'E5_DENSE','HYBRID_RRF'} and row['expansion']
                     and row['embedding_mode']=='contextual'))]


def acquire_reranker(out,*,download_allowed=False):
    """Acquire one pinned public safetensors snapshot into ignored research cache."""
    if download_allowed is not True: raise RuntimeError('EXPLICIT_MODEL_DOWNLOAD_FLAG_REQUIRED')
    from huggingface_hub import HfApi,snapshot_download
    model='BAAI/bge-reranker-v2-m3'
    revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
    wanted={'README.md','config.json','model.safetensors','sentencepiece.bpe.model',
            'special_tokens_map.json','tokenizer.json','tokenizer_config.json'}
    info=HfApi().model_info(model,revision=revision,files_metadata=True,timeout=20)
    files={f.rfilename:f for f in info.siblings if f.rfilename in wanted}
    if set(files)!=wanted or info.sha!=revision: raise ValueError('Pinned model file inventory mismatch')
    expected_bytes=sum(f.size for f in files.values())
    if expected_bytes>2_400_000_000: raise ValueError('Explicit reranker download size cap exceeded')
    print('PINNED_RERANKER_ACQUISITION',model,revision,expected_bytes,flush=True)
    snapshot=Path(snapshot_download(model,revision=revision,allow_patterns=sorted(wanted),
        cache_dir=str(out/'model_cache'),max_workers=2))
    proofs=[]
    for name in sorted(wanted):
        path=snapshot/name;actual=file_sha256(path);remote=files[name]
        if path.stat().st_size!=remote.size: raise ValueError('Downloaded model size mismatch')
        if remote.lfs and actual!=remote.lfs.sha256: raise ValueError('Downloaded model LFS checksum mismatch')
        proofs.append({'relative_path':name,'bytes':path.stat().st_size,'sha256':actual})
    write_json(out/'reranker_model_proof.json',{'model':model,'revision':revision,'files':proofs,
        'snapshot_relative_path':snapshot.resolve().relative_to(out.resolve()).as_posix(),
        'total_bytes':expected_bytes,'reference':'https://huggingface.co/'+model,
        'production_mutations':0,'acquired_at':datetime.now(timezone.utc).isoformat()})
    print('RERANKER_ARTIFACT_READY',str(snapshot),flush=True)


def development_smoke_payload(payload):
    """At most one existing development question per crop, no held-out selection."""
    selected={}
    for query in sorted(payload['queries'],key=lambda q:q['qid']):
        if query['split']=='development': selected.setdefault(query['crop_id'],query)
    if not selected: raise ValueError('No development questions for the functional smoke run')
    return payload|{'queries':list(selected.values())}


def search_worker(corpus,out,report,model_path,url,question,crop,*,execution_allowed=False,
                  reranker_snapshot=None,reranker_proof_path=None):
    """One arbitrary question -> original source contexts, never runtime advice."""
    if execution_allowed is not True: raise RuntimeError('SEARCH_MODEL_EXECUTION_GATE_CLOSED')
    if not question or crop not in CROP_NAMES: raise ValueError('Question and scoped crop required')
    import gc,sys
    from dataclasses import asdict,replace
    from urllib.parse import urlparse
    if urlparse(url).hostname not in {'localhost','127.0.0.1','qdrant'}:
        raise ValueError('Only the local research index is allowed')
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from backend.app.services.unified_retrieval import BM25,QdrantSearcher,hard_filter,rrf,select_context,understand
    from sentence_transformers import SentenceTransformer
    from qdrant_client import QdrantClient
    import torch
    payload,chunks,result,manifest=finalized_worker_transport(corpus,out)
    index=json.loads((report/'qdrant_evaluation_index.json').read_text(encoding='utf-8'))
    index_id=digest([result['frozen_input_id'],manifest['files']['chunks.parquet']['sha256'],result['model_config']])
    if (index['collection']!=evaluation_collection_name(index_id,result['model_config'])
        or index['worker_result_sha256']!=file_sha256(out/'chunking_embedding_result.json')):
        raise ValueError('Research index/model binding mismatch')
    if model_path.name!=REVISION: raise ValueError('Pinned E5 snapshot required')
    for proof in payload['model_file_proofs']:
        path=model_path/proof['relative_path']
        if path.stat().st_size!=proof['bytes'] or file_sha256(path)!=proof['sha256']:
            raise ValueError('Pinned E5 file changed')
    torch.manual_seed(SEED);torch.set_num_threads(4)
    started=time.perf_counter()
    plan=understand(question,crop_id=crop)
    records=research_chunk_records(payload,chunks)
    strategy='hierarchical_256_32'
    ids=sorted(cid for cid,r in records.items() if r['strategy']==strategy)
    lexical=BM25([records[cid]['text'] for cid in ids])
    model=SentenceTransformer(str(model_path),device='cpu',local_files_only=True)
    model.max_seq_length=512;model.eval()
    class OnlineE5:
        def encode_query(self,text):
            prefixed='query: '+text
            if len(model.tokenizer.encode(prefixed,add_special_tokens=True,truncation=False))>512:
                raise ValueError('Query exceeds E5 token budget; no truncation')
            return model.encode([prefixed],normalize_embeddings=True,convert_to_numpy=True,
                                show_progress_bar=False)[0].tolist()
    client=QdrantClient(url=url,timeout=60)
    dense=QdrantSearcher(client,OnlineE5(),index['collection'],research=True,
                        corpus_manifest_id=payload['frozen_input_id'],vector_name='contextual',strategy=strategy)
    rankings=[]
    for piece in dict.fromkeys([plan.expanded,*plan.subqueries]):
        scores=lexical.score(piece)
        rankings.append([ids[i] for i in sorted(range(len(ids)),key=lambda i:(-scores[i],ids[i]))
                         if scores[i]>0 and hard_filter(records[ids[i]],plan,research=True) is None][:20])
        hits=dense(replace(plan,expanded=piece),20)
        for hit in hits:
            original=records.get(hit['chunk_id'])
            if (original is None or any(hit.get(k)!=original[k] for k in ('source_id','source_version_id','section_id','text'))
                or hit.get('index_manifest_id')!=index_id
                or hit.get('model_config_hash')!=digest(result['model_config'])):
                raise ValueError('Dense result differs from the bound original source')
        rankings.append([r['chunk_id'] for r in hits])
    pool=[dict(records[cid],score=score) for cid,score in rrf(rankings)[:20]]
    del dense,model
    gc.collect()
    reranker=None
    if bool(reranker_snapshot)!=bool(reranker_proof_path): raise ValueError('Reranker snapshot and proof required together')
    if reranker_snapshot:
        reranker=load_resource_approved_reranker(out,reranker_snapshot,reranker_proof_path,
                                               execution_allowed=True,device='cpu')
        pool=reranker(question,pool)
    selected=select_context(pool,plan,6,research=True)
    # Keep original cultivar/system/treatment scope visible in the query packet;
    # a matching crop name never turns a chamber study into field guidance.
    source_context={row['chunk_id']:json.loads(row['context_json']) for row in chunks}
    selected=[row|{'source_context':source_context[row['chunk_id']]} for row in selected]
    packet={'question':question,'query_plan':asdict(plan),'collection':index['collection'],
        'method':'BM25_E5_RRF_BGE' if reranker else 'BM25_E5_RRF',
        'contexts':selected,'fully_supported_fact_ids':fully_supported_fact_ranking(payload,selected),
        'frozen_input_id':payload['frozen_input_id'],'elapsed_seconds':time.perf_counter()-started,
        'candidate_k':20,'context_k':6,'new_query_embeddings_only':True,
        'embedding_config':result['model_config'],'reranker_revision':getattr(reranker,'revision',None),
        'code_sha256':file_sha256(__file__),
        'request_scope':{'crop_id':crop,'intended_production_system':'upland' if crop=='rau_muong' else None},
        'application_scope_status':'UNVERIFIED_SOURCE_STUDY_CONTEXT_ONLY',
        'runtime_eligible':False,'production_mutations':0,'provider_calls':0,
        'meaning':'Original source-study evidence; not locally validated advice or permission to execute care actions'}
    target=report/'rag_query_result.json'
    write_json(target,packet)
    print('SEARCH_COMPLETE',json.dumps({'path':str(target),'contexts':len(selected),
          'method':packet['method'],'seconds':packet['elapsed_seconds']}),flush=True)


def research_chunk_records(payload,chunks):
    """Bind search/index records to actual original section character spans."""
    sections={r['section_id']:r for r in payload['sections']};records={}
    for row in chunks:
        section=sections[row['section_id']]
        if (section['rights_status']!='VERIFIED_CC_BY_4_0' or not section['retrieval_eligible']
            or section['review_status']!='REVIEWED' or section['relevance']!='RELEVANT'):
            raise ValueError('Research source eligibility changed')
        if (row['source_id']!=section['source_id'] or row['source_version_id']!=section['source_version_id']
            or row['crop_ids']!=section['crop_ids'] or not 0<=row['start_char']<row['end_char']<=len(section['raw_text'])
            or section['raw_text'][row['start_char']:row['end_char']]!=row['raw_text']):
            raise ValueError('Research chunk provenance drift')
        if row['chunk_id'] in records: raise ValueError('Duplicate research chunk ID')
        records[row['chunk_id']]={'chunk_id':row['chunk_id'],'source_id':row['source_id'],
            'source_version_id':row['source_version_id'],'section_id':row['section_id'],
            'parent_chunk_id':row['parent_chunk_id'],'strategy':row['strategy'],
            'start_char':row['start_char'],'end_char':row['end_char'],'text':row['raw_text'],
            'crop_ids':row['crop_ids'],'scope':'SOURCE_STUDY_ONLY','rights_status':section['rights_status'],
            'eligibility':'RESEARCH_RETRIEVAL_ONLY','locator':json.loads(row['locator_json']),
            'fact_ids':row['fact_ids'],'evidence_ids':row['evidence_ids']}
    for row in records.values():
        if row['parent_chunk_id']:
            parent=records.get(row['parent_chunk_id'])
            if (parent is None or not parent['strategy'].startswith('parent_')
                or any(parent[key]!=row[key] for key in ('source_id','source_version_id','section_id'))
                or not parent['start_char']<=row['start_char']<row['end_char']<=parent['end_char']):
                raise ValueError('Invalid research parent-child binding')
    return records


def research_parent_context(selected,records,expand):
    """Replace covered child views by verified parents, without double text."""
    result=[];seen=set()
    for row in selected:
        view=records[row['parent_chunk_id']] if expand and row['parent_chunk_id'] else row
        key=(view['source_version_id'],view['section_id'],view['start_char'],view['end_char'])
        if key not in seen: result.append(view);seen.add(key)
    return result


def fully_supported_fact_ranking(payload,views):
    """Uniform canonical-fact evaluation unit across all chunking strategies.

    Overlapping-support fact_ids carried by a chunk are not accepted as proof.
    A fact enters only after the selected original spans cover every nonwhite
    character of its evidence. Ties use fact ID, never relevance labels.
    """
    sections={r['section_id']:r for r in payload['sections']}
    evidence_by_section=defaultdict(list);facts_by_evidence=defaultdict(list)
    evidence_by_id={r['evidence_id']:r for r in payload['evidence']}
    for row in payload['evidence']:
        section=sections[row['section_id']]
        if (row['source_version_id']!=section['source_version_id']
            or not 0<=row['span_start']<row['span_end']<=len(section['raw_text'])):
            raise ValueError('Invalid complete-evidence source binding')
        evidence_by_section[row['section_id']].append(row)
    allowed={'RESEARCH_OBSERVATION_NOT_RUNTIME_RULE','RESEARCH_REFERENCE_NOT_RUNTIME_RULE','MIRROR_ONLY_RECHECK_POSTGRES_FOR_RUNTIME'}
    for row in payload['facts']:
        evidence=evidence_by_id[row['evidence_id']]
        if row['source_version_id']!=evidence['source_version_id']: raise ValueError('Invalid fact evidence version')
        if row['eligibility'] in allowed and row.get('review_status') not in {'REJECTED','SUPERSEDED'}:
            facts_by_evidence[row['evidence_id']].append(row['fact_id'])
    covered=defaultdict(list);ranked=[];seen=set()
    for view in views:
        section=sections[view['section_id']]
        if view['source_version_id']!=section['source_version_id']: raise ValueError('Fact support source version mismatch')
        covered[view['section_id']].append((view['start_char'],view['end_char']))
        newly=[]
        for evidence in evidence_by_section[view['section_id']]:
            start,end=evidence['span_start'],evidence['span_end'];cursor=start
            for a,b in sorted(covered[view['section_id']]):
                a=max(start,a);b=min(end,b)
                if b<=a: continue
                if a>cursor and section['raw_text'][cursor:a].strip(): break
                cursor=max(cursor,b)
            else:
                if not section['raw_text'][cursor:end].strip():
                    newly.extend(facts_by_evidence[evidence['evidence_id']])
        for fid in sorted(set(newly)-seen): ranked.append(fid);seen.add(fid)
    return ranked


def run_ablations(payload,chunks,dense_search,token_counter,emit_trace,*,reranker=None,qrels=(),configurations=None):
    """Run the predeclared cohort with real adapters or isolated test fixtures.

    No provider/model is called implicitly. Dense search, token counting and the
    optional Cross-Encoder are supplied by the execution worker. Fact metrics
    use a stable canonical-fact unit, not incomparable chunk IDs. Unjudged ranks
    never become negative gold; Recall/nDCG require a complete positive pool.
    """
    import sqlite3
    import numpy as np
    import sys
    from dataclasses import asdict,replace
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from backend.app.services.unified_retrieval import BM25,hard_filter,rrf,select_context,understand
    from pipelines.knowledge.research_scoring import UnannotatedError,eval_case,validate_qrels
    records=research_chunk_records(payload,chunks)
    strategies={r['strategy'] for r in records.values() if not r['strategy'].startswith('parent_')}
    configs=configurations if configurations is not None else ablation_configurations(strategies)
    if len({c['configuration_id'] for c in configs})!=len(configs): raise ValueError('Duplicate ablation configuration')
    for config in configs:
        values={k:v for k,v in config.items() if k!='configuration_id'}
        if (set(values)!={'strategy','method','embedding_mode','expansion','candidate_k','context_k','rerank','parent_expansion'}
            or config['configuration_id']!='ablation-'+digest(values)[:16]
            or config['method'] not in {'SQLITE_SCOPE','BM25','E5_DENSE','HYBRID_RRF'}
            or config['candidate_k'] not in {10,20,30} or config['context_k'] not in {3,6,10}
            or any(type(config[k]) is not bool for k in ('expansion','rerank','parent_expansion'))
            or config['embedding_mode'] not in ({None} if config['method'] in {'SQLITE_SCOPE','BM25'} else {'raw','contextual'})):
            raise ValueError('Invalid or altered ablation configuration')
    query_map={q['qid']:q for q in payload['queries']}
    if len(query_map)!=len(payload['queries']): raise ValueError('Duplicate frozen query ID')
    if {c['strategy'] for c in configs}-strategies: raise ValueError('Ablation strategy absent from frozen chunks')
    labels={};label_status='NOT_AVAILABLE_UNANNOTATED_QRELS'
    if qrels:
        eligible_facts={row['fact_id'] for row in payload['facts']
            if row['eligibility'] in {'RESEARCH_OBSERVATION_NOT_RUNTIME_RULE','RESEARCH_REFERENCE_NOT_RUNTIME_RULE','MIRROR_ONLY_RECHECK_POSTGRES_FOR_RUNTIME'}
            and row.get('review_status') not in {'REJECTED','SUPERSEDED'}}
        try: annotated=validate_qrels(qrels,eligible_facts)
        except UnannotatedError: annotated=[]
        for row in annotated:
            query=query_map.get(row['qid'])
            if (query is None or row['source_revision']!=payload['frozen_input_id']
                or any(row.get(key)!=query.get(key) for key in ('crop_id','split','family_id'))):
                raise ValueError('QREL canonical revision or query cohort mismatch')
            labels[row['qid']]=row
        if labels: label_status='INDEPENDENT_HUMAN_SUBSET_GATED_PER_METRIC'
    skipped=[c|{'reason':'RERANKER_NOT_EXECUTED'} for c in configs if c['rerank'] and reranker is None]
    runnable=[c for c in configs if not c['rerank'] or reranker is not None]
    by_strategy={strategy:sorted(r['chunk_id'] for r in records.values() if r['strategy']==strategy) for strategy in strategies}
    lexical={key:BM25([records[cid]['text'] for cid in ids]) for key,ids in by_strategy.items()}
    connection=sqlite3.connect(':memory:')
    connection.execute('CREATE TABLE eligible(chunk_id TEXT,crop_id TEXT,strategy TEXT,PRIMARY KEY(chunk_id,crop_id))')
    connection.executemany('INSERT INTO eligible VALUES (?,?,?)',[(cid,crop,row['strategy'])
        for cid,row in records.items() if not row['strategy'].startswith('parent_') for crop in row['crop_ids']])
    summaries=defaultdict(list);trace_rows=0
    try:
        for query in payload['queries']:
            plans={};ranking_cache={}
            for expansion in (False,True):
                tick=time.perf_counter()
                try:
                    plan=understand(query['question'],crop_id=query['crop_id'],age_basis=query.get('age_basis'),
                        age_days=query.get('age_days'),expand=expansion)
                    plans[expansion]=(plan,None,time.perf_counter()-tick)
                except ValueError as exc: plans[expansion]=(None,str(exc),time.perf_counter()-tick)
            for config in runnable:
                plan,error,parse_seconds=plans[config['expansion']]
                key=(config['strategy'],config['method'],config['embedding_mode'],config['expansion'])
                if key not in ranking_cache:
                    tick=time.perf_counter();ranked=[]
                    if plan is not None:
                        ids=by_strategy[config['strategy']];rankings=[]
                        pieces=plan.subqueries if len(plan.subqueries)>1 else (plan.expanded,)
                        if config['method']=='SQLITE_SCOPE':
                            ranked=[dict(records[cid],score=0.0) for (cid,) in connection.execute(
                                'SELECT chunk_id FROM eligible WHERE crop_id=? AND strategy=? ORDER BY chunk_id LIMIT 30',
                                (plan.crop_id,config['strategy']))]
                        else:
                            for piece in pieces:
                                if config['method'] in {'BM25','HYBRID_RRF'}:
                                    scores=lexical[config['strategy']].score(piece)
                                    ranking=[ids[i] for i in sorted(range(len(ids)),key=lambda i:(-scores[i],ids[i]))
                                        if scores[i]>0 and hard_filter(records[ids[i]],plan,research=True) is None][:30]
                                    rankings.append(ranking)
                                if config['method'] in {'E5_DENSE','HYBRID_RRF'}:
                                    hits=dense_search(replace(plan,expanded=piece),config['strategy'],config['embedding_mode'],30)
                                    if len(hits)>30: raise ValueError('Dense adapter exceeded candidate limit')
                                    ranking=[]
                                    for hit in hits:
                                        original=records.get(hit['chunk_id'])
                                        if (original is None or original['strategy']!=config['strategy']
                                            or any(hit.get(k)!=original[k] for k in ('source_id','source_version_id','section_id','text'))
                                            or hard_filter(original,plan,research=True) is not None
                                            or not math.isfinite(float(hit['score']))):
                                            raise ValueError('Dense result differs from frozen eligible chunk')
                                        if hit['chunk_id'] in ranking: raise ValueError('Duplicate dense result')
                                        ranking.append(hit['chunk_id'])
                                    rankings.append(ranking)
                            ranked=[dict(records[cid],score=score) for cid,score in rrf(rankings)[:30]]
                    ranking_cache[key]=(ranked,time.perf_counter()-tick)
                ranked,search_seconds=ranking_cache[key];pool=ranked[:config['candidate_k']]
                tick=time.perf_counter();rerank_seconds=0.0
                if config['rerank'] and pool:
                    from copy import deepcopy
                    rerank_start=time.perf_counter();rescored=reranker(query['question'],deepcopy(pool))
                    scores={row['chunk_id']:float(row['score']) for row in rescored}
                    if (len(rescored)!=len(pool) or len(scores)!=len(pool) or set(scores)!={r['chunk_id'] for r in pool}
                        or not all(math.isfinite(s) for s in scores.values())): raise ValueError('Invalid ablation reranker output')
                    pool=sorted([dict(row,score=scores[row['chunk_id']]) for row in pool],key=lambda row:(-row['score'],row['chunk_id']))
                    rerank_seconds=time.perf_counter()-rerank_start
                selected=select_context(pool,plan,config['context_k'],research=True) if plan else []
                views=research_parent_context(selected,records,config['parent_expansion'])
                context_text='\n\n'.join(row['text'] for row in views)
                actual_tokens=token_counter(context_text) if context_text else 0
                if type(actual_tokens) is not int or actual_tokens<0: raise ValueError('Invalid actual context token count')
                fact_ranking=fully_supported_fact_ranking(payload,views)
                relevance={'precision_at_k':None,'recall_at_k':None,'mrr':None,'ndcg':None}
                label=labels.get(query['qid']);quality_reason=label_status
                if label is not None:
                    top=fact_ranking[:config['context_k']]
                    if label['answerable'] and set(top)<=set(label['grades']):
                        values=eval_case(label,{'ranked_fact_ids':fact_ranking},config['context_k'])
                        relevance.update(precision_at_k=values['precision'],mrr=values['mrr'])
                        quality_reason='JUDGED_TOP_K_COMPLETE_POSITIVE_POOL_REQUIRED_FOR_RECALL_NDCG'
                        if label.get('positive_pool_complete') is True and label.get('rationale'):
                            relevance.update(recall_at_k=values['recall'],ndcg=values['ndcg'])
                            quality_reason='INDEPENDENT_HUMAN_CANONICAL_FACT_QRELS'
                    else: quality_reason='UNJUDGED_RETURNED_FACTS_OR_HUMAN_UNANSWERABLE_CASE'
                context_seconds=time.perf_counter()-tick-rerank_seconds
                hashes=[digest(re.sub(r'\s+',' ',r['text']).strip()) for r in views]
                trace={'qid':query['qid'],'split':query['split'],'family_id':query['family_id'],**config,
                    'query_trace':asdict(plan) if plan else {'original':query['question'],'status':'ABSTAIN','reason':error},
                    'candidate_chunk_ids':[r['chunk_id'] for r in pool],'selected_chunk_ids':[r['chunk_id'] for r in selected],
                    'context_view_ids':[r['chunk_id'] for r in views],'ranked_canonical_fact_ids':fact_ranking,
                    'returned':len(views),'scope_violations':sum(hard_filter(r,plan,research=True) is not None for r in views) if plan else 0,
                    'duplicate_contexts':len(hashes)-len(set(hashes)),'locator_valid':sum(bool(r['locator']) for r in views),
                    'context_e5_tokens':actual_tokens,'parse_seconds':parse_seconds,'search_seconds':search_seconds,
                    'rerank_seconds':rerank_seconds,'context_seconds':context_seconds,
                    'latency_seconds':parse_seconds+search_seconds+rerank_seconds+context_seconds,
                    'quality_reason':quality_reason,**relevance}
                emit_trace(trace);trace_rows+=1
                for split in ('ALL',query['split']): summaries[(config['configuration_id'],split)].append(trace)
    finally: connection.close()
    metrics=[];configs_by_id={c['configuration_id']:c for c in runnable}
    for (cid,split),rows in sorted(summaries.items()):
        total=sum(row['returned'] for row in rows)
        row={**configs_by_id[cid],'split':split,'queries':len(rows),'nonempty_queries':sum(r['returned']>0 for r in rows),
            'scope_violation_rate':sum(r['scope_violations'] for r in rows)/total if total else None,
            'duplicate_context_rate':sum(r['duplicate_contexts'] for r in rows)/total if total else None,
            'structural_locator_validity':sum(r['locator_valid'] for r in rows)/total if total else None,
            'latency_p50_ms':float(np.percentile([r['latency_seconds'] for r in rows],50)*1000),
            'latency_p95_ms':float(np.percentile([r['latency_seconds'] for r in rows],95)*1000),
            'context_e5_tokens_p50':float(np.percentile([r['context_e5_tokens'] for r in rows],50))}
        for name in ('precision_at_k','recall_at_k','mrr','ndcg'):
            judged=[r[name] for r in rows if r[name] is not None]
            row[name]=float(np.mean(judged)) if judged else None;row[name+'_queries']=len(judged)
        metrics.append(row)
    return {'metrics':metrics,'configurations':configs,'skipped_configurations':skipped,'trace_rows':trace_rows,
        'frozen_input_id':payload['frozen_input_id'],'qrel_status':label_status,'annotated_queries':len(labels),
        'quality_unit':'Canonical facts ranked when full nonwhite original evidence becomes covered; ID ties deterministic',
        'latency_scope':'Warm cached-query-vector retrieval: parse + Qdrant/lexical search + optional rerank + context; excludes online E5 query encoding and model loading',
        'latency_policy':'Per-query parsing/search measured once per shared setting, reused across paired k/context/rerank ablations; not independent latency repeats',
        'design':'Predeclared anchor and one-factor paired ablations; method/candidate/context grid; no automated test-set selection',
        'scientific_comparison':'NO_GO until common independently judged cohort, semantic leakage review and all dependent executions pass',
        'production_mutations':0,'provider_calls':0}


def probe_reranker(out,snapshot,proof_path,*,execution_allowed=False,device='cpu',
                   rss_budget_bytes=5*1024**3,case_budget_seconds=120.0):
    """Actual development-only CPU/GPU probe, requiring a preexisting snapshot.

    Budgets are explicit experimental resource caps, not measured suitability.
    This command never acquires a model or alters any index/runtime service.
    """
    if execution_allowed is not True: raise RuntimeError('RERANKER_RESOURCE_EXECUTION_GATE_CLOSED')
    import sys
    if not sys.platform.startswith('linux'): raise RuntimeError('Use the isolated Linux research worker')
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from backend.app.services.unified_retrieval import BgeCrossEncoder,understand,hard_filter
    if (type(rss_budget_bytes) is not int or rss_budget_bytes<=0 or type(case_budget_seconds) not in {int,float}
        or not math.isfinite(case_budget_seconds) or case_budget_seconds<=0):
        raise ValueError('Invalid explicit resource budgets')
    target=out/'reranker_resource_probe.json'
    if target.exists(): raise ValueError('Do not overwrite a frozen resource probe receipt')
    proof=json.loads(proof_path.read_text(encoding='utf-8'))
    if proof.get('model')!=BgeCrossEncoder.MODEL: raise ValueError('Unexpected reranker model proof')
    payload=read_gz(out/'worker_input.json.gz')
    worker=json.loads((out/'chunking_embedding_result.json').read_text(encoding='utf-8'))
    verify_worker_artifacts(out,worker)
    if worker['frozen_input_id']!=payload['frozen_input_id']: raise ValueError('Resource probe corpus mismatch')
    records=research_chunk_records(payload,read_gz(out/'worker_chunks.json.gz'))
    development=sorted((q for q in payload['queries'] if q['split']=='development'),key=lambda q:q['qid'])
    cases=[];crops=set()
    for query in development:
        if query['crop_id'] not in crops:
            plan=understand(query['question'],crop_id=query['crop_id'],age_basis=query.get('age_basis'),age_days=query.get('age_days'))
            pool=[r for r in records.values() if r['strategy']=='hierarchical_256_32' and hard_filter(r,plan,research=True) is None]
            # Long actual views are a documented resource stress sample, not a
            # relevance ranking or model selection over the held-out test set.
            pool=sorted(pool,key=lambda r:(-len(r['text']),r['chunk_id']))[:30]
            if pool: cases.append((query,pool));crops.add(query['crop_id'])
        if len(cases)==3: break
    if not cases: raise ValueError('No eligible development resource probe cases')
    receipt={'status':'RESOURCE_PROBE_INCOMPLETE','frozen_input_id':payload['frozen_input_id'],
        'worker_result_sha256':file_sha256(out/'chunking_embedding_result.json'),
        'model_proof_sha256':file_sha256(proof_path),'model':proof['model'],'revision':proof['revision'],
        'device':device,'batch_size':2,'max_length':512,'seed':SEED,'torch_threads':4,
        'strategy':'hierarchical_256_32',
        'budgets':{'rss_bytes':rss_budget_bytes,'case_seconds':case_budget_seconds},'cases':[],
        'sampling':'First development query from up to3 distinct crops; longest original256-token anchor child views by character count, capped30',
        'limits':'Resource stress sample only; no correctness labels, quality effect or full-cohort latency estimate',
        'downloads':0,'provider_calls':0,'production_mutations':0}
    try:
        import torch
        torch.manual_seed(SEED);torch.set_num_threads(4)
        if device=='cuda:0': torch.cuda.reset_peak_memory_stats()
        receipt['memory_before_load']=memory_snapshot();tick=time.perf_counter()
        reranker=BgeCrossEncoder.from_snapshot(snapshot,revision=proof['revision'],file_proofs=proof['files'],
            execution_allowed=True,device=device,batch_size=2,max_length=512)
        receipt.update(load_and_checksum_seconds=time.perf_counter()-tick,model_config=reranker.config,
                       memory_after_load=memory_snapshot())
        receipt['versions']={name:__import__('importlib.metadata').metadata.version(name) for name in ('torch','transformers')}
        receipt['environment']={'python':sys.version,'platform':sys.platform,'logical_cpus':__import__('os').cpu_count()}
        for query,pool in cases:
            for k in (10,20,30):
                selected=pool[:k]
                if device=='cuda:0': torch.cuda.synchronize()
                tick=time.perf_counter();scored=reranker(query['question'],selected)
                if device=='cuda:0': torch.cuda.synchronize()
                seconds=time.perf_counter()-tick
                receipt['cases'].append({'qid':query['qid'],'split':'development','crop_id':query['crop_id'],
                    'candidate_k':k,'actual_candidates':len(scored),'chunk_ids':[r['chunk_id'] for r in selected],
                    'seconds':seconds,'memory':memory_snapshot()})
                print('RERANKER_RESOURCE_CASE',query['qid'],k,len(scored),seconds,flush=True)
                if seconds>case_budget_seconds: raise RuntimeError('RERANKER_CASE_RESOURCE_BUDGET_EXCEEDED')
                if receipt['cases'][-1]['memory']['VmHWM_bytes']>rss_budget_bytes:
                    raise RuntimeError('RERANKER_RAM_RESOURCE_BUDGET_EXCEEDED')
        receipt['memory_after']=memory_snapshot()
        receipt['cuda_peak_allocated_bytes']=torch.cuda.max_memory_allocated() if device=='cuda:0' else None
        receipt['cuda_peak_reserved_bytes']=torch.cuda.max_memory_reserved() if device=='cuda:0' else None
        full_grid=any(row['actual_candidates']==30 for row in receipt['cases'])
        receipt['status']='RESOURCE_GO_FOR_OFFLINE_EVALUATION_ONLY' if full_grid else 'RESOURCE_NO_GO_INCOMPLETE_30_CANDIDATE_PROBE'
    except Exception as exc:
        receipt.update(status='RESOURCE_NO_GO_OBSERVED_FAILURE',exception_type=type(exc).__name__,reason=str(exc))
        write_json(target,receipt);raise
    write_json(target,receipt)
    print('RERANKER_RESOURCE_RESULT',receipt['status'],flush=True)
    return receipt


def load_resource_approved_reranker(out,snapshot,proof_path,*,execution_allowed=False,device='cpu'):
    if execution_allowed is not True: raise RuntimeError('RERANKER_MODEL_EXECUTION_GATE_CLOSED')
    receipt_path=out/'reranker_resource_probe.json'
    receipt=json.loads(receipt_path.read_text(encoding='utf-8'))
    proof=json.loads(proof_path.read_text(encoding='utf-8'))
    if (receipt['status']!='RESOURCE_GO_FOR_OFFLINE_EVALUATION_ONLY'
        or receipt['worker_result_sha256']!=file_sha256(out/'chunking_embedding_result.json')
        or receipt['model_proof_sha256']!=file_sha256(proof_path) or receipt['revision']!=proof['revision']
        or receipt['device']!=device or receipt['batch_size']!=2 or receipt['max_length']!=512
        or receipt['strategy']!='hierarchical_256_32'):
        raise ValueError('Reranker resource gate not passed for these exact artifacts/settings')
    import torch
    from backend.app.services.unified_retrieval import BgeCrossEncoder
    torch.manual_seed(SEED);torch.set_num_threads(4)
    result=BgeCrossEncoder.from_snapshot(snapshot,revision=proof['revision'],file_proofs=proof['files'],
        execution_allowed=True,device=device,batch_size=2,max_length=512)
    if result.config!=receipt['model_config']: raise ValueError('Resource-tested reranker configuration changed')
    result.resource_receipt_sha256=file_sha256(receipt_path)
    return result


def evaluate_worker(corpus,out,report,model_path,qdrant_url,*,execution_allowed=False,qrels_path=None,
                    reranker_snapshot=None,reranker_proof_path=None,reranker_device='cpu',evaluation_profile='full',
                    development_smoke=False):
    """Read-only real-index ablation worker; never opens the execution gate."""
    if execution_allowed is not True: raise RuntimeError('RETRIEVAL_EVALUATION_EXECUTION_GATE_CLOSED')
    import sys
    if not sys.platform.startswith('linux'): raise RuntimeError('Use the isolated Linux research worker')
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    if bool(reranker_snapshot)!=bool(reranker_proof_path): raise ValueError('Both local reranker snapshot and proof are required')
    from urllib.parse import urlparse
    parsed=urlparse(qdrant_url)
    if parsed.scheme not in {'http','https'} or parsed.hostname not in {'localhost','127.0.0.1','qdrant'} or parsed.username:
        raise ValueError('Only the local read-only evaluation service is allowed')
    payload=read_gz(out/'worker_input.json.gz')
    result=json.loads((out/'chunking_embedding_result.json').read_text(encoding='utf-8'))
    verify_worker_artifacts(out,result)
    if result['frozen_input_id']!=payload['frozen_input_id'] or result['query_cohort_sha256']!=payload['query_cohort_sha256']:
        raise ValueError('Worker frozen cohort mismatch')
    manifest=json.loads((corpus/'corpus_manifest.json').read_text(encoding='utf-8'))
    if manifest.get('retrieval_frozen_input_id')!=payload['frozen_input_id']: raise ValueError('Canonical chunks not finalized')
    for name,proof in payload['files'].items():
        if name!='chunks.parquet' and file_sha256(corpus/name)!=proof['sha256']:
            raise ValueError('Current canonical differs from frozen ablation input')
    index=json.loads((report/'qdrant_evaluation_index.json').read_text(encoding='utf-8'))
    if (index['frozen_input_id']!=payload['frozen_input_id']
        or index['worker_result_sha256']!=file_sha256(out/'chunking_embedding_result.json')
        or index['chunk_corpus_sha256']!=file_sha256(corpus/'chunks.parquet')
        or index['model_config']!=result['model_config']): raise ValueError('Evaluation index receipt mismatch')
    expected_name=evaluation_collection_name(index['index_manifest_id'],result['model_config'])
    if index['collection']!=expected_name: raise ValueError('Evaluation collection identity mismatch')
    if model_path.name!=REVISION: raise ValueError('Tokenizer snapshot revision mismatch')
    for proof in payload['model_file_proofs']:
        path=model_path/proof['relative_path']
        if path.stat().st_size!=proof['bytes'] or file_sha256(path)!=proof['sha256']:
            raise ValueError('Pinned tokenizer/model artifact changed')
    import numpy as np
    from qdrant_client import QdrantClient
    from transformers import AutoTokenizer
    from backend.app.services.unified_retrieval import QdrantSearcher
    client=QdrantClient(url=qdrant_url,timeout=60)
    fingerprint=qdrant_points_fingerprint(client,index['collection'])
    if any(fingerprint[key]!=index['actual_payload_vector_fingerprint'][key]
           for key in ('points','payload_vector_sha256')): raise ValueError('Evaluation collection changed since indexing')
    tokenizer=AutoTokenizer.from_pretrained(str(model_path),local_files_only=True,trust_remote_code=False)
    if not tokenizer.is_fast: raise ValueError('Pinned fast tokenizer required for context counts')
    with np.load(out/'embedding_cache.npz',allow_pickle=False) as cache:
        vectors={str(key):vector for key,vector in zip(cache['keys'],cache['vectors'])}
    query_keys=json.loads((out/'worker_query_keys.json').read_text(encoding='utf-8'))
    if set(query_keys)!={q['qid'] for q in payload['queries']}: raise ValueError('Query vector cohort mismatch')
    permitted={key for variants in query_keys.values() for variant in variants.values() for key in variant['keys']}
    reranker=load_resource_approved_reranker(out,reranker_snapshot,reranker_proof_path,
        execution_allowed=True,device=reranker_device) if reranker_snapshot else None
    class CachedQuery:
        def encode_query(self,text):
            key=digest([result['model_config'],'query: '+text])
            if key not in permitted or key not in vectors: raise ValueError('Query absent from frozen E5 vector cache')
            vector=vectors[key]
            if vector.shape!=(768,) or not np.isfinite(vector).all() or not np.isclose(np.linalg.norm(vector),1,atol=1e-5):
                raise ValueError('Invalid cached E5 query vector')
            return vector.tolist()
    adapters={}
    def dense(plan,strategy,mode,limit):
        key=(strategy,mode)
        if key not in adapters:
            adapters[key]=QdrantSearcher(client,CachedQuery(),index['collection'],research=True,
                corpus_manifest_id=payload['frozen_input_id'],vector_name=mode,strategy=strategy)
        hits=adapters[key](plan,limit)
        if any(hit.get('model_config_hash')!=digest(result['model_config'])
               or hit.get('index_manifest_id')!=index['index_manifest_id'] for hit in hits):
            raise ValueError('Dense hit index/model identity changed')
        return hits
    qrels=[] if qrels_path is None else [json.loads(line) for line in qrels_path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    if evaluation_profile not in {'pipeline','full'}: raise ValueError('Unknown evaluation profile')
    configs=pipeline_configurations(result['strategies']) if evaluation_profile=='pipeline' else None
    if development_smoke and evaluation_profile!='pipeline': raise ValueError('Smoke mode requires the fixed pipeline profile')
    run_payload=development_smoke_payload(payload) if development_smoke else payload
    target_name=('pipeline_reranked' if reranker else 'pipeline_run')+('_smoke' if development_smoke else '')
    target=report/target_name if evaluation_profile=='pipeline' else report/'model_ablation'
    target.mkdir(parents=True,exist_ok=False)
    started=time.perf_counter()
    try:
        with gzip.open(target/'traces.jsonl.gz','wt',encoding='utf-8',compresslevel=6) as stream:
            summary=run_ablations(run_payload,read_gz(out/'worker_chunks.json.gz'),dense,
                lambda text:token_count(tokenizer,text),lambda row:stream.write(json.dumps(row,ensure_ascii=False)+'\n'),
                qrels=qrels,reranker=reranker,configurations=configs)
    except Exception as exc:
        write_json(target/'failure.json',{'status':'FAILED_NOT_A_COMPLETED_BENCHMARK',
            'exception_type':type(exc).__name__,'reason':str(exc),'frozen_input_id':payload['frozen_input_id'],
            'elapsed_seconds':time.perf_counter()-started,'production_mutations':0})
        raise
    after=qdrant_points_fingerprint(client,index['collection'])
    if after['payload_vector_sha256']!=fingerprint['payload_vector_sha256']:
        write_json(target/'failure.json',{'status':'FAILED_COLLECTION_DRIFT_DISCARD_PARTIAL_RUN',
            'before':fingerprint,'after':after,'frozen_input_id':payload['frozen_input_id']})
        raise ValueError('Evaluation collection changed during benchmark; discard partial run')
    import csv
    with (target/'metrics.csv').open('w',encoding='utf-8',newline='') as stream:
        rows=summary.pop('metrics');writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    summary.update(elapsed_seconds=time.perf_counter()-started,memory=memory_snapshot(),
        e5_new_embeddings=0,evaluation_profile=evaluation_profile,
        query_selection='ONE_EXISTING_DEVELOPMENT_QUERY_PER_CROP' if development_smoke else 'FULL_FROZEN_COHORT',
        executed_query_ids=[q['qid'] for q in run_payload['queries']],
        dense_backend='Actual isolated Qdrant named vectors; existing cached E5 query vectors',
        context_tokenizer={'model':MODEL,'revision':REVISION,'special_tokens':False,'concatenation':'two newline separators'},
        reranker_config=getattr(reranker,'config',None),collection_fingerprint_before=fingerprint,collection_fingerprint_after=after,
        reranker_resource_receipt_sha256=getattr(reranker,'resource_receipt_sha256',None),
        code_sha256={name:file_sha256(Path(__file__).resolve().parents[2]/name) for name in
            ('pipelines/knowledge/canonical_retrieval.py','backend/app/services/unified_retrieval.py','pipelines/knowledge/research_scoring.py')},
        worker_result_sha256=file_sha256(out/'chunking_embedding_result.json'),query_cohort_sha256=payload['query_cohort_sha256'],
        qrels_sha256=file_sha256(qrels_path) if qrels_path else None,seed=SEED,
        versions={name:__import__('importlib.metadata').metadata.version(name) for name in ('numpy','transformers','qdrant-client')},
        outputs={name:file_sha256(target/name) for name in ('traces.jsonl.gz','metrics.csv')})
    write_json(target/'experiment_manifest.json',summary)
    print('COMPLETED_ACTUAL_QDRANT_ABLATIONS',summary['trace_rows'],flush=True)


def audit_and_baseline(out,report):
    """Run actual SQL/BM25 engineering baselines without fabricated relevance.

    SQLite is an isolated relational baseline on the frozen eligible sections;
    its latency is never presented as PostgreSQL runtime latency. These are
    full-section baselines until the actual E5-tokenized worker is executed.
    """
    import sqlite3
    import numpy as np
    from dataclasses import asdict
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'backend'))
    from app.services.unified_retrieval import BM25,hard_filter,select_context,understand
    payload=read_gz(out/'worker_input.json.gz'); queries=payload['queries']
    dataset=Path('reports/rag_benchmark/dataset'); annotation={}
    for path in sorted(dataset.glob('qrels*.jsonl')):
        rows=[json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
        judged=[r for r in rows if r.get('grades') and r.get('reviewer_id') and r.get('reviewed_at')]
        annotation[path.name]={'rows':len(rows),'nonempty_grade_rows':sum(bool(r.get('grades')) for r in rows),
            'identified_reviewed_rows':len(judged),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    families=defaultdict(set); normalized_queries=defaultdict(list)
    for query in queries:
        families[query['family_id']].add(query['split'])
        normalized_queries[re.sub(r'\W+',' ',unicodedata.normalize('NFC',query['question']).casefold()).strip()].append(query)
    duplicates=[[r['qid'] for r in group] for group in normalized_queries.values() if len(group)>1]
    leak={family:sorted(splits) for family,splits in families.items() if len(splits)>1}
    audit={'query_count':len(queries),'query_cohort_sha256':payload['query_cohort_sha256'],
        'splits':dict(Counter(q['split'] for q in queries)),'families':len(families),
        'family_split_leakage':leak,'exact_normalized_question_duplicates':duplicates,'qrels':annotation,
        'gold_policy':'Empty grades are unannotated, not negative relevance. No human/author quality score is calculated.',
        'human_relevance_metrics':'NOT_AVAILABLE','silver_metrics':'NOT_AVAILABLE_NO_SILVER_LABELS_CREATED',
        'author_reviewed_metrics':'NOT_AVAILABLE','leakage_limit':'Family/exact-text screen only; human semantic query/source leakage review remains pending.'}
    write_json(report/'benchmark_cohort_audit.json',audit)
    section_map={s['section_id']:s for s in payload['sections']}
    records={}
    for section in payload['sections']:
        records[section['section_id']]={'chunk_id':section['section_id'],'source_id':section['source_id'],
            'source_version_id':section['source_version_id'],'section_id':section['section_id'],
            'text':section['raw_text'],'crop_ids':section['crop_ids'],'rights_status':section['rights_status'],
            'eligibility':'RESEARCH_RETRIEVAL_ONLY','scope':'SOURCE_STUDY_ONLY',
            'locator':json.loads(section['locator_json']),'evidence_ids':[],
            'query_applicability':'SOURCE_STUDY_CONTEXT_ONLY_NOT_AN_AGE_MATCH_OR_LOCAL_RULE'}
    ids=list(records); bm25=BM25([records[key]['text'] for key in ids])
    connection=sqlite3.connect(':memory:')
    connection.execute('CREATE TABLE eligible(section_id TEXT,crop_id TEXT,rights TEXT,review_status TEXT,PRIMARY KEY(section_id,crop_id))')
    connection.executemany('INSERT INTO eligible VALUES (?,?,?,?)',[(r['chunk_id'],crop,r['rights_status'],'REVIEWED')
        for r in records.values() for crop in r['crop_ids']]); connection.commit()
    results=defaultdict(list); errors=[]; trace_path=report/'section_baseline_traces.jsonl.gz'
    with gzip.open(trace_path,'wt',encoding='utf-8',compresslevel=6) as traces:
        for query in queries:
            for expansion in [False,True]:
                parse_start=time.perf_counter()
                try:
                    plan=understand(query['question'],crop_id=query['crop_id'],age_basis=query.get('age_basis'),age_days=query.get('age_days'),expand=expansion)
                except ValueError as exc:
                    errors.append({'qid':query['qid'],'expansion':expansion,'reason':str(exc)})
                    # Contradictory queries abstain but stay in the denominator.
                    plan=None
                parse_seconds=time.perf_counter()-parse_start
                ranking=[]; start=time.perf_counter()
                if plan:
                    scores=bm25.score(plan.expanded)
                    ranking=[dict(records[ids[i]],score=scores[i]) for i in sorted(range(len(ids)),key=lambda i:(-scores[i],ids[i]))
                        if scores[i]>0 and hard_filter(records[ids[i]],plan,research=True) is None]
                search_seconds=time.perf_counter()-start
                methods=[('BM25_FULL_SECTION',ranking,search_seconds)]
                if not expansion:
                    start=time.perf_counter()
                    sql_ids=connection.execute("SELECT section_id FROM eligible WHERE crop_id=? AND rights='VERIFIED_CC_BY_4_0' AND review_status='REVIEWED' ORDER BY section_id",
                        (plan.crop_id if plan else None,)).fetchall()
                    sql_rows=[dict(records[row[0]],score=0.0) for row in sql_ids]
                    methods.append(('SQLITE_SCOPE_FULL_SECTION',sql_rows,time.perf_counter()-start))
                for method,ranked,latency in methods:
                    for candidate_k in [10,20,30]:
                        for context_k in [3,6,10]:
                            tick=time.perf_counter()
                            selected=select_context(ranked[:candidate_k],plan,context_k,research=True) if plan else []
                            seconds=latency+parse_seconds+time.perf_counter()-tick
                            hashes=[digest(re.sub(r'\s+',' ',r['text']).strip()) for r in selected]
                            violation=sum(hard_filter(r,plan,research=True) is not None for r in selected) if plan else 0
                            locator_valid=sum(bool(section_map[r['section_id']]['raw_text']==r['text'] and r['locator']) for r in selected)
                            row={'qid':query['qid'],'split':query['split'],'family_id':query['family_id'],'method':method,
                                'expansion':expansion,'candidate_k':candidate_k,'context_k':context_k,
                                'selected_section_ids':[r['section_id'] for r in selected],
                                'returned':len(selected),'scope_violations':violation,'locator_valid':locator_valid,
                                'duplicate_contexts':len(hashes)-len(set(hashes)),'latency_seconds':seconds,
                                'context_unicode_words':sum(len(re.findall(r'\w+',r['text'])) for r in selected),
                                'context_e5_tokens':None,'precision_at_k':None,'recall_at_k':None,'mrr':None,'ndcg':None,
                                'query_trace':asdict(plan) if plan else {'original':query['question'],'status':'ABSTAIN_SCOPE_CONTRADICTION'}}
                            traces.write(json.dumps(row,ensure_ascii=False)+'\n')
                            results[(method,expansion,candidate_k,context_k)].append(row)
    connection.close(); metrics=[]
    for (method,expansion,candidate_k,context_k),rows in results.items():
        total=sum(r['returned'] for r in rows)
        metrics.append({'method':method,'expansion':expansion,'candidate_k':candidate_k,'context_k':context_k,
            'queries':len(rows),'nonempty_queries':sum(r['returned']>0 for r in rows),
            'scope_violation_rate':sum(r['scope_violations'] for r in rows)/total if total else None,
            'duplicate_context_rate':sum(r['duplicate_contexts'] for r in rows)/total if total else None,
            'structural_locator_validity':sum(r['locator_valid'] for r in rows)/total if total else None,
            'latency_p50_ms':float(np.percentile([r['latency_seconds'] for r in rows],50)*1000),
            'latency_p95_ms':float(np.percentile([r['latency_seconds'] for r in rows],95)*1000),
            'context_unicode_words_p50':float(np.percentile([r['context_unicode_words'] for r in rows],50)),
            'context_e5_tokens':None,'precision_at_k':None,'recall_at_k':None,'mrr':None,'ndcg':None})
    import csv
    with (report/'section_baseline_metrics.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(metrics[0]));writer.writeheader();writer.writerows(metrics)
    write_json(report/'section_baseline_result.json',{'status':'EXPERIMENTAL_ENGINEERING_ONLY',
        'frozen_input_id':payload['frozen_input_id'],'query_cohort_sha256':payload['query_cohort_sha256'],
        'sections':len(records),'sources':len(payload['sources']),'crop_counts':dict(Counter(c for r in records.values() for c in r['crop_ids'])),
        'trace_rows':sum(len(rows) for rows in results.values()),'configurations':len(metrics),'query_scope_errors':errors,
        'relevance_metrics':'NOT_AVAILABLE_UNANNOTATED_QRELS','dense_reranker':'NOT_EXECUTED_CONTAINER_PERMISSION_REJECTED',
        'limitations':['Full-section baseline; not E5-token child-chunk benchmark','SQLite in-memory scope query; not PostgreSQL performance',
            'Source study context is not proof of exact age, cultivation or local applicability',
            'Unicode word counts are not E5 tokenizer counts','Nonempty results do not establish answer correctness'],
        'code_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'production_mutations':0})
    print(json.dumps({'configs':len(metrics),'trace_rows':sum(len(rows) for rows in results.values()),'scope_errors':len(errors),'qrels':annotation}),flush=True)


def render_baseline_figure(report):
    """Render measured engineering results; never substitute them for relevance."""
    import csv
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    result=json.loads((report/'section_baseline_result.json').read_text(encoding='utf-8'))
    with (report/'section_baseline_metrics.csv').open(encoding='utf-8-sig',newline='') as stream:
        rows=[r for r in csv.DictReader(stream) if r['candidate_k']=='20' and r['context_k']=='6']
    order=[('BM25_FULL_SECTION','False','BM25 raw'),('BM25_FULL_SECTION','True','BM25 expanded'),
           ('SQLITE_SCOPE_FULL_SECTION','False','SQLite scope')]
    chosen=[next(r for r in rows if r['method']==method and r['expansion']==expand) for method,expand,_ in order]
    if any(int(r['queries'])!=300 for r in chosen): raise ValueError('Expected unchanged 300-query cohort')
    colors=['#507e98','#276552','#8a8e93'];labels=[name for _,_,name in order]
    with plt.rc_context({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,
                         'axes.spines.right':False,'figure.dpi':150,'savefig.dpi':300}):
        fig,(left,right)=plt.subplots(1,2,figsize=(10.5,4.6),gridspec_kw={'wspace':.65})
        for index,(row,color) in enumerate(zip(chosen,colors)):
            count=int(row['nonempty_queries']);left.barh(index,count,color=color,height=.52)
            left.text(count+4,index,f'{count}/300',va='center',fontsize=10)
            p50=float(row['latency_p50_ms']);p95=float(row['latency_p95_ms'])
            right.plot([p50,p95],[index,index],color=color,lw=2.2)
            right.scatter([p50],[index],color=color,s=42,zorder=3)
            right.scatter([p95],[index],color=color,s=48,marker='|',zorder=3)
            right.annotate(f'{p50:.1f} / {p95:.1f}',(p95,index),xytext=(5,0),textcoords='offset points',va='center',fontsize=9)
        for ax in [left,right]:
            ax.set_yticks(range(3),labels);ax.invert_yaxis();ax.set_ylim(2.6,-.6)
            ax.grid(axis='x',alpha=.18);ax.set_axisbelow(True);ax.spines['left'].set_visible(False);ax.tick_params(axis='y',length=0,pad=8)
        left.set_xlim(0,355);left.set_xticks([0,100,200,300]);left.set_xlabel('Queries with at least one returned section')
        right.set_xlim(0,max(float(r['latency_p95_ms']) for r in chosen)*1.55);right.set_xlabel('Latency, ms (dot p50 / tick p95)')
        left.set_title('Retrieval availability',loc='left',fontweight='bold');right.set_title('Measured shared-host latency',loc='left',fontweight='bold')
        fig.suptitle('Full-section retrieval: engineering results only',x=.08,ha='left',fontsize=14,fontweight='bold')
        fig.subplots_adjust(left=.15,right=.95,top=.8,bottom=.27)
        fig.text(.08,.12,f"{result['sections']} eligible sections · {result['sources']} works · 300 frozen queries · candidates 20 / context 6",fontsize=10)
        fig.text(.08,.065,'Unannotated qrels: correctness metrics unavailable. Parsing + search + context; concurrent read-only audits.',fontsize=9,color='#50555b')
        target=report/'section_baseline_engineering.png';fig.savefig(target,facecolor='white');plt.close(fig)
    write_json(report/'figure_provenance.json',{'figure':target.name,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
        'source_metrics_sha256':hashlib.sha256((report/'section_baseline_metrics.csv').read_bytes()).hexdigest(),
        'frozen_input_id':result['frozen_input_id'],'matplotlib_version':matplotlib.__version__,
        'scope':'Measured query availability and shared-host p50/p95 only; no relevance/quality improvement claim',
        'render_code_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
    print('RENDERED_ENGINEERING_FIGURE',target,flush=True)


LIVE_CANDIDATE_MODULES=('app.services.agronomy.decision','app.services.unified_retrieval')
LIVE_DEPENDENCIES=(
    'app.core.config','app.core.database','app.models.entities','app.schemas.common','app.schemas.chat',
    'app.schemas.weather','app.schemas.hourly_weather','app.services.agronomy.knowledge',
    'app.services.agronomy.editor','app.services.agronomy.explanation','app.services.agronomy.presentation',
    'app.services.agronomy.lifecycle','app.services.agronomy.planning','app.services.agro_rag_v2.curated',
    'app.services.agro_rag_v2.retrieval','app.repositories.weather','app.services.weather.context')


def prepare_live_acceptance(root,out):
    """Freeze a small in-memory SQL/coordinator probe; does not run Docker/models."""
    root=Path(root).resolve();out=Path(out);out.mkdir(parents=True,exist_ok=True)
    candidate={name:(root/'backend'/Path(*name.split('.'))).with_suffix('.py').read_text(encoding='utf-8')
               for name in LIVE_CANDIDATE_MODULES}
    dependencies={name:file_sha256((root/'backend'/Path(*name.split('.'))).with_suffix('.py')) for name in LIVE_DEPENDENCIES}
    cases=[]
    for crop in sorted(CROP_NAMES):
        for basis in (None,'DAS','DAT'):
            age=f' 15 {basis}' if basis else ''
            cases.append({'case_id':f'{crop}-{basis or "UNSPECIFIED"}',
                'question':CROP_NAMES[crop]+age+' temperature rain wind; does this mean water stress?',
                'expected_outcome':'ENGINE_EVALUATED' if basis else 'REJECT_UNSPECIFIED_FARM_AGE',
                'crop_context':{'crop_id':crop,'production_system':'upland','age_basis':basis,
                                'age_days':15 if basis else None,'production_goal':'leaf'}})
    worker_source=Path(__file__).read_text(encoding='utf-8')
    payload={'schema_version':1,'prepared_at':datetime.now(timezone.utc).isoformat(),
        'purpose':'READ_ONLY_CURRENT_SQL_AND_PERSISTED_WEATHER_COORDINATOR_ENGINEERING_PROBE',
        'candidate_sources':candidate,'candidate_sha256':{k:hashlib.sha256(v.encode()).hexdigest() for k,v in candidate.items()},
        'dependency_sha256':dependencies,'cases':cases,'cases_sha256':digest(cases),
        'worker_source':worker_source,'worker_sha256':hashlib.sha256(worker_source.encode()).hexdigest(),
        'no_models_or_providers':True,'no_publication_or_route_changes':True}
    target=out/'worker_input.json.gz'
    if target.exists(): raise FileExistsError('Do not overwrite a prepared live-probe transport')
    with gzip.open(target,'wt',encoding='utf-8') as stream:json.dump(payload,stream,ensure_ascii=False)
    print(json.dumps({'path':str(target),'sha256':file_sha256(target),'cases':len(cases),
                      'execution':'NOT_EXECUTED','models':0,'publication_writes':0}),flush=True)


def live_acceptance_checks(result,eligible_ids,weather_unchanged):
    """Engineering invariants only; never a relevance or agronomic quality label."""
    context=result['context'];decision=result['decision'];selection=decision['knowledge_selection']
    allowed=set(eligible_ids);chosen=set(selection['fact_ids'])
    actual={row['fact_id'] for row in decision['engine'].get('knowledge_references',[])}
    return {'selected_ids_current_sql_eligible':chosen<=allowed,
        'engine_references_selected_sql_only':actual<=chosen,
        'retrieved_ids_selected':set(context['retrieved_fact_ids'])<=chosen,
        'no_provider_output':result['validation']=='PROVIDER_NOT_CALLED' and result['wording'] is None,
        'no_soil_inputs':decision['engine'].get('reasoning_trace',{}).get('soil_inputs_used') is False,
        'forecast_horizon_preserved':context['forecast_horizon_days']==15,
        'weather_input_unchanged':weather_unchanged,'rendered_answer_present':bool(result.get('answer'))}


def live_acceptance_worker(payload):
    """Run candidate code in this process only against server-enforced read-only SQL.

    Bootstrap supplies this module from a frozen transport. Only the two named
    RAG candidate modules may be replaced in memory. All other dependency files
    must match the preparation hashes, including unchanged Weather readers.
    No server module files, routes, release data or model caches are written.
    """
    import importlib.util
    import sys
    import types
    from datetime import timedelta
    if (payload.get('schema_version')!=1 or payload.get('no_models_or_providers') is not True
        or payload.get('no_publication_or_route_changes') is not True
        or set(payload.get('candidate_sources',{}))!=set(LIVE_CANDIDATE_MODULES)
        or set(payload.get('dependency_sha256',{}))!=set(LIVE_DEPENDENCIES)
        or digest(payload.get('cases'))!=payload.get('cases_sha256')):
        raise ValueError('Invalid frozen read-only probe contract')
    deployed={};drift=[]
    for name,expected in payload['dependency_sha256'].items():
        spec=importlib.util.find_spec(name);path=Path(spec.origin) if spec and spec.origin else None
        actual=file_sha256(path) if path and path.is_file() else None
        deployed[name]=actual
        if actual!=expected:drift.append(name)
    if drift:return {'status':'DEPENDENCY_DRIFT_NO_PROBE_EXECUTED','mismatched_modules':drift,'deployed_sha256':deployed}
    memory=[]
    for name in LIVE_CANDIDATE_MODULES:
        source=payload['candidate_sources'][name];actual=hashlib.sha256(source.encode()).hexdigest()
        if actual!=payload['candidate_sha256'][name]:raise ValueError('Candidate transport code drift')
        spec=importlib.util.find_spec(name);path=Path(spec.origin) if spec and spec.origin else None
        deployed[name]=file_sha256(path) if path and path.is_file() else None
        module=types.ModuleType(name);module.__file__=str(path or ('<in-memory-'+name+'>'))
        module.__package__=name.rpartition('.')[0];sys.modules[name]=module
        exec(compile(source,'<candidate:'+name+':'+actual+'>','exec'),module.__dict__)
        setattr(sys.modules[name.rpartition('.')[0]],name.rpartition('.')[2],module)
        memory.append(name)
    from sqlalchemy import select,text
    from app import models
    from app.core.config import get_settings
    from app.core.database import SessionLocal
    from app.repositories.weather import WeatherRepository
    from app.services.weather.context import WeatherContextService
    from app.services.unified_retrieval import PostgresAuthority,BM25Searcher,build_integrated_pipeline,understand
    from app.services.rag import retrieval as legacy_retrieval
    from app.services.agro_rag_v2 import retrieval as v2_retrieval
    forbidden_calls=[]
    def forbidden(*args,**kwargs):
        forbidden_calls.append('MODEL_OR_PROVIDER_ATTEMPT');raise RuntimeError('Models/providers forbidden in read-only acceptance')
    legacy_retrieval.get_embedder=forbidden;v2_retrieval.get_embedder=forbidden
    settings=get_settings();release=settings.rag_v2_release_id
    table_names=('AgroSource','AgroSourceVersion','AgroEvidence','AgroFact','CropProfile',
                 'CropGrowthStage','CropEnvironmentRequirement','CropCarePractice','AgroIngestRun','Document')
    def inventory(session):
        hashes={};counts={}
        for name in table_names:
            model=getattr(models,name);rows=sorted([dict(row) for row in session.execute(select(model.__table__)).mappings()],key=digest)
            hashes[model.__tablename__]=digest(rows);counts[model.__tablename__]=len(rows)
        weather={n:session.scalar(text('SELECT count(*) FROM '+n)) for n in ('forecast_runs','forecast_values','weather_grids')}
        return {'table_sha256':hashes,'table_counts':counts,'weather_counts':weather}
    def readonly(session):
        session.execute(text('SET TRANSACTION ISOLATION LEVEL READ COMMITTED, READ ONLY'))
        return {key:session.scalar(text('SHOW '+key)) for key in ('transaction_read_only','transaction_isolation')}
    traces=[];failures=[];started=datetime.now(timezone.utc).isoformat();current=datetime.now(timezone.utc).replace(microsecond=0)
    with SessionLocal() as session:
        mode=readonly(session)
        if mode!={'transaction_read_only':'on','transaction_isolation':'read committed'}:raise ValueError('SQL read-only mode not enforced')
        before=inventory(session);service=WeatherContextService(WeatherRepository(session));area=service.bounds
        latitude=(area['south']+area['north'])/2;longitude=(area['west']+area['east'])/2
        weather=service.get_context(latitude,longitude,current,current+timedelta(days=15))
        weather_hash=digest(weather.model_dump(mode='json'));authority=PostgresAuthority(session,release)
        for case in payload['cases']:
            for method in ('SQL_ONLY','SQL_BM25_RRF','SQL_BM25_REGISTERED_SECTIONS_RRF'):
                tick=time.perf_counter()
                try:
                    plan=understand(case['question'],**case['crop_context']);snapshot=authority(plan)
                    searchers=({'bm25':BM25Searcher(snapshot['records'],release_id=release)} if method!='SQL_ONLY' else {})
                    pipe=build_integrated_pipeline(session,release,searchers=searchers,enabled=True,
                        wording_enabled=False,gemini_client_factory=forbidden,
                        full_section_search=method=='SQL_BM25_REGISTERED_SECTIONS_RRF')
                    result=pipe.run(case['question'],crop_context=case['crop_context'],weather={'mos':weather,'hourly':None})
                    fresh=authority(plan)
                    checks=live_acceptance_checks(result,fresh['eligible_fact_ids'],digest(weather.model_dump(mode='json'))==weather_hash)
                    checks['expected_engine_outcome']=case['expected_outcome']=='ENGINE_EVALUATED'
                    context=result['context'];packet=result['decision']
                    checks['no_unapproved_section_context']=bool(fresh['published_sections']) or not any(
                        row.get('context_binding')=='PUBLISHED_FULL_SECTION_EXACT_SPAN' for row in context['evidence'])
                    row={'case_id':case['case_id'],'method':method,'query_trace':context['query_trace'],
                        'checks':checks,'passed':all(checks.values()),'latency_seconds':time.perf_counter()-tick,
                        'eligible_sql_facts':len(fresh['eligible_fact_ids']),'published_full_sections':len(fresh['published_sections']),
                        'selected_fact_ids':packet['knowledge_selection']['fact_ids'],
                        'retrieved_fact_ids':context['retrieved_fact_ids'],'evidence_contexts':len(context['evidence']),
                        'parent_contexts':len(context['parent_context']),'engine_status':packet['engine'].get('status'),
                        'weather_comparison_count':len(packet['engine'].get('weather_comparisons',[])),
                        'care_recommendation_count':len(packet['engine'].get('care_recommendations',[])),
                        'answer_sha256':digest(result['answer']),'precision_at_k':None,'recall_at_k':None,'mrr':None,'ndcg':None}
                    traces.append(row)
                    if not row['passed']:failures.append({'case_id':case['case_id'],'method':method,'checks':checks})
                except Exception as error:
                    expected=(case['expected_outcome']=='REJECT_UNSPECIFIED_FARM_AGE' and type(error) is ValueError
                        and str(error)=='Farm age, age basis and production system required for Decision Engine integration')
                    if expected:
                        traces.append({'case_id':case['case_id'],'method':method,'passed':True,
                            'outcome':'REJECTED_UNSPECIFIED_FARM_AGE_AS_EXPECTED','error_type':'ValueError',
                            'latency_seconds':time.perf_counter()-tick,'eligible_sql_facts':len(snapshot['eligible_fact_ids']),
                            'published_full_sections':len(snapshot['published_sections'])})
                        continue
                    # Exception classes/case IDs only: never expose connection
                    # strings, keys, SQL parameters or user data in error text.
                    failures.append({'case_id':case['case_id'],'method':method,'error_type':type(error).__name__})
        session.rollback()
    with SessionLocal() as session:
        after_mode=readonly(session);after=inventory(session);session.rollback()
    unchanged=before==after
    if not unchanged:failures.append({'kind':'LIVE_SQL_STATE_CHANGED_DURING_PROBE_EXTERNAL_CHANGE_NOT_ATTRIBUTED'})
    if forbidden_calls:failures.append({'kind':'FORBIDDEN_MODEL_OR_PROVIDER_ATTEMPT'})
    if len(traces)!=len(payload['cases'])*3:failures.append({'kind':'INCOMPLETE_CASE_RESULTS'})
    return {'status':'LIVE_READ_ONLY_SQL_COORDINATOR_ENGINEERING_PASS' if not failures else 'LIVE_PROBE_FAILED_OR_INCOMPLETE',
        'started_at':started,'completed_at':datetime.now(timezone.utc).isoformat(),'release_id':release,
        'sql_transaction':mode,'after_sql_transaction':after_mode,'before':before,'after':after,'sql_state_unchanged':unchanged,
        'candidate_modules_loaded_in_memory_only':memory,'candidate_sha256':payload['candidate_sha256'],
        'deployed_module_sha256':deployed,'dependency_sha256':payload['dependency_sha256'],'worker_sha256':payload['worker_sha256'],
        'cases_sha256':payload['cases_sha256'],'cases':len(payload['cases']),'completed_traces':len(traces),'traces':traces,'failures':failures,
        'persisted_weather':{'status':weather.status,'coverage':weather.coverage,'values':len(weather.values),
            'grid_id':weather.grid_id,'forecast_run_id':weather.forecast_run_id,'requested_start':weather.requested_start,
            'requested_end':weather.requested_end,'query_latitude':latitude,'query_longitude':longitude,
            'response_sha256':weather_hash,'source':'UNCHANGED_DEPLOYED_WEATHER_CONTEXT_SQL_READER','hourly_context':'NOT_REQUESTED_NO_PROVIDER'},
        'attempted_model_or_provider_calls':len(forbidden_calls),'new_embeddings':0,'model_downloads':0,
        'sql_write_statements':0,'publication_writes':0,'runtime_route_changes':0,'server_files_written':0,
        'limits':['SQL/BM25 excerpt path with real current SQL and persisted Weather reader; not a full-section/dense/model benchmark',
            'No relevance labels or agronomic accuracy claim; missing current forecasts remain missing',
            'Candidate modules exist only in the separate probe process; deployed API continues using its previous code',
            'No section approvals,full-section publication/import,provider wording or full end-to-end production acceptance']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','encode-worker','finalize','audit-baseline','index-evaluation','probe-reranker','acquire-reranker','evaluate-worker','search-worker','render-baseline','prepare-live-acceptance'])
    parser.add_argument('--corpus',type=Path,default=Path('data/agri_rag/canonical'))
    parser.add_argument('--out',type=Path,default=Path('.runtime/canonical_retrieval'))
    parser.add_argument('--report',type=Path,default=Path('reports/agricultural_canonical'))
    parser.add_argument('--model-path',type=Path,default=Path('/home/app/.cache/huggingface/hub/models--intfloat--multilingual-e5-base/snapshots')/REVISION)
    parser.add_argument('--qdrant-url',default='http://localhost:6333')
    parser.add_argument('--allow-model-execution',action='store_true')
    parser.add_argument('--allow-model-download',action='store_true')
    parser.add_argument('--qrels',type=Path)
    parser.add_argument('--reranker-model-path',type=Path)
    parser.add_argument('--reranker-proof',type=Path)
    parser.add_argument('--reranker-device',choices=['cpu','cuda:0'],default='cpu')
    parser.add_argument('--evaluation-profile',choices=['pipeline','full'],default='pipeline',
                        help='pipeline: one fixed configuration per adapter; full: research ablation grid')
    parser.add_argument('--development-smoke',action='store_true',help='One frozen development question per crop; no quality benchmark')
    parser.add_argument('--question')
    parser.add_argument('--crop',choices=list(CROP_NAMES))
    args=parser.parse_args()
    if args.command=='prepare': prepare(args.corpus,args.out)
    elif args.command=='prepare-live-acceptance': prepare_live_acceptance(Path.cwd(),args.out)
    elif args.command=='encode-worker': encode_worker(args.out,args.model_path,execution_allowed=args.allow_model_execution)
    elif args.command=='finalize': finalize(args.corpus,args.out,args.report)
    elif args.command=='audit-baseline': audit_and_baseline(args.out,args.report)
    elif args.command=='render-baseline': render_baseline_figure(args.report)
    elif args.command=='index-evaluation': index_evaluation(args.corpus,args.out,args.report,args.qdrant_url)
    elif args.command=='acquire-reranker': acquire_reranker(args.out,download_allowed=args.allow_model_download)
    elif args.command=='search-worker': search_worker(args.corpus,args.out,args.report,args.model_path,args.qdrant_url,
        args.question,args.crop,execution_allowed=args.allow_model_execution,
        reranker_snapshot=args.reranker_model_path,reranker_proof_path=args.reranker_proof)
    elif args.command=='evaluate-worker': evaluate_worker(args.corpus,args.out,args.report,args.model_path,args.qdrant_url,
        execution_allowed=args.allow_model_execution,qrels_path=args.qrels,
        reranker_snapshot=args.reranker_model_path,reranker_proof_path=args.reranker_proof,reranker_device=args.reranker_device,
        evaluation_profile=args.evaluation_profile,development_smoke=args.development_smoke)
    elif args.command=='probe-reranker':
        if args.reranker_model_path is None or args.reranker_proof is None:
            parser.error('probe-reranker requires --reranker-model-path and --reranker-proof')
        probe_reranker(args.out,args.reranker_model_path,args.reranker_proof,
            execution_allowed=args.allow_model_execution,device=args.reranker_device)


if __name__=='__main__': main()
