from __future__ import annotations

import pytest

from pipelines.admin_worker import _command


class Operation:
    def __init__(self, operation_type: str, payload: dict | None = None):
        self.operation_type = operation_type
        self.payload = payload or {}


def test_worker_uses_fixed_commands_only() -> None:
    assert _command(Operation("weather_update")) == ["-m", "pipelines.weather.operational", "run"]
    assert _command(Operation("rag_verify")) == ["-m", "pipelines.knowledge.verify_archive_clean"]
    with pytest.raises(ValueError, match="Unsupported"):
        _command(Operation("shell", {"command": "docker rm -f"}))


def test_reprocess_requires_explicit_run_time() -> None:
    with pytest.raises(ValueError, match="run_time"):
        _command(Operation("weather_reprocess"))
    assert "--reprocess" in _command(Operation("weather_reprocess", {"run_time": "2026-10-25T00:00:00Z"}))
