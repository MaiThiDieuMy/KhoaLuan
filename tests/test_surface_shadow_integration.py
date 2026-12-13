"""Small shadow API/Context/Decision integration, no production/RAG mutation."""
from datetime import datetime,timedelta,timezone
import numpy as np
from fastapi.testclient import TestClient
from app.services.weather.surface_shadow import build_shadow_context,create_shadow_app
from app.services.agronomy.decision import weather_observations
from pipelines.weather import surface_forecast as f
from pipelines.weather.surface_runtime import ShadowLedger
from pipelines.weather.surface_probability import ProbabilityForecast, Calibration

T0=datetime(2026,1,1,tzinfo=timezone.utc)


def cube(invalid=False):
    x=np.ones(f.SHAPE);x[:,0]=290;x[:,1]=280;x[:,6]=-1
    if invalid:x[0,4,0,0]=-1
    return f.ForecastCube.create(run_id='engineering_fixture',issue_time=T0,produced_at=T0+timedelta(hours=1),available_at=T0+timedelta(hours=2),
        mode='shadow',values=x,provenance=f.Provenance('SOFTWARE_FIXTURE_ONLY','NOT_A_SCIENTIFIC_FORECAST','fixture',{'fixture':'a'*64},initial_state_source='ERA5_final',independent_ai=True))


def test_full_15day_display_and_fail_closed_agricultural_context():
    result=build_shadow_context(cube(),latitude=14.75,longitude=108.75,start=T0,end=T0+timedelta(days=15),cutoff=T0+timedelta(hours=3))
    display=result['display_context'];decision=result['decision_context']
    assert len(display.values)==420 and max(v.lead_time_hours for v in display.values)==360
    assert display.coverage=='complete' and result['uncertainty']['status']=='NOT_AVAILABLE'
    assert decision.status=='missing' and weather_observations(decision,None)==[]
    assert all(v.quality_flags['agronomic_use_allowed'] is False for v in display.values)


def test_derived_weather_does_not_import_offline_plotting_modules(monkeypatch):
    import builtins
    from app.services.weather.surface_shadow import derived_weather,_saturation_vapour_pressure
    original=builtins.__import__
    def guarded(name,*args,**kwargs):
        if name.startswith(('matplotlib','pipelines.weather.agro_weather_evaluation','pipelines.weather.skill_evaluation')):
            raise AssertionError('Runtime diagnostic imported offline plotting/evaluation')
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',guarded)
    assert _saturation_vapour_pressure(0)==0.6108
    result=derived_weather(cube(),14.75,108.75,T0,T0+timedelta(days=15))
    assert len(result['values'])==60 and result['rain_total_mm']==60
    assert all(0<r['relative_humidity_percent']<100 for r in result['values'])


def test_QC_and_partial_interval_are_not_filled_or_prorated():
    result=build_shadow_context(cube(True),latitude=14.75,longitude=108.75,start=T0+timedelta(hours=1),end=T0+timedelta(hours=7),cutoff=T0+timedelta(hours=3))
    display=result['display_context'];rain=[v for v in display.values if v.target=='tp']
    assert len(rain)==1 and rain[0].lead_time_hours==12 and rain[0].corrected_value==1
    assert rain[0].quality_flags['interval_fully_within_request'] is False
    assert display.status=='partial' and result['decision_context'].values==[]


def test_separate_API_disabled_default_and_readonly_enabled(tmp_path):
    ledger=ShadowLedger(tmp_path/'shadow');ledger.put(cube());before={str(p):p.read_bytes() for p in ledger.root.iterdir()}
    params=dict(run_id='engineering_fixture',latitude=14.75,longitude=108.75,start=T0.isoformat(),end=(T0+timedelta(days=15)).isoformat())
    client=TestClient(create_shadow_app(ledger,now=lambda:T0+timedelta(hours=3)))
    assert client.get('/api/research/weather/surface15d',params=params).status_code==404
    client=TestClient(create_shadow_app(ledger,enabled=True,now=lambda:T0+timedelta(hours=3)))
    response=client.get('/api/research/weather/surface15d',params=params)
    assert response.status_code==200
    data=response.json();assert len(data['display_context']['values'])==420 and data['decision_context']['values']==[]
    assert data['production_switch'] is False
    params['latitude']=14.751;assert client.get('/api/research/weather/surface15d',params=params).status_code==422
    assert before=={str(p):p.read_bytes() for p in ledger.root.iterdir()}


def test_future_unavailable_forecast_not_served(tmp_path):
    ledger=ShadowLedger(tmp_path/'shadow');ledger.put(cube())
    client=TestClient(create_shadow_app(ledger,enabled=True,now=lambda:T0+timedelta(hours=1)))
    response=client.get('/api/research/weather/surface15d',params=dict(run_id='engineering_fixture',latitude=14.75,longitude=108.75,start=T0.isoformat(),end=(T0+timedelta(days=15)).isoformat()))
    assert response.status_code==422


def test_probability_API_exports_exact_grid_and_null_missing_products(tmp_path):
    point=cube();ledger=ShadowLedger(tmp_path/'shadow');ledger.put(point)
    q=np.full((*f.SHAPE,3),np.nan)
    q[:,0,0,0]=[288.,290.,292.]
    q[:,6,0,0]=[-3.,-2.,-1.]  # signed STR quantiles preserved
    q[:,0,0,1]=[299.,300.,301.]  # must not leak a different grid
    cal=Calibration('identity','train','engineering_fixture','a'*64,'b'*64)
    bank=ProbabilityForecast.create(point=point,quantiles=q,
        rain_occurrence=np.full((60,6,3),.6),rain_exceedance=np.broadcast_to([.5,.3,.1,.01],(60,6,3,4)),
        calibration={k:cal for k in ['quantile:2t','quantile:str','rain_occurrence_gt0','rain_exceedance']},
        model_version='software_fixture_not_scientific_result',raw_prediction_sha256='c'*64)
    client=TestClient(create_shadow_app(ledger,enabled=True,now=lambda:T0+timedelta(hours=3),probability_loader=lambda run:bank))
    r=client.get('/api/research/weather/surface15d',params=dict(run_id=point.run_id,latitude=14.75,longitude=108.75,
        start=T0.isoformat(),end=(T0+timedelta(days=15)).isoformat()))
    assert r.status_code==200
    result=r.json();u=result['uncertainty']
    assert len(u['values'])==60 and u['values'][-1]['lead_time_hours']==360
    assert u['values'][0]['quantiles']['2t']==[288.,290.,292.]
    assert u['values'][0]['quantiles']['str']==[-3.,-2.,-1.]
    assert u['values'][0]['quantiles']['tp']==[None,None,None]
    assert u['values'][0]['conditional_positive_mean'] is None
    assert u['values'][0]['rain_exceedance']==[.5,.3,.1,.01]
    assert u['calibration']['quantile:2t']['parameters_sha256']=='b'*64
    assert u['warning_approval'] is False and result['decision_context']['values']==[]
    assert result['forecast_metadata']['expected_values']==420
    assert result['forecast_metadata']['available_at']==(T0+timedelta(hours=2)).isoformat()
    # Optional exact API serialization used by the browser/TypeScript QA runner.
    # This stays in explicitly named runtime evidence, never the forecast ledger.
    import os,json
    if os.environ.get('SURFACE_UI_API_FIXTURE'):
        from pathlib import Path
        Path(os.environ['SURFACE_UI_API_FIXTURE']).write_text(json.dumps(result,allow_nan=False),encoding='utf-8')


def test_wrong_probability_binding_rejected():
    import pytest
    point=cube();doc=point.document();doc['run_id']='other_fixture'
    other=f.ForecastCube.from_document(doc)
    bank=ProbabilityForecast.create(point=other,model_version='fixture',raw_prediction_sha256='a'*64)
    with pytest.raises(ValueError,match='different point forecast'):
        build_shadow_context(point,latitude=14.75,longitude=108.75,start=T0,end=T0+timedelta(days=15),cutoff=T0+timedelta(hours=3),probability=bank)


def test_retrospective_delivery_is_never_fabricated_and_derived_values():
    doc=cube().document();doc.update(mode='retrospective',available_at=None);point=f.ForecastCube.from_document(doc)
    result=build_shadow_context(point,latitude=14.75,longitude=108.75,start=T0,end=T0+timedelta(hours=360),cutoff=T0+timedelta(hours=3))
    assert result['mode']=='retrospective' and result['forecast_metadata']['available_at'] is None
    derived=result['derived'];assert len(derived['values'])==60
    assert 0<derived['values'][0]['relative_humidity_percent']<100
    assert derived['values'][0]['wind_speed_10m_m_s']==np.sqrt(2)
    assert derived['rain_total_mm']==60 and derived['ET0']['value'] is None and derived['ETc']['value'] is None
    assert derived['soil_input_required'] is False and result['decision_context'].values==[]
    partial=build_shadow_context(point,latitude=14.75,longitude=108.75,start=T0+timedelta(hours=1),end=T0+timedelta(hours=7),cutoff=T0+timedelta(hours=3))
    assert partial['derived']['rain_total_mm'] is None


def test_real_decision_engine_and_injected_rag_stay_references_only(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from app.core.database import Base
    from app.services.agronomy.decision import AgronomicDecisionEngine
    from app.services.rag.retrieval import RetrievedChunk
    database=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);Base.metadata.create_all(database)
    class FixtureRetriever:
        def search(self,question,crop):
            assert question and crop=='ngo'
            return [RetrievedChunk('fixture_source','fixture_document','fixture_chunk','SOFTWARE FIXTURE ONLY','Fixture reference',None,None,None,None,['ngo'],1.)]
    ledger=ShadowLedger(tmp_path/'ledger');ledger.put(cube())
    with Session(database) as session:
        app=create_shadow_app(ledger,enabled=True,now=lambda:T0+timedelta(hours=3),retriever=FixtureRetriever(),decision_engine=AgronomicDecisionEngine(session,'software_fixture_only',mode='reference'))
        client=TestClient(app);params=dict(run_id='engineering_fixture',latitude=14.75,longitude=108.75,start=T0.isoformat(),end=(T0+timedelta(hours=360)).isoformat())
        response=client.post('/api/research/weather/surface15d/advisory',params=params,json=dict(question='Tham khảo chăm sóc cây?',crop='ngo'))
        assert response.status_code==200,response.text
        result=response.json();assert result['retrieval_status']=='REFERENCES_RETURNED'
        assert result['decision_engine_status']!='NOT_AVAILABLE_NOT_CONNECTED'
        assert result['selected_care_actions']==[] and result['rain_warnings']==[] and result['irrigation_amount'] is None
        assert result['research_observation_counts']['NET_SHORTWAVE_RADIATION']==60
        assert result['research_observation_counts']['RELATIVE_HUMIDITY']==60
    database.dispose()


def test_research_diagnostics_keep_ai_units_source_and_net_radiation():
    from app.services.weather.surface_pipeline import research_observations
    point=cube();context=build_shadow_context(point,latitude=14.75,longitude=108.75,start=T0,end=T0+timedelta(hours=360),cutoff=T0+timedelta(hours=3))
    rows=research_observations(context)
    assert len(rows)==540 and {r.source for r in rows}=={'Independent_AI_MOS'}
    assert not any(r.metric=='SHORTWAVE_RADIATION' for r in rows)
    assert all(r.statistic=='SUM' and r.interval_end-r.interval_start==timedelta(hours=6)
               for r in rows if r.metric in {'RAINFALL','NET_SHORTWAVE_RADIATION','NET_LONGWAVE_RADIATION'})
    assert next(r.value for r in rows if r.metric=='AIR_TEMPERATURE')==point.values[0,0,0,0]-273.15
