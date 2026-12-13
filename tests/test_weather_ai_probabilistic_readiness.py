"""Synthetic math/chronology/support and tiny causal feature fixtures; no fit."""
import numpy as np
import pandas as pd
import pytest
from scipy.integrate import quad

from pipelines.weather.probabilistic_readiness import (
    EVENTS, event_mask, features, feature_names, hour, label_support,
    planned_roles, role_boundary, support_eligible, validate_windows,
    zie_cdf, zie_crps, zie_quantile,
)


@pytest.mark.parametrize('pi,mu,y', [(0.,1.,0.),(0.,3.,4.),(.1,.2,.05),(.4,2.,0.),(.4,2.,.1),(.7,3.,9.),(1.,2.,0.),(1.,2.,4.)])
def test_full_cdf_crps_quadrature(pi, mu, y):
    lower = quad(lambda x: float(zie_cdf(x,pi,mu))**2, 0, y, epsabs=1e-10)[0]
    upper = quad(lambda x: (1-float(zie_cdf(x,pi,mu)))**2, y, np.inf, epsabs=1e-10)[0]
    assert zie_crps(y,pi,mu) == pytest.approx(lower+upper, abs=1e-9)
    assert zie_crps(y,pi,mu) >= -1e-12


@pytest.mark.parametrize('pi', [0.,.01,.2,.9,1.])
def test_atom_and_ordered_quantiles(pi):
    assert float(zie_cdf(-1,pi,2)) == 0
    assert float(zie_cdf(0,pi,2)) == pytest.approx(1-pi)
    assert float(zie_cdf(1000,pi,2)) == 1
    q = [zie_quantile(a,pi,2) for a in [.1,.5,.9,.95]]
    assert np.all(np.diff(q) >= 0)
    for a,v in zip([.1,.5,.9,.95],q):
        assert float(zie_cdf(v,pi,2)) >= a-1e-12
        if v>0:
            assert float(zie_cdf(v,pi,2)) == pytest.approx(a)


@pytest.mark.parametrize('pi,mu', [(-.1,1),(1.1,1),(.5,0),(.5,-1),(np.nan,1),(.5,np.inf)])
def test_cdf_invalid(pi, mu):
    with pytest.raises(ValueError):
        zie_crps(1,pi,mu)


def test_threshold_zero_atom_trace_partition():
    y=np.array([0,.00001,.09999,.1,1,5,10]).reshape(1,7,1)
    rows=label_support(y,np.array([0]),np.arange(1,8)[None,:]*6)
    counts={r['event']:r['positive_cases'] for r in rows}
    assert counts == dict(exact_zero=1, trace=2,gt0=6,**{'ge0.1':4,'ge1':3,'ge5':2,'ge10':1})
    assert counts['gt0'] != counts['ge0.1']


def test_day_counts_do_not_count_grid_lead_as_storms():
    y=np.ones((4,60,18))*10
    origin=np.array([0,6,12,18])
    valid=origin[:,None]+np.arange(1,61)*6
    row=label_support(y,origin,valid)[-1]
    assert row['positive_cases']==4320
    assert row['positive_origin_days']==1
    assert row['positive_valid_days']==16
    assert row['negative_origin_days']==0


def test_support_guards_need_days_and_classes():
    row=dict(positive_cases=10000,negative_cases=10000,positive_origin_days=1,negative_origin_days=50)
    rules=dict(positive_cases=100,negative_cases=100,positive_origin_days=30,negative_origin_days=30)
    assert not support_eligible(row,rules)
    row['positive_origin_days']=30
    assert support_eligible(row,rules)


def test_exact_purge_requires_strict_label_disjoint():
    assert not role_boundary(0,360)['disjoint']
    assert role_boundary(0,366)['disjoint']
    assert role_boundary(0,366)['label_gap_hours']==6


def test_fold_role_selection_history_overlap_allowed():
    h=np.arange(hour('2017-01-01'),hour('2021-01-01'),6,dtype=np.int64)
    f=pd.DataFrame(dict(origin_hour=h,origin_index=np.arange(len(h))))
    roles=planned_roles(2020,f)
    assert roles['base_fit'].origin_hour.max()<hour('2019-01-01')
    assert roles['base_tune'].origin_hour.min()==hour('2019-01-16')
    assert roles['outer_evaluation'].origin_hour.min()==hour('2020-01-16')
    assert max(roles['policy_selection'].origin_hour)+360<min(roles['outer_evaluation'].origin_hour)


def test_mask_gaps_identity_and_complete_window():
    h=np.arange(100,dtype=np.int64)*6
    s=np.ones((100,7,6,3));q=np.zeros_like(s,dtype=np.uint8)
    f=pd.DataFrame(dict(origin_hour=[180],origin_index=[30]))
    assert validate_windows(s,h,q,f)==1
    for defect in ['gap','nan','qc']:
        hh=h.copy(); ss=s.copy();qq=q.copy()
        if defect=='gap':hh[35]+=1
        if defect=='nan':ss[60,4,0,0]=np.nan
        if defect=='qc':qq[60,4,0,0]=2
        with pytest.raises(ValueError):validate_windows(ss,hh,qq,f)


@pytest.mark.parametrize('L,names',[(4,68),(28,236)])
def test_future_values_cannot_enter_feature_adapter(L,names):
    h=np.arange(hour('2019-01-01'),hour('2019-02-01'),6,dtype=np.int64)
    # Synthetic values only software fixtures; never reported as weather results.
    s=np.arange(len(h)*7*6*3,dtype=float).reshape(len(h),7,6,3)/100
    oi=np.array([30,30]);lead=np.array([1,60]);grid=np.array([0,17])
    x=features(s.reshape(len(s),7,18),h,oi,lead,grid,L)
    changed=s.copy();changed[31:]=-999999
    xx=features(changed.reshape(len(s),7,18),h,oi,lead,grid,L)
    assert x.shape==(2,names)
    assert len(feature_names(L))==names
    np.testing.assert_array_equal(x,xx)


def test_full_empirical_cdf_formula_including_zero_atom():
    x=np.array([0.,0.,1.,3.]);y=2.
    direct=np.abs(x-y).mean()-.5*np.abs(x[:,None]-x[None,:]).mean()
    formula=np.abs(x-y).mean()-np.sum((2*np.arange(1,len(x)+1)-len(x)-1)*np.sort(x))/len(x)**2
    assert formula==pytest.approx(direct)


def test_zero_inflated_probability_semantics():
    pi,mu=.4,2
    assert pi != pytest.approx(pi*np.exp(-.1/mu))
    assert float(zie_cdf(.1,pi,mu))-float(zie_cdf(0,pi,mu))==pytest.approx(pi*(1-np.exp(-.1/mu)))
