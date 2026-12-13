# Selected Surface L8_neighbor OOF — current handoff

**PREPARED_FOR_KAGGLE_SURFACE_OOF_ONLY**,24/11/2026. No AI-MOS or probability fit yet.

Attach exactly:
`.runtime/weather_ai_surface_ai_mos_oof/handoff_v1_20261124_attempt05/surface_l8_ai_mos_oof_v1_20261124_input.zip`

SHA256:`9ba3895513bb58d4afea23338eed3c514ec60f41d4ead46e958c44b00b4a8097`.
Use `weather_ai_surface_ai_mos_oof.ipynb` in this directory, GPU T4 and Internet,
Run All. Kaggle automatic ZIP extraction is supported; keep INPUT=None.

Current attempt05 also fixes test subprocess scope for Matplotlib fontconfig on
Linux; compared with attempt04 only the test payload changed, with no model or
dependency change. Real subprocesses are restored before rendering. Earlier
shuffled-batch/importlib fixes remain. Replace the attached old
input with this ZIP and import the current notebook again. It uses a new
workspace keyed by the new input-manifest hash, preserving failed logs, and
reuses the unchanged dependency runtime.68local fixture/regression tests PASS,
including actual worker preflight/fit/predict/seal/package on tiny synthetic CPU
tensors and epoch pause/resume. Sorted cohorts remain mandatory; shuffled batches
retain exact X/Y identity and QC checks. No scientific protocol or budget change;
GPU execution is not claimed from CPU fixture tests.

Cells run preflight → fit → predict → seal → package. Four folds2020–23,
one inner seed selects epoch then three prefix refits per fold:16fits maximum.
Mean uses the same three seeds as final L8_neighbor. Other five arms/old models
are not rerun. Prefix scalers/stopping/purge/keys/weights are recorded.

On pause download the printed checkpoint, reattach it with original input, set
CHECKPOINT to that path and keep the same RUN_ID. Epoch commits are verified and
resumed; completed sealed runs are verified/skipped. No new run ID just to export.

Download `weather_ai_surface_ai_mos_oof_results.zip` and
`weather_ai_surface_ai_mos_oof_results.checksum.json`. Completion must read
SURFACE_OOF_GENERATED_PENDING_ACCEPTANCE,5604origins and16fits. Preserve all
seed/mean/reference/keys,scalers,epoch receipts,curves and reload fixtures.
Acceptance precedes any correction/probabilistic fit; no operational approval.

Prepared support/reuse evidence and commands:
`reports/weather_ai/ai_mos_pipeline/surface_l8_oof_preparation_v1_20261124/`.
