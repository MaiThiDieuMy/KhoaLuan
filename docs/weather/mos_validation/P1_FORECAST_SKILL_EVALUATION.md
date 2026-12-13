# P1 — Forecast Skill Evaluation for Weather MOS

Evaluation date: 2026-11-02 UTC  
Scope: evaluate the immutable historical TIGGE/ERA5 test predictions already
present in the supplied Weather artifact. This work does not train, tune,
replace, activate or promote a model. It does not fetch historical data.

## Executive conclusion

**Historical TIGGE result: PASS for aggregate continuous-error reduction across
all seven targets, with material qualifications. Open Data IFS result:
NOT_EVALUATED.**

On the held-out 2023 TIGGE/ERA5 test set, MOS has lower aggregate RMSE than
RAW TIGGE for every target. This is an empirical result calculated again from
the supplied predictions, not copied only from the prior report. It cannot be
transferred to the operational ECMWF Open Data IFS product: seven Open Data
runs are retained, but no independently aligned ERA5/station verification
values are retained for them.

The rainfall result is mixed: MOS substantially improves continuous amount
MAE/RMSE and probability of detection, but has more false alarms and lower
CSI/ETS at the declared 0.1 kg m**-2 per 6 h event threshold. `ssr` has a
positive aggregate RMSE skill but is worse than RAW at 30 of 60 individual
lead-time bins. Neither fact is hidden by the aggregate headline.

## 1. Data inventory and provenance

The machine-readable inventory is [P1_dataset_inventory.csv](P1_dataset_inventory.csv).

| Asset | Actual state | Use in P1 |
| --- | --- | --- |
| Historical manifest | 67 declared monthly partitions, 15,422,400 rows, 2018-01 through 2023-12; five months absent from the manifest | Provenance only; raw partitions were intentionally removed from the cleaned workspace. |
| Train / validation / purge / test summaries | 10,024,560 / 2,411,640 / 226,800 / 2,759,400 rows | Split provenance only; P1 does not refit. |
| Historical test predictions | `artifacts/weather/research/test_predictions.parquet`, 2,759,400 rows; SHA-256 `341feaf3faa159ceb03122669f3e51bfafb4f3a213ab7bd6f5d385b2f9ef18c0` | Direct evaluation input. |
| Active artifact | `weather_correction.joblib`, `model_spec.json`, `checksums.json` | Identity/provenance only; unchanged. |
| Operational Open Data IFS | 7 ready persisted runs, 52,920 values total, issue times 2026-10-23T00Z through 2026-11-02T00Z with gaps | Forecast-only inventory; not scored. |
| Open Data verification reference | No aligned ERA5 or station pairs retained | Blocks an operational-skill claim. |

The operational source is intentionally distinct from historical TIGGE:
`TIGGE ecmf/cf` versus Open Data IFS `class=od, stream=oper, type=fc`. ECMWF
documents Open Data as a rolling real-time archive, not a historical archive;
this reinforces why the retained operational runs are insufficient for a
retrospective multi-season score without a separate collection process.
([ECMWF Open Data documentation](https://www.ecmwf.int/en/forecasts/datasets/open-data))

## 2. Evaluation dataset and leakage controls

The direct test file contains the identity
`target, issue_time, lead_time_hours, latitude, longitude`, plus the matching
`era5_value`, `Raw TIGGE` and `HGB operational` predictions. P1 checked that
the identity has no duplicates, all seven active targets are present, and all
leads are within the active 6–360 h horizon.

| Property | Actual value |
| --- | --- |
| Test issue-time range | 2023-01-01T00:00Z to 2023-12-31T00:00Z |
| Valid-time range derived as issue + lead | 2023-01-01T06:00Z to 2024-01-15T00:00Z |
| Grid / lead sampling | 18 study-grid points × 60 six-hour leads × 365 issue dates = 394,200 rows per target |
| Reference | ERA5 value paired at the same valid time and grid in the supplied historical test artifact |
| Target for learning | Historical pipeline records `ERA5 - TIGGE`; P1 does not use any test row to fit or select a correction |
| Split protection | Supplied model specification declares chronological train/validation/test windows and a 360 h purge; P1 reads only the frozen test-prediction file |
| Accumulations | Historical pair builder represents `tp`, `ssr`, `str` as preceding six-hour intervals by differencing cumulative forecast ends before pairing to the reference |

This satisfies the required alignment for the historical experiment: same issue
time, derived valid time, lead, 0.25-degree grid point and explicit six-hour
accumulation interval. It does not create evidence for a different operational
product.

## 3. Methods and reproducibility

For every target, all three methods are scored on exactly the same finite rows:

1. **RAW** — `Raw TIGGE`.
2. **MOS** — `HGB operational` from the frozen artifact prediction table.
3. **MOS constrained** — the same MOS output with `max(value, 0)` only for
   contract-declared non-negative accumulations `tp` and `ssr`; `str` and wind
   components remain signed.

Continuous metrics are `MAE`, `RMSE`, and `Bias = mean(forecast - ERA5)`.
RMSE skill is `1 - RMSE_method / RMSE_RAW`; positive is better than RAW. For
`tp`, the report also computes same-row categorical metrics with a predeclared
0.1 kg m**-2 per six-hour threshold: POD, FAR, CSI, frequency bias, ETS and
wet-event amount MAE. The definitions follow established deterministic
verification practice: ECMWF distinguishes accuracy from skill and documents
MAE/RMSE; WMO deterministic requirements include mean error/RMSE; NOAA/NWS
documents POD, FAR and frequency-bias contingency measures.
([ECMWF deterministic verification guide](https://confluence.ecmwf.int/pages/viewpage.action?pageId=333775635),
[WMO deterministic score definitions](https://confluence.ecmwf.int/spaces/WLD/pages/97370550/Score%2Bdefinitions%2Band%2Brequirements),
[NOAA/NWS contingency measures](https://www.weather.gov/media/owp/oh/hrl/docs/STEWksp_Training_Hydro_Verification_30Nov06.pdf))

Reproduce the outputs without network access:

```powershell
python -m pipelines.weather.skill_evaluation `
  --predictions artifacts/weather/research/test_predictions.parquet `
  --output-dir docs/weather/mos_validation
```

The evaluator never calls a downloader and rejects duplicated forecast
identities, wrong target set, out-of-range leads, or issue times outside the
frozen 2023 test year.

Outputs:

- [summary metrics](P1_skill_summary.csv)
- [metrics by lead](P1_skill_by_lead.csv)
- [metrics by valid-time season](P1_skill_by_season.csv)
- [precipitation event metrics](P1_precipitation_metrics.csv)
- [RMSE-skill figure](P1_rmse_skill_by_target.png), [precipitation lead figure](P1_tp_rmse_by_lead.png), and [seasonal figure](P1_seasonal_rmse_skill.png)

## 4. Actual historical TIGGE/ERA5 results

All values below are recalculated from the 394,200 rows per target. Units are
m s**-1 (`10u`, `10v`), K (`2d`, `2t`), J m**-2 per six-hour interval (`ssr`,
`str`) and kg m**-2 per six-hour interval (`tp`).

| Target | RAW MAE / RMSE / bias | MOS MAE / RMSE / bias | Constrained RMSE | MOS RMSE skill | Historical verdict |
| --- | --- | --- | ---: | ---: | --- |
| `10u` | 1.084 / 1.533 / +0.125 | 0.888 / 1.246 / +0.095 | 1.246 | 18.74% | PASS: improved at all 60 leads |
| `10v` | 1.192 / 1.796 / -0.129 | 1.016 / 1.506 / +0.035 | 1.506 | 16.18% | PASS: improved at all 60 leads |
| `2d` | 0.966 / 1.336 / -0.365 | 0.839 / 1.141 / -0.114 | 1.141 | 14.61% | PASS: improved at all 60 leads |
| `2t` | 1.331 / 1.741 / -0.839 | 0.864 / 1.160 / +0.001 | 1.160 | 33.39% | PASS: improved at all 60 leads |
| `ssr` | 693,022 / 1,381,346 / +93,686 | 647,840 / 1,194,414 / -12,102 | 1,192,740 | 13.53% | PARTIAL: aggregate gain, but 30/60 leads are worse than RAW |
| `str` | 239,841 / 316,741 / +87,135 | 180,003 / 236,858 / +14,202 | 236,858 | 25.22% | PASS: improved at all 60 leads |
| `tp` | 1.545 / 4.015 / +0.439 | 1.255 / 2.709 / +0.192 | 2.700 | 32.53% | PASS continuous error at all 60 leads; see rain-event caveat |

The physical constraint has no effect on signed/non-constrained targets. On
the historical test it eliminates invalid values without worsening aggregate
RMSE: `ssr` invalid counts RAW/MOS/constrained = 2,462 / 55,545 / 0; `tp` =
7,962 / 27,817 / 0. Its purpose remains physical validity, not a claim of
universal statistical calibration.

The `ssr` lead-level finding is important: the minimum MOS RMSE skill is
extremely negative at lead 18 h because the raw error is near zero for some
night/transition situations. Seasonal aggregation is positive in all four
valid-time seasons, but it cannot erase that operational lead-specific
failure. Use the lead-level CSV/figure for any `ssr` use decision.

### Precipitation event result (`tp`, 0.1 kg m**-2 per 6 h)

| Method | POD | FAR | CSI | Frequency bias | ETS | Wet-event amount MAE | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| RAW TIGGE | 0.778 | 0.229 | 0.632 | 1.009 | 0.308 | 2.316 | Reference |
| MOS | 0.953 | 0.381 | 0.601 | 1.538 | 0.106 | 1.685 | Mixed / FAIL for CSI and ETS versus RAW |
| MOS constrained | 0.953 | 0.381 | 0.601 | 1.538 | 0.106 | 1.676 | Same event classification; physical-invalid rate is repaired |

MOS detects more ERA5 wet events and improves wet-event amount MAE, but its
event overforecasting produces 131,595 false alarms versus 52,048 for RAW.
Therefore it is not valid to claim that MOS is uniformly better for rainfall
decisions merely because overall RMSE is lower.

The supplied artifact also contains a 500-replicate, 30-day-block bootstrap
of RAW-minus-operational-MOS MAE gains; all seven reported 95% intervals are
positive. It supports the aggregate historical comparison but is not a
substitute for Open Data validation.

## 5. Historical versus operational evidence status

| Claim | Result | Status | Evidence |
| --- | --- | --- | --- |
| RAW vs MOS error on historical TIGGE/ERA5 test | Calculated directly on 2,759,400 rows; aggregate RMSE lower for MOS for all targets | PASS with `ssr`/rain qualifications | P1 CSVs and figures |
| Physical validity of constrained historical `tp`/`ssr` | Invalid output count becomes zero | PASS | P1 summary CSV |
| Open Data IFS RAW vs MOS accuracy | 7 forecast runs exist, but no matching independent reference | NOT_EVALUATED | inventory CSV and PostgreSQL runtime inventory |
| Open Data IFS physical output validity | Covered by P0 replay, not by this skill experiment | PASS for final non-negative `tp`/`ssr` only | P0 report |
| Statement “MOS is more accurate than ECMWF Open Data” | Unsupported without independent paired evaluation | FAIL / prohibited | no Open Data verification sample |

This separation follows the core MOS idea of learning a statistical relation
between model-predicted variables and a predictand, but MOS skill is conditional
on the forecast model/product and verification sample. ([Glahn & Lowry,
1972](https://journals.ametsoc.org/view/journals/apme/11/8/1520-0450_1972_011_1203_tuomos_2_0_co_2.xml))
Published MOS comparisons likewise evaluate by forecast period, location and
season rather than assuming one aggregate score transfers everywhere.
([Baars & Mass, 2005](https://doi.org/10.1175/WAF896.1))

## 6. Open Data collection and future matching procedure

No bulk download was started. The system already preserves each accepted Open
Data run in MinIO: the three native GRIB components and the combined
`model-input.grib2`, keyed by source, issue time and SHA-256-derived prefix.
It persists the source, run time, model/processing version, grid, valid time,
lead and explicit accumulation intervals in PostgreSQL. That is the correct
forecast side of a future experiment.

Before scoring Open Data, implement/approve a separate reference-acquisition
step that:

1. waits until a valid-time reference is available, then records its source
   version and retrieval time;
2. aggregates ERA5 accumulated fields to the *same preceding six-hour interval*
   as `tp`, `ssr`, and `str`, while pairing instantaneous variables at the same
   valid timestamp;
3. joins exactly on source/product, issue time, valid time, lead, latitude and
   longitude; rejects duplicated or partial identities;
4. freezes chronological train/validation/test windows with a 360 h purge;
5. scores RAW/MOS/constrained on the same rows and reports metrics by target,
   lead, valid-time season and precipitation threshold; and
6. keeps Open Data results in a separately labelled report and never merges
   them with TIGGE scores.

This is necessary because ECMWF operational evaluation itself uses a range of
verification statistics and treats precipitation separately; no single score
establishes user utility. ([ECMWF forecast evaluation](https://www.ecmwf.int/en/research/modelling-and-prediction/forecast-evaluation))

## 7. Limitations and decision

- ERA5 is a reanalysis reference, not local station truth. Grid-point scores
  do not prove farm-scale forecast utility.
- Only the frozen historical predictions are retained; raw historical
  train/validation partitions are absent, so no fresh independent re-training
  or alternative correction was attempted.
- The historical test has a complete calendar year of issue times but five
  months are absent from the wider source manifest; documented partition gaps
  remain a research limitation.
- `ssr` has lead-specific failures obscured by aggregate skill; rainfall event
  performance worsens for CSI/ETS despite better amount errors.
- No aligned Open Data–ERA5/station dataset exists locally, so operational
  skill, seasonal robustness and product-transition stability are
  `NOT_EVALUATED`.

**Decision:** retain the current model unchanged. Historical evidence supports
further research on its TIGGE/ERA5 domain, not an accuracy claim for ECMWF Open
Data IFS or a decision-grade agronomic release. Candidate retraining is not
justified until the separate Open Data verification dataset and gate above are
available.

## 8. Regression checks

| Check | Result |
| --- | --- |
| P1 evaluator unit tests | PASS — validates constraint scope, continuous metric sign and precipitation contingency accounting |
| Active project test suite | PASS — `132 passed, 1 skipped` via `python -m pytest -q tests` |
| Frontend production build | PASS — `npm.cmd run build`; existing bundle-size warning only |
| Unqualified root `pytest` | Still blocked by preserved archived historical tests importing intentionally removed `src.weather`; P1 did not restore or modify that superseded pipeline |
