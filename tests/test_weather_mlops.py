from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from app.services.object_store import ObjectStore, ObjectStoreError
from pipelines.weather.mlops import (
    _aggregate_continuous,
    _aggregate_events,
    _continuous_drift,
    training_readiness,
)
from pipelines.weather.open_data_era5_evaluation import era5_request_filename


UTC = timezone.utc


def _policy() -> dict:
    return {
        "training_policy": {
            "first_open_data_specific_full_candidate": {
                "research_recalibration_minimum_issue_days": 90,
                "minimum_label_complete_issue_days": 365,
                "minimum_issue_runs": 730,
                "required_calendar_months": 12,
            }
        }
    }


def test_training_readiness_opens_research_gates_but_never_starts_training() -> None:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    early = [start + timedelta(days=day, hours=cycle) for day in range(90) for cycle in (0, 12)]
    result = training_readiness(early, _policy())
    assert result.status == "RECALIBRATION_RESEARCH_ELIGIBLE"
    assert result.recalibration_research_allowed is True
    assert result.full_retrain_research_allowed is False
    assert result.automatic_training_started is False
    assert result.automatic_promotion_started is False

    complete = [start + timedelta(days=day, hours=cycle) for day in range(365) for cycle in (0, 12)]
    result = training_readiness(complete, _policy())
    assert result.status == "FULL_RETRAIN_RESEARCH_ELIGIBLE"
    assert result.complete_issue_runs == 730
    assert result.represented_calendar_months == 12


def test_cds_cache_filename_changes_with_exact_days_and_hours() -> None:
    base = {
        "label": "instantaneous",
        "year": 2026,
        "month": 11,
        "request": {"year": ["2026"], "month": ["11"], "day": ["01"], "time": ["00:00"]},
    }
    changed = {**base, "request": {**base["request"], "day": ["02"]}}
    assert era5_request_filename(base) != era5_request_filename(changed)
    assert era5_request_filename(base) == era5_request_filename(dict(reversed(list(base.items()))))


def test_monitoring_aggregates_rmse_events_and_marks_short_drift() -> None:
    latest = pd.Timestamp("2026-11-01T00:00:00Z")
    continuous = pd.DataFrame([
        {"issue_time": latest - pd.Timedelta(days=5), "target": "2t", "method": "raw_open_data", "grouping": "lead_time_hours", "group_value": "6", "season": "SON", "status": "EVALUATED", "n": 10, "mae": 2.0, "rmse": 3.0, "bias": 1.0},
        {"issue_time": latest - pd.Timedelta(days=5), "target": "2t", "method": "mos", "grouping": "lead_time_hours", "group_value": "6", "season": "SON", "status": "EVALUATED", "n": 10, "mae": 1.0, "rmse": 2.0, "bias": 0.5},
    ])
    summary = _aggregate_continuous(continuous, latest)
    mos = summary.loc[(summary.window_days == 30) & (summary.method == "mos")].iloc[0]
    assert mos.rmse_skill_vs_raw == 1 - 2 / 3
    drift = _continuous_drift(continuous, latest)
    assert set(drift.status) == {"NOT_EVALUATED_INSUFFICIENT_TWO_WINDOWS"}

    events = pd.DataFrame([{
        "issue_time": latest,
        "grouping": "overall",
        "group_value": "ALL",
        "method": "active_event_head",
        "threshold_kg_m2_per_6h": 5.0,
        "n": 20,
        "hits": 3,
        "misses": 1,
        "false_alarms": 2,
        "correct_negatives": 14,
        "brier_score": 0.1,
    }])
    rain = _aggregate_events(events, latest, "direct_occurrence_head")
    row = rain.loc[rain.window_days == 30].iloc[0]
    assert row.csi == 0.5
    assert row.brier_score == 0.1


def test_immutable_object_write_is_idempotent_and_rejects_conflict() -> None:
    store = object.__new__(ObjectStore)
    objects: dict[str, bytes] = {}
    store.exists = lambda key: key in objects
    store.get_bytes = lambda key: objects[key]
    store.put_bytes = lambda key, content, _content_type=None: objects.__setitem__(key, content)

    digest = store.put_immutable_bytes("snapshot.bin", b"same")
    assert digest
    assert store.put_immutable_bytes("snapshot.bin", b"same") == digest
    with pytest.raises(ObjectStoreError, match="Immutable object conflict"):
        store.put_immutable_bytes("snapshot.bin", b"different")
