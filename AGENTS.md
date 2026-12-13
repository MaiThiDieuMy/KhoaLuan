# AGENTS.md

Persistent instructions for coding agents working in this repository.

## Project Rules

1. This repository contains two core branches of work:
   - Weather Model
   - Agricultural RAG

2. Do not remove or de-prioritize the Weather branch. The final system combines:

   ```text
   Weather + RAG + Farm Context -> Agro-Weather / Decision Engine
   ```

3. The repository was recently cleaned intentionally. Do not restore old crawlers, old legal pipelines, old numbered audit scripts, old experimental weather scripts, or old generated RAG data.

4. Keep the repository small and understandable. Do not create many tiny Python scripts. Prefer one clear module per major responsibility.

5. Every significant code, config, or file-structure change must also update `README.md`.

6. `README.md` must always document:
   - current system flow
   - repository tree
   - responsibility of every source-code file
   - important input/output paths
   - how to run the current stage
   - current project status
   - next stage

7. Never commit:
   - GRIB/GRIB2
   - NetCDF
   - downloaded web/PDF RAG documents
   - generated indexes
   - caches
   - temporary reports

8. Keep `data/weather/geography/` because it is required for the future Weather pipeline.

9. RAG acquisition follows:

   ```text
   discovery first -> relevance validation -> source validation
   ```

   There must not be a hard domain whitelist during discovery.

10. Agricultural scope:
    - `cai_xanh` / Brassica juncea
    - `ngo` / Coriandrum sativum
    - `cai_cuc` / Glebionis coronaria
    - `rau_muong` / Ipomoea aquatica
    - `xa_lach` / Lactuca sativa

11. Primary geographic applicability is Vietnam first. Former Binh Dinh / current Gia Lai is the study area. International sources may be used later for gap filling.

12. Do not invent agronomic thresholds, pesticide legality, chemical dosage, or scientific parameters.

## Evaluation after each meaningful change

- Weather, RAG and Decision changes must identify the affected evaluator,
  frozen inputs/cohort, baseline, metric direction and evidence output path.
- Run the relevant measurement after a change. Compare before/after only on
  identical questions, clocks, reference population and knowledge snapshot;
  report regressions and excluded/missing cases alongside improvements.
- Use `python -m pipelines.system_evaluation run --output <new-directory>` for
  the shared component scorecard, and its `compare` command for compatible runs.
  Keep prior runs immutable. Use focused evaluators for narrower changes.
- Software checks, citation identity and answer coverage are distinct from
  forecast skill and independent semantic/agronomic correctness. Never replace
  absent labels with generated gold, zero error, or a fabricated accuracy score.
- Preserve held-out questions for final scoring; existing development questions
  used to repair code must remain labelled development regressions.

## Persistent development rationale and handoff

- Preserve the user's three-layer requirement across handoffs: (1) numerical
  Weather facts become source-backed, measurement-compatible descriptions;
  (2) crop age/date origin maps to supported growth stages and environmental
  references, with explicit Weather/reference differences; (3) source-backed
  work conditions and effects support candidate actions and explanations.
  This covers all core work families below. A knowledge graph is optional;
  select storage/retrieval by the task and evidence, not by the user's mention
  of a technology. Prompt changes or graph/path counts alone do not fulfill it.

- In every development progress/final reply, name the numbered stage from
  `docs/development/AGRO_WEATHER_DECISION_PLAN.md` and the exact subsystem
  being changed (for example crop/work context, retrieval selection, candidate
  planning or answer generation). State which subtask is done, the measured
  outcome and the next dependency. Do not imply a whole stage passed when only
  one capability passed, or silently change stages after a context handoff.
- The answer-system scope is all core farm work: irrigation, drainage,
  fertilization/fertigation, spraying/pest management, sowing/transplanting,
  harvest, and weather-related scheduling across these tasks. Fertilization is
  a current regression target, not the entire product. Read the scope matrix
  in `docs/development/DEVELOPMENT_EVIDENCE_LOG.md` after context handoffs.
  For shared selection/planning/rendering changes, report which task families
  were actually evaluated and which remain unmeasured; do not claim overall
  readiness from fertilizer cases alone or silently replace the frozen cohort.
- Before changing Weather, agricultural RAG, Decision or answer generation, read
  `docs/development/DEVELOPMENT_EVIDENCE_LOG.md` and its linked latest evidence.
  Use it together with the current project plan; do not restart completed work
  or treat a historical "next step" as the current priority.
- After each meaningful development/evaluation round, update that log with the
  concrete user-visible failure, case IDs, observed input/source properties,
  verified facts versus hypotheses, why the problem is difficult, the chosen
  change and its rationale, paired results/regressions, evidence paths, adoption
  decision and the next unresolved dependency. Preserve earlier entries and
  immutable experiment reports; supersede a conclusion explicitly when needed.
- In progress/final replies, explain the relevant cause and actual answer-level
  effect briefly, plus the next unresolved step. Link the log/report for detail.
  Do not repeat all historical caveats in every reply or imply that test counts,
  coverage, shorter answers, or an exact fallback prove better farmer advice.
- Do not claim "best answer" from a development self-review. Record the scope,
  reviewer/model actually used, missing labels and whether serving changed.
  Keep Weather and RAG contributions distinct and reuse compatible saved work.

## Weather AI research reporting

For every Weather AI phase, follow `docs/weather/WEATHER_AI_RESEARCH_REPORTING.md`.
Archive the configuration, data/code versions and checksums, parameters, seed
policy and execution environment. Produce methods and experimental results
reports, reproducible CSV metrics/comparisons, publication PNG figures with
captions, intermediate data or raw predictions, an experiment manifest and a
GO/NO-GO decision. Use actual measurements only. Mark findings VERIFIED,
EXPERIMENTAL, PROPOSED or NOT_AVAILABLE. Never invent missing historical
metadata, metrics, learning curves or improvements. Compare models on the same
valid cohort and never select models with the test set. Record failures,
limitations, unavailable metrics and non-improvements. Data-only phases report
processing/validation evidence and do not run training merely to fill a report.

## Frontend UI/UX Workflow

These rules apply only to frontend/UI/UX work. Do not use design skills for unrelated backend, data, model, RAG, infrastructure, or documentation tasks.

### Automatic skill selection

- Proactively use `frontend-design` for interface design, layout, typography, colour, spacing, design-system work, or a frontend visual refresh.
- Proactively use `design-taste-frontend` to improve visual quality and user experience, review an interface, or validate responsive presentation.
- Combine both skills for a substantial page or system redesign: use `frontend-design` for the design direction and system, and `design-taste-frontend` for the product-level polish, interaction and visual QA.
- The user does not need to invoke `$frontend-design` or `$design-taste-frontend` explicitly. First confirm that the matching installed skill is accessible and read its `SKILL.md` before applying it.

### Design and implementation rules

- Inspect the existing frontend structure, components, tokens and UI library before editing.
- Preserve one consistent design language across the application: colour, typography, spacing, radius, shadows, layout and interaction patterns must remain coherent.
- Reuse existing components, design tokens and UI-library primitives whenever they fit; do not create a separate visual style per page.
- Deliver a modern, professional, minimal and practical interface that remains clear for real users, not just a visually attractive mock-up.
- Verify desktop, tablet and mobile layouts. Do not overuse gradients, animation, effects or decorative elements; motion must support interaction and respect reduced-motion preferences.

### Motion design system

- For frontend design, upgrade or UI-repair work, read `docs/design/MOTION_SYSTEM.md`, review `.agents/skills/nongtrai-motion/SKILL.md`, and apply only the motion categories that serve the requested route.
- Do not make continuous animation the default. Ambient motion is reserved for contexts such as the public Landing Page; operational, Weather, form, chat, and admin routes normally use entrance, interaction, or data-state feedback instead.
- Reuse the project motion primitives and tokens before adding a dependency. Verify rendered movement at timed checkpoints in a browser, including reduced-motion, responsive layouts, clipping, and overlays; source declarations or a successful build alone are insufficient proof. The public Landing Living Weather Canvas is the sole product-mandated always-on exception: it continues painting under reduced-motion, while UI entrance, scroll, form, Weather, chat, and admin motion still follow the accessibility preference.

### Functional safeguards for UI-only work

- When the request is limited to UI/UX, do not change business logic, APIs, data structures or user-facing behaviour beyond the requested presentation and interaction improvements.
- Prefer targeted refactoring and reuse over rewriting the entire frontend. Do not add dependencies unless they are necessary for the requested result.
- Preserve existing functionality and run the relevant lint, typecheck, build and tests after frontend changes.
