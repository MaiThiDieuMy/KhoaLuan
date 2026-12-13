from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime configuration. Secrets are read only from the environment."""

    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Agro-Weather Decision Engine"
    environment: str = "development"
    api_prefix: str = "/api"
    database_url: str = "postgresql+psycopg://agro:agro@postgres:5432/agro"
    database_pool_size: int = Field(default=10, ge=1, le=100)
    database_max_overflow: int = Field(default=20, ge=0, le=200)
    database_pool_timeout_seconds: int = Field(default=10, ge=1, le=120)
    database_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)

    # Redis is an acceleration and distributed-control plane, never the
    # system of record. Production can require it in readiness while local
    # tests and maintenance commands retain a bounded in-process fallback.
    redis_enabled: bool = False
    redis_required: bool = False
    redis_url: str = "redis://redis:6379/0"
    redis_key_prefix: str = "agro-weather"
    redis_connect_timeout_seconds: float = Field(default=0.5, ge=0.05, le=10)
    redis_operation_timeout_seconds: float = Field(default=0.5, ge=0.05, le=10)
    chat_rate_limit_per_minute: int = Field(default=12, ge=1, le=600)
    chat_max_inflight: int = Field(default=8, ge=1, le=500)
    chat_admission_lease_seconds: int = Field(default=90, ge=10, le=600)

    otel_enabled: bool = False
    otel_service_name: str = "agro-weather-api"
    otel_exporter_otlp_endpoint: str = "http://tempo:4318/v1/traces"
    otel_trace_sample_ratio: float = Field(default=0.1, ge=0, le=1)
    # Local Docker exposes the admin surface only through loopback. This switch
    # is honored exclusively in an explicit development environment.
    admin_local_bypass: bool = False
    admin_api_key: str | None = None
    admin_username: str | None = None
    admin_password_hash: str | None = None
    admin_session_ttl_hours: int = Field(default=12, ge=1, le=168)
    admin_cookie_name: str = "agro_admin_session"
    admin_cookie_samesite: str = "lax"
    admin_cookie_secure: bool = False
    user_registration_enabled: bool = True
    user_session_ttl_hours: int = Field(default=24 * 14, ge=1, le=24 * 90)
    user_cookie_name: str = "agro_user_session"
    user_cookie_samesite: str = "lax"
    user_cookie_secure: bool = False
    cors_origins: str = "http://localhost:5173"

    location_search_url: str = "https://nominatim.openstreetmap.org/search"
    location_country_codes: str = "vn"
    location_user_agent: str = "AgroWeatherDecisionEngine/1.0 (local location search)"
    location_timeout_seconds: int = Field(default=8, ge=1, le=30)

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.1-flash-lite"
    # A different free-tier model is used only after the primary model fails.
    # This is not an alternate data source and does not change RAG/Weather
    # evidence or the answer's citation requirements.
    # ``gemini-2.5-flash-lite`` was retired for new Gemini API users.  Keep
    # the fallback on an available model so a primary-provider failure does
    # not deterministically turn into a second 404.
    gemini_fallback_models: str = "gemini-3.5-flash-lite"
    # The one final structured-answer call stays below the proxy timeout while
    # allowing short attempts on the configured fallback model.
    gemini_timeout_seconds: int = Field(default=25, ge=1, le=120)
    gemini_attempt_timeout_seconds: int = Field(default=10, ge=3, le=60)
    gemini_max_retries: int = Field(default=0, ge=0, le=5)

    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection: str = "agri_knowledge"
    # V1 writes are deliberately frozen by default after the verified V1
    # backup.  This leaves legacy chat reads intact while requiring an
    # operator to opt in explicitly before a legacy importer can mutate the
    # preserved corpus again.
    rag_v1_writes_enabled: bool = False

    # V2 is a separate evidence system.  Keeping the switch false means a
    # normal API boot continues to use the established V1 route.  A V2
    # request never falls back to V1 when it cannot find approved evidence.
    rag_v2_enabled: bool = False
    rag_v2_write_enabled: bool = False
    rag_v2_collection: str = "agro_knowledge_v2"
    rag_v2_release_id: str = "agro_v2_r1"
    # Read-only reference answers; disabling restores the preceding chat path.
    # This never changes publication eligibility or the active SQL release.
    rag_canonical_reference_enabled: bool = True
    rag_canonical_corpus_path: Path = REPOSITORY_ROOT / "data/agri_rag/canonical"
    rag_canonical_views_path: Path = REPOSITORY_ROOT / "reports/agricultural_canonical/crop_knowledge"
    rag_canonical_hybrid_enabled: bool = False
    # Full primary BM25/E5/Qdrant/RRF/BGE + grounded Gemini path. Preview first;
    # independent from the legacy gap-only supplement switch above.
    rag_reference_generation_enabled: bool = False
    # Advice-only source policy. Explicit AI research/chart requests stay AI;
    # enabling this does not activate the pending G6.5 answer-generation route.
    rag_reference_hourly_primary_enabled: bool = False
    rag_work_answer_enabled: bool = False
    rag_work_answer_catalog_path: Path = REPOSITORY_ROOT / '.runtime/work_advice_v4'
    rag_reference_index_path: Path = REPOSITORY_ROOT / '.runtime/reference_rag/views_v2'
    # Optional separate, source-bound work projection; never changes canonical facts.
    rag_work_reference_index_path: Path | None = None
    # Full source-bound work retrieval. A configured serving route requires
    # this index; retrieval failure must not silently become catalog-only advice.
    rag_work_evidence_index_path: Path | None = None
    rag_reference_generation_cache_path: Path = REPOSITORY_ROOT / '.runtime/reference_generation'
    rag_canonical_worker_path: Path = REPOSITORY_ROOT / ".runtime/canonical_retrieval/review_complete"
    # Optional immutable projection of that same V2 release. Activation is an
    # explicit deployment setting; it never grants approval to pending facts.
    agro_curated_release_id: str | None = None
    rag_v2_storage_prefix: str = "agro-rag/v2"
    rag_v2_allowed_crops: str = "cai_xanh,xa_lach,rau_muong,ngo,cai_cuc"
    rag_v2_top_k: int = Field(default=6, ge=1, le=20)
    rag_v2_score_threshold: float = Field(default=0.35, ge=-1, le=1)
    embedding_model: str = "intfloat/multilingual-e5-base"
    embedding_preload_enabled: bool = True
    embedding_service_url: str | None = None
    embedding_service_timeout_seconds: float = Field(default=5, ge=0.1, le=60)
    embedding_dimension: int = Field(default=768, ge=8, le=8192)
    rag_top_k: int = Field(default=6, ge=1, le=20)
    rag_score_threshold: float = Field(default=0.35, ge=-1, le=1)

    s3_endpoint_url: str = "http://minio:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "agro-data"
    s3_secure: bool = False
    # This is a browser-facing console URL, separate from the Docker-internal
    # S3 endpoint used by application code.
    minio_console_public_url: str = "http://localhost:9001"

    weather_model_version: str = "weather-mos-v12-72cfbbc2488f"
    weather_ai_research_enabled: bool = False
    weather_ai_current_enabled: bool = False
    weather_ai_current_path: Path = REPOSITORY_ROOT / '.runtime/weather_ai_current'
    weather_processing_version: str = "forecast-import-v1"
    weather_artifact_dir: Path = REPOSITORY_ROOT / "artifacts" / "weather"
    weather_model_release_path: Path = REPOSITORY_ROOT / "configs" / "weather_model_release.json"
    geography_metadata_path: Path = (
        REPOSITORY_ROOT / "data" / "weather" / "geography" / "binh_dinh_geography_metadata.json"
    )
    weather_contract_path: Path = REPOSITORY_ROOT / "configs" / "weather_contract.yaml"
    default_weather_days: int = Field(default=3, ge=1, le=15)
    weather_afternoon_start_hour: int = Field(default=12, ge=0, le=23)
    weather_afternoon_end_hour: int = Field(default=18, ge=1, le=24)
    weather_stale_after_hours: int = Field(default=36, ge=1, le=168)
    weather_overview_cache_ttl_seconds: int = Field(default=60, ge=5, le=3600)
    weather_overview_stale_ttl_seconds: int = Field(default=300, ge=10, le=86400)
    # ECMWF Open Data is a current operational feed.  It is intentionally
    # distinct from the historical TIGGE training source; see the contract.
    weather_operational_source: str = "ecmwf_open_data_ifs_control"
    weather_operational_poll_seconds: int = Field(default=900, ge=60, le=86400)
    weather_operational_min_ready_minutes: int = Field(default=540, ge=60, le=1440)
    weather_download_max_attempts: int = Field(default=3, ge=1, le=10)
    weather_download_retry_seconds: int = Field(default=60, ge=1, le=3600)
    # Delayed forecast verification is isolated from serving.  Enabling this
    # worker requires CDS credentials and the additive MLOps ledger migration.
    weather_mlops_enabled: bool = False
    weather_mlops_policy_path: Path = REPOSITORY_ROOT / "configs" / "weather_mlops_policy.yaml"
    weather_mlops_poll_seconds: int = Field(default=21600, ge=900, le=86400)
    weather_mlops_max_label_runs_per_cycle: int = Field(default=1, ge=1, le=8)
    weather_mlops_retry_hours: int = Field(default=24, ge=1, le=168)
    weather_mlops_reference_prefix: str = "weather/reference/era5t"
    weather_mlops_evaluation_prefix: str = "weather/mlops/evaluation"

    # A read-only short-horizon provider complements (and never replaces) the
    # persisted MOS forecast.  The default is appropriate only for the local,
    # non-commercial thesis deployment; production operators must verify the
    # provider plan and attribution terms before enabling it.
    hourly_weather_enabled: bool = True
    hourly_weather_provider_url: str = "https://api.open-meteo.com/v1/forecast"
    hourly_weather_timezone: str = "Asia/Ho_Chi_Minh"
    hourly_weather_default_hours: int = Field(default=72, ge=1, le=384)
    hourly_weather_max_hours: int = Field(default=384, ge=1, le=384)
    hourly_weather_cache_ttl_seconds: int = Field(default=900, ge=30, le=86400)
    hourly_weather_stale_ttl_seconds: int = Field(default=21600, ge=60, le=604800)
    hourly_weather_cache_max_entries: int = Field(default=256, ge=1, le=4096)
    hourly_weather_timeout_seconds: float = Field(default=8, ge=1, le=30)
    hourly_weather_max_retries: int = Field(default=1, ge=0, le=3)
    hourly_weather_retry_seconds: float = Field(default=0.25, ge=0, le=5)
    hourly_weather_rate_limit_per_minute: int = Field(default=60, ge=1, le=600)
    hourly_weather_rainy_hour_min_mm: float = Field(default=0.1, ge=0, le=50)
    hourly_weather_snapshot_enabled: bool = True
    hourly_weather_snapshot_prefix: str = "weather/hourly/open-meteo"
    hourly_weather_snapshot_serve_enabled: bool = True
    hourly_weather_snapshot_max_age_seconds: int = Field(default=64800, ge=3600, le=604800)
    hourly_weather_snapshot_max_grid_distance_degrees: float = Field(default=0.4, ge=0.01, le=5)
    hourly_weather_live_fallback_enabled: bool = True

    upload_max_mb: int = Field(default=25, ge=1, le=200)
    # Prometheus is intentionally a pull endpoint.  The database snapshot is
    # cached so a scrape cannot turn into a full PostgreSQL/Qdrant scan.
    metrics_enabled: bool = True
    metrics_refresh_seconds: int = Field(default=15, ge=5, le=300)
    monitoring_alerts_enabled: bool = False
    weather_scheduler_expected: bool = False
    weather_alert_job_stuck_seconds: int = Field(default=7200, ge=300, le=604800)
    prometheus_public_url: str = "http://localhost:9090"
    prometheus_internal_url: str = "http://prometheus:9090"
    monitoring_agent_internal_url: str = "http://host.docker.internal:9810"
    grafana_public_url: str = "http://localhost:3000"
    alertmanager_public_url: str = "http://localhost:9093"
    # Loki remains optional at runtime.  The admin dashboard reports its
    # actual reachability rather than assuming that a configured URL is live.
    loki_internal_url: str = "http://loki:3100"
    loki_public_url: str = "http://localhost:3100"
    grafana_loki_explore_url: str = "http://localhost:3000/explore?orgId=1&left=%7B%22datasource%22%3A%22agro-loki%22%7D"
    mlflow_internal_url: str = "http://mlflow:5000"
    mlflow_public_url: str = "http://localhost:5000"
    local_exchange_dir: Path = REPOSITORY_ROOT / ".runtime" / "imports"
    rag_corpus_root: Path = REPOSITORY_ROOT / "data" / "agri_rag" / "corpus"
    rag_archive_manifest: Path = REPOSITORY_ROOT / "data" / "agri_rag" / "archive" / "archive_documents.jsonl"
    rag_archive_clean_root: Path = REPOSITORY_ROOT / "data" / "agri_rag" / "archive" / "clean"

    @property
    def cors_origin_list(self) -> list[str]:
        return [value.strip() for value in self.cors_origins.split(",") if value.strip()]

    @property
    def gemini_models(self) -> list[str]:
        candidates = [self.gemini_model, *(value.strip() for value in self.gemini_fallback_models.split(","))]
        return list(dict.fromkeys(value for value in candidates if value))

    @property
    def rag_v2_crop_ids(self) -> frozenset[str]:
        return frozenset(value.strip() for value in self.rag_v2_allowed_crops.split(",") if value.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
