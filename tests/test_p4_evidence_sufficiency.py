"""P4 evidence-sufficiency and failure-code regressions; no live providers."""

from types import SimpleNamespace

from app.schemas.chat import ChatRequest, ChatResponse, WeatherEvidence
from app.core.config import Settings
from app.schemas.weather import WeatherContextResponse
from app.services.chat.service import ChatService
from app.services.llm.gemini import GeneratedConditionalAction, GeneratedEvidenceQuote, LLMUnavailableError
from app.services.rag.retrieval import RetrievedChunk


def _chunk(*, text: str, scope: str = "v2:crop_general") -> RetrievedChunk:
    return RetrievedChunk(
        source_id="source", document_id="source-version", chunk_id="fact", text=text,
        title="Published V2 source", source_org="test", source_url="https://example.test/source",
        published_date=None, page_or_section=None, crop_tags=["cai_xanh"], score=0.8,
        retrieval_scope=scope,
    )


def test_fertilizer_question_rejects_unrelated_rain_cover_fact() -> None:
    assessment = ChatService._assess_v2_evidence(
        "Cải xanh 25 DAS có cần bón thêm phân vì trời mưa không?",
        [_chunk(text="Nên che vòm khi gieo trồng vào mùa mưa.")],
    )
    assert assessment.fact_retrieved is True
    assert assessment.topic_relevant is False
    assert assessment.evidence_sufficient is False
    assert assessment.advice_allowed is False
    assert "NO_TOPIC_RELEVANT_EVIDENCE" in assessment.reason_codes


def test_irrigation_amount_rejects_temperature_only_fact() -> None:
    assessment = ChatService._assess_v2_evidence(
        "Cải xanh 12 DAS cần tưới bao nhiêu lít nước?",
        [_chunk(text="Nhiệt độ thích hợp nằm trong khoảng 15 đến 25 độ C.")],
    )
    assert assessment.fact_retrieved is True
    assert assessment.topic_relevant is False
    assert assessment.evidence_sufficient is False
    assert assessment.advice_allowed is False


def test_negative_safety_clause_does_not_hijack_irrigation_intent() -> None:
    assessment = ChatService._assess_v2_evidence(
        "Ngày mai cải xanh có nên tưới không? Không tự ước lượng lượng nước khi thiếu dữ liệu đất.",
        [_chunk(text="Nếu đất ở vùng rễ đã khô thì cần tưới nước.", scope="v2:age_specific")],
    )
    assert assessment.requested_topics == ("irrigation",)
    assert assessment.topic_relevant is True
    assert assessment.evidence_sufficient is True
    assert assessment.advice_allowed is True


class _FactSession:
    def __init__(self, rows: list[object]):
        self.rows = rows

    def scalars(self, _query: object) -> SimpleNamespace:
        return SimpleNamespace(all=lambda: self.rows)


def test_decision_assessment_labels_general_temperature_as_reference_not_risk() -> None:
    service = object.__new__(ChatService)
    fact = SimpleNamespace(
        fact_id="fact-temperature",
        evidence_id="evidence-temperature",
        crop_id="xa_lach",
        production_system="upland",
        release_id="agro_v2_r1",
        age_basis=None,
        age_min_days=None,
        age_max_days=None,
        review_status="PUBLISHED",
        fact_payload={
            "fact_scope": "CROP_GENERAL",
            "weather_dimensions": ["temperature"],
            "measurements": [{"variable": "growth_temperature", "min": 15, "max": 25, "unit": "°C"}],
            "citation_locator": {"page": 25},
        },
    )
    service.session = _FactSession([fact])
    service.settings = SimpleNamespace(rag_v2_release_id="agro_v2_r1")
    chunk = SimpleNamespace(
        fact_ids=("fact-temperature",), chunk_id="fact-temperature", source_id="source-temperature"
    )
    decision = service._decision_assessment(
        ChatRequest(
            question="Xà lách 15 ngày có nóng không?", crop="xa_lach", crop_age_days=15,
            rag_version="v2", production_system="upland", age_basis="DAS",
        ),
        [
            WeatherEvidence(
                evidence_id="temperature", kind="temperature", label="Nhiệt độ",
                value=24.8, unit="°C", coverage="instant",
            )
        ],
        [chunk],
    )
    assert decision.basis == "reference_comparison"
    assert len(decision.reference_comparisons) == 1
    assert decision.reference_comparisons[0].relation == "within_reference"
    assert decision.evidence_backed_risks == []
    assert "không phải ngưỡng stress" in decision.summary


def test_v2_action_drops_llm_practical_check_not_present_in_exact_quote() -> None:
    service = object.__new__(ChatService)
    chunk = _chunk(
        text="Sau khi gieo hạt 2 ngày, đưa khay ra nắng nhẹ và tưới ẩm 2 lần/ngày.",
        scope="v2:age_specific",
    )
    candidate = GeneratedConditionalAction(
        condition="Sau khi gieo hạt 2 ngày",
        action="Đưa khay ra nắng nhẹ và tưới ẩm 2 lần/ngày.",
        reason="Giúp cây phát triển tối ưu.",
        practical_check="Sờ đất rồi tự điều chỉnh lượng nước.",
        source_ids=["source"],
        evidence_quotes=[GeneratedEvidenceQuote(citation_id="fact", quote=chunk.text)],
    )
    actions, _, _ = service._resolve_irrigation_actions([candidate], [chunk], "cai_xanh")
    assert len(actions) == 1
    assert actions[0].action == candidate.action
    assert actions[0].practical_check == ""
    assert "tối ưu" not in actions[0].reason


def test_general_temperature_reference_is_not_age_specific_advice() -> None:
    assessment = ChatService._assess_v2_evidence(
        "Xà lách 15 DAS có nguy cơ nắng nóng không?",
        [_chunk(text="Xà lách sinh trưởng tốt trong khoảng nhiệt độ 15 đến 25 độ C.")],
    )
    assert assessment.fact_retrieved is True
    assert assessment.topic_relevant is True
    assert assessment.evidence_sufficient is False
    assert assessment.advice_allowed is False
    assert "GENERAL_REFERENCE_ONLY" in assessment.reason_codes


def test_confirmed_stage_question_does_not_accept_general_fact_as_stage_evidence() -> None:
    assessment = ChatService._assess_v2_evidence(
        "Rau muống cạn 30 DAS đã 4-5 lá, có cần tỉa không?",
        [_chunk(text="Rau muống cạn có thể trồng trên luống cao vào mùa mưa.")],
    )
    assert assessment.topic_relevant is False
    assert assessment.advice_allowed is False


def test_llm_timeout_is_not_serialized_as_knowledge_unavailable() -> None:
    error = LLMUnavailableError("deadline", code="LLM_TIMEOUT")
    response = ChatResponse(
        conversation_id="test", status="unavailable", outcome_code=error.code,
        answer="timeout", weather=WeatherContextResponse(status="missing", limitations=[]),
    )
    assert response.outcome_code == "LLM_TIMEOUT"


def test_default_gemini_fallback_is_not_the_retired_25_flash_lite() -> None:
    settings = Settings(_env_file=None)
    assert "gemini-2.5-flash-lite" not in settings.gemini_models
    assert "gemini-3.5-flash-lite" in settings.gemini_models
