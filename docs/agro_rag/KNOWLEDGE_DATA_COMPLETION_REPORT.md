# Agro-RAG V2 — knowledge-data completion report

**Updated:** 2026-11-02 (Asia/Ho_Chi_Minh)  
**Scope:** `cai_xanh` (*Brassica juncea*), leaf `xa_lach` (*Lactuca sativa*) and upland `rau_muong` (*Ipomoea aquatica*).  
**Release state:** **STAGING PASS; USER RELEASE BLOCKED.**

This report records the completed source-staging pass. The current fact-scope inventory, exact new fact IDs and publish checklist are in [FACT_COVERAGE_AND_RETRIEVAL_REPORT.md](FACT_COVERAGE_AND_RETRIEVAL_REPORT.md); it supersedes the older 15-fact counts below.

## Verified current inventory

| Store | Initial | Current verified state |
|---|---:|---|
| PostgreSQL V2 | 9 sources / 12 versions / 31 evidence / 9 facts | **11 sources / 14 immutable versions / 46 evidence / 35 fact drafts**; every row is `REVIEW_REQUIRED`. |
| Qdrant `agro_knowledge_v2` | 0 points | `green`, **0 points**, vector size 768, Cosine, 0 aliases. |
| MinIO `agro-verification/agro-rag/v2/` | 25 objects | **29 objects**, 26,125,105 bytes: one marker plus 14 raw/extracted pairs. |
| V1 | `documents=1,271`; `agri_knowledge=12,958` | Unchanged from backup/restore baseline. |

| Crop | Sources | Versions | Evidence | Fact drafts |
|---|---:|---:|---:|---:|
| `cai_xanh` | 3 | 5 | 19 | 13 |
| `xa_lach` | 5 | 5 | 14 | 12 |
| `rau_muong` | 3 | 4 | 13 | 10 |
| **Total** | **11** | **14** | **46** | **35** |

The only persistent runtime services are `postgres`, `minio` and `qdrant`. No backend, pipeline or admin worker was left running; staging used short-lived `docker compose run --rm` containers. The final database check found zero active V2 write statements.

## What changed in this completion pass

- Re-read the retained source excerpts/locators and documented duplicate content rather than treating changing HTML wrappers as independent studies.
- Downloaded and exact-validated a Vietnam *cải xanh* experiment with DAS 2, 7 and 35 statements; its three facts are deliberately typed and limited as experimental protocol/observation.
- Added locatable lifecycle statements from the already retained PROTA content without creating a fourth HTML wrapper version.
- Downloaded the official Đà Nẵng multi-crop PDF for xà lách scope and reused its retained raw source for rau muống scope. It supplies local procedure statements for temperature, humidity, light, rainfall protection and true-leaf stages, but no invented day conversion.
- Added a normalized-extracted-text reuse guard to the importer, with a test, so future raw HTML/PDF wrapper churn can repair missing evidence without multiplying a source version.
- Kept all new evidence and all fact drafts in `REVIEW_REQUIRED`; no fact was approved, published, embedded or sent to V1.

## Important knowledge limits

- A temperature, RH, rainfall or water statement without a source-backed age/stage is not converted into a farmer-age rule.
- `DAS`, `DAT` and source `DAP` are kept distinct. The Colombia saline-soil RGR draft is proposed for rejection because its DAP-to-DAT interpretation is not established and the result is not an advisory threshold.
- No local, age-specific irrigation/ETc, RH/VPD, wind or rainfall/flood-response evidence exists yet for all requested farmer ages. In particular, V2 must return lack of approved knowledge for cải xanh 8–15 DAS and rau muống 10/20/30 DAS rather than manufacture a stage or stress band.
- PROTA, NCSU, FAO and ICAR evidence remains useful context/gap-fill only until reviewer confirms cultivar, production system and Vietnam/Gia Lai applicability.

## Integrity and duplicate findings

- PROTA has three raw HTML hashes with the same 24,647-byte extracted text; its repeated fact drafts are not independent evidence.
- HCM rau muống has two raw HTML hashes with the same 12,833-byte extracted text.
- The Đà Nẵng PDF appears under xà lách and rau muống source scopes because it includes separate crop procedures. It has the same hash, but is not counted as two independent studies.
- Nothing was deleted or silently superseded. Duplicate review decisions are proposed in the review-ready report; they have not been applied.

## Verification executed

| Check | Result |
|---|---|
| Exact original-text validation for the enrichment manifest | PASS: 3 cải xanh, 6 xà lách, 4 rau muống excerpts |
| `python -m compileall -q backend/app pipelines/knowledge` | PASS |
| `python -m pytest -q tests/test_agro_rag_v2.py` | PASS: 22 passed |
| `python -m pytest -q tests` | PASS: 106 passed, 1 skipped |
| `cmd /c npm run build` in `frontend/` | PASS; Vite bundle-size warning only |
| V2 fail-closed retrieval checks | PASS: staged facts cannot surface and there is no V1 fallback |
| Qdrant/MinIO/PostgreSQL post-import inventory | PASS: 0 V2 vectors; all rows remain review-required |

## Required conditions before any code/runtime release

1. Reviewer processes evidence one by one, including source right, locator, crop/system/age scope and the duplicate groups.
2. Reviewer accepts/rejects fact drafts separately from evidence; `APPROVED` requires already approved cited evidence.
3. Resolve missing Vietnam/Gia Lai age-specific evidence, especially water, humidity/VPD, rainfall/flood and wind response.
4. Obtain a separate release decision before enabling V2 write/publisher; after publish, inspect Qdrant and run scoped retrieval acceptance tests.
5. Only a subsequent, independent change may propose `RAG_V2_ENABLED=true`.

No backup/restore/migration/reindex/legacy ingest/V1 write/collection deletion/feature-flag change/V2 publish occurred in this completion pass.
