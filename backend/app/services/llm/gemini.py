from __future__ import annotations

import asyncio
import time
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.services.metrics import observe_provider_error, observe_provider_attempt
from app.services.agronomy.presentation import FARMER_ANSWER_POLICY


class LLMUnavailableError(RuntimeError):
    """A bounded provider failure with a customer-safe diagnostic category."""

    def __init__(self, message: str, *, code: str = "LLM_PROVIDER_UNAVAILABLE") -> None:
        super().__init__(message)
        self.code = code


class RequestUnderstanding(BaseModel):
    intent: str = Field(description="Short request intent")
    start_date: date | None = Field(default=None, description="ISO local start date requested by user")
    end_date: date | None = Field(default=None, description="ISO local end date requested by user")
    time_start: datetime | None = Field(default=None, description="Explicit local requested period start")
    time_end: datetime | None = Field(default=None, description="Explicit local requested period end")
    time_label: str | None = Field(default=None, description="Customer-facing local period label")
    period_is_past: bool = Field(default=False, description="The explicit requested period has already ended")
    missing_information: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


class GeneratedEvidenceQuote(BaseModel):
    """One exact source excerpt used to support an action.

    Keeping the citation ID next to its excerpt lets the application validate
    applicability at clause level. A document/chunk can legitimately contain
    both a seasonal statement and an independent instruction.
    """

    citation_id: str = Field(description="Exact retrieved SOURCE ID or CHUNK ID containing this quote")
    quote: str = Field(description="Short verbatim sentence or bullet from that retrieved item")


class GeneratedConditionalAction(BaseModel):
    condition: str = Field(description="Observable situation in which this action applies")
    action: str = Field(description="Concrete, source-supported action without invented quantity")
    reason: str = Field(description="Why the cited source supports the action")
    practical_check: str = Field(description="Simple observation telling the grower when to reassess")
    source_ids: list[str] = Field(
        default_factory=list,
        description="Exact retrieved SOURCE IDs or CHUNK IDs that support this one action",
    )
    evidence_quotes: list[GeneratedEvidenceQuote] = Field(
        default_factory=list,
        description="Exact source excerpts proving this action and any condition needed to apply it",
    )


class GeneratedCropImplication(BaseModel):
    """A source-bound explanation that is useful even without an action."""

    text: str = Field(description="Short explanation of an effect on the selected crop")
    source_ids: list[str] = Field(
        default_factory=list,
        description="Exact retrieved SOURCE IDs or CHUNK IDs supporting this explanation",
    )
    evidence_quotes: list[GeneratedEvidenceQuote] = Field(
        default_factory=list,
        description="Complete verbatim source sentences or bullets supporting the explanation",
    )


class GeneratedAnswer(BaseModel):
    summary: str = Field(description="Direct one or two sentence answer, including uncertainty when relevant")
    crop_implication: GeneratedCropImplication | None = None
    conditional_actions: list[GeneratedConditionalAction] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    follow_up_question: str | None = None
    needs_clarification: bool = False
    missing_information: list[str] = Field(default_factory=list)


class GeneratedAdvisoryPlan(BaseModel):
    reason_ids: list[str] = Field(description="All supplied claim IDs, ordered to explain this question coherently. No new IDs.")


class GeneratedAdviceText(BaseModel):
    main_answer: str
    reasoning: str
    citation_ids: list[int]


class GeminiClient:
    """Bounded Gemini client; the frontend never receives its credential."""

    def __init__(self) -> None:
        self.settings = get_settings()
        if not self.settings.gemini_api_key:
            raise LLMUnavailableError("GEMINI_API_KEY is not configured.")
        try:
            from google import genai
            from google.genai import types
        except ImportError as error:  # pragma: no cover
            raise LLMUnavailableError("google-genai is not installed.") from error
        self.client = genai.Client(
            api_key=self.settings.gemini_api_key,
            # The SDK otherwise applies up to five invisible retries to 5xx
            # responses. Application-level retries below are the only retries
            # we permit, so every request has a predictable upper time bound.
            http_options=types.HttpOptions(
                timeout=self.settings.gemini_timeout_seconds * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        # google-genai2.23 Interactions uses a separate generated transport:
        # HttpRetryOptions(attempts=1) maps to one *retry* there, whereas the
        # models transport treats it as one attempt. Disable the Interactions
        # retry configuration explicitly; only our logged model loop may retry.
        interaction_config=getattr(self.client.aio.interactions,'sdk_configuration',None)
        interaction_retries=getattr(interaction_config,'retry_config',None)
        if interaction_retries is not None:
            interaction_retries.max_retries=0
        self.model_used: str | None = None
        self.attempt_log: list[dict] = []

    async def _structured(self, prompt: str, schema: type[BaseModel], *, provider_schema: dict | None = None,
                          capture_raw_output: bool = False) -> BaseModel:
        if capture_raw_output:self.raw_work_plan_output=None
        transport=getattr(self,'structured_transport','interactions')
        if transport not in {'interactions','generate_content'}:
            raise ValueError('Unknown structured generation transport')
        last_error: Exception | None = None
        last_code = "LLM_PROVIDER_UNAVAILABLE"
        for model in self.settings.gemini_models:
            for attempt in range(self.settings.gemini_max_retries + 1):
                record={"model":model,"attempt":attempt,"status":"STARTED","transport":transport}
                self.attempt_log.append(record)
                started=time.perf_counter()
                try:
                    if transport=='generate_content':
                        # Explicit offline protocol option. The serving default
                        # remains Interactions; no hidden endpoint fallback.
                        response=await self.client.aio.models.generate_content(
                            model=model,contents=prompt,config=dict(
                                response_mime_type='application/json',
                                response_json_schema=provider_schema if provider_schema is not None else schema.model_json_schema()))
                        output_text=response.text
                    else:
                        response = await asyncio.wait_for(self.client.aio.interactions.create(
                        model=model,
                        input=prompt,
                        # Interactions accepts its per-call timeout in seconds.
                        # Individual short attempts leave time for the real
                        # fallback model while Chat enforces the total deadline.
                        timeout=self.settings.gemini_attempt_timeout_seconds,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": provider_schema if provider_schema is not None else schema.model_json_schema(),
                        },
                        ),timeout=self.settings.gemini_attempt_timeout_seconds)
                        output_text=response.output_text
                    if not output_text:
                        raise LLMUnavailableError("Gemini returned an empty response.")
                    if capture_raw_output:self.raw_work_plan_output=output_text
                    self.model_used = model
                    record['status']='RESPONDED'
                    return schema.model_validate_json(output_text)
                except asyncio.CancelledError:
                    record.update(status='CANCELLED',category='request_deadline_or_caller_cancelled')
                    raise
                except Exception as error:  # provider errors are intentionally not exposed to clients
                    last_error = error
                    message = str(error).casefold()
                    timed_out = isinstance(error, asyncio.TimeoutError) or 'timeout' in message
                    record.update(status='FAILED',error_type=type(error).__name__,
                        category='quota' if '429' in message else 'model_unavailable' if '404' in message else 'timeout' if timed_out else 'provider')
                    category = "timeout" if timed_out else (
                        "rate_limit" if "429" in message or "rate limit" in message else "provider"
                    )
                    last_code = "LLM_TIMEOUT" if category == "timeout" else "LLM_PROVIDER_UNAVAILABLE"
                    observe_provider_error("gemini", category)
                    if attempt < self.settings.gemini_max_retries:
                        # Keep this non-blocking so the request-level deadline can
                        # cancel a slow Free-tier request promptly.
                        await asyncio.sleep(0.5 * (2**attempt))
                finally:
                    record['elapsed_seconds']=round(time.perf_counter()-started,6)
                    observe_provider_attempt("gemini", {'RESPONDED':'responded','FAILED':'failed','CANCELLED':'cancelled'}.get(record['status'],'unknown'), record['elapsed_seconds'])
                    if transport=='interactions':
                        record['hard_attempt_deadline_seconds']=self.settings.gemini_attempt_timeout_seconds
                        record['sdk_retry_policy']='EXPLICIT_ZERO_INTERACTION_RETRIES'
        raise LLMUnavailableError(
            "Gemini request failed after bounded retries.", code=last_code
        ) from last_error

    async def arrange_advisory(self, context: str) -> GeneratedAdvisoryPlan:
        prompt = """Organize a Vietnamese agronomic explanation for the user's question.
The supplied claims already contain checked hourly Weather values, applicable source knowledge and their citations.
Return ALL claim IDs exactly once: crop/age context first, forecast evolution and rain next,
then source comparisons and care guidance. Hourly observations retain gaps and source intervals.
Preserve the fixed decision and source scopes; the server enforces the paragraph groups.
Do not generate prose, facts, thresholds, water quantities, crop stages or source IDs. You only arrange the supplied claims.
""" + context
        return await self._structured(prompt, GeneratedAdvisoryPlan)  # type: ignore[return-value]

    async def generate_reference(self, prompt: str):
        """Synthesize source-bound reference prose, not only a fixed-plan rewrite."""
        from app.services.agronomy.reference_rag import GroundedReferenceAnswer
        return await self._structured(prompt, GroundedReferenceAnswer)

    async def generate_work_answer_plan(self, prompt: str):
        """Opt-in development schema; normal chat does not call this method."""
        from app.services.agronomy.reference_rag import PlannedWorkAnswer,planned_work_provider_schema
        return await self._structured(prompt, PlannedWorkAnswer,provider_schema=planned_work_provider_schema(),capture_raw_output=True)

    async def generate_operation_intent(self, prompt: str):
        from app.services.agronomy.reference_rag import OperationIntent,operation_provider_schema
        return await self._structured(prompt,OperationIntent,provider_schema=operation_provider_schema(OperationIntent),capture_raw_output=True)

    async def generate_operation_answer(self, prompt: str):
        from app.services.agronomy.reference_rag import OperationAnswer,operation_provider_schema
        return await self._structured(prompt,OperationAnswer,provider_schema=operation_provider_schema(OperationAnswer),capture_raw_output=True)

    async def select_checked_operations(self, prompt: str, *, provider_schema=None):
        from app.services.agronomy.reference_rag import CheckedOperationSelection,operation_provider_schema
        return await self._structured(prompt,CheckedOperationSelection,
            provider_schema=provider_schema or operation_provider_schema(CheckedOperationSelection),capture_raw_output=True)

    async def express_checked_operations(self, prompt: str):
        from app.services.agronomy.reference_rag import CheckedWorkExpression,operation_provider_schema
        return await self._structured(prompt,CheckedWorkExpression,
            provider_schema=operation_provider_schema(CheckedWorkExpression),capture_raw_output=True)

    async def express_role_checked_operations(self, prompt: str):
        from app.services.agronomy.reference_rag import RoleCheckedWorkExpression,operation_provider_schema
        return await self._structured(prompt,RoleCheckedWorkExpression,
            provider_schema=operation_provider_schema(RoleCheckedWorkExpression),capture_raw_output=True)

    async def express_advice(self, context: str) -> GeneratedAdviceText:
        prompt = FARMER_ANSWER_POLICY + "\nWrite a concise Vietnamese agronomic reply FROM THE ADVICE PLAN ONLY.\n" + """
Copy direct_answer EXACTLY into main_answer. Write ONE integrated reasoning paragraph connecting selected crop care,
the selected forecast and why they support the fixed decision. Do not narrate retrieval facts or source metadata.
Use default_reasoning as the grounded content; improve fluency, do not add facts, actions, thresholds or confidence.
Rewrite only default_reasoning, with roughly the same length (at most 15 extra words). Do not copy applicability
notes into reasoning: the server prints them separately. Do not introduce guarantees, superlatives, or claims that
protection/intervention is unnecessary. Keep 'xác suất cao nhất' as a maximum, never as a minimum.
Do not infer stability, optimized irrigation efficiency, yield, or stress reduction from the forecast.
For ordinary irrigation reasoning alone should be about 65–90 Vietnamese words. The SERVER already adds the
direct answer and applicability notes, producing 100–180 words in total. Do not expand to meet a word count.
Preserve all supplied citation IDs as [n] in reasoning; return the same IDs in citation_ids.
Use Vietnamese decimal commas, retain selected rain amount/probability and temperature endpoints when available.
Do not repeat crop name, age or the recommendation in reasoning. Do not add headings or practical steps.
Do not add organizations, provinces, transplanting/harvest/fertilizer/pest facts to irrigation; no soil inputs,
root-zone water status, Kc/ETc, doses, new biological stages, or invented certainty. Do not list extra Weather metrics.
Empty stage label means no supported stage assertion. Source eligibility does not mean expert approval.
""" + context
        return await self._structured(prompt, GeneratedAdviceText)  # type: ignore[return-value]

    async def answer(self, context: str) -> GeneratedAnswer:
        prompt = FARMER_ANSWER_POLICY + f"""\nYou are a cautious Vietnamese agricultural decision-support assistant.
Use only WEATHER EVIDENCE, the separate HOURLY FORECAST context, and RETRIEVED SOURCES below. Weather values are forecast values, not observations.
Do not invent numerical thresholds, pesticide legality/dosage, irrigation quantity, soil moisture, sources, or certainty.
Do not infer root-zone soil moisture from air humidity, dew point, rainfall, wind, or radiation.
The selected location and REQUESTED TIME WINDOW are fixed facts. Do not use a forecast run timestamp as weather evidence.
HOURLY FORECAST is a separate Open-Meteo source, not the MOS source. Its rain/ET0/radiation intervals are explicitly supplied; never add precipitation, rain and showers together. Its deterministic insights describe forecast values only and do not establish crop stress, crop stage, soil moisture, or an irrigation amount.
The server writes the customer-facing weather opening from WEATHER EVIDENCE. Keep your summary natural, concise and focused on the user's question; do not repeat every metric or expose model, grid, retrieval, validation, or pipeline terminology.
The crop key is authoritative. ``ngo`` means Vietnamese coriander (ngò), not maize (ngô). Do not name another crop in an action or implication. Each retrieved source declares its crop scope: a crop-specific source may support only its declared crop; a general source may support only a clearly general statement.
For an accumulation marked partial_interval, state its complete interval and overlap coverage if you mention it. Never divide, pro-rate, or call it rainfall/radiation for the whole requested period. A missing precipitation entry is not zero rain.
origin=corrected_model means a corrected forecast value. origin=derived_from_corrected_model means a server calculation whose formula is given in calculation; do not call it an observation or soil moisture.
For an irrigation question, location, crop and crop age are sufficient. This application excludes soil inputs and irrigation history entirely: never ask for them, offer soil checks, or introduce soil-state conditional branches. Do not put them in missing_information or follow_up_question. The server's AGRONOMIC DECISION and FORECAST PLANNING are authoritative: express their supplied decision, conditions, uncertainty and evidence; do not choose another decision, stage, numeric requirement or action.
Distinguish a source condition from a confirmed fact. In particular, a source that says "mùa mưa" does not establish that the selected place is now in a rainy climatic season. A daily precipitation forecast also does not establish a rainy season. Never use such a source to recommend reducing, delaying, or changing today's irrigation schedule unless a separate confirmed fact in context satisfies its condition.
Give only actions already admitted by the server's deterministic agronomic assessment, supported by the cited evidence and applicable scope. Keep preventive forecast planning distinct from observed damage or disease. Do not force YES/NO when the supplied planning decision is MONITOR_FORECAST. A transparent planning policy is not a crop physiological threshold. Keep needs_clarification false when only unavailable agronomic evidence limits the answer.
When a source supports an explanation of the forecast's relevance to the selected crop but not a concrete action, return crop_implication with exact citations and quotes. It is optional and must not be invented from weather alone.
Each conditional action needs one or more source_ids and one evidence_quotes item for every cited source. Write condition, action, reason and practical_check in clear, friendly Vietnamese for a grower, but keep each claim within the quoted evidence. Each evidence quote must name an exact SOURCE ID or CHUNK ID and copy a complete supporting sentence or bullet verbatim from it. Never omit a condition from that sentence to make it appear applicable. Evidence from separate retrieved items may be combined only when each quoted statement supports its own stated part of the action; never join unrelated claims into a new technique or threshold. Prefer CHUNK ID for a specific statement. Never cite an unprovided ID. If no source supports an action, return no action rather than inventing one.
When a weather fact is relevant to a conditional action, explain that relationship in the reason without claiming the forecast proves the soil condition. Do not place weather and advice side by side without that explanation.
State forecast gaps separately in limitations. Practical checks may concern forecast updates, crop appearance, covers or source applicability; never ask for soil or irrigation-history information.
Keep every action practical: condition, action, reason, and a simple check. Do not give litres, duration, depth, or thresholds unless an exact source provides them.
Return only the requested JSON schema.

{context}"""
        return await self._structured(prompt, GeneratedAnswer)  # type: ignore[return-value]
