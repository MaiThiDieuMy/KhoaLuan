# Seven-target quantile extension — locked handoff v1

24/11/2026, existing surface only.60leads/360h,18grid, allseven targets.
Six non-rain LightGBM quantile heads(.1/.5/.9), fixedL28,4chronological folds2020–2023;
at most72fits/17,280rounds, one20261124 stable SHA-derived seed policy. Uniform natural
case sampling without replacement180kfit/40ktune; no class weighting/oversampling.
Fit base_fit, early stop base_tune, no after-tuning refit. Features only past28states,
trailing summaries and known grid/lead/calendar. Future frozen forecasts never features.
Offsets per target/alpha fit global calibration_fit on40ksampled cases, min100cases/
30origin-days else identity. Select raw_sorted or offset_sorted on calibration_selection
by mean3-alpha pinball, tie1e-12 prefers raw. Keep raw crossing, sorted/support, offset
and selected arms; SSR nonnegative projection only, STR signed; Td>T quantile flags,
no hidden correction based on outer errors. Finite quantiles imply no full-CDF CRPS.
P0 uses unique base-fit label-state indices, month/validUTC/grid fallback100states.
Daily comparator repeats the latest observed matching UTC phase, degenerate quantiles.
Rain adjusted quantiles/primary4/pi/joint5 and controls remain frozen Phase6B; no new
rainfall fit/calibration/policy or replacement of the independent joint5 diagnostic.
Exact accepted chronological roles/cohort/ref and18grid: no dropped cases or regrid.
Labels of earlier role end before next origin; all history/horizon QC must pass.
Evaluate per target/lead/Hprefix/group/origin-year/month/calendar-season/grid.
Paired non-overlapping calendar-origin blocks30/60days, gap-separated,2000replicates,
fixed SHA seeds; save raw weights/IDs/deltas. Nominal unadjusted95%, no p-values or
confirmatory significance; historical outer exposed and folds/lead/grid dependent.
All predictions/keys/ref/weights/curves/trials/NA/non-improvements preserved. Rain
rows are frozen controls, not new discoveries. Report native units, strict/weak
coverage for zero atoms; reversed raw endpoints produce interval NA, not row drops.
CPU4threads/RAM8GiB/session6h; proposed output bytes/config locked; real post-install
preflight recomputes remaining+export+safety. Pause/checkpoint on shortage; no scope
reduction. Model fits committed per head; interrupted uncommitted work quarantined.
Native reload fixtures8fixed calibration-selection cases per fold/target/alpha;
576values total, tolerance rtol2e-6/atol1e-6. Trusted local importer never executes
downloaded Python/pickle or runs full evaluator. Same-runtime reproduction is not
independent confirmation. No production switch, warnings/agricultural use/source
approval, upper-air/D1/Aurora acquisition or weather/model download in preparation.
