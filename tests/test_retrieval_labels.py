import pytest
import zipfile

from pipelines.knowledge.retrieval_labels import completion, evaluate_ranking, grade, read_tabular, screen_common_cohort, validate_question_review, validate_review, family_ci


def candidate():
    return dict(query_id='q', corpus_mode='reference', document_id='d', family_id='f', question='Question',
        crop_id='cai_xanh', age_basis='DAS', evidence_id='e', source_version_id='v', source_locator='Page 2',
        canonical_evidence_id='canonical-e')


def reviewed():
    return candidate() | dict(human_verified_label='0', annotation_status='HUMAN_VERIFIED', reviewer_id='reviewer-01',
        reviewed_at='2026-12-02T10:00:00+07:00', annotation_reason='Source does not address the question', answerability='false')


def test_zero_is_real_grade_and_blank_is_unknown():
    assert grade('0') == 0
    assert grade('') is None
    assert validate_review(reviewed(), candidate())['relevance_grade'] == 0
    assert validate_review(candidate(), candidate()) is None
    for invalid in ['nan', 'inf', '-1', '4', '2.5']:
        with pytest.raises(ValueError):
            grade(invalid)


def test_expanded_pilot_keeps_whole_crop_families_and_marks_old_splits_exposed():
    from pipelines.knowledge.retrieval_labels import expanded_pilot_questions
    from collections import Counter
    topics=('IRRIGATION','ENVIRONMENT','GROWTH_STAGE','UNANSWERABLE_SAFETY','FERTILIZATION','IPM','HARVEST','WEATHER_PROTECTION')
    crops=('cai_xanh','ngo','cai_cuc','rau_muong','xa_lach')
    questions=[dict(qid=f'{t}-{f}-{c}',family_id=f'{t}-{f}',crop_id=c,intent=t,split='test',question='Authored question')
        for t in topics for f in range(3) for c in crops]
    selected=expanded_pilot_questions(questions)
    assert len(selected)==60 and len({q['family_id'] for q in selected})==12
    assert set(q['intent'] for q in selected)==set(topics)
    assert set(Counter(q['crop_id'] for q in selected).values())=={12}
    assert all(q['split']=='development' and q['original_split']=='test' and q['reviewer_difficulty'] is None for q in selected)
    assert selected==expanded_pilot_questions(list(reversed(questions)))
    assert all(q['split']=='test' for q in questions)
    with pytest.raises(ValueError,match='complete five-crop'):
        expanded_pilot_questions(questions[1:])


def test_source_identity_and_machine_origin_are_not_promoted():
    row = reviewed()
    row['source_locator'] = 'Changed page'
    with pytest.raises(ValueError, match='identity changed'):
        validate_review(row, candidate())


def test_source_quote_and_crop_age_are_immutable_not_only_evidence_id():
    expected = candidate() | {'source_quote':'Original source says 20 °C','crop_age':'7'}
    row = reviewed() | {'source_quote':'Original source says 30 °C','crop_age':'7'}
    with pytest.raises(ValueError, match='source_quote'):
        validate_review(row, expected)
    row['source_quote'] = expected['source_quote']
    row['crop_age'] = '14'
    with pytest.raises(ValueError, match='crop_age'):
        validate_review(row, expected)
    row = reviewed() | {'reviewer_id': 'codex-reviewer'}
    with pytest.raises(ValueError, match='human reviewer'):
        validate_review(row, candidate())
    row = reviewed() | {'annotation_status': 'MACHINE_SUGGESTED'}
    with pytest.raises(ValueError, match='HUMAN_VERIFIED'):
        validate_review(row, candidate())


def test_incomplete_pool_never_becomes_completed_qrels():
    a, b = candidate(), candidate() | {'document_id': 'd2'}
    label = validate_review(reviewed(), a)
    result = completion([a, b], [label])
    assert not result[0]['complete']
    assert result[0]['human_reviewed_candidates'] == 1
    label2 = label | {'document_id': 'd2', 'relevance_grade': 3}
    with pytest.raises(ValueError, match='Unanswerable'):
        completion([a, b], [label, label2])


def test_no_candidate_question_corpora_remain_in_denominator():
    result = completion([], [], questions=[{'qid': 'q', 'family_id': 'family'}])
    assert len(result) == 2
    assert all(not r['complete'] and r['answerability'] is None for r in result)
    assert all(r['status'] == 'BLOCKED_NO_CANDIDATES_INDEPENDENT_SEARCH_REQUIRED' for r in result)


def test_no_candidate_can_only_complete_after_explicit_independent_search():
    question = dict(qid='q', family_id='family', question='Question', crop_id='cai_xanh')
    review = dict(query_id='q', family_id='family', question='Question', crop_id='cai_xanh', corpus_mode='published',
        answerability='false', reviewer_id='unit-reviewer', annotation_status='HUMAN_VERIFIED',
        reviewed_at='2026-12-02T00:00:00Z', independent_corpus_search_reason='UNIT FIXTURE ONLY: searched fixed corpus')
    label = validate_question_review(review, question)
    result = completion([], [], questions=[question], question_labels=[label])
    assert sum(r['complete'] for r in result) == 1
    assert next(r for r in result if r['corpus_mode']=='published')['answerability'] is False
    review['independent_corpus_search_reason'] = ''
    with pytest.raises(ValueError, match='rationale'):
        validate_question_review(review, question)


def test_common_cohort_excludes_every_arm_for_one_unjudged_return():
    q = {'q':dict(crop_id='cai_xanh',family_id='family')}
    rows = [dict(qid='q',mode='reference',baseline=b,variant='Q0',ranked_fact_ids=[doc],
                 corpus_sha256='corpus',crop_id='cai_xanh',family_id='family')
            for b,doc in [('BM25','known'),('E5','unjudged')]]
    result, roster = screen_common_cohort(rows, {('q','reference'):{'known':3}}, {('q','reference'):True}, {('q','reference')}, q)
    assert not result['q','reference']['eligible']
    assert len(roster['reference']) == 2
    rows[1]['corpus_sha256'] = 'another snapshot'
    with pytest.raises(ValueError, match='corpus revisions'):
        screen_common_cohort(rows, {}, {}, set(), q)


def test_family_bootstrap_is_seeded_and_not_iid_per_question():
    pairs = [('family-A',1.),('family-A',-1.),('family-B',2.)]
    assert family_ci(pairs,100) == family_ci(pairs,100)
    assert family_ci([('only-family',1.)],100)['ci_low'] is None


def test_xlsx_reader_preserves_blanks_and_rejects_cached_formula_labels(tmp_path):
    def fixture(path, formula=False):
        # Small OOXML unit fixture only, never an annotation deliverable.
        ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        with zipfile.ZipFile(path,'w') as z:
            z.writestr('xl/workbook.xml',f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Ung vien" sheetId="1" r:id="rId1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
            body='<f>1+2</f><v>3</v>' if formula else ''
            z.writestr('xl/worksheets/sheet1.xml',f'<worksheet xmlns="{ns}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>query_id</t></is></c><c r="B1" t="inlineStr"><is><t>human_verified_label</t></is></c></row><row r="2"><c r="A2" t="inlineStr"><is><t>q</t></is></c><c r="B2">{body}</c></row></sheetData></worksheet>')
    target=tmp_path/'fixture.xlsx'
    fixture(target)
    assert read_tabular(target)==[{'query_id':'q','human_verified_label':''}]
    fixture(target,True)
    with pytest.raises(ValueError,match='explicit values'):
        read_tabular(target)


def test_support_threshold_is_two_and_recall_is_over_judged_pool():
    grades = {'indirect': 1, 'support': 2, 'direct': 3}
    result = evaluate_ranking(grades, ['indirect', 'support'], 3)
    assert result['precision'] == pytest.approx(1 / 3)
    assert result['recall'] == .5
    assert result['mrr'] == .5
    with pytest.raises(ValueError, match='Unjudged'):
        evaluate_ranking(grades, ['unknown'], 1)
    with pytest.raises(ValueError, match='unique'):
        evaluate_ranking(grades, ['support', 'support'], 2)


def test_unanswerable_has_no_fabricated_precision_and_bad_grades_rejected():
    result = evaluate_ranking({'d': 0}, [], 5, answerable=False)
    assert result['empty_return'] == 1
    assert result['precision'] is None and result['ndcg'] is None
    with pytest.raises(ValueError, match='integer'):
        evaluate_ranking({'d': True}, ['d'], 1)
