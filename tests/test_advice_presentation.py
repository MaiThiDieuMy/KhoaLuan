"""Presentation fixtures only; no live forecast, vector store, or Gemini call."""
from datetime import datetime, timedelta, timezone

from app.schemas.chat import ChatRequest, ChatResponse, ConditionalAction, WeatherEvidence
from app.schemas.weather import WeatherContextResponse
from app.services.chat.service import ChatService, LOCAL_TZ
from app.services.llm.gemini import GeneratedConditionalAction, GeneratedCropImplication, GeneratedEvidenceQuote, RequestUnderstanding
from app.services.rag.retrieval import RetrievedChunk


def test_explicit_compact_notes_remain_visible_without_changing_other_sections():
    from app.services.agronomy.presentation import render_sections
    sections=dict(main_answer='Chưa chốt lượng tưới.',
        reasons=['Tham khảo A [1].','Tham khảo B [2].'],notes=['Giới hạn A.','Giới hạn B.'],
        section_labels={'reasons':'Tham khảo chăm sóc'},compact_sections=['notes'])
    result=render_sections(sections)
    assert '• Tham khảo A [1].\n\n• Tham khảo B [2].' in result
    assert 'Lưu ý:\n• Giới hạn A.\n• Giới hạn B.' in result
    ordinary=render_sections({k:v for k,v in sections.items() if k!='compact_sections'})
    assert '• Giới hạn A.\n\n• Giới hạn B.' in ordinary


def test_aggregate_source_display_title_is_version_bound_and_keeps_original_metadata():
    from app.services.agronomy.presentation import display_source_title,render_sections
    from copy import deepcopy
    source=dict(source_id='source-34fc463dabda5dc4fd4db628',
        source_version_id='version-5bd253f7a8088bf44a43900b8df3b8b106e9148ebe7fb5d11c3abe37be967d5f',
        source_url='https://sonnmt.hungyen.gov.vn/ckfinder/userfiles/files/vanban/document.pdf',
        title='Quy trình kỹ thuật sản xuất cây rau cải cúc trên địa bàn tỉnh Hưng Yên',page_or_section='trang PDF 211')
    original=deepcopy(source)
    assert display_source_title(source)=='Tài liệu tổng hợp quy trình kỹ thuật cây trồng tại Hưng Yên'
    answer=render_sections(dict(main_answer='Tham khảo cải canh [1].',sources=[source]))
    assert 'Tài liệu tổng hợp' in answer and 'trang PDF 211' in answer and source['source_url'] in answer
    for field,value in [('source_id','different'),('source_version_id','different'),('source_url','https://example.org/other'),('title','Tên mới của tài liệu')]:
        changed=source|{field:value}
        assert display_source_title(changed)==changed['title']
    assert source==original


def _understanding() -> RequestUnderstanding:
    return RequestUnderstanding(intent="farm_support", start_date=datetime(2026, 10, 25).date())


def test_ngo_tomorrow_presentation_uses_place_date_weather_and_cited_crop_implication() -> None:
    service = object.__new__(ChatService)
    start = datetime(2026, 10, 24, 17, tzinfo=timezone.utc)
    evidence = [
        WeatherEvidence(evidence_id="t-07", kind="temperature", label="Nhiệt độ không khí", value=25.7, unit="°C", display_value="25,7 °C", valid_time=start + timedelta(hours=14), coverage="instant"),
        WeatherEvidence(evidence_id="t-13", kind="temperature", label="Nhiệt độ không khí", value=29.8, unit="°C", display_value="29,8 °C", valid_time=start + timedelta(hours=20), coverage="instant"),
    ]
    action = ConditionalAction(condition="đất vùng rễ đã khô", action="tưới theo hướng dẫn của tài liệu", reason="hướng dẫn khuyên chỉ tưới khi đất đã khô", practical_check="kiểm tra đất ở vùng rễ", source_ids=["source-1"])
    narrative = service._weather_narrative(evidence)
    summary = service._narrative_summary(
        ChatRequest(question="Ngày mai có cần tưới nước không?", crop="ngo", crop_age_days=12, location_label="Phường Hoài Nhơn, Tỉnh Gia Lai", latitude=14.5, longitude=109.0),
        _understanding(), start, start + timedelta(hours=24) - timedelta(microseconds=1), narrative, has_supported_action=True,
    )
    implication = service._crop_implication(ChatRequest(question="x", crop="ngo", crop_age_days=12, latitude=14.5, longitude=109.0), [action])
    assert "Hoài Nhơn" in summary and "25/10/2026" in summary and "ngò 12 ngày tuổi" in summary
    assert "25,7 °C" in narrative and "29,8 °C" in narrative and "mô hình" not in summary.casefold()
    assert implication and implication.source_ids == ["source-1"]


def test_partial_accumulation_is_explained_with_its_real_interval_not_apportioned() -> None:
    service = object.__new__(ChatService)
    evidence = [WeatherEvidence(
        evidence_id="tp", kind="precipitation", label="Mưa tích lũy (tp)", value=3.0, unit="kg m**-2",
        display_value="3 kg m**-2", interval_start=datetime(2026, 10, 24, 6, tzinfo=timezone.utc),
        interval_end=datetime(2026, 10, 24, 12, tzinfo=timezone.utc), coverage="partial_interval",
    )]
    narrative = service._weather_narrative(evidence)
    assert "cả khoảng nguồn" in narrative and "giao một phần" not in narrative
    assert "0," not in narrative


def test_no_rag_action_keeps_weather_story_without_inventing_crop_advice() -> None:
    service = object.__new__(ChatService)
    evidence = [WeatherEvidence(evidence_id="t", kind="temperature", label="Nhiệt độ không khí", value=28, unit="°C", display_value="28 °C", valid_time=datetime(2026, 10, 25, 6, tzinfo=timezone.utc), coverage="instant")]
    narrative = service._weather_narrative(evidence)
    summary = service._narrative_summary(ChatRequest(question="Chăm sóc cải xanh 3 ngày tới", crop="cai_xanh", crop_age_days=12, location_label="An Nhơn", latitude=14.5, longitude=109), _understanding(), datetime(2026, 10, 24, 17, tzinfo=timezone.utc), datetime(2026, 10, 27, 16, 59, tzinfo=timezone.utc), narrative, has_supported_action=False)
    assert "nhiệt độ" in narrative.casefold()
    assert service._crop_implication(ChatRequest(question="x", crop="cai_xanh", crop_age_days=12, latitude=14.5, longitude=109), []) is None
    assert "lít" not in summary and "giảm tưới" not in summary


def test_old_response_schema_gets_safe_empty_presentation_fields() -> None:
    response = ChatResponse.model_validate({
        "conversation_id": "old", "status": "answered", "answer": "Câu trả lời cũ", "weather": WeatherContextResponse(status="missing", limitations=[]).model_dump(),
    })
    assert response.weather_narrative == ""
    assert response.crop_implication is None


def _chunk(source_id: str, document_id: str, chunk_id: str, *, crop_tags: list[str], text: str = "Tưới khi đất khô.", retrieval_scope: str = "v1") -> RetrievedChunk:
    return RetrievedChunk(source_id=source_id, document_id=document_id, chunk_id=chunk_id, text=text, title="Tài liệu thử", source_org=None, source_url="https://example.test/source", published_date=None, page_or_section=None, crop_tags=crop_tags, score=0.8, retrieval_scope=retrieval_scope)


def test_customer_units_are_formatted_without_changing_forecast_rows() -> None:
    from app.schemas.weather import ForecastValueResponse

    point = datetime(2026, 10, 25, 6, tzinfo=timezone.utc)
    weather = WeatherContextResponse(status="available", coverage="complete", limitations=[], values=[
        ForecastValueResponse(target="10u", raw_value=0.7, corrected_value=0.7, unit="m s**-1", valid_time=point, interval_start=point, interval_end=point, lead_time_hours=1, quality_flags={}),
        ForecastValueResponse(target="10v", raw_value=0, corrected_value=0, unit="m s**-1", valid_time=point, interval_start=point, interval_end=point, lead_time_hours=1, quality_flags={}),
        ForecastValueResponse(target="tp", raw_value=0.8, corrected_value=0.8, unit="kg m**-2", valid_time=point, interval_start=point, interval_end=point + timedelta(hours=6), lead_time_hours=1, quality_flags={}),
        ForecastValueResponse(target="ssr", raw_value=20413.1, corrected_value=20413.1, unit="J m**-2", valid_time=point, interval_start=point, interval_end=point + timedelta(hours=6), lead_time_hours=1, quality_flags={}),
    ])
    evidence = ChatService._weather_evidence(weather)
    display = " ".join(item.display_value or "" for item in evidence)
    assert "m/s" in display and "0,8 mm" in display and "J/m²" in display
    assert "**" not in display
    assert weather.values[0].unit == "m s**-1" and weather.values[2].unit == "kg m**-2"


def test_ngo_rejects_maize_specific_action_but_keeps_general_source() -> None:
    service = object.__new__(ChatService)
    maize = _chunk("maize", "maize-document", "maize-chunk", crop_tags=["ngo"], text="Tưới nước cho cây ngô còn là cây con.")
    candidate = GeneratedConditionalAction(condition="cây ngô còn nhỏ", action="Tưới nước cho cây ngô.", reason="Nguồn nói về ngô.", practical_check="Theo dõi cây ngô.", source_ids=["maize"], evidence_quotes=[GeneratedEvidenceQuote(citation_id="maize", quote=maize.text)])
    actions, _, _ = service._resolve_irrigation_actions([candidate], [maize], "ngo")
    assert actions == []

    general = _chunk("general", "general-document", "general-chunk", crop_tags=[], text="Kiểm tra đất trước khi tưới.")
    general_candidate = GeneratedConditionalAction(condition="cần xác định tình trạng đất", action="Kiểm tra đất trước khi tưới.", reason="Đây là hướng dẫn chung.", practical_check="Quan sát vùng rễ.", source_ids=["general"], evidence_quotes=[GeneratedEvidenceQuote(citation_id="general", quote=general.text)])
    actions, _, _ = service._resolve_irrigation_actions([general_candidate], [general], "ngo")
    assert len(actions) == 1


def test_document_grouping_keeps_chunk_citations_and_distinguishes_same_title() -> None:
    first = _chunk("s1", "document-a", "chunk-a", crop_tags=["ngo"])
    second = _chunk("s2", "document-a", "chunk-b", crop_tags=["ngo"])
    third = _chunk("s3", "document-b", "chunk-c", crop_tags=["ngo"])
    sources = ChatService._sources([first, second, third])
    assert len(sources) == 2
    grouped = next(source for source in sources if source.document_id == "document-a")
    assert grouped.source_ids == ["s1", "s2"] and grouped.chunk_ids == ["chunk-a", "chunk-b"]
    assert {source.document_id for source in sources} == {"document-a", "document-b"}


def test_full_day_story_prefers_daytime_points_not_first_night_point() -> None:
    service = object.__new__(ChatService)
    base = datetime(2026, 10, 24, 18, tzinfo=timezone.utc)  # 01:00 Vietnam
    evidence = [
        WeatherEvidence(evidence_id="wind-night", kind="wind", label="Tốc độ gió", display_value="0,7 m/s", valid_time=base, coverage="instant"),
        WeatherEvidence(evidence_id="wind-day", kind="wind", label="Tốc độ gió", display_value="2,1 m/s", valid_time=base + timedelta(hours=12), coverage="instant"),
        WeatherEvidence(evidence_id="temp-day", kind="temperature", label="Nhiệt độ không khí", display_value="27 °C", valid_time=base + timedelta(hours=6), coverage="instant"),
        WeatherEvidence(evidence_id="temp-late", kind="temperature", label="Nhiệt độ không khí", display_value="30 °C", valid_time=base + timedelta(hours=12), coverage="instant"),
    ]
    narrative = service._weather_narrative(evidence, "Ngày mai có cần tưới không?")
    assert "2,1 m/s" in narrative and "0,7 m/s" not in narrative
    assert "thấp nhất" not in narrative and "cao nhất" not in narrative


def test_crop_implication_can_be_shown_without_an_action_when_its_quote_is_valid() -> None:
    service = object.__new__(ChatService)
    chunk = _chunk("general", "document-general", "chunk-general", crop_tags=[], text="Kiểm tra đất trước khi tưới.")
    implication = GeneratedCropImplication(
        text="Với ngò, cần kiểm tra đất trước khi quyết định tưới.",
        source_ids=["general"],
        evidence_quotes=[GeneratedEvidenceQuote(citation_id="general", quote=chunk.text)],
    )
    resolved, chunks = service._resolve_crop_implication(implication, [chunk], "ngo")
    assert resolved and resolved.source_ids == ["general"] and [item.chunk_id for item in chunks] == ["chunk-general"]


def test_v2_general_fact_is_quote_only_context_and_cannot_authorize_irrigation() -> None:
    service = object.__new__(ChatService)
    chunk = _chunk(
        "general", "document-general", "chunk-general", crop_tags=["cai_xanh"],
        text="Cải xanh có thể gieo trồng quanh năm. Nên áp dụng biện pháp che vòm nilon khi gieo trồng vào mùa mưa.",
        retrieval_scope="v2:crop_general",
    )
    action = GeneratedConditionalAction(
        condition="đất khô", action="Tưới nước cho cải xanh.", reason="Cải xanh cần đủ ẩm.", practical_check="Kiểm tra đất.",
        source_ids=["general"], evidence_quotes=[GeneratedEvidenceQuote(citation_id="chunk-general", quote="Cải xanh có thể gieo trồng quanh năm.")],
    )
    actions, _, _ = service._resolve_irrigation_actions([action], [chunk], "cai_xanh")
    assert actions == []

    implication = GeneratedCropImplication(
        text="Cải xanh cần duy trì độ ẩm.", source_ids=["general"],
        evidence_quotes=[GeneratedEvidenceQuote(citation_id="chunk-general", quote="Cải xanh có thể gieo trồng quanh năm.")],
    )
    resolved, _ = service._resolve_crop_implication(implication, [chunk], "cai_xanh")
    assert resolved and "không phải ngưỡng theo tuổi" in resolved.text
    assert "Cải xanh có thể gieo trồng quanh năm." in resolved.text and "cần duy trì độ ẩm" not in resolved.text


def test_full_day_fixture_keeps_weather_story_when_no_rag_action_and_sums_only_contiguous_full_rain_intervals() -> None:
    service = object.__new__(ChatService)
    # Local Vietnam times 01:00, 07:00, 13:00, 19:00 on 25/10/2026.
    first = datetime(2026, 10, 24, 18, tzinfo=timezone.utc)
    evidence: list[WeatherEvidence] = []
    for offset, temperature, humidity, wind in ((0, "24,5 °C", "90,4 %", "0,7 m/s"), (6, "25,7 °C", "85,7 %", "0,7 m/s"), (12, "29,8 °C", "70,3 %", "2,6 m/s"), (18, "26,2 °C", "86,9 %", "0,9 m/s")):
        moment = first + timedelta(hours=offset)
        evidence.extend([
            WeatherEvidence(evidence_id=f"t-{offset}", kind="temperature", label="Nhiệt độ không khí", display_value=temperature, valid_time=moment, coverage="instant"),
            WeatherEvidence(evidence_id=f"rh-{offset}", kind="humidity", label="Độ ẩm không khí", display_value=humidity, valid_time=moment, coverage="instant"),
            WeatherEvidence(evidence_id=f"wind-{offset}", kind="wind", label="Tốc độ gió", display_value=wind, valid_time=moment, coverage="instant"),
        ])
    for start_offset, amount in ((0, 0.6), (6, 0.9), (12, 0.9)):
        start = first + timedelta(hours=start_offset)
        evidence.append(WeatherEvidence(evidence_id=f"rain-{start_offset}", kind="precipitation", label="Mưa tích lũy", value=amount, unit="mm", display_value=f"{str(amount).replace('.', ',')} mm", interval_start=start, interval_end=start + timedelta(hours=6), coverage="full_interval"))
    narrative = service._weather_narrative(evidence, "Ngày mai có cần tưới nước không?", location_label="Hoài Nhơn, Gia Lai", period_label="ngày 25/10/2026")
    summary = service._narrative_summary(ChatRequest(question="Ngày mai có cần tưới nước không?", crop="ngo", crop_age_days=12, latitude=14.5, longitude=109), _understanding(), first, first + timedelta(days=1), narrative, has_supported_action=False)
    assert "Ở Hoài Nhơn, ngày 25/10/2026" in narrative
    assert "buổi sáng nhiệt độ 25,7 °C" in narrative
    assert "buổi chiều nhiệt độ 29,8 °C" in narrative
    assert "buổi tối nhiệt độ 26,2 °C" in narrative
    assert "tổng 2,4 mm từ 01:00 đến 19:00 ngày 25/10" in narrative
    assert "cả ngày" not in narrative and "chưa có tài liệu đủ sát" not in summary


def test_unknown_soil_state_keeps_a_source_supported_conditional_branch_without_claiming_it_is_current() -> None:
    service = object.__new__(ChatService)
    source = _chunk(
        "soil-source", "soil-document", "soil-chunk", crop_tags=[],
        text="Nếu đất ở vùng rễ đã khô, tưới theo hướng dẫn để cây nhận nước.",
    )
    candidate = GeneratedConditionalAction(
        condition="đất ở vùng rễ đã khô",
        action="tưới theo hướng dẫn của tài liệu.",
        reason="Nguồn chỉ dẫn thao tác khi đất ở vùng rễ đã khô.",
        practical_check="chỉ áp dụng khi nhận biết đất đã khô.",
        source_ids=["soil-source"],
        evidence_quotes=[GeneratedEvidenceQuote(citation_id="soil-chunk", quote=source.text)],
    )
    actions, source_ids, chunks = service._resolve_irrigation_actions([candidate], [source], "ngo")
    assert len(actions) == 1 and actions[0].condition == "đất ở vùng rễ đã khô"
    assert source_ids == ["soil-source"] and [chunk.chunk_id for chunk in chunks] == ["soil-chunk"]
    assert "là khô" not in actions[0].action and "lít" not in actions[0].action


def test_context_excludes_soil_inputs_and_soil_condition_branches() -> None:
    service = object.__new__(ChatService)
    weather = WeatherContextResponse(status="available", coverage="complete", limitations=[])
    context = service._build_context(
        ChatRequest(question="Ngày mai có cần tưới không?", crop="ngo", crop_age_days=12, latitude=14.5, longitude=109),
        _understanding(), weather, [], [],
    )
    assert "Soil inputs and irrigation history are excluded" in context
    assert "Never request them or introduce soil-state branches" in context


def test_daily_weather_brief_regression_sums_only_29_mm_for_the_contiguous_0100_to_1900_intervals() -> None:
    service = object.__new__(ChatService)
    first = datetime(2026, 10, 25, 18, tzinfo=timezone.utc)  # 01:00 on 26/10 Vietnam
    evidence: list[WeatherEvidence] = []
    for offset, temperature, humidity in ((6, "24,9 °C", "90,7 %"), (12, "29,3 °C", "69,5 %"), (18, "25,8 °C", "86,8 %")):
        moment = first + timedelta(hours=offset)
        evidence.extend([
            WeatherEvidence(evidence_id=f"temp-{offset}", kind="temperature", label="Nhiệt độ không khí", display_value=temperature, valid_time=moment, coverage="instant"),
            WeatherEvidence(evidence_id=f"humidity-{offset}", kind="humidity", label="Độ ẩm không khí", display_value=humidity, valid_time=moment, coverage="instant"),
        ])
    for offset, amount, coverage in ((0, 0.6, "full_interval"), (6, 1.2, "full_interval"), (12, 1.1, "full_interval"), (18, 3.6, "partial_interval")):
        start = first + timedelta(hours=offset)
        evidence.append(WeatherEvidence(evidence_id=f"rain-{offset}", kind="precipitation", label="Mưa tích lũy", value=amount, unit="mm", display_value=f"{str(amount).replace('.', ',')} mm", interval_start=start, interval_end=start + timedelta(hours=6), coverage=coverage))
    narrative = service._weather_narrative(evidence, "Ngày mai có cần tưới nước không?", location_label="Hoài Nhơn", period_label="ngày 26/10/2026")
    assert "buổi sáng" in narrative and "buổi chiều" in narrative and "buổi tối" in narrative
    assert "tổng 2,9 mm từ 01:00 đến 19:00 ngày 26/10" in narrative
    assert "3,6 mm" not in narrative and "cả ngày" not in narrative
