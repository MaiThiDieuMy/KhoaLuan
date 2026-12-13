# Surface18 v2 — conditional Kaggle handoff

Import weather_ai_surface18.ipynb; attach phase4b_surface18_v2_20261124_input.zip
from the path/hash in the implementation-v2 handoff_manifest.json. v1 remains
archived; do not mix inputs. First cell isolates binary runtime, second verifies
code/data and actual resource/device preflight, third runs all scientific stages
only when gates pass. No local weather-data training/evaluation. Download the
result ZIP and .checksum.json; acceptance requires a separate trusted local
importer (not supplied in this version). Keep all failures/checkpoints.

Selection: validation mean of three fixed seeds, never historical test. All
six controls retained, no change to horizon/scope when session/resource limited.
Runner may pause at epoch boundary; resume same working folder/input/config.
Before ending a Kaggle session retain `/kaggle/working/weather_ai_surface18_v2/`
including `research_run`; cross-session checkpoint export is NOT implemented
in this notebook yet. Do not call a paused run completed. Actual full runtime,
Kaggle execution and result acceptance remain NOT_AVAILABLE until user run.
MOS lineage/operational initial states/independent agricultural gold stay blocked.
