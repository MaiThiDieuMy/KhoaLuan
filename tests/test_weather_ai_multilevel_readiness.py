"""Small software fixtures only; never weather/model training experiments."""
from pathlib import Path
import sys
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipelines.weather import multilevel_readiness as m


@pytest.fixture
def config():
    return m.read_json(m.ROOT / 'configs/weather_ai_phase4a.json')


def test_exact_domain_sizes_and_shared_targets(config):
    target = config['domains'][0]
    lat, lon = m.grid(target)
    assert [np.prod([len(x) for x in m.grid(d)]) for d in config['domains']] == [18,1681,6561]
    for d in config['domains']:
        yi, xi = m.exact_subgrid(lat, lon, d)
        assert np.array_equal(m.grid(d)[0][yi], lat)
        assert np.array_equal(m.grid(d)[1][xi], lon)


def test_nearby_coordinates_are_not_rounded_into_a_join(config):
    with pytest.raises(ValueError):
        m.exact_subgrid([14.75000001], [109], config['domains'][0])
    with pytest.raises(ValueError):
        m.grid(dict(north=14.75001,south=13.5,west=108.75,east=109.25,step=.25))


@pytest.mark.parametrize('kind', ['fc','cf','pf'])
def test_forecasts_are_not_independent_reanalysis(kind):
    assert not m.independent_pressure(dict(typeOfLevel='isobaricInhPa',dataType=kind,**{'class':'ti'},stepType='instant'))


def test_verified_reanalysis_definition():
    assert m.independent_pressure(dict(typeOfLevel='isobaricInhPa',dataType='an',**{'class':'ea'},stepType='instant'))


def test_geopotential_units_are_not_interchangeable():
    assert m.geopotential(100,'gh','gpm') == pytest.approx(980.665)
    assert m.geopotential(100,'z','m**2 s**-2') == 100
    with pytest.raises(ValueError):m.geopotential(100,'gh','m')
    with pytest.raises(ValueError):m.geopotential(100,'q','%')


def test_below_ground_and_missing_sp_are_not_fabricated_observations():
    q=np.array([.01,.02,np.nan,-.01,1.1])
    saved=q.copy()
    flags=m.pressure_qc(q,np.array([90000,80000,100000,np.nan,100000]),850,'q')
    assert flags.tolist() == [0,4,1,10,8]
    assert np.array_equal(q,saved,equal_nan=True)


def test_history_and_future_have_exact_six_hour_support():
    hours = np.arange(100) * 6
    x,y = m.support_indices([27],100)
    assert x.shape == (1,28) and y.shape == (1,60)
    assert x[0,0] == 0 and x[0,-1] == 27 and y[0,0] == 28 and y[0,-1] == 87
    assert hours[x[0,-1]] < hours[y[0,0]]
    assert m.valid_windows([27],hours,np.ones(100,bool)).tolist() == [True]
    with pytest.raises(ValueError):m.support_indices([26],100)
    with pytest.raises(ValueError):m.support_indices([40],100)


@pytest.mark.parametrize('missing_index', [0,27,28,87])
def test_no_window_bridges_history_or_label_missing(missing_index):
    good=np.ones(100,bool);good[missing_index]=False
    assert not m.valid_windows([27],np.arange(100)*6,good)[0]


def test_no_window_bridges_missing_time_or_overlapping_labels():
    hours=np.arange(200)*6;hours[40:]+=6
    assert not m.valid_windows([27],hours,np.ones(200,bool))[0]
    hours=np.arange(200)*6
    assert not m.label_disjoint([27],[86],hours)
    assert m.label_disjoint([27],[87],hours)


def test_cost_formula_is_declared_estimate_not_a_peak_measurement(config):
    e=m.estimate(config['domains'][0],28,11,11,config['storage_assumptions'])
    assert e['processed_values_bytes'] == 28*18*11*4
    assert e['raw_low_bytes'] == 28*11*(18*12/8+128)
    assert e['raw_high_bytes'] == 28*11*(18*24/8+512)
    assert e['status'] == 'PROPOSED'
    assert config['storage_assumptions']['actual_gpu_peak_bytes'] is None


def test_blueprints_are_nonexecuting_identical_variables_both_levels(config,tmp_path):
    m.blueprints(config,tmp_path)
    bp=m.read_json(tmp_path/'acquisition_blueprints/pilot_D0.json')
    assert bp['execute'] is False
    assert bp['requests'][0]['pressure_level'] == ['850','500']
    assert bp['requests'][0]['variable'] == ['temperature','specific_humidity','u_component_of_wind','v_component_of_wind','geopotential']
    assert all(not config[k] for k in ['allow_training','allow_weather_download','allow_weights_download','allow_production_changes'])


def test_manifest_detects_payload_tampering(tmp_path):
    (tmp_path/'sample.csv').write_text('value\n1\n')
    m.seal(tmp_path,[])
    assert m.verify(tmp_path,check_inputs=False)['outputs'] == 1
    (tmp_path/'sample.csv').write_text('value\n2\n')
    with pytest.raises(ValueError,match='verification failed'):m.verify(tmp_path,check_inputs=False)


def test_inherited_missing_status_maps_to_current_standard(tmp_path):
    import pandas as pd
    source=tmp_path/'reports/weather_ai';source.mkdir(parents=True)
    pd.DataFrame([dict(status='MISSING',source='ERA5_pressure_required',units='UNKNOWN',
        typeOfLevel='isobaricInhPa',level=850,shortName='q',records=0)]).to_csv(source/'variable_coverage.csv',index=False)
    out=tmp_path/'out';out.mkdir()
    selected,upper=m.coverage_tables(tmp_path,out,[])
    assert selected.iloc[0]['status']=='NOT_AVAILABLE'
    assert selected.iloc[0]['phase0_status']=='MISSING'
    assert selected.iloc[0]['units'] is None
    assert len(upper)==0
    original=pd.read_csv(source/'variable_coverage.csv')
    assert original.iloc[0]['status']=='MISSING'
