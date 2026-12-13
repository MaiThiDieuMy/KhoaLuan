# File layout and migration record

```text
frontend/                  React/Vite interface
backend/                   FastAPI, SQLAlchemy models and Alembic migration
pipelines/weather/         isolated model import and ECMWF GRIB adapter
pipelines/knowledge/       isolated document ingestion and archive bridge
artifacts/weather/         supplied trained model plus immutable metadata
configs/                   crop scope and verified weather contract
data/weather/geography/    retained geographic source data
archive/                   superseded research/acquisition code, not runtime
infra/                     Dockerfiles, reverse proxy and Postgres init
docs/                      architecture and contracts
tests/                     active automated checks
```

Moved without deletion:

- Root weather model files, metric tables and figures moved to
  `artifacts/weather/`. The binary model, prediction parquet and generated
  metric/figure outputs are ignored by Git.
- Historical TIGGE/ERA5 scripts and their former test moved from `src/weather`
  to `archive/weather_training_pipeline/`. They are preserved as research
  provenance; the active path is `pipelines/weather/`.
- Former RAG discovery/crawling scripts moved from `src/agri_rag` to
  `archive/agri_rag_acquisition/`. They are not called by ingestion.
- `config/crops.yaml` moved to `configs/crops.yaml`; the research contract is
  `configs/weather_contract.yaml`.

The existing ignored `data/agri_rag/archive/` is left in place. The optional
archive bridge queues only records marked `ACCEPTED`; it does not re-enable old
crawlers or trust unreviewed/rejected documents.
