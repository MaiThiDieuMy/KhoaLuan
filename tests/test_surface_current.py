"""Issued-source serving fixtures, never meteorological skill measurements."""
from datetime import datetime,timedelta,timezone
from dataclasses import replace
import json

import numpy as np
import pytest

from pipelines.weather import surface_current as c
from pipelines.weather import surface_forecast as f
from pipelines.weather.surface_probability import ProbabilityForecast,Calibration


def fixture_product(origin=None):
    origin=origin or datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    x=np.ones(f.SHAPE);x[:,0]=290;x[:,1]=280;x[:,6]=-10
    point=f.ForecastCube.create(run_id='ifs-experiment:software_fixture',issue_time=origin,
        produced_at=origin+timedelta(hours=1),available_at=origin+timedelta(hours=1),mode='shadow',values=x,
        provenance=f.Provenance(source='Independent_AI_MOS',source_version='fixture',model_version=c.transfer.FINAL_M0,input_hashes={'M0':'a'*64},
            initial_state_source='IFS_SOFTWARE_FIXTURE_ONLY',independent_ai=True))
    q=np.repeat(x[...,None],3,axis=-1)
    p=np.broadcast_to(np.array([.8,.6,.4,.2,.1],dtype=np.float32),(60,18,5)).copy();p[:50,:,4]=np.nan
    record=Calibration('other_frozen','calibration_fit',c.transfer.FINAL_M0,'b'*64,'c'*64)
    cal={name:record for name in [*[f'quantile:{t}' for t in f.TARGETS],'rain_occurrence_gt0','rain_exceedance']}
    product=ProbabilityForecast.create(point=point,quantiles=q,rain_occurrence=p[...,0].reshape(60,6,3),
        rain_exceedance=p[...,1:].reshape(60,6,3,4),calibration=cal,model_version='fixture',raw_prediction_sha256=point.sha256(),
        uncertainty_flags=('EXPERIMENTAL','NO_OPERATIONAL_WARNING_APPROVAL','PARTIAL_RAIN_ABSTENTION'))
    return product


def fixture_store(root,origin=None):
    product=fixture_product(origin);folder=root/'saved';folder.mkdir(parents=True)
    c.s.write(folder/'point.json',product.point.document())
    p=np.concatenate([product.rain_occurrence[...,None],product.rain_exceedance],axis=-1).reshape(60,18,5)
    np.savez_compressed(folder/'uncertainty.npz',quantiles=product.quantiles.reshape(60,7,18,3),probabilities=p)
    receipt=dict(schema='issued_surface_probability_v1',source_approved=False,operational_approval=False,
        agronomic_use_allowed=False,base_inference=False,fitting=False,selection_changed=False,
        source_forecast_sha256=product.point.sha256(),probability_available_at=(product.point.issue_time+timedelta(hours=2)).isoformat(),
        binding={'selection_lock_sha256':'c'*64},selection_lock={'fit_origin_sha256':'b'*64})
    c.s.write(folder/'receipt.json',receipt)
    c.s.write(folder/'integration_manifest.json',{'files':{n:c.s.sha(folder/n) for n in ['point.json','uncertainty.npz','receipt.json']}})
    return product,folder


def test_saved_issued_point_identity_probability_availability_and_abstention(tmp_path):
    original,folder=fixture_store(tmp_path)
    clock=original.point.issue_time+timedelta(hours=3)
    actual,receipt=c.IssuedForecasts(tmp_path).latest(clock=clock)
    assert np.array_equal(actual.point.values,original.point.values)
    assert actual.point.issue_time==original.point.issue_time and actual.point.available_at==clock-timedelta(hours=1)
    assert actual.raw_prediction_sha256==original.point.sha256()
    assert np.isnan(actual.rain_exceedance[:50,...,3]).all() and np.isfinite(actual.rain_exceedance[50:,...,3]).all()
    assert not actual.summary()['warning_approval'] and not receipt['source_approved']


def test_missing_future_stale_and_changed_packets_fail_without_another_source(tmp_path):
    with pytest.raises(FileNotFoundError):c.IssuedForecasts(tmp_path).latest()
    product,folder=fixture_store(tmp_path)
    with pytest.raises(FileNotFoundError):c.IssuedForecasts(tmp_path).latest(clock=product.point.issue_time)
    with pytest.raises(ValueError,match='STALE'):c.IssuedForecasts(tmp_path).latest(clock=product.point.issue_time+timedelta(hours=37))
    (folder/'uncertainty.npz').write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):c.IssuedForecasts(tmp_path).latest(clock=product.point.issue_time+timedelta(hours=3))


def test_development_gate_cannot_enable_production(monkeypatch):
    from app.services.weather import ai
    settings=ai.get_settings()
    monkeypatch.setattr(settings,'weather_ai_current_enabled',True)
    monkeypatch.setattr(settings,'environment','production')
    assert not ai.current_enabled()
    with pytest.raises(ai.AIWeatherUnavailable):ai.current_product()


def test_current_context_all_targets_derived_units_and_api_no_hidden_fallback(monkeypatch):
    from app.services.weather import ai
    from app.api.routes.weather import router
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    product=fixture_product();origin=product.point.issue_time
    monkeypatch.setattr(ai,'current_product',lambda run_id=None:(product,{'source_forecast_sha256':product.point.sha256(),'point_available_at':product.point.available_at.isoformat()}))
    data=ai.current_context(product.point.run_id,14,109,origin,origin+timedelta(hours=360))
    assert len(data['display_context'].values)==420 and len(data['uncertainty']['values'])==60
    assert set(v.target for v in data['display_context'].values)==set(f.TARGETS)
    assert data['no_external_fallback'] and not data['decision_context'].values
    assert data['derived']['ET0']['value'] is None and data['derived']['ETc']['value'] is None
    assert len(data['derived']['values'])==60
    assert data['derived']['values'][0]['wind_speed_10m_m_s']==pytest.approx(2**.5)
    app=FastAPI();app.include_router(router)
    response=TestClient(app).get('/weather/ai/forecast',params={'run_id':product.point.run_id,'latitude':14.001,'longitude':109,
        'start':origin.isoformat(),'end':(origin+timedelta(hours=360)).isoformat()})
    assert response.status_code==503


def test_issued_followup_preserves_selected_run():
    from app.services.chat.context import resolve_followup
    from app.schemas.chat import ChatRequest
    previous={'weather_mode':'ai_experimental','weather_run_id':'ifs-experiment:fixture','crop':'ngo'}
    result=resolve_followup(ChatRequest(question='Còn gió thì sao?',rag_version='v2'),previous)
    assert result.weather_mode=='ai_experimental' and result.weather_run_id=='ifs-experiment:fixture'


def test_chat_farm_location_discloses_grid_distance_and_rejects_outside_domain(monkeypatch):
    from app.services.weather import ai
    product=fixture_product();origin=product.point.issue_time
    monkeypatch.setattr(ai,'current_product',lambda run_id=None:(product,{'source_forecast_sha256':product.point.sha256(),'point_available_at':product.point.available_at.isoformat()}))
    result=ai.current_location_context(product.point.run_id,14.001,109,origin,origin+timedelta(hours=360))
    assert result['location_binding']['requested_latitude']==14.001
    assert result['display_context'].grid_latitude==14
    assert 0<result['display_context'].distance_km<1
    assert any('không nội suy' in s for s in result['display_context'].limitations)
    assert len(result['display_context'].values)==420 and not result['decision_context'].values
    with pytest.raises(ai.AIWeatherUnavailable,match='OUTSIDE_REGISTERED_DOMAIN'):
        ai.current_location_context(product.point.run_id,12,109,origin,origin+timedelta(hours=360))


@pytest.mark.parametrize('question,expected',[
    ('Ngày mai nhiệt độ không khí bao nhiêu?','Nhiệt độ không khí'),
    ('Ngày mai điểm sương bao nhiêu?','Điểm sương'),
    ('Ngày mai độ ẩm không khí RH bao nhiêu?','RH suy'),
    ('Ngày mai tốc độ gió bao nhiêu?','Tốc độ gió'),
    ('Ngày mai bức xạ sóng dài STR thế nào?','Năng lượng sóng dài'),
    ('Ngày mai xác suất mưa từ 10 mm là bao nhiêu?','Chưa có ước tính xác suất'),
    ('ET0 và ETc ngày mai bao nhiêu?','Chưa tính được nhu cầu nước'),
])
def test_direct_ai_answer_uses_forecast_not_unrelated_crop_claims(monkeypatch,question,expected):
    from app.services.weather import ai
    product=fixture_product();origin=product.point.issue_time
    monkeypatch.setattr(ai,'current_product',lambda run_id=None:(product,{'source_forecast_sha256':product.point.sha256(),'point_available_at':product.point.available_at.isoformat()}))
    research=ai.current_context(product.point.run_id,14,109,origin,origin+timedelta(hours=24))
    sections=dict(main_answer='UNRELATED_CROP_CLAIM',reasons=[],notes=[],sources=[{'title':'unrelated'}],steps=[])
    actual=ai.answer_sections(sections,research,question=question)
    assert expected in actual['main_answer'] and 'UNRELATED_CROP_CLAIM' not in actual['main_answer']
    assert actual['sources']==[]
    if '10 mm' in question:assert '0%' not in actual['main_answer'] and 'không có nghĩa' in actual['main_answer']


def test_older_serving_keeps_issue_values_and_only_remaining_horizon(tmp_path):
    product,folder=fixture_store(tmp_path)
    clock=product.point.issue_time+timedelta(hours=72)
    with pytest.raises(ValueError,match='STALE'):c.IssuedForecasts(tmp_path).latest(clock=clock)
    actual,receipt=c.IssuedForecasts(tmp_path).latest(clock=clock,allow_older=True)
    assert actual.point.issue_time==product.point.issue_time
    assert np.array_equal(actual.point.values,product.point.values)
    assert receipt['serving']['status']=='OLDER_FORECAST' and receipt['serving']['remaining_hours']==288
    assert receipt['serving']['valid_until']==(product.point.issue_time+timedelta(hours=360)).isoformat()
    with pytest.raises(FileNotFoundError):c.IssuedForecasts(tmp_path).latest(clock=product.point.issue_time+timedelta(hours=361),allow_older=True)


def test_public_weather_error_has_direction_without_internal_codes():
    from app.services.weather.ai import answer_sections
    sections=dict(main_answer='Tham khảo chăm sóc có nguồn.',notes=[],reasons=[])
    result=answer_sections(sections,dict(error='AI_WINDOW_GRID_OR_ARTIFACT_INVALID'))
    assert 'đang được cập nhật' in result['main_answer']
    assert 'AI_WINDOW' not in str(result) and 'Không đọc được Weather AI' not in str(result)
