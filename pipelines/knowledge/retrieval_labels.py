"""Import explicit human retrieval labels and score only fully judged queries.

Unknown relevance is never a negative label. This importer does not create
reviewers, suggest grades, certify unseen families, or select a configuration.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, Counter
from datetime import datetime, timezone
import io
import hashlib
import json
import math
from pathlib import Path
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd
import numpy as np

from pipelines.research_completion import ROOT, finish, freeze, read, rows, sha, table, verify, write

IDENTITY = ('query_id', 'corpus_mode', 'document_id')
BOUND = ('family_id', 'question', 'crop_id', 'crop_age', 'age_basis', 'growth_stage', 'cultivation_scope',
         'evidence_id', 'source_id', 'source_version_id', 'source_locator', 'source_quote', 'evidence_text',
         'source_title', 'source_url', 'local_source_asset', 'canonical_fact_id', 'canonical_evidence_id',
         'canonical_source_version_id')
MACHINE_NAMES = ('codex', 'gemini', 'gpt', 'qwen', 'llm', 'agent', 'assistant', 'machine', 'groq')


def expanded_pilot_questions(questions, seed=20261202):
    """Twelve complete five-crop families across all eight existing intent groups.

    Selection depends only on authored question metadata, never ranks or labels.
    All selected old splits become exposed development; no new holdout is claimed.
    """
    families=defaultdict(list)
    for q in questions:families[q['family_id']].append(q)
    crops={'cai_xanh','ngo','cai_cuc','rau_muong','xa_lach'};by_topic=defaultdict(list)
    for family,group in families.items():
        if len(group)!=5 or {q['crop_id'] for q in group}!=crops or len({q['intent'] for q in group})!=1:
            raise ValueError('Expanded pilot requires complete five-crop, single-topic families')
        by_topic[group[0]['intent']].append(family)
    if len(by_topic)!=8:raise ValueError('Expected all eight topic groups')
    order=lambda family:hashlib.sha256(f'{seed}:{family}'.encode()).hexdigest()
    selected={sorted(values,key=order)[0] for values in by_topic.values()}
    for topic in ('IRRIGATION','ENVIRONMENT','GROWTH_STAGE','UNANSWERABLE_SAFETY'):
        remaining=sorted(set(by_topic[topic])-selected,key=order)
        if not remaining:raise ValueError('Not enough distinct families for fixed pilot strata')
        selected.add(remaining[0])
    result=[]
    for q in sorted(questions,key=lambda r:r['qid']):
        if q['family_id'] in selected:
            result.append({**q,'original_split':q['split'],'split':'development',
                'exposure_status':'EXPOSED_LEGACY_EXPANDED_PILOT_NOT_NEW_HELDOUT',
                'reviewer_difficulty':None,'difficulty_status':'UNREVIEWED_NOT_INFERRED_FROM_RETRIEVAL'})
    if len(result)!=60:raise ValueError('Expanded pilot population mismatch')
    return result


def expand_pilot(packet, output):
    """Reuse the already pooled source evidence, retaining blank independent labels."""
    packet,output=map(lambda p:Path(p).resolve(),(packet,output))
    manifest=read(packet/'artifact_manifest.json')
    # Later code edits do not rewrite an old source packet. Validate its actual
    # frozen output bytes and current canonical data separately from code drift.
    for name in ('candidate_pool.jsonl','retrieval_questions.jsonl','selection_manifest.json'):
        if sha(packet/name)!=manifest['files'].get(name):raise ValueError('Source annotation data changed: '+name)
    canonical_inputs={name:h for name,h in manifest['inputs'].items() if name.endswith('.parquet')}
    if not canonical_inputs or any(sha(ROOT/name)!=h for name,h in canonical_inputs.items()):
        raise ValueError('Canonical source data differs from existing annotation packet')
    questions=expanded_pilot_questions(rows(packet/'retrieval_questions.jsonl'))
    ids={q['qid'] for q in questions};all_pool=rows(packet/'candidate_pool.jsonl')
    candidates=[r for r in all_pool if r['query_id'] in ids]
    identities=[tuple(clean(r[k]) for k in IDENTITY) for r in candidates]
    if len(identities)!=len(set(identities)):raise ValueError('Duplicate candidate identity')
    for r in candidates:
        if any(clean(r.get(k)) for k in ('machine_suggested_label','human_verified_label','adjudicated_label','relevance_grade')):
            raise ValueError('Expanded blind pilot must not inherit suggested/verified labels')
    candidates.sort(key=lambda r:hashlib.sha256(':'.join(clean(r[k]) for k in IDENTITY).encode()).hexdigest())
    output.mkdir(parents=True,exist_ok=False);started=datetime.now(timezone.utc).isoformat()
    for name,values in [('retrieval_questions.jsonl',questions),('candidate_pool.jsonl',candidates)]:
        with (output/name).open('x',encoding='utf8') as f:
            for value in values:f.write(json.dumps(value,ensure_ascii=False)+'\n')
    table(output/'annotation_pilot.csv',candidates)
    fields=['query_id','corpus_mode','document_id','canonical_evidence_id','relevance_grade','annotation_reason','reviewer_id','reviewed_at','annotation_status']
    for origin in ('machine','human','adjudicated'):table(output/f'qrels_{origin}.csv',[],fields)
    question_review=[dict(query_id=q['qid'],family_id=q['family_id'],corpus_mode=mode,question=q['question'],crop_id=q['crop_id'],
        answerability=None,reviewer_difficulty=None,difficulty_reason=None,reviewer_id=None,reviewed_at=None,
        independent_corpus_search_reason=None,annotation_status='UNANNOTATED') for q in questions for mode in ('reference','published')]
    table(output/'question_review_template.csv',question_review)
    counts=Counter((r['query_id'],r['corpus_mode']) for r in candidates)
    table(output/'pilot_population.csv',[dict(query_id=q['qid'],family_id=q['family_id'],crop_id=q['crop_id'],intent=q['intent'],
        original_split=q['original_split'],effective_split=q['split'],reference_candidates=counts[(q['qid'],'reference')],
        published_candidates=counts[(q['qid'],'published')],reviewer_difficulty=None) for q in questions])
    selection=read(packet/'selection_manifest.json')
    selection.update(frozen_question_sha256=sha(output/'retrieval_questions.jsonl'),
        status='EXPANDED_EXPOSED_DEVELOPMENT_PILOT_NOT_CONFIGURATION_SELECTION',seed=20261202,
        pilot_questions=60,pilot_rows=len(candidates),pilot_original_split='mixed legacy splits; all selected families are exposed development',
        pilot_topic_counts=dict(Counter(q['intent'] for q in questions)),pilot_crop_counts=dict(Counter(q['crop_id'] for q in questions)),
        selected_families=sorted({q['family_id'] for q in questions}),family_partition_overlap=False,
        pilot_limitation='Eight topics and five crops covered. Difficulty remains unverified; this metadata-based sample cannot certify difficulty balance or independent expert labels.',
        source_packet=str(packet.relative_to(ROOT)),source_manifest_sha256=sha(packet/'artifact_manifest.json'),
        labels='No suggested/human/adjudicated labels inherited or created')
    write(output/'selection_manifest.json',selection)
    (output/'PILOT_REVIEW_GUIDE.md').write_text('# Pilot retrieval mở rộng\n\n'
        '60 câu từ 12 họ, đủ năm cây và tám nhóm nội dung. Chọn bằng metadata/seed trước khi chấm; không dùng thứ hạng hay điểm đầu ra. '
        'Các câu cũ thuộc validation/test khi được đưa vào pilot này được ghi là development đã tiếp xúc, không còn là tập kiểm định mới. '
        'Cả năm biến thể cây trong mỗi họ ở cùng phân hoạch. Không tạo câu hỏi, tài liệu hay bản ghi tri thức mới.\n\n'
        'annotation_pilot.csv giữ nguyên nội dung nguồn, phạm vi và vị trí; đã ẩn method/rank/score và để trống mọi nhãn. '
        'Chấm relevance 0–3; ngưỡng nhị phân >=2, gain nDCG=2^grade-1. Không dùng thứ hạng làm nhãn. '
        'question_review_template.csv có đủ 120 cặp câu/corpus, kể cả không có ứng viên; reviewer phải tìm corpus độc lập trước khi ghi unanswerable. '
        'Độ khó do reviewer đánh giá, chưa tự suy từ việc có/không có kết quả. Các nhãn AI nếu bổ sung phải nằm riêng trong qrels_machine, không trở thành human/expert gold.\n',encoding='utf8')
    inputs=freeze(ROOT,[packet/'artifact_manifest.json',packet/'candidate_pool.jsonl',packet/'retrieval_questions.jsonl',packet/'selection_manifest.json',Path(__file__),ROOT/'pipelines/research_completion.py'])
    inputs.update(canonical_inputs)
    finish(ROOT,output,inputs,started,dict(phase=3,status='EXPANDED_PILOT_READY_FOR_REVIEW',independent_human_labels=0))
    return dict(questions=60,families=12,crops=selection['pilot_crop_counts'],topics=selection['pilot_topic_counts'],
        candidate_rows=len(candidates),question_corpus_pairs=120,independent_human_labels=0,difficulty_verified=False)


def read_tabular(path, sheet_name='Ung vien', data=None):
    """Read CSV or values-only XLSX. No formulas/macros or library authoring."""
    path = Path(path)
    data = path.read_bytes() if data is None else data
    if path.suffix.casefold() == '.csv':
        return pd.read_csv(io.StringIO(data.decode('utf-8-sig')), keep_default_na=False, dtype=str).to_dict('records')
    if path.suffix.casefold() != '.xlsx':
        raise ValueError('Use the CSV or XLSX annotation template')
    ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 64 * 1024 * 1024:
            raise ValueError('Workbook exceeds bounded review import size')
        strings = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            strings = [''.join(t.text or '' for t in si.iter('{'+ns['s']+'}t'))
                       for si in ET.fromstring(archive.read('xl/sharedStrings.xml'))]
        workbook = ET.fromstring(archive.read('xl/workbook.xml'))
        relationship = ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
        targets = {r.attrib['Id']: r.attrib['Target'] for r in relationship}
        sheets = {s.attrib['name']: s.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
                  for s in workbook.findall('s:sheets/s:sheet', ns)}
        if sheet_name not in sheets:
            raise ValueError('Required annotation sheet missing: ' + sheet_name)
        target = targets[sheets[sheet_name]]
        target = posixpath.normpath(target.lstrip('/') if target.startswith('/') else 'xl/' + target)
        if not target.startswith('xl/worksheets/'):
            raise ValueError('Unexpected workbook worksheet relationship')
        content = ET.fromstring(archive.read(target))
        matrix = []
        for row in content.findall('s:sheetData/s:row', ns):
            cells = {}
            for cell in row.findall('s:c', ns):
                if cell.find('s:f', ns) is not None:
                    raise ValueError('Review fields must be explicit values, not formulas or cached formula values')
                ref = cell.attrib.get('r', '')
                match = re.fullmatch(r'([A-Z]+)\d+', ref)
                if not match:
                    raise ValueError('Invalid XLSX cell address')
                index = 0
                for char in match.group(1):
                    index = index * 26 + ord(char) - 64
                value = cell.findtext('s:v', default='', namespaces=ns)
                kind = cell.attrib.get('t')
                if kind == 's': value = strings[int(value)]
                elif kind == 'inlineStr': value = ''.join(t.text or '' for t in cell.findall('.//s:t', ns))
                elif kind == 'b': value = 'true' if value == '1' else 'false'
                cells[index - 1] = value
            if any(clean(v) for v in cells.values()): matrix.append(cells)
        if not matrix:
            raise ValueError('Empty annotation sheet')
        header = [clean(matrix[0].get(i, '')) for i in range(max(matrix[0]) + 1)]
        if not all(header) or len(header) != len(set(header)):
            raise ValueError('Missing/duplicate annotation column names')
        return [{k: row.get(i, '') for i, k in enumerate(header)} for row in matrix[1:]]


def clean(value):
    return '' if value is None else str(value).strip()


def grade(value):
    if not clean(value):
        return None
    number = float(value)
    if not math.isfinite(number) or not number.is_integer() or number not in range(4):
        raise ValueError('Relevance must be an integer 0..3, or blank')
    return int(number)


def boolean(value):
    value = clean(value).casefold()
    if not value:
        return None
    if value in {'true', 'yes', '1', 'có'}:
        return True
    if value in {'false', 'no', '0', 'không'}:
        return False
    raise ValueError('Answerability must be an explicit boolean or blank')


def validate_review(row, expected):
    for name in (*IDENTITY, *BOUND):
        if clean(row.get(name)) != clean(expected.get(name)):
            raise ValueError('Frozen candidate/question/source identity changed: ' + name)
    human = grade(row.get('human_verified_label'))
    generic = grade(row.get('relevance_grade'))
    if human is not None and generic is not None and human != generic:
        raise ValueError('Conflicting human and generic relevance labels')
    value = human if human is not None else generic
    if value is None:
        return None
    if clean(row.get('annotation_status')) != 'HUMAN_VERIFIED':
        raise ValueError('Human label needs explicit HUMAN_VERIFIED status; machine/draft grades cannot be promoted')
    reviewer = clean(row.get('reviewer_id'))
    if not reviewer or any(name in reviewer.casefold() for name in MACHINE_NAMES):
        raise ValueError('Actual independent human reviewer identity required')
    when = datetime.fromisoformat(clean(row.get('reviewed_at')).replace('Z', '+00:00'))
    if when.tzinfo is None:
        raise ValueError('Review timestamp must include timezone')
    if not clean(row.get('annotation_reason')):
        raise ValueError('Source-based annotation reason required')
    if clean(row.get('adjudicated_label')):
        raise ValueError('Adjudication requires a separate multi-reviewer workflow; never infer it from one review')
    return {k: row.get(k) for k in (*IDENTITY, *BOUND)} | dict(relevance_grade=value,
        canonical_evidence_id=expected.get('canonical_evidence_id'), reviewer_id=reviewer, reviewed_at=when.isoformat(),
        annotation_reason=clean(row['annotation_reason']), answerability=boolean(row.get('answerability')),
        crop_match=boolean(row.get('crop_match')), stage_match=boolean(row.get('stage_match')),
        cultivation_match=boolean(row.get('cultivation_match')), annotation_status='HUMAN_VERIFIED',
        annotation_origin='HUMAN_ASSERTED_NOT_FORENSICALLY_VERIFIED')


def validate_question_review(row, question):
    for key, expected in [('query_id', question['qid']), ('family_id', question['family_id']),
                          ('question', question['question']), ('crop_id', question['crop_id'])]:
        if clean(row.get(key)) != clean(expected):
            raise ValueError('Question-level frozen identity changed: ' + key)
    if row.get('corpus_mode') not in {'reference', 'published'}:
        raise ValueError('Unknown corpus for independent search review')
    answerable = boolean(row.get('answerability'))
    if answerable is None:
        return None
    reviewer = clean(row.get('reviewer_id'))
    if not reviewer or any(name in reviewer.casefold() for name in MACHINE_NAMES) or row.get('annotation_status') != 'HUMAN_VERIFIED':
        raise ValueError('Independent corpus search requires explicit human identity/status')
    when = datetime.fromisoformat(clean(row.get('reviewed_at')).replace('Z', '+00:00'))
    if when.tzinfo is None or not clean(row.get('independent_corpus_search_reason')):
        raise ValueError('Independent search rationale and timezone-aware timestamp required')
    return dict(query_id=question['qid'], family_id=question['family_id'], corpus_mode=row['corpus_mode'],
        answerability=answerable, reviewer_id=reviewer, reviewed_at=when.isoformat(),
        independent_corpus_search_reason=clean(row['independent_corpus_search_reason']),
        annotation_status='HUMAN_VERIFIED', search_assertion='REVIEWER_ASSERTED_NOT_FORENSICALLY_VERIFIED')


def completion(pilot, labels, threshold=2, questions=(), question_labels=()):
    by_question = defaultdict(list)
    for r in pilot:
        by_question[(r['query_id'], r['corpus_mode'])].append(r)
    families = {q['qid']: q['family_id'] for q in questions}
    for query_id in families:
        for mode in ('reference', 'published'):
            by_question.setdefault((query_id, mode), [])
    indexed = {tuple(r[k] for k in IDENTITY): r for r in labels}
    question_index = {(r['query_id'], r['corpus_mode']): r for r in question_labels}
    result = []
    for (query_id, mode), candidates in sorted(by_question.items()):
        if not candidates:
            explicit = question_index.get((query_id, mode))
            if explicit and explicit['answerability']:
                raise ValueError('Answerable question needs supporting documents in a new reviewed pool')
            result.append(dict(query_id=query_id, corpus_mode=mode, family_id=families[query_id],
                expected_candidates=0, human_reviewed_candidates=0, answerability=False if explicit else None, complete=bool(explicit),
                status='COMPLETE_HUMAN_SEARCH_REVIEWED' if explicit else 'BLOCKED_NO_CANDIDATES_INDEPENDENT_SEARCH_REQUIRED',
                recall_scope='Independent search assertion required; no candidates alone is not an unanswerable label'))
            continue
        reviewed = [indexed[tuple(r[k] for k in IDENTITY)] for r in candidates if tuple(r[k] for k in IDENTITY) in indexed]
        answers = {r['answerability'] for r in reviewed if r['answerability'] is not None}
        question_label = question_index.get((query_id, mode))
        if question_label:
            answers.add(question_label['answerability'])
        if len(answers) > 1:
            raise ValueError('Contradictory question answerability; adjudication required')
        positive = any(r['relevance_grade'] >= threshold for r in reviewed)
        if answers == {False} and positive:
            raise ValueError('Unanswerable question has a supporting grade >= threshold')
        complete = len(reviewed) == len(candidates) and len(answers) == 1 and (answers == {True} or question_label is not None)
        if complete and answers == {True} and not positive:
            raise ValueError('Answerable complete pool has no supporting document')
        result.append(dict(query_id=query_id, corpus_mode=mode, family_id=candidates[0]['family_id'],
            expected_candidates=len(candidates), human_reviewed_candidates=len(reviewed),
            answerability=next(iter(answers)) if answers else None, complete=complete,
            status='COMPLETE_HUMAN_REVIEWED_POOL' if complete else 'BLOCKED_PARTIAL_OR_UNANNOTATED',
            recall_scope='Candidate pool only; corpus-wide unanswerability/recall not certified'))
    return result


def evaluate_ranking(grades, ranked, k, threshold=2, answerable=True):
    if any(type(value) is not int or value not in range(4) for value in grades.values()):
        raise ValueError('Grades must be independently imported integer values 0..3')
    if k <= 0 or len(ranked) != len(set(ranked)):
        raise ValueError('Positive K and unique ranked document IDs required')
    if set(ranked[:k]) - set(grades):
        raise ValueError('Unjudged returned documents; do not assign relevance zero')
    if not answerable:
        return dict(precision=None, recall=None, hit=None, mrr=None, ndcg=None, empty_return=int(not ranked))
    positives = {d for d, g in grades.items() if g >= threshold}
    if not positives:
        raise ValueError('No supporting documents for an answerable query')
    take = ranked[:k]
    hit_count = sum(d in positives for d in take)
    dcg = lambda gs: sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gs))
    ideal = dcg(sorted(grades.values(), reverse=True)[:k])
    return dict(precision=hit_count / k, recall=hit_count / len(positives), hit=int(hit_count > 0),
        mrr=next((1 / (i + 1) for i, d in enumerate(take) if d in positives), 0),
        ndcg=dcg([grades[d] for d in take]) / ideal, empty_return=None)


def import_reviews(packet, reviews, output, question_reviews=None):
    packet, reviews, output = [Path(p).resolve() for p in (packet, reviews, output)]
    if not verify(packet)['verified']:
        raise ValueError('Prepared annotation packet changed')
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    input_paths = [packet / 'artifact_manifest.json', packet / 'annotation_pilot.csv', packet / 'retrieval_questions.jsonl', packet / 'selection_manifest.json', Path(__file__), ROOT / 'pipelines/research_completion.py']
    review_bytes = reviews.read_bytes()
    if reviews.is_relative_to(ROOT):
        input_paths.append(reviews)
    else:
        (output / 'inputs').mkdir()
        (output / ('inputs/reviews.original' + reviews.suffix)).write_bytes(review_bytes)
    inputs = freeze(ROOT, input_paths)
    pilot = pd.read_csv(packet / 'annotation_pilot.csv', keep_default_na=False).to_dict('records')
    expected = {tuple(clean(r[k]) for k in IDENTITY): r for r in pilot}
    incoming = read_tabular(reviews, data=review_bytes)
    seen, labels = set(), []
    for row in incoming:
        identity = tuple(clean(row.get(k)) for k in IDENTITY)
        if identity not in expected or identity in seen:
            raise ValueError('Unknown or duplicate candidate in reviewed file')
        seen.add(identity)
        label = validate_review(row, expected[identity])
        if label is not None:
            labels.append(label)
    threshold = read(packet / 'selection_manifest.json')['binary_relevance_threshold']
    pilot_questions = [q for q in rows(packet / 'retrieval_questions.jsonl') if q['split'] == 'development']
    question_map = {q['qid']: q for q in pilot_questions}
    question_rows = read_tabular(reviews, 'Cau hoi', review_bytes) if reviews.suffix.lower() == '.xlsx' else []
    if question_reviews:
        question_reviews = Path(question_reviews).resolve()
        if not question_reviews.is_relative_to(ROOT):
            raise ValueError('Keep standalone question-review CSV inside the repository evidence run')
        inputs[question_reviews.relative_to(ROOT).as_posix()] = sha(question_reviews)
        question_rows = read_tabular(question_reviews, 'Cau hoi')
    question_labels, question_seen = [], set()
    for row in question_rows:
        key = (row.get('query_id'), row.get('corpus_mode'))
        if key[0] not in question_map or key in question_seen:
            raise ValueError('Unknown or duplicate independent question review')
        question_seen.add(key)
        result = validate_question_review(row, question_map[key[0]])
        if result is not None: question_labels.append(result)
    coverage = completion(pilot, labels, threshold, pilot_questions, question_labels)
    question_review = [dict(query_id=q['qid'], corpus_mode=mode, family_id=q['family_id'], question=q['question'],
        crop_id=q['crop_id'], answerability=None, independent_corpus_search_reason=None, reviewer_id=None,
        reviewed_at=None, annotation_status='UNANNOTATED') for q in pilot_questions for mode in ('reference', 'published')]
    table(output / 'question_review_template.csv', question_review)
    table(output / 'qrels_human.csv', labels, list(dict.fromkeys([*IDENTITY, *BOUND, 'relevance_grade', 'canonical_evidence_id',
        'reviewer_id', 'reviewed_at', 'annotation_reason', 'answerability', 'crop_match', 'stage_match',
        'cultivation_match', 'annotation_status', 'annotation_origin'])))
    table(output / 'label_completion_by_query.csv', coverage)
    table(output / 'question_labels_human.csv', question_labels, ['query_id','family_id','corpus_mode','answerability',
        'reviewer_id','reviewed_at','independent_corpus_search_reason','annotation_status','search_assertion'])
    summary = dict(input_rows=len(incoming), pilot_candidate_rows=len(pilot), human_label_rows=len(labels),
        complete_question_corpora=sum(r['complete'] for r in coverage), question_corpora=len(coverage),
        binary_relevance_threshold=threshold, new_unseen_test_certified=False,
        status='PARTIAL_HUMAN_LABELS' if labels else 'BLOCKED_UNANNOTATED_NOT_ZERO_ACCURACY',
        machine_labels_used_as_human=False, expert_identity_created=False,
        annotation_packet_path=packet.relative_to(ROOT).as_posix(), annotation_packet_manifest_sha256=sha(packet / 'artifact_manifest.json'),
        review_file_sha256=hashlib.sha256(review_bytes).hexdigest(),
        question_corpora_without_candidates=sum(r['expected_candidates'] == 0 for r in coverage),
        independent_question_labels=len(question_labels),
        no_candidate_question_review='Explicit independent search required; CSV and workbook Cau hoi supported')
    write(output / 'label_import_summary.json', summary)
    (output / 'LABEL_IMPORT_REPORT.md').write_text(
        '# Nhập nhãn retrieval\n\n'
        f'Đã đọc {len(incoming)} dòng; {len(labels)} nhãn người được khai báo; '
        f'{summary["complete_question_corpora"]}/{len(coverage)} cặp câu/corpus đủ pool và answerability. '
        'Trống không thành nhãn 0, không nâng nhãn máy hay tự tạo reviewer. '
        'Importer kiểm identity của câu/nguồn, grade 0–3, lý do, timestamp và cờ HUMAN_VERIFIED. '
        'Nó không thể chứng minh danh tính độc lập chỉ từ chuỗi reviewer_id. '
        'Các cặp câu/corpus không có ứng viên vẫn nằm trong mẫu số với trạng thái thiếu review; không tự gán unanswerable. '
        'question_review_template.csv chuẩn bị tìm toàn corpus độc lập; đọc sheet Cau hoi trong XLSX hoặc CSV qua --question-reviews. '
        'Chỉ pool hoàn thành mới được chuyển sang scorer; unjudged returned documents không được gán negative. '
        'Ngưỡng nhị phân >=2 giữ từ selection_manifest. nDCG dùng gain 2^grade−1. '
        'Corpus reference/published giữ riêng; không dùng bộ này để tuyên bố test mới chưa tiếp xúc.\n', encoding='utf-8')
    (output / 'sources').mkdir()
    (output / 'sources/retrieval_labels.py').write_bytes(Path(__file__).read_bytes())
    finish(ROOT, output, inputs, started, dict(phase=3, stage='label_import', completed_human_labels=len(labels)))
    return summary


def screen_common_cohort(executions, grades, answerability, complete_keys, questions):
    """All compared arms must share judged top-10 and one corpus revision."""
    roster, indexed, corpus = defaultdict(set), {}, defaultdict(set)
    for r in executions:
        arm = (r['baseline'], r['variant'])
        key = (r['mode'], r['qid'], *arm)
        if key in indexed or len(r['ranked_fact_ids']) != len(set(r['ranked_fact_ids'])):
            raise ValueError('Duplicate execution/ranked document identity')
        if r['qid'] not in questions or r['crop_id'] != questions[r['qid']]['crop_id'] or r['family_id'] != questions[r['qid']]['family_id']:
            raise ValueError('Ranking question/crop/family differs from frozen dataset')
        indexed[key] = r
        roster[r['mode']].add(arm)
        corpus[r['mode']].add(r['corpus_sha256'])
    if any(len(values) != 1 for values in corpus.values()):
        raise ValueError('Different corpus revisions cannot form a direct retrieval comparison')
    result = {}
    for mode, arms in roster.items():
        for qid in sorted(questions):
            reasons = []
            if (qid, mode) not in complete_keys:
                reasons.append('NO_COMPLETE_INDEPENDENT_REVIEW')
            judged = grades.get((qid, mode), {})
            for baseline, variant in arms:
                r = indexed.get((mode, qid, baseline, variant))
                if not r:
                    reasons.append('MISSING_METHOD_OUTPUT')
                elif (qid, mode) in complete_keys and set(r['ranked_fact_ids'][:10]) - judged.keys():
                    reasons.append('UNJUDGED_RETURNED_DOCUMENT_IN_AT_LEAST_ONE_ARM')
            if answerability.get((qid, mode)) is None and 'NO_COMPLETE_INDEPENDENT_REVIEW' not in reasons:
                reasons.append('UNKNOWN_ANSWERABILITY')
            result[(qid, mode)] = dict(eligible=not reasons, reasons=sorted(set(reasons)))
    return result, roster


def family_ci(pairs, repeats, seed=20261202):
    groups = defaultdict(list)
    for family, delta in pairs:
        groups[family].append(delta)
    if len(groups) < 2 or not repeats:
        return dict(ci_low=None, ci_high=None, ci_status='NOT_AVAILABLE_TOO_FEW_FAMILIES_OR_BOOTSTRAP_NOT_REQUESTED')
    rng = np.random.default_rng(seed)
    keys = sorted(groups)
    values = []
    for _ in range(repeats):
        chosen = rng.choice(keys, len(keys), replace=True)
        values.append(float(np.mean([v for key in chosen for v in groups[key]])))
    return dict(ci_low=float(np.quantile(values, .025)), ci_high=float(np.quantile(values, .975)),
                ci_status='PAIRED_FAMILY_BOOTSTRAP_DESCRIPTIVE')


def score(labels_run, rankings, output, bootstrap_repeats=0):
    labels_run, rankings, output = [Path(p).resolve() for p in (labels_run, rankings, output)]
    if not verify(labels_run)['verified']:
        raise ValueError('Imported human labels or their frozen inputs changed')
    output.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    imported = read(labels_run / 'label_import_summary.json')
    packet = ROOT / imported['annotation_packet_path']
    if sha(packet / 'artifact_manifest.json') != imported['annotation_packet_manifest_sha256'] or not verify(packet)['verified']:
        raise ValueError('Labels belong to another annotation packet')
    questions = {r['qid']: r for r in rows(packet / 'retrieval_questions.jsonl') if r['split'] == 'development'}
    all_rankings = rows(rankings)
    executions = [r for r in all_rankings if r['qid'] in questions]
    if not executions:
        raise ValueError('No compatible development executions; no synthetic rankings generated')
    labels = read_tabular(labels_run / 'qrels_human.csv')
    grades, scope_flags = defaultdict(dict), {}
    for label in labels:
        key = (label['query_id'], label['corpus_mode'])
        grades[key][label['document_id']] = grade(label['relevance_grade'])
        scope_flags[(*key, label['document_id'])] = {k: boolean(label.get(k)) for k in ['crop_match', 'stage_match', 'cultivation_match']}
    coverage = read_tabular(labels_run / 'label_completion_by_query.csv')
    complete_keys = {(r['query_id'], r['corpus_mode']) for r in coverage if boolean(r['complete']) is True}
    answerability = {(r['query_id'], r['corpus_mode']): boolean(r['answerability']) for r in coverage}
    threshold = imported['binary_relevance_threshold']
    common, roster = screen_common_cohort(executions, grades, answerability, complete_keys, questions)
    per_query, errors, latency = [], [], []
    for r in executions:
        key = (r['qid'], r['mode'])
        screened = common[key]
        item = dict(query_id=r['qid'], family_id=r['family_id'], corpus_mode=r['mode'], crop_id=r['crop_id'],
            method=r['baseline'], query_variant=r['variant'], corpus_sha256=r['corpus_sha256'],
            ranking_returned=len(r['ranked_fact_ids']), common_cohort_eligible=screened['eligible'],
            quality_status='HUMAN_REVIEWED_POOL' if screened['eligible'] else 'BLOCKED', exclusion_reasons=screened['reasons'])
        measured = {k: evaluate_ranking(grades[key], r['ranked_fact_ids'], k, threshold, answerability[key])
                    for k in [1, 3, 5, 10]} if screened['eligible'] else {}
        for k in [1, 3, 5]: item[f'Precision@{k}'] = measured.get(k, {}).get('precision')
        for k in [3, 5, 10]: item[f'Recall@{k}'] = measured.get(k, {}).get('recall')
        item.update({'HitRate@10': measured.get(10, {}).get('hit'), 'MRR@10': measured.get(10, {}).get('mrr'),
            'nDCG@5': measured.get(5, {}).get('ndcg'), 'nDCG@10': measured.get(10, {}).get('ndcg'),
            'unanswerable_empty_return': measured.get(10, {}).get('empty_return')})
        item['returned_without_support'] = (int(not any(grades[key][d] >= threshold for d in r['ranked_fact_ids'][:5]))
            if screened['eligible'] and r['ranked_fact_ids'] else None)
        for flag in ['crop_match', 'stage_match', 'cultivation_match']:
            values = [scope_flags[(*key, d)][flag] for d in r['ranked_fact_ids'][:5] if (*key, d) in scope_flags and scope_flags[(*key, d)][flag] is not None]
            item[flag + '_wrong_rate'] = sum(v is False for v in values) / len(values) if values and screened['eligible'] else None
            item[flag + '_judged_returned_documents'] = len(values) if screened['eligible'] else 0
        per_query.append(item)
        errors.append({k: item[k] for k in ['query_id','family_id','corpus_mode','crop_id','method','query_variant','quality_status','exclusion_reasons']})
    table(output / 'retrieval_per_query.csv', per_query)
    table(output / 'retrieval_error_analysis.csv', errors)
    metric_names = ['Precision@1','Precision@3','Precision@5','Recall@3','Recall@5','Recall@10','HitRate@10',
        'MRR@10','nDCG@5','nDCG@10','unanswerable_empty_return','returned_without_support',
        'crop_match_wrong_rate','stage_match_wrong_rate','cultivation_match_wrong_rate']
    metrics = []
    for mode, arms in sorted(roster.items()):
        for baseline, variant in sorted(arms):
            group = [r for r in per_query if (r['corpus_mode'],r['method'],r['query_variant']) == (mode,baseline,variant)]
            for name in metric_names:
                known = [r for r in group if r[name] is not None]
                metrics.append(dict(corpus_mode=mode, method=baseline, query_variant=variant, metric=name,
                    value=float(np.mean([r[name] for r in known])) if known else None,
                    questions=len(known), families=len({r['family_id'] for r in known}), total_development_questions=len(questions),
                    common_cohort_eligible=sum(r['common_cohort_eligible'] for r in group),
                    excluded_questions=sum(not r['common_cohort_eligible'] for r in group),
                    direction='lower' if name.endswith('wrong_rate') or name == 'returned_without_support' else 'higher',
                    status='EXPERIMENTAL_REVIEWER_ASSERTED_POOL' if known else 'NOT_AVAILABLE_NO_COMPATIBLE_JUDGMENTS',
                    aggregation='macro query mean; scope-error rates condition on independently labelled returned documents',
                    judged_returned_documents=(sum(r[name.replace('_wrong_rate','_judged_returned_documents')] for r in known)
                        if name.endswith('_wrong_rate') else None),
                    recall_scope='Reviewed candidate pool; not exhaustive corpus recall', split='historical development, not unseen test'))
            raw = [r for r in executions if (r['mode'],r['baseline'],r['variant']) == (mode,baseline,variant)]
            times = [float(r['ranking_latency_ms']) for r in raw if r.get('ranking_latency_ms') is not None]
            latency.append(dict(corpus_mode=mode, method=baseline, query_variant=variant, executions=len(times),
                median_ms=float(np.median(times)) if times else None, p95_ms=float(np.percentile(times,95)) if times else None,
                end_to_end_ms=None, status='SAVED_ORIGINAL_RANKING_LATENCY',
                limitation='Historical ranking latency; amortized embedding is not observed request wall time'))
    table(output / 'retrieval_metrics.csv', metrics)
    table(output / 'retrieval_latency.csv', latency)
    render_latency(output, latency)
    comparisons = []
    for mode, arms in sorted(roster.items()):
        baseline_rows = {r['query_id']:r for r in per_query if (r['corpus_mode'],r['method'],r['query_variant']) == (mode,'B1_BM25','Q0')}
        for arm, variant in sorted(arms):
            if (arm,variant) == ('B1_BM25','Q0'): continue
            for metric in ['Precision@1','Recall@5','MRR@10','nDCG@5','nDCG@10']:
                pairs = []
                for r in per_query:
                    if (r['corpus_mode'],r['method'],r['query_variant']) != (mode,arm,variant): continue
                    before = baseline_rows.get(r['query_id'])
                    if before and before[metric] is not None and r[metric] is not None:
                        pairs.append((r['family_id'], r[metric]-before[metric]))
                comparisons.append(dict(corpus_mode=mode, baseline='B1_BM25/Q0', method=arm+'/'+variant, metric=metric,
                    paired_questions=len(pairs), paired_families=len({f for f,_ in pairs}),
                    difference=float(np.mean([v for _,v in pairs])) if pairs else None,
                    **family_ci(pairs, bootstrap_repeats), direction='positive favors method',
                    status='EXPERIMENTAL_PAIRED_REVIEWED_POOL' if pairs else 'BLOCKED_NO_COMPATIBLE_JUDGMENTS'))
    table(output / 'retrieval_ablation.csv', comparisons)
    excluded = sum(not v['eligible'] for v in common.values())
    write(output / 'selection_manifest.json', dict(status='NO_AUTOMATIC_SELECTION', split='development historical exposed',
        binary_relevance_threshold=threshold, graded_gain='2^grade-1', common_cohort_unit='query_id within corpus mode, all observed methods',
        all_arms_share_top10_judged_mask=True, bootstrap_seed=20261202, bootstrap_repeats=bootstrap_repeats,
        questions=len(questions), question_corpora=len(common), excluded_question_corpora=excluded,
        labels_manifest_sha256=sha(labels_run/'artifact_manifest.json'), rankings_sha256=sha(rankings),
        old_non_development_executions_excluded=len(all_rankings)-len(executions),
        missing_experiments=['same-chunk E5 original versus contextual','BGE reranking','canonical end-to-end F/G on aligned evidence units'],
        qdrant_mutated=False, provider_calls=False, model_training=False))
    (output / 'SCORING_REPORT.md').write_text(
        '# Retrieval scorer\n\n'
        f'Đã đối chiếu {len(executions)} lượt development, {len(questions)} câu, {len(roster)} corpus. '
        f'{len(common)-excluded}/{len(common)} cặp câu/corpus có cùng tập nhãn hợp lệ cho mọi phương pháp. '
        'Các câu/corpus chưa đủ nhãn và các tài liệu trả về chưa được chấm bị loại đồng thời khỏi mọi phương án, không gán nhãn negative. '
        'Câu không có ứng viên vẫn có trong mẫu số. Precision/Recall/MRR/nDCG không có số khi thiếu nhãn. '
        'Nhị phân grade>=2; nDCG gain 2^grade-1; Recall chỉ trên pool đã được chấm. '
        'Reference và published không gộp. Thời gian trong retrieval_latency.csv lấy từ run cũ, không phải phép đo máy hiện tại. '
        'Bảng này chưa có ablation cùng chunk E5 gốc/ngữ cảnh, BGE hay pipeline canonical F/G. '
        'Không dùng tên hybrid query expansion của run cũ làm bằng chứng đã chạy reranker. '
        'Bootstrap nếu được yêu cầu lấy mẫu theo family, không theo từng cây/câu như độc lập. '
        'Không tự chọn cấu hình hoặc tuyên bố đã kiểm định trên test mới. '
        'PARTIAL GO cho scorer/trace; BLOCKED cho kết luận chất lượng khi chưa có nhãn độc lập.\n',encoding='utf-8')
    inputs = freeze(ROOT, [labels_run/'artifact_manifest.json', labels_run/'qrels_human.csv', labels_run/'label_completion_by_query.csv',
        labels_run/'label_import_summary.json', packet/'retrieval_questions.jsonl', rankings, Path(__file__), ROOT/'pipelines/research_completion.py'])
    (output/'sources').mkdir()
    (output/'sources/retrieval_labels.py').write_bytes(Path(__file__).read_bytes())
    finish(ROOT,output,inputs,started,dict(phase=3,stage='same_cohort_scoring',status='PARTIAL_LABEL_DEPENDENT'))
    return dict(development_executions=len(executions), question_corpora=len(common), eligible_question_corpora=len(common)-excluded,
                quality_metric_rows=len(metrics), original_latency_groups=len(latency), missing_quality_values=sum(r['value'] is None for r in metrics))


def render_latency(output, latency):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    modes = sorted({r['corpus_mode'] for r in latency})
    fig, axes = plt.subplots(1, len(modes), figsize=(12, 5), squeeze=False)
    for i, mode in enumerate(modes):
        ax = axes[0,i]
        group = [r for r in latency if r['corpus_mode']==mode and r['median_ms'] is not None]
        y = np.arange(len(group))
        ax.barh(y-.18, [r['median_ms'] for r in group], height=.35, color='white', edgecolor='black', hatch='//', label='Median')
        ax.barh(y+.18, [r['p95_ms'] for r in group], height=.35, color='lightgrey', edgecolor='black', hatch='xx', label='P95')
        ax.set_yticks(y, [r['method']+'/'+r['query_variant'] for r in group], fontsize=8)
        ax.invert_yaxis()
        ax.set(title=mode, xlabel='Saved ranking latency (ms)')
        ax.legend(fontsize=8)
    fig.suptitle('Historical development retrieval latency; not end-to-end response time', fontsize=12)
    fig.tight_layout()
    (output/'figures').mkdir()
    fig.savefig(output/'figures/retrieval_latency.png',dpi=300)
    plt.close(fig)
    table(output/'figure_index.csv',[dict(figure='figures/retrieval_latency.png',source_csv='retrieval_latency.csv',dpi=300,
        caption='Original cached technical replay; 60 development questions per arm and corpus; not current host or semantic quality',
        dataset_version='queries_v1 historical exposed development',model_version='technical_20261122_v2_no_soil')])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['import', 'score', 'verify','expand-pilot'])
    parser.add_argument('--packet', type=Path)
    parser.add_argument('--reviews', type=Path)
    parser.add_argument('--question-reviews', type=Path)
    parser.add_argument('--labels-run', type=Path)
    parser.add_argument('--rankings', type=Path)
    parser.add_argument('--bootstrap-repeats', type=int, default=0)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'import' and (not args.packet or not args.reviews):
        parser.error('import requires --packet and --reviews')
    if args.command=='expand-pilot' and not args.packet:parser.error('expand-pilot requires --packet')
    if args.command == 'score' and (not args.labels_run or not args.rankings):
        parser.error('score requires --labels-run and --rankings')
    if args.bootstrap_repeats < 0 or args.bootstrap_repeats > 10000:
        parser.error('Use 0..10000 family bootstrap repeats, heavy runs on Kaggle')
    try:
        result = (expand_pilot(args.packet,args.output) if args.command=='expand-pilot' else import_reviews(args.packet, args.reviews, args.output, args.question_reviews) if args.command == 'import' else
                  score(args.labels_run, args.rankings, args.output, args.bootstrap_repeats) if args.command == 'score' else verify(args.output))
    except Exception as error:
        if args.output.is_dir() and not (args.output / 'artifact_manifest.json').exists() and not (args.output / 'failed_run.json').exists():
            write(args.output / 'failed_run.json', dict(status='INCOMPLETE_NOT_ACCEPTED', error_type=type(error).__name__))
        raise
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == 'verify' and not result['verified']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
