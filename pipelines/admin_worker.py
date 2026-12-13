"""Execute only allow-listed admin operations created by the API.

This is a small PostgreSQL-backed worker, not a general shell endpoint or a
new message broker. It reuses the existing operational/synchronizer commands
and persists bounded stdout/stderr in the admin operation row.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.config import get_settings
from app.models import AdminOperation
from pipelines.monitoring import worker_pulse


COMMANDS = {
    "weather_update": ["-m", "pipelines.weather.operational", "run"],
    "rag_sync": ["-m", "pipelines.knowledge.sync_archive_clean", "--ingest", "--progress-every", "10"],
    "rag_verify": ["-m", "pipelines.knowledge.verify_archive_clean"],
    "model_verify": ["-m", "pipelines.weather.release", "verify"],
    "model_register": ["-m", "pipelines.weather.register_mlflow"],
    "model_prepare": ["-m", "pipelines.weather.release", "prepare", "--artifact-dir", "/app/artifacts/weather"],
}


def _claim() -> AdminOperation | None:
    with SessionLocal() as session:
        stale_before = datetime.now(timezone.utc) - timedelta(hours=2)
        stale = session.scalars(
            select(AdminOperation).where(
                AdminOperation.status == "running",
                AdminOperation.started_at.is_not(None),
                AdminOperation.started_at < stale_before,
            )
        ).all()
        for item in stale:
            item.status = "failed"
            item.error_message = "Admin worker found an operation left running for more than two hours; resubmit after checking logs."
            item.progress = {"phase": "failed", "reason": "stale_worker_state"}
            item.completed_at = datetime.now(timezone.utc)
        if stale:
            session.commit()
        item = session.scalar(
            select(AdminOperation)
            .where(AdminOperation.status == "queued")
            .order_by(AdminOperation.created_at.asc())
            .with_for_update(skip_locked=True)
        )
        if item is None:
            return None
        item.status = "running"
        item.started_at = datetime.now(timezone.utc)
        item.progress = {"phase": "running"}
        session.commit()
        return item


def _command(item: AdminOperation) -> list[str]:
    payload = item.payload or {}
    if item.operation_type == "rag_sync" and not get_settings().rag_v1_writes_enabled:
        raise ValueError("V1 RAG write freeze is active; rag_sync must be explicitly re-enabled by configuration.")
    if item.operation_type == "weather_reprocess":
        run_time = str(payload.get("run_time") or "")
        if not run_time:
            raise ValueError("weather_reprocess requires payload.run_time")
        return ["-m", "pipelines.weather.operational", "run", "--run-time", run_time, "--reprocess"]
    if item.operation_type in {"model_promote", "model_rollback"}:
        if item.operation_type == "model_rollback":
            return ["-m", "pipelines.weather.release", "rollback"]
        version = str(payload.get("release_version") or "")
        if not version:
            raise ValueError("model_promote requires payload.release_version")
        command = ["-m", "pipelines.weather.release", "promote", "--release-version", version]
        for key, flag in (("registered_model", "--registered-model"), ("registered_version", "--registered-version")):
            if payload.get(key):
                command.extend([flag, str(payload[key])])
        return command
    if item.operation_type not in COMMANDS:
        raise ValueError(f"Unsupported admin operation: {item.operation_type}")
    command = list(COMMANDS[item.operation_type])
    if item.operation_type == "model_register" and payload.get("registered_model"):
        command.extend(["--registered-model", str(payload["registered_model"])])
    return command


def _run(item: AdminOperation) -> None:
    try:
        command = _command(item)
        completed = subprocess.run(
            [sys.executable, *command],
            capture_output=True,
            text=True,
            timeout=3600,
            check=False,
            env=os.environ.copy(),
        )
        lines = (completed.stdout or "").splitlines()
        result = {"exit_code": completed.returncode, "last_events": lines[-20:]}
        error = (completed.stderr or "")[-4000:]
        with SessionLocal() as session:
            current = session.get(AdminOperation, item.operation_id)
            if current is None:
                return
            current.result = result
            current.error_message = error or None
            current.status = "completed" if completed.returncode == 0 else "failed"
            current.progress = {"phase": current.status}
            current.completed_at = datetime.now(timezone.utc)
            session.commit()
    except Exception as error:
        with SessionLocal() as session:
            current = session.get(AdminOperation, item.operation_id)
            if current:
                current.status = "failed"
                current.error_message = str(error)[:4000]
                current.progress = {"phase": "failed"}
                current.completed_at = datetime.now(timezone.utc)
                session.commit()


def main() -> None:
    poll_seconds = int(os.getenv("ADMIN_WORKER_POLL_SECONDS", "5"))
    with worker_pulse("admin-worker") as pulse:
        while True:
            pulse.update("checking")
            item = _claim()
            if item:
                pulse.update("processing", item.operation_type)
                _run(item)
            else:
                pulse.update("idle")
                time.sleep(max(1, min(poll_seconds, 60)))


if __name__ == "__main__":
    main()
