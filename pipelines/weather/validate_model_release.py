"""Command-line validation for a local weather-model release."""
from __future__ import annotations

import json

from app.core.config import get_settings
from pipelines.weather.contracts import weather_contract
from pipelines.weather.model_release import validate_weather_model_release


def main() -> None:
    settings = get_settings()
    contract = weather_contract(str(settings.weather_contract_path))
    corrector = validate_weather_model_release(settings, contract)
    print(json.dumps({
        "status": "valid",
        "model_version": settings.weather_model_version,
        "targets": corrector.spec["targets"],
        "lead_time_hours": [
            corrector.spec.get("min_lead_hours", contract["forecast"]["lead_time_hours"]["start"]),
            corrector.spec.get("max_lead_hours", contract["forecast"]["lead_time_hours"]["end"]),
        ],
    }))


if __name__ == "__main__":
    main()
