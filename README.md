# Weather-Aware Agricultural Decision Support System

## 1. Project Goal

This repository builds a weather-aware agricultural decision-support system for
short-cycle vegetables in the former Binh Dinh province, Vietnam, now part of Gia
Lai.

Target crops:

| Crop ID | Common Vietnamese Scope | Scientific Name |
| --- | --- | --- |
| `cai_xanh` | cải xanh / cải bẹ xanh | Brassica juncea |
| `ngo` | ngò / ngò rí / rau mùi | Coriandrum sativum |
| `cai_cuc` | cải cúc / tần ô | Glebionis coronaria |
| `rau_muong` | rau muống | Ipomoea aquatica |
| `xa_lach` | xà lách | Lactuca sativa |

The final system has two mandatory branches:

```text
Weather Model
        +
Agricultural RAG
        +
Farm Context
        |
        v
Agro-Weather / Decision Engine
        |
        v
Recommendation + Explanation + Evidence / Source
```

Both Weather and RAG must contribute to the final recommendation.

## 2. System Flow

```text
                         USER QUERY
                              |
                              v
                       USER/FARM CONTEXT
                              |
             +----------------+----------------+
             |                                 |
             v                                 v
       WEATHER BRANCH                     RAG BRANCH
             |                                 |
       TIGGE Contract + Probe            Knowledge Discovery
             |                                 |
       GRIB Metadata Audit               Validated Documents
             |                                 |
       ECMWF Forecast                          |
             |                                 |
       Verification Data                       |
             |                                 |
       ML/MOS Correction                 Retrieval
             |                                 |
             v                                 v
      Corrected Forecast                 Evidence
             |                                 |
             v                                 |
      Agro-Weather Features                    |
             |                                 |
             +----------------+----------------+
                              |
                              v
                       DECISION ENGINE
                              |
                              v
                       LLM EXPLANATION
                              |
                              v
                       FINAL RESPONSE
```

## 3. Weather Branch

The Weather branch is still part of the project and must not be removed or
de-prioritized.

Planned Weather pipeline:

```text
TIGGE data contract
        |
        v
small availability probe (current stage)
        |
        v
GRIB metadata inventory + contract validation
        |
        v
full ECMWF forecast acquisition (future; only after probe PASS)
        |
        v
verification data
        |
        v
run_time / valid_time / lead_time matching
        |
        v
ML/MOS correction
        |
        v
corrected forecast
        |
        v
agro-weather features
```

Static geography for the future Weather pipeline is kept under:

```text
data/weather/geography/
```

Do not commit GRIB/GRIB2, NetCDF, raw weather downloads, weather caches, or
temporary weather reports.

## 4. RAG Data Strategy

The old source-first approach is abandoned:

```text
choose a small website whitelist
-> crawl those websites
-> keep whatever appears useful
```

The current strategy is discovery first:

```text
knowledge need
        |
        v
discovery query
        |
        v
search broad web / scholarly sources
        |
        v
candidate documents
        |
        v
content relevance validation
        |
        v
source quality validation
        |
        v
corpus collection
        |
        v
chunking/indexing later
```

There is no hard domain whitelist during discovery. Stage A3 may query web or
scholarly search providers for candidate metadata, but it still does not approve
sources, crawl whole sites, download a document corpus, build embeddings, build
BM25, create vector databases, implement retrieval, or run Weather ML.

Current RAG acquisition roles:

```text
A1 = systematic query coverage
A2 = synthetic natural-language query coverage
A3 = document candidate discovery
A4 = source vetting registry
A5 = corpus collection for selected sources
```

## 5. Region Semantics

`search_region` is the geographic phrase added to a search query. It is only
query context.

`search_region` must not be interpreted as the real geographic origin,
applicability, or authority of a discovered document. Later stages may assign a
separate `document_region` after content review and source/local applicability
validation.

For A2 synthetic farmer-style queries, regional terms are appended as search
keywords such as `Việt Nam`, `Bình Định`, or `Gia Lai`, not as claims that the
future document is from that place.

Round 1 Vietnamese search contexts:

```text
NONE
VIETNAM
BINH_DINH_LEGACY
GIA_LAI_CURRENT
```

Round 1 English scholarly search contexts:

```text
GLOBAL
VIETNAM
```

Future regional gap-fill scopes are defined for use only after Coverage Audit
finds missing evidence:

```text
SOUTH_CENTRAL_COAST
MEKONG_DELTA
SOUTHEAST_VIETNAM
CENTRAL_HIGHLANDS
NORTH_CENTRAL_VIETNAM
RED_RIVER_DELTA
SOUTHEAST_ASIA
TROPICAL
GLOBAL
```

Round 1 does not generate Mekong Delta, South Central Coast, Red River Delta,
Southeast Asia, Tropical, or other gap-fill queries.

## 6. Stage A1, A2, and A3

### Stage A1: Discovery Query Bank V2 / Round 1

```text
config/crops.yaml
        |
        v
src/agri_rag/discovery.py
        |
        v
data/agri_rag/discovery/query_bank.csv
data/agri_rag/discovery/query_bank.jsonl
data/agri_rag/discovery/query_bank_summary.json
```

A1 creates a systematic query bank for crop/weather/action coverage. Round 1 is
deliberately smaller than the previous 11,288-query version. It combines:

```text
crop or crop group
        +
weather/agro-weather scenario
        +
effect-oriented phrase or relevant agricultural action
        +
optional search_region phrase
```

Scenario actions are curated per scenario, so the generator does not create a
meaningless full Cartesian product.

Each query record includes:

```text
query_id
search_round
language
channel
priority
query_kind
scope_type
crop_id
crop_name
crop_group
crop_term
weather_scenario
weather_factor
weather_term
effects
action
search_region
search_region_term
query
```

Effect-oriented rows use `action = NONE`.

### Stage A2: Farmer/Public Query Mining

A2 adds a synthetic natural Vietnamese farmer/public-question style layer on top
of A1. Its purpose is to improve query wording diversity before Stage A3
document discovery.

A2 does not claim to have mined real farmer questions unless public source data
exists. The repository currently has no real public-query dataset, so A2 output
is generated as `synthetic`.

Provenance classes:

```text
observed    = wording actually found in a public source; source_url required
transformed = derived from an observed query; parent_query_id required
synthetic   = generated from curated language patterns; no fake source allowed
```

A2 query schema:

```text
query_id
query_text
language
stage
query_origin
intent
scenario
action
crop_scope
crop_key
search_region
search_region_term
source_url
source_title
parent_query_id
```

A2 intent groups:

```text
irrigation_water
rain_effect
heat_sunlight
humidity_disease
fertilizer_weather
spraying_weather
planting_weather
weather_recovery
```

A2 uses curated templates and compatibility rules. It does not blindly combine
every crop, scenario, action, and region.

Current A2 quality gate:

```text
total A2 queries        : 246
queries with region     : 113
queries without region  : 133
observed                : 0
transformed             : 0
synthetic               : 246
```

During review, awkward mechanical wording was adjusted. In particular, A2 now
uses search-keyword regional suffixes instead of directly appending `ở <region>`
to every regional farmer-style question.

### Stage A3: Candidate Document Discovery V1

A3 takes the combined A1+A2 query bank and selects a controlled representative
subset before any live search is executed.

Round 1 is the broad weather/agronomic scenario discovery layer. Round 2 is a
targeted gap-fill layer for explicit weather hazards and weather-variable
knowledge that were missing after Round 1 coverage review. Round 3 is a small
targeted discovery layer for the remaining weather-variable gaps:
`solar_radiation_or_sunlight`, `wind_speed`, and `wind_gust`.

```text
query
        |
        v
search result
        |
        v
relevance check
        |
        v
fallback query variants if needed
        |
        v
candidate document
```

A3 discovers candidates only.

```text
candidate != approved RAG source
```

Source authority, local applicability, pesticide legality, scientific threshold
validity, and final acceptance belong to A4 and later validation stages.

A3 supports two logical discovery channels:

```text
web
scholarly
```

Vietnamese A1 web queries and A2 public-style queries are routed to `web`.
English research-oriented A1 queries are routed to `scholarly`. The two channel
paths are kept separate in code.

The selector is deterministic and uses:

```text
language
discovery channel
source stage
query origin
query kind
crop scope
crop key
weather scenario
action
search region
effective priority
```

The default selected subset is intentionally small compared with the full 3,732
query bank. The current dry-run selector result is:

```text
total query bank : 3732
selected queries : 96
skipped queries  : 3636
```

Current selected-query breakdown:

```text
web        : 72
scholarly  : 24
vi         : 72
en         : 24
A1         : 64
A2         : 32
action     : 34
effect     : 30
natural    : 32
crop group : 24
crop specific : 72
```

Regional breakdown:

```text
VIETNAM          : 33
BINH_DINH_LEGACY : 14
GIA_LAI_CURRENT  : 14
NONE             : 11
GLOBAL           : 24
```

`search_region` remains search context only. A3 does not create
`document_region` from query context.

A3 live web discovery uses the Brave Search API when `BRAVE_SEARCH_API_KEY` is
available. If no Brave key is configured, it falls back to `ddgs` text search.
Brave is optional; DDGS is the default no-key web-search fallback. Web discovery
keeps only search-result metadata such as URL, title, snippet, rank, and
provider. It does not download page contents yet. Scholarly discovery uses
Crossref metadata through the public works endpoint. If a provider is not
available or returns a network/rate-limit error, A3 fails clearly instead of
fabricating URLs.

A3 applies deterministic relevance rules before writing candidates. Web results
are checked using available search-result title and snippet/description.
Scholarly Crossref results are checked using available title, abstract, subject,
DOI, URL, and type metadata. URL/domain are preserved as metadata but are not
sufficient semantic evidence. A result must match crop identity and weather
scenario evidence, or crop/group identity plus strong agronomic effect/action
evidence. A crop name alone is not enough. Obvious crop-only noise such as
genetic diversity, molecular markers, row spacing, nitrogen dose, storage, or
antioxidant-only papers is filtered unless the metadata also contains relevant
weather/effect/action evidence.

Relevance labels are not source-authority decisions:

```text
direct_match
supporting_match
rejected_irrelevant
```

Rejected irrelevant records are counted in the A3 summary but are not written as
final candidates.

Live search errors are handled per original query. A zero-result provider
response does not abort the whole A3 run. Temporary provider errors are retried
conservatively and then recorded as query-local errors. If an original web query
returns no relevant candidate, A3 may try up to three deterministic fallback
variants:

```text
original
crop_scenario
crop_scenario_action
crop_weather_general
```

Fallback searches preserve the original `search_region` as provenance, but they
do not require local terms such as Binh Dinh or Gia Lai in every variant.

Candidate records include:

```text
candidate_id
url
canonical_url
title
title_status
snippet
source_domain
source_type
doi
abstract
subjects
relevance_status
relevance_score
relevance_reasons
matched_crop_terms
matched_scenario_terms
matched_weather_variable_terms
matched_action_terms
language
discovery_channel
query_id
discovery_round
query_family
original_query_id
original_query_text
search_variant_text
search_variant_type
query_text
crop_scope
crop_key
scenario
weather_variable
action
search_region
retrieved_at
raw_result_count
discovery_providers
languages
discovery_channels
source_stages
query_origins
discovery_rounds
query_families
weather_variables
weather_hazards
query_references
```

A single canonical URL is written once, with all query provenance retained in
`query_references`.

Round 2 generated queries are marked with:

```text
discovery_round = 2
query_family = weather_hazard | weather_variable
```

Weather-hazard rows use `weather_scenario`. Weather-variable rows use
`weather_variable` and leave scenario semantics separate.

Round 3 generated queries are marked with:

```text
discovery_round = 3
query_family = targeted_weather_gap
query_origin = weather_variable_coverage_gap
```

Round 3 executes only its targeted query set. It requires title, snippet,
abstract, subject, or other provider metadata to contain evidence for the
specific weather variable or a clear synonym before a candidate can be tagged
for that variable.

### Stage A4: Source Vetting Registry V1

A4 creates a source-vetting registry from the A3 candidate registry.

```text
A1 query discovery
        |
        v
A2 natural-language queries
        |
        v
A3 candidate document discovery
        |
        v
A4 incremental candidate sync
        |
        v
A4 content fit
        |
        v
A4.1 authority verification
        |
        v
A4.2 source selection
        |
        v
later corpus collection
```

A4 never deletes A3 candidates.

```text
input_candidate_count == output_registry_count
```

Weak, unknown, or rejected sources remain visible in the registry with their
URLs. `REJECTED` means "do not use automatically"; it does not mean delete the
row.

A4 first classifies metadata-level content fit, then performs conservative
authority/source vetting. It does not download documents, inspect full page
contents, create an approved corpus, or decide pesticide/legal/scientific
correctness. Source-category and authority labels are preliminary and can be
overridden during manual review.

A4.2 adds a final source-usage layer separate from authority. Later corpus
collection uses `source_tier`, not `vetting_status == APPROVED`, as the corpus
gate.

When A3 discovers new unique URLs after A4 already exists, A4 can synchronize
incrementally. `--sync-candidates` reads the current A3 candidate registry and
the existing A4 registry, matches rows by canonical URL or stable candidate ID,
adds only new URLs, and merges newly discovered query provenance into existing
rows without overwriting authority enrichment, source tiers, manual decisions,
manual notes, or authority evidence.

A4 content-fit accepts broader crop-group agronomic knowledge as `SUPPORTING`
when it helps the target decision, such as heat damage to crops, crop recovery
after typhoon, drought irrigation, waterlogging management, and weather-related
plant disease guidance. `OFF_TOPIC` is reserved for genuinely unrelated health,
recipe, lifestyle, commerce, quiz, literature, or other non-decision-support
content.

Content-fit values:

```text
DIRECT
SUPPORTING
OFF_TOPIC
```

If `content_fit = OFF_TOPIC`, A4 sets `vetting_status = REJECTED`, while still
keeping the row and URL in the registry.

Human review fields:

```text
manual_decision = ""
manual_note = ""
```

Supported manual decisions after the CSV is reviewed by a human:

```text
KEEP
DROP
REVIEW
```

`vetting_status != manual_decision`. `vetting_status` is the preliminary A4
classification; `manual_decision` is the later human override. `final_use_status`
stays `PENDING_MANUAL` unless a human sets `manual_decision`.

A4 registry columns include:

```text
candidate_id
title
url
canonical_url
source_domain
source_type
language
discovery_channel
crop_key
crop_scope
scenario
action
relevance_status
relevance_score
content_fit
content_fit_reason
source_category
authority_level
geographic_scope
technical_relevance
vetting_status
vetting_reason
manual_decision
manual_note
final_use_status
source_tier
usage_reason
source_weight
query_id
original_query_id
original_query_text
search_variant_text
search_variant_type
retrieved_at
matched_crop_terms_json
matched_scenario_terms_json
matched_action_terms_json
relevance_reasons_json
matched_weather_variable_terms_json
crop_keys_json
scenarios_json
weather_variables_json
weather_hazards_json
actions_json
discovery_rounds_json
query_families_json
query_references_json
```

## 7. Repository Structure

```text
KhoaLuan/
|
|-- AGENTS.md
|-- README.md
|-- requirements.txt
|-- .gitignore
|
|-- config/
|   `-- crops.yaml
|-- configs/
|   `-- data_contract.yaml
|
|-- src/
|   |
|   |-- agri_rag/
|   |   |-- __init__.py
|   |   |-- archive_collection.py
|   |   |-- candidate_discovery.py
|   |   |-- corpus_collection.py
|   |   |-- data_profiling.py
|   |   |-- discovery.py
|   |   `-- source_vetting.py
|   |
|   `-- weather/
|       |-- __init__.py
|       |-- download_tigge_probe.py
|       `-- inspect_grib.py
|
`-- data/
    |
    |-- agri_rag/
    |   |-- candidates/                         generated by live A3, ignored
    |   |   |-- candidate_documents.jsonl          generated, ignored
    |   |   |-- candidate_discovery_summary.json  generated, ignored
    |   |   |-- candidate_discovery_progress.json generated, ignored
    |   |   |-- candidate_discovery_round2_summary.json generated, ignored
    |   |   |-- candidate_discovery_round2_progress.json generated, ignored
    |   |   |-- candidate_discovery_round3_summary.json generated, ignored
    |   |   `-- candidate_discovery_round3_progress.json generated, ignored
    |   |
    |   `-- discovery/
    |       |-- a2_public_queries.csv           generated, ignored
    |       |-- a2_public_queries.jsonl         generated, ignored
    |       |-- discovery_queries_combined.jsonl generated, ignored
    |       |-- query_bank.csv                  generated, ignored
    |       |-- query_bank.jsonl                generated, ignored
    |       `-- query_bank_summary.json         generated, ignored
    |
    |-- vetting/
    |   |-- source_registry.csv              generated, ignored
    |   |-- source_registry.jsonl            generated, ignored
    |   |-- source_vetting_summary.json      generated, ignored
    |   |-- source_selection_summary.json    generated, ignored
    |   |-- manual_review_queue.csv         generated, ignored
    |   `-- source_authority_enrichment_progress.json generated, ignored
    |
    |-- corpus/                              generated by A5, ignored
    |   |-- raw/                             downloaded source bytes, ignored
    |   |-- clean/                           normalized extracted text, ignored
    |   |-- metadata/                        per-document metadata, ignored
    |   |-- failed/                          failed extraction metadata, ignored
    |   |-- corpus_documents.jsonl           generated, ignored
    |   |-- corpus_collection_summary.json   generated, ignored
    |   `-- corpus_collection_progress.json  generated, ignored
    |
    |-- archive/                             generated by A5B, ignored
    |   |-- raw/                             downloaded archive bytes, ignored
    |   |-- clean/                           normalized archive text, ignored
    |   |-- failed/                          failed archive metadata, ignored
    |   |-- archive_documents.jsonl          generated, ignored
    |   |-- archive_collection_summary.json  generated, ignored
    |   `-- archive_collection_progress.json generated, ignored
    |
    |-- profile/                             generated by A5C, ignored
    |   |-- trusted_dataset.jsonl            generated, ignored
    |   |-- extended_dataset.jsonl           generated, ignored
    |   |-- full_archive_dataset.jsonl       generated, ignored
    |   |-- archive_profile_summary.json     generated, ignored
    |   |-- archive_profile_by_domain.csv    generated, ignored
    |   |-- archive_profile_by_crop.csv      generated, ignored
    |   |-- archive_profile_by_scenario.csv  generated, ignored
    |   |-- archive_profile_by_weather_variable.csv generated, ignored
    |   |-- archive_profile_by_action.csv    generated, ignored
    |   `-- archive_profile_documents.csv    generated, ignored
    |
    |-- weather/
    |   `-- geography/
    |       |-- binh_dinh_geography_metadata.json
    |       |-- binh_dinh_location_registry.csv
    |       |-- binh_dinh_old_boundary.geojson
    |       `-- binh_dinh_weather_grid_025.geojson
    |-- raw/tigge/probe/                     generated GRIB2, ignored
    `-- audit/
        `-- tigge_inventory.csv              generated metadata audit, ignored
```

Generated RAG outputs remain ignored by Git.

## 8. File Responsibilities

`AGENTS.md`

Persistent instructions for coding agents. It records project rules that should
survive across sessions, including the mandatory Weather + RAG direction,
cleaned-repository constraints, generated-data exclusions, RAG discovery
principles, crop scope, geographic scope, and scientific safety boundaries.

`README.md`

Project map. It documents the current system flow, repository tree, source-file
responsibilities, important input/output paths, how to run the current stage,
current status, and next stage.

`requirements.txt`

Python dependencies for the current stages. A1/A2 requires PyYAML, A3 uses
DDGS for no-key web discovery, and A5 uses BeautifulSoup, Trafilatura, and
PyPDF for HTML/PDF text extraction. Weather W1 uses cdsapi for ECDS access,
ecCodes for message-level GRIB metadata, cfgrib/xarray for decode validation,
and pandas for the inventory.

`configs/data_contract.yaml`

The versioned Weather data contract: former Binh Dinh retrieval box, 0.25-degree
grid, ECMWF 00 UTC control run, 6--360 hour production lead-time policy,
train/validation/test periods, predictor/level definitions, exact TIGGE
parameter mapping, and the deliberately small probe selection.

`.gitignore`

Keeps Python caches, local environments, secrets, raw weather datasets,
generated RAG data, indexes, models, caches, and temporary outputs out of Git.

`config/crops.yaml`

Single source of truth for the crop scope. It defines crop IDs, Vietnamese
names, scientific names, Vietnamese aliases, English aliases, and crop groups.

`src/agri_rag/__init__.py`

Marks `src.agri_rag` as a Python package. It has no runtime input or output.

`src/agri_rag/discovery.py`

Implements RAG Data Acquisition Stage A1 and A2.

A1 builds the systematic Discovery Query Bank V2 / Round 1. A2 builds the
Vietnamese natural farmer/public-question layer with explicit `query_origin`
provenance.

Input:

```text
config/crops.yaml
```

Outputs:

```text
data/agri_rag/discovery/query_bank.csv
data/agri_rag/discovery/query_bank.jsonl
data/agri_rag/discovery/a2_public_queries.csv
data/agri_rag/discovery/a2_public_queries.jsonl
data/agri_rag/discovery/discovery_queries_combined.jsonl
data/agri_rag/discovery/query_bank_summary.json
```

It generates discovery queries only. It does not crawl websites, search
scholarly APIs, download documents, validate source quality, build embeddings,
build BM25, create vector databases, implement retrieval, or run Weather ML.

`src/agri_rag/candidate_discovery.py`

Implements RAG Data Acquisition Stage A3 / Candidate Document Discovery V1.

Input:

```text
data/agri_rag/discovery/discovery_queries_combined.jsonl
```

Outputs from live runs:

```text
data/agri_rag/candidates/candidate_documents.jsonl
data/agri_rag/candidates/candidate_discovery_summary.json
data/agri_rag/candidates/candidate_discovery_progress.json
data/agri_rag/candidates/candidate_discovery_round2_summary.json
data/agri_rag/candidates/candidate_discovery_round2_progress.json
data/agri_rag/candidates/candidate_discovery_round3_summary.json
data/agri_rag/candidates/candidate_discovery_round3_progress.json
```

It loads the combined A1+A2 query bank for Round 1, can generate the Round 2
weather gap-fill query set, and can generate the Round 3 targeted query set for
remaining weather-variable gaps. It selects a deterministic representative
subset for small debugging runs or the full deduplicated executable query set
for `--live --all` / `--round3 --all`, optionally executes a conservative live
search, normalizes and deduplicates URLs, derives basic source-domain metadata,
preserves query provenance, and audits the resulting candidate registry. It
does not approve sources, perform A4 source vetting, download the full
documents, chunk text, embed content, build indexes, or run retrieval.

`src/agri_rag/source_vetting.py`

Implements RAG Data Acquisition Stage A4 / Source Vetting Registry V1.

Input:

```text
data/agri_rag/candidates/candidate_documents.jsonl
```

Outputs:

```text
data/agri_rag/vetting/source_registry.csv
data/agri_rag/vetting/source_registry.jsonl
data/agri_rag/vetting/source_vetting_summary.json
data/agri_rag/vetting/source_selection_summary.json
data/agri_rag/vetting/source_authority_enrichment_progress.json
```

It preserves every A3 candidate, derives conservative preliminary source
content-fit, source category, authority, geographic-scope,
technical-relevance, and vetting-status fields from existing metadata,
initializes manual-review fields, writes the human-review registry, enriches
publisher authority metadata when requested, assigns A4.2 source-usage tiers,
and reports coverage gaps. A4.2 is deterministic and does not call external
services. This module does not download documents, create a corpus, or implement
retrieval.

`src/agri_rag/corpus_collection.py`

Implements RAG Data Acquisition Stage A5A / Vetted Corpus Collection.

Input:

```text
data/agri_rag/vetting/source_registry.jsonl
```

Eligible rows are only `source_tier = CORE` or `source_tier = SUPPORTING`.
`MANUAL_REVIEW` and `EXCLUDED` rows are preserved in A4 but are not downloaded
by A5.

Outputs:

```text
data/agri_rag/corpus/raw/
data/agri_rag/corpus/clean/
data/agri_rag/corpus/metadata/
data/agri_rag/corpus/failed/
data/agri_rag/corpus/corpus_documents.jsonl
data/agri_rag/corpus/corpus_collection_summary.json
data/agri_rag/corpus/corpus_collection_progress.json
```

A5 fetches selected HTML/PDF documents, extracts main text, normalizes UTF-8
text without summarizing it, writes raw/clean/metadata files, records failures,
deduplicates conservatively by content hash, and reports extraction coverage.
A5 uses a reusable HTTP session with browser-like request headers, follows
redirects, uses separate connect/read timeouts, and retries transient fetch
failures conservatively. Transient statuses and errors include `408`, `429`,
`500`, `502`, `503`, `504`, connection errors, and timeouts, with exponential
backoff and `Retry-After` support. Permanent statuses such as `401`, `403`,
`404`, and `410` are recorded without aggressive retry. Requests are throttled
per domain by default so the same website is not hit too quickly.
HTML extraction is multi-stage: Trafilatura first, then a BeautifulSoup DOM
fallback over generic article containers such as `article`, `main`,
`.article-content`, `.post-content`, `.entry-content`, `.content`, and
`[itemprop="articleBody"]`, then JSON-LD Article/BlogPosting `articleBody`,
then a safe generic HTML text fallback. The minimum-content gate is applied only
after each fallback candidate is tried, and the final metadata records
`extraction_attempts`,
`extraction_attempt_details`, `http_status`, `attempt_count`, `final_url`, and
detailed failure information.
A5 coverage uses only canonical `SUCCESS` documents. `FAILED`, `PENDING`, and
`DUPLICATE` rows do not count directly. When a duplicate points to a valid
canonical `SUCCESS` document, A5 merges the duplicate row's crop, scenario,
weather-variable, action, discovery-round, and query-family provenance into the
canonical document before calculating coverage.
It does not search for new sources, change A4 decisions, download
`MANUAL_REVIEW` rows, chunk text, build embeddings, create a vector database, or
implement retrieval.

`src/agri_rag/archive_collection.py`

Implements RAG Data Acquisition Stage A5B / Full Candidate Archive Collection.

Input:

```text
data/agri_rag/candidates/candidate_documents.jsonl
data/agri_rag/vetting/source_registry.jsonl
data/agri_rag/corpus/corpus_documents.jsonl
```

Outputs:

```text
data/agri_rag/archive/raw/
data/agri_rag/archive/clean/
data/agri_rag/archive/failed/
data/agri_rag/archive/archive_documents.jsonl
data/agri_rag/archive/archive_collection_summary.json
data/agri_rag/archive/archive_collection_progress.json
```

A5B represents every A3 candidate URL in a separate archive registry, preserves
A4 labels such as `source_tier`, `vetting_status`, `content_fit`,
`authority_level`, and `source_category`, and attempts content collection for
`CORE`, `SUPPORTING`, `MANUAL_REVIEW`, and `EXCLUDED` sources. It reuses
existing successful A5A corpus records instead of redownloading them, then uses
the hardened A5A fetch/extraction stack for remaining candidates. Archive
collection does not promote sources into the trusted RAG corpus and does not
chunk text, build embeddings, create a vector database, or implement retrieval.

`src/agri_rag/data_profiling.py`

Implements RAG Data Acquisition Stage A5C / Data Profiling and Final Dataset
Selection.

Input:

```text
data/agri_rag/archive/archive_documents.jsonl
data/agri_rag/archive/clean/
data/agri_rag/vetting/source_registry.jsonl
```

Outputs:

```text
data/agri_rag/profile/trusted_dataset.jsonl
data/agri_rag/profile/extended_dataset.jsonl
data/agri_rag/profile/full_archive_dataset.jsonl
data/agri_rag/profile/archive_profile_summary.json
data/agri_rag/profile/archive_profile_by_domain.csv
data/agri_rag/profile/archive_profile_by_crop.csv
data/agri_rag/profile/archive_profile_by_scenario.csv
data/agri_rag/profile/archive_profile_by_weather_variable.csv
data/agri_rag/profile/archive_profile_by_action.csv
data/agri_rag/profile/archive_profile_documents.csv
```

A5C profiles only canonical `SUCCESS` archive documents. It does not count
`FAILED` rows as usable documents and does not count `DUPLICATE` text twice. It
creates three deterministic manifest views that reference existing clean text
files instead of copying document text:

```text
trusted_dataset      = CORE + SUPPORTING, safest future RAG set
extended_dataset     = trusted + selected MANUAL_REVIEW HIGH/MEDIUM useful rows
full_archive_dataset = all canonical SUCCESS documents for research/archive only
```

A5C reports distributions by source tier, content fit, authority, source
category, crop, scenario, weather variable, action, language, source domain, and
publisher. It adds non-destructive quality flags such as `SHORT_DOCUMENT`,
`VERY_LONG_DOCUMENT`, `LOW_AUTHORITY`, `UNKNOWN_AUTHORITY`,
`OFF_TOPIC_ARCHIVE`, `COMMERCIAL_SOURCE`, `NEWS_SOURCE`, and `SOCIAL_SOURCE`.
A5C does not fetch URLs, change A4 labels, chunk text, build embeddings, create
a vector database, or implement retrieval.

`src/weather/__init__.py`

Marks `src.weather` as a Python package. The Weather pipeline will be rebuilt in
a later phase. It has no runtime input or output today.

`src/weather/download_tigge_probe.py`

Builds current ECDS `cdsapi` requests for `tigge-forecasts`. It downloads only
the two probe dates and six probe leads into separate surface and pressure-level
GRIB2 files. Pressure parameters are grouped by level so the request does not
create unwanted parameter/level combinations. `--dry-run` prints requests
without network access; `--force` explicitly replaces existing probe files.

`src/weather/inspect_grib.py`

Reads every probe GRIB message with ecCodes, verifies that cfgrib can decode the
files, and writes `data/audit/tigge_inventory.csv`. It checks variables,
pressure levels, each date/field/lead combination, instantaneous versus
accumulated `stepType`, 0.25-degree spacing, encoded valid time, and duplicate
message identities. It exits non-zero and prints exact missing items on failure.

`data/weather/geography/`

Static geography for the former Binh Dinh study area. This directory is required
for the future Weather branch and must be kept.

## 9. Important Paths

Input:

```text
config/crops.yaml
```

Generated A1/A2 RAG output:

```text
data/agri_rag/discovery/
```

Generated A3 live-search output:

```text
data/agri_rag/candidates/
```

Generated A4 source-vetting output:

```text
data/agri_rag/vetting/
```

Generated A5 corpus-collection output:

```text
data/agri_rag/corpus/
```

Generated A5B full-archive output:

```text
data/agri_rag/archive/
```

Generated A5C profile and dataset-manifest output:

```text
data/agri_rag/profile/
```

A1/A2 generated file names:

```text
query_bank.csv
query_bank.jsonl
a2_public_queries.csv
a2_public_queries.jsonl
discovery_queries_combined.jsonl
query_bank_summary.json
```

A3 live generated file names:

```text
candidate_documents.jsonl
candidate_discovery_summary.json
candidate_discovery_progress.json
candidate_discovery_round2_summary.json
candidate_discovery_round2_progress.json
candidate_discovery_round3_summary.json
candidate_discovery_round3_progress.json
```

A4 generated file names:

```text
source_registry.csv
source_registry.jsonl
source_vetting_summary.json
source_selection_summary.json
manual_review_queue.csv
```

A5 generated file names and directories:

```text
raw/
clean/
metadata/
failed/
corpus_documents.jsonl
corpus_collection_summary.json
corpus_collection_progress.json
```

A5B generated file names and directories:

```text
raw/
clean/
failed/
archive_documents.jsonl
archive_collection_summary.json
archive_collection_progress.json
```

A5C generated file names:

```text
trusted_dataset.jsonl
extended_dataset.jsonl
full_archive_dataset.jsonl
archive_profile_summary.json
archive_profile_by_domain.csv
archive_profile_by_crop.csv
archive_profile_by_scenario.csv
archive_profile_by_weather_variable.csv
archive_profile_by_action.csv
archive_profile_documents.csv
```

Static Weather geography:

```text
data/weather/geography/
```

Never commit:

```text
GRIB/GRIB2
NetCDF
downloaded web/PDF RAG documents
generated indexes
caches
temporary reports
```

## 10. How To Run Stage A1/A2

Install dependencies:

```powershell
pip install -r requirements.txt
```

Generate A1, A2, the combined query file, and the summary:

```powershell
python -m src.agri_rag.discovery
```

Expected successful audit:

```text
Status                  : READY_FOR_A3
Issues                  : 0
```

Current successful counts:

```text
A1 queries              : 3486
A2 queries              : 246
Combined unique queries : 3732
```

Current A2 provenance:

```text
observed    : 0
transformed : 0
synthetic   : 246
```

The command prints A1 counts, A2 breakdowns, region/no-region counts, review
changes, audit status, audit issues, and 24 representative A2 queries.

## 11. How To Run Stage A3

Audit the A3 query selector without external search:

```powershell
python -m src.agri_rag.candidate_discovery --dry-run
```

Default dry-run status:

```text
Audit status : DRY_RUN_READY
Audit issues : 0
```

Run a small controlled scholarly-only live discovery:

```powershell
python -m src.agri_rag.candidate_discovery --live --channels scholarly --limit 3
```

Run a small controlled web live discovery without a Brave API key:

```powershell
python -m src.agri_rag.candidate_discovery --live --channels web --limit 3
```

Optionally use Brave instead of the DDGS fallback:

```powershell
$env:BRAVE_SEARCH_API_KEY = "<your-key>"
python -m src.agri_rag.candidate_discovery --live --channels web --limit 3
```

The default live limit is conservative and must not be used to execute all
3,732 queries.

Run the full resumable A3 discovery after small-mode validation:

```powershell
python -m src.agri_rag.candidate_discovery --live --all
```

Run the full resumable Round 2 gap-fill discovery without re-executing Round 1:

```powershell
python -m src.agri_rag.candidate_discovery --live --all --round 2
```

Run the small resumable Round 3 targeted discovery for the remaining
weather-variable gaps without re-executing Round 1 or Round 2:

```powershell
python -m src.agri_rag.candidate_discovery --round3 --all
```

In `--all` mode, A3 loads the full combined A1/A2 query bank, removes exact and
near-duplicate search queries deterministically, keeps Vietnamese web discovery
and English scholarly discovery on their separate providers, and executes every
remaining meaningful query. The old 96-query representative selector is not
applied in this mode.

With `--round 2`, A3 generates only the Round 2 weather-coverage gap-fill query
set and does not re-execute completed Round 1 query IDs.

With `--round3 --all`, A3 generates only the Round 3 targeted query set for
`solar_radiation_or_sunlight`, `wind_speed`, and `wind_gust`. Round 3 keeps the
same resume, retry, canonical URL deduplication, and provenance merge behavior,
but does not use fallback query variants because the query set is intentionally
small and specific.

Full discovery is resumable. Progress is checkpointed after each completed query
to:

```text
data/agri_rag/candidates/candidate_discovery_progress.json
data/agri_rag/candidates/candidate_discovery_round2_progress.json
data/agri_rag/candidates/candidate_discovery_round3_progress.json
```

The candidate registry accumulates in:

```text
data/agri_rag/candidates/candidate_documents.jsonl
```

Re-running the same `--live --all` command skips query IDs already completed,
continues unfinished queries, merges new candidates into the existing registry,
deduplicates by `canonical_url`, and preserves all query provenance.

Round 2 summary coverage reports candidates by weather hazard, weather variable,
crop key, and action, and explicitly flags coverage for `storm_typhoon`,
`drought`, `heatwave`, `air_temperature`, `rainfall`, `relative_humidity`,
`wind_speed`, `wind_gust`, `solar_radiation_or_sunlight`, `soil_moisture`, and
`evapotranspiration_et0`.

Round 3 summary coverage reports candidate counts for
`solar_radiation_or_sunlight`, `wind_speed`, and `wind_gust`, including a
source-category breakdown across government, agricultural extension,
university, research institute, international organization, scholarly, and other
sources. These are discovery counts only, not final authority approval.

A valid live A3 run reports:

```text
status = READY_FOR_A4
```

This requires a clean A3 structural audit, at least one relevant candidate in
the live run, and a query hit rate of at least 0.60. If live discovery has too
few relevant candidates per executed query, the status is:

```text
A3_LOW_COVERAGE
```

The A3 summary includes:

```text
raw_provider_results
relevant_results_kept
irrelevant_filtered
executed_queries
executed_original_queries
executed_search_requests
queries_with_relevant_results
queries_without_relevant_results
query_hit_rate
original_queries_succeeded
queries_recovered_by_fallback
provider_errors
queries_with_provider_error
queries_with_zero_results
```

`READY_FOR_A4` does not mean the candidates are trusted or approved RAG sources.

## 12. How To Run Stage A4

Audit the source-vetting registry without writing outputs:

```powershell
python -m src.agri_rag.source_vetting --dry-run
```

Build the human-review registry:

```powershell
python -m src.agri_rag.source_vetting
```

Recompute only A4 content-fit labels from the existing registry and preserved
query provenance:

```powershell
python -m src.agri_rag.source_vetting --recompute-content-fit
```

Enrich source authority for a small batch of potentially useful rows:

```powershell
python -m src.agri_rag.source_vetting --enrich-authority --limit 20
```

Enrich all unfinished potentially useful rows with checkpoint/resume:

```powershell
python -m src.agri_rag.source_vetting --enrich-authority --all
```

Select final source-usage tiers without network calls:

```powershell
python -m src.agri_rag.source_vetting --select-sources
```

Synchronize newly discovered A3 candidates into the existing A4 registry without
network calls:

```powershell
python -m src.agri_rag.source_vetting --sync-candidates
```

A4.1 authority enrichment only verifies rows where `content_fit` is `DIRECT` or
`SUPPORTING`. `OFF_TOPIC` rows are retained unchanged. The enrichment reads the
existing source registry, fetches limited page/site metadata for existing URLs
only, and does not search for new candidate documents or download a corpus.

A4.1 adds or completes:

```text
publisher_name
publisher_type
publisher_verified
publisher_evidence
publisher_domain_relevance
authority_level
authority_evidence
verification_status
verification_notes
```

Publisher identity is not classified from suffixes such as `.gov.vn` or
`.edu.vn` alone; page/site metadata or existing scholarly DOI/Crossref metadata
must support the organization identity where possible.
`publisher_verified` means the source identity was identified; it does not by
itself imply authority. `publisher_domain_relevance` records whether that
publisher identity is agricultural, general, non-agricultural, or unknown.
Generic news, commercial, blog/forum, social, and non-agricultural publishers
are capped below `HIGH`, so article relevance alone cannot approve them.
Student study-material sharing platforms are not treated as universities, even
when they host university-related documents. News/media publishers are not
treated as government agencies merely because an article mentions a public
organization. `government/HIGH`, `university/HIGH`, and `research/HIGH` require
verified evidence that the publisher itself is the relevant institution.

A4.2 source selection reads the enriched registry and writes `source_tier`,
`usage_reason`, and `source_weight`. Tiers and later RAG weights are:

```text
CORE = 1.0
SUPPORTING = 0.7
MANUAL_REVIEW = 0.0 until reviewed
EXCLUDED = 0.0
```

`EXCLUDED` rows remain in the registry. `CORE` is reserved for useful sources
with strong authority evidence. `SUPPORTING` keeps useful MEDIUM-authority
technical/agricultural sources, including relevant scholarly sources that are
not classified as `HIGH`.
A4.2 coverage reads aggregate provenance from `query_references_json` and the
derived `*_json` provenance fields, so Round 2 weather-variable evidence is
reported separately from scenario coverage. A value is considered covered only
when at least one final source has `source_tier` of `CORE` or `SUPPORTING`;
`MANUAL_REVIEW` and `EXCLUDED` rows are reported but do not close coverage gaps.
A4.2 also writes `manual_review_queue.csv` for potentially useful
`MANUAL_REVIEW` rows, prioritized by source category, direct content fit,
coverage-gap relevance, MEDIUM authority, and publisher verification evidence.

A4 input:

```text
data/agri_rag/candidates/candidate_documents.jsonl
```

A4 outputs:

```text
data/agri_rag/vetting/source_registry.csv
data/agri_rag/vetting/source_registry.jsonl
data/agri_rag/vetting/source_vetting_summary.json
data/agri_rag/vetting/source_selection_summary.json
data/agri_rag/vetting/manual_review_queue.csv
```

A4 status values:

```text
A4_REGISTRY_READY
A4_COVERAGE_GAPS
A4_AUDIT_FAILED
```

The registry keeps all candidate rows for human review. It does not create the
approved RAG corpus.

A4 Source Vetting is frozen after final audit. Further changes require a
blocking defect or a new requirement.

## 13. How To Run Stage A5A/A5B/A5C

A4 is frozen. A5A reads the final A4 source-selection registry and collects only
`CORE` and `SUPPORTING` sources for the vetted trusted corpus.

```powershell
python -m src.agri_rag.corpus_collection --dry-run
python -m src.agri_rag.corpus_collection --limit 10
python -m src.agri_rag.corpus_collection --retry-failed
python -m src.agri_rag.corpus_collection --recover-coverage-gaps
python -m src.agri_rag.corpus_collection --audit
python -m src.agri_rag.corpus_collection --all
```

`--dry-run` audits the eligible source pool and runs local extraction checks
without fetching URLs or writing corpus files. `--limit` is for a small
collection test. `--retry-failed` retries only existing failed A5 rows with the
current fetch/extraction pipeline and does not redownload successful documents
unnecessarily. A single inaccessible source is recorded and does not abort the
run. `--recover-coverage-gaps` calculates actual canonical-success coverage,
propagates duplicate provenance first, and retries only failed documents that
could fill current coverage gaps. `--audit` refreshes the corpus registry,
summary, checkpoint, duplicate provenance, and integrity audit without fetching
URLs. `--all` is resumable through:

```text
data/agri_rag/corpus/corpus_collection_progress.json
```

A5 follows this flow:

```text
A4 source selection
        |
        v
fetch selected HTML/PDF document
        |
        v
extract main content
        |
        v
normalize clean UTF-8 text
        |
        v
write raw, clean text, metadata, registry, summary, checkpoint
```

A5A does not build chunks, embeddings, vector databases, or retrieval.

A5B builds a separate full candidate archive from all A3 candidate URLs. It
preserves A4 labels and may archive `MANUAL_REVIEW` and `EXCLUDED` sources, but
that does not make them eligible for trusted RAG.

```powershell
python -m src.agri_rag.archive_collection --dry-run
python -m src.agri_rag.archive_collection --limit 20
python -m src.agri_rag.archive_collection --recover-failed
python -m src.agri_rag.archive_collection --audit
python -m src.agri_rag.archive_collection --all
```

`--dry-run` performs no network calls and reports total A3 candidates, A5A
documents reusable from the vetted corpus, remaining fetch count, and counts by
source tier. `--all` uses its own checkpoint:

```text
data/agri_rag/archive/archive_collection_progress.json
```

`--recover-failed` is the final A5B archive recovery pass. It retries only
recoverable failed archive rows: transient network failures, extraction failures
such as `EMPTY_CONTENT`/`TOO_SHORT`, and text-PDF extraction failures. Permanent
or blocked URLs such as `HTTP_403`, `HTTP_404`, and `HTTP_410` are retained with
their recorded failure reason and are not retried. HTML recovery uses the normal
A5 extraction chain plus a final domain-agnostic `BODY_TEXT_FALLBACK`; PDF
recovery attempts a second text-PDF parser when available, but does not perform
OCR.

The archive writes only under:

```text
data/agri_rag/archive/
```

A5A Corpus Collection is frozen after the final end-to-end audit. Further
changes require a blocking defect or a new project requirement.

A5B Full Candidate Archive is frozen after the final recovery/audit when every
A3 candidate is represented, `PENDING = 0`, audit issues are zero, and remaining
failed URLs have explicit failure reasons. Archive collection does not promote
content into trusted RAG tiers.

A5C builds the final profile and dataset manifests from the frozen A5B archive:

```powershell
python -m src.agri_rag.data_profiling --build
python -m src.agri_rag.data_profiling --audit
```

`--build` writes the profile summary, CSV profile tables, and the three dataset
manifests under `data/agri_rag/profile/`. `--audit` performs the same checks and
prints the summary without rewriting outputs. A5C is an inventory and selection
stage only; it does not implement chunking, embeddings, vector DB, or retrieval.

Pipeline after A5A/A5B/A5C:

```text
A1/A2 Query Discovery
        |
        v
A3 Candidate Discovery
        |
        v
A4 Source Vetting
        |
        v
A5A Vetted Corpus [FROZEN]
        |
        v
A5B Full Candidate Archive
        |
        v
A5C Data Profiling & Dataset Selection
        |
        v
A6 Chunking / Metadata / Embedding / Indexing
```

## 14. How To Run Weather W1: TIGGE Smoke Test

This stage validates availability and metadata only. It does not download the
2014--2026 archive, perform EDA, or build an ML model.

The contract maps project short names to exact ECDS/MARS request IDs:

| Scope | Project shortName -> request parameter |
| --- | --- |
| Surface instantaneous | `2t->167`, `2d->168`, `10u->165`, `10v->166`, `sp->134`, `tcc->164`, `tcw->136` |
| Surface accumulated | `tp->228228`, `ssr->176`, `str->177` |
| 850 hPa | `t->130`, `q->133`, `u->131`, `v->132` |
| 500 hPa | `gh->156` |

The `api_name` beside every mapping in `configs/data_contract.yaml` documents
the long ECDS name. Validation always requires the configured GRIB shortName;
the code never silently substitutes an unavailable variable. TIGGE encodes
total precipitation as GRIB2 parameter `228228`, while its ecCodes shortName is
still `tp`.

Inputs:

```text
configs/data_contract.yaml
ECDS credentials in the user's .cdsapirc
```

Generated outputs (ignored by Git):

```text
data/raw/tigge/probe/tigge_ecmwf_cf_surface_20220101_20220102.grib2
data/raw/tigge/probe/tigge_ecmwf_cf_pressure_500hpa_20220101_20220102.grib2
data/raw/tigge/probe/tigge_ecmwf_cf_pressure_850hpa_20220101_20220102.grib2
data/audit/tigge_inventory.csv
```

Create the environment and install dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Register with the ECMWF Data Store, accept the TIGGE licence on the dataset
page, and create `%USERPROFILE%\.cdsapirc` using the token shown by ECDS:

```yaml
url: https://ecds.ecmwf.int/api
key: YOUR_PERSONAL_ECDS_TOKEN
```

Print and review the exact request without downloading:

```powershell
python -m src.weather.download_tigge_probe --dry-run
```

Run the bounded smoke-test download and inspect its GRIB metadata:

```powershell
python -m src.weather.download_tigge_probe
python -m src.weather.inspect_grib
```

Success ends with `DATA CONTRACT: PASS`. Failure ends with
`DATA CONTRACT: FAIL`, prints exact missing variables, levels, or per-field
leads, and returns a non-zero process status. Existing non-empty GRIB files are
not overwritten unless `--force` is supplied. A delayed group can be retried
without resubmitting the others, for example:

```powershell
python -m src.weather.download_tigge_probe --group pressure_500hpa
```

## 15. Current Status

```text
Repository cleanup                    DONE
Old source-first RAG pipeline         REMOVED
Old crawlers/legal pipelines          NOT RESTORED
Weather experimental scripts          REMOVED
Weather branch                        KEPT
Weather geography                     KEPT
Weather W1 data contract              IMPLEMENTED
TIGGE probe downloader                IMPLEMENTED
GRIB inventory/contract audit         IMPLEMENTED

CURRENT:
Weather W1 requires one authenticated ECDS run to confirm archive availability
RAG Stage A5B archive remains ready for A5C profiling

READY FOR:
Run the bounded TIGGE smoke test and require DATA CONTRACT: PASS
Run A5C data profiling and final dataset selection

FUTURE:
Design full Weather acquisition only after the probe passes
A6 chunking and indexing after A5 corpus quality is reviewed
Manual source review for uncertain sources
```

## 16. Next Stages

```text
A5A. Vetted corpus collection from CORE/SUPPORTING sources
A5B. Full candidate archive from all discovered candidate URLs
A6. Chunking and indexing
A7. Retrieval evaluation
A8. Decision-engine integration with Weather + Farm Context
W2. Full TIGGE acquisition design, gated by a passing W1 probe
```

Only after the A5 corpus quality report is reviewed should the project move to
chunking, BM25, dense embeddings, hybrid retrieval, reranking, and retrieval
evaluation.

## 17. Development Rules

1. Do not remove or de-prioritize the Weather branch.
2. Do not restore old crawlers, old legal pipelines, old numbered audit scripts,
   old experimental weather scripts, or old generated RAG data.
3. Keep the repository small and understandable.
4. Prefer one clear module per major responsibility.
5. Do not create unnecessary small Python files.
6. Do not hardcode absolute local paths.
7. Do not use a hard domain whitelist during discovery.
8. Do not invent agronomic thresholds, pesticide legality, chemical dosage, or
   scientific parameters.
9. Every significant code, config, or file-structure change must update this
   README.
A4 content-fit note: Stage A4 requires valid crop or crop-group evidence, agricultural/cultivation context, and query-relevant scenario/action/effect evidence. Pages that merely mention a crop in health, food, price, seed-sales, social, generic gardening, or unrelated food-safety contexts are kept in the registry but classified as `OFF_TOPIC` and rejected.
