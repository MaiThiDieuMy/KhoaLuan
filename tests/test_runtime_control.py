from __future__ import annotations

import asyncio
from types import SimpleNamespace

from app.core.runtime_control import AdmissionRejected, ChatAdmissionControl


def _settings(**overrides):
    values = {
        "redis_enabled": False,
        "redis_required": False,
        "redis_key_prefix": "test",
        "redis_url": "redis://unused:6379/0",
        "redis_connect_timeout_seconds": 0.1,
        "redis_operation_timeout_seconds": 0.1,
        "chat_rate_limit_per_minute": 10,
        "chat_max_inflight": 1,
        "chat_admission_lease_seconds": 30,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_local_admission_rejects_excess_concurrency_and_recovers_after_release() -> None:
    async def scenario() -> None:
        control = ChatAdmissionControl(_settings())
        first = await control.acquire("client-a")
        try:
            await control.acquire("client-b")
        except AdmissionRejected as error:
            assert error.reason == "chat_concurrency_limit"
            assert error.retry_after_seconds == 2
        else:
            raise AssertionError("second inflight request must be rejected")
        await control.release(first)
        second = await control.acquire("client-b")
        await control.release(second)

    asyncio.run(scenario())


def test_local_admission_enforces_per_identity_rate_limit() -> None:
    async def scenario() -> None:
        control = ChatAdmissionControl(_settings(chat_rate_limit_per_minute=2))
        for _ in range(2):
            lease = await control.acquire("same-client")
            await control.release(lease)
        try:
            await control.acquire("same-client")
        except AdmissionRejected as error:
            assert error.reason == "chat_rate_limit"
        else:
            raise AssertionError("rate limit must reject the third request")

    asyncio.run(scenario())
