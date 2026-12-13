from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from app.schemas.common import APIModel
from app.schemas.weather import WeatherContextResponse
from app.schemas.hourly_weather import HourlyWeatherContextResponse, WeatherResolutionContext


CropId = Literal["cai_xanh", "ngo", "cai_cuc", "rau_muong", "xa_lach"]


class DashboardTimeWindow(APIModel):
    """An explicit, user-selected dashboard interval.

    The browser may select a plotted interval, but it never supplies forecast
    values or provenance as truth.  The service re-reads the canonical Weather
    contexts for this window before it constructs an answer.
    """

    start: datetime
    end: datetime
    label: str | None = Field(default=None, min_length=1, max_length=160)
    timezone: str | None = Field(default="Asia/Ho_Chi_Minh", min_length=1, max_length=64)

    @field_validator("start", "end")
    @classmethod
    def convert_to_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("dashboard window timestamps must include a timezone.")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_window(self) -> "DashboardTimeWindow":
        if self.end <= self.start:
            raise ValueError("dashboard window end must be later than start.")
        if self.end - self.start > timedelta(days=15):
            raise ValueError("dashboard window must not exceed 15 days.")
        return self


class FarmWorkEvent(APIModel):
    """Grower-reported work for the crop/plot of this request, not forecast data."""

    model_config = {"extra": "forbid"}
    event_id: str = Field(min_length=1, max_length=80)
    work_type: Literal["FERTILIZATION", "WATERING", "SPRAYING", "SOWING",
                       "TRANSPLANTING", "HARVEST", "DRAINAGE"]
    occurred_on: date
    fertilizer_phase: Literal["topdress_1", "topdress_2", "other"] | None = None
    material: str | None = Field(default=None, min_length=1, max_length=160)

    @model_validator(mode="after")
    def validate_phase(self) -> "FarmWorkEvent":
        if self.fertilizer_phase is not None and self.work_type != "FERTILIZATION":
            raise ValueError("fertilizer_phase belongs to a fertilization event only.")
        return self


class FieldObservations(APIModel):
    """Explicit grower observations; forecast values never populate these."""

    model_config = {"populate_by_name": True, "extra": "forbid"}

    observed_at: datetime
    event: str | None = Field(default=None, max_length=80)
    flood_observed: bool | None = None
    symptoms_observed: bool | None = None
    cover_present: bool | None = None
    overcrowded: bool | None = None
    fertilization_history_known: bool | None = None
    confirmed_preconditions: list[str] = Field(default_factory=list, max_length=30)
    pest: str | None = Field(default=None, max_length=120)
    suspected_disease: str | None = Field(default=None, max_length=120)
    days_to_harvest: int | None = Field(default=None, ge=0, le=3650)
    planned_harvest_date: date | None = None
    work_history: list[FarmWorkEvent] = Field(default_factory=list, max_length=100)

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("observed_at must include a timezone.")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def unique_work_events(self) -> "FieldObservations":
        ids = [event.event_id for event in self.work_history]
        if len(ids) != len(set(ids)):
            raise ValueError("work_history event_id must be unique within a report.")
        return self


class ChatRequest(APIModel):
    model_config = {"populate_by_name": True, "extra": "forbid"}

    question: str = Field(min_length=1, max_length=4000)
    crop: CropId | None = None
    crop_age_days: int | None = Field(default=None, ge=0, le=3650)
    crop_start_date: date | None = None
    # V1 is the compatibility default. A V2 request is explicit and never
    # falls back to V1 when its release lacks approved evidence.
    rag_version: Literal["v1", "v2"] = "v1"
    advisory_usage_mode: Literal["published", "reference"] = "reference"
    production_system: str | None = Field(default=None, min_length=1, max_length=64)
    age_basis: str | None = Field(default=None, min_length=1, max_length=16)
    planting_method: Literal["direct_sowing", "transplant", "cutting"] | None = None
    variety: str | None = Field(default=None, min_length=1, max_length=120)
    production_goal: Literal["leaf", "seed"] = "leaf"
    observed_true_leaves: int | None = Field(default=None, ge=0, le=200)
    observed_height_cm: float | None = Field(default=None, ge=0, le=2000, allow_inf_nan=False)
    field_observations: FieldObservations | None = None
    growth_stage: str | None = Field(default=None, min_length=1, max_length=120)
    location_label: str | None = Field(default=None, min_length=1, max_length=500)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    dashboard_window: DashboardTimeWindow | None = None
    weather_mode: Literal['current','open_meteo','ai_retrospective','ai_experimental','ai_era5'] | None = None
    weather_snapshot_at: datetime | None = None
    weather_run_id: str | None = Field(default=None,max_length=128,pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$')
    conversation_id: str | None = None

    @field_validator('weather_snapshot_at')
    @classmethod
    def validate_snapshot_time(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError('weather_snapshot_at must include a timezone.')
        return value.astimezone(timezone.utc) if value is not None else None

    @field_validator("age_basis", mode="before")
    @classmethod
    def normalize_age_basis(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_farm_age(self) -> "ChatRequest":
        if self.weather_mode in {'open_meteo','ai_retrospective','ai_experimental','ai_era5'} and (self.rag_version!='v2' or self.advisory_usage_mode!='reference'):
            raise ValueError('AI Weather requires v2 reference mode.')
        if self.weather_mode in {'current','open_meteo'} and self.weather_run_id:
            raise ValueError('Current Weather must not carry a historical AI run.')
        if self.weather_snapshot_at is not None and self.weather_mode != 'open_meteo':
            raise ValueError('Only explicit Open-Meteo selection may pin an hourly snapshot.')
        if self.age_basis is not None and self.age_basis not in {"DAS", "DAT", "DAC"}:
            raise ValueError("age_basis must be DAS, DAT or DAC.")
        if self.crop_start_date is not None:
            age = (datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date() - self.crop_start_date).days
            if age < 0 or age > 3650:
                raise ValueError("Crop start date must be within the preceding 3650 days.")
            if self.crop_age_days is not None and self.crop_age_days != age:
                raise ValueError("Crop age and crop start date disagree.")
        return self


class LocationContext(APIModel):
    label: str | None = None
    latitude: float
    longitude: float
    grid_latitude: float | None = None
    grid_longitude: float | None = None
    distance_km: float | None = None


class SourceCitation(APIModel):
    verification_status: str | None = None
    advisory_tier: str | None = None
    # ``source_id``/``chunk_id`` retain backward compatibility for clients
    # written before document-level source grouping.  The lists preserve the
    # exact evidence IDs used by the response so one displayed document can
    # support several cited chunks.
    source_id: str
    document_id: str
    chunk_id: str
    source_ids: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
    title: str
    source_org: str | None
    source_url: str | None
    published_date: str | None
    page_or_section: str | None
    locator: dict | None = None
    document_url: str | None = None
    # Reviewed source spans/computed-reference citations have no retrieval score.
    score: float | None = None


class RequestedPeriod(APIModel):
    """The local window the user asked about, distinct from forecast issue time."""

    label: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    timezone: str | None = None


class WeatherEvidence(APIModel):
    """A customer-facing fact constructed only from the selected weather context."""

    kind: Literal["temperature", "humidity", "precipitation", "wind", "radiation"]
    evidence_id: str
    target: str | None = None
    label: str
    availability: Literal["available", "missing"] = "available"
    value: float | None = None
    unit: str | None = None
    display_value: str | None = None
    raw_value: float | None = None
    corrected_value: float | None = None
    origin: Literal["corrected_model", "derived_from_corrected_model"] | None = None
    calculation: str | None = None
    valid_time: datetime | None = None
    interval_start: datetime | None = None
    interval_end: datetime | None = None
    overlap_start: datetime | None = None
    overlap_end: datetime | None = None
    overlap_fraction: float | None = None
    coverage: Literal["instant", "full_interval", "partial_interval", "missing"] = "missing"
    interpretation: str | None = None


class ForecastProvenance(APIModel):
    source: str
    issued_at: datetime | None = None
    correction_model_version: str | None = None


class ConditionalAction(APIModel):
    """One practical branch whose source IDs are limited to retrieved documents."""

    condition: str
    action: str
    reason: str
    practical_check: str
    source_ids: list[str] = Field(default_factory=list)


class CropImplication(APIModel):
    """A short, source-linked explanation of why an action matters to this crop."""

    text: str
    source_ids: list[str] = Field(default_factory=list)


class ReferenceComparisonResult(APIModel):
    """A neutral comparison with a reviewed general crop range.

    It is deliberately separate from a risk result: a general growth range is
    useful context, but it is not an age-specific stress threshold.
    """

    fact_id: str
    evidence_id: str
    weather_kind: str
    observed_value: float
    reference_min: float
    reference_max: float
    unit: str
    relation: Literal["below_reference", "within_reference", "above_reference"]
    source_ids: list[str] = Field(default_factory=list)
    disclaimer: str = "Thông tin tham khảo chung; không phải ngưỡng stress riêng theo tuổi cây."


class EvidenceBackedRiskResult(APIModel):
    """A forecast/rule match backed by a reviewed age/stage fact."""

    fact_id: str
    evidence_id: str
    weather_kind: str
    observed_value: float
    operator: str
    comparison_value: float
    source_ids: list[str] = Field(default_factory=list)


class DecisionAssessment(APIModel):
    """Explicitly separates Weather, general reference and supported risk."""

    basis: Literal[
        "evidence_backed_risk",
        "source_supported_action",
        "reference_comparison",
        "general_reference",
        "weather_only",
        "knowledge_unavailable",
    ]
    summary: str
    reference_comparisons: list[ReferenceComparisonResult] = Field(default_factory=list)
    evidence_backed_risks: list[EvidenceBackedRiskResult] = Field(default_factory=list)


class ChatResponse(APIModel):
    research_weather: dict[str,Any] | None = None
    advisory_analysis: dict[str, Any] | None = None
    advisory_mode: Literal["published", "reference", "preview"] | None = None
    reference_label: str | None = None
    advisory_sections: dict[str, Any] | None = None
    conversation_id: str
    crop: CropId | None = None
    knowledge_version: Literal["v1", "v2"] = "v1"
    knowledge_release_id: str | None = None
    # Correlates customer-safe API output with the operator trace. It is not a
    # provider credential or a database implementation detail.
    trace_id: str | None = None
    status: Literal["answered", "needs_clarification", "unavailable"]
    # ``status`` remains backward compatible for the UI.  This separate code
    # prevents a Gemini outage from being mislabeled as missing RAG evidence.
    outcome_code: Literal[
        "ANSWERED",
        "LLM_TIMEOUT",
        "LLM_PROVIDER_UNAVAILABLE",
        "KNOWLEDGE_UNAVAILABLE",
        "WEATHER_UNAVAILABLE",
    ] = "ANSWERED"
    # ``answer`` is retained for the conversation history and older clients.
    # New clients render the structured fields below.
    answer: str
    summary: str = ""
    weather_narrative: str = ""
    crop_implication: CropImplication | None = None
    decision: DecisionAssessment | None = None
    requested_period: RequestedPeriod | None = None
    weather_evidence: list[WeatherEvidence] = Field(default_factory=list)
    weather_source: ForecastProvenance | None = None
    conditional_actions: list[ConditionalAction] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    follow_up_question: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    time_start: datetime | None = None
    time_end: datetime | None = None
    time_label: str | None = None
    location: LocationContext | None = None
    weather: WeatherContextResponse
    # External hourly forecast is intentionally separate from persisted MOS.
    hourly_weather: HourlyWeatherContextResponse | None = None
    weather_resolution: WeatherResolutionContext | None = None
    sources: list[SourceCitation] = Field(default_factory=list)
    # Additive contract: deterministic, source-bound assessment. Existing
    # clients continue to use the fields above unchanged.
    agronomic_advisory: dict[str, Any] | None = None


class ConversationSummary(APIModel):
    conversation_id: str
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageResponse(APIModel):
    message_id: str
    role: str
    content: str
    created_at: datetime
    metadata: dict


class ConversationResponse(ConversationSummary):
    messages: list[MessageResponse]
