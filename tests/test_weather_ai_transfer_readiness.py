"""Small contract/leakage fixtures, no scientific fitting or forecast scoring."""
import numpy as np
import pandas as pd
import pytest

from pipelines.weather import transfer_readiness as r


def test_origin_identity_platform_width():
    assert r.origin_identity(np.array([473712,473718],np.int32))==r.origin_identity(np.array([473712,473718],np.int64))


@pytest.mark.parametrize('bad',[np.array([6.,12.]),np.array([12,6]),np.array([6,6]),np.array([5,12]),np.array([],dtype=int),np.array([2**64-4],np.uint64)])
def test_origin_identity_invalid(bad):
    with pytest.raises(ValueError):r.origin_identity(bad)


def test_purge_uses_actual_label_end():
    assert not r.role_boundary(1000,1360)['disjoint']
    assert r.role_boundary(1000,1366)['disjoint']
    assert r.role_boundary(1000,1366)['label_gap_hours']==6


def test_probability_and_quantile_orders_differ():
    p=np.broadcast_to([.8,.4,.2,.1],(2,60,18,4)).copy()
    assert r.array_qc(p,'probability')['crossing_cases']==0
    assert r.array_qc(p,'quantile')['crossing_cases']==2160
    p[0,0,0]=[1.1,.3,.4,np.nan]
    qc=r.array_qc(p,'probability');assert qc['nonfinite']==1 and qc['above_one']==1 and qc['crossing_cases']==1


def test_quantile_zero_atom_not_error():
    q=np.broadcast_to([0,0,2,7.],(1,60,18,4))
    qc=r.array_qc(q,'quantile');assert qc['crossing_cases']==0 and qc['zero_values']==2160


def fixture():
    hours=np.arange(1000002,1000002+6*90,6,dtype=np.int64)
    states=np.arange(90*7*18,dtype=float).reshape(90,7,18)
    frame=pd.DataFrame(dict(origin_hour=[hours[40],hours[40]],lead_step=[1,60],grid=[0,17]))
    return states,hours,frame


def adapt(states,hours,frame,**changes):
    kwargs=dict(channels=r.correction.CHANNELS,units=r.correction.UNITS,lat=r.correction.LAT,lon=r.correction.LON);kwargs.update(changes)
    return r.feature_adapter(states,hours,frame,[2.,3.],**kwargs)


def test_transfer_features_ignore_future_observations():
    s,h,f=fixture();x=adapt(s,h,f);s[41:]=999999
    np.testing.assert_array_equal(x,adapt(s,h,f));assert x.shape==(2,237)
    np.testing.assert_array_equal(x[:,0],[2,3])


def test_feature_contract_rejects_leakage_column():
    s,h,f=fixture();f['era5_future']=7
    with pytest.raises(ValueError):adapt(s,h,f)


def test_feature_contract_rejects_gap_and_units():
    s,h,f=fixture();h[39]-=1
    with pytest.raises(ValueError):adapt(s,h,f)
    s,h,f=fixture();u=list(r.correction.UNITS);u[4]='m'
    with pytest.raises(ValueError):adapt(s,h,f,units=u)
    with pytest.raises(ValueError):adapt(s,h,f,lat=r.correction.LAT[::-1])


def test_tree_feature_schema_read_only(tmp_path):
    p=tmp_path/'model.txt';p.write_text('tree\nfeature_names=a b c\n')
    assert r.tree_features(p)==['a','b','c']
