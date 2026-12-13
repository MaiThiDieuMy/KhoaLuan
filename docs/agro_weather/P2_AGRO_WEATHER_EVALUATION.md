# P2 — Agro-Weather Scientific Evaluation

Date: 2026-11-02 (UTC)  
Overall status: **PARTIAL** — the frozen historical TIGGE–ERA5 experiment
supports a paired weather-forcing result, but it does not validate the current
ECMWF Open Data IFS runtime, farm ET0, irrigation amount, crop yield, or field
benefit.

## Scope and safeguards

P2 read P0/P1, the weather context/evaluator code, the V2 risk evaluator,
published V2 fact inventory and README. It did not retrain, download historical
data, change a MOS release, modify production settings, approve facts, or
write RAG/Qdrant data.

The only numerical experiment reads the immutable
`artifacts/weather/research/test_predictions.parquet` used in P1 (SHA-256
`341feaf3faa159ceb03122669f3e51bfafb4f3a213ab7bd6f5d385b2f9ef18c0`). It
contains 2,759,400 rows: seven targets × 394,200 forecast identities, daily
issue times from 2023-01-01T00Z through 2023-12-31T00Z, 18 grid points and
6–360 h leads. It is historical `TIGGE ecmf/cf` paired with ERA5 — **not**
ECMWF Open Data IFS. P0 already established only metadata/runtime compatibility
for the Open Data path; no aligned Open Data–ERA5/station reference exists.

| Check | Actual result | Status | Evidence |
| --- | --- | --- | --- |
| Leakage/product separation | P2 reads a pre-existing chronological 2023 test artifact and never fits/selects a model; Open Data is not mixed in. | PASS | P1 report; evaluator identity checks. |
| Raw/MOS forcing alignment | RAW TIGGE, MOS and ERA5 share target, issue time, lead, latitude and longitude; accumulated fields remain six-hour intervals. | PASS | P1 artifact contract; `agro_weather_evaluation.py`. |
| Open Data agricultural skill | No matched Open Data IFS verification data or farm labels. | NOT_EVALUATED | P0/P1 inventories. |
| Crop outcome / irrigation validation | No soil, irrigation, effective-rainfall, yield, disease, farmer or expert outcome labels. | NOT_EVALUATED | V2 facts and P2 risk CSV. |

## 1. Scientific basis and data-contract audit

### ET0, ETc and input semantics

FAO-56 defines reference ET using the Penman–Monteith method and relates crop
ET to reference ET through crop coefficients and local conditions
([FAO-56](https://www.fao.org/4/x0490E/x0490e00.htm)). In the frozen test set,
the paired variables available for recalculation are `2t`, `2d`, `10u`, `10v`,
`ssr` and `str`. P2 calculates a **daily standard-pressure PM sensitivity**:

```text
ET0 = [0.408 Δ (Rn − G) + γ 900/(T+273) u2 (es − ea)]
      / [Δ + γ (1 + 0.34 u2)]
```

- Four complete six-hour intervals form one `Asia/Ho_Chi_Minh` local day;
  partial first/last days are excluded. This yields 91,980 forecast-days.
- `T`, `Tmin`, `Tmax` come from `2t` (K→°C); `ea` comes from dew point (`2d`);
  `u2` is speed from 10-m vector wind then transformed to 2 m using the
  FAO-56 logarithmic height relation.
- `ssr` and `str` are six-hour accumulated surface net short-wave and net
  thermal radiation in J m⁻². They are summed as `Rn = Σ(ssr + str)/10⁶` in
  MJ m⁻² d⁻¹. This preserves accumulation intervals — it does not sum
  instantaneous fluxes. ECMWF documents net surface radiation as accumulated
  time-integrated energy; conversion to W m⁻² would require division by the
  accumulation duration ([ECMWF parameter documentation](https://confluence.ecmwf.int/spaces/CKB/pages/272323672/Copernicus%2BEuropean%2BRegional%2BReAnalysis%2BCERRA%2Bproduct%2Buser%2Bguide)).
- Daily soil heat flux is set to zero, as in the FAO daily form. The frozen
  output file lacks surface pressure and grid elevation, so γ uses a fixed
  101.3 kPa standard-pressure assumption for **all three paired inputs**.
  This makes RAW/MOS/ERA5 comparison internally consistent but prevents a
  site-valid absolute ET0 claim. Any negative computed daily value is clipped
  to zero as a physical ET0 output constraint and retained only as a derived
  calculation, not model training.

The application’s hourly display currently passes through the provider’s
`et0_fao_evapotranspiration`; it does not derive an ET0 from MOS. Its service
correctly retains preceding-hour interval boundaries and says that it does not
derive ETc or irrigation volume. P2 does not change that behavior.

`ETc = Kc × ET0` is **not evaluated**. The FAO lettuce/spinach Kc table is
still `REVIEW_REQUIRED`, is not crop-/field-stage-resolved for a Vietnamese
leaf-lettuce farm, and no locally observed stage, soil state, irrigation or
effective-rainfall input exists. No Kc is mapped from DAS/DAT.

### RAG fact eligibility

The read-only fact inventory has 35 facts total: 14 `PUBLISHED`, 18
`REVIEW_REQUIRED`, 3 `REJECTED`; evidence remains scoped the same way. P2 uses
only the 14 published IDs cited in its CSV. `AGE_SPECIFIC → observed
STAGE_SPECIFIC → CROP_GENERAL` remains the retrieval order. The risk evaluator
allows a risk only for an approved/published, age-compatible fact with a cited
numeric comparator; a general range can only produce a neutral
`reference_comparison`, never an age-specific stress verdict.

| Forecast target | P2 agronomic role | Historical conclusion | Decision boundary |
| --- | --- | --- | --- |
| `2t` | Daily temperature terms in ET0; source-backed general temperature-reference comparisons. | P1 aggregate error improves; P2 improves recognition of lettuce >25°C reference (CSI 0.776→0.864). | A general reference is not an age-specific heat-stress alert. |
| `2d` | Actual-vapour-pressure term in ET0. | P1 aggregate error improves; contributes to the paired ET0 improvement. | Does not measure canopy or root-zone humidity. |
| `10u`, `10v` | Combined and adjusted to 2-m wind in ET0. | P1 aggregate error improves; included in daily ET0 calculation. | 10-m grid wind cannot establish crop-canopy wind damage; no published threshold. |
| `ssr` | Net-radiation term after interval accumulation. | Aggregate historical skill improves, but P1 finds 30/60 six-hour lead bins worse than RAW. | Retain lead-level caveat; no radiation stress/action threshold is published. |
| `str` | Signed net-thermal-radiation term after interval accumulation. | P1 aggregate error improves at all reported leads; included without non-negative clipping. | It is a radiation-energy term, not a direct crop action. |
| `tp` | Six-hour rain presence and rainfall context. | Continuous amount error improves, but rain CSI falls from 0.632 to 0.601 as false alarms rise. | No common crop-harm threshold or automatic irrigation-deferral rule. |

## 2. Historical impact of MOS on derived ET0

All metrics in [P2_et0_comparison.csv](P2_et0_comparison.csv) identify the
source, sample size, formula and pressure assumption per row. ERA5-derived
ET0 is the comparison reference, **not** a field lysimeter/ET measurement.

| Method | n daily forecasts | MAE (mm d⁻¹) | RMSE (mm d⁻¹) | bias (mm d⁻¹) | RMSE skill vs RAW |
| --- | ---: | ---: | ---: | ---: | ---: |
| RAW TIGGE | 91,980 | 0.686 | 0.944 | +0.066 | reference |
| MOS | 91,980 | 0.584 | 0.792 | −0.005 | +16.07% |
| MOS + production physical constraint | 91,980 | 0.583 | 0.792 | +0.008 | **+16.14%** |

The constrained-MOS ET0 improvement is positive at all 14 complete daily-lead
bins: 7.96% at 18 h (smallest) through 20.86% at 282 h (largest). By
valid-time season the constrained MOS RMSE skill is +17.71% (DJF), +11.96%
(MAM), +19.23% (JJA), and +14.14% (SON). These conditional historical values
are suitable for a thesis result table only when labelled exactly as
TIGGE–ERA5 / standardized-pressure derived ET0, not farm performance.

P1 found 30 of 60 individual `ssr` lead bins with worse MOS RMSE than RAW.
They alternate in pairs (e.g. 18/24 h, 42/48 h), so every complete local day
contains two and simple day-level grouping cannot isolate their effect. P2
therefore used a component-substitution attribution diagnostic:

| ET0 forcing on the same 91,980 days | RMSE | skill vs RAW | Interpretation |
| --- | ---: | ---: | --- |
| Constrained MOS as supplied | 0.792 | +16.14% | Historical result. |
| Replace MOS `ssr` at the 30 bad bins with RAW `ssr` | 0.796 | +15.65% | RAW substitution makes derived ET0 slightly worse; the single-target `ssr` failure does not reverse aggregate ET0 gain. |
| Replace those `ssr` values with ERA5 | 0.784 | +16.99% | Upper-bound attribution only; ERA5 is future verification and cannot be used operationally. |

Thus, the bad `ssr` bins remain a real component-level qualification, but
cannot by themselves be cited as proof that MOS ET0 is worse. They warrant
future Open Data verification and radiation-model diagnosis.

## 3. Weather alerts and decision boundaries

`POD`, `FAR` and `CSI` use the NOAA/NWS contingency definitions documented in
the [verification reference](https://www.weather.gov/media/owp/oh/rfcdev/docs/dohVerif_edwin.pdf).
The full counts, time basis, threshold/source and formula are in
[P2_risk_event_metrics.csv](P2_risk_event_metrics.csv).

| Event (six-hour) | RAW POD / FAR / CSI | MOS POD / FAR / CSI | Result |
| --- | --- | --- | --- |
| Meteorological rain presence ≥0.1 kg m⁻² per 6 h | 0.778 / 0.229 / 0.632 | 0.953 / 0.381 / 0.601 | MOS finds more ERA5 wet intervals but adds 79,547 false alarms (131,595 vs 52,048); CSI is lower. **Do not automatically defer irrigation.** |
| Leaf lettuce temperature above published 25°C general reference | 0.794 / 0.029 / 0.776 | 0.924 / 0.070 / 0.864 | Better recognition of an out-of-reference condition. It is not a 15-day stress warning. |
| Upland water-spinach temperature outside published 25–30°C general reference | 0.884 / 0.245 / 0.687 | 0.857 / 0.138 / 0.753 | Better CSI and FAR, lower POD. It remains a general condition comparison, not damage/risk by age. |

There is no valid published threshold to evaluate crop-specific wind risk,
root-zone water need, or rain-based irrigation deferral. All three are recorded
as `NOT_EVALUATED`, rather than using a common rain threshold across crops or
stages. Rainfall/RH cannot establish field capacity, flood duration or root
zone water content. This is consistent with irrigation-DSS literature, which
requires climate demand, crop characteristics and local soil/management
conditions ([Tolomio & Casa, 2020](https://doi.org/10.3390/rs12233945);
[Calera et al., 2017](https://doi.org/10.3390/s17051104)).

## 4. Crop-age scenarios

[P2_crop_scenarios.csv](P2_crop_scenarios.csv) contains the requested nine
age cases, each with the exact published V2 fact IDs, permitted conclusion and
explicitly prohibited inference. None is a field trial or a live forecast.

| Crop / age | Evidence-consistent handling | Status |
| --- | --- | --- |
| Cải xanh 7 DAS | A published Vietnamese experimental transplant checkpoint exists, but it is protocol context only — not a weather or irrigation rule. | PARTIAL |
| Cải xanh 12 DAS | Rainy-season protection may be cited only when season/field context is known; no numeric rain or age-specific action. | PARTIAL |
| Cải xanh 25 DAS | No published age-specific weather, Kc, soil-water or wind fact. | NOT_EVALUATED |
| Xà lách 5 DAS | Compare weather with 15–25°C only as `CROP_GENERAL` reference context. | PARTIAL |
| Xà lách 15 DAS | Rainy-season and moisture/flooding context can be cited; no stage inferred and no soil moisture inferred from forecast. | PARTIAL |
| Xà lách 30 DAS | Post-transplant moisture statement applies only when that stage is observed; it has no volume/threshold. | PARTIAL |
| Rau muống cạn 10 DAS | Compare with 25–30°C only as `CROP_GENERAL` reference context. | PARTIAL |
| Rau muống cạn 20 DAS | Do not infer 4–5 leaves. Raised-bed rainy-season context has no rain/wind threshold. | PARTIAL |
| Rau muống cạn 30 DAS | 4–5-leaf thinning is eligible only if directly observed; upland-water statement has no irrigation rate. | PARTIAL |

## 5. Related work and reproducibility

[P2_related_work.md](P2_related_work.md) contains verified method references,
data/metric framing, crop technical sources and precise similarities/differences.
It does not import external numerical results as this project’s findings.

Reproduce without network access:

```powershell
$env:PYTHONPATH = "$PWD\backend;$PWD"
python -m pipelines.weather.agro_weather_evaluation `
  --predictions artifacts/weather/research/test_predictions.parquet `
  --p1-by-lead docs/weather/mos_validation/P1_skill_by_lead.csv `
  --output-dir docs/agro_weather
```

The evaluator checks expected targets, unique identity and 2023 issue dates;
it reads artifacts and writes only the three P2 output CSVs.

## 6. Regression evidence

| Check | Result | Evidence |
| --- | --- | --- |
| P2 unit tests | PASS | `python -m pytest -q tests/test_agro_weather_evaluation.py` → 2 passed. |
| P2 evaluator | PASS | Recomputed 2,759,400 rows into 91,980 complete local days; outputs above. |
| Full active regression suite | PASS | `PYTHONPATH="$PWD\\backend;$PWD" python -m pytest -q tests` → 134 passed, 1 skipped; one existing SQLAlchemy 2.0 deprecation warning. |
| Frontend build | PASS | `frontend: npm.cmd run build` → production bundle built; existing >500 kB chunk-size warning only. |

## 7. Required answers and conclusion

1. **Does MOS improve ET0 over RAW?** **PASS, historically and conditionally.**
   On the frozen TIGGE–ERA5 data, constrained MOS reduces derived ET0 RMSE by
   16.14% (0.944→0.792 mm d⁻¹). This is not an Open Data or field-ET0 claim.
2. **Which variables/leads make ET0 worse?** `ssr` MOS is worse than RAW at
   30/60 six-hour bins, especially alternating night/transition bins. Yet the
   daily ET0 result stays positive at all 14 evaluated day-lead bins. Replacing
   those MOS SSR values with RAW slightly worsens ET0; ERA5 replacement offers
   a small, non-operational upper-bound improvement.
3. **Does MOS help rain risk or create false alarms?** **Mixed / PARTIAL.** It
   raises rain-presence POD (0.778→0.953) but FAR (0.229→0.381) and lowers CSI
   (0.632→0.601). It is not sufficient for automatic irrigation deferral.
4. **Is there enough basis for age-specific recommendations for all three
   crops?** **NO / PARTIAL.** Published general references support transparent
   context for lettuce and upland water spinach; no age-specific weather
   threshold covers the requested cases, and stage is never inferred from age.
5. **What agronomic benefit is supported?** A historically better weather
   forcing proxy for derived ET0 and some source-limited general condition
   comparisons. Benefits not proven: farm ET0 accuracy, irrigation savings,
   yield, disease reduction, crop-stress detection and farmer outcomes.
6. **What may go into the thesis?** The frozen-data design, input/interval
   semantics, ET0/error/season/lead tables, rain POD–FAR–CSI trade-off, SSR
   sensitivity, V2 scope safeguards and limitations. Do not state MOS is
   superior for Open Data IFS, farms, or irrigation decisions.

**Release decision:** retain research/local-demo status. The work is
scientifically useful as a bounded historical evaluation, but decision-grade
agro-weather advice remains blocked until an independently paired Open Data or
station evaluation, field pressure/elevation/soil inputs, crop-stage evidence,
and agronomic outcome validation exist.
