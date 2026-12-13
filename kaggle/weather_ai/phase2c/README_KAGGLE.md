# Phase 2C — Kaggle-first rainfall policy and calibration

**RESULTS_IMPORTED_AND_VERIFIED**, ID `phase2c_kaggle_v1_20261122`, accepted
22/11/2026 Asia/Saigon. [Receipt](../../../reports/weather_ai/phase2c/phase2c_kaggle_v1_20261122/import_receipt.json)
and [scientific review](../../../reports/weather_ai/phase2c_reviews/phase2c_kaggle_v1_20261122/results_interpretation.md).
The steps below reproduce the historical preparation/run; never overwrite an
accepted experiment or use the already-viewed test to reselect policies.
Read [PROTOCOL.md](PROTOCOL.md) and [full roadmap](ROADMAP.md). MOS V14/RAG unchanged;
no soil inputs or new weather acquisition.

## Source responsibilities and paths

| File/path | Responsibility |
|---|---|
| `pipeline.py` | Frozen registry/input hashes, prepare/verify, notebook, worker/checkpoints, local tests, safe importer |
| `config.json`, `PROTOCOL.md`, `ROADMAP.md` | Locked design, seeds/support/budget/roles/costs and all phases0–8 |
| `weather_ai_phase2c.ipynb` | Run All entry point, stdlib bootstrap, isolated dependencies, stage logs |
| `training/weather_ai_phase2c/experiment.py` | Calibration fits, chronological selection, P0/P1/P2/P3 export, trusted inference |
| `training/weather_ai_phase2c/evaluation.py` | P4 rankings, scoring/CI/ablation/12figures, separate Phase2B rerender, reproduction/export/preparation report |
| `tests/test_weather_ai_phase2c.py` | Tiny synthetic software fixtures, no local weather experiment |
| `reports/weather_ai/baselines/phase2c_frozen_v1_20261122/` | Pinned Phase2/2B artifacts, old calibration/cutoffs, cohorts and archives |
| `.runtime/weather_ai_kaggle/phase2c_upload_v2_20261122/` | Payload + input ZIP + checksum + verification |
| `reports/weather_ai/phase2c_preparation/<id>/` | Local preparation evidence; not Kaggle results |
| `reports/weather_ai/phase2c/<id>/` | Future immutable downloaded result and receipt |
| `artifacts/weather/research/weather_ai/phase2c/<id>/` | Future research policy/calibration/weights; never production |

The input includes both full accepted experiments, probabilities, references,
models, case keys, original CSVs/renderer and source dependencies. It does not
require the notebook from the previous Kaggle session. ERA5 schema/manifest and
Phase1 report are included; no raw GRIB/NetCDF is uploaded.

## Reproduce preparation locally — no fitting/evaluation

```powershell
python kaggle/weather_ai/phase2c/pipeline.py freeze
python kaggle/weather_ai/phase2c/pipeline.py notebook
python kaggle/weather_ai/phase2c/pipeline.py local-tests
python kaggle/weather_ai/phase2c/pipeline.py prepare .runtime/weather_ai_kaggle/phase2c_upload_v2_20261122
python kaggle/weather_ai/phase2c/pipeline.py verify-input .runtime/weather_ai_kaggle/phase2c_upload_v2_20261122/payload
python kaggle/weather_ai/phase2c/pipeline.py verify-archive .runtime/weather_ai_kaggle/phase2c_upload_v2_20261122
python kaggle/weather_ai/phase2c/pipeline.py preparation-report reports/weather_ai/phase2c_preparation/phase2c_kaggle_v1_20261122_handoff_v2
```

Existing versions refuse overwrite. For changed code use a new upload/report
version and regenerate the notebook; do not replace bytes in a locked payload.
Before a new scientific run, create a new experiment ID/config and update constants
consistently. Do not make old test predictions become a new blind holdout.

## Kaggle steps

1. Create a **private Kaggle Dataset**, upload `weather_ai_phase2c_input.zip` from
   the upload directory above. Wait until ready. Keep the ZIP or its extracted
   contents; attach exactly one prepared version.
2. Import this folder's **weather_ai_phase2c.ipynb**, Add Input the Dataset.
3. Choose **Accelerator None / CPU**, **Internet On** for pinned binary wheels.
   No new weather data/weights downloaded. Runtime supports Python3.10–3.13 via
   accepted Phase2 venv profiles; no NumPy/Pandas downgrade in notebook kernel.
   Workers force MPLBACKEND=Agg and include wrapt to avoid previous Kaggle issues.
4. Keep INPUT_PATH=None (auto-detect ZIP or extracted root) or set the exact root
   under `/kaggle/input` when ambiguous. Keep EXPERIMENT_ID and config unchanged.
   `RUN_STAGE='all'`, `INSTALL_DEPENDENCIES=True`, `MAX_NEW_FITS=None`.
5. Run All. Verify input must PASS before fit. Need≥3GiB available RAM and≥7GiB
   free working disk after input installation. No GPU required; actual runtime
   performance/skill not measured during local preparation.
6. To slice calibration work, set MAX_NEW_FITS=8. Save/download checkpoint on pause.
   Fresh session: attach same input and checkpoint, set CHECKPOINT_PATH, use same
   code/config, RUN_STAGE='all' and MAX_NEW_FITS=None. No threshold/lead silently
   skipped. Failed markers and failed trial registry remain; do not delete them
   to relabel failed research as successful.
7. Wait for evaluation, block CIs, metric/PNG reproduction and layout-v2 export.
   Save Version / Save & Run All. A checkpoint is not a completed result.
8. Download **weather_ai_phase2c_results.zip** and
   **weather_ai_phase2c_results_checksum.json**. Inspect reports, limitations,
   non-improvements, support/fallbacks, title QA and all figures after download.
   The separate `phase2b_report_render_v2/` preserves CSVs and fixes title layout;
   original Phase2B figures are untouched. Human visual review is still required.

## After download — trusted import, no retrain/render

```powershell
python kaggle/weather_ai/phase2c/pipeline.py import "<results.zip>" --checksum "<results_checksum.json>" --dry-run
python kaggle/weather_ai/phase2c/pipeline.py import "<results.zip>" --checksum "<results_checksum.json>"
```

Importer verifies checksum, exact manifest/code/config/registry, probability and
policy schemas, cohort/reference hashes and saved-weight/saved-policy fixtures.
It never executes downloaded Python/pickle, recomputes full metrics or promotes.
ResearchPolicyPredictor loads exported calibrators/policies and frozen classifier
weights. `raw_from_history` accepts `[4,7,6,3]` ERA5-compatible history with strict
units/grid/QC/source; `replay(raw,frozen)` validates saved probability contracts.
P0 replay uses the original frozen final probabilities explicitly; fixture scopes
are separated so numerical tree tolerance is not confused with policy equality.

**GO** technical Phase2C acceptance. Local verification passed277 original files,
69,120 policy/calibration values and4,320 weight values (max raw difference0).
Kaggle log records27 passed/1skip/17warnings and16 metric tables/12PNG reproduction;
local review did not repeat full evaluation. **EXPERIMENTAL:** policy-only CSI gain
in12/16 grouped cells, but short>=10mm FAR83.04%; selected long-lead BSS all negative.
**NO-GO** operational rainfall use or production promotion. Phase3 preparation is
conditional on a new locked protocol/budget, retaining frozen baselines/cohort.
See review figure limitations; no claim all26 images are publication-ready.

## Full Weather roadmap

Phase0 Data Audit completed; Phase1 ERA5 State Dataset completed; Phase2 ML Baseline
completed; Phase2B Rainfall & SSR completed; **Phase2C Decision Policy & Calibration
completed (accepted offline research)**; Phase3 Surface TCN planned; Phase4 Multi-level Forecasting & Aurora
feasibility planned; Phase5 MOS/Residual Correction of AI forecast planned;
Phase6 Probabilistic Forecasting P10/P50/P90, uncertainty, CRPS planned;
Phase7 Full ECMWF RAW/MOS V14/AI benchmark planned; Phase8 Operational initial state,
MLOps and self-host planned. MOS V14 unchanged; Phase2C does not replace Phase6.
