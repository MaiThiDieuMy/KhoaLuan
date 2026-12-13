"""OpenTelemetry bootstrap kept outside business services.

Prometheus remains the aggregate metrics backend and Loki remains the log
backend. OTLP traces add request-level causality without putting prompts,
document text, coordinates or user identifiers into span attributes.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.database import engine


logger = logging.getLogger(__name__)


def configure_observability(app: FastAPI) -> bool:
    settings = get_settings()
    if not settings.otel_enabled:
        return False
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.redis import RedisInstrumentor
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
    except ImportError as error:  # pragma: no cover - production image contract
        raise RuntimeError("OTEL_ENABLED requires the locked OpenTelemetry packages") from error

    provider = TracerProvider(
        resource=Resource.create(
            {
                "service.name": settings.otel_service_name,
                "deployment.environment.name": settings.environment,
            }
        ),
        sampler=ParentBased(TraceIdRatioBased(settings.otel_trace_sample_ratio)),
    )
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint))
    )
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        excluded_urls="/health,/ready,/metrics",
    )
    SQLAlchemyInstrumentor().instrument(engine=engine, tracer_provider=provider)
    RedisInstrumentor().instrument(tracer_provider=provider)
    logger.info("OpenTelemetry tracing enabled for service %s", settings.otel_service_name)
    return True
