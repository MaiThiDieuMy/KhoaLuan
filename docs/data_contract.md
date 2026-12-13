# Data contract

## Time and area

- External request dates are normalized in `Asia/Ho_Chi_Minh`; timestamps in
  PostgreSQL and pipeline records are UTC and must include an offset.
- The maximum requested horizon is 15 calendar days. If no period is explicit,
  the configured three-day period is shown to the user.
- Service coverage is the actual retrieval area in
  `data/weather/geography/binh_dinh_geography_metadata.json`: latitude
  13.50–14.75 and longitude 108.75–109.25. The nearest persisted grid and
  its distance are returned; a location outside this rectangle is not guessed.

## Weather model input

The imported model in `artifacts/weather/model_spec.json` accepts one target
row per grid point and lead time. Mandatory model columns are:

```text
lead_time_hours, latitude, longitude, run_month, run_day,
feature_10u, feature_10v, feature_2d, feature_2t,
feature_gh_500hpa, feature_q_850hpa, feature_sp, feature_ssr,
feature_str, feature_t_850hpa, feature_tcc, feature_tcw, feature_tp,
feature_u_850hpa, feature_v_850hpa, target, tigge_value
```

`target` is exactly one of `10u`, `10v`, `2d`, `2t`, `ssr`, `str`, or `tp`;
`lead_time_hours` is 6–360. The pipeline retains this feature ordering through
the imported `make_features` implementation. It predicts a signed error and
adds it to `tigge_value`, using the supplied target scales.

The normal import also needs `run_time` (or job-level run time) and, for
accumulated targets, explicit `interval_start` and `interval_end`. It derives
`valid_time = run_time + lead_time_hours` only when `valid_time` is omitted.
Confirmed target units from the research contract are: `10u`, `10v` =
`m s**-1`; `2d`, `2t` = `K`; `tp` = `kg m**-2`; `ssr`, `str` = `J m**-2`.
No daily conversion is performed.

`tp`, `ssr`, and `str` are accumulated variables. The verified training logic
uses an explicit six-hour difference between cumulative ECMWF forecast steps;
it never adds cumulative values across records. Instantaneous fields have a
zero-width interval at `valid_time`.

## Weather output

Each `forecast_values` record contains `run_id`, `grid_id`, `valid_time`,
`lead_time_hours`, `target`, raw and corrected values, exact unit,
`interval_start`, `interval_end`, and quality flags. The uniqueness key is
`(run_id, grid_id, valid_time, target, interval_start, interval_end)`, making
the same forecast import idempotent.

## Knowledge documents

Accepted upload formats are PDF, DOCX, TXT, and HTML. A scanned/no-text PDF is
placed in `needs_ocr`; it is not silently indexed. Text chunks carry
`document_id`, `chunk_id`, title, organization, URL, publication date, crop
tags, knowledge group, geography, page/section, version, content hash and
`is_active`. Embeddings use `passage: ` for document chunks and `query: ` for
questions, with normalized vectors.

The allowed crop IDs are `cai_xanh` (Brassica juncea), `ngo` (Coriandrum
sativum), `cai_cuc` (Glebionis coronaria), `rau_muong` (Ipomoea aquatica), and
`xa_lach` (Lactuca sativa). Crop-neutral sources remain eligible to retrieval.

## Model provenance

The supplied model spec declares train 2018–2021, validation 2022, and test
2023. `dataset_manifest.json` actually lists 67 month partitions: missing
train months are 2018-11, 2018-12, 2019-02, 2019-12; validation is missing
2022-05; all 2023 test months are listed. This is provenance metadata, not a
claim that missing data has been regenerated.
