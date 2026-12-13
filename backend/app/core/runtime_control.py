"""Shared runtime controls for horizontally replicated API containers.

Redis accelerates reads and coordinates admission across replicas.  It is not
the source of truth: PostgreSQL, Qdrant and object storage retain durable data.
Development may fall back to bounded process-local controls; production can
set ``REDIS_REQUIRED=true`` to fail readiness instead of silently losing the
global concurrency contract.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from app.core.config import Settings, get_settings


class RuntimeControlUnavailable(RuntimeError):
    pass


class AdmissionRejected(RuntimeError):
    def __init__(self, reason: str, retry_after_seconds: int) -> None:
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class CacheValue:
    state: str
    payload: dict[str, Any]


class DistributedRuntimeCache:
    """Small JSON cache plus atomic counters/locks backed by Redis."""

    _RATE_SCRIPT = """
local value = redis.call('INCR', KEYS[1])
if value == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return value
"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: Any | None = None

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.settings, "redis_enabled", False))

    def _redis(self):
        if not self.enabled:
            return None
        if self._client is not None:
            return self._client
        try:
            import redis
        except ImportError as error:  # pragma: no cover - image dependency gate
            raise RuntimeControlUnavailable("redis client is not installed") from error
        self._client = redis.Redis.from_url(
            self.settings.redis_url,
            socket_connect_timeout=self.settings.redis_connect_timeout_seconds,
            socket_timeout=self.settings.redis_operation_timeout_seconds,
            health_check_interval=30,
            decode_responses=False,
        )
        return self._client

    def _key(self, value: str) -> str:
        return f"{self.settings.redis_key_prefix}:{value}"

    def ping(self) -> bool:
        if not self.enabled:
            return True
        try:
            return bool(self._redis().ping())
        except Exception as error:
            if self.settings.redis_required:
                raise RuntimeControlUnavailable("Redis is required but unavailable") from error
            return False

    def get_json(self, key: str) -> CacheValue | None:
        if not self.enabled:
            return None
        try:
            raw = self._redis().get(self._key(f"cache:{key}"))
            if not raw:
                return None
            envelope = json.loads(raw)
            payload = envelope.get("payload")
            if not isinstance(payload, dict):
                return None
            state = "fresh" if time.time() <= float(envelope["fresh_until_epoch"]) else "stale"
            return CacheValue(state=state, payload=payload)
        except Exception as error:
            if self.settings.redis_required:
                raise RuntimeControlUnavailable("Redis cache read failed") from error
            return None

    def set_json(self, key: str, payload: dict[str, Any], fresh_ttl: int, stale_ttl: int) -> bool:
        if not self.enabled:
            return False
        envelope = {
            "schema_version": 1,
            "fresh_until_epoch": time.time() + fresh_ttl,
            "payload": payload,
        }
        try:
            self._redis().setex(
                self._key(f"cache:{key}"),
                fresh_ttl + stale_ttl,
                json.dumps(envelope, ensure_ascii=False, separators=(",", ":"), default=str),
            )
            return True
        except Exception as error:
            if self.settings.redis_required:
                raise RuntimeControlUnavailable("Redis cache write failed") from error
            return False

    def allow(self, bucket: str, limit: int, window_seconds: int = 60) -> bool | None:
        """Return None when Redis is optional and unavailable."""
        if not self.enabled:
            return None
        window = int(time.time()) // window_seconds
        try:
            value = int(
                self._redis().eval(
                    self._RATE_SCRIPT,
                    1,
                    self._key(f"rate:{bucket}:{window}"),
                    window_seconds + 1,
                )
            )
            return value <= limit
        except Exception as error:
            if self.settings.redis_required:
                raise RuntimeControlUnavailable("Redis rate limiter failed") from error
            return None


class ChatAdmissionControl:
    """Global rate/concurrency gate with a safe process-local fallback."""

    _RATE_SCRIPT = DistributedRuntimeCache._RATE_SCRIPT
    _ACQUIRE_SCRIPT = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
local count = redis.call('ZCARD', KEYS[1])
if count >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD', KEYS[1], ARGV[3], ARGV[4])
redis.call('EXPIRE', KEYS[1], ARGV[5])
return 1
"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: Any | None = None
        self._lock = asyncio.Lock()
        self._local_inflight: set[str] = set()
        self._local_calls: dict[str, deque[float]] = defaultdict(deque)

    def _key(self, value: str) -> str:
        return f"{self.settings.redis_key_prefix}:{value}"

    async def _redis(self):
        if self._client is not None:
            return self._client
        try:
            import redis.asyncio as redis_async
        except ImportError as error:  # pragma: no cover - image dependency gate
            raise RuntimeControlUnavailable("redis async client is not installed") from error
        self._client = redis_async.Redis.from_url(
            self.settings.redis_url,
            socket_connect_timeout=self.settings.redis_connect_timeout_seconds,
            socket_timeout=self.settings.redis_operation_timeout_seconds,
            health_check_interval=30,
            decode_responses=False,
        )
        return self._client

    @staticmethod
    def identity(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]

    async def acquire(self, client_identity: str) -> tuple[str, str]:
        token = uuid4().hex
        identity = self.identity(client_identity)
        if getattr(self.settings, "redis_enabled", False):
            try:
                client = await self._redis()
                window = int(time.time()) // 60
                calls = int(
                    await client.eval(
                        self._RATE_SCRIPT,
                        1,
                        self._key(f"chat-rate:{identity}:{window}"),
                        61,
                    )
                )
                if calls > self.settings.chat_rate_limit_per_minute:
                    raise AdmissionRejected("chat_rate_limit", 60 - int(time.time()) % 60)
                now_ms = int(time.time() * 1000)
                lease_ms = self.settings.chat_admission_lease_seconds * 1000
                acquired = int(
                    await client.eval(
                        self._ACQUIRE_SCRIPT,
                        1,
                        self._key("chat-inflight"),
                        now_ms,
                        self.settings.chat_max_inflight,
                        now_ms + lease_ms,
                        token,
                        self.settings.chat_admission_lease_seconds + 5,
                    )
                )
                if not acquired:
                    raise AdmissionRejected("chat_concurrency_limit", 2)
                return "redis", token
            except AdmissionRejected:
                raise
            except Exception as error:
                if self.settings.redis_required:
                    raise RuntimeControlUnavailable("Redis admission control failed") from error
        return await self._acquire_local(identity, token)

    async def _acquire_local(self, identity: str, token: str) -> tuple[str, str]:
        now = time.monotonic()
        async with self._lock:
            calls = self._local_calls[identity]
            while calls and calls[0] <= now - 60:
                calls.popleft()
            if len(calls) >= self.settings.chat_rate_limit_per_minute:
                raise AdmissionRejected("chat_rate_limit", 60)
            calls.append(now)
            if len(self._local_inflight) >= self.settings.chat_max_inflight:
                raise AdmissionRejected("chat_concurrency_limit", 2)
            self._local_inflight.add(token)
        return "local", token

    async def release(self, lease: tuple[str, str]) -> None:
        mode, token = lease
        if mode == "redis":
            try:
                client = await self._redis()
                await client.zrem(self._key("chat-inflight"), token)
            except Exception:
                # The lease expires automatically. A release failure must not
                # replace a successfully generated user response.
                return
        else:
            async with self._lock:
                self._local_inflight.discard(token)


runtime_cache = DistributedRuntimeCache()
chat_admission = ChatAdmissionControl()
