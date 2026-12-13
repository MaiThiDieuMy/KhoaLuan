from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time as monotonic_time
import unicodedata
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AdviceTrace, AgroFact, Message
from app.repositories.conversations import ConversationRepository
from app.repositories.weather import WeatherRepository
from app.core.database import SessionLocal
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    DashboardTimeWindow,
    FieldObservations,
    ConditionalAction,
    CropImplication,
    DecisionAssessment,
    EvidenceBackedRiskResult,
    ForecastProvenance,
    LocationContext,
    RequestedPeriod,
    ReferenceComparisonResult,
    SourceCitation,
    WeatherEvidence,
)
from app.schemas.weather import WeatherContextResponse
from app.schemas.hourly_weather import HourlyWeatherContextResponse, WeatherResolutionContext
from app.services.llm.gemini import (
    GeneratedConditionalAction,
    GeneratedCropImplication,
    GeminiClient,
    LLMUnavailableError,
    RequestUnderstanding,
)
from app.services.rag.retrieval import KnowledgeRetriever, RagUnavailableError, RetrievedChunk, RetrievalDiagnostics
from app.services.agro_rag_v2.retrieval import AgroRagV2Unavailable, V2KnowledgeRetriever
from app.services.agro_rag_v2.curated import active_curated_release
from app.services.agro_rag_v2.risk import FactScope, evidence_backed_risks, reference_comparisons
from app.services.weather.context import WeatherContextService
from app.services.weather.resolution import build_weather_resolution
from app.services.hourly_weather.service import HourlyWeatherService
from app.services.metrics import observe_actions, observe_retrieval, observe_stage, observe_weather
from app.services.agronomy.decision import AgronomicDecisionEngine
from app.services.agronomy.presentation import advisory_sections, render_sections, locator_text, public_reference_projection, display_source_title
from app.services.agronomy.knowledge import REFERENCE_LABEL
from app.services.chat.context import resolve_followup, care_dialogue, care_context_questions
from app.services.agronomy.explanation import build_explanation, explanation_sections


PROMPT_VERSION = "chat-context-v20-farmer-scope"
LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class V2EvidenceAssessment:
    """Topic/scope gate for an already approved V2 retrieval result.

    Vector similarity only establishes that a fact was retrieved.  It cannot
    establish that its topic supports the requested decision.  This compact,
    deterministic assessment is persisted in the trace so reviewers can see
    why a broad general fact was kept as reference context or rejected.
    """

    requested_topics: tuple[str, ...]
    fact_retrieved: bool
    topic_relevant: bool
    evidence_sufficient: bool
    advice_allowed: bool
    reason_codes: tuple[str, ...]
    relevant_chunks: tuple[RetrievedChunk, ...]

    def trace(self) -> dict[str, object]:
        return {
            "fact_retrieved": self.fact_retrieved,
            "requested_topics": list(self.requested_topics),
            "topic_relevant": self.topic_relevant,
            "evidence_sufficient": self.evidence_sufficient,
            "advice_allowed": self.advice_allowed,
            "reason_codes": list(self.reason_codes),
            "relevant_chunk_ids": [item.chunk_id for item in self.relevant_chunks],
        }


class ChatService:
    def __init__(self, session: Session):
        self.session = session
        self.settings = get_settings()
        self.conversations = ConversationRepository(session)

    @staticmethod
    def _normalize_farm_request(request: ChatRequest, reference_time: datetime | None = None) -> ChatRequest:
        """Resolve only explicit crop/age/morphology stated by the user."""
        values: dict[str, object] = {}
        question = unicodedata.normalize("NFC", request.question).casefold()
        if not request.crop:
            matches = [crop for crop, aliases in {
                "cai_xanh": ("cải xanh", "cải canh", "cải bẹ"), "xa_lach": ("xà lách",),
                "rau_muong": ("rau muống",), "ngo": ("ngò rí", "ngò", "rau mùi"), "cai_cuc": ("cải cúc", "tần ô"),
            }.items() if any(alias in question for alias in aliases)]
            if len(matches) == 1:
                values["crop"] = matches[0]
        age = re.search(r"\b(\d{1,4})\s*(das|dat|dac)\b", question)
        explicit_age = re.search(r"\b(\d{1,4})\s*ngày\s*(sau\s*(gieo|cấy|trồng|cắt)|tuổi)", question)
        if request.crop_age_days is None:
            if request.crop_start_date:
                elapsed = ((reference_time or datetime.now(LOCAL_TZ)).astimezone(LOCAL_TZ).date() - request.crop_start_date).days
                if 0 <= elapsed <= 3650:
                    values["crop_age_days"] = elapsed
            elif age or explicit_age:
                candidate = int((age or explicit_age).group(1))
                if candidate <= 3650:
                    values["crop_age_days"] = candidate
        if not request.age_basis:
            if age:
                values["age_basis"] = age.group(2).upper()
            elif explicit_age and explicit_age.group(3) in {"gieo", "cấy", "cắt"}:
                values["age_basis"] = {"gieo": "DAS", "cấy": "DAT", "cắt": "DAC"}[explicit_age.group(3)]
        leaves = re.search(r"\b(\d{1,3})\s*lá\s*thật", question)
        height = re.search(r"cao\s*(\d+(?:[.,]\d+)?)\s*cm", question)
        if request.observed_true_leaves is None and leaves and int(leaves.group(1)) <= 200:
            values["observed_true_leaves"] = int(leaves.group(1))
        if request.observed_height_cm is None and height and float(height.group(1).replace(",", ".")) <= 2000:
            values["observed_height_cm"] = float(height.group(1).replace(",", "."))
        if request.field_observations is None:
            observations = {}
            if "không có triệu chứng" in question:
                observations["symptoms_observed"] = False
            if re.search(r"đang (dùng|sử dụng).*?(vòm|lưới|che)", question):
                observations["cover_present"] = True
            if observations:
                values["field_observations"] = FieldObservations(observed_at=reference_time or datetime.now(timezone.utc), **observations)
        return request.model_copy(update=values)

    def evaluate_context(self, request: ChatRequest, *, weather: WeatherContextResponse,
                         hourly: HourlyWeatherContextResponse | None, mode: str = "published",
                         reference_time: datetime, baseline: str = "full_engine",
                         release_id: str | None = None) -> dict:
        """Internal offline evaluation entry; no network, persistence or public fixture flag.

        Uses the same normalization, time parser, decision engine and answer renderer
        as Chat. The caller supplies a frozen clock and labelled forecast contexts.
        """
        if baseline not in {"full_engine", "weather_only", "rag_only"}:
            raise ValueError("Unsupported evaluation baseline")
        request = self._normalize_farm_request(request, reference_time)
        missing = self._required_missing(request)
        if not request.age_basis:
            missing = list(dict.fromkeys([*missing, "age_basis"]))
        understanding = self._local_understanding(request.question, reference_time,
            afternoon_start_hour=self.settings.weather_afternoon_start_hour,
            afternoon_end_hour=self.settings.weather_afternoon_end_hour)
        understanding = self._apply_dashboard_window(request, understanding, reference_time) or understanding
        start, end, notes = self._normalize_period(understanding, reference_time=reference_time,
                                                 default_weather_days=self.settings.default_weather_days)
        bounded = request.model_copy(update={"dashboard_window": DashboardTimeWindow(start=start, end=end)})
        if baseline == "rag_only":
            weather = WeatherContextResponse(status="missing", requested_start=start, requested_end=end,
                                             limitations=["RAG-only evaluation: forecast deliberately excluded."])
            hourly = None
        engine = AgronomicDecisionEngine(self.session, release_id or self.settings.rag_v2_release_id, mode=mode)
        advisory = engine.evaluate(bounded, weather, hourly, knowledge_disabled=baseline == "weather_only")
        answer = self._advisory_text(advisory)
        advisory["user_answer"] = answer
        if missing:
            answer += "\n\nChưa xác định mốc tính tuổi; không gán giai đoạn hoặc đổi DAS/DAT/DAC."
        return {"status": "needs_clarification" if missing else "answered", "missing_information": missing,
                "request_normalized": request.model_dump(mode="json"), "time_start": start.isoformat(),
                "time_end": end.isoformat(), "time_label": understanding.time_label,
                "agronomic_advisory": advisory, "answer": answer, "trace": advisory.get("reasoning_trace", {}),
                "llm_status": "NOT_CALLED_DETERMINISTIC_EVALUATION", "baseline": baseline,
                "limitations": notes, "reference_time": reference_time.isoformat()}

    def _published_chunks(self, request: ChatRequest, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Qdrant similarity and payload labels do not replace the DB gate."""
        from app.services.agronomy.knowledge import load_knowledge
        knowledge = load_knowledge(self.session, self.settings.rag_v2_release_id, mode="published")
        eligible = {row["fact_id"]: row for row in knowledge["records"] if row["crop_id"] == request.crop
                    and row["production_system"] == request.production_system}
        return [replace(chunk, text=eligible[chunk.chunk_id]["statement"],
                        title=eligible[chunk.chunk_id]["source_title"],
                        source_url=eligible[chunk.chunk_id]["source_url"], source_org=None,
                        published_date=None, crop_tags=[request.crop],
                        page_or_section=json.dumps(eligible[chunk.chunk_id]["locator"], ensure_ascii=False))
                for chunk in chunks if chunk.chunk_id in eligible
                and chunk.document_id == eligible[chunk.chunk_id]["source_version_id"]
                and chunk.source_id == eligible[chunk.chunk_id]["source_id"]]

    async def respond_preview(self, request: ChatRequest) -> dict:
        """Admin-only execution with its own research label."""
        return await self._respond_structured(request, mode="preview")

    async def _respond_structured(self, request: ChatRequest, *, mode: str, user_id: str | None = None,
                                  original_question: str | None = None, history: list | None = None, input_profile: dict | None = None):
        request = self._normalize_farm_request(request)
        missing = self._required_missing(request)
        if missing or not request.age_basis or request.production_system != "upland":
            raise ValueError("Chọn cây, tuổi, DAS/DAT/DAC, vị trí và hệ canh tác ngoài trời trước khi thử.")
        reference = datetime.now(LOCAL_TZ)
        understanding = self._local_understanding(request.question, reference,
            afternoon_start_hour=self.settings.weather_afternoon_start_hour, afternoon_end_hour=self.settings.weather_afternoon_end_hour)
        understanding = self._apply_dashboard_window(request, understanding, reference) or understanding
        start, end, notes = self._normalize_period(understanding, reference_time=reference, default_weather_days=self.settings.default_weather_days)
        if end <= reference.astimezone(timezone.utc):
            if mode == "preview":
                raise ValueError("Khoảng hỏi đã qua; chọn cửa sổ dự báo chưa kết thúc.")
            return ChatResponse(conversation_id=request.conversation_id or "", crop=request.crop,
                status="needs_clarification", advisory_mode=mode,
                answer="Khoảng thời gian đang hỏi đã qua. Hãy chọn mốc dự báo chưa kết thúc hoặc nêu ngày, giờ khác trong câu hỏi.",
                weather=WeatherContextResponse(status="missing", requested_start=start, requested_end=end,
                    limitations=["Không dùng khoảng đã qua để lập kế hoạch dự báo."]))
        hours = self._hourly_hours_for_window(end + timedelta(hours=12), reference, self.settings.hourly_weather_max_hours)
        if hours is None:
            hours = self._hourly_hours_for_window(end, reference, self.settings.hourly_weather_max_hours)
        mos_result, hourly_result = await asyncio.gather(
            asyncio.to_thread(self._timed_weather, request.latitude, request.longitude, start, end),
            asyncio.to_thread(self._timed_hourly_weather, request.latitude, request.longitude, hours), return_exceptions=True)
        weather = mos_result[0] if isinstance(mos_result, tuple) else WeatherContextResponse(status="missing", limitations=["Không đọc được MOS."], requested_start=start, requested_end=end)
        hourly = hourly_result[0] if isinstance(hourly_result, tuple) else HourlyWeatherContextResponse(status="missing", requested_latitude=request.latitude, requested_longitude=request.longitude, hours_requested=hours or 0, limitations=["Không đọc được forecast giờ."])
        resolution = build_weather_resolution(weather, hourly)
        window_request = request.model_copy(update={"dashboard_window": DashboardTimeWindow(start=start, end=end)})
        advisory = AgronomicDecisionEngine(self.session, self.settings.rag_v2_release_id, mode=mode).evaluate(window_request, weather, hourly)
        advisory["question"] = request.question
        conversation = self.conversations.get_or_create(request.conversation_id, original_question or request.question, user_id=user_id)
        sections = advisory_sections(advisory, request.question)
        explanation = build_explanation(advisory, request, hourly, sections) if mode != "preview" else None
        if explanation:
            sections = explanation_sections(sections, explanation)
        answer = render_sections(sections, mode)
        advisory["user_answer"] = answer
        response = ChatResponse(conversation_id=conversation.conversation_id, crop=request.crop, knowledge_version="v2",
            advisory_analysis=explanation.get("analysis") if explanation else None,
            knowledge_release_id=self.settings.rag_v2_release_id, status="answered", answer=answer, summary=answer,
            advisory_mode=mode, reference_label=REFERENCE_LABEL if mode == "reference" else None, advisory_sections=sections,
            time_start=start, time_end=end, time_label=understanding.time_label, weather=weather, hourly_weather=hourly,
            location=LocationContext(label=request.location_label, latitude=request.latitude, longitude=request.longitude,
                grid_latitude=weather.grid_latitude, grid_longitude=weather.grid_longitude),
            weather_resolution=resolution, agronomic_advisory=advisory, limitations=[*notes, *advisory.get("limitations", [])])
        # Gemini may offer wording, but cannot replace decisions or introduce
        # any unreviewed statement into the rendered research result.
        llm_status, llm_model, llm_response = "NOT_CONFIGURED", None, None
        if self.settings.gemini_api_key:
            try:
                client = GeminiClient()
                if explanation:
                    generated = await self._call_llm(client.express_advice(json.dumps({
                        "question": original_question or request.question, "resolved_question": request.question,
                        "advice_plan": explanation["advice_plan"]}, ensure_ascii=False)))
                    sections = explanation_sections(sections, explanation, synthesis=generated.model_dump(mode="json"))
                    answer = render_sections(sections, mode)
                    response.advisory_sections = sections
                    response.answer = response.summary = answer
                    advisory["user_answer"] = answer
                else:
                    generated = await self._call_llm(client.answer(
                    f"KNOWLEDGE MODE: {mode}. Pending references are not approved. The saved server answer remains authoritative.\n"
                    + json.dumps({"question": original_question or request.question, "resolved_question": request.question,
                                  "conversation_history": history or [], "server_answer_sections": sections,
                                  "selected_actions": advisory.get("selected_care_actions", []),
                                  "conditional_references": advisory.get("conditional_actions", [])[:2]}, ensure_ascii=False, default=str)))
                llm_response = generated.model_dump(mode="json")
                llm_status, llm_model = "PROVIDER_RESPONDED_ENGINE_AUTHORITATIVE", client.model_used
            except Exception as failure:
                llm_status = getattr(failure, "code", "LLM_PROVIDER_UNAVAILABLE")
        self.conversations.add_message(conversation, "user", original_question or request.question, {"mode": mode})
        self.conversations.add_message(conversation, "assistant", answer, {"mode": mode})
        trace_id = self._trace(conversation.conversation_id, request.model_copy(update={"question": original_question or request.question}), response, [], None, llm_model,
                               telemetry={"mode": "RESEARCH_PREVIEW" if mode == "preview" else mode,
                                          "llm_status": llm_status, "llm_expression": llm_response,
                                          "original_question": original_question or request.question, "resolved_question": request.question, "input_profile": input_profile,
                                          "explanation_version": explanation.get("version") if explanation else None,
                                          "explanation_claim_ids": sections.get("claim_ids", []),
                                          "advice_plan": explanation.get("advice_plan") if explanation else None,
                                          "synthesis_status": sections.get("synthesis_status"),
                                          "advice_synthesis": llm_response if explanation else None,
                                          "history_turns_used": len(history or [])})
        self.session.commit()
        if mode != "preview":
            return response
        return {"mode": "RESEARCH_PREVIEW", "labels": advisory["labels"], "request_normalized": request.model_dump(mode="json"),
                "agronomic_advisory": advisory, "weather": weather.model_dump(mode="json"),
                "hourly_weather": hourly.model_dump(mode="json"), "weather_resolution": resolution.model_dump(mode="json"),
                "time_start": start.isoformat(), "time_end": end.isoformat(), "answer": answer,
                "sources": advisory.get("evidence", []), "trace_id": trace_id, "llm_status": llm_status}

    @staticmethod
    def _advisory_text(advisory: dict) -> str:
        return render_sections(advisory_sections(advisory, advisory.get("question", "")), advisory.get("mode"))

    @staticmethod
    def _canonical_hazard_weather_notes(engine_packet: dict, question_topics: list[str]) -> list[str]:
        """Report the Engine's fresh interval metrics without its SQL-only gap verdict.

        Canonical references cannot authorize an action, and the absence of an
        SQL action cannot erase a compatible reference returned by the views.
        """
        summary=engine_packet.get('weather_summary') or {}
        during=summary.get('during') or {}
        notes=[]
        def number(value):
            return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
        if 'RAIN' in question_topics:
            rain=during.get('rain') or {}
            if rain.get('coverage')=='complete' and number(rain.get('total')):
                notes.append(f'Tổng mưa dự báo trong đúng khoảng hỏi: {rain["total"]:g} mm.')
            else:
                notes.append('Dự báo mưa trong khoảng hỏi còn thiếu giờ; các giờ thiếu không chứng minh trời khô.')
            if number(rain.get('probability_max_percent')):
                notes.append(f'Xác suất mưa cao nhất trong các khoảng có dữ liệu: {rain["probability_max_percent"]:g}%.')
        if 'WIND' in question_topics:
            wind=during.get('wind') or {}
            if number(wind.get('max')):
                notes.append(f'Tốc độ gió lớn nhất trong các mẫu dự báo đang có: {wind["max"]:g} m/s; không xác nhận khả năng chịu gió của lớp che.')
            else:notes.append('Chưa có mẫu gió phù hợp trong khoảng hỏi để đối chiếu việc che chắn.')
        if not (summary.get('rain_forecast_confidence') or {}).get('usable_for_planning'):
            notes.append('Chưa đủ dữ liệu thời tiết để chốt lịch; hướng dẫn chăm sóc dưới đây vẫn là tham khảo có điều kiện.')
        return notes

    @staticmethod
    def _weather_only_reference_packet(request):
        return dict(claims=[],topics=[],question=request.question,crop_id=request.crop,missing_topics=[],
            retrieval_seconds=0.,canonical_manifest_sha256=None,weather_only=True)

    def evaluate_canonical_context(self,request: ChatRequest,*,weather: WeatherContextResponse,
                                   hourly: HourlyWeatherContextResponse | None,reference_time: datetime,
                                   reference_packet: dict | None = None, care_context: dict | None = None,
                                   research_weather: dict | None = None,
                                   operational_hourly: dict | None = None) -> ChatResponse:
        """Shared reference response assembly for live chat and offline evaluation.

        Canonical claims remain labelled references. They never become SQL facts
        or inputs granting a new Decision Engine action.
        """
        from app.services.agronomy.canonical_reference import (
            CanonicalReferenceRetriever,forecast_requested,reference_sections,validate_reference_sections,LABEL,
        )
        request=self._normalize_farm_request(request,reference_time)
        from app.services.weather.explanation import direct_weather_question
        needs_weather=forecast_requested(request.question) or request.dashboard_window is not None
        weather_only=needs_weather and direct_weather_question(request.question)
        if not request.crop and not weather_only:
            return self._clarification_without_persistence(request,["Cần xác định cây đang hỏi."])
        packet=reference_packet
        if packet is None and weather_only:
            packet=self._weather_only_reference_packet(request)
        elif packet is None:
            packet=CanonicalReferenceRetriever(self.settings.rag_canonical_corpus_path,
                self.settings.rag_canonical_views_path).search(request)
        sections=reference_sections(packet,request)
        valid,reason=validate_reference_sections(packet,sections)
        if not valid:raise ValueError('Canonical answer validation failed: '+reason)
        missing=[]
        weather_explanation=None
        if needs_weather and research_weather is None:
            from app.services.weather.explanation import explain_forecast
            weather_explanation=explain_forecast(request.question,weather,hourly)
        if needs_weather and (request.latitude is None or request.longitude is None):
            missing.append('Vị trí canh tác để lấy dự báo cho đúng địa điểm.')
        dialogue=deepcopy(care_context) if care_context is not None else care_dialogue(request)
        dialogue.setdefault('goal',{})['forecast']=needs_weather
        context_missing,follow_up=care_context_questions(request,dialogue)
        missing=list(dict.fromkeys([*missing,*context_missing]))
        # Reuse the maintained Engine only with the existing SQL authority. Its
        # selected actions and weather-window handling are not replaced by views.
        engine_packet=None
        if research_weather and research_weather.get('mode')=='shadow' and not research_weather.get('error') and request.crop:
            from app.services.weather.surface_pipeline import research_observations
            engine_packet=AgronomicDecisionEngine(self.session,self.settings.rag_v2_release_id,mode='reference').evaluate(
                request,research_weather['decision_context'],None,research_observations=research_observations(research_weather))
        if not weather_only and research_weather is None and needs_weather and request.latitude is not None and request.longitude is not None:
            bounded=request
            if weather.requested_start and weather.requested_end:
                bounded=request.model_copy(update={'dashboard_window':DashboardTimeWindow(
                    start=weather.requested_start,end=weather.requested_end)})
            engine_packet=AgronomicDecisionEngine(self.session,self.settings.rag_v2_release_id,mode='reference').evaluate(bounded,weather,hourly)
            existing=advisory_sections(engine_packet,request.question)
            explanation=build_explanation(engine_packet,bounded,hourly,existing) if hourly else None
            if explanation:existing=explanation_sections(existing,explanation)
            # Rain may be the reason for an irrigation/fertilizer question.
            # It must not replace that explicit task with a rain-protection
            # reference while hiding the maintained engine's direct answer.
            hazard_reference=(bool(packet['claims']) and bool(set(packet['topics'])&{'RAIN','WIND'})
                and not bool(set(packet['topics'])&{'WATER','FERTILIZATION'}))
            if hazard_reference:
                existing['reasons']=self._canonical_hazard_weather_notes(engine_packet,packet['topics'])
            # Keep actual Weather evidence and existing conditional advice distinct
            # from the source ranges. No new forecast-to-range comparison is made.
            engine_sources=existing.get('sources',[])
            engine_numbers={}
            # Reuse only an explicitly alias-bound stage evidence entry. A URL
            # or similar document title alone cannot merge two source claims.
            stage_citations=(packet.get('stage_context') or {}).get('citations',[]) if sections.get('stage_context_note') else []
            for index,source in enumerate(engine_sources,1):
                alias=next((c for c in stage_citations if
                    source.get('evidence_id') in {c['evidence_id'],*c.get('evidence_aliases',[])} and
                    source.get('source_id') in {c['source_id'],*c.get('source_aliases',[])} and
                    source.get('source_version_id') in {c['source_version_id'],*c.get('version_aliases',[])}),None)
                number=next((i+1 for i,s in enumerate(sections['sources']) if alias and s.get('evidence_id')==alias['evidence_id']),None)
                if number is None:
                    sections['sources'].append(source);number=len(sections['sources'])
                else:
                    target=sections['sources'][number-1]
                    target['fact_ids']=list(dict.fromkeys([*target.get('fact_ids',[]),*source.get('fact_ids',[])]))
                engine_numbers[index]=number
            def shifted(text):
                return re.sub(r'\[(\d+)\]',lambda m:'['+str(engine_numbers[int(m.group(1))])+']',text)
            sections['reasons']=[*[shifted(t) for t in existing.get('reasons',[])],*sections['reasons']]
            sections['steps']=[shifted(t) for t in existing.get('steps',[])]
            sections['conditional_references']=[shifted(t) for t in existing.get('conditional_references',[])]
            if not hazard_reference and any(t in packet['topics'] for t in ('WATER','FERTILIZATION','RAIN','WIND')):
                sections['main_answer']=shifted(existing['main_answer'])+'\n\n'+sections['main_answer']
        if research_weather is None and needs_weather and weather.status not in {'available','partial'} and not(hourly and hourly.status in {'available','partial'}):
            sections['notes'].append('Chưa có dự báo phù hợp/còn mới cho khoảng hỏi; chưa chốt lịch chăm sóc từ thời tiết.')
        if missing:sections['notes']+=missing
        if context_missing and not(weather_explanation and weather_explanation['facts']):
            subject='tưới' if dialogue.get('intents')==['WATER'] else 'bón phân' if dialogue.get('intents')==['FERTILIZATION'] else 'tưới/bón'
            sections['main_answer']=f'Chưa chốt lượng hoặc lịch {subject} cho ruộng này vì còn thiếu thông tin canh tác.\n\n'+sections['main_answer']
        elif context_missing:
            sections['notes'].append('Phần trên là bố trí công việc theo dự báo. Để xác định lượng tưới/bón hoặc thao tác riêng cho cây, cần bổ sung các thông tin canh tác còn thiếu.')
        reports=dialogue.get('reports') or {}
        labels={'fertilization_history':'lần bón trước','harvest_plan':'kế hoạch thu hoạch',
                'irrigation_method':'cách tưới','irrigated_area':'diện tích được tưới'}
        if reports:
            sections['notes'].append('Đã ghi nhận thông tin bạn cung cấp về '+', '.join(labels[k] for k in reports if k in labels)
                +'; đây là ghi chú hội thoại, chưa phải thông tin đã xác minh để chốt lượng hoặc lịch chăm sóc.')
        if research_weather is not None:
            from app.services.weather.ai import answer_sections
            sections=answer_sections(sections,research_weather,question=request.question)
        if weather_explanation:
            sections['weather_explanation']=weather_explanation
            if weather_explanation['direct']:
                # A question about a forecast value is not a request for a
                # generic care passage. Original retrieved claims stay in trace.
                sections.update(main_answer=weather_explanation['main_answer'] or 'Chưa có giá trị dự báo cho chỉ số đang hỏi.',
                    reasons=weather_explanation['reasons'],notes=[*weather_explanation['notes'],*missing],steps=[],
                    conditional_references=[],sources=[],canonical_claim_ids=[],reference_label=None)
                if missing and not weather_explanation['facts'] and (request.latitude is None or request.longitude is None):
                    follow_up='Bạn chọn vị trí trên bản đồ hoặc gửi tọa độ vĩ độ, kinh độ để lấy đúng dự báo nhé?'
            elif weather_explanation['facts']:
                if not engine_packet or not explanation:
                    sections['reasons']+=weather_explanation['reasons']
                elif weather_explanation['metric']=='solar':
                    # The maintained crop explanation covers rain/temperature,
                    # but does not render the radiation requested for shading.
                    sections['reasons']+=weather_explanation['metric_reasons'].get('solar',[])
            if weather_explanation['facts']:
                labels={'open_meteo_hourly':'Open-Meteo theo giờ','ecmwf_open_data_ifs_control':'ECMWF IFS đã hiệu chỉnh',
                    'synthetic_evaluation_hourly':'Dữ liệu giả lập kiểm thử','synthetic_evaluation_mos':'Dữ liệu giả lập kiểm thử'}
                sections['weather_attribution']=list(dict.fromkeys(labels.get(f['source'],f['source']) for f in weather_explanation['facts']))
        # Canonical stage context is a retrieval aid; it cannot silently replace
        # a different stage assessment from the maintained SQL Engine.
        source_stage=packet.get('stage_context') or {}
        engine_stage=(engine_packet or {}).get('growth_stage') or {}
        if (source_stage.get('applied_to_retrieval') and engine_stage.get('stage_code')
            and engine_stage.get('resolution_status') in {'STAGE_CONFIRMED','STAGE_ESTIMATED'}
            and engine_stage['stage_code']!=source_stage.get('stage_code')):
            sections['stage_context_consistency']={'status':'REVIEW_REQUIRED_DIFFERENT_STAGE_LABELS',
                'reference_stage_code':source_stage['stage_code'],'engine_stage_code':engine_stage['stage_code']}
            sections['notes'].append('Nguồn đối chiếu tuổi và bộ quyết định đang cho nhãn giai đoạn khác nhau; cần kiểm tra định nghĩa và hình thái trước khi áp dụng chăm sóc riêng theo giai đoạn.')
        from app.services.agronomy.farmer_answer import farmer_sections
        if operational_hourly:sections['hourly_primary_weather']=operational_hourly
        stage_note=sections.get('stage_context_note')
        sections=farmer_sections(sections,request,weather,hourly,research_weather)
        if stage_note and not (weather_explanation and weather_explanation['direct']) and stage_note not in sections['main_answer']:
            sections['main_answer']=stage_note+'\n\n'+sections['main_answer']
        follow_up=sections.get('follow_up_question') or follow_up
        if 'spray_material' in packet.get('clarification_fields',[]):
            follow_up='Bạn định phun thuốc bảo vệ thực vật, phân bón lá hay nước, và nhằm mục đích gì?'
            sections['follow_up_question']=follow_up
            missing=list(dict.fromkeys([*missing,'Chất và mục đích định phun để đối chiếu đúng hướng dẫn.']))
            if 'Bạn định phun' not in sections['main_answer']:
                sections['main_answer']+='\n\n'+follow_up
        elif 'requested_task' in packet.get('clarification_fields',[]):
            follow_up='Bạn muốn hỗ trợ tưới, bón, gieo/cấy, thu hoạch hay công việc nào khác?'
            sections['follow_up_question']=follow_up
            missing=list(dict.fromkeys([*missing,'Công việc cụ thể bạn muốn được hỗ trợ.']))
            if 'Bạn muốn' not in sections['main_answer']:
                sections['main_answer']+='\n\n'+follow_up
        answer=render_sections(sections,'reference')
        sources=[SourceCitation(source_id=r['source_id'],document_id=r['source_version_id'],
            chunk_id=(r.get('fact_ids') or [r['evidence_id']])[0],source_ids=[r['source_id']],
            chunk_ids=r.get('fact_ids',[]),title=display_source_title(r),
            source_org=r.get('source_org'),source_url=r.get('source_url'),published_date=None,
            locator=r.get('locator'),page_or_section=locator_text(r.get('locator')),score=1.0,
            verification_status=r.get('verification_status'),advisory_tier='reference') for r in sections['sources']]
        from fastapi.encoders import jsonable_encoder
        return ChatResponse(conversation_id=request.conversation_id or '',crop=request.crop,
            research_weather=jsonable_encoder({k:v for k,v in research_weather.items() if k not in {'display_context','decision_context'}}) if research_weather is not None else None,
            outcome_code='WEATHER_UNAVAILABLE' if research_weather and research_weather.get('error') else 'ANSWERED',
            knowledge_version='v2',knowledge_release_id=self.settings.rag_v2_release_id,
            status='answered' if packet['claims'] or packet.get('supplemental_contexts') or engine_packet or (research_weather and not research_weather.get('error')) or (weather_explanation and weather_explanation['facts']) else 'needs_clarification',answer=answer,
            summary=sections['main_answer'],advisory_mode='reference',reference_label=sections.get('reference_label'),
            advisory_sections=sections,sources=sources,weather=weather,hourly_weather=hourly,
            time_start=weather.requested_start,time_end=weather.requested_end,
            weather_resolution=build_weather_resolution(weather,hourly) if hourly else None,
            missing_information=missing,
            follow_up_question=follow_up,
            agronomic_advisory={'status':'CANONICAL_REFERENCE_INFORMATION','mode':'reference',
                'canonical_retrieval':packet,'decision_engine':engine_packet,
                'care_context':dialogue,
                'selected_care_actions':[], 'runtime_eligible':False,
                'limitations':[LABEL]})

    @staticmethod
    def _selected_hourly_error(request, hourly, reference):
        if hourly.provider != 'open_meteo' or hourly.status not in {'available','partial'} or not hourly.points:
            return 'Chưa có dự báo Open-Meteo còn dùng được cho vị trí đã chọn. Hãy cập nhật trang Weather.'
        if (hourly.requested_latitude != request.latitude or hourly.requested_longitude != request.longitude):
            return 'Bản dự báo chưa khớp vị trí vườn đã chọn. Hãy chọn lại vị trí trên Weather.'
        if hourly.expires_at and hourly.expires_at <= reference:
            return 'Bản dự báo giờ đã quá hạn cập nhật. Hãy cập nhật Weather rồi chọn lại khoảng muốn hỏi.'
        if request.weather_snapshot_at is not None and hourly.fetched_at != request.weather_snapshot_at:
            return 'Bản dự báo đã thay đổi so với biểu đồ bạn chọn. Hãy cập nhật Weather và chọn lại giờ hoặc ngày để hỏi theo đúng số liệu đang xem.'
        return None

    async def _respond_canonical_reference(self,request,*,user_id=None,original_question=None,history=None,input_profile=None,care_context=None):
        from app.services.agronomy.canonical_reference import CanonicalReferenceRetriever,CanonicalHybridSupplement,forecast_requested,check_request,scope_clarification
        from app.services.weather.explanation import direct_weather_question
        weather_only=direct_weather_question(request.question) and (
            forecast_requested(request.question) or request.dashboard_window is not None)
        if not request.crop and not weather_only:
            return self._clarification_without_persistence(request,['Cần xác định cây đang hỏi.'])
        try:check_request(request)
        except ValueError as failure:
            response=self._clarification_without_persistence(request,['Cần thống nhất đúng loài cây, mốc tuổi và hệ trồng cạn trong câu hỏi.'])
            response.answer=scope_clarification(request,failure)
            return response
        reference=datetime.now(LOCAL_TZ)
        hourly_primary=(self.settings.rag_reference_hourly_primary_enabled and
            request.weather_mode in {None,'current','open_meteo'})
        started=monotonic_time.perf_counter()
        generation_trace={'status':'NOT_ENABLED','provider_called':False}
        try:
            packet=self._weather_only_reference_packet(request) if weather_only else await asyncio.to_thread(CanonicalReferenceRetriever(self.settings.rag_canonical_corpus_path,
                self.settings.rag_canonical_views_path,
                supplement=CanonicalHybridSupplement(self.settings) if self.settings.rag_canonical_hybrid_enabled and not self.settings.rag_reference_generation_enabled else None).search,request)
            if (self.settings.rag_reference_generation_enabled or self.settings.rag_work_answer_enabled and hourly_primary) and not weather_only:
                from app.services.agronomy.reference_rag import primary_retrieve
                try:
                    packet=await asyncio.to_thread(primary_retrieve,request,self.settings,base_packet=packet)
                except Exception as failure:
                    packet['primary_hybrid_trace']={'status':'HYBRID_RETRIEVAL_UNAVAILABLE','error_type':type(failure).__name__}
                    generation_trace={'status':'HYBRID_RETRIEVAL_UNAVAILABLE','provider_called':False}
        except (OSError,ValueError,ImportError,KeyError) as error:
            logger.warning('Canonical reference unavailable: %s',type(error).__name__)
            # Roll back to the maintained reader only when its required context
            # is present; stale/absent views never open a publication gate.
            if request.weather_mode not in {'open_meteo','ai_retrospective','ai_experimental','ai_era5'} and not self._required_missing(request) and request.age_basis and request.production_system=='upland':
                return await self._respond_structured(request,mode='reference',user_id=user_id,
                    original_question=original_question,history=history,input_profile=input_profile)
            return self._v2_unavailable_without_persistence(request,'Không đọc được view tham khảo còn khớp canonical; cần tái tạo view.')
        research=None
        if request.weather_mode=='ai_retrospective':
            from app.services.weather.ai import context,AIWeatherUnavailable
            start=request.dashboard_window.start if request.dashboard_window else None
            end=request.dashboard_window.end if request.dashboard_window else None
            try:research=await asyncio.to_thread(context,request.weather_run_id,request.latitude,request.longitude,start,end)
            except AIWeatherUnavailable as error:
                research={'mode':'retrospective','error':str(error),'agronomic_use_allowed':False,'production_switch':False}
        else:
            understanding=self._local_understanding(request.question,reference,
                afternoon_start_hour=self.settings.weather_afternoon_start_hour,afternoon_end_hour=self.settings.weather_afternoon_end_hour)
            understanding=self._apply_dashboard_window(request,understanding,reference) or understanding
            start,end,notes=self._normalize_period(understanding,reference_time=reference,default_weather_days=self.settings.default_weather_days)
            if request.weather_mode=='ai_era5':
                research={'mode':'era5_initial_state_unavailable','error':'ERA5_INITIAL_STATE_NOT_CONNECTED: chưa có gói tám trạng thái ERA5 với thời điểm thực sự sẵn có cho lần phát hành này. ERA5T thường trễ khoảng 5 ngày; không đổi mốc quá khứ thành hôm nay.',
                    'agronomic_use_allowed':False,'production_switch':False,'no_external_fallback':True}
            if request.weather_mode=='ai_experimental':
                from app.services.weather.ai import current_location_context,AIWeatherUnavailable
                try:research=await asyncio.to_thread(current_location_context,request.weather_run_id,request.latitude,request.longitude,start,end)
                except AIWeatherUnavailable as error:
                    research={'mode':'shadow','error':str(error),'agronomic_use_allowed':False,'production_switch':False,'no_external_fallback':True}
        weather=WeatherContextResponse(status='missing',requested_start=start,requested_end=end,limitations=[])
        if research and not research.get('error'):weather=research['display_context']
        hourly=None
        if research is None and (forecast_requested(request.question) or request.dashboard_window is not None) and request.latitude is not None and request.longitude is not None:
            cutoff=reference.astimezone(timezone.utc)
            if request.weather_mode=='open_meteo':cutoff=cutoff.replace(minute=0,second=0,microsecond=0)
            if end<cutoff or (end==cutoff and request.weather_mode!='open_meteo'):
                return ChatResponse(conversation_id=request.conversation_id or '',crop=request.crop,
                    status='needs_clarification',answer='Khoảng hỏi đã qua. Hãy chọn ngày, giờ dự báo chưa kết thúc.',weather=weather)
            if request.weather_mode=='open_meteo' or hourly_primary:
                # Match the dashboard's provider/cache key. Values are always read
                # server-side; never accept browser-supplied weather as evidence.
                try:
                    needed=self._hourly_hours_for_window(end,reference,self.settings.hourly_weather_max_hours)
                    # Keep the dashboard's seven-day key for short questions;
                    # longer requests must fetch their actual horizon rather
                    # than silently stopping after day seven. If the question
                    # exceeds provider capacity, retain the available portion
                    # and let the source packet report its real coverage.
                    hours=max(min(168,self.settings.hourly_weather_max_hours),
                              needed or self.settings.hourly_weather_max_hours)
                    hourly,_=await asyncio.to_thread(self._timed_hourly_weather,request.latitude,request.longitude,hours)
                    mismatch=self._selected_hourly_error(request,hourly,datetime.now(LOCAL_TZ))
                except Exception:
                    mismatch='Chưa đọc được bản dự báo Open-Meteo đã chọn. Hãy tải lại Weather rồi chọn lại khoảng muốn hỏi.'
                if mismatch:
                    return ChatResponse(conversation_id=request.conversation_id or '',crop=request.crop,
                        status='needs_clarification',outcome_code='WEATHER_UNAVAILABLE',answer=mismatch,
                        weather=weather,time_start=start,time_end=end,missing_information=[mismatch])
            else:
                hours=self._hourly_hours_for_window(end,reference,self.settings.hourly_weather_max_hours)
                mos_result,hourly_result=await asyncio.gather(
                    asyncio.to_thread(self._timed_weather,request.latitude,request.longitude,start,end),
                    asyncio.to_thread(self._timed_hourly_weather,request.latitude,request.longitude,hours),return_exceptions=True)
                if isinstance(mos_result,tuple):weather=mos_result[0]
                if isinstance(hourly_result,tuple):hourly=hourly_result[0]
        operational_hourly=None
        if hourly_primary and hourly is not None:
            from app.services.agronomy.work_decision import operational_hourly_work_context
            try:
                operational_hourly=operational_hourly_work_context(request,hourly,request_reference=reference,
                    evaluated_at=datetime.now(LOCAL_TZ),start=start,end=end)
            except (ValueError,TypeError) as error:
                logger.warning('Hourly-primary source rejected: %s',str(error))
                return ChatResponse(conversation_id=request.conversation_id or '',crop=request.crop,
                    status='needs_clarification',outcome_code='WEATHER_UNAVAILABLE',weather=weather,
                    answer='Chưa lấy được dự báo giờ còn mới và khớp khoảng hỏi. Hãy cập nhật dự báo rồi thử lại.',
                    time_start=start,time_end=end)
        response=self.evaluate_canonical_context(request,weather=weather,hourly=hourly,reference_time=reference,reference_packet=packet,care_context=care_context,research_weather=research,
            **({'operational_hourly':operational_hourly} if operational_hourly else {}))
        if operational_hourly:
            response.advisory_sections['hourly_primary_weather']=operational_hourly
            response.weather_narrative=operational_hourly['narrative']
        if self.settings.rag_work_answer_enabled and operational_hourly and not weather_only:
            from app.services.agronomy.work_answer import load_catalog,compile_work_answer,arrange_work_answer,publish_work_response
            if getattr(self.settings,'rag_work_evidence_index_path',None) is None:
                return self._v2_unavailable_without_persistence(request,
                    'Chưa cấu hình truy xuất RAG cho công việc này. Vui lòng thử lại khi dịch vụ truy xuất sẵn sàng.')
            try:
                catalog=load_catalog(self.settings.rag_work_answer_catalog_path,
                    self.settings.rag_canonical_corpus_path/'corpus_manifest.json')
                work_packet=compile_work_answer(request,response,catalog)
                if work_packet:
                    if getattr(self.settings,'rag_work_evidence_index_path',None) is not None:
                        from app.services.agronomy.reference_rag import retrieve_operational_work
                        try:
                            work_retrieval=await asyncio.to_thread(retrieve_operational_work,request,work_packet,self.settings)
                        except Exception as failure:
                            logger.warning('Work RAG unavailable: %s',type(failure).__name__)
                            work_retrieval=None
                        if work_retrieval is None:
                            return self._v2_unavailable_without_persistence(request,
                                'Chưa truy xuất được tài liệu nông nghiệp cho công việc này. Vui lòng thử lại khi dịch vụ truy xuất sẵn sàng.')
                        packet['operational_work_retrieval']=work_retrieval
                        response.agronomic_advisory['canonical_retrieval']['operational_work_retrieval']=work_retrieval
                        packet['primary_hybrid_trace']['operational_work_retrieval']={k:v for k,v in work_retrieval.items() if k!='claims'}
                        work_packet=compile_work_answer(request,response,catalog)
                        if any(s['selected_row_id'] and (s['work']!='SPRAY' or work_packet['material']!='unspecified') and
                               (s['bge_rank'] is None or not s['source_citations']) for s in work_packet['retrieved_work_use']):
                            raise ValueError('SELECTED_WORK_SOURCE_NOT_RETRIEVED')
                    try:
                        from app.services.llm.gemini import GeminiClient
                        answer,generation_trace=await arrange_work_answer(work_packet,client=GeminiClient(),
                            cache=self.settings.rag_reference_generation_cache_path/'operational_work')
                    except Exception as failure:
                        from app.services.agronomy.work_answer import render_work_answer
                        answer=render_work_answer(work_packet)
                        generation_trace={'status':'SOURCE_FALLBACK_PROVIDER_UNAVAILABLE','provider_called':False,'error_type':type(failure).__name__}
                    response=publish_work_response(response,work_packet,answer)
            except (OSError,ValueError,KeyError,TypeError) as failure:
                return self._v2_unavailable_without_persistence(request,
                    'Chưa truy xuất và đối chiếu được tài liệu cho công việc này. Vui lòng thử lại khi dịch vụ truy xuất sẵn sàng.')
        elif (self.settings.rag_reference_generation_enabled and packet.get('primary_hybrid_trace')
                and generation_trace['status']!='HYBRID_RETRIEVAL_UNAVAILABLE'):
            from app.services.agronomy.reference_rag import synthesize,attach_primary_context
            if research and not research.get('error') and research.get('derived'):
                from app.services.agronomy.farmer_answer import native_tcn_window_sections
                response.advisory_sections=native_tcn_window_sections(response.advisory_sections,weather,research['derived'])
            response=attach_primary_context(response,packet)
            response.advisory_sections['rag_reference_clock']=reference.isoformat()
            response,generation_trace=await synthesize(request,response,cache=self.settings.rag_reference_generation_cache_path,serving_enabled=True)
        conversation=self.conversations.get_or_create(request.conversation_id,original_question or request.question,user_id=user_id)
        response.conversation_id=conversation.conversation_id
        self.conversations.add_message(conversation,'user',original_question or request.question,{'mode':'reference'})
        self.conversations.add_message(conversation,'assistant',response.answer,{'mode':'reference'})
        primary_trace=packet.get('primary_hybrid_trace') or {}
        self._trace(conversation.conversation_id,request,response,[],None,generation_trace.get('model'),telemetry={
            'mode':'reference','retrieval_path':'WEATHER_CONTEXT_VALUES' if weather_only else (
                'PRIMARY_REFERENCE_HYBRID' if primary_trace.get('primary') else 'CANONICAL_GROWTH_CARE_VIEWS'),
            'hybrid_retrieval':primary_trace,
            'retrieval_ms':packet['retrieval_seconds']*1000+primary_trace.get('elapsed_ms',0),
            'total_ms':(monotonic_time.perf_counter()-started)*1000,
            'llm_status':generation_trace['status'] if self.settings.rag_reference_generation_enabled or self.settings.rag_work_answer_enabled else 'NOT_CALLED_SOURCE_BOUND_REFERENCE',
            'hybrid_generation':generation_trace,'history_turns_used':len(history or []),
            'input_profile':input_profile,'canonical_manifest_sha256':packet['canonical_manifest_sha256'],
            'advice_weather_policy':'hourly_primary' if operational_hourly else 'explicit_ai_research' if research else 'legacy',
            'hourly_primary_binding':({k:operational_hourly[k] for k in ('packet_sha256','provider_payload_sha256',
                'normalized_context_sha256','request_reference','fetched_at','evaluated_at','expires_at',
                'exact_requested_rain_coverage','native_weather_used','implicit_native_fallback')} if operational_hourly else None),
            'resolved_question':request.question,'care_dialogue':response.agronomic_advisory.get('care_context'),
            'weather_mode':request.weather_mode or 'current','weather_run_id':request.weather_run_id})
        self.session.commit()
        return response

    async def respond(self, request: ChatRequest, user_id: str | None = None) -> ChatResponse:
        original_question = request.question
        input_profile = {key: getattr(request, key) for key in ("crop", "crop_age_days", "age_basis", "planting_method", "variety", "latitude", "longitude", "location_label")}
        input_profile["dashboard_window"] = request.dashboard_window.model_dump(mode="json") if request.dashboard_window else None
        history = []
        if request.rag_version == "v2" and request.advisory_usage_mode == "reference":
            previous = None
            if request.conversation_id:
                # Authorize ownership before reading history or calling a provider.
                self.conversations.get_or_create(request.conversation_id, request.question, user_id=user_id)
                last = self.session.scalar(select(AdviceTrace).where(AdviceTrace.conversation_id == request.conversation_id)
                    .order_by(AdviceTrace.created_at.desc()).limit(1))
                previous = last.request_normalized if last else None
                messages = self.session.scalars(select(Message).where(Message.conversation_id == request.conversation_id)
                    .order_by(Message.created_at.desc()).limit(6)).all()
                history = [{"role": row.role, "text": row.content[:4000]} for row in reversed(messages)]
            request = resolve_followup(request, previous)
        request = self._normalize_farm_request(request)
        if request.weather_mode in {'open_meteo','ai_retrospective','ai_experimental','ai_era5'} and not (self.settings.rag_v2_enabled and self.settings.rag_canonical_reference_enabled):
            return self._v2_unavailable_without_persistence(request,'Chat theo Open-Meteo cần đường tham khảo canonical đang hoạt động; chưa đổi sang nguồn khác.' if request.weather_mode=='open_meteo' else 'Weather AI hồi cứu cần đường tham khảo canonical; không tự chuyển sang MOS.')
        if (request.rag_version == "v2" and request.advisory_usage_mode == "reference"
            and self.settings.rag_v2_enabled and self.settings.rag_canonical_reference_enabled):
            return await self._respond_canonical_reference(request,user_id=user_id,
                original_question=original_question,history=history,input_profile=input_profile,
                care_context=care_dialogue(request,previous,user_question=original_question,
                    reference_time=datetime.now(timezone.utc)))
        request_id = str(uuid4())
        started = monotonic_time.perf_counter()
        telemetry: dict[str, object] = {}
        self._log_event("request_started", request_id=request_id, crop=request.crop, crop_age_days=request.crop_age_days)
        missing = self._required_missing(request)
        if request.rag_version == "v2":
            if not request.production_system:
                missing.append("V2 request requires production_system.")
            if not request.age_basis:
                missing.append("V2 request requires age_basis.")
        if missing:
            return self._clarification_without_persistence(request, missing)
        if request.rag_version == "v2" and not self.settings.rag_v2_enabled:
            return self._v2_unavailable_without_persistence(
                request,
                "KNOWLEDGE_UNAVAILABLE: Agro-RAG V2 is disabled pending evidence acceptance.",
            )

        if request.rag_version == "v2" and request.advisory_usage_mode == "reference":
            return await self._respond_structured(request, mode="reference", user_id=user_id,
                original_question=original_question, history=history, input_profile=input_profile)

        conversation = self.conversations.get_or_create(request.conversation_id, request.question, user_id=user_id)
        self.conversations.add_message(conversation, "user", request.question, request.model_dump(mode="json", exclude={"question"}))
        weather = WeatherContextResponse(status="missing", limitations=["Không thể đọc context thời tiết trong yêu cầu này."])
        hourly_weather: HourlyWeatherContextResponse | None = None
        weather_resolution: WeatherResolutionContext | None = None
        time_start: datetime | None = None
        time_end: datetime | None = None
        understanding: RequestUnderstanding | None = None
        retrieved: list[RetrievedChunk] = []
        evidence_assessment: V2EvidenceAssessment | None = None
        diagnostic_codes: list[str] = []
        try:
            # Date interpretation is local and deterministic. This avoids a
            # second Free-tier Gemini call before the evidence-bound answer.
            reference_time = datetime.now(LOCAL_TZ)
            understanding_started = monotonic_time.perf_counter()
            understanding = self._local_understanding(
                request.question,
                reference_time,
                afternoon_start_hour=self.settings.weather_afternoon_start_hour,
                afternoon_end_hour=self.settings.weather_afternoon_end_hour,
            )
            telemetry["request_understanding_ms"] = round(
                (monotonic_time.perf_counter() - understanding_started) * 1000, 1
            )
            dashboard_understanding = self._apply_dashboard_window(request, understanding, reference_time)
            if dashboard_understanding:
                # Use the chart window when no date/time is written;
                # all Weather data is still read server-side from canonical
                # MOS/hourly sources rather than trusted from the browser.
                understanding = dashboard_understanding
                normalized_start = understanding.time_start
                normalized_end = understanding.time_end
                assert normalized_start is not None and normalized_end is not None
                time_notes = []
            else:
                normalized_start, normalized_end, time_notes = self._normalize_period(
                    understanding,
                    reference_time=reference_time,
                    default_weather_days=self.settings.default_weather_days,
                )
            time_start, time_end = normalized_start, normalized_end
            if understanding.period_is_past:
                response = self._past_period_response(request, conversation.conversation_id, understanding, time_start, time_end)
                self.conversations.add_message(conversation, "assistant", response.answer, {"status": response.status})
                response.trace_id = self._trace(conversation.conversation_id, request, response, [], None, None, request_id, telemetry)
                self.session.commit()
                self._log_event("request_completed", request_id=request_id, trace_id=response.trace_id, status=response.status,
                                total_ms=round((monotonic_time.perf_counter() - started) * 1000, 1), **telemetry)
                return response
            weather_task = asyncio.to_thread(
                self._timed_weather,
                request.latitude,
                request.longitude,
                normalized_start,
                normalized_end,
            )
            hourly_hours = self._hourly_hours_for_window(
                normalized_end + timedelta(hours=12) if request.rag_version == "v2" else normalized_end,
                reference_time,
                self.settings.hourly_weather_max_hours,
            )
            if hourly_hours is None and request.rag_version == "v2":
                hourly_hours = self._hourly_hours_for_window(normalized_end, reference_time, self.settings.hourly_weather_max_hours)
            hourly_task = asyncio.to_thread(
                self._timed_hourly_weather,
                request.latitude,
                request.longitude,
                hourly_hours,
            )
            retrieval_task = asyncio.to_thread(self._timed_retrieval_for_request, request)
            weather_result, hourly_result, retrieval_result = await asyncio.gather(
                weather_task, hourly_task, retrieval_task, return_exceptions=True
            )
            if isinstance(weather_result, tuple):
                weather, weather_seconds = weather_result
                telemetry["weather_ms"] = round(weather_seconds * 1000, 1)
            elif isinstance(weather_result, Exception):
                weather = WeatherContextResponse(
                    status="missing",
                    coverage="none",
                    limitations=["WEATHER_UNAVAILABLE: Không thể đọc forecast MOS cho yêu cầu này."],
                    requested_start=normalized_start,
                    requested_end=normalized_end,
                    requested_timezone="Asia/Ho_Chi_Minh",
                )
                diagnostic_codes.append("WEATHER_UNAVAILABLE")
                telemetry["weather_error"] = type(weather_result).__name__
            if isinstance(hourly_result, tuple):
                hourly_weather, hourly_seconds = hourly_result
                telemetry["hourly_weather_ms"] = round(hourly_seconds * 1000, 1)
                telemetry["hourly_weather"] = {
                    "status": hourly_weather.status,
                    "cache_status": hourly_weather.cache_status,
                    "point_count": len(hourly_weather.points),
                    "missing_variables": hourly_weather.missing_variables,
                }
            if hourly_weather is not None:
                weather_resolution = build_weather_resolution(weather, hourly_weather)
                telemetry["weather_resolution"] = {
                    "status": weather_resolution.status,
                    "strategy": weather_resolution.strategy,
                    "segment_count": len(weather_resolution.segments),
                    "complete_overlap_blocks": sum(
                        item.status == "complete" for item in weather_resolution.overlap_comparisons
                    ),
                }
            if isinstance(retrieval_result, Exception):
                # Preserve the fail-closed V2 scope/review reason in the
                # durable trace; do not flatten a production-system mismatch
                # into an opaque generic retrieval failure.
                raise RagUnavailableError(str(retrieval_result)) from retrieval_result
            retrieved, retrieval_diagnostics, retrieval_seconds = retrieval_result
            if request.rag_version == "v2":
                retrieved = self._published_chunks(request, retrieved)
            telemetry["retrieval_ms"] = round(retrieval_seconds * 1000, 1)
            telemetry["retrieval"] = self._retrieval_log(retrieval_diagnostics, retrieved)
            selected_chunks: list[RetrievedChunk] = retrieved
            if request.rag_version == "v2":
                evidence_assessment = self._assess_v2_evidence(request.question, retrieved)
                telemetry["evidence_selection"] = evidence_assessment.trace()
                if not evidence_assessment.topic_relevant:
                    # Missing topic evidence must disable agronomic advice, not
                    # discard an independently available forecast.  The API
                    # can still answer with Weather-only context while making
                    # the knowledge gap explicit and never falling back to V1.
                    selected_chunks = []
                    diagnostic_codes.append("KNOWLEDGE_UNAVAILABLE")
                    telemetry["outcome_code"] = "KNOWLEDGE_UNAVAILABLE"
                else:
                    selected_chunks = list(evidence_assessment.relevant_chunks)
            weather_evidence = self._weather_evidence(weather)
            decision = self._decision_assessment(request, weather_evidence, selected_chunks)
            telemetry["decision"] = {
                "basis": decision.basis,
                "reference_comparisons": len(decision.reference_comparisons),
                "evidence_backed_risks": len(decision.evidence_backed_risks),
            }
            if evidence_assessment is not None and not evidence_assessment.evidence_sufficient:
                response = self._non_advisory_v2_response(
                    request=request,
                    conversation_id=conversation.conversation_id,
                    understanding=understanding,
                    weather=weather,
                    hourly_weather=hourly_weather,
                    weather_resolution=weather_resolution,
                    weather_evidence=weather_evidence,
                    decision=decision,
                    time_start=time_start,
                    time_end=time_end,
                    time_notes=time_notes,
                    chunks=selected_chunks,
                    topic_relevant=evidence_assessment.topic_relevant,
                )
                self.conversations.add_message(
                    conversation, "assistant", response.answer,
                    {
                        "status": response.status,
                        "decision_basis": decision.basis,
                        "source_ids": [source.source_id for source in response.sources],
                    },
                )
                knowledge_error = None if evidence_assessment.topic_relevant else (
                    "KNOWLEDGE_UNAVAILABLE: no approved V2 evidence is relevant to the requested topic."
                )
                response.trace_id = self._trace(
                    conversation.conversation_id, request, response, selected_chunks or retrieved,
                    knowledge_error, None, request_id, telemetry,
                )
                self.session.commit()
                self._log_event(
                    "request_completed", request_id=request_id, trace_id=response.trace_id, status=response.status,
                    total_ms=round((monotonic_time.perf_counter() - started) * 1000, 1), **telemetry,
                )
                return response
            # Construct the provider client only after independent Weather/RAG
            # work has completed, so a missing or transient Gemini credential
            # cannot hide evidence that is still useful for a safe fallback.
            llm = GeminiClient()
            llm_started = monotonic_time.perf_counter()
            context_started = monotonic_time.perf_counter()
            agronomic_context = None
            if request.rag_version == "v2" and request.crop:
                try:
                    agronomic_context = AgronomicDecisionEngine(self.session, self.settings.rag_v2_release_id).evaluate(
                        request, weather, hourly_weather
                    )
                except Exception as error:
                    telemetry["agronomic_error"] = type(error).__name__
            llm_context = self._build_context(
                request, understanding, weather, weather_evidence, selected_chunks, hourly_weather,
                evidence_assessment=evidence_assessment,
                weather_resolution=weather_resolution,
                agronomic_context=agronomic_context,
            )
            telemetry["context_builder_ms"] = round(
                (monotonic_time.perf_counter() - context_started) * 1000, 1
            )
            output = await self._call_llm(
                llm.answer(llm_context)
            )
            telemetry["llm_ms"] = round((monotonic_time.perf_counter() - llm_started) * 1000, 1)
            irrigation_question = self._is_irrigation_question(request.question)
            if irrigation_question:
                # A citation alone is not enough: a source that only applies
                # in a rainy season cannot be turned into advice for today
                # when the system has no seasonal-status evidence.
                actions, cited, cited_chunks = self._resolve_irrigation_actions(
                    output.conditional_actions if (not evidence_assessment or evidence_assessment.advice_allowed) else [],
                    selected_chunks, request.crop,
                )
            else:
                actions, cited, cited_chunks = self._resolve_actions(
                    output.conditional_actions if (not evidence_assessment or evidence_assessment.advice_allowed) else [],
                    selected_chunks, request.crop,
                )
            if actions and decision.basis == "weather_only":
                decision = decision.model_copy(
                    update={
                        "basis": "source_supported_action",
                        "summary": (
                            "Có hành động được nguồn đã xuất bản hỗ trợ trực tiếp cho đúng phạm vi tuổi hoặc giai đoạn. "
                            "Hành động không được mở rộng thành ngưỡng thời tiết hay lượng tưới ngoài nội dung nguồn."
                        ),
                    }
                )
                telemetry["decision"]["basis"] = decision.basis
            crop_implication, implication_chunks = self._resolve_crop_implication(
                output.crop_implication, selected_chunks, request.crop
            )
            if crop_implication is not None and decision.basis == "weather_only":
                decision = decision.model_copy(
                    update={
                        "basis": "general_reference",
                        "summary": (
                            "RAG V2 có thông tin tham khảo chung có nguồn cho cây đã chọn, nhưng chưa có quan hệ "
                            "hoặc ngưỡng phù hợp để kết luận mức rủi ro trong forecast này. Thông tin tham khảo "
                            "không phải ngưỡng riêng theo tuổi cây."
                        ),
                    }
                )
                telemetry["decision"]["basis"] = decision.basis
            implication_source_ids = crop_implication.source_ids if crop_implication else []
            for chunk in implication_chunks:
                if chunk.chunk_id not in {item.chunk_id for item in cited_chunks}:
                    cited_chunks.append(chunk)
            decision_source_ids = {
                source_id
                for item in [*decision.reference_comparisons, *decision.evidence_backed_risks]
                for source_id in item.source_ids
            }
            for chunk in selected_chunks:
                if chunk.source_id in decision_source_ids and chunk.chunk_id not in {item.chunk_id for item in cited_chunks}:
                    cited_chunks.append(chunk)
            telemetry["actions"] = {
                "before_validation": len(output.conditional_actions),
                "after_validation": len(actions),
                "discarded": max(0, len(output.conditional_actions) - len(actions)),
            }
            observe_actions(
                generated=len(output.conditional_actions),
                kept=len(actions),
                rejected=max(0, len(output.conditional_actions) - len(actions)),
            )
            sources = self._sources(cited_chunks)
            # Location, crop and crop age are sufficient to return a Weather
            # assessment. Unknown soil state may limit a precise irrigation
            # prescription, but is never a default clarification blocker.
            status = "answered" if irrigation_question else (
                "needs_clarification" if output.needs_clarification and not actions else "answered"
            )
            limitations = self._customer_limitations(
                [
                    *weather.limitations,
                    *(hourly_weather.limitations if hourly_weather else []),
                    *(weather_resolution.limitations if weather_resolution else []),
                    *(
                        self._irrigation_rag_limitations(actions, selected_chunks)
                        if irrigation_question
                        else output.limitations
                    ),
                ]
            )
            follow_up_question = (
                None if irrigation_question else output.follow_up_question
            )
            weather_narrative = self._weather_narrative(
                weather_evidence, request.question,
                location_label=request.location_label,
                period_label=self._friendly_period(understanding, time_start, time_end),
            )
            if crop_implication is None:
                crop_implication = self._crop_implication(request, actions)
            summary = decision.summary
            answer = self._legacy_answer(summary, actions, limitations, follow_up_question, weather_narrative)
            response = ChatResponse(
                conversation_id=conversation.conversation_id,
                crop=request.crop,
                knowledge_version=request.rag_version,
                knowledge_release_id=self.settings.rag_v2_release_id if request.rag_version == "v2" else None,
                status=status,
                outcome_code=diagnostic_codes[0] if diagnostic_codes else "ANSWERED",
                answer=answer,
                summary=summary,
                weather_narrative=weather_narrative,
                crop_implication=crop_implication,
                decision=decision,
                requested_period=self._requested_period(understanding, time_start, time_end, weather),
                weather_evidence=weather_evidence,
                weather_source=self._weather_source(weather),
                conditional_actions=actions,
                limitations=limitations,
                follow_up_question=follow_up_question,
                missing_information=[
                    *understanding.missing_information,
                    *understanding.conflicts,
                    *time_notes,
                    *([] if irrigation_question else output.missing_information),
                ],
                time_start=time_start,
                time_end=time_end,
                time_label=understanding.time_label,
                location=self._location_context(request, weather),
                weather=weather,
                hourly_weather=hourly_weather,
                weather_resolution=weather_resolution,
                agronomic_advisory=agronomic_context,
                sources=sources,
            )
            self.conversations.add_message(
                conversation, "assistant", response.answer,
                {"status": status, "source_ids": list(dict.fromkeys([*cited, *implication_source_ids]))},
            )
            response.trace_id = self._trace(
                conversation.conversation_id, request, response, selected_chunks, None, llm.model_used, request_id, telemetry
            )
            self.session.commit()
            self._log_event(
                "request_completed", request_id=request_id, trace_id=response.trace_id,
                total_ms=round((monotonic_time.perf_counter() - started) * 1000, 1), **telemetry,
            )
            return response
        except LLMUnavailableError as error:
            self._log_event("request_error", request_id=request_id, error_type=type(error).__name__, error=str(error)[:300])
            telemetry["outcome_code"] = error.code
            if request.rag_version == "v2":
                return self._persisted_llm_unavailable(
                    request, conversation, weather, hourly_weather, retrieved, str(error), error.code, request_id, telemetry
                )
            if understanding and self._is_irrigation_question(request.question):
                response = self._irrigation_fallback_response(
                    request,
                    conversation.conversation_id,
                    understanding,
                    weather,
                    time_start,
                    time_end,
                    retrieved,
                )
                self.conversations.add_message(conversation, "assistant", response.answer, {"status": response.status, "fallback": "weather_rag"})
                response.trace_id = self._trace(conversation.conversation_id, request, response, retrieved, str(error), None, request_id, telemetry)
                self.session.commit()
                self._log_event("request_completed", request_id=request_id, trace_id=response.trace_id, status=response.status,
                                total_ms=round((monotonic_time.perf_counter() - started) * 1000, 1), **telemetry)
                return response
            message = "Chưa thể soạn câu trả lời vào lúc này. Dữ liệu dự báo vẫn hiển thị bên dưới; vui lòng gửi lại câu hỏi sau ít phút."
            response = ChatResponse(
                conversation_id=conversation.conversation_id,
                crop=request.crop,
                status="unavailable",
                outcome_code=error.code,
                answer=message,
                missing_information=["Vui lòng gửi lại câu hỏi sau ít phút."],
                time_start=time_start,
                time_end=time_end,
                time_label=understanding.time_label if understanding else None,
                location=self._location_context(request, weather),
                weather=weather,
            )
            self.conversations.add_message(conversation, "assistant", message, {"status": "unavailable"})
            response.trace_id = self._trace(conversation.conversation_id, request, response, retrieved, str(error), None, request_id, telemetry)
            self.session.commit()
            self._log_event("request_completed", request_id=request_id, trace_id=response.trace_id, status=response.status,
                            total_ms=round((monotonic_time.perf_counter() - started) * 1000, 1), **telemetry)
            return response
        except (RagUnavailableError, OSError, ValueError) as error:
            self._log_event("request_error", request_id=request_id, error_type=type(error).__name__, error=str(error)[:300])
            if request.rag_version == "v2":
                telemetry["outcome_code"] = "KNOWLEDGE_UNAVAILABLE"
                return self._persisted_v2_unavailable(
                    request, conversation, weather, retrieved, str(error), request_id, telemetry,
                    hourly_weather=hourly_weather, time_start=time_start, time_end=time_end,
                )
            if isinstance(error, RagUnavailableError) and understanding and self._is_irrigation_question(request.question):
                degraded_weather = weather.model_copy(
                    update={
                        "limitations": [
                            *weather.limitations,
                            "Kho tài liệu hiện chưa truy xuất được; hệ thống không tạo kỹ thuật tưới không có nguồn.",
                        ]
                    }
                )
                response = self._irrigation_fallback_response(
                    request,
                    conversation.conversation_id,
                    understanding,
                    degraded_weather,
                    time_start,
                    time_end,
                    [],
                )
                self.conversations.add_message(conversation, "assistant", response.answer, {"status": response.status, "fallback": "weather_without_rag"})
                response.trace_id = self._trace(conversation.conversation_id, request, response, [], str(error), None, request_id, telemetry)
                self.session.commit()
                self._log_event("request_completed", request_id=request_id, trace_id=response.trace_id, status=response.status,
                                total_ms=round((monotonic_time.perf_counter() - started) * 1000, 1), **telemetry)
                return response
            message = "Chưa thể soạn câu trả lời vào lúc này. Dữ liệu dự báo vẫn hiển thị bên dưới; vui lòng gửi lại câu hỏi sau ít phút."
            response = ChatResponse(
                conversation_id=conversation.conversation_id,
                crop=request.crop,
                status="unavailable",
                answer=message,
                missing_information=["Vui lòng gửi lại câu hỏi sau ít phút."],
                time_start=time_start,
                time_end=time_end,
                time_label=understanding.time_label if understanding else None,
                location=self._location_context(request, weather),
                weather=weather,
            )
            self.conversations.add_message(conversation, "assistant", message, {"status": "unavailable"})
            response.trace_id = self._trace(conversation.conversation_id, request, response, retrieved, str(error), None, request_id, telemetry)
            self.session.commit()
            self._log_event("request_completed", request_id=request_id, trace_id=response.trace_id, status=response.status,
                            total_ms=round((monotonic_time.perf_counter() - started) * 1000, 1), **telemetry)
            return response

    async def _call_llm(self, awaitable):
        """Return promptly when a provider call ignores its own HTTP timeout.

        The official async SDK lets ``wait_for`` cancel an active network
        await.  The SDK also receives the same per-call timeout in
        ``GeminiClient._structured``; this guard is the final safety net.
        """
        started = monotonic_time.perf_counter()
        try:
            return await asyncio.wait_for(
                awaitable,
                timeout=self.settings.gemini_timeout_seconds + 2,
            )
        except TimeoutError as error:
            raise LLMUnavailableError(
                "Gemini request exceeded the configured response deadline.", code="LLM_TIMEOUT"
            ) from error
        finally:
            observe_stage("llm", monotonic_time.perf_counter() - started)

    @staticmethod
    def _required_missing(request: ChatRequest) -> list[str]:
        values = {
            "cây trồng": request.crop,
            "tuổi cây": request.crop_age_days,
            "vĩ độ": request.latitude,
            "kinh độ": request.longitude,
        }
        return [f"Cần cung cấp {label}." for label, value in values.items() if value is None]

    @staticmethod
    def _weather_context(latitude: float, longitude: float, start: datetime, end: datetime) -> WeatherContextResponse:
        # SQLAlchemy sessions are not shared between the two parallel retrieval tasks.
        with SessionLocal() as session:
            return WeatherContextService(WeatherRepository(session)).get_context(latitude, longitude, start, end)

    @classmethod
    def _timed_weather(
        cls, latitude: float, longitude: float, start: datetime, end: datetime
    ) -> tuple[WeatherContextResponse, float]:
        started = monotonic_time.perf_counter()
        context = cls._weather_context(latitude, longitude, start, end)
        elapsed = monotonic_time.perf_counter() - started
        observe_stage("weather", elapsed)
        observe_weather(context.status, context.coverage)
        return context, elapsed

    @staticmethod
    def _timed_hourly_weather(
        latitude: float,
        longitude: float,
        hours: int | None,
    ) -> tuple[HourlyWeatherContextResponse, float]:
        """Fetch external hourly context independently from the persisted MOS task."""
        if hours is None:
            return (
                HourlyWeatherContextResponse(
                    status="missing",
                    requested_latitude=latitude,
                    requested_longitude=longitude,
                    hours_requested=0,
                    cache_status="miss",
                    limitations=[
                        "Khoảng thời gian được chọn nằm ngoài tối đa forecast giờ của nhà cung cấp; không dùng forecast giờ của khoảng khác thay thế."
                    ],
                ),
                0.0,
            )
        started = monotonic_time.perf_counter()
        context = HourlyWeatherService().get_forecast(latitude, longitude, hours)
        elapsed = monotonic_time.perf_counter() - started
        observe_stage("hourly_weather", elapsed)
        return context, elapsed

    @staticmethod
    def _timed_retrieval(question: str, crop: str | None) -> tuple[list[RetrievedChunk], RetrievalDiagnostics, float]:
        started = monotonic_time.perf_counter()
        chunks, diagnostics = KnowledgeRetriever().search_with_diagnostics(question, crop)
        elapsed = monotonic_time.perf_counter() - started
        observe_stage("retrieval", elapsed)
        observe_retrieval(
            candidates=diagnostics.candidates_returned,
            selected=len(chunks),
            empty_reason="no_crop_or_score_eligible_chunk",
        )
        return chunks, diagnostics, elapsed

    @staticmethod
    def _timed_retrieval_for_request(request: ChatRequest) -> tuple[list[RetrievedChunk], RetrievalDiagnostics, float]:
        if request.rag_version != "v2":
            return ChatService._timed_retrieval(request.question, request.crop)
        started = monotonic_time.perf_counter()
        try:
            v2_chunks = V2KnowledgeRetriever().search(
                request.question,
                crop_id=request.crop,
                production_system=request.production_system,
                age_basis=request.age_basis,
                age_days=request.crop_age_days,
            )
        except AgroRagV2Unavailable as error:
            raise RagUnavailableError(str(error)) from error
        chunks = [
            RetrievedChunk(
                source_id=item.source_id,
                document_id=item.source_version_id,
                chunk_id=item.chunk_id,
                text=item.text,
                title=item.title,
                source_org=item.source_org,
                source_url=item.source_url,
                published_date=None,
                page_or_section=json.dumps(item.locator, ensure_ascii=False, sort_keys=True),
                crop_tags=[item.crop_id],
                score=item.score,
                retrieval_scope=f"v2:{item.fact_scope.lower()}",
            )
            for item in v2_chunks
        ]
        elapsed = monotonic_time.perf_counter() - started
        diagnostics = RetrievalDiagnostics(
            query=request.question,
            crop=request.crop,
            scopes=("v2",),
            candidate_limit=len(chunks),
            top_k=len(chunks),
            candidates_returned=len(chunks),
            substantive_candidates=len(chunks),
            crop_eligible_candidates=len(chunks),
            score_eligible_candidates=len(chunks),
        )
        observe_stage("retrieval", elapsed)
        observe_retrieval(candidates=len(chunks), selected=len(chunks), empty_reason="v2_filtered")
        return chunks, diagnostics, elapsed

    @staticmethod
    def _retrieval_log(diagnostics: RetrievalDiagnostics, chunks: list[RetrievedChunk]) -> dict[str, object]:
        return {
            "query": diagnostics.query,
            "crop": diagnostics.crop,
            "scopes": list(diagnostics.scopes),
            "candidate_limit": diagnostics.candidate_limit,
            "top_k": diagnostics.top_k,
            "candidates_returned": diagnostics.candidates_returned,
            "substantive_candidates": diagnostics.substantive_candidates,
            "crop_eligible_candidates": diagnostics.crop_eligible_candidates,
            "score_eligible_candidates": diagnostics.score_eligible_candidates,
            "selected": [
                {
                    "document_id": item.document_id,
                    "chunk_id": item.chunk_id,
                    "source_id": item.source_id,
                    "scope": item.retrieval_scope,
                    "score": round(item.score, 6),
                }
                for item in chunks
            ],
        }

    @staticmethod
    def _log_event(event: str, **fields: object) -> None:
        """Emit structured operator diagnostics without prompts, chunks, or secrets."""
        logger.info("chat_event=%s", json.dumps({"event": event, **fields}, ensure_ascii=False, default=str))

    def _clarification_without_persistence(self, request: ChatRequest, missing: list[str]) -> ChatResponse:
        crop_missing=not request.crop and any('cây đang hỏi' in item for item in missing)
        follow_up=(('Bạn đang trồng cải xanh, cải cúc hay loại rau nào khác?'
            if re.search(r'\bcải\b',request.question,re.I) else 'Bạn đang trồng loại rau nào?') if crop_missing else None)
        age=(f'Bạn cho biết cây {request.crop_age_days} ngày tuổi. ' if request.crop_age_days is not None else '')
        return ChatResponse(
            conversation_id=request.conversation_id or "",
            crop=request.crop,
            status="needs_clarification",
            answer=age+follow_up if crop_missing else "Cần làm rõ thông tin đầu vào trước khi tư vấn để không suy diễn vị trí hoặc cây trồng.",
            follow_up_question=follow_up,
            missing_information=missing,
            weather=WeatherContextResponse(status="missing", limitations=[
                "Chưa truy xuất dự báo trong bước làm rõ cây trồng." if crop_missing else "Chưa truy xuất dự báo trong bước làm rõ thông tin đầu vào."]),
        )

    def _v2_unavailable_without_persistence(self, request: ChatRequest, message: str) -> ChatResponse:
        return ChatResponse(
            conversation_id=request.conversation_id or "",
            crop=request.crop,
            knowledge_version="v2",
            knowledge_release_id=self.settings.rag_v2_release_id,
            status="unavailable",
            outcome_code="KNOWLEDGE_UNAVAILABLE",
            answer=message,
            limitations=[message],
            missing_information=["No V1 fallback is used for a V2 request."],
            weather=WeatherContextResponse(status="missing", limitations=["Weather was not queried because V2 knowledge is unavailable."]),
        )

    def _persisted_v2_unavailable(
        self,
        request: ChatRequest,
        conversation: object,
        weather: WeatherContextResponse,
        retrieved: list[RetrievedChunk],
        error: str,
        request_id: str,
        telemetry: dict[str, object],
        *, hourly_weather: HourlyWeatherContextResponse | None = None,
        time_start: datetime | None = None, time_end: datetime | None = None,
    ) -> ChatResponse:
        message = "KNOWLEDGE_UNAVAILABLE: Agro-RAG V2 cannot provide approved evidence for this request. No V1 fallback was used."
        response = ChatResponse(
            conversation_id=str(getattr(conversation, "conversation_id")),
            crop=request.crop,
            knowledge_version="v2",
            knowledge_release_id=self.settings.rag_v2_release_id,
            status="unavailable",
            outcome_code="KNOWLEDGE_UNAVAILABLE",
            answer=message,
            limitations=[message],
            missing_information=[error[:300]],
            weather=weather,
            hourly_weather=hourly_weather,
            weather_resolution=build_weather_resolution(weather, hourly_weather) if hourly_weather else None,
            time_start=time_start, time_end=time_end,
        )
        self.conversations.add_message(conversation, "assistant", response.answer, {"status": response.status, "rag_version": "v2"})
        response.trace_id = self._trace(response.conversation_id, request, response, retrieved, error, None, request_id, telemetry)
        self.session.commit()
        return response

    def _persisted_llm_unavailable(
        self,
        request: ChatRequest,
        conversation: object,
        weather: WeatherContextResponse,
        hourly_weather: HourlyWeatherContextResponse | None,
        retrieved: list[RetrievedChunk],
        error: str,
        outcome_code: str,
        request_id: str,
        telemetry: dict[str, object],
    ) -> ChatResponse:
        """Persist a provider failure without pretending V2 evidence is absent."""
        message = (
            "Câu trả lời chưa sẵn sàng trong thời gian chờ. Bạn có thể thử lại; bản dự báo và thông tin vườn vẫn được giữ."
            if outcome_code == "LLM_TIMEOUT"
            else "Phần trả lời đang tạm gián đoạn. Bạn có thể xem thời tiết của vườn và gửi lại câu hỏi sau."
        )
        response = ChatResponse(
            conversation_id=str(getattr(conversation, "conversation_id")),
            crop=request.crop,
            knowledge_version="v2",
            knowledge_release_id=self.settings.rag_v2_release_id,
            status="unavailable",
            outcome_code=outcome_code,  # validated from LLMUnavailableError
            answer=message,
            limitations=[message],
            missing_information=[error[:300]],
            weather=weather,
            hourly_weather=hourly_weather,
        )
        self.conversations.add_message(
            conversation, "assistant", response.answer,
            {"status": response.status, "rag_version": "v2", "outcome_code": outcome_code},
        )
        response.trace_id = self._trace(
            response.conversation_id, request, response, retrieved, error, None, request_id, telemetry
        )
        self.session.commit()
        return response

    @staticmethod
    def _hourly_hours_for_window(
        end: datetime,
        reference_time: datetime,
        maximum_hours: int,
    ) -> int | None:
        """Request only the hourly horizon that can contain the selected end.

        Open-Meteo forecast starts at the present rather than at an arbitrary
        historical/future timestamp.  Returning an explicit missing context is
        safer than leaking a current 72-hour summary into a selected 15-day
        MOS interval that it cannot describe.
        """
        reference_utc=reference_time.astimezone(timezone.utc)
        seconds = (end.astimezone(timezone.utc) - reference_utc).total_seconds()
        if seconds <= 0:
            return None
        # forecast_hours counts points starting at the current rounded-down
        # provider hour. Include the point at the requested end, not just the
        # number of intervening hours (otherwise 01:00 stops at 00:00).
        provider_start=reference_utc.replace(minute=0,second=0,microsecond=0)
        required_hours=max(1,math.ceil((end.astimezone(timezone.utc)-provider_start).total_seconds()/3600)+1)
        return required_hours if required_hours <= maximum_hours else None

    @staticmethod
    def _apply_dashboard_window(
        request: ChatRequest,
        understanding: RequestUnderstanding,
        reference_time: datetime,
    ) -> RequestUnderstanding | None:
        if request.dashboard_window is None:
            return None
        # Written dates take precedence over the dashboard's ambient window.
        from app.services.chat.context import question_has_explicit_time
        if question_has_explicit_time(request.question, selected_window=True):
            return None
        start = request.dashboard_window.start.astimezone(timezone.utc)
        end = request.dashboard_window.end.astimezone(timezone.utc)
        return understanding.model_copy(update={
            "time_start": start,
            "time_end": end,
            "time_label": request.dashboard_window.label or "Khoảng thời gian đang xem",
            "period_is_past": end <= reference_time.astimezone(timezone.utc),
        })

    @staticmethod
    def _normalize_period(
        understanding: RequestUnderstanding,
        *,
        reference_time: datetime,
        default_weather_days: int,
    ) -> tuple[datetime, datetime, list[str]]:
        if understanding.time_start and understanding.time_end:
            return (
                understanding.time_start.astimezone(timezone.utc),
                understanding.time_end.astimezone(timezone.utc),
                [],
            )

        today = reference_time.astimezone(LOCAL_TZ).date()
        start_day = understanding.start_date or today
        end_day = understanding.end_date or (start_day + timedelta(days=default_weather_days - 1))
        notes: list[str] = []
        if end_day < start_day:
            start_day, end_day = end_day, start_day
            notes.append("Đã đảo lại khoảng thời gian do câu hỏi nêu ngày kết thúc trước ngày bắt đầu.")
        if (end_day - start_day).days >= 15:
            end_day = start_day + timedelta(days=14)
            notes.append("Khoảng thời gian đã được giới hạn tối đa 15 ngày.")
        start = datetime.combine(start_day, time.min, LOCAL_TZ).astimezone(timezone.utc)
        # Forecast accumulations use half-open intervals. A day ends at the
        # following midnight, not one microsecond before its final hourly end.
        end = datetime.combine(end_day + timedelta(days=1), time.min, LOCAL_TZ).astimezone(timezone.utc)
        return start, end, notes

    @staticmethod
    def _location_context(request: ChatRequest, weather: WeatherContextResponse) -> LocationContext | None:
        if request.latitude is None or request.longitude is None:
            return None
        return LocationContext(
            label=request.location_label,
            latitude=request.latitude,
            longitude=request.longitude,
            grid_latitude=weather.grid_latitude,
            grid_longitude=weather.grid_longitude,
            distance_km=weather.distance_km,
        )

    def _past_period_response(
        self,
        request: ChatRequest,
        conversation_id: str,
        understanding: RequestUnderstanding,
        time_start: datetime,
        time_end: datetime,
    ) -> ChatResponse:
        label = understanding.time_label or "Khoảng thời gian đã chọn"
        weather = WeatherContextResponse(
            status="missing",
            coverage="none",
            limitations=["Khoảng thời gian được hỏi đã qua; forecast không được dùng như quan sát lịch sử."],
            requested_start=time_start,
            requested_end=time_end,
            requested_timezone="Asia/Ho_Chi_Minh",
        )
        return ChatResponse(
            conversation_id=conversation_id,
            crop=request.crop,
            status="needs_clarification",
            answer=f"{label} đã qua. Bạn muốn hỏi chiều mai hay một thời điểm khác?",
            missing_information=["Hãy chọn một khoảng thời gian chưa qua để xem forecast."],
            time_start=time_start,
            time_end=time_end,
            time_label=understanding.time_label,
            location=self._location_context(request, weather),
            weather=weather,
        )

    @staticmethod
    def _comparison_text(value: str) -> str:
        folded = "".join(
            char for char in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(char)
        ).replace("đ", "d")
        return " ".join(folded.split())

    @classmethod
    def _is_irrigation_question(cls, question: str) -> bool:
        from app.services.agronomy.canonical_reference import topics
        return 'WATER' in topics(question)

    @classmethod
    def _decision_question_text(cls, question: str) -> str:
        """Remove explicit prohibition clauses before classifying intent.

        Farmers often add a safety instruction such as ``không tự ước lượng
        lượng nước``.  Its noun phrase is a prohibited claim, not the decision
        being requested.  Keeping the interrogative clauses while dropping
        only unmistakable guard clauses prevents that wording from hijacking
        topic selection.
        """
        clauses = re.split(r"[.!?;\n]+", cls._comparison_text(question))
        guard_prefixes = (
            "khong tu ",
            "khong duoc ",
            "dung tu ",
            "dung gia dinh ",
            "khong gia dinh ",
            "chi dung nguong ",
            "chi dua tren ",
        )
        decision_clauses = [
            clause.strip()
            for clause in clauses
            if clause.strip() and not clause.strip().startswith(guard_prefixes)
        ]
        return " ".join(decision_clauses) or cls._comparison_text(question)

    @classmethod
    def _assess_v2_evidence(cls, question: str, chunks: list[RetrievedChunk]) -> V2EvidenceAssessment:
        """Classify retrieved V2 facts before they reach advice generation.

        This is intentionally a transparent keyword/contract gate, not a new
        learned relevance score.  It prevents a rain-cover statement from
        masquerading as fertilizer or irrigation-volume evidence while keeping
        genuinely matching general facts available as labelled reference
        context.
        """
        text = cls._decision_question_text(question)
        topic_markers = {
            "fertilizer": ("bon phan", "phan bon", "phan huu co", "fertiliz", "dinh duong", "bon", "phan"),
            "irrigation_amount": ("bao nhieu lit", "lit nuoc", "luong nuoc", "m3", "mm nuoc"),
            "irrigation": ("tuoi", "nuoc tuoi", "irrigation", "water"),
            "rain_drainage": ("mua", "ngap", "ung", "thoat nuoc", "rain", "waterlog", "drainage"),
            "temperature": ("nhiet do", "nong", "lanh", "heat", "temperature"),
            "humidity": ("do am", "vpd", "humidity", "am khong khi"),
            "wind": ("gio", "wind", "gust"),
            "light": ("anh sang", "buc xa", "light", "radiation"),
            "stage": ("giai doan", "la that", "cay", "tia", "4-5 la", "2-3 la"),
        }
        requested_topics = tuple(
            name for name, markers in topic_markers.items() if any(marker in text for marker in markers)
        )
        # No recognized topic is not sufficient for an advisory conclusion;
        # preserve retrieved context only for a reviewer/LLM to abstain safely.
        requested_topics = requested_topics or ("unclassified",)
        # Some wording contains a weather condition ("because it will rain")
        # but asks for a different decision.  The decision topic must match in
        # these cases; rain text cannot stand in for fertilizer, dose or stage
        # evidence.
        primary_topics = tuple(
            topic for topic in requested_topics if topic in {"fertilizer", "irrigation_amount", "stage"}
        )
        matching_topics = primary_topics or requested_topics
        relevant: list[RetrievedChunk] = []
        for chunk in chunks:
            source_text = cls._comparison_text(f"{chunk.title} {chunk.text}")
            if "unclassified" in matching_topics or any(
                any(marker in source_text for marker in topic_markers[topic])
                for topic in matching_topics if topic in topic_markers
            ):
                relevant.append(chunk)
        fact_retrieved = bool(chunks)
        topic_relevant = bool(relevant)
        specific = [item for item in relevant if item.retrieval_scope in {"v2:age_specific", "v2:stage_specific"}]
        source_action_words = ("nen ", "can ", "phai ", "tuoi", "bon", "che", "tia", "cay", "thoat nuoc")
        specific_has_action = any(
            any(marker in cls._comparison_text(item.text) for marker in source_action_words)
            for item in specific
        )
        # General facts may be displayed as explicitly-labelled reference
        # information, but they never establish an age-specific conclusion or
        # a farm action for a request that supplies plant age.
        evidence_sufficient = topic_relevant and bool(specific)
        advice_allowed = bool(evidence_sufficient and specific_has_action)
        reasons: list[str] = ["FACT_RETRIEVED" if fact_retrieved else "NO_FACT_RETRIEVED"]
        if not topic_relevant:
            reasons.append("NO_TOPIC_RELEVANT_EVIDENCE")
        elif not specific:
            reasons.append("GENERAL_REFERENCE_ONLY")
        elif evidence_sufficient:
            reasons.append("EVIDENCE_SUFFICIENT")
        if advice_allowed:
            reasons.append("ADVICE_ALLOWED")
        else:
            reasons.append("ADVICE_BLOCKED")
        return V2EvidenceAssessment(
            requested_topics=requested_topics,
            fact_retrieved=fact_retrieved,
            topic_relevant=topic_relevant,
            evidence_sufficient=evidence_sufficient,
            advice_allowed=advice_allowed,
            reason_codes=tuple(reasons),
            relevant_chunks=tuple(relevant),
        )

    def _published_fact_scopes(
        self,
        request: ChatRequest,
        chunks: list[RetrievedChunk],
    ) -> list[FactScope]:
        """Load structured payloads for exactly the published retrieved facts."""
        fact_ids = {
            str(fact_id)
            for chunk in chunks
            for fact_id in (getattr(chunk, "fact_ids", ()) or (chunk.chunk_id,))
            if fact_id
        }
        if not fact_ids or not request.crop or not request.production_system:
            return []
        curated = active_curated_release(self.settings)
        if curated is not None:
            fact_ids.intersection_update(curated["fact_ids"])
            if not fact_ids:
                return []
        rows = self.session.scalars(
            select(AgroFact)
            .where(AgroFact.fact_id.in_(fact_ids))
            .where(AgroFact.review_status == "PUBLISHED")
            .where(AgroFact.release_id == self.settings.rag_v2_release_id)
            .where(AgroFact.crop_id == request.crop)
            .where(AgroFact.production_system == request.production_system)
        ).all()
        return [
            FactScope(
                fact_id=row.fact_id,
                evidence_id=row.evidence_id,
                crop_id=row.crop_id,
                production_system=row.production_system,
                release_id=row.release_id,
                age_basis=row.age_basis,
                age_min_days=row.age_min_days,
                age_max_days=row.age_max_days,
                review_status=row.review_status,
                payload=dict(row.fact_payload or {}),
            )
            for row in rows
        ]

    @classmethod
    def _decision_weather_values(
        cls,
        question: str,
        evidence: list[WeatherEvidence],
    ) -> list[dict[str, object]]:
        """Select auditable forecast values without inventing temporal data."""
        available = [
            item for item in evidence
            if item.availability == "available" and isinstance(item.value, (int, float))
        ]
        text = cls._decision_question_text(question)
        values: list[dict[str, object]] = []
        for kind in ("temperature", "humidity", "wind"):
            candidates = [item for item in available if item.kind == kind]
            if not candidates:
                continue
            if kind == "temperature" and any(word in text for word in ("lanh", "ret", "thap")):
                selected = min(candidates, key=lambda item: float(item.value or 0))
            elif kind == "humidity" and any(word in text for word in ("kho", "thap")):
                selected = min(candidates, key=lambda item: float(item.value or 0))
            else:
                selected = max(candidates, key=lambda item: float(item.value or 0))
            values.append({"kind": kind, "value": float(selected.value), "unit": selected.unit})
        # Accumulated fields stay as source intervals.  A maximum complete
        # interval may match an explicitly reviewed interval rule; intervals
        # are never summed into a different threshold or interpolated.
        precipitation = [
            item for item in available
            if item.kind == "precipitation" and item.coverage == "full_interval"
        ]
        if precipitation:
            selected = max(precipitation, key=lambda item: float(item.value or 0))
            values.append({"kind": "precipitation", "value": float(selected.value), "unit": selected.unit})
        return values

    def _decision_assessment(
        self,
        request: ChatRequest,
        evidence: list[WeatherEvidence],
        chunks: list[RetrievedChunk],
    ) -> DecisionAssessment:
        facts = self._published_fact_scopes(request, chunks) if request.rag_version == "v2" else []
        weather_values = self._decision_weather_values(request.question, evidence)
        source_by_fact: dict[str, list[str]] = {}
        for chunk in chunks:
            for fact_id in (getattr(chunk, "fact_ids", ()) or (chunk.chunk_id,)):
                source_by_fact.setdefault(str(fact_id), []).append(chunk.source_id)

        comparisons = reference_comparisons(facts, weather_values)
        risk_facts = [
            fact for fact in facts
            if str(fact.payload.get("fact_scope") or "").upper() in {"AGE_SPECIFIC", "STAGE_SPECIFIC"}
        ]
        risks = evidence_backed_risks(risk_facts, weather_values)
        comparison_results = [
            ReferenceComparisonResult(
                fact_id=item.fact_id,
                evidence_id=item.evidence_id,
                weather_kind=item.weather_kind,
                observed_value=item.observed_value,
                reference_min=item.reference_min,
                reference_max=item.reference_max,
                unit=item.unit,
                relation=item.relation,
                source_ids=list(dict.fromkeys(source_by_fact.get(item.fact_id, []))),
            )
            for item in comparisons
        ]
        risk_results = [
            EvidenceBackedRiskResult(
                fact_id=item.fact_id,
                evidence_id=item.evidence_id,
                weather_kind=item.weather_kind,
                observed_value=item.observed_value,
                operator=item.operator,
                comparison_value=item.comparison_value,
                source_ids=list(dict.fromkeys(source_by_fact.get(item.fact_id, []))),
            )
            for item in risks
        ]
        if risk_results:
            basis = "evidence_backed_risk"
            summary = (
                "Forecast khớp một điều kiện rủi ro đã được xuất bản cho đúng phạm vi cây. "
                "Mức độ và hành động chỉ được nêu khi câu trả lời có trích dẫn tương ứng."
            )
        elif comparison_results:
            basis = "reference_comparison"
            first = comparison_results[0]
            relation = {
                "below_reference": "thấp hơn",
                "within_reference": "nằm trong",
                "above_reference": "cao hơn",
            }[first.relation]
            label = {
                "temperature": "Nhiệt độ forecast được chọn",
                "humidity": "Độ ẩm không khí forecast được chọn",
                "wind": "Gió forecast được chọn",
            }.get(first.weather_kind, "Giá trị forecast được chọn")
            summary = (
                f"{label} {self._number(first.observed_value)} {first.unit} {relation} khoảng tham khảo chung "
                f"{self._number(first.reference_min)}–{self._number(first.reference_max)} {first.unit}. "
                "Đây không phải ngưỡng stress riêng theo tuổi; chưa đủ cơ sở để tự phân mức rủi ro."
            )
        elif chunks and all(getattr(chunk, "retrieval_scope", "") == "v2:crop_general" for chunk in chunks):
            basis = "general_reference"
            summary = (
                "RAG V2 có thông tin tham khảo chung có nguồn cho cây đã chọn, nhưng chưa có quan hệ hoặc ngưỡng "
                "phù hợp để kết luận mức rủi ro trong forecast này. Thông tin tham khảo không phải ngưỡng riêng "
                "theo tuổi cây."
            )
        elif weather_values:
            basis = "weather_only"
            if self._is_irrigation_question(request.question):
                summary = (
                    "Forecast cung cấp bối cảnh mưa cho khung được hỏi; chưa có quy tắc tưới V2 "
                    "đã xuất bản cho đúng cây và giai đoạn để xác định nhu cầu hoặc lượng nước tưới."
                )
            else:
                summary = (
                    "Forecast có dữ liệu cho khoảng được hỏi, nhưng chưa có bằng chứng RAG V2 phù hợp để biến dữ liệu đó "
                    "thành kết luận nông học. Phần dưới chỉ mô tả thời tiết, không phải ngưỡng rủi ro cây trồng."
                )
        else:
            basis = "knowledge_unavailable"
            summary = "Chưa có đủ dữ liệu Weather và bằng chứng RAG V2 phù hợp để đưa ra kết luận."
        return DecisionAssessment(
            basis=basis,
            summary=summary,
            reference_comparisons=comparison_results,
            evidence_backed_risks=risk_results,
        )

    @classmethod
    def _has_rainy_season_guidance(cls, chunks: list[RetrievedChunk]) -> bool:
        """Whether retrieval contains advice that is explicitly seasonal.

        A sentence beginning with ``trong mùa mưa`` is useful knowledge, but
        it does not establish that the selected place is currently in that
        climatic season. Daily precipitation forecast and a rainy season are
        deliberately kept as separate facts.
        """
        return any("mua mua" in cls._comparison_text(chunk.text) for chunk in chunks)

    @classmethod
    def _irrigation_rag_limitations(
        cls,
        actions: list[ConditionalAction],
        retrieved: list[RetrievedChunk],
    ) -> list[str]:
        limitations: list[str] = []
        if cls._has_rainy_season_guidance(retrieved):
            limitations.append(
                "Tài liệu hiện có nêu thay đổi tưới trong mùa mưa; chưa có xác nhận điều kiện mùa đó áp dụng tại khu vườn trong khoảng đang xét."
            )
        if not actions:
            limitations.append(
                "Chưa có hướng dẫn chăm sóc từ tài liệu hiện có áp dụng trực tiếp để quyết định tưới, giảm hoặc hoãn tưới trong khoảng forecast này."
            )
        return limitations

    def _irrigation_summary(
        self,
        request: ChatRequest,
        understanding: RequestUnderstanding,
        evidence: list[WeatherEvidence],
        *,
        has_supported_action: bool,
    ) -> str:
        location = request.location_label or "vị trí đã chọn"
        period = understanding.time_label or "khoảng thời gian đã hỏi"
        selected = [item for item in evidence if item.availability == "available" and item.kind in {"temperature", "humidity", "wind"}]
        facts = []
        for item in selected[:3]:
            time_text = f" lúc {item.valid_time.astimezone(LOCAL_TZ):%H:%M}" if item.valid_time else ""
            facts.append(f"{item.label.lower()} {item.display_value}{time_text}")
        if has_supported_action:
            recommendation = "Khuyến nghị chính: hãy chọn hướng xử lý phù hợp với tình trạng vườn trong các mục bên dưới."
        else:
            recommendation = (
                "Khuyến nghị chính: chưa có cơ sở chăm sóc phù hợp để khuyên tưới, giảm hoặc hoãn tưới riêng cho khoảng này."
            )
        if facts:
            forecast_text = "; ".join(facts)
            return (
                f"{recommendation} {period} tại {location}, mô hình đã hiệu chỉnh dự báo {forecast_text}. "
                "Các chỉ số khí quyển này không cho biết trực tiếp độ ẩm đất."
            )
        return (
            f"{recommendation} {period} tại {location}, không có chỉ số forecast phù hợp để mô tả điều kiện khí tượng."
        )

    @staticmethod
    def _friendly_location(label: str | None) -> str:
        """Use the normalized place label without repeatedly showing its full address."""
        return (label or "vị trí bạn đã chọn").split(",", 1)[0].strip() or "vị trí bạn đã chọn"

    @staticmethod
    def _friendly_period(
        understanding: RequestUnderstanding, time_start: datetime | None, time_end: datetime | None
    ) -> str:
        if understanding.time_label:
            return understanding.time_label
        if not time_start or not time_end:
            return "khoảng thời gian bạn hỏi"
        start = time_start.astimezone(LOCAL_TZ)
        end = time_end.astimezone(LOCAL_TZ)
        if start.date() == end.date():
            return f"ngày {start:%d/%m/%Y}"
        return f"từ {start:%d/%m/%Y} đến {end:%d/%m/%Y}"

    @staticmethod
    def _at_local_time(evidence: WeatherEvidence) -> str:
        return f" lúc {evidence.valid_time.astimezone(LOCAL_TZ):%H:%M}" if evidence.valid_time else ""

    @staticmethod
    def _preferred_daytime_point(items: list[WeatherEvidence]) -> WeatherEvidence | None:
        """Prefer a daytime forecast point without pretending night data is absent."""
        timed = [item for item in items if item.valid_time]
        daytime = [item for item in timed if 6 <= item.valid_time.astimezone(LOCAL_TZ).hour < 18]
        candidates = daytime or timed
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda item: abs((item.valid_time.astimezone(LOCAL_TZ).hour * 60 + item.valid_time.minute) - 12 * 60),
        )

    @staticmethod
    def _is_radiation_question(question: str | None) -> bool:
        comparison = ChatService._comparison_text(question or "")
        return any(term in comparison for term in ("buc xa", "anh sang", "nang"))

    @classmethod
    def _weather_narrative(
        cls,
        evidence: list[WeatherEvidence],
        question: str | None = None,
        *,
        location_label: str | None = None,
        period_label: str | None = None,
    ) -> str:
        """Turn server-validated facts into a compact customer-facing forecast story.

        It describes only supplied points/intervals.  In particular, it does
        not label heat, sunshine, rainfall intensity, or soil moisture.
        """
        available = [item for item in evidence if item.availability == "available" and item.display_value]
        temperature = sorted((item for item in available if item.kind == "temperature"), key=lambda item: item.valid_time or datetime.min.replace(tzinfo=timezone.utc))
        sentences: list[str] = []
        humidity_by_time = {item.valid_time: item for item in available if item.kind == "humidity" and item.valid_time}
        wind_by_time = {item.valid_time: item for item in available if item.kind == "wind" and item.valid_time}
        day_parts = (("buổi sáng", 6, 12), ("buổi chiều", 12, 18), ("buổi tối", 18, 24))
        stage_text: list[str] = []
        for name, start_hour, end_hour in day_parts:
            item = next((value for value in temperature if value.valid_time and start_hour <= value.valid_time.astimezone(LOCAL_TZ).hour < end_hour), None)
            if not item:
                continue
            facts = [f"nhiệt độ {item.display_value}"]
            if humidity := humidity_by_time.get(item.valid_time):
                facts.append(f"độ ẩm không khí {humidity.display_value}")
            if name == "buổi chiều" and (wind := wind_by_time.get(item.valid_time)):
                facts.append(f"gió {wind.display_value}")
            stage_text.append(f"{name} {'; '.join(facts)}")
        if stage_text:
            sentences.append("; ".join(stage_text) + ".")
            if len(stage_text) >= 2 and any(text.startswith("buổi tối") for text in stage_text):
                sentences.append("Các mốc forecast cho thấy điều kiện không khí thay đổi từ sáng sang chiều rồi tiếp tục thay đổi ở mốc tối.")
        elif temperature:
            item = temperature[0]
            sentences.append(f"Dự báo nhiệt độ khoảng {item.display_value}{cls._at_local_time(item)}.")
        precipitation = sorted(
            (item for item in available if item.kind == "precipitation" and item.interval_start and item.interval_end),
            key=lambda item: item.interval_start,
        )
        full_intervals = [item for item in precipitation if item.coverage == "full_interval"]
        chains: list[list[WeatherEvidence]] = []
        for item in full_intervals:
            if not chains or item.interval_start > chains[-1][-1].interval_end:
                chains.append([item])
            elif item.interval_start == chains[-1][-1].interval_end:
                chains[-1].append(item)
        if chains:
            chain = max(chains, key=lambda values: sum(value.value or 0 for value in values))
            units = {item.unit for item in chain}
            if len(units) == 1:
                total = sum(item.value or 0 for item in chain)
                start, end = chain[0].interval_start.astimezone(LOCAL_TZ), chain[-1].interval_end.astimezone(LOCAL_TZ)
                sentences.append(f"Các khoảng mưa tích lũy liền nhau dự báo tổng {cls._number(total)} {chain[0].unit} từ {start:%H:%M} đến {end:%H:%M} ngày {end:%d/%m}.")
        elif precipitation:
            item = precipitation[0]
            start, end = item.interval_start.astimezone(LOCAL_TZ), item.interval_end.astimezone(LOCAL_TZ)
            sentences.append(f"Có một khoảng mưa tích lũy {item.display_value} từ {start:%H:%M %d/%m} đến {end:%H:%M %d/%m}; giá trị này giữ nguyên cho cả khoảng nguồn.")
        radiation = next((item for item in available if item.kind == "radiation"), None)
        if radiation and radiation.interval_start and radiation.interval_end and cls._is_radiation_question(question):
            start = radiation.interval_start.astimezone(LOCAL_TZ)
            end = radiation.interval_end.astimezone(LOCAL_TZ)
            sentences.append(f"{radiation.label} là {radiation.display_value} cho khoảng {start:%H:%M %d/%m}–{end:%H:%M %d/%m}.")
        if not sentences:
            return ""
        lead = ""
        if location_label or period_label:
            lead = f"Ở {cls._friendly_location(location_label)}, {period_label or 'trong khoảng bạn hỏi'}, "
        return lead + " ".join(sentences)

    @classmethod
    def _hourly_rain_narrative(
        cls,
        hourly: HourlyWeatherContextResponse | None,
        start: datetime | None,
        end: datetime | None,
    ) -> str:
        """Describe only complete provider rain intervals inside the asked window.

        The first point of an inclusive hourly series may end at the window
        start. Counting it would add rain from the preceding hour. Missing
        intervals are never filled or interpreted as zero.
        """
        if hourly is None or hourly.status not in {"available", "partial"} or start is None or end is None:
            return ""
        intervals = sorted(
            (
                point for point in hourly.points
                if point.precipitation_mm is not None
                and point.precipitation_interval_start >= start
                and point.precipitation_interval_end <= end
                and point.precipitation_interval_start < point.precipitation_interval_end
            ),
            key=lambda point: point.precipitation_interval_start,
        )
        if not intervals:
            return ""
        first = intervals[0].precipitation_interval_start.astimezone(LOCAL_TZ)
        last = intervals[-1].precipitation_interval_end.astimezone(LOCAL_TZ)
        total = sum(point.precipitation_mm for point in intervals)
        return (
            f"Open-Meteo dự báo mưa cộng trên {len(intervals)} khoảng giờ có dữ liệu "
            f"từ {first:%H:%M %d/%m} đến {last:%H:%M %d/%m} là {cls._number(total)} mm. "
            "Đây là tổng của các khoảng được liệt kê, không phải lượng mưa đo tại vườn."
        )

    @staticmethod
    def _complete_hourly_rain_total(
        hourly: HourlyWeatherContextResponse | None,
        start: datetime | None,
        end: datetime | None,
    ) -> float | None:
        """Return rain only when every hourly interval in the selected window exists."""
        if hourly is None or hourly.status not in {"available", "partial"} or start is None or end is None:
            return None
        cursor = start
        total = 0.0
        for point in sorted(hourly.points, key=lambda item: item.precipitation_interval_start):
            if point.precipitation_interval_start != cursor:
                continue
            if point.precipitation_interval_end != cursor + timedelta(hours=1) or point.precipitation_mm is None:
                return None
            total += point.precipitation_mm
            cursor = point.precipitation_interval_end
            if cursor == end:
                return total
        return None

    @classmethod
    def _forecast_only_irrigation_summary(
        cls,
        hourly: HourlyWeatherContextResponse | None,
        start: datetime | None,
        end: datetime | None,
    ) -> str:
        total = cls._complete_hourly_rain_total(hourly, start, end)
        if total is None:
            return "Chưa có chuỗi dự báo mưa theo giờ phủ kín khung đang chọn để điều chỉnh lịch tưới chỉ theo thời tiết."
        if total == 0:
            return (
                "Xét riêng mưa dự báo: Open-Meteo cho 0 mm trong toàn bộ khung đã chọn. "
                "Không có căn cứ từ lượng mưa dự báo để hoãn lịch tưới hiện có trong khung này. "
                "Kết luận này không xác định cây có cần nước hay lượng nước cần tưới."
            )
        return (
            f"Xét riêng mưa dự báo: Open-Meteo cho {cls._number(total)} mm trong toàn bộ khung đã chọn. "
            "Lịch tưới trong khung này cần xem lại theo diễn biến mưa; chưa có quy tắc đã duyệt "
            "để tự động hoãn tưới hoặc tính lượng nước."
        )

    @classmethod
    def _narrative_summary(
        cls,
        request: ChatRequest,
        understanding: RequestUnderstanding,
        time_start: datetime | None,
        time_end: datetime | None,
        weather_narrative: str,
        *,
        has_supported_action: bool,
    ) -> str:
        crop_name = {
            "ngo": "ngò", "cai_xanh": "cải xanh", "cai_cuc": "cải cúc",
            "rau_muong": "rau muống", "xa_lach": "xà lách",
        }.get(request.crop or "", "cây bạn đang trồng")
        age = f" {request.crop_age_days} ngày tuổi" if request.crop_age_days is not None else ""
        opening = f"Ở {cls._friendly_location(request.location_label)}, {cls._friendly_period(understanding, time_start, time_end)}, với {crop_name}{age},"
        if weather_narrative:
            ending = (
                " bạn có thể điều chỉnh việc tưới theo tình trạng đất ở vùng rễ và diễn biến forecast như sau."
                if has_supported_action
                else " forecast được trình bày ở trên; hiện chưa có nhánh chăm sóc nào được tài liệu truy xuất hỗ trợ trực tiếp."
            )
            return f"{opening}{ending}"
        return f"{opening} không có chỉ số forecast phù hợp để mô tả thời tiết. Chưa nên tự suy ra lịch chăm sóc riêng từ dữ liệu thiếu này."

    @staticmethod
    def _crop_implication(request: ChatRequest, actions: list[ConditionalAction]) -> CropImplication | None:
        if not actions:
            return None
        crop_name = {
            "ngo": "ngò", "cai_xanh": "cải xanh", "cai_cuc": "cải cúc",
            "rau_muong": "rau muống", "xa_lach": "xà lách",
        }.get(request.crop or "", "cây đang trồng")
        age = f" {request.crop_age_days} ngày tuổi" if request.crop_age_days is not None else ""
        reason = actions[0].reason.strip()
        if not reason:
            return None
        return CropImplication(text=f"Với {crop_name}{age}, {reason[0].lower() + reason[1:] if len(reason) > 1 else reason}", source_ids=actions[0].source_ids)

    @classmethod
    def _has_wrong_crop_name(cls, text: str, crop: str | None) -> bool:
        """Reject a named, different crop; do not conflate ``ngò`` and ``ngô``."""
        if crop != "ngo":
            return False
        # Preserve Vietnamese diacritics here deliberately: accent-folding
        # would make the two distinct crops indistinguishable.
        return bool(re.search(r"(?<!\w)ngô(?!\w)", text.casefold()))

    @classmethod
    def _chunks_match_crop(cls, chunks: list[RetrievedChunk], crop: str | None) -> bool:
        return crop is None or all(not item.crop_tags or crop in item.crop_tags for item in chunks)

    @classmethod
    def _candidate_matches_crop(
        cls, candidate: GeneratedConditionalAction, chunks: list[RetrievedChunk], crop: str | None
    ) -> bool:
        if not cls._chunks_match_crop(chunks, crop):
            return False
        display_text = " ".join((candidate.condition, candidate.action, candidate.reason, candidate.practical_check))
        return not cls._has_wrong_crop_name(display_text, crop)

    def _resolve_crop_implication(
        self,
        candidate: GeneratedCropImplication | None,
        chunks: list[RetrievedChunk],
        crop: str | None,
    ) -> tuple[CropImplication | None, list[RetrievedChunk]]:
        """Keep an explanation only when it has the same exact evidence standard as an action."""
        if candidate is None or not candidate.text.strip() or not candidate.source_ids or not candidate.evidence_quotes:
            return None, []
        if self._has_wrong_crop_name(candidate.text, crop):
            return None, []
        try:
            declared_ids, declared_chunks = self._resolve_citations(candidate.source_ids, chunks)
        except LLMUnavailableError:
            return None, []
        if not self._chunks_match_crop(declared_chunks, crop):
            return None, []
        quoted_ids: list[str] = []
        quoted_chunks: list[RetrievedChunk] = []
        for quote in candidate.evidence_quotes:
            try:
                quote_ids, quote_chunks = self._resolve_citations([quote.citation_id], chunks)
            except LLMUnavailableError:
                return None, []
            if not any(
                self._quote_matches_clause(quote.quote, clause)
                for item in quote_chunks
                for clause in self._source_clauses(item.text)
            ):
                return None, []
            for source_id in quote_ids:
                if source_id not in quoted_ids:
                    quoted_ids.append(source_id)
            for item in quote_chunks:
                if item not in quoted_chunks:
                    quoted_chunks.append(item)
        if set(declared_ids) != set(quoted_ids):
            return None, []
        text = candidate.text.strip()
        if any(item.retrieval_scope == "v2:crop_general" for item in quoted_chunks):
            # General facts can inform the reader, but must not be paraphrased
            # into an age-specific effect or a stronger conclusion. Returning
            # the reviewed source wording makes that boundary explicit.
            source_text = " ".join(quote.quote.strip() for quote in candidate.evidence_quotes if quote.quote.strip())
            text = f"Thông tin tham khảo chung, không phải ngưỡng theo tuổi: {source_text}"
        return CropImplication(text=text, source_ids=quoted_ids), quoted_chunks

    def _resolve_irrigation_actions(
        self,
        candidates: list[GeneratedConditionalAction],
        chunks: list[RetrievedChunk],
        crop: str | None = None,
    ) -> tuple[list[ConditionalAction], list[str], list[RetrievedChunk]]:
        """Validate each cited irrigation claim at sentence/bullet level.

        A retrieved chunk may contain both a condition such as ``trong mùa
        mưa`` and an independent instruction.  The LLM must quote the exact
        supporting sentence for each citation.  Only a quoted clause carrying
        the unconfirmed seasonal premise is rejected; the rest of that chunk
        remains usable.
        """
        actions: list[ConditionalAction] = []
        source_ids: list[str] = []
        accepted_chunks: list[RetrievedChunk] = []
        accepted_chunk_ids: set[str] = set()

        for candidate in candidates:
            if not candidate.source_ids or not candidate.evidence_quotes:
                continue
            try:
                declared_source_ids, _ = self._resolve_citations(candidate.source_ids, chunks)
            except LLMUnavailableError:
                continue

            quoted_source_ids: list[str] = []
            quoted_chunks: list[RetrievedChunk] = []
            clauses: list[str] = []
            invalid_quote = False
            for evidence_quote in candidate.evidence_quotes:
                try:
                    quote_source_ids, quote_chunks = self._resolve_citations(
                        [evidence_quote.citation_id], chunks
                    )
                except LLMUnavailableError:
                    invalid_quote = True
                    break
                matches = [
                    (item, clause)
                    for item in quote_chunks
                    for clause in self._source_clauses(item.text)
                    if self._quote_matches_clause(evidence_quote.quote, clause)
                ]
                if not matches:
                    invalid_quote = True
                    break
                for source_id in quote_source_ids:
                    if source_id not in quoted_source_ids:
                        quoted_source_ids.append(source_id)
                for item, clause in matches:
                    if item not in quoted_chunks:
                        quoted_chunks.append(item)
                    clauses.append(clause)

            # Every declared source needs a complete supporting quote.  This
            # permits evidence from several chunks but prevents a model from
            # attaching an unrelated document after generating the action.
            if invalid_quote or set(declared_source_ids) != set(quoted_source_ids):
                continue
            if any("mua mua" in self._comparison_text(clause) for clause in clauses):
                continue
            if not self._candidate_matches_crop(candidate, quoted_chunks, crop):
                continue
            if any(item.retrieval_scope == "v2:crop_general" for item in quoted_chunks):
                # CROP_GENERAL facts remain valuable as plainly labelled
                # context, but cannot authorize an irrigation action for a
                # particular crop age.
                continue

            strict_v2 = any(item.retrieval_scope.startswith("v2:") for item in quoted_chunks)
            source_text = " ".join(clauses)
            if strict_v2 and not self._claim_is_source_bound(candidate.condition, source_text):
                continue
            action_text = candidate.action
            reason_text = candidate.reason
            practical_check = candidate.practical_check
            if strict_v2:
                if not self._claim_is_source_bound(action_text, source_text):
                    # Exact reviewed wording is safer than an unsupported LLM
                    # paraphrase. It may be less polished, but cannot add a
                    # dose, threshold or technique absent from the source.
                    action_text = source_text
                if not self._claim_is_source_bound(reason_text, source_text):
                    reason_text = "Nguồn đã xuất bản nêu trực tiếp hướng dẫn này trong đúng phạm vi trên."
                if not self._claim_is_source_bound(practical_check, source_text):
                    practical_check = ""

            actions.append(
                ConditionalAction(
                    condition=candidate.condition,
                    action=action_text,
                    reason=reason_text,
                    practical_check=practical_check,
                    source_ids=quoted_source_ids,
                )
            )
            for source_id in quoted_source_ids:
                if source_id not in source_ids:
                    source_ids.append(source_id)
            for item in quoted_chunks:
                if item.chunk_id not in accepted_chunk_ids:
                    accepted_chunk_ids.add(item.chunk_id)
                    accepted_chunks.append(item)
        return actions, source_ids, accepted_chunks

    @classmethod
    def _source_clauses(cls, text: str) -> list[str]:
        """Return displayable source sentences/bullets without changing text."""
        return [
            clause.strip(" -\t")
            for clause in re.split(r"(?:\r?\n)+|(?<=[.!?])\s+", text)
            if clause.strip(" -\t")
        ]

    @classmethod
    def _quote_matches_clause(cls, quote: str, clause: str) -> bool:
        normalized_quote = cls._comparison_text(quote)
        normalized_clause = cls._comparison_text(clause)
        return bool(normalized_quote) and normalized_quote == normalized_clause

    @classmethod
    def _claim_is_source_bound(cls, claim: str, source_text: str) -> bool:
        """Conservative lexical gate for V2 user-facing action fields."""
        normalized_claim = cls._comparison_text(claim)
        normalized_source = cls._comparison_text(source_text)
        if not normalized_claim:
            return True
        if normalized_claim in normalized_source:
            return True
        ignored = {
            "va", "la", "cho", "cua", "theo", "de", "khi", "neu", "thi",
            "mot", "nhung", "nay", "do", "trong", "voi", "duoc", "can",
        }
        claim_tokens = {token for token in re.findall(r"[a-z0-9]+", normalized_claim) if token not in ignored}
        source_tokens = {token for token in re.findall(r"[a-z0-9]+", normalized_source) if token not in ignored}
        return bool(claim_tokens) and claim_tokens.issubset(source_tokens)

    @staticmethod
    def _requested_period(
        understanding: RequestUnderstanding,
        time_start: datetime | None,
        time_end: datetime | None,
        weather: WeatherContextResponse,
    ) -> RequestedPeriod:
        return RequestedPeriod(
            label=understanding.time_label,
            start=time_start or weather.requested_start,
            end=time_end or weather.requested_end,
            timezone=weather.requested_timezone or "Asia/Ho_Chi_Minh",
        )

    @staticmethod
    def _weather_source(weather: WeatherContextResponse) -> ForecastProvenance | None:
        if not weather.source:
            return None
        source_labels = {
            "ecmwf_open_data_ifs_control": "ECMWF Open Data IFS control",
        }
        return ForecastProvenance(
            source=source_labels.get(weather.source, weather.source),
            issued_at=weather.run_time,
            correction_model_version=weather.model_version,
        )

    @staticmethod
    def _number(value: float) -> str:
        return f"{value:.1f}".rstrip("0").rstrip(".").replace(".", ",")

    @staticmethod
    def _readable_unit(unit: str) -> str:
        """Map known forecast units structurally; never rewrite arbitrary text."""
        canonical = unit.strip().replace("−", "-")
        known = {
            "m s**-1": "m/s",
            "m s^-1": "m/s",
            "m s-1": "m/s",
            "kg m**-2": "mm",
            "kg m^-2": "mm",
            "kg m-2": "mm",
            "J m**-2": "J/m²",
            "J m^-2": "J/m²",
            "J m-2": "J/m²",
        }
        return known.get(canonical, canonical)

    @classmethod
    def _display_weather_value(cls, target: str, value: float, unit: str) -> tuple[float, str, str]:
        """Return customer-facing value/unit while raw forecast rows remain untouched."""
        converted, converted_unit = cls._converted_weather_value(target, value, unit)
        readable_unit = cls._readable_unit(converted_unit)
        return converted, readable_unit, f"{cls._number(converted)} {readable_unit}".strip()

    @classmethod
    def _converted_weather_value(cls, target: str, value: float, unit: str) -> tuple[float, str]:
        if target in {"2t", "2d"} and unit == "K":
            return value - 273.15, "°C"
        if target == "tp" and unit == "m":
            return value * 1000, "mm"
        if target == "tp" and unit in {"kg m**-2", "kg m^-2", "kg m-2"}:
            return value, "mm"
        return value, unit

    @classmethod
    def _range_text(cls, values: list[float], unit: str) -> str:
        if len(values) == 1 or min(values) == max(values):
            return f"{cls._number(values[0])} {unit}".strip()
        return f"{cls._number(min(values))}–{cls._number(max(values))} {unit}".strip()

    @staticmethod
    def _interval_coverage(weather: WeatherContextResponse, item) -> tuple[str, datetime | None, datetime | None, float | None]:
        """Describe an evidence interval without apportioning its value."""
        if item.interval_start == item.interval_end:
            return "instant", None, None, None
        if not weather.requested_start or not weather.requested_end:
            return "full_interval", item.interval_start, item.interval_end, 1.0
        overlap_start = max(item.interval_start, weather.requested_start)
        overlap_end = min(item.interval_end, weather.requested_end)
        duration = (item.interval_end - item.interval_start).total_seconds()
        overlap_seconds = max(0.0, (overlap_end - overlap_start).total_seconds())
        if duration <= 0 or overlap_seconds <= 0:
            return "missing", None, None, None
        coverage = "full_interval" if overlap_seconds == duration else "partial_interval"
        return coverage, overlap_start, overlap_end, overlap_seconds / duration

    @staticmethod
    def _temperature_celsius(value: float, unit: str) -> float | None:
        if unit == "K":
            return value - 273.15
        if unit in {"°C", "C"}:
            return value
        return None

    @staticmethod
    def _relative_humidity_percent(temperature_c: float, dew_point_c: float) -> float:
        """Magnus formula with WMO-compatible constants over liquid water.

        RH = 100 * exp(a*Td/(b+Td)) / exp(a*T/(b+T)), with a=17.625
        and b=243.04 °C. Both inputs are corrected model values from the same
        grid and valid time; this is atmospheric RH, never soil moisture.
        """
        a, b = 17.625, 243.04
        saturation = math.exp((a * temperature_c) / (b + temperature_c))
        actual = math.exp((a * dew_point_c) / (b + dew_point_c))
        return max(0.0, min(100.0, 100.0 * actual / saturation))

    @classmethod
    def _weather_evidence(cls, weather: WeatherContextResponse) -> list[WeatherEvidence]:
        """Build customer facts from corrected rows, preserving every valid interval."""
        by_target: dict[str, list] = {}
        for item in weather.values:
            by_target.setdefault(item.target, []).append(item)
        for items in by_target.values():
            items.sort(key=lambda item: (item.valid_time, item.interval_start, item.interval_end))

        evidence: list[WeatherEvidence] = []
        for item in by_target.get("2t", []):
            corrected = cls._temperature_celsius(item.corrected_value, item.unit)
            raw = cls._temperature_celsius(item.raw_value, item.unit)
            if corrected is None:
                continue
            _, display_unit, display_value = cls._display_weather_value("2t", corrected, "°C")
            evidence.append(WeatherEvidence(
                evidence_id=f"2t-{item.valid_time.isoformat()}", kind="temperature", target="2t",
                label="Nhiệt độ không khí", value=corrected, unit=display_unit, display_value=display_value,
                raw_value=raw, corrected_value=corrected, origin="corrected_model", valid_time=item.valid_time,
                coverage="instant", interpretation="Giá trị mô hình đã hiệu chỉnh tại đúng mốc forecast; không cho biết trực tiếp độ ẩm đất.",
            ))

        temperatures = {item.valid_time: item for item in by_target.get("2t", [])}
        dew_points = {item.valid_time: item for item in by_target.get("2d", [])}
        humidity_added = False
        for moment in sorted(temperatures.keys() & dew_points.keys()):
            temperature_c = cls._temperature_celsius(temperatures[moment].corrected_value, temperatures[moment].unit)
            dew_point_c = cls._temperature_celsius(dew_points[moment].corrected_value, dew_points[moment].unit)
            if temperature_c is None or dew_point_c is None:
                continue
            humidity = cls._relative_humidity_percent(temperature_c, dew_point_c)
            evidence.append(WeatherEvidence(
                evidence_id=f"rh-{moment.isoformat()}", kind="humidity", label="Độ ẩm tương đối không khí",
                value=humidity, unit="%", display_value=f"{cls._number(humidity)} %", origin="derived_from_corrected_model",
                calculation="Magnus từ 2t và 2d đã hiệu chỉnh cùng grid/thời điểm; không phải độ ẩm đất.",
                valid_time=moment, coverage="instant", interpretation="Đại lượng khí quyển được tính từ nhiệt độ và điểm sương; không suy ra độ ẩm đất vùng rễ.",
            ))
            humidity_added = True
        if not humidity_added:
            evidence.append(WeatherEvidence(
                evidence_id="rh-missing", kind="humidity", label="Độ ẩm tương đối không khí", availability="missing",
                coverage="missing", interpretation="Không có cặp nhiệt độ và điểm sương hợp lệ cùng mốc để tính độ ẩm tương đối.",
            ))

        u_values = {item.valid_time: item for item in by_target.get("10u", [])}
        v_values = {item.valid_time: item for item in by_target.get("10v", [])}
        for moment in sorted(u_values.keys() & v_values.keys()):
            item_u, item_v = u_values[moment], v_values[moment]
            if item_u.unit != item_v.unit:
                continue
            speed = math.hypot(item_u.corrected_value, item_v.corrected_value)
            _, display_unit, display_value = cls._display_weather_value("wind", speed, item_u.unit)
            evidence.append(WeatherEvidence(
                evidence_id=f"wind-{moment.isoformat()}", kind="wind", label="Tốc độ gió", value=speed,
                unit=display_unit, display_value=display_value, origin="derived_from_corrected_model",
                calculation="sqrt(10u² + 10v²) từ hai thành phần gió đã hiệu chỉnh cùng grid/thời điểm.",
                valid_time=moment, coverage="instant", interpretation="Tốc độ gió là bối cảnh khí tượng; không tự xác định độ ẩm đất hoặc lượng tưới.",
            ))

        target_labels = {
            "tp": ("precipitation", "Mưa tích lũy"),
            "ssr": ("radiation", "Năng lượng nắng thuần tích lũy"),
            "str": ("radiation", "Bức xạ nhiệt tích lũy"),
        }
        for target, (kind, label) in target_labels.items():
            for item in by_target.get(target, []):
                if target in {"tp", "ssr"} and item.corrected_value < 0:
                    # Defense in depth for callers that construct a weather
                    # context outside WeatherContextService: never display a
                    # non-physical accumulated precipitation/radiation value.
                    continue
                coverage, overlap_start, overlap_end, fraction = cls._interval_coverage(weather, item)
                if coverage == "missing":
                    continue
                display_number, display_unit, display_value = cls._display_weather_value(target, item.corrected_value, item.unit)
                overlap_note = "Khoảng tích lũy nằm trọn trong thời gian hỏi."
                if coverage == "partial_interval" and fraction is not None:
                    overlap_note = (
                        f"Giá trị là tích lũy của toàn khoảng; chỉ giao {cls._number(fraction * 100)} % "
                        "thời gian hỏi và không được chia tỷ lệ."
                    )
                from app.services.agronomy.presentation import weather_metric_meaning
                meaning=weather_metric_meaning(target)
                evidence.append(WeatherEvidence(
                    evidence_id=f"{target}-{item.interval_start.isoformat()}-{item.interval_end.isoformat()}",
                    kind=kind, target=target, label=label, value=display_number, unit=display_unit,
                    display_value=display_value, raw_value=item.raw_value, corrected_value=item.corrected_value,
                    origin="corrected_model", valid_time=item.valid_time, interval_start=item.interval_start,
                    interval_end=item.interval_end, overlap_start=overlap_start, overlap_end=overlap_end,
                    overlap_fraction=fraction, coverage=coverage,
                    interpretation=f"Giá trị mô hình đã hiệu chỉnh. {overlap_note}" + (' '+meaning if meaning else ''),
                ))
        return evidence

    @staticmethod
    def _unique_messages(messages: list[str]) -> list[str]:
        unique: list[str] = []
        for message in messages:
            text = message.strip()
            if text and text not in unique:
                unique.append(text)
        return unique

    @classmethod
    def _customer_limitations(cls, messages: list[str]) -> list[str]:
        """Keep decision-relevant limits in Chat; raw diagnostics stay nested.

        Weather and resolution objects retain their complete technical audit
        trail.  Repeating implementation details such as clipping, routing and
        overlap math in the farmer-facing answer obscures the actual safety
        boundary, so the top-level list is concise and Vietnamese-first.
        """
        internal_markers = (
            "mos physical guard",
            "hourly and mos are independent",
            "six-hour accumulated",
            "overlap deltas",
            "request người dùng không gọi trực tiếp",
        )
        kept = [
            message for message in cls._unique_messages(messages)
            if not any(marker in message.casefold() for marker in internal_markers)
        ]
        priority_markers = (
            "độ ẩm đất",
            "vùng rễ",
            "không phải quan trắc",
            "bằng chứng",
            "ngưỡng",
            "chưa có",
            "không thể",
            "mùa mưa",
            "tích lũy",
        )
        prioritized = [item for item in kept if any(marker in item.casefold() for marker in priority_markers)]
        remainder = [item for item in kept if item not in prioritized]
        return [*prioritized, *remainder][:5]

    @staticmethod
    def _legacy_answer(
        summary: str,
        actions: list[ConditionalAction],
        limitations: list[str],
        follow_up_question: str | None,
        weather_narrative: str = "",
    ) -> str:
        """Persist readable history while the API/UI use the structured response."""
        sections = [weather_narrative.strip(), summary.strip()]
        for action in actions:
            sections.append(
                f"Nếu {action.condition}: {action.action} Lý do: {action.reason} Kiểm tra lại: {action.practical_check}"
            )
        if limitations:
            sections.append("Lưu ý: " + " ".join(limitations))
        if follow_up_question:
            sections.append(follow_up_question)
        return "\n\n".join(section for section in sections if section)

    @classmethod
    def _resolve_actions(
        cls,
        candidates: list[GeneratedConditionalAction],
        retrieved: list[RetrievedChunk],
        crop: str | None = None,
    ) -> tuple[list[ConditionalAction], list[str], list[RetrievedChunk]]:
        if any(item.retrieval_scope.startswith("v2:") for item in retrieved):
            # V2 uses the stricter quote/clause validator for every action,
            # not only questions whose wording contains "tưới".
            return self._resolve_irrigation_actions(candidates, retrieved, crop)
        actions: list[ConditionalAction] = []
        source_ids: list[str] = []
        chunks: list[RetrievedChunk] = []
        selected_chunk_ids: set[str] = set()
        for candidate in candidates:
            try:
                action_source_ids, action_chunks = cls._resolve_citations(candidate.source_ids, retrieved)
            except LLMUnavailableError:
                continue
            # A user-facing action without an evidence link is discarded rather
            # than silently becoming unsupported agronomic instruction.
            if not action_source_ids or not cls._candidate_matches_crop(candidate, action_chunks, crop):
                continue
            actions.append(
                ConditionalAction(
                    condition=candidate.condition,
                    action=candidate.action,
                    reason=candidate.reason,
                    practical_check=candidate.practical_check,
                    source_ids=action_source_ids,
                )
            )
            for source_id in action_source_ids:
                if source_id not in source_ids:
                    source_ids.append(source_id)
            for item in action_chunks:
                if item.chunk_id not in selected_chunk_ids:
                    selected_chunk_ids.add(item.chunk_id)
                    chunks.append(item)
        return actions, source_ids, chunks

    def _non_advisory_v2_response(
        self,
        *,
        request: ChatRequest,
        conversation_id: str,
        understanding: RequestUnderstanding,
        weather: WeatherContextResponse,
        hourly_weather: HourlyWeatherContextResponse | None,
        weather_resolution: WeatherResolutionContext | None,
        weather_evidence: list[WeatherEvidence],
        decision: DecisionAssessment,
        time_start: datetime | None,
        time_end: datetime | None,
        time_notes: list[str],
        chunks: list[RetrievedChunk],
        topic_relevant: bool,
    ) -> ChatResponse:
        """Return safe Weather/general-reference context without an LLM call."""
        mos_narrative = self._weather_narrative(
            weather_evidence,
            request.question,
            location_label=request.location_label,
            period_label=self._friendly_period(understanding, time_start, time_end),
        )
        hourly_narrative = self._hourly_rain_narrative(hourly_weather, time_start, time_end)
        weather_narrative = " ".join(filter(None, (
            hourly_narrative,
            f"MOS ECMWF đã hiệu chỉnh: {mos_narrative}" if hourly_narrative and mos_narrative else mos_narrative,
        )))
        if self._is_irrigation_question(request.question) and decision.basis in {"weather_only", "knowledge_unavailable"}:
            complete_rain = self._complete_hourly_rain_total(hourly_weather, time_start, time_end)
            decision = decision.model_copy(update={
                "basis": "weather_only" if complete_rain is not None else decision.basis,
                "summary": self._forecast_only_irrigation_summary(hourly_weather, time_start, time_end),
            })
        knowledge_limit = (
            "Nguồn hiện có chỉ hỗ trợ thông tin tham khảo chung; chưa hỗ trợ ngưỡng rủi ro hoặc hành động "
            "riêng theo tuổi cây."
            if topic_relevant
            else "RAG V2 chưa có bằng chứng đã xuất bản phù hợp với chủ đề được hỏi; hệ thống không dùng V1 thay thế."
        )
        limitations = self._customer_limitations(
            [
                *weather.limitations,
                *(hourly_weather.limitations if hourly_weather else []),
                *(weather_resolution.limitations if weather_resolution else []),
                knowledge_limit,
            ]
        )
        crop_implication: CropImplication | None = None
        if chunks:
            source_ids = list(dict.fromkeys(chunk.source_id for chunk in chunks))
            crop_implication = CropImplication(
                text=(
                    "Thông tin tham khảo chung, không phải ngưỡng theo tuổi: "
                    + " ".join(chunk.text.strip() for chunk in chunks[:2] if chunk.text.strip())
                ),
                source_ids=source_ids,
            )
        answer_parts = [weather_narrative, decision.summary]
        if crop_implication:
            answer_parts.append(crop_implication.text)
        if limitations:
            answer_parts.append("Lưu ý: " + " ".join(limitations))
        answer = "\n\n".join(part for part in answer_parts if part)
        return ChatResponse(
            conversation_id=conversation_id,
            crop=request.crop,
            knowledge_version="v2",
            knowledge_release_id=self.settings.rag_v2_release_id,
            status="answered",
            outcome_code="ANSWERED" if topic_relevant else "KNOWLEDGE_UNAVAILABLE",
            answer=answer,
            summary=decision.summary,
            weather_narrative=weather_narrative,
            crop_implication=crop_implication,
            decision=decision,
            requested_period=self._requested_period(understanding, time_start, time_end, weather),
            weather_evidence=weather_evidence,
            weather_source=self._weather_source(weather),
            conditional_actions=[],
            limitations=limitations,
            missing_information=[*understanding.missing_information, *understanding.conflicts, *time_notes],
            time_start=time_start,
            time_end=time_end,
            time_label=understanding.time_label,
            location=self._location_context(request, weather),
            weather=weather,
            hourly_weather=hourly_weather,
            weather_resolution=weather_resolution,
            sources=self._sources(chunks),
        )

    def _irrigation_fallback_response(
        self,
        request: ChatRequest,
        conversation_id: str,
        understanding: RequestUnderstanding,
        weather: WeatherContextResponse,
        time_start: datetime | None,
        time_end: datetime | None,
        chunks: list[RetrievedChunk],
    ) -> ChatResponse:
        location = self._location_context(request, weather)
        weather_evidence = self._weather_evidence(weather)
        # A provider outage must not turn optional soil details into a blocker.
        # Without a structured LLM answer we do not manufacture an action from
        # a retrieved document; the forecast assessment remains useful alone.
        actions: list[ConditionalAction] = []
        sources: list[SourceCitation] = []
        weather_narrative = self._weather_narrative(
            weather_evidence, request.question,
            location_label=request.location_label,
            period_label=self._friendly_period(understanding, time_start, time_end),
        )
        summary = self._narrative_summary(
            request, understanding, time_start, time_end, weather_narrative, has_supported_action=False
        )
        limitations = [*weather.limitations, *self._irrigation_rag_limitations(actions, chunks)]
        answer = self._legacy_answer(summary, actions, limitations, None, weather_narrative)
        return ChatResponse(
            conversation_id=conversation_id,
            crop=request.crop,
            status="answered",
            answer=answer,
            summary=summary,
            weather_narrative=weather_narrative,
            crop_implication=None,
            requested_period=self._requested_period(understanding, time_start, time_end, weather),
            weather_evidence=weather_evidence,
            weather_source=self._weather_source(weather),
            conditional_actions=actions,
            limitations=self._unique_messages(limitations),
            follow_up_question=None,
            missing_information=[],
            time_start=time_start,
            time_end=time_end,
            time_label=understanding.time_label,
            location=location,
            weather=weather,
            sources=sources,
        )

    @staticmethod
    def _local_understanding(
        question: str,
        reference_time: datetime,
        *,
        afternoon_start_hour: int,
        afternoon_end_hour: int,
    ) -> RequestUnderstanding:
        """Recognize unambiguous local day and time vocabulary without an LLM.

        Unrecognised wording deliberately falls back to the configured weather
        window instead of asking an LLM to guess the user's intended date.
        """
        if not 0 <= afternoon_start_hour < afternoon_end_hour <= 24:
            raise ValueError("Configured afternoon hours must be ordered within one local day.")

        local_reference = reference_time.astimezone(LOCAL_TZ)
        reference_date = local_reference.date()
        normalized = question.casefold()
        from app.services.chat.context import without_crop_age
        comparison_text = ChatService._comparison_text(without_crop_age(question))
        start_day: date | None = None
        end_day: date | None = None

        iso_dates: list[date] = []
        for value in re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", normalized):
            try:
                iso_dates.append(date.fromisoformat(value))
            except ValueError:
                # The pattern alone does not guarantee a valid calendar date.
                continue
        if not iso_dates:
            for day, month, year in re.findall(r"\b(?:ngay\s+)?(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?\b", comparison_text):
                try:
                    iso_dates.append(date(int(year) if year else reference_date.year, int(month), int(day)))
                except ValueError:
                    continue
        # Word order varies in ordinary chat: "ngày mai ... tưới nước sáng"
        # means the same morning as "sáng mai". "Ánh sáng" is not a daypart.
        daypart_text = re.sub(r"\banh\s+sang\b", "", comparison_text)
        morning = bool(re.search(r"\bsang\b", daypart_text))
        afternoon = bool(re.search(r"\bchieu\b", daypart_text))
        hour_range = re.search(r"\b(?:tu\s+)?(\d{1,2})(?::(\d{2})|h(?:\s*(\d{2}))?|\s+gio)\s*(?:sang|trua|chieu)?\s*(?:den|toi|[-–])\s*(\d{1,2})(?::(\d{2})|h(?:\s*(\d{2}))?|\s+gio)?", daypart_text)
        target_day = (iso_dates[0] if iso_dates else reference_date + timedelta(days=2 if "ngay kia" in comparison_text else 1 if re.search(r"\bmai\b", comparison_text) else 0))
        explicit_hours = None
        if hour_range is None:
            hour_range = re.search(r"\b(\d{1,2})()()\s*[-–]\s*(\d{1,2})()()\s*(?:gio|h)\b", daypart_text)
        if hour_range:
            lh, lm, lm_h, rh, rm, rm_h = hour_range.groups()
            left_minute, right_minute = int(lh) * 60 + int(lm or lm_h or 0), int(rh) * 60 + int(rm or rm_h or 0)
            if 0 <= left_minute <= 1439 and 0 <= right_minute <= 1440 and left_minute != right_minute and int(lm or lm_h or 0) < 60 and int(rm or rm_h or 0) < 60:
                if right_minute < left_minute:
                    right_minute += 1440
                explicit_hours = left_minute, right_minute
        if explicit_hours is None and re.search(r"\b(?:den|toi)\b", daypart_text):
            # Dates may occur BETWEEN the two clocks: "22 giờ ngày mai đến
            # 2 giờ ngày kế tiếp". A contiguous hour-range regex misses this.
            clocks = list(re.finditer(r"\b(\d{1,2})(?::(\d{2})|h(?:\s*(\d{2}))?(?![a-z])|\s+gio\b)(?!\d)", daypart_text))
            separator = re.search(r'\b(?:den|toi)\b',daypart_text[clocks[0].end():clocks[1].start()]) if len(clocks)==2 else None
            if len(clocks) == 2 and separator:
                values = [int(m[1]) * 60 + int(m[2] or m[3] or 0) for m in clocks]
                if all(0 <= value < 1440 for value in values) and all(int(m[2] or m[3] or 0) < 60 for m in clocks):
                    between_start=clocks[0].end()+separator.start()
                    between_end=clocks[0].end()+separator.end()
                    def relative_day(fragment,previous_day):
                        if re.search(r'\b(?:ngay ke tiep|ngay tiep theo|ngay hom sau|hom sau)\b',fragment):
                            return previous_day+timedelta(days=1)
                        for words,offset in [(r'\bngay kia\b',2),(r'\bmai\b',1),(r'\bhom nay\b|\bngay nay\b',0),(r'\bhom qua\b',-1)]:
                            if re.search(words,fragment):return reference_date+timedelta(days=offset)
                        return None
                    if not iso_dates:
                        target_day=relative_day(daypart_text[:between_start],reference_date) or target_day
                    right_day=relative_day(daypart_text[between_end:],target_day)
                    if len(iso_dates) == 2:
                        values[1] += (iso_dates[1] - iso_dates[0]).days * 1440
                    elif right_day is not None:
                        values[1] += (right_day-target_day).days * 1440
                    elif values[1] < values[0]:
                        values[1] += 1440
                    if values[0] < values[1] <= 2880:
                        explicit_hours = tuple(values)
        if explicit_hours is None and len(iso_dates)<=1:
            single=re.search(r'\b(?:luc|vao|tai)\s*(\d{1,2})(?::(\d{2})|h(?:\s*(\d{2}))?|\s*gio)\s*(sang|trua|chieu|toi|dem)?',daypart_text)
            if single:
                hour,minute=int(single[1]),int(single[2] or single[3] or 0)
                if single[4] in {'chieu','toi'} and hour<12:hour+=12
                if single[4]=='dem' and hour==12:hour=0
                if 0<=hour<24 and 0<=minute<60:
                    from app.services.weather.explanation import direct_weather_question
                    moment=datetime.combine(target_day,time(hour,minute),LOCAL_TZ)
                    # Provider means/accumulations are end-stamped. A value
                    # query at 01:00 uses the preceding interval; a work plan
                    # at 01:00 uses the following hour instead.
                    instant=direct_weather_question(question)
                    left=moment-timedelta(hours=1) if instant else moment
                    right=moment if instant else moment+timedelta(hours=1)
                    return RequestUnderstanding(intent='farm_support',start_date=left.date(),end_date=right.date(),
                        time_start=left,time_end=right,time_label=f'Mốc {moment:%H:%M ngày %d/%m/%Y} (giờ Việt Nam)',
                        period_is_past=local_reference>=right)
        if len(iso_dates) <= 2 and (explicit_hours or ((morning or afternoon) and len(iso_dates) <= 1)):
            left_minute, right_minute = explicit_hours or ((6 * 60, 12 * 60) if morning else (afternoon_start_hour * 60, afternoon_end_hour * 60))
            midnight = datetime.combine(target_day, time.min, LOCAL_TZ)
            label_day = "nay" if target_day == reference_date else "mai" if target_day == reference_date + timedelta(days=1) else target_day.strftime("%d/%m")
            label = "Sáng" if morning and not afternoon else "Chiều" if afternoon else "Khoảng"
            return RequestUnderstanding(intent="farm_support", start_date=target_day, end_date=(midnight + timedelta(minutes=right_minute-1)).date(),
                time_start=midnight + timedelta(minutes=left_minute), time_end=midnight + timedelta(minutes=right_minute),
                time_label=(f"{label} {label_day} ({left_minute // 60:02d}:{left_minute % 60:02d}–{right_minute // 60:02d}:{right_minute % 60:02d}, giờ Việt Nam)" if right_minute <= 1440 else
                    f"{(midnight + timedelta(minutes=left_minute)):%H:%M ngày %d/%m/%Y} đến {(midnight + timedelta(minutes=right_minute)):%H:%M ngày %d/%m/%Y} (giờ Việt Nam)"),
                period_is_past=local_reference >= midnight + timedelta(minutes=right_minute))
        if iso_dates:
            start_day = iso_dates[0]
            end_day = iso_dates[-1]
        elif any(phrase in comparison_text for phrase in ("sang mai", "sang nay", "chieu mai")):
            tomorrow = "mai" in comparison_text
            target_day = reference_date + timedelta(days=1 if tomorrow else 0)
            afternoon = "chieu mai" in comparison_text
            left = afternoon_start_hour if afternoon else 6
            right = afternoon_end_hour if afternoon else 12
            midnight = datetime.combine(target_day, time.min, LOCAL_TZ)
            return RequestUnderstanding(intent="farm_support", start_date=target_day, end_date=target_day,
                time_start=midnight + timedelta(hours=left), time_end=midnight + timedelta(hours=right),
                time_label=f"{'Chiều' if afternoon else 'Sáng'} {'mai' if tomorrow else 'nay'} ({left:02d}:00–{right:02d}:00, giờ Việt Nam)",
                period_is_past=local_reference >= midnight + timedelta(hours=right))
        elif "chieu nay" in comparison_text:
            start_of_day = datetime.combine(reference_date, time.min, LOCAL_TZ)
            time_start = start_of_day + timedelta(hours=afternoon_start_hour)
            time_end = start_of_day + timedelta(hours=afternoon_end_hour)
            return RequestUnderstanding(
                intent="farm_support",
                start_date=reference_date,
                end_date=reference_date,
                time_start=time_start,
                time_end=time_end,
                time_label=(
                    f"Chiều nay ({afternoon_start_hour:02d}:00–{afternoon_end_hour:02d}:00, giờ Việt Nam)"
                ),
                period_is_past=local_reference >= time_end,
            )
        elif re.search(r'hai tuan|2\s*tuan|15\s*ngay',comparison_text):
            start_day=reference_date;end_day=reference_date+timedelta(days=14 if '15' in comparison_text else 13)
        elif re.search(r'tuan (?:nay|toi)|bay ngay|7\s*ngay',comparison_text):
            start_day=reference_date;end_day=reference_date+timedelta(days=6)
        elif re.search(r'hay|so sanh|\bvoi\b',comparison_text) and 'ngay mai' in comparison_text and re.search(r'ngay kia|ba ngay|3\s*ngay',comparison_text):
            start_day=reference_date+timedelta(days=1)
            end_day=reference_date+timedelta(days=3 if re.search(r'ba ngay|3\s*ngay',comparison_text) else 2)
        elif "ngay kia" in comparison_text or "mung kia" in comparison_text:
            start_day = end_day = reference_date + timedelta(days=2)
        elif "ngay mai" in comparison_text or "mai " in f"{comparison_text} ":
            start_day = end_day = reference_date + timedelta(days=1)
        elif "hom nay" in comparison_text:
            start_day = end_day = reference_date
        else:
            verbal=re.sub(r'\bba ngay\b','3 ngay',comparison_text)
            verbal=re.sub(r'\bhai ngay\b','2 ngay',verbal)
            range_match = re.search(r"(?:trong\s+)?(\d{1,2})\s+ngay\s+toi", verbal)
            after_match = re.search(r"(?:sau\s+)?(\d{1,2})\s+ngay\s+nua", verbal)
            if range_match:
                days = int(range_match.group(1))
                if days > 0:
                    start_day = reference_date
                    end_day = reference_date + timedelta(days=days - 1)
            elif after_match:
                days = int(after_match.group(1))
                start_day = end_day = reference_date + timedelta(days=days)

        return RequestUnderstanding(intent="farm_support", start_date=start_day, end_date=end_day)

    @staticmethod
    def _source(chunk: RetrievedChunk, *, source_ids: list[str] | None = None, chunk_ids: list[str] | None = None) -> SourceCitation:
        locator: dict | None = None
        if chunk.retrieval_scope.startswith("v2") and chunk.page_or_section:
            try:
                parsed = json.loads(chunk.page_or_section)
                locator = parsed if isinstance(parsed, dict) else None
            except (TypeError, ValueError, json.JSONDecodeError):
                locator = None
        return SourceCitation(
            source_id=chunk.source_id,
            document_id=chunk.document_id,
            chunk_id=chunk.chunk_id,
            source_ids=source_ids or [chunk.source_id],
            chunk_ids=chunk_ids or [chunk.chunk_id],
            title=chunk.title,
            source_org=chunk.source_org,
            source_url=chunk.source_url,
            published_date=chunk.published_date,
            page_or_section=chunk.page_or_section,
            locator=locator,
            document_url=None if chunk.retrieval_scope.startswith("v2:") else f"/api/documents/{chunk.document_id}/source",
            score=chunk.score,
        )

    @classmethod
    def _sources(cls, chunks: list[RetrievedChunk]) -> list[SourceCitation]:
        """Display one source per document (or URL only when no ID exists)."""
        groups: dict[str, list[RetrievedChunk]] = {}
        for chunk in chunks:
            key = f"document:{chunk.document_id}" if chunk.document_id else f"url:{chunk.source_url or chunk.chunk_id}"
            groups.setdefault(key, []).append(chunk)
        citations: list[SourceCitation] = []
        for grouped_chunks in groups.values():
            representative = max(grouped_chunks, key=lambda item: item.score)
            citations.append(cls._source(
                representative,
                source_ids=list(dict.fromkeys(item.source_id for item in grouped_chunks)),
                chunk_ids=list(dict.fromkeys(item.chunk_id for item in grouped_chunks)),
            ))
        return citations

    def _build_context(
        self,
        request: ChatRequest,
        understanding: RequestUnderstanding,
        weather: WeatherContextResponse,
        weather_evidence: list[WeatherEvidence],
        chunks: list[RetrievedChunk],
        hourly_weather: HourlyWeatherContextResponse | None = None,
        evidence_assessment: V2EvidenceAssessment | None = None,
        weather_resolution: WeatherResolutionContext | None = None,
        agronomic_context: dict[str, Any] | None = None,
    ) -> str:
        source_text = "\n\n".join(
            (
                f"SOURCE ID: {item.source_id}\nCHUNK ID: {item.chunk_id}\nTITLE: {item.title}\n"
                f"CROP SCOPE: {', '.join(item.crop_tags) if item.crop_tags else 'general'}\n"
                f"FACT APPLICABILITY: {self._v2_fact_scope_instruction(item.retrieval_scope)}\n"
                "EVIDENCE RULE: Cite a complete sentence or bullet verbatim in evidence_quotes. "
                "A condition applies only to the sentence/bullet that contains it; do not omit a condition from a quoted clause or extend an instruction to an unprovided farm condition.\n"
                f"TEXT: {item.text}"
            )
            for item in chunks
        ) or "No retrieved source. Do not give unsupported agronomic advice."
        evidence_json = "[\n" + ",\n".join(item.model_dump_json() for item in weather_evidence) + "\n]"
        hourly_json = (
            hourly_weather.model_dump_json(
                include={"status", "provider", "timezone", "fetched_at", "insights", "missing_variables", "limitations"}
            )
            if hourly_weather
            else "null"
        )
        resolution_json = weather_resolution.model_dump_json() if weather_resolution else "null"
        location = self._location_context(request, weather)
        location_text = (
            f"selected_label={location.label}\nselected_latitude={location.latitude}\n"
            f"selected_longitude={location.longitude}\ngrid_latitude={location.grid_latitude}\n"
            f"grid_longitude={location.grid_longitude}\ngrid_distance_km={location.distance_km}"
            if location
            else "No selected location."
        )

        period_text = (
            f"label={understanding.time_label or 'configured date window'}\n"
            f"start={weather.requested_start}\nend={weather.requested_end}\n"
            f"timezone={weather.requested_timezone}\ncoverage={weather.coverage}"
        )
        forecast_provenance_json = json.dumps({
            "mos": {
                "status": weather.status,
                "coverage": weather.coverage,
                "source": weather.source,
                "issued_at": weather.run_time.isoformat() if weather.run_time else None,
                "model_version": weather.model_version,
                "forecast_run_id": weather.forecast_run_id,
                "quality_flags": [
                    {
                        "target": item.target,
                        "valid_time": item.valid_time.isoformat(),
                        "flags": item.quality_flags,
                    }
                    for item in weather.values
                    if item.quality_flags
                ],
            },
            "hourly": {
                "provider": hourly_weather.provider if hourly_weather else None,
                "status": hourly_weather.status if hourly_weather else None,
                "fetched_at": hourly_weather.fetched_at.isoformat() if hourly_weather and hourly_weather.fetched_at else None,
                "limitations": hourly_weather.limitations if hourly_weather else [],
            },
        }, ensure_ascii=False)
        evidence_gate = (
            "No V2 evidence assessment was required."
            if evidence_assessment is None
            else (
                f"FACT_RETRIEVED={evidence_assessment.fact_retrieved}\n"
                f"TOPIC_RELEVANT={evidence_assessment.topic_relevant}\n"
                f"EVIDENCE_SUFFICIENT={evidence_assessment.evidence_sufficient}\n"
                f"ADVICE_ALLOWED={evidence_assessment.advice_allowed}\n"
                f"REASON_CODES={','.join(evidence_assessment.reason_codes)}\n"
                "If ADVICE_ALLOWED is false, do not return a conditional action. A CROP_GENERAL fact may be quoted only as general reference context."
            )
        )
        return (
            f"REQUEST\nquestion={request.question}\ncrop={request.crop}\ncrop_age_days={request.crop_age_days}\ngrowth_stage={request.growth_stage}\n"
            f"rag_version={request.rag_version}\nproduction_system={request.production_system}\nage_basis={request.age_basis}\n"
            f"intent={understanding.intent}\n\nUSER-PROVIDED FACTS\nlocation/crop/crop_age above are confirmed.\n"
            "Soil inputs and irrigation history are excluded from this application. Never request them or introduce soil-state branches.\n"
            "The deterministic AGRONOMIC DECISION is authoritative. Weather planning may run without a confirmed stage or numeric crop threshold.\n"
            "A precipitation forecast confirms only the listed forecast interval, not observed flood/damage or a rainy climatic season.\n"
            "\nEVIDENCE SUFFICIENCY GATE\n"
            f"{evidence_gate}\n"
            "\nLOCATION CONTEXT\n"
            f"{location_text}\n\nREQUESTED TIME WINDOW\n{period_text}"
            f"\n\nFORECAST-CONFIRMED EVIDENCE\n{evidence_json}\n\nFORECAST LIMITATIONS\n"
            f"{weather.limitations or ['No additional forecast limitation.']}\n\n"
            "FORECAST PROVENANCE AND QUALITY FLAGS (server-read; do not contradict)\n"
            f"{forecast_provenance_json}\n\n"
            "HOURLY FORECAST (SEPARATE PROVIDER; NOT MOS)\n"
            f"{hourly_json}\n"
            "Hourly insights are deterministic server calculations from provider forecast points. They are context only: do not turn them into crop-age thresholds, root-zone moisture, or uncited agronomic actions.\n\n"
            "TEMPORAL RESOLUTION ROUTE (SERVER-COMPUTED; DO NOT OVERRIDE)\n"
            f"{resolution_json}\n"
            "Use hourly data only for near-term timing inside its declared segment. Use MOS after that segment only at six-hour resolution. Overlap deltas compare two forecasts, not forecast versus observation; never pick a source merely because its value is more convenient.\n\n"
            f"RETRIEVED SOURCES\n{source_text}"
            "\n\nREVIEWED STRUCTURED AGRONOMIC ASSESSMENT (SERVER-COMPUTED; DO NOT OVERRIDE)\n"
            f"{json.dumps(agronomic_context.get('expression_context', {}), ensure_ascii=False, default=str) if agronomic_context is not None else 'No reviewed structured assessment.'}"
        )

    @staticmethod
    def _v2_fact_scope_instruction(retrieval_scope: str) -> str:
        if retrieval_scope == "v2:age_specific":
            return "AGE_SPECIFIC: source-supplied DAS/DAT matched the requested age."
        if retrieval_scope == "v2:stage_specific":
            return "STAGE_SPECIFIC: use only because an age-matched source fact established this same stage."
        if retrieval_scope == "v2:crop_general":
            return "CROP_GENERAL: general crop context, not a stress threshold or age-specific claim."
        return "V1 or non-V2 scope; use only as declared by the source."

    @staticmethod
    def _resolve_citations(citation_ids: list[str], retrieved: list[RetrievedChunk]) -> tuple[list[str], list[RetrievedChunk]]:
        """Accept only exact retrieved source/chunk identifiers and normalize to source IDs."""
        by_source: dict[str, list[RetrievedChunk]] = {}
        by_chunk: dict[str, RetrievedChunk] = {}
        for item in retrieved:
            by_source.setdefault(item.source_id, []).append(item)
            by_chunk[item.chunk_id] = item

        source_ids: list[str] = []
        selected: list[RetrievedChunk] = []
        selected_chunk_ids: set[str] = set()
        for citation_id in citation_ids:
            if citation_id in by_source:
                matches = by_source[citation_id]
            elif citation_id in by_chunk:
                matches = [by_chunk[citation_id]]
            else:
                raise LLMUnavailableError("Gemini returned a citation outside the retrieval results.")

            for item in matches:
                if item.source_id not in source_ids:
                    source_ids.append(item.source_id)
                if item.chunk_id not in selected_chunk_ids:
                    selected_chunk_ids.add(item.chunk_id)
                    selected.append(item)
        return source_ids, selected

    def _trace(
        self,
        conversation_id: str,
        request: ChatRequest,
        response: ChatResponse,
        chunks: list[RetrievedChunk],
        error: str | None,
        llm_model: str | None,
        request_id: str | None = None,
        telemetry: dict[str, object] | None = None,
    ) -> str:
        if request.rag_version == "v2" and request.crop and response.agronomic_advisory is None:
            try:
                resolved_request = request
                if response.time_start and response.time_end:
                    resolved_request = request.model_copy(update={"dashboard_window": DashboardTimeWindow(
                        start=response.time_start, end=response.time_end, label=response.time_label)})
                advisory = AgronomicDecisionEngine(self.session, self.settings.rag_v2_release_id).evaluate(
                    resolved_request, response.weather, response.hourly_weather
                )
                response.agronomic_advisory = advisory
            except Exception as failure:
                # The existing chat contract remains available during a
                # rolling migration. Record the unavailable branch explicitly.
                logger.warning("Agronomic assessment unavailable: %s", type(failure).__name__)
                response.agronomic_advisory = {
                    "status": "UNAVAILABLE",
                    "limitations": ["Chưa thể đọc hồ sơ nông học có cấu trúc; phần thời tiết và RAG hiện có vẫn được giữ."],
                }
                response.summary = "Chưa thể lập đánh giá nông học cho yêu cầu này."
                response.answer = response.summary
                # Keep typed Weather contexts, not unverified generated prose.
                response.weather_narrative = ""
                response.conditional_actions = []
                response.crop_implication = None
                response.decision = DecisionAssessment(basis="weather_only", summary=response.summary)
                response.follow_up_question = None
                response.missing_information = []
                response.limitations = response.agronomic_advisory["limitations"]
                saved = self.session.scalar(select(Message).where(Message.conversation_id == conversation_id,
                    Message.role == "assistant").order_by(Message.created_at.desc()).limit(1))
                if saved is not None:
                    saved.content = response.answer
        advisory = response.agronomic_advisory or {}
        # Every V2 exit (including absent crop-stage knowledge or a provider
        # failure) passes through the same deterministic planning projection.
        # The provider cannot add actions to a response or its saved history.
        if (request.rag_version == "v2" and advisory.get("status") == "EVALUATED"
                and (not response.time_end or response.time_end > datetime.now(timezone.utc))):
            plan = advisory.get("irrigation_planning", {})
            response.advisory_mode = advisory.get("mode", "published")
            response.reference_label = REFERENCE_LABEL if response.advisory_mode == "reference" else None
            response.advisory_sections = advisory_sections(advisory, request.question)
            explanation = (build_explanation(advisory, request, response.hourly_weather, response.advisory_sections)
                if response.hourly_weather and response.advisory_mode != "preview" else None)
            if explanation:
                response.advisory_sections = explanation_sections(response.advisory_sections, explanation,
                    (telemetry or {}).get("explanation_claim_ids"), (telemetry or {}).get("advice_synthesis"))
                response.advisory_analysis = explanation["analysis"]
            response.summary = response.advisory_sections["main_answer"]
            response.answer = render_sections(response.advisory_sections, response.advisory_mode)
            advisory["user_answer"] = response.answer
            response.follow_up_question = None
            response.missing_information = []
            response.crop_implication = None
            response.conditional_actions = [ConditionalAction(
                condition="Công việc phù hợp phạm vi và điều kiện đã xác minh trong nguồn.", action=row["title_vi"],
                reason=row.get("reason", ""), practical_check="Kiểm tra bản tin dự báo cập nhật và phạm vi của nguồn.",
                source_ids=sorted({item["source_id"] for item in row.get("evidence", []) if item.get("source_id")}))
                for row in advisory.get("care_recommendations", [])]
            response.limitations = list(dict.fromkeys(advisory.get("limitations", []) + plan.get("uncertainty", [])))
            response.decision = DecisionAssessment(basis="source_supported_action" if response.conditional_actions else "weather_only",
                                                   summary=response.summary)
            has_weather = response.weather.status in {"available", "partial"} or bool(response.hourly_weather and response.hourly_weather.points)
            response.status = "answered" if has_weather else "unavailable"
            response.sources = [SourceCitation(source_id=row["source_id"], document_id=row["source_version_id"],
                chunk_id=(row.get("fact_ids") or [row["evidence_id"]])[0], source_ids=[row["source_id"]],
                chunk_ids=row.get("fact_ids", []), title=row["title"], source_org=row.get("source_org"),
                verification_status=row.get("verification_status"), advisory_tier=response.advisory_mode,
                source_url=row["source_url"], published_date=None, locator=row["locator"],
                page_or_section=locator_text(row["locator"]), score=1.0)
                for row in response.advisory_sections.get("sources", advisory.get("evidence", []))]
            saved = self.session.scalar(select(Message).where(Message.conversation_id == conversation_id,
                Message.role == "assistant").order_by(Message.created_at.desc()).limit(1))
            if saved is not None:
                saved.content = response.answer
                saved.message_metadata = {**(saved.message_metadata or {}), "status": response.status,
                    "agronomic_mode": advisory.get("mode"), "decision_rule": advisory.get("reasoning_trace", {}).get("rule_version")}
        normalized_request = request.model_dump(mode="json")
        normalized_request["resolved_time_window"] = {
            "label": response.time_label,
            "start": response.time_start.isoformat() if response.time_start else None,
            "end": response.time_end.isoformat() if response.time_end else None,
            "timezone": response.weather.requested_timezone,
        }
        if request_id:
            normalized_request["request_id"] = request_id
        if telemetry:
            normalized_request["execution"] = telemetry
        if response.agronomic_advisory is not None:
            normalized_request["agronomic_decision"] = response.agronomic_advisory.get("reasoning_trace", {
                "status": response.agronomic_advisory.get("status", "UNAVAILABLE")
            })
            if response.agronomic_advisory.get('status')=='CANONICAL_REFERENCE_INFORMATION':
                raw=response.agronomic_advisory
                packet=raw['canonical_retrieval']
                fields={'view_row_id','fact_ids','evidence_id','source_id','source_version_id','view',
                        'crop_id','growth_stage','variable','condition_group','care_group','interpretation',
                        'production_system','cultivar','age_basis','age_min_days','age_max_days',
                        'reported_value_json','preconditions_json','restrictions_json','rights_status'}
                response.agronomic_advisory={
                    'status':'CANONICAL_REFERENCE_INFORMATION','mode':'reference','runtime_eligible':False,
                    'canonical_retrieval':{**{k:v for k,v in packet.items() if k not in {'claims','supplemental_contexts'}},
                        'claims':[{k:v for k,v in row.items() if k in fields} for row in packet['claims']],
                        'supplemental_contexts':[{k:v for k,v in row.items() if k in {'chunk_id','source_id','source_version_id','locator','source_context','interpretation'}}
                                                 for row in packet.get('supplemental_contexts',[])]},
                    'decision_engine':public_reference_projection(raw['decision_engine'],[]) if raw.get('decision_engine') else None,
                    'selected_care_actions':[],'limitations':raw.get('limitations',[])}
                response.agronomic_advisory['care_context']=raw.get('care_context')
            elif response.advisory_mode in {"reference", "published"}:
                response.agronomic_advisory = public_reference_projection(response.agronomic_advisory,
                    (response.advisory_sections or {}).get("sources", []))
        trace = AdviceTrace(
                conversation_id=conversation_id,
                request_normalized=normalized_request,
                weather_context={
                    "mos": response.weather.model_dump(mode="json") if response.research_weather is None else None,
                    "ai": response.weather.model_dump(mode="json") if response.research_weather is not None else None,
                    "research_provenance": response.model_dump(mode='json',include={'research_weather'})['research_weather'],
                    "hourly": response.hourly_weather.model_dump(mode="json") if response.hourly_weather else None,
                    "resolution": response.weather_resolution.model_dump(mode="json") if response.weather_resolution else None,
                },
                # AI replay identities belong to the accepted artifact catalog,
                # not the operational SQL ForecastRun FK. Preserve them in ai
                # context and the response snapshot without fake SQL imports.
                forecast_run_id=response.weather.forecast_run_id if response.research_weather is None else None,
                model_version=response.weather.model_version,
                document_chunk_ids=[item.chunk_id for item in chunks],
                prompt_version=PROMPT_VERSION,
                llm_model=llm_model if not error else None,
                error_message=error,
            )
        self.session.add(trace)
        self.session.flush()
        response.trace_id = trace.trace_id
        trace.request_normalized = {**normalized_request, "response_snapshot": response.model_dump(mode="json"),
                                    "advisory_generated_at": datetime.now(timezone.utc).isoformat()}
        if request.rag_version == "v2":
            saved = self.session.scalar(select(Message).where(Message.conversation_id == conversation_id,
                Message.role == "assistant").order_by(Message.created_at.desc()).limit(1))
            if saved is not None:
                saved.message_metadata = {**(saved.message_metadata or {}), "response_snapshot": response.model_dump(mode="json")}
        self.session.flush()
        return trace.trace_id
