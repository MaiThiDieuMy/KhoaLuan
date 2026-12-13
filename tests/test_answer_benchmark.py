"""Provenance/denominator tests, not fake semantic evaluation evidence."""
from copy import deepcopy
import json

import pytest

from pipelines.answer_benchmark import CRITERIA,digest,freeze,jsonl,score,seal,write


def fixture(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir()
    context=dict(context=dict(evidence=[dict(id='K1',text='Source'),dict(id='R1',text='Forecast')]),source_only_unchanged=False)
    jsonl(inputs/'requests.jsonl',[dict(case_id='a',question='When?',prepared=context,plan=dict(operations=[])),
        dict(case_id='b',question='Missing?',prepared=context,plan=dict(operations=[]))])
    seal(inputs,[])
    execution=tmp_path/'execution';execution.mkdir()
    jsonl(execution/'answers.jsonl',[dict(case_id='a',status='ADMITTED',model='TEST_ONLY',output={},rendered=dict(main_answer='Controlled test text.')),
        dict(case_id='b',status='PROVIDER_FAILED',output=None)])
    seal(execution,[])
    benchmark=tmp_path/'benchmark';freeze(benchmark,inputs,execution)
    labels=[json.loads(l) for l in (benchmark/'review_template.jsonl').read_text(encoding='utf8').splitlines()]
    for r in labels:
        r.update(verdict='PARTIAL' if r['case_id']=='a' else 'NOT_VERIFIABLE',quote='Controlled test text.' if r['case_id']=='a' else None,
                 reason='Test data, not a real judgement.',evidence_ids=['K1'],reviewer='test',reviewer_role='SOFTWARE_FIXTURE',reviewer_model=None)
    return benchmark,labels


def test_missing_provider_not_zero_and_every_criterion_has_full_denominator(tmp_path):
    benchmark,labels=fixture(tmp_path);review=tmp_path/'review.jsonl';jsonl(review,labels)
    result=score(tmp_path/'scored',benchmark,review)
    assert len(result['metrics'])==len(CRITERIA)
    assert all(r['total_slots']==2 and r['judged']==1 and r['missing_or_unverifiable']==1 and r['mean_score']==1 for r in result['metrics'])


@pytest.mark.parametrize('change',['missing_case','changed_packet','not_a_quote','missing_provider_pass'])
def test_invalid_reviews_cannot_be_scored(tmp_path,change):
    benchmark,labels=fixture(tmp_path)
    if change=='missing_case':labels.pop()
    elif change=='changed_packet':labels[0]['packet_sha256']='other'
    elif change=='not_a_quote':labels[0]['quote']='An invented observation.'
    else:next(r for r in labels if r['case_id']=='b')['verdict']='PASS'
    review=tmp_path/'review.jsonl';jsonl(review,labels)
    with pytest.raises(ValueError):score(tmp_path/'scored',benchmark,review)


def test_equal_case_ids_do_not_bind_a_different_provider_payload(tmp_path):
    requests=tmp_path/'requests';requests.mkdir();execution=tmp_path/'execution';execution.mkdir()
    jsonl(requests/'requests.jsonl',[dict(case_id='same',question='When?',status='READY',binding_sha256='PAYLOAD_A',
        prepared=dict(source_only_unchanged=False),plan={})]);seal(requests,[])
    jsonl(execution/'answers.jsonl',[dict(case_id='same',question='When?',status='PROVIDER_FAILED',binding_sha256='PAYLOAD_B')]);seal(execution,[])
    with pytest.raises(ValueError,match='frozen payload'):freeze(tmp_path/'benchmark',requests,execution)
