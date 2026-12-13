# Full Weather AI roadmap — Phase5A.1

Ngày22/11/2026, Asia/Saigon. Completion offline không là operational approval.

| Phase | Content | Status |
|---|---|---|
| 0 | Data Audit | COMPLETED |
| 1 | ERA5 Surface Dataset | COMPLETED |
| 2 | LightGBM baselines | COMPLETED offline |
| 2B | Rain/SSR | COMPLETED offline |
| 2C | Rain policy/calibration | COMPLETED offline |
| 3 | Surface TCN | COMPLETED offline |
| 3B | RAW/AI benchmark | COMPLETED offline; MOSV14 lineage BLOCKED |
| 4A | Multi-level readiness | COMPLETED |
| 4A.1 | CDS pressure pilot | PAUSED_WAITING_FOR_CDS |
| 4B | Multi-level Kaggle | PENDING DATA |
| 4C | Aurora | CONDITIONAL NO-GO |
| 5A | Correction readiness | COMPLETED |
| 5A.1 | Chronological OOF | CURRENT — PREPARED_FOR_KAGGLE, not generated yet |
| 5A.2 | Independent OOF acceptance | PLANNED |
| 5B | Independent AI MOS/Bias/Residual | BLOCKED pending accepted OOF |
| 6 | P10/P50/P90, rain probabilities, Brier/CRPS/coverage/calibration | PLANNED |
| 7 | Full ECMWF RAW/MOSV14/AI benchmark | PLANNED |
| 8 | Initial atmospheric analysis, ERA5T verification, MLOps, registry/retraining, self-host | PLANNED |

MOSV14 production and Agricultural RAG unchanged. No soil inputs. No CDS
poll/download/resume. Independent AI keeps historical states → future states;
future ECMWF forecasts are not inputs. Weather + RAG + Farm Context → Decision Engine.
