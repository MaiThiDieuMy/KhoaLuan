from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.database import SessionLocal
from app.core.runtime_control import runtime_cache
from app.core.config import get_settings
from app.repositories.weather import WeatherRepository
from app.schemas.weather import WeatherContextResponse, WeatherQuery
from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherQuery, WeatherOverviewResponse
from app.services.hourly_weather.service import HourlyWeatherService
from app.services.weather.context import WeatherContextService
from app.services.weather.resolution import build_weather_resolution


router = APIRouter(tags=["weather"])


@router.get('/weather/source')
def forecast_source():
    settings=get_settings()
    enabled=settings.environment=='development' and settings.weather_ai_research_enabled
    from app.services.weather.ai import current_enabled
    mode='ai_experimental' if current_enabled() else 'ai_era5' if enabled else 'external_reference'
    return dict(default_mode=mode,
        advice_default_mode='open_meteo' if settings.rag_reference_hourly_primary_enabled else mode,
        initial_state_source='IFS' if mode=='ai_experimental' else 'ERA5',live_initial_state_verified=False,
        no_external_fallback=enabled,operational_approval=False)


@router.get('/weather/ai/current')
def issued_ai_catalog():
    from fastapi import HTTPException
    from app.services.weather.ai import current_catalog,AIWeatherUnavailable
    try:return current_catalog()
    except AIWeatherUnavailable as error:raise HTTPException(503,detail=str(error)) from error


@router.get('/weather/ai/operations')
def issued_ai_operations():
    from fastapi import HTTPException
    from app.services.weather.ai import current_enabled
    if not current_enabled():raise HTTPException(404,detail='CURRENT_AI_DISABLED')
    from pipelines.weather.surface_operations import status
    return status()


@router.get('/weather/ai/forecast')
def issued_ai_weather(run_id:str,latitude:float,longitude:float,start:datetime,end:datetime):
    from fastapi import HTTPException
    from app.services.weather.ai import current_context,AIWeatherUnavailable
    query=WeatherQuery(latitude=latitude,longitude=longitude,start=start,end=end)
    try:return current_context(run_id,query.latitude,query.longitude,query.start,query.end)
    except AIWeatherUnavailable as error:raise HTTPException(503,detail=str(error)) from error


@router.get('/research/weather/surface15d/runs')
def ai_runs():
    from fastapi import HTTPException
    from app.services.weather.ai import catalog,AIWeatherUnavailable
    try:return catalog()
    except AIWeatherUnavailable as error:raise HTTPException(503,detail=str(error)) from error


@router.get('/research/weather/surface15d')
def ai_weather(run_id: str,latitude: float,longitude: float,start: datetime,end: datetime):
    from fastapi import HTTPException
    from app.services.weather.ai import context,AIWeatherUnavailable
    query=WeatherQuery(latitude=latitude,longitude=longitude,start=start,end=end)
    try:return context(run_id,query.latitude,query.longitude,query.start,query.end)
    except AIWeatherUnavailable as error:raise HTTPException(422,detail=str(error)) from error


@router.get("/weather", response_model=WeatherContextResponse)
def weather(
    latitude: float,
    longitude: float,
    start: datetime,
    end: datetime,
    session: Session = Depends(get_db),
) -> WeatherContextResponse:
    query = WeatherQuery(latitude=latitude, longitude=longitude, start=start, end=end)
    return WeatherContextService(WeatherRepository(session)).get_context(
        query.latitude, query.longitude, query.start, query.end
    )


@router.get("/weather/hourly", response_model=HourlyWeatherContextResponse)
def hourly_weather(latitude: float, longitude: float, hours: int = 72) -> HourlyWeatherContextResponse:
    """Return the external hourly forecast without treating it as MOS data."""
    query = HourlyWeatherQuery(latitude=latitude, longitude=longitude, hours=hours)
    return HourlyWeatherService().get_forecast(query.latitude, query.longitude, query.hours)


def _mos_context(latitude: float, longitude: float, start: datetime, end: datetime) -> WeatherContextResponse:
    with SessionLocal() as session:
        return WeatherContextService(WeatherRepository(session)).get_context(latitude, longitude, start, end)


@router.get("/weather/overview", response_model=WeatherOverviewResponse)
async def weather_overview(
    latitude: float,
    longitude: float,
    start: datetime,
    end: datetime,
    hours: int = 72,
) -> WeatherOverviewResponse:
    """Expose both sources while keeping provider I/O off the event loop."""
    query = WeatherQuery(latitude=latitude, longitude=longitude, start=start, end=end)
    hourly_query = HourlyWeatherQuery(latitude=latitude, longitude=longitude, hours=hours)
    settings = get_settings()
    key_material = (
        f"{query.latitude:.4f}|{query.longitude:.4f}|{query.start.isoformat()}|"
        f"{query.end.isoformat()}|{hourly_query.hours}"
    )
    cache_key = f"weather-overview:{hashlib.sha256(key_material.encode()).hexdigest()}"
    cached = await asyncio.to_thread(runtime_cache.get_json, cache_key)
    if cached is not None and cached.state == "fresh":
        try:
            return WeatherOverviewResponse.model_validate(cached.payload)
        except ValueError:
            pass

    mos_task = asyncio.to_thread(
        _mos_context,
        query.latitude,
        query.longitude,
        query.start,
        query.end,
    )
    hourly_task = asyncio.to_thread(
        HourlyWeatherService().get_forecast,
        hourly_query.latitude,
        hourly_query.longitude,
        hourly_query.hours,
    )
    mos, hourly = await asyncio.gather(mos_task, hourly_task)
    resolution = build_weather_resolution(mos, hourly)
    limitations = [
        "MOS nội bộ và Open-Meteo là hai nguồn độc lập; không suy diễn nguồn này từ nguồn kia.",
        *mos.limitations,
        *hourly.limitations,
    ]
    limitations = [*resolution.limitations, *limitations]
    response = WeatherOverviewResponse(
        mos=mos,
        hourly=hourly,
        resolution=resolution,
        limitations=list(dict.fromkeys(limitations)),
    )
    await asyncio.to_thread(
        runtime_cache.set_json,
        cache_key,
        response.model_dump(mode="json"),
        settings.weather_overview_cache_ttl_seconds,
        settings.weather_overview_stale_ttl_seconds,
    )
    return response
