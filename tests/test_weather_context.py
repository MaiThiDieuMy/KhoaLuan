from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models import ForecastRun, ForecastValue, WeatherGrid
from app.repositories.weather import WeatherRepository
from app.services.weather.context import WeatherContextService


def test_weather_context_uses_one_nearest_run_and_grid() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    now = datetime.now(timezone.utc)
    grid = WeatherGrid(latitude=13.5, longitude=108.75, service_metadata={})
    run = ForecastRun(run_time=now - timedelta(hours=1), source="ECMWF", model_version="test", processing_version="test", status="ready")
    session.add_all([grid, run])
    session.flush()
    for target in ("10u", "10v", "2d", "2t", "ssr", "str", "tp"):
        session.add(ForecastValue(run_id=run.run_id, grid_id=grid.grid_id, valid_time=now, lead_time_hours=6, target=target, raw_value=1.0, corrected_value=1.1, unit="test-unit", interval_start=now, interval_end=now, quality_flags={}))
    session.commit()
    result = WeatherContextService(WeatherRepository(session)).get_context(13.51, 108.76, now - timedelta(hours=1), now + timedelta(hours=1))
    assert result.status == "available"
    assert result.coverage == "complete"
    assert result.forecast_run_id == run.run_id
    assert result.grid_id == grid.grid_id
    assert len(result.values) == 7


def test_weather_context_reports_outside_area_without_fabricating_data() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    now = datetime.now(timezone.utc)
    result = WeatherContextService(WeatherRepository(session)).get_context(10.0, 105.0, now, now)
    assert result.status == "outside_service_area"
    assert result.coverage == "none"
    assert result.values == []


def test_weather_context_keeps_partial_accumulations_with_their_original_intervals() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    grid = WeatherGrid(latitude=14.5, longitude=109.0, service_metadata={})
    run = ForecastRun(
        run_time=datetime.now(timezone.utc) - timedelta(hours=1),
        source="ECMWF",
        model_version="test",
        processing_version="test",
        status="ready",
    )
    session.add_all([grid, run])
    session.flush()
    afternoon_start = datetime(2026, 10, 24, 5, tzinfo=timezone.utc)
    afternoon_end = datetime(2026, 10, 24, 11, tzinfo=timezone.utc)
    point_time = datetime(2026, 10, 24, 6, tzinfo=timezone.utc)
    for target in ("10u", "10v", "2d", "2t"):
        session.add(
            ForecastValue(
                run_id=run.run_id,
                grid_id=grid.grid_id,
                valid_time=point_time,
                lead_time_hours=18,
                target=target,
                raw_value=1.0,
                corrected_value=1.1,
                unit="test-unit",
                interval_start=point_time,
                interval_end=point_time,
                quality_flags={},
            )
        )
    for interval_start, interval_end in (
        (datetime(2026, 10, 24, 0, tzinfo=timezone.utc), point_time),
        (point_time, datetime(2026, 10, 24, 12, tzinfo=timezone.utc)),
    ):
        session.add(
            ForecastValue(
                run_id=run.run_id,
                grid_id=grid.grid_id,
                valid_time=interval_end,
                lead_time_hours=18,
                target="tp",
                raw_value=2.0,
                corrected_value=2.0,
                unit="kg m**-2",
                interval_start=interval_start,
                interval_end=interval_end,
                quality_flags={"interval_explicit": True},
            )
        )
    yesterday = datetime(2026, 10, 23, 18, tzinfo=timezone.utc)
    session.add(
        ForecastValue(
            run_id=run.run_id,
            grid_id=grid.grid_id,
            valid_time=yesterday,
            lead_time_hours=6,
            target="2t",
            raw_value=99.0,
            corrected_value=99.0,
            unit="test-unit",
            interval_start=yesterday,
            interval_end=yesterday,
            quality_flags={},
        )
    )
    session.commit()

    result = WeatherContextService(WeatherRepository(session)).get_context(14.501588, 109.0340344, afternoon_start, afternoon_end)

    assert result.status == "partial"
    assert result.coverage == "partial"
    assert {value.target for value in result.values} == {"10u", "10v", "2d", "2t", "tp"}
    assert all(value.valid_time == point_time for value in result.values if value.target != "tp")
    precipitation = [value for value in result.values if value.target == "tp"]
    assert len(precipitation) == 2
    assert {(value.interval_start, value.interval_end) for value in precipitation} == {
        (datetime(2026, 10, 24, 0, tzinfo=timezone.utc), point_time),
        (point_time, datetime(2026, 10, 24, 12, tzinfo=timezone.utc)),
    }
    assert any("hiển thị nguyên vẹn" in limitation for limitation in result.limitations)


def test_weather_context_reports_partial_coverage_when_only_partial_accumulation_overlaps() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    grid = WeatherGrid(latitude=14.5, longitude=109.0, service_metadata={})
    run = ForecastRun(
        run_time=datetime.now(timezone.utc) - timedelta(hours=1),
        source="ECMWF",
        model_version="test",
        processing_version="test",
        status="ready",
    )
    session.add_all([grid, run])
    session.flush()
    session.add(
        ForecastValue(
            run_id=run.run_id,
            grid_id=grid.grid_id,
            valid_time=datetime(2026, 10, 24, 12, tzinfo=timezone.utc),
            lead_time_hours=24,
            target="tp",
            raw_value=2.0,
            corrected_value=2.0,
            unit="kg m**-2",
            interval_start=datetime(2026, 10, 24, 6, tzinfo=timezone.utc),
            interval_end=datetime(2026, 10, 24, 12, tzinfo=timezone.utc),
            quality_flags={"interval_explicit": True},
        )
    )
    session.commit()

    result = WeatherContextService(WeatherRepository(session)).get_context(
        14.501588,
        109.0340344,
        datetime(2026, 10, 24, 5, tzinfo=timezone.utc),
        datetime(2026, 10, 24, 11, tzinfo=timezone.utc),
    )

    assert result.status == "partial"
    assert result.coverage == "partial"
    assert len(result.values) == 1
    assert result.values[0].target == "tp"
    assert result.values[0].interval_start == datetime(2026, 10, 24, 6, tzinfo=timezone.utc)
    assert result.values[0].interval_end == datetime(2026, 10, 24, 12, tzinfo=timezone.utc)
    assert any("hiển thị nguyên vẹn" in limitation for limitation in result.limitations)


def test_weather_context_clamps_legacy_negative_nonnegative_accumulation() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    now = datetime.now(timezone.utc)
    grid = WeatherGrid(latitude=13.5, longitude=108.75, service_metadata={})
    run = ForecastRun(run_time=now - timedelta(hours=1), source="ECMWF", model_version="test", processing_version="test", status="ready")
    session.add_all([grid, run])
    session.flush()
    for target in ("10u", "10v", "2d", "2t", "str", "tp"):
        session.add(ForecastValue(run_id=run.run_id, grid_id=grid.grid_id, valid_time=now, lead_time_hours=6, target=target, raw_value=1.0, corrected_value=1.0, unit="test-unit", interval_start=now, interval_end=now, quality_flags={}))
    session.add(ForecastValue(run_id=run.run_id, grid_id=grid.grid_id, valid_time=now, lead_time_hours=6, target="ssr", raw_value=0.0, corrected_value=-1.0, unit="J m**-2", interval_start=now, interval_end=now, quality_flags={}))
    session.commit()

    result = WeatherContextService(WeatherRepository(session)).get_context(13.51, 108.76, now - timedelta(hours=1), now + timedelta(hours=1))

    assert result.status == "available"
    ssr = next(value for value in result.values if value.target == "ssr")
    assert ssr.corrected_value == 0.0
    assert ssr.quality_flags["physical_constraint_reason"] == "legacy_response_non_negative_clamp"
    assert any("hiệu chỉnh âm" in limitation for limitation in result.limitations)
