# Agro-RAG V2 — review and release report

Date: 2026-11-02  
Status: **BLOCKED — awaiting explicit human review approval; no V2 release has been published.**

## Scope and non-actions

This pass inspected the existing V2 staging data and source extraction in
MinIO. It did not approve, reject, publish, reindex, delete, or change any
fact/evidence/source status. It did not enable `RAG_V2_ENABLED` or
`RAG_V2_WRITE_ENABLED`, start the backend or a worker, or write V1.

The proposal list below is loaded read-only by the Admin review screen from
`configs/rag_sources/agro_rag_v2_fact_review_recommendations.json`. It is not
a human decision and cannot change `REVIEW_REQUIRED`.

## Verified runtime inventory

| Component | Verified state | Release implication |
| --- | --- | --- |
| PostgreSQL | Running and healthy; `11` V2 sources, `14` source versions, `46` evidence, `35` facts. All source/evidence/fact review statuses are `REVIEW_REQUIRED`. | No source or fact satisfies publication eligibility. |
| MinIO | Running and healthy. The isolated `agro-rag/v2/` prefix has `29` objects: `14` raw source objects, `14` extracted-text objects and one release marker. | Raw and extracted provenance remains available for review. |
| Qdrant V2 | `agro_knowledge_v2`: `0` points, 768 dimensions, Cosine distance, no aliases. | Nothing can be retrieved from V2 at runtime. |
| Qdrant payload indexes | `crop_id`, `review_status`, `release_id`, `source_id`, `production_system`, `age_basis`, `is_active` (`bool`), `fact_scope` (`keyword`), `stage_code` (`keyword`). | The required filters are ready before any future V2 publication. |
| Writers/jobs | `admin-worker`, `pipeline` and `weather-scheduler` are exited; database has `0` V2 ingest runs in `running` or `queued` state. The one-shot commands in this pass were probes only. | No concurrent V2 writer was found. |
| V1 | The configured V1 collection remains `agri_knowledge`; the V2 collection is distinct. Existing external V1 backup/restore evidence remains the preservation baseline. | No V1 fallback or write was used. |

Relevant Docker data volumes at the time of inspection were
`agro-weather_postgres_data` (106.5 MB), `agro-weather_qdrant_data` (1.011
GB), and `agro-weather_minio_data` (4.566 GB). They remain the backup targets
documented in `RUNTIME_AND_BACKUP_REPORT.md`; no backup/restore was run here.

## Evidence verification

For every one of the 35 fact rows, the exact `AgroEvidence.statement` was
normalized for whitespace and searched in its source version's MinIO extracted
text. **35/35 matched**. These fact rows use 35 distinct evidence rows from 10
actual sources. This confirms source-text provenance; it does not itself prove
local applicability or turn a statement into a weather threshold.

The remaining staging inventory is:

| Scope | Count | Interpretation |
| --- | ---: | --- |
| `AGE_SPECIFIC` | 15 | Source-supplied DAS/DAT/DAP only. `DAP` incorrectly represented as `DAT` is proposed for rejection below. |
| `STAGE_SPECIFIC` | 3 | No DAS/DAT was fabricated. Retrieval can use one only after matching age-specific evidence establishes its stage. |
| `CROP_GENERAL` | 17 | Crop-wide reference/context, never an age-specific stress threshold. |

## Proposed fact decisions — not executed

Decision totals: **14 proposed APPROVE**, **3 proposed REJECT**, **18 proposed
NEEDS_MORE_EVIDENCE**. `APPROVE` means the statement, scope, locator and stated
limitations appear internally consistent; it is still not a reviewer approval,
and associated source/evidence rows remain `REVIEW_REQUIRED`.

| Fact ID | Evidence ID | Source | Proposal | Reason / weather usefulness |
| --- | --- | --- | --- | --- |
| `17e083a9-b77a-4ced-85b5-ba835fa99a1f` | `3f4b6ff7-ae3b-4cc5-859a-f68f3ea4d6f2` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | REJECT | Duplicate of retained germination draft `1d600baf`; no usefulness after deduplication. |
| `26da066d-bddf-4cb7-86a4-a9419c97b627` | `79dc1dfa-f81c-4b3a-8437-812431e8a9cb` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | REJECT | Duplicate of retained leaf-harvest draft `290c45e9`; no usefulness after deduplication. |
| `667dc293-6380-4472-b7a8-f5e3bcfd3613` | `86da1854-ac11-47a9-91c3-dcae1db88cca` | Lettuce saline-soil study, `fc5bd9bc-53a9-4d6e-815a-ddd490c9e5f2` | REJECT | Original says DAP but fact stores DAT; saline-soil RGR is not a weather/advisory threshold. |
| `17205f5c-0cb1-4147-aba1-53f958ec44a7` | `90523ade-92fe-44a5-b89a-f66580861fa6` | ICAR water spinach, `3be94722-6d09-4fb8-a105-17a3cd27edc2` | NEEDS_MORE_EVIDENCE | India DAS harvest window lacks Vietnam cultivar/season validation; lifecycle only. |
| `318f71de-63db-42be-aefa-e0df0a50e4a9` | `2ff820e2-87d6-4af4-aafc-5ab83962d58e` | ICAR water spinach, `3be94722-6d09-4fb8-a105-17a3cd27edc2` | NEEDS_MORE_EVIDENCE | Same limitation for the DAT harvest window; lifecycle only. |
| `1d600baf-242a-4aa7-a0d3-63e62c3c410c` | `be9c25d8-2ae3-465d-9018-ee8ffaa1f994` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | NEEDS_MORE_EVIDENCE | Exact DAS 0–5 statement, but no Vietnam cultivar/substrate validation; never a field stress band. |
| `290c45e9-7c54-4a4e-9ec0-85d7ff32faca` | `7161fbe9-e9b2-4416-93dc-9d2b09690c6d` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | NEEDS_MORE_EVIDENCE | Undefined “good conditions” and non-local cultivar prevent advisory use. |
| `0e6bbb56-66ac-4f39-80b4-5bdbdac7d6b9` | `342bcb90-27da-4b52-85bf-08a988333806` | NCSU leaf lettuce, `77e8916d-0cdd-45f4-93b7-e9aeae85d0e3` | NEEDS_MORE_EVIDENCE | DAS harvest window is not validated for Vietnam cultivar, season or market size. |
| `9357b606-eaf5-4696-b182-7f34ca8ff20e` | `b18e8bbc-9661-4a13-969a-e528f51eea1d` | NCSU leaf lettuce, `77e8916d-0cdd-45f4-93b7-e9aeae85d0e3` | NEEDS_MORE_EVIDENCE | Same limitation for DAT harvest window. |
| `0a82c821-380d-4ec8-80a5-800ce481988e` | `c6112030-1ceb-4f10-bc47-2c4c6b8e9eb8` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | NEEDS_MORE_EVIDENCE | Market-specific, non-local thinning harvest; no direct weather use. |
| `3234517a-4f34-438f-85bf-4415258b239d` | `5812df65-33a2-4291-9bb1-850f3bf5b939` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | NEEDS_MORE_EVIDENCE | 3–4 leaf transplant context lacks local nursery/cultivar validation; no weather threshold. |
| `61d27f83-8d08-4df7-a296-84cb4a3e8a89` | `ec142fee-556b-421b-9840-14f08ddfd755` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | NEEDS_MORE_EVIDENCE | DAT leaf-harvest observation needs local cultivar/market-size validation. |
| `4891ab99-f036-4b58-9ccb-4e87b838028b` | `c109b2e1-afe2-446a-a1b9-d130f12efb85` | TNU mustard study, `d1aa5617-4f12-4524-a1bd-a68f59b2094a` | APPROVE | Quoted Vietnamese DAS-2 protocol retains its trial limitation; low-value seedling-care context only. |
| `e25c5bd7-525d-4817-bac8-5785cbea8ade` | `e700935a-00f9-452e-97f0-6d1fb5fcc112` | TNU mustard study, `d1aa5617-4f12-4524-a1bd-a68f59b2094a` | APPROVE | Direct Vietnamese DAS-7 experiment checkpoint; low-value stage context only. |
| `0e310443-bc3b-42a8-9f33-4dc62d630e6e` | `34c39692-7c0a-48e3-aa7a-8de6ec0a33e3` | TNU mustard study, `d1aa5617-4f12-4524-a1bd-a68f59b2094a` | APPROVE | Direct Vietnamese DAS-35 experiment endpoint, not a general harvest recommendation. |
| `b27ece63-2da1-43f8-86e5-f7374997c5ad` | `143f380d-5b37-4146-b98f-53956a38a5c6` | Hanoi organic cải xanh, `cd55f10c-1392-45e1-a94c-d2a7e2796397` | APPROVE | Rainy-season condition is explicit and no rainfall trigger is fabricated. |
| `2c81a688-badd-443c-9b34-1988b557a06a` | `4aa30ab7-4bdf-4c44-b241-e9392e9fdf3d` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | NEEDS_MORE_EVIDENCE | Water-stress/early-flowering relation has no local or measurable water condition. |
| `68ee5896-ed36-4ae7-86c0-c9c2e6958ec8` | `63f5ceb6-e8c2-4cf2-9cbe-7f6949d98334` | Brassica juncea (PROTA), `87801b4d-794f-4831-9a87-95a2cea8d67d` | NEEDS_MORE_EVIDENCE | High-temperature flowering/yield relation lacks a local threshold and age scope. |
| `c37ab38b-9d14-49ca-9cca-1f5a862ba036` | `ec4997e1-d55c-40f3-bc11-c221cf447d60` | Da Nang rau muống, `5511d26c-bd71-4e70-badf-ca5c5e15f092` | APPROVE | Direct upland scope statement; general water-management context without invented quantity. |
| `41742392-e42c-4e98-a6df-916dd2737571` | `8678757a-cb75-4587-bc50-cbefda1982e5` | ICAR water spinach, `3be94722-6d09-4fb8-a105-17a3cd27edc2` | NEEDS_MORE_EVIDENCE | Temperature range needs Vietnam/Gia Lai validation before reference-comparison use. |
| `1ace45db-1fa8-4e10-9cae-e5373d293269` | `6554e11c-6630-429e-9980-c9f75cf3155d` | ICAR water spinach, `3be94722-6d09-4fb8-a105-17a3cd27edc2` | NEEDS_MORE_EVIDENCE | Broad rain/wind/light context lacks measurable conditions and local validation. |
| `f7c9b252-bf5e-40fc-9c73-7bd0111bdff2` | `a46e1a78-1f01-4e2e-a040-c3b169f45013` | ICAR water spinach, `3be94722-6d09-4fb8-a105-17a3cd27edc2` | NEEDS_MORE_EVIDENCE | Scope clarification only; no weather response or local production validation. |
| `403e341d-f52d-4d41-b308-aa4d5238aa5c` | `e2c2144c-5323-48ca-95e1-9ce88a3e6162` | Vietnamese rau muống guide, `15b30053-e5d5-4260-9d40-f8c06a822598` | APPROVE | Direct rainy-context raised-bed/drainage preparation; conditional and non-quantitative. |
| `63d02b2b-ab86-4362-a08b-7e1e52159d5e` | `1050d8e6-fc98-462f-b2d5-0c966b8dfdae` | Da Nang rau muống, `5511d26c-bd71-4e70-badf-ca5c5e15f092` | APPROVE | Direct 25–30°C general reference, explicitly not an age-specific stress band. |
| `722ff1be-7790-4b23-9e61-1096fa52c6cc` | `af8946cb-87e4-4689-a7df-9a43feefabc6` | Da Nang rau muống, `5511d26c-bd71-4e70-badf-ca5c5e15f092` | NEEDS_MORE_EVIDENCE | Rainy-season disease statement has no disease identity, condition or causal threshold. |
| `0ebfc471-d58a-4f1d-a096-74cbf227315d` | `1cb272ad-766b-40ea-ab89-562a7f8c08fb` | Da Nang rau muống, `5511d26c-bd71-4e70-badf-ca5c5e15f092` | APPROVE | Direct 4–5 leaf thinning; stage remains separate from DAS/DAT. |
| `99e0ddb4-f454-4d2d-b3a0-396f965ce18c` | `14551981-4baf-413b-8d3b-847d1f89c3f4` | NCSU leaf lettuce, `77e8916d-0cdd-45f4-93b7-e9aeae85d0e3` | NEEDS_MORE_EVIDENCE | Non-local bolting statement; dry soil cannot be inferred from weather forecast. |
| `98bb68c8-affb-423d-81bf-1b1ac13885b8` | `a7f027f5-ab0a-47a8-9c04-6b20e9ae9b41` | FAO Crop Water Needs, `b18975ba-140c-4013-a6e9-f35720bd0d49` | NEEDS_MORE_EVIDENCE | Indicative stage-duration table cannot resolve a plant stage from age alone. |
| `fd2bebc0-0911-401e-86bb-d85c5ddf6fd9` | `edb0018f-aecf-4811-9492-fdd2ff2e7a32` | FAO Crop Water Needs, `b18975ba-140c-4013-a6e9-f35720bd0d49` | NEEDS_MORE_EVIDENCE | Lettuce/Spinach Kc needs ET0 and independently established stage; not a local irrigation schedule. |
| `85b479d7-f81d-4b75-a2ac-69784551ba6e` | `0e600f12-a67d-41ee-8f07-1c6809cfdc1e` | Da Nang xà lách, `ed005e8e-db0e-4707-9ffa-dbf589d42a73` | APPROVE | Direct 15–25°C general reference; excludes age-specific stress inference. |
| `09dd608f-ba3b-477d-af0d-a9ecd4f74cf5` | `466bdcbb-06d2-40e1-a0dd-ebca96019020` | Da Nang xà lách, `ed005e8e-db0e-4707-9ffa-dbf589d42a73` | APPROVE | Direct moisture/no-flooding/RH context; soil state cannot be inferred from RH/rain. |
| `d3c569dd-f230-419f-becc-a3715a617cbc` | `76910c37-4183-4c7a-ab21-9edfea36fcb8` | Da Nang xà lách, `ed005e8e-db0e-4707-9ffa-dbf589d42a73` | APPROVE | Direct 10–12 hour/day light context; no radiation-stress conversion. |
| `05ca95c5-fbf4-462a-b444-6e5dcb28c7eb` | `33524973-e0a8-4875-a1b7-c43a5e868544` | Da Nang xà lách, `ed005e8e-db0e-4707-9ffa-dbf589d42a73` | APPROVE | Direct rainy-season protection context; a single rainy forecast does not prove season. |
| `d6c9cfcf-d40f-41a7-a1cc-bd4cccc359d4` | `1ccb02d6-53b2-4dc3-90e2-96323c970bd6` | Da Nang xà lách, `ed005e8e-db0e-4707-9ffa-dbf589d42a73` | APPROVE | Direct 2–3 true-leaf transplant stage; no age is manufactured. |
| `420b1aeb-43f2-4068-a908-78b369e8b65c` | `09c8ef8a-6e64-4585-a3b4-e004fdf525e1` | Da Nang xà lách, `ed005e8e-db0e-4707-9ffa-dbf589d42a73` | APPROVE | Direct post-transplant moisture care; no irrigation volume is invented. |

## Coverage after review audit

These are counts of staged facts, not facts available to a user:

| Crop | Scope count | Source-backed dimensions represented |
| --- | --- | --- |
| `cai_xanh` | 10 AGE, 3 GENERAL | temperature (3), radiation (1), soil moisture (1), rain (1), water stress (1), soil fertility (1) |
| `xa_lach` | 3 AGE, 2 STAGE, 7 GENERAL | temperature (2), water (5), rain (2), humidity (1), light (1) |
| `rau_muong` (upland only) | 2 AGE, 1 STAGE, 7 GENERAL | water (1), temperature (3), rain (3), wind (1), light (2), drainage (1) |

The dimensions are evidence labels, not proof that a numerical weather risk
exists. There is presently no locally approved age-specific high-temperature,
rain, RH, wind, light or irrigation threshold for the requested age scenarios.

## Retrieval and risk behavior

`backend/app/services/agro_rag_v2/retrieval.py` keeps the required order:

1. `AGE_SPECIFIC`, restricted to the source-supplied age basis/range;
2. `STAGE_SPECIFIC`, only when an AGE result supplied the same stage code;
3. `CROP_GENERAL`, clearly labelled as general context.

`backend/app/services/agro_rag_v2/risk.py` now exposes two non-overlapping
results:

- `evidence_backed_risks`: only an approved/published age-compatible fact with
  a cited numeric comparator produces a risk match.
- `reference_comparisons`: only an approved/published `CROP_GENERAL` fact with
  a cited, unit-matched source range can say `below_reference`,
  `within_reference` or `above_reference`. Its result explicitly says it is
  not an age-specific stress threshold. Kc, rain/wind/water context without a
  source-backed comparable range, and inferred soil water are ignored.

The Admin V2 review table now displays crop/scope/weather labels, original
statement, proposed fact, source URL and locator, applicability, limitations,
audit proposal/reason, and weather usefulness. The selection buttons still
require a reviewer action; the audit proposal is not an action.

## Test evidence

- `python -m pytest -q tests`: **114 passed, 1 skipped** after the final
  business-policy additions. Coverage includes the exact requested ages: cải
  xanh 7/12/25 DAS; xà lách 5/15/30 DAS; and upland rau muống 10/20/30 DAS.
- The tests cover AGE → established STAGE → GENERAL order, GENERAL-only
  fallback without stage invention, rejection of `REVIEW_REQUIRED` points,
  no V1 fallback, and cited general temperature/RH/light reference comparisons.
  Rain, wind and irrigation/water context without a cited numeric relationship
  produces neither an automatic risk nor an invented stress band.
- `cmd /c npm run build` in `frontend/`: PASS (TypeScript and Vite build).
- A read-only live repository probe returned `35` review rows and `35` display
  proposals while PostgreSQL still returned only `{'REVIEW_REQUIRED': 35}`.
- A repository-root `pytest` is not a valid gate: collection reaches the
  intentionally preserved `archive/weather_training_pipeline` test, which
  imports removed historical `src` code. The active test suite is `tests/`.

These are deterministic test fixtures, not live forecast calls. No simulated
fixture is described as an actual forecast, and no actual V2 citation was
returned because the live V2 collection has zero vectors.

## Release decision

**BLOCKED.** Actual reviewer-approved facts: **0**. Actual published facts:
**0**. Actual V2 vectors: **0**. `RAG_V2_ENABLED` remains false.

Before a release can be tested with live V2 retrieval, a human reviewer must:

1. Review the original statement, locator, conditions, limitations and the
   proposal for each fact; explicitly set the appropriate source/evidence/fact
   review states. `REJECT` and `NEEDS_MORE_EVIDENCE` proposals must not be
   published.
2. Recheck each candidate `APPROVE` with the local production applicability
   expected for its use; approval of a fact alone is insufficient when its
   evidence/source lifecycle remains unapproved.
3. After review, use the existing explicit V2 publisher with a temporary,
   approved write flag, then verify point count, payload metadata and citations
   in `agro_knowledge_v2`. Do not write or reindex `agri_knowledge`.
4. Run the business/retrieval checks against the published points. Keep
   `RAG_V2_ENABLED=false` until those checks and acceptance are recorded.

No backup, restore, source acquisition, migration, ingestion, reindex, or
publish is authorized by this report.
