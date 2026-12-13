"""Stage/resource/identity software fixtures; no fit or real forecast evaluation."""
import copy
import json
import numpy as np
import pytest
from training.weather_ai_probabilistic import surface_extension as q
from training.weather_ai_probabilistic import surface_extension_worker as w


@pytest.mark.parametrize('identity',['../outside','a..b','C:/run','a/b','','x'*102])
def test_run_identity_rejects_unsafe(identity):
    with pytest.raises(ValueError):w.run_id(identity)


def test_fixed_fixture_cases_first_last_not_error_selected():
    ids=w.fixture_case_ids(304)
    np.testing.assert_array_equal(ids,[0,17,18,1079,303*1080,303*1080+17,304*1080-18,304*1080-1])
    assert len(np.unique(ids))==8
    with pytest.raises(ValueError):w.fixture_case_ids(1)


def test_resource_budget_counts_remaining_and_export_copy(tmp_path):
    cfg=q.protocol();cfg['planned_output_bytes']=1000
    (tmp_path/'already_committed.bin').write_bytes(bytes(100))
    result=w.resource_status(cfg,tmp_path,ram=10*2**30,free=10*2**30)
    assert result['used_output_bytes']==100 and result['proposed_remaining_output_bytes']==900
    assert result['required_disk_bytes']==100+2*900+2*2**30
    assert result['sufficient'] and result['actual_peak'] is None
    low=w.resource_status(cfg,tmp_path,ram=3*2**30,free=result['required_disk_bytes']-1)
    assert not low['sufficient'] and low['scope_reduced'] is False


@pytest.mark.parametrize('stage',w.STAGES)
def test_all_worker_entries_fail_before_local_input_access(tmp_path,monkeypatch,stage):
    monkeypatch.delenv('KAGGLE_KERNEL_RUN_TYPE',raising=False)
    with pytest.raises(RuntimeError,match='Kaggle-only'):w.worker(tmp_path,'software_fixture',stage)
    assert not list(tmp_path.iterdir())


def test_core_only_input_does_not_gain_execution_approval(tmp_path,monkeypatch):
    monkeypatch.setattr(w.e,'require_kaggle',lambda *a:None)
    monkeypatch.setattr(w.q,'verify_input',lambda *a:q.protocol())
    for name in ['extension_manifest.json','extension_config.json']:(tmp_path/name).write_text('{}')
    out=tmp_path/'runs/test';out.mkdir(parents=True)
    with pytest.raises(ValueError,match='Core-only'):w.preflight(tmp_path,out)
    assert not (out/'preflight.json').exists()


def test_lock_survives_other_worker_and_is_released_after_failure(tmp_path,monkeypatch):
    monkeypatch.setattr(w.e,'require_kaggle',lambda *a:None)
    lock=tmp_path/'.software_fixture.worker.lock';lock.write_text('fixture-existing-process')
    with pytest.raises(FileExistsError):w.worker(tmp_path,'software_fixture','preflight')
    assert lock.read_text()=='fixture-existing-process'
    lock.unlink()
    def fail(*a,**kw):raise ValueError('software failure before any fit')
    monkeypatch.setattr(w,'_worker_locked',fail)
    with pytest.raises(ValueError,match='software failure'):w.worker(tmp_path,'software_fixture','preflight')
    assert not lock.exists()
