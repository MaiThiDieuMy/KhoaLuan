"""Separate research Context/API bridge, never mounted in production main.py.

Forecast display and agricultural decision eligibility are separate. Experimental
surface outputs remain visible for review but cannot enter actionable RAG context.
"""
from __future__ import annotations
from datetime import datetime,timedelta,timezone
from typing import Callable

import numpy as np
from fastapi import FastAPI,HTTPException

from app.schemas.weather import WeatherContextResponse,ForecastValueResponse
from app.schemas.chat import ChatRequest
from pipelines.weather import surface_forecast as f
from pipelines.weather.surface_runtime import ShadowLedger
from pipelines.weather.surface_probability import ProbabilityForecast

LIMITS=[
    'EXPERIMENTAL: dự báo shadow phục vụ nghiên cứu, chưa được nghiệm thu vận hành.',
    'Chuỗi có 60 bước sáu giờ đến 15 ngày; khả năng xuất chuỗi không chứng minh skill ở mọi hạn.',
    'Không dùng point amount hoặc xác suất mưa thử nghiệm để phát cảnh báo mưa lớn.',
    'Không có dữ liệu đất, cảm biến độ ẩm đất hoặc lịch tưới làm điều kiện đầu vào.',
]


def build_shadow_context(cube:f.ForecastCube,*,latitude:float,longitude:float,start:datetime,end:datetime,
                         cutoff:datetime,probability:ProbabilityForecast|None=None):
    cube.validate();start=f.utc(start,'context start');end=f.utc(end,'context end');cutoff=f.utc(cutoff,'cutoff')
    if end<start or end-start>timedelta(days=15):raise ValueError('Context interval must be ordered and at most15days')
    if cube.mode not in {'shadow','retrospective'}:raise ValueError('Research bridge accepts shadow or explicit historical replay only')
    if cube.mode=='shadow' and (cube.available_at is None or f.utc(cube.available_at)>cutoff):raise ValueError('Forecast not actually available at serving cutoff')
    if cube.mode=='retrospective' and cube.available_at is not None and f.utc(cube.available_at)>cutoff:raise ValueError('Replay artifact unavailable at cutoff')
    origin=f.utc(cube.issue_time)
    if latitude not in f.LATITUDE or longitude not in f.LONGITUDE:raise ValueError('Select an exact registered grid; no silent nearest/regrid')
    iy=f.LATITUDE.index(latitude);ix=f.LONGITUDE.index(longitude)
    values=[];expected=0;excluded=0;partial_intervals=0;forecast_hash=cube.sha256()
    for li,lead in enumerate(f.LEADS):
        for ci,target in enumerate(f.TARGETS):
            lo,hi=f.interval(origin,lead,target)
            selected=start<=hi<=end if target in f.INSTANT else lo<end and hi>start
            if not selected:continue
            expected+=1;number=float(cube.values[li,ci,iy,ix]);qc=int(cube.qc[li,ci,iy,ix])
            if qc or not np.isfinite(number):excluded+=1;continue
            complete=lo==hi or (start<=lo and hi<=end)
            if not complete:partial_intervals+=1
            values.append(ForecastValueResponse(target=target,raw_value=number,corrected_value=number,unit=f.UNITS[ci],valid_time=hi,
                interval_start=lo,interval_end=hi,lead_time_hours=lead,quality_flags=dict(
                    forecast_contract=f.VERSION,source=cube.provenance.source,model_version=cube.provenance.model_version,
                    forecast_sha256=forecast_hash,qc=qc,interval_fully_within_request=complete,
                    agronomic_use_allowed=False,operational_approved=False,rain_warning_approved=False)))
    limits=list(LIMITS)
    if cube.mode=='retrospective':limits.append('HISTORICAL REPLAY: actual available_at tại origin không có; đây không phải dự báo realtime.')
    if excluded:limits.append(f'Đã loại {excluded} giá trị lỗi QC khỏi phần hiển thị; không fill hoặc clip.')
    if partial_intervals:limits.append('Khoảng tích lũy giao một phần được giữ nguyên; không phân bổ thành lượng mưa của đoạn được chọn.')
    if start<origin or end>origin+timedelta(hours=360):limits.append('Thời gian yêu cầu vượt coverage của forecast này.')
    complete=expected>0 and not excluded and not partial_intervals and start>=origin and end<=origin+timedelta(hours=360)
    display=WeatherContextResponse(status='available' if complete else 'partial' if values else 'missing',coverage='complete' if complete else 'partial' if values else 'none',
        limitations=limits,requested_start=start,requested_end=end,requested_timezone='Asia/Ho_Chi_Minh',
        grid_id=f'surface18_{iy}_{ix}',grid_latitude=latitude,grid_longitude=longitude,distance_km=0,
        forecast_run_id=cube.run_id,run_time=origin,source=cube.provenance.source,model_version=cube.provenance.model_version,values=values)
    # Existing Decision Engine skips a missing context. No production behavior or
    # source labeling is changed to pass research outputs as approved MOS.
    decision=WeatherContextResponse(status='missing',coverage='none',limitations=limits+[
        'Shadow forecast chưa đủ điều kiện làm căn cứ khuyến nghị canh tác; dùng nguồn production hiện hành theo gate riêng.'],
        requested_start=start,requested_end=end,forecast_run_id=cube.run_id,run_time=origin,source=cube.provenance.source,
        model_version=cube.provenance.model_version,values=[])
    if probability is not None:
        probability.validate()
        if probability.point.sha256()!=cube.sha256():raise ValueError('Probabilistic output bound to a different point forecast')
        summary=probability.summary()
        def finite(value):
            return float(value) if np.isfinite(value) else None
        # JSON null preserves unavailable products. Counts alone cannot draw an
        # uncertainty interval; expose only the exact selected grid/lead bank.
        summary['calibration']={name:dict(method=record.method,role=record.role,
            source_model_version=record.source_model_version,status=record.status,
            fit_cohort_sha256=record.fit_cohort_sha256,parameters_sha256=record.parameters_sha256)
            for name,record in probability.calibration.items()}
        summary['values']=[dict(lead_time_hours=lead,valid_time=f.interval(origin,lead,'2t')[1].isoformat(),
            quantiles={target:[finite(v) for v in probability.quantiles[li,ci,iy,ix]]
                for ci,target in enumerate(f.TARGETS)},
            rain_occurrence_gt0=finite(probability.rain_occurrence[li,iy,ix]),
            rain_exceedance=[finite(v) for v in probability.rain_exceedance[li,iy,ix]],
            conditional_positive_mean=finite(probability.conditional_positive_mean[li,iy,ix]))
            for li,lead in enumerate(f.LEADS)]
    else:summary=dict(status='NOT_AVAILABLE',reason='No probability/quantile artifact bound to this forecast',
        warning_approval=False,complete_all_seven_target_quantiles=False)
    return dict(contract=f.VERSION,mode=cube.mode,display_context=display,decision_context=decision,
        forecast_metadata=dict(issue_time=cube.issue_time,produced_at=cube.produced_at,
            available_at=cube.available_at,served_cutoff=cutoff,forecast_sha256=forecast_hash,
            source_provenance=vars(cube.provenance),calibration_status='EXPERIMENTAL_NOT_CALIBRATED_ALL_TARGETS_THRESHOLDS',
            expected_values=expected,display_values=len(values),excluded_qc_values=excluded,
            partial_intervals=partial_intervals),
        uncertainty=summary,derived=derived_weather(cube,latitude,longitude,start,end),agronomic_use_allowed=False,production_switch=False)


def _saturation_vapour_pressure(temperature_c):
    # Exact existing FAO56 helper from agro_weather_evaluation. Keep the API's
    # scalar diagnostic independent of offline pandas/matplotlib imports.
    return 0.6108*np.exp((17.27*temperature_c)/(temperature_c+237.3))


def derived_weather(cube,latitude,longitude,start,end):
    """Point-derived diagnostics only, never marginal-quantile transformations.

    RH follows FAO56 ea/es(T), with the repository's existing saturation helper.
    Net SSR is not incoming shortwave. Four snapshots/day are not daily extrema.
    """
    from app.services.agronomy.decision import ForecastObservation,complete_interval_total
    iy=f.LATITUDE.index(latitude);ix=f.LONGITUDE.index(longitude);rows=[];rain=[]
    for li,lead in enumerate(f.LEADS):
        instant=f.interval(cube.issue_time,lead,'2t')[1]
        x=cube.values[li,:,iy,ix];q=cube.qc[li,:,iy,ix]
        rh=None;wind=None
        if not q[:2].any() and x[1]<=x[0]:
            with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
                value=100*_saturation_vapour_pressure(x[1]-273.15)/_saturation_vapour_pressure(x[0]-273.15)
            if np.isfinite(value) and 0<=value<=100:rh=float(value)
        if not q[2:4].any():wind=float(np.hypot(x[2],x[3]))
        if start<=instant<=end:rows.append(dict(lead_hours=lead,valid_time=instant.isoformat(),relative_humidity_percent=rh,wind_speed_10m_m_s=wind,
            status='EXPERIMENTAL_POINT_DERIVED',quantile_uncertainty='NOT_AVAILABLE_NO_JOINT_DISTRIBUTION'))
        lo,hi=f.interval(cube.issue_time,lead,'tp')
        if not q[4]:rain.append(ForecastObservation('RAINFALL',float(x[4]),'mm','SUM','SIX_HOUR_INTERVAL',lo,hi,cube.provenance.source))
    total=complete_interval_total(rain,start,end) if end>start else None
    return dict(values=rows,rain_total_mm=total,rain_interval_start=start.isoformat(),rain_interval_end=end.isoformat(),
        rain_total_status='COMPLETE_INTERVALS_ONLY' if total is not None else 'NOT_AVAILABLE_PARTIAL_GAPPED_OR_QC_INTERVALS',
        ET0=dict(value=None,status='NOT_AVAILABLE',reason='No accepted pressure/elevation and daily forcing/extrema contract;6h snapshots and net radiation are not complete FAO56 forcing'),
        ETc=dict(value=None,status='NOT_AVAILABLE',reason='Requires verified ET0 and source-bound crop/stage Kc;no invented coefficient'),
        agricultural_action_allowed=False,soil_input_required=False)


def create_shadow_app(ledger:ShadowLedger,*,enabled=False,now:Callable[[],datetime],probability_loader=None,retriever=None,decision_engine=None,knowledge_dependencies=None):
    """Explicit separate dev app; no automatic API main/router activation."""
    app=FastAPI(title='Weather AI research shadow API',version='1')

    @app.get('/api/research/weather/surface15d/knowledge-scope')
    def scope():
        if not enabled:raise HTTPException(status_code=404,detail='Research API disabled')
        from app.services.weather.surface_pipeline import knowledge_scope
        if knowledge_dependencies is None:return dict(status='NOT_AVAILABLE_NOT_CONNECTED',crops=[])
        try:
            with knowledge_dependencies() as (reader,decision):
                result=knowledge_scope(decision)
                result['dependency_evidence']=dict(retriever_class=type(reader).__name__,
                    embedding_class=type(reader.embedder).__name__,qdrant_collection=reader.collection,
                    qdrant_collection_exists=reader.collection_available(),
                    postgres_read_only=decision.session.connection().exec_driver_sql('SHOW transaction_read_only').scalar()=='on')
                return result
        except Exception as exc:return dict(status='NOT_AVAILABLE',failure_type=type(exc).__name__,crops=[])

    @app.get('/api/research/weather/surface15d/runs')
    def runs():
        if not enabled:raise HTTPException(status_code=404,detail='Research API disabled')
        return ledger.catalog() if hasattr(ledger,'catalog') else dict(mode='shadow',catalog='NOT_AVAILABLE')

    @app.get('/api/research/weather/surface15d/contract')
    def full_contract(run_id:str):
        if not enabled or not hasattr(ledger,'document'):raise HTTPException(status_code=404,detail='Frozen engine disabled')
        try:return ledger.document(run_id)
        except FileNotFoundError:raise HTTPException(status_code=404,detail='Cached origin unavailable') from None

    @app.get('/api/research/weather/surface15d')
    def surface15d(run_id:str,latitude:float,longitude:float,start:datetime,end:datetime):
        if not enabled:raise HTTPException(status_code=404,detail='Research surface API disabled')
        try:
            probability=probability_loader(run_id) if probability_loader else None
            # The Engine's loader returns one immutable product. A second cache
            # lookup under concurrent eviction can construct a different replay
            # packet timestamp between point and probability reads.
            cube=probability.point if probability is not None and probability_loader==getattr(ledger,'probability',None) else ledger.get(run_id)
            result=build_shadow_context(cube,latitude=latitude,longitude=longitude,start=start,end=end,cutoff=now(),probability=probability)
            return {**result,'display_context':result['display_context'].model_dump(mode='json'),'decision_context':result['decision_context'].model_dump(mode='json')}
        except FileNotFoundError:raise HTTPException(status_code=404,detail='Forecast unavailable') from None
        except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from None

    @app.post('/api/research/weather/surface15d/advisory')
    def advisory(request:ChatRequest,run_id:str,latitude:float,longitude:float,start:datetime,end:datetime):
        from app.services.weather.surface_pipeline import research_advice
        response=surface15d(run_id,latitude,longitude,start,end)
        context={**response,'decision_context':WeatherContextResponse.model_validate(response['decision_context'])}
        if knowledge_dependencies is not None:
            try:
                with knowledge_dependencies() as (reader,decision):return research_advice(request,context,retriever=reader,decision_engine=decision)
            except Exception as exc:
                result=research_advice(request,context);result['dependency_failure_type']=type(exc).__name__;return result
        return research_advice(request,context,retriever=retriever,decision_engine=decision_engine)
    return app


def dev_app_factory():
    """Separate opt-in loopback dev process; reads no .env or production DB."""
    import os
    from pathlib import Path
    root=Path(__file__).resolve().parents[4]
    ledger_path=Path(os.environ.get('WEATHER_AI_SHADOW_LEDGER',str(root/'.runtime/weather_ai_shadow/forecast_ledger')))
    enabled=os.environ.get('WEATHER_AI_SHADOW_API_ENABLED','false').lower()=='true'
    if os.environ.get('WEATHER_AI_FORECAST_ENGINE')=='accepted_frozen_l8':
        from pipelines.weather.forecast_engine import ForecastEngine
        engine=ForecastEngine.accepted()
        from app.services.weather.surface_pipeline import published_readonly_dependencies
        knowledge=published_readonly_dependencies if os.environ.get('WEATHER_AI_RESEARCH_RAG')=='published_readonly' else None
        return create_shadow_app(engine,enabled=enabled,now=lambda:datetime.now(timezone.utc),probability_loader=engine.probability,knowledge_dependencies=knowledge)
    return create_shadow_app(ShadowLedger(ledger_path),enabled=enabled,now=lambda:datetime.now(timezone.utc))
