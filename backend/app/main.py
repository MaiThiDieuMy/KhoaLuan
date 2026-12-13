from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import time
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import accounts_router, admin_auth_router, admin_router, chat_router, conversations_router, documents_router, forecasts_router, locations_router, weather_router
from app.api.routes.advisory_documents import router as advisory_documents_router
from app.core.config import get_settings
from app.services.metrics import HTTP_ACTIVE, http_scope, metrics_payload, observe_http, observe_stage
from app.services.rag.retrieval import get_embedder
from app.core.database import SessionLocal
from app.core.runtime_control import RuntimeControlUnavailable, runtime_cache
from app.core.observability import configure_observability
from sqlalchemy import text


settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Move embedding cold start to deployment readiness, not user latency."""
    if settings.rag_work_answer_enabled:
        from app.services.agronomy.work_answer import validate_work_runtime
        await asyncio.to_thread(validate_work_runtime, settings)
    if settings.rag_reference_generation_enabled or settings.rag_work_answer_enabled:
        from app.services.agronomy.reference_rag import preload_reference_models
        await asyncio.to_thread(preload_reference_models, settings)
    elif settings.embedding_preload_enabled:
        embedder = get_embedder()
        await asyncio.to_thread(embedder.encode_query, "Agro-weather embedding readiness check")
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-Admin-Key", "X-Admin-Actor"],
)


@app.middleware("http")
async def prometheus_http_metrics(request: Request, call_next):
    started = time.perf_counter()
    active = HTTP_ACTIVE.labels(scope=http_scope(request.url.path))
    active.inc()
    request_id = uuid4().hex
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    except Exception:
        status_code = 500
        raise
    finally:
        active.dec()
        route = getattr(request.scope.get("route"), "path", None) or request.url.path
        elapsed = time.perf_counter() - started
        observe_http(request.method, route, status_code, elapsed)
        observe_stage("http_total", elapsed)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.environment}


@app.get("/ready", tags=["health"])
def ready() -> dict[str, str]:
    """Dependency-light readiness: verify the API can reach PostgreSQL.

    Qdrant/Gemini/forecast coverage remain request-level capabilities and are
    deliberately not hidden behind a startup probe.
    """
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
    except Exception as error:
        raise HTTPException(status_code=503, detail="database is not ready") from error
    try:
        redis_ready = runtime_cache.ping()
    except RuntimeControlUnavailable as error:
        raise HTTPException(status_code=503, detail="runtime control is not ready") from error
    return {
        "status": "ready",
        "environment": settings.environment,
        "runtime_control": "redis" if settings.redis_enabled and redis_ready else "local_fallback",
    }


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    if not settings.metrics_enabled:
        return Response(status_code=404)
    return Response(content=metrics_payload(), media_type="text/plain; version=0.0.4")


app.include_router(forecasts_router, prefix=settings.api_prefix)
app.include_router(accounts_router, prefix=settings.api_prefix)
app.include_router(weather_router, prefix=settings.api_prefix)
app.include_router(documents_router, prefix=settings.api_prefix)
app.include_router(locations_router, prefix=settings.api_prefix)
app.include_router(chat_router, prefix=settings.api_prefix)
app.include_router(advisory_documents_router, prefix=settings.api_prefix)
app.include_router(conversations_router, prefix=settings.api_prefix)
app.include_router(admin_router, prefix=settings.api_prefix)
app.include_router(admin_auth_router, prefix=settings.api_prefix)

configure_observability(app)
