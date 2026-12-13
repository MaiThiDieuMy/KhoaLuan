# Agro-weather Decision Engine

## Farmer product wording and independent review — 28/11/2026

Customer `/weather` and `/chat` show the forecast purpose and time instead of
model names, run IDs, calibration/quality-control codes or research selectors.
The current Weather page loads its saved run automatically; historical research
and Admin retain operator diagnostics. Hourly attribution remains in source
details. Chat leads with the answer; source documents and scope are in one
expandable footer. Experimental status, missing coverage and source restrictions
remain explicit in plain Vietnamese.

`backend/app/services/agronomy/farmer_answer.py` projects validated sections into
farmer wording and compares complete, disjoint intervals from one chosen source.
It handles sowing-day comparisons, spray/wind windows, post-rain follow-ups,
fertilizer/rain explanations, harvest timing, temperature extrema at supplied
forecast times and multi-day outlooks. A lower-rainfall period does not authorize
an action, establish crop water demand, imply pesticide permission, or turn an
experimental forecast into approved agronomic evidence. Full source conditions
and claim/source IDs remain in the structured packet. Colloquial week/day
comparisons are resolved before fetching Weather. Existing Decision outputs,
Weather models/release and the soil-free runtime are preserved.

`tests/test_farmer_answer.py` covers complete/missing/overlapping intervals,
fair day comparison, source conditions, no provider substitution and pesticide
boundaries. `pipelines/knowledge/answer_quality.py score-system` independently
grades actual frozen answers with a second LLM. It supplies source arithmetic,
late rain peaks and full comparison summaries, locks inputs/rubric/model/code,
keeps failures, and writes immutable result revisions. Six presentation scores
and evidence opinions stay separate from forecast skill and expert correctness.

```powershell
# Use the Compose/PYTHONPATH execution prefix documented below when accessing SQL.
python -m pipelines.knowledge.answer_quality prepare --output reports/answer_quality/NEW_REPLAY_RUN --forecast-from reports/answer_quality/20261128_chat_context_after
$env:GROQ_JUDGE_MODEL='openai/gpt-oss-20b'
python -m pipelines.knowledge.answer_quality score-system --run reports/answer_quality/20261128_farmer_product_v2 --baseline reports/answer_quality/20261128_chat_context_after --output reports/answer_quality/NEW_STYLE_JUDGE_RUN --include-heldout --style-only
python -m pytest tests/test_farmer_answer.py tests/test_answer_quality.py -q
npm.cmd --prefix frontend run build
```

Review cohort: 48 development, 16 validation and 16 held-out test questions,
using the same frozen provider packet, clock and knowledge snapshot as the
baseline. The first 16 development intents are blind before/after pairs; other
questions are single-arm reviews. Final held-out results must not be used for
repairs while still described as held-out. These are authored questions and LLM
opinions; independent agronomic labels and actual farmer comprehension are not
available. Measurements and deployment receipts are recorded with this run.

The evidence-context Qwen review stopped at 67 attempts (60 scored, 7 failed,
13 unattempted) when the daily token quota was exhausted. It remains immutable at
`reports/answer_quality/20261128_farmer_product_judge_qwen_v3/results_67`.
The complete **wording-only** review finished **80/80** separately at
`reports/answer_quality/20261128_farmer_style_judge_v1/results_80` using GPT-OSS 20B on Groq,
explicitly authorized by the user after the provider/model review rejection.
It gives the same six wording ratings using a compact, ordered score schema,
question, frozen clock and farm/time scope; it supplies no forecast/source facts
for verification. Every opinion is `JUDGED_STYLE_ONLY`, with content preservation
unavailable. This is a separate experiment, not pooled with Qwen ratings.
It scores the flat answer body only, excluding the separate follow-up field and
collapsed references. **Quality decision: NO-GO for a claim of completion.**
On 16 blind development pairs, naturalness and clarity each fell 0.250/4,
practical explanation fell 0.375/4, conciseness rose 0.375/4, and uncertainty
was unchanged. On the 16 test questions, mean naturalness was 1.250/4 and
practical explanation 0.813/4. These are LLM opinions, not accuracy estimates.
The immutable full answers, scores, regressions and figure are in
`reports/answer_quality/20261128_farmer_product_delivery/`.

The applied local version (`chat-context-v20-farmer-scope`) is repaired from development
examples only: word boundaries prevent “mưa … bổ sung” from becoming a post-rain
intent; explicit watering/fertilizer tasks retain the maintained engine's answer
when rain is mentioned; original source actions and their full conditions move
together into the existing reference footer. Main guidance no longer prints
scope boilerplate or a generic forecast attribution line. Missing location asks
for the field location directly. No new agronomic threshold or water dose is
derived. The candidate is measured on a fixed development subset, using
`score-system --development-limit 16 --style-only`; this flag cannot be combined
with held-out scoring. Its repairs do not turn the previously consumed test set
into fresh held-out evidence. Prior replays/reviews remain immutable.
Its blind 16-pair development review completed without missing opinions:

| Wording rating (0–4, higher is better) | Before v19 | After v20 | Delta |
| --- | ---: | ---: | ---: |
| Naturalness | 3.125 | 3.625 | +0.500 |
| Clarity | 2.813 | 3.438 | +0.625 |
| Relevance | 2.563 | 3.125 | +0.563 |
| Conciseness | 1.938 | 3.563 | +1.625 |
| Practical explanation | 2.000 | 2.563 | +0.563 |
| Calibrated uncertainty | 2.625 | 2.938 | +0.313 |

No paired rating regressed in this development review. One identical-answer
pair received identical scores. Absolute scores for v19 differ from the earlier
v18/v19 review: pairwise LLM opinions depend on the comparison context, so only
within-request before/after deltas are used here. This is a joint code/policy
change, not isolated evidence of a system-prompt effect. Practical explanation
remains below 3/4; there is no fresh held-out or farmer-comprehension result.

Evidence: `reports/answer_quality/20261128_farmer_scope_delivery/RESULTS.md`.
V3 is the graded replay; final V4 bundles all source restrictions into one
reference card so the UI's three-card display limit cannot hide the last item.
Exact checks on all 80 bodies and source lists establish V3/V4 style-body
equivalence; the judge did not evaluate this collapsed panel. There are no
assembler errors or model-name keyword leaks in that replay. Relevant software:
180 tests passed; deployed local API: 2/2 checks passed; test account retired.
The shared scorecard ran 100 RAG and 450 Decision executions without technical
failures. Compared with the prior compatible run, 47 measurements are unchanged,
28 unavailable, and five p95 latency measurements increased. These concurrent
replay timings are descriptive; no speed improvement is claimed. The final
one-card packaging was checked separately for exact content preservation.
Earlier GPT-OSS and Qwen pilots remain separate, including daily quota, minute
quota and invalid-opinion failures; their scores must not be pooled. The user
explicitly authorized the authored benchmark payload to Groq/Qwen. The preserved
Qwen setup uses deterministic parameters, no reasoning tokens, deduplicated source/weather
context, complete day comparisons and strict schema validation. Separate output
token pacing and one identical retry for minute limits preserve the first error;
other transport failures stop further calls. Invalid/incomplete opinions retain
their raw response and remain missing scores. Reports contain actual coverage,
not an assumed 80/80 completion.
After the entire original cohort finishes, `score-system --recover-from <judge-run>`
may review **all and only** failed opinions once into a new output directory.
The question, evidence, blinding, model, rubric, parameters and answers must match;
the recovery schema constrains rating count and allowed blind IDs. It cannot
rescore a valid/low-rated opinion or recursively retry a recovery. Original
failures remain in place, and recovery coverage is reported separately.
The compact wording-only schema constrains cardinality on its first attempt;
GPT-OSS uses low reasoning effort, with both input and output token pacing.

`backend/app/services/agronomy/advisory_document.py` gives saved PDF/HTML export
metadata plain forecast labels and age origins (after sowing/transplant/cutting),
without printing internal model IDs. Saved answer/source records are not mutated.
This export-label change and the selected-window “đợt mưa này” resolver fix are
separate from the frozen v2 answer-assembler replay.

The unscored v1 replay is preserved as a development intermediate. V2 makes the
plain-text answer agree with the UI: full conditional references remain in the
structured expandable section instead of becoming extra answer paragraphs.
`frontend/src/lib/farmer-language.ts` updates known interface vocabulary when
displaying older history, without changing saved source/response records.

## Selected forecast → chat and full-window answers — 28/11/2026

The hourly strip, daily cards and charts can select a window for chat. An
accessible 168-hour selector provides the same interaction without a pointer.
AI charts also expose six-hour selections bound to the saved AI run. The shared
Farm Context carries source, coordinates, window and provenance across `/weather`
and `/chat`; changing farm/account or explicitly clearing it removes the
selection. Identical profile refreshes preserve it. Written dates in a question
override the selected time; “khoảng này” refers to the selected chart window.
Each displayed turn labels its actual resolved response time and requested source.

Explicit `weather_mode=open_meteo` uses only the server-read 168-hour provider
packet, with `weather_snapshot_at` checked against its `fetched_at`. A changed,
expired, stale or wrong-location snapshot asks for a Weather refresh; it does
not answer with a silently substituted forecast. The existing AI default,
research approval gates and legacy `current` MOS/hourly path remain unchanged.
Browser weather numbers are never accepted as evidence.

Direct day-rain answers now summarize all disjoint, fully contained source
intervals and retain missing-coverage hours; overlapping/partial intervals are
not added or apportioned. General weather questions summarize available rain,
temperature, humidity and wind across the requested horizon, including its last
available time. They no longer use the first four hours as a full-day/fortnight
answer. Raw facts and source identities remain in the response/trace. These
are forecast summaries, not new crop thresholds or action authority.

```text
frontend/src/lib/weather-selection.ts       # source/window/coordinate/provenance binding, no weather values
frontend/src/components/weather-selection.tsx # shared visible selection, clear and chat actions
frontend/src/hooks/farm-context.tsx         # selection lifecycle across routes/accounts/locations
frontend/src/components/agricultural-chat.tsx # selected request context and actual per-turn time labels
frontend/src/pages/{current-weather-page,surface-shadow-page,chat-page}.tsx # select and consume chart windows
frontend/scripts/test-weather-selection.mjs # source separation and stale-location development regressions
backend/app/schemas/chat.py                 # explicit hourly mode and timezone-aware snapshot binding
backend/app/services/chat/{context,service}.py # selected-time resolution, server source/snapshot verification
backend/app/services/weather/explanation.py # full-window source arithmetic and typed summary evidence
backend/app/services/agronomy/{presentation,canonical_reference}.py # farmer policy and source-bound wording
configs/rag_sources/farmer_answer_candidate_v2.txt # offline prompt candidate; not automatically served
pipelines/knowledge/answer_quality.py        # frozen replay, prompt A/B and paired actual-renderer judge
```

Evaluation baseline: `reports/answer_quality/20261128_chat_context_before/`.
Candidate replay: `reports/answer_quality/20261128_chat_context_after/`.
They share questions, clock, Weather and knowledge hashes; previous runs remain
immutable. `compare-renderers` uses development questions only and separately
reports improvements, regressions, exclusions and external-judge failures.
Its LLM ratings are not independent agronomic gold or farmer comprehension.
Prompt A/B pins the captured baseline policy and v2 candidate on identical
content/model settings; improvements of code are not called prompt effects.

```powershell
npm.cmd --prefix frontend run test:selection
npm.cmd --prefix frontend run test:hourly
npm.cmd --prefix frontend run test:surface
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
# Use the Compose/PYTHONPATH prefix from the answer-quality section below:
python -m pipelines.knowledge.answer_quality prepare --output reports/answer_quality/20261128_chat_context_after --forecast-from reports/answer_quality/20261128_chat_context_before --policy-baseline-from reports/answer_quality/20261128_chat_context_before
python -m pipelines.knowledge.answer_quality compare-renderers --before reports/answer_quality/20261128_chat_context_before --after reports/answer_quality/20261128_chat_context_after --output reports/answer_quality/20261128_chat_context_comparison --limit 16
```

Applied to localhost:8080 with new backend/frontend images. Verification:
286 backend tests, 33 frontend tests, TypeScript/build and five deployed API
checks passed. Native Chrome verified hourly selection → chat at desktop,
tablet and phone sizes, including reduced motion. The earlier automated visual
gate timed out and is not reported as PASS. Test account disabled and sessions
revoked after checking.

Actual-renderer blind judging completed 14/16 development pairs (two HTTP 403
failures retained). Naturalness was 2.643 → 2.571/4; this does **not** establish
better wording. Full-day arithmetic and exact source/window binding are the
verified improvements. Four judgments are style-only; omitted peak rows in the
compact judge context also limit content criticism. The paired CSV retains all
regressions; `summary_revision_16.json` is the completed derived revision, while
the original partial `summary.json` stays immutable. HTTP requests now identify
the evaluation client; resumptions preserve failed attempts and lock the judge
model/prompt/schema. Prompt v2 remains an offline experiment. Its A/B run recorded
24 successful and eight failed generation calls out of 32, yielding nine complete
pairs: naturalness 3.111 → 3.222, conciseness 3.556 → 3.111 and uncertainty
2.889 → 2.778/4. Mixed development results and missing pairs do not justify
promotion; final held-out scoring remains pending.

The shared scorecard in `reports/system_evaluation/20261128_weather_selection/`
completed 100 RAG and 450 Decision executions without technical failures.
Compatible comparison is in `20261128_weather_selection_comparison_02/`:
47 measures unchanged, three improved, two regressed, 28 unavailable. All five
changes are descriptive latency measures, including higher canonical/full-engine
p95 during concurrent work; no forecast-skill or semantic-accuracy gain is claimed.
Delivery details and prompt A/B results are in
`reports/answer_quality/20261128_chat_context_comparison/RESULTS.md`.

Next: provide complete summary/peak evidence to the judge, repair the development
intents still missing a relevant comparison or care explanation, and evaluate the
locked candidate on untouched validation/test questions. Human agronomic review
and farmer comprehension remain separate from software and LLM-style scores.

## Weather dashboard: hourly provider and visible charts — 28/11/2026

`/weather` now shows an independent Open-Meteo hourly bulletin above the current
Surface AI outlook. The saved farm location requests `/api/weather/hourly`
directly (168 actual hourly points maximum), without calling the legacy MOS
overview. Temperature, rain, humidity, wind/gust, radiation and cloud charts
are visible together; the 24/72/168-hour selector changes their range, not which
chart is displayed. A 24-hour strip and local-calendar daily summaries use the
same provider values. Missing hours remain null, lines are linear with gaps,
rain stays in its preceding-hour interval, and partial daily totals/extrema
show actual sample counts. Zero radiation does not imply cloud, cool weather
or sunshine. WMO weather codes supply the condition icons.

The separate IFS → Surface AI section shows all seven six-hour charts without
target buttons. Only display units change (K → °C; J/m² → MJ/m²); original
predictions, quantiles, signed radiation, QC gaps and approval gates remain.
The nearest registered AI cell is selected only inside its grid envelope.
Outside it, hourly weather may remain available while AI is explicitly absent.
This UI does not merge providers, retrain a model or change chat/Decision's
source policy. The hourly provider is not an AI fallback. `/weather/ai` keeps
the exact historical research view. Location changes persist via the existing
profile API and share Farm Context with chat; navigation's Location/Forecast
actions open the location editor and the visible chart section.

Source responsibilities added/updated:

```text
frontend/src/pages/current-weather-page.tsx  # hourly transport/cache, saved location, bulletin, six visible charts/table
frontend/src/lib/hourly-presentation.ts     # exact hourly alignment, VN calendar-day aggregation, WMO labels, AI grid mapping
frontend/src/current-weather.css           # scoped responsive bulletin/chart layout using existing product tokens
frontend/src/pages/surface-shadow-page.tsx  # current AI all-target charts + responsive SVG; historical contract/care form retained
frontend/src/services/api.ts               # typed, cancellable hourly request through the configured API base
frontend/src/app.tsx                       # current Weather dashboard route, existing historical/external routes
frontend/scripts/test-hourly-presentation.mjs # development regressions: gaps, intervals, midnight, missing/zero, domain
```

Run with Node 22.18+ (local Node 24 also supported):

```powershell
npm.cmd --prefix frontend run test:hourly
npm.cmd --prefix frontend run test:surface
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
docker compose build frontend
docker compose up -d --no-deps frontend
```

Focused UI evaluation uses the frozen real 168-hour Open-Meteo packet and saved
AI issue in `.runtime/weather_hourly_ui_20261128/`, with development edge-case
fixtures kept distinct. Metrics concern source/value preservation, missing-data
semantics, chart visibility and responsive interaction; they are not forecast
accuracy or agronomic effectiveness. Previous measurements remain immutable.
Current status: hourly dashboard deployed locally; 29 software checks and the
production build pass. Native desktop/tablet/phone observations and the automated
visual-checker timeout are recorded in [focused results](.runtime/weather_hourly_ui_20261128/RESULTS.md).
Further forecast skill improvements
require measured model experiments, not changing the shape of a plotted line.

## Current local Weather flow — 28/11/2026

Serving now retains the newest valid cached AI issue while new inputs are late,
including issues older than36hours if their original360hour horizon still covers
future time. It never shifts issue/valid dates or extends that horizon. Refresh
checks all8consecutive6hour states and can move the origin backwards within the
remaining15day horizon; it reuses a saved packet instead of recomputing it.
Product messages use plain Vietnamese; technical error/source/calibration flags
remain in API provenance and logs. Missing rain-event probabilities and ET0/ETc
stay missing. Weather values still enter the existing source-bound agricultural
reference context; this change creates no crop thresholds or automatic warnings.

Scope decision: MOS development, training, replay and benchmark work are frozen
until explicitly resumed. Preserve accepted MOS artifacts and the production
release; current work follows Surface AI serving, ERA5 collection and chat integration.

Chat resolves an in-domain farm coordinate to the nearest of the18 registered
Surface AI cells and returns the original location, sampled grid, distance and
an explicit no-interpolation notice. The strict forecast API/research caches
still require exact grid identity. Outside-domain farms remain unavailable.
Direct AI weather questions use the supplied point/derived values without
unrelated crop citations. Rain probability questions report the frozen bank's
available six-hour ranges or explicit abstention; ET0/ETc remain unavailable
when forcing/Kc are missing. No probability is inferred from point rainfall.
End-to-end recheck evidence and verbatim answers are kept under
`reports/weather_ai/forecast_engine/e2e_recheck_20261128/`.

The local Weather/chat default is **IFS eight-state history → frozen Surface
L8_neighbor → M0 identity → frozen probability → Weather Context → canonical
Agro-RAG/reference Decision → API/UI**. ERA5 remains the training/reference
source. The Windows task `KhoaLuan-SurfaceAI-IFS-ERA5` is installed and has run
successfully: IFS checks hourly; delayed ERA5 accumulation is daily with saved-job
resume. ERA5 archive and future fine-tuning are separate from forecast serving.
No new model has been trained or promoted. Production release is unchanged.
The machine must be awake and the user logged on; source-transfer accuracy,
calibration and agronomic-action gates remain distinct from functioning software.
Earlier dated benchmark/MOS/hourly snapshots below describe their frozen inputs,
not the current local default. Details and commands: the Surface maintenance
section below and [operations evidence](reports/weather_ai/operations/surface_operations_v1_20261128/results_report.md).

## Farmer answer benchmark and prompt experiment — 28/11/2026

`configs/rag_sources/farmer_answer_benchmark_v1.json` defines 80 authored
questions across the 16 farm tasks and all five crops: development 48,
validation 16, test 16. Future-sowing contexts do not inherit an existing
crop's age. These are task expectations, not expert gold. The complete method
and rubric are in [ANSWER_QUALITY_PROTOCOL.md](docs/evaluation/ANSWER_QUALITY_PROTOCOL.md).

`pipelines/knowledge/answer_quality.py` owns capture/replay, paired Gemini
generation, blinded external Groq scoring and reproducible reports. It freezes
one real Weather snapshot and a read-only canonical knowledge snapshot, then
compares the served deterministic renderer, the captured current policy and
`farmer_answer_candidate_v1.txt` on the same inputs. Only the latter two arms
isolate a prompt change. It keeps provider failures and partial/stale Weather
visible, records model/usage/latency and refuses silent retries or changed inputs.
The judge separately rates naturalness, clarity, relevance, conciseness,
practical explanation, uncertainty and content preservation. LLM opinions do
not establish independent agronomic correctness or farmer comprehension.

```powershell
docker compose run --rm --no-deps --volume "${PWD}:/workspace" --workdir /workspace --env PYTHONPATH=/workspace/backend:/workspace --entrypoint python backend -m pipelines.knowledge.answer_quality prepare --output reports/answer_quality/NEW_RUN
# Use the same Compose prefix for the following Python modules:
python -m pipelines.knowledge.answer_quality generate --run reports/answer_quality/NEW_RUN --split development --limit 16
python -m pipelines.knowledge.answer_quality judge --run reports/answer_quality/NEW_RUN --split development --limit 16
python -m pipelines.knowledge.answer_quality report --run reports/answer_quality/NEW_RUN --output reports/answer_quality/NEW_REPORT
```

Raw questions, real system answers, frozen policy text, generated arms, judge
opinions and source/version hashes stay under the chosen run. Development is
for prompt repair; held-out scoring requires `--include-heldout` after a prompt
freeze. The benchmark does not change Weather/MOS, farm runtime inputs,
canonical release or active chat serving. Next stage: use measured defects
and validation results to select a candidate, then score the untouched test set.

Measured pilot: [question bank](reports/answer_quality/20261128_run03/report_final01/QUESTION_BANK.md),
[actual answer comparison](reports/answer_quality/20261128_run03/report_final01/ANSWER_COMPARISON.md),
and [prompt evaluation report](reports/answer_quality/20261128_run03/report_final01/REPORT.md).
All 80 questions have actual canonical replay outputs with zero execution errors.
Sixteen development questions have three scored arms (48 sets of style ratings),
using pinned `gemini-3.1-flash-lite` and a separate `openai/gpt-oss-120b` judge.

| Development mean, 0–4 | Served code | Current policy + Gemini | Candidate policy + same Gemini |
|---|---:|---:|---:|
| Naturalness | 2.5625 | 3.1250 | 3.0625 |
| Clarity | 2.7500 | 3.1875 | 3.1250 |
| Conciseness | 2.0625 | 3.3125 | 3.0000 |
| Practical explanation | 2.2500 | 2.6875 | 3.0000 |
| Uncertainty presentation | 2.7500 | 2.8125 | 3.1875 |

Candidate v1 is mixed: practical explanation +0.3125 and uncertainty +0.3750,
but naturalness/clarity −0.0625 and conciseness −0.3125 versus the current policy
with the same Gemini. It is not selected for serving. Validation/test ratings
remain NOT_AVAILABLE; no test feedback was used for prompt repair. Seven cases
are style-only because issue quotes were unsupported or verification context
had to be omitted; their content-preservation grades are null in scored outputs,
with original ratings retained. A quota-rejected harvest request was explicitly
completed once in reversed blind order; no best-of-repeat score selection.
The captured hourly source spans about seven days, while MOS is stale: this
pilot does not certify 15-day corrected forecast availability. Real defects
include a fortnight question reduced to cloud snapshots and a spraying-window
question routed toward disease diagnosis. These need routing/window analysis,
not prose-only claims. Report CSV, raw attempts, exploratory paired intervals
and PNG figure are retained locally; generated reports are excluded from Git.

## Plain weather context in answers — 28/11/2026

Active presentation is `chat-context-v17-plain-weather-context`. The existing
`services/weather/explanation.py` now leads solar/cloud questions with weather
at the requested clock: sky condition, cloud cover, temperature, air humidity
and the actual preceding-hour rain. `weather_code` uses the provider's
[documented WMO interpretation](https://open-meteo.com/en/docs#weathervariables),
not thresholds inferred from SSR. Cloud cover comes from `cloud_cover_percent`.
Nighttime zero radiation is described as nighttime, without the former
"no solar energy / no shading required" prose. Rain includes its equivalent
litres per square metre; wind also includes km/h. SSR intervals and numbers
remain in the explanation. Missing/stale values stay missing/stale; no claim
of coolness, crop water status or shading ratio is inferred from zero SSR.
`presentation.py::FARMER_ANSWER_POLICY` carries the same rules for LLM routes.

Focused evaluation uses the same 80 development scenarios, clock and knowledge
snapshot as v16. `.runtime/weather_answer_evaluation/plain_weather_20261128_comparison_complete/`
records companion temperature/humidity/rain visible in **0/10 to 10/10** eligible
solar cases; visible requested values remain **75/75**, and five stale cases
remain excluded. **249 focused regressions passed**, including WMO condition
wording, wrong-clock/stale companions, cloud questions and zero radiation with
38°C without invented coolness/clouds. This measures engineering behaviour,
not independent farmer comprehension or new forecast skill. Prior shared
Weather/RAG/Decision scorecards remain archived below; this narrower prose
change is measured by the focused evaluator.

Applied backend image:
`sha256:0d34a4c07b9b964b5bd7d0cdbe61b93ea1b0ec8b8547cfa3a1027ed6f09f6ab5`.
Runtime receipts, source snapshots, fixed real-forecast examples and live API
evidence are in `.runtime/plain_weather_context_20261128/`. Rollback image:
`agro-weather-backend:before-plain-weather-20261128`. Weather/model settings,
RAG release, geography and Decision authority are unchanged. Remaining work
includes shortening verbose crop-care passages and independent readability
review; these tests do not establish either as complete.

## Explain the actual Weather values — 28/11/2026

`backend/app/services/weather/explanation.py` projects typed current Weather
values into plain Vietnamese: supplied value, unit, complete interval, meaning
and selected source. It distinguishes net accumulated SSR (J/m², optionally
converted to a mean W/m² over its own full interval) from incoming hourly
shortwave radiation. It never interpolates MOS, apportions an overlapping
accumulation, treats SSR as temperature, or infers crop stress/dose from it.
Zero radiation is explained as no predicted solar energy in that interval;
positive end-stamped night values are not described as strong sun at that hour.
The reference is [ECMWF parameter 176](https://codes.ecmwf.int/grib/param-db/176).

Chat now uses that projection for explicit forecast questions. It explains
available companion data when one requested variable is missing and identifies
stale data separately. A missing area or irrigation amount no longer hides an
available forecast-based work plan. Crop actions still use the maintained
Decision Engine; no new stage/soil field/action authority is granted. Pure
Weather answers omit unrelated generic care passages, retaining retrieved
claims in the trace when supplied. The live pure-Weather path does not require
a crop, query the canonical corpus or run the agronomic action selector; it
records `WEATHER_CONTEXT_VALUES` in the saved trace. Forecast provenance appears
below the answer. Missing location is requested only when no location is supplied.

The local time parser recognises single clocks such as "lúc 1 giờ sáng mai".
Value queries use the provider's interval ending at that clock; work scheduling
uses the hour starting there. Explicit clocks override an ambient dashboard
window. General growth-condition queries still use canonical source ranges.
Live value-question checks exposed an additional provider horizon bug: requesting
N intervening hours returned N points starting at the rounded-down current hour,
omitting the endpoint. `_hourly_hours_for_window` now includes that endpoint
explicitly within the existing maximum. Tests simulate the provider's point
count at minutes 00/15/30/59; live acceptance verifies endpoint presence and
actual explained facts, rather than treating HTTP 200 alone as a passing answer.
`services/hourly_weather/service.py` includes the provider's UTC starting hour
in both local and distributed cache keys. The same relative point count after
an hour rollover cannot reuse a shorter old horizon; previous local data can
still be returned explicitly as stale if refresh fails. The focused regression
simulates both in-process reuse and a restarted backend sharing Redis.
Shading answers also render available radiation even when the existing Engine
already supplies its own temperature/rain explanation.

`pipelines/knowledge/weather_answer_evaluation.py` owns 80 fixed synthetic
development scenarios (16 per crop): night/day/zero/partial SSR, hourly solar,
temperature, humidity, wind, rain, dry/wet irrigation windows, dose gaps,
conflicting user numbers, a missing variable and stale data. It runs the actual
ChatService against one read-only PostgreSQL snapshot, with no provider or LLM
calls. These are engineering contracts, not independent agricultural gold.
`tests/test_weather_answer_explanation.py` exercises the shared response
assembler, single-hour resolution, net/incoming separation, invalid values,
changing forecast numbers, selecting the correct endpoint from multiple hours,
whole-window temperature ranges and a saved Weather-only answer without crop.
The existing live evaluator's `--profile weather-values` performs 12 bounded
authenticated requests against real deployed providers, including the same
types of value questions, irrigation planning/amount separation and owned follow-up.

```powershell
docker compose run --rm --no-deps --volume "${PWD}:/workspace" --workdir /workspace --env PYTHONPATH=/workspace/backend:/workspace --entrypoint python backend -m pipelines.knowledge.weather_answer_evaluation --output .runtime/weather_answer_evaluation/NEW_ID
python -m pipelines.knowledge.weather_answer_evaluation --before .runtime/weather_answer_evaluation/BEFORE_ID --after .runtime/weather_answer_evaluation/AFTER_ID --output .runtime/weather_answer_evaluation/NEW_COMPARISON
python -m pytest tests/test_weather_answer_explanation.py -q
```

The actual v15 baseline is `.runtime/weather_answer_evaluation/20261128_before_run01/`.
The final candidate is `.runtime/weather_answer_evaluation/20261128_after_run04/`,
compared in `20261128_comparison_complete/` on identical questions, contexts,
clock and knowledge snapshot. Visible actual forecast numbers with units rose
**32/75 to 75/75**; **35/35** radiation cases explain their real intervals.
The five stale cases remain excluded from current-forecast claims. Bound-fact
packet coverage is an instrumentation contract, not semantic accuracy.

The final shared run is
`.runtime/system_evaluation/weather_explanation_20261128_applied/`: **550
executions, zero technical failures**. Its comparison against
`farmer_language_20261128_run02/` preserves all 50 canonical claim/source sets
and records 47 unchanged measurements, 28 unavailable quality measurements,
one lower latency and four latency regressions. Canonical p95 is
**298.87 to 419.38 ms**; full-engine p95 is **296.75 to 225.33 ms**. These are
descriptive runs, not a general speedup or independent correctness claim.
The maintained Decision component still produces the same decisions as its
Weather-only ablation in 150/150 pairs; this change does not prove RAG adds
decision skill or that the Weather model becomes more accurate.

**812 related tests passed**, then **135 focused checks passed** after the
last hourly cache change (the groups overlap; do not sum them). The final
real-provider run, `.runtime/weather_explanation_20261128/live_weather_final/`,
has **12/12 answered requests, zero engineering failures**, including all eight
direct questions with their requested endpoint and actual explained values,
plus visible radiation in the shading answer. The initial HTTP-success run was
rejected for absent endpoints, and a later run's 16 cache-related failures are
retained in `intermediate_live_runs.json`. An early startup attempt returned
502 before registration and is excluded. All four validation accounts are
disabled and their sessions removed.

**Applied locally:** `chat-context-v16-forecast-grounded-explanation`, image
`sha256:ac4689906e2e9e4bc7be3b82df49c2ba71035a4f6222b63314e0f68f6a157c33`.
The Dockerfile, runtime/config hashes, source snapshots and acceptance receipt
are in `.runtime/weather_explanation_20261128/`; rollback image is
`agro-weather-backend:before-weather-explanation-20261128`. Weather model release,
geography and RAG release remain unchanged; canonical hybrid remains disabled.
Actual 00:00–01:00 on 29/11/2026 test output explains incoming shortwave of
**0 W/m²**, while 12:00–13:00 explains **91 W/m²**. These are Open-Meteo
hourly forecasts, explicitly distinguished from accumulated net SSR.

Remaining presentation limitations: some crop-care responses are verbose and
retain original English reference wording; some aggregate-document source
titles need section-level metadata repair. Crop-specific shading thresholds
and irrigation doses are not established by these value explanations.
Independent farmer comprehension/agronomic review remains unmeasured; these
development and local API checks are not held-out quality labels.

## Farmer-facing answers and prompt configuration — 28/11/2026

Answer order is now: direct answer, short explanation/conditions, relevant
limits, then reference label and cited documents. The fixed source-bound route
removes reviewed attribution scaffolds such as "nguồn nêu" while preserving
numbers, age origins, crop/system scope and original excerpts. Only explicitly
known redundant review metadata leaves the prose; it remains in
`advisory_sections.source_review_notes` and the original retrieval packet.
Unknown conditions and all care preconditions/restrictions remain visible.

`backend/app/services/agronomy/presentation.py::FARMER_ANSWER_POLICY` is the single
shared Vietnamese expression policy. Gemini's `express_advice` and `answer`
prepend it to their existing constrained prompts in `services/llm/gemini.py`.
The canonical reference route still renders checked source claims directly;
it does not call an LLM, so changing a prompt alone cannot change that route.
Its actual wording is maintained by `farmer_wording` and `reference_sections`.
Provider model/deadline configuration remains in `core/config.py` and the
existing `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`, `GEMINI_TIMEOUT_SECONDS`,
`GEMINI_ATTEMPT_TIMEOUT_SECONDS`, `GEMINI_MAX_RETRIES` environment variables.
No provider call was made to score the fixed replay or prompt-wiring tests.
Existing decisions and synthesis validation remain authoritative; no new
agronomic conclusion can be created merely to sound more conversational.

Weather evidence describes SSR as accumulated **net** solar energy, retaining
its unit and complete accumulation interval. It does not label "SSR 60" as hot,
strong sun, a percentage, or a shading/irrigation trigger. Definition checked
against [ECMWF parameter 176](https://codes.ecmwf.int/grib/param-db/176).
Historical AI prose says clearly "dự báo cũ" without exposing model/run/error
codes in its opening; complete technical metadata stays in `research_weather`.
Neither the Weather calculation nor its serving/research gates are changed.

Measured final candidate: `.runtime/system_evaluation/farmer_language_20261128_run02/`
against `answer_upgrade_20261128_run01/`, on the same 50 RAG cases and 150
Decision cases. All **550 executions had zero technical failures**; all **50
canonical source/claim sets were unchanged**. Answer-first counts changed
**0/48 → 48/48 eligible structured answers** (the other two are separate
clarifications). Answers matching fixed source-narration phrases changed
**31/50 → 9/50**; important scope statements remain. Total characters changed
90,630 → 83,316, with cited-answer coverage unchanged at 45/50. These are
mechanical development checks, not farmer comprehension or independent
agronomic correctness. Canonical replay p95 rose **256.11 → 298.87 ms**;
published full-engine p95 changed 340.81 → 296.75 ms. No general speedup claim.
Full metrics, regressions and denominators are in
`.runtime/system_evaluation/farmer_language_20261128_comparison_final/`.

**702 related tests passed**, followed by **154 focused checks** after the
last scope-label/metadata translations. The SSR regression preserves the
original 60 J/m² fixture and its full accumulation interval, without inferring
strong sunshine or a shading decision. Prompt wiring is checked without
making a provider call; fluency of actual generated prose is not scored.

**Applied locally:** presentation v15, backend image
`sha256:8035d5e354ef6ce5da4f48cd9c2b5730be281f8cd7f2e340267abc84ad16ad07`.
The image adds only five changed application files to the prior evaluated
environment. Reproduction Dockerfile and runtime hash/config receipt are in
`.runtime/farmer_language_20261128/`; rollback image:
`agro-weather-backend:before-farmer-language-20261128`.
**24/24 authenticated HTTP checks passed**: 12 normal/reference requests with
saved answers and owned follow-up, plus 12 historical AI/current-route checks
recorded separately in `live_ai_http/`. The normal route's 10 structured
responses also passed answer-first/source-footer checks. Both temporary test
accounts are disabled with sessions revoked. Backend is healthy and `pip check`
passed; runtime hashes match the reviewed source and protected Weather config.
Forecast calculations, corpus, active release and source
eligibility are unchanged. The published SQL Decision stage/action bottleneck
still needs evidence and independent labels; improved wording does not fix it.

## Chat answer presentation upgrade — 28/11/2026

The canonical reference route uses deterministic source-bound rendering, not
LLM rewriting. Its reviewed metadata translations now explain common scope,
age-origin and application limits in Vietnamese; original metadata, statements,
locators and evidence IDs remain in the retrieval packet and saved trace.
Unknown restrictions remain verbatim rather than receiving an invented summary.
Missing stage-specific conditions are stated directly without repeating the
generic no-data paragraph. The renderer displays identical paragraphs/items
once, while retaining different conditions and citation numbers. This grants
no new Decision action, inferred optimum, soil runtime input or source approval.

`canonical_reference.py` owns the reviewed display translations and source-bound
section validation; `presentation.py` owns duplicate-free text rendering;
`chat/service.py` assembles the response and records presentation version v14.
The shared scorecard `compare` also emits `presentation_before_after.csv` and
`presentation_summary.json` for the same canonical questions. These check exact
claim/source identity, repeated text units, answer length and fixed internal
audit phrases. They are mechanical development diagnostics, not independent
semantic correctness or proof that a shorter answer is better. Raw answer
checksums and frozen question/clock identity are verified before comparison.

Measured against `.runtime/system_evaluation/baseline_20261128_run01/` on
identical inputs, clocks and knowledge snapshot:

| Check | Before | After |
| --- | ---: | ---: |
| Canonical answers containing the fixed internal audit phrases | 33/50 | 0/50 |
| Canonical answers with citations | 45/50 | 45/50 |
| Execution/structural failures across 100 RAG + 450 Decision executions | 0 | 0 |
| Exact claims and source metadata preserved in paired canonical answers | — | 50/50 |
| Canonical replay p95 (ms) | 275.78 | 256.11 |
| Published full-engine replay p95 (ms) | 304.23 | 340.81 |

These are development/engineering measurements. The latency changes are single
replay observations, not a general speedup: preceding-reference p95 also rose
108.15 → 117.81 ms. Exact repeated text units were zero in both 50-case samples;
the new deduplication guard is demonstrated separately by regression fixtures,
not claimed as a measured reduction on that cohort. Total canonical answer
characters changed 91,378 → 90,630; length alone does not measure usefulness.
The published SQL engine still returns 0/150 confirmed stage codes and specific
care-action selections, with unchanged case-by-case irrigation decisions.
Prose changes do not resolve this evidence/authority bottleneck. Independent
agronomic usefulness and correctness still need reviewed labels.

Evidence: `.runtime/system_evaluation/answer_upgrade_20261128_run01/` and
`answer_upgrade_20261128_comparison/` contain raw outputs, all 80 metrics,
regressions and mechanical presentation checks. **685 relevant regressions
passed**; **11 comparison checks passed**, including null retrieval packets for
clarifications and tampered answer-file rejection. The comparator null-packet
repair was tested after replay; archived replay sources remain unchanged.

**Applied locally:** backend presentation v14, image
`sha256:f2db597eb0cebe1596ba3d23a5f481769de5e248d3d71aed429e6a057c7658d8`.
The image adds only the three reviewed application files to the previous image,
preserving the exact evaluated dependencies. The ordinary build was stopped
when its moving Python base would have resolved a fresh dependency environment.
Reproduction Dockerfile and runtime hash verification are retained in
`.runtime/answer_upgrade_20261128/`; rollback image is
`agro-weather-backend:before-answer-upgrade-20261128`.
Backend is healthy and `pip check` passed. **12/12 authenticated live HTTP checks
passed**, including saved answers, source identifiers and owned follow-up;
receipt: `.runtime/answer_upgrade_20261128/live_http/`. The temporary validation
account is disabled and its sessions revoked. Frontend image, Weather/MOS,
canonical corpus, active release `agro_v2_r1` and daily IFS collection are unchanged.

## Shared Weather / RAG / Decision measurements

Every meaningful change must name its baseline, fixed evaluation cohort,
measured metrics and output path. `pipelines/system_evaluation.py` unifies the
existing evaluators without generating another corpus or pretending technical
checks are independent quality labels:

```text
accepted Weather test tables -> pinned MAE/RMSE/Bias + matched baseline skills
existing 50 RAG development cases -> current canonical assembler + prior control
existing 150 Decision cases -> full / weather-only / rag-only, published SQL
  -> per-component measurements.csv + failing case IDs + blank review packets
  -> immutable cohort/source manifest -> compatible before/after comparisons
```

Weather uses already measured historical results, not new training or local
scientific bootstrap. RAG executes 100 paired replay cases. Decision executes
450 component cases against one repeatable-read, read-only PostgreSQL snapshot.
Forecasts in these RAG/Decision fixtures are explicitly synthetic; they test
software behaviour, not actual forecast skill. The canonical replay is the
current reference assembler; Decision ablations measure the maintained SQL
component separately, not a causal attribution of the entire live chat route.

```powershell
# Use a new run ID. This temporary container uses current workspace code and
# existing backend dependencies/network, with read-only database transactions.
docker compose run --rm --no-deps --volume "${PWD}:/workspace" --workdir /workspace --env PYTHONPATH=/workspace/backend:/workspace --entrypoint python backend -m pipelines.system_evaluation run --output .runtime/system_evaluation/NEW_RUN_ID
# Compare only after another relevant implementation change and measurement:
python -m pipelines.system_evaluation compare --before .runtime/system_evaluation/BEFORE_ID --after .runtime/system_evaluation/AFTER_ID --output .runtime/system_evaluation/NEW_COMPARISON_ID
python -m pytest tests/test_system_evaluation.py -q
```

Outputs under `.runtime/system_evaluation/` are ignored. `measurements.csv`
records metric values, actual denominators, units, direction, scope and missing
reasons. `weather_comparisons.csv` keeps matched baseline errors and skills;
`failures.json` lists exact failing cases. `rag/answers.jsonl` and
`decision/results.jsonl` retain the actual outputs for inspection. Canonical
source/renderer checks, citation chains, window consistency and execution rates
are engineering metrics. Stage/action coverage exposes how often the system
returns usable content but does not establish correctness. Independent relevance,
answer correctness and decision/action accuracy remain blank until reviewed;
review files are exported with no invented labels. Existing 50/150 cases are
development/technical cohorts, not newly held-out test samples.

Before/after comparison verifies table hashes and rejects changed cohorts,
clocks, knowledge snapshots, corpus/views or Weather result tables. It reports
improved/regressed/unchanged metrics individually; a coverage change is not
called a correctness gain, and no combined system accuracy is manufactured.
API, active releases, source corpus and scheduled collection are not modified.

First actual scorecard: `.runtime/system_evaluation/baseline_20261128_run01/`
contains **80 metric rows**, 100 RAG executions and 450 Decision executions with
zero execution/structural-check failures and unchanged knowledge snapshot.
Canonical reference produced cited answers in **45/50 cases** (p95 replay
latency **275.78 ms**); this is coverage/engineering evidence, not 90% semantic
accuracy. The published SQL Decision component returned **0/150 stage codes**
and **0/150 specific care-action selections** in the full-engine arm. Its
irrigation decisions matched weather-only **150/150 case-by-case**. This exposes
an evidence/scope/action-selection bottleneck; it does not establish that every
abstention is wrong or that the separate canonical reference answers lack care
information. No independent reference labels have been filled in the 150-case
pack. The next targeted investigation is why source-backed crop/stage/care
knowledge does not change these published-component decisions, then remeasure
against the same cohort. **9 scorecard guard/arithmetic tests passed.**

## Kết quả train/validation/test đã có và phần IFS còn chờ

**Mô hình đã có kết quả trên tập test lịch sử để trình bày trong khóa luận.**
Phần chưa có điểm là các dự báo thử nghiệm từ IFS mới thu tháng 11/2026, vì
nhãn tương lai chưa xuất hiện. Không dùng số kiểm thử phần mềm hay số giá trị
dự báo đã lưu để thay cho độ chính xác mô hình.

Code `training/weather_ai_surface/experiment.py::Data` dùng chung cohort L28/H60
để so sánh các kiến trúc. Các mốc dưới đây là **origin UTC**, được kiểm trực tiếp
từ `data/weather/research/era5_state/era5_surface_6h_v1_20261121/windows.parquet`:

| Tập | Origin đầu — cuối | Số lượt dự báo | Vai trò |
| --- | --- | ---: | --- |
| Train | 08/01/2014 00:00 — 31/12/2023 18:00 | 9274 | Học trọng số; chuẩn hóa/khí hậu nền chỉ dùng dữ liệu train theo protocol. |
| Validation | 16/01/2024 00:00 — 31/12/2024 18:00 | 1404 | Early stopping và chọn cấu hình L8 neighbour bằng trung bình ba seed. |
| Test lịch sử | 16/01/2025 00:00 — 30/06/2026 18:00 | 2124 | Báo cáo sai số mô hình đã chốt; không chọn lại cấu hình từ bảng này. |

Mỗi origin dự báo 60 bước sáu giờ. Bộ chia có khoảng cách 360 giờ và code kiểm
nhãn train/validation/test không chồng lấn. `selection_lock.json` ghi rõ chọn
bằng validation và `test_used_for_selection=false`. Tuy nhiên giai đoạn test
lịch sử đã được xem trong các nghiên cứu trước, nên báo cáo ghi đúng tính chất
**đánh giá hồi cứu/khám phá**, không gọi đây là một test mù mới.

Trên toàn bộ 2124 test origins, đủ 18 điểm và 60 leads, L8 ba seed có các kết
quả sau so với **B1: khí hậu nền theo tháng/giờ UTC/điểm, fit từ train**:

| Biến | MAE B1 | MAE L8 | Thay đổi MAE |
| --- | ---: | ---: | --- |
| Nhiệt độ 2 m, °C sai số | 1.111114 | 1.017641 | Giảm 8.41% |
| Điểm sương 2 m, °C sai số | 1.103424 | 1.068186 | Giảm 3.19% |
| Thành phần gió u, m/s | 1.087137 | 1.067682 | Giảm 1.79% |
| Thành phần gió v, m/s | 1.591446 | 1.495581 | Giảm 6.02% |
| Mưa, mm/6h | 1.460230 | 1.346434 | Giảm 7.79% |
| Bức xạ ngắn thuần, J/m²/6h | 832184.692 | 832290.853 | Tăng 0.013% |
| Bức xạ dài thuần, J/m²/6h | 270563.376 | 257303.259 | Giảm 4.90% |

Đây là sai số đã đo, không phải forecast mới. Mưa có đánh đổi: RMSE tăng từ
3.953470 lên 4.007603 mm/6h dù MAE giảm, nên không kết luận cải thiện toàn diện.
Nguồn gốc: `reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124/evaluation/metrics_by_horizon.csv`
(`split=test,H=60`); bảng, cohort và selection lock đã đối chiếu SHA với manifest.

So với **ECMWF RAW và MOS V14**, dùng bộ benchmark riêng đã ghép cùng 531
origin 00Z năm 2025–2026 và cùng mask hợp lệ. Không trộn số của bộ này với
cohort 2124 origins ở trên. Ví dụ MAE hạn 6–24 giờ:

| Biến | RAW | MOS V14 | L8 |
| --- | ---: | ---: | ---: |
| Nhiệt độ 2 m, °C sai số | 1.257305 | 0.623367 | 0.798277 |
| Mưa, mm/6h | 0.955930 | 0.888705 | 1.272583 |

Trên 7 biến × 4 nhóm hạn (6–24h, ngày 2–3, 4–7, 8–15), L8 có MAE thấp hơn
B1 ở 25/28 nhóm, thấp hơn RAW ở 9/28, và thấp hơn MOS ở **0/28**. Đây là so
sánh mô tả các giá trị tương quan, không phải 28 phép kiểm định độc lập. RAW/MOS
dùng dự báo NWP đầu vào; AI độc lập dùng trạng thái quá khứ và lịch, nên kết quả
này so sai số đầu ra, không cô lập riêng tác động của kiến trúc.
Nguồn: `reports/weather_ai/final_point_runs/phase7_full20_v1_20261124_historical_exploratory_2025_2026/metrics.csv`
(`axis=lead_group`, bốn nhóm nêu trên; không trộn thêm ô đúng 360h). SHA bảng đã
khớp manifest và số mẫu của từng cặp so sánh đã được đối chiếu.

**Kết luận được phép viết:** L8 cải thiện một số biến/hạn so với khí hậu nền và
RAW trên benchmark hồi cứu, nhưng chưa vượt MOS V14 trên bốn nhóm hạn đã xét.
**GO dùng kết quả offline này trong báo cáo; NO-GO tuyên bố AI tốt hơn mọi
baseline hoặc suy rộng điểm ERA5 sang IFS vận hành.** MLOps tiếp tục tích lũy
dữ liệu để đo phần chuyển nguồn/vận hành; không phải chờ nó mới có kết quả
nghiên cứu lịch sử. Các mục `forecast_skill=NOT_AVAILABLE` trong lượt IFS mới
chỉ áp dụng cho lượt đó.

## Frozen AI forecasts from daily IFS inputs, 28/11/2026

`pipelines/weather/surface_prospective.py` runs the validation-locked final
L8 neighbour TCN on each archived IFS history, using seeds 20261124/25/26 and
epochs 12/19/18. It preserves the native training scaler, known calendar and
exact grid. The three-seed mean and identity M0 are frozen: no fitting, new
correction or physical clipping. `configs/weather_ai_prospective.json` pins the
registry, selection, imported manifest, native model code, identity parameters
and protected release files; its scope is explicitly experimental and its
source/production approval fields remain false. This experiment does not
manufacture an `InitialStateApproval` or weaken existing serving/runtime gates.

```text
daily verified IFS history -> frozen three-seed L8/M0 experimental inference
  -> 60 six-hour leads x 7 variables x 18 cells, raw predictions + QC
  -> immutable forecast, actual completion time, persistence baseline
  -> full-horizon ERA5/ERA5T reference queue, separate from input-source reference
  -> identical prospective/common-QC cohort metrics once complete labels arrive
```

`surface_collection.tick` now archives a forecast for every newly saved origin
and advances the oldest full-horizon reference job independently of input-source
comparison. A repeated hourly tick reuses the saved forecast rather than running
inference again. Inference errors leave IFS collection and reference acquisition
running; each stage records a sanitized outcome. The Windows task already calls
this coordinator, so subsequent daily data collections use the same path.

```powershell
python -m pipelines.weather.surface_prospective run --candidate-run reports/weather_ai/initial_state_delivery/ifs_candidate_20261128_run01/verified
python -m pipelines.weather.surface_collection tick
python -m pipelines.weather.surface_collection status
# Replace FORECAST_KEY with the output_directory reported by the run:
python -m pipelines.weather.surface_prospective advance --forecast-run .runtime/weather_ai_prospective/FORECAST_KEY
python -m pipelines.weather.surface_prospective render --forecast-run .runtime/weather_ai_prospective/FORECAST_KEY --output .runtime/NEW_FORECAST_FIGURE.png
python -m pytest tests/test_surface_prospective.py tests/test_surface_collection.py tests/test_surface_source_comparison.py tests/test_surface_runtime.py tests/test_surface_forecast_contract.py -q
```

The first actual IFS-driven run was produced on **28/11/2026 at 01:09:26 Vietnam
time** (27/11 18:09:26UTC), from origin 27/11 06:00UTC. It stored **7560 finite
forecast values, zero QC-flagged values, and 7254 prospectively eligible values**.
The remaining 306 values are elapsed instants or flux intervals that had already
started by publication; they are not prospective evidence. Native three-seed
load/forward took approximately **0.073 seconds** on CPU, excluding configuration,
input verification and report generation. The last valid time is 12/12/2026
06:00UTC. The run key is
`27a85ec6b28cc06cb78eed50b79f792ebd4c3cae2fea217e9e8d812977b88cb8`.
**92 targeted tests passed**, including a real saved-weight forward comparison
against an original historical validation fixture and isolated synthetic checks
of future reference scoring/failure recovery. Test fixture errors are excluded
from scientific results. Zero QC flags indicate format/physical checks only,
not verified forecast accuracy.

Outputs remain ignored under `.runtime/weather_ai_prospective/<origin-config-key>/`:
`predictions.npz` retains all three seed outputs, the mean, persistence, QC and
prospective eligibility; `predictions.csv` records exact target/time/grid/interval
identities and provenance; `forecast.json`, `result.json`, measured 300 DPI
`forecast.png`, methods/results and an experiment manifest retain the source,
configuration, timing and artifact hashes. The original checkpoint files are
referenced by path/SHA rather than duplicated. Full-horizon reference bytes and
job receipts live under `.runtime/weather_ai_prospective_reference/`. Completed
verification is written to a separate immutable `<key>_verification/` directory,
with measured MAE/RMSE/Bias by variable and horizon, paired reference/mask arrays,
excluded counts, edition label and a 300 DPI error figure. Partially written
attempts retain failure markers and are never treated as completed forecasts.

IFS delivery is delayed. The origin remains the input's timestamp; the real
model completion/publication timestamp is recorded separately. An instantaneous
value must be valid after publication, and an accumulated flux must have its
entire interval after publication, to enter prospective scoring. Elapsed or
partially elapsed targets are retained but excluded. AI and persistence are
scored only on the exact same eligible cells passing both QC masks; reference
gaps or mixed final/preliminary editions stop scoring. One issue's grid/lead
values are correlated, not independent trials. For these newly collected IFS
forecasts, forecast skill, matched NWP/MOS comparison and source acceptance remain
**NOT_AVAILABLE** until measured; the existing historical benchmark above is
already available and remains valid within its stated retrospective scope.
The initial 8-state source reference is insufficient for this evaluation: the
new queue requests all 60 future valid times / 360 hourly flux intervals.

**GO for experimental forecast accumulation; NO-GO for automatic promotion or
agricultural actions.** The next scientific gate is actual multi-issue matched
forecast verification, including maturity/coverage and common baselines. Setting
`enabled` to false in the prospective config stops new experiment work while
daily IFS/input-reference acquisition continues. Current Weather/chat releases
retain their existing routing.

## Daily Weather AI data collection, 28/11/2026

Collection runs independently of model benchmarking. `pipelines/weather/surface_collection.py`
coordinates a daily IFS history snapshot and hourly ERA5/ERA5T job advancement:

```text
Windows task (hourly checks, daily boundary 20:30 Vietnam)
  -> OS process lock + atomic state ledger
  -> new daily slot: probe latest IFS index, collect an unseen origin
  -> new origin: archive frozen experimental L8/M0 forecast and persistence
  -> saved input/forecast reference plans: check CDS and resume existing jobs
  -> complete reference: paired input comparison, retain metrics and lineage
```

An IFS/reference error does not disable the other acquisition stage. Repeating
the command in the same daily slot skips IFS collection while advancing pending
reference work. Already saved origins are not downloaded again. CDS requests
retain their original job IDs and immutable receipts; provider latency does not
trigger replacement submissions. No benchmark or source acceptance is needed to
start collecting. Scientific source acceptance is still needed before serving
new current AI predictions. This is data-acquisition MLOps; automatic retraining,
final-ERA5 monthly reconciliation and model promotion are outside this worker.

```powershell
# Collect/check now; this starts acquisition directly, without a test-suite gate.
python -m pipelines.weather.surface_collection tick
python -m pipelines.weather.surface_collection status
# Install a persistent Windows task, then inspect or manually run it.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\infra\windows\weather-ai-collection.ps1 -Action Install
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\infra\windows\weather-ai-collection.ps1 -Action Status
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\infra\windows\weather-ai-collection.ps1 -Action Run
# Refresh this repository-owned task's definition after a worker upgrade:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\infra\windows\weather-ai-collection.ps1 -Action Update
# Explicitly stop future checks, retaining collected data:
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\infra\windows\weather-ai-collection.ps1 -Action Remove
```

`infra/windows/weather-ai-collection.ps1` owns installation/status/manual run/removal
of `AgroWeather-AI-Collection`. It uses the installed `pythonw.exe` with an explicit
working directory and least privileges, so scheduled runs open no console window.
The task starts a daily 20:30 trigger with hourly repetition, catches missed
starts when available, and ignores overlapping executions. The computer must
be on with this Windows user signed in; no password is stored. Reboot/sleep can
delay a run, and an offline machine cannot collect data.
`Update` checks the existing task's module, working directory and Windows owner
before replacing its definition; unrelated tasks are never overwritten.

All coordinator state stays under `.runtime/weather_ai_collection/` (ignored):
`state.json` contains unique origins, reference plan locations and the last tick;
`runs/<UTC-id>/` contains per-run outcomes, actual HTTP receipts, candidate/reference
reports and source/config hashes; `raw/<UTC-id>/` retains downloaded IFS bytes.
Reference bytes/jobs retain the existing hash-based directory under
`.runtime/weather_ai_source_comparison/`. The verified existing reference plan is
seeded on first use, so its pending November window is picked up automatically.
Current acquisition status is read with `status`, independently of API, Docker,
database, Weather MOS and the active RAG release. There is no automatic deletion.

Installed on the current Windows host: `AgroWeather-AI-Collection`, enabled,
daily 20:30 Vietnam trigger with hourly repetition. An immediate collection
actually received 56 GRIB messages / 27,503,234 bytes / 1008 finite values under
`reports/weather_ai/initial_state_delivery/daily_seed_20261128_run01/`.
The provider still supplied origin 27/11 06:00UTC, already saved previously;
the coordinator recognises that identity and retains one unique origin rather
than counting this manual recollection as additional coverage. Its initial tick
completed without errors and saved the real waiting-CDS status. **32 targeted
coordinator/reference tests passed**; these did not gate the immediate download.

## Exact-time IFS / ERA5 reference workflow, 28/11/2026

`pipelines/weather/surface_source_comparison.py` continues the saved IFS input
candidate through a reproducible reference workflow:

```text
hashed saved IFS history -> exact dated reference plan -> public CDS date check
  -> one resumable CDS job per fetch -> strict complete reference QC
  -> paired input-source MAE/RMSE/Bias and native-cell values
  -> source/model validation before any current AI release
```

The saved window needs eight states from 25/11/2026 12:00UTC through
27/11/2026 06:00UTC. Four instantaneous variables need those eight times;
three flux variables need all 48 hourly intervals ending at those states.
Six daily requests cover exactly 176 GRIB messages / 3168 native values, which
aggregate to 1008 paired values. No unrelated day/hour combinations are fetched.
The public [CDS catalogue](https://cds.climate.copernicus.eu/api/catalogue/v1/collections/reanalysis-era5-single-levels)
observed this turn advertises coverage only through **21/11/2026**. These
November reference files are therefore **NOT_AVAILABLE**, rather than a failed
comparison or zero error. ERA5T is preliminary (`expver=0005`); final ERA5 is
`0001`. They are labelled separately and cannot be mixed in one comparison.

Run from the repository root; preparation and comparison require new output
directories. The fetch command returns while queued and resumes the same saved
job on the next invocation. It submits no job and reads no credentials while
the public catalogue excludes the requested dates.

```powershell
python -m pipelines.weather.surface_source_comparison prepare --candidate-run reports/weather_ai/initial_state_delivery/ifs_candidate_20261128_run01/verified --output reports/weather_ai/source_comparison/source_compare_20261128_run01
python -m pipelines.weather.surface_source_comparison fetch --plan reports/weather_ai/source_comparison/source_compare_20261128_run01/reference_plan.json
python -m pipelines.weather.surface_source_comparison compare --plan reports/weather_ai/source_comparison/source_compare_20261128_run01/reference_plan.json --output reports/weather_ai/source_comparison/NEW_COMPARISON_ID
python -m pytest tests/test_surface_source_comparison.py tests/test_surface_initial_state.py tests/test_surface_runtime.py tests/test_weather_storage_reconciliation.py tests/test_weather_phase4b_preparation.py -q
```

When dates become available, fetching uses `CDS_API_KEY` from the environment or
workspace `.env`, or the CDS client's standard credential configuration. CDS
credentials and dataset terms must be valid. An uncertain submission stops for
job reconciliation; rerunning never automatically submits a replacement job.
The existing `manual_era5_acquisition.py` owns job receipts, immutable downloads,
checksums and numerical QC; its final-ERA5 default remains strict. The new
workflow explicitly opts into preliminary reference data and immediate return
for pending jobs. `tests/test_surface_source_comparison.py` checks exact cohort
planning, catalogue blocking before credentials, GRIB identity/interval/grid
validation, six-hour sums, source editions, metrics and job resumption.

Generated reference GRIBs, job state and catalogue checks live under
`.runtime/weather_ai_source_comparison/<candidate-payload-hash-prefix>/`.
Reports, exact requests, source/config snapshots, availability PNG/CSV and
manifests live under `reports/weather_ai/source_comparison/`; both are ignored
generated outputs. No new corpus, generated index or release is created.

Verification for `source_compare_20261128_run01`: **110 targeted tests passed**,
including an actual ecCodes GRIB encode/decode roundtrip with synthetic test
values. Actual `prepare`, `fetch` and missing-reference `compare` invocations
were recorded. Fetch returned `WAITING_PROVIDER_REFERENCE`, zero CDS job
submissions and no credential reads; comparison returned `WAITING_REFERENCE_FILES`
with absent metrics. The report contains the real catalogue observation and
test log; synthetic test values are excluded from research results.

Current gate: **GO for the implemented acquisition/comparison workflow;
NO-GO for current AI promotion** until real reference/model evaluation is
available. Paired input differences alone cannot establish forecast skill;
1008 correlated values from one window are not 1008 independent experiments.
The next executable action is to rerun `fetch` against this saved plan once
CDS covers the requested dates, finish its six jobs and then run `compare`.
Weather MOS, historical AI/chat and the active RAG release retain their current
contracts. No model is selected or promoted by this data-only workflow.

## Current AI initial-state delivery, 28/11/2026

`pipelines/weather/surface_initial_state.py` collects an **unapproved IFS input
candidate** for the frozen L8 model. It reads four instantaneous IFS step-zero
fields (`2t`, `2d`, `10u`, `10v`) and three complete prior-cycle0–6h accumulations
(`tp`, `ssr`, `str`) at each of eight six-hour state times, using the exact18
training cells. This is a separate research input path; it does not call MOS,
change model weights/releases, run inference, approve a source or route a new
forecast into chat. IFS inputs differ from the ERA5 training source.

```text
ECMWF Open Data indexes -> bounded single-field HTTP ranges -> strict GRIB checks
  -> exact native18 cells + source/interval/local receipt lineage
  -> 8 x7 x6 x3 candidate NPZ + measured delivery report
  -> matched source-domain evaluation required before source acceptance/inference
```

The collector checks parameter IDs, level/height, units, scan order, coordinates,
valid/source times and complete flux intervals. It converts precipitation metres
to millimetres and preserves signed net longwave radiation. Missing values,
incorrect intervals and physical QC failures stop the run; there is no filling,
interpolation or clipping. `received_at_utc` records actual local reception,
not an invented historical publication time. `--origin latest` probes at most
three recent six-hour origins, retaining actual404 responses in the receipts.

Run from the repository root with a **new run directory**:

```powershell
python -m pipelines.weather.surface_initial_state collect --origin latest --output reports/weather_ai/initial_state_delivery/NEW_RUN_ID
python -m pipelines.weather.surface_initial_state render --from-run reports/weather_ai/initial_state_delivery/EXISTING_RUN_ID --output .runtime/weather_ai_initial_state/NEW_RENDER_ID
python -m pytest tests/test_surface_initial_state.py tests/test_surface_runtime.py tests/test_surface_forecast_contract.py -q
```

GRIB/index files and the candidate NPZ stay under
`.runtime/weather_ai_initial_state/NEW_RUN_ID/`; do not commit them. Processing
metrics, all1008 intermediate values, source/HTTP receipts,300DPI diagnostics,
methods/results and a hashed source/experiment manifest go to the requested
report directory. `tests/test_surface_initial_state.py` covers the history/grid,
wrong radiation product, incomplete flux interval, physical/missing-data checks,
ignored HTTP ranges and non-overwrite boundary.

The28/11 collection `ifs_candidate_20261128_run01` actually delivered1008 finite
values from56 GRIB messages (27,503,234 downloaded bytes). Its latest available
state origin was27/11/2026 at06:00UTC (13:00 Vietnam); the12:00UTC origin probe
returned404. The saved receipts retain this latency and do not relabel the data
as a newer origin. `render` verifies saved report/raw/payload hashes and rebuilds
tables/figures in a new directory with zero provider calls. It also emits the
explicit ERA5/IFS source-contract comparison; matching format is separate from
source-domain acceptance.

The verified reconstruction and72 passing targeted tests are under
`reports/weather_ai/initial_state_delivery/ifs_candidate_20261128_run01/verified/`.
The local ERA5 reference ends31/07/2026 at18:00UTC, so it matches0 of these8
November state times. A paired domain experiment cannot yet be measured from
the existing local reference; acquire the corresponding ERA5 reference when
available rather than treating IFS/ERA5 format equality as scientific acceptance.

The next gate is a matched, frozen-model IFS-input/ERA5-input comparison and
prospective forecast/reference evaluation. Delivery/format success alone does
not establish source-domain equivalence or forecast skill. Current AI remains
unavailable until source acceptance; the normal Weather branch and historical
AI/RAG integration continue with their existing release.

## Weather AI connected to normal chat, 27/11/2026

Open `http://localhost:8080/weather/ai` after signing in, or follow the Weather AI
link on `/chat`. The existing research chart now runs inside the application:
select a cataloged run/grid, load its60 six-hour steps, and ask through the same
authenticated `POST /api/chat` used by the normal RAG route. Answers, source
citations, follow-ups and AI provenance are saved in the user's conversation.

Visual verification and a bounded scope repair completed on28/11/2026 using
native Chrome. Desktop and emulated tablet/mobile layouts were inspected;
forecast loading also passed with `prefers-reduced-motion: reduce`. The question
field now occupies a full form row. A shade follow-up exposed an indoor
greensprout illuminance reference being applied to ordinary leaf-crop care:
the product-scope filter now rejects that transfer for every topic, including
care projections whose original variable is retained only in fact context.
The same deployed follow-up was checked again and no longer returns the
2000–2500lux sprout value. The corpus and its source statements are unchanged.

This is **accepted historical L8/M0 replay**, not a newly available current AI
forecast. The catalog has1404 diagnostic2024 origins and2124 historical2025–2026
origins; its last issue is2026-06-30T18:00Z. Actual initial-state delivery for a
current forecast remains NOT_AVAILABLE. The normal current-Weather route stays
explicitly separate; an AI error does not substitute MOS or Open-Meteo. An AI
answer displays actual point/uncertainty data for the selected historical window
and source-bound agricultural references, but cannot authorize a current care
schedule, dosage or rainfall warning.

```text
/weather/ai -> GET /api/research/weather/surface15d/runs + selected forecast
  -> accepted ForecastEngine (immutable artifact/checksum binding, cached replay)
  -> POST /api/chat {v2, reference, weather_mode: ai_retrospective, weather_run_id,
                    exact registered grid, explicit dashboard_window}
  -> canonical RAG -> labelled AI diagnostics + original source references
  -> owned conversation + AdviceTrace + response snapshot
```

| Source file | Responsibility in this integration |
| --- | --- |
| `backend/app/services/weather/ai.py` | Lazy accepted engine/catalog, exact run/grid/window validation, controlled unavailability and literal historical forecast diagnostics. No fitting or current-provider fallback. |
| `backend/app/services/weather/surface_shadow.py` | Existing point/probability/derived context with experimental eligibility guards. The unchanged FAO56 scalar RH calculation no longer imports offline plotting dependencies. |
| `backend/app/services/chat/service.py` | Runs selected AI alongside canonical RAG, bypasses the operational care Engine/current providers for replay, serializes source provenance and saves AI run IDs outside the operational ForecastRun FK. |
| `backend/app/services/chat/context.py`, `backend/app/schemas/chat.py` | Explicit source/run request and response contract; owned follow-ups keep the selected run/window, switching source/run cannot inherit another forecast window. |
| `backend/app/services/agronomy/canonical_reference.py` | Source-bound reference retrieval and species/system/stage/product-scope vetoes; greensprout-specific conditions cannot answer ordinary leaf-crop care. |
| `backend/app/api/routes/weather.py` | Read-only AI catalog/forecast endpoints on the existing backend. |
| `frontend/src/pages/surface-shadow-page.tsx`, `frontend/src/App.tsx` | Authenticated `/weather/ai` route, actual catalog selection and shared source-rendering chat with persisted history. |
| `frontend/src/surface-shadow.css` | Existing research-page layout, responsive chart/table scroll regions, full-row question field and reduced-motion rules. |
| `frontend/src/pages/chat-page.tsx`, `frontend/src/types/index.ts` | Link from ordinary chat and typed AI source/run fields. |
| `pipelines/knowledge/agronomy_evaluation.py` | `ai-weather` HTTP profile:5 crops, an owned follow-up,4 invalid selections, current Weather control and follow-up. |

Compose enables `WEATHER_AI_RESEARCH_ENABLED` and mounts `pipelines/`, `training/`
and existing `reports/weather_ai/` **read-only** into the backend. No model is
downloaded or copied into the image. `backend/requirements.txt` adds pinned
Pandas2.2.3 required by the existing accepted reader. No schema migration, new
corpus/index or soil runtime inputs are introduced. The prior operational Weather
configuration and knowledge release remain unchanged; hybrid remains disabled.

To reproduce, run `docker compose up -d --no-deps --no-build backend frontend`
after building the current backend/frontend. The normal full builds use
`docker compose build backend frontend`; the local incremental recipe is
`.runtime/rag_rollout_20261127/Dockerfile`. Check backend `/ready`, then:

```powershell
python -X utf8 -m pipelines.knowledge.agronomy_evaluation live-chat-check --profile ai-weather --base-url http://127.0.0.1:8080 --output reports/weather_ai/chat_integration/ai_chat_http_new
```

Evidence for this integration is under
`reports/weather_ai/chat_integration/weather_ai_chat_v1_20261127/`. It evaluates
integration/processing, not new forecast accuracy, irrigation efficacy or model
selection. **640 backend tests and20 frontend contract tests passed**, as did
frontend typecheck/build. The authenticated12-case HTTP profile passed with zero
errors/check failures again after the product-scope repair, following removal of the offline plotting import from runtime
RH diagnostics. The selected real AI grid returns420 point values and60
probability leads; all validation accounts were disabled after trace checks.
The fixed50-case RAG replay made100 executions with zero errors/check failures
and unchanged SQL; all50 current-route answer texts match the preceding release.
Browser visual acceptance is **VERIFIED_NATIVE_CHROME_VISUAL_QA**. The actual
forecast, sourced answers, owned follow-ups, saved conversation and logout were
observed in the user's localhost tab. Viewport/check details and the preserved
before/after answers are in `visual_qa.json` and `visual_trace_audit.json` under
the evidence directory. This uses Chrome device emulation; physical-device and
frame-timing validation remain unavailable. Sampled console output showed two
existing React Router migration warnings. No independent agronomic accuracy
claim is made. Current repair rollback tags are
`agro-weather-backend:before-sprout-scope-20261128` and
`agro-weather-frontend:before-ai-form-20261127`; the earlier backend integration
rollback `agro-weather-backend:before-ai-chat-20261127` is also retained. The
frontend image from before the first AI integration was unavailable for tagging.
Next operational step is verifying a delivered initial-state source
and its feature/availability contract before current AI forecasting can be enabled.

## Weather thesis report with measured training results, 27/11/2026

`reports/weather_ai/thesis/report_update_20261127/` contains a revised copy of
the supplied Word report, eight figures rendered from accepted saved results,
five added architecture/training tables, and `source_manifest.json` with input
hashes. The original Word file and all accepted model artifacts remain unchanged.
The additions document the actual L8 TCN layers, Surface v3 and OOF training,
M0 selection, matched point errors, quantile coverage and rain abstention.
This is report preparation; it does not run training or scientific evaluation.

The preparation helpers in `.runtime/weather_report_update_20261127/` separate
saved-table plotting (`prepare_figures.py`), native Word editing and pagination
(`build_report.ps1`), and PDF page previews (`render_qa.py`). Run them in that
order to reproduce this local report revision. Production remains unchanged;
operational initial-state verification and final integration gates still apply.

## Agricultural synthesis and RAG, 27/11/2026

The reference path now lives in `ChatService`, behind
`RAG_V2_ENABLED=true` and `RAG_CANONICAL_REFERENCE_ENABLED=true`.
General agronomy questions can return sourced information without an age or
location. Specific forecast questions still need a location. Source stage,
cultivar, growing system and DAS/DAT/DAC remain explicit; an age alone does
not establish a stage. The study-area label is former Bình Định, within current
Gia Lai, rather than Hoài Nhơn alone.

```text
POST /api/chat (v2 + reference)
  -> authorize conversation; resolve crop/question and owned care-context replies
       -> remember explicit planting fields and separately labelled user reports
       -> ask only missing context; retain asked interval, re-read Weather
  -> checksum-bound canonical growth/care views -> scope/purpose filters + BM25
       -> distinguish stage/numeric evidence gaps from general references
  -> exact source renderer + citation/content validation
  -> only if views cannot answer the requested condition and optional hybrid is enabled:
       existing eligible original chunks -> E5/Qdrant + BM25 -> RRF shortlist6
       -> singleton BGE -> labelled research quotation, never a field threshold
  -> if forecast requested: existing MOS6h and separate hourly provider
       -> existing SQL-authorized Decision Engine -> reference answer + trace
```

Main changed responsibilities:

| Path | Responsibility |
| --- | --- |
| `backend/app/services/agronomy/canonical_reference.py` | Lazy immutable view cache with manifest/input/output checksums; question-specific harvest/hazard/purpose filters, embedded age-origin and water-system guards; observable-harvest-criterion and action-first care ranking; explicit condition-gap metadata and leading gap explanations; reviewed Vietnamese source rendering with original excerpts and strict validation; shared scope clarification; optional existing-model hybrid adapter with model/query cache invalidation and per-query timers. |
| `backend/app/services/agronomy/planning.py` | Existing forecast scheduling and conditional care selection; distinguishes time `giờ` from wind `gió`, including fertilizer timing questions. |
| `backend/app/services/chat/service.py` | Routes permitted reference requests, preserves partial knowledge answers, combines existing Weather/Engine output, saves source IDs and scopes in history/trace, and keeps published/preview paths separate. |
| `backend/app/services/chat/context.py` | Resolves owned follow-ups and explicit coordinates/planting/age; collects irrigation method/area and previous fertilizer/harvest reports separately from verified observations; asks only missing context, resets plot-specific reports when crop/site changes, and never reuses a saved forecast. |
| `backend/app/services/agronomy/presentation.py` | Displays both existing SQL locators and canonical physical/printed PDF pages. |
| `backend/app/services/agronomy/lifecycle.py` | Correct study-area metadata to former Bình Định. |
| `backend/app/core/config.py`, `.env.example`, `compose.yaml` | Reference/optional-hybrid switches and read-only canonical/view/model artifact mounts. |
| `backend/requirements.txt` | Pins PyArrow21 for the backend view reader; existing model packages stay pinned. |
| `pipelines/knowledge/agronomy_evaluation.py` | Maintains the original150-case evaluator, frozen50-case preparation, paired read-only SQL replay, explicit answer-hash-bound agent content comparison, ungraded shuffled review-packet export, bounded model lifecycle smoke, paired actual E5/Qdrant/BM25/BGE policy benchmark and authenticated live HTTP acceptance through the deployed proxy. |
| `configs/rag_sources/canonical_chat_cases_v1.jsonl` | Ten development questions per crop with input, candidate source/fact IDs, supported points, forbidden inferences and clarification needs; agent draft, **not human gold**. |
| `tests/test_canonical_chat.py` | Actual FastAPI/ChatService routing for all5 crops, persistence, rollback, tamper/injection, laboratory-temperature, scope, missing-information and Weather interval safeguards. |

The existing two view files below remain the only structured synthesis inputs.
There is no second corpus, no new soil runtime input and no active release or
Weather/MOS model change. Canonical data never grants a new executable action.
The upgraded backend is now **deployed locally** at `http://localhost:8080`.
The served frontend bundle was checked to send `v2` + `reference`, and the real
proxy, authentication, Redis admission, chat route, database trace and saved
conversation were exercised together. Only backend was recreated. The existing
Weather configuration/model files were retained from the prior image and their
before/after SHA256 values match. There was no pending schema migration.

**Answer-quality assessment, 27/11/2026:** a subsequent explicit self-review of
all50 saved answers found19 adequate within their bounded reference/control
purpose,21 partial or missing-evidence answers, and10 needing retrieval/scope/
presentation repair. These are agent rubric judgements, not independent accuracy
scores. The12-answer deployment review and500 passing tests were insufficient
to claim complete answer quality. Before the semantic repair, harvest queries retrieved
seedling/botanical material, upland water-spinach harvest can include water-grown
regrowth guidance, and rain/wind queries can include hydroponic rain-dilution
context. The application is functionally deployed; the answer-quality completion
gate remains open. Full case IDs and rationales are in
`reports/agricultural_canonical/live_rollout_20261127/full_50_content_review.json`.

**Semantic repair, 27/11/2026:** the ten identified failures now have targeted
regression checks in `tests/test_canonical_chat.py`. Retrieval rejects seedling/
botanical and regrowth material for first-harvest readiness, hydroponic/water-grown
guidance for upland crops, flower/pollination facts for leaf-crop protection,
post-flood recovery for future-rain prevention, and Kc rows used as watering doses.
Care questions lead with actions; harvest questions lead with compatible source
age references and explicitly withhold readiness conclusions based on age alone.
DAS/DAT guards also read the original care metadata when the view stage is
`GENERAL`; unresolved planting origins are labelled rather than converted.
The source packet carries the request age so the exact renderer can validate
the same answer without borrowing unrecorded request context. For rain/wind
questions with canonical evidence, the answer leads with that evidence and adds
the Engine's fresh interval metrics separately; an SQL-only shelter-evidence gap
cannot override compatible canonical references. Missing rain hours and wind
samples remain explicit, without creating a new authorized action. No corpus rebuild,
model/index download, Weather change or SQL release promotion is needed.
Validation artifacts are under
`reports/agricultural_canonical/semantic_repair_20261127/`; `replay/` retains the
first failed validation attempt; `verified_replay/` precedes the final Weather
presentation repair and `final_replay/` records the final source version.
These development regressions do not replace independent relevance/answer labels.

**Harvest and Vietnamese presentation repair, 27/11/2026:** harvest retrieval now
reserves a slot for a source-backed observable criterion alongside age references,
prefers an explicit upland source within compatible age origins, deprioritizes
unresolved source conflicts and excludes unconfirmed head-lettuce criteria and
long mixed pesticide passages. The answer puts age-origin uncertainty first.
Reviewed full-passage/sentence Vietnamese templates cover the supported harvest
and water-spinach light passages; unmatched text remains verbatim. They preserve
source numbers/units and conditions, without converting weeks, inches or crop
ages. Original `source_excerpt` text stays in the citation packet, and the
deterministic validator checks the translated answer as well as citations.
DAT-versus-DAS comparison questions receive a direct explanation through the same
helper in live chat and offline replay, rather than a generic clarification.
The six development examples have targeted source/translation regression tests.
Artifacts for this iteration are in
`reports/agricultural_canonical/presentation_repair_20261127/`.
The presentation repair is now **deployed** as
`agro-weather-backend:presentation-20261127`, with rollback tag
`agro-weather-backend:before-presentation-20261127`. **534 tests passed**;
the50-case/100-execution replay had zero execution/check failures and unchanged
SQL. The12-call authenticated `reference-presentation` HTTP profile passed with
zero failures; all six target answers matched the source-reviewed offline answers.
HTTP median100.91ms/max4.25s include history verification and real Weather I/O
when requested. The validation account was disabled and its sessions revoked.
See `presentation_repair_20261127/acceptance.json`, `replay/` and `live_http/`.
No new agronomic evidence or independent human labels were added, and the earlier
24/26/0 content grades are a historical snapshot, not a rescore of this revision.
The next care-context implementation follows below.

**Care follow-ups, 27/11/2026:** the reference route now collects location,
explicit crop age/origin and planting method, then irrigation method/area or
previous fertilization/harvest plans as needed. Plain replies such as
"gieo trực tiếp 12 ngày" retain the original care question and forecast interval.
"Bón 3 ngày trước" and "còn 10 ngày nữa thu hoạch" remain conversational reports,
not forecast dates or verified `FieldObservations`. Supplied items are not asked
again; an acknowledged unknown remains a limitation without a repeated prompt.
Changed crop/site clears the old plot's reports. Weather is requested again on
every located forecast turn. This improves context collection; it does not supply
missing agronomic evidence or authorize a watering dose/fertilizer delay.
Development verification covers ten three-turn cases (all5 crops × watering and
fertilization). The `care-followups` live profile exercises those30 turns through
the real application and saves requests, answers, engineering checks and timings.
Current validation/deployment evidence is recorded under
`reports/agricultural_canonical/care_followups_20261127/`.
This version is deployed as `agro-weather-backend:care-followups-20261127` at
`http://localhost:8080`; rollback is
`agro-weather-backend:before-care-followups-20261127`. **551 tests passed**.
The paired50-case/100-execution replay had zero errors/check failures and
unchanged SQL. Compared with the preceding presentation version, exactly the ten
watering/fertilizer answers gained context questions; the other40 answers match.
The30-turn authenticated HTTP check passed with zero errors/check failures;
all30 traces preserved reports separately from `FieldObservations`. Final turns
did not repeat collected questions. The isolated validation account was disabled
and its sessions revoked. See `care_followups_20261127/acceptance.json`,
`live_http/` and `replay/`. Live MOS remained stale and available hourly data did
not cover every requested rain hour; a definite care schedule is still withheld.
The ten named stage/numeric evidence gaps and optional hybrid policy were
subsequently assessed in the iteration below. No soil runtime fields are added.

**Ten condition gaps and actual hybrid comparison, 27/11/2026:** the ten named
questions were checked against the existing canonical values and targeted source
sections. No compatible numeric gap was filled: general growth ranges do not
establish germination conditions or seedling RH; fixed study environments are
not optimal ranges. Answers now state the exact missing condition/stage first,
then label any available general reference. `condition_gaps` is response metadata,
not a second corpus. Optional hybrid can search a partial condition gap even when
a qualitative/general view exists; research excerpts cannot clear that gap.

`reports/agricultural_canonical/gap_hybrid_20261127/gap_resolution.json` records
exactly10 cases, available values, source/fact IDs, rejected near matches and the
evidence still needed. For example lettuce AIR RH65–75% is a general reference;
it does not establish a seedling-specific range. Coriander55–68°F is a soil
germination reference, not air temperature or a new soil runtime input. The water
spinach monograph's below25°C statement has unresolved upland applicability.

The paired50-case/100-execution `canonical-hybrid-benchmark` uses actual existing
E5/Qdrant/BM25/RRF/BGE models/indexes, with no Weather/provider calls, downloads,
SQL/index writes or release change. Structured and hybrid both retained10
condition gaps and had zero execution/check failures. Hybrid added3 research
excerpts for one question; the other9 gap queries had no rights/scope-eligible
original chunks. Those3 excerpts concern temperature/ozone and do not establish
seedling RH. Model loading/hash checks took34.45s and reranking13.44s in that cold
call (49.36s total). This is the configured fallback-policy benchmark: models
were actually invoked on1/50 queries, not an unconditional dense50-query test.
**NO-GO for enabling hybrid in normal chat:** no demonstrated improvement for
the ten target gaps. Keep `RAG_CANONICAL_HYBRID_ENABLED=false`. These development
results are not independent relevance/answer accuracy. See `hybrid_pair/` and
the decision in `acceptance.json`. The gap-first answer change is deployed as
`agro-weather-backend:gap-clarity-20261127` with rollback tag
`agro-weather-backend:before-gap-clarity-20261127`. **562 tests passed**; the
paired SQL replay made100 executions without errors/check failures or SQL
changes. Exactly the ten target answers changed; the other40 answers match the
preceding version. `source_snapshot/` binds the two modules used in the actual
hybrid benchmark to its recorded hashes. The original `live_http/` check expected
the missing-condition text before the mandatory reference label and reported10
checker failures; `verified_http/` uses the corrected label-aware check.
The corrected12-call authenticated profile passed with zero errors/check
failures, including all ten gap leads and a Weather/follow-up control. Both
isolated validation accounts were disabled and their sessions revoked.
Next integration stage is connecting the new
Weather AI branch to chat with explicit retrospective/current-data provenance;
the running Weather/MOS route is unchanged by this RAG work.

The earlier semantic repair was **deployed locally at port8080** (image
`agro-weather-backend:semantic-final-20261127`). Validation: **523 tests passed**;
the final paired50-case replay made100 executions with zero execution/check
failures and unchanged SQL. Twelve authenticated final HTTP requests passed,
including the ten reviewed failures and a saved-conversation follow-up; those
specific retrieval defects did not recur in the saved answers. HTTP median was
217.54ms and maximum8.60s, including real Weather I/O and history verification.
An earlier cold/provider run reached30.76s, so latency is still variable.
The final offline canonical replay median34.79ms excludes provider/model I/O.
See `semantic_repair_20261127/repair_acceptance.json`, `final_replay/` and
`final_http_ready/` under `reports/agricultural_canonical/`. Both new isolated
validation accounts were disabled and their sessions revoked. The current
answer-quality gate remains open: missing agronomic evidence, independent answer
labels, optional-hybrid evaluation and clearer Vietnamese presentation remain.

**Completed content self-evaluation, 27/11/2026:** the same50 questions now have
explicit before/after judgements bound to each saved answer's SHA256. Under the
existing A/B/C rubric, counts changed from **19/21/10 to24/26/0**: ten improved,
forty unchanged, none regressed. A means adequate for the bounded reference or
control question; B means partial or a correctly acknowledged missing-evidence/
input gap; C means a retrieval/scope/presentation defect needing repair. Five
former C answers became A and five became B. These are implementing-agent
judgements on development cases, not independent or population accuracy scores.
This supports the claim that the deployed reference path improved on the
reviewed cohort; it does not establish that every practical request is complete.

`reports/agricultural_canonical/content_evaluation_20261127/` contains100 explicit
review rows with reasons, `scored/quality_comparison.json`, and a compact
`remaining_work.json` covering all26 B cases: ten missing compatible stage/numeric
references, five watering/context gaps, five fertilizer scheduling gaps with
stale fixture Weather, four partial harvest answers and two presentation issues.
`REVIEW_GUIDE.md` explains the rubric and independent handoff. The shuffled100-row
packet includes answers, original evidence and source scopes, with no grades or
variant names. The independent review template is blank; no human scores were
created. The review key is separate and should be withheld from reviewers.
The new scorer passed31 evaluator tests, including stale-hash, missing/duplicate
label, changed-question and mislabelled-human rejection. This evaluation changed
no chat runtime, corpus, active release or Weather configuration. Next: obtain
actual independent reviews and address the named partial cases; do not rescan
the processed corpus merely to regenerate inventories.

The live answer review found and fixed three concrete content problems: ambiguous
degree-symbol OCR such as `250C`, extra water-spinach context with an unreported
growing system, and pre-sowing fertilizer advice selected for an existing12-DAS
crop. Untyped ambiguous OCR is now excluded rather than guessed. General species
references with unresolved upland applicability are labelled explicitly. Unknown
numeric ranges are stated when only qualitative guidance exists. Maize versus
coriander clarification now explains the actual species mismatch directly.

Earlier deployment evidence is in
`reports/agricultural_canonical/live_rollout_20261127/`:

- `deployment_receipt.json`: running image, feature flags, unchanged Weather
  hashes, active SQL release, deployed source hashes and rollback image.
- `verified_http/answers.jsonl` and `summary.json`: twelve actual authenticated
  requests through port8080 after the fixes, including all5 crops, missing RH,
  sample-drying/species/system traps, real Weather and an owned follow-up.
- `content_review.json`: explicit agent review of all12 deployed answer/source
  pairs and the three fixed defects. This is not independent human gold.
- `replay_after_fixes/`: same50-case paired replay after the content fixes;
  100 executions, zero errors/check failures, SQL reference fingerprint unchanged.

Live HTTP acceptance returned10 answers and2 controlled gap/clarification
responses, with zero execution or engineering-check failures. Median chat plus
saved-history verification was75.82ms; the Weather request took3.75s. The current
six-hour MOS run is stale (2026-11-14T12:00Z); live Open-Meteo hourly data was
available but did not cover every requested hour. The answer did not replace
missing hours with a dry interval or turn the old MOS into a fresh forecast.
The two isolated validation accounts were signed out and disabled; existing user
accounts were not changed. Normal app users can use this backend now.

With the pinned backend dependencies installed, run from the repository root:

```powershell
python -m pytest tests/test_canonical_chat.py tests/test_chat_followups.py tests/test_chat_time_windows.py tests/test_advisory_explanation.py tests/test_agronomic_knowledge.py tests/test_crop_knowledge.py tests/test_canonical_retrieval.py -q
python -m pytest tests/test_agronomy_evaluation.py tests/test_agronomy_eval_safety.py tests/test_agronomy_functional_safety.py tests/test_agro_rag_v2.py -q
# Existing PostgreSQL must be reachable by DATABASE_URL; transaction is read-only.
python -X utf8 -m pipelines.knowledge.agronomy_evaluation canonical-benchmark --output reports/agricultural_canonical/chat_benchmark_new
# Optional: uses existing local E5/BGE files and the isolated research Qdrant.
python -X utf8 -m pipelines.knowledge.agronomy_evaluation canonical-hybrid-smoke --output reports/agricultural_canonical/hybrid_smoke_new.json
# Paired policy benchmark with actual pinned models/index; new output directory:
python -X utf8 -m pipelines.knowledge.agronomy_evaluation canonical-hybrid-benchmark --output reports/agricultural_canonical/hybrid_pair_new
# Optional bounded deployed check: creates a local validation account and12 saved
# turns at proxy-safe spacing. Credentials stay in memory; output refuses overwrite.
python -X utf8 -m pipelines.knowledge.agronomy_evaluation live-chat-check --base-url http://127.0.0.1:8080 --output reports/agricultural_canonical/live_check_new
# Replay the ten reviewed failures, one Weather case and its owned follow-up:
python -X utf8 -m pipelines.knowledge.agronomy_evaluation live-chat-check --profile reviewed-repairs --base-url http://127.0.0.1:8080 --output reports/agricultural_canonical/repair_live_new
# Check the six harvest/language repairs plus controls and a Weather follow-up:
python -X utf8 -m pipelines.knowledge.agronomy_evaluation live-chat-check --profile reference-presentation --base-url http://127.0.0.1:8080 --output reports/agricultural_canonical/presentation_live_new
# Ten three-turn watering/fertilizer conversations with fresh Weather services:
python -X utf8 -m pipelines.knowledge.agronomy_evaluation live-chat-check --profile care-followups --base-url http://127.0.0.1:8080 --output reports/agricultural_canonical/care_live_new
# Ten exact condition gaps plus a located Weather control and follow-up:
python -X utf8 -m pipelines.knowledge.agronomy_evaluation live-chat-check --profile condition-gaps --base-url http://127.0.0.1:8080 --output reports/agricultural_canonical/gap_live_new
# Score the explicit agent review and export an ungraded packet; use a new output:
python -X utf8 -m pipelines.knowledge.agronomy_evaluation compare-canonical-reviews --before reports/agricultural_canonical/live_rollout_20261127/replay_after_fixes/answers.jsonl --after reports/agricultural_canonical/semantic_repair_20261127/final_replay/answers.jsonl --reviews reports/agricultural_canonical/content_evaluation_20261127/agent_reviews.jsonl --output reports/agricultural_canonical/content_review_recheck_new
```

The50 cases are already frozen. `prepare-canonical-cases --cases <new-version-path>`
is only for preparing a future draft and refuses to overwrite an existing pack.
Benchmark outputs also refuse overwrite. On a host that cannot reach Compose
PostgreSQL/Qdrant, run the same commands in a disposable backend container on
`agro-weather_default`, mounting this repository at `/work`, setting
`PYTHONPATH=/work/backend:/work`, and mounting only the output directory writable.
The backend image must include the updated requirements. No embeddings need to
be regenerated. Models/indexes stay outside the image in existing read-only mounts.
The earlier related suite passed500 tests; the current semantic-repair suite
passed **523 tests** after the final Weather presentation fix;
`docker compose config --quiet` also passed. Host tests emitted the existing
SQLAlchemy1.4 deprecation warning; the pinned container replay used SQLAlchemy2.

The initial canonical rollout used the prior immutable backend image plus PyArrow21 and
the updated backend source, preserving its Weather files. The small Docker build
context and recipe are retained under `.runtime/rag_rollout_20261127/`.
That rollout tag was `agro-weather-backend:canonical-20261127`; the old image is
retained as `agro-weather-backend:before-canonical-20261127`.
For an ordinary future full build, use `docker compose build backend` then
`docker compose up -d --no-deps backend`, checking Weather/config differences as
part of that release. To restore the preserved application image locally:

```powershell
docker tag agro-weather-backend:before-canonical-20261127 agro-weather-backend:latest
docker compose up -d --no-deps --no-build backend
```

The reference route can also be rolled back with
`RAG_CANONICAL_REFERENCE_ENABLED=false` and a backend recreation.
Keep `RAG_CANONICAL_HYBRID_ENABLED=false` for the normal structured path;
enabling it explicitly allows slow cached-model research fallback when views
have no compatible answer. It never downloads model files.

Engineering results and all raw paired answers are under
`reports/agricultural_canonical/chat_benchmark_20261127_accepted/`.
Earlier attempts retain their actual failures in sibling directories; the final
receipt binds the evaluated code and input checksums. These are development
regressions, not a held-out scientific quality test. Precision/Recall/MRR/nDCG
and independent answer correctness/usefulness remain **NOT_AVAILABLE** pending
independent source/answer review. Execution success and the number of answers
must not be presented as agronomic accuracy. Local rollout and targeted agent
content review are now complete as documented above. Remaining work is targeted
knowledge-gap filling and independent quality review alongside the usable app,
not a prerequisite that keeps the upgraded RAG undeployed.

Measured in the isolated CPU container with the same existing252 SQL reference
records, frozen clock and synthetic Weather fixtures for both variants:

| Variant | Answer / clarification | Execution errors | Assembly p50 / p95 |
| --- | --- | --- | --- |
| Preceding reference path | 10 / 40 | 0 | 0.04 / 146.91ms |
| Canonical reference path | 45 / 5 | 0 | 84.54 / 309.65ms |

The new path has45 source-bound packets and zero failed engineering checks;
these are **not45 independently verified correct answers**. The earlier path's
low median mostly measures clarification responses. The first canonical call
included cold view validation and took677.69ms. Provider/network and Gemini
latency are excluded for both; no claim of faster end-to-end production chat.
SQL reference fingerprints remained identical before/after the read-only replay.

The separate real E5/BM25/Qdrant/RRF/BGE smoke returned3 research contexts from
a shortlist of6 on each of two identical questions. Total cold/warm time was
45.62/8.85s; measured BGE time was16.09/8.30s. Model-cache stats show one load
and one reuse; query embeddings were cached. This two-request resource smoke
is not a relevance result or comparison with the older25s sample. Heavyweight
fallback stays opt-in because CPU cold latency remains substantial.

Actual source-bound examples from the50-case run:

- “Nhiệt độ thích hợp cho cải xanh ăn lá?” → source says18–22°C for its listed
  leaf-vegetable group; Khuyến nông source, physical PDFpage59. A separate
  germination question returns15–20°C possible and20–25°C favourable from
  its own source, without merging the ranges.
- “Rau muống cạn cần nhiệt độ nào?” → source says25–30°C, physical PDFpage207;
  it remains a source reference with no assumed local calibration.
- “Độ ẩm không khí cho cải xanh ở giai đoạn cây con?” → explicitly reports
  that compatible evidence is missing, rather than substituting leaf height.

Canonical typed values may repair a degree-symbol OCR error such as `300C`
to `30 °C` only when the existing structured bound confirms30. The original
source statement remains in the packet; unknown numbers are never repaired by
guessing. Locators, fact/evidence/version IDs and cultivation/age constraints
remain available in the response trace.

Current outputs are regenerable views of the existing canonical corpus, not a
second corpus. Read actual values, actions, source links and missing information
in `reports/agricultural_canonical/crop_knowledge/CROP_KNOWLEDGE_VALUES.md`.
The two complete machine-readable views are `crop_growth_conditions.parquet`
and `crop_care_practices.parquet` in that directory. `missing_information.json`
contains five crop entries with four core stages each, not a research grid.
Growth references, measured observations and experimental settings remain
separately labelled. General references are not copied into every stage.
Air humidity, soil moisture, DAS/DAT/DAC, growing systems, cultivars and source
qualifiers remain distinct. No soil input was added to runtime.

```text
Canonical facts + mappings + evidence + source versions + care projections
  -> crop_knowledge.py read-only growth/care views -> actual values + concise gaps
Reviewed eligible original sections -> exact E5 chunks -> existing E5 vectors
  -> isolated research Qdrant + BM25 -> RRF -> optional resource-tested BGE
  -> source-context search (no provider, no production publication)
Weather/MOS + existing SQL active release -> existing runtime (unchanged)
```

New maintained source responsibilities:
- `pipelines/knowledge/crop_knowledge.py`: read-only cross-source views, preserved
  values/scope/provenance, regenerable Parquet exports and concise reading view.
- `pipelines/knowledge/run_canonical_rag.ps1`: isolated Docker Index/Probe/Check/
  Search operations using the existing image and E5 cache, without release changes.
- `pipelines/knowledge/canonical_retrieval.py`: additionally verifies finalized
  transport without a container Parquet dependency, acquires one pinned reranker,
  runs a fixed pipeline profile and answers arbitrary source-context queries.
- `tests/test_crop_knowledge.py`: cross-source ranges, scope, missing guidance,
  care conditions, source bindings and read-only/idempotent export regressions.

Run from the repository root:

```powershell
python -X utf8 -m pipelines.knowledge.crop_knowledge
# E5 has completed; do not encode again. Index is idempotent and verifies existing points.
powershell -File pipelines/knowledge/run_canonical_rag.ps1 -Stage Index
# Single arbitrary question; add -Rerank after the BGE resource probe passes.
powershell -File pipelines/knowledge/run_canonical_rag.ps1 -Crop rau_muong -Question 'Rau muống cạn cần nhiệt độ và tưới nước như thế nào?' -Rerank
```

The latest source-context result is `reports/agricultural_canonical/rag_query_result.json`.
Fixed-profile check: `-Stage Check`; bounded reranked integration check:
`-Stage Check -Rerank -DevelopmentSmoke`. Completed checks are frozen and are not
overwritten or rerun automatically. BGE acquisition, when absent, is explicit:
`python -m pipelines.knowledge.canonical_retrieval acquire-reranker --out .runtime/canonical_retrieval/review_complete --allow-model-download`.
Then run `-Stage Probe` before using `-Rerank`. The model is pinned to
`953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`; acquired artifacts/checksums live only
under the ignored `.runtime/canonical_retrieval/review_complete/` cache.

Verified progress: 3,224 exact chunks finalized, 3,936 existing E5 vectors verified,
and 2,982 child points indexed in `research_canonical_e40d77171572_e5_84024f84`.
SQL/BM25/dense/hybrid ran 1,200 traces over the existing 300 questions in 38.87s;
this engineering measurement excludes online query embedding and is not a
scientific relevance result. Relevance metrics remain unavailable without labels.
BGE passed nine resource cases (peak measured RSS about2.13GB) and25 integration
traces on five existing development questions. Arbitrary-question search with
online E5 encoding and BGE returned six source contexts in the live check.
Each returned context includes its original cultivar/system metadata. These
are source-study contexts, not locally validated field instructions. The current
full-section index covers the nine eligible works/236 sections; the broader
structured growth/care views retain the other canonical source knowledge.
The research worker remains available separately; reference-chat integration,
rollback and answer-level regression work are documented above. No repeated
completed-corpus review is required.

The user-confirmed objective is to assemble conditions across the complete crop
cycle from multiple sources, plus separately sourced cultivation and care actions.
A source covering only germination, seedlings, vegetative growth or harvest is
useful; no individual article must cover the complete cycle or every variable.
Prioritize temperature, air humidity and soil/root-zone moisture with their stated
stage and growing-system scope. Keep general whole-cycle guidance at its stated
scope; do not invent stage-specific values or equate air and soil moisture.
Combine these records with sowing/transplant dates, farm conditions and Weather
for source-supported decisions. Temperature-based development inference requires
a supported method; timing rules for irrigation/fertilization require evidence.

Coverage counts below are an inventory, not the acquisition objective. Local
validation, full-text reuse, model evaluation and knowledge presence are separate
statuses. The four existing Kc/VPD search targets are a specialized backlog, not
an exhaustive list of missing growth conditions or a prerequisite for collecting
other useful guidance. Next acquisition work must first identify usable existing
conditions and actions, then fill concrete crop/stage/variable gaps across sources.
Do not repeat completed source reviews unless new content, a conflict or a failed
extraction justifies it. Report progress as newly supported knowledge and remaining
decision needs, rather than additional review passes. This clarification adds no
new agronomic records and does not certify complete life-cycle coverage.

## Agricultural canonical corpus - current work, 26/11/2026

The system remains **Weather + RAG + Farm Context -> Decision Engine**.
PostgreSQL release `agro_v2_r1` is authoritative for published knowledge. The
existing V2 reader is `backend/app/services/agro_rag_v2/retrieval.py`; the legacy
reader is `backend/app/services/rag/retrieval.py`. The unified replacement is
implemented behind a closed gate and is not routed into production. Weather,
MOS, the existing15-day forecast and active releases are preserved.

Current research flow:

```text
Read-only PostgreSQL / MinIO / Qdrant audit
  -> exact source/version reconciliation and dependency checks
  -> one canonical Parquet store + content-addressed original bytes
  -> full-section / figure / supplement review and rights/applicability gates
  -> frozen eligible input -> measured SQLite / BM25 engineering baselines
  -> prepared exact-token child/parent E5 worker [execution permission held]
  -> isolated dense/hybrid/reranking evaluation [not executed]
  -> SQL authority -> context -> existing Decision Engine -> Gemini wording
     -> server claim/citation/applicability validator [SQL/BM25 coordinator read-only live probe passed; route closed]
```

```text
data/agri_rag/canonical/
  sources.parquet                 # canonical work identities and historical/candidate aliases
  source_versions.parquet         # unique binary representations, original SHA256 and rights proof
  sections.parquet                # full structural parts, exact text, locators and review dispositions
  evidence.parquet                # exact original support spans; visual transcriptions identified separately
  facts.parquet                   # assertions; legacy projection records are not additional assertions
  experimental_observations.parquet # linked study observations/conditions, not extra independent studies
  fact_semantic_mappings.parquet  # deduplicated semantic relationships
  entity_aliases.parquet          # lossless historical ID crosswalk
  growth_stages.parquet           # criteria/reference projections, not invented local age intervals
  environmental_requirements.parquet # conditions/references retain scope; experimental values are not optima
  care_practices.parquet          # conditional source guidance, retaining applicability
  chunks.parquet                 # typed empty table; exact-token model worker has not executed
  rejections.parquet              # minimal rejection log
  corpus_manifest.json           # counts, file checksums, source inputs and unpublished status
  data_dictionary.json           # Arrow types, IDs, null/eligibility and provenance semantics
  assets/raw/                    # one content-addressed file per original binary
  assets/review_images/          # inspected original image components / PDF page renders
  assets/review_decisions/       # immutable content-addressed agent review plans
  archives/                     # one compact superseded-research archive, restore catalog and manifest history
pipelines/knowledge/
  canonical_corpus.py            # merge/audit/validate; source review/recovery; locator proofs and checksum-bound gap discovery history
  corpus_storage.py             # dependency/checksum-guarded cleanup, compressed archive and actual restore probes
  canonical_retrieval.py         # chunk/E5/index/ablation workers; frozen read-only SQL/BM25 coordinator acceptance
  research_scoring.py            # maintained strict independent-human QREL validation and ranking metrics
  corpus_expansion.py           # discovery/acquisition/parser; malformed-HTML recovery; bounded linked-image/ZIP fetch
  corpus_deep_extraction.py     # original source/locator verification and semantic mapping workflow
backend/app/services/unified_retrieval.py # gated SQL/BM25/Qdrant/RRF/BGE; SQL-published section reader; Engine/async Gemini/validator coordinator
backend/app/services/agronomy/decision.py # maintained advice Engine; optional ID-only intersection for the unrouted coordinator
backend/app/services/agronomy/explanation.py # maintained source-bound advice-plan builder and wording validator
backend/app/services/agronomy/presentation.py # maintained deterministic answer/citation renderer
backend/app/services/llm/gemini.py # maintained lazy async provider; no provider call in this task
configs/rag_sources/agro_canonical_review_decisions.json # original-hash-anchored agent decisions, never human approval
configs/rag_sources/agro_canonical_coverage_policy.json # frozen semantic families, explicit source-context proofs and optional zero-record gap decisions
reports/agricultural_canonical/ # compact current report, validation, coverage, storage and service integrity receipts
  knowledge_coverage.parquet     # historical policies + current exact/related fact and mapping links; not local approval
  pending_source_context_reviews.parquet # originals lacking full priority-context proofs, including quote-only sources
  coverage_reconciliation.json # input/output SHA256, typed-presence counts and actual discovery gate
  remaining_search_targets.csv # four current-corpus gaps with checksum-bound search history
  gap_discovery_review.json      #16 gap variants +2 identity queries; eight leads; actual acquisition failures
  published_section_registry_contract.json # SQL-owned full-context reader contract; no approvals published
  live_coordinator_acceptance.json #45 real read-only SQL/BM25/empty-registry traces; no model/provider/publication
  retrieval_current/            # frozen300-query engineering metrics/traces, exact measured code archive and PNG
.runtime/canonical_retrieval/current/ # retained input for the measured baseline
.runtime/canonical_retrieval/review_complete/ # new prepared worker transport matching current canonical checksums
.runtime/canonical_retrieval/live_acceptance_sections/ # current frozen in-memory probe source/cases/dependency proofs
.runtime/canonical_retrieval/live_acceptance/ # preceding transport and losslessly compressed actual receipt
.runtime/canonical_service_before/ # original read-only service snapshot, required for comparison/restore proof
.runtime/canonical_service_current/ # compact post-review hash/count receipts
```

Measured canonical state: **63 work identities,98 binary versions,5,064 sections,
751 evidence spans,2,684 assertions and2,191 linked observation records**.
The assertions comprise271 canonical legacy assertions,1,147 original candidate
records and1,266 additional source-review assertions. The309 original fact IDs
include38 normalization projections; all IDs remain recoverable. The412 legacy
semantic rows resolve to320 relationships. Projections are not additional studies.
S20 is Brassica juncea. S01 is decision94/2025; P01 is the separate experimental
DOI10.3390/f11010068. PDF/HTML/supplements of a paper remain one work.

Review status:63/63 works have explicit review of acquired priority context; none remain
in that queue. This does not approve rights/local transfer or acquire held content.
Of the original1,083 candidate tasks,1,078 reconcile to reviewed content; five are
access-held: four original fulltexts and one P01 supplementary task. Linked holds now comprise three P01 assets
(HTTP403) and two Brunei figure images (tool returned a browser-check page). Zero structural pending rows does not certify all sources
reviewed. All52 original HTML visible-run proofs validate; held originals remain
unknown. Unavailable remote assets are never described as acquired or reviewed.

Current source presence across357 applicability-aware cells:250 exact,12 held
for scientific conflict/ambiguity,59 related-only,4 unmatched and32 requiring
semantic-family review. Required runtime77 cells contain44 exact/29 related/4
unmatched source records; local verified applicability remains0/77. The35 original
conflicts retain scoped dispositions (14 derived-summary holds,12 source ambiguity,
9 scoped observations requiring local validation). Rights holds are independent
of scientific conflict and never grant retrieval or runtime permission. Four Vietnam-first discovery targets now cover mustard Kc/ETc and VPD for
water spinach,coriander and garland chrysanthemum. They are explicitly reviewed
acquired-corpus gaps. Sixteen gap variants plus two identity queries have run;
eight leads were screened and none entered canonical evidence. Held sources remain unknown.

Latest work completes the six remaining acquired-priority contexts: ICAR water
spinach, two PROTA monographs, Brunei JATS, Batavia growth analysis and the2014
Vietnam teaching book. It adds540 structural parts,74 evidence spans and95
assertions:73 source references plus22 protocol/climate/index/fit projections.
These are source records,not95studies or newly performed experiments. Soil inputs,
chemical doses,current legality and planting/irrigation calendars stay excluded.

JATS recovery now retains the complete title, native table rows and figure
captions even inside paragraphs; old spans remain stable and overlap is explicit.
Two Brunei images remain unacquired. Batavia indices retain unit/formula/age
ambiguities; published fit coefficients are not an agent-run model. Book sprouts,
direct-seeded true-leaf criteria and nursery transfer differ; cold storage and
seed treatment are not growing-air optima. Full source reasons remain in the
single current receipt and immutable CAS plans.

Raw-text semantic checks found mustard VPD discussion, coriander flowering-wind
and garland pollination-wind references. Related biology does not fill measured
leaf-crop weather requirements. Four genuine zero-record gaps are proposed for
Vietnam-first discovery, replacing the old thousands-of-cells search approach.
Bounded searches found a priority Indonesian leafy-mustard Kc article requiring
original acquisition, rights and complete method/table review. Coriander hits used
measurement-chamber VPD; water-spinach hits concerned aquatic aeration or flower
cooling. No qualifying garland VPD source was established in this bounded search.
The priority PDF failed local acquisition on both the old Garuda hostname (DNS)
and the official new download link (TLS), including approved outside-sandbox
attempts. Catalog authors/date/links are recorded separately from cached PDF text.
Six Vietnamese query strings were restored from the actual tool calls after a
PowerShell encoding loss. These outcomes do not change the four canonical gaps.
Coverage exports bind search history to the exact corpus/policy proof; changed
inputs mark it stale. Discovery cannot grant field applicability or runtime rights.

Saved plans can now replay later context corrections to assertions they create
on a fresh base, retaining evidence/value/runtime guards. Fresh-fixture regressions
pass; reapplying the real current plan changes zero Parquet files. This is not a
claim that a complete cold rebuild of the entire historical corpus has run.

The full-section reader and BM25 search adapter use explicitly approved entries in
`AgroSourceVersion.locator.published_full_sections`, reusing the existing SQL JSON
column. Approval pins release, original-version hash, crop/system, exact section
text/hash, locator, editor and full-text rights proof. Indexed children must match
exact approved offsets and contain every linked published evidence span. Parents
must enclose their selected child and match its requested parent ID. SQL refresh
rejects revoked registrations. Without registration, only existing published
statement excerpts are accepted. `full_section_search=True` explicitly adds the
fresh-SQL `PublishedSectionSearcher`; its default remains false. BM25 scores each
approved section once,while retaining separate applicable SQL assertion bindings.
One displayed section keeps distinct supporting evidence/fact IDs. Temporary SQL
tests verify full-context-only terms,age/cultivar gates,revocation and multiple
independent evidence spans. No approvals,
DB migrations, registered-full-section live acceptance or production routing were performed.

A separate in-memory candidate process now passed45 real read-only live checks
against `agro_v2_r1`:15 cases for five crops, each using SQL-only,SQL+BM25/RRF and SQL+BM25 with registered-section search.
Thirty Engine evaluations completed; fifteen missing-age cases were rejected as
expected. PostgreSQL enforced READ COMMITTED / READ ONLY. All ten knowledge-table
payloads matched both before/after and the original snapshot; deployed candidate
file hashes and active release/collection settings stayed unchanged. Eight unique
published fact IDs were selected. Coriander/garland had zero eligible SQL facts in
these scopes and produced no recommendations. The deployed Weather reader returned
84 persisted values with stale/partial status, which was retained. No hourly
provider was requested. Registered full sections remain0. This is engineering
acceptance of the excerpt coordinator, not production or model-quality acceptance.

Actual guarded cleanup already removed738 files (911,590,285 logical bytes),
with manifest-specific net allocated saving843,501,208 bytes. One15,524,481-byte
compressed archive retains531 superseded members; checksums and actual restore
probes pass. Protected deletions/service mutations:0. Last full storage scan: 2026-11-26T14:49:23.044524+00:00; 93475 files,0errors.
RAG3,130,979,814 logical /3,024,754,568 unique allocated bytes.
This is a nonquiescent checkpoint; retained review provenance grew and concurrent
Weather/workspace changes are not attributed to cleanup.
Exact Docker-volume/NTFS-VHDX allocation remains unavailable; the detailed mount
audit escalation was aborted and was not retried. No Docker/cache prune ran.

The last read-only service receipt verifies all10 PostgreSQL knowledge-table
hashes,51 original binary GET checksums and all6 Qdrant payload/vector hashes;
`agro_v2_r1` was unchanged and that audit mutated nothing. This is timestamped
observational evidence; it is not a fresh service poll after each offline review.

Measured retrieval baseline:236 eligible full sections,9 works,48 evidence,
270 facts and300 queries in60 families (development60/validation60/test180).
Twenty-seven SQLite/BM25 configurations produced8,100 actual traces. At candidate20 /
context6, raw BM25 returned254/300 nonempty (p50/p95 27.11/73.14ms), expanded BM25
294/300 (45.42/95.97ms), SQLite300/300 (38.44/84.60ms). Those are engineering
measurements on shared CPU; nonempty output is not relevance. Qrels remain
unannotated: Precision/Recall/MRR/nDCG are NOT_AVAILABLE. Word counts are not E5
tokens, and SQLite is not a PostgreSQL benchmark. The baseline keeps its original
frozen input/code archive; complete comparison of all five eligible payloads
confirms the current prepared input has the same eligible data.

Implemented but unexecuted: exact recursive/section/evidence/hierarchical/contextual
chunking, child128/256/384 with overlap16/32/64, parent1024/64, pinned E5 raw/context
vectors and isolated deterministic Qdrant indexing, actual-Qdrant paired ablations
(116 configurations/8 child strategies), and the development-only local BGE resource
probe. The user rejected isolated model execution; no alternate execution route
was used. Current new model runs/chunks/embedding points/reranker measurements:0.
No provider/Judge call or model download ran. The explicit worker flag does not
replace the held user authorization.

The unified coordinator remains unrouted and closed by default. It uses strict
crop/cultivar/method/goal/age-basis filters, current published SQL facts and literal
source spans, SQL-derived confirmed stages, scoped projection support and ID-only
Decision Engine selection. Gemini wording and the server validator are wired
through maintained adapters, verified with fake providers. User wording, ANN scores
and source-only stage claims cannot grant applicability. Runtime full-section
publication/import, independent labels, registered-section/dense integration acceptance,
actual E5/BGE research and local applicability remain unfinished.

Current commands (PowerShell, repository root):

```powershell
python -X utf8 -m pipelines.knowledge.canonical_corpus validate
python -X utf8 -m pipelines.knowledge.canonical_corpus coverage-review
python -X utf8 -m pipelines.knowledge.canonical_corpus recover-html-text --source-version-id <version-id> --full-html-structure
python -X utf8 -m pipelines.knowledge.canonical_corpus recover-jats-text --source-version-id <xml-version-id>
python -X utf8 -m pipelines.knowledge.canonical_corpus recover-pdf-pages --source-version-id <version-id> --physical-pages <1-based-pages>
python -X utf8 -m pipelines.knowledge.canonical_corpus apply-review
python -X utf8 -m pipelines.knowledge.canonical_retrieval prepare --out .runtime/canonical_retrieval/review_complete
python -X utf8 -m pipelines.knowledge.canonical_retrieval prepare-live-acceptance --out .runtime/canonical_retrieval/live_acceptance_next
```

Recovery creates pending, rights-held sections; `apply-review` requires the saved
exact-hash source decisions. PDF recovery retains native text/block geometry and
old locator views; historical source-named page renders require explicit original
version and pixel equality. Preparation freezes transport only and runs no model. The live-probe transport
contains exact candidate code,15 cases and dependency hashes. Its recorded Docker
bootstrap runs a separate read-only process; the current receipt and reproduction
command are in the reproducibility manifest. Existing probe transports are not overwritten.

Latest12-file regression command:476 passed,1 Windows-symlink skip,1 existing
SQLAlchemy warning in16.90seconds. Canonical/source/coverage validation passes.
These are software and provenance checks, not scientific model quality or field
approval. Full command and current checksums are in the reproducibility manifest.

Next: acquire and fully validate the priority mustard Kc candidate; continue scoped
ambient-VPD research without treating measurement conditions or other organs as
optima. Complete explicit SQL section publication/import and registered-section/
dense integration acceptance plus independent relevance labels. The excerpt-only
SQL/BM25 live check has passed; active routes remain closed. After the user lifts the model gate, execute exact
E5, isolated dense/hybrid indexes, BGE resource probes and comparable ablations.
Local applicability remains0/77 and production remains NO-GO.

Quick completion audit:23 checksum/integrity bindings passed against the current
worktree; the latest476-test and45-live-trace results remain valid. This validates
the current checkpoint only. At the latest live SQL observation,all14 published
facts map to canonical versions still awaiting full-text rights review;existing
excerpt publication is separate. No full-text expansion is authorized by that
fact status. Exact-E5 chunks/evaluation points remain0; independent labels and
actual model/reranking comparisons are missing. The12-phase task is incomplete.


Current report: [CANONICAL_CORPUS_REPORT.md](reports/agricultural_canonical/CANONICAL_CORPUS_REPORT.md).
Authoritative receipts: `current_reproducibility_manifest.json`,
`canonical_validation.json`, `knowledge_review_summary.json`,
`coverage_reconciliation.json`, `html_gap_review.json`,
`latest_source_review.json`, `current_service_integrity.json`, `model_execution_gate.json`,
`gap_discovery_review.json`, `live_coordinator_acceptance.json`.

## Historical replay end-to-end — 25/11/2026

**Current: HISTORICAL_REPLAY_SOFTWARE_PASS; operational/agronomic NO-GO.**
Accepted final L8 caches -> M0 identity -> frozen probability -> shared Engine ->
Weather Context -> actual PostgreSQL/Qdrant Agro-RAG V2 -> actual Decision Engine
-> separate FastAPI/UI. No model rerun, fitting, acquisition or production deploy.
The existing PostgreSQL/Qdrant/MinIO containers were started with their original
volumes after read-only checks; no reset/init/prune/migration was issued.

Source responsibilities added/updated:

```text
pipelines/weather/historical_replay.py #serve isolated offline-cache API; real HTTP/RAG/Decision acceptance and actual-browser checks; never scientific scoring
pipelines/weather/forecast_engine.py #prefer accepted common00Z caches and expose comparison masks separately from AI QC; native accepted transfer for other cycles
backend/app/services/weather/surface_pipeline.py #source-scoped real RAG and read-only Decision diagnostics; explicit AI/net-radiation observations, no actions
backend/app/services/weather/surface_shadow.py #typed forecast/knowledge-scope/advisory routes; atomic bound packet and provenance
backend/app/services/agronomy/decision.py #optional reference-only research observations; default production adapter unchanged
frontend/src/pages/surface-shadow-page.tsx #actual crop age/basis/upland query, explicit missing stages and no-warning display
frontend/scripts/verify-surface-shadow.mjs #actual acceptance mode via SURFACE_UI_ACTUAL=1; existing fixture mode remains separate
reports/weather_ai/forecast_engine/historical_replay_v1_20261125/ #2025HTTP checks,10real agricultural cases,responses,8UI screenshots,tests,source pins and GO/NO-GO
```

Verification:115fixture/regression tests +1additional packet regression PASS;
20frontend transport tests and typecheck/build PASS;26actual browser checks PASS.
No RAG mock in the main acceptance:6/10calls return references,4abstain.
Published active Qdrant points for ngo/cai_cuc are0; all5crops lack accepted
structured stages. Reference estimates are not confirmed farm stages.

Run existing services: `docker start agro-weather-postgres-1 agro-weather-qdrant-1 agro-weather-minio-1`,
then `docker start agro-historical-replay-20261125-02`; in frontend run
`npm.cmd run dev:surface`. Open `http://127.0.0.1:5175/research-surface.html`.
The read-only research API uses8011; production remains separate. Exact cases,
commands, real response samples, failure history, provider-latency sources and
remaining gates: [historical replay report](reports/weather_ai/forecast_engine/historical_replay_v1_20261125/results_report.md).
Next: verified initial-state delivery/domain compatibility and missing crop/stage
knowledge review, then prospective/station/full-chain acceptance. No live source
is approved; ERA5final availability is never fabricated.

## Shared frozen Forecast Engine and Phase7 probability component — 25/11/2026

**Current: HISTORICAL REPLAY INTEGRATED; common-probability component ACCEPTED OFFLINE.**
Flow: ERA5 Surface history -> accepted final L8 three-seed mean -> M0 identity ->
selected frozen probabilistic -> Forecast Engine -> research Weather Context ->
Agro-RAG/Decision bridge -> separate FastAPI/UI. Production remains unchanged.
Retrospective replay is explicit; actual available_at stays null. Live source and
operational inference remain NO-GO; no training/model replay/acquisition occurred.

```text
pipelines/weather/forecast_engine.py #shared accepted-cache Engine/full18grid product JSON/catalog; delivered-state packet adapter; existing final3seed loader behind approved-source gate
backend/app/services/weather/surface_shadow.py #reuse separate opt-in API/Context for shadow and honest retrospective mode; point-derived RH/wind,complete rain intervals,ET0/ETc NA
backend/app/services/weather/surface_pipeline.py #existing V2 read-only RAG and Decision Engine glue;no actions from unapproved weather;explicit unavailable dependencies
training/weather_ai_probabilistic/common_cohort.py #exact Phase7 cache/mask matching,immutable input/notebook,Kaggle-only scoring/bootstrap/render/checkpoint/import;no fit/inference/select
frontend/src/lib/surface-shadow.ts #typed transport:nullable historical available_at,explicit partial rain abstention
frontend/src/pages/surface-shadow-page.tsx #reuse research page/plots,derived quantities and read-only RAG/Decision status
frontend/scripts/test-surface-shadow.mjs #frontend fixtures and actual Engine API serialization checks
frontend/scripts/verify-surface-shadow.mjs #browser QA helper;fresh isolated profile;current visual verification blocked by browser tooling
 tests/test_forecast_pipeline.py #synthetic Engine/cache/source and common-component full export/import/resume fixtures
reports/weather_ai/probability_common_runs/phase7_probability_common_v1_20261124_run01/ #accepted immutable Kaggle data/tables/192bootstraps/4figures; official import receipt separate
reports/weather_ai/probability_common_reviews/phase7_probability_common_v1_20261124_run01/sources/review_results.py #read-only saved-table/mask/QC/percentile reconciliation and derived CSV evidence
reports/weather_ai/forecast_engine/integration_v1_20261124/ #actual4cache API cases,matching,test/blocker receipts andsource snapshots;not a new model phase
kaggle/weather_ai/probability_common/v1/weather_ai_probability_common.ipynb #actual CPU cached-only scientific evaluation notebook
.runtime/weather_ai_probability_common/handoff_v1_20261124/input/ #trusted immutable aligned inputs
.runtime/weather_ai_probability_common/handoff_v1_20261124/phase7_probability_common_v1_20261124_input.zip #118068706bytes,generated,do not commit
```

Earlier preparation checks (superseded by the actual replay evidence above):120Python PASS(1existing SQLAlchemy warning),21frontend transport PASS,
typecheck/build PASS. Four real API/Context first/last-origin cases PASS; no model
inference or full scientific scores local. RAG retrieval fixture +real Decision
Engine were software evidence;live RAG was not verified in that earlier preparation. Visual QA was blocked:
CDP timeouts and Computer Use stopped on uncertain Windows browser URL. No visual
PASS claimed. ET0/ETc do not become irrigation advice;no soil input required.

Matching keeps351diagnostic and531historical00Zuniverse origins,common target
values2624972/3958836,with529historical origins having cases. Preserve84112MOS
missing and both zero-support dates. Probability common-component scoring is
**completed on Kaggle and imported**,selected/empirical banks only,not20probability
streams. Review: [results_interpretation.md](reports/weather_ai/probability_common_reviews/phase7_probability_common_v1_20261124_run01/results_interpretation.md).
ZIP131735030bytes SHA256 d3e916cd2ed95a6228cd0d06e71decbc76a6e3a85a403fcda5621c69404530f1;
official import/cleanup/production guard PASS. Kaggle5tests PASS;53634saved-table/
boolean QC comparisons PASS,no local full loss/bootstrap replay. Pinball lower28/28
groups/role;coverage/P50 and ge5/ge10 regressions remain;ge10 stays missing6–300h.
Existing all4cycle transfer statistics are not common00Z statistics.
Next: accepted-cache historical end-to-end integration and genuine initial-state
delivery verification;operational/rain-warning release and fullPhase7 final
acceptance remain NO-GO. Production unchanged;no model rerun is required.

Input manifest pin `fd77c14cca8d58d5d9e0bf246272316cb6c201c7b3c84a64fba709eb2d768bc1`;
ZIP SHA256 `5f162106da90dd46b0b6353db4d9fe906984e9ab5b10efa56f0261537efc84c6`.
The following handoff/import commands document the completed run; do not rerun
models or evaluation merely to reproduce the import receipt. Original procedure:
upload ZIP,import notebook,attach its ZIP/extracted dataset,CPU/Internet,Run All.
Stages preflight/evaluate/seal/package only;checkpoint/resume keeps input/RUN_ID.
Download weather_ai_probability_common_results.zip and .checksum.json,then:

```powershell
python -X utf8 -m training.weather_ai_probabilistic.common_cohort import `
  --archive "$env:USERPROFILE\Downloads\weather_ai_probability_common_results.zip" `
  --checksum "$env:USERPROFILE\Downloads\weather_ai_probability_common_results.checksum.json" `
  --trusted-input-dir .runtime/weather_ai_probability_common/handoff_v1_20261124/input `
  --input-sha256 fd77c14cca8d58d5d9e0bf246272316cb6c201c7b3c84a64fba709eb2d768bc1 `
  --destination reports/weather_ai/probability_common_runs/phase7_probability_common_v1_20261124_run01 `
  --execute-import
```

Historical replay demo,repository root;these variables are process-only,not.env edits:

```powershell
$env:PYTHONPATH="$PWD\backend;$PWD"
$env:DATABASE_URL='sqlite://' #isolated cache replay;no production DB connection
$env:WEATHER_AI_SHADOW_API_ENABLED='true'
$env:WEATHER_AI_FORECAST_ENGINE='accepted_frozen_l8'
python -X utf8 -m uvicorn app.services.weather.surface_shadow:dev_app_factory --factory --host 127.0.0.1 --port 8011
```

In another terminal: `cd frontend` then `npm.cmd run dev:surface`. Open
http://127.0.0.1:5175/research-surface.html . Example run
`surface_l8_diagnostic_2024_473712`,origin `2024-01-16T00:00:00Z`,grid14.75/108.75.
Catalog: `/api/research/weather/surface15d/runs`;full18grid contract:
`/api/research/weather/surface15d/contract?run_id=surface_l8_diagnostic_2024_473712`.
Research advisory POST uses the same forecast query and ChatRequest JSON body;
default RAG/Decision dependencies unavailable explicitly. Optional
WEATHER_AI_RESEARCH_RAG=published_readonly connects existing approved V2 release
inside PostgreSQL READ ONLY;requires correct backend environment/live services,
never sets model production approval. Do not use SQLite replay as live RAG proof.

**GO** historical replay/software integration and Kaggle probability-component
execution. **NO-GO** operational inference/current-origin initial state,rain alerts,
all-target calibrated claims andfullPhase7completion. No verified delivered state
source exists;ERA5T is about5days delayed per[ECMWF documentation](https://confluence.ecmwf.int/pages/viewpage.action?pageId=388499682).
Actual per-record delivery/domain compatibility,full-chain native inference
latency,prospective/station confirmation andindependent agricultural evaluation
remain gates. Local Qdrant6333unreachable andglobal SQLAlchemy1.4/psycopg dialect
mismatch are live-RAG environment blockers,not evidence that data is empty.
Roadmap0?3B/4Bsurface/5A?5C/6A?6C/7point20/frozenquantiletransfer accepted offline;
4A/4A.1archived,4CAuroraremoved,6DNO-GO;7probability/finalacceptance and8operations/
Agro-RAG final evaluation pending. All accepted original artifacts unchanged.


## Frozen final Surface L8 transfer accepted offline — 24/11/2026

**Current: FROZEN_FINAL_TRANSFER_IMPORTED_UNCHANGED_CACHE_SMALL_RELOAD.** Real
Kaggle result `surface_l8_frozen_final_transfer_v1_20261124_run01` officially
imported; checksum, source/parameter/cache/reference identity,112320small reload
positions,production guard and cleanup PASS. No retraining/retuning or full
weather evaluation/bootstrap replay local. Final L8_neighbor three-seed mean
→ M0 identity → frozen run01 probabilistic parameters is now accepted offline.

```text
reports/weather_ai/final_transfer_runs/surface_l8_frozen_final_transfer_v1_20261124_run01/ #395original ZIP files+official receipt; frozen arrays/keys/reference/models/lock,13root CSV,192raw bootstrap,4PNG,Kaggle8-test log
reports/weather_ai/final_transfer_reviews/surface_l8_frozen_final_transfer_v1_20261124_run01/results_interpretation.md #actual results,coverage/calibration regressions,scope and GO/NO-GO
reports/weather_ai/final_transfer_reviews/surface_l8_frozen_final_transfer_v1_20261124_run01/sources/review_results.py #saved-table arithmetic/count/percentile reconciliation; no weather fitting/full loss replay/resampling
```

ZIP1,035,953,756bytes, SHA256
`99d462ba4bd6ee3b9ab443e22c9099de4b68020aad48184f193e9b9229a18bd4`.
Separate1404diagnostic2024 and2124historical2025–26origins retain four cycles,
7targets×60leads×18grids; do not substitute Phase7's00Z351/531intersection.
13CSV/76976saved-table comparisons PASS;192saved CI rows/replicates reconciled,
including12all-undefined rows kept NA. Original4figures viewed at tool display
resolution,not fullprint certified. Kaggle8tests passed/14deprecation warnings
are distinct from23local preparation tests. Kaggle scored supplied local frozen
forward outputs; no independent full base-model/forward reproduction claimed.

Selected quantiles improve pinball28/28target×group cells in each role versus
frozen empirical baseline; nominal30/60day CIs favor selected28/28 in2024,
27/28historical (STRday8–15 includes0). Historical coverage69.89–90.20%, with
P50 bias and rain regressions. Historical short Brier skills:occurrence+15.02%,
ge0.1+24.21%,ge1+16.51%,ge5−2.47%. ge10 remains NaN6–300h; available306–360h
skill−10.25%,both CIs include0. These are exposed retrospective periods and
unadjusted comparisons,not confirmatory significance or all-threshold calibration.
M0point unchanged; no correction gain. CRPS unavailable from finite quantiles.

**GO** offline frozen transfer and research integration using explicit metadata/
abstention masks. **NO-GO** production/rain warnings/calibrated-all-target claims
and fullPhase7completion. Next: align frozen probability outputs with Phase7
common00Z keys/masks and research Weather Context; preserve84112MOS missing,
no pseudo-MOS probabilities. Operational source/actualavailable_at,feature/domain
equivalence,full-chain latency,prospective/station confirmation and Agro-RAG/
DecisionEngine final evaluation remain pending. No acquisition or production change.
Seven-target quantiles and final transfer completed offline with limitations;
4A/4A.1archived,4CAuroraremoved,6DNO-GO;7point20completed,probability-commoncohort/
finalacceptancepending;8operationalpending. Following preparation sections are
historical instructions; do not rerun accepted experiments to update labels.

## Frozen final Surface L8 transfer — 24/11/2026

**Current: FROZEN_FORWARD_EXECUTED_EVALUATION_PREPARED_FOR_KAGGLE.** The actual
accepted final L8 three-seed caches now feed identity M0 and the unchanged
probabilistic run01 parameters. Final checkpoint epochs12/19/18 and scaler
buffers match their registry; prefix parameters retain their original source
identity through an explicit final-transfer binding. No training, selection,
new data, base-model inference or production change occurred.

Flow: ERA5 Surface history → final Surface L8_neighbor → AI-MOS M0(identity)
→ frozen seven-target P10/P50/P90 and partial rain probabilities → research
Forecast/Weather Context → Agro-RAG/Decision Engine (final integration pending).
ECMWF/MOS remain external scientific references.

```text
pipelines/weather/surface_l8_transfer.py                       # accepted checkpoint/cache/parameter binding; frozen cache forward; ZIP/notebook; trusted result import; typed forecast and explicit delivery-history adapter
training/weather_ai_probabilistic/final_transfer.py            # Kaggle-only preflight/evaluate/seal/package/checkpoint/restore; no fit or select stages
training/weather_ai_probabilistic/surface_l8.py                # existing evaluator reused with explicit separate transfer roles; legacy probability defaults preserved
tests/test_surface_l8_transfer.py                             # synthetic contract, delivery abstention, typed transfer and full export/import/resume integration
kaggle/weather_ai/surface_l8_transfer/v1/weather_ai_surface_l8_transfer.ipynb # pinned runnable notebook; accepts ZIP or extracted Kaggle dataset
.runtime/weather_ai_surface_l8_transfer/handoff_v1_20261124/input/ # immutable trusted inputs + actual frozen predictions, all banks/reference/keys/models/source/config/binding
.runtime/weather_ai_surface_l8_transfer/handoff_v1_20261124/surface_l8_frozen_final_transfer_v1_20261124_input.zip # actual 1,023,153,022-byte upload; generated, do not commit
reports/weather_ai/final_transfer/surface_l8_frozen_final_transfer_v1_20261124/ # actual forward counts, source bindings, typed fixtures and preparation evidence; no forecast scores yet
```

Real forward checks: diagnostic2024 **1404 origins**, historical2025–26 **2124**,
all four cycles kept separately (not the Phase7 00Z351/531cohort). M0 preserves
26,671,680point values; 80,015,040selected quantile values satisfy ordering and
registered physical constraints. Rain≥10 remains NaN at6–300h, available only
306–360h. No other probability event is silently filled. Actual forward+contract
time45.362s excludes input verification/export and is not full-chain inference
latency or an operational SLA. Typed adapter first/last-origin fixtures checked
112,320product positions exactly against saved outputs; no base inference.

Local software tests: **23 passed**, using synthetic tensors for scientific
fixture evaluation only. Full weather evaluation, bootstrap and scientific
plots stay on Kaggle by user instruction. Transfer pinball/Brier/coverage and
skill are **NOT_AVAILABLE pending Kaggle**, not inherited from OOF performance.
Input manifest pin:
`d7a5ab597119964b34f98f8e9374c7602e29f389c05c70ff48921c02391362ff`.
ZIP SHA256:
`6d7dcaff121b0b0b89a0e6878f134e70db63e681bb247497992e780692c31045`.

Next executable action: upload the ZIP as a Kaggle dataset, import the notebook,
attach that dataset, choose CPU/Internet for the pinned runtime, then **Run All**.
Notebook accepts Kaggle's extracted dataset directly. Its runner executes:

```python
worker('preflight')  # included automatically in setup
worker('evaluate')   # both exposed roles, no pooling/reselection
worker('seal')
worker('package')
# Optional after a worker returns:
# worker('checkpoint', ROOT.parent/'surface_l8_transfer_checkpoint.zip')
```

Outputs: `weather_ai_surface_l8_transfer_results.zip` and matching
`.checksum.json`; point/rain contingency, quantile/probability/reliability,
coverage/non-improvement tables, role-specific30/60day raw bootstrap, four300DPI
figures/captions, environment/test/runtime/source manifests. No CRPS from three
quantiles. Existing rain support guards and calibration limitations remain.

Import after downloading the results (PowerShell, repository root):

```powershell
python -X utf8 -m pipelines.weather.surface_l8_transfer import `
  --archive "$env:USERPROFILE\Downloads\weather_ai_surface_l8_transfer_results.zip" `
  --checksum "$env:USERPROFILE\Downloads\weather_ai_surface_l8_transfer_results.checksum.json" `
  --trusted-input-dir .runtime/weather_ai_surface_l8_transfer/handoff_v1_20261124/input `
  --input-sha256 d7a5ab597119964b34f98f8e9374c7602e29f389c05c70ff48921c02391362ff `
  --destination reports/weather_ai/final_transfer_runs/surface_l8_frozen_final_transfer_v1_20261124_run01 `
  --execute-import
```

**GO** frozen-forward technical compatibility and Kaggle evaluation. **Pending**
scientific transfer acceptance; diagnostics2024/historical2025–26 are exposed,
never blind holdouts. **NO-GO operational/rain-warning release:** actual live
initial-state source and available_at, feature/domain equivalence, full-chain
latency, prospective/station confirmation and Agro-RAG final evaluation remain
unproven. Delivery adapter rejects missing/late/gapped/QC-incompatible histories;
it neither retrieves data nor substitutes ECMWF. Kaggle CLI is installed locally
but authentication is absent, so evaluation has not been submitted here.

Roadmap:0–3Boffline completed;4A/4A.1archived/no acquisition;4Bsurface completed;
4CAurora removed;5A–5Coffline completed, Surface AI-MOS selected identity;
6A–6Crain weak/6DNO-GO;seven-target quantiles completed offline, final-transfer
evaluation pending;7point20completed,probability/common-cohort final acceptance
pending;8operations/MLOps and Agro-RAG/DecisionEngine final evaluation pending.
Production MOS/RAG and all accepted original artifacts remain unchanged.

## Surface L8 M0 probabilistic results accepted — 24/11/2026

**Current: SURFACE_L8_PROBABILITY_STRUCTURAL_AND_SMALL_RELOAD_ACCEPTED.** Real
Kaggle run `surface_l8_m0_probability_v1_20261124_run01` imported successfully;
checksum,production guard and cleanup PASS. No base/OOF/correction refit or full
forecast-metric/bootstrap replay locally. Source remains accepted AI-MOS M0.

```text
reports/weather_ai/probabilistic_runs/surface_l8_m0_probability_v1_20261124_run01/ #314original payloads+manifest,official receipt; parameters/locks,allbanks,keys/reference,metrics/reliability/bootstrap,2PNG andKaggle15test log
reports/weather_ai/probabilistic_reviews/surface_l8_m0_probability_v1_20261124_run01/results_interpretation.md # quantitative post-run interpretation,calibration regressions,abstention andGO/NO-GO
reports/weather_ai/probabilistic_reviews/surface_l8_m0_probability_v1_20261124_run01/sources/review_results.py # saved-table arithmetic/percentile/mask review,never weather fitting/full losses/resampling
```

ZIP797,651,558bytes SHA256
`f3dfe7767759d658130f44d176b2b78c279a5f94d4c3bb712cd0212e18586521` matched
sealed input/source hashes. Trusted importer checked112,320small JSON-model
fixture values and selected contracts. Read15root CSVs;50,794saved-table/structural
checks PASS,including96rawbootstrap files/96CI rows andprobability masks. Kaggle
log15tests passed/15warnings is separate from local preparation test counts.

Selection2022H2 chose conditional quantiles for all7targets andconditional rain
banks at60leads,with50unsupported≥10event/leads still abstaining. Fit2022H1(664),
selection2022H2(676),audit2023(1400) remain separate. Audit selected pinball lower
in28/28target×group cells vs empirical baseline; nominal30/60day intervals favorable
in all28,unadjusted/exposed. Baseline pools grid/calendar; these gains are not an
ECMWF/MOS probability comparison or proof of dynamic15-day skill. P10-P90 coverage
ranges75.36–88.61%,P50 biases remain. Point M0 remains unchanged.

Rain occurrence/.1/1mm Brier improves numerically;≥5worsens inall4groups,
short skill−62.02%. ≥10available only306–360h has skill−63.89%;6–300h staysNaN,
notzero. AUC/discrimination does not establish calibration or warning quality.
CRPS unavailable,no complete CDF. Selected physical constraints pass,rawregressions
remain archived. No post-hoc reselection/projection/cutoff change or newtraining.

**GO** offline seven-target quantile/partial-rain acceptance and preparation of
frozen final L8 transfer with explicit binding; no automatic prefix-to-final
parameter promotion. **NO-GO** operational/calibrated-all-threshold claims,
complete≥10probability,fullPhase7completion andrain alerts. actualavailable_at,
initial-state compatibility/domainshift,prospective/station confirmation,
full-chain latency andWeather Context/Agro-RAG/DecisionEngine final acceptance
remain pending. Production unchanged. Following handoff text is historical;
do not rerun the completed experiment merely to change layout or receipts.

## Surface L8 M0 probabilistic handoff — 24/11/2026

**PREPARED_FOR_KAGGLE; scientific execution/skill pending.** The research flow is
ERA5 Surface → frozen L8_neighbor OOF → accepted AI-MOS M0(identity) → model-bound
probabilistic postprocessor →15-day Forecast/Weather Context → Agro-RAG/Decision
Engine. No OOF,Surface,AI-MOS,ECMWF MOS replay or Phase7 point benchmark is rerun.
Production MOS/RAG remains unchanged. This is the next executable task in the
existing pipeline, not an additional readiness/audit phase.

```text
training/weather_ai_probabilistic/surface_l8.py              # Kaggle empirical/residual/rain-bin quantiles, guarded isotonic rain probability,2022selection,2023retrospective evaluation/paired blocks,figures,immutable stages/checkpoints
pipelines/weather/surface_l8_probability.py                  # trusted accepted-M0 input binding,lightweight support QC,ZIP/notebook builder,result importer and typed research inference adapter
pipelines/weather/surface_probability.py                     # existing typed seven-target product contract; optional explicit PARTIAL_RAIN_ABSTENTION preserves unsupported thresholds as NaN and checks all available ordered pairs
tests/test_surface_l8_probability.py                         # synthetic unit/integration fit→selection→checkpoint/restore→audit→export/import and interface tests
kaggle/weather_ai/surface_l8_probability/v1/weather_ai_surface_l8_probability.ipynb # actual pinned Kaggle notebook
.runtime/weather_ai_surface_l8_probability/handoff_v1_20261124_final/input/ # trusted immutable input:3roles,reference/point/keys,source/config/binding
.runtime/weather_ai_surface_l8_probability/handoff_v1_20261124_final/surface_l8_m0_probability_v1_20261124_input.zip #147631249byte upload,not committed
.runtime/weather_ai_surface_l8_probability/handoff_v1_20261124_final/rain_support_by_lead.csv # exact physical label/day/block/score-diversity guards by role,event,lead; no probability fitting
.runtime/weather_ai_surface_l8_probability/handoff_v1_20261124_final/target_coverage_by_lead.csv # exact7target/60lead counts/missingness
reports/weather_ai/probabilistic_runs/surface_l8_m0_probability_v1_20261124_run01/ # future accepted outputs,NOT_CREATED before Kaggle
```

Authority is accepted `surface_l8_ai_mos_v1_20261124__M0` and its official OOF/
AI-MOS receipts,selection lock,parameter SHA,origin hashes and exact reference.
Fit2022H1=664origins,selection2022H2=676 after60-originJuly1–15embargo,
audit2023=1400 retrospective origins. Actual label-tail purge is checked. All
three roles retain7targets×60leads×18grids with zero source missing values.
The embargo origin list is retained separately; no filling/regridding/resampling.

Quantile controls: empirical reference P10/P50/P90 perlead versus conditional
M0+residual quantiles for six non-rain targets; rain uses4fit-only M0 amount bins
with observed zero/trace-containing quantiles and explicit thin-bin fallback.
The two candidates are selected on2022H2 pinball only; T/Td selected jointly,
other targets separately. Explicit noncrossing,tp/SSR nonnegativity and Td≤T
marginal projection retain raw banks; STR remains signed. M0 point is unchanged.
No normal/exponential distribution is imposed on every target; no CRPS is derived
from finite quantiles. No new architecture search or old-model calibrator reuse.

Rain candidates are empirical event frequencies and perlead pooled-grid isotonic
of fixed M0/(1+M0),using Phase6B calibration/PAVA code. Before fitting require
100positive/negative physical labels,30positive/negative valid days and3occupied
30-day blocks per class; isotonic additionally needs20score values and no score
separation. These are engineering support guards,not certified iid sample sizes.
Count unique physical labels/day episodes/block occupancy,not repeated leads as
independent storms. Unsupported lead/events stay NaN in all banks. Coherence
projection acts only on available events; no missing probability is imputed.
Perlead Brier selection uses the same supported event subset; a thinner bank
cannot silently win by dropping hard thresholds. Conditional fit failure abstains.

**Verified support before weather fitting:**7targets all60leads have finite
quantile fit data; occurrence and≥.1/1/5mm per6h each meet guards60/60leads.
≥10mm meets guards only10/60leads:306,312,...,360h. Leads6,...,300h lack the
registered class-day support and will abstain. This tail support pattern partly
reflects shifted valid-time label windows,not skill at long leads. All rainfall
scores have≥20distinct M0 values; actual fitted-probability diversity/calibration
and skill are still pending. A count gate does not establish reliable extremes.

Local regression suite passed95tests in75.18s; after adding explicit raw/projected
and matched Brier comparisons,the affected15fixture/interface tests passed in
24.94s(one mixed-CSV-type read warning,not a failed check). Counts are separate,
not110distinct tests. Full synthetic flow includes checkpoint export/restore to
a new workspace and trusted JSON-model reload/import. No weather fitting/full
evaluation/bootstrap ran locally; native Kaggle execution is pending.

Upload only the `_final` ZIP as a Kaggle dataset, attach it, import the notebook,
choose **CPU**,enable Internet for dependencies and **Run All**. Both ZIP and
Kaggle's automatically extracted directory are supported. Input manifest pin:
`eac94aba8d52add5e5914673d9e8660e8df9386a8a76a9f0607424b0c536b991`.
The earlier pre-delivery staging directory without `_final` is superseded.
Notebook stages:preflight,fit,predict_selection,select,predict_audit,evaluate,seal,
package. RAM8GiB,4CPUthreads,6h session; measured resource guard reserves full
outputs/export/checkpoint and safety,no silent reduction of scope.

Equivalent worker invocation **inside the prepared Kaggle workspace**,using the
isolated `PYTHON` and `ROOT` defined by the notebook:

```python
worker('preflight')
worker('fit')
worker('predict_selection')
worker('select')
worker('predict_audit')
worker('evaluate')
worker('seal')
worker('package')
```

After a worker returns/pauses,export a checkpoint with
`worker('checkpoint', ROOT.parent/('surface_l8_probability_checkpoint_'+str(time.time_ns())+'.zip'))`.
Download it before ending the session; attach it on the next session,set
`CHECKPOINT` to that ZIP and retain the same input/RUN_ID. Completed stages and
perlead model receipts are verified/skipped. No repeated `tune=None`/epoch loops;
these are empirical/isotonic fits with knots/fit receipts rather than epoch curves.

Download `weather_ai_surface_l8_probability_results.zip` and
`weather_ai_surface_l8_probability_results.checksum.json`. Then from repository root:

```powershell
python -X utf8 -m pipelines.weather.surface_l8_probability import `
  --archive "$env:USERPROFILE\Downloads\weather_ai_surface_l8_probability_results.zip" `
  --checksum "$env:USERPROFILE\Downloads\weather_ai_surface_l8_probability_results.checksum.json" `
  --trusted-input-dir ".runtime/weather_ai_surface_l8_probability/handoff_v1_20261124_final/input" `
  --input-sha256 eac94aba8d52add5e5914673d9e8660e8df9386a8a76a9f0607424b0c536b991 `
  --execute-import `
  --destination reports/weather_ai/probabilistic_runs/surface_l8_m0_probability_v1_20261124_run01
```

Omit execute/destination for dry-run. Importer verifies bounded safe extraction,
hashes,source/config/input/M0/reference identities,role/model bindings,selected
quantile/partial-probability contracts and first/last fixed small model reload;
it never executes downloaded Python/pickle or performs full weather evaluation.
Expected outputs:all raw/projected/selected quantile and probability banks,masks,
fit support/knots/quantile bins/selection locks,trials,perlead/group/month/season/
grid point/pinball/strict+weak coverage/width/Brier/reliability metrics,matched
Brier comparisons,all regressions,paired30/60day raw draws/deltas/nominal CI,
300DPI PNG/source CSVs,environment/runtime/failures and scientific manifest/receipt.
Zero denominators/unsupported metrics are NA with reasons,never zero.

**GO Kaggle offline probabilistic experiment with partial rare-rain abstention.**
**NO-GO** current probabilistic skill acceptance,complete≥10probability across
all60leads,final-weight transfer and production/weather-alert release. Following
post-run acceptance,prepare frozen final L8 transfer and operational input adapter
checks (actual available_at,eight6h states,units/QC/domain equivalence,missing/late
input abstention). Do not transfer prefix parameters automatically to final weights.
Prospective/station verification,full-chain latency,Weather Context/Agro-RAG/
Decision Engine final acceptance remain pending. Roadmap0–3B/4Bsurface/5A–5C/
6A–6C/7point20 accepted offline;4A/4A.1archived/no acquisition,4CAurora removed,
6DNO-GO;seven-target probabilistic,Phase7final integration andPhase8operational
remain incomplete. Production MOS/RAG unchanged,no soil.

## Surface L8 AI-MOS results accepted — 24/11/2026

**Current: SURFACE_AI_MOS_IMPORTED_STRUCTURAL_SMALL_JSON_RELOAD.** The real Kaggle
run `surface_l8_ai_mos_v1_20261124_run01` completed and was officially imported;
production guard and cleanup PASS. Selection on2021 chose **M0 (identity)**.
Regularized offset/ridge were fitted on2020 and refitted on2020–21 after lock,
but neither replaced raw Surface L8 under the registered selection criterion.
This is a completed offline correction experiment, not proof of correction gains.

```text
reports/weather_ai/ai_mos_runs/surface_l8_ai_mos_v1_20261124_run01/ # immutable original625payloads+manifest, official receipt, JSON weights, predictions/reference, selection lock, metrics, bootstrap and3figures
reports/weather_ai/ai_mos_reviews/surface_l8_ai_mos_v1_20261124_run01/results_interpretation.md # post-run acceptance, negative/mixed results and probabilistic gate
reports/weather_ai/ai_mos_reviews/surface_l8_ai_mos_v1_20261124_run01/sources/review_results.py # saved CSV/contingency/percentile review; no weather fitting/full metric replay/resampling
```

ZIP832,689,192bytes SHA256
`b34c90979df2880dc1f0b36a09cb210e8c933b935464b2e743d130e0ba4f917f` matches sidecar
and pinned input. Importer checked136,231,200prediction positions and241,920small
JSON-weight fixture values. Review read19root CSVs and reconciled9,734saved-table/
structural checks,528raw-bootstrap files and1,776CI rows. Kaggle log records9tests
passed/14deprecation warnings; earlier58local preparation tests are separate.

On exposed retrospective2023, offset/ridge lower MAE in8/28 and0/28target×group
cells; rain short MAE1.139227(M0)→1.435951(offset)/1.649933(ridge)mm/6h.
Ridge detects some≥5rain but has high false-alarm ratio; all three miss≥10short
events. Physical negative forecasts from nonidentity corrections remain in raw
outputs. No post-hoc per-variable winner or projection was introduced. Nominal
secondary intervals are unadjusted; selected=M0 means primary nonidentity CI is
not applicable, not a new significance finding. Full details/non-improvements
remain in the accepted run and review.

**GO** offline acceptance and probabilistic preparation bound to
`surface_l8_ai_mos_v1_20261124__M0`:fit2022H1(664origins),select2022H2(676) after
60-origin embargo,2023retrospective audit(1400). No probability fitted here and
no CRPS inferred from three quantiles. No correction/OOF/base-model/Phase7 rerun
needed. **NO-GO** learned correction replacing M0, final-weight transfer or
production/rain-alert release. Actual available_at, initial-state equivalence,
domain shift, prospective/station confirmation and Agro-RAG final integration
remain pending. Production MOS/RAG and the previously accepted roadmap stay unchanged.

To reproduce this saved-table review only:
`python -X utf8 reports/weather_ai/ai_mos_reviews/surface_l8_ai_mos_v1_20261124_run01/sources/review_results.py`.
The following handoff section is historical preparation evidence; do not rerun it
merely because the imported experiment selected identity.

## Surface L8 AI-MOS Kaggle handoff — 24/11/2026

**PREPARED_FOR_KAGGLE; no weather correction fitted locally.** Current research flow:
ERA5 Surface history → L8_neighbor three-seed mean → Surface-specific AI-MOS →
model-bound probabilistic calibration → Weather Context → Agro-RAG/Decision Engine.
The last probability/integration steps remain pending; production MOS/RAG is unchanged.
Accepted OOF run01 supplies all5604origins,7targets,60leads and18grids. No OOF,
Surface, ECMWF MOS replay or Phase7 benchmark is rerun by this handoff.

```text
training/weather_ai_surface/ai_mos.py                 # CPU Kaggle analytic offset/ridge fitting,2021 selection lock,2020–21 refit,matched metrics/rain/paired calendar bootstrap,plots and immutable stages
pipelines/weather/surface_ai_mos.py                    # typed model-bound correction/probability exchange; trusted input packaging/notebook generation and structural/small JSON-weight result import
tests/test_surface_l8_ai_mos.py                        # synthetic unit+end-to-end worker/export/import tests; no ERA5 fitting or full evaluation locally
kaggle/weather_ai/ai_mos/v1/weather_ai_surface_ai_mos.ipynb # executable Kaggle notebook, accepts ZIP or automatically extracted dataset
.runtime/weather_ai_surface_ai_mos/handoff_v1_20261124/input/ # trusted immutable input,baseline arrays,roles,source/config and upstream authority
.runtime/weather_ai_surface_ai_mos/handoff_v1_20261124/surface_l8_ai_mos_v1_20261124_input.zip # actual301365140byte upload,not committed
reports/weather_ai/ai_mos_runs/surface_l8_ai_mos_v1_20261124_run01/ # future accepted results; NOT_CREATED before Kaggle
```

Verified58local software tests passed in34.88s, including a complete synthetic
preflight→fit/select→refit/predict→evaluate→seal→package→trusted-import path and
existing forecast/probability/OOF regressions. This is not Kaggle/native Linux
validation or correction skill. Actual correction gains, weather runtime and
calibration scores remain NOT_AVAILABLE until execution/acceptance.

Upload the ZIP as a Kaggle dataset, attach it, import the notebook above, select
CPU/Internet for dependency installation, then **Run All**. It verifies input pin
`b56d5cc837dc55629d04ff16ad3d53a0ddd1e2f6f2db1d0c61404636466f8ed2`.
Do not attach old OOF input instead. Notebook stages are preflight,fit_select,
refit_predict,evaluate,seal,package. Completed stages are verified/skipped.
Analytic models report candidate/target/role progress; there are no epoch loops
or repeated `tune=None`. Offset shrinkage30/120/365days and ridgeα .01/.1/1 are
predeclared engineering candidates. They reuse Phase5B scoring/Pareto and paired
block implementations, never old B2/TCN fitted weights. Identity is mandatory.

After downloading `weather_ai_surface_ai_mos_results.zip` and
`weather_ai_surface_ai_mos_results.checksum.json`, run from repository root:

```powershell
python -X utf8 -m pipelines.weather.surface_ai_mos import `
  --archive "$env:USERPROFILE\Downloads\weather_ai_surface_ai_mos_results.zip" `
  --checksum "$env:USERPROFILE\Downloads\weather_ai_surface_ai_mos_results.checksum.json" `
  --trusted-input-dir ".runtime/weather_ai_surface_ai_mos/handoff_v1_20261124/input" `
  --input-sha256 b56d5cc837dc55629d04ff16ad3d53a0ddd1e2f6f2db1d0c61404636466f8ed2 `
  --execute-import `
  --destination reports/weather_ai/ai_mos_runs/surface_l8_ai_mos_v1_20261124_run01
```

Omit `--execute-import`/`--destination` for dry-run. The importer checks unchanged
raw/reference/input/source,selection/fit roles and bounded JSON-weight reload;
it does not execute downloaded code, fit weather models or recompute full losses.
Expected outputs include selection trials/lock,refit JSON weights,raw/offset/ridge
predictions and baseline/reference/keys,point/rain/physical/dedup support tables,
raw paired30/60day bootstrap draws/deltas/nominal CI,regressions,300DPI plots,
environment/test/runtime/failure evidence,completion/manifest and probability binding.
The input generation command is available for a **fresh** destination only:
`python -X utf8 -m pipelines.weather.surface_ai_mos prepare --destination <NEW_DIRECTORY>`;
do not regenerate or edit this sealed input to rerun export.

Fit2020,select2021,lock before refit2020–21;2022/2023never choose correction.
All5604origins stay in baseline/role payload;60July1–15embargo origins are explicitly
excluded from fitting/scoring. Probability remains a later model-bound task:
fit2022H1,select2022H2 after embargo,2023retrospective audit. No CRPS from3quantiles.
No post-hoc production selection, new model family or acquisition. Final-weight
transfer,available_at/initial-state equivalence,domain shift,full-chain latency,
independent prospective/station verification and Agro-RAG final integration stay
blocked. **GO Kaggle correction research; NO-GO operational/probability acceptance.**
Roadmap0–3B/4Bsurface/5A–5C/6A–6Coffline and7point20 remain accepted;
4A/4A.1archived,no acquisition;4CAurora removed;6DNO-GO;seven-target probability,
7full integration,8operational/MLOps and Agro-RAG/Decision Engine final evaluation pending.

## Selected Surface OOF accepted — 24/11/2026

**Current: SURFACE_OOF_ACCEPTED_STRUCTURAL_AND_SMALL_RELOAD.** The supplied real
Kaggle ZIP823,888,147bytes, SHA256
`bccbde13da74282ba1ea0916b7ae1e0465e8adb138c1cf47c0b596991c4b8da9`,
matches handoff attempt05. Official import completed exit0; cleanup/production
guard PASS. No need to rerun the completed OOF generation.

```text
reports/weather_ai/ai_mos_oof_runs/surface_l8_ai_mos_oof_v1_20261124_run01/ # original immutable1066files incl manifest, plus official import receipt; weights/scalers/epoch commits, all seed+mean OOF, reference/keys, reload fixtures and Kaggle22test log
reports/weather_ai/ai_mos_oof_reviews/surface_l8_ai_mos_oof_v1_20261124_run01/results_interpretation.md # accepted scope, true learning curves, ranges/label support, missing forecast metrics and GO/NO-GO
reports/weather_ai/ai_mos_oof_reviews/surface_l8_ai_mos_oof_v1_20261124_run01/sources/review_results.py # trusted structural acceptance/small CPU reload, saved-table/label-count review and reproducible plots; no weather loss evaluator or training
```

**VERIFIED:**5604origins,4folds2020–23,16fits,232epochs; seven targets,60leads,
18grids. Checked42,366,240reference and169,464,960forecast positions, exact3seed
mean, prefix windows/scalers and12chronology boundaries.181,440small saved-weight
fixture values PASS, max normalized difference1.25554e-5within1e-4tolerance.
These positions are correlated, not independent samples. Kaggle recorded22tests
PASS/14warnings, TeslaT4/Torch2.9.1+cu126. Epoch curves sum686.581s (~11.44min),
not end-to-end walltime or true peak. All16prefix scaler statistic comparisons
had zero absolute difference in this check.

Selected epochs per fold are16/13/15/9; inner stopped after21/18/20/14epochs.
Actual refit training Huber decreases, despite intentionally absent tune scores.
Mean rain maxima are3.119409/3.551453/4.259714/4.590904mm per6h: this point output
cannot issue≥5/≥10mm alerts on the OOF cohort. No negative tp/SSR or Td>T mean
cases, but physical support does not imply forecasting accuracy. The ZIP is an
OOF generator bundle with no MAE/RMSE/Bias/rain-skill/Brier/CRPS comparison tables;
none were invented or fully evaluated locally.

**GO** to prepare Surface-specific AI-MOS on accepted OOF: identity/regularized
simple corrections first, fit2020/selection2021, freeze before refit2020–21.
Probability fit/selection remain disjoint2022roles,2023audit retrospective.
Label counts alone do not establish rare-event learnability; final-model transfer
requires a separate frozen check.**NO-GO** claims of correction gains, operational
rain alerts or full15day/probabilistic readiness. No model or calibrator fitted
locally; no new phase, acquisition or production/RAG change.

Future console logging now prints train_huber/epoch-total/fixed-refit budget;
inner stage also shows tune/best epoch/patience instead of repeated tuneNone.
This presentation-only change passed68local fixture/regression tests(10.48s).
The accepted run/input/source snapshots stay unchanged; the future log change
does not require repackaging or rerunning this completed experiment. Preparation
details below are historical provenance, not a request to rerun attempt05.

## Selected Surface → AI-MOS → probabilistic — preparation record, 24/11/2026

**Current: PREPARED_FOR_KAGGLE_SURFACE_OOF_ONLY.** Phase5B–5C correction weights
belong to B2 and the old TCN, not the selected Surface v3 L8_neighbor. Phase6
rainfall heads/calibrators also have a different model/role lineage. Reuse their
software/contracts, not their fitted parameters. The accepted Surface manifest
contains validation/test caches only; final saved weights cannot produce honest
OOF on periods they were trained on.

The new handoff cross-fits **only L8_neighbor** on four locked2020–2023 folds:
one prespecified inner seed selects an epoch, then three prefix refits generate
the same-seed arithmetic mean. At most16fits/480epochs,5,604outer origins,
60leads,7targets,18grids. No architecture/history search or six-arm rerun.
Prefix-only normalization retains the Surface L28 normalization-support convention
with an L8 encoder; actual360h label boundaries and continuous QC windows pass.
Model-family choice inherited exposed validation2024, so this is retrospective
fixed-family research, not blind historical model discovery.

```text
training/weather_ai_surface/ai_mos_oof.py # metadata/QC/package/notebook builder; Kaggle prefix fit, epoch resume, OOF prediction, saved-weight fixtures and export; no correction fit
pipelines/weather/surface_ai_mos.py      # research-only model-bound residual application and existing probability exchange; strict initial-state delivery check, no production routing/fitting
tests/test_surface_ai_mos_oof.py         # chronology/gaps/train-only scaler/lineage/notebook and tiny synthetic optimizer integration
kaggle/weather_ai/ai_mos_oof/v1/weather_ai_surface_ai_mos_oof.ipynb # current GPU notebook, supports ZIP and automatically extracted Dataset
reports/weather_ai/ai_mos_pipeline/surface_l8_oof_preparation_v1_20261124/ # measured support/reuse CSV, tests/failures,300DPI data-only figure, methods/results/manifest and commands
reports/weather_ai/ai_mos_pipeline/surface_l8_oof_preparation_v1_20261124/sources/build_report.py # reproducible preparation report, not a forecast evaluator
.runtime/weather_ai_surface_ai_mos_oof/handoff_v1_20261124_attempt05/surface_l8_ai_mos_oof_v1_20261124_input.zip # current private input, including Linux fontconfig subprocess test fix
```

ZIP5,919,604bytes, SHA256
`9ba3895513bb58d4afea23338eed3c514ec60f41d4ead46e958c44b00b4a8097`.
Input manifest:`c02d70358add702e01e0aa23d533337072b845dbd8c9afe15df90fe72a7f3ff6`.
**68tests PASS(13.72s)** on fixtures/regressions, including the actual CPU worker
preflight→fit→predict→seal→package on tiny synthetic tensors and committed-epoch
pause/optimizer resume; no project weather fitting/evaluation ran locally.
All26input payload hashes and production guard PASS. Attempts01–04 are superseded
preparation; the exact attempt05 ZIP above matches the current notebook pin.
Attempt04's Kaggle test traceback identified a test-wide subprocess.run stub
intercepting Matplotlib Linux fontconfig calls: check_output received str instead
of bytes. The stub is now scoped only to preflight's nested pytest call; real
subprocesses are restored before plotting. A real child-process bytes check and
explicit fontconfig call exercise this boundary locally. Compared with attempt04,
only the test source changed in the input payload; model code/config/dependencies
are identical. No tests were skipped and no warnings were hidden.
The reported Kaggle attempt passed resources and19tests, then failed environment
capture before fitting: a function-local importlib.util import shadowed global
importlib.metadata. Import moved to module scope; a no-resume preflight regression
now exercises environment capture. The next fit attempt revealed that sorted
cohort validation was incorrectly applied to shuffled SGD batches. Batch windows
now permit unordered unique origins while preserving timestamp/gap/QC/bounds
checks; fold/cohort validation still requires sorted origins. The regression
checks shuffled X/Y alignment, full synthetic worker stages and epoch resume.
Current notebook chooses a separate workspace from the new input-manifest hash
and uses the same dependency runtime, retaining failed logs without duplicating
GPU dependencies. Original
preparation report remains historical; `runtime_fix.json` and `tests.log` in
attempt05 record the corrections. No scientific parameters changed; GPU/weather
execution of this fix is not claimed from local synthetic tests.

**Run next:** upload that ZIP privately as a Kaggle Dataset; import the notebook,
attach input, enable T4 GPU/Internet and Run All. Keep INPUT=None. Stages:
preflight→fit→predict→seal→package. Measured post-install RAM/disk must pass;
pause checkpoints resume the same input/RUN_ID, never silently reduce scope.
Download `weather_ai_surface_ai_mos_oof_results.zip` and its `.checksum.json`.
Expected status is `SURFACE_OOF_GENERATED_PENDING_ACCEPTANCE`, not correction
success. No old model or Phase7 benchmark is rerun.

After Surface-specific OOF acceptance, planned MOS roles are2020fit(1404origins)
and2021selection(1400), identity/regularized simple correction first; only then
lock/refit2020–21. Probability fit uses2022Jan16–Jun30(664), selection uses
Jul16–Dec31(676), with60July1–15origins embargoed.2023(1400) is an exposed
retrospective audit. Label intervals are disjoint; actual rare-event day/class/
score-diversity support remains unavailable until new OOF acceptance. These
metadata counts do not establish calibration learnability. New model gains,
probability scores and final-weight transfer remain NOT_AVAILABLE.

**GO** for this Kaggle OOF generator only. **NO-GO** AI-MOS/calibrator fitting
before acceptance, production, or rainfall alerts. Operational initial-state
source/available_at, feature compatibility/domain shift, full-chain timing and
prospective confirmation remain blockers; unavailable input fails closed.
The existing pipeline interface carries P10/P50/P90 for all7variables,
P(Y>0),P(Y≥.1/1/5/10mm per6h), calibration binding and missingness. Finite
quantiles/exceedances do not define full-distribution CRPS. No new phase,
acquisition, production release or Agricultural RAG change.

## Phase7 full20 point results accepted offline — 24/11/2026

**Current: FULL20_POINT_COMPONENT_ACCEPTED_OFFLINE.** All four supplied ZIPs
(normalized input and point result for each role) passed the existing official
importers, exit0; production guards PASS. Native cache identities and the accepted
Phase5C float64 reference authority match. No model inference, training, full
forecast-loss evaluation or bootstrap resampling ran locally. The earlier
PREPARED_FOR_KAGGLE section below records preparation, not the current status.

```text
reports/weather_ai/final_benchmark_inputs/phase7_full20_v1_20261124_diagnostic_2024/ # accepted normalized20-stream input, original manifest and normalization receipt
reports/weather_ai/final_benchmark_inputs/phase7_full20_v1_20261124_historical_exploratory_2025_2026/ # separate accepted exploratory input
reports/weather_ai/final_point_runs/phase7_full20_v1_20261124_diagnostic_2024/ # real Kaggle metrics, cached predictions/reference/masks, raw bootstrap, three PNG and official receipt
reports/weather_ai/final_point_runs/phase7_full20_v1_20261124_historical_exploratory_2025_2026/ # same artifact roles; never pool with diagnostic2024
reports/weather_ai/phase7_reviews/phase7_full20_v1_20261124/results_interpretation.md # scientific interpretation, limitations and GO/NO-GO
reports/weather_ai/phase7_reviews/phase7_full20_v1_20261124/sources/review_results.py # saved-table reductions/arithmetic and saved-percentile checks; no forecast evaluator or resampling
```

| Role | Origins retained | Common target-values | Missing MOS |
|---|---:|---:|---:|
| Diagnostic2024 |351|2,624,972|28,588|
| Historical exploratory2025–26 |531|3,958,836|55,524|

**VERIFIED:** all20 streams,60leads,7targets,18grids are retained. The84,112 MOS
missing positions stay missing with explicit key lists. Historical has529 origins
with common support;30–31March2025 remain in the531-origin universe. Counts are
correlated values, not independent samples. Review read28 rootCSV tables,
reconciled saved metric/skill arithmetic, checked224 saved MAE percentile
intervals without resampling, and viewed all six original PNGs at tool display
resolution. Full print-size QA and independent full metric replay are unavailable.

**EXPERIMENTAL:** validation-selected Surface_L8_neighbor has lower historical
MAE in23/28 target×lead-group cells versus B2 and19/28 versus oldTCN on the same
00Z support; paired CIs for these two comparisons were not registered. Versus
RAW it improves9/28; versus configured MOS replay it improves0/28. All six
surface means have0/28 historical MAE gains versus MOS. Short2t MAE is
0.798277K(surface),0.623367K(MOS),1.257305K(RAW). Short rain MAE is
1.272583/0.888705/0.955930mm per6h respectively. At10mm/6h, short rain CSI is
0/0.363636/0.354901: surface misses all1,014 positive correlated cases. MOS has
fewer false alarms but lower POD than RAW. No event CI is supplied. Nominal
unadjusted amount CIs and exposed historical data do not establish confirmatory
significance or operational skill. Configured replay does not repair legacy
historical/deployed MOS lineage.

Original lead/rain plots show a predeclared subset including L28_neighbor;
selected L8_neighbor is in the full CSV, not that plotted curve. Original images
and numerical artifacts remain unchanged. To regenerate the review in a **new**
output directory (the accepted review is sealed):

```powershell
python -X utf8 reports/weather_ai/phase7_reviews/phase7_full20_v1_20261124/sources/review_results.py --root . --output reports/weather_ai/phase7_reviews/<NEW_REVIEW_ID>
```

**GO** for the completed offline20-stream point benchmark evidence; no Kaggle
rerun is needed. **NO-GO** for fullPhase7/operational approval. Next is the
remaining seven-target probabilistic evidence and compatible-cohort integration;
check the existing handoff before creating or running anything new. No new run
is authorized by this result review. ERA5final initialization/reference does not
provide actual operational availability or independent station verification.

Roadmap:0–3B completed offline; MOS historical lineage limited;4A/4A.1archived,
no acquisition;4Bsurface-only completed;4CAurora removed, not a failed experiment;
5A–5Ccompleted offline;6A–6Crain probabilistic completed offline/weak;6DNO-GO;
seven-target probabilistic incomplete;7point20completed offline, final acceptance
pending;8operational/MLOps pending; Agro-RAG/Decision Engine final evaluation
pending. Weather + RAG + Farm Context → Decision Engine remains the system flow;
production MOS/RAG remain unchanged, no soil inputs.

## Phase7 full20 point benchmark — preparation record, 24/11/2026

The real immutable cached-prediction handoff is ready. **43 software tests PASS**
(162.90s); all20sources per role pass exact origin/reference/grid/lead/target/unit
and mask QC. The adapter accepts the genuine typed surface receipt only for its
controlled AI arms. Surface reference is bound to the separately accepted Phase5C
authority; original receipts/manifests are unchanged. Canonical00Z views match
that float64 authority exactly. New configured MOS replay remains distinct from
legacy historical/deployed production provenance, which is still limited.

```text
training/weather_ai_surface/benchmark_handoff.py # local identity/mask QC and immutable allowlisted ZIP/notebook builder; Kaggle preflight/normalization/evaluation/export orchestration, no fit/inference
training/weather_ai_surface/final_benchmark.py  # typed surface/MOS sources, external reference authority, shared20matching; Kaggle point metrics, horizon prefixes, bootstrap, native/missing/pair counts and renderer
pipelines/weather/surface_artifacts.py          # existing trusted normalized-input/result import, extended to preserve/check external reference proofs; no metric recomputation
tests/test_surface_benchmark_handoff.py         # synthetic typed-reference roundtrip, ZIP/extracted notebook loader, local execution rejection, missing/horizon regression
reports/weather_ai/phase7/full20_handoff_v1_20261124_attempt02/ # accepted preparation: source plans,40QC rows/masks, config/environment/tests, methods/results/roadmap, actual coverage PNG and source/index, manifests/manual commands
.runtime/weather_ai_phase7/phase7_full20_v1_20261124_input.zip # private native cache package; no weights, raw GRIB, secrets or model replay
kaggle/weather_ai/final_benchmark/v1/weather_ai_phase7_full20.ipynb # current CPU4-thread/Internet notebook; ZIP and extracted Dataset supported
```

Input ZIP:1,335,711,437bytes, SHA256
`cc7aa3724eb268f13b8aa5875cece1410ca1e210677c2c8f9701255bac686e97`.
Manifest pin:`43ed886d85dc0da3549c71c20f118db9595fffda4bfff9fbec99ae7fba62f989`.
Notebook SHA256:`e5e8b6b3f8975224a30166ffef5b1feb3a7669cdf095c43e12c41b236249a074`.
The74allowlisted native members total1,895,332,717bytes before ZIP compression.

**Run:** upload that ZIP privately as a Kaggle Dataset, import that notebook,
attach the Dataset, enable CPU/Internet and Run All. Keep `INPUT=None`; automatic
Kaggle extraction is supported. The isolated binary runtime and measured
post-install RAM/disk gate run first. Required RAM is8GiB; free-disk reserve is
recomputed from all cached output/normalization/export shapes, not lowered to
make execution pass. Actual Kaggle resource/runtime/peak results remain unavailable.
Stages are normalize both roles, evaluate2024, evaluate2025–26, package. Completed
sealed stages are hash-verified/skipped on repeated cell execution; incomplete
stages stop with artifacts/logs retained, not fake completion or scope reduction.

| Role | Universe origins | Origins with common cases | Shared target-values | Missing MOS |
|---|---:|---:|---:|---:|
| diagnostic2024 |351|351|2,624,972|28,588|
| historical exploratory2025–26 |531|529|3,958,836|55,524|

All531historical origins remain, including two with zero common support.
All84,112MOS missing positions remainNaN. These are correlated target-values,
not iid samples. Primary evaluation uses the ALL20 intersection for every model;
native per-stream and native pair-support counts are separate diagnostics, never
silently mixed ranking cohorts. All60leads/7targets/18grids stay registered.
H1/4/12/28/60prefixes, individual leads, groups and exact360h, origin month/year,
calendar season and grid are reported. Rain.1/1/5/10mm per6h retains contingency
counts and undefined denominator reasons. No-warning FAR stays unavailable.
Paired30/60day calendar-origin block bootstrap uses2000replicates and stable-key
seed20261124; raw draws/deltas/moments are kept.42comparisons are locked; nominal
unadjusted CIs are not significance claims or a production-selection rule.

Kaggle package exports **four ZIPs + four checksum JSONs**: normalized input and
point results for each separate role. Use the exact commands in
`reports/weather_ai/phase7/full20_handoff_v1_20261124_attempt02/manual_commands.md`.
First `import-final-input` against its separately pinned LOCAL native plan, then
`import-final-point` against the accepted normalized input. Both default to
dry-run; append official import flags to the complete command after PASS, not a
separate PowerShell line. Do not import or compare two roles as a pooled blind test.

The first unsealed preparation attempt is preserved at
`reports/weather_ai/phase7/full20_handoff_v1_20261124/failed_run.json`. It stopped
because the adapter initially compared an origin-value digest with an NPY-file
digest. It now checks the original defined little-endian int64 value digest;
no data or upstream metadata was changed. The successful build is attempt02 of
the same v1protocol, not a model retraining or new scientific result. Preparation
coverage PNG was viewed at tool display resolution; no print-size certification.

**GO PREPARED_FOR_KAGGLE**, conditional on actual runtime resource preflight.
**NO-GO** declaring scientific results/fullPhase7/operations before real execution,
trusted acceptance and review. Local work computed no forecast errors/bootstrap
on real data, ran no model or acquisition, and left production/pilot/RAG unchanged.
Forecast metrics/learning curves are NOT_AVAILABLE in this data-only preparation.
Weather + RAG + Farm Context → Decision Engine remains the final system flow.

Roadmap:0–3B completed offline; MOS historical lineage limited.4A/4A.1archived,
no acquisition;4Bsurface-only completed;4CAurora removed, not evaluated/failed;
5A–5C correction completed offline;6A–6C rain probabilistic completed offline/weak;
6DNO-GO; seven-target probabilistic incomplete;7current full20point handoff;
8operational/MLOps pending; Agro-RAG/Decision Engine final evaluation pending.
Point2024–26 and probabilisticOOF2020–23 remain separate; no pseudo-CRPS or
probability scores for deterministic RAW/MOS. Earlier preparation sections below
retain their historical state; this section supersedes missing source/interface
and missing runnable handoff statements.

## Surface v3 results accepted — 24/11/2026

**Current: all six controlled surface arms are available and officially imported.**
The genuine Kaggle archive SHA256 is
`7f5f5a51e2fb481ac29e194280bcbf0147cc08badfa57a90af126403a84fedec`
(2,568,153,500bytes). Existing importer completed exit0 and temporary cleanup;
18models/three seeds, validation1404/test2124origins and136,080small saved-weight
fixture values passed the original tolerance. The resent MOS `(1)` ZIP is an
exact duplicate of the accepted MOS archive; it was not reimported/replayed.

```text
reports/weather_ai/surface_runs/phase4b_surface18_v3_20261124/ # immutable original5867members incl manifest + official import receipt; weights, all seed/mean caches,19evaluation CSV, raw bootstrap and9PNG
reports/weather_ai/surface_reviews/phase4b_surface18_v3_20261124/results_interpretation.md # accepted offline result interpretation, improvements/tradeoffs and GO/NO-GO
reports/weather_ai/surface_reviews/phase4b_surface18_v3_20261124/sources/review_results.py # deterministic saved-table summary and exact cache/reference QC; no model fit/full forecast scoring/bootstrap
reports/weather_ai/surface_reviews/phase4b_surface18_v3_20261124/phase7_source_inventory.csv #20actual point sources per role, with native paths/hashes and explicit external surface-reference authority
```

Validation selected `L8_neighbor` by mean of the three fixed seed scores
(0.384140040); test is historically exposed. On its native4cycle test cohort,
selected mean has lower MAE than B2 in21/28target×group cells and old TCN in16/28;
nominal CI favors it at both30/60day block lengths in10/28 and4/28 respectively.
Short2t MAE0.810775K; rain MAE1.262701/RMSE3.889967/Bias-0.430815mm/6h.
At10mm/6h short lead it has0hits/4069misses, FAR unavailable. Test max mean rain
5.504017mm/6h versus reference130.226135. Neighbor features help some cells, but
SSR still loses to B2 in all four groups. No blanket superiority/15-day warning
skill, calibrated uncertainty or operational approval is demonstrated.

**GO accepted offline surface study; no retraining of these six arms.** The source
review read19CSV, reconciled13,020saved statistical rows/1160contingency rows and
checked new cache identity/finiteness. Existing final references from accepted
Phase5C have the exact hashes declared in the surface cohort CSV; subset to00Z
matches canonical Phase3B references. All20point streams now exist, but the
shared20-stream benchmark has not run. Surface4cycle metrics must not be ranked
against MOS/RAW00Z metrics without their common-case evaluation. MOS84,112missing
positions remain unchanged. Production/pilot hashes match the prior accepted guard.

**Next: cached-only20-stream Kaggle benchmark preparation**, retaining351diagnostic
and531historical origins as separate exposed roles. Two actual adapter interfaces
still need connecting: typed surface import receipt acceptance, and an explicit
external accepted-reference manifest (the surface ZIP does not duplicate that
tensor). This review does not manufacture normalized receipts or claim the full
native plan/ZIP/notebook is sealed. No surface/MOS/5B/5C/6B rerun is needed.

```powershell
# Reproduce review tables/QC to a NEW directory; no training/full metric replay:
python -X utf8 reports/weather_ai/surface_reviews/phase4b_surface18_v3_20261124/sources/review_results.py --root . --output reports/weather_ai/surface_reviews/<NEW_REVIEW>
```

The review preserves original methods/config/render source, figures, input/output
hashes, local environment and limitations. Kaggle test/reproduction receipts and
historical failure counts were not supplied; no tests from earlier software
repairs are relabeled as tests of this scientific run. NinePNG were viewed at
tool display resolution; full print-size layout is not certified. No new
importer/validator/test was added for this result acceptance.

Roadmap:0–3B completed offline;4A/4A.1archived;4Bsurface-only completed offline;
4CAurora removed;5A–5C completed offline;6A–6C completed with weak rain,6DNO-GO;
all-seven probabilistic incomplete;7current/notfinal;8operational pending;
Agro-RAG/Decision Engine final independent evaluation pending. Weather + RAG +
Farm Context → Decision Engine, all60leads/7targets/MOS/correction/probability goals
remain. No production/soil/acquisition. This section supersedes older statements
below that six surface results are still missing or should be trained again.

## Surface v3 notebook input fix — 24/11/2026

Kaggle can expose the uploaded ZIP as an extracted Dataset. The current
`kaggle/weather_ai/surface_v3/weather_ai_surface18.ipynb` and its generator
`notebook_v3` in `pipelines/weather/surface_implementation.py` now accept either
the original ZIP or the extracted directory. Keep `INPUT=None`: detection uses
the exact pinned input-manifest SHA256 for directories, then checks the complete
file set and every payload checksum before loading the bootstrap. Reimport this
notebook, keep the existing attached Dataset and run from the first cell. No ZIP
rebuild/reupload, model/config change or new experiment ID is required. The input
manifest pin remains `03b7c48d5491e33ec7aa8914aeae59f9732d8c4618826a7575c9531ca0c4a6c5`.
This is an input-loading repair, not a scientific rerun or new readiness phase;
archived notebook snapshots and accepted report manifests remain unchanged.
`tests/test_surface_artifacts.py` exercises both formats, repeated setup and
rejection of corrupt input for this observed bug. Actual Kaggle runtime/training
remains unverified until the notebook passes its resource preflight and runs.

## Phase7 current — actual partial benchmark, 24/11/2026

**PARTIAL14_DESCRIPTIVE_COMPLETED_NOT_FINAL.** The accepted configured MOS replay
was matched exactly to13existing point streams, including frozen correction
controls. All60six-hour leads,7targets and18grids remain. Results are retrospective,
not blind tests:351diagnostic2024 origins and531historical2025–26 origins remain
separate. Common support is2,624,972/2,653,560 and3,958,836/4,014,360 target-values;
the latter has529origins with any common case. All84,112MOS missing positions
(28,588/55,524) remain missing, with explicit identity lists and masks, never zero.

On historical common support, configured MOS has lower MAE than RAW in28/28
target×lead-group cells; frozen B2/TCN have lower MAE than MOS in0/28. These are
dependent descriptive counts, without CI/significance. Short2t MAE is1.257305K
RAW,0.623367K MOS,0.843337K B2 and0.818445K TCN. At10mm/6h short lead, MOS CSI
is0.363636 versus RAW0.354901, but MOS POD is lower(0.481262 versus0.546351).
There is no blanket event/operational superiority or final Phase7 acceptance.
MOS consumes issued NWP forecast predictors; the independent AI consumes historical
states only. This comparison measures delivered errors against ERA5, not an
information-matched causal test of architecture or independent atmospheric dynamics.

```text
training/weather_ai_surface/final_benchmark.py # existing full20 core plus explicitly authorized partial14 cached-loss analysis and CSV renderer; no local model fit/inference/bootstrap
reports/weather_ai/phase7/partial_existing_v1_20261124/ # methods/results/roadmap, exact native plans and hashes, masks/missing keys, metrics/NA reasons, raw origin-loss sums, manifest/environment and4PNG at300DPI
reports/weather_ai/phase7/partial_existing_v1_20261124/surface_artifact_inventory.csv # six exact configurations, expected weights/means, cohorts and checked availability
.runtime/weather_ai_surface18/phase4b_surface18_v3_20261124_input.zip # reuse existing sealed six-arm controlled surface experiment;271606055bytes
kaggle/weather_ai/surface_v3/weather_ai_surface18.ipynb # private input attachment;GPU/Internet;Run All;18fits, not a legacy Phase3 rerun
```

The six missing streams are `Surface_L4_own`, `Surface_L4_neighbor`,
`Surface_L8_own`, `Surface_L8_neighbor`, `Surface_L28_own`, and
`Surface_L28_neighbor`. No corresponding accepted caches were found in the
declared result/runtime paths or received Downloads results. All use width32,
scaledHuber and seeds20261124/25/26; native validation/test1404/2124origins are
subset to351/53100Z origins for comparison. Old Phase3 architecture/weights cannot
substitute for these controlled arms. Existing v3input SHA256:
`2dee53899b771a8d382563f180b5856f5cf15e80280d218eaf7b619765549b4d`.
No new ZIP/notebook is needed; actual Kaggle resource preflight remains required.

```powershell
# Reproduce the descriptive partial only to a NEW immutable output directory:
python -X utf8 -m training.weather_ai_surface.final_benchmark partial-existing --root . --output reports/weather_ai/phase7/<NEW_PARTIAL_RUN> --allow-local-partial
# Figure-only reproduction, preserving original tables/PNGs:
python -X utf8 -m training.weather_ai_surface.final_benchmark render-partial --root reports/weather_ai/phase7/partial_existing_v1_20261124 --output reports/weather_ai/phase7/<NEW_RENDER_DIRECTORY>
# After the genuinely missing controlled surface experiment completes on Kaggle, dry-run its existing importer:
python -X utf8 -m pipelines.weather.surface_artifacts import --archive "$env:USERPROFILE\Downloads\weather_ai_surface18_v3_results.zip" --checksum "$env:USERPROFILE\Downloads\weather_ai_surface18_v3_results.checksum.json" --trusted-input-dir kaggle/weather_ai/surface_v3
```

**GO partial evidence and existing controlled-surface Kaggle handoff; NO-GO final
Phase7/operations.** Three existing alignment/common-support/weighted-moment tests
passed;16direct-array arithmetic checks and56output hashes passed. Four figures
were visually inspected at tool display resolution, not certified at print size.
MOS was not rerun, no importer/validator/test was added, and no model was fitted.
Production/pilot guards PASS. Full20-stream/statistical evaluation remains gated.

Current roadmap:0–3B completed offline;4A/4A.1 archived;4B surface-only pending;
4C Aurora removed;5A–5C completed offline;6A–6C completed with weak rain skill;
6D NO-GO; seven-target probabilistic incomplete;7current partial;8operational
pending; Agro-RAG/Decision Engine independent final evaluation pending. The
separate seven-target quantile handoff is retained, not mixed into the2024–26
point cohort. Weather + RAG + Farm Context → Decision Engine remains the goal.
Earlier preparation sections below describe their original state; this section
supersedes their statements that MOS results are still missing. No acquisition,
soil, production change or completed-experiment rerun.

## Trusted MOS replay result acceptance — 24/11/2026

**Current: genuine Kaggle MOS replay officially imported**, exit0, production
guard and cleanup PASS. Receipt:
`reports/weather_ai/mos_replay_runs/configured_mos_replay_v1_20261124_run01/import_receipt.json`.
Both retrospective roles351/531origins are retained;6,667,920prediction positions
and15,029fixture values were structurally checked;84,112source-missing target
positions remain missing. This is new configured-weight/current-adapter replay,
with native reload on Kaggle and no local real model inference or skill scoring.
Historical/deployed code identity and operational approval remain unavailable.

`pipelines/weather/surface_artifacts.py` now provides `import-mos-replay`, default
dry-run. It verifies the sealed local input, original source support, every origin
commit, exact canonical reference, generation/source/units, and two fixed2024
fixture inputs/keys/cache values. Saved isolated-runtime records require the
pinned package profile and scikit-learn1.6.1. It never executes result Python or
pickle/joblib, loads the real local model, or computes forecast skill. Kaggle
native reload evidence remains explicitly separate from local structural checks.
Parquet fixture rows/types/decoded bytes are bounded before allocation; metadata
and processing CSV are bounded too. Figure reproduction uses a new output path.

Official research import copies to a guarded pending directory and publishes its
receipt only after temporary cleanup. Failed copy retains an incomplete marker;
accepted versions are never overwritten. `final_benchmark.mos_native_stream` and
CLI `mos-native-record` bind an actual accepted new MOS replay to a future native
source plan with a typed receipt. They do not claim historical/deployed equivalence,
authorize AI streams, fill missing models, or finish the benchmark.

```text
pipelines/weather/surface_artifacts.py             # trusted MOS/surface/quantile/final result import; safe ZIP/checkpoint and strict source/fixture/cleanup guards
training/weather_ai_surface/final_benchmark.py      # typed accepted MOS source record plus existing matched20-stream point benchmark
tests/test_surface_mos_replay.py                    # artificial predictor/runtime fixtures; rehashed semantic tamper and import/copy failure/cleanup/source-record regression
reports/weather_ai/implementation/configured_mos_acceptance_software_v2_20261124/ # tests plus decoded-Parquet bounds, source/config/environment pins, data-only figure, limitations and roadmap; v1 retained
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py mos-acceptance-report
python -X utf8 pipelines/weather/surface_implementation.py verify-mos-acceptance
```

Read the report's `manual_commands.md` after the genuine Kaggle result arrives.
This local importer update does **not** require rebuilding/uploading the MOS v1
ZIP/notebook. Software tests alone do not accept a genuine MOS result; the actual
archive above has now passed the existing official importer. Surface ablation and
seven-target quantile results and final matched evaluation remain required;
Phase7/8 and agricultural final acceptance are incomplete. Weather + RAG + Farm
Context → Decision Engine; production routing, horizon15days, and archived results
remain unchanged. No acquisition, soil or local full weather evaluation.

## Configured MOS private Kaggle replay handoff — 24/11/2026

Current preparation adds a separate **new forward replay** of the configured V14
weights with the explicitly pinned current repository adapter. It does not rerun
Phase5B/5C/6B, repair historical prediction lineage or change production routing.
Weather + RAG + Farm Context → Decision Engine remains the system flow.

```text
training/weather_ai_surface/mos_replay.py           # accepted Gold predictor projection; native runtime/identity guards; origin commits, lease, checkpoint/resume, sealed export; notebook builder
tests/test_surface_mos_replay.py                   # injected predictor/label guards; resume/tamper/runtime-before-pickle/input-header/notebook checks
kaggle/weather_ai/mos_replay/v1/weather_ai_mos_replay.ipynb # isolated CPU4-thread native replay, fixed first/last2024 reload fixtures, both retrospective roles
.runtime/weather_ai_surface18/weather_ai_mos_replay_v1_input.zip # private upload; existing predictors/runtime weights, no new weather data
reports/weather_ai/implementation/configured_mos_replay_handoff_v2_20261124/ # actual source QC, tests, CSV/PNG, pins and preparation gates; failed first packaging attempt retained separately
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py mos-replay-handoff
python -X utf8 pipelines/weather/surface_implementation.py verify-mos-replay-handoff
python -X utf8 pipelines/weather/surface_implementation.py render-mos-replay-preparation
```

The build command requires new paths and never overwrites a sealed handoff.
Read `manual_commands.md` in the new report before Kaggle upload. Source selection
is the closed list of30accepted Gold months,22identity/predictor columns, and
351/531exact00Z origins. ERA5 references are separate; Gold/NWP future predictors
are **MOS-only**, never independent surface-AI inputs. The unchanged release
manifest pins nine runtime members; irrelevant archived smoke-training rows/source
are omitted explicitly. Native replay requires actual Kaggle scikit-learn1.6.1
import/reload/resource gates, with no local model loading or forecast scoring.
Resume keeps the same input/output/RUN_ID; export is idempotent after seal.
New generation receipts require trusted acceptance before final benchmark use.
Six new surface streams, native MOS results, complete Phase7 and operational/
agricultural evidence remain outstanding; no production MOS/RAG switch or download.

## Configured MOS replay prerequisite — 24/11/2026

`training/weather_ai_surface/mos_replay.py` adds a separate frozen MOS forward-
replay contract/worker. It consumes existing same-issue NWP/Gold predictors only
for the **MOS comparator**, never as input to independent surface AI. Whitelist
projection drops ERA5 labels/errors before feature building. Full available issue
context is retained; emitted support remains original Gold target-case keys.
Missing states remain missing. No model fitting, calibration change or release switch.

```text
training/weather_ai_surface/mos_replay.py      # pinned weights/current adapter/runtime checks; whole-issue native input adapter; Kaggle-only new forward replay/reload-fixture worker
tests/test_surface_mos_replay.py              # injected small worker, identity/label guards, runtime-before-pickle rejection and metadata checks
reports/weather_ai/implementation/configured_mos_replay_readiness_v1_20261124/ # bounded genuine issue feature QC, hashes, source/runtime differences, tests/CSV/PNG/gates/roadmap
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py mos-replay-readiness
python -X utf8 pipelines/weather/surface_implementation.py verify-mos-replay-readiness
```

The configured release requires scikit-learn1.6.1; local1.7.2 is not used to
deserialize weights. Current repository adapter bytes differ from the adapter
saved inside the release. Both are preserved and explicitly identified. A future
replay receipt must describe NEW outputs of the declared pinned adapter/weights,
not claim old prediction-generation equivalence or externally deployed code proof.
Worker tests use an injected predictor, not the real native model. Real source
QC covers exactly2024-01-16:7511target-cases/1073known states,7missing of1080;
all required41continuous/59occurrence model feature columns are finite. These
counts do not prove forecast skill or full-corpus readiness.

**GO software prerequisite only; NO-GO actual replay until the complete isolated
Kaggle input/runtime/checkpoint/export/acceptance handoff is sealed and tested.**
No runnable MOS upload bundle or real generation receipt exists yet. Next: project
and pin the selected whole-issue source corpus and configured weights/current
adapter, run native reload/forward replay on Kaggle, then trusted acceptance before
adding MOS to the final benchmark. Old MOS tables/production/RAG remain unchanged.

## Independent normalized benchmark input acceptance — 24/11/2026

The final result importer now requires a prior **local cached-data identity
acceptance** of its normalized input. `import-final-input` verifies the package
against a separately pinned local native source plan and accepted original caches:
exact00Z subset, every value/reference/origin/dtype, copied upstream receipts and
unchanged MOS replay proof. Self-consistently rehashed payloads cannot substitute
their own config/plan for that authority. No model or forecast loss is computed.

```text
pipelines/weather/surface_artifacts.py          # independent normalized-input verification/import and mandatory authority for point result import
tests/test_surface_final_benchmark.py           # full tiny input→worker→result flow plus value/config/plan/MOS tampering checks
reports/weather_ai/final_benchmark_inputs/<NEW_RUN>/ # future immutable verified normalized data + normalization_import_receipt.json
reports/weather_ai/implementation/final_benchmark_transport_v2_20261124/ # current evidence; original v1 preserved
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py final-benchmark-transport-v2
python -X utf8 pipelines/weather/surface_implementation.py verify-final-benchmark-transport-v2
# Future normalized package; default dry-run, needs a full separately pinned local native plan:
python -X utf8 pipelines/weather/surface_artifacts.py import-final-input --archive <NORMALIZED_ZIP> --checksum <SIDECAR> --native-root . --native-plan <LOCAL_NATIVE_PLAN> --native-plan-sha256 <PLAN_SHA256>
```

After dry-run PASS, official input import uses `--execute-import --destination
reports/weather_ai/final_benchmark_inputs/<NEW_RUN>`. Only that accepted input
directory is the trust anchor for `import-final-point`. The receipt certifies
structural cache identity only; it is not expert review, scientific success or
operational/model approval. No real all20input/result was imported here. Current
plans still bind13native streams per role and lack sixsurface results plus MOS
generation/replay. No sealed final scientific ZIP/notebook, acquisition, training,
real weather evaluation, production routing or RAG release change is implied.

## Final point staging and trusted import — 24/11/2026

The final point core now has Kaggle-only `stage_sources(...)`: exact00Z subset
normalization from pinned, already-accepted native forecasts. It preserves
values/dtypes/NaNs, checks canonical float64 reference and requires all20streams.
Its transform receipt is not a new model-generation/expert/operational approval;
MOS still requires its original pinned-release replay/fixture receipt.

```text
training/weather_ai_surface/final_benchmark.py  # native source-plan gate, exact00Z staging, full point core/renderer; no local weather scoring
pipelines/weather/surface_artifacts.py         # import-final-point: safe ZIP/NPZ, pinned config/source, all cached identities/masks, bootstrap structure and research-only immutable import
tests/test_surface_final_benchmark.py          # small20stream fixture stage/worker/PNG/ZIP/dry-run/official import and cleanup, no model fits
reports/weather_ai/implementation/final_benchmark_transport_v1_20261124/ # native plans, real missing bindings, tests/CSV/PNG/source snapshots/manifest/gates
reports/weather_ai/final_point_runs/<NEW_RUN>/ # future accepted point-component results; not full Phase7 or a production release
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py final-benchmark-transport
python -X utf8 pipelines/weather/surface_implementation.py verify-final-benchmark-transport
python -X utf8 -m training.weather_ai_surface.final_benchmark native-preflight --root . --plan reports/weather_ai/implementation/final_benchmark_transport_v1_20261124/native_sources_diagnostic_2024.json
# Future real result, only with independently pinned normalized input:
python -X utf8 pipelines/weather/surface_artifacts.py import-final-point --archive <RESULT_ZIP> --checksum <SIDECAR> --trusted-input-dir <PINNED_NORMALIZED_INPUT>
```

The current native plans reuse13accepted streams per role and remain blocked by
seven bindings: six new surface candidates and MOS generation/replay. No partial
scientific ZIP/notebook is presented as complete. Metadata-only source preflight
does not run normalization, scoring, a provider or training. Tests explicitly
inject two artificial origins and run the real worker/renderer/importer with
all20models/42comparisons; fixture outputs are not meteorological evidence.
Importer compares every aligned cached value and cohort mask and checks raw
bootstrap structure; it does not rerun inference, metrics or bootstrap sampling,
execute downloaded Python/pickle, or establish statistical/operational approval.
Next: supply accepted upstream results/MOS lineage, independently seal the full
input and resource/reproduction handoff; probabilityOOF remains a separate task.
Production MOS/RAG and archived datasets/results stay unchanged. No acquisition.

## Final matched benchmark point core — 24/11/2026

`training/weather_ai_surface/final_benchmark.py` adds exact00Z subset/reference
alignment, all-model common support/native coverage identities, case-weighted
MAE/RMSE/Bias, paired30/60day origin blocks, rain contingency/intensity and physical
flags. No clipping or error-based cohort selection. Daily00Z origins use24h
cadence for block continuity.20point streams/42comparisons are frozen; MOS cannot
be omitted or relabeledAI to bypass its prediction-generation/replay gate.

```text
training/weather_ai_surface/final_benchmark.py   # point cohort/receipt gates, pure metrics/statistics helpers, Kaggle-only worker/renderer
tests/test_surface_final_benchmark.py           # small synthetic alignment, weighting, gap/bootstrap, lineage/NA/QC fixtures; no weather scores
kaggle/weather_ai/final_benchmark/PROTOCOL.md    # retained full benchmark requirements plus exact point-core gates/task separation
reports/weather_ai/implementation/final_benchmark_core_v1_20261124/ # targeted accepted input hashes/headers, core templates, tests/CSV/PNG/snapshots/roadmap
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py final-benchmark-core
python -X utf8 pipelines/weather/surface_implementation.py verify-final-benchmark-core
python -X utf8 -m training.weather_ai_surface.final_benchmark preflight --root <NORMALIZED_INPUT>
```

The core templates intentionally fail preflight: normalized generation/acceptance
bindings, genuine new surface results and MOS pinned-release replay are missing.
The old Phase3B/5C native sources are reusable; local preparation only checks
targeted hashes/headers and software fixtures. Scientific worker/resource/renderer
code exists but no complete actual-data run or result importer is accepted yet.
There is **no sealed runnable final scientific ZIP/notebook** at this stage.
Do not rerun old experiments just to fill that gap. Seven-target quantileOOF2020-23
and final point2024-26 are different tasks/cohorts; no combined ranking or CRPS
from deterministic RAW/finite quantiles. **GO core software; NO-GO full Phase7**.
Next: source staging and trusted result import, then bind accepted upstream
results/MOS lineage and seal the separate complete handoff. All other roadmap
requirements, operational source and independent agricultural evaluation remain.

## Shadow registry and scheduled tick — 24/11/2026

`pipelines/weather/surface_runtime.py` now also supplies `ShadowRegistration`,
`ShadowSchedule` and `ShadowCoordinator`. A trusted caller pins a shadow-only
registry SHA and its native artifact/feature/source/acceptance hashes. Every tick
rechecks past-only states, actual per-record availability and QC before calling
an injected trusted native loader. Forecasts remain 60 leads / seven targets /
18 grids. Production `operational.py`, `mlops.py`, release files and RAG routing
are unchanged. This adds no daemon, provider client, download or real approval.

```text
pipelines/weather/surface_runtime.py        # initial-state contract, immutable ledger, receipt-bound shadow registry, opt-in six-hour tick, logs/monitoring/recovery
tests/test_surface_runtime.py              # small injected fixtures for source/time/QC, registry, lease, immutable publication/idempotency/recovery
reports/weather_ai/implementation/shadow_runtime_v1_20261124/ # engineering methods/results, JUnit/logs, CSV/PNG, source snapshots/manifest/gates/roadmap
<dedicated-shadow-coordinator>/             # runtime-only leases, sanitized events and immutable cycle receipts
<dedicated-shadow-ledger>/                  # separate immutable ForecastCube JSON, no production tables
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py shadow-runtime-report
python -X utf8 pipelines/weather/surface_implementation.py verify-shadow-runtime
python -X utf8 pipelines/weather/surface_implementation.py render-shadow-runtime
```

Report build and render refuse overwrite; verify checks sealed evidence. Tests
exercise disabled/no-I/O, trusted binding failures, inference QC rejection,
concurrency and recovery after forecast publication. Event IDs use UUIDs because
Windows clock resolution caused collisions in an initial test run. Logs retain
UTC/phase duration and exception class, excluding arbitrary exception messages.
Retries never steal an aged lease: an abandoned lock needs operator process-
liveness verification. The host scheduler integration point is `cycle(...)`,
with explicit source reader/native loader/clock; none is configured or started.

**GO shadow software only; NO-GO real scheduled deployment/operations.** No
genuine compatible initial-state source/delivery report, accepted live model
registry or validation/prospective selection policy has been supplied. The next
action is to bind that real evidence before enabling an isolated scheduler;
software fixtures are not source approval or scientific results. Separate
surface_v3 and quantile_v1 Kaggle handoffs remain unchanged, and full MOS
benchmark lineage plus independent agricultural evaluation remain incomplete.
Current final scope is surface-only: do not execute archived acquisition commands
below, resume CDS jobs, add upper-air/D1 or restore Aurora to implementation.

## Current seven-target quantile handoff — 24/11/2026

Use `kaggle/weather_ai/seven_target_probabilistic/v1/weather_ai_seven_target.ipynb`
with the exact ZIP in `reports/weather_ai/implementation/seven_target_handoff_v1_20261124/handoff_manifest.json`.
This is a separate **runnable preparation**, conditional on actual Kaggle preflight;
no new scientific result exists yet. Core-only evidence below is historical and
is not a Kaggle input. The surface_v3 temporal/spatial study stays separate.

```text
training/weather_ai_probabilistic/surface_extension_evaluation.py # same-case allseven quantile scores/controls/strata, paired gap-separated calendar-block raw replicates, PNG/reports
training/weather_ai_probabilistic/surface_extension_worker.py     # CPU preflight/fit/predict/calibrate/derive/fixtures/evaluate/reproduce/package; checkpoint/restore, sealed-stage verification
pipelines/weather/surface_artifacts.py                           # shared bounded transport + trusted quantile metadata/role/native fixture import; no downloaded Python/pickle execution
tests/test_surface_quantile_evaluation.py                        # pinball/zero-atom/blocks/axes + tiny two-origin derive/evaluate/reproduce roundtrip
tests/test_surface_quantile_worker.py                            # resource/run/lock/local guard tests
tests/test_surface_quantile_artifacts.py                         # bounded NPZ, actual existing native head reload, synthetic72fallback-slot official import/cleanup/no-code execution
tests/test_surface_quantile_handoff.py                           # pinned notebook/input/budget/archive + shared import-receipt regression
kaggle/weather_ai/seven_target_probabilistic/v1/                   # notebook/config/protocol/manifest/local trusted bindings; local_bindings excluded from upload
reports/weather_ai/seven_target_runs/<NEW_RUN>/                   # future accepted research results only
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py quantile-handoff
python -X utf8 pipelines/weather/surface_implementation.py verify-quantile-handoff
# Build runs once/refuses overwrite. Upload the exact private Dataset ZIP and import notebook.
# After actual result/checksum return, trusted dry-run (no full local evaluation):
python -X utf8 pipelines/weather/surface_artifacts.py import-quantile --archive <RESULT_ZIP> --checksum <CHECKSUM_JSON> --trusted-input-dir kaggle/weather_ai/seven_target_probabilistic/v1
```

At most72 new non-rain quantile heads, fixedL28/4folds/P10-P50-P90; no new rainfall
fit/reselection. Full60leads/18grid preserved, chronological roles and train-prefix
climatology, explicit raw/sorted/offset/selected controls. Stage75 pauses/export
checkpoint; fresh session restores same input/RUN_ID. Full metric/bootstrap/figure
reproduction occurs on Kaggle and is not independent confirmation. Native model
fixtures contain576fixed prediction values; no complete-CDF CRPS inferred from
three quantiles. Original rainfall primary4/pi/joint5 distinction retained.

**GO preparation / conditional actual preflight only; NO-GO operations/warnings.**
Actual new forecasting/calibration gains, live initial-state delivery, MOS receipt
lineage and independent agricultural evaluation remain unavailable. No training,
CDS/provider actions, acquisition or production MOS/RAG change is performed locally.
Shared official-import receipt construction was fixed; synthetic tests cover both
surface and quantile paths. Historical report verification uses original snapshots
and discloses working-code drift; versioned handoff ZIP hashes are also checked.
The publication count figure has a render-only revision under
`reports/weather_ai/implementation/figure_revisions/seven_target_preparation_counts_v1_20261124/`
(`render-quantile-preparation` command): nonnegative count axes and explicit zero,
same original CSV/hash. This does not change the Kaggle input/notebook version.

## Seven-target probabilistic core — 24/11/2026

`training/weather_ai_probabilistic/surface_extension.py` implements six non-rain
LightGBM quantile heads per alpha on the accepted Phase6B chronological roles:
P10/P50/P90, fixedL28, fourfolds, at most72fits/17,280rounds. It reuses causal
surface features, global residual-quantile calibration on calibration_fit and
bank selection on calibration_selection. Raw/sorted/adjusted arms stay distinct;
STR remains signed. Prefix climatology uses unique base-fit label states only.
Existing rainfall artifacts remain frozen; Phase6B is not retrained/reselected.
No point spread or finite quantiles are passed off as a full calibrated CDF.

```text
training/weather_ai_probabilistic/surface_extension.py # quantile sampling/loss/calibration, guarded fit/predict, immutable commits/resume and frozen-rain assembly
tests/test_surface_quantile_extension.py              # bounded mathematical/leakage/role/mask/assembly/resume fixtures; no local model fit
reports/weather_ai/implementation/seven_target_core_v1_20261124/ # config, exact role/rain input bindings, budget, tests, source snapshots and gates
```

```powershell
python -X utf8 -m pytest -q tests/test_surface_quantile_extension.py
python -X utf8 pipelines/weather/surface_implementation.py quantile-core
python -X utf8 pipelines/weather/surface_implementation.py verify-quantile-core
```

The report build refuses overwrite. **NO-GO execution:** this is implemented
core software, not a runnable Kaggle training handoff yet. Next required work is
matched all-seven quantile evaluator/bootstrap/figures, staged worker/notebook,
measured post-install resource preflight, transport and trusted small-fixture
result acceptance. No training, metric recomputation, provider call or acquisition
is performed locally. The surface_v3 handoff stays separate and unchanged.
`verify-ui` verifies frozen report snapshots and explicitly reports current source
drift; it does not rewrite the archived UI report as if it used today's builder.

## Current surface shadow UI — 24/11/2026

The isolated research UI reads the shadow API and shows all60 six-hour leads,
seven variables, exact18grid selection, source/issue/available_at/QC, optional
P10/P50/P90 and rainfall probability/amount products. Missing data stays missing;
charts do not bridge missing point leads. No default/sample weather is served.
The page is **not mounted in the production router or backend main.py** and
cannot send experimental observations to agricultural recommendations.
Upper-air/D1 acquisition remains outside the active surface-only implementation
goal; earlier plans are archived and no downloader is invoked here.

```text
frontend/research-surface.html                 # separate research entry, not default production build
frontend/vite.surface.config.ts               # loopback5175, research API proxy to8011, separate dist-surface
frontend/src/research-surface.tsx              # isolated React entry using existing product styles
frontend/src/pages/surface-shadow-page.tsx     # readonly forecast form, 60lead chart/tables, provenance and limits
frontend/src/lib/surface-shadow.ts             # runtime identity/time/unit/QC/probability validation, gap-aware series
frontend/src/surface-shadow.css                # scoped responsive product UI, no ambient animation
frontend/scripts/test-surface-shadow.mjs        # pure contract fixtures + exact backend JSON compatibility
frontend/scripts/verify-surface-shadow.mjs      # headless responsive/keyboard/motion/error/gap checks, software fixtures only
reports/weather_ai/implementation/surface15d_ui_v1_20261124/ # methods/results, tests, browser receipts, snapshots/hashes
```

Start the separate API using the command below, then in a second terminal:

```powershell
cd frontend
npm.cmd run dev:surface
# Open http://127.0.0.1:5175/research-surface.html
npm.cmd run typecheck
npm.cmd run test:surface
npm.cmd run build:surface
```

Enter a genuinely persisted shadow forecast run ID and exact UTC origin. With
no saved forecast the UI stays empty; no Kaggle output, live source or probability
model is invented. `dist-surface` is a separate static research build; its host
must route `/api/research` to the separate shadow API. Default production build,
auth, Weather/RAG and release selection remain unchanged.

Evidence commands (build once; refuses existing report):

```powershell
python -X utf8 pipelines/weather/surface_implementation.py ui-report
python -X utf8 pipelines/weather/surface_implementation.py verify-ui
```

GO for shadow software review only. Next: run the sealed surface_v3 Kaggle
preflight/study and accept actual artifacts; prepare separate seven-target
probabilistic/final matched benchmark handoffs. Actual initial-state delivery,
MOS generation lineage and independent agricultural evaluation remain blockers
to operational approval. Full15day system is **not complete**.

## Current surface handoff transport and Context bridge — 24/11/2026

Latest delivery is `surface15d_implementation_v3_20261124` under
`reports/weather_ai/implementation/`; v1/v2 scientific/evidence files are retained.
Use **kaggle/weather_ai/surface_v3/** notebook and its exact versioned input ZIP
from the new report's `handoff_manifest.json`. The runner exits75 when paused;
notebook exports a bound checkpoint before stopping. Set `CHECKPOINT` explicitly
in the next session to restore the same input/config/run. Predict/evaluate never
run automatically after an incomplete training slice. All60leads/7variables remain.

```text
pipelines/weather/surface_artifacts.py            # safe bounded archives/checkpoints, source/input/cohort checks, trusted small NPZ fixture, new research import
backend/app/services/weather/surface_shadow.py   # separate readonly research API + display Context; blocked agricultural Context until operational acceptance
tests/test_surface_artifacts.py                  # path/hash/bounds/no-code-execution, resume/fixture/notebook transport tests
tests/test_surface_shadow_integration.py         # API/Context/Decision adapter integration with isolated synthetic fixtures
kaggle/weather_ai/surface_v3/                    # current staged notebook/config/input/source/baseline bindings
reports/weather_ai/surface_runs/<new_run>/       # future accepted research results; never production model release
```

```powershell
python -X utf8 pipelines/weather/surface_implementation.py continue-v3
python -X utf8 pipelines/weather/surface_implementation.py verify-latest
python -X utf8 -m pytest -q tests/test_surface_artifacts.py tests/test_surface_shadow_integration.py
# Future local result inspection/acceptance: no downloaded Python or pickle executed.
python -X utf8 pipelines/weather/surface_artifacts.py import --archive <RESULT_ZIP> --checksum <CHECKSUM_JSON> --trusted-input-dir kaggle/weather_ai/surface_v3
# Add --execute-import --destination reports/weather_ai/surface_runs/<NEW_RUN> only for official research import.
```

The evidence build runs once/refuses overwrite. Result acceptance is structural
and bounded saved-weight inference, **not** independent full metric recomputation.
No genuine new Kaggle result exists in preparation. Checkpoint/result archives
are different: a checkpoint never establishes experiment completion.

Separate optional loopback shadow API (not launched by this work, not mounted in
production `main.py`, no DB/Qdrant/MinIO/Gemini calls):

```powershell
$env:WEATHER_AI_SHADOW_API_ENABLED = 'true'
$env:PYTHONPATH = "$PWD/backend;$PWD"
python -m uvicorn app.services.weather.surface_shadow:dev_app_factory --factory --host 127.0.0.1 --port 8011
```

It reads only explicitly persisted shadow forecasts, serves
`/api/research/weather/surface15d`, and returns separate display and Decision
contexts. The display retains full6h intervals and 15day lead identity; invalid
QC is excluded without clipping/fill. Experimental forecasts are blocked from
agricultural recommendations, so the existing Decision adapter receives no
unapproved observations. No actual forecast or expert label was generated for
the tests. A new UI/browser validation and evidence-based agricultural approval
are still pending; production MOS/RAG routing remains unchanged.

## Current continuation — surface evaluator and shadow interfaces, 24/11/2026

The new evidence/input version is **surface15d_implementation_v2_20261124**;
accepted v1 files remain unchanged. Surface-only scope and 15-day/7-target output
remain locked. No acquisition, new inventory, production switch or local weather
training/full evaluation is performed. The v1 no-evaluator note below is historical.

```text
training/weather_ai_surface/evaluation.py # same-case frozen-baseline metrics/strata, paired gap-separated calendar blocks/raw replicates, PNG/report/export (Kaggle only)
pipelines/weather/surface_engine.py        # normalized RAW/MOS/AI adapters, frozen correction controls and evidence-bound per-cell shadow fallback
pipelines/weather/surface_probability.py   # seven-target P10/P50/P90 + rain gt0/exceedance/positive-amount metadata; missing remains unavailable
pipelines/weather/surface_runtime.py       # fail-closed actual available_at/source compatibility, injected shadow inference, immutable ledger and monitoring
tests/test_weather_surface_evaluation.py   # pure metrics/block helpers + tiny synthetic evaluator integration, local scientific guard
tests/test_surface_engine.py               # source/unit/time/duplicate, validation-vs-test policy, receipt and warning/fallback tests
tests/test_surface_probability.py          # quantile/probability support/coherence/calibration lineage fixtures
tests/test_surface_runtime.py              # delayed-source rejection, cutoff/interval, immutable shadow persistence/recovery fixtures
kaggle/weather_ai/surface_v2/              # sealed exact canonical + frozen scoring baseline inputs, current notebook/config/protocol
reports/weather_ai/implementation/surface15d_implementation_v2_20261124/ # current engineering report, matrix, hashes and tests
```

```powershell
python -X utf8 -m pytest -q tests/test_weather_surface_evaluation.py tests/test_surface_engine.py tests/test_surface_probability.py tests/test_surface_runtime.py
python -X utf8 pipelines/weather/surface_implementation.py continue
python -X utf8 pipelines/weather/surface_implementation.py verify-current
```

`continue` builds a new immutable evidence version once; it does not train or
evaluate real forecasts. Handoff ZIP path/hash is in the current report. Kaggle
preflight must verify pinned runtime/source/data and measure post-install resources
before 18fits/train/predict/evaluate/package. Saved metrics/replicates/PNG and all
non-improvements are preserved; nominal intervals are not confirmatory. Frozen
B0/Daily/B1/B2/TCN are scoring-only and never new AI inputs. Native RAW/MOS full
benchmark remains Phase7; MOS generation lineage is still unresolved.

**GO** tested shadow adapters/selector/probability/availability boundaries;
**conditional GO** surface Kaggle preflight. **NO-GO** operational AI, warnings,
production routing or full-system completion. No genuine source approval or
selection policy is fabricated by hash-structure validation. Seven-target
probabilistic *interface* is complete; missing model/calibration/skill evidence is
not. Real current initial-state delivery, trusted result importer/cross-session
checkpoint export and P6 new API/UI/Context→RAG integration remain explicit next
actions in `module_status.csv`. Existing production MOS/RAG services stay unchanged.

## Current 15-day surface implementation — 24/11/2026

**Latest locked scope supersedes the acquisition instructions below.** Continue
with existing ERA5 surface only: 7 variables, 18 grid points, **60 six-hour leads
to 360 h**. No upper-air/expanded D1 downloads or CDS job resumes. Phase4A/4A.1
are archived; **Aurora is REMOVED_FROM_IMPLEMENTATION_SCOPE** because its
pretrained input contract does not match the available surface-only states.
This changes the implementation scope, not archived scientific findings.

P1 adds a research/shadow exchange contract with strict UTC issue/production/
availability, complete lead/grid/unit/interval identity, QC and input hashes.
It preserves values and flags invalid outputs rather than editing old forecasts.
P2 adds exact past-only windows, causal orthogonal-neighbor features on the
existing grid, and matched own/neighbor TCN controls. All six L4/8/28 × spatial
arms have the same parameter count; the frozen Phase2/3 models are unchanged.
New scientific training/full evaluation is prohibited locally.

```text
pipelines/weather/surface_forecast.py          # shared 7-target/60-lead exchange + explicit QC/provenance
pipelines/weather/surface_implementation.py    # P1/P2 evidence, status/roadmap, sealed input and separate handoff protocols
training/weather_ai_surface/model.py          # causal history/neighbor features + equal-parameter TCN controls
training/weather_ai_surface/experiment.py     # Kaggle-only preflight, guarded epoch commits/resume and prediction
tests/test_surface_forecast_contract.py       # time/unit/identity/physics/JSON contract fixtures
tests/test_weather_surface_features.py        # causality, graph, parameter controls, runtime guards and checkpoint fixtures
kaggle/weather_ai/surface/                    # locked protocol/config/notebook and input manifest
kaggle/weather_ai/seven_target_probabilistic/ # separate extension protocol, NOT execution-ready
kaggle/weather_ai/final_benchmark/            # separate matched-benchmark protocol, NOT execution-ready
reports/weather_ai/implementation/surface15d_implementation_v1_20261124/ # engineering evidence and module acceptance matrix
.runtime/weather_ai_surface18/                # private canonical-only Kaggle input ZIP, no raw GRIB or secrets
```

```powershell
python -X utf8 -m pytest -q tests/test_surface_forecast_contract.py tests/test_weather_surface_features.py
python -X utf8 pipelines/weather/surface_implementation.py build
python -X utf8 pipelines/weather/surface_implementation.py verify
```

The evidence build refuses overwrite; run it only once for its locked ID. The
Kaggle notebook reuses the existing isolated binary-only runtime bootstrap.
**GO P1/P2 contract/features/protocol; NO-GO new Kaggle training** until the
matched evaluator/full scientific outputs and measured preflight pass. Do not
manually flip `matched_evaluator_ready`; produce a reviewed new input version.
No forecast model improvement is claimed from software tests or parameter counts.

The full module matrix states acceptance criteria, I/O, tests, dependencies,
source evidence, blockers, gates and next executable actions. Next: implement
the matched evaluator and P3 adapters/receipt-aware fallback, then P4 probability
contracts and P5 actual initial-state availability. Seven-target probability,
final RAW/MOS/AI benchmark, operational AI and new API/UI integration are **NOT
COMPLETE**. Existing ingestion/Context/Decision Engine paths are reused and
regression-tested; production MOS/RAG routing and releases are unchanged.
Weather + RAG + Farm Context → Decision Engine remains the target system. No
soil, sensors or user irrigation-history requirement. Do not run archived
upper-air/D1 downloader commands in the historical sections below.

## Current Phase4B locked plan and dataset preparation, 24/11/2026

Latest scope decision: Weather AI research inputs are in the already-audited
repository filesystem. **MinIO is NOT_IN_SCOPE_FOR_PHASE4B**, not VERIFIED_EMPTY.
No new inventory or Docker/storage reconciliation is needed without concrete
evidence that a required dataset is there. Historical reports below are preserved.

Current evidence: `reports/weather_ai/phase4b_preparation/phase4b_acquisition_locked_v1_20261124/`.
The selected exact-support plan groups identical day/hour/variable selections
across months within a year: **417 requests (416 new + one old SP job resume)**,
instead of 1,153. It retains 2014, all 12,937 required history times, all frozen
origins, both levels and 28 pilot times. No temporal overfetch or verified D0
surface reacquisition. The numerical float64 byte estimate stays 5,696,483,752;
acquisition reserve is 13,773,908,432 bytes. Actual GRIB bytes and CDS queue/runtime
remain NOT_AVAILABLE. Fewer requests do not prove faster delivery. Full-month
tile/full-box comparisons are retained; full-box is ineligible due to D0 overlap.

```text
pipelines/weather/phase4b_preparation.py       # frozen-scope plan comparison/lock + separate explicit manual download CLI
pipelines/weather/multilevel_dataset.py       # network-free builder, numeric/interval/terrain/window/scaler QC, validation package
tests/test_weather_phase4b_preparation.py     # exact-support comparisons, independent pilot QC, isolated transformation fixtures
kaggle/weather_ai/phase4b/README_KAGGLE.md     # conditional validation handoff and remaining training gate
kaggle/weather_ai/phase4b/weather_ai_phase4b_qc.ipynb # Internet-OFF hash/mask/window/normalization/X-Y validation; no training
reports/weather_ai/phase4b_preparation/<run>/ # plan, comparison/missing tables, methods/results, scripts, PNG and manifest
data/weather/research/era5_multilevel_manual/<run>/ # future manual GRIBs/receipts; not created by preparation
data/weather/research/era5_multilevel_state/<version>/ # future built states/masks/lineage/windows; not created now
```

```powershell
$plan = 'reports/weather_ai/phase4b_preparation/phase4b_acquisition_locked_v1_20261124/request_manifest.json'
python -X utf8 pipelines/weather/phase4b_preparation.py download --plan $plan
python -X utf8 pipelines/weather/phase4b_preparation.py verify
python -X utf8 pipelines/weather/multilevel_dataset.py preflight --plan $plan
# Separate manual action ONLY when the operator chooses to download:
python -X utf8 pipelines/weather/phase4b_preparation.py download --plan $plan --all --execute
```

No download/provider operation or training was executed during preparation.
No synthetic fixture is a scientific dataset/result. `manual_commands.md` gives
the subsequent builder/verify/package commands. Dataset build preserves canonical
D0 and Y, requires six hourly intervals per accumulation, retains all origins
with explicit below-ground/eligibility masks and fits statistics only on unique
train history. It refuses overwrite or incomplete inputs; real full-data build
is pending. Kaggle handoff is **validation only**, independent of downloader;
the 24-fit training implementation/resource smoke/gate are still pending.

**GO** plan lock and builder/QC preparation. **NO-GO DATA_READY_D0/D1 and Phase4B
training** until missing payloads and joint QC/dataset acceptance pass. Next:
operator acquisition, real dataset QC/build, Kaggle data validation, then a
separate training protocol gate. Weather + RAG + Farm Context → Decision Engine,
production MOS/RAG, sealed Phase0–6C and paused pilot state remain unchanged.
No soil inputs. The older storage-clearance requirement below is historical;
the latest explicit user scope decision supersedes it for this new plan only.

## Current Phase4B storage reconciliation and manual plan, 24/11/2026

Accepted report: `reports/weather_ai/phase4b_reconciliation/phase4b_storage_plan_v2_20261124/`.
`results_report.md`, `methods_report.md`, `roadmap.md` and `manual_commands.md`
describe the current gate and next stage. **DOWNLOAD_PLAN_READY; DATA_READY_D0/D1
and TRAINING_GO remain NO-GO.** Docker access is denied, so named volumes and
declared object prefixes remain **STORAGE_UNVERIFIED**, not empty. No services
were started and no CDS jobs were submitted, polled, resumed or downloaded.

New source responsibilities and paths:

```text
pipelines/weather/storage_reconciliation.py       # read-only reconciliation, exact plan, evidence/figure/manifest
pipelines/weather/manual_era5_acquisition.py       # separate manual downloader; local dry-run by default
tests/test_weather_storage_reconciliation.py      # exact support/tiles, local GRIB QC, mocked resume/idempotency
reports/weather_ai/phase4b_reconciliation/<run>/   # versioned reports, exact missing lists, request manifest, PNG/source CSV
data/weather/research/era5_multilevel_manual/<run>/ # proposed future outputs; not created by preparation
```

Reconciliation checked 26,551 physical file records with no data delta and
rechecked 1,495 payload SHA256s. D1 contains all 18 D0 coordinates. The plan
reuses the pressure pilot's 28 timestamps, preserves the old paused SP job and
uses four disjoint surface tiles outside D0. It retains all frozen history,
including 2014: 12,937 required times, 12,909 missing per upper-air field and
12,937 SP times missing **in verified accessible scope**. D1 also needs surface
context at 1,663 non-target cells; accumulations require complete hourly intervals.

`request_manifest.json` contains **1,153 proposed chunks**: 1,152 new submissions
plus one existing-job resume, all unexecuted. Zero planned temporal overfetch or
reacquisition of verified D0 surface/pilot identities; no duplicate D0/D1 upper-air
requests. Float64 numerical-value estimate is 5,696,483,752 bytes; conservative
acquisition reserve is 13,573,802,192 bytes, **not measured GRIB size/true peak**.
There are 28 passing local tests; the provider integration has not been exercised.
Failed initial build v1 is retained with its external-archive comparison error;
v2 explicitly includes referenced external files without weakening hash checks.

```powershell
python -X utf8 pipelines/weather/storage_reconciliation.py verify
python -X utf8 pipelines/weather/manual_era5_acquisition.py --plan reports/weather_ai/phase4b_reconciliation/phase4b_storage_plan_v2_20261124/request_manifest.json
python -X utf8 -m pytest -q tests/test_weather_storage_reconciliation.py tests/test_weather_existing_data_inventory.py
```

Build another evidence package only with a new ID:
`python -X utf8 pipelines/weather/storage_reconciliation.py build --run-id <new_id>`.
Never overwrite the accepted package. Manual execution requires explicit
`--execute`, one request ID, **new separate authorization** and storage-clearance
evidence bound to the plan; current preparation does not authorize it. Next:
resolve volume/object visibility read-only, reconcile any discovered payload,
then obtain the acquisition gate separately. Joint SP/pressure below-ground QC,
versioned dataset building and a Kaggle protocol gate precede training. Weather
+ RAG + Farm Context → Decision Engine remains unchanged; no soil inputs.

## Current read-only weather data inventory, 23/11/2026

Before any new acquisition, `pipelines/weather/existing_data_inventory.py` walks
the real `data/` tree and other project weather payloads, discovers config/manifest
data references and declared storage mounts, hashes existing raw data, reads new
GRIB metadata/numbers and existing Parquet/NPY/ZIP metadata. It derives exact
Phase4B upper-air/SP requirements from the frozen L28/H60 origin windows, rather
than requesting every calendar timestamp. No CDS calls, downloads, job polling,
training, source-data edits or production changes are permitted.

```text
pipelines/weather/existing_data_inventory.py # Physical/config/storage inventory, raw QC, exact history alignment, reuse/missing lists and manifest
tests/test_weather_existing_data_inventory.py # History-vs-future requirements, product/unit/grid identity, gaps and no-provider guards
reports/weather_ai/phase4b_inventory/phase4b_existing_data_inventory_v2_20261123/
  results_report.md, methods_report.md, physical_file_inventory.csv, configured_data_paths.csv
  storage_volumes.csv, storage_probe.json, verified_historical_variable_coverage.csv
  new_grib_message_inventory.csv, new_grib_variable_summary.csv, canonical_surface_coverage.csv
  required_history_timestamps.csv, required_history_by_year.csv, cohort_contract.csv
  missing_variables_timestamps.csv, variable_domain_readiness.csv, origin_readiness.csv
  missing_D1_surface_grid_cells.csv, missing_D1_surface_timestamps.csv, missing_declared_files.csv
  reusable_assets.csv, parquet_footers.csv, archive_members.csv, duplicate_file_hashes.csv
  sources/, config/environment, validation_checks.csv, data_guard.json, experiment_manifest.json
```

```powershell
python -X utf8 -m pytest -q tests/test_weather_existing_data_inventory.py
python -X utf8 pipelines/weather/existing_data_inventory.py build
python -X utf8 pipelines/weather/existing_data_inventory.py verify
```

The build binds the captured test output/code hash in
`.runtime/weather_existing_data_inventory/test_log.txt` and `test_execution.json`.
It refuses to overwrite an inventory version. Current completion and DATA_READY
or NO-GO are determined by the new inventory's actual field/time/grid checks,
not an old roadmap. Unknown named-volume contents remain **NOT_AVAILABLE**;
they must be checked before any missing-only acquisition is proposed. Surface
canonical data and any numeric pressure pilot may be reusable without being a
complete joint dataset. The next step is source visibility and joint QC/dataset
design, with a separate acquisition/training gate. Weather + RAG + Farm Context
continues unchanged; no soil inputs or service restarts.

Current accepted inventory **v2**: 53 manifested report files, 1,522 input hashes,
14 checks and 10 software tests PASS. **NO-GO Phase4B** on verified local support:
13,247 complete surface states; the pressure pilot has 28 six-hourly timestamps
for all five variables at both levels, but no verified ERA5 SP. Frozen windows
require 12,937 unique history times, leaving 12,909 per pressure field/level and
12,937 SP times missing in accessible storage. D1 additionally lacks verified
surface coverage at 1,663 non-target cells. Named-volume contents are unknown,
so these deficits are a search/QC list, not a download order. Failed v1 remains
recorded: its guard compared inconsistent cache scopes; no tracked data changed.

## Weather AI thesis evidence consolidation, 23/11/2026

The current reporting stage consolidates accepted research from the data audit
through the probabilistic failure analysis. It does not train/refit/retune,
run full evaluation/bootstrap, render scientific figures, prepare a new Kaggle
experiment, resume CDS or change production. The system flow stays
`Weather + RAG + Farm Context -> Decision Engine`; no soil input.

Accepted consolidation: **`reports/weather_ai/thesis/thesis_evidence_v1_20261123/`**:
51 manifested files, 1,259 consulted input hashes, 51 structural/evidence checks
and 28 software tests PASS. Completion is recorded by its manifest and gates.
Read `results_report.md` for thematic findings, `methods_report.md` for cohort,
interval, metric and exposure contracts, and `thesis_results_outline.md` for the
chapter structure. Twelve research questions link to original numerical rows.
Eleven comparison families retain their own cohorts; MOSV14 production comparison
remains unavailable without a generation receipt. All negative results, missing
metrics, support fallbacks and engineering failures retain their original scope.

```text
configs/weather_ai_thesis_evidence.json       # Accepted source allowlist, date, deterministic scope and prohibitions
pipelines/weather/thesis_evidence.py          # Read/hash/parse saved sources, consolidate tables, audit gaps and seal/verify
tests/test_weather_ai_thesis_evidence.py      # Missing-vs-zero, provenance, cohort namespaces, CI counts and execution guards
docs/weather/thesis_evidence_templates/      # methods_report.md, results_report.md, thesis_results_outline.md: reproducible academic prose
reports/weather_ai/thesis/<run>/
  research_question_matrix.csv, research_question_evidence.csv, experiment_inventory.csv
  baseline_comparison_matrix.csv, model_hyperparameters.csv, metrics_by_target_lead.csv
  rain_event_comparison.csv, uncertainty_and_calibration_matrix.csv, model_ablation_matrix.csv
  statistical_evidence.csv, limitations_and_failure_cases.csv, leakage_and_exposure_registry.csv
  missing_evidence_matrix.csv, thesis_figure_table_index.csv, research_gap_priorities.csv
  methods_report.md, results_report.md, thesis_results_outline.md, roadmap.md
  source_reading_index.csv, configuration_and_lineage_index.csv, export_scope.csv
  sources/, figures/README.md, reproducibility_manifest.json, experiment_manifest.json
```

```powershell
python -X utf8 -m pytest -q tests/test_weather_ai_thesis_evidence.py
python -X utf8 pipelines/weather/thesis_evidence.py build
python -X utf8 pipelines/weather/thesis_evidence.py verify
```

Build refuses to overwrite an existing report. Before a new build, capture the
test command/output/exit status and current builder SHA256 into
`.runtime/weather_ai_thesis_evidence/test_log.txt` and `test_execution.json`;
the builder binds these records and rejects a stale code hash. A new report ID
requires `build --run-id <new-id>` and `verify --run-id <same-id>`.
Original CSV/PNG/binary payloads remain at their accepted paths. Every used table
is bound by source hash and row ordinal. Exported summaries emphasize registered
streams and group comparisons; original lead/month/season/grid/candidate strata
remain indexed without duplicating the archive. No new figures are produced.

**Next:** write the retrospective thesis with mixed/negative evidence and complete
the existing figure print-size QA. Chronological support/calibration and matched-
prefix controls are the first proposed research gaps. Phase6D execution is not
approved; multi-level training awaits data, CDS stays paused, all-seven-target
probabilities are incomplete and Phase7/8 remain planned. Independent agronomic
gold, prospective observations and actual initial-state availability remain
claim-specific blockers, not tasks silently executed by this consolidation.

## Weather AI Phase6C — failure analysis and next-experiment gate, 23/11/2026

Current work is a read-only diagnostic of accepted Phase6B. It uses original
manifest-bound sources, canonical label/support counts, a prespecified episode
proxy sensitivity grid, saved metrics and bounded chronological prediction
samples. No training/refit/retuning, new full forecast evaluation/bootstrap,
scientific rendering, Kaggle handoff, acquisition, CDS resume or soil input.
The system remains `Weather + RAG + Farm Context -> Decision Engine`;
production MOSV14/RAG stay unchanged.

Current accepted diagnostic is **`phase6c_diagnostic_v3_20261123`**:26synthetic
software/math tests,493data/structural checks and863consulted input hashes PASS.
Its68-file report manifest is sealed/verified. Failedv1(manifest schema) and
v2(calibration CSV assembly) remain recorded; neither is a successful experiment.
The audit produced4,320 episode sensitivity rows without new fits, full scientific
scores/bootstrap/PNG or a Kaggle handoff. Read the
[results and gates](reports/weather_ai/phase6c/phase6c_diagnostic_v3_20261123/results_report.md).
PriorityA is chronological support/calibration and matched-prefix design. A new
rain-model experiment is **conditional and not approved**; missing binned proper
losses block detailed tail-score attribution. Existing retrospective evidence can
support the thesis with its negative results and limitations. Verification is not
operational approval; all-seven-target probabilities and final Phase7/8 stay incomplete.

```text
configs/weather_ai_phase6c.json # Locked audit scope, sampling and9episode proxy rules (6/12/24h x rook/queen/domain)
pipelines/weather/probabilistic_failure_analysis.py # Source/support/episode/sample audit, failure taxonomy, proposals/report/manifest
tests/test_weather_ai_phase6c.py # Independent tiny graph, dry-gap/QC, sampling, target semantics and no-scientific-execution guards
reports/weather_ai/phase6c/phase6c_diagnostic_v3_20261123/
  methods_report.md, results_report.md, failure_taxonomy.csv, event_support_by_role.csv
  episode_sensitivity.csv, zero_trace_tail_diagnostics.csv, discrimination_calibration_policy.csv
  coherence_audit.csv, model_limitations.csv, proposed_experiments.csv, thesis_evidence_matrix.csv
  risk_register.csv, resource_budget.csv, roadmap.md, sources/, integrity manifest/test logs
```

```powershell
python -X utf8 pipelines/weather/probabilistic_failure_analysis.py build
python -X utf8 pipelines/weather/probabilistic_failure_analysis.py reports
python -X utf8 pipelines/weather/probabilistic_failure_analysis.py seal
python -X utf8 pipelines/weather/probabilistic_failure_analysis.py verify
```

Episode counts are connected-component proxies with explicit temporal/spatial
sensitivity. They are not independently labelled storms. Forecast-origin/lead/grid
duplication is removed before episode grouping. Probability scores are reused
from original CSVs; sampled diagnostics are labelled separately and do not replace
full scores. Missing new binned scores/CI/figures require a separate Kaggle-only
gate. Numerical contradictions or absent required source records are BLOCKERs.
Future rain experiments (Phase6D) remain **CONDITIONAL, NOT APPROVED**. Phase4B
awaits compatible acquired data,6all-seven-target forecasting is incomplete,
7/8 remain planned; thesis reporting may use accepted retrospective evidence
with its limitations. Final diagnostic completion is determined by its sealed gate.

## Weather AI Phase6B — accepted offline rainfall results, 23/11/2026

Run **`phase6b_probabilistic_v1_20261123_run01`**, handoff **v1**, has completed
official structural import (exit0/cleanup PASS) and a separate post-run saved-table
and visual audit. The original receipt preserves its pending-review status at import
time; the review gate supplies the later acceptance. Scope: retrospective rainfall,
not full seven-target probabilistic completion or operational approval.

**VERIFIED:** ZIP2,441,223,150bytes SHA256
`d95f8f5836c600eac36dc6a8b1b4fe3b4ebcc3758d05baf4324db57b7ab5fbde`,
1,121 original artifacts,90,240,480 raw head values and77,760 small reload fixture
values checked. Exact5,604 outer origins/18grid/60leads and frozen references/cache
remain unchanged. Kaggle recorded50passed/1skipped; current local importer tests
52passed. A local float32 ULP equality issue was corrected only for derived arithmetic,
with tighter bounds than the frozen reload tolerance; original source/config/results
stay sealed. No Kaggle rerun or scientific retuning was needed.

**EXPERIMENTAL:** selected P2 lowers Brier vs prefix P0 in25/64 event/year/group
cells, with nominal CI favorable at both30/60-day block lengths in5/64 and unfavorable
in20/64. P5 zero-inflated exponential loses CRPS to full empirical P0 in16/16groups;
15/16 nominal intervals favor P0 at both block lengths. P3 amount loses MAE/RMSE
to frozen TCN in every16groups. The selected2023 short>=10mm policy alerts every
case (POD100%, FAR98.35%). Mathematical CDF/coherence correctness is not forecast
skill. All failures/fallbacks/non-improvements are retained, not used to reselect.
Frozen point comparators retain their accepted OOF training prefixes. Their prefix
and compute differences limit causal architecture conclusions from this comparison.

```text
reports/weather_ai/phase6b/phase6b_probabilistic_v1_20261123_run01/
  predictions/, models/, locks/, fixtures/, bootstrap/, metrics/, figures/, sources/, runtime/
  experiment_manifest.json, import_receipt.json, config/environment, reports/CSV # Immutable original payload
reports/weather_ai/phase6b_reviews/phase6b_probabilistic_v1_20261123_run01/
  sources/review_results.py # Trusted saved-table/cohort audit, numerical prose-table regeneration, seal/verify
  sources/importer_before.py, importer_after.py, local_tests.py # Before/after trusted-local correction snapshots
  results_interpretation.md, methods_report.md, technical_review.json, acceptance_gates.json
  *.csv, input_hashes.json, experiment_manifest.json, figures/README.md # Derived evidence; original8PNG unchanged
```

Read [the interpretation](reports/weather_ai/phase6b_reviews/phase6b_probabilistic_v1_20261123_run01/results_interpretation.md).
Verify the accepted original/review manifests with:

```powershell
python -X utf8 reports/weather_ai/phase6b_reviews/phase6b_probabilistic_v1_20261123_run01/sources/review_results.py verify
```

**GO** completed offline rainfall artifact acceptance; new skill remains mixed and
mostly below climatology. **Next PROPOSED:** lock a separate diagnostic protocol
for rare-event chronological support, zero/trace/tail adequacy, calibration and
decision transfer before new experiments. No automatic training, guard reduction,
outer-cell winner selection or promotion. Current full-distribution candidate has
no established advantage. Native independent metric/training replay, prospective
station/available_at evidence and MOSV14 probability lineage remain unavailable.
Weather + RAG + Farm Context -> Decision Engine is unchanged. CDS remains paused,
4B pending data, Aurora conditional NO-GO,7/8 planned; no soil or production changes.

## Weather AI Phase6B — Kaggle execution preparation, 23/11/2026

Current handoff **v1** implements the sealed Phase6A rainfall protocol. Its final
preparation state is recorded in `reports/weather_ai/phase6b_preparation/phase6b_handoff_v1_20261123/gates.json`.
**PREPARED_FOR_KAGGLE is not a completed forecasting experiment.** Local work is
packaging, integrity checks and bounded synthetic software fixtures; real model
training, calibration, evaluation, bootstrap and scientific rendering run on Kaggle.
The system flow remains `Weather + RAG + Farm Context -> Decision Engine`.
Production MOS V14/RAG are unchanged; CDS stays paused and soil is excluded.

```text
training/weather_ai_probabilistic/
  experiment.py       # Physical past-only features, prefix P0, 72 trial slots, calibration/policy, predictions/fixtures
  evaluation.py       # Proper/event/amount/quantile metrics, calendar bootstrap, CSV/PNG replay, reports
kaggle/weather_ai/phase6b/
  pipeline.py         # Prepare/seal/verify, guarded Kaggle stages/resume/export, trusted safe local importer
  config.json         # Frozen Phase6A parameters plus execution/coherence binding
  requirements_kaggle.txt # Pinned isolated Python3.10-3.13 CPU runtime
  EXECUTION_CONTRACT.md   # Target/role/selection/fallback/diagnostic contract
  README_KAGGLE.md        # Exact upload, run, checkpoint and download instructions
  weather_ai_phase6b.ipynb # Generated notebook, bound to the v1 input manifest/ZIP
tests/test_weather_ai_phase6b.py # Synthetic math, leakage, masks, guards, reload/resume, security and notebook tests
.runtime/weather_ai_kaggle/phase6b_upload_v1_20261123/
  weather_ai_phase6b_input.zip, weather_ai_phase6b_input_checksum.json
reports/weather_ai/phase6b_preparation/phase6b_handoff_v1_20261123/
  methods_report.md, results_report.md, config/environment/manifest, CSVs, gates, sources/
  sources/complete_preparation_report.py # Rebuild data-only preparation tables/prose before seal; --verify after seal
reports/weather_ai/phase6b/<RUN_ID>/ # Future imported original results; no results created during preparation
```

Canonical ERA5 surface is the only atmospheric input. Accepted B2/TCN OOF rain
arrays are cached comparators, not features. Four chronological folds preserve
six purged roles and5,604 outer origins. The grid is L4/L28, nine heads per
history/fold, one stable seed, at most72 base fits and40 calibration attempts;
quantiles are unconditional on rain occurrence. No post-tuning refit. The primary
selection keeps four-threshold PAVA and separate P(Y>0) calibration. The user
approved an additional joint-PAVA five-probability diagnostic; it never selects
the primary winner. The complete zero-inflated exponential candidate has a
testable CDF/CRPS contract; tail adequacy is not assumed.

```powershell
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py prepare
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py seal
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py verify
# Later, after Kaggle returns the original result ZIP and checksum:
python -X utf8 kaggle/weather_ai/phase6b/pipeline.py import --archive <results.zip> --sidecar <checksum.json> --dry-run
```

Do not rerun `prepare` over an existing handoff. For Kaggle, upload only the
prepared ZIP as a **private Dataset**, import the matching notebook, attach the
Dataset, enable Internet, select CPU and run cells from the top. The notebook
uses the actual bootstrap `install` API and an isolated runtime, without changing
the kernel's packages. Preflight and smoke must pass before scientific execution.
RAM minimum8GiB; disk reserve derives from remaining outputs/checkpoint/export
bytes plus safety and is measured after installation. Resource failure pauses;
resume the same input/RUN_ID/checkpoint without reducing folds/leads/grids.
Return `weather_ai_phase6b_results.zip` and its checksum JSON for trusted import
and independent review. Bootstrap/metrics/PNG replay evidence stays in that run.

**Next:** Kaggle execution and independent acceptance, then the remaining Phase6
research. New probabilistic skill/runtime/operational readiness remain unavailable.
Historical2020–23 is retrospective, not a new blind test. Six other meteorological
targets remain on the probabilistic roadmap; Phase4B awaits data, Aurora remains
conditional NO-GO, MOSV14 comparison lineage is blocked, and Phase7/8 stay planned.

## Weather AI Phase6A — probabilistic readiness, 23/11/2026

Phase6A audits frozen R1/R2/R3/Phase2C provenance and numerical contracts,
builds chronological probability/quantile **support indices** and rain-event
counts, and locks a small research protocol. It does not generate probability
OOF, train/calibrate models, compute new forecast losses or resume CDS.
The system remains `Weather + RAG + Farm Context -> Decision Engine`;
production MOS V14 and Agricultural RAG are unchanged, with no soil inputs.

```text
configs/weather_ai_phase6a.json              # Fixed chronology/candidates/support/seed/budget
pipelines/weather/probabilistic_readiness.py # Audit, support counts, math contracts, report/render/verify
tests/test_weather_ai_probabilistic_readiness.py # Synthetic CDF/CRPS, chronology, masks, past-only features
reports/weather_ai/phase6a/<run-id>/         # Methods/results/protocol/CSVs/indices/figures/snapshots/manifest
```

Input is the immutable Phase1 canonical dataset plus accepted Phase2–5C
artifacts, including frozen probability/quantile arrays and text weights.
Report outputs include exact input hashes, fold indices, rare-event counts,
calibrator fallback eligibility, metric/thesis matrices and data-only 300 DPI
figures. Existing point OOF is not probability/quantile OOF. Historical
2023/2024/2025–26 are exposed retrospective research periods, not new blind tests.

```powershell
python -X utf8 pipelines/weather/probabilistic_readiness.py build --run-id <new-id>
# Optional report-only refresh before seal; preserves original audit source snapshot.
python -X utf8 pipelines/weather/probabilistic_readiness.py reports --run-id <new-id>
# Inspect figures and save figure_review.csv before sealing.
python -X utf8 pipelines/weather/probabilistic_readiness.py seal --run-id <new-id>
python -X utf8 pipelines/weather/probabilistic_readiness.py verify --run-id <run-id>
python -X utf8 pipelines/weather/probabilistic_readiness.py render --run-id <run-id> --destination .runtime/phase6a_render_check
```

Current research ID is `phase6a_readiness_v4_20261123`. Failed v1/v2/v3 audit builds
are retained with their markers; they stopped on catalog/schema assumptions
before any scientific experiment. Read `results_report.md`
and `readiness_gates.json` for the completed gate rather than inferring skill
from this setup. Next is Phase6B executable preparation with prefix-safe model,
calibration and policy roles; execution requires a sealed notebook/package,
adapter tests and resource preflight. New probabilistic skill and operational
approval remain unavailable. Phase4A.1 stays paused, 4B pending data, Aurora
conditional NO-GO, and Phase7/8 planned. All seven weather targets remain in the
roadmap; this rain-priority protocol does not complete probabilistic outputs
for the other six targets. No previous sealed phase is rewritten.

Verified Phase6A support:45 cached probability/quantile arrays (261,792,000 related
values),24 chronological role cohorts and5,604 outer origins;29/40 proposed
calibrator cells pass label-only support. At10mm/6h, positive valid-day counts
16/14/13/22 make the first three Platt cells and all four isotonic cells ineligible
under the locked guards. This is not a measurement of new calibration skill.
Three data-only figures distinguish overlapping origin-day from valid-day support.

## Weather AI Phase5C — accepted offline transfer results, 23/11/2026

Current run **`phase5c_transfer_v1_20261123_run01`**, handoff **v2**, is officially
**RESULTS_IMPORTED_AND_VERIFIED**: importer exit0, cleanup PASS,874 original
artifacts,213,373,440 prediction values and30,240 saved-weight fixture values.
ZIP2,141,067,076bytes SHA256 `7b5f29a9614654cfd7d2ba8624ae8eae2638edaeebc536076e88626260cdb79d`.
All ten streams retain exact1404/2124 origins, M0/reference/weights/masks unchanged.
Kaggle logs33 tests passed; reproduction reports13CSV/8PNG byte-identical.
Local review reads24 root CSVs, reconciles12,978 saved-table/identity checks and
8,288 CI rows against stored replicates; it does not resample bootstrap or replay
full raw-prediction metrics. All eight figures were viewed at tool resolution,
with layout limits recorded; full print-size certification remains unavailable.

**EXPERIMENTAL:** historical C1 reduces MAE17/28 B2 and12/28 TCN target×group
cells, but RMSE only7/28 and5/28. Short rain MAE improves12.82%/6.20% while RMSE
and underforecast bias worsen; both C1 streams miss all4,069 short>=10mm cases.
Wind10u worsens in every group; correction is not a blanket improvement. Results
are retrospective/selection-exposed, not operational approval or a new blind test.

```text
reports/weather_ai/phase5c/phase5c_transfer_v1_20261123_run01/
  import_receipt.json, experiment_manifest.json # Accepted original payload/receipt; originals immutable
  predictions/, frozen_weights/, shift/, bootstrap/, sources/, runtime/, figures/
  *.csv, methods_report.md, results_report.md   # Raw evidence, same-cohort metrics/CI/8PNG and protocol
reports/weather_ai/phase5c_reviews/phase5c_transfer_v1_20261123_run01/
  sources/review_results.py                    # Trusted saved-table/stored-replicate reconciliation, derived CSVs, seal/verify
  methods_report.md, results_interpretation.md # Actual review scope, effects, tradeoffs, stability, failures and limitations
  phase5c_conclusion.md, roadmap.csv           # Offline acceptance and full roadmap, no operational approval
  technical_review.json, validation_checks.csv # Local evidence; distinct from original Kaggle tests
  *.csv, figures/README.md                     # Derived comparisons and pointers to immutable original PNGs
```

Read [the interpretation](reports/weather_ai/phase5c_reviews/phase5c_transfer_v1_20261123_run01/results_interpretation.md)
and [official receipt](reports/weather_ai/phase5c/phase5c_transfer_v1_20261123_run01/import_receipt.json).
Verify the completed review with:

```powershell
python reports/weather_ai/phase5c_reviews/phase5c_transfer_v1_20261123_run01/sources/review_results.py --verify
```

**GO** completed offline Phase5C transfer evaluation, preserving every frozen arm
and non-improvement. **Next: Phase6 preparation only** for chronological rain
occurrence/probability, amount/quantile calibration and valid probabilistic metrics;
full training/evaluation requires a new locked protocol/ID/budget. No automatic
correction refit or cell-wise selection from the viewed test. **NO-GO** deployment,
heavy-rain warnings, blanket15-day skill or replacing MOSV14/RAG. Actual available_at,
prospective/independent station evidence and full-distribution CRPS unavailable.
CDS pilot stays PAUSED,4B pending data,4C conditional NO-GO; Phase7/8 planned.
No soil. Weather + RAG + Farm Context → Decision Engine remains the system flow.

## Weather AI Phase5C — historical Kaggle handoff, 23/11/2026

Current stage: **Phase5C preparation**, not a completed transfer experiment.
Use only **handoff v2** with its matching notebook. The first engineering handoff
is superseded after adding archive metadata bounds before untrusted JSON parsing;
its original files remain intact with a separate withdrawal notice. Read the actual
[handoff report](reports/weather_ai/phase5c_preparation/phase5c_handoff_v2_20261123/handoff.md)
and sealed gates before running; these counts are not Kaggle smoke/results.
The final v2 ZIP is **660,682,450 bytes**, SHA256 prefix `da347019e146b16d`;
135 payload files/cache identities verify. **33 Phase5C tests +14 readiness
regressions =47 passed** locally. Result/checkpoint export stores NPY verbatim so
uniform valid masks pass strict ZIP-bomb checks without weakening those checks.
The new handoff binds final target-specific **B2_selected** heads/scalers and
the three-seed **TCN_ensemble** to frozen Phase5B **M3_l1** correction. C0/C1/C2/C3
for each base plus DailyPersistence/Climatology retain ten streams on the exact
1404/2124 origin cohorts, 60 leads, seven targets and 18 grid points. The read-only
237-feature adapter is numerically checked against the frozen Phase5B contract.
No local full inference, model fitting, evaluation, bootstrap or scientific PNG
rendering is authorized by this preparation. No transfer gains are assumed.

```text
kaggle/weather_ai/phase5c/
  pipeline.py                    # Immutable allowlist packaging, staged Kaggle execution/checkpoint/export, trusted local importer
  config.json                    # Frozen candidates/roles/seed/CI/shift/latency/resource/guard protocol
  requirements_kaggle.txt         # Pinned isolated binary worker; no Torch/CUDA required for cache transfer
  weather_ai_phase5c.ipynb        # Generated hash-bound notebook, one config cell and ordered stages
  README_KAGGLE.md                # Upload/run/resume/download/import instructions
training/weather_ai_transfer/
  experiment.py                  # Read-only FinalTransferView, independent 237-feature adapter, frozen residual inference/projections
  evaluation.py                  # Kaggle-only same-cohort metrics, calendar-block identities/CI, shift, CSV/300DPI PNG/reports
tests/test_weather_ai_phase5c.py  # Small synthetic adapter/security/math/resume/launcher tests; no scientific training
.runtime/weather_ai_kaggle/phase5c_upload_v2_20261123/
  weather_ai_phase5c_input.zip    # Private Kaggle input only; no raw GRIB, credentials or whole OOF archive
  input_checksum.json, payload/  # Actual bytes/SHA256, sealed metadata/caches/selected weights/code
reports/weather_ai/phase5c_preparation/phase5c_handoff_v2_20261123/
  methods_report.md, results_report.md, gates.json, experiment_manifest.json
  source_inventory.csv, resource_budget.json, environment.json, sources/, roadmap.csv
reports/weather_ai/phase5c/<RUN_ID>/ # Future trusted returned-result import, not created by preparation
```

Run preparation once using `python kaggle/weather_ai/phase5c/pipeline.py prepare`,
then `python -m pytest -q tests/test_weather_ai_phase5c.py`, `verify` and
`seal --test-log <PASS_LOG>` through the same CLI. Existing sealed handoffs must
not be overwritten. [Kaggle instructions](kaggle/weather_ai/phase5c/README_KAGGLE.md)
describe the private input upload, notebook import and **CPU + Internet ON**.
Run preflight → smoke → predict → metrics → bootstrap → shift → report → package.
The two fixed 2024 origins and genuine historical Phase5B inference fixture must
pass unchanged tolerance before full Kaggle execution. Resume with identical
input/RUN_ID; completed stages verify/skip and export remains immutable.

Download `weather_ai_phase5c_results.zip` plus its checksum JSON. Trusted importer:
`python kaggle/weather_ai/phase5c/pipeline.py import --archive <ZIP> --sidecar <JSON>`
is dry-run; add `--official` only for actual acceptance. It checks sealed local
source/config, safe extraction, exact identity/reference/M0, masks/projections,
small saved-weight fixtures, saved-table arithmetic, bootstrap identities and
PNG/source provenance; it does not execute downloaded Python/pickle or replay
the full scientific evaluation locally. Scientific/visual review follows import.

**Gates:** only Gate A may become PREPARED_FOR_KAGGLE after actual package/hash/
tests pass. Gate B requires real Kaggle smoke; Gate C requires returned-result
import; Gate D requires actual transfer evidence. 2024 is selection-exposed and
historical 2025–26 was viewed: scores stay exploratory/retrospective. Operational
NO-GO; actual available_at, prospective holdout and independent observations are
unavailable. Phase6 preparation GO, full experiments not GO; Phase7/8 planned.
Phase4A.1 CDS stays PAUSED,4B pending data,4C conditional NO-GO. MOSV14 lineage
comparison remains blocked. Production MOSV14 and Agricultural RAG are unchanged,
no soil. Weather + RAG + Farm Context → Decision Engine remains the system flow.

## Weather AI Phase5C / Phase6 — historical post-Phase5B readiness, 23/11/2026

Current stage: **readiness and protocol lock**, not a transfer or Phase6 forecasting
experiment. The audit verifies10 final checkpoints,104 OOF checkpoints/scalers,
94 correction files,237-feature compatibility and45 frozen probability/quantile
arrays. Final validation/test support is1404/2124 origins on the same18-grid,
60-lead,7-target contract. Source hashes, exact canonical references, role purges
and Phase2B→2C lineage are recorded; no fit, retune, new correction prediction,
full forecast evaluation, bootstrap or scientific PNG rendering ran locally.

**Gates:** Phase5C protocol/schema conditional GO; execution **BLOCKED pending a
new sealed Kaggle adapter/notebook/input/importer and smoke check**. Phase6
preparation GO; full Phase6 training/evaluation NO-GO for the current handoff.
No accepted probabilistic OOF2020–23 or full predictive CDF exists in this audit.
Those gaps block output-stacking and full-distribution CRPS respectively; direct
state-to-probability/quantile models can use canonical labels under a new locked
purged training/calibration protocol.
2024 was used for model/calibration selection and old test years were reviewed:
transfer scoring will be exploratory. Operational use remains NO-GO.

```text
pipelines/weather/transfer_readiness.py       # Read-only artifact/QC/schema audit, lineage supplement, planning tables, seal/verify
tests/test_weather_ai_transfer_readiness.py  # Small chronology/unit/grid/future-mutation/array-contract fixtures
reports/weather_ai/phase5c_readiness/post5b_transfer_phase6_readiness_v1_20261123/
  methods_report.md, results_report.md        # Actual audit scope/results and explicit gates
  final_transfer_protocol.md                 # Frozen candidates, exact cohorts, no-refit transfer evaluation
  probabilistic_protocol.md                  # Occurrence/amount/quantile/CDF, metrics and utility/safety gates
  kaggle_handoff_requirements.md             # Draft notebook/importer requirements; no runnable ZIP claimed
  *.csv, sources/, experiment_manifest.json  # Compatibility/lineage/risks/budgets/thesis mapping, code/config/tests/hashes
```

Read [the readiness results](reports/weather_ai/phase5c_readiness/post5b_transfer_phase6_readiness_v1_20261123/results_report.md)
and [handoff](reports/weather_ai/phase5c_readiness/post5b_transfer_phase6_readiness_v1_20261123/handoff.md).
Verify completed evidence with `python pipelines/weather/transfer_readiness.py verify`.
For a new read-only audit use `build --run-id <NEW_ID>`, then `supplement`, authored
reporting plan/`plans`, test logs/reports and `seal`; existing IDs are immutable.
No new notebook should be imported to Kaggle from this readiness phase yet.

Next: prepare the separately versioned Phase5C cached-transfer handoff, while
designing Phase6 chronological probabilistic data/contracts. Full roadmap is kept
in the readiness report. Production MOSV14 and Agricultural RAG remain unchanged,
CDS stays paused, no soil inputs. Weather + RAG + Farm Context → Decision Engine.

## Weather AI Phase5B — accepted offline results, 23/11/2026

Accepted run **`phase5b_correction_v2_20261123_run01`** is
**RESULTS_IMPORTED_AND_VERIFIED**, official importer exit0 and cleanup PASS.
Sealed input v2 and launcher fix2 are retained. The accepted package contains
28 correction fits, raw predictions/reference/cohort identities, selection lock,
26 root CSVs, bootstrap replicates and 13 PNG figures. Trusted local checks cover
1,016,789,760 prediction values and181,440 fixture values; review adds140
saved-table arithmetic checks. Kaggle logs49 tests passed; no local retraining or
full scientific metric/bootstrap replay was performed.

Both bases selected M4_M3_l1 on2022. On retrospective2023, correction reduces
MAE17/28 B2 and14/28 TCN target×lead-group cells, but RMSE only8/28 and3/28.
Rain MAE improves while RMSE and underforecast bias worsen; neither selected
correction detects≥5/≥10mm/6h. TCN's dimensionless aggregate audit MAE score is
worse than its M0. These are exploratory results, not operational approval.

```text
reports/weather_ai/phase5b/phase5b_correction_v2_20261123_run01/
  import_receipt.json, experiment_manifest.json # Official acceptance and original payload hashes
  predictions/, models/, sampling/, bootstrap/  # Frozen outputs and reconstruction evidence
  *.csv, figures/, sources/                     # Actual metrics,13PNG,source/config snapshots
reports/weather_ai/phase5b_reviews/phase5b_correction_v2_20261123_run01/
  methods_report.md, results_interpretation.md  # Review scope, actual findings, failures and limits
  phase5b_conclusion.md, roadmap.csv            # GO/NO-GO and full roadmap
  sources/review_results.py                     # Saved-CSV reconciliation/derived tables/manifest verification
  *.csv, technical_review.json                 # Review evidence; original figures reused by hash/path
```

Read [the result interpretation](reports/weather_ai/phase5b_reviews/phase5b_correction_v2_20261123_run01/results_interpretation.md)
and [official receipt](reports/weather_ai/phase5b/phase5b_correction_v2_20261123_run01/import_receipt.json).
To verify the completed review:

```powershell
python reports/weather_ai/phase5b_reviews/phase5b_correction_v2_20261123_run01/sources/review_results.py --verify
```

Next **PROPOSED**: lock a separate transfer diagnostic from OOF replicas to frozen
final B2/TCN before using these corrections; study per-variable/lead selection with
M0 fallback using development/validation only. Phase6 probabilistic research,
Phase7 full benchmark and Phase8 initial-state/MLOps remain PLANNED. Phase4A.1
CDS remains PAUSED,4B pending data,4C conditionalNO-GO; MOSV14 benchmark lineage
still BLOCKED. Weather + RAG + Farm Context → Decision Engine remains the system
flow. No production MOSV14/RAG changes, no soil or downloads.

## Weather AI Phase5B — historical Kaggle preparation and launcher fixes

Launcher **fix2** also supplies NumPy as `np` via `runpy.run_module(init_globals=...)`:
the sealed v2 `fixtures()` function lacks a module-level NumPy import. Its import
inside `worker()` is local to that function. The external notebook fixes the runtime
namespace without rewriting sealed worker/config/input bytes, losing model state or
refitting committed heads. It records `launcher_compatibility.json` in the unsealed
run for export provenance. Keep Dataset v2, workspace and RUN_ID; use the updated
notebook/environment worker definition, rerun `project_audit`, then report/package.
Do not restart the Kaggle session just to apply this launcher fix. The tests
reproduce the missing-name failure and run actual trusted fixture serialization on
tiny synthetic arrays, including saved values, repeated calls and Windows handles.

Bootstrap fix: the active external notebook now calls the shipped
`bootstrap.install(INPUT_PATH, WORKSPACE, verify=False)`. The previous launcher
called nonexistent `materialize_input`. **Keep the existing v2 Dataset/ZIP**;
reimport `kaggle/weather_ai/phase5b/weather_ai_phase5b.ipynb` or replace that one
call in the Stage0 environment cell and rerun the cell. No new RUN_ID is needed.
`kaggle/weather_ai/phase5b/notebook.py` is the active notebook builder; it patches
the immutable v2 notebook snapshot and validates all calls against the actual
bootstrap API. The historical `pipeline.py notebook` generator is retained with
the sealed v2 worker for result-import compatibility; do not use it to regenerate
the active launcher. New `tests/test_weather_ai_phase5b_notebook.py` checks real
bootstrap ZIP/folder install/resume/tamper handling and the environment cell with
installation/worker execution stubbed. No scientific fitting occurs in these tests.

The historical preparation stage was **PREPARED_FOR_KAGGLE**, handoff **v2**, experiment
`phase5b_correction_v2_20261123`. Artifact receipts in
`reports/weather_ai/phase5b_preparation/phase5b_correction_v2_20261123/` determine
preparation completion. No correction fitting, full evaluation/bootstrap or
scientific rendering runs locally. Weather + RAG + Farm Context → Decision Engine
remains unchanged; production MOSV14/RAG are preserved, CDS stays paused, no soil.

Accepted OOF:20streams/211,831,200rows/5,604origins. Only B2 and TCN_mean feed
correction; three seed streams do not inflate observations. Fit2020–21=2,804origins;
selection2022=1,400; locked retrospective2023=1,400. M2 keeps Phase5A v4
groups/support/shrinkage/fallback. Kaggle executes M0/M1mean/M1median/M2,
both predeclared M3 objectives (28heads,≤4,480rounds), separate M4 projections,
DailyPersistence and prefix-fit Climatology on the same cohort. Rain Pareto guard
and scaled-MAE selection are locked before audit; no2023 retuning.

```text
kaggle/weather_ai/phase5b/
  pipeline.py                  # Input audit/package, notebook, stage/checkpoint/export and trusted importer
  notebook.py                  # Active external launcher builder, compatible with unchanged sealed v2 input
  config.json, PROTOCOL.md     # Locked roles/features/candidates/seeds/budgets/selection/metrics/gates
  README_KAGGLE.md             # One Dataset + matching notebook, Run All, resume/import instructions
  requirements_kaggle.txt      # Isolated pinned CPU binary runtime; no Torch/CUDA install
  weather_ai_phase5b.ipynb     # Stage0–5 then export; active launcher generated by notebook.py
training/weather_ai_correction/
  experiment.py               # Past-only features, M1/M2 statistics, M3 fit/inference, projection/NPY/receipts
  evaluation.py               # Selectionlock, metrics/ablations, paired blocks, scientific PNG/replay/report
tests/test_weather_ai_phase5b.py # Small software fixtures only; guards forbid local correction fitting
tests/test_weather_ai_phase5b_notebook.py # Bootstrap API binding and actual synthetic ZIP/folder I/O
```

Input ZIP: `.runtime/weather_ai_kaggle/phase5b_upload_v2_20261123/weather_ai_phase5b_input.zip`.
Upload that one ZIP as a Kaggle Dataset, import the Phase5B notebook above, Add
Input, choose CPU and Internet On, Run All. Use only **Phase5B v2** notebook/input.
No need to upload the repository or Phase5A.1 ZIP. Streamed NPY mmap inputs avoid
copying211MrowParquet; reference remains exact float64, forecasts float32. Resource
gate uses measured package sizes and worst-case output/export reserve;8GiB available
RAM,4CPUthreads,6h/session. Actual returned results are documented in the acceptance
section above; a true instantaneous hardware peak remains NOT_AVAILABLE.

```powershell
python kaggle/weather_ai/phase5b/notebook.py
python -m pytest tests/test_weather_ai_phase5b.py -q -p no:cacheprovider
python kaggle/weather_ai/phase5b/pipeline.py prepare
python kaggle/weather_ai/phase5b/pipeline.py verify-input
python kaggle/weather_ai/phase5b/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5b_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5b_results_checksum.json --dry-run
```

Preparation refuses overwrite. A completed input package is immutable; do not
regenerate it after source changes. On Kaggle download results ZIP + checksum;
local official import repeats the command without `--dry-run`. Imported runs go
to `reports/weather_ai/phase5b/<RUN_ID>/`. Partial checkpoint is not completed result.
Sealed stage reruns verify/skip; no new RUN_ID needed just to retry export.

The preparation gate was **GO conditional Kaggle execution** after package/tests
and runtime preflight/smoke PASS. Correction gains have since been measured in the
accepted offline run; final-model transfer and prospective skill remain unavailable.
RAW correction lineage unavailable; MOSV14 generation receipt BLOCKED. Final
R1/Phase2C and quantile streams lack matching chronological OOF support, so their
Brier/CRPS/quantile comparisons are NOT_AVAILABLE here. **NO-GO operational**.
That experiment has now been accepted and interpreted above. The historical full
roadmap is saved in the preparation report; Phases6/7/8
remain PLANNED,4A.1 paused,4B pending data,4C conditionalNO-GO.

## Weather AI Phase5A.2 — OOF acceptance, 23/11/2026

Current stage: trusted import and residual-support audit of Kaggle
`phase5a1_oof_v1_20261122_run01`. Weather + RAG + Farm Context → Decision Engine
remains the system flow. No correction fitting, retraining, weather downloads,
local scientific rendering/bootstrap, production/RAG changes or CDS resume.

New source responsibility: `pipelines/weather/oof_acceptance.py` owns lossless
integer schema validation, explicit Parquet reader lifetime, pinned legacy/current
validator compatibility and Phase5A.2 chronology/scaler/selection/support reports.
`tests/test_weather_ai_oof_acceptance.py` covers integer widths/sign/overflow/null/
precision, real reader cleanup, receipt commit ordering and meta-label purging.
The existing `kaggle/weather_ai/phase5a1/pipeline.py` remains the official importer;
`training/weather_ai_oof/experiment.py` retains strict comparisons with canonical
integer-width normalization and smaller string-allocation buffers. Fitting,
feature, checkpoint-selection and fixture-tolerance code is unchanged. Registry
`kaggle/weather_ai/phase5a1/import_compatibility_v1.json` pins old handoff v2 and
current validator hashes and rejects AST changes outside the reviewed functions.
No new Kaggle handoff or training run is needed for these importer fixes.

Input: `C:/Users/user/Downloads/weather_ai_phase5a1_results.zip` and checksum.
Official imported payload: `reports/weather_ai/phase5a1/<RUN_ID>/`, original
manifest/forecast bytes preserved, receipt only after cleanup PASS.
The acceptance bundle also saves `sources/extended_validation.py`, an independent
data checker for the actual sealed input folder, every required canonical window,
RAW footer availability and the prospective Phase5B feature/support contracts.
It does not fit corrections or count footer availability as RAW training eligibility.
Acceptance tree: `reports/weather_ai/phase5a2/<ACCEPTANCE_ID>/` contains methods/
results/acceptance reports, receipt, integrity/experiment manifests, lineage,
chronology, scaler/selection/feature evidence, coverage/residual/M2 support CSV,
physical QC, limitations, Phase5B gate, complete roadmap, original PNG/source
tables and source/config/environment/test snapshots.

```powershell
python -m pytest tests/test_weather_ai_oof_acceptance.py tests/test_weather_ai_phase5a1.py -q
python pipelines/weather/oof_acceptance.py accept --archive C:/Users/user/Downloads/weather_ai_phase5a1_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5a1_results_checksum.json
python pipelines/weather/oof_acceptance.py verify
```

Acceptance is **COMPLETED / GO_RESEARCH_OOF_ACCEPTED**, backed by
`reports/weather_ai/phase5a2/phase5a2_acceptance_v1_20261123/acceptance_receipt.json`
and the separate Phase5B gate. Official import/cleanup exited0;20partitions,
211,831,200rows,1,760strict batches and120,960fixture values passed. Local
regression tests:76passed. Phase5B is **GO_KAGGLE_CORRECTION_PREPARATION_ONLY**;
no correction model was fitted and there is no operational approval.
Frozen-final correction transfer remains a major unproven
limitation,2023 evaluation retrospective. MOSV14 generation lineage stays blocked;
Phase4A.1CDS stays PAUSED_WAITING_FOR_CDS; no soil inputs.

## Weather AI Phase5A.1 — post-run review, 23/11/2026

Historical review below predates the completed Phase5A.2 acceptance above.
Its original pending-import and cleanup-failure records remain preserved.

Current flow remains **Weather + RAG + Farm Context → Decision Engine**.
The independent Weather AI research branch has received Kaggle run
`phase5a1_oof_v1_20261122_run01`: checksum/size match, completion reports
5,604 chronological outer origins. This supersedes the preparation-only status
for execution; frozen handoff v2 files retain their historical PREPARED labels.
No correction model has been fitted and no production/RAG/CDS state is changed.

Review tree and source responsibility:

```text
reports/weather_ai/phase5a1_reviews/phase5a1_oof_v1_20261122_run01/
  methods_report.md             # Read-only review, metric and compatibility scope
  results_interpretation.md     # Actual results, limitations, direction and gates
  sources/review_results.py     # Locked-CSV aggregation and optional trusted structural checks
  reading/                     # Original root CSV/reports/config/environment snapshots
  figures/                     # Unmodified original Kaggle PNG; no local render
  *_comparison.csv, bias_by_fold.csv, ci_summary.csv, stability_summary.csv
  validation_checks.csv, figure_review.csv, source_inventory.json
  technical_review.json, environment.json, experiment_manifest.json
```

Input ZIP and checksum are in `C:/Users/user/Downloads/weather_ai_phase5a1_results*`.
Run the current read-only stage from repository root:

```powershell
python reports/weather_ai/phase5a1_reviews/phase5a1_oof_v1_20261122_run01/sources/review_results.py --archive C:/Users/user/Downloads/weather_ai_phase5a1_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5a1_results_checksum.json
```

`--technical` runs safe extraction, trusted local checks and small saved-weight
fixtures, without full skill recomputation or training. Original Windows importer
dry-run rejected expected int32 vs Kaggle int64 `lead_hours`; review explicitly
normalizes only expected integer width in memory and retains all strict value,
hash, provenance and actual-schema checks. This is a separate review result, not
an official import receipt or Phase5A.2 acceptance. `--seal` locks review outputs.
All20partitions/211,831,200rows and120,960fixture values passed the review checks;
the wrapper then failed Windows temporary cleanup because a schema reader was
open. Current review source closes it explicitly; `--cleanup-smoke` verifies
that engineering fix separately. Original failure logs and launch-function
snapshot are retained; the full check was not rerun just to test cleanup.

Measured OOF TCN MAE gains vs B2: 61/112 fold×target×lead-group cells, with
29 nominal CIs favorable at both block lengths. Pooled tp MAE improves17.03%,
but both learned models miss all ≥10mm/6h cases; pooled 2t/SSR MAE is worse.
Next: Phase5A.2 compatibility/import/residual-support acceptance, then a separate
gate for Phase5B mean/median offsets → conditional shrinkage → ML residual.
Phase5B training is still NO-GO pending acceptance, as are operational promotion
and heavy-rain warnings. Phase4A.1 stays PAUSED_WAITING_FOR_CDS;4B pending data;
Phase6/7/8 planned. Weather MOSV14 and Agricultural RAG remain unchanged; no soil.

## RAG runtime and frozen research benchmarks

Published PostgreSQL knowledge and the existing V2 reader remain active.
The canonical store and replacement retrieval adapters are unpublished research
with the release gate closed; their current flow and commands are above.

The protected benchmark at reports/rag_benchmark/dataset contains 300 queries
in 60 family-wise groups: development60,validation60,test180. The current
audit found no family/exact-text split leakage; semantic leakage review still
requires human work. All three qrels sets are unannotated. Nonempty retrieval
and provider/judge outputs do not create human relevance labels.

Older frozen technical/source runs under .runtime/rag_research and their
reports remain reproducibility assets. Their records are not additional
independent studies or a second active canonical corpus. Superseded acquisition
exports are held in the single verified canonical research archive.

Gemini wording remains downstream of the existing server decision and claim
validator. Groq/Judge is an offline evaluation component for a later approved
phase; the canonical/retrieval task makes no provider calls and requests no
provider credentials. Current backend, benchmark and evaluation source-file
responsibilities remain listed under Active source files below.

## Weather AI Phase 2 — Kaggle-first Weather AI

Trạng thái Phase 2: **RESULTS_IMPORTED_AND_VERIFIED / RESEARCH_CANDIDATE_READY**, experiment `phase2_kaggle_v2_20261122`, nghiệm thu ngày **22/11/2026 Asia/Saigon**. ZIP SHA256 `56d06b5b0552bef7dd8c298648fdb35a8d0426d23a8c987d7b42288437a88799`. Đã import chính thức 625 original artifacts, kiểm 39 metric tables, 56 trials, 21 PNG và saved-weight fixture 7.560 values (max difference 0). Full metric/figure reproduction và 43 tests là evidence Kaggle đã lưu; local không retrain hoặc chạy lại full evaluation. Luồng: **local preparation → Kaggle training/evaluation/reporting → tải ZIP → local import/verification → research inference**. Luồng sản phẩm vẫn là `Weather + RAG + Farm Context → Decision Engine`.

Tuân thủ `docs/weather/WEATHER_AI_RESEARCH_REPORTING.md`. Dataset final ERA5 là retrospective perfect-initial-condition; `available_at` thực NOT_AVAILABLE. Không tự gắn nhãn operational hoặc forecast có skill 15 ngày.


[Kaggle notebook, dataset, modules, checkpoint/import guide](kaggle/weather_ai/phase2/README_KAGGLE.md).

```text
kaggle/weather_ai/phase2/
  prepare_kaggle_dataset.py, verify_kaggle_dataset.py, import_kaggle_results.py
  pipeline.py, inference.py, weather_ai_phase2.ipynb
  worker.py     # Kaggle venv subprocess: verification/train/evaluate/package, isolates notebook dependencies
  notebook.py   # Regenerate notebook JSON without running scientific experiments
  requirements_kaggle.txt, README_KAGGLE.md, dataset_upload_manifest.json
training/weather_ai_baseline/experiment.py  # Kaggle-only baseline/features/trials/selection/checkpoints
training/weather_ai_baseline/evaluation.py  # Kaggle-only metrics/bootstrap/figures/reports
tests/test_weather_ai_kaggle.py            # Local lightweight packaging/security/contract tests
.runtime/weather_ai_kaggle/phase2_upload_v5_20261122/  # Upload ZIP and verified payload
reports/weather_ai/phase2/<experiment_id>/ # Imported immutable research evidence and receipt
artifacts/weather/research/weather_ai/phase2/<experiment_id>/ # Research weights only
```

Kaggle Python3.13 dùng gói upload **v5**, NumPy2.2.6/Pandas2.2.3 trong venv riêng; Python3.10–3.12 giữ profile1.26.4/2.1.4. Notebook cài **binary wheels only**, kiểm dependencies bằng interpreter sạch rồi gọi worker; không hạ phiên bản NumPy/Pandas trong kernel Kaggle. `worker_environment()` ép **MPLBACKEND=Agg trước import probe và mọi worker**, khai báo `wrapt==1.17.3` mà sitecustomize Kaggle yêu cầu. Session v4 bị lỗi inline backend/wrapt có cell sửa environment ngay trong README_KAGGLE, không cần upload lại để tiếp tục. Lần Run All mới dùng đúng pair Notebook/ZIP v5. Local vẫn chỉ packaging/tests nhẹ; training/evaluation/rendering giữ Kaggle-only.

```powershell
python kaggle/weather_ai/phase2/prepare_kaggle_dataset.py
python kaggle/weather_ai/phase2/verify_kaggle_dataset.py .runtime/weather_ai_kaggle/phase2_upload_v5_20261122/payload
python -m pytest tests/test_weather_ai_kaggle.py -q
python kaggle/weather_ai/phase2/import_kaggle_results.py "C:\Users\user\Downloads\weather_ai_phase2_results.zip" --dry-run
python kaggle/weather_ai/phase2/import_kaggle_results.py "C:\Users\user\Downloads\weather_ai_phase2_results.zip"
```

Lifecycle: `PREPARED_FOR_KAGGLE` → `KAGGLE_EXPERIMENT_RUNNING` → `KAGGLE_EXPERIMENT_COMPLETED` → `RESULTS_IMPORTED_AND_VERIFIED` → `RESEARCH_CANDIDATE_READY`. `OPERATIONAL_RELEASE_APPROVED` là gate riêng, scripts không cấp. **GO baseline offline; NO-GO operational/blanket 15-day skill**. Release/config production được kiểm hash giữ nguyên khi import.

Local attempts trước chỉ đạo Kaggle-first được giữ riêng với marker SUPERSEDED, không đưa vào package, không tiếp tục full evaluation và không dùng thay Kaggle results. **EXPERIMENTAL:** B2 giảm MAE so climatology ở20/28 target×lead groups nhưng mưa ≥10mm/6h ở lead6–24h chỉ1 hit/4.069 positive cases; SSR có129.719/2.293.920 negative outputs. Chưa có so ECMWF RAW/MOS V14 trong run này; không tuyên bố model mới vượt production. [Báo cáo Phase 2](reports/weather_ai/phase2/phase2_kaggle_v2_20261122/results_report.md), [import receipt](reports/weather_ai/phase2/phase2_kaggle_v2_20261122/import_receipt.json), [acceptance](reports/weather_ai/baselines/phase2_kaggle_v2_20261122/acceptance.json).

### Phase 2B — rainfall occurrence, conditional amount và SSR validity

Trạng thái **RESULTS_IMPORTED_AND_VERIFIED**, experiment `phase2b_kaggle_v1_20261122`, ngày22/11/2026 Asia/Saigon. ZIP SHA256 `bbe5ac7def5ac8ad80ffbccceaff14987e32774f32a7135d239a397f4409bee2`;252 original artifacts,22 successful trials,14 PNG; local saved-weight fixture11.880 values PASS (max difference1.1920928955078125e-07). Kaggle ghi21 tests pass/1 skip và metric/14figure reproduction byte-identical; local không retrain/full evaluate/bootstrap/render lại. [Import receipt](reports/weather_ai/phase2b/phase2b_kaggle_v1_20261122/import_receipt.json), [kết quả và hạn chế](reports/weather_ai/phase2b_reviews/phase2b_kaggle_v1_20261122/results_interpretation.md), [Protocol](kaggle/weather_ai/phase2b/PROTOCOL.md), [hướng dẫn Kaggle](kaggle/weather_ai/phase2b/README_KAGGLE.md). [Frozen baseline registry](reports/weather_ai/baselines/phase2_kaggle_v2_20261122/baseline_registry.json) giữ nguyên cho nghiên cứu sau.

```text
kaggle/weather_ai/phase2b/
  pipeline.py                   # Acceptance/freeze; prepare/verify; notebook generator; Kaggle worker/checkpoint; safe result import
  config.json, PROTOCOL.md       # 22 fits, loss/seed/budget, validation roles, calibration/cutoff, statistical contract
  weather_ai_phase2b.ipynb       # Kaggle entry point; isolated venv/Agg; no stored execution claims
  README_KAGGLE.md              # Private Dataset upload, CPU/Internet, Run All, save/download/import
training/weather_ai_phase2b/experiment.py  # Rain threshold heads, gamma conditional amount, quantiles, SSR sqrt/Tweedie, trusted inference adapter
training/weather_ai_phase2b/evaluation.py  # Kaggle-only metrics/ablation/block CI/12 PNG families/reproduction/export
tests/test_weather_ai_phase2b.py          # Lightweight synthetic contract/security tests; no local fit/evaluation
reports/weather_ai/baselines/<phase2_id>/ # Immutable registry and acceptance evidence
reports/weather_ai/phase2b_preparation/<id>/ # Local preparation evidence, environment/source/package pins and test logs
.runtime/weather_ai_kaggle/phase2b_upload_v1_20261122/ # Verified ZIP + payload + checksum, contains full frozen Phase2 and canonical Phase1
reports/weather_ai/phase2b/<id>/         # Imported immutable Kaggle evidence and receipt
artifacts/weather/research/weather_ai/phase2b/<id>/ # Verified research weights; never production
reports/weather_ai/phase2b_reviews/<id>/ # CSV-only post-run review; sources/review_results.py rebuilds derived comparison tables, not forecasts
```

Local chỉ chuẩn bị/kiểm checksum/unit tests và saved-weight fixture sau download. Tuning origins Jan16–Mar31/2024; calibration Apr16–Jun30; decision Jul16–Dec31, purge360h giữa roles. Không weighting/oversampling; occurrence probabilities khác lượng mưa. Test Phase2 đã xem là exploratory. Upper-air causal effect, full-distribution CRPS và prospective skill NOT_AVAILABLE. STR không chịu SSR constraint.

```powershell
python kaggle/weather_ai/phase2b/pipeline.py notebook
python -m pytest tests/test_weather_ai_phase2b.py tests/test_weather_ai_kaggle.py -q
python kaggle/weather_ai/phase2b/pipeline.py verify-input .runtime/weather_ai_kaggle/phase2b_upload_v1_20261122/payload
# Upload prepared ZIP as private Kaggle Dataset, import notebook, CPU / Internet On, Run All.
python kaggle/weather_ai/phase2b/pipeline.py import "<downloaded-phase2b-results.zip>" --dry-run
python kaggle/weather_ai/phase2b/pipeline.py import "<downloaded-phase2b-results.zip>"
```

**EXPERIMENTAL:** R2 giảm MAE mưa4/4 lead groups nhưng RMSE tăng4/4; R1 chỉ tăng CSI so R0 ở4/16 threshold×group cells (đều0.1mm/6h). Cumulative-max decision rule đã khóa đẩy validation optima [.5,.3,.2,.1] thành [.5,.5,.5,.5], có thể góp phần làm rare-event detector quá bảo thủ; chưa chạy ablation để kết luận nhân quả. Không sửa cutoffs/test predictions của run này. S1/S2/S3 có0 SSR âm, nhưng S2 kém MAE cả4 groups; không chọn model chỉ bằng support validity. Một số PNG metadata title bị cắt mép, cần report-render version mới trước đưa vào khóa luận; original figures giữ nguyên.

Bước tiếp theo **PROPOSED:** protocol/ID mới cho decision-policy ablation và calibration, chỉ chọn bằng train/validation; TCN offline có điều kiện sau khi khóa benchmark. **GO nghiệm thu kỹ thuật Phase2B; NO-GO promote/cảnh báo mưa lớn/blanket15day skill**. Prospective, multi-seed, upper-air causal ablation và so ECMWF RAW/MOS V14 vẫn NOT_AVAILABLE. Review CSV tái tạo bằng:

```powershell
python reports/weather_ai/phase2b_reviews/phase2b_kaggle_v1_20261122/sources/review_results.py --output .runtime/weather_ai_kaggle/phase2b_review_rebuild_NEW_ID
```


## Weather AI Phase 2C — Decision Policy & Probability Calibration

**RESULTS_IMPORTED_AND_VERIFIED**, experiment `phase2c_kaggle_v1_20261122`,
nghiệm thu ngày22/11/2026 Asia/Saigon. ZIP600.361.827bytes, SHA256
`dd9d8a0f4d6e3969128fca67775008caf1fdcc4bd988c9743a62ae485b97545e`,
277 original artifacts, 12 PNG mới và 14 Phase2B layout-v2 PNG. Local fixture
69.120 calibration/policy values và 4.320 saved-weight values PASS (max difference0).
[Import receipt](reports/weather_ai/phase2c/phase2c_kaggle_v1_20261122/import_receipt.json),
[diễn giải kết quả](reports/weather_ai/phase2c_reviews/phase2c_kaggle_v1_20261122/results_interpretation.md),
[kết luận/roadmap](reports/weather_ai/phase2c_reviews/phase2c_kaggle_v1_20261122/phase2c_conclusion.md).
Phase2/2B đã nghiệm thu được khóa lại bằng SHA256 và cohort registry;
không sửa classifier, predictions, CSV hoặc PNG cũ. Luồng nghiên cứu:
**frozen raw probabilities → calibration-fit validation → method-selection validation
→ policy-selection validation → khóa tham số → historical exploratory test → CSV/CI/PNG
→ trusted local import**. Calibration, policy selection, full evaluation, bootstrap và
render hàng loạt chỉ chạy trên Kaggle. Historical test2025–2026 đã xem; không là blind
holdout. Weather + RAG + Farm Context → Decision Engine và MOS V14 production giữ nguyên.

| File/path | Trách nhiệm |
|---|---|
| `kaggle/weather_ai/phase2c/pipeline.py` | Freeze, input/hash checks, package, notebook, worker/checkpoint, importer fail closed |
| `kaggle/weather_ai/phase2c/config.json`, `PROTOCOL.md`, `ROADMAP.md` | Seed, role/purge/support/budget/policy contract và roadmap đầy đủ |
| `kaggle/weather_ai/phase2c/weather_ai_phase2c.ipynb` | Kaggle Run All, CPU, isolated binary dependencies, Agg/wrapt và logs |
| `training/weather_ai_phase2c/experiment.py` | Sigmoid/isotonic/horizon calibration; validation-only policy selection; saved-weight/policy inference adapter |
| `training/weather_ai_phase2c/evaluation.py` | Ranking, metrics, block CI, ablation, 12 figure families, reproduction, separate Phase2B layout-v2, preparation report |
| `tests/test_weather_ai_phase2c.py` | Lightweight synthetic software/contract/security fixtures; không phải weather experiment |
| `reports/weather_ai/baselines/phase2c_frozen_v1_20261122/` | Hash toàn bộ accepted Phase2/2B, cohorts, old calibration/cutoffs, target/interval |
| `.runtime/weather_ai_kaggle/phase2c_upload_v2_20261122/` | Payload, `weather_ai_phase2c_input.zip`, checksum, input verification |
| `reports/weather_ai/phase2c_preparation/phase2c_kaggle_v1_20261122_handoff_v2/` | Methods/results của preparation, environment/code/config snapshot, tests, actual processing counts; không phải kết quả Kaggle |
| `reports/weather_ai/phase2c/<id>/` | Imported immutable research results, original CSV/PNG/arrays/source và receipt |
| `artifacts/weather/research/weather_ai/phase2c/<id>/` | Imported research calibration/policy/weights; không production |
| `reports/weather_ai/phase2c_reviews/<id>/sources/review_results.py` | Tái tạo CSV-only review, support/tradeoff/stability/figure index/manifest từ imported tables; không full evaluate |
| `reports/weather_ai/phase2c_reviews/<id>/` | Methods, results/interpretation, conclusion, paired/stratified/calibration tables, source hashes và môi trường review |

P0 giữ cumulative-max cũ; P1 có cutoff riêng cho từng event; P2 dùng hypothetical
dimensionless costs; P3 OR-closure từ event cao xuống thấp để quyết định lồng nhau;
P4 chẩn đoán ranking độc lập cutoff. Có đối chứng P1_replay/P0 giữ nguyên xác suất
và tập chọn cutoff cũ để tách tác động rule. Không suy coherence yêu cầu cutoff bằng
nhau. Cùng cohort/unit/interval; support thiếu có fallback và `NOT_AVAILABLE`.

```powershell
python kaggle/weather_ai/phase2c/pipeline.py freeze
python kaggle/weather_ai/phase2c/pipeline.py notebook
python kaggle/weather_ai/phase2c/pipeline.py local-tests
python kaggle/weather_ai/phase2c/pipeline.py prepare .runtime/weather_ai_kaggle/phase2c_upload_v2_20261122
python kaggle/weather_ai/phase2c/pipeline.py verify-input .runtime/weather_ai_kaggle/phase2c_upload_v2_20261122/payload
python kaggle/weather_ai/phase2c/pipeline.py verify-archive .runtime/weather_ai_kaggle/phase2c_upload_v2_20261122
python kaggle/weather_ai/phase2c/pipeline.py preparation-report reports/weather_ai/phase2c_preparation/phase2c_kaggle_v1_20261122_handoff_v2
```

Không ghi đè version đã khóa; code thay đổi cần upload/report version mới. Upload ZIP
vào **private Kaggle Dataset**, import notebook mới, Add Input, CPU/Internet On và
Run All theo [hướng dẫn](kaggle/weather_ai/phase2c/README_KAGGLE.md). Download
`weather_ai_phase2c_results.zip` và `weather_ai_phase2c_results_checksum.json`.
Sau đó dry-run/import bằng code local tin cậy; không chạy code tải về, retrain,
render lại tại local hoặc promote:

```powershell
python kaggle/weather_ai/phase2c/pipeline.py import "<results.zip>" --checksum "<results_checksum.json>" --dry-run
python kaggle/weather_ai/phase2c/pipeline.py import "<results.zip>" --checksum "<results_checksum.json>"
```

Các lệnh prepare/notebook ở trên là tái lập preparation lịch sử; không ghi đè
version cũ hoặc re-import ID đã tồn tại. **VERIFIED từ file Kaggle:** 27 tests
pass/1 skip/17 warnings; 16 metric tables và12 PNG byte-identical reproduction.
Local chỉ hash/schema/fixture và CSV review, không retrain/full evaluate/bootstrap/render.
CSV review tái lập bằng:

```powershell
python reports/weather_ai/phase2c_reviews/phase2c_kaggle_v1_20261122/sources/review_results.py --output .runtime/weather_ai_kaggle/phase2c_review_REBUILD_NEW_ID
```

**EXPERIMENTAL:** P1_replay bỏ cumulative-max trên cùng frozen probabilities,
CSI tăng12/16 groups. ≥10mm/6h short POD0→47,41%, CSI0→0,142741 nhưng FAR83,04%;
không được gọi detection đã đủ vận hành. Validation chọn C8 projected raw, không
chọn fitted sigmoid/isotonic; BSS ngày8–15 âm cả4 events. 26 calibrator fits được
VERIFIED và2 horizon fits NOT_AVAILABLE dùng fallback theo support gate. Không
chọn lại model/policy bằng test. **GO nghiệm thu kỹ thuật Phase2C; GO có điều kiện
chuẩn bị Phase3; NO-GO promote/cảnh báo mưa lớn/blanket15day skill.**

Phase2B layout-v2 giữ CSV/hash và original PNG; đã xem12 hình mới và2/14 hình cũ,
không chứng nhận toàn bộ ảnh sẵn sàng in. Hình09 mới có annotation trùng vị trí;
cần render version riêng để polish. Original conclusion còn roadmap preparation
đã cũ, giữ nguyên và đối chiếu review/receipt hiện tại. Bước tiếp theo **PROPOSED**
là protocol/ID/budget mới cho Surface TCN, với frozen baselines/cohort và prospective
confirmation riêng. Không training Phase3 trong lượt nghiệm thu này.

### Full Weather roadmap

| Phase | Nội dung | Trạng thái |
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

MOS V14 production giữ nguyên. Phase2C hiệu chuẩn rainfall event probabilities
không thay thế nghiên cứu probabilistic đầy đủ của Phase6.

## Weather AI Phase 3 — Multivariate Surface TCN, Kaggle-first

**RESULTS_IMPORTED_AND_VERIFIED**, experiment `phase3_kaggle_v1_20261122`, ngày22/11/2026
Asia/Saigon. Đã nghiệm thu offline từ ZIP thật:1269 original artifacts,12 fits,
18 PNG và saved-weight fixture90720values PASS. Run thực tế dùng sealed handoff
v1 với resource override10GiB có provenance, không phải v3. MOS V14/RAG giữ nguyên.
Luồng: **canonical historical ERA5 → causal own-grid multivariate TCN → direct60step
point forecast → Kaggle evaluation/ablation/3seeds/reports → ZIP+checksum → trusted
local research import**. Sản phẩm vẫn **Weather + RAG + Farm Context → Decision Engine**.
Không TIGGE/ECMWFfuture/MOS/Gold/soil predictors, không local weather training.

| File/path | Trách nhiệm |
|---|---|
| `kaggle/weather_ai/phase3/pipeline.py` | Verify/freeze actual canonical+accepted originals, compactbundle/package/notebook/Kaggleworker/checkpoint, safe result importer |
| `kaggle/weather_ai/phase3/config.json`, `PROTOCOL.md`, `ROADMAP.md` | Locked trials/seed/epoch/resource/loss/selection/purge and full scientific roadmap |
| `kaggle/weather_ai/phase3/requirements_kaggle.txt` | Binary-only isolated runtime, PyTorch2.9.1 CPU/cu126 profile selection |
| `kaggle/weather_ai/phase3/weather_ai_phase3.ipynb` | Kaggle Run All, optionalGPU detection/CPUfallback choice before run, preflight/logs/download |
| `training/weather_ai_phase3/model.py` | Left-padded causal residual TCN, timewise LayerNorm, softplus tp/SSR, signedSTR, tensor NPZ saved-weight inference |
| `training/weather_ai_phase3/experiment.py` | Phase1 history/target materialization, Kaggle train-only smoke, epoch/optimizer resume,12fits/3seeds/validation selection, locked predictions/fixtures |
| `training/weather_ai_phase3/evaluation.py` | Native metrics/skills/rain/extremes/ablation/blockCI/multiseed/runtime,18figurefamilies, reports/reproduction/export/preparation report |
| `tests/test_weather_ai_phase3.py` | Lightweight synthetic causality/RF/QC/NPZ/optimizer/checkpoint/import/notebook fixtures; no weather-data experiment |
| `reports/weather_ai/baselines/phase3_frozen_v1_20261122/` | Locked sourcehash mapping/cohorts/scaler and common trainorigins |
| `kaggle/weather_ai/phase3/RUNTIME_SUPPORT.md` | Handoff v3 Run All, reviewed 10 GiB storage policy and estimation limits |
| `.runtime/weather_ai_kaggle/phase3_upload_v3_20261122/` | Current inputZIP/payload/checksum/verification; private Dataset upload; sealed v1/v2 retained |
| `reports/weather_ai/phase3_preparation/phase3_kaggle_v1_20261122_handoff_v3/` | Current processing/resource estimate/config/code/env/tests, preparation GO/NO-GO; v1/v2 retained |
| `reports/weather_ai/phase3/phase3_kaggle_v1_20261122/` | Accepted immutable Kaggle results, raw predictions/metrics/curves/figures/manifest/receipt |
| `artifacts/weather/research/weather_ai/phase3/phase3_kaggle_v1_20261122/` | Accepted research weights/contracts; never activeproduction |
| `reports/weather_ai/phase3_reviews/phase3_kaggle_v1_20261122/` | Local methods/results/conclusion,31-table inventory,derived comparisons and review manifest |
| `reports/weather_ai/phase3_reviews/phase3_kaggle_v1_20261122/sources/review_results.py` | Reproduce CSV post-run review/reports from accepted tables; no training/full evaluation/render |

Dataset giữ L4/8/28, Hprefix1/4/12/28/60,7surfacevars/18grid/6h. Model weights
shared qua grid, temporalencoder chỉown-gridhistory; không spatialencoder/advection.
RF29steps (challenger13), LayerNorm theochanneltừngtime, không BatchNorm theo thời
gian. Ten base fits +2selectedarchitectureseedrepeats, tối đa30epoch/fit; weights,
trainingselection/AdamWstate lưu NPZ/JSON khôngpickle. Chọnmodel bằngfullvalidation
scaledMAE, không chọnseed bằngtest. HistorytrainXscaler dùng đúngPhase1L28_H60.

Đọc [kết quả và giới hạn](reports/weather_ai/phase3_reviews/phase3_kaggle_v1_20261122/results_interpretation.md).
**EXPERIMENTAL:** validation chọn L28_huber; fixed3seed point mean giảm MAE so B2
ở21/28 target×lead-group cells,10/28 nominal CI thuận lợi ở cả30/60day blocks.
Short2t MAE0,824670K; shorttp MAE giảm6,69% nhưng RMSE/Bias kém hơn B2. Toàn test
TCN mean tp max4,808477mm/6h nên bỏ lỡ mọi ca≥5mm/6h. SSR nonnegative nhưng MAE
kém B2 cả4 groups. Không gọi đây là model thắng toàn diện hoặc detector mưa lớn.

Preparation v1/v2/v3 giữ nguyên làm lineage. Notebook/input v3 là lịch sử bàn
giao, không phải version đã tạo run này; sau thay đổi importer, không mặc định
current source byte-identical với sealed v3. Không rerun hoặc overwrite ID đã
accepted. Future experiments cần protocol/ID/input version mới, không dùng test
đã xem để chọn winner. Xem [Kaggle README](kaggle/weather_ai/phase3/README_KAGGLE.md).

Importer nhận cả handoff v1/v2 đã khóa khi result khớp **đúng** input manifest,
config/code hashes và ZIP chuẩn bị đang giữ ở local. Không execute code trong
result tải về. Model/training code và scientific evaluator phải tương thích với
trusted implementation; receipt ghi source version, không gán run v1 thành v3.

```powershell
python kaggle/weather_ai/phase3/pipeline.py import "<results.zip>" --checksum "<original-checksum.json>" --dry-run
python kaggle/weather_ai/phase3/pipeline.py import "<results.zip>" --checksum "<original-checksum.json>"
```

Trustedimporter hash/config/baseline/cohort/12fit/weights/prediction/metric/figure
checks và lightweightfixture; không execute downloadedPython/pickle/retrain/promote.
55 local software tests PASS; original Kaggle log18passed/1skipped/14warnings.
Không gộp số tests giữa các môi trường. **GO** technical completion Phase3,
Phase4 data feasibility planning; **NO-GO** Phase4 training khi thiếu compatible
upper-air, operationalrainfall/blanket15dayskill/promote. **PROPOSED** Phase5
residual/bias protocol nếu được nghiên cứu riêng; không tự mở training. Historical
test tiếp tục exploratory; TCNfulltrain khácLightGBM180kbudget, không phải
compute-matched architecture evidence. TCN seed mean không calibrated probability.

```powershell
python reports/weather_ai/phase3_reviews/phase3_kaggle_v1_20261122/sources/review_results.py
```

### Full Weather roadmap — Phase 4A readiness, 22/11/2026

| Phase | Nội dung | Trạng thái |
|---|---|---|
| Phase 0 | Data Audit | COMPLETED |
| Phase 1 | ERA5 Surface Dataset | COMPLETED |
| Phase 2 | ML Baselines | COMPLETED |
| Phase 2B | Rainfall & SSR Research | COMPLETED |
| Phase 2C | Decision Policy & Calibration | COMPLETED |
| Phase 3 | Surface TCN | COMPLETED — accepted offline research; no operational approval |
| Phase 3B | Early ECMWF RAW/MOS V14 benchmark | COMPLETED offline RAW/AI scope; MOS V14 comparison NOT_AVAILABLE |
| Phase 4A | Multi-level Data Readiness, Aurora & Initial-State Feasibility | COMPLETED — readiness/design only |
| Phase 4A.1 | Pressure-Level Pilot Acquisition | PAUSED_WAITING_FOR_CDS — local polling stopped; CDS jobs retained |
| Phase 4B | Multi-level Kaggle Experiments | PENDING FULL DATASET |
| Phase 4C | Aurora | CONDITIONAL / NO-GO |
| Phase 5 | MOS/Bias/Residual Correction for independent AI forecast | PLANNED; retain only validation/test-supported improvements |
| Phase 6 | Full Probabilistic P10/P50/P90, occurrence/amount, calibration, Brier/CRPS/coverage, uncertainty | PLANNED |
| Phase 7 | Full Persistence/Climatology/LightGBM/TCN/multi-level/AI+MOS/ECMWF RAW/MOS V14 benchmark | PLANNED |
| Phase 8 | Operational initial state, ERA5T verification, MLOps, registry/retraining, self-host API | PLANNED |

MOS V14 production/AgriculturalRAG giữ nguyên; không gộp/xóa/hoàn tất tương lai.
Phase4B chưa đủcompatibleupperair đểtrain; Phase5 cần actualvalidation/testevidence
vàprotocolriêng; Phase6 không được thay bằngseedspread/Phase2Ceventcalibration.

### Weather AI Phase 4A — kiểm chứng dữ liệu và thiết kế

Luồng nghiên cứu: **accepted Phase0–3 → rehash raw + kiểm canonical cohort →
upper-air gap matrix → acquisition/spatial/initial-state/Aurora contracts →
Phase4B protocol → CSV/PNG/manifest → verify**. Luồng sản phẩm
`Weather + RAG + Farm Context → Decision Engine` giữ nguyên. Không tải weather
data/weights, không training, không thay raw/Gold/MOS V14/RAG.

```text
configs/weather_ai_phase4a.json                # Domains/variables/time/resource assumptions and permission locks
docs/weather/WEATHER_AI_PHASE4A_DESIGN.md       # RQs, acquisition/units/QC, spatial, Aurora, initialization and controlled protocol
pipelines/weather/multilevel_readiness.py      # Read-only raw hash/header/schema/cohort audit, estimates, reports, six figures, manifest/verify/render
tests/test_weather_ai_multilevel_readiness.py  # Exact grid, product eligibility, units, below-ground QC, windows/purge, estimates, blueprint and checksum tests
reports/weather_ai/phase4a/phase4a_readiness_v4_20261122/
  methods_report.md / results_report.md        # Actual evidence vs proposed work, missing evidence and gates
  acquisition_contract.md / phase4b_protocol.md # Nonexecuting pilot/full requests and train/validation-only selection
  raw_inventory.csv / gap_matrix.csv           # Byte-verified inherited metadata; TIGGE forecast is not ERA5 analysis
  initial_state_sources.csv / aurora_feasibility.csv
  cost_estimates.csv / memory_estimates.csv / figures/ / figure_index.csv
  sources/ / experiment_manifest.json          # Locked input/code/config/doc evidence, environment and verification
```

```powershell
python -m pytest tests/test_weather_ai_multilevel_readiness.py -q
python -m pipelines.weather.multilevel_readiness build --run-id phase4a_readiness_v4_20261122 --report-date 2026-11-22 --external-evidence .runtime/weather_ai_phase4a_sources
python -m pipelines.weather.multilevel_readiness verify reports/weather_ai/phase4a/phase4a_readiness_v4_20261122
python -m pipelines.weather.multilevel_readiness render reports/weather_ai/phase4a/phase4a_readiness_v4_20261122
```

Build không ghi đè run có sẵn; run mới cần config/run ID mới. External evidence là
snapshot văn bản tài liệu chính thức đã đọc, không phải weather payload/weights.
**NOT_AVAILABLE local:** ERA5 pressure-level reanalysis. **PROPOSED:** t/q/u/v/z
cùng850/500hPa + sp QC, .25°,6h; D0 và D1 pilot, D2 chỉ cost/sensitivity.
**GO có điều kiện** cho thiết kế pilot acquisition bằng lệnh riêng sau này;
full acquisition phải qua pilot. **NO-GO** Phase4B training hiện tại, Aurora
execution và vận hành/promote. Bước tiếp theo: duyệt/chạy pilot riêng, khóa
data/QC/cohort/resource rồi mới mở Phase4B; không suy readiness thành forecast skill.

## Weather AI — quy định nghiên cứu và báo cáo, 22/11/2026

Mọi phase tuân thủ [quy định báo cáo Data Science](docs/weather/WEATHER_AI_RESEARCH_REPORTING.md), được dẫn chiếu trong `AGENTS.md`: nguồn/config/code/seed/environment có version và hash, số liệu thật, CSV có công thức/unit/sign, PNG 300 DPI có caption và script tái tạo, intermediate hoặc predictions, cùng GO/NO-GO. Model phải chấm cùng cohort; không chọn bằng test. Phase data-only không tạo learning curves/model metrics giả; thiếu ghi `NOT_AVAILABLE` có lý do. Các kết luận khác dùng `VERIFIED`, `EXPERIMENTAL`, `PROPOSED`.

Luồng báo cáo: **evidence Phase 0 và immutable ERA5 dataset Phase 1 → xác minh input/hash → CSV processing/cohort/distribution → PNG → methods/results → code/config/environment snapshot → experiment manifest → verify/render**. Không training/download hoặc thay pipeline Weather + RAG + Farm Context đang chạy.

```text
docs/weather/WEATHER_AI_RESEARCH_REPORTING.md  # Quy định bắt buộc, metric/status/cohort và cấu trúc evidence
pipelines/weather/research_reporting.py       # Báo cáo Phase 0/1, tables/figures/snapshot/manifest/verify/render
tests/test_weather_research_reporting.py      # Cohort, reconciliation, missing vs zero, checksum và PNG tái tạo
reports/weather_ai/phase0/research_reporting_v2_20261122/
reports/weather_ai/phase1/era5_surface_6h_v1_20261121/research_reporting_v2_20261122/
  methods_report.md, results_report.md        # Phương pháp và kết quả thực nghiệm dữ liệu
  processing_metrics.csv, metric_dictionary.csv, configuration_comparison.csv, model_comparison.csv
  limitations.csv, figure_index.csv, figures/*.png
  config.json, environment.json, original_run_evidence.json, reporting_validation.json
  prior_reporting_attempts.csv, visual_qa.json, reproduction_check.json, production_guard_check.json
  sources/code/, sources/inputs/, sources/test_results.txt
  experiment_manifest.json                   # SHA256 inputs, code/config, tables, figures và reports
```

Build một reporting experiment mới (run ID không được tồn tại), verify hoặc tái tạo figures của run hiện có:

```powershell
python -m pipelines.weather.research_reporting build --phase all --run-id research_reporting_v2_20261122 --report-date 2026-11-22
python -m pipelines.weather.research_reporting verify --experiment reports/weather_ai/phase1/era5_surface_6h_v1_20261121/research_reporting_v2_20261122
python -m pipelines.weather.research_reporting render --experiment reports/weather_ai/phase1/era5_surface_6h_v1_20261121/research_reporting_v2_20261122
python -m pytest tests/test_weather_research_reporting.py tests/test_era5_state_dataset.py -q
```

Đầu vào là năm báo cáo Phase 0 và payload/metadata/bằng chứng đã khóa của Phase 1; chỉ thêm reporting module, không sửa builder/data version cũ. Matplotlib/Pillow phục vụ PNG/verification, NumPy/Pandas/PyArrow/ecCodes dùng môi trường hiện có. `--test-log <UTF-8-log>` lưu log test thật nếu có; không có log thì trạng thái NOT_AVAILABLE. Reporting environment hiện tại tách original build environment; thông tin gốc chưa log không được tự phục dựng. Mã nguồn và toàn bộ package versions của report run được lưu; không lưu `.env` hoặc secrets.

Kết quả: [Phase 0](reports/weather_ai/phase0/research_reporting_v2_20261122/results_report.md), [Phase 1](reports/weather_ai/phase1/era5_surface_6h_v1_20261121/research_reporting_v2_20261122/results_report.md). **30 tests pass; 7 PNG 300 DPI đã kiểm visual và tái tạo khớp SHA256**. Lần reporting v1 chưa đạt visual QA được giữ trong registry; v2 đã sửa margin/legend bằng script. Manifest cuối khóa cả evidence review/reproduction/production guard, giữ bản manifest trước review tại `sources/pre_review_manifest.json`. Cohort chung giữa 15 cấu hình: train 9.274, validation 1.404, test 2.124 origins; đây là số liệu coverage, không phải model skill. 26 file release/config giữ nguyên hash.

Bước tiếp theo vẫn là baseline surface offline Phase 2 theo gate dataset; chưa có skill model mới và chưa có phép vận hành 15 ngày. Các phase training sau phải bổ sung predictions/trials/learning curves/ablation/paired uncertainty theo quy định, không được coi reporting module data-only là benchmark training đã hoàn thành.

## Weather AI — Phase 1 ERA5 state dataset, 21/11/2026

Nhánh nghiên cứu `historical atmospheric states → future meteorological states` đã có builder ERA5 surface độc lập: **raw GRIB đã audit → xác minh hash/product/grid → dedupe có lineage → canonical 6 h + QC → windows L/H theo origin → split/purge → normalization train-only → verify/checksum/đối chiếu GRIB**. Không dùng TIGGE future forecast, Gold features hoặc MOS predictions. Luồng sản phẩm `Weather + RAG + Farm Context → Decision Engine` giữ nguyên; không training hay đổi release trong Phase 1.

```text
pipelines/weather/era5_state_dataset.py  # Builder, interval/QC/window/split/scaler, loader, verify và report
tests/test_era5_state_dataset.py         # Unit tests interval, masking, gaps, purge, causality và normalization
data/weather/research/era5_state/        # Dataset versioned, Git bỏ qua; không ghi đè raw/Gold
  era5_surface_6h_v1_20261121/
    states.npy, qc.npy, valid_hour.npy, lineage.npy
    time_metadata.parquet, raw_lineage.parquet, windows.parquet
    sources.json, normalization.json, schema.json, manifest.json
reports/weather_ai/phase1/era5_surface_6h_v1_20261121/
  dataset_report.md                     # Schema, counts, validation, GRIB sample và gate Phase 2
  sample_counts.csv, rejected_samples.csv, observed_ranges.csv
  state_month_coverage.csv, window_month_coverage.csv, window_season_coverage.csv, grid_coverage.csv
  split_label_boundaries.csv, grib_sample_checks.json
  validation.json, verification.json, dataset_manifest.json, final_acceptance.json
```

Đầu vào chỉ là 258 raw GRIB `ERA5_historical` VERIFIED trong inventory Phase 0, ở `data/raw/era5/historical/`; builder đọc đủ năm báo cáo Phase 0 và khóa hash. Channel order `2t,2d,10u,10v,tp,ssr,str`, grid 6×3 đúng 18 tọa độ audit. Bốn biến đầu là instantaneous; ba biến cuối tổng đúng sáu hourly intervals `(t−6h,t]`, đổi `tp` m→mm, giữ radiation J m⁻²/6 h và dấu `str`. Timeline giữ NaN/QC cho mốc thiếu; chỉ window đầy đủ mọi biến/grid được nhận. Dataset không nội suy qua gap.

Các cấu hình `L=4,8,28`, `H=1,4,12,28,60`, timestep 6 h. Tensor vật lý lưu một lần; chỉ mục và loader materialize `X[B,L,7,6,3]`, `Y[B,H,7,6,3]`. Train origins trước 2024; validation từ 16/01/2024 đến trước 2025; test từ 16/01/2025 đến trước 01/07/2026. Embargo 360 h; nhãn có thể vào embargo hoặc tháng 07/2026 nhưng không chồng interval giữa splits. History đã quan trắc từ split trước được phép dùng. Scaler chỉ fit unique train X states cho từng L/H, không fit từ Y/validation/test.

Chạy ở repo root với `eccodes`, `numpy`, `pandas`, `pyarrow`, `pytest` đã có; builder từ chối output version đã tồn tại. Muốn build lại phải dùng version mới, không xóa/ghi đè dữ liệu:

```powershell
python -m pipelines.weather.era5_state_dataset build --version era5_surface_6h_v1_20261121 --workers 6
python -m pipelines.weather.era5_state_dataset verify --dataset data/weather/research/era5_state/era5_surface_6h_v1_20261121
python -m pytest tests/test_era5_state_dataset.py -q
```

Đọc dataset trong Python:

```python
from pipelines.weather.era5_state_dataset import StateDataset
ds = StateDataset("data/weather/research/era5_state/era5_surface_6h_v1_20261121", 8, 60, "train")
X, Y = ds.batch([0, 1], normalize=True)  # chỉ áp scaler đã fit từ train X
```

Trạng thái và số liệu nghiệm thu: [báo cáo dataset Phase 1](reports/weather_ai/phase1/era5_surface_6h_v1_20261121/dataset_report.md). **13.247 states đầy đủ, 193.860 cặp sample/cấu hình**; 24 unit tests pass, loader 45 cấu hình L/H/split đã kiểm, 2.016 giá trị đối chiếu GRIB sai số bằng 0. Kiểm độc lập toàn bộ 193.860 timestamp/identity và 291.438 lineage references đạt; 258 raw GRIB và 26 file release/config giữ nguyên hash. Dataset payload khoảng 41,7 MiB, không sao chép tensor theo từng L/H.

Đây là **retrospective perfect-initial-condition dùng ERA5 final**, `available_at` UNKNOWN/null, chưa phải operational replay. Gate tiếp theo: Persistence, Climatology train-only và LightGBM lag-only surface offline; skill chưa biết, chưa training baseline. Scaler có sẵn chỉ dành fixed split; rolling-origin với cutoff sớm hơn cần fit lại scaler theo train prefix của fold. Multi-level/operational 15 ngày vẫn NO-GO do thiếu upper-air/state feed thực/kiểm định tương ứng. H=60 có đủ nhãn không chứng minh có kỹ năng dự báo 15 ngày. Không commit tensor/raw/lineage/cache sinh tự động.

## Weather AI — Phase 0 data readiness, 21/11/2026

Nhánh nghiên cứu mới kiểm tra khả năng `past atmospheric states → future states`, tách biệt MOS V14. Báo cáo: [audit](reports/weather_ai/data_readiness_audit.md), [inventory](reports/weather_ai/data_inventory.csv), [variable coverage](reports/weather_ai/variable_coverage.csv), [model feasibility](reports/weather_ai/model_feasibility.md), [research plan/benchmark](reports/weather_ai/research_plan.md). **Không training, không tải dữ liệu/weights, không đổi raw hoặc release production.** Luồng vận hành `Weather + RAG + Farm Context → Decision Engine` giữ nguyên.

```text
pipelines/weather/data_readiness_audit.py  # Module audit chỉ đọc: GRIB/Parquet/NetCDF, thời gian/lưới/biến/QC/hash
reports/weather_ai/                      # Năm deliverable Phase 0 nêu trên
.runtime/weather_ai_audit/                # Bằng chứng/cache local, Git bỏ qua; không phải dữ liệu train mới
```

Đầu vào: toàn bộ file dữ liệu local được phát hiện trong repository (bỏ dependency/cache mã nguồn), gồm `data/raw/{tigge,era5}/`, `data/canonical/`, `data/training/tigge_era5_correction/`, dữ liệu ERA5 kiểm chứng và các bản ZIP/derived hiện có. Dùng ecCodes đọc từng message và giá trị; PyArrow/Pandas đọc schema/cột thực; Xarray kiểm NetCDF; không suy biến từ tên file. Inventory gồm hash và trạng thái VERIFIED/MISSING/UNKNOWN; đề xuất chưa thực hiện được ghi PROPOSED trong báo cáo.

File tháng trùng luồng thành phần chỉ tái dùng metadata sau khi SHA256 của toàn bộ byte ghép bằng SHA256 file tháng; inventory ghi rõ các thành phần và phương pháp xác minh. ZIP được kiểm CRC/SHA, payload không trùng được đọc riêng; không tính các bản sao thành dữ liệu độc lập.

Chạy lại audit ở repo root bằng môi trường đã có `eccodes`, `numpy`, `pandas`, `pyarrow`, `xarray` (phiên bản thực dùng ghi trong báo cáo):

```powershell
python -m pipelines.weather.data_readiness_audit --workers 6
python -m pipelines.weather.data_readiness_audit --supplement-only
```

Lệnh đầu tái dùng cache có cùng size/mtime và tạo hai CSV; `--summarize-only` tổng hợp lại evidence local, `--supplement-only` xác minh payload ZIP và đếm reference Gold duy nhất xuyên partition. Ba báo cáo Markdown là kết luận phân tích của snapshot này, cần cập nhật khi dữ liệu thay đổi. Không chạy downloader, benchmark training hay release command để audit. Không commit GRIB/NetCDF, index, cache hoặc bằng chứng tạm.

Trạng thái: **GO có điều kiện** cho thiết kế dataset/baseline surface offline; **NO-GO hiện tại** cho mô hình độc lập nhiều tầng vận hành 15 ngày. Bước tiếp theo là state contract, dedupe/conflict resolution, complete windows và benchmark có purge; upper-air reanalysis và nguồn initial state vận hành cần kế hoạch riêng, chưa được tải hay triển khai trong Phase 0.

Snapshot đã kiểm: 1.513 file vật lý, 172 payload ZIP trùng byte với file local; 4.753.429 GRIB messages, 0 lỗi đọc/missing/nonfinite/conflicting duplicates. ERA5 surface có 13.247 mốc ứng viên đủ bảy biến sau gom 6 h; L=8/H=60 có 13.046 cửa sổ trước split/purge. Raw TIGGE có 3.256 issues surface / 3.223 ở 850 / 3.192 ở 500, nhưng ERA5 pressure levels vẫn thiếu. Gold 99 partition/22.689.758 hàng; số hàng lớn chứa nhiều reference lặp, không phải số chuỗi độc lập. Không có kết quả skill mới; hash release/model được kiểm giữ nguyên.

## Benchmark đối chứng Weather — 17/11/2026

**`NEEDS_USER_KAGGLE_RUN`**. Bộ riêng [weather_baseline_benchmark](training/weather_baseline_benchmark/README.md) so RAW, Mean Bias Correction, Ridge và HGB trên cùng cặp TIGGE–ERA5; chưa có kết quả full mới. Gold thực có 99 partition/22.689.758 dòng, bảy target/18 grid. Mỗi target: train 2018–2021 có 1.480.527 dòng; validation 16/01–31/12/2022 có 377.801; test lịch sử 16/01–31/12/2023 có 378.000. Embargo 360 h; 2023 đã được xem, không gọi blind test. V14 đã train qua 2023 nên không đưa vào phép so sánh này.

Kiểm cuối: 55 tests passed; code ZIP giải nén độc lập chạy smoke 7.560 prediction/21 model/252 mẫu ET0 ngày và verify 41 file đạt tại `reports/weather_baseline_benchmark/smoke_final/`. ZIP Gold cũ có đủ 99 Parquet khớp từng SHA inventory. Notebook chưa chạy Kaggle; các số smoke chỉ chứng minh phần mềm thực thi. Hash release/model Weather được bảo vệ không đổi.

Luồng nghiên cứu: Gold hiện có → inventory/schema/time/cohort/hash → 27 predictor chung Ridge/HGB → smoke → pilot train/validation → khóa code/config/data/tham số → full Kaggle → prediction/continuous/event/CI/ET0 → chart/report/ZIP/verify. Luồng vận hành Weather + RAG + Farm Context và release hiện tại giữ nguyên. Không tải lại lịch sử, không full training local, không tự promote.

```text
training/weather_baseline_benchmark/
  data.py       Inventory, validate, đọc split và export Gold
  features.py   Predictor từ forecast/lịch và guard chung
  run.py        RAW/Bias/Ridge/HGB; smoke/pilot/full và khóa cấu hình
  evaluate.py   Metric/lead/rain event/bootstrap/ET0/chart/báo cáo CSV
  package.py    Gói code Kaggle, checksum/ZIP và verify không load pickle
  __init__.py   Package độc lập
  config.json   Split, seed, search và ngưỡng đã khai báo
  v14_reference.json  Metadata split/hash của V14 để audit việc loại khỏi test 2023
  requirements.txt  Pin Python 3.10–3.12
  weather_baseline_benchmark.ipynb  Notebook Kaggle thực thi module
  README.md     Lệnh chạy, tải và kiểm artifact, giới hạn khoa học
tests/test_weather_baseline_benchmark.py  Kiểm leakage/metric/lock/dữ liệu
reports/weather_baseline_benchmark/      Inventory và run output local bị Git bỏ qua
```

Chạy: `python -m training.weather_baseline_benchmark.data --gold-root data/training/tigge_era5_correction --output reports/weather_baseline_benchmark/inventory`, sau đó `python -m training.weather_baseline_benchmark.run --profile smoke --gold-root data/training/tigge_era5_correction --inventory reports/weather_baseline_benchmark/inventory --output reports/weather_baseline_benchmark/smoke --threads 2`. Output phải rỗng; dùng tên khác nếu đã có run. Build code: `python -m training.weather_baseline_benchmark.package build --output data/training/kaggle_upload/weather_baseline_benchmark_code.zip`. Bước tiếp: người dùng chạy notebook trên Dataset Gold đã có, tải full ZIP và verify như [hướng dẫn](training/weather_baseline_benchmark/README.md). Chỉ inventory/phương pháp/kiểm phần mềm dùng được ngay; điểm benchmark cần full Kaggle.

**Trạng thái tổng hợp: 16/11/2026.** Dự án gồm hai nhánh **Weather Model** và **Agricultural RAG**, kết hợp bối cảnh cây để tạo tư vấn có nguồn, kế hoạch theo forecast và phiếu từ câu trả lời đã lưu. Weather V14 vận hành có giới hạn; tư vấn reference đã được kiểm chức năng, chưa được chuyên gia thẩm định riêng địa phương. Curated vẫn DRAFT_REVIEW/chưa active.

## Tài liệu chính

Bộ trình chiếu khóa luận bốn slide 16:9: [PowerPoint chỉnh sửa được](reports/presentation/KLTN_Weather_AgroRAG_Architecture.pptx), [PDF cùng nội dung](reports/presentation/KLTN_Weather_AgroRAG_Architecture.pdf), [preview bốn slide](reports/presentation/preview/overview.png) và [đối chiếu code/config, giới hạn](reports/presentation/TECHNICAL_VERIFICATION.md). Nội dung gồm mục tiêu, kiến trúc tổng thể, Weather V14 và hai đường RAG V2; source paths nằm trong speaker notes. Thư mục `reports/presentation/preview/` giữ `slide-1.png` đến `slide-4.png`. Build/kiểm tra riêng ở `.runtime/kltn_presentation/`, không thay dữ liệu hoặc runtime hệ thống.

| Tài liệu | Nội dung |
|---|---|
| [Báo cáo tổng quan dự án](docs/BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md) | Kiến trúc hiện tại; sơ đồ tổng thể hai luồng chuẩn bị tri thức/xử lý câu hỏi; các hình phụ Weather, điều kiện engine và PDF; mô hình, số liệu đánh giá, giới hạn và bước tiếp |
| [Nghiệm thu nông nghiệp](docs/agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md) | Tồn kho, chính sách reference/published, API/browser/PDF, fair replay và lịch sử triển khai |
| [Kiến trúc tri thức](docs/agro_rag/AGRICULTURAL_KNOWLEDGE_ARCHITECTURE.md) | Provenance, phân loại lifecycle, điều kiện, review và release gate |
| [Luồng request/response](docs/architecture/request_to_response.md) | Input, module từng bước, lỗi, lưu snapshot và quyền xuất phiếu |
| [Kế hoạch Weather MLOps](docs/weather/WEATHER_MLOPS_LONG_TERM_PLAN.md) | Thu Open Data, nhãn ERA5T đến trễ, đánh giá/drift và cổng nghiên cứu model |

## Luồng kiến trúc hiện tại

![Kiến trúc Agro-Weather: chuẩn bị tri thức và xử lý câu hỏi](docs/architecture/assets/system-overview.svg)

[Sơ đồ Mermaid chuẩn và giải thích từng thành phần](docs/BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md#2-kiến-trúc-tổng-thể-hệ-thống).

Tri thức được trích xuất và chọn excerpt theo manifest, tạo evidence/fact và lưu quan hệ tại PostgreSQL, bản gốc tại MinIO. Nội dung đủ publication gate được embed bằng **`intfloat/multilingual-e5-base`**, vector chuẩn hóa **768 chiều**, lưu tại **Qdrant/Cosine**. Published encode câu hỏi và tìm vector: **top-k = 6 là chọn tối đa sáu phát biểu kèm bằng chứng (fact/evidence) để xây context sau lọc và loại trùng**, từ tối đa 18 ứng viên mỗi nhóm tuổi/giai đoạn/kiến thức chung; engine chọn hành động ở bước sau. Reference mặc định dùng SQL và kiểm nguồn. Engine là luật Python; Weather model HistGradientBoosting và Gemini có nhiệm vụ riêng. Reference tạo advice plan rồi hậu kiểm đoạn tổng hợp Gemini; published giữ đường semantic retrieval và hậu kiểm riêng.

Giao diện `/chat` và trợ lý `/weather` gửi V2 cho cả năm cây: cải xanh, ngò rí, cải cúc, rau muống cạn, xà lách. Hồ sơ chung mặc định tuổi sau gieo (DAS); câu hỏi có mốc sau cấy/cắt được nhận diện riêng, không suy chuyển tuổi. Giao diện người dùng có một luồng tư vấn: policy `reference` tự ưu tiên nội dung đã duyệt, rồi xét nguồn tham khảo đủ cổng; không còn radio chọn mode. Contract `published` được giữ cho client/API tương thích và quản trị, không nằm trong composer. API vẫn giữ default `rag_version=v1` cho client cũ; V2 không fallback V1.

Reference cho phép REVIEW_REQUIRED sau kiểm snapshot gốc, hash, nguyên văn, trang/anchor, crop/system và assertion. Published giữ publication/release gate. REJECTED/SUPERSEDED luôn bị chặn. Thiếu điều kiện thiết yếu chỉ cho tham khảo có điều kiện/việc cần kiểm tra, không RECOMMENDED. Admin Research Preview vẫn là đường nghiên cứu riêng. Kiểm nguồn kỹ thuật không thay quyết định duyệt nội dung hoặc quyền tái sử dụng.

### Chất lượng lời đáp và chọn đúng ý định — 16/11/2026

Reference hiện phân loại ý định trước khi chọn bằng chứng. `explanation_records()` lọc nguồn theo ý định, cây, tuổi/mốc, phương pháp, stage có bằng chứng và care card đủ cổng. `AgronomicDecisionEngine.evaluate()` tạo `advice_plan` trước Gemini: quyết định, lý do, Weather cần dùng, điều kiện và citation. `express_advice()` chỉ viết một đoạn từ plan; `validate_synthesis()` kiểm quyết định, số liệu, nguồn, suy diễn thêm và độ dài. Hợp lệ thì dùng đoạn Gemini; sai hoặc provider lỗi thì dùng đoạn tổng hợp của engine. Full hourly vẫn giữ trong analysis/trace/biểu đồ, không đọc lại mọi chỉ số trong lời khuyên.

Câu hỏi ghi ngày/giờ rõ ràng được ưu tiên hơn khung biểu đồ đang xem. Lời đáp gọn không lặp tên cây/tuổi ở header, không thêm mục hành động trùng kết luận; nguồn đầy đủ ở cuối. Kiểm cùng forecast cho câu tưới cải xanh 15 ngày: **346 → 121 từ**, sáu → một đoạn lý do, ba → một citation đúng ý định, quyết định không đổi. Đây là replay deterministic; đoạn Gemini thực tế có thể khác độ dài trong giới hạn 100–180 từ. Bằng chứng và kiểm thử hiện tại ở [nghiệm thu chất lượng lời đáp](docs/agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#chất-lượng-lời-đáp-và-đúng-bối-cảnh--16112026); artifact `.runtime/response_quality/` bị Git bỏ qua.

**Bản cuối:** 757 tests passed/2 skipped; chín lượt Chrome cùng hội thoại, 9/9 snapshot và 6/6 liên kết citation/hash đạt. Gemini trả 9 lượt, bảy đoạn hợp lệ và hai lượt dùng đoạn engine do cổng stage; hai câu tưới thật 139/133 từ. PDF một trang khớp snapshot. Tám bảng tri thức và bảng Weather giữ fingerprint. Đã sửa riêng lỗi lấy nguồn thoát nước để nói về che mưa; care card phải khớp evidence đang trích.

Weather MOS và hourly độc lập, giữ nguồn/interval/coverage. `forecast-scheduling-v2` tạo kế hoạch có điều kiện, không xác nhận nước vùng rễ hoặc tạo lượng/thời gian tưới. Luồng không có input đất, cảm biến, lịch sử tưới. Reference dùng đoạn Gemini hợp lệ hoặc đoạn tổng hợp engine khi bị từ chối; plan và biểu đạt đều lưu trace. Phiếu chỉ đọc response đã lưu, không gọi lại Weather/Gemini hoặc phân phối PDF nguồn.

## Trạng thái và bằng chứng mới nhất

| Hạng mục | Snapshot nghiệm thu 16/11 |
|---|---|
| PostgreSQL nông học | 47 nguồn / 51 phiên bản / 256 evidence / 309 facts: 14 PUBLISHED, 292 REVIEW_REQUIRED, 3 REJECTED |
| Cấu trúc | 5 profiles; 2 draft harvest windows; 37 requirements; 134 practices chờ duyệt; 0 stage sinh học/requirement/practice PUBLISHED |
| Vector/release | Qdrant V1 12.958 / V2 14; runtime `agro_v2_r1`; curated chưa active |
| Weather | 166.330 forecast values giữ nguyên; V14 `limited_operational`, tự động hoãn tưới tắt |
| Kiểm chức năng | 701 passed, 2 skipped; frontend typecheck/build; Docker backend/frontend build đạt |
| Đầu ra thật | 20 API có đăng nhập, 20 snapshot khớp, 35 citation/17 practice links được đối chiếu; 10 reference có response Gemini |
| UI và phiếu | Chat/history/Weather, responsive và reduced motion; PDF tiếng Việt, kiểm quyền, năm biểu đồ Weather |
| Thẩm định | 0 ca người chấm; chưa xác nhận áp dụng riêng Gia Lai hoặc outcome thực địa |

Artifact mới ở `.runtime/reference_advisory/delivery/`, fair replay ở `.runtime/reference_advisory/replay.json`. Bộ `.runtime/agronomy_eval/answers_comparison.html` là lịch sử Preview/published trước thay đổi. Các số 20 MONITOR_FORECAST hoặc 0 care actions trong file cũ không mô tả toàn bộ luồng reference hiện tại. Xem báo cáo nghiệm thu để phân biệt replay cũ, API mới và bộ 900 lượt engineering/evaluation.

**Tái kiểm runtime 16/11:** chạy mới 20 API reference/published, Chrome Chat/history/Weather và tải phiếu; 20 snapshot, 35 citation/17 practice links khớp DB/nguồn; 10 reference có response Gemini; năm PDF tiếng Việt kiểm render. Hồi quy chạy lại 701 passed, 2 skipped; frontend typecheck/build đạt. Tám bảng tri thức, 51 hash MinIO, Qdrant và checksum toàn dòng Weather giữ nguyên. Bộ mới: `.runtime/reference_advisory/recheck_20261116/`; [câu trả lời/phiếu](.runtime/reference_advisory/recheck_20261116/answers.html), [báo cáo](docs/agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#tái-kiểm-chứng-user-facing-advisory--16112026). Chưa có phê duyệt nông học/curated mới.
## Chat liên tục và hồ sơ dùng chung

`FarmProvider` nằm ngoài route transition, giữ một nguồn state cho rau, tuổi, vị trí, ngày/giờ biểu đồ và hội thoại đang mở. `/weather` và `/chat` dùng cùng `AgriculturalChat`: danh sách lượt hỏi–đáp có vùng cuộn riêng, composer luôn render ở ngoài vùng đó. Đổi cây/vị trí/ngày biểu đồ không sửa response hoặc nguồn của lượt cũ. Chuyển route trong phiên giữ draft, conversation ID và tin nhắn; reload đọc lại các kết quả đã lưu qua `/conversations`.

Chat chỉ có câu hỏi và nút gửi. Hồ sơ giữ hai trường Chọn rau/Tuổi cây, không lặp mốc tuổi, ngày gieo/cấy/cắt, phương pháp hoặc mode trong composer. Mỗi lượt gửi chụp profile hiện tại; server kiểm chủ hội thoại rồi giải câu tiếp nối bằng lịch sử đã lưu. Ngày/giờ nêu rõ trong câu hỏi được ưu tiên; câu nối tiếp giữ cửa sổ lượt trước khi người dùng chưa đổi mốc biểu đồ. Forecast và citation luôn được đọc/chọn cho lượt mới; snapshot lượt cũ giữ nguyên.

`AbortController` giới hạn chờ Chat ở 120 giây; `finally` mở khóa gửi sau thành công/lỗi/timeout. Người dùng gửi lại chủ động; không tự retry POST gây trùng lượt. Đổi vị trí dùng native dialog cạnh thanh điều khiển Weather, không dùng `scrollIntoView` hoặc navigation. Vị trí chỉ cập nhật chung sau khi lưu thành công, rồi tải lại Weather; rau/tuổi/ngày chọn/hội thoại giữ nguyên. Tác vụ QA và ảnh kiểm tra: `.runtime/chat_ux/` (Git bỏ qua).

**Kiểm chứng UI nhiều lượt:** 9 API thật cùng hội thoại, 24 citation/13 liên kết practice và 9 snapshot khớp DB; 9 response Gemini; lỗi 503/timeout được tiêm riêng rồi gửi lại bằng API thật. Chrome 1440/768/390, reduced motion, đổi vị trí giữ scroll 51 px, 5 biểu đồ và map đạt. Hồi quy 714 passed/2 skipped; typecheck/build đạt. [Báo cáo file/state và giới hạn](docs/agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#chat-đơn-giản-và-hội-thoại-nhiều-lượt--16112026), artifact `.runtime/chat_ux/`.

## Thành phần tư vấn và đường dẫn quan trọng

### Sửa reasoning và hourly — bản hiện tại 16/11/2026

`ChatService` nhận cả “7–12 giờ”, ngày rõ và khoảng qua nửa đêm; nội bộ vẫn dùng thời gian có timezone và range nửa mở. `explanation.window_label()` giữ ngày ở hai đầu hoặc ghi cả ngày, khắc phục `00:00–00:00`. Intent phân biệt **tuổi** với **tưới**; câu hỏi nhiệt độ trả phép so sánh nguồn đúng phạm vi, không kèm việc tưới ngoài ý định.

Luồng hourly hiện tại: Open-Meteo → `normalizer.normalize_hourly` → `HourlyWeatherService` → `ChatService._timed_hourly_weather` → `AgronomicDecisionEngine.evaluate`/`weather_observations`/planning → `explanation.py` (`hourly_intervals` và `build_explanation`) → context Gemini và `ChatResponse.advisory_analysis` → Chat/biểu đồ/snapshot. Mỗi interval giữ start/end/local date, mốc tức thời, khí tượng, nguồn, missing/quality; không chia MOS thành hourly hoặc lấy daily để lấp giờ trống. Ở bản chất lượng lời đáp mới hơn, Gemini viết một đoạn từ advice plan đã lọc ý định; engine kiểm quyết định và server đánh lại citation chỉ cho nguồn thực sự dùng.

`TechnicalCharts` tái sử dụng biểu đồ mưa với cột mm, đường xác suất %/trục riêng, tooltip nguồn và vùng câu hỏi. Người dùng chủ động bấm **Xem mưa khung giờ trợ lý**; gửi Chat không đổi ngày/giờ đang xem. `hourlyRainSeries()` giữ slot thiếu là `null`. Cửa sổ 07–12 có đúng năm interval, không thêm 12–13.

**Kiểm chứng mới:** 742 passed/2 skipped, typecheck/build và Docker build đạt; bảy lượt Chrome thật cùng hội thoại (A–E rồi đổi cây/vị trí và qua nửa đêm), 1440/1024/768/390 + reduced motion; 7 snapshot, 92 interval và 16 citation khớp DB/nguồn; phiếu ca B khớp snapshot. Tám bảng tri thức và toàn bộ Weather không đổi fingerprint. [Báo cáo đầy đủ, bảng hourly 17/11 và trước/sau](docs/agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#sửa-suy-luận-chat-và-trình-bày-hourly--nghiệm-thu-16112026); artifact `.runtime/hourly_reasoning/`. Các kết quả mục kế tiếp thuộc lượt trước.

### Phân tích theo giờ và kiến thức cây — lượt trước 16/11/2026

V2 nhận cả cách hỏi “ngày mai có nên tưới nước sáng không” và khoảng giờ rõ như 07:00–12:00. `agronomy/explanation.py` ghép nhiệt độ/độ ẩm theo mốc, bức xạ trung bình theo khoảng, tổng mưa/xác suất và ET0 của đúng cửa sổ với phát biểu có nguồn về cây. Mốc nhiệt độ sinh trưởng, nguyên tắc chăm sóc và mốc ươm/cấy là kiến thức giải thích riêng; chúng không tự trở thành ngưỡng tưới, giai đoạn đã xác nhận hoặc practice được phép thực hiện.

Gemini nhận các claim đã dựng từ dữ liệu của lượt hỏi và trả thứ tự ID; server chỉ nhận hoán vị đầy đủ, không nhận số liệu/nguồn/giai đoạn mới. Nếu provider lỗi hoặc trả ID sai, dùng thứ tự mặc định. Final trace dựng lại cùng nội dung trước khi lưu snapshot, nên Chat/lịch sử/PDF khớp nhau. UI trình bày lời khuyên trực tiếp và các đoạn phân tích; nhãn tham khảo xuất hiện một lần. Hồi quy bản cuối: **733 passed, 2 skipped**; frontend typecheck/build và Docker backend/frontend build đạt.

Ca cải xanh 15 DAS tại Quy Nhơn Bắc đã kiểm API thật: sáng 17/11, 06:00–12:00; 24,1→29,9°C, RH 99→71%, bức xạ 96→750 W/m² theo khoảng nguồn, mưa 0 mm và ET0 2,14 mm. Lời đáp đề xuất bố trí tưới đầu buổi, có ba nguồn; không suy lượng tưới hoặc khẳng định cây thiếu nước. Bằng chứng mới tại `.runtime/advisory_explanation/`: 7 snapshot, 22 citation, Chrome 1440/768/390 và reduced motion, hai PDF khớp sections; tám bảng tri thức và toàn hàng Weather giữ checksum. Chi tiết ở [nghiệm thu](docs/agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md#phân-tích-thời-tiết-theo-giờ-và-kiến-thức-cây--16112026).

| File/nhóm file | Trách nhiệm |
|---|---|
| `backend/app/services/agronomy/knowledge.py` | Gate published/reference, snapshot/excerpt/locator/assertion, scope cây/hệ |
| `backend/app/services/agronomy/{decision,planning,lifecycle}.py` | Weather + tri thức, resolver tuổi/hình thái, care matcher, điều kiện/an toàn, lịch và trace |
| `backend/app/services/agronomy/presentation.py` | Sections tiếng Việt, citation theo hành động, public projection |
| `backend/app/services/agronomy/explanation.py` | Ngày/interval/missing, chọn bằng chứng theo ý định và bối cảnh, advice plan, một đoạn tổng hợp, hậu kiểm Gemini và citation cuối |
| `tests/test_advisory_explanation.py` | Giờ/ngày ưu tiên hơn biểu đồ, taxonomy ý định, fact đúng scope, không thêm stage/liều/nguồn/quyết định, lời đáp gọn và exact snapshot |
| `backend/app/services/agronomy/advisory_document.py` | PDF/HTML từ snapshot; font/giấy phép trong `assets/fonts/` |
| `backend/app/api/routes/advisory_documents.py` | GET `/api/advisories/{trace_id}/document.pdf` và `.html`, chủ hội thoại/Admin, 409 khi thiếu snapshot |
| `backend/app/services/chat/service.py`, `backend/app/schemas/chat.py`, `backend/app/main.py` | Contract, điều phối, mode, Gemini giới hạn, exact snapshot, đăng ký route |
| `backend/app/services/agronomy/editor.py` | Draft/review, assertion/quyền nguồn và audit |
| `pipelines/knowledge/agronomy_evaluation.py` | Replay đọc dữ liệu cố định, baselines và file người chấm |
| `frontend/src/hooks/farm-context.tsx` | State hồ sơ/hội thoại chung, snapshot từng lượt, khóa gửi và timeout/cancellation theo phiên tài khoản |
| `frontend/src/components/agricultural-chat.tsx` | Hội thoại nhiều lượt, composer, Enter/Shift+Enter, loading/error, nguồn và phiếu |
| `backend/app/services/chat/context.py` | Giải intent/tuổi/cửa sổ của câu tiếp nối từ trace thuộc chủ hội thoại, không tái dùng forecast cũ |
| `tests/test_chat_followups.py` | Tuổi DAS/DAT/DAC, thời gian/intent tiếp nối, profile mới ưu tiên và quyền hội thoại |
| `frontend/src/components/{advisory-answer,source-list}.tsx` | Thẻ trả lời, nguồn, tải PDF bằng session |
| `frontend/src/pages/{chat-page,conversations-page}.tsx` | Hỏi V2, đọc lại snapshot và mode đã lưu |
| `frontend/src/components/weather-intelligence-dashboard.tsx` | Weather và trợ lý cùng luồng tư vấn |
| `frontend/src/lib/weather-dashboard.ts` | Ngày địa phương, range/coverage, timeline; hourly rain series và human window label |
| `frontend/src/{app.tsx,components/layout.tsx,services/api.ts,types/index.ts}` | Route/điều hướng, API, kiểu dữ liệu và tải file |
| `tests/test_reference_{planning,advisory}.py`, `tests/test_advisory_document.py` | Intent/tuổi/nguồn/điều kiện, snapshot, quyền và PDF |

Danh mục các source file khác và cây repository ở [Cấu trúc repository](#cấu-trúc-repository), [Active source files](#active-source-files). Không commit artifact/runtime, tài liệu tải về, index, GRIB/NetCDF, cache hoặc backup. Giữ `data/weather/geography/`.

## Chạy nhanh và bước tiếp theo

Chuẩn bị `.env` từ `.env.example` với credential và model/data phù hợp. Không chạy lại importer/publisher để khởi động bình thường.

```powershell
docker compose build backend frontend
docker compose up -d postgres redis minio qdrant backend frontend
docker compose --profile workers up -d pipeline weather-scheduler
```

Mở `http://localhost:8080/weather` hoặc `/chat`, đăng nhập, chọn cây/tuổi/mốc/vị trí/mode; xem lại tại `/conversations` và dùng **Tải phiếu tư vấn**. Backend local `http://localhost:8000`. Lệnh đầy đủ: [Docker](#run-locally-with-docker), [development/checks](#local-development-and-checks).

Bước tiếp: Weather thu/chấm prospective đa mùa, mưa 5–10 mm và hourly riêng; nông nghiệp cần người thật duyệt nội dung/phạm vi/quyền và chấm mù các baseline. Không tự active curated hoặc nâng kiểm thử kỹ thuật thành thẩm định nông học. Các mục có ngày ở phần kỹ thuật dưới đây là hồ sơ của lượt tương ứng; trạng thái tổng hợp nằm ở đầu README và báo cáo nghiệm thu.

## Nền tảng vận hành
### Production runtime foundation (2026-11-09)

Request path hiện tại đã được tách khỏi các tác vụ tải dữ liệu và inference nặng:

```text
CDN / TLS Ingress
  -> Nginx frontend (gzip, security headers, per-IP quota)
  -> FastAPI replicas
       -> Redis: response cache + distributed chat admission (không phải system of record)
       -> PostgreSQL: Weather, trace, operation queue
       -> Qdrant: published RAG vectors
       -> MinIO/S3: immutable Weather/hourly snapshots và tài liệu gốc

Weather scheduler (một PostgreSQL advisory lease)
  -> ECMWF/Open-Meteo acquisition -> MinIO + PostgreSQL
  -> request người dùng chỉ đọc snapshot đã kiểm tra checksum

Weather MLOps worker (một lease độc lập, không nằm trên request path)
  -> run Open Data đủ 20 ngày -> ERA5T exact-time/grid/interval labels
  -> immutable reference + metrics in MinIO, control ledger in PostgreSQL
  -> RMSE/Bias/Brier/CSI/ETS + lead/season drift -> research eligibility only
```

Các thay đổi production đã triển khai trong code:

- Pool PostgreSQL có giới hạn; `/ready` kiểm tra PostgreSQL và Redis khi Redis là dependency bắt buộc.
- Redis dùng cho cache Weather đa replica, quota và inflight lease của Chat. Redis mất dữ liệu không làm mất forecast/RAG; khi `REDIS_REQUIRED=true`, API fail readiness thay vì âm thầm mất kiểm soát toàn cục.
- Weather overview chạy truy vấn MOS và đọc hourly song song. Đường request bình thường đọc fixed snapshot pointer + SHA-256 trong object storage, không gọi provider trực tiếp.
- Nginx trả `429` khi quá quota, giữ upstream connection, nén JSON và không tin `X-Forwarded-For` do client tự gửi.
- Backend, frontend và pipeline chạy non-root. Kubernetes template tách migration Job, API Deployment/HPA/PDB, frontend Deployment và singleton Weather scheduler; scheduler còn có PostgreSQL advisory lock để chống overlap khi restart.
- OpenTelemetry/Tempo là profile tùy chọn; metric Prometheus hiện hành vẫn là nguồn SLO. Embedding TEI là profile scale tùy chọn và chỉ được bật sau khi test prefix E5, dimension 768 và retrieval parity.
- Frontend lazy-load theo route; build hiện không còn bundle khởi động vượt 500 kB.

`Kafka` không nằm trong synchronous request path. Khi một forecast event phải fan-out đến nhiều consumer độc lập (notification, analytics, external farm integration) hoặc PostgreSQL queue không còn đáp ứng throughput/retention, event schema + outbox sẽ là gate để đưa Kafka vào mà không dual-write. `Temporal` là đích cho workflow acquisition/backfill/retry nhiều ngày khi quy trình vượt khỏi một scheduler lease; không dùng Temporal thay database/model registry. Các gate này được giữ rõ để kiến trúc mở rộng được nhưng không đưa một broker chưa có producer/consumer kiểm chứng vào đường production hiện tại.

Trạng thái kiểm chứng trên runtime local container: `208 passed, 1 skipped`; frontend production build PASS; Redis/backend/frontend healthy. Cohort burst 200 request Weather cached qua một API container trả 200/200, p50 247.30 ms, p95 605.21 ms, p99 624.22 ms khi bắn 50 request cùng lúc. Cohort paced qua Nginx ở 50 request/giây cũng trả 200/200, gzip 200/200, request ID 200/200, p50 25.10 ms, p95 480.77 ms, p99 633.44 ms. Burst Chat admission trả 4 request được nhận và 16 response 429/20; cả 16 response overload đều có `Retry-After`. Đây là kiểm tra một máy/một API container, không phải chứng nhận tải của cluster. Public production vẫn cần staging Kubernetes, k6 qua ingress từ nhiều load generator, restore drill, pod/Redis/provider failover và security review trước khi go-live.

Weather luôn được đưa vào context, kể cả trạng thái `missing`, `stale` hoặc `outside_service_area`. MOS trong PostgreSQL và forecast giờ Open-Meteo là hai nguồn độc lập: lớp resolution dùng hourly cho thời điểm gần, MOS 6 giờ cho trung hạn và chỉ so sánh các block giao nhau hoàn chỉnh; một nguồn unavailable không làm nguồn kia biến mất. Chat không chạy model thời tiết, ingestion, hoặc tải embedding trong request. Không dùng LangGraph; forecast giờ chỉ được đọc qua cache TTL, retry/rate-limit có giới hạn và không được biến thành ngưỡng nông học.

## Cấu trúc repository

```text
.dockerignore                     Docker build boundary: no secrets, caches, generated data or UI dependencies
frontend/                         React + TypeScript + Vite + Tailwind/shadcn-style UI
  .taste-skill/                  Ignored local visual-QA artifacts generated by the frontend design gate
  src/components/admin-dashboard.tsx  Detailed live monitoring: Prometheus charts, Loki logs and service readiness
  src/components/admin-home.tsx       Operator home: customer journey, live service state and recent incidents
  src/components/admin-users.tsx      Customer account search, garden preview link and suspend/reactivate controls
  src/components/customer-experience.tsx  Customer route links, account-scoped chat traces and aggregate API error view
  src/components/brand.tsx            Shared farmer-facing Nông trại mark used by public, account and Weather navigation
  src/components/weather-intelligence-dashboard.tsx  Farmer-facing one-page operations view: forecast cards, live Google Maps location, contextual chat and optional technical charts
  src/components/full-page-scroll-experience.tsx  Four-scene Landing page-transition controller with desktop scrub, discrete reduced-motion handoffs and mobile document flow
  src/pages/landing-page.tsx     Public product-introduction page before customer sign-in/registration
  src/lib/weather-dashboard.ts    Pure frontend mapping, unit, timezone, selection and aggregation helpers
  vercel.json                     SPA rewrite rule for Vercel
backend/
  app/                            FastAPI application
  migrations/                     Alembic schema history
pipelines/
  weather/                        acquisition, correction/import, delayed ERA5T MLOps and verification
  knowledge/                      parse, clean, chunk, embed, Qdrant upsert
artifacts/weather/                supplied trained model, spec, inference code, metrics
configs/                          crop scope and verified weather contract
  rag_sources/                    review-only V2 source manifest; never a published knowledge base
data/weather/geography/           retained study-area metadata and grid geometry
notebooks/                        retained model-training notebook
archive/                          preserved superseded research and acquisition code
infra/                            Dockerfiles, nginx, PostgreSQL initialization and monitoring provisioning
  k8s/production.yaml             Multi-replica API/frontend, migration Job, HPA/PDB, leased forecast scheduler and isolated ERA5T MLOps worker
  load/k6-production.js           Reproducible Weather latency and Chat admission load gate
  nginx-main.conf                 Non-root Nginx main process, gzip and writable /tmp PID
  monitoring/tempo.yml            Optional local OTLP trace backend
docs/                             architecture, request flow, data contract, deployment and layout record
  BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md  Current project report, updated 16/11: Weather/RAG architecture, current data flow, evidence, limits and next stages
  agro_rag/                       V1 preservation evidence and V2 implementation/acceptance reports
  deploy_vercel.md                Vercel configuration and backend/CORS pairing
  manual_ui_checklist.md          Browser-only validation steps and screenshot expectations
tests/                            active API, weather-contract, context and ingestion tests
compose.yaml                      local service topology
.env.example                      complete environment-variable template
```

Important paths:

- `artifacts/weather/model_spec.json`: exact model features, target encoding, horizon and pinned scikit-learn version.
- `artifacts/weather/inference.py`: the sole model preprocessing and `WeatherCorrector` implementation used by the worker.
- `configs/weather_model_release.json`: active model-release version and required artifact package files; it must agree with `WEATHER_MODEL_VERSION`.
- `configs/weather_candidate_release.json`: signed V14 identity, limited-operational activation scope, verified V12/V14 comparison and the remaining gates required before unrestricted rain-decision use.
- `configs/weather_mlops_policy.yaml`: machine-readable long-term collection, label-maturity, storage, retraining, evaluation, registry, monitoring and promotion policy. It prohibits daily retraining and automatic promotion.
- `backend/migrations/versions/20261113_06_weather_mlops_ledger.py`: additive control-ledger schema for resumable ERA5T label, skill-monitoring and eligibility jobs; large GRIB/CSV evidence stays in object storage.
- `configs/weather_contract.yaml`: source-backed TIGGE/ERA5 units, step types and the six-hour accumulation logic.
- `data/weather/candidate_artifacts/`: ignored local Kaggle models, signed runtime candidates, shadow predictions and evaluation outputs; generated binaries are never committed.
- `data/weather/geography/`: source geography required for current/future weather work; it is intentionally retained.
- `data/agri_rag/archive/clean/`: ignored local crawl-clean text. It is an explicit, local operator-selected chat corpus; it is not a claim of expert approval.
- `configs/rag_sources/agro_rag_v2_review_candidates.yaml`: public-source candidates for the separate V2 review queue, with an exact source-text seed for each candidate.
- `configs/rag_sources/agro_rag_v2_knowledge_candidates.yaml`: post-discovery full-content candidates and source-bounded V2 fact drafts; import keeps every row in `REVIEW_REQUIRED`.
- `configs/rag_sources/agro_rag_v2_review_enrichment.yaml`: exact, source-validated lifecycle/environment enrichment for the three V2 crops; it only adds `REVIEW_REQUIRED` evidence/fact drafts.
- `configs/rag_sources/agro_rag_v2_staged_fact_drafts.yaml`: source-bounded review proposals for existing V2 evidence. It declares `AGE_SPECIFIC`, `STAGE_SPECIFIC`, or `CROP_GENERAL`; it is never an approval or publishing manifest.
- `configs/rag_sources/agro_rag_v2_fact_review_recommendations.json`: display-only evidence-audit proposals for the 35 V2 facts. It never changes `REVIEW_REQUIRED` or authorizes publishing.
- `docs/agro_rag/RUNTIME_AND_BACKUP_REPORT.md`: verified V1 inventory, external backup and isolated restore-drill evidence.
- `docs/agro_rag/AGRO_RAG_V2_IMPLEMENTATION_REPORT.md`: V2 boundaries, source-review state, verification and release gates.
- `docs/agro_rag/KNOWLEDGE_DATA_COMPLETION_REPORT.md`: current V2 knowledge inventory, coverage gaps, review decisions still required, and test evidence.
- `docs/agro_rag/AGRONOMIC_REVIEW_READY.md`: source-by-source agronomic review matrix, exact proposed decisions, coverage matrix, Admin UI procedure and publish gate.
- `docs/agro_rag/FACT_COVERAGE_AND_RETRIEVAL_REPORT.md`: verified fact-scope inventory, coverage gaps, age/stage resolver behavior, review-ready fact list and current release gates.
- `docs/agro_rag/V2_REVIEW_AND_RELEASE_REPORT.md`: direct MinIO evidence audit, proposed fact decisions, V2 index inventory, test results, and the current blocked release gate.
- `docs/agro_rag/FINAL_AGRO_RAG_HOURLY_IMPLEMENTATION_REPORT.md`: Hourly Open-Meteo contract, deterministic insights, runtime smoke result, tests, V2 gate and remaining release limits.
- `docs/agro_rag/FINAL_SYSTEM_ACCEPTANCE.md`: final local acceptance record: live services, V1/V2 inventory, published evidence, real HTTP/Gemini checks, backup procedure and release limitations.
- `docs/rag_evaluation/P3_RAG_ADVISORY_EVALUATION.md`: evidence-bounded P3 evaluation of V2 retrieval and available Gemini integration traces; it separates provisional retrieval labels from expert agronomic correctness and records the unavailable A/B baseline comparison.
- `docs/system_evaluation/P4_END_TO_END_EVALUATION.md`: final P4 local runtime/evidence-gate verification, real V2 HTTP/Gemini traces, regression/build result, A/B/C status and release limits. The companion CSVs record reproducible scenarios, outcomes, latency/failure values and the uncompleted ablation.
- `docs/thesis_evaluation/`: P5 thesis-ready Vietnamese research synthesis. It distinguishes reproducible TIGGE–ERA5/ET0 results from runtime evidence and untested hypotheses; start with `P5_RESEARCH_SYNTHESIS.md`, use `FINAL_EVIDENCE_CHECKLIST.md` before making a thesis claim, and consult `REFERENCE_VERIFICATION_REPORT.md` for the DOI/URL audit and corrected irrigation-DSS references.
- `docs/weather/WEATHER_MLOPS_LONG_TERM_PLAN.md`: concrete long-term operating model for twice-daily Open Data collection, ERA5T/ERA5 maturity, full Bình Định grid coverage, storage sizing, dataset snapshots, quarterly eligibility-based retraining, MLflow aliases, shadow/canary and rollback.
- `pipelines/weather/open_data_era5_evaluation.py`: bounded, read-only Open Data IFS versus ERA5/ERA5T evaluator. It exports no new forecast, joins stored values by exact valid time/grid/lead and six-hour interval, and reports RAW, MOS and physically constrained MOS separately.
- `training/kaggle_weather/package_for_kaggle.py`: write-once Kaggle handover builder. It packages portable candidate code immediately, but packages Gold labels only after every requested monthly Parquet passes schema, checksum and 2018-01..2026-06 coverage validation.

## Agro-RAG V2 — isolated local release

V2 là luồng tri thức tách khỏi corpus V1. Giao diện dùng V2 cho cả năm cây, hệ upland và DAS/DAT/DAC; không fallback V1. `.env.example` giữ `RAG_V2_ENABLED=false`, `RAG_V2_WRITE_ENABLED=false`; runtime local nghiệm thu đã bật V2 đọc release `agro_v2_r1`.

Published dùng chuỗi nguồn được công bố và E5/Qdrant; reference mặc định của request V2 mới dùng loader PostgreSQL và snapshot MinIO qua kiểm hash/excerpt/locator/scope/assertion. Candidate được giữ REVIEW_REQUIRED. Hai mode đều giữ điều kiện áp dụng và cổng an toàn. [Kiến trúc và review](docs/agro_rag/AGRICULTURAL_KNOWLEDGE_ARCHITECTURE.md).

Tồn kho hiện tại: 309 facts (14 PUBLISHED/292 REVIEW_REQUIRED/3 REJECTED), 134 practices chờ duyệt. Qdrant V2 chỉ có 14 fact công bố. Curated `agro_curated_v1` DRAFT_REVIEW/chưa upload/chưa active. Chạy bình thường không gọi importer hoặc publisher; xuất bản là thao tác riêng sau review nội dung/quyền và phê duyệt release.

```powershell
# Dành cho operator sau review và phê duyệt release riêng.
docker compose --env-file <approved-v2-env> run --rm --no-deps pipeline `
  python -m pipelines.knowledge.agro_rag_v2 publish-approved --confirm-publish
```

Snapshot nguồn, index và backup là dữ liệu local/object store, không commit Git. Source REJECTED/SUPERSEDED không được mở lại bởi importer hoặc mode tham khảo.
## Active source files

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | App creation, CORS, liveness/readiness, Prometheus endpoint, HTTP instrumentation, route registration, and optional embedding preload before readiness. |
| `backend/app/api/routes/accounts.py` | Customer registration/login/logout and saved-garden profile endpoints, each backed by a separate HttpOnly user session. |
| `backend/app/api/routes/admin.py` | Authenticated admin overview, customer search/status and experience diagnostics, Weather/RAG status, durable operation submission, and V2 evidence/fact review endpoints. |
| `backend/app/core/config.py` | Environment-only settings and repository paths. |
| `backend/app/core/database.py` | SQLAlchemy engine/session/base. |
| `backend/app/core/runtime_control.py` | Redis JSON cache, cross-replica rate/inflight admission and bounded local fallback. |
| `backend/app/core/observability.py` | Optional OpenTelemetry bootstrap for FastAPI, SQLAlchemy and Redis; excludes health/metrics paths. |
| `backend/app/core/security.py` | Separate customer and admin session-cookie authentication dependencies, explicit admin actor selection for preview chat when both sessions exist, suspended-user rejection and session lifecycle helpers. |
| `backend/app/core/admin_auth.py` | Dependency-free PBKDF2 password hashing and token hashing. |
| `backend/app/cli/admin_auth.py` | Interactive password-hash generator for the initial admin account. |
| `backend/app/services/metrics.py` | Low-cardinality Prometheus metrics and cached Weather/RAG status gauges. |
| `backend/app/models/entities.py` | Persisted weather, job, document, customer account/session/location/status, user-owned conversation, trace, and additive V2 source/evidence/fact entities. |
| `backend/app/repositories/weather.py` | Weather grid/run/value queries. |
| `backend/app/repositories/documents.py` | Internal document lookup, public advisory-ready listing and hash duplicate query. |
| `backend/app/repositories/conversations.py` | Conversation/message persistence operations with owner isolation for customer sessions. |
| `backend/app/repositories/agro_rag_v2.py` | V2-only candidate, evidence/fact review lifecycle, explicit three-scope fact contract, atomic batch fact review and review-dashboard persistence boundary. |
| `backend/app/schemas/admin.py` | Admin operation, customer account management (including saved garden coordinates for preview) and V2 source/evidence/fact review request contracts. |
| `backend/app/schemas/accounts.py` | Customer registration, login, saved-garden location and safe profile-response contracts. |
| `backend/app/schemas/weather.py` | Weather request/response validation. |
| `backend/app/schemas/hourly_weather.py` | Hourly forecast, interval boundaries, insights, exact 6-hour overlap comparisons and temporal-resolution routing contracts. |
| `backend/app/schemas/documents.py` | Document API contracts. |
| `backend/app/schemas/chat.py` | Chat, citation and structured advisory contracts, including explicit V1/V2 mode, bounded dashboard windows, and separate Weather-only, general-reference and evidence-backed-risk decision results. |
| `backend/app/schemas/locations.py` | User-selected location search response contract. |
| `backend/app/schemas/common.py` | Shared schema helpers. |
| `backend/app/api/routes/weather.py` | Backward-compatible `GET /api/weather`, hourly endpoint, and Redis-cached overview that reads MOS/hourly concurrently and returns the non-interpolating resolution route. |
| `backend/app/api/routes/forecasts.py` | Authenticated forecast upload/job submission. |
| `backend/app/api/routes/documents.py` | Authenticated document upload/update, advisory document reads, and the public original-document fallback route used by cited sources without an external URL. |
| `backend/app/api/routes/locations.py` | User-triggered `GET /api/locations/search`; no coordinate input is required in the UI. |
| `backend/app/api/routes/chat.py` | `POST /api/chat`, bound to the signed-in customer’s conversations or an authenticated admin test session. |
| `backend/app/api/routes/conversations.py` | Signed-in customer conversation list/detail reads, filtered by account ownership. |
| `backend/app/services/object_store.py` | MinIO/S3 byte storage boundary. |
| `backend/app/services/locations.py` | Cached, rate-limited, user-triggered Vietnam location lookup with the configured provider. |
| `backend/app/services/weather/context.py` | Area/grid/run selection; keeps instantaneous points in the requested window and accumulated intervals that intersect it, preserving their original intervals. |
| `backend/app/services/weather/resolution.py` | Routes hourly data for near-term timing and MOS for the medium range; compares only exact complete 6-hour overlap blocks without interpolation or blending. |
| `backend/app/services/hourly_weather/{open_meteo,normalizer,insights,service,snapshot}.py` | Provider client for the scheduler, UTC normalizer, deterministic insight calculation, Redis/process cache, and checksum-verified fixed-snapshot serving boundary. |
| `backend/app/services/rag/retrieval.py` | Local process-cached E5 or optional TEI client, E5 query/passage prefix validation, Qdrant retrieval and exclusion of crawler navigation/session chrome. |
| `backend/app/services/agro_rag_v2/retrieval.py` | Fail-closed V2-only retrieval that resolves AGE_SPECIFIC, evidence-established STAGE_SPECIFIC, then labelled CROP_GENERAL facts; it never reads V1. |
| `backend/app/services/agro_rag_v2/risk.py` | Separates cited AGE_SPECIFIC `evidence_backed_risk` from cited CROP_GENERAL `reference_comparison`; the latter reports below/within/above a source range and is never an age-specific stress threshold. |
| `backend/app/services/llm/gemini.py` | Bounded Gemini structured output; reference writes from the engine advice plan, published retains evidence-bound action citations. |
| `backend/app/services/chat/service.py` | Local/dashboard time-window resolution, location/grid trace, canonical Weather/RAG orchestration, interval-safe Open-Meteo rain summary for V2 non-advisory answers, explicit decision basis, source-bound action validation, V2 fail-closed retrieval and trace. |
| `backend/migrations/versions/20261022_01_initial.py` | Initial PostgreSQL schema and indexes. |
| `backend/migrations/versions/20261025_02_admin_operations.py` | Durable admin operation queue/state and audit fields. |
| `backend/migrations/versions/20261025_03_admin_sessions.py` | Durable hashed browser admin sessions and expiry index. |
| `backend/migrations/versions/20261031_04_agro_rag_v2.py` | Additive V2 source, version, evidence, fact and ingest-run tables; it does not alter legacy documents. |
| `backend/migrations/versions/20261111_05_farm_user_accounts.py` | Additive customer account/session tables, saved garden coordinates and owner link for new conversations. |
| `backend/migrations/versions/20261114_07_farm_user_status.py` | Additive suspended-at field for customer accounts; existing customer data remains intact. |
| `frontend/src/app.tsx` | Role-separated route guards: customer login leads to `/weather`; admin login leads to `/admin`. |
| `frontend/src/services/api.ts` | Cookie-credentialed API client for customer account/profile, admin operations and Weather/RAG calls; admin preview chat marks its actor role explicitly. |
| `frontend/src/pages/admin-page.tsx` | Admin route switch for user management, customer diagnostics, detailed monitoring, Weather/RAG/model operations and chat testing. |
| `frontend/src/components/admin-users.tsx` | Paginated customer search, link to a customer's saved-location garden preview, and account lock/unlock UI. |
| `frontend/src/components/admin-home.tsx` | Concise operator home with customer journey links, live API metrics, core service status and recent chat incidents. |
| `frontend/src/components/customer-experience.tsx` | Customer page links, global HTTP 5xx flow summary, and account-scoped chat trace diagnostics. |
| `pipelines/weather/contracts.py` | Reused weather contract accessors. |
| `pipelines/weather/ecmwf_grib.py` | Strict ECMWF GRIB-to-model-row adapter. |
| `pipelines/weather/import_forecast.py` | Separate batch model load, correction and idempotent DB write. |
| `pipelines/weather/open_data.py` | Bounded ECMWF Open Data IFS-control component downloader. |
| `pipelines/weather/operational.py` | PostgreSQL-leased readiness scheduler, Open Data dedupe/raw persistence, immutable-GRIB reuse across model releases, current-run/backfill commands, and idempotent 18-grid Open-Meteo hourly snapshot collection with raw JSON, canonical Parquet, provenance, manifest and fixed latest pointer. |
| `pipelines/weather/mlops.py` | Separate leased delayed-label worker: exports mature stored forecasts, requests exact bounded ERA5T references, persists immutable evidence, aggregates RMSE/MAE/Bias/Brier/CSI/ETS by lead/season/30-90-365-day windows, reports drift and opens only the 90/365-day research gates. It never trains or promotes automatically. |
| `pipelines/weather/model_release.py` | Fail-closed validation of the trusted local model package: release version, required files, checksums, features, targets and lead-time contract. |
| `pipelines/weather/candidate_inference.py` | Fail-closed V12–V14 runtime adapter: verifies signed files, recreates the exact base and 59-column rain-context feature contracts, runs all seven targets/rain heads and preserves physical/provenance guards. |
| `pipelines/weather/candidate_shadow.py` | Read-only RAW/active/candidate shadow runner for parsed forecasts or local GRIB; V14 requires every one of the 18 operational grid cells per issue/lead, and the export preserves direct event heads for ERA5 scoring without writing a forecast/release. |
| `pipelines/weather/validate_model_release.py` | Short command to validate the local model release before activating or registering it. |
| `pipelines/weather/validation.py` | Re-parses a persisted operational GRIB and writes auditable MOS negative-output, feature-compatibility and comparison CSVs without downloading, retraining or changing a release. |
| `pipelines/weather/skill_evaluation.py` | Recomputes leakage-safe historical TIGGE/ERA5 RAW, MOS and constrained-MOS metrics, lead/season/rainfall breakdowns and figures from the immutable test-prediction artifact. |
| `pipelines/weather/open_data_era5_evaluation.py` | Exports a read-only persisted Open Data forecast inventory, validates exact ERA5 GRIB and Google ARCO ERA5/ERA5T joins, reports continuous/amount-threshold/direct-event-head metrics at predeclared thresholds, issue/lead breakdowns and issue-block uncertainty, and computes limited P2-consistent ET0 sensitivity only for complete seven-target identities. |
| `pipelines/weather/agro_weather_evaluation.py` | Recomputes a paired FAO-56 daily ET0 sensitivity and source-bounded event metrics from the immutable TIGGE/ERA5 test predictions; it never trains, changes a release, derives irrigation volume, or treats Open Data IFS as scored. |
| `pipelines/rag_evaluation.py` | Offline, label-aware scorer for read-only Agro-RAG V2 retrieval runs. It computes Recall@k, precision@k, MRR and a separate no-gold unavailable rate; it never calls an LLM or mutates a data store. |
| `pipelines/weather/register_mlflow.py` | Import existing trained artifact into MLflow without retraining. |
| `pipelines/weather/release.py` | Verify/prepare the active artifact, prepare a signed immutable candidate package, and expose manual promote/status/rollback ledger operations; candidate preparation never changes runtime. |
| `pipelines/admin_worker.py` | Executes only allow-listed admin operations from PostgreSQL; never accepts shell text from the API. |
| `pipelines/knowledge/ingest.py` | PDF/DOCX/TXT/HTML extraction, OCR status, substantive chunks and Qdrant upsert; raw source is always retained. |
| `pipelines/knowledge/import_legacy_archive.py` | Deprecated legacy compatibility importer; the approval-aware corpus flow uses `import_crawled_corpus.py`. |
| `pipelines/knowledge/import_crawled_corpus.py` | Approval-aware importer for preserved corpus/archive manifests, raw/clean MinIO objects and isolated retrieval scopes. |
| `pipelines/knowledge/sync_archive_clean.py` | Explicit incremental synchronizer for `data/agri_rag/archive/clean/`; preserves manifest provenance when available, deduplicates by clean-content hash, retires removed files from retrieval and can resume queued embedding work. |
| `pipelines/knowledge/agro_rag_v2.py` | Explicitly confirmed V2 provision, narrow existing-collection payload-index update, source import, staged-evidence fact drafting and approved-fact publisher; validates three-scope contracts and reuses semantically identical stored extraction text before V2 storage writes. |
| `artifacts/weather/inference.py` | Supplied model inference code; never duplicated elsewhere. |
| `frontend/src/main.tsx` | React/Query client bootstrap. |
| `frontend/src/app.tsx` | Browser routes. |
| `frontend/src/services/api.ts` | The only frontend HTTP client; calls FastAPI only. |
| `frontend/src/hooks/use-api.ts` | TanStack Query hooks, including optional admin actor selection for the shared chat view. |
| `frontend/src/types/index.ts` | Backend-facing TypeScript types, including explicit V2 chat scope, dashboard-selected time window and V2 review queues. |
| `frontend/src/lib/utils.ts` | Shared Tailwind class-name utility. |
| `frontend/src/lib/weather-dashboard.ts` | Pure mapping of hourly/MOS records, Asia/Ho_Chi_Minh presentation, six-hour selection, conservative accumulation and daily trend helpers. |
| `frontend/src/components/layout.tsx` | Shared product topbar for customer and admin; admin uses a viewport-edge left menu with an expandable operations group on desktop and a drawer on smaller screens, with separate sessions, customer page link and admin logout. |
| `frontend/src/components/auth-shell.tsx` | Shared bright farm authentication shell used by both customer and administrator entry points. |
| `frontend/src/components/weather-intelligence-dashboard.tsx` | Responsive shared Weather dashboard: live Google Maps at the selected coordinate, crop profile, selected-hour forecast cards, plain-language readings, contextual assistant with role-aware chat and optional source-separated technical charts. |
| `frontend/src/components/weather-panel.tsx` | Customer-facing weather labels, safe unit presentation, chart/table and availability notices. |
| `frontend/src/components/hourly-weather-panel.tsx` | Separate hourly charts, deterministic event/ET0 insight cards, source attribution and data-availability notices. |
| `frontend/src/components/source-list.tsx` | Customer-facing source/citation rendering without internal IDs or retrieval scores; hidden when no source supports advice. |
| `frontend/src/components/location-picker.tsx` | Address/place search, explicit selection and browser current-location control. |
| `frontend/src/components/status.tsx` | Empty/error state components. |
| `frontend/src/components/brand.tsx` | Reusable Nông trại logo/wordmark for customer-facing entry points and the signed-in Weather header. |
| `frontend/src/components/ui/{button,card,input}.tsx` | Reusable action, surface and form primitives sharing the farm visual system, focus states and disabled behavior. |
| `frontend/src/pages/chat-page.tsx` | Crop/location/question workflow and structured advisory cards (summary, weather evidence, conditional actions, limits and sources). |
| `frontend/src/pages/landing-page.tsx` | Public Vietnamese product landing page: four meaningful full-viewport scenes cover the Living Weather Hero, Weather Intelligence, the three-step workflow, and the explicit scope/account entry point before customer access. |
| `frontend/src/components/motion.tsx` | Shared entrance, reveal, scroll-scene and scroll-story behavior; it honors reduced-motion on normal routes and permits the local-only Landing motion diagnostic override. |
| `frontend/src/components/living-weather-background.tsx` | Landing-only Canvas lifecycle: one always-on RAF loop, resize, DPR cap, debug state, cleanup, and the pinned story's current scroll-camera progress. |
| `frontend/src/components/living-weather-scene.ts` | Canvas 2D Living Weather scene: independently moving clouds, leaves, mist and sunlight plus depth-aware camera offsets driven by scroll without coupling them to ambient time. |
| `frontend/src/components/full-page-scroll-experience.tsx` | One RAF-throttled controller derives reversible 0–1 progress for four Landing scenes. Incoming pages open as opaque full-width curtains instead of a parked 50/50 split; reduced-motion desktop uses discrete page replacement and mobile uses document flow. |
| `frontend/src/components/pinned-scroll-experience.tsx` | Compatibility re-export for branches that still reference the former controller path; it delegates to the full-page implementation. |
| `frontend/src/pinned-scroll-experience.css` | Base pinned-stage and scene composition shared by the Landing transition. |
| `frontend/src/full-page-scroll-experience.css` | Scoped 500svh four-page handoff, opaque clip-path page openings, active-scene interaction control, reduced-motion jumps and responsive document-flow fallback. |
| `frontend/scripts/verify-landing-motion.mjs` | Chrome DevTools Protocol check for Landing ambient motion at timed checkpoints, Weather Preview hover, scroll response, mobile overflow and browser errors. |
| `frontend/scripts/verify-living-weather.mjs` | Canvas-specific Chrome DevTools Protocol visual check: pixel-sample changes at 0/5/15/30 seconds, Weather Preview hover, scroll story, mobile overflow, reduced-motion resting frame, and console errors. |
| `frontend/scripts/verify-pinned-scrollytelling.mjs` | CDP visual gate for full pages and in-transition checkpoints, reverse scroll, Canvas continuity, desktop/mobile layout, reduced-motion page replacement, clipping, overflow and browser errors. |
| `frontend/scripts/capture-full-page-scroll.mjs` | CDP screencast helper for recording a real forward four-page scroll and reverse handoff from the running desktop build. |
| `frontend/scripts/verify-unified-product-ui.mjs` | Chrome CDP visual check for customer/admin authentication and protected product shells at desktop and mobile widths without mutating real accounts. |
| `frontend/src/pages/customer-auth-page.tsx` | Customer sign-in and location-first registration: browser current location is the primary option, with address search and a transparent Binh Dinh forecast fallback. |
| `frontend/src/pages/admin-login-page.tsx` | Dedicated administrator sign-in screen; it never accepts a customer account. |
| `frontend/src/pages/weather-page.tsx` | Shared 3/7/15-day Weather and assistant entry: customer mode loads/persists the signed-in garden; admin preview mode reads a selected customer's saved location without modifying that account. |
| `frontend/src/pages/documents-page.tsx` | Customer-facing, advisory-ready source catalogue. |
| `frontend/src/pages/conversations-page.tsx` | Customer-facing conversation history screen. |
| `frontend/src/pages/admin-page.tsx` | Admin control centre, real chat-pipeline test form, answer/trace tabs, status cards and allow-listed operations. |
| `infra/backend.Dockerfile` | CPU-only backend image. |
| `infra/pipeline.Dockerfile` | CPU-only worker image with the pinned inference environment. |
| `infra/mlflow.Dockerfile` | MLflow server image with PostgreSQL-compatible SQLAlchemy/driver pins. |
| `infra/frontend.Dockerfile` | Production Vite build and nginx frontend image. |
| `infra/nginx.conf` | Frontend SPA fallback, same-origin reverse proxy, keepalive, security headers, connection/rate limits and explicit 429 overload response. |
| `infra/nginx-main.conf` | Non-root Nginx process configuration, `/tmp` PID and gzip policy. |
| `infra/k8s/production.yaml` | Production template: migration Job, two API/frontend replicas, HPA/PDB, TLS ingress and singleton leased Weather scheduler. |
| `infra/k8s/secret.example.yaml` | Secret key-name contract with placeholders only; never apply or commit real values. |
| `infra/load/k6-production.js` | Repeatable load/SLO gate for Weather overview and safe Chat admission shedding. |
| `compose.yaml` | Service names, health/dependency topology and environment-only configuration. |
| `.dockerignore` | Keeps secrets, generated data, caches and frontend dependencies out of image context. |
| `frontend/vercel.json` | Vercel SPA rewrite for React Router direct visits. |
| `docs/deploy_vercel.md` | Vercel deployment instructions; no deployment is performed by the repository. |
| `docs/design/MOTION_SYSTEM.md` | Shared rules for selecting, implementing, reducing, and visually verifying ambient, entrance, scroll, interaction, and data motion. |
| `docs/architecture/request_to_response.md` | Báo cáo kiến trúc duy nhất, có sơ đồ dữ liệu chi tiết: Weather/RAG chuẩn bị và một câu hỏi từ input đến output, cùng Docker, MLOps và monitoring. |
| `docs/architecture/assets/*.svg` | Ảnh sơ đồ tĩnh được nhúng vào báo cáo kiến trúc; hiển thị được cả khi trình xem Markdown không hỗ trợ Mermaid. |

`__init__.py` package files only expose the adjacent module. Archived files are not loaded by the active system; see [docs/file_layout.md](docs/file_layout.md) for their move record and intent.

## Run locally with Docker

Prerequisites: Docker Desktop running, then copy—not append—the template:

```powershell
Copy-Item .env.example .env
# Edit .env: replace CHANGE_ME values and set GEMINI_API_KEY.
docker compose up --build -d
```

Open `http://localhost:8080`; API docs are at `http://localhost:8000/docs` and MLflow at `http://localhost:5000`. `/health` is a liveness response; `/ready` checks PostgreSQL and, when enabled, Redis connectivity. The first PostgreSQL startup creates a separate `mlflow` database. Persistent named volumes hold PostgreSQL, Qdrant and MinIO state; Redis is intentionally disposable cache/control state.

Start a worker container only when doing a heavy task:

```powershell
docker compose --profile workers up -d pipeline
```

For continuous Weather collection, start the dedicated scheduler and the
admin operation worker. This does not train or promote a model:

```powershell
docker compose --env-file .env --profile workers up -d weather-scheduler admin-worker
docker compose --env-file .env --profile workers logs -f weather-scheduler admin-worker
```

Optional scale/observability profiles are explicit and do not change the active Weather model:

```powershell
# OTLP traces for local diagnosis; set OTEL_ENABLED=true before recreating backend.
docker compose --env-file .env --profile observability up -d tempo grafana

# Start TEI only for a retrieval-parity test. Do not set EMBEDDING_SERVICE_URL
# until query/passage prefixes, dimension and Qdrant ranking pass.
docker compose --env-file .env --profile scale up -d embedding
```

Production rollout uses immutable image digests and managed PostgreSQL, Redis,
Qdrant and S3 endpoints supplied through an external Secret. `DATABASE_URL`
must point to the managed pooler/PgBouncer endpoint; the HPA connection budget
is bounded and must leave capacity for migration/scheduler/worker sessions. `replace-me` and
`agro.example.vn` in the template are deliberately non-deployable placeholders:

```powershell
# 1. Render/validate after CI substitutes image digests and the real host.
kubectl apply --dry-run=server -f infra/k8s/production.yaml

# 2. Run/observe the migration Job before rolling API pods.
kubectl apply -f <rendered-migration-job.yaml>
kubectl -n agro-weather wait --for=condition=complete job/backend-migration --timeout=5m

# 3. Apply deployments/services/ingress, then execute the load gate.
k6 run -e BASE_URL=https://<staging-host> infra/load/k6-production.js
```

Do not apply `infra/k8s/secret.example.yaml`; create the `agro-weather-runtime`
Secret through the deployment platform. The next production gate is not more
feature code: it is a staging cluster run proving ingress TLS/auth, HPA behavior,
pod termination, Redis loss, provider outage, database/object-store restore and
the k6 thresholds. A public go-live is blocked until those checks have evidence.

After an admin uploads a forecast in the UI/API, run its returned job ID:

```powershell
docker compose exec pipeline python -m pipelines.weather.import_forecast --job-id <JOB_ID>
```

After document upload, run:

```powershell
docker compose exec pipeline python -m pipelines.knowledge.ingest --document-id <DOCUMENT_ID>
```

To register the supplied model and its real local metadata/metrics in MLflow:

```powershell
docker compose exec pipeline python -m pipelines.weather.validate_model_release
docker compose exec pipeline python -m pipelines.weather.register_mlflow
```

The worker image contains the model's separate pinned environment (`scikit-learn==1.6.1`). Keep `artifacts/weather/weather_correction.joblib` in the local workspace: it is deliberately ignored by Git and is not downloaded or replaced by a fake model. The active worker validates `configs/weather_model_release.json`, `checksums.json`, model feature/target/lead-time compatibility and scikit-learn version before it loads the trusted local artifact.

### Replace a weather model after future training

The running pipeline is model-agnostic only within the established inference contract. To activate a future trained model, replace the local trusted artifact package under `artifacts/weather/` with compatible `weather_correction.joblib`, `model_spec.json`, `inference.py`, `requirements-inference.txt` and regenerated `checksums.json`; advance the same release ID in `configs/weather_model_release.json` and `WEATHER_MODEL_VERSION`; then rebuild the `pipeline` and `weather-scheduler` services, run `validate_model_release`, and register the release in MLflow. A checksum, version, feature, target, horizon or scikit-learn mismatch fails before any forecast is written. Retraining itself is intentionally outside the operational worker.

For a complete local service check, use the actual Compose service names above (not guessed container names):

```powershell
docker compose --profile workers up --build -d
docker compose ps
docker compose logs --tail=100 backend pipeline mlflow
docker compose exec -T postgres psql -U <POSTGRES_USER> -d <POSTGRES_DB> -c "select version_num from alembic_version;"
docker compose exec -T pipeline python -m pipelines.weather.register_mlflow
```

Use a real `.env` only; `CHANGE_ME` is never a credential. The local verification environment used a separate ignored credential file and is not a deployment configuration.

## Local development and checks

Backend dependencies are in `backend/requirements.txt`; worker/model dependencies are in `pipelines/requirements.txt`. The model requirements are also preserved verbatim in `artifacts/weather/requirements-inference.txt`.

```powershell
# Backend (after a matching environment is installed)
$env:PYTHONPATH = "$PWD\backend;$PWD"
uvicorn app.main:app --reload --app-dir backend

# Frontend
Set-Location frontend
npm ci
npm run dev

# Checks
python -m pytest -q tests
cmd /c npm run typecheck
cmd /c npm run build
python -m compileall -q backend pipelines artifacts
docker compose --env-file .env.example config
```

### Forecast giờ Open-Meteo

`GET /api/weather/hourly?latitude=<lat>&longitude=<lon>&hours=72` lấy forecast giờ (72 giờ mặc định, tối đa 168) với `timezone=Asia/Ho_Chi_Minh`; `GET /api/weather/overview` trả MOS, hourly và trường `resolution`. Thời gian nội bộ là UTC. `precipitation` và ET0 là tổng của giờ liền trước, `shortwave_radiation` là trung bình của giờ liền trước; nhiệt độ/RH/gió/VPD là instant. Không cộng `precipitation` với `rain` hoặc `showers`.

`resolution` dùng hourly làm nguồn thời điểm gần và chuyển sang MOS 6 giờ sau
horizon hourly. Nó chỉ đối chiếu hai nguồn khi có đúng sáu interval giờ phủ trọn
cùng block MOS: mưa được cộng theo interval thật, bức xạ giờ được đổi từ `W/m²`
sang `J/m²`, còn nhiệt độ/gió so tại valid time cuối block. Không chia `tp`/`ssr`
6 giờ thành giờ giả, không gọi Open-Meteo là MOS-corrected, và không coi chênh
lệch hai forecast là forecast verification. Chat và trace dùng cùng route này.

The scheduler also persists one immutable hourly snapshot for all 18
acquisition cells after each eligible 00/12 UTC cycle. Each grid directory
contains `raw.json.gz`, `canonical.parquet` and `provenance.json`; a complete
cycle contains `manifest.json`, and
`weather/hourly/open-meteo/latest.json` points to only the latest complete
manifest. Admin reads that fixed pointer and never lists the bucket. A bounded
manual/idempotent collection can be run without downloading Open Data again:

```powershell
docker compose --env-file .env --profile workers run --rm weather-scheduler `
  python -m pipelines.weather.operational hourly-snapshot
```

Open-Meteo remains a separate hourly forecast product and is never passed
through the TIGGE-trained six-hour MOS model.

### Weather MOS P0 validation status

The 2026-11-02 persisted Open Data IFS run was replayed idempotently from its
MinIO object after adding an explicit, auditable zero-lower-bound guard for
only `tp` and `ssr`. The guard retains the raw value, unguarded prediction,
correction and reason in PostgreSQL quality metadata; it does not clip signed
`str` or wind components and does not modify the model artifact/release. The
replayed API context is complete with no negative final `tp`/`ssr` responses.

This is a physical-validity repair, **not** a proof of forecast skill. The
Open Data IFS operational product remains a transition from the historical
TIGGE training product. A direct ERA5 check now has 2,430 exact pairs per
target from five Open Data runs for all seven targets. Aggregate RMSE is lower
after MOS for every target in that short October cohort, but rain false alarms
increase markedly: MOS calls 2,428/2,430 six-hour intervals rainy at 0.1 mm
while ERA5 has 1,611. Several target/lead combinations regress, including
`ssr`; issue-block uncertainty remains descriptive because there are only five
correlated forecast issues. It is therefore not a release-skill PASS.
See [Open Data MOS versus ERA5](docs/weather/mos_validation/OPEN_DATA_MOS_VS_ERA5.md), [Weather MOS root-cause and revalidation](docs/weather/mos_validation/MOS_ROOT_CAUSE_AND_REVALIDATION.md), the generated CSVs in
`docs/weather/mos_validation/`, and the [validation runbook](docs/weather/mos_validation/MOS_VALIDATION_RUNBOOK.md).

### Weather source-validity audit (2026-11-05)

The full audit found that a small number of negative six-hour `tp`/`ssr`
inputs were produced while differencing otherwise valid cumulative Open Data
GRIB fields.  The importer and GRIB adapter now reject missing/non-finite
messages, enforce the exact six-hour interval contract, and retain the two
packing errors, packing type, bits-per-value, original cumulative values, raw
de-accumulated value, processed value and QC class in provenance. For
non-negative `tp`/`ssr`, only values within the **sum of the two packing-error
bounds** are treated as ambiguous zero; an interval below that bound fails
closed. This handles both small false-negative and false-positive intervals.
Signed `str` and wind components remain unclipped. A non-GRIB/tabular negative
accumulation is rejected because it has no packing evidence. The API labels and
response-clamps legacy rows only; it does not rewrite stored forecast values.
New observability gauges separate source constraints, output constraints, and
invalid legacy source values.

This source change is regression-tested but is not in the currently running
container image until an explicitly approved rebuild/deployment.  Therefore
the retained Open Data metrics remain a pre-source-guard historical cohort,
not validation of a newly promoted release.  The artifact cannot currently be
retrained or reproduced safely because the joint-model training code and frozen
feature data are absent.  See the gate-by-gate evidence and remediation status
in [Weather System Full Audit and Remediation](docs/weather/WEATHER_SYSTEM_FULL_AUDIT_AND_REMEDIATION.md).

### Seven-target Weather MOS candidate / Kaggle handover

`training/kaggle_weather/` is a standalone, candidate-only training package
for all seven Weather targets from the retained TIGGE--ERA5 Gold Parquet rows. It preserves the 15 retained
meteorological predictors and adds deterministic calendar/solar features, validates
`correction = ERA5 - RAW`, partitions by issue time with a 360-hour embargo,
and keeps frozen historical test predictions out of training. Training now has
three explicit gates: a 10,000-row-per-target `smoke`, a
250,000-row-per-target `pilot` that compares bounded learning-rate/tree
candidates without reading test, and `full`, which fits only the pilot winners
on every training row before opening test once. Target-scoped Parquet loading
replaces the former simultaneous 22.7-million-row in-memory copies, and the
smoke cap now applies to every target rather than only `tp`. Cyclic issue-time
features are derived without future information. The precipitation candidate
trains validation-selected separate correction models for `2t`,
`2d`, `10u`, `10v`, `ssr`, `str` plus a two-stage `tp` amount model and four
calibrated exceedance heads at 0.1/1/5/10 mm per six hours. V11 projects these
probabilities to be non-increasing with threshold and enforces nested binary
decisions. Rain model choice, probability calibration and probability-threshold choice use separate
chronological validation blocks. The remediated candidate additionally compares
tail-weighted and quantile rain-amount models, evaluates correction calibration
for all six continuous targets on separate fit/check validation blocks, and
sets `ssr` to zero only for six-hour
intervals that are wholly below the astronomical horizon. It reports RAW/candidate
continuous metrics by target/lead/month/radiation regime and rain metrics at
0.1/1/5/10 mm/6 h; heavy-rain strata with no events are `NOT_VALIDATED`.
Local post-run evaluation can additionally join the existing MOS on the exact
same issue/lead/grid cohort. When that baseline is another candidate artifact,
the evaluator uses its stored rain decision heads instead of incorrectly
reconstructing events from the continuous amount. It writes an
all-seven-target comparison and an explicit no-regression gate; branches kept
numerically equal to the baseline pass no-regression instead of being marked as
failed merely because they did not change.
Calibration is retained only when RMSE and MAE improve on an untouched check
block; coupled validation additionally protects wind speed (`10u/10v`), RH
(`2t/2d`) and net radiation (`ssr/str`). Final evaluation emits derived-field
metrics, lead/month regression inventories and issue-cluster bootstrap
intervals for all seven targets.
The package also generates report-ready figures for aggregate skill, every
target by lead, monthly skill, derived fields and issue-cluster bootstrap, plus
pilot/full validation-selection diagnostics. The scientific basis, formulas,
engineering choices and interpretation limits are recorded in
[`METHODOLOGY_AND_METRICS.md`](training/kaggle_weather/METHODOLOGY_AND_METRICS.md).

No full model training runs locally. The package includes a runnable Kaggle
notebook, manifest/smoke exporter, training/evaluation code and independent
artifact verifier. It neither registers nor promotes a release. Follow
[the Kaggle handover](training/kaggle_weather/README.md); current checkpoint is
**READY_WITH_KNOWN_SOURCE_GAPS**: the materialized cohort has 99 monthly Gold
partitions, 22,689,758 rows and spans 2018-01..2026-06. Only `2018-12`,
`2019-02` and `2019-12` are absent; the first lacks pressure-level inputs, the
second has no local TIGGE source, and the third has a wrongly dated 500-hPa
file. `training/kaggle_weather/materialize_gold.py`
is the active, fail-closed raw-GRIB-to-Gold materializer: it checks issue/valid
times, grid, all 15 features, ERA5 hourly-to-6-hour matching and packing-aware
accumulation QC, and refuses to overwrite an existing Gold partition. Raw file
presence is not successful materialization. Invalid forecast/grid samples are
excluded with QC counts across all seven targets, never imputed. The V10 upload
archive was used for the completed Kaggle smoke, pilot and full run. Its
checksums and runtime were verified with the declared scikit-learn 1.6.1, and
it contains 3,958,836 test predictions (565,548 for each of seven targets).
That V10 release gate remained **CANDIDATE_BLOCKED_NOT_REGISTERED** and V10 was
never activated; the current limited-operational release described below is V12.

On the exact 2025-01-16..2026-06-30 cohort, V10 lowers both RMSE and MAE versus
RAW and the existing MOS for all seven targets. RMSE/MAE skill versus existing
MOS is: `10u` 4.69%/5.72%, `10v` 2.05%/3.38%, `2d` 2.22%/4.32%, `2t`
9.47%/10.11%, `ssr` 5.42%/9.43%, `str` 3.99%/4.83% and `tp` 3.99%/5.94%.
Issue-cluster bootstrap intervals for aggregate RMSE skill versus existing MOS
are above zero for every target. Wind speed, relative humidity and net
radiation also improve both metrics; the astronomical full-night SSR guard
passes with numerically zero candidate RMSE. Thus V10 fixes the aggregate `2d`
and `tp` metric regressions seen in V9.

The remaining blocker is event quality, not omission of temperature, wind or
radiation. At 0.1 mm/6 h, V10 CSI is 0.605 versus RAW 0.599, but ETS falls to
0.212 versus RAW 0.324 because frequency bias is 1.551 and there are 170,452
false alarms. At 10 mm/6 h, CSI/ETS are 0.156/0.149 versus RAW 0.184/0.170;
POD is 0.188 and frequency bias 0.388, so heavier events are underforecast.
The fixed 1 and 5 mm event gates pass. Rain RMSE also regresses materially at
18, 42, 66 and 90 h despite improving in aggregate. These machine-generated
results are in
`data/weather/candidate_artifacts/full_v10_20261107/evaluation_with_previous/`.
V10 uses validation-only component-wise coupled calibration, deterministic NWP
physical diagnostics, and validation-selected log/quantile/Poisson hurdle-rain
models and routes; the test gate was not weakened after seeing these results.
V11 has now been trained and evaluated on 565,548 rows per target. All seven
continuous targets, the three coupled derived fields, and astronomical
full-night SSR pass against RAW and the operational MOS. The overall candidate
remains blocked: its globally selected rain decision thresholds underforecast
5/10-mm events across the multi-season development cohort (frequency bias
0.624/0.455), although the calibrated probabilities and several ETS results
improve. The imported artifact and comparisons against operational MOS and V10
are under `data/weather/candidate_artifacts/full_20261108_v11/`.

V12 changes only this evidenced failure: probability calibration remains in
Jul--Sep 2024, while event thresholds are selected across all other validation
months; validation then selects either RAW or `calibrated_head OR RAW`, and a
route is eligible only when neither CSI nor ETS regresses against RAW at any of
the four thresholds. V12 also addresses the measured `tp` amount regressions at
18/42/66/90 h: validation selects a candidate/RAW blend independently for each
lead, and accepts it only when both RMSE and MAE do not regress against RAW.
The six non-rain continuous branches, features and physical guards remain
unchanged because their aggregate paired-bootstrap and coupled-field gates
already pass; isolated strata remain reported rather than silently optimized
against the development test. The audited code archive is
`data/training/kaggle_upload/weather_mos_candidate_code_v12.zip`, SHA-256
`83035939FDE64C6E40788C4C3B2A85CD074B7908A7859B56A533311C1EFF0931`.
Every code version now carries a mandatory machine-readable `version_change`
contract: previous/new model, exact scientific basis, expected metrics,
no-regression metrics, and actual evaluation status. Packaging fails when this
contract is incomplete, and the Kaggle Notebook prints it before training.

V12 full returned from Kaggle and was evaluated before activation.
The historical development cohort contains 565,548 rows per target (3,958,836
predictions total): all seven continuous targets and the coupled wind/RH/net-
radiation checks beat RAW and the operational baseline, while unrestricted
rain-decision use remains blocked by rain-event trade-offs. V12 was also inferred directly
from five retained ECMWF Open Data GRIB runs and paired to ERA5/ERA5T: 2,430
pairs per target at leads 6–186 h. Aggregate RMSE skill versus re-parsed RAW is
positive for all seven targets (15.54%–54.01%), but bad lead bins remain and the
five late-October issues do not validate seasonality, heavy rain, or the 15-day
horizon. MLflow registration remains separate from local activation; details and source-QC provenance
are in [the Open Data MOS–ERA5 report](docs/weather/mos_validation/OPEN_DATA_MOS_VS_ERA5.md).
The verified runtime package is
`data/weather/candidate_artifacts/runtime_releases/weather-mos-v12-72cfbbc2488f`;
its manifest signs the models, calibrators, spec, route/lead selections, smoke
fixture and adapter. A 2,000-row pinned-environment smoke and the current import
pipeline contract pass for all seven targets. Read-only shadow inference has
also run on all 37,800 rows from the five retained Open Data issues. Re-exporting
that shadow result through the standard ERA5 evaluator reproduces all 17,010
matched target-pairs and the V12 aggregate metrics to numerical tolerance. This
proves adapter parity, not seasonal forecast stability, and does not relax the
gates for unrestricted rain-decision use. On 2026-11-09 the operator explicitly
activated this signed V12 package in **limited operational** mode: it supplies
seven-target continuous corrections, its rain-event decision route is forced to
RAW, probabilities are advisory only, and automatic irrigation deferral remains
disabled. Historical runs are not rewritten; new/reprocessed runs carry model
version `weather-mos-v12-72cfbbc2488f`.

Prepare the exact same package idempotently and run a future local shadow GRIB
without registering or persisting the candidate:

```powershell
python -m pipelines.weather.release prepare-candidate `
  --artifact-dir data/weather/candidate_artifacts/full_20261108_v12

python -m pipelines.weather.candidate_shadow `
  --input <retained-open-data.grib2> `
  --candidate-dir data/weather/candidate_artifacts/runtime_releases/weather-mos-v12-72cfbbc2488f `
  --output-dir data/weather/candidate_artifacts/<issue>/shadow
```

Use the resulting `candidate_evaluator_forecasts.csv` with
`pipelines.weather.open_data_era5_evaluation` only after the matching ERA5/ERA5T
times exist. The shadow summary is labelled disagreement-only when no reference
is supplied; it must not be reported as accuracy.

Long-term Weather operation now follows
[`configs/weather_mlops_policy.yaml`](configs/weather_mlops_policy.yaml) and the
[Weather MLOps plan](docs/weather/WEATHER_MLOPS_LONG_TERM_PLAN.md). Collection is
twice daily, ERA5T labelling is daily, final ERA5 reconciliation is monthly, and
candidate eligibility is checked monthly. HGB is fully retrained from an
immutable dataset snapshot rather than “fine-tuned” or retrained every day.
The same policy treats Open-Meteo hourly as a separate forecast product: runtime
uses it for near-term timing, while future hourly correction requires its own
stored forecast snapshots and matched hourly references. The existing six-hour
MOS is never interpolated into that hourly product.
Research recalibration may start after 90 label-complete issue days; the first
Open-Data-specific full candidate requires at least 365 complete issue days/730
runs and all 12 calendar months. The operational 18-point rectangle covers all
16 old-Bình-Định polygon-intersecting cells plus two buffer cells; a regression
test derives this from coordinates instead of trusting the legacy audit flag.
It reuses the existing Gold Dataset and Notebook; the notebook now defaults to
one `RUN_STAGE='all'` pass that stops on smoke failure and otherwise runs
smoke--pilot--full sequentially in the same Kaggle session. The 2025--2026 test has
already informed V10/V11/V12 design, so it is a development benchmark for V12; an
independent release claim requires a future prospective Open Data--ERA5/ERA5T
cohort, not a renamed old holdout or a weakened gate.

The previous `tigge_era5_correction_kaggle.zip` is an incomplete 2018--2023
data-only handover (67 monthly files), not a valid input to the current
candidate configuration. The active handover has two generated,
integrity-checked archives: the latest versioned `weather_mos_candidate_code_*.zip` and, only after
available Gold validation, `weather_mos_gold_2018_2026_06_known_gaps.zip`. The generator
`training/kaggle_weather/package_for_kaggle.py` refuses to package missing
months other than explicitly declared `2018-12`, `2019-02` and `2019-12`, and refuses to
overwrite an existing archive. Its exact local layout and Kaggle
steps are documented in [the Kaggle handover](training/kaggle_weather/README.md).

P1 re-evaluated the retained chronological 2023 TIGGE/ERA5 test-prediction
artifact directly (2,759,400 rows). Aggregate continuous RMSE is lower for MOS
than RAW TIGGE for all seven targets in that historical domain, but the
rain-event CSI/ETS trade-off and `ssr` lead-specific failures remain visible in
the published metrics. This does **not** establish durable skill for Open Data
IFS: the aligned operational reference is still a limited five-run, late-October
sample, including ERA5T for accumulated fields. See
[P1 Forecast Skill Evaluation](docs/weather/mos_validation/P1_FORECAST_SKILL_EVALUATION.md) before interpreting a Weather result as more than local-demo/research evidence.

P2 reuses that exact frozen historical artifact to assess the limited
agro-weather consequence of forecast error. A standard-pressure FAO-56 daily
ET0 sensitivity calculation has lower historical TIGGE/ERA5 RMSE for
constrained MOS than RAW (0.792 vs 0.944 mm/day; 91,980 complete local forecast
days), but this is not field ET0, Open Data IFS skill, ETc, irrigation volume
or crop-outcome evidence. Rain-presence detection has higher POD but more false
alarms and lower CSI, so it is not used to automatically defer irrigation.
Published V2 facts permit only transparent general reference comparisons where
their source actually supports them; age/stage and soil-water inference remain
blocked. See [P2 Agro-Weather Scientific Evaluation](docs/agro_weather/P2_AGRO_WEATHER_EVALUATION.md), its [ET0 CSV](docs/agro_weather/P2_et0_comparison.csv),
[event CSV](docs/agro_weather/P2_risk_event_metrics.csv), [crop scenarios](docs/agro_weather/P2_crop_scenarios.csv), and [related work](docs/agro_weather/P2_related_work.md).

P3 evaluates the published V2 RAG release separately from P0–P2. Its 14-case
Vietnamese dataset and live read-only retrieval run confirm V2 scope/status
filters and no V1 fallback, but the relevance labels are provisional and broad
general facts still expose topic-coverage gaps. The current chat interface does
not expose controlled Gemini-only or Gemini+Weather baseline modes, and the
available Gemini cohort includes a provider deadline timeout; therefore P3
does **not** claim that RAG improves answer quality or that agronomic advice is
safe. See [P3 RAG & Advisory Evaluation](docs/rag_evaluation/P3_RAG_ADVISORY_EVALUATION.md), the [question dataset](docs/rag_evaluation/P3_question_dataset.csv), [retrieval metrics](docs/rag_evaluation/P3_retrieval_metrics.csv), [answer metrics](docs/rag_evaluation/P3_answer_metrics.csv), [baseline comparison](docs/rag_evaluation/P3_baseline_comparison.csv), and [related work](docs/rag_evaluation/P3_related_work.md).

P4 repaired the reproducible P3 failure modes without changing the Weather
release, V1, or fact-review state: a vector hit now needs a matching advice
topic before it can reach generation, general facts are reference-only, and
Gemini timeout/provider-unavailable outcomes are no longer labelled as missing
knowledge. The active suite passed **141 passed, 1 skipped** and the frontend
production build passed. This is still only **PARTIAL local-demo readiness**:
the final MOS call was partial, visual browser QA was unavailable, a controlled
Gemini A/B/C cohort did not finish, and no agronomist or field labels exist.
See [P4 End-to-End Evaluation](docs/system_evaluation/P4_END_TO_END_EVALUATION.md).

P5 consolidates P0–P4 for thesis writing without promoting any technical PASS
to an agronomic claim. The reproducible weather findings remain limited to the
frozen historical TIGGE–ERA5 experiment; V2 RAG results remain source/scope
and runtime evidence, not a demonstrated Gemini baseline improvement or field
benefit. See [P5 Research Synthesis](docs/thesis_evaluation/P5_RESEARCH_SYNTHESIS.md),
[experimental tables](docs/thesis_evaluation/EXPERIMENTAL_RESULTS_TABLES.md),
[validity threats](docs/thesis_evaluation/LIMITATIONS_AND_THREATS_TO_VALIDITY.md),
and the [final evidence checklist](docs/thesis_evaluation/FINAL_EVIDENCE_CHECKLIST.md).
The supporting literature metadata and claims were independently rechecked in
[Reference Verification Report](docs/thesis_evaluation/REFERENCE_VERIFICATION_REPORT.md);
this documentation-only correction does not alter P0–P4 data or results.

Insights chỉ mô tả rain interval boundaries, cực trị forecast, gió 10 m, RH/VPD, bức xạ và tổng ET0 ngày. Chúng không phải ngưỡng stress theo tuổi, không suy ra độ ẩm vùng rễ, ETc hay lượng tưới. `HOURLY_WEATHER_*` trong `.env.example` cấu hình endpoint, TTL, timeout, retry, rate limit và tiêu chí `rainy hour`; không đặt credential. Giữ Open-Meteo attribution trên UI. Endpoint free chỉ phù hợp prototype nghiên cứu/phi thương mại; triển khai thương mại phải dùng gói/điều khoản phù hợp của nhà cung cấp.

## Current status

**Snapshot 16/11/2026:** Weather V14 limited operational; user-facing V2 reference advisory/PDF functionally verified; expert validation pending; curated not activated. Xem [bảng đầu README](#trạng-thái-và-bằng-chứng-mới-nhất) và [nghiệm thu](docs/agro_rag/AGRICULTURAL_ACCEPTANCE_REPORT.md) cho số liệu hiện tại.

- Weather: P1/P2 đã đánh giá cohort lịch sử; V14 có cohort Open Data–ERA5T ban đầu nhưng rain-event decision còn bị giới hạn. V15/V17 bị chặn; V18 chưa train. Không tự promotion.
- RAG: năm cây đi V2 trên giao diện; reference và published tách gate, V1 được bảo tồn; source/status/review history giữ nguyên.
- Tư vấn: input cây/tuổi/mốc/vị trí → Weather + knowledge gate → engine → nguồn và exact response → history/PDF. Chưa có lượng tưới/ETc/field outcome hoặc điểm chuyên gia.
- Production: local Docker đã kiểm; staging cluster, restore/failover/load/security review vẫn là công việc tiếp theo.

Các biên bản nghiên cứu Weather, P3/P4 và các lượt trước giữ phạm vi dữ liệu/ngày chấm riêng. Báo cáo tổng quan tổng hợp chúng cùng luồng hiện tại, không gán kết quả nghiên cứu lịch sử cho một model/cohort mới.
## Project rules retained

## Nguồn dữ liệu vận hành và contract

### Weather: current forecast, không dùng TIGGE lịch sử

Model supplied was trained on the historical `tigge-forecasts` contract:
ECMWF origin `ecmf`, control forecast `cf`, 0.25 degree grid over
`[14.75, 108.75, 13.50, 109.25]`, leads 6..360 by 6 hours, and these 15
features: `2t`, `2d`, `10u`, `10v`, `sp`, `tcc`, `tcw`, `tp`, `ssr`, `str`,
`t/q/u/v@850 hPa`, and `gh@500 hPa`.  Targets are `10u`, `10v`, `2d`, `2t`,
`ssr`, `str`, and `tp`; the correction target used in training was
`ERA5 - TIGGE`.  ERA5 is verification/training data only and is never a
future-inference input.

TIGGE is not the operational source: its public delivery is delayed, so a
historical TIGGE object must never be represented as a current forecast.
The operational candidate is explicitly named
`ecmwf_open_data_ifs_control`: ECMWF Open Data IFS medium-range control
(`class=od`, `stream=oper`, `type=fc`, model `ifs`, resolution `0p25`).  This
is a product transition (`TIGGE ecmf/cf` to Open Data `oper/fc`), not a hidden
substitution.  Every downloaded run is field/step/unit/grid checked before
model inference.  A statistical back-test for this product transition remains
required before forecasts are used for real agronomic decisions.

The scheduler considers only 00Z and 12Z runs.  It polls every 900 seconds by
default and waits at least 540 minutes after a run before trying its complete
0..360-hour payload.  The latter is a conservative availability window for
the 360-hour tail.  It has three bounded attempts by default, deduplicates a
ready `(run_time, source, model, processing)` tuple, and writes both original
Open Data GRIB component files and the combined import GRIB into MinIO.  ECMWF
Open Data rejects server-side `area`; therefore the raw objects retain native
global messages and the worker selects exactly the established local 0.25
degree points after proving that every expected point is present.  It never
interpolates, fills a missing feature, or uses an arbitrary six-hour pair for
an accumulated field.  `tp` is converted from the documented Open Data `m`
to the model's canonical `kg m**-2` only through the explicit source profile;
manual GRIB upload receives no such conversion.

Start the serving workers first. The forecast scheduler must remain independent
from delayed CDS/ERA5T work:

```powershell
docker compose --profile workers up -d pipeline weather-scheduler
docker compose logs -f weather-scheduler

# One eligible/latest run, or an explicit operational reprocess.
docker compose exec pipeline python -m pipelines.weather.operational run
docker compose exec pipeline python -m pipelines.weather.operational run --run-time 2026-10-23T00:00:00Z --reprocess

# Backfill is explicit; Open Data retention may make old runs unavailable.
docker compose exec pipeline python -m pipelines.weather.operational backfill --start 2026-10-22T00:00:00Z --end 2026-10-23T12:00:00Z

# Collect/replay only the separate hourly product; this does not run MOS.
docker compose --env-file .env --profile workers run --rm weather-scheduler python -m pipelines.weather.operational hourly-snapshot
```

The Open Data snapshot key now includes the issue time and SHA-256 of the
combined source. Component objects, combined GRIB and `manifest.json` are
write-once: an identical retry is accepted and a conflicting rewrite is
rejected. PostgreSQL stores the hot forecast values and source hash; MinIO/S3
stores the large immutable source/evaluation objects.

Enable delayed MLOps only after the additive migration is applied and
`CDS_API_KEY` is available in the ignored runtime `.env`/secret store:

```powershell
# Schema only; this command does not download reference data or train a model.
docker compose --env-file .env run --rm backend alembic upgrade head

# Safe read-only control status. It remains disabled by default.
docker compose --env-file .env --profile workers run --rm weather-mlops `
  python -m pipelines.weather.mlops status

# After setting WEATHER_MLOPS_ENABLED=true and CDS_API_KEY in the runtime secret:
docker compose --env-file .env --profile workers up -d weather-mlops
docker compose --env-file .env logs -f weather-mlops

# One idempotent cycle for operator verification. At most one mature issue is
# labelled by default; retries use the durable PostgreSQL ledger.
docker compose --env-file .env --profile workers run --rm weather-mlops `
  python -m pipelines.weather.mlops cycle
```

For every active Open Data issue, the worker waits for the policy's complete
15-day-horizon + ERA5T latency (20 issue-days), then matches all seven targets
by exact valid time, 0.25° grid and six-hour accumulation interval. It stores
MAE/RMSE/Bias/RMSE skill plus rain Brier/CSI/ETS evidence, 30/90/365-day
windows, lead/season strata and explicit insufficient-data states. A 90-day
cohort permits only a recalibration experiment; a full Open-Data-specific
candidate requires 365 label-complete issue-days, 730 runs and all 12 calendar
months. Neither gate starts training or changes the active release.

`pipelines/weather/open_data.py` is the bounded three-group downloader;
`pipelines/weather/operational.py` owns readiness, retry, duplicate handling,
content-addressed MinIO raw persistence, backfill, hourly snapshot persistence
and serving-scheduler lifecycle. `pipelines/weather/mlops.py` owns delayed
ERA5T labels, metrics/drift and research eligibility in a separate process.
The existing admin
upload endpoint and `pipelines.weather.import_forecast` remain available for
manual verification/imports.

### RAG: preserved crawl and locally enabled archive-clean retrieval

The local ignored crawl is read-only input, never regenerated by this project.
It contains 210 corpus-manifest rows: 95 successful clean-text extractions,
13 content duplicates and 102 extraction failures.  The later archive review
maps all 95 successful corpus rows to **1 `APPROVED`** and **94 `REVIEW`**
records.  The importer reads the original crawl schema and preserves supplied
source ID, URLs, title, publisher, extraction method/status, source tier,
authority, content fit and original manifest hash; it does not manufacture
page, publication-date, crop, or source metadata.

`pipelines/knowledge/import_crawled_corpus.py` remains the provenance-aware
approval importer.  Separately, the explicit
`pipelines/knowledge/sync_archive_clean.py` command scans only
`data/agri_rag/archive/clean/`.  Every readable, non-empty source in that
directory is enabled with `retrieval_scope=archive_clean`; this means *allowed
by the current local configuration*, not approved by an expert.  The
synchronizer reuses documents by exact clean-content hash, retains the local
relative path plus supplied title/URL/source ID metadata, and writes only
new/changed content to MinIO/PostgreSQL/Qdrant.  A document whose last clean
file is removed is retained for audit but changed to
`archive_clean_removed`, which retrieval excludes.

`KnowledgeRetriever` searches `advisory` and `archive_clean` only.  It still
filters chunks tagged for a different crop; untagged documents remain eligible
as general guidance.  It removes identifiable login/session/counter suffixes
before chunking and retrieval rather than discarding an entire agricultural
paragraph merely because a crawler appended page chrome.  Raw source artifacts
remain unchanged in MinIO.

Chat citations are accepted only when Gemini returns an exact retrieved
`SOURCE ID` or `CHUNK ID`; chunk citations are normalized back to their
stored source while retaining the exact supporting chunk. Any unknown ID
causes a safe unavailable response rather than a fabricated citation.

```powershell
# Original approval-aware import modes remain available.
docker compose --profile workers exec pipeline python -m pipelines.knowledge.import_crawled_corpus --selection approved --ingest
docker compose --profile workers exec pipeline python -m pipelines.knowledge.import_crawled_corpus --selection review --ingest --progress-every 10

# Sync the locally enabled archive-clean corpus.  It resumes queued,
# processing, or failed documents, deduplicates unchanged files and reports
# empty/read-invalid files explicitly.  Run this after you manually filter
# `data/agri_rag/archive/clean/`.
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.knowledge.sync_archive_clean --ingest --progress-every 10

# Read-only PostgreSQL/Qdrant consistency check.  It reports ready documents
# without active vectors, active vectors for retired/failed documents, stale
# vector versions and orphan points; it exits non-zero on any mismatch.
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.knowledge.verify_archive_clean

# One-time vector rebuild after changing the chunk-cleaning rule. This can take
# a long time because it embeds the existing corpus again.
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.knowledge.sync_archive_clean --ingest --reindex-existing --progress-every 10

# Or rebuild a single known document after inspecting its provenance/metadata.
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.knowledge.sync_archive_clean --ingest --reindex-document-id <document-id>
```

The worker mounts `data/agri_rag/` read-only and uses the ignored `hf_cache`
volume for the E5 model cache; neither crawl documents, vectors nor model
weights are added to Git or baked into an image.  Re-run the first command
after manually adding, editing or deleting clean files; unchanged hashes are
reused, a changed hash creates a new document, and an absent old path is
retired from retrieval rather than deleted.

To verify reuse/change/delete/resume behavior without touching the real corpus,
run the isolated tests from the repository root:

```powershell
pytest -q tests/test_archive_clean_rag.py tests/test_knowledge_ingest.py tests/test_chat_time_windows.py
```

After a real sync, inspect the printed document counts and query the running
API through the same-origin frontend (`POST /api/chat`). The response trace
records the normalized location/time window, forecast evidence, retrieved
chunk IDs and source IDs; a successful HTTP status alone is not proof that
Weather and RAG reached the model.

#### Operator runbook after manual archive filtering

Run these commands from `C:\Data\khoaluan\code1\KhoaLuan`. They preserve all
named Docker volumes. Do not start a second sync when `docker compose ... top
pipeline` already shows a `sync_archive_clean` process.

```powershell
# Inspect service state and whether the worker is already ingesting.
docker compose --env-file .env --profile workers ps
docker compose --env-file .env --profile workers top pipeline

# Code changes in this repository require only backend and pipeline images.
# Frontend is not rebuilt unless frontend source has changed.
docker compose --env-file .env --profile workers build backend pipeline
docker compose --env-file .env --profile workers up -d --force-recreate backend pipeline

# Run one sync, show JSON progress live, retain a timestamped terminal log,
# and keep the real Docker exit code after Tee-Object.
New-Item -ItemType Directory -Force logs | Out-Null
$syncStamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$syncLog = "logs/archive-clean-sync-$syncStamp.log"
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.knowledge.sync_archive_clean --ingest --progress-every 10 2>&1 | Tee-Object -FilePath $syncLog
$syncExit = $LASTEXITCODE
Write-Host "sync exit code: $syncExit; log: $syncLog"
if ($syncExit -ne 0) { exit $syncExit }

# Verify the cross-store result without embedding or changing any record.
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.knowledge.verify_archive_clean
```

Sync logs are JSON lines with `run_id`, `phase`, elapsed time and counters.
`scan_complete` means only the files were read; `metadata_plan` means the
intended PostgreSQL lifecycle was computed; `embedding_progress` reports each
processed/total document count; only a final `summary` with exit code `0` plus
`verify_archive_clean` status `consistent` proves active vectors are ready for
retrieval. A `document_failed` event contains its document ID and bounded error
text; correct the named file/record, then rerun the same command to resume.

Backend request logs use `chat_event=` JSON. They include `request_id`, returned
`trace_id`, weather/retrieval/LLM durations, query filters, candidate counts,
selected document/chunk/source IDs, scopes, scores and action counts. They do
not log API keys, raw prompts, or complete chunk text. To follow a trace after
an API request, use the actual Compose service name:

```powershell
docker compose --env-file .env logs --tail 200 backend | Select-String 'chat_event=|<trace-id-or-request-id>'
```

The following is a real Nginx/API check, not a unit test. It creates a
conversation/history record and calls Gemini when `GEMINI_API_KEY` is present,
so it can use Free-tier quota. It uses the selected Hoài Nhơn coordinates and
prints HTTP status, elapsed time, returned trace ID, Weather coverage and the
sources/chunks sent to the answer flow.

```powershell
$chatPayload = @{ question = 'Ngày mai có cần tưới nước không?'; crop = 'ngo'; crop_age_days = 12; location_label = 'Phường Hoài Nhơn, Tỉnh Gia Lai, Việt Nam'; latitude = 14.501588; longitude = 109.0340344 } | ConvertTo-Json
$timer = [Diagnostics.Stopwatch]::StartNew()
$httpResponse = Invoke-WebRequest -UseBasicParsing -Method Post -Uri 'http://localhost:8080/api/chat' -ContentType 'application/json; charset=utf-8' -Body $chatPayload -TimeoutSec 75
$timer.Stop(); $chatResult = $httpResponse.Content | ConvertFrom-Json
[PSCustomObject]@{ HttpStatus = $httpResponse.StatusCode; ElapsedMs = $timer.ElapsedMilliseconds; TraceId = $chatResult.trace_id; WeatherCoverage = $chatResult.weather.coverage; CitedSources = @($chatResult.sources).Count; SourceIds = (@($chatResult.sources | ForEach-Object source_id) -join ', ') } | Format-List
$chatResult.sources | Select-Object source_id,document_id,chunk_id,title,source_url | Format-Table -AutoSize
```

Repeat the same request only when you deliberately want another persisted
Gemini check: change `crop` and `question` to `cai_xanh`, `cai_cuc`,
`rau_muong`, or `xa_lach`. A `200` is acceptable only when `TraceId` is
present, `WeatherCoverage` reflects the requested interval, and the source
rows correspond to retrieved chunks; inspect the backend log using that actual
TraceId when it does not.

**Current RAG status and next stage:** `archive_clean` is intentionally a
locally enabled corpus, not a reviewed corpus. The synchronization command is
idempotent and prints counts for found, valid, reused, queued, ready, failed
and retired records. Complete any queued embedding work before treating a new
or changed document as retrievable. The next stage is manual source review and
then a deliberate scope policy change; do not infer expert approval from this
temporary local retrieval setting.

The latest verified local sync has `1270` ready `archive_clean` documents,
`0` queued/processing/failed documents, and `12957` active vectors in Qdrant
(`12958` total points, including one inactive point). One empty file is kept in
the sync error report and is not silently treated as a document.

### Configuration categories

- Required from an operator in production: non-placeholder PostgreSQL/MinIO/S3
  passwords, an internal-tool `ADMIN_API_KEY` (not entered in the UI), and a real HTTPS frontend origin in
  `CORS_ORIGINS`; `GEMINI_API_KEY` only when Gemini chat is enabled.
- Compose/defaulted: Qdrant/MinIO internal URLs, IFS Open Data source name,
  polling/readiness/retry values, model/version values, collection name and
  most RAG settings.  ECMWF Open Data used by the current scheduler needs no
  personal key.
- Local-generated: the ignored root `.env` is the active local configuration
  file and contains locally generated development values together with any
  operator-provided keys. It is never printed or committed, and existing
  credentials are not overwritten. `.runtime/verification.env` is only an
  optional old verification backup, not a file required to run the project.

Location search is optional external infrastructure, not a secret: the local
default is the public OpenStreetMap Nominatim endpoint, limited to explicit
user searches in Vietnam. The backend serializes uncached requests to at most
one per second, caches results, sends an identifying user agent and shows
OpenStreetMap attribution. Set `LOCATION_SEARCH_URL` to a self-hosted or
commercial-compatible provider before operating at higher volume.

`CDS_API_URL` and `CDS_API_KEY`, when present, are retained for historical
research workflows but are not credentials for the current Open Data feed.
`GEMINI_API_KEY` being absent blocks only Gemini answer
verification; it does not block weather ingestion or RAG import.

Chat normalizes only clear local date wording (`hôm nay`, `ngày mai`, `ngày
kia`, `N ngày tới`, `N ngày nữa`, or ISO dates) in-process before Weather/RAG
retrieval. `Chiều nay` (including the common `chiều này` spelling) is a
separate configured local window, default `12:00–18:00 Asia/Ho_Chi_Minh`
through `WEATHER_AFTERNOON_START_HOUR` and `WEATHER_AFTERNOON_END_HOUR`; it is
never expanded to the default multi-day range. If that window has passed, chat
asks for a future time instead of silently moving it to tomorrow. Other
wording uses the configured weather window rather than asking a model to
guess. Gemini is then called once, solely for the final evidence-bound answer.
This removes a second Free-tier provider round trip.

For a requested window, the Weather context records coverage as `complete`,
`partial`, or `none`. It uses instantaneous values only when their `valid_time`
falls in the window. Accumulated values (including precipitation and radiation)
are used whenever their source interval intersects the window. A partial
overlap retains its complete source interval plus its intersection and coverage;
it is never divided, re-timed, summed as a period total, or presented as
rainfall for the requested period. The newest ready run is used as
a whole; the service does not fall back to an older run merely to fill a gap.
Chat sends the selected place label and coordinates, then returns the selected
location plus forecast-grid coordinates/distance in its detail card and trace.
For an irrigation question, location, crop and crop age are the three required
inputs. Soil moisture, soil type, prior watering and irrigation hardware are
optional context, not a default clarification gate. A deterministic safe
fallback keeps the matching forecast assessment even when Gemini or RAG is
unavailable, but never manufactures an irrigation technique. A document whose
instruction is explicitly conditional on a rainy climatic season is marked as
such: daily precipitation forecast does not establish that season and cannot
be used to change today's irrigation schedule. The system never invents a rain
amount, irrigation quantity, agronomic threshold or unsupported source.

The advisory schema also carries `weather_source` (forecast source, issue/run
time, and correction-model version). Every `weather_evidence` row identifies
whether it is a corrected model value or a value derived from corrected model
values, retains `valid_time` or the original accumulation interval, and, for a
partial accumulation, exposes the requested overlap and fraction without
altering the value. Temperature is converted from Kelvin to Celsius only for
the confirmed `2t` contract. Atmospheric relative humidity is derived only
when corrected `2t` and `2d` are present at the same grid and valid time, using
the Magnus expression `RH = 100 * exp(a*Td/(b+Td)) / exp(a*T/(b+T))`, where
`a=17.625` and `b=243.04 °C`; it is never labelled as soil moisture. Wind is
derived from matched corrected `10u`/`10v` with `sqrt(u² + v²)`. `ssr` and
`str` remain separately named accumulated radiation fields in their persisted
units.

The customer UI presents **Thời tiết tại vườn bạn** before the care guidance,
then a short **Gợi ý chăm sóc** narrative and a compact **Xem thêm** section.
It presents accumulated intervals as their real forecast periods, then tells
the customer when the requested period covers only part of them. Wind, rain and
radiation use readable `m/s`, `mm` and `J/m²` display units; the raw forecast
rows remain unchanged. Action citations use the retrieval IDs in the response
and link either to the
original source URL or, when that metadata does not exist, to the public
FastAPI original-document route `/api/documents/{document_id}/source`; it does
not expose MinIO or Qdrant URLs. HTML returned by that fallback route is served
with a sandbox CSP and `nosniff` header, so an original crawl cannot execute in
the application's origin.

For a full-day request, the weather opening uses morning, afternoon and evening
forecast points when available rather than the first row alone. It sums rain
only across contiguous, non-overlapping, full-coverage accumulation intervals
with one unit, names that exact start/end interval, and never calls it a
whole-day total. Partial accumulations retain their original interval without
showing a technical overlap ratio. The expanded detail is one compact table
with one shared soil/interval note, not repeated explanations under every row.

The current detail view separates instantaneous forecast rows into one table
(`time | temperature | relative humidity | wind`) and accumulated precipitation
into a second table (`interval | rainfall`). Radiation and technical forecast
metadata stay in a nested closed supplementary section. Conditional care cards
add the Vietnamese connector “Nếu” only when the condition does not already
start with it, and show an identical practical check once rather than repeating
it for every branch.

An unknown root-zone state is not a clarification gate. When a retrieved source
supports it, chat may present an explicit conditional branch such as “Nếu đất ở
vùng rễ đã khô …”, “Nếu đất vẫn còn ẩm …”, or “Nếu đang đọng nước …”. Those
branches never assert which state the user's garden is in, require no new input,
and retain their source citations. A rainy climatic season remains different: it
cannot be assumed merely from a daily precipitation forecast.

### Câu trả lời tư vấn có cấu trúc

`POST /api/chat` nhận request có V2 mode, cây/tuổi/mốc/vị trí, câu hỏi và cửa sổ/quan sát nếu có. Response gồm `answer`, `advisory_mode`, `reference_label`, `advisory_sections`, Weather context, nguồn/locator, giới hạn, conversation/trace ID và các trường tương thích cũ. Public projection giữ nội dung được chọn; không đưa toàn corpus hoặc JSON điều kiện ra lời khuyên.

Reference tạo advice plan và đoạn tổng hợp engine; Gemini viết lại từ plan, server hậu kiểm trước khi dùng và lưu cả biểu đạt/trạng thái trong trace. Published giữ tuyến retrieval và kiểm biểu đạt hiện có. Hai nhánh lưu exact `response_snapshot` vào AdviceTrace và metadata message. Chat/history/trợ lý Weather dùng thẻ `advisory-answer.tsx`; đổi radio đầu vào không đổi nhãn kết quả cũ.

`GET /api/advisories/{trace_id}/document.pdf` hoặc `.html` kiểm chủ hội thoại/Admin rồi render đúng snapshot đã lưu. Không gọi provider hoặc dựng nguồn mới; không phân phối PDF gốc. Anonymous 401, người khác 404, trace thiếu snapshot 409. [Chi tiết request/response](docs/architecture/request_to_response.md), [sơ đồ PDF](docs/BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md#7-kiểm-phản-hồi-lưu-kết-quả-và-phiếu-tư-vấn).
### Weather Intelligence dashboard

`/weather` is a farmer-first one-page Weather experience, intentionally
separate from the administrative shell. It opens directly into a compact
location/action bar and a visual operations grid: crop profile, selected-hour
condition card, recognisable forecast icons, an hourly strip, interactive
Google Maps at the selected coordinate, daily cards and plain-language garden
readings appear before any technical charts. No property boundary, study-area
shape, or map illustration is fabricated by the application. The crop-profile
card has active **Chọn rau** and **Tuổi cây (ngày)** fields. Changes immediately
update the context sent by the on-page assistant; changing crops clears an
optional growth stage from the previous crop. Leaving age blank omits it from
the chat request. **Thiết lập** lets a user select a garden location, forecast
time interval and optional growth stage without hiding the page. Crop and age
do not alter the weather forecast or persist to the account. The page keeps
the **Vị trí** top navigation control and the map's **Đổi vị trí** action wired
to the same address search in **Thiết lập**; opening either action reveals and
focuses the search field. A chosen result is saved for the customer when the
settings form is submitted; the admin preview changes only its own view. It keeps
the active Weather release read-only and calls only
`GET /api/weather/overview` for the selected garden location. The response
continues to preserve two independent sources: persisted MOS at six-hour
resolution and Open-Meteo hourly forecast. It never interpolates MOS into
hourly values or merges the two sources into a false single forecast.

### Customer and administrator access

The application has two distinct entry points:

| Entry | Audience | Persisted location behaviour |
| --- | --- | --- |
| `/login` then `/weather` | Customer / grower | Optional garden address is selected through the existing place search and saved to that account only. On every later login, Weather, the map, and the assistant start from this saved coordinate. Saving another address changes the saved coordinate and reloads forecast data for it. |
| `/admin/login` then `/admin` | Operator / administrator | Uses the configured admin credential and the separate admin-session cookie. It links to customer pages and offers account-scoped diagnostics without signing in as a customer. |

Customer and admin cookies are separate, HttpOnly, and have independent
lifecycles. New customer chat conversations are linked to the signed-in
account; a different customer receives no conversation record for another
account’s identifier. Existing historic conversations have no customer owner
and are not returned to customer history. No customer address is inferred from
an IP address, browser state, or the default grid.

If registration omits an address, the customer forecast uses the explicit
default `14.0000°N, 109.0000°E` forecast-grid point in Bình Định until a
garden address is saved. The UI labels it as a default location rather than a
farm. `USER_REGISTRATION_ENABLED`, `USER_SESSION_TTL_HOURS`,
`USER_COOKIE_SAMESITE`, and `USER_COOKIE_SECURE` configure this customer
flow; set secure cookies for HTTPS deployments. Run the database migration
before serving it:

```powershell
docker compose up -d --build backend frontend
```

The dashboard accepts a start/end in `Asia/Ho_Chi_Minh`, crop, optional growth
stage and crop age, then offers 3-, 7- and 15-day views. It shows individual
Y axes for variables with different units and shares the X axis/cursor across
temperature, RH, VPD, rain, wind, radiation and ET0 charts. Selecting a point
sets an explicit six-hour window. Period analysis sums hourly precipitation or
ET0 only when its source interval is wholly inside that selection; partial
intervals are flagged and never apportioned. MOS radiation displays `ssr`,
`str`, and their sum only when unit and timestamp match. The expandable
technical panel exposes RAW/MOS values, original accumulation boundaries and
quality flags for operators.

Crop-impact cards are deliberately limitation-first. They show forecast
evidence for heat, ET0, air dryness, rain, wind and potential waterlogging but
say **"Chưa đủ dữ liệu để đánh giá"** when a reviewed crop/stage threshold,
soil-moisture measurement, drainage context, or equivalent evidence is absent.
No rain probability, irrigation amount, or automatic postpone-watering advice
is created by the dashboard.

The screen makes the common workflow visual first: a condition icon is derived
from the forecast code/cloud/rain fields, a user can select an hour card, and
the garden checks and assistant follow that six-hour interval. Full
temperature, rain, wind and MOS radiation charts are retained under **Xem biểu
đồ và số liệu chuyên sâu**, with raw/MOS records in a second disclosure for
operators. The assistant has an always-visible **Câu trả lời** panel so the
user can see empty, loading, answer and error states in the same place. Crop
observations remain limitation-first: forecast evidence is shown without
inventing reviewed crop/stage thresholds, soil moisture, drainage context,
rain probability, irrigation amount or automatic postpone-watering advice.

The right-side assistant sends `crop`, `crop_age_days`, optional
`growth_stage`, place coordinates and a timezone-aware `dashboard_window` to
`POST /api/chat`. This extension is backward compatible: older clients omit
the field. The browser does not send Weather values as evidence. The server
re-reads the canonical MOS/hourly contexts for the selected interval and puts
their provider/model provenance, quality flags and limitations into the
evidence-bound chat context and trace. A dashboard window is rejected unless
both timestamps are timezone-aware, end is after start, and duration is at
most 15 days. Chat request metadata is converted to JSON-safe UTC timestamps
before it is stored in the PostgreSQL conversation message, so selecting a
dashboard hour does not fail while saving the user's question. When the
selected end lies beyond the hourly provider's maximum
horizon, chat records an explicit missing hourly context instead of attaching a
current, unrelated 72-hour forecast.

For local frontend verification:

```powershell
cd frontend
npm.cmd run typecheck
npm.cmd run build
```

## Frontend deployment on Vercel

The prepared deployment has Root Directory `frontend`, Build Command `npm run build`, Output Directory `dist`, and the SPA rewrite in `frontend/vercel.json`. Configure only `VITE_API_BASE_URL=https://<your-HTTPS-backend>/api`; never put backend secrets in `VITE_*`. Set the backend's `CORS_ORIGINS` to the exact Vercel origin. See [docs/deploy_vercel.md](docs/deploy_vercel.md) for the full unpublished deployment checklist.

Kiến trúc tổng thể, nơi lưu dữ liệu và vận hành nằm trong
[báo cáo tổng quan](docs/BAO_CAO_TONG_QUAN_DU_AN_2026-11-14.md);
[luồng request/response](docs/architecture/request_to_response.md) mô tả riêng đường phục vụ câu hỏi và phiếu.

## Admin UI, Docker monitoring and model release operations

> Customer routes and Admin routes have separate session guards.
> `ADMIN_LOCAL_BYPASS=true` can bypass Admin credential entry only in a
> development/dev/local environment with loopback-bound UI/API ports. Outside
> that configured local mode, use an Admin session or the supported internal
> credential. The route table below includes the current customer advisory routes.

### Định hướng giao diện hiện tại

Giao diện hiện có luồng tư vấn người dùng và **Trung tâm quản trị và kiểm thử** tại
`/admin`. Trung tâm gom Tổng quan, Trang người dùng, màn hình
kiểm thử hỏi đáp, Weather, kho RAG, model/release, tác vụ/nhật ký và monitoring.
Màn hình kiểm thử nhận vị trí, cây, tuổi cây và câu hỏi rồi gọi trực tiếp
`POST /api/chat`, sau đó hiển thị hai tab: câu trả lời người dùng và phân tích
lần chạy. Tab phân tích chỉ đọc diagnostics đã ghi trong `AdviceTrace` (input đã
chuẩn hóa, cửa sổ thời gian, forecast/grid, retrieval candidates/top-k, stage
timings và action trước/sau hậu kiểm); phần nào chưa được ghi sẽ hiện
`chưa ghi nhận`, không dựng dữ liệu giả. Prompt/context đầy đủ không được gửi
ra frontend mặc định.

`/weather` là giao diện người trồng có route guard và cookie khách hàng riêng;
`/admin` cùng các route con dùng route guard và cookie quản trị riêng.
`/chat` là trang tư vấn V2, `/conversations` đọc lại kết quả và tải phiếu của
người dùng; `/documents` tiếp tục chuyển về `/weather`. Các route người dùng
không dùng chung phiên với khu quản trị.

Mục **Trang người dùng** (`/admin/customer-experience`) mở các route `/`,
`/login`, `/weather` trong tab mới để người quản trị kiểm tra luồng thật. Nút
**Xem sự cố** trong `/admin/users` đưa `user_id` vào màn hình này; backend dùng
quan hệ `FarmUser → Conversation → AdviceTrace` để chỉ trả tối đa 20 trace gần
nhất của đúng tài khoản trong 24 giờ, cùng tổng số lần hỏi đáp và số trace lỗi.
API `GET /api/admin/customer-experience?user_id=...` chỉ chấp nhận phiên quản
trị; kết quả không chứa nội dung câu hỏi. Ba số lỗi HTTP 5xx theo tài khoản,
Weather/vị trí và Chat được tổng hợp từ Prometheus trong 1 giờ và luôn là số
**toàn hệ thống**, kể cả khi đang lọc theo một người. Nếu Prometheus không đọc
được, giao diện hiển thị thiếu dữ liệu thay vì số 0. Lỗi JavaScript chỉ xảy ra
trong trình duyệt và request chưa tới backend chưa có telemetry; khi điều tra
cần ghi thời điểm, ảnh màn hình và Console/Network. Admin không thể dùng phiên
quản trị để mở `/weather` như một người dùng.

#### Đăng nhập quản trị

Người quản trị đăng nhập bằng `ADMIN_USERNAME` và mật khẩu tương ứng với
`ADMIN_PASSWORD_HASH`. Backend lưu phiên bằng token ngẫu nhiên đã băm trong
PostgreSQL; trình duyệt chỉ nhận cookie `HttpOnly`, `SameSite=Lax` (bật
`ADMIN_COOKIE_SECURE=true` khi chạy HTTPS). API key cũ vẫn được giữ cho công cụ
nội bộ qua `X-Admin-Key`, nhưng không còn được nhập trong UI, URL, localStorage
hay bundle.

Ở máy local, mở `http://localhost:8080/admin/login`. File `.env` (không commit)
cần `ADMIN_USERNAME=admin`, một `ADMIN_PASSWORD_HASH` được tạo bằng lệnh dưới,
và `ADMIN_LOCAL_BYPASS=false` để buộc đăng nhập. Đặt giá trị hash trong dấu
nháy đơn khi dùng Docker Compose vì chuỗi PBKDF2 chứa ký tự `$`. Không có mật
khẩu mặc định trong mã nguồn; nếu quên mật khẩu, tạo hash mới và recreate backend.

Tạo hash mà không in mật khẩu:

```powershell
Set-Location backend
python -m app.cli.admin_auth hash-password
Set-Location ..
```

#### Quản lý tài khoản người dùng

Trang `/admin/users` liệt kê tài khoản người trồng theo trang, tìm theo tên
hoặc email, hiển thị vị trí vườn đã lưu và trạng thái đăng nhập. Nút **Xem khu
vườn** mở `/admin/customer-view?user_id=...` với đúng vị trí đã lưu; API
`GET /api/admin/users/{user_id}` trả vị trí cho phiên quản trị. Admin có thể
khóa hoặc mở khóa tài khoản; thao tác khóa thu hồi tất cả phiên người dùng đang
có và ngăn đăng nhập mới. Mỗi thay đổi ghi vào admin operation ledger. Dữ liệu
vườn và hội thoại không bị xóa. Tài khoản
admin tách khỏi bảng người dùng nên không xuất hiện trong danh sách này. API
`GET /api/admin/users`, `GET /api/admin/users/{user_id}` và
`PATCH /api/admin/users/{user_id}/status` chỉ chấp
nhận phiên quản trị/API key hợp lệ. Cần áp dụng migration
`20261114_07_farm_user_status` trước khi chạy backend mới.

### Thiết kế giao diện quản trị

Giao diện `/admin` dùng cùng thanh đầu trang với `/weather`. Trên desktop,
menu bám mép trái cửa sổ; nội dung bắt đầu ngay bên phải. Các mục thường dùng
gồm **Tổng quan**, **Trang người dùng**, **Người dùng**, **Sự cố người dùng**
và **Giám sát**. Nhóm **Vận hành** mở
thêm tác vụ, Weather, RAG, model/release và kiểm thử hỏi đáp khi cần; nhóm tự
mở nếu người dùng đi thẳng vào một trang thuộc nhóm đó. Trên tablet và điện
thoại, nút menu mở cùng cấu trúc trong ngăn kéo.
Không có hàng điều hướng trùng lặp ở đầu trang. Tổng quan ưu tiên
đường vào khu vườn, tình trạng dịch vụ và sự cố gần đây. Biểu đồ, log và
trạng thái dịch vụ chi tiết nằm tại `/admin/monitoring`:

`/admin/customer-view` dùng lại đúng thành phần dự báo, bản đồ, chọn khoảng
3/7/15 ngày, chọn từng ngày và mốc giờ, cùng trợ lý của `/weather`. Lịch ngày
hiển thị toàn bộ ngày có dữ liệu trong đúng cửa sổ thời gian đã yêu cầu, kể cả ngày đầu/cuối
chỉ có một phần; ngày không có dữ liệu giờ vẫn xem được tổng hợp MOS theo mốc
6 giờ mà không suy diễn thành forecast giờ. Ngày và mốc giờ đã chọn cũng đi
vào ngữ cảnh câu hỏi của trợ lý. Admin có thể chọn vị trí khác để kiểm
tra nhưng thay đổi chỉ áp dụng trong bản xem, không lưu vào tài khoản người
dùng. Câu hỏi gửi bằng phiên admin cũng không tạo hội thoại thay người dùng.

- `frontend/src/styles.css` đặt hệ token **đất–lá–mưa**, typography hỗ trợ
  tiếng Việt, display type có chọn lọc cho tiêu đề Landing/auth/admin, trạng thái
  focus, hover/press tiết chế và reduced-motion.
- `frontend/src/components/ui/{button,card,input}.tsx` là các primitive chung.
  Nút có biến thể primary, secondary, destructive và trạng thái disabled.
- `frontend/src/components/admin-ui.tsx` chứa header, KPI, empty/error/loading
  state và badge trạng thái dùng lại giữa các trang.
- `frontend/src/components/layout.tsx` cung cấp cùng product topbar cho khu
  vườn và admin. Admin có liên kết **Mở khu vườn** ở đầu trang, nút đăng xuất
  riêng và menu trái theo nhóm; cookie của hai vai trò vẫn tách biệt.
- `frontend/src/components/admin-dashboard.tsx` hiển thị metric thật. Độ trễ
  p95 và tác vụ là hai KPI độc lập; biểu đồ có đơn vị, legend, tooltip và không
  thay dữ liệu chưa có bằng số 0.
- `frontend/src/pages/admin-page.tsx` gắn từng thao tác với operation thật
  (`Kiểm tra model`, `Chuẩn bị bản phát hành`, `Đồng bộ tài liệu`...), hiển thị
  job ID/trạng thái thực và chỉ hỏi xác nhận trước thao tác có thể thay đổi dữ
  liệu hoặc release.

Sau khi chỉ thay frontend, build và áp dụng riêng frontend (không xóa volume):

    Set-Location frontend
    npm run build
    Set-Location ..
    docker compose --env-file .env build frontend
    docker compose --env-file .env up -d --force-recreate --no-deps frontend

Nếu endpoint dashboard/monitoring từ phần trước chưa được chạy trong backend
đang phục vụ, build và recreate thêm `backend`; lệnh đó không ingest, reindex,
train model hoặc xóa PostgreSQL/Qdrant/MinIO:

    docker compose --env-file .env build backend frontend
    docker compose --env-file .env up -d --force-recreate --no-deps backend frontend

Dán dòng `ADMIN_PASSWORD_HASH=...` vào `.env`, đặt `ADMIN_USERNAME`, rồi
recreate backend để migration `20261025_03` tạo bảng phiên. Không có mật khẩu
mặc định trong repository.

```powershell
docker compose --env-file .env build backend frontend
docker compose --env-file .env up -d --force-recreate backend frontend
docker compose --env-file .env up -d prometheus grafana alertmanager
```

Mở `http://localhost:8080/admin`, đăng nhập một lần rồi mở mục **Giám sát**.
Nếu Prometheus đã scrape backend, các ô request/error/latency và Weather/RAG/LLM
sẽ có số liệu trong cửa sổ một giờ; nếu chưa có scrape, UI hiển thị trạng thái
`unavailable` hoặc `Chưa có dữ liệu`.

#### Giám sát trong ứng dụng

Để xem metric và log thật trên máy local, chạy đầy đủ stack quan sát:

```powershell
docker compose --env-file .env up -d alertmanager prometheus loki promtail grafana
```

Mở `http://localhost:8080/admin/monitoring`. Prometheus thu thập `/metrics`
của backend; Loki nhận log container qua Promtail; Grafana cung cấp các
dashboard chi tiết qua liên kết trong màn hình Giám sát. Nếu một nguồn không
chạy, giao diện hiện trạng thái thiếu dữ liệu. Trang `/admin` là bảng tóm tắt
cho quản trị hằng ngày; `/admin/monitoring` chứa biểu đồ, log và probe dịch vụ.
Nhật ký mặc định lọc lỗi, có thể chuyển sang **Tất cả** khi cần xem ngữ cảnh.
Trong **Sự cố người dùng**, bấm trace ID sẽ mở Giám sát với log Loki đã lọc
theo ID đó trong cửa sổ 24 giờ; không có log khớp được hiển thị là thiếu log.

Mục Giám sát gọi `/api/admin/dashboard` và `/api/admin/logs` sau khi đăng nhập;
endpoint `/api/admin/monitoring` vẫn giữ cho các client cũ. Backend đọc các số
liệu cửa sổ một giờ từ Prometheus qua `PROMETHEUS_INTERNAL_URL` (mặc định
`http://prometheus:9090`), còn URL các nút mở bằng trình duyệt lấy từ
`PROMETHEUS_PUBLIC_URL`, `GRAFANA_PUBLIC_URL` và `ALERTMANAGER_PUBLIC_URL`.
Nếu Prometheus chưa chạy hoặc không scrape được backend, màn hình ghi rõ
`unavailable/degraded` và giữ `Chưa có dữ liệu`, không thay bằng số 0. Truy vấn
monitoring không quét Qdrant; consistency RAG hiển thị lần kiểm tra gần nhất đã
ghi trong PostgreSQL.

Mục **Giám sát** có phần mở rộng hiển thị khối MinIO và MLflow. MinIO
không chỉ được probe liveness: backend xác nhận truy cập bucket cấu hình rồi
đếm các object key đang được PostgreSQL tham chiếu theo bốn loại: forecast
raw/model-input, tài liệu gốc, văn bản clean và văn bản dùng để chunk. Đây là
inventory bounded theo tham chiếu, **không** phải quét toàn bucket mỗi lần UI
poll. Nút **Mở MinIO Console** dùng `MINIO_CONSOLE_PUBLIC_URL` (mặc định
`http://localhost:9001`); đăng nhập bằng credential MinIO trong `.env`, không
được đưa credential vào UI.

Khối MLflow dùng `MLFLOW_INTERNAL_URL` để probe tracking service và
`MLFLOW_PUBLIC_URL` để mở MLflow UI. Nó hiển thị riêng release được cấu hình,
artifact runtime cục bộ và release operation gần nhất. MLflow Registry không
tự thay artifact mà pipeline đang load; vì vậy health MLflow không phải bằng
chứng model mới đã phục vụ forecast.

Giao diện admin dùng nền kem–xanh nhạt cùng hệ sản phẩm; thanh điều hướng sát
cạnh trái có nền xanh lá đậm trên desktop và trong menu di động, mục đang chọn
có nền xanh nhạt để dễ nhận biết. Card trắng, nhãn,
bảng, chart và badge vẫn giữ độ tương phản cần thiết cho dữ liệu vận hành. Các
thay đổi này chỉ ảnh hưởng trình bày, không biến dữ liệu thiếu thành dữ liệu hợp lệ.

### Admin UI và tác vụ vận hành

Mở `http://localhost:8080/admin` và đăng nhập bằng `ADMIN_USERNAME` cùng mật khẩu
tương ứng với `ADMIN_PASSWORD_HASH`. Backend cấp cookie phiên HttpOnly; frontend
không hiển thị, lưu hoặc gửi API key trong luồng đăng nhập. Các endpoint
`/api/admin/*` đều kiểm tra cookie phiên ở backend. `X-Admin-Key` chỉ giữ lại cho
công cụ nội bộ không dùng qua giao diện.
Mỗi nút chỉ tạo một operation type đã allow-list trong bảng PostgreSQL
`admin_operations`; `admin-worker` nhận operation, chạy module pipeline cố
định, lưu trạng thái `queued/running/completed/failed`, progress, log cuối và
actor. Frontend polling operation 5 giây nên refresh trang vẫn xem được lịch
sử.

Khởi động worker xử lý nút quản trị:

```powershell
docker compose --env-file .env --profile workers up -d admin-worker
docker compose --env-file .env logs -f admin-worker
```

Sau khi lấy code bản này, áp dụng riêng các service liên quan (không xóa
volume):

```powershell
docker compose --env-file .env build backend frontend pipeline
docker compose --env-file .env --profile workers up -d --force-recreate backend frontend admin-worker
```

Các thao tác thay đổi trạng thái yêu cầu xác nhận trong UI và backend: cập nhật
hoặc reprocess Weather, sync RAG, register/prepare/promote/rollback model.
Verify model và kiểm tra nhất quán RAG là thao tác đọc. Không có nút xóa dữ
liệu vật lý; tài liệu bị retire vẫn giữ provenance. Nếu worker chưa chạy,
operation sẽ ở `queued` và UI hiển thị đúng trạng thái thay vì báo thành công.

The Compose file now includes Prometheus (`127.0.0.1:9090`), Grafana
(`127.0.0.1:3000`) and Alertmanager (`127.0.0.1:9093`). Prometheus scrapes
only the backend `/metrics` endpoint. Grafana dashboards are provisioned from
`infra/monitoring/grafana/dashboards/`; panels show `chưa có dữ liệu` when a
series has not been observed. Alertmanager has a local-only receiver and does
not send email, Slack or webhooks until an operator configures those outside
the repository. Set `GRAFANA_ADMIN_PASSWORD` in the uncommitted `.env` before
exposing Grafana; the Compose fallback is intended only for localhost.

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env up -d prometheus alertmanager grafana
Invoke-WebRequest http://localhost:8000/metrics
docker compose logs --tail=100 prometheus grafana alertmanager
```

The backend metrics are deliberately low-cardinality: HTTP method/route/status
class, stage/provider/result/status categories and cached Weather/RAG gauges.
Request IDs, trace IDs, prompts, chunk IDs and source URLs remain in structured
`chat_event`/`AdviceTrace` diagnostics rather than metric labels. A scrape does
not scan Qdrant and database status gauges refresh on a bounded cache interval.
Set `WEATHER_SCHEDULER_EXPECTED=true` only when the scheduler profile is
actually running; otherwise the stale-forecast alert is intentionally disabled.

Weather release management remains explicit and local-first:

```powershell
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.weather.release verify
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.weather.release prepare --artifact-dir /app/artifacts/weather --staging-root /app/.runtime/model-releases
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.weather.register_mlflow --registered-model agro-weather-weather-correction
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.weather.release promote --release-version <verified-release> --registered-model agro-weather-weather-correction --registered-version <mlflow-version>
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.weather.release status
docker compose --env-file .env --profile workers exec -T pipeline python -m pipelines.weather.release rollback
```

`register_mlflow` is idempotent for the same release/checksum and creates a
real MLflow Model Registry version; it never trains or promotes automatically.
`promote`/`rollback` atomically update an operator ledger only. The running
worker still uses the checked local artifact until the operator verifies the
release, updates the configured artifact/version and explicitly rebuilds the
pipeline/scheduler. Existing `ForecastRun.model_version` labels are never
rewritten, so rollback does not erase historical provenance.

No CI platform is configured in this repository, so no provider-specific
workflow was invented. The local release gate is the reproducible minimum:

```powershell
python -m pytest -q tests/test_api.py tests/test_metrics.py tests/test_model_release_ops.py tests/test_monitoring_config.py
docker compose --env-file .env config --quiet
Set-Location frontend; npm run build; Set-Location ..
```

This adds monitoring/release plumbing but does not claim a live Docker
recreate, Prometheus scrape, Grafana login, MLflow registry call, or alert
fire/resolution in this turn. Those commands are intentionally left for the
operator because they change the running environment.

The application admin cookie is not shared with Grafana, Prometheus, or
Alertmanager. Those external monitoring tools retain their own access controls;
the admin page only opens their configured public URLs.

For a cross-site Vercel frontend, set `ADMIN_COOKIE_SAMESITE=none` and
`ADMIN_COOKIE_SECURE=true`; local HTTP keeps the defaults `lax` and `false`.

### Local internal admin UI

The local Compose stack provides signed-in customer Weather, Chat and history
routes alongside the Admin workspace. Public production deployment remains a
separate acceptance stage. Admin credential bypass depends on the explicit
local setting described above. Routes and data sources:

| URL | Reads from | Purpose |
| --- | --- | --- |
| `/login` | `POST /api/account/register`, `POST /api/account/login` | Customer registration/login with optional garden-address selection. |
| `/weather` | `GET/PATCH /api/account/me`, `GET /api/weather/overview`, `POST /api/chat` | Signed-in customer dashboard. It loads the saved garden coordinate or the explicit Bình Định default and persists a later address change. |
| `/chat` | `POST /api/chat` with `rag_version=v2` and automatic reference policy | Customer reference/published advisory, original source links and saved-result PDF. |
| `/conversations` | `GET /api/conversations`, conversation detail, `GET /api/advisories/{trace_id}/document.pdf` | Owner-scoped history, exact saved response and advisory download. |
| `/admin/customer-view` | `GET /api/admin/users/{user_id}` when selected, `GET /api/weather/overview`, `POST /api/chat` | Admin preview of the shared customer Weather UI at a saved garden location; local setting changes do not update the customer account. |
| `/admin/login` | `POST /api/admin/auth/login` | Separate administrator login. |
| `/admin` | `GET /api/admin/overview` | Backend, latest forecast, RAG, model and recent operations. |
| `/admin/chat-test` | `POST /api/chat` with explicit admin actor, then trace API | Runs a real chat test after a location is selected, without attributing the test to a concurrently signed-in customer. |
| `/admin/weather` | `GET /api/admin/weather` | Latest forecast and import-job history. |
| `/admin/rag` | `GET /api/admin/rag` | Document/scope/vector state and last verifier result. |
| `/admin/rag-v2` | `GET /api/admin/rag-v2`, `GET/POST /api/admin/rag-v2/agronomy/...` | Catalog năm cây, độ phủ, evidence/fact, tạo bản nháp và review có kiểm soát; cần phiên admin. |
| `/admin/model` | `GET /api/admin/overview` | Runtime release manifest and last release operation. |
| `/admin/operations` | `GET /api/admin/operations` | Queued/running/completed/failed operation history. |
| `/admin/monitoring` | `GET /api/admin/monitoring` | Current monitoring snapshot and dashboard links. |

`ADMIN_LOCAL_BYPASS=true` is honored only when `ENVIRONMENT` is one of
`development`, `dev`, or `local`; security code rejects it in `production`.
The local Compose file binds the backend (`127.0.0.1:8000`), frontend
(`127.0.0.1:8080`), MinIO console (`127.0.0.1:9001`) and MLflow
(`127.0.0.1:5000`) to loopback, so this bypass is not exposed through a normal
LAN/public port. Outside local development, set `ENVIRONMENT=production` and
`ADMIN_LOCAL_BYPASS=false`; then a configured internal API key or session-based
authentication is required by the backend admin endpoints.

After changing this code, apply only the two affected services:

```powershell
docker compose --env-file .env build backend frontend
docker compose --env-file .env up -d --force-recreate backend frontend
```

This command does not remove PostgreSQL, Qdrant, or MinIO volumes. It is not
run automatically by this repository task.

### Tổng quan vận hành Weather + RAG

`/admin` là dashboard nội bộ đọc trạng thái thật, không có dữ liệu minh họa.
Nó chọn khoảng `15 phút`, `1 giờ`, `6 giờ` hoặc `24 giờ`; tự làm mới mỗi 10
giây chỉ khi tab đang hiển thị. Backend giữ snapshot tối đa 8 giây để các tab
không tạo truy vấn Prometheus/DB chồng chéo. Nút **Làm mới** bỏ qua cache một
lần theo yêu cầu của người vận hành.

Các biểu đồ dùng đúng metric hiện có, đều từ Prometheus:

- `agro_http_requests_total`: request, tốc độ và nhóm HTTP 2xx/4xx/5xx.
- `agro_http_request_duration_seconds`: p50/p95 HTTP.
- `agro_chat_stage_duration_seconds`: thời gian Weather, retrieval và LLM.

Nếu Prometheus không chạy hoặc chưa scrape, dashboard ghi `unavailable` và
giữ ô **Chưa có dữ liệu**, không quy về số 0. Trạng thái service là probe HTTP
hoặc readiness thực tế (backend/PostgreSQL, Nginx frontend, Qdrant, MinIO,
Prometheus, Grafana, Alertmanager, Loki); nó không đọc Docker socket. Hai
worker/scheduler không có heartbeat endpoint nên hiển thị `not_monitored`,
không bị suy đoán là đang chạy chỉ vì profile có cấu hình. RAG document/state
lấy từ PostgreSQL; vector count chỉ hiển thị từ lần `rag_verify` đã ghi nhận,
dashboard không quét Qdrant khi poll.

Compose provisioning thêm Loki và Promtail để dashboard có thể xem log thật:

- `loki_data` giữ log 7 ngày (`168h`), không phải kho audit dài hạn.
- Chỉ `promtail` có Docker socket/log directory dạng read-only để gắn nhãn
  service. Socket Docker vẫn nhạy cảm ngay cả khi mount read-only, nên
  collector bị tách riêng, `read_only`, `cap_drop: ALL`,
  `no-new-privileges`; backend/frontend không mount socket.
- Promtail che giá trị header/cookie/API key thường gặp trước khi đẩy Loki.
  Ứng dụng vẫn không được ghi prompt, chunk hay secret vào log từ đầu.
- Dashboard có bộ lọc service/lỗi/thời gian/trace ID. Trace ID là nội dung
  tìm kiếm của log, không phải label Prometheus/Loki có cardinality cao.

Grafana provision datasource `agro-loki` và dashboard **Agro Weather -
Operations**. Các nút từ UI dùng URL public đã cấu hình (`Grafana`,
`Prometheus`, `Nhật ký` trong Grafana Explore, `Alertmanager`), không gửi DNS
nội bộ Docker sang trình duyệt.

Sau khi lấy code, chỉ người vận hành chạy các lệnh sau để áp dụng (không xóa
volume hay ingest dữ liệu):

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env build backend frontend
docker compose --env-file .env up -d --force-recreate backend frontend prometheus alertmanager grafana loki promtail
docker compose --env-file .env ps
docker compose --env-file .env logs --tail=100 loki promtail prometheus grafana
```

Docker Desktop cần cho Promtail đọc được đường dẫn log Docker của engine. Nếu
collector không khởi động hoặc Loki không nhận dòng log, dashboard sẽ hiện
`unavailable` ở Loki/log thay vì báo thành công; kiểm tra lệnh log ở trên
trước khi thay đổi cấu hình hay quyền host. Regression không cần các service
chạy:

```powershell
$env:PYTHONPATH = "$PWD\backend;$PWD"
python -m pytest -q tests/test_admin_dashboard.py tests/test_monitoring_config.py tests/test_admin_api_auth.py
Set-Location frontend
npm run build
Set-Location ..
```
### Weather AI Phase4A.1 / Phase3B — bounded pilot và early benchmark readiness

Luồng nghiên cứu mới: **Phase4A đã khóa → 2 bounded CDS jobs → GRIB reanalysis
metadata/values → separate pilot tensors/QC/lineage → independent numeric reopen →
measured footprint + full-acquisition gate**. Song song, Phase3B chỉ kiểm key,
reference, coverage và saved-artifact lineage; không tính forecast skill, inference
hoặc training local. `Weather + RAG + Farm Context → Decision Engine` giữ nguyên.

| Source/config | Trách nhiệm |
|---|---|
| `configs/weather_ai_phase4a1.json` | Train-only08–14/01/2018,D1,10upper+sp,2submissions/80HTTPcalls/64MiB/lifetime2downloadattempts,permission locks |
| `pipelines/weather/pressure_pilot.py` | Plan/submit/poll durable job IDs, bounded streaming/resume, secret-safe errors, all-message decoder and independent offset numeric verification |
| `pipelines/weather/early_benchmark.py` | Hash-verified frozen predictions, Gold/MOS exact issue/valid/lead/target/grid/interval adapter, same-reference checks and paired masks; no forecast metrics |
| `pipelines/weather/pressure_pilot_reporting.py` | Source/config/environment snapshots, measured vs estimated CSV,7PNG320DPI, methods/results/gates/roadmap, manifest/verify/render |
| `tests/test_weather_pressure_pilot.py` | Offline cap/idempotency/secret/error/coordinate/reference fixtures and synthetic ecCodes end-to-end decoder/numeric/QC verification; never scientific data |
| `data/weather/research/era5_pressure_pilot/phase4a1_pilot_v1_20261122/` | Dedicated raw/canonical/requests/state; never overwrite Phase1/raw/Gold; do not commit GRIB/cache |
| `reports/weather_ai/phase4a1/phase4a1_pilot_v1_20261122/` | Methods/results/CSV/PNG/source evidence and benchmark/readiness_v2 masks/cohort/lineage; retains readiness_v1 for observed audit history |

```powershell
python -m pipelines.weather.pressure_pilot plan
python -m pipelines.weather.pressure_pilot submit
python -m pipelines.weather.pressure_pilot poll
python -m pipelines.weather.pressure_pilot status
python -m pipelines.weather.pressure_pilot decode
python -m pipelines.weather.pressure_pilot verify-numeric
python -m pipelines.weather.early_benchmark --review-id <NEW_REVIEW_ID>
python -m pytest tests/test_weather_pressure_pilot.py tests/test_weather_ai_multilevel_readiness.py -q
python -m pipelines.weather.pressure_pilot_reporting build
python -m pipelines.weather.pressure_pilot_reporting verify
python -m pipelines.weather.pressure_pilot_reporting render
```

`submit` không gửi lại job đã có handle; `poll` tiếp tục đúng job, không coi observation
timeout là job mất. CDS key đọc từ cấu hình user vào memory, không paste/log/snapshot.
Không auto-accept terms, không mở rộng cap/fullarchive. Lệnh decode/report từ chối PASS
khi payload hoặc independent numerical evidence chưa đủ; canonical/report sealed không
ghi đè. Status chính xác nằm ở acquisition_state.json và report manifest, không suy từ
file có tên. Phase3B đã có3.958.836common testkeys/529origins00Z/37completeorigins;
MOSvalidation/generationlineage và actualavailable_at vẫn là gates, không gọi là operational
replay. RAWsource-deaccumulated và RAWprocessed là2arms riêng. Không dùng Goldforecast
cho independentAIinput. Fullacquisition chưa chạy, Phase4B training/Aurora/operational
promote vẫnNO-GO đến khi đạt đầy đủ gates. Bước tiếp theo là hoàn tất/verify pilot và
chốt terrain/cohort/storage/quota trước một lệnh fullacquisition riêng.

**Phase4A.1 paused by user:** `PAUSED_WAITING_FOR_CDS`. Local watcher đã dừng;
không cancel job CDS, không tải thêm hoặc submit lại. Upper-air971.600bytes giữ
nguyênSHA256;spjob `4de96b71-25c3-4b6c-9723-1cad4acdb5a8` được giữ để tiếp tục.
Progress/checkpoint: `reports/weather_ai/phase4a1/phase4a1_pilot_v1_20261122/progress_report.md`
và `pause_checkpoints/`. Có thể đóng phiên Codex sau pause verification; CDS xử lý
server-side không phụ thuộc tiến trình local. Khi được yêu cầu tiếp tục pilot:

```powershell
python -m pipelines.weather.pressure_pilot resume
python -m pipelines.weather.pressure_pilot poll
```

`resume` chỉ mở khóa local, không network; `poll` dùng original job IDs và có thể tải
khi provider hoàn tất. Không chạy các lệnh đó khi vẫn đang paused. Có thể chuyển
sang Phase3B benchmark độc lập; pilot/fullacquisition/training chưa được hoàn tất.

### Weather AI Phase3B — Kaggle-first frozen forecast benchmark

**RESULTS_IMPORTED_AND_VERIFIED — COMPLETED offline RAW/AI scope; MOS V14 comparison NOT_AVAILABLE.** Luồng nghiên cứu:
hash original Phase1/2/2B/2C/3 → rebuild exact 00Z RAW/AI adapter → khóa cohort,
reference/unit/interval và predictions → private Kaggle Dataset → CPU evaluator,
paired calendar bootstrap, CSV/PNG320DPI và regeneration → trusted local importer.
Không training, CDS polling/download, refit, soil input hoặc thay release/RAG.
`Weather + RAG + Farm Context → Decision Engine` giữ nguyên.

```text
kaggle/weather_ai/phase3b/
  pipeline.py                     # prepare/verify, Kaggle evaluation/report/render, notebook, safe importer
  config.json                     # frozen split/cycle/cohorts/tasks/seed/bootstrap/no-training gates
  PROTOCOL.md                     # sources, statistical protocol, unavailable metrics and acceptance
  ROADMAP.md                      # all phases, including paused pilot and future stages
  requirements_kaggle.txt          # binary Python3.10–3.13 CPU runtime; no Torch/CUDA
  README_KAGGLE.md                 # exact Run All / download / import instructions
  weather_ai_phase3b.ipynb         # generated notebook; no manual cell insertion
tests/test_weather_ai_phase3b.py   # small synthetic metric/adapter/cohort/security tests only
```

Input: frozen saved predictions/references plus Gold RAW lineage; **Gold features
không là AI inputs**. Output upload:
`.runtime/weather_ai_kaggle/phase3b_upload_v4_20261122/weather_ai_phase3b_input.zip`
và sidecar `zip_checksum.json`; file-level path/size/SHA256 nằm trong payload manifest.
Preparation evidence:
`reports/weather_ai/phase3b_preparation/phase3b_kaggle_v1_20261122_handoff_v4/`.
Kaggle results:
`weather_ai_phase3b_results.zip` + `weather_ai_phase3b_results_checksum.json`.
Accepted import:
`reports/weather_ai/phase3b/phase3b_kaggle_v1_20261122/` (chỉ sau kết quả thật).

```powershell
python kaggle/weather_ai/phase3b/pipeline.py local-tests
python kaggle/weather_ai/phase3b/pipeline.py notebook
python kaggle/weather_ai/phase3b/pipeline.py prepare
python kaggle/weather_ai/phase3b/pipeline.py verify
python kaggle/weather_ai/phase3b/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase3b_results.zip --checksum C:/Users/user/Downloads/weather_ai_phase3b_results_checksum.json --dry-run
```

Upload ZIP vào **private Dataset**, import notebook, Add Input, Internet On,
accelerator None, Run All / Save & Run All. Không chèn cell. Chỉ Kaggle chạy full
metrics/CI/figures; local không gọi `worker`. Sau dry-run PASS mới bỏ `--dry-run`
để nhập chính thức. Importer dùng code local và input manifest đã khóa, không
execute Python/pickle tải về; không tự nhận đã tái chấm full metrics local.

MOS historical predictions được exact-key/reference kiểm tra và giữ **quarantined**:
hash sáu weights/calibrations khớp release nhưng thiếu generation receipt. Vì vậy
formal current-release MOS V14 scores **NOT_AVAILABLE**, không lấy release khác
thay thế. RAW deaccumulated khác RAW processed; packing/rounding/QC được báo riêng.
Validation 1.404 origins là AI toàn cycle, không phải số RAW matched origins.
Coverage, complete support và pair-specific hashes được tính lại từ source trước
Kaggle. Không chọn cohort theo sai số hoặc retune winner bằng test đã xem.

**GO** nghiệm thu offline RAW/AI: ZIP201.851.141bytes,175original artifacts,13PNG,
trusted input v4 và local import PASS; Kaggle log33passed, reproduction18CSV/13PNG
byte-identical. Local chỉ verify/arithmetic/masks, không full score/bootstrap/render.
B2/TCN numerical MAE hơn RAW ở7/28 và9/28target×horizon cells; short2t hơn32,93%/
34,90%, nhưng short rain amount/detection kém RAW. Không suy hơn MLbaseline thành
hơn ECMWF mọi biến. MOS V14 metrics vẫn NOT_AVAILABLE do thiếu generation receipt.
Xem báo cáo review để không trộn pairwise/native/common support hoặc exact360h00Z
với bốn cycles của Phase3 cũ. Hình05/08 cần sửa spacing nhãnSSR trước dùng khóa luận;
giữ nguyên originals. Phase4A.1 paused, Phase4B pending data, Phase5 chỉ GO thiết kế
protocol mới; NO-GO production/cảnh báo mưa lớn/blanket15day skill.

| Source/output review | Trách nhiệm |
|---|---|
| `reports/weather_ai/phase3b/phase3b_kaggle_v1_20261122/` | 175 original Kaggle artifacts + import receipt; raw aligned predictions/reference/masks/lineage,18CSV,13PNG; immutable |
| `reports/weather_ai/phase3b_reviews/phase3b_kaggle_v1_20261122/sources/review_results.py` | CSV arithmetic/identity reconciliation, common/pair/complete sensitivity, nominal CI summary, missing metric register và reports; no full evaluator/training |
| `reports/weather_ai/phase3b_reviews/phase3b_kaggle_v1_20261122/` | Methods/results/interpretation/conclusion, derivedCSV, source/output hashes, environment, figure QA/index linked to original images and full roadmap |

```powershell
python reports/weather_ai/phase3b_reviews/phase3b_kaggle_v1_20261122/sources/review_results.py
```

Script chỉ tái tạo review từ artifact gốc, không re-evaluate scientific arrays hoặc
đổi winner/cutoff. Bước tiếp theo là giải quyết MOS lineage và khóa thí nghiệm
validation mới; không tự resume/poll CDS, tải upper-air hoặc training.

| Phase | Nội dung | Trạng thái |
|---|---|---|
| 0 | Data Audit | COMPLETED |
| 1 | ERA5 Surface Dataset | COMPLETED |
| 2 | ML Baselines | COMPLETED offline |
| 2B | Rainfall & SSR | COMPLETED offline |
| 2C | Rain Policy & Calibration | COMPLETED offline |
| 3 | Surface TCN | COMPLETED offline |
| 3B | Early ECMWF RAW/MOS V14 Benchmark | COMPLETED offline RAW/AI scope; MOS V14 comparison NOT_AVAILABLE |
| 4A | Multi-level Readiness | COMPLETED |
| 4A.1 | ERA5 pressure pilot | PAUSED_WAITING_FOR_CDS |
| 4B | Multi-level Kaggle training | PENDING DATA |
| 4C | Aurora | NO-GO conditional |
| 5 | Independent AI MOS/Bias/Residual Correction | PLANNED |
| 6 | Probabilistic P10/P50/P90, rain occurrence/amount, Brier/CRPS/coverage/calibration | PLANNED |
| 7 | Final Full Benchmark ECMWF RAW/MOS V14/AI | PLANNED |
| 8 | Initial analysis, ERA5T verification, MLOps, retraining, self-host | PLANNED |

Completion không là operational approval. MOS V14 production và Agricultural RAG
giữ nguyên. Không coi Phase3B thay Phase7 hoặc mở lại Phase4A.1.

### Phase 5A — correction readiness, 22/11/2026

Nhánh independent AI tiếp tục dùng historical states → AI forecast → proposed
bias/residual correction. ECMWF RAW + bias là comparator riêng; không là feature
cho AI. System flow vẫn `Weather + RAG + Farm Context → Decision Engine`.

Phase5A kiểm source lineage, saved arrays, canonical references, temporal support
và OOF feasibility; không train/inference/full evaluate hoặc scientific render
tại local. Train diagnostics không phải OOF. Frozen validation đã được dùng để
chọn head/history/architecture/checkpoint, nên chia lại validation không tạo clean
stack validation. Gate hiện tại: **NO-GO Phase5B correction fitting/package** từ
saved support; cần tạo và nghiệm thu nested train-prefix OOF trước gate mới.
GO thiết kế OOF không phải GO chạy experiment. Không khẳng định correction có skill.

| Source / output path | Responsibility |
|---|---|
| `configs/weather_ai_phase5a.json` | Deterministic audit, folds/purge, proposed minimum support and seed/budget policy |
| `pipelines/weather/correction_readiness.py` | Read-only manifest/array/reference/lineage/support audit; reports, immutable manifest verification; Kaggle-only availability renderer |
| `tests/test_weather_ai_phase5a.py` | Synthetic lineage/eligibility/purge/fold/masking/output/render guards; no real fitting/scoring |
| `reports/weather_ai/phase5a/<run-id>/` | Methods/results, residual inventory, proposed fold indices, protocol/cohorts/budget, metric dictionary, unavailable model metrics, expected figures, deployment/gate/roadmap, snapshots/checksums/tests |

```powershell
python -m pipelines.weather.correction_readiness build --run-id phase5a_readiness_v4_20261122
python -m pipelines.weather.correction_readiness verify --run-id phase5a_readiness_v4_20261122
```

Inputs: immutable Phase1 dataset in `data/weather/research/era5_state/`, imported
Phase2/2B/2C/3/3B artifacts in `reports/weather_ai/`, original training source
snapshots/registries, Gold RAW source footers (separate arm), paused pilot local
checkpoint. New report ID required for a rerun; failed builds keep failure markers.
Full scientific experiments/PNG are Kaggle-only. No Phase5B input ZIP/notebook is
prepared while training-readiness is NO-GO. Next: separately scoped OOF generation
engineering on Kaggle, verify lineage/support and re-audit before correction fit.
Production MOS V14/RAG and paused CDS pilot remain unchanged; no soil inputs.

Current roadmap (older tables above describe their historical handoff):

| Phase | Content | Status |
|---|---|---|
| 0 | Data Audit | COMPLETED |
| 1 | ERA5 Surface Dataset | COMPLETED |
| 2 | ML Baselines | COMPLETED offline |
| 2B | Rainfall/SSR | COMPLETED offline |
| 2C | Rain Policy/Calibration | COMPLETED offline |
| 3 | Surface TCN | COMPLETED offline |
| 3B | ECMWF RAW vs Independent AI | COMPLETED offline RAW/AI; MOS V14 BLOCKED lineage |
| 4A | Multi-level Readiness | COMPLETED |
| 4A.1 | ERA5 Pressure Pilot | PAUSED_WAITING_FOR_CDS |
| 4B | Multi-level Kaggle Training | PENDING DATA |
| 4C | Aurora | CONDITIONAL NO-GO |
| 5A | Independent AI MOS/Bias/Residual Readiness | COMPLETED read-only audit; CURRENT handoff |
| 5B | Kaggle Correction Experiments | PLANNED; current saved-support NO-GO, valid OOF/calibration required |
| 6 | P10/P50/P90, occurrence/amount, Brier/CRPS/coverage/calibration | PLANNED |
| 7 | Final ECMWF RAW/MOS V14/AI Benchmark | PLANNED |
| 8 | Initial state, ERA5T, MLOps, registry/retraining, self-host | PLANNED |

### Phase5A.1 — chronological OOF, Kaggle handoff

**PREPARED_FOR_KAGGLE**, chưa có OOF scientific results. User đã mở engineering
phase tạo base-model OOF; Phase5A NO-GO correction fitting vẫn giữ nguyên.
Pipeline mới dùng đúng Phase5A v4 indices:2020=1404,2021/22/23=1400origins/năm,
tổng5604origins. Fit/scaler/inner selection tách theo fold; final2024-selected
weights chỉ provenance, không khởi tạo prefix models. Family/loss prior được
gắn `EXPLORATORY_FAMILY_PRIOR`, không gọi blind historical model discovery.

System flow giữ `Weather + RAG + Farm Context → Decision Engine`; independent
AI tiếp tục historical states → future states. Phase5A.1 tạo support cho correction
sau này, không fit M1/M2/M3, không dùng RAW/MOS/Gold/soil predictors.

```text
kaggle/weather_ai/phase5a1/
  pipeline.py                 # Packaging/notebook, progressive worker/checkpoint, trusted importer
  config.json                 # Fixed folds/candidates/seeds/budgets and lineage interpretation
  requirements_kaggle.txt      # Isolated binary runtime; notebook selects Torch CPU/CUDA profile
  weather_ai_phase5a1.ipynb    # Preflight → smoke → LGB → TCN → consolidate → evaluate → export
  PROTOCOL.md                 # Scientific contract, purge/scaling/selection and limitations
  README_KAGGLE.md             # Upload/Run All/resume/import steps
  ROADMAP.md                  # All agreed Weather phases
training/weather_ai_oof/
  experiment.py               # Fold-local data/scaler/features/fits/inference/OOF/receipts/fixture
  evaluation.py               # Kaggle diagnostics/paired calendar-block CI/report/10PNG/replay
tests/test_weather_ai_phase5a1.py # Synthetic chronology/scaler/features/security/fixture guards
```

Input: immutable Phase1 canonical dataset, locked Phase5A fold indices and source
contracts; final B2/TCN artifacts are included only for lineage. Upload ZIP:
`.runtime/weather_ai_kaggle/phase5a1_upload_v2_20261122/weather_ai_phase5a1_input.zip`.
Preparation methods/results/test/environment/package size/hash:
`reports/weather_ai/phase5a1_preparation/phase5a1_oof_v1_20261122_handoff_v2/`.
Imported result destination: `reports/weather_ai/phase5a1/<RUN_ID>/`.

```powershell
python kaggle/weather_ai/phase5a1/pipeline.py notebook
python kaggle/weather_ai/phase5a1/pipeline.py prepare
python kaggle/weather_ai/phase5a1/pipeline.py verify-input
python -m pytest tests/test_weather_ai_phase5a1.py -q
python kaggle/weather_ai/phase5a1/pipeline.py import --archive C:/Users/user/Downloads/weather_ai_phase5a1_results.zip --sidecar C:/Users/user/Downloads/weather_ai_phase5a1_results_checksum.json --dry-run
```

Upload one input ZIP to Kaggle Dataset; import notebook above, attach Dataset,
choose T4/Internet On for dependencies, Run All. Resource gate8GiB availableRAM/
10GiB free disk after install. Budget84LGBheads,20TCNfits,≤600epochs,6hours/session
with checked pause/checkpoints; actual runtime/peak/skill NOT_AVAILABLE locally.
Never bypass guards or silently drop scope. Download results ZIP+checksum; import
first dry-run then official without `--dry-run`. Local import does streaming
integrity/identity/reference/scaler/receipt checks and tiny saved-weight fixture,
not full scientific recomputation/training/render. Kaggle outputs full raw
Parquet/seed arrays/weights/scalers/curves/metrics/figures/failed markers/replay.

Current: Kaggle OOF run officially imported; Phase5A.2 acceptance completed.
Next: prepare a separate locked Phase5B Kaggle correction experiment, with M0,
prefix climatology and M1/M2 before M3. No correction fitting in Phase5A.2.
Acceptance and historical post-run review are linked at the top. No production promotion;
CDS stays paused, Weather MOSV14 and Agricultural RAG unchanged.

| Phase | Content | Current status |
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
| 5A.1 | Chronological OOF | ACCEPTED fixed-family retrospective research |
| 5A.2 | Independent OOF acceptance | COMPLETED — GO_RESEARCH_OOF_ACCEPTED |
| 5B | Independent AI MOS/Bias/Residual | GO_KAGGLE_CORRECTION_PREPARATION_ONLY; no fitting executed |
| 6 | P10/P50/P90, rain probabilities, Brier/CRPS/coverage/calibration | PLANNED |
| 7 | Full ECMWF RAW/MOSV14/AI benchmark | PLANNED |
| 8 | Initial atmospheric analysis, ERA5T, MLOps, registry/retraining, self-host | PLANNED |

### Thesis evidence export — 28 November 2026

`thesis_evidence_bundle/` is a documentation-only snapshot for thesis editing:
19 Vietnamese chapters, full saved scientific CSVs, original figures, dated UI
captures, sanitized configurations, source modules, editable diagrams and SHA-256
provenance. Start at `thesis_evidence_bundle/00_README.md`; the standalone
`THESIS_EVIDENCE_SUMMARY.md` indexes `THESIS_EVIDENCE_BUNDLE.zip` and its checksum.
The bundle is generated evidence, not an application source or deployment package.

The refreshed export verifies the local default through `/api/weather/source`:
**IFS eight-state input → frozen Surface L8_neighbor → M0 → frozen probability
packet → API/UI**, in `ai_experimental` mode. HTTP GET reads the saved packet;
it does not run TCN again. The separate MOS V14 SQL reference is stale, while
the current Surface packet has issue 28 November 00Z. Source-domain, operational
and agronomic approval remain false. The bundle includes current read-only API
receipts, eleven deployed/workspace module hashes, host scheduler evidence,
dated E2E five-crop answers and fresh landing/login screenshots. Its component
matrix and four editable diagrams separate serving, research and inactive paths.
Older roadmap tables and export receipts remain dated historical evidence.
No training, acquisition, forecast reevaluation, database writes or production
routing changes were performed by the export. Next: thesis editing against the
included evidence and the outstanding source-transfer/prospective/independent
agricultural validation gates.

### Same-provider numeric check — 28 November 2026

`reports/weather_ai/source_comparison/same_provider_check_20261128/results_report.md`
records a fixed small probe of existing accepted ECMWF RAW and ERA5 values:
252 pairs at two origins/+6h, not a rerun of Phase7 and not current IFS step-zero
validation. `sources/check_existing.py` reproduces the read-only probe into a
fresh report directory, checks pinned hashes and invokes the existing source
comparator without fetch. Six current-window ERA5 reference files remain absent;
no source approval, operational routing, acquisition or model fitting is implied.
The previous pre-integration ZIP is retained locally under `.runtime/`; the
named thesis ZIP above is refreshed for the current evidence handoff, with its
new checksum in `THESIS_EVIDENCE_SUMMARY.md`. Scientific experiment runs are
not overwritten.

### Issued IFS → Surface AI integration — 28 November 2026

Development flow: eight delivered six-hour IFS states → frozen three-seed
L8_neighbor → M0 identity → saved probabilistic parameters → Weather Context →
source-bound Agro-RAG/reference Decision Engine → FastAPI/UI. IFS is the input
state source, not a replacement for the AI's 60-lead forecast. ERA5 remains the
training/reference source. Delivered inputs differ from ERA5 and no improvement
or full operational/rain-warning approval is inferred from running this flow.

`pipelines/weather/surface_current.py` owns explicit refresh/publication and the
read-only issued-packet reader; `surface_initial_state.py` handles bounded IFS
range requests, finite retries, exact-cell decoding and recovery from complete
saved HTTP receipts. Input-only `Td=min(Td,T)` is explicit in refresh; raw GRIBs,
raw values and each changed cell remain separate. Other missing/QC failures
abort instead of being filled. `surface_prospective.py` reuses frozen weights;
none of these paths fits or recalibrates a model or calls CDS.

```powershell
python -X utf8 -m pipelines.weather.surface_current refresh
python -X utf8 -m pipelines.weather.surface_current status
docker compose build backend frontend
docker compose up -d --no-deps backend frontend
```

For a saved complete delivery, use `refresh --delivery-run <receipt-directory>`
to avoid another download. Publications are immutable under
`.runtime/weather_ai_current/<key>/`; source deliveries and failures are retained
under `reports/weather_ai/initial_state_delivery/` and raw inputs under
`.runtime/weather_ai_initial_state/`. A refresh is one explicit run, not an
installed scheduler. Refresh again as new IFS cycles are released; failure leaves
the last artifact intact. Serving rejects forecasts older than36h and does not
silently switch to MOS/Open-Meteo or relabel old issue times as today.

`WEATHER_AI_CURRENT_ENABLED` is honored only with `ENVIRONMENT=development`.
On the local Compose stack `/weather` and unspecified-source user chat select
the issued AI reader; `/weather/ai` retains the accepted ERA5 historical replay.
`/weather?source=external` is the explicit legacy ECMWF/MOS comparison page.
FastAPI routes `/api/weather/source`, `/api/weather/ai/current` and
`/api/weather/ai/forecast` expose source choice, latest issue and exact-grid/time
context. `backend/app/services/weather/ai.py` connects these packets to chat;
`surface_pipeline.py` supplies typed, non-actionable diagnostics to the maintained
Decision Engine. Frontend `surface-shadow-page.tsx` reuses the 7-variable/60-lead
charts, quantiles, abstention tables, derived RH/wind and source-bound chat.
`tests/test_surface_current.py` covers issued-source availability/identity/API
and development isolation; existing replay/contract/Decision regressions remain.

The IFS source binding is selected for this integration, while quantitative
source-transfer skill, future ERA5/station verification and calibrated rain
warnings remain unverified. Source/payload/parameter hashes, actual availability,
partial ≥10mm/6h abstention and uncertainty limitations remain visible. Point M0
is unchanged; ET0/ETc are unavailable without their required forcing/knowledge.
Production V14 release files and accepted research archives are not promoted or
rewritten. Integration measurements/screenshots are saved separately from the
earlier thesis snapshot; ongoing source/forecast verification remains required,
not retraining to make a status label pass.

Actual local integration evidence is now at
`reports/weather_ai/forecast_engine/ifs_live_integration_v1_20261128/results_report.md`:
137 backend tests and20 frontend contract tests passed; real HTTP checks covered
all7560 point values/18grids and five crop questions through canonical references
and the SQL reference Decision Engine. The current issue is28Nov2026 00Z with
horizon through13Dec00Z. Derived RH/wind are present; ET0/ETc and unsupported rain
probabilities remain unavailable. After explicit approval, browser QA and the
post-change shared scorecard completed; see `completion_verification.md` in that
directory. Nineteen real screenshots cover desktop,390px mobile,768px tablet,
rain abstention,derived values and a real UI chat response. Reduced-motion reload
kept the forecast available. The narrow care question correctly displayed missing
agricultural evidence; this is not an independently correct advice score.
The shared scorecard ran100RAG/450Decision cases with zero technical failures and
the same knowledge/cases/clocks. Forty-seven measures were unchanged,28 unavailable;
two RAG latency measures improved and three Decision latency measures regressed.
Runtime image/Python build and load differ, so latency is descriptive, not causal.
No forecast benchmark was rerun. That verification preceded the scheduled
maintenance implementation below; its dated evidence remains unchanged.

### Surface maintenance and ERA5 learning archive — 28 November2026

The current maintenance implementation is `pipelines/weather/surface_operations.py`.
It keeps IFS inference and delayed ERA5 learning data separate. `ifs-update`
checks the published native cycle first and skips GRIB/model work if the saved
issue is current. New issues reuse the frozen L8/M0/probability refresh. Raw IFS,
input corrections, forecasts and publication times remain immutable.

`era5-update` observes the CDS catalogue, resumes saved request IDs and downloads
only missing, bounded surface requests for the18 native cells. The first collection
starts at the latest advertised date; subsequent runs fill missing dates since
that start with at most2 catchup days/6 request advances per tick. This does not
silently download the July–November historical gap or resume old SP/upper-air jobs.
Native hourly tp/SSR/STR are summed over complete preceding6h intervals; four
analysis fields match exact6h times. Strict existing decoders/QC are reused.
ERA5T expver0005 stays preliminary; monthly `era5-final-update` requests separate
final-edition copies once retained preliminary dates are at least100days old.
Final copies never overwrite preliminary files. This age is a conservative retry
schedule, not proof the provider has finalized a date; expver0001 must pass QC.

```powershell
python -X utf8 -m pipelines.weather.surface_operations ifs-update
python -X utf8 -m pipelines.weather.surface_operations era5-update
python -X utf8 -m pipelines.weather.surface_operations era5-final-update
python -X utf8 -m pipelines.weather.surface_operations label-issued
python -X utf8 -m pipelines.weather.surface_operations training-snapshot
python -X utf8 -m pipelines.weather.surface_operations status
powershell -NoProfile -File infra/weather-surface-tasks.ps1 -Action Install
powershell -NoProfile -File infra/weather-surface-tasks.ps1 -Action Status
```

`infra/weather-surface-tasks.ps1` installs two current-user Windows tasks:
`KhoaLuan-SurfaceAI-IFS-ERA5` and `KhoaLuan-SurfaceAI-ERA5-Watcher`, at logon
and every hour (IgnoreNew prevents parallel watcher instances), with no stored password,
admin/SYSTEM rights or execution-policy changes. The machine must be awake and
that user logged on. `tick` checks IFS hourly. The separate `era5-watch` process
checks the catalogue daily and final reconciliation monthly; queued/running CDS
jobs are checked every60seconds until ready, then downloaded and QC checked.
The watcher has **no overall waiting deadline or Scheduled Task execution limit**.
Verified watcher/task/API and60focused regression checks are archived at
`reports/weather_ai/operations/era5_durable_watcher_v1_20261128/results_report.md`;
the preceding maintenance evidence remains immutable.
Per-HTTP30second timeouts retain the remote job ID for another attempt; errors
are visible and retry hourly, never cancelled because the provider is slow.
OS locks separate reference collection from IFS refresh/API serving. Credentials
are read from the existing local environment/root `.env`, never copied into the
task or logged. A machine restart/logon resumes saved job IDs. An uncertain CDS
POST requires reconciliation, never automatic re-submission.
Request locks are OS-owned leases, released on process exit/reboot; a retained
lock file cannot strand an otherwise resumable saved CDS job.
`python -X utf8 -m pipelines.weather.surface_operations era5-watch` runs the same
watcher in a terminal; the installed task runs it in the background.
`-Action Run` starts both tasks. `-Action Disable` stops future triggers without
deleting any data. No service/scheduler trains or promotes a model automatically.

Paths and responsibilities:

|Path|Responsibility|
|---|---|
|`configs/weather_surface_operations.json`|Budgets, cadence and no-automatic-promotion policy|
|`data/weather/learning/era5_surface18/requests/`|Request-bound raw GRIB, job state and QC/hash receipts; ignored data|
|`data/weather/learning/era5_surface18/states/YYYY-MM-DD/0005` or`0001`|Four daily canonical states, exact units/grid/time, edition and actual receipt time|
|`.runtime/weather_ai_operations/`|Heartbeat/status, immutable attempts, catalogue receipts, delayed labels and training snapshots|
|`tests/test_surface_operations.py`|Scheduler/cache/resume/missing-mask regression fixtures; not forecast accuracy|
|`/api/weather/ai/operations`|Development-only read-only maintenance and forecast status|
|`backend/app/services/metrics.py`, `infra/monitoring/alerts.yml`|Surface freshness/maintenance gauges and Prometheus alerts, separate from old MOS gauges|

`label-issued` binds ERA5 to each issued point by exact valid time/lead/grid/target.
Missing labels remain NaN with explicit counts; incomplete reference is not
training eligible. These are label/QC artifacts, not a rerun of scientific loss
evaluation. A training snapshot pins the accepted old ERA5 dataset (train split
only), new edition-specific states, raw IFS inputs and issued forecasts. It does
not confuse ERA5 states with IFS inputs or reuse exposed2024/2025–26 as a new
holdout. Future L8 fine-tuning must use a copied checkpoint, old-train replay plus
new mature data, chronological selection/evaluation with360h label purge, source
transfer controls and probability revalidation. Training remains on Kaggle under
a locked candidate protocol; enough data does not imply improvement. Candidate
acceptance precedes any serving change. Current maintenance evidence is kept at
`reports/weather_ai/operations/surface_operations_v1_20261128/`.

Verified deployment: the Windows task is registered for the current user with
Interactive/Limited privileges and an observed `LastTaskResult=0`. The IFS step
confirmed the saved origin is current and skipped model/download work. A real
CDS surface request has downloaded and passed acquisition QC; the next saved
job remains queued, so no complete new ERA5 day or fine-tuning gain is claimed.
The learning snapshot pins9274 old train origins and currently0 newly mature
L8/H60 origins. Old exposed validation/test are excluded from that train index.
Prometheus is scraping the backend successfully; four Surface rules monitor
freshness, stopped/failed maintenance and one ERA5 request waiting over48h.
Prometheus/Alertmanager retain existing volumes with restart-unless-stopped;
notifications remain local-only, with no email/webhook sent.
