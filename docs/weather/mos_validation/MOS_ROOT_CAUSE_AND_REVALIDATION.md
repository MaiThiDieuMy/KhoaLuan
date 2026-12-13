# P0 Weather MOS — root cause and revalidation

Validation date: 2026-11-02 (UTC)  
Scope: persisted operational Weather MOS run only. No RAG collection, Gemini
setting, model-release setting, migration, retraining, backfill, or external
forecast download was changed.

## Verdict

**Physical-output repair: PASS. Statistical decision-grade validation: FAIL /
not yet evidenced.** The active release is technically runnable and its stored
input conforms to the checked metadata contract, but it has not been evaluated
against an independent, time-aligned Open Data IFS verification dataset. It
must remain a research/local-demo weather component, not a decision-grade
agronomic model.

## Exact run inspected and replayed

| Item | Actual value |
| --- | --- |
| Forecast run | `2e4f4244-19c3-45e0-813f-fc3bfedd8996` |
| Import job | `5918a730-77cb-4efb-98dc-cb6c6fe52888` |
| Source / issue time | `ecmwf_open_data_ifs_control` / `2026-11-02T00:00:00Z` |
| Model / processing | `weather-correction-2026-10-17` / `forecast-import-v1` |
| Persisted object | `weather/open-data/ifs-control/2026/11/02/0000Z/7af38b2c69e7e6b2/model-input.grib2` |
| Original object size | 448,869,459 bytes |
| Replay completed | `2026-11-02T14:11:58.932671Z` |
| Rows replayed / stored | 7,560 / 7,560 (1,080 for each of seven targets) |
| Release-package validation | `valid`; seven targets; lead horizon 6–360 h |

The replay called `ForecastImportPipeline.run_job` with the existing completed
job. It read the persisted MinIO object and upserted the same forecast-run/value
identities. It did not call the Open Data downloader or create a second run.

## 1. Root cause of negative outputs

The model is additive: `corrected = raw + predicted_error`. The active artifact
has no lower bounds in `model_spec.json` (`target_bounds: {}`). Therefore a
negative additive correction can cross the physical zero lower bound even when
the source input is non-negative.

Before the repair, the run contained:

| Target | Raw negative cases | Unguarded MOS-negative cases | Final negative after replay |
| --- | ---: | ---: | ---: |
| `tp` | 2 | 6 | 0 |
| `ssr` | 0 | 96 | 0 |

All 96 negative `ssr` outputs arose from a negative MOS correction applied to a
non-negative six-hour source accumulation. 58 occur in locally classified
night intervals and 38 in transition intervals; this is strong evidence that a
plain additive correction is unsuitable near the zero boundary. The full rows,
including UTC/local intervals, raw value, correction, unguarded result, guard
action and final value, are in [negative_outputs.csv](negative_outputs.csv).

The two slightly negative raw `tp` intervals were `-0.1220703125 kg m**-2` at
lead 42 h. They became positive after correction. They are retained as input
audit findings, not silently rewritten: they may be a packed/differenced
cumulative-field artefact and need source-side statistical investigation before
any input transformation is introduced. The six `tp` MOS-negative cases arose
with otherwise positive raw values (including a 23.92578125 kg m**-2 input
with a -24.40714698 correction), which identifies the additive MOS correction
as the direct cause of invalid final values.

### Repair made

`configs/weather_contract.yaml` now declares the explicit physical constraint
`non_negative_targets: [tp, ssr]`. The importer applies it only after the
unchanged artifact prediction. For every constrained row it persists:

- `predicted_correction`;
- `unguarded_corrected_value`;
- `physical_constraint_applied` and its reason;
- `final_value_state`; and
- the final `corrected_value` of zero.

`str` is deliberately not included: it is signed net thermal radiation. Wind
components are also signed. The API now preserves coverage for legacy rows and
marks a response-time clamp rather than discarding below-zero `tp`/`ssr` rows.
This is a physical-validity constraint, **not** a new MOS model or a claim that
the zero value is statistically optimal.

## 2. Input compatibility: Open Data IFS versus the TIGGE-trained release

The actual stored GRIB was re-parsed through the same strict release adapter
after replay. All 15 ordered predictors were present, non-null, on the expected
0.25-degree study grid and at every required 6-hour lead from 6 through 360 h.
The detailed matrix is [feature_compatibility.csv](feature_compatibility.csv).

Technical conversion/validation that passed:

| Check | Result |
| --- | --- |
| Product transition | Explicit: historical TIGGE `ecmf/cf` → operational Open Data IFS `oper/fc` |
| Instantaneous / accumulated semantics | Adapter verifies metadata; cumulative `0→lead` accumulations are differenced into explicit 6-hour intervals |
| `tp` unit | Open Data GRIB `m` → canonical model feature/target `kg m**-2` with multiplier 1000 |
| `ssr`, `str` | `J m**-2`; accumulated intervals preserved |
| 2 m / 10 m / surface / pressure definitions | Adapter validation passed, including 850 hPa inputs and `gh` at 500 hPa (`gpm`) |
| Feature order | Matches `model_spec.json`: 15 predictors, positions recorded in the CSV |
| Model interface | Release validator passed target set and 6–360 h horizon |

Direct GRIB-header inspection of the persisted object also found `tp`
`paramId=228`, `units=m`, `stepType=accum`, surface level 0 and cumulative
steps 0–360 at six-hour spacing. `ssr`/`str` were accumulated surface fields
in `J m**-2`; `2t`/`2d` were K at height 2 m; `10u`/`10v` were m s**-1 at
height 10 m; and the upper-air inputs had the required 850 hPa (`t`, `q`, `u`,
`v`) and 500 hPa (`gh`, `gpm`) definitions. The adapter rejects a mismatched
name, unit, step type, vertical definition, lead sequence or grid before model
inference. It preserves the intended lead end and explicit start/end interval
for accumulated fields.

This establishes **metadata and runtime-interface compatibility**, not
distribution compatibility. The historical TIGGE/ERA5 paired data used to
derive the model are not retained in this cleaned repository, and no aligned
Open Data IFS + ERA5/station verification set is available. Consequently every
predictor's `distribution_compatibility` and `overall_status` are `UNKNOWN`,
not PASS.

## 3. Performance comparison and retraining decision

[model_comparison.csv](model_comparison.csv) separates three different claims:

1. Artifact-reported historical results: on 394,200 rows/target, the supplied
   report lists MOS MAE/RMSE and RMSE skill versus ERA5 (for example `tp`
   MAE 1.25538, RMSE 2.7088, skill 32.53%; `ssr` MAE 647,840, RMSE
   1.19441e6, skill 13.53%). They are explicitly labelled
   `REPORTED_NOT_REPRODUCED` because the paired evaluation data are absent.
2. Current Open Data run: raw/MOS/candidate MAE and RMSE are
   `NOT_EVALUATED`; a forecast field without a matched observation cannot
   measure error. The guarded rows are marked `PHYSICAL_VALIDITY_ONLY`.
3. Candidate model: `NOT_EVALUATED`; no candidate was trained or selected.

**Retraining decision: do not retrain now.** The negative-value defect is
repaired at the output constraint layer. Training a replacement without an
independent, correctly aligned target set would create an untestable candidate
and would not resolve the TIGGE-to-Open-Data product-transition question.

The necessary next evidence is a reproducible Open Data IFS + independent
ERA5/station set with matching six-hour accumulation windows, grid/time joins,
frozen train/validation/test periods, and metrics by target and lead. Compare
raw, current unguarded MOS, constrained MOS and a justified candidate on the
same held-out data; include bias and invalid-output rate. Only then may a
release decision be proposed.

## 4. Runtime and API checks

The following real request used the complete OpenAPI contract:

```text
GET /api/weather/overview?latitude=13.77&longitude=109.22&start=2026-11-02T00:00:00Z&end=2026-11-17T00:00:00Z&hours=72
```

It returned MOS `available`, coverage `complete`, 420 values at the selected
grid across all seven targets, and zero negative `tp`/`ssr` response values.
Ten selected-grid rows showed the persisted physical-constraint flag; the API
included the related limitation rather than hiding them. This verifies the
guard and coverage behavior, not forecast accuracy.

The independent hourly provider returned `unavailable` during this request
because Open-Meteo returned HTTP 503. That is recorded as an external-provider
availability result, not a MOS failure and not a reason to alter the hourly
implementation. No mock response was substituted.

## 5. Code, test and release checks

| Check | Result |
| --- | --- |
| Targeted guard/context tests | PASS — 6 passed |
| Active test suite | PASS — 129 passed, 1 skipped (`python -m pytest -q tests`) |
| Frontend production build | PASS — `npm run build` |
| Release package validation in scheduler | PASS — active version, targets and 6–360 h horizon |
| Unqualified root `pytest` | BLOCKED by `archive/weather_training_pipeline/test_historical_pipeline.py`, which imports intentionally removed `src.weather`; the active suite is under `tests/`. No archived pipeline was restored. |
| RAG / Gemini / active release setting | Unchanged |

## 6. Final research and release status

| Question | Answer |
| --- | --- |
| Is the physical negative-output bug fixed? | Yes for declared non-negative final `tp`/`ssr` outputs; audit evidence remains available. |
| Is runtime input metadata compatible? | Yes for this replayed run and all 15 required predictors. |
| Is MOS proven accurate on Open Data IFS? | No. Input interface PASS does not establish out-of-sample skill. |
| Is retraining justified now? | No; necessary independent aligned observations are absent. |
| Can it be called decision-grade for farm advice? | No. Keep it research/local-demo grade until the comparison gate passes. |
| Was production/active-release state changed? | No. The existing release/artifact identity was preserved. |

The concrete repeat procedure and its safety boundaries are in
[MOS_VALIDATION_RUNBOOK.md](MOS_VALIDATION_RUNBOOK.md).
