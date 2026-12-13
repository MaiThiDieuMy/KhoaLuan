# Locked Phase4B surface-only controlled protocol

24/11/2026. Only existing ERA5 surface. All 60 leads to360h, all7 targets/18grid.
Hypotheses: neighbor states add information beyond own-grid history; longer L
may help or hurt. 2×3 controls: own vs orthogonal-neighbor input, L4/8/28.
One fixed TCN architecture width32/RF29/decoder64/Huber, same parameter count,
same train/validation/test origins and scaler, all three fixed seeds per arm.
Own control keeps neighbor feature slots inactive after normalization; no fake
zero observations. Boundary degree normalization, no wrap/regrid/extra domain.
Frozen Phase2 LightGBM and Phase3 TCN retained as reference, not retrained here.

18 fits, cap30epochs/patience5, AdamW lr.001/wd.0001, batch32/clip1; uniform full
train-origin exposure, same seeds/order in paired arms. Select by mean three-seed
full-validation MAE/train_scale; never seed/test-cell selection. Old test exposed,
exploratory only. No Phase5/6 reruns. No claim before real Kaggle results.

Before training: sealed inputs/source/model/control/tests/output protocol AND
measured runtime preflight must pass. Current matched evaluator is implemented and tested in training/weather_ai_surface/evaluation.py. Historical v1 blocker:
training gate deliberately false. Next executable implementation is paired
own/neighbor/history scoring, 30/60day calendar-origin block raw replicates,
all non-improvements, intensity/event metrics and reproducible PNG/captions,
then a NEW sealed input version. Do not flip the gate boolean manually.

Required results: all trial curves/failures/weights/optimizer/locks, validation
and test seed/mean predictions, exact canonical reference/cohort/masks/hashes,
MAE/RMSE/Bias/skill bytarget/lead/month/calendar-season/grid; same-case paired
nominal CI with multiplicity limitations; rain POD/FAR/CSI/ETS and NA reasons.
Seed means are point forecasts, not calibrated atmospheric distributions.
No production promote; no upper-air/D1/Aurora/soil/downloads.

## v2 acceptance decision (supersedes historical v1 gate text above)
Evaluator is implemented and small-fixture integration passed. Conditional GO for
the prepared surface study only AFTER real Kaggle preflight. No local training/full
evaluation. 18fits/full60leads retained. Complete outputs include saved predictions,
same-case metric tables, nominal paired block raw replicates, source hashes/NA,
curves/failures/PNG/report/export. Event CI is NOT_AVAILABLE and disclosed; do not
transfer MAE CI to CSI significance. No operational or Phase7/MOS approval.
