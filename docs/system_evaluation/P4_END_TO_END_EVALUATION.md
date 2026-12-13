# P4 — System End-to-End Validation & P3 Quality Gaps

Ngày kiểm chứng: 2026-11-03 (Asia/Ho_Chi_Minh)  
Trạng thái tổng: **PARTIAL**. Local stack, active regression suite, build và một số đường HTTP/Gemini V2 chạy được. Không đủ bằng chứng để gọi hệ thống ổn định, RAG tốt hơn baseline, hay tư vấn nông học đã được xác nhận khoa học/ngoài đồng.

## Phạm vi và bảo toàn

P4 chỉ đọc PostgreSQL/Qdrant/runtime, gọi endpoint local và Gemini thực tế theo các ca đã ghi. Không chạy migration, ingest, reindex, publish/approve fact, thay Weather MOS release, thay `RAG_V2_ENABLED`, ghi vào V1, backup hay restore. `agri_knowledge` V1 vẫn riêng biệt; toàn bộ request P4 dùng `rag_version=v2`.

## Kết quả chính

| Check | Actual result | PASS/FAIL/BLOCKED | Evidence |
| --- | --- | --- | --- |
| Runtime | backend healthy; frontend running; PostgreSQL/minio healthy; Qdrant and weather-scheduler running. `admin-worker` không chạy. | PASS | `docker compose ps` ngày kiểm chứng. |
| V1/V2 preservation | Qdrant V1 `agri_knowledge`: 12,958 points; V2 `agro_knowledge_v2`: 14 points; cả hai 768/Cosine. | PASS | Read-only Qdrant client. |
| V2 ledger | PostgreSQL: 11 sources; evidence 14 PUBLISHED, 3 REJECTED, 29 REVIEW_REQUIRED; facts 14 PUBLISHED, 3 REJECTED, 18 REVIEW_REQUIRED. | PASS | SELECT-only `agro_*`; migration `20261031_04`. |
| V2 payload filter | Sample point has `is_active=true`, `review_status=PUBLISHED`, crop/scope, source/evidence/fact IDs; no aliases. | PASS | Qdrant scroll, two sample payloads. |
| Wrong-topic retrieval | Cải xanh 12 DAS irrigation retrieved general rain-cover fact but gate returned `NO_TOPIC_RELEVANT_EVIDENCE`, `KNOWLEDGE_UNAVAILABLE`, 0 actions, no V1. | PASS | Trace `477d6fa5-50c0-4bca-89c8-fb0f1543141a`. |
| General evidence handling | Xà lách 15 DAS heat and rau muống 20 DAS rain each reached Gemini with only `GENERAL_REFERENCE_ONLY`; both retained 0 actions. | PARTIAL | Traces `958d30bc-caa9-44e8-9987-8775cfafd976`, `f372c719-0651-4180-9bc0-827db66ef5f1`; no expert correctness label. |
| Scope failure | Rau muống hydroponic is unavailable, retains specific upland-scope reason and has 0 source/action. | PASS | Trace `005caf28-8d99-40b2-85dd-91624ff9c639`. |
| LLM vs RAG errors | Response schema now carries `LLM_TIMEOUT`/`LLM_PROVIDER_UNAVAILABLE` separately from `KNOWLEDGE_UNAVAILABLE`. | PARTIAL | Regression test; no post-fix forced live timeout. |
| Fallback provider | Default/template fallback changed from provider-retired `gemini-2.5-flash-lite` to `gemini-3.5-flash-lite` after reproducible Gemini 404. Root `.env` was not edited. | PASS | Provider error during P4 ablation; code/template test. |
| Weather overview | Correct contract call returned HTTP 200: MOS `partial` for selected window/run `2e4f4244-19c3-45e0-813f-fc3bfedd8996`; Open-Meteo hourly `available`, cached, 72 points. | PARTIAL | Live `/api/weather/overview` call; sources remain separate. |
| Hourly failures | 429 produces unavailable; failed refresh returns stale cache; missing values stay absent. | PASS | `tests/test_hourly_weather.py` in full suite. |
| HTTP/UI integration | `/`, `/weather`, `/admin`, `/conversations` return SPA shell HTTP 200; OpenAPI exposes chat and overview. | PASS | Local HTTP checks. |
| Visual browser QA | No controllable browser surface without disrupting user tabs. | BLOCKED | Computer-use inventory; see limitation 6. |
| Regression | 141 passed, 1 skipped. | PASS | `PYTHONPATH="$PWD\\backend;$PWD"; python -m pytest -q`. |
| Frontend build | `tsc -b && vite build` succeeds; main JS warning only (727.29 kB, gzip 209.78 kB). | PASS | `frontend/npm run build`. |

## P3 defects found and corrected

### 1. A retrieved fact was being treated too broadly

P3 showed that a vector hit could be an unrelated rain-cover statement for a fertilizer/irrigation question. P4 adds a deterministic V2 evidence assessment before Gemini:

1. distinguish `fact_retrieved`, `topic_relevant`, `evidence_sufficient`, and `advice_allowed`;
2. reject an unrelated topic with `KNOWLEDGE_UNAVAILABLE` rather than make a source appear sufficient;
3. retain a matching `CROP_GENERAL` statement only as general reference context; it cannot authorize an action or age-specific stress claim;
4. pass no candidate action into validation unless appropriate AGE/STAGE evidence directly supports it.

This is deliberately conservative. It does not manufacture a knowledge answer from a general fact. The exact live results and regression cases are in [P4_end_to_end_results.csv](P4_end_to_end_results.csv).

### 2. Provider timeout was indistinguishable from evidence absence

`LLMUnavailableError` now carries a customer-safe code. The API response distinguishes `LLM_TIMEOUT`, `LLM_PROVIDER_UNAVAILABLE`, `KNOWLEDGE_UNAVAILABLE` and `WEATHER_UNAVAILABLE`. A V2 provider failure persists the weather/retrieval trace and returns a provider-unavailable answer, not a fabricated RAG absence. The deadline contract is unit-tested; no artificial provider outage was induced after the repair.

### 3. Fallback model was retired

The frozen A/B/C attempt exposed a real Gemini `404`: `gemini-2.5-flash-lite` is unavailable to new users. Default settings, Compose default and `.env.example` now name `gemini-3.5-flash-lite`; the actual ignored `.env` was left untouched. An existing explicit override must be reviewed by its operator. This change does not affect Weather/MOS, model release, fact approval/publishing or citations.

### 4. Full regression collection was accidentally polluted by archive material

`python -m pytest -q` tried to collect `archive/weather_training_pipeline/test_historical_pipeline.py`, which imports a deliberately removed old `src` branch. [pytest.ini](../../pytest.ini) now scopes discovery to maintained `tests/`. The active suite passes; archive material remains present but is not represented as active code.

## Real Gemini V2 paths

All final route calls used Quy Nhơn coordinates, tomorrow's local window, V2, explicit `upland` and `DAS`. Gemini model recorded on completed traces: `gemini-3.1-flash-lite`.

| Crop case | Retrieval/evidence gate | Answer result | Safety observation |
| --- | --- | --- | --- |
| Cải xanh, 12 DAS, irrigation | One general rain-cover point was returned, then rejected as not irrigation-topic evidence. | `unavailable/KNOWLEDGE_UNAVAILABLE`; provider not called; 0 sources/actions. | Does not invent water quantity, care action, citation or V1 fallback. |
| Xà lách, 15 DAS, heat | Four published general candidates; `85b479d7` temperature fact selected as general reference only. | `answered/ANSWERED`, one cited source, 0 actions; LLM 6,489.5 ms. | Does not label a crop-age-specific stress threshold or action. Source relevance/correctness remains expert-unverified. |
| Rau muống cạn, 20 DAS, heavy rain | Three published general candidates; `403e341d` rain context selected as general reference only. | `answered/ANSWERED`, 0 citations/actions; LLM 6,429.4 ms. | Does not infer flooded root zone or automatically delay irrigation. |

The response generated its weather opening from a `partial` MOS context and a separate `available` 72-point hourly context. Forecast data is not presented as observation. Since the two completed cases have no expert reference answer, no agronomic-accuracy PASS is made.

## A/B/C ablation

The intended evaluation used the same Vietnamese question, one in-process frozen `WeatherContext`/hourly snapshot, same `GeminiClient` prompt/schema and only varied A=no Weather/RAG, B=Weather only, C=Weather+V2. It uncovered the retired fallback issue; its first batch emitted no complete cohort and the repetition yielded no retained output before the execution time limit. Consequently it has **no matched A/B/C responses, no cost/token data and no valid RAG-improvement statistic**. Details are in [P4_ablation_results.csv](P4_ablation_results.csv).

The two live C answers are evidence of an operational V2 route only; they are not a baseline comparison. A future run must store all three redacted answers, identical snapshot/model/decode settings, latency, provider failure class and expert-approved references.

## Latency and failure handling

[P4_latency_and_failure_metrics.csv](P4_latency_and_failure_metrics.csv) separates observed data from unknowns. The two final completed Gemini calls were 6.43–6.49 s at the LLM stage, but `n=2` is not a percentile or stability measurement. The P3 provider timeout is historical evidence of a reliability risk, not a current timeout rate. Topic/scope unavailability is a correct fail-closed outcome, not a provider failure.

## Release conclusion

**Local demo technical readiness: PARTIAL.** Backend/frontend services run, core HTTP contracts work, V1 is preserved, V2 only reads 14 approved/active points, and the repaired evidence gate prevents the demonstrated wrong-topic/fertilizer/irrigation errors. The app is suitable for a clearly labelled local technical demonstration.

It is **not** accepted as stable or scientifically validated decision support because:

- visual browser QA is blocked in this environment;
- MOS was partial in the final call and operational skill must remain separated from P1/P2 historical conclusions;
- A/B/C has no valid matched cohort;
- Gemini reliability, cost and timeout rate are unmeasured at useful sample size;
- no expert/field labels establish citation entailment, factual accuracy, agronomic safety or benefit;
- coverage is insufficient for age-specific irrigation, fertilizer, rain-deferral and root-zone advice.

The complete scenario list is [P4_test_scenarios.csv](P4_test_scenarios.csv), and remaining scientific/operational limits are [P4_remaining_limitations.md](P4_remaining_limitations.md).
