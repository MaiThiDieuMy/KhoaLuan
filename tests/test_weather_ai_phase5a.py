"""Synthetic readiness fixtures: no real forecast fitting, scoring or downloads."""
from pathlib import Path

import numpy as np
import pytest

from pipelines.weather import correction_readiness as r


@pytest.mark.parametrize('phase',['phase2','phase2b','phase2c','phase3'])
def test_diagnostics_never_oof(phase):
    label, status, reason = r.classification(phase,'train_diagnostic')
    assert 'NOT_OOF' in label and status=='NOT_AVAILABLE' and reason


def test_validation_exposure_is_not_erased_by_chronological_split():
    label, status, _ = r.classification('phase3','validation')
    assert 'OUT_OF_SAMPLE_SELECTION_EXPOSED' in label and status=='NOT_AVAILABLE'
    assert not r.role_eligible(True,True,False,1,2)


def test_test_never_training():
    assert not r.role_eligible(True,False,True,1,2)
    assert 'ALREADY_REVIEWED' in r.classification('phase2','test')[0]


def test_clean_oof_and_purge_required():
    assert r.role_eligible(True,False,False,1,2)
    assert not r.role_eligible(False,False,False,1,2)
    assert not r.role_eligible(True,False,False,2,2)


def test_processed_gold_never_substitutes_raw():
    columns={'run_time_utc','valid_time_utc','lead_time_hours','latitude','longitude','target','era5_value','tigge_value'}
    assert r.raw_schema_status(columns)[0]=='NOT_AVAILABLE'
    assert r.raw_schema_status(columns|{'source_deaccumulated_raw_value'})[0]=='VERIFIED'


def test_scalar_output_units_are_explicit():
    contract={'ssr_unit':'J m-2/6h','rain_amount_unit':'mm/6h'}
    assert r.task_contract('phase2b','predictions','S2',(18,),contract)[1:] == ('ssr','J m-2/6h')
    assert r.task_contract('phase2b','predictions','R2',(18,),contract)[1:] == ('tp','mm/6h')
    with pytest.raises(ValueError):r.task_contract('phase2b','predictions','unknown',(18,),contract)


def test_label_purge_actual_endpoints():
    r.require_disjoint_labels([0],[360])
    with pytest.raises(ValueError):r.require_disjoint_labels([0],[354])
    with pytest.raises(ValueError):r.require_disjoint_labels([],[360])


def test_fold_indices_all_train_prefix_no_test():
    hours=np.arange(r.hour('2018-01-01'),r.hour('2024-01-01'),6)
    rows,indices=r.proposed_folds(hours,[2020,2021,2022,2023])
    assert len(rows)==16
    for year in [2020,2021,2022,2023]:
        outer=[x['origin_hour'] for x in indices if x['fold']==f'OOF_{year}' and x['role']=='outer_predict']
        fit=[x['origin_hour'] for x in indices if x['fold']==f'OOF_{year}' and x['role']=='outer_refit']
        assert min(outer)>max(fit)+354
        assert max(outer)<r.hour('2024-01-01')


def test_posttest_windows_no_cross_gap_or_bad_qc():
    times=np.arange(r.hour('2026-06-30'),r.hour('2026-07-05'),6)
    good=np.ones(len(times),bool)
    full=r.post_test_support(times,good,r.hour('2026-06-30'),L=2,H=2)
    good[9]=False
    masked=r.post_test_support(times,good,r.hour('2026-06-30'),L=2,H=2)
    assert len(masked)<len(full)
    assert all(x['origin_hour']!=int(times[9]) for x in masked)


@pytest.mark.parametrize('bad',['../x','x/y','x\\y','','C:bad'])
def test_safe_new_output_ids(bad):
    with pytest.raises(ValueError):r.safe_output(Path('.'),bad)


def test_local_render_rejected_before_output(tmp_path):
    # Locally no /kaggle/working. Monkeypatch makes test portable to Kaggle too.
    from unittest.mock import patch
    with patch.object(Path,'is_dir',return_value=False):
        with pytest.raises(RuntimeError):r.render_audit(tmp_path,tmp_path/'new')
    assert not (tmp_path/'new').exists()
