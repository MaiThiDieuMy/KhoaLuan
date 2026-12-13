"""Synthetic exchange-contract fixtures, not forecasting results."""
from datetime import datetime,timedelta,timezone
import json
import copy
import numpy as np
import pytest
from pipelines.weather import surface_forecast as f


def cube(values=None,**kw):
    x=np.ones(f.SHAPE);x[:,0]=290;x[:,1]=285;x[:,6]=-10
    return f.ForecastCube.create(values=x if values is None else values,run_id='software_fixture',
        issue_time=kw.pop('issue_time',datetime(2026,1,1,tzinfo=timezone.utc)),
        produced_at=kw.pop('produced_at',datetime(2026,1,1,1,tzinfo=timezone.utc)),
        available_at=kw.pop('available_at',None),mode=kw.pop('mode','retrospective'),
        provenance=kw.pop('provenance',f.Provenance('ERA5_AI','fixture','fixture',{'fixture':'a'*64},initial_state_source='ERA5_final',independent_ai=True)),**kw)


def test_complete_15day_identity_units_and_intervals():
    c=cube();rows=list(c.rows())
    assert len(rows)==7560 and c.summary()['usable_values']==7560
    assert len({(r['lead_hours'],r['target'],r['latitude'],r['longitude']) for r in rows})==7560
    assert {r['lead_hours'] for r in rows}==set(range(6,361,6))
    for r in rows:
        end=datetime.fromisoformat(r['valid_time']);start=datetime.fromisoformat(r['interval_start'])
        assert end-c.issue_time==timedelta(hours=r['lead_hours'])
        assert end-start==timedelta(hours=0 if r['target'] in f.INSTANT else 6)
        assert r['unit']==f.UNITS[f.TARGETS.index(r['target'])]
    assert max(datetime.fromisoformat(r['valid_time']) for r in rows)==c.issue_time+timedelta(days=15)


@pytest.mark.parametrize('shape',[(28,7,6,3),(60,6,6,3),(60,7,18),(60,7,3,6)])
def test_horizon_or_layout_cannot_silently_shrink(shape):
    with pytest.raises(ValueError):cube(np.ones(shape))


@pytest.mark.parametrize('kw',[{'issue_time':datetime(2026,1,1)},
    {'issue_time':datetime(2026,1,1,1,tzinfo=timezone.utc)},
    {'produced_at':datetime(2025,12,31,tzinfo=timezone.utc)},
    {'mode':'operational'},{'available_at':datetime(2026,1,1,tzinfo=timezone.utc)}])
def test_publication_origin_timezone_validation(kw):
    with pytest.raises(ValueError):cube(**kw)


def test_aware_non_utc_origin_converts_exactly():
    c=cube(issue_time=datetime(2026,1,1,7,tzinfo=timezone(timedelta(hours=7))))
    assert c.document()['issue_time']=='2026-01-01T00:00:00+00:00'


def test_invalid_physics_preserved_flagged_not_clipped():
    values=cube().values.copy();values[0,4,0,0]=-2;values[0,5,0,0]=-3;values[0,1,0,0]=291
    c=cube(values)
    assert c.values[0,4,0,0]==-2 and c.qc[0,4,0,0]&f.NEGATIVE_RAIN
    assert c.qc[0,5,0,0]&f.NEGATIVE_SSR and c.qc[0,1,0,0]&f.DEWPOINT_ABOVE_T
    assert not np.any(c.qc[:,6])  # signed STR is valid
    with pytest.raises(ValueError,match='QC-rejected'):c.validate(require_usable=True)


def test_nonfinite_json_null_roundtrip_and_no_nan_json():
    x=cube().values.copy();x[0,4,0,0]=np.nan;x[0,0,0,0]=np.inf
    c=cube(x);wire=json.dumps(c.document(),allow_nan=False);again=f.ForecastCube.from_document(json.loads(wire))
    assert c.sha256()==again.sha256() and again.summary()['qc_flagged_values']==2
    assert all(r['value'] is None for r in c.rows() if r['qc']&(f.MISSING|f.NONFINITE))


@pytest.mark.parametrize('key,value',[('units',['K']*7),('leads',list(range(6,175,6))),('longitude',[109.25,109,108.75])])
def test_exact_unit_grid_lead_contract(key,value):
    doc=cube().document();doc[key]=value
    with pytest.raises(ValueError):f.ForecastCube.from_document(doc)


def test_ingress_must_not_repair_tampered_qc():
    doc=cube().document();doc['values'][0][4][0][0]=-1
    with pytest.raises(ValueError,match='required QC'):f.ForecastCube.from_document(doc)


def test_provenance_and_defensive_copies():
    c=cube();h=c.sha256()
    with pytest.raises(ValueError):c.values[0,0,0,0]=0
    with pytest.raises(TypeError):c.provenance.input_hashes['fixture']='b'*64
    assert c.sha256()==h
    with pytest.raises(ValueError):cube(provenance=f.Provenance('source','v','m',{}))


def test_complete_json_roundtrip():
    c=cube();again=f.ForecastCube.from_document(json.loads(json.dumps(c.document())))
    assert c.sha256()==again.sha256() and np.array_equal(c.values,again.values)
