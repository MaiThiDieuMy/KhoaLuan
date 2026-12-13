"""Engineering regression only: no local forecasting/correction fitting."""
from pathlib import Path
import json
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pipelines.weather import oof_acceptance as a
from weather_ai.phase5a1 import pipeline as p


@pytest.mark.parametrize('dtype',['int8','int16','int32','int64','uint8','uint16','uint32','uint64','Int32','UInt64'])
def test_integer_widths_signed_unsigned_lossless(dtype):
    # int32/int64 simulate the Windows NumPy1/Linux/Kaggle storage divergence;
    # this does not claim these tests were executed on a native Linux machine.
    s=pd.Series([6,12,60],dtype=dtype,index=[7,8,9],name='lead_hours')
    r=a.integer_identity(s,'int64',6,360,6)
    assert r.dtype==np.dtype('int64') and r.tolist()==[6,12,60]
    assert r.index.equals(s.index) and r.name==s.name


@pytest.mark.parametrize('values,dtype',[
    ([6,None],'Int64'),([6.,12.],'float64'),([6.,np.nan],'float64'),
    ([True,False],'bool'),(['6','12'],'object'),([6.5,12.],'float64')])
def test_no_null_float_bool_or_string_integer_identity(values,dtype):
    with pytest.raises(ValueError):a.integer_identity(pd.Series(values,dtype=dtype),'int64',6,360,6)


@pytest.mark.parametrize('value',[0,5,7,361,-6])
def test_lead_domain_step_fail_closed(value):
    with pytest.raises(ValueError):a.integer_identity(pd.Series([value],dtype='int64'),'int64',6,360,6)


def test_large_identity_never_rounds_via_float():
    value=2**53+1
    assert int(a.integer_identity(pd.Series([value],dtype='int64')).iloc[0])==value
    with pytest.raises(ValueError):a.integer_identity(pd.Series([2**63],dtype='uint64'),'int64')
    with pytest.raises(ValueError):a.integer_identity(pd.Series([-1],dtype='int64'),'uint64')
    with pytest.raises(ValueError):a.integer_identity(pd.Series([256],dtype='uint16'),'uint8')
    assert a.integer_identity(pd.Series([2**64-1],dtype='uint64'),'uint64').iloc[0]==2**64-1


@pytest.mark.parametrize('dtype',['int32','int64','uint64'])
def test_empty_identity_keeps_integer_contract(dtype):
    assert a.integer_identity(pd.Series([],dtype=dtype)).dtype==np.dtype('int64')


def test_reader_closes_on_success_and_exception(tmp_path):
    file=tmp_path/'fixture.parquet'
    pq.write_table(pa.table({'lead_hours':pa.array([6],type=pa.int64())}),file)
    with a.open_parquet(file) as reader:assert reader.metadata.num_rows==1
    with pytest.raises(RuntimeError):
        with a.open_parquet(file) as reader:raise RuntimeError('synthetic decode failure')
    # Rename/unlink exercises real Windows handle semantics, not just a mock.
    renamed=file.with_name('closed.parquet');file.replace(renamed);renamed.unlink()
    assert not file.exists() and not renamed.exists()


def test_ast_guard_does_not_allow_training_or_feature_change():
    old='def fit():\n return 1\ndef verify():\n return 2\n'
    a.ast_unchanged(old,old.replace('return 2','return 3'),['verify'])
    with pytest.raises(ValueError):a.ast_unchanged(old,old.replace('return 1','return 999'),['verify'])


def test_meta_labels_cross_year_are_purged():
    def hour(s):return int(pd.Timestamp(s,tz='UTC').value//3_600_000_000_000)
    frame=pd.DataFrame([dict(fold=f'OOF_{y}',role='outer_predict',origin_hour=hour(f'{y}-01-16')) for y in range(2020,2024)])
    assert len(a.meta_roles(frame)['fit'])==2
    frame.loc[frame.fold=='OOF_2021','origin_hour']=hour('2022-01-02')
    with pytest.raises(ValueError):a.meta_roles(frame)


def test_m2_distinct_origins_days_not_grid_lead_rows():
    h=np.arange(100*4,dtype=np.int64)*6
    result=a.m2_support(h)
    assert (result.distinct_origins<=len(h)).all()
    assert (result.origin_days<=100).all()
    small=a.m2_support(np.arange(20)*6)
    assert not small.eligible.any() and small.fallback.str.contains('target\\+lead\\+hour').all()


@pytest.mark.parametrize('cleanup_failure',[False,True])
def test_official_receipt_committed_only_after_cleanup(tmp_path,cleanup_failure):
    archive=tmp_path/'input.zip';archive.write_bytes(b'synthetic transport')
    side=tmp_path/'checksum.json';side.write_text(json.dumps(dict(sha256=a.sha(archive),bytes=archive.stat().st_size)))
    def extract(unused,out):
        p.b.write(Path(out)/'run_identity.json',dict(run_id='synthetic_run'))
        p.b.write(Path(out)/'experiment_manifest.json',dict(status='synthetic'))
    original=p.tempfile.TemporaryDirectory
    class FailingCleanup:
        def __init__(self,*args,**kwargs):self.inner=original(*args,**kwargs)
        def __enter__(self):return self.inner.__enter__()
        def __exit__(self,*exc):
            self.inner.__exit__(*exc)
            raise OSError('synthetic cleanup failure; no receipt allowed')
    with patch.object(p.b,'extract_safe',extract),patch.object(p,'validate_result',return_value=dict(status='STRUCTURAL_SYNTHETIC_PASS')),patch.object(p,'protected',return_value={}),patch.object(a,'validator_hashes',return_value={}):
        if cleanup_failure:
            with patch.object(p.tempfile,'TemporaryDirectory',FailingCleanup),pytest.raises(OSError):
                p.import_result(tmp_path,archive,side)
        else:
            result=p.import_result(tmp_path,archive,side)
            assert result['temporary_cleanup']=='PASS'
    target=p.output(tmp_path,'synthetic_run')
    assert (target/'import_receipt.json').exists()==(not cleanup_failure)


def test_exact_comparison_still_rejects_changed_lead_after_normalization():
    expected=a.integer_identity(pd.Series([6,12],dtype='int32'),'int64',6,360,6)
    actual=a.integer_identity(pd.Series([6,18],dtype='uint64'),'int64',6,360,6)
    assert not actual.equals(expected)
