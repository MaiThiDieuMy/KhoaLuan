# Phase4B — dataset QC handoff, independent of acquisition

24/11/2026. **PREPARED_VALIDATION_ONLY_PENDING_REAL_DATA**.
No actual dataset package or Kaggle model run has been produced here.
No downloader, CDS client, credentials, TIGGE, Gold, MOS or soil payload is included.

1. Operator separately downloads the locked exact-support requests. Preparation
   does not start downloads or resume the old SP job.
2. Run repository `pipelines/weather/multilevel_dataset.py preflight`, then build,
   verify and package with the commands in the acquisition report. Original
   surface/Y and raw files remain immutable. Failed build is not DATA_READY.
3. Upload the prepared ZIP as a private Kaggle Dataset, with its `dataset/` and
   `canonical/` directories extracted. Import `weather_ai_phase4b_qc.ipynb`.
   Run with Internet OFF; CPU is sufficient for chunked hash/numerical QC.
4. Notebook rechecks hashes, finite values, six-hour interval counts, exact L28
   times, split/purge, below-ground masks, train-only normalization and one X/Y
   shape. It writes only a QC receipt in `/kaggle/working`.

Expected X: `[28,17,41,41]`, accompanied by a missing/below-ground mask.
SP: QC auxiliary only. Y: `[60,7,6,3]`, original canonical reference.
All frozen 12,802 origins retained with D0 eligibility flags; no hidden cohort
drop. D1 terrain mask may be nonzero. A masked spatial encoder/training policy
must be frozen and tested before training; finite extrapolated values are not
accepted as physical above-ground observations.

**NO-GO training now**. This is a runnable validation handoff after real data
arrives, not a runnable 24-fit training release. The existing Phase4A protocol
(core/spatial controlled arms, three fixed seeds, L28/H60, same cohort and budget)
remains the design reference. The trainer/resource smoke/frozen training
configuration are NOT_AVAILABLE in this preparation and need a separate gate.
Full dataset numeric acceptance and forecast skill remain NOT_AVAILABLE.

The package step refuses to overwrite a ZIP and excludes acquisition modules.
Do not import result ZIP Python at local acceptance; a future trusted importer
must use trusted source and explicit hashes. No production MOS/RAG changes.
