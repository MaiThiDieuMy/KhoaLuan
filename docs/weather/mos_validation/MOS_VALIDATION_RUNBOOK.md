# Weather MOS validation runbook

## Purpose and safety boundary

This runbook validates a persisted ECMWF Open Data forecast run against the
active, checksum-validated MOS release. It does not download a new forecast,
change a release setting, retrain a model, or write RAG data. A replay updates
the same `ForecastRun` identity idempotently, so it is used only after the
operator has recorded the target run and import-job identifiers.

## Preconditions

1. Docker, PostgreSQL, MinIO and `weather-scheduler` are healthy.
2. The import job is already `completed` and its MinIO object is retained.
3. The active release validation has passed. Do not alter
   `WEATHER_MODEL_VERSION`, `configs/weather_model_release.json`, or model
   artifacts during validation.
4. Record the run ID, job ID, object path, source, issue time and processing
   version before replaying.

## Read-only inspection

```powershell
docker compose exec -T postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "SELECT run_id, run_time, source, model_version, processing_version, status FROM forecast_runs ORDER BY run_time DESC;"
docker compose exec -T postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "SELECT job_id, status, object_path, run_time FROM forecast_import_jobs ORDER BY created_at DESC;"
```

Use the API contract exactly; `start` and `end` are required:

```powershell
Invoke-RestMethod "http://localhost:8000/api/weather/overview?latitude=13.77&longitude=109.22&start=2026-11-02T00:00:00Z&end=2026-11-17T00:00:00Z&hours=72"
```

## Controlled replay

Replay only a known persisted job. This writes the same run/value identities
and adds or refreshes audit flags; it does not fetch from ECMWF.

```powershell
docker compose exec -T weather-scheduler python -c "from app.core.database import SessionLocal; from pipelines.weather.import_forecast import ForecastImportPipeline; s=SessionLocal(); r=ForecastImportPipeline().run_job(s, '<JOB_ID>'); print(r.run_id, r.status); s.close()"
```

Verify the job and run return to `completed` / `ready`. If the replay fails,
stop there and retain the error plus the raw object path; do not delete rows or
launch a backfill.

## Generate validation CSVs

```powershell
docker compose exec -T weather-scheduler python -m pipelines.weather.validation --run-id <RUN_ID> --output-dir /tmp/mos-validation
docker cp agro-weather-weather-scheduler-1:/tmp/mos-validation/. docs/weather/mos_validation
```

The CSV meanings are:

- `negative_outputs.csv`: every negative `tp`/`ssr` raw input or unguarded MOS
  result, including correction, local interval and final guarded value.
- `feature_compatibility.csv`: all 15 ordered model predictors. Metadata and
  replay parsing can pass while distribution compatibility remains `UNKNOWN`.
- `model_comparison.csv`: historical artifact metrics are marked
  `REPORTED_NOT_REPRODUCED`; operational rows are not performance metrics
  without aligned ERA5/station observations.

## Restore/retrain decision gate

The zero-lower-bound guard is a physical validity repair, not retraining and
not a proof of skill. Do not train a candidate or promote any release until a
separate, time-aligned Open Data IFS + ERA5/station dataset has been assembled
with matching accumulation intervals, grids and independent train/validation/
test windows. Compare raw, current MOS, guarded MOS and candidate models on
that held-out data, report MAE/RMSE/bias/physical-invalid rate by target and
lead, then obtain an explicit release decision.
