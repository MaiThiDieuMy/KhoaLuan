# Phase6B execution binding — v1, 23 November2026

This document implements the frozen Phase6A protocol; no scientific scores exist
at preparation time. Seed, roles, thresholds, head grid, support rules, stopping,
losses, tie1e-12 and72/40 fit caps are unchanged. P4 targets are unconditional
on rain occurrence and conditional on historical features, including exact zero.
The gamma objective supplies E[Y|Y>0], including trace; it is not a fitted full
gamma distribution. Pi=P(Y>0) is distinct from P(Y>=.1).

## Coherence resolution explicitly approved by the user

The user selected **keep old selection, add joint-PAVA diagnostic**. Primary bank
selection uses equal-weight PAVA on four positive thresholds and their mean
Brier/P0 ratios. Positive-occurrence calibration is selected separately. Preserve
raw and calibrated probabilities and the four-threshold projected banks. The
selected pi and selected four-threshold stream may cross each other. They are
not represented as a single coherent joint survival function.

`selected_joint_diagnostic.npy` applies equal-weight PAVA to the five selected
probabilities, ensuring pi>=P.1>=P1>=P5>=P10. This required coherence arm is secondary;
it never changes primary bank/model/policy selection. Before/after counts and
scores are both retained. P5 full distribution uses the separately selected pi
and positive conditional mean, with its own derived coherent probabilities.
No extra trained candidate or additional tuning is introduced.

## Fit and fallback implementation

Natural uniform sampling without replacement is deterministic by fold/head/history/
role, at most180k/40k cases. Positive-mean sampling is uniform within Y>0. Save exact
case IDs and decode them only within the declared role. Recheck the registered
class/day guards on both sampled fit and tune pools. Insufficient support or an
empty tune pool causes the registered P0 fallback, with no hidden resample.
Quantile heads are not converted into positive-only quantiles.

Unsupported classifier -> prefix P0 event probability. Unsupported positive mean
-> positive prefix conditional mean, fail closed if it has no support. Calibrator
support includes origin-days and valid-days; global only, no tiny cell fitting.
Isotonic uses grouped ties, weighted PAVA and linear interpolation of knots.
Insufficient support/diversity/separation/nonconvergence is recorded. Isotonic
reuses eligible Platt, then identity; reusing a fitted Platt is not a new fit.

Selected models retain their tune-selected stopping iteration and original fit
prefix; no tune refit. All72 registered trial slots must be present even when
some are FALLBACK rather than scientific fits. Fallbacks have no fake learning curve.
Per-trial seed, parameters, native loss, sampled identities and receipts are saved.

## Cohorts and baselines

Four outer years2020–23 share L28/H60 completeness,18 grids, six-hour interval
(valid-6h,valid], mm/6h and exact canonical reference. Prefix P0 uses the unique
state indices frozen in Phase6A, with month/hour/grid fallback hierarchy. It is a
complete empirical CDF, not three quantiles. Base/calibration/policy labels remain
separate, purge checks use maximum label time, and observed history overlap is
disclosed. Final2024/2025-26 never selects a new candidate.

Cached B2_OOF/TCN_mean rainfall is extracted from accepted Parquet with full key,
unit, mask, interval, reference, source hash and cutoff checks, preserving float32
forecasts. Only these rainfall arrays are staged, not211M-row source Parquet.
Point replicas have a different training prefix; this is not a compute-matched
architecture comparison. Existing R1/2C and RAW tables are historical replay
evidence only, copied with provenance; they are not new OOF or jointly ranked
with a different cohort. MOSV14 lineage remains blocked.

## Metrics, uncertainty and reporting

Use the Phase6A metric dictionary. Probability metrics have dimensionless units;
amount/pinball/CRPS use mm/6h. Bias=forecast-reference. Zero denominators yield
numeric blank with NOT_AVAILABLE and full counts, including no-warning FAR.
Coverage reports both strict and weak inequalities for zero atoms. AP groups
probability ties and is not trapezoidal PR-AUC. Diagnostic outer logistic fits
are never calibration transforms used for predictions.

Primary paired calendar bootstrap:64 Brier cells and16 full-CDF CRPS cells,
30/60-day blocks,2000 replicates, stable key seeds, all grids/leads of an origin
kept together. Keep the calendar axis, gaps as empty dates and truncate only the
last sampled block to the original calendar length. This fixes the resample
population size without concatenating gaps. Nominal95% intervals are unadjusted;
no iid row bootstrap, p-value claims, confirmatory CI signs or outer winner changes.
Event CI and other secondary CI are NOT_AVAILABLE in this fixed primary budget;
event/amount/quantile comparisons remain descriptive with counts.

Preserve all raw/coherent arms, mu/pi, full empirical support indices, references,
keys, trials, curves, locks, metrics, undefined metrics and bootstrap raw records.
Scientific PNG rendering/reproduction runs only on Kaggle. Local prep performs no
scientific rendering, evaluation or training. Synthetic software fixtures are
labelled as tests and never appear in experimental metric tables.

## Gates and safety

Runtime: isolated binary Python3.10–3.13,4threads, no Torch/GPU requirement.
Preflight measures memory/disk after install;8GiB RAM minimum. Disk reserve derives
from actual role counts and output planes, remaining outputs, two copies for
checkpoint/export, metadata allowance and4GiB safety. This is a conservative plan,
not a measured peak. Checkpoint/resume same input/RUN_ID; no scope reduction.

Worker stages are idempotent with checksummed commits. Fits commit per trial;
unfinished prediction partitions may restart without retraining committed models.
Unexpected failures retain timestamps, traceback and logs; no logged failure does
not establish zero historical attempts. The original Kaggle package is immutable.

Trusted import never executes downloaded Python/pickle. Verify bounded ZIP names,
source/config/input lineage, exact original references and cached point baselines,
all probability/quantile constraints and small text-weight/CDF fixtures, saved
metric counts and figure CSV/DPI provenance. Windows cleanup must finish exit0.
Import status remains pending independent scientific review; no operational GO.

Full roadmap is copied from Phase6A with Phase6B CURRENT PREPARATION. All seven
weather targets remain visible; this rain-only experiment does not complete
probabilistic forecasts for2t/2d/10u/10v/SSR/STR. CDS stays paused; no soil inputs,
downloads of weather data, production MOSV14/RAG changes or15-day operational claims.
