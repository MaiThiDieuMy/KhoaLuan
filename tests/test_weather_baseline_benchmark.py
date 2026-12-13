"""Scientific integrity gates for the separate baseline benchmark."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from training.weather_baseline_benchmark import data, evaluate, features, run


def frame(issue="2020-02-01T00:00:00Z", target="tp", count=12):
    rows = []
    for index in range(count):
        lead = (index + 1) * 6
        raw = float(index % 3)
        row = {"run_time_utc": pd.Timestamp(issue), "valid_time_utc": pd.Timestamp(issue) + pd.Timedelta(hours=lead),
               "lead_time_hours": lead, "latitude": 14.0, "longitude": 109.0, "target": target,
               "field_kind": "accumulated_6h" if target in {"tp", "ssr", "str"} else "instantaneous",
               "tigge_value": raw, "era5_value": raw + 2, "target_error": 2.0}
        row.update({name: raw if name == f"feature_{target}" else 1.0 for name in features.NWP_COLUMNS})
        rows.append(row)
    return pd.DataFrame(rows)


def test_features_cannot_depend_on_era5_or_error():
    source = frame()
    expected = features.make_features(source)
    poisoned = source.assign(era5_value=1e90, target_error=-1e90)
    pd.testing.assert_frame_equal(expected, features.make_features(poisoned))
    assert len(expected.columns) == 27
    assert not set(expected) & {"era5_value", "target_error"}


def test_split_issue_embargo_and_excluded_future():
    config = data.load_config()
    source = pd.concat([frame(stamp, count=1) for stamp in
                        ("2021-12-31T00:00:00Z", "2022-01-01T00:00:00Z", "2022-01-16T00:00:00Z",
                         "2023-01-01T00:00:00Z", "2023-01-16T00:00:00Z", "2024-01-01T00:00:00Z")], ignore_index=True)
    assert data.split_labels(source, config).tolist() == ["train", "excluded", "validation", "excluded", "test", "excluded"]


@pytest.mark.parametrize("corruption", ["time", "label", "feature", "duplicate", "missing", "interval"])
def test_gold_validation_rejects_corrupt_pairs(corruption):
    source = frame()
    if corruption == "time":
        source.loc[0, "valid_time_utc"] += pd.Timedelta(hours=1)
    elif corruption == "label":
        source.loc[0, "target_error"] = 99
    elif corruption == "feature":
        source.loc[0, "feature_tp"] = 99
    elif corruption == "duplicate":
        source = pd.concat([source, source.iloc[:1]], ignore_index=True)
    elif corruption == "missing":
        source.loc[0, "feature_2t"] = np.nan
    else:
        source["field_kind"] = "accumulated_24h"
    with pytest.raises(ValueError):
        data.validate_frame(source, data.load_config())


def test_bias_and_scaler_fit_only_supplied_train():
    train = frame()
    other = frame("2023-02-01T00:00:00Z").assign(era5_value=1000)
    for group in ("global", "lead"):
        model = run.fit_model("BIAS", {"group": group}, train, 42)
        assert model["global"] == 2
        assert np.allclose(run.predict(model, other, "tp"), other.tigge_value + 2)
    model = run.fit_model("RIDGE", {"alpha": 1}, train, 42)
    assert np.allclose(model["model"].named_steps["standardscaler"].mean_, features.make_features(train).mean())
    assert model["feature_columns"] == list(features.make_features(train))


def test_contingency_and_undefined_events():
    result = evaluate.events([2, 2, 0, 0], [2, 0, 2, 0], 1)
    assert [result[k] for k in ("hits", "misses", "false_alarms", "correct_negatives")] == [1, 1, 1, 1]
    assert result["pod"] == .5 and result["far"] == .5
    assert result["csi"] == pytest.approx(1 / 3) and result["ets"] == 0
    empty = evaluate.events([0, 0], [0, 0], .1)
    assert all(np.isnan(empty[k]) for k in ("pod", "far", "csi", "ets"))


def test_guards_preserve_signed_str_and_wind():
    assert features.constrain("tp", np.array([-1, 1])).tolist() == [0, 1]
    assert features.constrain("ssr", np.array([-1, 1])).tolist() == [0, 1]
    for target in ("str", "10u", "10v"):
        assert features.constrain(target, np.array([-1, 1])).tolist() == [-1, 1]


def test_selection_lock_rejects_tamper_and_changed_cohort():
    config = data.load_config()
    inventory = {"cohort_sha256": "known-cohort"}
    selection = {"config_sha256": data.fingerprint(config), "cohort_sha256": "known-cohort",
                 "code_sha256": run.code_hashes(), "profile": "smoke"}
    selection["selection_sha256"] = data.fingerprint(selection)
    run.validate_selection(selection, config, inventory, False)
    changed = copy.deepcopy(selection)
    changed["profile"] = "pilot"
    with pytest.raises(ValueError, match="modified"):
        run.validate_selection(changed, config, inventory, False)
    with pytest.raises(ValueError, match="mismatch"):
        run.validate_selection(selection, config, {"cohort_sha256": "different"}, False)


@pytest.mark.parametrize("profile", ["pilot", "full"])
def test_large_training_refused_locally(profile, monkeypatch, tmp_path):
    monkeypatch.setattr(run, "on_kaggle", lambda: False)
    from argparse import Namespace
    with pytest.raises(RuntimeError, match="Kaggle"):
        run.run(Namespace(config=data.DEFAULT_CONFIG, profile=profile, output=tmp_path))


def test_no_independent_bootstrap_ci_from_one_issue():
    source = frame().assign(RAW=0.0, BIAS=1.0, RIDGE=2.0, HGB=2.0)
    rows = evaluate.block_bootstrap(source, data.load_config())
    assert len(rows) == 3
    assert all(row["blocks"] == 1 and row["repeats"] == 0 and np.isnan(row["ci_low"]) for row in rows)


def test_prediction_gate_rejects_changed_raw_and_nonfinite():
    source = pd.concat([frame("2023-02-01T00:00:00Z", target=t, count=2) for t in features.UNITS], ignore_index=True)
    for method in evaluate.METHODS:
        source[method] = source.tigge_value
    config = data.load_config()
    manifest = {"config": config, "split": config["split"],
                "evaluation_cohort_sha256": hashlib.sha256(pd.util.hash_pandas_object(source[features.KEYS], index=False).to_numpy(np.uint64).tobytes()).hexdigest(),
                "rows_by_target": {t: {"test": 2} for t in features.UNITS}}
    evaluate.validate_predictions(source, manifest)
    changed = source.copy()
    changed.loc[0, "RAW"] = 99
    with pytest.raises(ValueError, match="RAW"):
        evaluate.validate_predictions(changed, manifest)
    source.loc[0, "HGB"] = np.inf
    with pytest.raises(ValueError, match="nonfinite"):
        evaluate.validate_predictions(source, manifest)
