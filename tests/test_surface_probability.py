"""Interface fixtures only, not probabilistic skill/calibration evidence."""
import numpy as np
import pytest
from datetime import datetime,timezone,timedelta
from pipelines.weather import surface_probability as p
from pipelines.weather import surface_forecast as f


def cube():
    t=datetime(2026,1,1,tzinfo=timezone.utc);x=np.ones(f.SHAPE);x[:,0]=290;x[:,1]=280;x[:,6]=-10
    return f.ForecastCube.create(run_id='software_fixture',issue_time=t,produced_at=t+timedelta(hours=1),available_at=None,
        mode='retrospective',values=x,provenance=f.Provenance('ERA5_AI','fixture','fixture',{'fixture':'a'*64},initial_state_source='ERA5_final',independent_ai=True))


def meta():return p.Calibration('identity','calibration_fit','software_fixture','a'*64,'b'*64,status='EXPERIMENTAL')


def create(**kw):
    return p.ProbabilityForecast.create(point=cube(),model_version='software_fixture',raw_prediction_sha256='a'*64,**kw)


def test_all_missing_is_unavailable_not_fabricated_probability():
    x=create();summary=x.summary()
    assert not summary['complete_all_seven_target_quantiles']
    assert set(summary['quantile_target_cells_available'].values())=={0}
    assert summary['rain_occurrence_cells']==0 and not summary['warning_approval']


def test_complete_quantile_probability_interface():
    q=np.repeat(cube().values[...,None],3,-1);q[...,0]-=.1;q[...,2]+=.1
    rain=np.full((60,6,3),.8);prob=np.broadcast_to([.7,.5,.3,.1],(60,6,3,4))
    calibrators={f'quantile:{t}':meta() for t in p.TARGETS}
    calibrators.update({k:meta() for k in ['rain_occurrence_gt0','rain_exceedance','rain_positive_mean']})
    x=create(quantiles=q,rain_occurrence=rain,rain_exceedance=prob,conditional_positive_mean=np.ones((60,6,3)),calibration=calibrators)
    assert x.summary()['complete_all_seven_target_quantiles'] and x.summary()['rain_occurrence_cells']==1080
    assert x.summary()['full_distribution_CRPS'].startswith('NOT_AVAILABLE')
    with pytest.raises(ValueError):x.quantiles[0,0,0,0,0]=3


@pytest.mark.parametrize('values',[[.1,.5,.2,.05],[1.1,.5,.3,.1],[-.1,-.2,-.3,-.4]])
def test_probability_range_and_coherence(values):
    prob=np.broadcast_to(values,(60,6,3,4))
    with pytest.raises(ValueError):create(rain_exceedance=prob,calibration={'rain_exceedance':meta()})


def test_gt0_is_separate_from_threshold_point1():
    with pytest.raises(ValueError,match=r'P\(Y>=.1\)'):
        create(rain_occurrence=np.full((60,6,3),.5),rain_exceedance=np.broadcast_to([.7,.4,.2,.1],(60,6,3,4)),
            calibration={'rain_occurrence_gt0':meta(),'rain_exceedance':meta()})


def test_no_hidden_quantile_sorting_or_partial_triplets():
    q=np.ones((*p.SHAPE,3));q[0,0,0,0]=[2,1,3]
    with pytest.raises(ValueError,match='Crossing'):create(quantiles=q)
    q=np.full((*p.SHAPE,3),np.nan);q[0,0,0,0,0]=1
    with pytest.raises(ValueError,match='complete'):create(quantiles=q)


def test_present_product_requires_calibration_and_test_fit_forbidden():
    with pytest.raises(ValueError,match='Missing per-product'):create(rain_occurrence=np.ones((60,6,3)))
    with pytest.raises(ValueError,match='historical test'):p.Calibration('platt','historical_test','m','a'*64,'b'*64).validate()
    with pytest.raises(ValueError,match='>0'):create(conditional_positive_mean=np.zeros((60,6,3)),calibration={'rain_positive_mean':meta()})
