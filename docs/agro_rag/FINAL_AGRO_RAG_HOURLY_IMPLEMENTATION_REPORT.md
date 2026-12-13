# Final implementation — Agro-RAG V2 + Hourly Weather

Ngày cập nhật: 2026-11-02 (Asia/Ho_Chi_Minh)

## Kết luận

**Hourly Weather: PASS cho implementation, test và smoke API thật.**

**Agro-RAG V2 release: BLOCKED đúng chủ đích.** Mười một sources, 46 evidence và 35 facts vẫn ở `REVIEW_REQUIRED`; không có reviewer approval, không có vector V2, không bật `RAG_V2_ENABLED`, và không có fallback V1 cho yêu cầu V2. Không có migration, ingest, reindex, publish, backup/restore, thay đổi `.env`, hay ghi PostgreSQL/Qdrant/MinIO trong lượt này.

| Component | Implemented | Runtime tested | Ready | Limitations |
| --- | --- | --- | --- | --- |
| Hourly Open-Meteo API | Yes | Yes: Compose HTTP `200`, 72 points, 17 insights | Yes | Provider/network can be unavailable; free endpoint terms apply. |
| Cache/retry/rate limit | Yes | Fixture tests | Yes | In-memory cache resets on backend restart; no shared cache added. |
| Interval contract | Yes | Fixture tests | Yes | Provider forecast, not on-farm observation. |
| Deterministic insights | Yes | Fixture + live payload | Yes | No invented crop threshold, ETc, irrigation amount, soil moisture or crop damage. |
| MOS + hourly overview | Yes | Contract/unit tests | Yes | MOS runtime can be missing independently of hourly source. |
| Chat/Gemini context and trace | Yes | Contract/unit tests | Conditional | No new live Gemini request was made; hourly is context, never an LLM calculation. |
| Weather/Admin UI | Yes | TypeScript production build | Conditional | Browser visual/click-through remains manual. |
| V2 review UI/gate | Retained and expanded before this pass | Prior V2 tests/inventory | Blocked | Needs qualified evidence and fact decisions. |
| V2 Qdrant publisher | Retained only | No publish run | Blocked | 0 vectors; approval + explicit publish gate required. |

## Runtime and preservation baseline

The existing preservation reports remain authoritative for V1:

- `docs/agro_rag/RUNTIME_AND_BACKUP_REPORT.md` records the verified V1 inventory, external backup and isolated restore drill.
- `docs/agro_rag/FACT_COVERAGE_AND_RETRIEVAL_REPORT.md` records the three-scope V2 facts and retrieval order.
- `docs/agro_rag/V2_REVIEW_AND_RELEASE_REPORT.md` records the direct MinIO audit and release gate.

The verified V2 baseline is unchanged: 11 sources, 46 evidence, 35 facts (`15 AGE_SPECIFIC`, `3 STAGE_SPECIFIC`, `17 CROP_GENERAL`), all `REVIEW_REQUIRED`; `agro_knowledge_v2` remains empty (768 dimensions, Cosine), while its payload indexes include `is_active`, `fact_scope`, and `stage_code`. The V1 collection and backup remain out of scope for all code paths added here.

## Hourly Weather implementation

### Endpoints and provenance

| Endpoint | Purpose | Writes |
| --- | --- | --- |
| `GET /api/weather` | Existing persisted MOS context, unchanged for compatibility | None |
| `GET /api/weather/hourly` | Open-Meteo hourly forecast only | None |
| `GET /api/weather/overview` | `{ mos, hourly }` as two independently sourced objects | None |

The hourly provider is `https://api.open-meteo.com/v1/forecast`, requested with `timezone=Asia/Ho_Chi_Minh`, default `forecast_hours=72` and bounded UI/API horizon of 168 hours. The response records both requested coordinates and the provider coordinates when supplied; a grid coordinate is not presented as a farm observation. The provider response did not identify a single underlying numerical model, so the API does not claim one.

`HourlyWeatherService` is read-only and uses the following configuration (all documented in `.env.example`; no credentials are required):

- `HOURLY_WEATHER_ENABLED`, `..._PROVIDER_URL`, `..._TIMEZONE`;
- default/max horizon, TTL and bounded in-memory cache size;
- timeout, retry count/backoff and process-local per-minute limit;
- `HOURLY_WEATHER_RAINY_HOUR_MIN_MM` (default `0.1 mm`) for an explicitly configured “rainy hour”.

Fresh cache hits do not call the provider. A timeout/5xx retry is bounded; a 429 is not retried. An expired cached response may be returned as `stale` with its limitation; no value is fabricated when no cache exists. Nulls, absent arrays and unequal array lengths remain unavailable field values, not zeroes.

### Timestamp and accumulation contract

All public timestamps are normalized to UTC. The UI displays `Asia/Ho_Chi_Minh` time.

| Variable family | Contract |
| --- | --- |
| `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`, `vapour_pressure_deficit`, `cloud_cover`, `weather_code` | Instant values at `valid_time`. |
| `wind_gusts_10m` | Provider hourly gust value; no claim of crop damage at canopy height. |
| `precipitation`, `precipitation_probability`, `rain`, `showers`, `et0_fao_evapotranspiration` | Explicit preceding-hour interval. `precipitation` is the total used for event/daily calculations. |
| `shortwave_radiation` | Explicit preceding-hour mean interval. |

The application never adds `precipitation + rain + showers`. Rain event labels say **interval boundaries**, not an observed instant of rain starting or ending.

### Deterministic insights

`backend/app/services/hourly_weather/insights.py` produces only source-data descriptions:

- contiguous rain intervals with interval boundary, total `precipitation`, hourly maximum and available probability;
- temperature minimum/maximum, with an explicit statement that these are not crop-age stress thresholds;
- maximum 10 m wind/gust, RH/VPD and radiation context;
- daily ET0 totals from hourly preceding-hour sums.

It does not calculate ETc (no approved Kc is available), irrigation volume, soil/root-zone water, crop stage, severity band or weather damage. A Crop-General V2 reference can still be presented only as `reference_comparison`; it cannot become `evidence_backed_risk` without compatible approved evidence.

## Chat, Gemini and Admin trace

`ChatService` fetches persisted MOS, hourly source and RAG independently. Failure of one weather source does not erase the other. Only the deterministic hourly insights, source, timezone, fetched time and limitations are sent to Gemini; raw hour arrays are not used as an invitation for the LLM to calculate weather facts. Prompt rules prohibit combining precipitation/rain/showers, turning hourly data into crop thresholds or uncited agronomic action.

`ChatResponse.hourly_weather` is separate from `ChatResponse.weather` (MOS). The durable operator trace stores `{ mos, hourly }` and summary telemetry (`status`, cache state, point count, missing variables, timing). The Admin chat QA screen shows crop/age/basis, retrieval scope, MOS presence, hourly state/point count/cache/missing variables, timings and trace ID. It does not expose a provider credential.

## Frontend

The Weather page now calls `/api/weather/overview`, retains the MOS panel, and adds a distinct 72-hour/5-day/7-day hourly panel. It includes:

- temperature/RH, total precipitation, 10 m wind/gust, and radiation/ET0/VPD charts;
- update time, cache/source state, provider grid coordinate, loading/error/partial/stale limitations and Open-Meteo attribution link;
- insight cards plus an hourly table that names accumulated/mean intervals;
- explicit distinction between MOS and Open-Meteo source; no inference of one source from the other.

## Files added or changed

| Path | Change |
| --- | --- |
| `backend/app/schemas/hourly_weather.py` | Hourly point, insight, source and two-source overview contracts. |
| `backend/app/services/hourly_weather/open_meteo.py` | Standard-library, read-only provider client. |
| `backend/app/services/hourly_weather/normalizer.py` | UTC, interval and null/unequal-array handling. |
| `backend/app/services/hourly_weather/insights.py` | Deterministic source-only event/extrema/ET0 descriptions. |
| `backend/app/services/hourly_weather/service.py` | Cache, retry, rate limit, unavailable/stale handling. |
| `backend/app/api/routes/weather.py` | Hourly and overview endpoints; legacy MOS endpoint retained. |
| `backend/app/services/chat/service.py`, `schemas/chat.py`, `services/llm/gemini.py` | Separate hourly context/trace and prompt restrictions. |
| `frontend/src/components/hourly-weather-panel.tsx` | Hourly display/charts/attribution/limitations. |
| `frontend/src/pages/weather-page.tsx`, `services/api.ts`, `types/index.ts`, `pages/admin-page.tsx` | Overview call, contracts and trace display. |
| `backend/app/core/config.py`, `.env.example`, `compose.yaml` | Non-secret hourly configuration. |
| `tests/test_hourly_weather.py` | Hourly contract, service and endpoint fixtures. |
| `README.md` | Current flow, source files, runtime configuration, inputs/outputs, status and next gate. |

No Alembic migration was required. No additional database, collection, bucket, vector, object or fact was created.

## Test evidence

Commands run from the repository:

```powershell
python -m pytest -q tests
# 125 passed, 1 skipped

Set-Location frontend
cmd /c npm run build
# PASS (TypeScript + Vite)
Set-Location ..

docker compose config --quiet
# PASS
```

`tests/test_hourly_weather.py` covers successful provider response, required query fields/units, Asia/Ho_Chi_Minh-to-UTC conversion, accumulation boundaries, null/unequal arrays, no double-counting of rain/showers, ET0 local day boundary, cache, timeout/5xx retry, 429, stale cached response, HTTP endpoint contract and Chat context separation. Existing V2 tests cover the requested ages (cải xanh 7/12/25 DAS; xà lách 5/15/30 DAS; rau muống cạn 10/20/30 DAS), AGE → evidence-established STAGE → GENERAL ordering, general-reference behavior and exclusion of `REVIEW_REQUIRED` facts/V1 fallback.

Real, read-only provider smoke through the rebuilt Compose backend:

```text
GET http://127.0.0.1:8000/ready -> { "status": "ready" }
GET /api/weather/hourly?latitude=13.77&longitude=109.22&hours=72
HTTP 200; status=available; cache_status=fresh; points=72; insights=17;
provider=open_meteo; timezone=Asia/Ho_Chi_Minh; missing_variables=0
```

The Compose runtime inventory at this verification point: `backend` was healthy; `postgres` and `minio` were healthy; `qdrant` was running. No worker/profile service was started. An earlier host-only TestClient smoke used a temporary process-local SQLite URL because the host Python lacks the PostgreSQL `psycopg` driver; it created no SQLite file and did not alter Compose data. A direct module smoke against the same live provider produced the same availability/point/insight result.

The live overview route also returned independently usable sources: MOS was `stale` with 88 persisted values, while hourly was `available` with 72 points; the two provenance identifiers differed. This confirms that a stale/MOS limitation does not suppress the separate hourly result.

## Release and remaining gates

1. **V2 reviewer decision is mandatory.** Audit proposals are not approvals. A qualified reviewer must decide source/evidence/fact records before the existing publisher can be considered.
2. **Publish remains explicit.** Only actually `APPROVED` facts may be published; then verify Qdrant vectors/payload/source citations and reject retrieval of `REVIEW_REQUIRED`/`REJECTED` records. Keep `RAG_V2_ENABLED=false` until acceptance.
3. **Browser check remains required.** Check the hourly charts, mobile layout, errors/stale state and attribution in a real browser before deployment.
4. **Gemini live retest is optional before release but was not repeated here.** Chat's hourly context/trace contract is unit-tested. A first manual PowerShell request was rejected before parsing because of client body encoding, and a corrected call did not reach the backend before the local tool deadline; no new Gemini completion was asserted in this report.
5. **Provider terms must be reviewed for deployment.** The free endpoint is appropriate only for this non-commercial thesis/prototype assumption; use a suitable service plan for other use and retain attribution.
6. **Deployment remains local only.** The rebuilt local backend passed `/ready` and the hourly endpoint. No public deployment, frontend container visual check, V2 release switch or worker was run in this task.

Therefore the combined release is **PARTIAL_READY**: hourly implementation is testable and working against the real API; V2 publication/end-user enablement remains correctly **BLOCKED** until human review and explicit release verification.
