# Surface-only handoff

Input ZIP location/hash: current implementation report handoff_manifest.json.
Import weather_ai_surface18.ipynb and attach that exact ZIP. Existing isolated
binary-only runtime bootstrap is reused; package includes no raw GRIB, secrets
or acquisition code. Internet is needed only for dependency wheels, not weather.
Preflight verifies data/code and measures resources on Kaggle with two train
inputs. Training remains NO-GO because matched evaluator/full output stage is
not yet connected. This is an engineering handoff, not a completed science run.
Do not use old Phase4B multilevel acquisition plan. See PROTOCOL.md and config.
