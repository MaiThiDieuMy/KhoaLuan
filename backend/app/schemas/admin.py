from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import APIModel


OperationType = Literal[
    "weather_update",
    "weather_reprocess",
    "rag_sync",
    "rag_verify",
    "model_verify",
    "model_register",
    "model_prepare",
    "model_promote",
    "model_rollback",
]


class AdminOperationCreate(APIModel):
    operation_type: OperationType
    payload: dict[str, Any] = Field(default_factory=dict)
    confirm: bool = False


class AdminLoginRequest(APIModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)


class AdminSessionResponse(APIModel):
    username: str
    expires_at: datetime


class AdminUserResponse(APIModel):
    user_id: str
    full_name: str
    email: str
    location_label: str | None
    latitude: float | None
    longitude: float | None
    created_at: datetime
    disabled_at: datetime | None


class AdminUserListResponse(APIModel):
    items: list[AdminUserResponse]
    total: int
    limit: int
    offset: int


class AdminUserStatusUpdate(APIModel):
    enabled: bool


class AdminOperationResponse(APIModel):
    operation_id: str
    operation_type: str
    status: str
    payload: dict[str, Any]
    progress: dict[str, Any]
    result: dict[str, Any] | None = None
    error_message: str | None = None
    actor: str
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AdminOverviewResponse(APIModel):
    api: dict[str, Any]
    weather: dict[str, Any]
    rag: dict[str, Any]
    model: dict[str, Any]
    monitoring: dict[str, Any]
    recent_operations: list[AdminOperationResponse]


class AdminWeatherResponse(APIModel):
    latest_run: dict[str, Any] | None
    freshness_hours: float | None
    jobs: list[dict[str, Any]]


class AdminRagResponse(APIModel):
    documents_by_status: dict[str, int]
    documents_by_scope: dict[str, int]
    active_vectors: int | None
    latest_sync: AdminOperationResponse | None
    consistency: dict[str, Any]


class AgroV2SourceCreate(APIModel):
    title: str = Field(min_length=1, max_length=500)
    canonical_url: str = Field(min_length=8, max_length=2048)
    crop_id: Literal["cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"]
    production_system: str = Field(min_length=1, max_length=64)
    source_org: str | None = Field(default=None, max_length=255)
    source_type: str = Field(default="web", min_length=1, max_length=64)
    source_metadata: dict[str, Any] = Field(default_factory=dict)


class AgroV2EvidenceReview(APIModel):
    status: Literal["APPROVED", "REJECTED"]
    notes: str | None = Field(default=None, max_length=4000)


class CuratedSourceRightsReview(APIModel):
    decision: Literal["RIGHTS_VERIFIED", "NEEDS_REVIEW", "RESTRICTED"]
    reason: str = Field(min_length=8, max_length=4000)
    proof_reference: str | None = Field(default=None, max_length=2048)
    snapshot_allowed: bool = False
    quote_allowed: bool = False
    embedding_allowed: bool = False
    excerpt_publication_allowed: bool = False


class CuratedFactProjectReview(APIModel):
    decision: Literal["ACCEPT_FOR_PROJECT", "NEEDS_REVIEW", "REJECT_FOR_PROJECT"]
    reason: str = Field(min_length=8, max_length=4000)
    applicability: str = Field(min_length=8, max_length=2000)


class StageMorphologyCriterion(APIModel):
    metric: Literal["TRUE_LEAF_COUNT", "HEIGHT_CM"]
    min: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class AgroStageDraft(APIModel):
    crop_id: Literal["cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"]
    evidence_id: str = Field(min_length=1, max_length=36)
    stage_code: Literal["GERMINATION", "SEEDLING", "VEGETATIVE", "RAPID_GROWTH", "HARVEST_READY", "REGROWTH", "HEAD_FORMATION", "BOLTING", "FLOWERING", "SEED_MATURITY"]
    stage_name_vi: str = Field(min_length=1, max_length=120)
    description_vi: str | None = None
    cultivation_system: str | None = Field(default=None, max_length=64)
    variety: str | None = Field(default=None, max_length=120)
    age_basis: Literal["DAS", "DAT", "DAC"]
    age_min_day: int = Field(ge=0)
    age_max_day: int = Field(ge=0)
    morphological_indicators: list[str | StageMorphologyCriterion] = Field(default_factory=list)
    expected_changes: list[str] = Field(default_factory=list)
    uncertainty: str | None = None


class AgroRequirementDraft(APIModel):
    crop_id: Literal["cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"]
    evidence_id: str = Field(min_length=1, max_length=36)
    stage_id: str | None = Field(default=None, max_length=36)
    cultivation_system: str | None = Field(default=None, max_length=64)
    variety: str | None = Field(default=None, max_length=120)
    metric: Literal["AIR_TEMPERATURE", "RELATIVE_HUMIDITY", "RAINFALL", "WIND_SPEED", "WIND_GUST", "SHORTWAVE_RADIATION", "PAR", "VPD", "ET0", "ETC", "KC", "TEMPERATURE_UNSPECIFIED", "LIGHT_REFERENCE", "WATER_NEED_REFERENCE", "MOISTURE_UNSPECIFIED", "PHOTOPERIOD_REFERENCE", "ENVIRONMENT_UNSPECIFIED"]
    value_min: float | None = None
    value_max: float | None = None
    unit: str = Field(min_length=1, max_length=32)
    statistic: Literal["INSTANT", "MEAN", "MIN", "MAX", "SUM", "UNSPECIFIED"]
    temporal_basis: str = Field(min_length=1, max_length=64)
    exposure_duration_hours: float | None = Field(default=None, gt=0)
    measurement_height_m: float | None = Field(default=None, ge=0)
    reference_kind: Literal["OPTIMAL", "STRESS", "REFERENCE", "QUALITATIVE", "EXPERIMENTAL"]
    applicability_conditions: dict[str, Any] = Field(default_factory=dict)
    evidence_kind: str | None = Field(default=None, max_length=64)


class AgroPracticeDraft(APIModel):
    crop_id: Literal["cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"]
    evidence_id: str = Field(min_length=1, max_length=36)
    stage_id: str | None = Field(default=None, max_length=36)
    cultivation_system: str | None = Field(default=None, max_length=64)
    variety: str | None = Field(default=None, max_length=120)
    practice_type: Literal["WATERING", "WATERING_CHECK", "THINNING", "TRANSPLANTING", "FERTILIZATION", "SHADING", "RAIN_PROTECTION", "DRAINAGE", "FLOOD_RECOVERY", "PEST_DISEASE_MONITORING", "IPM", "HARVEST", "POST_HARVEST", "REGROWTH_CARE"]
    trigger_type: Literal["WEATHER_COMPARISON", "OBSERVATION", "MANUAL"]
    trigger_conditions: dict[str, Any] = Field(default_factory=dict)
    recommended_action: str = Field(min_length=1)
    application_method: str | None = None
    timing: str | None = Field(default=None, max_length=120)
    frequency: str | None = Field(default=None, max_length=120)
    dosage_if_verified: dict[str, Any] | None = None
    contraindications: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    priority: int = Field(default=0, ge=0)
    risk_level: str | None = Field(default=None, max_length=32)


class AgroStructuredReview(APIModel):
    status: Literal["PUBLISHED", "REJECTED"]
    note: str = Field(min_length=8, max_length=4000)


class AgroReviewBatchItem(APIModel):
    kind: Literal["evidence", "facts", "stages", "requirements", "practices"]
    record_id: str = Field(min_length=1, max_length=36)
    decision: Literal["APPROVED", "PUBLISHED", "REJECTED"]


class AgroReviewBatch(APIModel):
    items: list[AgroReviewBatchItem] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=8, max_length=4000)
    applicability: str = Field(min_length=8, max_length=4000)


class AgroV2FactCreate(APIModel):
    release_id: str = Field(min_length=1, max_length=120)
    fact_type: str = Field(default="evidence_statement", min_length=1, max_length=64)
    # Any numeric weather condition must be supplied by a reviewer from the
    # cited source. The repository overwrites provenance fields with the
    # reviewed evidence locator and statement.
    fact_payload: dict[str, Any] = Field(default_factory=dict)


class AgroV2FactReview(APIModel):
    status: Literal["APPROVED", "REJECTED"]
    notes: str | None = Field(default=None, max_length=4000)


class AgroV2FactBatchReview(AgroV2FactReview):
    fact_ids: list[str] = Field(min_length=1, max_length=100)


class AgroV2FactPublish(APIModel):
    release_id: str = Field(min_length=1, max_length=120)
