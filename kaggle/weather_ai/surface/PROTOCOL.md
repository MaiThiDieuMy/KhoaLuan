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
measured runtime preflight must pass. Current matched evaluator is NOT_AVAILABLE:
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
