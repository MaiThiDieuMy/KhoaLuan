"""Canonical agricultural research corpus, dependency audit and guarded cleanup.

PostgreSQL remains authoritative for published runtime knowledge. This module
only changes the isolated canonical research store unless a guarded local-file
cleanup is explicitly invoked. Weather files and production services are never
cleanup targets.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import unicodedata


ROOT = Path(__file__).resolve().parents[2] if len(Path(__file__).resolve().parents)>2 else Path.cwd()
CANONICAL = Path('data/agri_rag/canonical')
REPORT = Path('reports/agricultural_canonical')
INPUT = Path('reports/agricultural_corpus_expansion/deep_extraction_20261126_run05')


def now():
    return datetime.now(timezone.utc).isoformat()


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf-8')


def sha(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):
            result.update(block)
    return result.hexdigest()


def digest(value):
    return hashlib.sha256(dumps(value).encode('utf-8')).hexdigest()


def parquet(path, records, schema=None):
    import pyarrow as pa
    import pyarrow.parquet as pq
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    table=pa.Table.from_pylist(records,schema=schema)
    pq.write_table(table,path,compression='zstd',version='2.6')


def inside(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def rag_path(relative):
    text=str(relative).replace('\\','/').lower()
    return (text.startswith(('data/agri_rag/','configs/rag_sources/','pipelines/knowledge/',
                             'reports/agricultural_','reports/rag_','agro_rag_complete_research/'))
            or text.startswith('.runtime/') and any(text.split('/')[1].startswith(p) for p in
                    ('corpus_','canonical_','rag_','agro_curated','agronomy_','reference_advisory','response_quality')))


def allocated_size(path, stat):
    """Measure NTFS allocation separately from logical size and hardlinks.

    GetCompressedFileSizeW alone returns logical size for ordinary files; it
    cannot prove physical savings. FILE_STANDARD_INFO.AllocationSize is used.
    Filesystem metadata and Docker virtual-disk reclamation remain separate.
    """
    if os.name=='nt':
        from ctypes import wintypes
        class StandardInfo(ctypes.Structure):
            _fields_=[('allocation',ctypes.c_longlong),('end_of_file',ctypes.c_longlong),
                      ('links',wintypes.DWORD),('delete_pending',wintypes.BOOLEAN),('directory',wintypes.BOOLEAN)]
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        create=kernel.CreateFileW; create.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]; create.restype=wintypes.HANDLE
        get=kernel.GetFileInformationByHandleEx; get.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]; get.restype=wintypes.BOOL
        close=kernel.CloseHandle; close.argtypes=[wintypes.HANDLE]; close.restype=wintypes.BOOL
        handle=create(str(path),0x80,7,None,3,0,None)
        if handle==ctypes.c_void_p(-1).value: return None
        try:
            info=StandardInfo()
            return info.allocation if get(handle,1,ctypes.byref(info),ctypes.sizeof(info)) else None
        finally:
            close(handle)
    return getattr(stat,'st_blocks',0)*512 if hasattr(stat,'st_blocks') else None


def storage_audit(root, report, label='before'):
    root=root.resolve(); report=report.resolve()
    target=report/f'storage_{label}.parquet'
    if target.exists(): raise FileExistsError('Do not overwrite an audit baseline: '+str(target))
    tracked=set(subprocess.check_output(['git','ls-files','-z'],cwd=root).decode('utf-8').split('\0'))
    ignored=set(subprocess.check_output(['git','ls-files','--others','--ignored','--exclude-standard','-z'],cwd=root).decode('utf-8').split('\0'))
    entries=[]; errors=[]; seen_ids=set()
    roots=[('WORKSPACE',root)]
    for cache in [Path.home()/'.cache/huggingface',Path.home()/'.cache/torch',Path.home()/'.cache/sentence_transformers']:
        if cache.exists() and not inside(cache,root): roots.append(('EXTERNAL_MODEL_CACHE',cache))
    start=time.perf_counter()
    for scope,base in roots:
        for directory,dirs,files in os.walk(base,followlinks=False):
            dirs[:]=[d for d in dirs if not Path(directory,d).is_symlink() and inside(Path(directory,d),base)]
            for name in files:
                path=Path(directory,name)
                try:
                    st=path.stat(follow_symlinks=False)
                    if path.is_symlink(): continue
                    relative=path.relative_to(root).as_posix() if scope=='WORKSPACE' else str(path)
                    key=(st.st_dev,st.st_ino)
                    allocated=allocated_size(path,st)
                    unique=key not in seen_ids; seen_ids.add(key)
                    git_class='TRACKED' if relative in tracked else 'IGNORED' if relative in ignored else 'UNTRACKED'
                    if relative.startswith('.git/'): git_class='GIT_METADATA'
                    if scope!='WORKSPACE': git_class='EXTERNAL_CACHE'
                    category=('MODEL_CACHE' if scope!='WORKSPACE' else 'RAW' if '/raw/' in relative else
                              'GENERATED_REPORT' if relative.startswith('reports/') else 'CACHE' if relative.startswith('.runtime/') else
                              'PROCESSED' if relative.startswith('data/') else 'CODE_CONFIG_OR_OTHER')
                    group='/'.join(relative.split('/')[:2]) if scope=='WORKSPACE' else str(base)
                    entries.append({'path':str(path.resolve()),'relative_path':relative,'scope':scope,'group':group,
                        'git_class':git_class,'category':category,'rag_related':rag_path(relative) if scope=='WORKSPACE' else True,
                        'logical_bytes':st.st_size,'allocated_bytes':allocated,'unique_allocated_bytes':allocated if unique else 0,
                        'file_id':str(st.st_dev)+':'+str(st.st_ino),'hardlink_count':st.st_nlink,
                        'mtime_ns':st.st_mtime_ns,'protected_weather':relative.startswith(('data/weather/','reports/weather','artifacts/weather/'))})
                    if len(entries)%20000==0: print('AUDIT_FILES',len(entries),flush=True)
                except OSError as error:
                    errors.append({'path':str(path),'error':type(error).__name__+':'+str(error)})
    parquet(target,entries)
    grouped=defaultdict(lambda:Counter(files=0,logical_bytes=0,unique_allocated_bytes=0,rag_logical_bytes=0))
    for row in entries:
        r=grouped[row['group']]; r['files']+=1; r['logical_bytes']+=row['logical_bytes']; r['unique_allocated_bytes']+=row['unique_allocated_bytes'] or 0
        if row['rag_related']: r['rag_logical_bytes']+=row['logical_bytes']
    totals={key:sum((r.get(key) or 0) for r in entries) for key in ('logical_bytes','unique_allocated_bytes')}
    summary={'captured_at':now(),'label':label,'root':str(root),'files':len(entries),'totals':totals,
        'workspace':{key:sum((r.get(key) or 0) for r in entries if r['scope']=='WORKSPACE') for key in totals},
        'rag':{key:sum((r.get(key) or 0) for r in entries if r['rag_related']) for key in totals},
        'git_classes':{kind:{'files':sum(r['git_class']==kind for r in entries),'logical_bytes':sum(r['logical_bytes'] for r in entries if r['git_class']==kind)} for kind in sorted({r['git_class'] for r in entries})},
        'groups':dict(sorted(((k,dict(v)) for k,v in grouped.items()),key=lambda kv:-kv[1]['logical_bytes'])),
        'volume_usage':dict(zip(('total_bytes','used_bytes','free_bytes'),shutil.disk_usage(root))),
        'allocation_method':'FILE_STANDARD_INFO.AllocationSize, deduplicated by volume/file ID; excludes MFT metadata' if os.name=='nt' else 'st_blocks*512; unique file IDs',
        'units':{'MB':1000000,'GB':1000000000,'GiB':1073741824},'errors':errors,'elapsed_seconds':time.perf_counter()-start}
    write(report/f'storage_{label}.json',summary)
    print(dumps({k:summary[k] for k in ('files','totals','workspace','rag','git_classes','elapsed_seconds')}),flush=True)
    print(dumps({'largest_groups':list(summary['groups'].items())[:15],'errors':len(errors)}),flush=True)


def service_audit(root, out, summary_only=False):
    """Read-only PG/S3/Qdrant inventory; write only small local audit receipts."""
    sys.path.insert(0,str(root/'backend'))
    from sqlalchemy import select, text
    from app.core.database import SessionLocal
    from app.core.config import get_settings
    from app.services.object_store import ObjectStore
    from app import models
    from qdrant_client import QdrantClient
    settings=get_settings(); out.mkdir(parents=True,exist_ok=False)
    import importlib.metadata
    model_root=Path('/home/app/.cache/huggingface/hub')
    cached=[]
    for path in model_root.glob('models--*/snapshots/*'):
        files=[]
        for file in path.rglob('*'):
            if file.is_file(): files.append({'relative_path':str(file.relative_to(path)),'physical_path':str(file.resolve()),'bytes':file.stat().st_size,'sha256':sha(file)})
        cached.append({'snapshot_path':str(path),'model_cache':path.parent.parent.name,'revision':path.name,'files':files})
    write(out/'model_cache_inventory.json',{'models':cached,'dependencies':{p:importlib.metadata.version(p) for p in ['torch','transformers','sentence-transformers','qdrant-client','sqlalchemy']}})
    names=['AgroSource','AgroSourceVersion','AgroEvidence','AgroFact','CropProfile',
           'CropGrowthStage','CropEnvironmentRequirement','CropCarePractice','AgroIngestRun','Document']
    tables={}
    with SessionLocal() as session:
        session.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        for name in names:
            model=getattr(models,name)
            tables[model.__tablename__]=sorted([dict(r) for r in session.execute(select(model.__table__)).mappings()],key=dumps)
        weather_counts={name:session.scalar(text('SELECT count(*) FROM '+name)) for name in ['forecast_runs','forecast_values','weather_grids']}
        session.rollback()
    if not summary_only: write(out/'tables.json',tables)
    store=ObjectStore(); objects=[]; original_hashes=[]
    for page in store.client.get_paginator('list_objects_v2').paginate(Bucket=store.bucket):
        for item in page.get('Contents',[]):
            objects.append({'bucket':store.bucket,'key':item['Key'],'bytes':item['Size'],'etag':item['ETag'].strip('"'),'last_modified':item['LastModified'],
                            'storage_class':item.get('StorageClass'),'protected_by_default':True})
    for version in tables['agro_source_versions']:
        raw=store.get_bytes(version['object_path']); actual=hashlib.sha256(raw).hexdigest()
        original_hashes.append({'source_version_id':version['source_version_id'],'object_path':version['object_path'],
                                'registered_sha256':version['content_hash'],'actual_sha256':actual,'matches':actual==version['content_hash']})
    if not summary_only: write(out/'objects.json',objects)
    client=QdrantClient(url=settings.qdrant_url,timeout=90); collections={}; references=[]
    for c in client.get_collections().collections:
        info=client.get_collection(c.name).model_dump(mode='json'); count=0; offset=None; h=hashlib.sha256()
        while True:
            batch,offset=client.scroll(c.name,limit=128,offset=offset,with_payload=True,with_vectors=True)
            for point in batch:
                value=point.model_dump(mode='json'); h.update(dumps(value).encode('utf-8')); h.update(b'\n'); count+=1
                if not summary_only:
                    references.append({'collection':c.name,'point_id':str(point.id),'payload':value.get('payload'),
                                       'vector_sha256':digest(value.get('vector')),'active':c.name in {settings.rag_v2_collection,settings.qdrant_collection}})
            if offset is None: break
        collections[c.name]={'config':info,'scrolled_count':count,'points_payload_vectors_sha256':h.hexdigest(),
                             'active':c.name in {settings.rag_v2_collection,settings.qdrant_collection},'protected_by_default':True}
        print('QDRANT_READ_ONLY',c.name,count,flush=True)
    if not summary_only: write(out/'vector_references.json',references)
    write(out/'service_inventory.json',{'captured_at':now(),'status':'LIVE_READ_ONLY','release_id':settings.rag_v2_release_id,
        'active_v1_collection':settings.qdrant_collection,'active_v2_collection':settings.rag_v2_collection,
        'table_counts':{k:len(v) for k,v in tables.items()},'table_sha256':{k:digest(v) for k,v in tables.items()},
        'weather_counts':weather_counts,'minio_objects':len(objects),'minio_logical_bytes':sum(o['bytes'] for o in objects),
        'original_hashes':original_hashes,'qdrant':collections,'mutations':0,
        'receipt_policy':'SUMMARY_ONLY_FULL_READ_AND_HASH' if summary_only else 'FULL_READ_ONLY_REFERENCE_SNAPSHOT'})


def json_rows(path):
    with Path(path).open(encoding='utf-8-sig') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def csv_rows(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:
        return list(csv.DictReader(stream))


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC',value).split())


def primary_doi(source):
    metadata=source.get('source_metadata') or source.get('metadata') or {}
    value=source.get('doi') or metadata.get('doi') or metadata.get('citation_doi')
    if isinstance(value,list): value=value[0] if value else None
    if not value:
        value=next((r.get('value') for r in metadata.get('article_ids',[]) if r.get('kind')=='doi'),None)
    return str(value).lower().removeprefix('https://doi.org/').rstrip('.,;)') if value else None


def reference_graph(service, report):
    """Protect all existing runtime/frozen service dependencies by default."""
    tables=read(service/'tables.json'); inventory=read(service/'service_inventory.json')
    edges=[]
    def edge(a,b,relation,reason):
        if b: edges.append({'edge_id':'edge-'+digest([a,b,relation])[:24],'from_id':a,'to_id':b,'relation':relation,'protection_reason':reason})
    for v in tables['agro_source_versions']:
        a='version:'+v['source_version_id']
        edge('source:'+v['source_id'],a,'HAS_VERSION','REGISTERED_EVIDENCE_OR_RESTORE')
        for key in ['object_path','extracted_text_path']: edge(a,'s3:'+v[key] if v.get(key) else None,'READS_OBJECT','REGISTERED_VERSION')
    for e in tables['agro_evidence']: edge('version:'+e['source_version_id'],'evidence:'+e['evidence_id'],'SUPPORTS_EVIDENCE','REGISTERED_EVIDENCE')
    for f in tables['agro_facts']:
        edge('evidence:'+f['evidence_id'],'fact:'+f['fact_id'],'SUPPORTS_FACT','PUBLISHED_OR_RESEARCH_HISTORY')
        edge('fact:'+f['fact_id'],'release:'+f['release_id'],'RELEASE_MEMBERSHIP','ACTIVE_RELEASE' if f['release_id']==inventory['release_id'] else 'RESTORE')
    for d in tables['documents']:
        for key in ['object_path','clean_text_path','ingest_text_path']:
            edge('document:'+d['document_id'],'s3:'+d[key] if d.get(key) else None,'READS_OBJECT','V1_RUNTIME_OR_RESTORE')
    for point in read(service/'vector_references.json'):
        a='qdrant:'+point['collection']+':'+point['point_id']; payload=point.get('payload') or {}
        reason='ACTIVE_COLLECTION' if point['active'] else 'FROZEN_BENCHMARK_OR_RESTORE'
        edge('collection:'+point['collection'],a,'HAS_POINT',reason)
        for key,prefix in [('source_id','source:'),('source_version_id','version:'),('fact_id','fact:'),('evidence_id','evidence:'),('document_id','document:'),('chunk_id','chunk:'),('release_id','release:')]:
            if payload.get(key): edge(a,prefix+str(payload[key]),'POINT_PAYLOAD_REFERENCE',reason)
        for key,prefix in [('evidence_ids','evidence:'),('fact_ids','fact:')]:
            for value in payload.get(key,[]): edge(a,prefix+str(value),'POINT_PAYLOAD_REFERENCE',reason)
    edges=list({r['edge_id']:r for r in edges}.values())
    parquet(report/'reference_graph.parquet',edges)
    protected={r['to_id'][3:] for r in edges if r['to_id'].startswith('s3:')}
    objects=read(service/'objects.json')
    prefixes=Counter()
    for obj in objects: prefixes[obj['key'].split('/')[0]]+=obj['bytes']
    write(report/'service_storage_summary.json',{'captured_at':inventory['captured_at'],'active_release':inventory['release_id'],
        'table_counts':inventory['table_counts'],'active_collections':[name for name,row in inventory['qdrant'].items() if row['active']],
        'qdrant':inventory['qdrant'],'minio_objects':len(objects),'minio_logical_bytes':sum(r['bytes'] for r in objects),
        'minio_prefix_logical_bytes':dict(prefixes),'referenced_object_keys':len(protected),
        'referenced_object_bytes':sum(r['bytes'] for r in objects if r['key'] in protected),
        'unreferenced_is_not_deletable':'Unreferenced by SQL alone is not sufficient: Weather, frozen benchmark and restore dependencies remain protected.',
        'reference_edges':len(edges),'service_deletions':0})
    return edges


class UnionFind:
    def __init__(self): self.parent={}
    def find(self,x):
        self.parent.setdefault(x,x)
        if self.parent[x]!=x: self.parent[x]=self.find(self.parent[x])
        return self.parent[x]
    def union(self,a,b):
        aa,bb=self.find(a),self.find(b)
        if aa!=bb: self.parent[max(aa,bb)]=min(aa,bb)


def license_proof(doc):
    """Find a source's own attribution license, not a publisher-domain policy."""
    metadata=doc.get('metadata') or {}
    explicit=metadata.get('license') or []
    if isinstance(explicit,str): explicit=[explicit]
    text=doc.get('text') or '\n\n'.join(p['text'] for p in doc.get('parts',[]))
    for p in doc.get('parts',[]):
        headings=' '.join(p.get('heading_path',[])).lower()
        if any(x in headings for x in ['rights and permissions','copyright','license']): explicit.append(p['text'])
    # Original PDF author/license colophon. Bibliography alone is not proof.
    for colophon in (text[:12000],text[-12000:]):
        if ('creative commons' in colophon.lower() and any(x in colophon.lower() for x in ['licensee','this article','this is an open access','©','copyright'])):
            at=colophon.lower().rfind('creative commons'); explicit.append(colophon[max(0,at-350):at+900])
    for statement in explicit:
        folded=normalized(statement).casefold()
        license_links=[link['url'] for link in doc.get('links',[]) if 'creativecommons.org/licenses/by/4.0' in link.get('url','')]
        if 'creative commons' in folded and 'cc by' in folded and license_links:
            statement=statement+'\nOriginal license link: '+license_links[0]
            folded=normalized(statement).casefold()
        if ('creativecommons.org/licenses/by/4.0' in folded or
            'creative commons attribution 4.0' in folded or
            re.search(r'\bcc\s+by\b(?![-\s]*(?:nc|sa)\b)',folded) and '4.0' in folded):
            return {'status':'VERIFIED_CC_BY_4_0','license':'CC-BY-4.0','excerpt':statement,
                    'scope':'Original author content; third-party exceptions and study applicability remain separate'}
    return {'status':'RIGHTS_REVIEW_REQUIRED','license':None,'excerpt':None,'scope':'Public download/free access is not a verified reuse license'}


def canonical_schema(name):
    """Stable explicit Arrow types; JSON strings preserve heterogeneous studies."""
    import pyarrow as pa
    s=pa.string(); b=pa.bool_(); i=pa.int64(); ls=pa.list_(s)
    shared=[('review_status',s),('eligibility',s),('applicability_json',s),('provenance_json',s)]
    fields={
        'sources':[('source_id',s),('title',s),('doi',s),('canonical_urls',ls),('aliases',ls),('authors',ls),('publication_year',i),('crop_ids',ls),('lineage_groups',ls),('source_type',s)],
        'source_versions':[('source_version_id',s),('source_id',s),('binary_sha256',s),('asset_path',s),('logical_bytes',i),('media_type',s),('representation_roles',ls),('legacy_version_ids',ls),('object_paths',ls),('normalized_text_sha256',s),('license',s),('rights_status',s),('license_proof_json',s)],
        'sections':[('section_id',s),('source_id',s),('source_version_id',s),('candidate_ids',ls),('crop_ids',ls),('heading_path',ls),('page_physical',i),('section_kind',s),('raw_text',s),('raw_text_sha256',s),('locator_json',s),('extraction_view',s),('relevance',s),('retrieval_eligible',b),('rights_status',s)],
        'evidence':[('evidence_id',s),('source_id',s),('source_version_id',s),('section_id',s),('crop_id',s),('statement',s),('quote_raw',s),('span_start',i),('span_end',i),('locator_json',s),('aliases',ls),('verification_status',s),('runtime_fact_ids',ls)],
        'facts':[('fact_id',s),('evidence_id',s),('source_version_id',s),('crop_id',s),('origin',s),('aliases',ls),('fact_type',s),('variable',s),('knowledge_type',s),('growth_stage',s),('age_basis',s),('age_min_days',i),('age_max_days',i),('production_system',s),('cultivar',s),('value_json',s),('unit',s),('definition_json',s),('study_design_json',s),('scope',s),('already_published',b),('runtime_eligible',b),('conflict_note',s),('parent_fact_id',s)],
        'growth_stages':[('stage_id',s),('crop_id',s),('evidence_id',s),('source_version_id',s),('definition_json',s)],
        'environmental_requirements':[('requirement_id',s),('crop_id',s),('stage_id',s),('evidence_id',s),('source_version_id',s),('definition_json',s)],
        'care_practices':[('practice_id',s),('crop_id',s),('stage_id',s),('evidence_id',s),('source_version_id',s),('definition_json',s)],
        'experimental_observations':[('observation_id',s),('fact_id',s),('evidence_id',s),('source_version_id',s),('crop_id',s),('variable',s),('value_json',s),('unit',s),('measurement_definition_json',s),('study_design_json',s)],
        'chunks':[('chunk_id',s),('source_id',s),('source_version_id',s),('section_id',s),('parent_chunk_id',s),('strategy',s),('crop_ids',ls),('evidence_ids',ls),('fact_ids',ls),('heading_path',ls),('raw_text',s),('embedding_text',s),('start_char',i),('end_char',i),('raw_token_count',i),('embedding_token_count',i),('context_json',s),('locator_json',s)],
        'entity_aliases':[('alias_id',s),('entity_type',s),('canonical_id',s),('alias_kind',s)],
        'fact_semantic_mappings':[('mapping_id',s),('fact_id',s),('evidence_id',s),('source_version_id',s),('crop_id',s),('variable',s),('knowledge_type',s),('growth_stage',s),('source_value_json',s),('input_mapping_addresses',ls)],
    }[name]+shared
    return pa.schema([pa.field(n,t,nullable=n not in {fields[0][0],'review_status','eligibility','applicability_json','provenance_json'}) for n,t in fields],metadata={b'null_semantics':b'null=not reported/not applicable; never zero or an inferred agronomic value',b'corpus_role':b'unpublished canonical research; PostgreSQL is runtime authority'})


def build_canonical(root, service, previous, out, report, rebuild=False):
    """Merge relationships, not historical/measurement/projection row counts."""
    from pipelines.knowledge import corpus_expansion as core
    from pipelines.knowledge import corpus_deep_extraction as deep
    prior_manifest=read(out/'corpus_manifest.json') if (out/'corpus_manifest.json').exists() else None
    if prior_manifest:
        if not rebuild or prior_manifest['status']!='UNPUBLISHED_RESEARCH_CANONICAL':
            raise FileExistsError('Canonical store exists; only explicit rebuild of unpublished research is allowed')
        validate_canonical(root,out,report)
    out.mkdir(parents=True,exist_ok=True); report.mkdir(parents=True,exist_ok=True)
    tables=read(service/'tables.json'); inventory=read(service/'service_inventory.json')
    reference_graph(service,report)
    if not all(row['matches'] for row in inventory['original_hashes']): raise ValueError('Live source hash mismatch')
    live_ids={v['source_version_id'] for v in tables['agro_source_versions']}
    if len(live_ids)!=51 or len(tables['agro_facts'])!=309: raise ValueError('Current live registry changed; reconcile explicitly')
    old=read(previous/'run_manifest.json')
    pins=read(previous/'snapshot_asset_pins.json'); documents={p['candidate_id']:read(p['parsed_path']) for p in pins}
    metadata={p['candidate_id']:p for p in pins}
    versions_csv=csv_rows(previous/'source_versions_inventory.csv')
    sources_csv=csv_rows(previous/'source_inventory.csv')
    lineage=csv_rows(previous/'source_lineage_groups.csv')
    candidate_sources={s['candidate_id']:s for s in sources_csv if s.get('candidate_id')}
    configured={s['candidate_id']:s for s in core.candidates(root)}
    configured.update({s['candidate_id']:s for s in read(root/'configs/rag_sources/agro_deep_extraction_targets.json')['sources']})
    uf=UnionFind(); url_nodes={}; doi_nodes={}; binary_nodes={}; aliases=[]; rejected=[]; asset_rows=[]
    raw_by_hash={}
    for s in tables['agro_sources']:
        node=s['source_id']; uf.find(node); url=core.canonical(s['canonical_url'])
        if url in url_nodes: uf.union(node,url_nodes[url])
        url_nodes[url]=node
        doi=primary_doi(s)
        if doi:
            doi=doi.lower().rstrip('.,;)')
            if doi in doi_nodes: uf.union(node,doi_nodes[doi])
            doi_nodes[doi]=node
    for cid,s in configured.items():
        uf.find(cid); url=core.canonical(s['url']); doi=s.get('doi')
        if url in url_nodes: uf.union(cid,url_nodes[url])
        url_nodes[url]=cid
        if doi:
            if doi.lower() in doi_nodes: uf.union(cid,doi_nodes[doi.lower()])
            doi_nodes[doi.lower()]=cid
    old_snap=root/'.runtime/rag_research/run_20261122_v3/raw'
    for v in tables['agro_source_versions']:
        path=next(old_snap.glob(v['content_hash']+'.*'),None)
        if not path: raise FileNotFoundError('Protected historical source missing: '+v['content_hash'])
        raw_by_hash[v['content_hash']]=path
        node=v['source_id']; h=v['content_hash']
        if h in binary_nodes: uf.union(node,binary_nodes[h])
        binary_nodes[h]=node
        asset_rows.append({'node':node,'hash':h,'path':path,'role':'HISTORICAL_ORIGINAL','legacy':v})
    for a in versions_csv:
        cid=a.get('candidate_id')
        if not cid: continue
        h=a.get('content_hash')
        if a.get('status')!='DOWNLOADED' or a.get('identity_disposition')=='REJECT_LINKED_DOCUMENT_IDENTITY_MISMATCH':
            rejected.append({'entity_id':cid+':'+str(h or digest(a))[:16],'content_hash':h or None,'reject_reason':a.get('identity_disposition') or a.get('status'), 'replacement_id':None,'timestamp':now()})
            continue
        path=Path(a['raw_path'])
        if sha(path)!=h: raise ValueError('Candidate bytes changed')
        raw_by_hash[h]=path
        if h in binary_nodes: uf.union(cid,binary_nodes[h])
        binary_nodes[h]=cid
        asset_rows.append({'node':cid,'hash':h,'path':path,'role':a.get('role') or 'REPRESENTATION','legacy':None})
    # Publisher-linked standalone tables and supplements keep their unique bytes.
    for p in pins:
        for part in p['linked_and_visual_parts']:
            if part.get('linked_asset_sha256'):
                h=part['linked_asset_sha256']; path=Path(part['linked_raw_path'])
                if sha(path)!=h: raise ValueError('Linked table/supplement changed')
                raw_by_hash[h]=path; asset_rows.append({'node':p['candidate_id'],'hash':h,'path':path,'role':'LINKED_TABLE_OR_SUPPLEMENT','legacy':None})
    for a in read(previous/'supplement_receipts.json'):
        if a['status']=='DOWNLOADED':
            path=Path(a['raw_path']); h=a['sha256']
            if sha(path)!=h: raise ValueError('Supplement changed')
            raw_by_hash[h]=path; asset_rows.append({'node':a['candidate_id'],'hash':h,'path':path,'role':'SUPPLEMENT','legacy':None})
    override_file=root/'configs/rag_sources/agro_canonical_identity_overrides.json'
    overrides=read(override_file) if override_file.exists() else {'same_work':[]}
    for same in overrides['same_work']:
        for node in [same['left'],same['right']]:
            if node in documents: text=documents[node]['text']
            else:
                asset=next(a for a in asset_rows if a['node']==node)
                text='\n'.join(p['text'] for p in deep.original_parts(asset['path']))
            if not all(normalized(phrase).casefold() in normalized(text).casefold() for phrase in same['required_phrases_in_both']):
                raise ValueError('Same-work identity assertion not verified against original source bytes: '+node)
        uf.union(same['left'],same['right'])
    components=defaultdict(list)
    for node in uf.parent: components[uf.find(node)].append(node)
    node_to_source={}; source_rows=[]
    registry={s['source_id']:s for s in tables['agro_sources']}
    lineages={r['registry_or_candidate_id']:r['document_group'] for r in lineage}
    for component,nodes in sorted(components.items()):
        known=[registry[n] for n in nodes if n in registry]; candidates=[configured[n] for n in nodes if n in configured]
        if not known and not any(a['node'] in nodes for a in asset_rows): continue
        dois=sorted({primary_doi(s) for s in known+candidates if primary_doi(s)})
        urls=sorted({core.canonical(s.get('canonical_url') or s.get('url')) for s in known+candidates})
        sid='source-'+digest(dois or urls)[:24]
        for node in nodes:
            node_to_source[node]=sid; aliases.append({'alias_id':node,'entity_type':'source','canonical_id':sid,'alias_kind':'RUNTIME_REGISTRY' if node in registry else 'SCREENING_CANDIDATE'})
        crop_ids=set(s['crop_id'] for s in known)
        for s in candidates: crop_ids.update(s.get('crop_ids') or [s['crop_id']])
        if 'S20' in nodes:
            crop_ids.discard('cai_cuc'); crop_ids.add('cai_xanh')
        title=(known[0]['title'] if known else candidates[0]['title'])
        source_rows.append({'source_id':sid,'title':title,'doi':dois[0] if len(dois)==1 else None,
            'canonical_urls':urls,'aliases':sorted(nodes),'authors':next((s['authors'] for s in candidates if s.get('authors')),None),
            'publication_year':next((s['year'] for s in candidates if isinstance(s.get('year'),int)),None),
            'crop_ids':sorted(crop_ids),'lineage_groups':sorted({lineages[n] for n in nodes if n in lineages}),
            'source_type':'OFFICIAL_PROCEDURE' if 'S01' in nodes else next((s.get('source_type') for s in known if s.get('source_type')),None),
            'review_status':'SOURCE_IDENTITY_RECONCILED','eligibility':'RESEARCH_SOURCE_NOT_AUTOMATIC_RUNTIME',
            'applicability_json':dumps({'local_transfer':'UNVALIDATED','crop_scope':sorted(crop_ids)}),
            'provenance_json':dumps({'registry_records':known,'candidate_metadata':candidates,'merge_basis':'exact DOI/canonical URL/binary SHA only; lineage/near-duplicate remain separate'})})
    assets=defaultdict(list)
    for a in asset_rows: assets[a['hash']].append(a)
    version_rows=[]; legacy_to_version={}; source_for_hash={}; rights={}
    for h,group in sorted(assets.items()):
        source_ids={node_to_source[a['node']] for a in group}
        if len(source_ids)!=1: raise ValueError('Same binary linked to unreconciled sources')
        sid=source_ids.pop(); vid='version-'+h; source_for_hash[h]=sid
        proof=next((license_proof(documents[a['node']]) for a in group if a['node'] in documents and license_proof(documents[a['node']])['license']),None)
        proof=proof or {'status':'RIGHTS_REVIEW_REQUIRED','license':None,'excerpt':None}
        rights[vid]=proof
        original=raw_by_hash[h]; suffix=original.suffix.lower(); destination=out/'assets/raw'/(h+suffix)
        destination.parent.mkdir(parents=True,exist_ok=True)
        if not destination.exists():
            try: os.link(original,destination)
            except OSError: shutil.copy2(original,destination)
        if sha(destination)!=h: raise ValueError('Canonical asset integrity failure')
        old_ids=sorted({a['legacy']['source_version_id'] for a in group if a['legacy']})
        for old_id in old_ids:
            legacy_to_version[old_id]=vid; aliases.append({'alias_id':old_id,'entity_type':'source_version','canonical_id':vid,'alias_kind':'RUNTIME_VERSION'})
        with destination.open('rb') as stream: is_original_pdf=b'%PDF-' in stream.read(32)
        version_rows.append({'source_version_id':vid,'source_id':sid,'binary_sha256':h,'asset_path':destination.relative_to(root).as_posix(),
            'logical_bytes':destination.stat().st_size,'media_type':'application/pdf' if is_original_pdf else {'.pdf':'application/pdf','.xml':'application/xml','.html':'text/html','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}.get(suffix,'application/octet-stream'),
            'representation_roles':sorted({a['role'] for a in group}),'legacy_version_ids':old_ids,
            'object_paths':sorted({a['legacy']['object_path'] for a in group if a['legacy']}),'normalized_text_sha256':None,
            'license':proof['license'],'rights_status':proof['status'],'license_proof_json':dumps(proof),
            'review_status':'BINARY_SHA256_VERIFIED','eligibility':'LICENSED_RESEARCH_ONLY' if proof['license'] else 'HOLD_RIGHTS',
            'applicability_json':dumps({'field_runtime':'NO_AUTOMATIC_PROMOTION'}),'provenance_json':dumps({'input_paths':sorted({str(a['path']) for a in group}),'roles':sorted({a['role'] for a in group})})})
    print('CANONICAL_IDENTITIES',len(source_rows),len(version_rows),flush=True)
    sections=[]; by_part={}; section_ids=set(); section_by_id={}
    review_entries=csv_rows(previous/'section_review_ledger.csv')
    review_by_part={(r.get('candidate_id'),r.get('raw_sha256'),r.get('part_index')):r for r in review_entries if r.get('part_index') and r.get('section_kind')!='EXACT_EXCERPT_ONLY'}
    def add_section(cid,h,part,view='PRIMARY_STRUCTURAL'):
        real_hash=part.get('linked_asset_sha256') or h; vid='version-'+real_hash
        if real_hash not in source_for_hash: raise ValueError('Section version missing')
        text=part['text']; heading=part.get('heading_path') or []
        sec_id='section-'+digest([real_hash,part.get('page_physical'),heading,normalized(text),view])[:28]
        crops=next(s['crop_ids'] for s in source_rows if s['source_id']==source_for_hash[real_hash])
        if cid=='S01':
            page=part.get('page_physical') or 0
            crops=['cai_xanh'] if 25<=page<=29 else ['xa_lach'] if 30<=page<=34 else ['rau_muong'] if 45<=page<=49 else ['ngo'] if 65<=page<=68 else []
        rev=review_by_part.get((cid,h,str(part.get('part_index'))),{})
        relevant=rev.get('relevance','RELEVANCE_REVIEW_REQUIRED')
        status=rev.get('review_status','PENDING')
        if view!='PRIMARY_STRUCTURAL': relevant='EVIDENCE_SUPPORT_ONLY'; status='EXACT_SPAN_SUPPORT'
        eligible=rights[vid]['license'] is not None and status=='REVIEWED' and relevant=='RELEVANT' and bool(crops)
        if sec_id not in section_ids:
            row={'section_id':sec_id,'source_id':source_for_hash[real_hash],'source_version_id':vid,'candidate_ids':[cid] if cid else [],
                'crop_ids':crops,'heading_path':heading,'page_physical':part.get('page_physical'),'section_kind':part.get('kind','page'),
                'raw_text':text,'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                'locator_json':dumps({k:part.get(k) for k in ['locator','part_index','page_physical','page_printed','start_offset','end_offset','image_sha256','linked_asset_sha256']}),
                'extraction_view':view,'relevance':relevant,'retrieval_eligible':eligible,'rights_status':rights[vid]['status'],
                'review_status':status,'eligibility':'ELIGIBLE_RESEARCH' if eligible else 'HOLD_SCOPE_OR_REVIEW_OR_RIGHTS',
                'applicability_json':dumps({'crop_scope':crops,'field_transfer':'UNVALIDATED','source_stage_scope':'GENERAL_STUDY_CONTEXT'}),
                'provenance_json':dumps({'source_raw_hash':real_hash,'original_candidate_id':cid,'review_reason':rev.get('reason'),'table_rows':part.get('table_rows'),'image_path':part.get('image_path')})}
            sections.append(row); section_by_id[sec_id]=row; section_ids.add(sec_id)
        if cid is not None: by_part[cid,h,part['part_index']]=sec_id
        return sec_id
    for row in json_rows(previous/'document_sections.jsonl'):
        add_section(row['candidate_id'],row['raw_sha256'],row)
    primary_hashes={p['raw_sha256'] for p in pins}
    alternate_seen=set()
    for a in versions_csv:
        h=a.get('content_hash'); cid=a.get('candidate_id'); parsed=a.get('parsed_path')
        if h in primary_hashes or h in alternate_seen or h not in source_for_hash or not parsed or not Path(parsed).exists(): continue
        doc=read(parsed)
        for part in doc['parts']: add_section(cid,h,part,'ALTERNATE_STRUCTURAL')
        alternate_seen.add(h)
    raw_parts={}; primary_by_version=defaultdict(list)
    for section in sections: primary_by_version[section['source_version_id']].append(section)
    legacy_evidences=tables['agro_evidence']; evidence_rows=[]; evidence_keys={}; evidence_alias={}; evidence_support={}
    verified=read(previous/'evidence_verification.json'); qc={r['evidence_id']:r for r in verified}
    def ensure_evidence(alias,vid,crop,statement,locator,cid=None,part_index=None,hash_=None):
        choices=[]
        if cid is not None and (cid,hash_,part_index) in by_part: choices=[section_by_id[by_part[cid,hash_,part_index]]]
        if not choices: choices=primary_by_version.get(vid,[])
        preferred_page=(locator or {}).get('page_physical')
        if isinstance(preferred_page,int): choices=[s for s in choices if s['page_physical']==preferred_page]
        if isinstance(preferred_page,list): choices=[]
        selected=None; span=None
        for section in choices:
            start=section['raw_text'].find(statement)
            found=(start,start+len(statement)) if start>=0 else deep.normalized_span(section['raw_text'],statement)
            if found:
                selected=section; span=found; break
        if selected is None and hash_ in raw_by_hash:
            # Old reviewed assertions may address the structured/sorted PDF
            # extraction of an accepted alternate, not the unsorted legacy
            # page view. Preserve that exact extraction and locator separately.
            parsed=next((r.get('parsed_path') for r in versions_csv if r.get('content_hash')==hash_ and r.get('parsed_path') and Path(r['parsed_path']).exists()),None)
            if parsed:
                doc=read(parsed)
                if isinstance(part_index,int) and 0<=part_index<len(doc['parts']):
                    part=doc['parts'][part_index]; found=deep.normalized_span(part['text'],statement)
                    if found:
                        sid=add_section(cid,hash_,part,'ALTERNATE_STRUCTURAL'); selected=section_by_id[sid]; span=found
        if selected is None:
            h=vid.removeprefix('version-')
            if h not in raw_parts: raw_parts[h]=deep.original_parts(raw_by_hash[h])
            for part in raw_parts[h]:
                if isinstance(preferred_page,int) and part.get('page_physical')!=preferred_page: continue
                if isinstance(preferred_page,list): continue
                found=deep.normalized_span(part['text'],statement)
                if found:
                    sid=add_section(cid,h,part,'LEGACY_LOCATOR_VIEW'); selected=section_by_id[sid]; span=found; break
        if selected is None and alias in qc and qc[alias].get('locator_status')=='CONFIRMED_MULTI_PAGE':
            text=qc[alias]['matched_original_text']; part={'text':text,'heading_path':[],'part_index':-1,'kind':'page_span','locator':'Verified original pages with running header removed'}
            sid=add_section(cid,vid.removeprefix('version-'),part,'MULTI_PAGE_LOCATOR_VIEW'); selected=section_by_id[sid]; span=deep.normalized_span(text,statement)
        if selected is None or span is None:
            rejected.append({'entity_id':alias,'content_hash':vid.removeprefix('version-'),'reject_reason':'EXACT_OR_UNICODE_WHITESPACE_LOCATOR_NOT_RESOLVED','replacement_id':None,'timestamp':now()})
            return None
        vid=selected['source_version_id']; quote=selected['raw_text'][span[0]:span[1]]
        key=(vid,crop,selected['section_id'],span[0],span[1]); eid=evidence_keys.get(key)
        if eid is None:
            eid='evidence-'+digest(key)[:28]; evidence_keys[key]=eid
            evidence_rows.append({'evidence_id':eid,'source_id':selected['source_id'],'source_version_id':vid,'section_id':selected['section_id'],
                'crop_id':crop,'statement':statement,'quote_raw':quote,'span_start':span[0],'span_end':span[1],
                'locator_json':dumps(locator),'aliases':[alias],'verification_status':'EXACT_OR_UNICODE_WHITESPACE_VERIFIED',
                'runtime_fact_ids':[],'review_status':'SOURCE_VERIFIED_INDEPENDENT_SCOPE_REVIEW_PENDING','eligibility':'SOURCE_EVIDENCE_NOT_FIELD_RULE',
                'applicability_json':dumps({'crop_id':crop,'local_transfer':'UNVALIDATED'}),'provenance_json':dumps({'input_evidence_id':alias,'input_statement':statement})})
        else:
            record=next(e for e in evidence_rows if e['evidence_id']==eid)
            if alias not in record['aliases']: record['aliases'].append(alias)
        if alias in evidence_alias and evidence_alias[alias]!=eid:
            aliases.append({'alias_id':alias+':span:'+digest([vid,crop,statement])[:16],'entity_type':'evidence','canonical_id':eid,'alias_kind':'AUGMENTED_SUPPORT_SPAN'})
        evidence_alias.setdefault(alias,eid); evidence_support[alias,statement]=eid
        return eid
    for e in legacy_evidences:
        vid=legacy_to_version[e['source_version_id']]; loc=qc[e['evidence_id']].get('repaired_locator') or e['locator']
        ensure_evidence(e['evidence_id'],vid,e['crop_id'],e['statement'],loc)
    candidate_measurements=[r for r in json_rows(previous/'structured_measurements.jsonl') if r['origin']!='LEGACY_SEMANTIC_MAPPING']
    for f in candidate_measurements:
        h=f.get('raw_sha256') or f.get('asset_sha256'); cid=f['candidate_id']
        ensure_evidence(f['evidence_id'],'version-'+h,f['crop_id'],f['quote'],f['locator'],cid,f['part_index'],h)
    print('CANONICAL_SPANS',len(sections),len(evidence_rows),flush=True)
    facts=[]; fact_ids=set(); fact_alias={}; observations=[]; semantic_keys={}
    legacy_lookup={f['fact_id']:f for f in tables['agro_facts']}
    legacy_roots={}
    for f in tables['agro_facts']:
        parent=f['fact_payload'].get('normalization_parent_fact_id')
        if parent and parent not in legacy_lookup: raise ValueError('Missing normalization parent; cannot safely deduplicate')
        legacy_roots[f['fact_id']]=parent or f['fact_id']
    for f in tables['agro_facts']:
        if legacy_roots[f['fact_id']]!=f['fact_id']: continue
        eid=evidence_alias.get(f['evidence_id'])
        if not eid: raise ValueError('Historical fact evidence unresolved: '+f['fact_id'])
        e=next(e for e in evidence_rows if e['evidence_id']==eid); p=f['fact_payload']
        identity=[eid,f['fact_type'],f['production_system'],f.get('age_basis'),f.get('age_min_days'),f.get('age_max_days'),p]
        fid='fact-'+digest(identity)[:28]
        if fid not in fact_ids:
            fact_ids.add(fid)
            facts.append({'fact_id':fid,'evidence_id':eid,'source_version_id':e['source_version_id'],'crop_id':f['crop_id'],'origin':'RUNTIME_REGISTRY_MIRROR',
                'aliases':[f['fact_id']],'fact_type':f['fact_type'],'variable':p.get('variable'),'knowledge_type':p.get('canonical_record_kind') or p.get('record_kind'),
                'growth_stage':p.get('stage_code'),'age_basis':f.get('age_basis'),'age_min_days':f.get('age_min_days'),'age_max_days':f.get('age_max_days'),
                'production_system':f['production_system'],'cultivar':p.get('cultivar'),'value_json':None,'unit':p.get('unit'),
                'definition_json':dumps(p),'study_design_json':None,'scope':p.get('fact_scope'),'already_published':f['review_status']=='PUBLISHED',
                'runtime_eligible':False,'conflict_note':str(p['source_table_conflict']) if p.get('source_table_conflict') else None,'parent_fact_id':None,'review_status':f['review_status'],
                'eligibility':'MIRROR_ONLY_RECHECK_POSTGRES_FOR_RUNTIME','applicability_json':dumps({'source_applicability':p.get('applicability'),'limitations':p.get('limitations')}),
                'provenance_json':dumps(f)})
        fact_alias[f['fact_id']]=fid
    for f in tables['agro_facts']:
        root_id=legacy_roots[f['fact_id']]
        if root_id==f['fact_id']: continue
        fid=fact_alias[root_id]; fact_alias[f['fact_id']]=fid
        parent=next(r for r in facts if r['fact_id']==fid)
        parent['aliases'].append(f['fact_id'])
        provenance=json.loads(parent['provenance_json']); provenance.setdefault('derived_runtime_projection_records',[]).append(f)
        parent['provenance_json']=dumps(provenance)
        parent['already_published']=parent['already_published'] or f['review_status']=='PUBLISHED'
    for f in facts:
        parent=json.loads(f['definition_json']).get('normalization_parent_fact_id')
        f['parent_fact_id']=fact_alias.get(parent)
    for f in candidate_measurements:
        eid=evidence_support.get((f['evidence_id'],f['quote']))
        if not eid: raise ValueError('Candidate exact span unresolved: '+f['measurement_id'])
        e=next(e for e in evidence_rows if e['evidence_id']==eid)
        definition=f['measurement_definition']; design={k:f.get(k) for k in ['cultivar','production_system','geographic_location','experimental_environment','age_basis','control_group','treatment_group','independent_variable','controlled_variables','exposure_duration','measurement_time','sample_size','statistical_significance','study_type']}
        key=digest([eid,f['crop_id'],f['growth_stage'],f['knowledge_type'],definition,design])
        fid=semantic_keys.get(key)
        if fid is None:
            fid='fact-'+key[:28]; semantic_keys[key]=fid; fact_ids.add(fid)
            facts.append({'fact_id':fid,'evidence_id':eid,'source_version_id':e['source_version_id'],'crop_id':f['crop_id'],'origin':'CANDIDATE_OBSERVATION',
                'aliases':[f['measurement_id']],'fact_type':'STRUCTURED_SOURCE_OBSERVATION','variable':f['variable'],'knowledge_type':f['knowledge_type'],
                'growth_stage':f['growth_stage'],'age_basis':f.get('age_basis'),'age_min_days':None,'age_max_days':None,
                'production_system':f.get('production_system'),'cultivar':definition.get('cultivar_name') or definition.get('genotype') or f.get('cultivar'),
                'value_json':dumps(f.get('value')) if f.get('value') is not None else None,'unit':f.get('unit'),
                'definition_json':dumps(definition),'study_design_json':dumps(design),'scope':'SOURCE_STUDY_ONLY','already_published':False,'runtime_eligible':False,
                'conflict_note':f.get('conflict_note'),'parent_fact_id':None,'review_status':'REVIEW_REQUIRED',
                'eligibility':'RESEARCH_OBSERVATION_NOT_RUNTIME_RULE','applicability_json':dumps({'source_applicability':f.get('applicability'),'local_transfer':'UNVALIDATED'}),
                'provenance_json':dumps({'measurement_id':f['measurement_id'],'candidate_id':f['candidate_id'],'original_fact_id':f.get('fact_id'),'original_evidence_id':f['evidence_id'],'input_version_id':f.get('source_version_id')})})
            if f.get('study_type')=='EXPERIMENTAL':
                observations.append({'observation_id':'observation-'+key[:28],'fact_id':fid,'evidence_id':eid,'source_version_id':e['source_version_id'],
                    'crop_id':f['crop_id'],'variable':f['variable'],'value_json':dumps(f.get('value')) if f.get('value') is not None else None,
                    'unit':f.get('unit'),'measurement_definition_json':dumps(definition),'study_design_json':dumps(design),
                    'review_status':'SOURCE_OBSERVATION_REVIEW_REQUIRED','eligibility':'RESEARCH_ONLY','applicability_json':dumps({'local_transfer':'UNVALIDATED'}),
                    'provenance_json':dumps({'fact_id':fid,'input_measurement_id':f['measurement_id']})})
        fact_alias[f['measurement_id']]=fid
        if f.get('fact_id'): fact_alias.setdefault(f['fact_id'],fid)
    for alias,fid in fact_alias.items(): aliases.append({'alias_id':alias,'entity_type':'fact','canonical_id':fid,'alias_kind':'RUNTIME_FACT_OR_MEASUREMENT'})
    for alias,eid in evidence_alias.items(): aliases.append({'alias_id':alias,'entity_type':'evidence','canonical_id':eid,'alias_kind':'ORIGINAL_EVIDENCE_ID'})
    # Projections retain their shared evidence relationships; they are not new
    # independent facts or experimental observations.
    projections={}
    for name,table_name,id_key in [('growth_stages','crop_growth_stages','stage_id'),('environmental_requirements','crop_environment_requirements','requirement_id'),('care_practices','crop_care_practices','practice_id')]:
        projected=[]
        for row in tables[table_name]:
            projected.append({id_key:row[id_key],'crop_id':row['crop_id'],'stage_id':row.get('stage_id') if name!='growth_stages' else row[id_key],
                'evidence_id':evidence_alias.get(row.get('evidence_id')),'source_version_id':legacy_to_version.get(row.get('source_version_id')),
                'definition_json':dumps(row),'review_status':row.get('review_status','LEGACY_PROJECTION'),'eligibility':'STRUCTURED_PROJECTION_REQUIRES_RUNTIME_DB_GATE',
                'applicability_json':dumps({'local_transfer':'NOT_NEWLY_VALIDATED'}),'provenance_json':dumps({'runtime_table':table_name,'runtime_primary_id':row[id_key]})})
        projections[name]=projected
    for original in tables['agro_facts']:
        for index,definition in enumerate(original['fact_payload'].get('morphological_stage_definitions',[])):
            fid=fact_alias[original['fact_id']]; fact=next(f for f in facts if f['fact_id']==fid)
            projections['growth_stages'].append({'stage_id':'criterion-'+digest([fid,index,definition])[:28],
                'crop_id':fact['crop_id'],'evidence_id':fact['evidence_id'],'source_version_id':fact['source_version_id'],
                'definition_json':dumps({'criterion_only':True,'definition':definition,'source_fact_id':fid,'establishes_full_stage_interval':False}),
                'review_status':'MORPHOLOGY_MAPPING_REVIEW_REQUIRED','eligibility':'RESEARCH_CRITERION_NOT_RUNTIME_STAGE_INTERVAL',
                'applicability_json':fact['applicability_json'],'provenance_json':dumps({'legacy_fact_id':original['fact_id'],'canonical_fact_id':fid})})
    for fact in facts:
        if fact['origin']!='CANDIDATE_OBSERVATION': continue
        if fact['knowledge_type']=='CARE_RECOMMENDATION': name,id_key='care_practices','practice_id'
        elif fact['knowledge_type']=='ENVIRONMENT_REFERENCE': name,id_key='environmental_requirements','requirement_id'
        else: continue
        projections[name].append({id_key:'projection-'+fact['fact_id'],'crop_id':fact['crop_id'],'stage_id':None,
            'evidence_id':fact['evidence_id'],'source_version_id':fact['source_version_id'],
            'definition_json':dumps({'source_reference_only':True,'variable':fact['variable'],'definition':json.loads(fact['definition_json']),
                                     'knowledge_type':fact['knowledge_type'],'scope':fact['scope'],'stage_label':fact['growth_stage']}),
            'review_status':'SOURCE_GUIDANCE_REVIEW_REQUIRED','eligibility':'RESEARCH_REFERENCE_NOT_RUNTIME_PARAMETER',
            'applicability_json':fact['applicability_json'],'provenance_json':dumps({'canonical_fact_id':fact['fact_id']})})
    for alias in aliases:
        alias.update(review_status='IDENTITY_CROSSWALK',eligibility='PROVENANCE_ONLY',applicability_json='{}',provenance_json=dumps({'basis':alias['alias_kind']}))
    aliases=list({r['alias_id']:r for r in aliases}.values())
    mappings={}; input_mapping_count=0
    for legacy_mapping in json_rows(previous/'legacy_fact_semantic_mapping.jsonl'):
        fid=fact_alias[legacy_mapping['fact_id']]
        fact=next(r for r in facts if r['fact_id']==fid)
        for index,mapping in enumerate(legacy_mapping['semantic_mappings']):
            input_mapping_count+=1
            mid='mapping-'+digest([fid,mapping['variable'],mapping['knowledge_type'],mapping['growth_stage'],mapping.get('source_value')])[:28]
            if mid not in mappings:
                mappings[mid]={'mapping_id':mid,'fact_id':fid,'evidence_id':fact['evidence_id'],'source_version_id':fact['source_version_id'],
                    'crop_id':fact['crop_id'],'variable':mapping['variable'],'knowledge_type':mapping['knowledge_type'],'growth_stage':mapping['growth_stage'],
                    'source_value_json':dumps(mapping.get('source_value')),'input_mapping_addresses':[],
                    'review_status':'MAPPED_WITH_SCOPE_LIMITS','eligibility':'SEMANTIC_PROJECTION_NOT_NEW_FACT',
                    'applicability_json':dumps({'local_transfer':'UNVALIDATED','no_stage_interval_inferred':True}),
                    'provenance_json':dumps({'mapping_method':legacy_mapping['mapping_method'],'payload_path':mapping.get('payload_path')})}
            mappings[mid]['input_mapping_addresses'].append(legacy_mapping['fact_id']+':'+str(index))
    outputs={'sources':source_rows,'source_versions':version_rows,'sections':sections,'evidence':evidence_rows,'facts':facts,
             'experimental_observations':observations,'chunks':[], 'entity_aliases':aliases,'fact_semantic_mappings':list(mappings.values()),**projections}
    for name,records in outputs.items(): parquet(out/(name+'.parquet'),records,canonical_schema(name))
    parquet(out/'rejections.parquet',rejected)
    write(out/'corpus_manifest.json',{'schema_version':'agro-canonical-v1','created_at':now(),'status':'UNPUBLISHED_RESEARCH_CANONICAL',
        'runtime_authority':'PostgreSQL; existing active collections and release are unchanged','source_input':str(previous),
        'input_manifest_sha256':sha(previous/'run_manifest.json'),'service_inventory_sha256':sha(service/'service_inventory.json'),
        'counts':{name:len(rows_) for name,rows_ in outputs.items()},'rejected_entities':len(rejected),
        'candidate_measurement_input':len(candidate_measurements),'legacy_facts_input':len(tables['agro_facts']),
        'legacy_semantic_mapping_rows_are_projections':old['legacy_semantic_mapping_rows'],
        'legacy_semantic_input_rows':input_mapping_count,'legacy_derived_fact_projections_collapsed':sum(k!=v for k,v in legacy_roots.items()),
        'previous_manifest_sha256':digest(prior_manifest) if prior_manifest else None,
        'row_count_interpretation':'Projection and observation tables link to facts/evidence; never sum them as independent studies/samples.',
        'source_identity_policy':'exact DOI/canonical URL/binary SHA union; lineage and near-duplicates are not automatically one document',
        'identity_override_sha256':sha(override_file) if override_file.exists() else None,
        'retrieval_eligible_sections':sum(s['retrieval_eligible'] for s in sections),'chunking_status':'PENDING_REAL_SECTION_CHUNKING',
        'runtime_promotion':'NO_GO','service_mutations':0,'code_sha256':sha(Path(__file__)),
        'files':{name+'.parquet':{'sha256':sha(out/(name+'.parquet')),'bytes':(out/(name+'.parquet')).stat().st_size} for name in outputs}})
    write(report/'canonical_build_summary.json',read(out/'corpus_manifest.json'))
    snapshot_file=report/'sources'/('canonical_corpus_build_'+sha(Path(__file__))[:12]+'.py')
    snapshot_file.parent.mkdir(parents=True,exist_ok=True)
    snapshot_file.write_bytes(Path(__file__).read_bytes())
    dictionary={name:{'primary_key':canonical_schema(name).names[0],
                'columns':{f.name:{'arrow_type':str(f.type),'nullable':f.nullable} for f in canonical_schema(name)},
                'null_semantics':'null = source did not report / field does not apply; zero is never a missing-value substitute',
                'eligibility':'Research and source rights gates are separate from PostgreSQL published runtime authority',
                'population':'Projection linked to existing facts/evidence; do not add to independent-study counts' if name in {'growth_stages','environmental_requirements','care_practices','experimental_observations'} else 'Canonical entities'} for name in outputs}
    write(out/'data_dictionary.json',dictionary)
    write(report/'lineage_S01_P01.json',{'S01':{'canonical_source_id':node_to_source['S01'],
         'historical_source_ids':[n for n in next(s['aliases'] for s in source_rows if s['source_id']==node_to_source['S01']) if n in registry],
         'meaning':'Official decision94/2025 PDF reused from historical registry; same raw bytes, not a new study'},
         'P01':{'canonical_source_id':node_to_source['P01'],
         'historical_source_ids':[n for n in next(s['aliases'] for s in source_rows if s['source_id']==node_to_source['P01']) if n in registry],
         'meaning':'Recovered alternate representation of screened DOI10.3390/f11010068; not the legal decision and not assumed to have been historical evidence'},
         'distinct_sources':node_to_source['S01']!=node_to_source['P01']})
    validate_canonical(root,out,report)
    print(dumps(read(out/'corpus_manifest.json')),flush=True)


def validate_canonical(root, corpus, report):
    import pyarrow.parquet as pq
    manifest=read(corpus/'corpus_manifest.json'); datasets={name:pq.read_table(corpus/(name+'.parquet')).to_pylist() for name in manifest['counts']}
    primary={name:canonical_schema(name).names[0] for name in datasets}
    keys={name:{r[primary[name]] for r in records} for name,records in datasets.items()}
    checks={}
    if manifest.get('review_decisions_asset') or manifest.get('review_decisions_sha256'):
        try:
            read_review_plan(corpus,manifest)
            checks['review_plan_content_address']=True
        except (ValueError,OSError,KeyError):
            checks['review_plan_content_address']=False
    checks['manifest_parquet_checksums']=all(sha(corpus/name)==record['sha256'] for name,record in manifest['files'].items())
    checks['explicit_arrow_schemas']=all(pq.read_schema(corpus/(name+'.parquet')).equals(canonical_schema(name),check_metadata=False) for name in datasets)
    for name,records in datasets.items():
        checks[name+':primary_key_unique_nonnull']=len(keys[name])==len(records) and None not in keys[name]
    relations={'source_versions':{'source_id':'sources'},'sections':{'source_id':'sources','source_version_id':'source_versions'},
        'evidence':{'source_id':'sources','source_version_id':'source_versions','section_id':'sections'},
        'facts':{'evidence_id':'evidence','source_version_id':'source_versions','parent_fact_id':'facts'},
        'fact_semantic_mappings':{'fact_id':'facts','evidence_id':'evidence','source_version_id':'source_versions'},
        'experimental_observations':{'fact_id':'facts','evidence_id':'evidence','source_version_id':'source_versions'},
        'growth_stages':{'evidence_id':'evidence','source_version_id':'source_versions'},
        'environmental_requirements':{'evidence_id':'evidence','source_version_id':'source_versions','stage_id':'growth_stages'},
        'care_practices':{'evidence_id':'evidence','source_version_id':'source_versions','stage_id':'growth_stages'},
        'chunks':{'source_id':'sources','source_version_id':'source_versions','section_id':'sections','parent_chunk_id':'chunks'}}
    for name,mapping in relations.items():
        if name not in datasets: continue
        for column,target in mapping.items(): checks[name+':'+column+':foreign_key']=all(r.get(column) is None or r[column] in keys[target] for r in datasets[name])
    sections={r['section_id']:r for r in datasets['sections']}
    version_by_id={r['source_version_id']:r for r in datasets['source_versions']}
    evidence_by_id={r['evidence_id']:r for r in datasets['evidence']}
    facts_by_id={r['fact_id']:r for r in datasets['facts']}
    checks['section_text_hashes']=all(hashlib.sha256(r['raw_text'].encode()).hexdigest()==r['raw_text_sha256'] for r in sections.values())
    checks['section_source_version_identity']=all(version_by_id.get(r['source_version_id'],{}).get('source_id')==r['source_id'] for r in sections.values())
    checks['evidence_source_section_version_identity']=all(r['source_id']==sections[r['section_id']]['source_id'] and
        r['source_version_id']==sections[r['section_id']]['source_version_id'] for r in evidence_by_id.values())
    checks['fact_evidence_version_identity']=all(r['source_version_id']==evidence_by_id[r['evidence_id']]['source_version_id'] for r in facts_by_id.values())
    reference_ids={r['fact_id'] for r in facts_by_id.values() if r['fact_type']=='STRUCTURED_SOURCE_REFERENCE'}
    checks['nonexperimental_references_never_experimental_projections']=not reference_ids.intersection(r['fact_id'] for r in datasets['experimental_observations'])
    checks['observation_values_and_definitions_match_facts']=all(
        all(r.get(key)==facts_by_id[r['fact_id']].get(key) for key in ['evidence_id','source_version_id','crop_id','variable','value_json','unit','study_design_json'])
        and r['measurement_definition_json']==facts_by_id[r['fact_id']]['definition_json'] for r in datasets['experimental_observations'])
    checks['all_evidence_exact_raw_span']=all(sections[r['section_id']]['raw_text'][r['span_start']:r['span_end']]==r['quote_raw'] for r in datasets['evidence'])
    checks['all_original_asset_checksums']=all(sha(root/r['asset_path'])==r['binary_sha256'] for r in datasets['source_versions'])
    checks.update(supplement_provenance_checks(root,datasets['source_versions']))
    if (corpus/'review_assets.json').exists():
        catalog=read(corpus/'review_assets.json')
        checks['review_asset_checksums']=all(inside(root/r['asset_path'],corpus/'assets') and sha(root/r['asset_path'])==r['sha256'] for r in catalog)
        checks['explicit_review_origin_bindings']=review_origin_checks(root,datasets['source_versions'],catalog)
        registered_images={r['sha256']:r for r in catalog}
        checks['image_transcriptions_bind_original_version_and_rights']=all(
            registered_images.get(json.loads(s['locator_json']).get('original_image_sha256'),{}).get('source_version_id')==s['source_version_id']
            and s['rights_status']==version_by_id[s['source_version_id']]['rights_status']
            and not s['retrieval_eligible'] for s in sections.values() if s['section_kind']=='original_image_table_transcription')
    checks['s01_p01_never_same_source']=read(report/'lineage_S01_P01.json')['distinct_sources']
    checks['legacy_47_source_aliases_retained']=sum(r['entity_type']=='source' and r['alias_kind']=='RUNTIME_REGISTRY' for r in datasets['entity_aliases'])==47
    checks['legacy_51_version_aliases_retained']=sum(r['entity_type']=='source_version' for r in datasets['entity_aliases'])==51
    registered_fact_ids={alias for row in datasets['facts'] if row['origin']=='RUNTIME_REGISTRY_MIRROR' for alias in row['aliases']}
    checks['legacy_fact_ids_preserved_without_double_counting_projections']=len(registered_fact_ids)==manifest.get('legacy_facts_input',309)
    checks['all_412_semantic_mapping_addresses_preserved']=sum(len(row['input_mapping_addresses']) for row in datasets.get('fact_semantic_mappings',[]))==manifest.get('legacy_semantic_input_rows',412) if 'fact_semantic_mappings' in datasets else True
    checks['candidate_atomic_rows_preserved']=sum(r['origin']=='CANDIDATE_OBSERVATION' for r in datasets['facts'])==manifest['candidate_measurement_input']
    checks['no_candidate_runtime_promotion']=all(not r['runtime_eligible'] for r in datasets['facts'])
    checks['rights_gate_for_full_sections']=all(not s['retrieval_eligible'] or s['rights_status']=='VERIFIED_CC_BY_4_0' and s['review_status']=='REVIEWED' and s['relevance']=='RELEVANT' for s in datasets['sections'])
    result={'checked_at':now(),'checks':checks,'passed':all(checks.values()),'counts':{k:len(v) for k,v in datasets.items()},'failed':[k for k,v in checks.items() if not v]}
    write(report/'canonical_validation.json',result)
    if not result['passed']: raise ValueError('Canonical integrity failed: '+dumps(result['failed']))
    return result


def review_origin_checks(root,versions,catalog):
    import zipfile
    from urllib.parse import urljoin
    from bs4 import BeautifulSoup
    by_id={v['source_version_id']:v for v in versions};markup={}
    for row in catalog:
        if not row.get('source_version_id'): continue  # Historical renders retain their original path/checksum; no invented binding.
        version=by_id.get(row['source_version_id'])
        if not version or version['binary_sha256']!=row['original_binary_sha256']: return False
        if row.get('original_member'):
            proof=row['original_member']
            with zipfile.ZipFile(root/version['asset_path']) as archive:
                checked_zip_members(archive)
                if hashlib.sha256(archive.read(proof['container_member_name'])).hexdigest()!=proof['member_sha256']: return False
        if row.get('article_image_url'):
            vid=version['source_version_id'];url=row['article_image_url']
            if vid not in markup: markup[vid]=BeautifulSoup((root/version['asset_path']).read_bytes(),'html.parser')
            if original_image_context(markup[vid],url) is None: return False
    return True


def checked_zip_members(archive):
    """Inspect archive names and limits without extracting paths to disk."""
    members=archive.infolist()
    if len(members)>250 or sum(m.file_size for m in members)>200*1024*1024:
        raise ValueError('Oversized supplementary archive')
    names=set()
    for member in members:
        name=member.filename.replace('\\','/')
        if name.startswith('/') or '..' in name.split('/') or re.match(r'^[A-Za-z]:',name):
            raise ValueError('Unsafe supplementary archive path')
        if member.filename in names or member.flag_bits&1:
            raise ValueError('Duplicate or encrypted supplementary archive member')
        names.add(member.filename)
    return members


def supplement_provenance_checks(root,versions):
    """Prove same-work article/container links and actual member-byte identity."""
    import zipfile
    by_id={v['source_version_id']:v for v in versions}
    checks={'supplement_article_foreign_keys':True,'supplement_container_foreign_keys':True,
            'supplement_container_member_checksums':True,'supplement_container_acyclic':True}
    for version in versions:
        provenance=json.loads(version['provenance_json'])
        article_id=provenance.get('article_source_version_id')
        if not article_id: continue
        article=by_id.get(article_id)
        proof=json.loads(version['license_proof_json'])
        linked=provenance.get('linked_supplement_name')
        checks['supplement_article_foreign_keys'] &= bool(article and article['source_id']==version['source_id']
            and article['rights_status']=='VERIFIED_CC_BY_4_0' and proof.get('article_source_version_id')==article_id
            and linked and linked in (root/article['asset_path']).read_text(encoding='utf-8',errors='replace'))
        parent_id=provenance.get('container_source_version_id')
        if not parent_id: continue
        parent=by_id.get(parent_id);member=provenance.get('container_member_name')
        valid=bool(parent and parent['source_id']==version['source_id'] and parent['media_type']=='application/zip' and member)
        checks['supplement_container_foreign_keys'] &= valid
        if valid:
            try:
                with zipfile.ZipFile(root/parent['asset_path']) as archive:
                    checked_zip_members(archive)
                    checks['supplement_container_member_checksums'] &= hashlib.sha256(archive.read(member)).hexdigest()==version['binary_sha256']
            except (ValueError,KeyError,zipfile.BadZipFile):
                checks['supplement_container_member_checksums']=False
        seen={version['source_version_id']};cursor=parent_id
        while cursor in by_id:
            if cursor in seen:
                checks['supplement_container_acyclic']=False;break
            seen.add(cursor);cursor=json.loads(by_id[cursor]['provenance_json']).get('container_source_version_id')
    return checks


def read_xlsx_sections(path):
    """Read original OOXML literals and cached values; never recalculate a file.

    Sparse cells retain their addresses, types, style IDs, formula text and
    cached values in the locator. Formula caches are not asserted as current.
    No external relationships, macros or workbook code are followed/executed.
    """
    import posixpath,zipfile
    from xml.etree import ElementTree as ET
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    relns='{http://schemas.openxmlformats.org/package/2006/relationships}'
    rid='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
    with zipfile.ZipFile(path) as archive:
        checked_zip_members(archive)
        def xml(name):
            raw=archive.read(name)
            if len(raw)>25*1024*1024 or b'<!DOCTYPE' in raw or b'<!ENTITY' in raw: raise ValueError('Unsafe worksheet XML')
            return ET.fromstring(raw)
        strings=[]
        if 'xl/sharedStrings.xml' in archive.namelist():
            strings=[''.join(node.itertext()) for node in xml('xl/sharedStrings.xml').findall('s:si',ns)]
        links={node.attrib['Id']:node for node in xml('xl/_rels/workbook.xml.rels').findall(relns+'Relationship')}
        result=[]
        for sheet in xml('xl/workbook.xml').findall('s:sheets/s:sheet',ns):
            link=links[sheet.attrib[rid]]
            if link.attrib.get('TargetMode')=='External': raise ValueError('External worksheet relationship')
            target=link.attrib['Target'].replace('\\','/')
            target=posixpath.normpath(target.lstrip('/') if target.startswith('/') else 'xl/'+target)
            if not target.startswith('xl/') or '..' in target.split('/'): raise ValueError('Invalid worksheet relationship')
            tree=xml(target);cells=[];lines=[]
            for row in tree.findall('s:sheetData/s:row',ns):
                rendered=[]
                for cell in row.findall('s:c',ns):
                    address=cell.attrib.get('r','')
                    if not re.fullmatch('[A-Z]{1,3}[1-9][0-9]*',address): raise ValueError('Invalid original cell address')
                    kind=cell.attrib.get('t','n');value=cell.findtext('s:v',default=None,namespaces=ns)
                    formula=cell.findtext('s:f',default=None,namespaces=ns)
                    if kind=='s': value=strings[int(value)]
                    elif kind=='inlineStr': value=''.join(cell.find('s:is',ns).itertext())
                    if value is None and formula is None: continue
                    cells.append({'address':address,'type':kind,'style_id':cell.attrib.get('s'),
                                  'value_source_text':value,'formula_source_text':formula})
                    rendered.append(address+'='+('FORMULA '+formula+'; cached=' if formula is not None else '')+(value or ''))
                if rendered: lines.append(' | '.join(rendered))
            if len(cells)>100000 or len({c['address'] for c in cells})!=len(cells): raise ValueError('Oversized or duplicate worksheet cells')
            dimension=tree.find('s:dimension',ns)
            result.append({'heading_path':[sheet.attrib['name']],'kind':'worksheet','page_physical':None,
                'text':'\n'.join(lines),'locator':{'sheet':sheet.attrib['name'],'range':dimension.attrib.get('ref') if dimension is not None else None,
                    'OOXML_part':target,'cells':cells,'formula_count':sum(c['formula_source_text'] is not None for c in cells),
                    'read_policy':'ORIGINAL_LITERALS_AND_FORMULA_CACHES_NO_RECALCULATION'}})
        return result


def ingest_supplements(root,corpus,report):
    """Add complete structural views of registered original PDF/XLSX supplements."""
    import pyarrow.parquet as pq
    from .corpus_expansion import parse_document
    validate_canonical(root,corpus,report)
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    sources={r['source_id']:r for r in pq.read_table(corpus/'sources.parquet').to_pylist()}
    sections=pq.read_table(corpus/'sections.parquet').to_pylist();existing={s['source_version_id'] for s in sections};added=[];media_repairs=[]
    for version in versions:
        with (root/version['asset_path']).open('rb') as stream: prefix=stream.read(32)
        if b'%PDF-' in prefix and version['media_type']!='application/pdf':
            provenance=json.loads(version['provenance_json']);provenance['media_type_correction']={
                'previous_declared_type':version['media_type'],'basis':'Actual PDF header within first32bytes, including optional source BOM; original bytes/path unchanged'}
            version['provenance_json']=dumps(provenance);version['media_type']='application/pdf'
            media_repairs.append(version['source_version_id'])
        if 'UNIQUE_LINKED_SUPPLEMENT_DOCUMENT' not in version['representation_roles'] or version['source_version_id'] in existing: continue
        path=root/version['asset_path'];suffix=path.suffix.lower()
        if suffix=='.xlsx': parts=read_xlsx_sections(path)
        elif suffix=='.pdf': parts=parse_document(path.read_bytes(),json.loads(version['provenance_json'])['acquisition_url'])['parts']
        else: continue  # DOCX structural tables use repair-supplements.
        source=sources[version['source_id']]
        for index,part in enumerate(parts):
            text=part['text'];sid='section-'+digest([version['binary_sha256'],'FULL_SUPPLEMENT_STRUCTURAL',index,text])[:28]
            locator=part['locator'] if isinstance(part['locator'],dict) else {'source_locator':part['locator']}
            sections.append({'section_id':sid,'source_id':source['source_id'],'source_version_id':version['source_version_id'],
                'candidate_ids':[a for a in source['aliases'] if re.fullmatch('[SPN][0-9]+',a)],'crop_ids':source['crop_ids'],
                'heading_path':part['heading_path'],'page_physical':part['page_physical'],'section_kind':part['kind'],
                'raw_text':text,'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                'locator_json':dumps(locator|{'part_index':index}),'extraction_view':'FULL_SUPPLEMENT_STRUCTURAL',
                'relevance':'RELEVANCE_REVIEW_REQUIRED','retrieval_eligible':False,'rights_status':version['rights_status'],
                'review_status':'PENDING','eligibility':'HOLD_CONTENT_REVIEW','applicability_json':version['applicability_json'],
                'provenance_json':dumps({'asset_path':version['asset_path'],'source_binary_sha256':version['binary_sha256'],
                    'extraction':'Original OOXML cells with coordinates, no recalculation' if suffix=='.xlsx' else 'Original PDF full-page text; figures require separate visual review'})})
            added.append(sid)
        version['review_status']='STRUCTURAL_EXTRACTION_COMPLETE_CONTENT_REVIEW_PENDING'
    parquet(corpus/'sections.parquet',sections,canonical_schema('sections'))
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    refresh_manifest(corpus,['sections','source_versions'])
    dictionary=read(corpus/'data_dictionary.json')
    dictionary['sections']['locator_semantics']={'worksheet':'Original sheet name, range, OOXML part and sparse typed cells with A1 addresses; lexical values preserved; formulas/caches never recalculated',
        'pdf':'Physical page and original source locator; text extraction does not assert exact unprinted chart values'}
    write(corpus/'data_dictionary.json',dictionary)
    write(report/'supplement_structure.json',{'at':now(),'added_sections':added,'media_type_repairs':media_repairs,'original_files_modified':0,'numeric_facts_added':0})
    validate_canonical(root,corpus,report)
    print(dumps({'supplement_sections_added':len(added),'media_type_repairs':media_repairs}),flush=True)


def same_html_part_position(section,part):
    """Identical text at different original addresses is separate context."""
    locator=json.loads(section['locator_json'])
    previous_dom=locator.get('recovered_dom_start',locator.get('html_dom_start'))
    current_dom=part.get('html_dom_start')
    if previous_dom is not None and current_dom is not None:
        previous_end=locator.get('recovered_dom_end',locator.get('html_dom_end',previous_dom))
        return (previous_dom,previous_end)==(current_dom,part.get('html_dom_end',current_dom))
    original_locator=locator.get('source_locator',locator.get('locator'))
    return bool(original_locator) and original_locator==part.get('locator')


def recover_html_text(root,corpus,report,source_version_id,dom_starts=None,full_structure=False,jats=False):
    """Recover original HTML/JATS structure without rewriting old source spans.

    Full structure is explicit: a legacy whole-document locator view is not a
    reviewed set of sections. Existing primary text is reused only when complete
    text, heading, kind AND original position match. Repeated text at a distinct
    position can carry different treatment/crop context and must remain separate.
    JATS requires explicit full recovery, keeps native node/part locators and
    records graphic references without claiming the remote images were obtained.
    """
    import pyarrow.parquet as pq
    from .corpus_expansion import parse_document
    validate_canonical(root,corpus,report)
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    version=next(v for v in versions if v['source_version_id']==source_version_id)
    expected_media='application/xml' if jats else 'text/html'
    if version['media_type']!=expected_media: raise ValueError('Structured recovery requires original '+expected_media)
    if jats and (not full_structure or dom_starts): raise ValueError('JATS recovery requires full structure without HTML DOM selection')
    source=next(s for s in pq.read_table(corpus/'sources.parquet').to_pylist() if s['source_id']==version['source_id'])
    doc=parse_document((root/version['asset_path']).read_bytes(),source['canonical_urls'][0])
    if jats and doc['metadata'].get('format')!='JATS_XML': raise ValueError('Original document is not JATS XML')
    selected=set(dom_starts or [])
    if selected and full_structure: raise ValueError('Choose full structure or explicit missed DOM runs')
    available={p['html_dom_start'] for p in doc['parts'] if p['kind']=='html_text_run'}
    if selected-available: raise ValueError('Requested original DOM run not found')
    sections=pq.read_table(corpus/'sections.parquet').to_pylist();existing={s['section_id'] for s in sections};added=[]
    for part in doc['parts']:
        if part['kind']!='html_text_run' and not full_structure: continue
        if selected and part['html_dom_start'] not in selected: continue
        text=part['text'];dom_start=part.get('html_dom_start');dom_end=part.get('html_dom_end',dom_start)
        # A successful article-body extractor may supply original binary plus
        # parsed-part offsets, without a full-DOM ordinal. Preserve that actual
        # locator and never invent a DOM coordinate from the part number.
        address=dom_start if dom_start is not None else ['PARSED_PART',part['part_index'],part['start_offset'],part['end_offset']]
        kind=part['kind'];policy='RECOVERED_JATS_STRUCTURAL_PART' if jats else 'RECOVERED_HTML_DOM_RUN' if kind=='html_text_run' else 'RECOVERED_HTML_STRUCTURAL_PART'
        sid='section-'+digest([version['binary_sha256'],policy,address,dom_end,text])[:28]
        if sid in existing: continue
        if full_structure and any(s['source_version_id']==source_version_id and s['extraction_view']=='PRIMARY_STRUCTURAL'
            and s['section_kind']==kind and s['heading_path']==part['heading_path'] and normalized(s['raw_text'])==normalized(text)
            and same_html_part_position(s,part)
            for s in sections): continue
        sections.append({'section_id':sid,'source_id':source['source_id'],'source_version_id':source_version_id,
            'candidate_ids':[a for a in source['aliases'] if re.fullmatch('[SPN][0-9]+',a)],'crop_ids':source['crop_ids'],
            'heading_path':part['heading_path'] or [doc['metadata']['article_title' if jats else 'html_title']],'page_physical':None,'section_kind':kind,
            'raw_text':text,'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),
            'locator_json':dumps({'part_index':part['part_index'] if dom_start is None else None,
                'parsed_text_start':part.get('start_offset') if dom_start is None else None,
                'parsed_text_end':part.get('end_offset') if dom_start is None else None,
                'recovered_dom_start':dom_start,'recovered_dom_end':dom_end,
                'table_rows':part.get('table_rows'),'html_id':part.get('html_id'),
                'source_asset_references':part.get('linked_asset_refs'),
                'source_locator':part['locator'],'document_format':'JATS_XML' if jats else 'HTML','dom_semantics':
                    'Parsed article-body part/text offsets; full-DOM ordinal NOT_AVAILABLE; original binary retained' if dom_start is None else
                    'Original HTML after script/navigation removal and malformed-p unwrapping; original bytes retained'}),
            'extraction_view':'PRIMARY_STRUCTURAL','relevance':'RELEVANCE_REVIEW_REQUIRED','retrieval_eligible':False,
            'rights_status':version['rights_status'],'review_status':'PENDING','eligibility':'HOLD_REVIEW',
            'applicability_json':version['applicability_json'],'provenance_json':dumps({'asset_path':version['asset_path'],
                'source_binary_sha256':version['binary_sha256'],'extraction':part.get('extraction_note','Original parsed JATS structural part' if jats else 'Original parsed HTML structural part'),
                'parser_code_sha256':sha(Path(sys.modules[parse_document.__module__].__file__))})})
        added.append(sid)
    if added:
        parquet(corpus/'sections.parquet',sections,canonical_schema('sections'))
        refresh_manifest(corpus,['sections'])
    write(report/(('jats_recovery_' if jats else 'html_recovery_')+source_version_id[-12:]+'.json'),{'at':now(),'source_version_id':source_version_id,
        'new_section_ids':added,'selected_dom_starts':sorted(selected) if selected else None,'full_structure':full_structure,
        'selection_limit':'All parsed original structural parts selected' if full_structure else 'Explicit selected original runs only; not a claim that all missed runs were ingested' if selected else 'All missed DOM runs selected',
        'recovered_visible_chars':sum(len(s['raw_text']) for s in sections if s['section_id'] in added),
        'original_source_bytes_modified':0,'old_evidence_spans_rewritten':0,'all_recovered_runs_review_pending':True})
    validate_canonical(root,corpus,report)
    print(dumps({'recovered_sections':len(added),'source_version_id':source_version_id}),flush=True)


def recover_pdf_pages(root,corpus,report,source_version_id,pages):
    """Recover explicitly selected original pages; leave review/rights gates closed.

    Native PDF text order avoids the cross-column line interleaving caused by
    global coordinate sorting. It is an extraction view, not guaranteed reading
    order: block geometry and inspected original renders remain authoritative.
    Existing evidence support views and their character offsets are immutable.
    """
    import pyarrow.parquet as pq
    import pymupdf
    if not pages or any(type(p) is not int or p<1 for p in pages):
        raise ValueError('Explicit positive physical PDF pages required')
    validate_canonical(root,corpus,report)
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    version=next(v for v in versions if v['source_version_id']==source_version_id)
    if version['media_type']!='application/pdf': raise ValueError('PDF recovery requires original PDF')
    asset=(root/version['asset_path']).resolve()
    if not inside(asset,corpus.resolve()/'assets/raw') or sha(asset)!=version['binary_sha256']:
        raise ValueError('Original PDF asset path/checksum drift')
    source=next(s for s in pq.read_table(corpus/'sources.parquet').to_pylist() if s['source_id']==version['source_id'])
    sections=pq.read_table(corpus/'sections.parquet').to_pylist();added=[];selected=sorted(set(pages))
    with pymupdf.open(asset) as doc:
        if selected[-1]>len(doc): raise ValueError('Physical PDF page outside original document')
        for number in selected:
            page=doc[number-1];text=page.get_text('text',sort=False)
            sid='section-'+digest([version['binary_sha256'],'RECOVERED_PDF_NATIVE_PAGE_V1',number,text])[:28]
            if any(s['section_id']==sid for s in sections): continue
            if any(s['source_version_id']==source_version_id and s['extraction_view']=='PRIMARY_STRUCTURAL'
                   and s['page_physical']==number and s['section_kind']=='page' and s['raw_text']==text for s in sections): continue
            blocks=[{'bbox':list(b[:4]),'text':b[4],'block_number':b[5]} for b in page.get_text('blocks',sort=False) if b[6]==0]
            sections.append({'section_id':sid,'source_id':source['source_id'],'source_version_id':source_version_id,
                'candidate_ids':[a for a in source['aliases'] if re.fullmatch('[SPN][0-9]+',a)],'crop_ids':source['crop_ids'],
                'heading_path':[],'page_physical':number,'section_kind':'page','raw_text':text,
                'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                'locator_json':dumps({'page_physical':number,'pdf_page_zero_based':number-1,
                    'source_locator':f'PDF physical page {number}','page_rect':list(page.rect),'text_blocks':blocks,
                    'text_order':'PDF_NATIVE_CONTENT_ORDER; inspect columns/figures visually; not OCR or inferred semantic order'}),
                'extraction_view':'PRIMARY_STRUCTURAL','relevance':'RELEVANCE_REVIEW_REQUIRED','retrieval_eligible':False,
                'rights_status':version['rights_status'],'review_status':'PENDING','eligibility':'HOLD_REVIEW',
                'applicability_json':version['applicability_json'],
                'provenance_json':dumps({'asset_path':version['asset_path'],'source_binary_sha256':version['binary_sha256'],
                    'extraction':'PyMuPDF get_text(text,sort=False); native original page text and block geometry',
                    'pymupdf_version':pymupdf.VersionBind,'parser_code_sha256':sha(Path(__file__)),
                    'blank_or_image_only_page':not bool(text.strip()),'ocr_executed':False})})
            added.append(sid)
        page_count=len(doc)
    if added:
        parquet(corpus/'sections.parquet',sections,canonical_schema('sections'))
        refresh_manifest(corpus,['sections'])
    write(report/('pdf_recovery_'+source_version_id[-12:]+'.json'),{'at':now(),'source_version_id':source_version_id,
        'selected_physical_pages':selected,'document_physical_pages':page_count,'new_section_ids':added,
        'selection_limit':'Explicit physical pages only; no automatic whole-document review claim',
        'original_source_bytes_modified':0,'old_evidence_spans_rewritten':0,'new_sections_review_pending':True})
    validate_canonical(root,corpus,report)
    print(dumps({'recovered_sections':len(added),'source_version_id':source_version_id}),flush=True)


def dedup_profile(root, corpus, report):
    import re
    import pyarrow.parquet as pq
    import zipfile
    from xml.etree import ElementTree as ET
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    sections=pq.read_table(corpus/'sections.parquet').to_pylist()
    sources=pq.read_table(corpus/'sources.parquet').to_pylist()
    by_version=defaultdict(list)
    for section in sections: by_version[section['source_version_id']].append(section)
    for v in versions:
        if v['source_version_id'] in by_version: continue
        path=root/v['asset_path']
        if path.suffix!='.docx': continue
        with zipfile.ZipFile(path) as archive:
            raw=archive.read('word/document.xml')
        if b'<!ENTITY' in raw or len(raw)>25*1024*1024: raise ValueError('Unsafe/oversized supplement XML')
        tree=ET.fromstring(raw); ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        body=tree.find('w:body',ns); caption='Supplement'
        for index,element in enumerate(body):
            kind=element.tag.rsplit('}',1)[-1]
            if kind=='p':
                text=''.join(element.itertext()).strip()
                if text: caption=text
            elif kind=='tbl':
                table_rows=[[''.join(cell.itertext()) for cell in row.findall('w:tc',ns)] for row in element.findall('w:tr',ns)]
                text=caption+'\n'+'\n'.join(' | '.join(row) for row in table_rows)
                sid='section-'+digest([v['binary_sha256'],'DOCX_TABLE',index,text])[:28]
                source=next(s for s in sources if s['source_id']==v['source_id'])
                row={'section_id':sid,'source_id':v['source_id'],'source_version_id':v['source_version_id'],'candidate_ids':[a for a in source['aliases'] if re.fullmatch('[SPN][0-9]+',a)],
                    'crop_ids':source['crop_ids'],'heading_path':[caption],'page_physical':None,'section_kind':'supplement_table',
                    'raw_text':text,'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),'locator_json':dumps({'OOXML_body_child':index,'table_rows':table_rows}),
                    'extraction_view':'FULL_SUPPLEMENT_STRUCTURAL','relevance':'RELEVANCE_REVIEW_REQUIRED','retrieval_eligible':False,'rights_status':v['rights_status'],
                    'review_status':'PENDING','eligibility':'HOLD_REVIEW','applicability_json':dumps({'crop_scope':source['crop_ids'],'local_transfer':'UNVALIDATED'}),
                    'provenance_json':dumps({'asset_path':v['asset_path'],'source_binary_sha256':v['binary_sha256'],'extraction':'OOXML cell text, original row/column order'})}
                sections.append(row); by_version[v['source_version_id']].append(row)
    signatures={}; hash_groups=defaultdict(list)
    for v in versions:
        parts=by_version[v['source_version_id']]
        text='\n\n'.join(r['raw_text'] for r in sorted(parts,key=lambda s:(s['page_physical'] or 0,s['section_id'])) if r['extraction_view'] not in {'LEGACY_LOCATOR_VIEW','MULTI_PAGE_LOCATOR_VIEW'})
        scope='STRUCTURAL_SOURCE_EXTRACTION'
        if not text:
            text='\n\n'.join(r['raw_text'] for r in parts); scope='SELECTED_EVIDENCE_SUPPORT_VIEWS_ONLY'
        v['normalized_text_sha256']=hashlib.sha256(normalized(text).encode()).hexdigest() if text else None
        provenance=json.loads(v['provenance_json']); provenance.update(normalized_text_scope=scope,extracted_sections=len(parts))
        v['provenance_json']=dumps(provenance)
        words=re.findall(r'\w+',normalized(text).casefold())
        grams={' '.join(words[i:i+7]) for i in range(max(0,len(words)-6))}
        signatures[v['source_version_id']]=grams
        if v['normalized_text_sha256']: hash_groups[v['normalized_text_sha256']].append(v['source_version_id'])
    candidates=[]
    for i,a in enumerate(versions):
        for b in versions[i+1:]:
            if a['source_id']==b['source_id']: continue
            aa,bb=signatures[a['source_version_id']],signatures[b['source_version_id']]
            if min(len(aa),len(bb))<100: continue
            containment=len(aa&bb)/min(len(aa),len(bb))
            if containment>=.5 or a['normalized_text_sha256']==b['normalized_text_sha256']:
                candidates.append({'pair_id':'pair-'+digest([a['source_version_id'],b['source_version_id']])[:24],
                    'source_a':a['source_id'],'source_b':b['source_id'],'version_a':a['source_version_id'],'version_b':b['source_version_id'],
                    'seven_word_containment':containment,'exact_normalized_hash':a['normalized_text_sha256']==b['normalized_text_sha256'],
                    'disposition':'LINEAGE_REVIEW_REQUIRED_NO_AUTOMATIC_STUDY_MERGE','hash_scope_a':json.loads(a['provenance_json'])['normalized_text_scope'],
                    'hash_scope_b':json.loads(b['provenance_json'])['normalized_text_scope']})
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    parquet(corpus/'sections.parquet',sections,canonical_schema('sections'))
    parquet(report/'near_duplicate_review.parquet',candidates)
    manifest=read(corpus/'corpus_manifest.json'); manifest['counts']['sections']=len(sections)
    for name in ['source_versions','sections']:
        manifest['files'][name+'.parquet']={'sha256':sha(corpus/(name+'.parquet')),'bytes':(corpus/(name+'.parquet')).stat().st_size}
    manifest['dedup_profile']={'normalized_hashes':sum(bool(v['normalized_text_sha256']) for v in versions),'near_duplicate_pairs_for_review':len(candidates),
        'method':'7-word containment >=0.5 screens lineage only; it never proves independent/coincident experiments','all_binary_hashes_unique':len({v['binary_sha256'] for v in versions})==len(versions)}
    write(corpus/'corpus_manifest.json',manifest)
    validate_canonical(root,corpus,report)
    print(dumps({'dedup_profile':manifest['dedup_profile'],'sections':len(sections)}),flush=True)


def repair_supplements(root,corpus,report):
    """Recover every DOCX table, retaining original captions and row cells.

    Earlier selected-table views used an editorial caption. Replace that
    caption with the actual OOXML paragraph and reanchor the unchanged quotes.
    Supplements remain representations of one study, never new studies.
    """
    import zipfile
    from xml.etree import ElementTree as ET
    import pyarrow.parquet as pq
    from .corpus_deep_extraction import normalized_span
    validate_canonical(root,corpus,report)
    sections=pq.read_table(corpus/'sections.parquet').to_pylist()
    evidence=pq.read_table(corpus/'evidence.parquet').to_pylist()
    sources={r['source_id']:r for r in pq.read_table(corpus/'sources.parquet').to_pylist()}
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}; changes=[]
    for version in versions:
        path=root/version['asset_path']
        if path.suffix!='.docx': continue
        with zipfile.ZipFile(path) as archive: raw=archive.read('word/document.xml')
        if b'<!ENTITY' in raw or len(raw)>25*1024*1024: raise ValueError('Unsafe supplement XML')
        body=ET.fromstring(raw).find('w:body',ns); caption='Supplement'
        for index,element in enumerate(body):
            if element.tag.endswith('}p'):
                text=''.join(element.itertext()).strip()
                if text: caption=text
                if re.match(r'(?:Supplementary\s+)?(?:Figure|Fig\.?)\s+(?:S?\d+|SEQ\b)',text,re.I):
                    sid='section-'+digest([version['binary_sha256'],'DOCX_FIGURE_CAPTION',index,text])[:28]
                    if not any(s['section_id']==sid for s in sections):
                        source=sources[version['source_id']]
                        sections.append({'section_id':sid,'source_id':source['source_id'],'source_version_id':version['source_version_id'],
                            'candidate_ids':[a for a in source['aliases'] if re.fullmatch('[SPN][0-9]+',a)],'crop_ids':source['crop_ids'],
                            'heading_path':['Original supplement figure legends'],'page_physical':None,'section_kind':'figure_caption',
                            'extraction_view':'FULL_SUPPLEMENT_STRUCTURAL','raw_text':text,'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                            'locator_json':dumps({'OOXML_body_child':index,'OOXML_part':'word/document.xml',
                                'semantic_limit':'Caption number is original text; embedded media order alone cannot prove figure pairing'}),
                            'relevance':'RELEVANCE_REVIEW_REQUIRED','retrieval_eligible':False,'rights_status':version['rights_status'],
                            'review_status':'PENDING','eligibility':'HOLD_REVIEW','applicability_json':version['applicability_json'],
                            'provenance_json':dumps({'asset_path':version['asset_path'],'source_binary_sha256':version['binary_sha256']})})
                        changes.append({'section_id':sid,'old_sha256':None,'new_sha256':hashlib.sha256(text.encode()).hexdigest(),'figure_caption':True})
                continue
            if not element.tag.endswith('}tbl'): continue
            cells=[[''.join(cell.itertext()) for cell in row.findall('w:tc',ns)] for row in element.findall('w:tr',ns)]
            text=caption+'\n'+'\n'.join(' | '.join(row) for row in cells)
            table_num=re.search(r'\bTable\s+(S?\d+)',caption,re.I)
            table_num=table_num.group(1) if table_num else None
            sid='section-'+digest([version['binary_sha256'],'DOCX_TABLE',index,text])[:28]
            existing=next((s for s in sections if s['section_id']==sid),None)
            if existing is None and table_num:
                existing=next((s for s in sections if s['source_version_id']==version['source_version_id'] and
                    s['section_kind']=='supplement_table' and re.search(r'\bTable\s+'+re.escape(table_num)+r'\b',' '.join(s['heading_path']),re.I)),None)
            if existing is None:
                source=sources[version['source_id']]
                existing={'section_id':sid,'source_id':source['source_id'],'source_version_id':version['source_version_id'],
                    'candidate_ids':[a for a in source['aliases'] if re.fullmatch('[SPN][0-9]+',a)],'crop_ids':source['crop_ids'],
                    'page_physical':None,'section_kind':'supplement_table','extraction_view':'FULL_SUPPLEMENT_STRUCTURAL',
                    'relevance':'RELEVANCE_REVIEW_REQUIRED','retrieval_eligible':False,'rights_status':version['rights_status'],
                    'review_status':'PENDING','eligibility':'HOLD_REVIEW','applicability_json':dumps({'crop_scope':source['crop_ids'],'local_transfer':'UNVALIDATED'}),
                    'provenance_json':dumps({'asset_path':version['asset_path'],'source_binary_sha256':version['binary_sha256']})}
                sections.append(existing)
            old_hash=existing.get('raw_text_sha256')
            locator={'OOXML_body_child':index,'table_number':table_num,'table_rows':cells,
                'source_locator':'DOCX original caption and table rows; structural separators are editorial delimiters'}
            existing.update(raw_text=text,raw_text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                heading_path=[caption],locator_json=dumps(locator))
            provenance=json.loads(existing['provenance_json']); provenance.update(table_rows=cells,
                caption_policy='ORIGINAL_OOXML_PARAGRAPH; no generated assertion in raw_text',
                OOXML_body_child=index,source_binary_sha256=version['binary_sha256'])
            existing['provenance_json']=dumps(provenance)
            if old_hash!=existing['raw_text_sha256']:
                changes.append({'section_id':existing['section_id'],'old_sha256':old_hash,'new_sha256':existing['raw_text_sha256'],'table':table_num})
            for row in evidence:
                if row['section_id']!=existing['section_id']: continue
                span=normalized_span(text,row['quote_raw'])
                if span is None: raise ValueError('Original supplement cannot reanchor evidence '+row['evidence_id'])
                row.update(span_start=span[0],span_end=span[1],quote_raw=text[span[0]:span[1]],
                    locator_json=dumps(locator|{'span_start':span[0],'span_end':span[1]}))
    parquet(corpus/'sections.parquet',sections,canonical_schema('sections'))
    parquet(corpus/'evidence.parquet',evidence,canonical_schema('evidence'))
    refresh_manifest(corpus,['sections','evidence'],{'supplement_caption_policy':'ORIGINAL_OOXML_PARAGRAPHS_AND_CELLS'})
    write(report/'supplement_recovery.json',{'at':now(),'changes':changes,'new_sections':sum(c['old_sha256'] is None for c in changes),
        'source_originals_changed':0,'quotes_reanchored_without_value_changes':sum(e['source_version_id'] in {v['source_version_id'] for v in versions if v['asset_path'].endswith('.docx')} for e in evidence)})
    return validate_canonical(root,corpus,report)


def refresh_manifest(corpus, names, extra=None):
    """Update an unpublished export after a validated, canonical-only operation."""
    import pyarrow.parquet as pq
    manifest=read(corpus/'corpus_manifest.json')
    if manifest['status']!='UNPUBLISHED_RESEARCH_CANONICAL':
        raise ValueError('Only unpublished research exports may be changed')
    previous=sha(corpus/'corpus_manifest.json')
    history=corpus/'archives/manifest_history'/(previous+'.json')
    history.parent.mkdir(parents=True,exist_ok=True)
    if not history.exists(): history.write_bytes((corpus/'corpus_manifest.json').read_bytes())
    manifest['previous_manifest_sha256']=previous
    manifest['previous_manifest_path']=history.relative_to(corpus).as_posix()
    manifest['update_code_sha256']=sha(Path(__file__))
    for name in names:
        path=corpus/(name+'.parquet')
        manifest['counts'][name]=pq.read_metadata(path).num_rows
        manifest['files'][path.name]={'sha256':sha(path),'bytes':path.stat().st_size}
    manifest.update(extra or {})
    manifest['updated_at']=now()
    write(corpus/'corpus_manifest.json',manifest)
    return manifest


def read_review_plan(corpus,manifest):
    """Only consume the exact immutable decision bytes named by the manifest."""
    expected=manifest.get('review_decisions_sha256','')
    if not re.fullmatch('[a-f0-9]{64}',expected): raise ValueError('Missing review-plan checksum')
    path=(corpus/manifest.get('review_decisions_asset','')).resolve()
    if not inside(path,(corpus/'assets/review_decisions').resolve()) or path.name!=expected+'.json':
        raise ValueError('Invalid content-addressed review-plan path')
    if sha(path)!=expected: raise ValueError('Review-plan content checksum drift')
    return read(path)


def apply_review(root, corpus, report, decisions):
    """Apply explicit source-anchored research decisions, retaining all old notes.

    This is agent source review, never human/author approval or runtime release.
    Exact section hashes and evidence anchors are checked before any write.
    """
    import pyarrow.parquet as pq
    validate_canonical(root,corpus,report)
    plan=read(decisions); names=['sources','source_versions','sections','evidence','facts','experimental_observations']
    decision_hash=sha(decisions)
    decision_asset=corpus/'assets/review_decisions'/(decision_hash+'.json')
    decision_asset.parent.mkdir(parents=True,exist_ok=True)
    if not decision_asset.exists(): decision_asset.write_bytes(Path(decisions).read_bytes())
    if sha(decision_asset)!=decision_hash: raise ValueError('Existing review-plan content checksum drift')
    tables={name:pq.read_table(corpus/(name+'.parquet')).to_pylist() for name in names}
    if plan.get('new_structural_sections'):
        assets={r['sha256']:r for r in read(corpus/'review_assets.json')}
        versions={r['source_version_id']:r for r in tables['source_versions']}
        for action in plan['new_structural_sections']:
            original=assets.get(action['original_image_sha256']);version=versions[action['source_version_id']]
            if not original or original.get('source_version_id')!=version['source_version_id']:
                raise ValueError('Transcribed table has no registered original figure binding')
            if sha(root/original['asset_path'])!=action['original_image_sha256']: raise ValueError('Original table image drift')
            source=next(r for r in tables['sources'] if r['source_id']==version['source_id'])
            caption=next(r for r in tables['sections'] if r['section_id']==action['caption_section_id'])
            if caption['source_version_id']!=version['source_version_id'] or caption['raw_text_sha256']!=action['caption_section_sha256']:
                raise ValueError('Image-table caption binding drift')
            text=action['raw_text'];sid='section-'+digest([version['binary_sha256'],'ORIGINAL_IMAGE_TABLE_TRANSCRIPTION',action['original_image_sha256'],text])[:28]
            if sid!=action['section_id']: raise ValueError('Transcribed section ID drift')
            existing=next((r for r in tables['sections'] if r['section_id']==sid),None)
            view='PRIMARY_STRUCTURAL' if caption['extraction_view']=='PRIMARY_STRUCTURAL' else 'FULL_SUPPLEMENT_STRUCTURAL'
            if existing:
                # A main-article image table is not a supplementary document.
                # Correct the structural label without rewriting its raw span.
                existing.update(extraction_view=view,page_physical=caption['page_physical'])
                continue
            tables['sections'].append({'section_id':sid,'source_id':source['source_id'],'source_version_id':version['source_version_id'],
                'candidate_ids':caption['candidate_ids'],'crop_ids':source['crop_ids'],'heading_path':action['heading_path'],
                'page_physical':caption['page_physical'],'section_kind':'original_image_table_transcription','raw_text':text,
                'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                'locator_json':dumps({'original_image_sha256':action['original_image_sha256'],'original_image_path':original['asset_path'],
                    'caption_section_id':caption['section_id'],'table_rows':action['table_rows'],'table_columns':action['table_columns'],
                    'source_locator':original.get('article_image_url'),'transcription_policy':'AGENT_VISUAL_TRANSCRIPTION_NOT_OCR_OR_AUTHOR_APPROVAL; separators editorial; original image authoritative'}),
                'extraction_view':view,'relevance':'RELEVANCE_REVIEW_REQUIRED','retrieval_eligible':False,
                'rights_status':version['rights_status'],'review_status':'PENDING','eligibility':'HOLD_RIGHTS_AND_TRANSCRIPTION_REVIEW',
                'applicability_json':version['applicability_json'],
                'provenance_json':dumps({'original_image_sha256':action['original_image_sha256'],'source_binary_sha256':version['binary_sha256'],
                    'asset_path':version['asset_path'],'review_decisions_sha256':decision_hash,'scientific_values_never_inferred_from_bars':True})})
    sections={r['section_id']:r for r in tables['sections']}
    facts={r['fact_id']:r for r in tables['facts']}
    evidence={r['evidence_id']:r for r in tables['evidence']}
    ledger=[]
    source_by_id={r['source_id']:r for r in tables['sources']}
    for action in plan.get('source_scope_reviews',[]):
        source=next(r for r in tables['sources'] if action['candidate_id'] in r['aliases'])
        anchor=sections[action['bibliography_section_id']]
        if anchor['source_id']!=source['source_id'] or anchor['raw_text_sha256']!=action['bibliography_section_sha256']:
            raise ValueError('Bibliographic review anchor drift')
        provenance=json.loads(source['provenance_json'])
        if action.get('reviewed_title') is not None:
            title=action['reviewed_title']
            if not isinstance(title,str) or not normalized(title) or normalized(title) not in normalized(anchor['raw_text']):
                raise ValueError('Reviewed source title requires exact original anchor text')
            if source['title']!=title:
                provenance.setdefault('title_review_history',[]).append({'previous_title':source['title'],
                    'reviewed_title':title,'anchor_section_id':anchor['section_id'],
                    'anchor_sha256':anchor['raw_text_sha256'],'review_decisions_sha256':decision_hash})
                source['title']=title
        source.update(authors=action['authors'],publication_year=action['publication_year'])
        provenance['priority_scope_review']=action
        source['provenance_json']=dumps(provenance)
    for action in plan['section_decisions']:
        row=sections[action['section_id']]
        if row['raw_text_sha256']!=action['raw_text_sha256']: raise ValueError('Review section drift')
        if action['retrieval_eligible'] and row['rights_status']!='VERIFIED_CC_BY_4_0': raise ValueError('Rights gate')
        if action['retrieval_eligible'] and action['relevance']!='RELEVANT': raise ValueError('Eligible section requires exact RELEVANT classification')
        row.update(review_status='REVIEWED',relevance=action['relevance'],retrieval_eligible=action['retrieval_eligible'],
                   eligibility='RESEARCH_RETRIEVAL_ONLY' if action['retrieval_eligible'] else 'EXCLUDED_FROM_RETRIEVAL')
        provenance=json.loads(row['provenance_json']); provenance['canonical_review']=action['reason']
        provenance['canonical_review_disposition']=action.get('disposition')
        provenance['review_authority']='AGENT_SOURCE_REVIEW_NOT_HUMAN_APPROVAL'
        if action.get('header_context_span'):
            start,end=action['header_context_span']
            if not 0<=start<end<=len(row['raw_text']): raise ValueError('Invalid table header source span')
            provenance['table_header_source_span']={'start_char':start,'end_char':end,
                'raw_text_sha256':row['raw_text_sha256'],'header_text':row['raw_text'][start:end]}
        row['provenance_json']=dumps(provenance)
        if action.get('disposition'):
            ledger.append({'entity_type':'section','entity_id':row['section_id'],'fact_id':None,'evidence_id':None,
                'section_id':row['section_id'],'original_conflict_note':None,'disposition':action['disposition'],'reason':action['reason']})
    for action in plan.get('new_evidence',[]):
        row=sections[action['section_id']]; quote=action['quote_raw']
        if action['crop_id'] not in row['crop_ids']: raise ValueError('Evidence crop does not match source section')
        start=row['raw_text'].find(quote)
        if start<0 or row['raw_text'].find(quote,start+1)>=0: raise ValueError('New evidence requires a unique exact source span')
        eid='evidence-'+digest([row['source_version_id'],row['section_id'],action['crop_id'],quote])[:28]
        if eid!=action['evidence_id']: raise ValueError('Evidence ID drift')
        verification=('EXACT_ORIGINAL_OOXML_ROW' if row['section_kind']=='supplement_table' else
            'AGENT_VISUAL_IMAGE_TABLE_TRANSCRIPTION_SPAN_NOT_DIGITAL_SOURCE_QUOTE' if row['section_kind']=='original_image_table_transcription' else 'EXACT_SOURCE_CHAR_SPAN')
        if eid in evidence:
            evidence[eid]['verification_status']=verification
            evidence[eid]['review_status']='SOURCE_SPAN_VERIFIED_NOT_HUMAN_APPROVED'
            continue
        item={'evidence_id':eid,'source_id':row['source_id'],'source_version_id':row['source_version_id'],
            'section_id':row['section_id'],'crop_id':action['crop_id'],'statement':quote,'quote_raw':quote,
            'span_start':start,'span_end':start+len(quote),'locator_json':dumps(json.loads(row['locator_json'])|{'span_start':start,'span_end':start+len(quote)}),
            'aliases':[],'verification_status':verification,'runtime_fact_ids':[],
            'review_status':'SOURCE_SPAN_VERIFIED_NOT_HUMAN_APPROVED','eligibility':'SOURCE_EVIDENCE_NOT_FIELD_RULE',
            'applicability_json':row['applicability_json'],'provenance_json':dumps({'review_decisions_sha256':sha(decisions),'caption_and_header_section_id':row['section_id']})}
        tables['evidence'].append(item); evidence[eid]=item
    allowed={'cultivar','variable','study_design_json','definition_json','review_status','age_basis','age_min_days','age_max_days','growth_stage','production_system','scope'}
    def review_fact(action):
        row=facts[action['fact_id']]
        if row['evidence_id']!=action['evidence_id']: raise ValueError('Fact review anchor drift')
        if set(action.get('changes',{}))-allowed: raise ValueError('Review cannot change values or promote runtime')
        provenance=json.loads(row['provenance_json'])
        provenance['canonical_review']={'disposition':action['disposition'],'reason':action['reason'],
            'original_conflict_note':row['conflict_note'],'authority':'AGENT_SOURCE_REVIEW_NOT_HUMAN_APPROVAL'}
        for key,value in action.get('changes',{}).items():
            if row.get(key)!=value:
                provenance.setdefault('pre_change_values_first_recorded_here',{}).setdefault(key,
                    {'value':row.get(key),'recorded_before_decision_sha256':decision_hash})
        row.update(action.get('changes',{})); row['provenance_json']=dumps(provenance)
        ledger.append({'entity_type':'fact','entity_id':row['fact_id'],'fact_id':row['fact_id'],'evidence_id':row['evidence_id'],
                       'section_id':evidence[row['evidence_id']]['section_id'],
                       'original_conflict_note':row['conflict_note'],'disposition':action['disposition'],'reason':action['reason']})
    planned_fact_ids={'fact-'+digest([a['evidence_id'],a['definition']])[:27] for a in plan.get('additional_measurements',[])}
    deferred=[]
    for action in plan['fact_decisions']:
        if action['fact_id'] in facts: review_fact(action)
        elif action['fact_id'] in planned_fact_ids: deferred.append(action)
        else: raise ValueError('Review references an unknown fact outside this plan')
    for action in plan.get('additional_measurements',[]):
        eid=action['evidence_id']; anchor=evidence[eid]
        standalone=action.get('standalone_reference') is True
        if standalone:
            if (action.get('template_fact_id') is not None or action.get('observation_projection') is not False
                or action.get('knowledge_type') not in {'BOTANICAL_DESCRIPTION','GENERAL_REFERENCE','AGRONOMIC_REFERENCE'}):
                raise ValueError('Standalone source assertions must be explicit nonexperimental references without a template')
            # A new work can have a reviewed reference before any measurement
            # exists. Its identity comes exclusively from its exact evidence;
            # never borrow source/age/publication metadata from another work.
            template={field.name:None for field in canonical_schema('facts')}
            template.update(crop_id=anchor['crop_id'],evidence_id=eid,applicability_json=dumps({'local_transfer':'UNVALIDATED'}),
                scope='SOURCE_REFERENCE_ONLY',aliases=[],already_published=False,runtime_eligible=False)
        else: template=facts[action['template_fact_id']]
        template_anchor=evidence.get(template['evidence_id'])
        if not template_anchor or anchor['source_id']!=template_anchor['source_id'] or anchor['crop_id']!=template['crop_id']:
            raise ValueError('Measurement source/crop mismatch')
        section=sections[anchor['section_id']]
        for token in action['required_source_tokens']:
            if token not in anchor['quote_raw']: raise ValueError('Measurement value absent from its exact evidence quote: '+token)
        definition=action['definition']; fid='fact-'+digest([eid,definition])[:27]
        experimental=action.get('observation_projection',True)
        if not experimental and action.get('knowledge_type') not in {'BOTANICAL_DESCRIPTION','GENERAL_REFERENCE','AGRONOMIC_REFERENCE'}:
            raise ValueError('Only explicit nonexperimental references may omit an observation projection')
        if fid in facts: continue
        row=dict(template); row.update(fact_id=fid,evidence_id=eid,source_version_id=anchor['source_version_id'],origin='CANONICAL_REVIEW_EXTRACTION',aliases=[],
            already_published=False,runtime_eligible=False,parent_fact_id=None,
            eligibility='RESEARCH_OBSERVATION_NOT_RUNTIME_RULE' if experimental else 'RESEARCH_REFERENCE_NOT_RUNTIME_RULE',
            applicability_json=dumps({**json.loads(template['applicability_json'] or '{}'),'local_transfer':'UNVALIDATED',
                                      'canonical_extraction_not_published_approval':True}),
            variable=definition['variable'],value_json=dumps(definition['value']),unit=definition['unit'],
            definition_json=dumps(definition),**action['fact_metadata'],
            knowledge_type=action.get('knowledge_type','GROWTH_OBSERVATION'),fact_type='STRUCTURED_SOURCE_OBSERVATION' if experimental else 'STRUCTURED_SOURCE_REFERENCE',
            review_status=action.get('review_status','SOURCE_TABLE_VERIFIED'),conflict_note=None,
            provenance_json=dumps({'candidate_id':action['candidate_id'],'review':action['review_note'],
                'metadata_template_fact_id':template['fact_id'],'metadata_template_source_version_id':template['source_version_id'],
                'measurement_definition':definition,'review_authority':'AGENT_SOURCE_REVIEW_NOT_HUMAN_APPROVAL'}))
        if set(action['fact_metadata'])-{'cultivar','age_basis','age_min_days','age_max_days','growth_stage','production_system','scope'}: raise ValueError('Invalid measurement metadata override')
        design=json.loads(row['study_design_json'] or '{}'); design.update(cultivar=row['cultivar'],measurement_time=definition['measurement_time'],
            treatment_group=definition['treatment'],statistical_significance=action['statistical_note'])
        updates=action.get('study_design_updates',{})
        if set(updates)-{'age_basis','control_group','controlled_variables','experimental_environment','exposure_duration',
                         'independent_variable','measurement_time','sample_size','study_type','treatment_group'}:
            raise ValueError('Unsupported study-design review field')
        design.update(updates)
        row['study_design_json']=dumps(design); tables['facts'].append(row); facts[fid]=row
        if experimental: tables['experimental_observations'].append({'observation_id':'observation-'+fid.removeprefix('fact-'),
            'fact_id':fid,'evidence_id':eid,'source_version_id':row['source_version_id'],'crop_id':row['crop_id'],
            'variable':row['variable'],'value_json':row['value_json'],'unit':row['unit'],
            'measurement_definition_json':row['definition_json'],'study_design_json':row['study_design_json'],
            'review_status':row['review_status'],'eligibility':'RESEARCH_ONLY','applicability_json':row['applicability_json'],
            'provenance_json':dumps({'fact_id':fid,'review_decisions_sha256':sha(decisions)})})
    # A saved plan may include a later source-context correction to an assertion
    # it creates. Replaying that plan on a fresh base must not depend on a prior
    # interactive run having already created the fact. Keep the same anchors and
    # allowed-field restrictions; values/runtime promotion remain prohibited.
    for action in deferred: review_fact(action)
    for observation in tables['experimental_observations']:
        fact=facts[observation['fact_id']]
        observation['study_design_json']=fact['study_design_json']
        observation['measurement_definition_json']=fact['definition_json']
        observation['variable']=fact['variable']
        if fact['origin']=='CANONICAL_REVIEW_EXTRACTION':
            provenance=json.loads(observation['provenance_json'])
            provenance['review_decisions_sha256']=decision_hash
            provenance['review_decisions_asset']=decision_asset.relative_to(corpus).as_posix()
            observation['provenance_json']=dumps(provenance)
    for version in tables['source_versions']:
        if 'UNIQUE_LINKED_SUPPLEMENT_DOCUMENT' not in version['representation_roles']: continue
        parts=[s for s in tables['sections'] if s['source_version_id']==version['source_version_id']]
        if parts and all(s['review_status']=='REVIEWED' for s in parts):
            version['review_status']='AGENT_PRIORITY_SCOPE_REVIEWED_WITH_EXPLICIT_SECTION_DISPOSITIONS'
            version['eligibility']='SECTION_GATES_APPLY_RESEARCH_ONLY'
    for name in names: parquet(corpus/(name+'.parquet'),tables[name],canonical_schema(name))
    refresh_manifest(corpus,names,{'review_decisions_sha256':decision_hash,'review_decisions_asset':decision_asset.relative_to(corpus).as_posix(),
        'retrieval_eligible_sections':sum(r['retrieval_eligible'] for r in tables['sections']),
        'review_authority':'AGENT_SOURCE_REVIEW_NOT_HUMAN_OR_AUTHOR_APPROVAL'})
    parquet(report/'conflict_adjudication.parquet',ledger)
    write(report/'review_application.json',{'at':now(),'decision_sha256':sha(decisions),'section_decisions':len(plan['section_decisions']),
        'fact_decisions':len(plan['fact_decisions']),'counts':{k:len(v) for k,v in tables.items()},'runtime_promotions':0,
        'dispositions':dict(Counter(r['disposition'] for r in ledger))})
    return validate_canonical(root,corpus,report)


def add_representation(root,corpus,report,candidate_id,asset_path,url):
    """Add a normally acquired original PDF after primary identity/rights checks."""
    import pyarrow.parquet as pq
    import pymupdf
    from .corpus_expansion import parse_document,fold
    validate_canonical(root,corpus,report)
    corpus=corpus.resolve();asset_path=asset_path.resolve()
    if not inside(corpus,root) or not inside(asset_path,root): raise ValueError('Representation paths must remain in the workspace')
    sources=pq.read_table(corpus/'sources.parquet').to_pylist()
    source=next(s for s in sources if candidate_id in s['aliases'])
    raw=asset_path.read_bytes()
    if not raw.startswith(b'%PDF'): raise ValueError('Only actual original PDF bytes accepted here')
    doc=parse_document(raw,url)
    with pymupdf.open(stream=raw,filetype='pdf') as pdf:
        for link in pdf[0].get_links():
            if link.get('uri'): doc.setdefault('links',[]).append({'url':link['uri']})
    primary=normalized(doc['parts'][0]['text'])
    if not source['doi'] or source['doi'].casefold() not in primary.casefold(): raise ValueError('Primary-page DOI identity mismatch')
    title_words=set(re.findall(r'\w+',fold(source['title'])))
    if len(title_words&set(re.findall(r'\w+',fold(primary))))/max(1,len(title_words))<.85: raise ValueError('Primary title identity mismatch')
    proof=license_proof(doc)
    if proof['status']!='VERIFIED_CC_BY_4_0': raise ValueError('Actual PDF license not established')
    hash_=hashlib.sha256(raw).hexdigest();versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    existing=next((v for v in versions if v['binary_sha256']==hash_),None)
    if existing:
        if existing['source_id']!=source['source_id']: raise ValueError('Identical bytes are assigned to another source; reconcile identity first')
        print('REPRESENTATION_ALREADY_CANONICAL',existing['source_version_id'],flush=True);return
    asset=corpus/'assets/raw'/(hash_+'.pdf')
    if not asset.exists(): os.link(asset_path,asset)
    version_id='version-'+hash_
    versions.append({'source_version_id':version_id,'source_id':source['source_id'],'binary_sha256':hash_,
        'asset_path':asset.relative_to(root).as_posix(),'logical_bytes':len(raw),'media_type':'application/pdf',
        'representation_roles':['RECOVERED_ORIGINAL_PDF_FOR_FIGURE_VERIFICATION'],'legacy_version_ids':[],'object_paths':[],
        'normalized_text_sha256':hashlib.sha256(normalized(doc['text']).encode()).hexdigest(),
        'license':proof['license'],'rights_status':proof['status'],'license_proof_json':dumps(proof),
        'review_status':'PRIMARY_TITLE_DOI_BINARY_AND_LICENSE_VERIFIED','eligibility':'LICENSED_RESEARCH_ONLY',
        'applicability_json':dumps({'local_transfer':'UNVALIDATED','independent_study':False}),
        'provenance_json':dumps({'acquisition_url':url,'registered_at':now(),'canonical_candidate_id':candidate_id,
            'input_path':asset_path.relative_to(root).as_posix(),'identity_basis':'Primary title+DOI+author CC-BY4.0 colophon',
            'representation_only_not_independent_study':True})})
    sections=pq.read_table(corpus/'sections.parquet').to_pylist()
    for index,part in enumerate(doc['parts']):
        text=part['text'];sid='section-'+digest([hash_,'RECOVERED_ALTERNATE',index,text])[:28]
        sections.append({'section_id':sid,'source_id':source['source_id'],'source_version_id':version_id,
            'candidate_ids':[candidate_id],'crop_ids':source['crop_ids'],'heading_path':part['heading_path'],
            'page_physical':part['page_physical'],'section_kind':part['kind'],'raw_text':text,
            'raw_text_sha256':hashlib.sha256(text.encode()).hexdigest(),'locator_json':dumps({'page_physical':part['page_physical'],
                'part_index':index,'source_locator':part['locator']}),'extraction_view':'ALTERNATE_STRUCTURAL',
            'relevance':'ALTERNATE_SOURCE_VIEW_NOT_EXTRA_STUDY','retrieval_eligible':False,'rights_status':proof['status'],
            'review_status':'IDENTITY_AND_LICENSE_VERIFIED_ALTERNATE_VIEW','eligibility':'SOURCE_VERIFICATION_VIEW_NOT_RETRIEVAL',
            'applicability_json':dumps({'local_transfer':'UNVALIDATED','independent_study':False}),
            'provenance_json':dumps({'asset_path':asset.relative_to(root).as_posix(),'source_binary_sha256':hash_,'acquisition_url':url})})
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    parquet(corpus/'sections.parquet',sections,canonical_schema('sections'))
    refresh_manifest(corpus,['source_versions','sections'])
    write(report/('representation_'+candidate_id+'.json'),{'at':now(),'source_id':source['source_id'],'source_version_id':version_id,
        'binary_sha256':hash_,'bytes':len(raw),'actual_license_proof':proof,'url':url,'source_count_added':0,'version_count_added':1})
    validate_canonical(root,corpus,report)
    print('REPRESENTATION_ADDED',candidate_id,version_id,len(raw),flush=True)


def add_supplement_bundle(root,corpus,report,candidate_id,bundle_path,url,member_name):
    """Register a public OA bundle and only its unique linked supplement files.

    Article-specific JATS linkage and the original author license are required.
    Archive member paths never become filesystem targets. GIF/JPEG thumbnails
    remain in the original bundle; they do not multiply document/study counts.
    """
    import io,zipfile
    import pyarrow.parquet as pq
    validate_canonical(root,corpus,report)
    corpus=corpus.resolve();bundle_path=bundle_path.resolve()
    if not inside(corpus,root) or not inside(bundle_path,root): raise ValueError('Bundle paths must remain in workspace')
    source=next(r for r in pq.read_table(corpus/'sources.parquet').to_pylist() if candidate_id in r['aliases'])
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    article=next((v for v in versions if v['source_id']==source['source_id'] and v['rights_status']=='VERIFIED_CC_BY_4_0'
                  and Path(v['asset_path']).suffix in {'.html','.xml'} and member_name in (root/v['asset_path']).read_text(encoding='utf-8',errors='replace')),None)
    if article is None: raise ValueError('No licensed article-specific original supplement link')
    created=[]
    def add_bytes(raw,suffix,role,parent=None,member=None,original=None):
        hash_=hashlib.sha256(raw).hexdigest();existing=next((v for v in versions if v['binary_sha256']==hash_),None)
        if existing:
            if existing['source_id']!=source['source_id']: raise ValueError('Bundle bytes already belong to another document identity')
            return existing['source_version_id']
        asset=corpus/'assets/raw'/(hash_+suffix)
        if not asset.exists():
            if original is not None: os.link(original,asset)
            else: asset.write_bytes(raw)
        if sha(asset)!=hash_: raise ValueError('Supplement content drift')
        vid='version-'+hash_
        media={'.zip':'application/zip','.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
               '.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','.pdf':'application/pdf'}[suffix]
        proof=json.loads(article['license_proof_json'])|{'linked_original_supplement':member_name,'article_source_version_id':article['source_version_id'],
            'scope':'Author-provided original supplement linked by the licensed article; preserve third-party notices; no runtime promotion'}
        versions.append({'source_version_id':vid,'source_id':source['source_id'],'binary_sha256':hash_,
            'asset_path':asset.relative_to(root).as_posix(),'logical_bytes':len(raw),'media_type':media,
            'representation_roles':[role],'legacy_version_ids':[],'object_paths':[],'normalized_text_sha256':None,
            'license':'CC-BY-4.0','rights_status':'VERIFIED_CC_BY_4_0','license_proof_json':dumps(proof),
            'review_status':'ORIGINAL_SUPPLEMENT_LINK_AND_BINARY_VERIFIED_CONTENT_REVIEW_PENDING','eligibility':'HOLD_CONTENT_REVIEW',
            'applicability_json':dumps({'local_transfer':'UNVALIDATED','independent_study':False}),
            'provenance_json':dumps({'acquisition_url':url,'registered_at':now(),'canonical_candidate_id':candidate_id,
                'article_source_version_id':article['source_version_id'],'container_source_version_id':parent,
                'container_member_name':member,'linked_supplement_name':member_name,'representation_only_not_independent_study':True})})
        created.append({'source_version_id':vid,'role':role,'bytes':len(raw),'asset_path':asset.relative_to(root).as_posix()})
        return vid
    raw=bundle_path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        checked_zip_members(outer)
        if member_name not in outer.namelist(): raise ValueError('Expected article supplement is absent')
        inner_raw=outer.read(member_name)
    nested=Path(member_name).suffix.lower()=='.zip'
    if nested:
        with zipfile.ZipFile(io.BytesIO(inner_raw)) as inner:
            members=checked_zip_members(inner)
            selected=[m for m in members if Path(m.filename).suffix.lower() in {'.xlsx','.pdf','.docx'} and not m.is_dir()]
            if not selected: raise ValueError('No supported original supplement documents')
            # Validate/decompress all selected members before registering metadata.
            contents=[(member.filename,inner.read(member)) for member in selected]
    elif Path(member_name).suffix.lower() in {'.xlsx','.pdf','.docx'}:
        contents=[(member_name,inner_raw)]
    else: raise ValueError('Unsupported article-linked supplement type')
    for name,content in contents:
        suffix=Path(name).suffix.lower()
        if suffix in {'.xlsx','.docx'}:
            with zipfile.ZipFile(io.BytesIO(content)) as doc: checked_zip_members(doc)
        elif b'%PDF-' not in content[:32]: raise ValueError('Supplement is not actual PDF bytes')
    outer_id=add_bytes(raw,'.zip','OA_REPOSITORY_SUPPLEMENT_BUNDLE',original=bundle_path)
    container_id=add_bytes(inner_raw,'.zip','ARTICLE_LINKED_SUPPLEMENT_ARCHIVE',outer_id,member_name) if nested else outer_id
    for name,content in contents:
        add_bytes(content,Path(name).suffix.lower(),'UNIQUE_LINKED_SUPPLEMENT_DOCUMENT',container_id,name)
    parquet(corpus/'source_versions.parquet',versions,canonical_schema('source_versions'))
    refresh_manifest(corpus,['source_versions'])
    write(report/('supplement_bundle_'+candidate_id+'.json'),{'at':now(),'candidate_id':candidate_id,'source_id':source['source_id'],
        'article_source_version_id':article['source_version_id'],'url':url,'original_bundle_sha256':hashlib.sha256(raw).hexdigest(),
        'expected_linked_member':member_name,'registered_versions':created,'source_count_added':0,'content_review':'PENDING'})
    validate_canonical(root,corpus,report)
    print('SUPPLEMENT_VERSIONS_ADDED',candidate_id,len(created),flush=True)


def register_review_images(root,corpus,paths,source_version_id=None,member_name=None):
    """Keep explicitly inspected page renders once, linked to original bytes."""
    import pyarrow.parquet as pq
    corpus=corpus.resolve()
    catalog=read(corpus/'review_assets.json') if (corpus/'review_assets.json').exists() else []
    versions={r['source_version_id']:r for r in pq.read_table(corpus/'source_versions.parquet').to_pylist()}
    sections=pq.read_table(corpus/'sections.parquet').to_pylist()
    for relative in paths:
        path=(root/relative).resolve()
        if not inside(path,root/'.runtime/canonical_stage/review') or path.suffix!='.png': raise ValueError('Only explicit local review PNGs may be registered')
        original_member=None
        if member_name:
            import zipfile,pymupdf
            if source_version_id not in versions: raise ValueError('Explicit original container version required')
            version=versions[source_version_id]
            with zipfile.ZipFile(root/version['asset_path']) as archive:
                checked_zip_members(archive);raw=archive.read(member_name)
            # Confirm this PNG really renders the supplied original member.
            with pymupdf.open(stream=raw,filetype=Path(member_name).suffix.lstrip('.')) as doc:
                original=doc[0].get_pixmap()
            rendered=pymupdf.Pixmap(path)
            if (original.width,original.height,original.samples)!=(rendered.width,rendered.height,rendered.samples):
                raise ValueError('Original member and inspected render pixels differ')
            original_member={'container_member_name':member_name,'member_sha256':hashlib.sha256(raw).hexdigest(),
                'render_policy':'First original raster frame, unchanged pixels; member order does not assert a figure number'}
            cid=next(s['candidate_ids'][0] for s in sections if s['source_version_id']==source_version_id and s['candidate_ids']);page=None
        else:
            match=re.fullmatch(r'([SPN]\d+|source-[0-9a-f]{24})(?:_supp)?_p(\d+)\.png',path.name)
            if not match: raise ValueError('Render name must identify candidate and physical page')
            cid,page=match.group(1),int(match.group(2))
            canonical_name=cid.startswith('source-')
            if canonical_name and source_version_id is None: raise ValueError('Canonical source render requires explicit version')
            views={'PRIMARY_STRUCTURAL','ALTERNATE_STRUCTURAL'} if source_version_id is None else {'PRIMARY_STRUCTURAL','ALTERNATE_STRUCTURAL','FULL_SUPPLEMENT_STRUCTURAL'}
            matching={s['source_version_id'] for s in sections if (s['source_id']==cid if canonical_name else cid in s['candidate_ids']) and s['page_physical']==page
                      and s['extraction_view'] in views and versions[s['source_version_id']]['media_type']=='application/pdf'
                      and (source_version_id is None or s['source_version_id']==source_version_id)}
            if len(matching)!=1: raise ValueError('Page render original is ambiguous')
            version=versions[next(iter(matching))]
            if canonical_name:
                import pymupdf
                if sha(root/version['asset_path'])!=version['binary_sha256']: raise ValueError('Original render source checksum drift')
                with pymupdf.open(root/version['asset_path']) as doc: original=doc[page-1].get_pixmap()
                rendered=pymupdf.Pixmap(path)
                if (original.width,original.height,original.samples)!=(rendered.width,rendered.height,rendered.samples):
                    raise ValueError('Original PDF page and inspected render pixels differ')
                cid=None
        hash_=sha(path)
        asset=corpus/'assets/review_images'/(hash_+'.png');asset.parent.mkdir(parents=True,exist_ok=True)
        if not asset.exists(): os.link(path,asset)
        if sha(asset)!=hash_: raise ValueError('Review image content drift')
        row={'original_path':path.relative_to(root).as_posix(),'asset_path':asset.relative_to(root).as_posix(),
            'sha256':hash_,'role':'SOURCE_REVIEW_RENDER_NOT_INDEPENDENT_SOURCE','candidate_id':cid,
            'source_version_id':version['source_version_id'],'original_binary_sha256':version['binary_sha256'],
            'page_physical':page,'review_authority':'AGENT_VISUAL_REVIEW_NOT_HUMAN_APPROVAL'}
        if not member_name and canonical_name:
            row.update(source_id=version['source_id'],render_policy='Original PDF page, PyMuPDF default72dpi; exact pixels verified')
        if original_member: row['original_member']=original_member
        if not any(r['sha256']==hash_ for r in catalog): catalog.append(row)
    write(corpus/'review_assets.json',catalog)
    print(dumps({'registered_render_assets':len(catalog)}),flush=True)


def original_image_context(soup,url):
    """Resolve original relative image links against an explicit article URL."""
    from urllib.parse import urljoin,urlparse
    bases=[url]
    canonical=soup.find('link',rel='canonical')
    if canonical and canonical.get('href'): bases.append(canonical['href'])
    for name in ['fullhtml_url','citation_fulltext_html_url','og:url']:
        meta=soup.find('meta',attrs={'name':name})
        if meta and meta.get('content'): bases.append(meta['content'])
    for node in soup.find_all('img'):
        if not node.get('src'): continue
        if any(urlparse(base).scheme in {'http','https'} and urljoin(base,node['src'])==url for base in bases):
            parent=node.find_parent('figure') or node.find_parent('div',class_='global-image-holder')
            if parent is not None: return parent
    return None


def register_linked_image(root,corpus,asset,source_version_id,url):
    """Keep an inspected publisher figure as a component of its original article."""
    from io import BytesIO
    from urllib.parse import urljoin
    from bs4 import BeautifulSoup
    from PIL import Image
    import pyarrow.parquet as pq
    asset=asset.resolve();corpus=corpus.resolve()
    if not inside(asset,root) or not inside(corpus,root): raise ValueError('Figure paths must stay in workspace')
    version=next(v for v in pq.read_table(corpus/'source_versions.parquet').to_pylist() if v['source_version_id']==source_version_id)
    original=root/version['asset_path']
    if sha(original)!=version['binary_sha256']: raise ValueError('Original article changed')
    soup=BeautifulSoup(original.read_bytes(),'html.parser')
    figure=original_image_context(soup,url)
    if figure is None: raise ValueError('Image URL is not an original article image link with figure context')
    raw=asset.read_bytes()
    with Image.open(BytesIO(raw)) as image:
        if image.format not in {'PNG','JPEG'} or image.width*image.height>20000000: raise ValueError('Unsupported original figure')
        suffix='.png' if image.format=='PNG' else '.jpg';width,height=image.size;image.verify()
    hash_=sha(asset);target=corpus/'assets/review_images'/(hash_+suffix)
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists(): os.link(asset,target)
    if sha(target)!=hash_: raise ValueError('Original figure bytes changed')
    catalog=read(corpus/'review_assets.json') if (corpus/'review_assets.json').exists() else []
    row={'original_path':asset.relative_to(root).as_posix(),'asset_path':target.relative_to(root).as_posix(),'sha256':hash_,
        'role':'SOURCE_ORIGINAL_FIGURE_COMPONENT_NOT_INDEPENDENT_SOURCE','source_version_id':source_version_id,
        'original_binary_sha256':version['binary_sha256'],'article_image_url':url,'width':width,'height':height,
        'original_figure_context':figure.get_text(' ',strip=True),
        'rights_status':version['rights_status'],'retrieval_eligible':False,
        'eligibility':'SOURCE_REVIEW_ONLY_NO_RIGHTS_OR_RUNTIME_PROMOTION',
        'review_authority':'AGENT_VISUAL_REVIEW_NOT_HUMAN_APPROVAL','semantic_limit':'No unprinted graph values digitized; component of same original article'}
    if not any(r['sha256']==hash_ for r in catalog): catalog.append(row)
    write(corpus/'review_assets.json',catalog)
    print(dumps({'registered_review_assets':len(catalog)}),flush=True)


def html_gap_review(root,corpus,report):
    """Audit missed visible HTML text against explicit full-run review hashes.

    Navigation exclusions and alternate-source decisions are agent judgments in
    the content-addressed review plan, not automatic keyword relevance rules.
    A parser/new-source change reopens the affected review rather than silently
    inheriting a previous disposition.
    """
    import pyarrow.parquet as pq
    from .corpus_expansion import parse_document
    validate_canonical(root,corpus,report)
    manifest=read(corpus/'corpus_manifest.json');plan=read_review_plan(corpus,manifest)
    decisions={a['source_version_id']:a for a in plan.get('html_gap_reviews',[])}
    sources={s['source_id']:s for s in pq.read_table(corpus/'sources.parquet').to_pylist()}
    sections=pq.read_table(corpus/'sections.parquet').to_pylist();rows=[]
    for version in pq.read_table(corpus/'source_versions.parquet').to_pylist():
        if version['media_type']!='text/html': continue
        source=sources[version['source_id']]
        doc=parse_document((root/version['asset_path']).read_bytes(),source['canonical_urls'][0])
        runs=[p for p in doc['parts'] if p['kind']=='html_text_run']
        proofs=[{'dom_start':p['html_dom_start'],'dom_end':p['html_dom_end'],
                 'raw_text_sha256':hashlib.sha256(p['text'].encode()).hexdigest(),'characters':len(p['text'])} for p in runs]
        action=decisions.get(version['source_version_id'])
        reviewed=bool(action and action['binary_sha256']==version['binary_sha256'] and action['run_proofs']==proofs and action.get('reason'))
        registered=[s for s in sections if s['source_version_id']==version['source_version_id'] and s['section_kind']=='html_text_run']
        reviewed_registered=[s for s in registered if s['review_status']=='REVIEWED']
        rows.append({'source_id':version['source_id'],'source_version_id':version['source_version_id'],
            'binary_sha256':version['binary_sha256'],'source_title':source['title'],'missed_visible_runs':len(runs),
            'visible_run_characters':sum(p['characters'] for p in proofs),'run_proofs':proofs,
            'status':'AGENT_HASH_BOUND_VISIBLE_RUN_REVIEW' if reviewed else 'PENDING_HTML_GAP_REVIEW',
            'disposition':action['disposition'] if reviewed else None,'reason':action['reason'] if reviewed else None,
            'registered_recovered_sections':[s['section_id'] for s in registered],
            'all_registered_recovered_sections_reviewed':len(reviewed_registered)==len(registered),
            'review_plan_sha256':manifest['review_decisions_sha256'] if reviewed else None})
    pending=[r['source_version_id'] for r in rows if r['status']=='PENDING_HTML_GAP_REVIEW' or not r['all_registered_recovered_sections_reviewed']]
    result={'at':now(),'canonical_manifest_sha256':sha(corpus/'corpus_manifest.json'),
        'parser_sha256':sha(Path(sys.modules[parse_document.__module__].__file__)),'html_versions':len(rows),
        'pending_version_ids':pending,'all_current_visible_run_reviews_complete':not pending,'versions':rows,
        'limits':'Agent review of parser-uncovered visible text only, not human/local approval, legal validation or proof all remote images/supplements were obtained. Existing source/asset access holds remain separate.'}
    write(report/'html_gap_review.json',result)
    print(dumps({k:v for k,v in result.items() if k not in {'versions'}}),flush=True)


def merge_original_section_locator_aliases(sections, original_rows, skipped=None):
    """Retain duplicate full-section addresses lost by the original exact merge.

    Matching uses the original complete identity key, never an excerpt hit.
    Source text stays unchanged; each alias retains its archived row checksum.
    """
    by_id={s['section_id']:s for s in sections};changed=set()
    for old in original_rows:
        binary=old.get('linked_asset_sha256') or old['raw_sha256']
        key=[binary,old.get('page_physical'),old.get('heading_path') or [],normalized(old['text']),'PRIMARY_STRUCTURAL']
        section=by_id.get('section-'+digest(key)[:28])
        if not section: continue
        if section['source_version_id']!='version-'+binary: raise ValueError('Archived full-section version drift')
        if normalized(section['raw_text'])!=normalized(old['text']):
            # Some old manually assembled supplement tables were subsequently
            # recovered from the original OOXML. Their legacy identity is kept,
            # but changed full text is not grounds for an automatic alias.
            if skipped is not None: skipped.append({'section_id':section['section_id'],'part_index':old.get('part_index'),
                'reason':'FULL_TEXT_CHANGED_BY_EXPLICIT_SOURCE_REPAIR_NO_AUTOMATIC_ALIAS'})
            continue
        locator=json.loads(section['locator_json']);part=old.get('part_index')
        if part==locator.get('part_index'): continue
        alias={'part_index':part,'locator':old.get('locator'),'raw_text_sha256':hashlib.sha256(old['text'].encode()).hexdigest(),
               'archived_row_sha256':digest(old),'match_policy':'SAME_BINARY_PAGE_HEADING_AND_COMPLETE_NORMALIZED_TEXT'}
        aliases=locator.setdefault('equivalent_original_parts',[])
        if any(a['part_index']==part and a['archived_row_sha256']==alias['archived_row_sha256'] for a in aliases): continue
        aliases.append(alias);section['locator_json']=dumps(locator);changed.add(section['section_id'])
    return sorted(changed)


def repair_section_locators(root,corpus,report):
    """Recover exact duplicate-part provenance from the checksum-verified archive."""
    import tarfile,zstandard
    import pyarrow.parquet as pq
    validate_canonical(root,corpus,report)
    catalog=read(corpus/'archives/restore_catalog.json');archive=root/catalog['archive_path']
    if sha(archive)!=catalog['archive_sha256']: raise ValueError('Research archive checksum drift')
    original=[];member_hash=None;member_name=INPUT.as_posix()+'/document_sections.jsonl'
    with archive.open('rb') as stream,zstandard.ZstdDecompressor().stream_reader(stream) as decoded,tarfile.open(fileobj=decoded,mode='r|') as tar:
        for member in tar:
            if member.name!=member_name: continue
            if member.size>32*1024*1024: raise ValueError('Oversized archived section metadata')
            raw=tar.extractfile(member).read();member_hash=hashlib.sha256(raw).hexdigest()
            original=[json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
    if member_hash is None: raise ValueError('Original full-section metadata missing from archive')
    sections=pq.read_table(corpus/'sections.parquet').to_pylist()
    skipped=[];changed=merge_original_section_locator_aliases(sections,original,skipped)
    if changed:
        parquet(corpus/'sections.parquet',sections,canonical_schema('sections'));refresh_manifest(corpus,['sections'])
    write(report/'original_section_locator_repair.json',{'at':now(),'archive_sha256':catalog['archive_sha256'],
        'archive_member':member_name,'member_sha256':member_hash,'changed_section_ids':changed,
        'complete_original_rows_read':len(original),'not_automatically_crosswalked':skipped,
        'raw_source_bytes_modified':0,'raw_section_text_modified':0,
        'match_policy':'Exact original binary/page/heading/complete normalized section; not excerpt-based completion'})
    validate_canonical(root,corpus,report)
    print(dumps({'repaired_section_locators':len(changed)}),flush=True)


def original_asset_review_support(old,action,section_by_id,versions,assets):
    """Resolve only explicitly adjudicated asset tasks, with full-source proofs."""
    if old['section_kind']!='FIGURE_TABLE_SUPPLEMENT_REVIEW' or action['original_task_row_sha256']!=digest(old):
        raise ValueError('Original asset-task identity drift')
    version=versions.get('version-'+old['raw_sha256'])
    if not version or action['candidate_id']!=old['candidate_id']: raise ValueError('Original asset-task source drift')
    support=action['support_section_hashes']
    if not support: raise ValueError('Asset review requires explicit full-section support')
    for sid,hash_ in support.items():
        section=section_by_id.get(sid)
        if not section or section['source_id']!=version['source_id'] or section['raw_text_sha256']!=hash_ or section['review_status']!='REVIEWED':
            raise ValueError('Original asset review support is absent, changed or unreviewed')
    for hash_ in action.get('review_asset_sha256s',[]):
        asset=assets.get(hash_);original=versions.get(asset.get('source_version_id')) if asset else None
        if not original or original['source_id']!=version['source_id']: raise ValueError('Asset review image belongs to another source')
    if not action.get('reason'): raise ValueError('Asset review requires a scoped disposition')
    return sorted(support)


COVERAGE_INPUTS=('sources','source_versions','sections','evidence','facts','fact_semantic_mappings')


def source_context_fingerprint(source,sections,versions):
    """Bind an explicit priority-context review to its original work/views."""
    return digest({'source':source,
        'versions':sorted((v['source_version_id'],v['binary_sha256']) for v in versions if v['source_id']==source['source_id']),
        'sections':sorted((s['section_id'],s['raw_text_sha256'],s['review_status'],s['relevance']) for s in sections
            if s['source_id']==source['source_id'] and s['extraction_view'] in {'PRIMARY_STRUCTURAL','FULL_SUPPLEMENT_STRUCTURAL'})})


def pending_source_contexts(sources,sections,versions,policy):
    """A verified quote or zero structural tasks cannot certify a whole work."""
    actions={row['source_id']:row for row in policy.get('source_context_reviews',[])}
    if len(actions)!=len(policy.get('source_context_reviews',[])): raise ValueError('Duplicate source context review')
    if set(actions)-{row['source_id'] for row in sources}: raise ValueError('Unknown source context review ID')
    pending=[];reviewed=[]
    for source in sources:
        views=[s for s in sections if s['source_id']==source['source_id']
               and s['extraction_view'] in {'PRIMARY_STRUCTURAL','FULL_SUPPLEMENT_STRUCTURAL'}]
        action=actions.get(source['source_id']);reason=None
        if not views: reason='ONLY_SUPPORT_SPANS_OR_NO_STRUCTURAL_CONTEXT; exact quotes are not a priority-context review'
        elif any(s['review_status']!='REVIEWED' for s in views): reason='STRUCTURAL_CONTEXT_REVIEW_PENDING'
        elif (not action or action.get('status')!='PRIORITY_CONTEXT_REVIEWED'
              or action.get('context_sha256')!=source_context_fingerprint(source,sections,versions) or not action.get('reason')):
            reason='EXPLICIT_SOURCE_CONTEXT_REVIEW_MISSING_OR_CHANGED'
        if reason:
            sv=[v for v in versions if v['source_id']==source['source_id']]
            pending.append({'review_task_id':'source-context-'+source['source_id'],'source_id':source['source_id'],
                'source_version_ids':sorted(v['source_version_id'] for v in sv),'crop_ids':source['crop_ids'],
                'source_title':source['title'],'asset_paths':sorted(v['asset_path'] for v in sv),
                'primary_section_ids':sorted(s['section_id'] for s in views),'review_status':'PENDING','reason':reason})
        else: reviewed.append(source['source_id'])
    return pending,reviewed


def scientific_review_hold(disposition):
    """Reuse permission is separate from a held scientific interpretation."""
    scientific=disposition.replace('RIGHTS_HELD','')
    return 'HELD' in scientific or 'AMBIGUITY' in scientific


def reviewed_conflict_status(dispositions):
    """Reconcile a historical flagged cell without turning rights into conflict."""
    if not dispositions: return 'PENDING_CELL_ADJUDICATION'
    if any(d in {'SOURCE_AGE_LABEL_AMBIGUITY_RETAINED','SOURCE_TABLE_CONCLUSION_DISCREPANCY_RETAINED',
                 'GENUINE_SOURCE_TABLE_PROSE_CONFLICT_RETAINED','ENDPOINT_TIMES_SEPARATED_SWITCH_TIMING_HELD'} for d in dispositions):
        return 'SOURCE_AMBIGUITY_RETAINED_USE_SCOPED_TABLE_CELLS_ONLY'
    if any(scientific_review_hold(d) for d in dispositions): return 'RAW_OBSERVATIONS_RETAINED_DERIVED_SUMMARY_HELD'
    return 'SCOPED_SOURCE_OBSERVATION_LOCAL_VALIDATION_REQUIRED'


def historical_variable_review_facts(linked,variable):
    """Keep an archived cell's adjudication after an anchored label repair.

    These links recover review history only. Current exact coverage continues
    matching the corrected variable, stage and knowledge type independently.
    """
    result=[]
    for fact in linked:
        original=json.loads(fact.get('provenance_json') or '{}').get('pre_change_values_first_recorded_here',{}).get('variable',{})
        if fact['variable']==variable or (original.get('value')==variable
                and re.fullmatch('[a-f0-9]{64}',original.get('recorded_before_decision_sha256',''))):
            result.append(fact)
    return result


def reconcile_coverage_cells(cells,facts,mappings,evidence,sections,versions,ledger,policy):
    """Inventory current exact/related records without upgrading field coverage.

    Exact matches retain crop, variable, explicit stage AND knowledge type.
    Related families are screening links, never unit/organ/stage equivalence.
    Missing normalized records are not automatically a literature absence.
    """
    by_fact={row['fact_id']:row for row in facts};by_evidence={row['evidence_id']:row for row in evidence}
    by_section={row['section_id']:row for row in sections};by_version={row['source_version_id']:row for row in versions}
    entries=defaultdict(list);held=set()
    for row in ledger:
        # A reuse-rights hold is independent of scientific disagreement. Keep
        # source presence visible without granting retrieval/runtime rights.
        if row['entity_type']=='fact' and scientific_review_hold(row['disposition']):
            held.add(row['fact_id'])
    allowed={'MIRROR_ONLY_RECHECK_POSTGRES_FOR_RUNTIME','RESEARCH_OBSERVATION_NOT_RUNTIME_RULE','RESEARCH_REFERENCE_NOT_RUNTIME_RULE'}
    for row in [*facts,*mappings]:
        fact=by_fact[row['fact_id']]
        if fact['eligibility'] not in allowed or fact['review_status'] in {'REJECTED','SUPERSEDED'}: continue
        if not row.get('variable'): continue
        ev=by_evidence[fact['evidence_id']];section=by_section[ev['section_id']]
        if (row['evidence_id']!=fact['evidence_id'] or row['source_version_id']!=fact['source_version_id']
            or row['crop_id']!=fact['crop_id'] or ev['source_version_id']!=fact['source_version_id']
            or section['source_version_id']!=fact['source_version_id']): raise ValueError('Coverage semantic/source binding drift')
        entries[(row['crop_id'],row['variable'])].append({'fact_id':row['fact_id'],'mapping_id':row.get('mapping_id'),
            'evidence_id':fact['evidence_id'],'source_version_id':fact['source_version_id'],
            'stage':row.get('growth_stage'),'kind':row.get('knowledge_type'),'held':row['fact_id'] in held})
    families=policy['related_variable_families'];result=[]
    for cell in cells:
        family=families.get(cell['variable'],{'variables':[cell['variable']]})
        if cell['variable'] not in family['variables'] or not all(isinstance(v,str) and v for v in family['variables']):
            raise ValueError('Coverage family must include its exact variable and explicit related names')
        related=[row for variable in family['variables'] for row in entries[(cell['crop_id'],variable)]]
        exact=[row for row in entries[(cell['crop_id'],cell['variable'])]
               if row['stage']==cell['growth_stage'] and row['kind']==cell['knowledge_type']]
        exact_ids={row['fact_id'] for row in exact};related_ids={row['fact_id'] for row in related}-exact_ids
        available_exact=exact_ids-held
        if available_exact: status='EXACT_CANONICAL_RECORDS_PRESENT_SCOPE_VALIDATION_REQUIRED'
        elif exact_ids: status='EXACT_RECORDS_HELD_FOR_SOURCE_CONFLICT_OR_AMBIGUITY'
        elif related_ids: status='RELATED_RECORDS_REQUIRE_STAGE_TYPE_OR_DEFINITION_REVIEW'
        elif cell['variable'] not in families: status='SEMANTIC_FAMILY_REVIEW_REQUIRED'
        else: status='NO_MATCHING_NORMALIZED_RECORD; ABSENCE_NOT_YET_CERTIFIED'
        current=cell['current_status'] if cell['previous_status']=='CONFLICTED' or not cell['denominator_included'] else status
        version_ids={row['source_version_id'] for row in related}
        result.append(cell|{'current_status':current,'current_source_evidence_status':status,
            'current_exact_fact_ids':sorted(exact_ids),'current_related_fact_ids':sorted(related_ids),
            'current_exact_mapping_ids':sorted({row['mapping_id'] for row in exact if row['mapping_id']}),
            'current_related_mapping_ids':sorted({row['mapping_id'] for row in related if row['mapping_id']}
                -{row['mapping_id'] for row in exact if row['mapping_id']}),
            'current_held_fact_ids':sorted((exact_ids|related_ids)&held),
            'current_evidence_ids':sorted({row['evidence_id'] for row in related}),
            'current_source_version_ids':sorted(version_ids),
            'source_rights_statuses':sorted({by_version[vid]['rights_status'] for vid in version_ids}),
            'semantic_family_reviewed':cell['variable'] in families,
            'verified_applicable_count':0,'local_transfer_validated':False,
            'coverage_interpretation':'Record presence only; related variables/stages/types never fill the exact cell or grant a runtime rule'})
    return result


def genuine_search_targets(cells,policy,gate,proof):
    """Emit only explicitly reviewed zero-record corpus gaps after all gates."""
    from pipelines.knowledge.corpus_expansion import CROPS
    indexed={row['coverage_id']:row for row in cells};targets=[]
    actions=policy.get('gap_decisions',[])
    if len({row['coverage_id'] for row in actions})!=len(actions): raise ValueError('Duplicate coverage gap decision')
    for action in actions:
        row=indexed.get(action['coverage_id'])
        if row is None or action.get('decision')!='GAP_IN_ACQUIRED_PRIORITY_REVIEWED_CORPUS' or not action.get('reason'):
            raise ValueError('Explicit current corpus gap decision required')
        if row['current_exact_fact_ids'] or row['current_related_fact_ids']:
            raise ValueError('A zero-record gap conflicts with current canonical/semantic evidence')
        if not row['required_for_runtime'] or not row['denominator_included'] or not row['semantic_family_reviewed']:
            raise ValueError('Gap is outside the reviewed priority search policy')
        if not gate['ready']: continue
        scientific,name=CROPS[row['crop_id']]
        terms=policy['related_variable_families'][row['variable']]['search_terms']
        targets.append({'target_id':'search-'+digest([row['coverage_id'],proof])[:24],
            'coverage_id':row['coverage_id'],'crop_id':row['crop_id'],'growth_stage':row['growth_stage'],
            'variable':row['variable'],'knowledge_type':row['knowledge_type'],'priority':row['priority'],
            'gap_scope':'ACQUIRED_REVIEWED_CORPUS_ONLY; access-held sources not assessed; not global literature absence',
            'review_gate_evidence':dumps(proof|{'reason':action['reason'],'gate':gate}),
            'search_query':f'"{scientific}" {name} {terms} Viet Nam',
            'status':'PROPOSED_DISCOVERY_QUERY_NOT_EXECUTED','runtime_eligible':False})
    return targets


def bind_discovery_reviews(targets,receipt,proof,receipt_sha256):
    """Attach bounded search history without changing canonical gap/rights gates.

    Searches are not acquired evidence. A receipt is valid only for the exact
    corpus/policy proof it screened; later corpus changes make that history stale.
    The original proposed query is retained even when variants were searched.
    """
    result=[row|{'discovery_receipt_sha256':receipt_sha256 or '',
                 'discovery_queries_executed':0,'discovery_candidate_ids':'[]'} for row in targets]
    if receipt is None: return result
    if (receipt.get('schema_version')!=1 or receipt.get('runtime_eligible') is not False
        or receipt.get('scope')!='BOUNDED_DISCOVERY_NO_CANONICAL_PROMOTION'):
        raise ValueError('Discovery receipt cannot grant canonical or runtime approval')
    if not re.fullmatch(r'[0-9a-f]{64}',receipt_sha256 or ''):
        raise ValueError('Discovery receipt checksum required')
    if receipt.get('input_proof')!=proof:
        return [row|{'status':'DISCOVERY_HISTORY_STALE_CURRENT_REVIEW_REQUIRED'} for row in result]
    candidates=receipt.get('source_screens',[])
    indexed={row['candidate_id']:row for row in candidates}
    if len(indexed)!=len(candidates) or any(row.get('runtime_eligible') is not False for row in candidates):
        raise ValueError('Discovery source screens must be unique and nonruntime')
    reviews=receipt.get('target_reviews',[])
    by_coverage={row['coverage_id']:row for row in reviews}
    if len(by_coverage)!=len(reviews) or set(by_coverage)-{row['coverage_id'] for row in targets}:
        raise ValueError('Discovery target identity drift')
    allowed={'CANDIDATE_FOUND_SOURCE_ACQUISITION_AND_REVIEW_REQUIRED',
             'RELATED_ONLY_BOUNDED_SEARCH_GAP_REMAINS','NO_QUALIFYING_SOURCE_IN_BOUNDED_SEARCH'}
    for target in result:
        action=by_coverage.get(target['coverage_id'])
        if action is None: continue
        queries=action.get('queries',[]);ids=action.get('candidate_ids',[])
        if (action.get('crop_id')!=target['crop_id'] or action.get('variable')!=target['variable']
            or action.get('status') not in allowed or not action.get('reason')
            or not isinstance(queries,list) or not queries or any(not isinstance(q,str) or not q.strip() for q in queries)
            or len(set(queries))!=len(queries) or not isinstance(ids,list)
            or any(not isinstance(cid,str) or cid not in indexed for cid in ids) or len(set(ids))!=len(ids)):
            raise ValueError('Discovery review requires scoped queries and known candidate identities')
        if any(target['coverage_id'] not in indexed[cid].get('coverage_ids',[]) for cid in ids):
            raise ValueError('Discovery candidate belongs to another coverage target')
        if action['status']=='CANDIDATE_FOUND_SOURCE_ACQUISITION_AND_REVIEW_REQUIRED' and not ids:
            raise ValueError('A found candidate requires a source screen')
        target.update(status=action['status'],discovery_queries_executed=len(queries),
                      discovery_candidate_ids=dumps(ids))
    return result


def coverage_review(root,corpus,report,coverage_policy=None):
    """Reconcile the original1083 tasks/35 flagged cells without raw mirrors.

    The old task IDs and coverage policy are read directly from the verified
    archive. Reports are small ID/status projections, not copies of the facts.
    Source errors remain explicit; review decisions never grant field approval.
    """
    import io
    import tarfile
    import zstandard
    import pyarrow.parquet as pq
    validate_canonical(root,corpus,report)
    catalog=read(corpus/'archives/restore_catalog.json'); archive=root/catalog['archive_path']
    if sha(archive)!=catalog['archive_sha256']: raise ValueError('Research archive checksum drift')
    wanted={'applicable_knowledge_coverage.csv','pending_review_tasks.csv','source_inventory.csv'}
    archived={}
    with archive.open('rb') as stream:
        with zstandard.ZstdDecompressor().stream_reader(stream) as decoded:
            with tarfile.open(fileobj=decoded,mode='r|') as tar:
                for member in tar:
                    name=Path(member.name).name
                    if member.name.startswith(INPUT.as_posix()+'/') and name in wanted:
                        if member.size>25*1024*1024: raise ValueError('Oversized archived review table')
                        archived[name]=list(csv.DictReader(io.StringIO(tar.extractfile(member).read().decode('utf-8-sig'))))
    if set(archived)!=wanted: raise ValueError('Required old review metadata missing from archive')
    sections=pq.read_table(corpus/'sections.parquet').to_pylist()
    versions={r['source_version_id']:r for r in pq.read_table(corpus/'source_versions.parquet').to_pylist()}
    evidence=pq.read_table(corpus/'evidence.parquet').to_pylist()
    facts=pq.read_table(corpus/'facts.parquet').to_pylist()
    mappings=pq.read_table(corpus/'fact_semantic_mappings.parquet').to_pylist()
    source_rows=pq.read_table(corpus/'sources.parquet').to_pylist()
    coverage_policy=Path(coverage_policy) if coverage_policy is not None else root/'configs/rag_sources/agro_canonical_coverage_policy.json'
    policy=read(coverage_policy)
    if policy.get('schema_version')!='agro-canonical-coverage-v2': raise ValueError('Unsupported coverage review policy')
    current_inputs={name+'.parquet':sha(corpus/(name+'.parquet')) for name in COVERAGE_INPUTS}
    policy_current=policy.get('input_sha256')==current_inputs
    ledger=pq.read_table(report/'conflict_adjudication.parquet').to_pylist()
    fact_decisions=defaultdict(list)
    for row in ledger:
        if row['entity_type']=='fact': fact_decisions[row['fact_id']].append(row)
    by_alias=defaultdict(set); by_evidence=defaultdict(list)
    for row in evidence:
        for alias in [row['evidence_id'],*row['aliases']]: by_alias[alias].add(row['evidence_id'])
    for row in facts: by_evidence[row['evidence_id']].append(row)
    cells=[]
    for old in archived['applicable_knowledge_coverage.csv']:
        aliases=json.loads(old['evidence_ids'] or '[]')
        ids=set().union(*(by_alias[alias] for alias in aliases)) if aliases else set()
        linked=[f for eid in ids for f in by_evidence[eid] if f['crop_id']==old['crop_id']]
        direct=[f for f in linked if f['variable']==old['variable']]
        reviewed=[decision for f in historical_variable_review_facts(linked,old['variable'])
                  for decision in fact_decisions[f['fact_id']]]
        # Growth-stage/harvest cells often point to an entire table evidence;
        # its age-label limitation is relevant even without a growth_stage fact.
        if old['variable'] in {'growth_stage','harvest_age'}:
            reviewed=[decision for f in linked for decision in fact_decisions[f['fact_id']]]
        if old['variable']=='nutrition':
            reviewed=[decision for f in linked for decision in fact_decisions[f['fact_id']]]
        dispositions=sorted({r['disposition'] for r in reviewed})
        current=old['status']
        if old['status']=='CONFLICTED':
            current=reviewed_conflict_status(dispositions)
        cells.append({'coverage_id':'coverage-'+digest([old['crop_id'],old['growth_stage'],old['variable'],old['knowledge_type']])[:24],
            'crop_id':old['crop_id'],'growth_stage':old['growth_stage'],'variable':old['variable'],'knowledge_type':old['knowledge_type'],
            'priority':old['priority'],'required_for_runtime':old['required_for_runtime']=='True',
            'denominator_included':old['denominator_included']=='True','previous_status':old['status'],'current_status':current,
            'canonical_evidence_ids':sorted(ids),'canonical_fact_ids':sorted({r['fact_id'] for r in direct or linked}),
            'adjudication_dispositions':dispositions,'verified_applicable_count':0,'local_transfer_validated':False,
            'requirement_policy':old['requirement_policy'],'rationale':old['rationale'],
            'semantic_limit':'GENERAL never supplies a stage interval; source measurements/conditions are not local thresholds'})
    cells=reconcile_coverage_cells(cells,facts,mappings,evidence,sections,list(versions.values()),ledger,policy)
    parquet(report/'knowledge_coverage.parquet',cells)
    keys=defaultdict(list)
    for section in sections:
        if section['extraction_view']!='PRIMARY_STRUCTURAL': continue
        locator=json.loads(section['locator_json']); binary=versions[section['source_version_id']]['binary_sha256']
        parts=[locator.get('part_index'),*[a['part_index'] for a in locator.get('equivalent_original_parts',[])]]
        for cid in section['candidate_ids']:
            for part in parts: keys[(cid,binary,str(part))].append(section)
    manifest=read(corpus/'corpus_manifest.json')
    plan=read_review_plan(corpus,manifest)
    explicit={a['original_task_id']:a for a in plan.get('original_asset_task_reviews',[])}
    section_by_id={s['section_id']:s for s in sections}
    assets={a['sha256']:a for a in read(corpus/'review_assets.json')}
    task_reconciliation=[]
    for old in archived['pending_review_tasks.csv']:
        matches=keys.get((old['candidate_id'],old['raw_sha256'],old['part_index']),[])
        if not matches and old.get('linked_asset_sha256'):
            matches=keys.get((old['candidate_id'],old['linked_asset_sha256'],old['part_index']),[])
        status='REVIEWED' if matches and all(s['review_status']=='REVIEWED' for s in matches) else 'PENDING'
        action=explicit.get(old['section_id']);support_assets=[]
        reason='Exact original binary/part crosswalk; no excerpt-based completion' if matches else 'Canonical crosswalk requires explicit review; not treated as completed'
        if action:
            ids=original_asset_review_support(old,action,section_by_id,versions,assets)
            matches=[section_by_id[sid] for sid in ids];status='REVIEWED'
            support_assets=action.get('review_asset_sha256s',[])
            reason='EXPLICIT_SOURCE_ASSET_ADJUDICATION_NOT_HUMAN_APPROVAL: '+action['reason']
        task_reconciliation.append({'original_task_id':old['section_id'],'candidate_id':old['candidate_id'],
            'canonical_section_ids':[s['section_id'] for s in matches],'status':status,
            'support_asset_sha256s':support_assets,'adjudication_sha256':manifest['review_decisions_sha256'] if action else None,'reason':reason})
    parquet(report/'original_pending_task_reconciliation.parquet',task_reconciliation)
    pending=[]
    for section in sections:
        if section['extraction_view'] not in {'PRIMARY_STRUCTURAL','FULL_SUPPLEMENT_STRUCTURAL'} or section['review_status']=='REVIEWED': continue
        pending.append({'review_task_id':'task-'+section['section_id'],'section_id':section['section_id'],
            'candidate_ids':section['candidate_ids'],'source_version_id':section['source_version_id'],'crop_ids':section['crop_ids'],
            'heading_path':section['heading_path'],'page_physical':section['page_physical'],'raw_text_sha256':section['raw_text_sha256'],
            'section_kind':section['section_kind'],'task':'Review full priority-relevant text/table/figure; classify unrelated material without inventing facts',
            'rights_status':section['rights_status']})
    parquet(report/'pending_review_tasks.parquet',pending)
    linked_pending=[]
    for source in source_rows:
        review=json.loads(source['provenance_json']).get('priority_scope_review',{})
        for asset in review.get('pending_assets',[]):
            linked_pending.append({'source_id':source['source_id'],'candidate_id':review['candidate_id'],**asset})
    # A recovered binary must not disappear from the review queue merely because
    # its structural extraction has not run yet. Containers are not documents.
    represented={s['source_version_id'] for s in sections}
    unparsed=[{'source_version_id':v['source_version_id'],'source_id':v['source_id'],'asset_path':v['asset_path'],
              'status':'STRUCTURAL_EXTRACTION_AND_CONTENT_REVIEW_PENDING'} for v in versions.values()
              if 'UNIQUE_LINKED_SUPPLEMENT_DOCUMENT' in v['representation_roles'] and v['source_version_id'] not in represented]
    write(report/'pending_linked_assets.json',{'linked_assets':linked_pending,'unparsed_supplement_documents':unparsed})
    blocked=[{'candidate_id':r['candidate_id'],'title':r['title'],'url':r['canonical_url'],
        'downloadable':r['downloadable'],'lifecycle_status':r['lifecycle_status'],'reason':r['review_notes']}
        for r in archived['source_inventory.csv'] if r['candidate_id'] and r['downloadable']!='True']
    write(report/'acquisition_holds.json',blocked)
    flagged=[r for r in cells if r['previous_status']=='CONFLICTED']
    source_pending,source_reviewed=pending_source_contexts(source_rows,sections,list(versions.values()),policy)
    import pyarrow as pa
    source_task_schema=pa.schema([('review_task_id',pa.string()),('source_id',pa.string()),
        ('source_version_ids',pa.list_(pa.string())),('crop_ids',pa.list_(pa.string())),
        ('source_title',pa.string()),('asset_paths',pa.list_(pa.string())),
        ('primary_section_ids',pa.list_(pa.string())),('review_status',pa.string()),('reason',pa.string())])
    parquet(report/'pending_source_context_reviews.parquet',source_pending,source_task_schema)
    # Re-run the original-byte/full-visible-run guard, rather than trusting an
    # old boolean receipt after parser/source/decision changes.
    html_gap_review(root,corpus,report)
    html_review=read(report/'html_gap_review.json')
    blocked_ids={row['candidate_id'] for row in blocked}
    linked_hold_ids={row['candidate_id'] for row in linked_pending if row.get('status') in {'HOLD_ACCESS_403','HOLD_ACCESS_404','HOLD_ACCESS_UNAVAILABLE'}}
    unaccounted=[row['original_task_id'] for row in task_reconciliation if row['status']=='PENDING'
        and not (row['original_task_id'].endswith(':fulltext-unavailable') and row['candidate_id'] in blocked_ids)
        and not (':asset:' in row['original_task_id'] and row['candidate_id'] in linked_hold_ids)]
    unknown_assets=[row for row in linked_pending if row.get('status') not in {'HOLD_ACCESS_403','HOLD_ACCESS_404','HOLD_ACCESS_UNAVAILABLE'}]
    critical_variables={row['variable'] for row in cells if row['required_for_runtime'] and row['denominator_included']}
    missing_families=sorted(critical_variables-set(policy['related_variable_families']))
    gate={'ready':False,'semantic_input_checksums_current':policy_current,'pending_source_contexts':len(source_pending),
        'pending_structural_sections':len(pending),'unparsed_supplement_documents':len(unparsed),
        'visible_html_review_complete':html_review['all_current_visible_run_reviews_complete'],
        'unaccounted_original_tasks':unaccounted,'unaccounted_linked_assets':len(unknown_assets),
        'unreviewed_priority_variable_families':missing_families,
        'access_held_candidate_ids':sorted(blocked_ids|linked_hold_ids),
        'scope':'Acquired priority-reviewed corpus only; held remote sources remain unknown'}
    gate['ready']=(policy_current and not source_pending and not pending and not unparsed
        and html_review['all_current_visible_run_reviews_complete'] and not unaccounted and not unknown_assets and not missing_families)
    proof={'coverage_policy_sha256':sha(coverage_policy),'canonical_manifest_sha256':sha(corpus/'corpus_manifest.json'),
        'semantic_input_sha256':current_inputs,'review_decisions_sha256':manifest['review_decisions_sha256'],
        'source_contexts_reviewed':len(source_reviewed),'source_contexts_total':len(source_rows),
        'local_applicability_verified':False}
    targets=genuine_search_targets(cells,policy,gate,proof)
    discovery_path=report/'gap_discovery_review.json'
    discovery=read(discovery_path) if discovery_path.exists() else None
    discovery_sha256=sha(discovery_path) if discovery is not None else None
    # A closed source-review gate emits no search targets, even when an older
    # discovery receipt exists. Do not let that receipt reopen the gate.
    if targets: targets=bind_discovery_reviews(targets,discovery,proof,discovery_sha256)
    fields=['target_id','coverage_id','crop_id','growth_stage','variable','knowledge_type','priority','gap_scope',
            'review_gate_evidence','search_query','status','runtime_eligible','discovery_receipt_sha256',
            'discovery_queries_executed','discovery_candidate_ids']
    with (report/'remaining_search_targets.csv').open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(targets)
    write(report/'coverage_reconciliation.json',{'at':now(),'proof':proof,'gate':gate,
        'source_evidence_status_counts':dict(Counter(row['current_source_evidence_status'] for row in cells)),
        'current_status_counts':dict(Counter(row['current_status'] for row in cells)),
        'historical_status_counts':dict(Counter(row['previous_status'] for row in cells)),
        'explicit_zero_record_gap_decisions':len(policy.get('gap_decisions',[])),'emitted_search_targets':len(targets),
        'discovery_receipt_sha256':discovery_sha256,
        'discovery_status_counts':dict(Counter(row['status'] for row in targets)),
        'runtime_requirement_source_status_counts':dict(Counter(row['current_source_evidence_status'] for row in cells
            if row['required_for_runtime'] and row['denominator_included'])),
        'outputs':{name:sha(report/name) for name in ('knowledge_coverage.parquet','pending_source_context_reviews.parquet','remaining_search_targets.csv')},
        'code_sha256':sha(Path(__file__)),
        'no_normalized_record_cells':[row['coverage_id'] for row in cells if not row['current_exact_fact_ids'] and not row['current_related_fact_ids']],
        'limits':'Exact typed source presence is not local validation; related variables are not equivalences; no global literature absence certified'})
    result={'at':now(),'canonical_manifest_sha256':sha(corpus/'corpus_manifest.json'),
        'coverage_cells':len(cells),'original_conflicted_cells':len(flagged),
        'conflict_cell_dispositions':dict(Counter(r['current_status'] for r in flagged)),
        'original_pending_entries':len(task_reconciliation),'original_pending_reconciliation':dict(Counter(r['status'] for r in task_reconciliation)),
        'current_pending_sections':len(pending),'pending_linked_assets':len(linked_pending),
        'unparsed_supplement_documents':len(unparsed),'acquisition_holds':blocked,
        'runtime_denominator':sum(r['denominator_included'] and r['required_for_runtime'] for r in cells),
        'locally_verified_applicable':0,'external_search_targets':len(targets),
        'external_search_gate':'ACQUIRED_SOURCE_REVIEW_COMPLETE_EXPLICIT_GAPS_ONLY' if gate['ready'] else 'SOURCE_CONTEXT_OR_SEMANTIC_REVIEW_INCOMPLETE',
        'source_contexts_reviewed':len(source_reviewed),'pending_source_contexts':len(source_pending),
        'current_source_evidence_statuses':dict(Counter(row['current_source_evidence_status'] for row in cells)),
        # The complete source decisions already live in this Parquet ledger.
        # A summary must not copy thousands of long reasons or imply every
        # reviewed source section is a newly discovered scientific conflict.
        'review_ledger':{'path':'conflict_adjudication.parquet','sha256':sha(report/'conflict_adjudication.parquet'),
            'rows':len(ledger),'entity_counts':dict(Counter(r['entity_type'] for r in ledger)),
            'role':'COMPLETE_SOURCE_REVIEW_DECISIONS_NOT_ALL_SCIENTIFIC_CONFLICTS'},
        'rights_and_review_do_not_imply_local_applicability':True}
    write(report/'knowledge_review_summary.json',result)
    print(dumps({k:v for k,v in result.items() if k!='acquisition_holds'}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['audit','service-audit','build','rebuild','validate','dedup-profile','apply-review','repair-supplements','coverage-review','register-review-images','register-linked-image','add-representation','add-supplement-bundle','ingest-supplements','recover-html-text','recover-jats-text','recover-pdf-pages','repair-section-locators','html-gap-review'])
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--report',type=Path,default=REPORT)
    parser.add_argument('--label',default='before')
    parser.add_argument('--service',type=Path,default=Path('.runtime/canonical_service_before'))
    parser.add_argument('--input',type=Path,default=INPUT)
    parser.add_argument('--out',type=Path,default=CANONICAL)
    parser.add_argument('--decisions',type=Path,default=Path('configs/rag_sources/agro_canonical_review_decisions.json'))
    parser.add_argument('--coverage-policy',type=Path,default=Path('configs/rag_sources/agro_canonical_coverage_policy.json'))
    parser.add_argument('--images',nargs='*',type=Path,default=[])
    parser.add_argument('--asset',type=Path)
    parser.add_argument('--candidate-id')
    parser.add_argument('--source-url')
    parser.add_argument('--member-name')
    parser.add_argument('--source-version-id')
    parser.add_argument('--summary-only',action='store_true',help='Read/hash all service objects but retain only compact receipts')
    parser.add_argument('--dom-run-start',nargs='*',type=int,default=[],help='Explicit original visible-HTML runs to recover without duplicating alternate monograph text')
    parser.add_argument('--full-html-structure',action='store_true',help='Recover all original parsed structural parts of the explicitly selected HTML version')
    parser.add_argument('--physical-pages',nargs='+',type=int,help='Explicit 1-based original PDF pages; never grants whole-document review')
    args=parser.parse_args()
    if args.command=='audit': storage_audit(args.root,args.report,args.label)
    elif args.command=='service-audit': service_audit(args.root,args.report,args.summary_only)
    elif args.command=='build': build_canonical(args.root.resolve(),args.service,args.input,(args.root/args.out).resolve(),args.report)
    elif args.command=='rebuild': build_canonical(args.root.resolve(),args.service,args.input,(args.root/args.out).resolve(),args.report,rebuild=True)
    elif args.command=='validate': validate_canonical(args.root.resolve(),args.out,args.report)
    elif args.command=='dedup-profile': dedup_profile(args.root.resolve(),args.out,args.report)
    elif args.command=='apply-review': apply_review(args.root.resolve(),args.out,args.report,args.decisions)
    elif args.command=='repair-supplements': repair_supplements(args.root.resolve(),args.out,args.report)
    elif args.command=='coverage-review': coverage_review(args.root.resolve(),args.out,args.report,args.coverage_policy)
    elif args.command=='html-gap-review': html_gap_review(args.root.resolve(),args.out,args.report)
    elif args.command=='repair-section-locators': repair_section_locators(args.root.resolve(),args.out,args.report)
    elif args.command=='register-review-images': register_review_images(args.root.resolve(),args.out,args.images,args.source_version_id,args.member_name)
    elif args.command=='ingest-supplements': ingest_supplements(args.root.resolve(),args.out,args.report)
    elif args.command=='recover-html-text':
        if not args.source_version_id: parser.error('HTML recovery requires an explicit --source-version-id')
        recover_html_text(args.root.resolve(),args.out,args.report,args.source_version_id,args.dom_run_start,args.full_html_structure)
    elif args.command=='recover-jats-text':
        if not args.source_version_id: parser.error('JATS recovery requires an explicit --source-version-id')
        if args.dom_run_start: parser.error('JATS has no HTML DOM run selectors')
        recover_html_text(args.root.resolve(),args.out,args.report,args.source_version_id,full_structure=True,jats=True)
    elif args.command=='recover-pdf-pages':
        if not args.source_version_id or not args.physical_pages: parser.error('PDF recovery requires --source-version-id and --physical-pages')
        recover_pdf_pages(args.root.resolve(),args.out,args.report,args.source_version_id,args.physical_pages)
    elif args.command=='register-linked-image':
        if not all([args.asset,args.source_version_id,args.source_url]): parser.error('Linked image requires --asset, --source-version-id and --source-url')
        register_linked_image(args.root.resolve(),args.out,args.asset,args.source_version_id,args.source_url)
    elif args.command=='add-representation':
        if not all([args.asset,args.candidate_id,args.source_url]): parser.error('add-representation requires --asset, --candidate-id and --source-url')
        add_representation(args.root.resolve(),args.out,args.report,args.candidate_id,args.asset,args.source_url)
    elif args.command=='add-supplement-bundle':
        if not all([args.asset,args.candidate_id,args.source_url,args.member_name]): parser.error('Bundle registration requires --asset, --candidate-id, --source-url and --member-name')
        add_supplement_bundle(args.root.resolve(),args.out,args.report,args.candidate_id,args.asset,args.source_url,args.member_name)


if __name__=='__main__':
    main()
