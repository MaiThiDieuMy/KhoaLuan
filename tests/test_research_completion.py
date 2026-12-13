"""Protect audit provenance and unavailable-label semantics, not production logic."""
import json

import pandas as pd
import pytest

from pipelines.research_completion import audit, blind_annotation_row, coverage_status, exact_span, freeze, pk_check, sha, table, verify, write


def test_span_checks_raw_bytes_and_bounds():
    source = {'raw_text': 'Trồng cải xanh. Nhiệt độ 20 °C.'}
    evidence = dict(span_start=6, span_end=14, quote_raw='cải xanh')
    assert exact_span(evidence, source)
    assert not exact_span({**evidence, 'quote_raw': 'cai xanh'}, source)
    assert not exact_span({**evidence, 'span_start': -1}, source)
    assert not exact_span({**evidence, 'span_end': 100}, source)
    assert not exact_span({**evidence, 'span_start': None}, source)


def test_primary_key_does_not_hide_nulls_or_duplicates():
    result = pk_check(pd.DataFrame({'id': ['a', 'b', 'b', None]}), 'id')
    assert result == dict(rows=4, missing=1, duplicates=1)


def test_freeze_accepts_cli_relative_paths(tmp_path, monkeypatch):
    source = tmp_path / 'source.json'
    source.write_text('{}')
    monkeypatch.chdir(tmp_path)
    from pathlib import Path
    assert freeze(tmp_path, [Path('source.json')]) == {'source.json': sha(source)}


def test_blank_metrics_stay_blank_and_files_immutable(tmp_path):
    target = tmp_path / 'metrics.csv'
    table(target, [dict(metric='Precision@5', value=None, status='BLOCKED')])
    assert 'Precision@5,,BLOCKED' in target.read_text(encoding='utf-8-sig')
    with pytest.raises(FileExistsError):
        table(target, [dict(value=0)])
    with pytest.raises(FileExistsError):
        audit(tmp_path)


def test_verify_detects_changed_inputs_and_corrupt_output(tmp_path):
    root = tmp_path / 'repo'
    out = root / 'output'
    out.mkdir(parents=True)
    source = root / 'input.txt'
    source.write_text('real input')
    saved = out / 'result.csv'
    saved.write_text('real result')
    write(out / 'artifact_manifest.json', dict(inputs={'input.txt': sha(source)}, files={'result.csv': sha(saved)}))
    assert verify(out, root)['verified']
    source.write_text('changed input')
    saved.write_text('fabricated result')
    result = verify(out, root)
    assert not result['verified']
    assert result['changed_inputs'] == ['input.txt']
    assert result['corrupt_outputs'] == ['result.csv']


def test_json_rejects_nonfinite_metrics(tmp_path):
    with pytest.raises(ValueError):
        write(tmp_path / 'invalid.json', {'metric': float('nan')})


def test_historical_verification_requires_sealed_identical_code_not_changed_data(tmp_path):
    root = tmp_path/'repo'; out = root/'output'; (out/'sources').mkdir(parents=True)
    code = root/'worker.py'; code.write_text('original code')
    data = root/'data.csv'; data.write_text('original data')
    archived = out/'sources/executed_worker.py'; archived.write_bytes(code.read_bytes())
    write(out/'artifact_manifest.json', dict(inputs={'worker.py': sha(code), 'data.csv': sha(data)},
        files={'sources/executed_worker.py': sha(archived)}))
    code.write_text('new implementation')
    assert not verify(out, root)['verified']
    result = verify(out, root, archived_code=True)
    assert result['verified']
    assert not result['current_workspace_matches_run']
    assert result['archived_code_matches'] == {'worker.py': 'sources/executed_worker.py'}
    data.write_text('new data')
    assert not verify(out, root, archived_code=True)['verified']
    data.write_text('original data'); archived.write_text('tampered code')
    assert not verify(out, root, archived_code=True)['verified']


def test_checkpoint_does_not_accept_six_or_duplicate_objective_phases(tmp_path):
    from pipelines.research_completion import phase_checkpoint
    config=tmp_path/'config.json';write(config,dict(phases=[dict(phase=i) for i in [1,2,3,4,5,6,6]]))
    with pytest.raises(ValueError,match='Seven unique objective phases'):
        phase_checkpoint(config,tmp_path/'output')
    assert not (tmp_path/'output').exists()


@pytest.mark.parametrize('row,expected', [
    ({'review_status': 'SOURCE_FULL_CONTEXT_REVIEWED_NOT_LOCAL_APPROVAL', 'runtime_eligible': True}, 'REFERENCE_ONLY'),
    ({'production_system': 'hydroponicDWC', 'review_status': 'PUBLISHED'}, 'SCOPE_MISMATCH'),
    ({'production_system': 'upland', 'review_status': 'REVIEW_REQUIRED'}, 'REVIEW_REQUIRED'),
    ({'conflict_note': 'Conflicting units', 'review_status': 'APPROVED'}, 'CONFLICTING'),
])
def test_technical_approval_never_becomes_local_applicability(row, expected):
    assert coverage_status(row) == expected


def test_blind_annotation_hides_rank_method_and_approval_hints():
    candidate = dict(mode='reference', fact_id='f', source_version_id='v', evidence_id='e',
        statement='Original statement', source_title='Original source', source_url='https://example.test',
        locator='Page 2', rank=1, method='E5', score=.99, review_status='PUBLISHED')
    question = dict(qid='q', family_id='family', question='Question', crop_id='cai_xanh', age_days=7, age_basis='DAS')
    result = blind_annotation_row(candidate, question, {('evidence', 'e'): 'canonical-e'})
    assert result['canonical_evidence_id'] == 'canonical-e'
    assert result['human_verified_label'] is None
    assert result['relevance_grade'] is None
    assert result['age_basis'] == 'DAS'
    assert not {'rank', 'method', 'score', 'review_status'} & result.keys()
def test_runtime_data_counts_require_real_scan_schema_not_historical_docker_state():
    from pipelines.research_completion import serving_probe_counts
    import pytest
    assert serving_probe_counts({'status':'VERIFIED_DOCKER_STATE_ONLY','sql_facts':309})=={}
    probe=dict(schema='live_research_runtime_probe_v1',status='VERIFIED_SQL_REPEATABLE_READ_AND_QDRANT_SCAN',
        observed_at_utc='2026-12-02T05:26:00Z',sql_snapshot_id='snapshot',sql_table_counts={'agro_facts':309},
        sql_declared_published_facts=14,qdrant={'actual_points':2,'actual_named_vectors':4,'vector_names':{'raw':2,'contextual':2}})
    assert serving_probe_counts(probe)['sql_facts']==309
    probe['qdrant']['actual_named_vectors']=6
    with pytest.raises(ValueError,match='actual vector presence'):
        serving_probe_counts(probe)
