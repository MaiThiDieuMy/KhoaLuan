"""Synthetic component/diagnostic contracts, not weather skill tests."""
import ast
from pathlib import Path
import numpy as np
import pytest
from scipy.integrate import quad
from scipy.optimize import brentq
from pipelines.weather import probabilistic_failure_analysis as a


def brute(wet,valid,gap,spatial):
    points=[tuple(p) for p in np.argwhere(wet)]
    if spatial=='domain':points=[(int(t),0,0) for t in np.flatnonzero(wet.any(axis=(1,2)))]
    parent=list(range(len(points)))
    def find(i):
        while parent[i]!=i:i=parent[i]
        return i
    for i,(t,r,c) in enumerate(points):
        for j,(s,u,v) in enumerate(points[:i]):
            distance=abs(r-u)+abs(c-v) if spatial=='rook' else max(abs(r-u),abs(c-v))
            if abs(t-s)*6<=gap and distance<=1 and valid[min(t,s):max(t,s)+1].all():parent[find(i)]=find(j)
    return len({find(i) for i in range(len(points))})


@pytest.mark.parametrize('gap',[6,12,24])
@pytest.mark.parametrize('spatial',['rook','queen','domain'])
def test_episode_matches_independent_graph(gap,spatial):
    rng=np.random.default_rng(61);wet=rng.uniform(size=(9,6,3))<.16;valid=np.ones(9,bool);valid[4]=False;wet[4]=False
    assert a.episode_counts(wet,valid,gap,spatial)['episodes']==brute(wet,valid,gap,spatial)


def test_episode_gap_sensitivity_and_missing_never_bridged():
    wet=np.zeros((5,6,3),bool);wet[0,0,0]=wet[2,0,0]=wet[4,0,0]=True;valid=np.ones(5,bool)
    assert a.episode_counts(wet,valid,6,'rook')['episodes']==3
    assert a.episode_counts(wet,valid,12,'rook')['episodes']==1
    valid[1]=False
    assert a.episode_counts(wet,valid,24,'rook')['episodes']==2


def test_spatial_sensitivity_and_empty_not_missing():
    wet=np.zeros((1,6,3),bool);wet[0,0,0]=wet[0,1,1]=True
    assert a.episode_counts(wet,[True],6,'rook')['episodes']==2
    assert a.episode_counts(wet,[True],6,'queen')['episodes']==1
    assert a.episode_counts(wet,[True],6,'domain')['episodes']==1
    assert a.episode_counts(np.zeros_like(wet),[True],6,'rook')['max_episode_span_hours'] is None


def test_sample_positions_deterministic_not_label_selected():
    np.testing.assert_array_equal(a.sample_positions(1400,8),a.sample_positions(1400,8))
    x=a.sample_positions(1400,8);assert len(x)==8 and x[0]==0 and x[-1]==1399 and np.all(np.diff(x)>0)
    assert a.sample_positions(2,8).tolist()==[0,1]


def test_score_ties_separation_and_missing_class():
    d=a.score_diagnostics([.5,.5,.5,.5],[True,False,True,False]);assert d['constant'] and d['largest_tie_fraction']==1
    assert a.score_diagnostics([.1,.2,.8,.9],[0,0,1,1])['separated']
    assert a.score_diagnostics([.1,.2],[0,0])['positive_min'] is None
    with pytest.raises(ValueError):a.score_diagnostics([np.nan],[True])


def test_zero_trace_positive_contract_and_conditional_variance():
    d=a.moments([0,.001,.1,1,5,10]);assert d['N']==6 and d['zero_cases']==1 and d['trace_cases']==1 and d['positive_cases']==5
    assert d['positive_mean']==pytest.approx(np.mean([.001,.1,1,5,10]))
    assert a.moments([0,0])['positive_mean'] is None


def test_no_scientific_execution_calls_in_audit():
    source=Path(a.__file__).read_text(encoding='utf-8');tree=ast.parse(source)
    forbidden={'train','fit','fit_transform','selected_predict','train_trials','generate_raw','select_calibration','select_policy','metrics','bootstrap','render','worker','prepare'}
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute):assert node.func.attr not in forbidden


@pytest.mark.parametrize('pi,w,m1,m2,y',[(0,.3,1,2,3),(1,.5,1,4,0),(.8,.2,1e-8,2e-8,1e-8),(.4,.8,1e8,2e8,1e8),(.8,0,1,3,2),(.8,1,1,3,2),(.3,.5,2,2,4)])
def test_proposed_mixture_math_quadrature_only(pi,w,m1,m2,y):
    scale=max(m1,m2,y,1e-20);z=y/scale
    cdf=lambda t:float(a.mixture_math(pi,w,m1/scale,m2/scale,x=t))
    expected=scale*(quad(lambda t:cdf(t)**2,0,z)[0]+quad(lambda t:(1-cdf(t))**2,z,np.inf)[0])
    assert a.mixture_math(pi,w,m1,m2,y=y)==pytest.approx(expected,rel=1e-7,abs=1e-10*scale)
    assert a.mixture_math(pi,w,m1,m2,x=0)==pytest.approx(1-pi)
    assert a.mixture_math(pi,w,m1,m2,x=-1)==0
    assert a.mixture_math(pi,w,m1,m2,x=max(m1,m2)*100)==pytest.approx(1)


def test_proposed_mixture_invalid_not_a_fitter():
    with pytest.raises(ValueError):a.mixture_math(.5,.5,2,1,y=0)
    with pytest.raises(ValueError):a.mixture_math(.5,1.1,1,2,y=0)


@pytest.mark.parametrize('pi,w,m1,m2',[(.7,.8,.1,10),(1,.2,1,4),(.05,.5,1e-8,1e-6)])
def test_proposed_mixture_quantile_cdf_inversion(pi,w,m1,m2):
    for alpha in [.1,.5,.9]:
        q=0 if alpha<=1-pi else brentq(lambda x:float(a.mixture_math(pi,w,m1,m2,x=x))-alpha,0,100*m2,xtol=1e-15)
        assert float(a.mixture_math(pi,w,m1,m2,x=q))>=alpha-1e-8
        if q>0:assert float(a.mixture_math(pi,w,m1,m2,x=q))==pytest.approx(alpha,abs=1e-8)
