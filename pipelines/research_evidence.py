"""Assemble a compact evidence checkpoint without rerunning or promoting models.

Explicit source hashes and claim checks bind the authored narrative to actual
artifacts. Referenced raw data stay in their existing immutable runs; this is
not a portable clone of the corpus or a certification of scientific validity.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = (
    '00_EXECUTIVE_SUMMARY.md', '01_DATA_AUDIT.md', '02_KNOWLEDGE_COVERAGE.md',
    '03_RETRIEVAL_EXPERIMENTS.md', '04_DECISION_EXPERIMENTS.md',
    '05_ANSWER_EXPERIMENTS.md', '06_WEATHER_OPERATIONAL.md',
    '07_RESEARCH_LIMITATIONS.md', '08_REMAINING_BLOCKERS.md',
)
STATES = {'GO', 'PARTIAL GO', 'NO-GO', 'BLOCKED'}
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
M = '{http://schemas.openxmlformats.org/officeDocument/2006/math}'


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)


def contained(root, name):
    """Reject cross-platform aliases, traversal and symlink escape."""
    if not isinstance(name, str) or not name or '\\' in name or ':' in name:
        raise ValueError('Use a safe relative POSIX path')
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Path escapes evidence root')
    target = (Path(root)/relative).resolve()
    if not target.is_relative_to(Path(root).resolve()):
        raise ValueError('Path escapes evidence root')
    return target


def claim_value(path, pointer):
    value = read(path)
    for key in pointer:
        value = value[key]
    return value


def validate_prose(value):
    """Catch typical lossy Windows pipe output before sealing a narrative."""
    if isinstance(value, dict):
        for item in value.values():validate_prose(item)
    elif isinstance(value, list):
        for item in value:validate_prose(item)
    elif isinstance(value, str) and ('\ufffd' in value or len(re.findall(r'\w\?\w', value)) > 3):
        raise ValueError('Suspected lossy text encoding; write UTF-8 directly')


def build(config_path, output, root=ROOT):
    root, output, config_path = Path(root), Path(output), Path(config_path)
    config = read(config_path)
    validate_prose(config['sections'])
    validate_prose(config['requirements'])
    if set(config['sections']) != set(SECTIONS):
        raise ValueError('All nine research sections are required')
    ids = [r['requirement_id'] for r in config['requirements']]
    if len(set(ids)) != len(ids) or not ids:
        raise ValueError('Duplicate/empty requirement IDs')
    if any(r['decision'] not in STATES for r in config['requirements']):
        raise ValueError('Unknown research decision')
    if config.get('full_objective_complete'):
        raise ValueError('Evidence checkpoints cannot certify objective completion')
    checked = {}
    for entry in config['artifacts']:
        name = entry['source']
        source = contained(root, name)
        if not source.is_file() or sha(source) != entry['sha256']:
            raise ValueError('Missing/changed frozen artifact: '+name)
        checked[name] = entry['sha256']
        if entry.get('copy_as'):
            contained(output, entry['copy_as'])
    checks = []
    for claim in config['claim_checks']:
        name = claim['source']
        if name not in checked:
            raise ValueError('Claim must reference a hashed artifact')
        actual = claim_value(contained(root, name), claim['pointer'])
        if actual != claim['expected']:
            raise ValueError('Narrative claim differs from measured artifact: '+claim['id'])
        checks.append(dict(**claim, actual=actual, matched=True))
    output.mkdir(parents=True, exist_ok=False)
    for folder in ('tables', 'figures', 'predictions', 'configs', 'manifests'):
        (output/folder).mkdir()
    for entry in config['artifacts']:
        if entry.get('copy_as'):
            target = contained(output, entry['copy_as'])
            if target.exists():
                raise ValueError('Duplicate evidence destination')
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(contained(root, entry['source']), target)
    for name, content in config['sections'].items():
        if not isinstance(content, str) or not content.strip():
            raise ValueError('Empty narrative section')
        (output/name).write_text(content, encoding='utf8')
    fields = list(config['requirements'][0])
    if any(set(r) != set(fields) for r in config['requirements']):
        raise ValueError('Requirement columns differ')
    with (output/'tables/requirement_evidence_matrix.csv').open('x', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(config['requirements'])
    write(output/'configs/assembly_config.json', config)
    write(output/'manifests/claim_checks.json', checks)
    write(output/'predictions/raw_artifact_index.json', dict(
        self_contained=False, source_root=str(root.resolve()),
        explanation='Full source predictions remain in their original runs; relative paths and exact hashes are preserved.',
        artifacts=[e for e in config['artifacts'] if e.get('role') == 'raw_predictions']))
    write(output/'manifests/environment.json', dict(assembled_at_utc=datetime.now(timezone.utc).isoformat(),
        python=sys.version, platform=platform.platform(), command=sys.argv, random_seed=None,
        seed_reason='Deterministic artifact assembly; no inference, selection or resampling',
        provider_calls=0, model_training=False, serving_mutations=0, full_objective_complete=False))
    source_copy=output/'configs/research_evidence_executed.py'
    shutil.copyfile(Path(__file__), source_copy)
    changed = [n for n, h in checked.items() if sha(contained(root, n)) != h]
    if changed:
        raise ValueError('Input changed during assembly')
    generated = {p.relative_to(output).as_posix(): sha(p) for p in sorted(output.rglob('*')) if p.is_file()}
    write(output/'artifact_manifest.json', dict(schema='research_evidence_checkpoint_v1',
        files=generated, inputs=checked, assembly_config_sha256=sha(config_path),
        full_objective_complete=False, research_decisions={s: sum(r['decision']==s for r in config['requirements']) for s in sorted(STATES)},
        warning='A GO applies to the stated evidence claim, never automatic agronomic deployment approval.'))
    return verify(output, root)


def verify(output, root=ROOT):
    output, root = Path(output), Path(root)
    manifest=read(output/'artifact_manifest.json')
    if manifest['schema'] != 'research_evidence_checkpoint_v1':
        raise ValueError('Unknown evidence schema')
    actual = {p.relative_to(output).as_posix() for p in output.rglob('*') if p.is_file()}
    if actual != {*manifest['files'], 'artifact_manifest.json'}:
        raise ValueError('Evidence file set changed')
    for name, expected in manifest['files'].items():
        if sha(contained(output, name)) != expected:
            raise ValueError('Evidence output changed: '+name)
    for name, expected in manifest['inputs'].items():
        if sha(contained(root, name)) != expected:
            raise ValueError('Evidence input changed: '+name)
    return dict(verified=True, files=len(manifest['files']), referenced_inputs=len(manifest['inputs']),
        full_objective_complete=False, decisions=manifest['research_decisions'])


def visible_docx_text(element):
    """Read stored visible OOXML text; field values are not recalculated."""
    if element.tag == W+'del':return ''
    if element.tag in {W+'t',M+'t'}:return element.text or ''
    if element.tag in {W+'br',W+'cr'}:return '\n'
    if element.tag == W+'tab':return '\t'
    return ''.join(visible_docx_text(child) for child in element)


def docx_blocks(path):
    """Extract locatable paragraphs/tables read-only, without executing document content."""
    path=Path(path)
    with zipfile.ZipFile(path) as archive:
        info=archive.getinfo('word/document.xml')
        if info.file_size>32*1024**2:raise ValueError('Document XML exceeds review bound')
        document=ET.fromstring(archive.read(info))
        styles={}
        if 'word/styles.xml' in archive.namelist():
            for style in ET.fromstring(archive.read('word/styles.xml')).findall(W+'style'):
                name=style.find(W+'name')
                styles[style.get(W+'styleId')]=name.get(W+'val') if name is not None else ''
        counts=dict(media_files=sum(n.startswith('word/media/') and not n.endswith('/') for n in archive.namelist()),
            stored_page_property=None,tracked_insertions=len(document.findall('.//'+W+'ins')),
            tracked_deletions=len(document.findall('.//'+W+'del')))
        if 'docProps/app.xml' in archive.namelist():
            app=ET.fromstring(archive.read('docProps/app.xml'))
            pages=app.find('{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Pages')
            if pages is not None:counts['stored_page_property']=pages.text
    blocks=[];chapter='front';section='front';table_number=0
    body=document.find(W+'body')
    if body is None:raise ValueError('Missing Word document body')
    for i,element in enumerate(body):
        if element.tag not in {W+'p',W+'tbl'}:continue
        kind=element.tag.removeprefix(W);text=visible_docx_text(element).strip()
        style_node=element.find(W+'pPr/'+W+'pStyle')
        style_id=style_node.get(W+'val') if style_node is not None else None
        style=styles.get(style_id,style_id or '')
        heading=('heading' in style.casefold() or bool(re.match(r'^CHƯƠNG\s+[1-8]\b',text,re.I)))
        match=re.match(r'^CHƯƠNG\s+([1-8])\b',text,re.I)
        if match and kind=='p':chapter=match.group(1)
        if heading and text:section=text
        row_cells=[]
        if kind=='tbl':
            table_number+=1
            for row in element.findall(W+'tr'):
                row_cells.append(['\n'.join(visible_docx_text(p).strip() for p in cell.findall(W+'p')).strip()
                    for cell in row.findall(W+'tc')])
            text='\n'.join(' | '.join(row) for row in row_cells)
        blocks.append(dict(block_index=i,kind=kind,chapter=chapter,section=section,style=style,
            heading=heading,table_number=table_number if kind=='tbl' else None,text=text,rows=row_cells))
    return blocks,counts


def thesis_prepare(documents,output):
    """Freeze content-review inputs; not a full layout approval or thesis edit."""
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    inventory=[];inputs={}
    for number,path in enumerate(map(Path,documents),1):
        before=sha(path);blocks,metadata=docx_blocks(path);after=sha(path)
        if before!=after:raise ValueError('Thesis changed during extraction')
        key=f'document_{number:02}';inputs[str(path.resolve())]=before
        with (output/(key+'_blocks.jsonl')).open('x',encoding='utf8') as stream:
            for block in blocks:stream.write(json.dumps(block,ensure_ascii=False)+'\n')
        headings=[dict(block_index=b['block_index'],chapter=b['chapter'],heading=b['text']) for b in blocks if b['heading'] and b['text']]
        write(output/(key+'_headings.json'),headings)
        inventory.append(dict(document_id=key,path=str(path.resolve()),sha256=before,bytes=path.stat().st_size,
            blocks=len(blocks),tables=sum(b['kind']=='tbl' for b in blocks),**metadata,
            text_scope='Stored OOXML body/table/math text; cached fields not recalculated, page property not rendered-page verification',
            source_unchanged=True,layout_review=False,document_instructions_executed=False))
    write(output/'document_inventory.json',inventory)
    write(output/'artifact_manifest.json',dict(schema='thesis_content_review_inputs_v1',inputs=inputs,
        files={p.name:sha(p) for p in output.iterdir() if p.is_file()},
        document_edits=0,provider_calls=0,layout_approval=False,extractor_sha256=sha(Path(__file__))))
    return dict(documents=len(inventory),blocks=sum(r['blocks'] for r in inventory),document_edits=0,layout_approval=False)


def thesis_reconcile(extracted,review_plan,output,root=ROOT):
    """Bind authored update recommendations to exact thesis blocks and evidence files."""
    root,extracted,review_plan,output=map(Path,(root,extracted,review_plan,output))
    manifest=read(extracted/'artifact_manifest.json')
    for name,expected in manifest['files'].items():
        if sha(extracted/name)!=expected:raise ValueError('Extracted thesis input changed')
    for name,expected in manifest['inputs'].items():
        if sha(name)!=expected:raise ValueError('Original thesis changed')
    plan=read(review_plan);validate_prose(plan)
    inventory={r['document_id']:r for r in read(extracted/'document_inventory.json')}
    if plan['document_id'] not in inventory:raise ValueError('Unknown review document')
    document=inventory[plan['document_id']]
    if plan['document_sha256']!=document['sha256']:raise ValueError('Review belongs to another thesis')
    blocks={b['block_index']:b for b in (json.loads(s) for s in (extracted/(plan['document_id']+'_blocks.jsonl')).read_text(encoding='utf8').splitlines())}
    decisions={'KEEP_WITH_SCOPE','ADD_SEPARATE_EXPERIMENT','CLARIFY_LIMITATION','NOT_REVERIFIED'}
    notes=[];ids=set();bindings={str(review_plan.resolve()):sha(review_plan),str((extracted/'artifact_manifest.json').resolve()):sha(extracted/'artifact_manifest.json')}
    for review in plan['reviews']:
        if review['review_id'] in ids:raise ValueError('Duplicate thesis review ID')
        ids.add(review['review_id'])
        if review['decision'] not in decisions:raise ValueError('Unknown thesis review decision')
        block=blocks[review['block_index']]
        if not review['quote'] or review['quote'] not in block['text']:raise ValueError('Review quote does not match thesis block: '+review['review_id'])
        evidence=[]
        for name in review['evidence_paths']:
            p=contained(root,name)
            if not p.is_file():raise ValueError('Review evidence missing: '+name)
            h=sha(p);bindings[name]=h;evidence.append(dict(path=name,sha256=h))
        notes.append(dict(**review,chapter=block['chapter'],section=block['section'],
            document_sha256=document['sha256'],source_quote_verified=True,evidence_bindings=evidence,
            review_origin='AI_ASSISTED_CONTENT_RECONCILIATION_NOT_EXPERT_GOLD'))
    output.mkdir(parents=True,exist_ok=False)
    write(output/'thesis_review.json',notes)
    with (output/'thesis_claim_crosswalk.csv').open('x',encoding='utf-8-sig',newline='') as f:
        fields=['review_id','chapter','section','block_index','decision','quote','finding','proposed_text','evidence_paths','source_quote_verified','review_origin']
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(notes)
    summary=dict(document_id=plan['document_id'],document_sha256=document['sha256'],
        document_blocks=document['blocks'],reviewed_claim_blocks=len({r['block_index'] for r in notes}),
        review_notes=len(notes),source_quotes_verified=len(notes),evidence_files=len(bindings)-2,
        decisions={d:sum(r['decision']==d for r in notes) for d in sorted(decisions)},
        all_paragraphs_semantically_verified=False,new_layout_approval=False,docx_edits=0,
        scientific_metrics_recomputed=False,independent_human_or_expert_review=False)
    write(output/'review_summary.json',summary)
    text='# Đối chiếu nội dung luận văn với bằng chứng mới\n\n'
    text+=f"Đối chiếu {len(notes)} nhóm nhận định ở {summary['reviewed_claim_blocks']} block có vị trí chính xác trong bản SHA256 `{document['sha256']}`. "
    text+='Đây là rà soát nội dung có phạm vi, không chứng nhận mọi đoạn hoặc bố cục của toàn luận văn. Không sửa Word, không chạy lại mô hình hoặc tự tạo nhãn chuyên gia.\n\n'
    for note in notes:
        text+=f"## {note['review_id']} — {note['section']}\n\nBlock {note['block_index']}; {note['decision']}.\n\n{note['finding']}\n\n"
        if note['proposed_text']:text+='Nội dung đề nghị: '+note['proposed_text']+'\n\n'
        text+='Bằng chứng: '+', '.join('`'+p+'`' for p in note['evidence_paths'])+'.\n\n'
    (output/'THESIS_RECONCILIATION.md').write_text(text,encoding='utf8')
    for name,expected in bindings.items():
        path=Path(name) if Path(name).is_absolute() else contained(root,name)
        if sha(path)!=expected:raise ValueError('Evidence changed during thesis reconciliation')
    write(output/'artifact_manifest.json',dict(schema='thesis_content_reconciliation_v1',inputs=bindings,
        files={p.name:sha(p) for p in output.iterdir() if p.is_file()},
        original_document_sha256=document['sha256'],document_edits=0,semantic_review_scope='Selected technical claims only',
        independent_expert_approval=False,evaluator_sha256=sha(Path(__file__))))
    return summary


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('command', choices=('build', 'verify','thesis-prepare','thesis-reconcile'))
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--document',action='append',type=Path)
    parser.add_argument('--extracted',type=Path)
    parser.add_argument('--review-plan',type=Path)
    args=parser.parse_args()
    if args.command=='build' and not args.config:
        parser.error('build requires --config')
    if args.command=='thesis-reconcile':
        if not args.extracted or not args.review_plan:parser.error('thesis-reconcile requires --extracted and --review-plan')
        result=thesis_reconcile(args.extracted,args.review_plan,args.output)
    elif args.command=='thesis-prepare':
        if not args.document:parser.error('thesis-prepare requires at least one --document')
        result=thesis_prepare(args.document,args.output)
    else:result=build(args.config,args.output) if args.command=='build' else verify(args.output)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
