"""Guarded, recoverable physical cleanup of superseded RAG research files.

Never prunes Docker, mutates services, cleans Git, changes Weather artifacts or
deletes frozen benchmark directories. Original unique bytes live in the
canonical content store; research intermediates use one compressed archive.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import shutil
import tarfile

import pyarrow.parquet as pq
import zstandard

from .canonical_corpus import (CANONICAL, INPUT, REPORT, ROOT, allocated_size,
    digest, dumps, inside, now, parquet, read, sha, validate_canonical, write)


def allowed_cleanup_path(relative):
    text=Path(relative).as_posix()
    if text.startswith('/') or '..' in Path(text).parts: return False
    return (text.startswith('reports/agricultural_corpus_expansion/') or
            text.startswith('.runtime/') and len(Path(text).parts)>2 and
            Path(text).parts[1].startswith(('corpus_expansion','corpus_deep')))


def checked_target(root, relative):
    if not allowed_cleanup_path(relative): raise ValueError('Outside explicit obsolete-RAG cleanup scope: '+str(relative))
    target=(root/relative).resolve()
    if not inside(target,root) or target==root.resolve(): raise ValueError('Resolved target escapes workspace')
    if not allowed_cleanup_path(target.relative_to(root.resolve())): raise ValueError('Resolved target leaves obsolete-RAG cleanup scope')
    if (root/relative).is_symlink(): raise ValueError('Symlink cleanup is not authorized')
    return target


def checked_asset(root,corpus,relative):
    source=(root/relative).resolve()
    if not inside(source,corpus/'assets'): raise ValueError('Recovery source escapes canonical assets')
    return source


def prepare_cas(root, corpus, report):
    validate_canonical(root,corpus,report)
    actions=[]; protected_raw=root/'.runtime/rag_research/run_20261122_v3/raw'
    for version in pq.read_table(corpus/'source_versions.parquet').to_pylist():
        canonical=(root/version['asset_path']).resolve()
        protected=next(protected_raw.glob(version['binary_sha256']+'.*'),None)
        if not protected: continue
        if sha(protected)!=version['binary_sha256']: raise ValueError('Protected raw changed')
        if os.path.samefile(canonical,protected): continue
        temporary=canonical.with_name(canonical.name+'.relink')
        if temporary.exists(): raise FileExistsError(temporary)
        if not inside(canonical,corpus) or not inside(temporary,corpus): raise ValueError('CAS relink target escaped canonical directory')
        os.link(protected,temporary)
        if sha(temporary)!=version['binary_sha256']: raise ValueError('CAS hardlink hash failure')
        os.replace(temporary,canonical)
        actions.append({'asset_path':version['asset_path'],'retained_protected_original':str(protected),'sha256':version['binary_sha256'],
                        'action':'CANONICAL_LINK_TO_PROTECTED_PHYSICAL_FILE','deleted_protected_paths':0})
    images=[]
    for base in [root/'.runtime/corpus_deep/20261125/visual',root/'.runtime/corpus_expansion/20261125/visual']:
        if not base.exists(): continue
        for original in sorted(base.glob('*.png')):
            h=sha(original); target=corpus/'assets/review_images'/(h+'.png'); target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists(): os.link(original,target)
            images.append({'original_path':original.relative_to(root).as_posix(),'asset_path':target.relative_to(root).as_posix(),'sha256':h,'role':'SOURCE_REVIEW_RENDER_NOT_INDEPENDENT_SOURCE'})
    write(corpus/'review_assets.json',images)
    write(report/'canonical_physical_dedup.json',{'created_at':now(),'actions':actions,'review_images':len(images),'protected_files_deleted':0})
    validate_canonical(root,corpus,report)
    print(dumps({'canonical_links_reconciled':len(actions),'review_images_preserved':len(images)}),flush=True)


def plan(root, corpus, report):
    validate_canonical(root,corpus,report)
    manifest_path=report/'cleanup_manifest.parquet'
    if manifest_path.exists(): raise FileExistsError('Cleanup plan already frozen; inspect rather than overwrite')
    versions=pq.read_table(corpus/'source_versions.parquet').to_pylist()
    recover={v['binary_sha256']:v['asset_path'] for v in versions}
    for asset in read(corpus/'review_assets.json'): recover[asset['sha256']]=asset['asset_path']
    rejected={r.get('content_hash') for r in pq.read_table(corpus/'rejections.parquet').to_pylist() if r.get('content_hash')}
    keep={str(INPUT/'CORPUS_DEEP_EXTRACTION_REPORT.md').replace('\\','/'),str(INPUT/'run_manifest.json').replace('\\','/'),str(INPUT/'source_scope_correction_history.json').replace('\\','/')}
    bases=[root/'reports/agricultural_corpus_expansion']
    bases += [p for p in (root/'.runtime').iterdir() if p.is_dir() and p.name.startswith(('corpus_expansion','corpus_deep'))]
    records=[]
    for base in bases:
        for path in sorted(base.rglob('*')):
            if not path.is_file() or path.is_symlink(): continue
            relative=path.relative_to(root).as_posix()
            if relative in keep: continue
            checked_target(root,relative); st=path.stat(); h=sha(path)
            action='RESTORE_FROM_CANONICAL' if h in recover else 'DROP_EMPTY' if st.st_size==0 else 'ARCHIVE_AND_DELETE'
            stem=path.name.split('.',1)[0]
            if '/raw/' in relative and stem in rejected and h not in recover:
                action='DROP_REJECTED_DOWNLOAD_BODY'
            records.append({'cleanup_id':'cleanup-'+digest(relative)[:28],'path':relative,'logical_bytes':st.st_size,
                'allocated_bytes':allocated_size(path,st),'file_id':str(st.st_dev)+':'+str(st.st_ino),'hardlink_count':st.st_nlink,
                'sha256':h,'mtime_ns':st.st_mtime_ns,'action':action,'canonical_replacement':recover.get(h),
                'reason':'Superseded expansion intermediate; canonical tables or archived reproducibility record retain required information',
                'active_release_dependency':False,'frozen_benchmark_dependency':False,'weather_dependency':False,
                'dependency_checks':'Only explicitly scoped Nov25/26 expansion caches/reports; all existing runtime data, rag_benchmark, rag_research and restoration backups excluded',
                'review_status':'CHECKED_CANONICAL_REFERENCES_AND_ARCHIVE_POLICY'})
    parquet(manifest_path,records)
    write(report/'cleanup_plan.json',{'created_at':now(),'manifest_sha256':sha(manifest_path),'files':len(records),
        'logical_bytes':sum(r['logical_bytes'] for r in records),'actions':dict(Counter(r['action'] for r in records)),
        'archive':'data/agri_rag/canonical/archives/superseded_research.tar.zst',
        'protected_paths':['data/weather','reports/weather_ai','artifacts/weather','.git','reports/rag_benchmark','.runtime/rag_research','.runtime/backups','.runtime/agro_curated','data/agri_rag/archive','data/agri_rag/corpus'],
        'not_cleaned_pending_dependency_resolution':['.runtime/agronomy_eval','.runtime/agronomy_functional','.runtime/reference_advisory'],
        'service_mutations':0,'state':'PLAN_FROZEN_NOT_APPLIED'})
    print(dumps(read(report/'cleanup_plan.json')),flush=True)


def unchanged(root, record):
    path=checked_target(root,record['path'])
    return path.exists() and path.stat().st_size==record['logical_bytes'] and sha(path)==record['sha256']


def verify_archive(path, records):
    expected={r['path']:r for r in records if r['action']=='ARCHIVE_AND_DELETE'}
    seen=set()
    with path.open('rb') as raw, zstandard.ZstdDecompressor().stream_reader(raw) as stream, tarfile.open(fileobj=stream,mode='r|') as archive:
        for member in archive:
            if member.name not in expected or not member.isfile(): raise ValueError('Unexpected archive member')
            h=hashlib.sha256(); file=archive.extractfile(member)
            for block in iter(lambda:file.read(1024*1024),b''): h.update(block)
            if h.hexdigest()!=expected[member.name]['sha256']: raise ValueError('Archive member content mismatch')
            seen.add(member.name)
    if seen!=set(expected): raise ValueError('Archive members are incomplete')
    return len(seen)


def apply(root, corpus, report):
    validate_canonical(root,corpus,report)
    plan_info=read(report/'cleanup_plan.json')
    if plan_info['state']!='PLAN_FROZEN_NOT_APPLIED': raise ValueError('Plan already applied or not in a deletable state')
    if sha(report/'cleanup_manifest.parquet')!=plan_info['manifest_sha256']: raise ValueError('Frozen cleanup plan changed')
    records=pq.read_table(report/'cleanup_manifest.parquet').to_pylist()
    if not all(unchanged(root,r) for r in records): raise ValueError('A planned file changed; no deletion allowed')
    archive=(root/plan_info['archive']).resolve()
    if not inside(archive,corpus/'archives'): raise ValueError('Archive location escapes canonical archive directory')
    archive.parent.mkdir(parents=True,exist_ok=True)
    if archive.exists(): raise FileExistsError('Existing archive must never be replaced silently')
    temp=archive.with_suffix(archive.suffix+'.partial')
    if temp.exists(): raise FileExistsError('Inspect unfinished archive before retrying')
    archived=[r for r in records if r['action']=='ARCHIVE_AND_DELETE']
    with temp.open('wb') as raw, zstandard.ZstdCompressor(level=6).stream_writer(raw) as stream, tarfile.open(fileobj=stream,mode='w|',format=tarfile.PAX_FORMAT) as tar:
        for index,record in enumerate(archived):
            if not unchanged(root,record): raise ValueError('Source changed during archive')
            path=checked_target(root,record['path']); info=tar.gettarinfo(str(path),arcname=record['path'])
            if not info.isfile(): raise ValueError('Only regular files may be archived')
            with path.open('rb') as source: tar.addfile(info,source)
            if index and index%250==0: print('ARCHIVED_FILES',index,flush=True)
    verified=verify_archive(temp,records)
    archived_logical=sum(r['logical_bytes'] for r in archived)
    if archived_logical>100000000 and temp.stat().st_size>=archived_logical*.5:
        raise ValueError('Archive does not achieve meaningful savings; no files were deleted')
    os.replace(temp,archive)
    # Confirm restore dependencies before the first unlink, including every CAS
    # replacement and archive member. The archive is outside all cleanup roots.
    for r in records:
        if r['action']=='RESTORE_FROM_CANONICAL' and sha(checked_asset(root,corpus,r['canonical_replacement']))!=r['sha256']:
            raise ValueError('Canonical recovery asset not readable')
    if not all(unchanged(root,r) for r in records): raise ValueError('A source changed after archiving; no deletion')
    before=shutil.disk_usage(root); deleted=[]
    for r in records:
        path=checked_target(root,r['path']); st=path.stat(); allocation=allocated_size(path,st)
        if sha(path)!=r['sha256']: raise ValueError('Stop cleanup: last-moment source drift')
        path.unlink()
        deleted.append({'cleanup_id':r['cleanup_id'],'path':r['path'],'logical_bytes_unlinked':r['logical_bytes'],
                        'last_link_allocation_unlinked':allocation if st.st_nlink==1 else 0,'sha256':r['sha256'],'action':r['action'],'deleted_at':now()})
    after=shutil.disk_usage(root)
    parquet(report/'cleanup_deleted_files.parquet',deleted)
    validate_canonical(root,corpus,report)
    result={'completed_at':now(),'deleted_files':len(deleted),'logical_bytes_unlinked':sum(r['logical_bytes_unlinked'] for r in deleted),
        'last_link_allocated_bytes_unlinked':sum(r['last_link_allocation_unlinked'] or 0 for r in deleted),
        'archive_bytes':archive.stat().st_size,'archive_allocated_bytes':allocated_size(archive,archive.stat()),
        'archive_sha256':sha(archive),'archive_members_verified':verified,'volume_free_before':before.free,'volume_free_after':after.free,
        'observed_volume_free_delta':after.free-before.free,'volume_delta_caveat':'Includes concurrent OS/application activity; not attributed exclusively to this job',
        'service_mutations':0,'protected_files_deleted':0,'state':'APPLIED_WITH_VERIFIED_ARCHIVE_AND_CANONICAL_RECOVERY'}
    result['net_file_data_allocation_reduction']=result['last_link_allocated_bytes_unlinked']-(result['archive_allocated_bytes'] or 0)
    write(report/'cleanup_result.json',result)
    write(corpus/'archives/restore_catalog.json',{'archive_path':plan_info['archive'],'archive_sha256':result['archive_sha256'],
        'cleanup_manifest_path':(report/'cleanup_manifest.parquet').relative_to(root).as_posix(),'cleanup_manifest_sha256':sha(report/'cleanup_manifest.parquet'),
        'restore_command':'python -m pipelines.knowledge.corpus_storage restore --path <original-relative-path>'})
    plan_info['state']=result['state']; write(report/'cleanup_plan.json',plan_info)
    write(root/'reports/agricultural_corpus_expansion/ARCHIVED.json',{'status':'SUPERSEDED_BY_CANONICAL_PARQUET','canonical_corpus':str(CANONICAL),'restore_catalog':str(CANONICAL/'archives/restore_catalog.json')})
    print(dumps(result),flush=True)


def restore_record(root, corpus, report, record, destination=None):
    target=checked_target(root,record['path']) if destination is None else destination.resolve()
    if not inside(target,root): raise ValueError('Restore destination escapes workspace')
    if target.exists():
        if sha(target)==record['sha256']: return target
        raise FileExistsError('Refuse to overwrite a changed file')
    target.parent.mkdir(parents=True,exist_ok=True)
    if record['action']=='RESTORE_FROM_CANONICAL':
        source=checked_asset(root,corpus,record['canonical_replacement'])
        if sha(source)!=record['sha256']: raise ValueError('Recovery asset changed')
        os.link(source,target)
    elif record['action']=='DROP_EMPTY': target.write_bytes(b'')
    elif record['action']=='ARCHIVE_AND_DELETE':
        catalog=read(corpus/'archives/restore_catalog.json'); archive_path=root/catalog['archive_path']
        if sha(archive_path)!=catalog['archive_sha256']: raise ValueError('Archive changed')
        with archive_path.open('rb') as raw,zstandard.ZstdDecompressor().stream_reader(raw) as stream,tarfile.open(fileobj=stream,mode='r|') as archive:
            for member in archive:
                if member.name==record['path']:
                    if not member.isfile(): raise ValueError('Restore member is not a regular file')
                    with archive.extractfile(member) as source,target.open('wb') as output: shutil.copyfileobj(source,output)
                    break
            else: raise FileNotFoundError('Restore member missing')
    else: raise ValueError('Rejected download bodies intentionally have no recovery copy')
    if sha(target)!=record['sha256']: raise ValueError('Restored content does not match original')
    return target


def restore_test(root, corpus, report):
    records=pq.read_table(report/'cleanup_manifest.parquet').to_pylist()
    selected=[]
    for action in ['ARCHIVE_AND_DELETE','RESTORE_FROM_CANONICAL','DROP_EMPTY']:
        choices=[r for r in records if r['action']==action]
        if choices: selected.append(min(choices,key=lambda r:r['logical_bytes']))
    directory=root/'.runtime/canonical_restore_probe'; directory.mkdir(parents=True,exist_ok=True)
    results=[]
    for i,record in enumerate(selected):
        target=directory/('probe_'+str(i)+Path(record['path']).suffix)
        if target.exists(): raise FileExistsError('Restore probe already exists')
        restored=restore_record(root,corpus,report,record,target)
        results.append({'original_path':record['path'],'action':record['action'],'expected_sha256':record['sha256'],'actual_sha256':sha(restored),'passed':sha(restored)==record['sha256']})
        if not inside(restored,directory): raise ValueError('Probe cleanup escapes its own directory')
        restored.unlink()
    write(report/'restore_validation.json',{'checked_at':now(),'results':results,'passed':all(r['passed'] for r in results)})
    print(dumps({'restore_tests':len(results),'passed':all(r['passed'] for r in results)}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['prepare','plan','apply','restore-test','restore'])
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--corpus',type=Path,default=CANONICAL)
    parser.add_argument('--report',type=Path,default=REPORT)
    parser.add_argument('--path')
    args=parser.parse_args(); root=args.root.resolve(); corpus=(root/args.corpus).resolve(); report=(root/args.report).resolve()
    if args.command=='prepare': prepare_cas(root,corpus,report)
    elif args.command=='plan': plan(root,corpus,report)
    elif args.command=='apply': apply(root,corpus,report)
    elif args.command=='restore-test': restore_test(root,corpus,report)
    elif args.command=='restore':
        record=next((r for r in pq.read_table(report/'cleanup_manifest.parquet').to_pylist() if r['path']==args.path),None)
        if not record: raise ValueError('Path is not in the frozen cleanup manifest')
        print(restore_record(root,corpus,report,record))


if __name__=='__main__': main()
