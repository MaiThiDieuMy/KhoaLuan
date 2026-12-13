# Full Weather AI roadmap

Ngày **22/11/2026, Asia/Saigon**. Completion của phase nghiên cứu không là phê
duyệt vận hành. Không bỏ, đổi tên, gộp hoặc ngầm hoàn tất các phase tương lai.

| Phase | Nội dung | Trạng thái |
|---|---|---|
| Phase 0 | Data Audit | COMPLETED |
| Phase 1 | ERA5 Surface Dataset | COMPLETED |
| Phase 2 | ML Baselines | COMPLETED |
| Phase 2B | Rainfall & SSR Research | COMPLETED |
| Phase 2C | Decision Policy & Calibration | COMPLETED |
| Phase 3 | Surface TCN | COMPLETED — accepted offline research; no operational approval |
| Phase 3B | Early ECMWF RAW/MOS V14 benchmark | PREPARATION |
| Phase 4A | Multi-level Data Readiness, Aurora & Initial-State Feasibility | COMPLETED |
| Phase 4A.1 | Pressure-Level Pilot Acquisition | PAUSED_WAITING_FOR_CDS — local polling stopped by user; CDS jobs retained |
| Phase 4B | Multi-level Kaggle Training | PENDING FULL DATASET |
| Phase 4C | Aurora | CONDITIONAL / NO-GO |
| Phase 5 | MOS/Bias/Residual Correction for independent AI forecast | PLANNED; only retain improvements supported by validation and tests |
| Phase 6 | Full Probabilistic Forecasting: P10/P50/P90, rain occurrence/amount, calibration, Brier/CRPS/coverage, uncertainty | PLANNED |
| Phase 7 | Full benchmark: Persistence/Climatology, LightGBM, TCN, multi-level, AI+MOS, ECMWF RAW, MOS V14 | PLANNED |
| Phase 8 | Operational initial-state ingestion, ERA5T verification, MLOps, model registry/retraining, self-host API | PLANNED |

MOS V14 production và Agricultural RAG giữ nguyên cho tới operational release
gate được chấp thuận riêng. Phase2C event calibration và seed variability Phase3
không thay thế nghiên cứu phân phối xác suất/CRPS đầy đủ của Phase6.
