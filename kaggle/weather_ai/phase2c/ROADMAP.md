# Full Weather AI roadmap

Current acceptance status, **22/11/2026 Asia/Saigon**. Original preparation and
Kaggle source snapshots retain their historical wording; this current roadmap
does not overwrite those immutable artifacts.

| Phase | Scope | Status |
|---|---|---|
| 0 | Data Audit | completed |
| 1 | ERA5 State Dataset | completed |
| 2 | ML Baseline | completed |
| 2B | Rainfall & SSR | completed |
| 2C | Decision Policy & Calibration | completed — accepted offline research, not operational approval |
| 3 | Surface TCN | planned |
| 4 | Multi-level Forecasting & Aurora feasibility | planned |
| 5 | MOS/Residual Correction of AI forecast | planned |
| 6 | Probabilistic Forecasting P10/P50/P90, uncertainty, CRPS | planned |
| 7 | Full ECMWF RAW/MOS V14/AI benchmark | planned |
| 8 | Operational initial state, MLOps and self-host | planned |

MOS V14 production stays unchanged. Phase 2C targets rainfall event probabilities;
it does not replace the complete probabilistic study in Phase 6. Completion of
0/1/2/2B means the scoped research artifacts were accepted, not operational skill.
