# Seven-target quantile extension — handoff v1

PREPARED_FOR_KAGGLE_CONDITIONAL_MEASURED_PREFLIGHT; no new model/results yet.
Upload private Dataset from `.runtime/weather_ai_surface18/seven_target_quantile_v1_20261124_input.zip`.
Import `weather_ai_seven_target.ipynb` from this folder; attach exactly this input.
CPU/Internet ON for isolated dependencies; no GPU/Torch or weather acquisition.
Run cells top-to-bottom. INPUT_PATH auto-detects ZIP or extracted matching manifest;
do not use Phase6B/surface_v3 input. RUN_ID is experiment identity, handoff staysv1.
Stages:preflight→fit→predict_development→calibrate→predict_outer→derive→fixtures→
evaluate→reproduce→package. Up to72new non-rain fits; rainfall never refit/reselected.
MAX_NEW_FITS optionally slices a session; rc75exports checkpoint and stops later
cells. Fresh session: attach checkpointZIP, keep same input/RUN_ID, set CHECKPOINT_PATH.
Existing run folders retain current state; stale checkpoint is not reapplied.
Download `seven_target_quantile_v1_results.zip` and `seven_target_quantile_v1_results.checksum.json`.
Completed sealed stages verify/skip. Export is not acceptance or operational approval.
One local-only native historical model test may skip on Kaggle because that old
weight is deliberately not uploaded; new saved-weight fixtures run after fit.
Local acceptance uses trusted importer/source and local_bindings.json, never code
inside downloaded result ZIP. See report handoff_manifest/manual commands.
