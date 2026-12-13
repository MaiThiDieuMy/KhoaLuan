# Surface18 v3 — checkpoint and trusted acceptance enabled

Use weather_ai_surface18.ipynb and the exact input ZIP/hash from current
implementation handoff_manifest.json. No old v1/v2 input mixing. CPython3.10–3.13,
isolated binary runtime, pinned Torch2.9.1 CUDA12.6 profile, post-install preflight.
18 scientific fits/all60leads/all7targets/all18grid retained, no test selection.

Notebook runs separate stages. If train returns PAUSED, checkpoint ZIP + checksum
is exported automatically and execution stops before predict/evaluate. Download
checkpoint; attach in next session and set CHECKPOINT to that path. Same input,
run folder, config and device are required. Resume checks committed epoch hashes;
uncommitted files retained for diagnostics. No checkpoint is a completed result.
Manual `worker('checkpoint')` is allowed after worker returns, never while active.

After all stages, download result ZIP + .checksum.json. Trusted local inspection:
`python -X utf8 pipelines/weather/surface_artifacts.py inspect --archive <ZIP>`.
Dry-run acceptance:
`python -X utf8 pipelines/weather/surface_artifacts.py import --archive <ZIP> --checksum <JSON> --trusted-input-dir kaggle/weather_ai/surface_v3`.
Official import adds `--execute-import --destination reports/weather_ai/surface_runs/<NEW_RUN>`.
No downloaded code/pickle is executed. Acceptance is hashes/source/cohort/shape
and bounded saved-weight smoke; full independent metric replay is not asserted.
No genuine new Kaggle run/results exist at preparation. No operational release.
