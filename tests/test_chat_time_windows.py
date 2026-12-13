import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import Message
from app.schemas.chat import ChatRequest, DecisionAssessment
from app.schemas.hourly_weather import HourlyWeatherContextResponse, HourlyWeatherPoint
from app.schemas.weather import ForecastValueResponse, WeatherContextResponse
from app.services.chat.service import ChatService, LOCAL_TZ
from app.services.llm.gemini import GeneratedConditionalAction, GeneratedEvidenceQuote, RequestUnderstanding
from app.services.rag.retrieval import RetrievedChunk


def _synthetic_chunk(source_id: str, chunk_id: str, text: str) -> RetrievedChunk:
    """Regression fixture only; it is not a repository document."""
    return RetrievedChunk(
        source_id=source_id,
        document_id=f"document-{source_id}",
        chunk_id=chunk_id,
        text=text,
        title="Nguồn giả lập cho hồi quy",
        source_org=None,
        source_url=None,
        published_date=None,
        page_or_section=None,
        crop_tags=["ngo"],
        score=0.9,
    )


@pytest.mark.parametrize('age', ['15 ngày sau gieo','7 ngày sau cấy','15 ngay sau gieo','15 ngày tuổi','15 DAS'])
def test_crop_age_is_not_the_forecast_horizon(age):
    reference=datetime(2026,12,11,10,tzinfo=LOCAL_TZ)
    parsed=ChatService._local_understanding(f'Cải xanh đang {age}, ngày mai có cần tưới không?',reference,
        afternoon_start_hour=12,afternoon_end_hour=18)
    assert parsed.start_date==parsed.end_date==(reference+timedelta(days=1)).date()


def test_explicit_forecast_horizon_survives_crop_age_removal():
    reference=datetime(2026,12,11,10,tzinfo=LOCAL_TZ)
    parsed=ChatService._local_understanding('Cải xanh 7 ngày sau gieo, dự báo 15 ngày tới có mưa không?',reference,
        afternoon_start_hour=12,afternoon_end_hour=18)
    assert parsed.start_date==reference.date() and parsed.end_date==(reference+timedelta(days=14)).date()


def test_chieu_nay_uses_the_configured_local_afternoon_not_default_days() -> None:
    reference = datetime(2026, 10, 24, 10, 30, tzinfo=LOCAL_TZ)
    understanding = ChatService._local_understanding(
        "Chiều nay có cần tưới nước không?",
        reference,
        afternoon_start_hour=12,
        afternoon_end_hour=18,
    )
    start, end, notes = ChatService._normalize_period(
        understanding,
        reference_time=reference,
        default_weather_days=3,
    )

    assert understanding.time_label == "Chiều nay (12:00–18:00, giờ Việt Nam)"
    assert not understanding.period_is_past
    assert start == datetime(2026, 10, 24, 5, tzinfo=timezone.utc)
    assert end == datetime(2026, 10, 24, 11, tzinfo=timezone.utc)
    assert notes == []


def test_tomorrow_day_window_includes_all_twenty_four_accumulation_intervals() -> None:
    reference = datetime(2026, 11, 16, 8, tzinfo=LOCAL_TZ)
    parsed = ChatService._local_understanding("Ngày mai có nên tưới?", reference,
        afternoon_start_hour=12, afternoon_end_hour=18)
    start, end, _ = ChatService._normalize_period(parsed, reference_time=reference, default_weather_days=3)
    assert start.astimezone(LOCAL_TZ) == datetime(2026, 11, 17, 0, tzinfo=LOCAL_TZ)
    assert end.astimezone(LOCAL_TZ) == datetime(2026, 11, 18, 0, tzinfo=LOCAL_TZ)
    assert end - start == timedelta(hours=24)


@pytest.mark.parametrize('question,left,right',[
    ('Tưới từ 22 giờ ngày mai đến 2 giờ ngày kế tiếp?',(3,22,0),(4,2,0)),
    ('Phun từ 22h ngày mai đến 2h ngày tiếp theo?',(3,22,0),(4,2,0)),
    ('Bón từ 22:30 ngày mai đến 02:15 hôm sau?',(3,22,30),(4,2,15)),
    ('Gieo từ 6 giờ hôm nay đến 8 giờ ngày mai?',(2,6,0),(3,8,0)),
    ('Thu từ 22 giờ ngày kia đến 2 giờ ngày kế tiếp?',(4,22,0),(5,2,0)),
    ('Từ 23 giờ ngày 03/12 đến 2 giờ ngày 04/12 có mưa không?',(3,23,0),(4,2,0)),
    ('Từ 23 giờ ngày 03/12 đến 23 giờ ngày 04/12 có mưa không?',(3,23,0),(4,23,0)),
])
def test_clocks_separated_by_dates_keep_each_endpoint(question,left,right):
    reference=datetime(2026,12,2,11,42,tzinfo=LOCAL_TZ)
    parsed=ChatService._local_understanding(question,reference,afternoon_start_hour=12,afternoon_end_hour=18)
    start,end,_=ChatService._normalize_period(parsed,reference_time=reference,default_weather_days=3)
    assert start.astimezone(LOCAL_TZ)==datetime(2026,12,*left,tzinfo=LOCAL_TZ)
    assert end.astimezone(LOCAL_TZ)==datetime(2026,12,*right,tzinfo=LOCAL_TZ)


def test_written_midnight_range_takes_precedence_over_conflicting_chart_selection():
    reference=datetime(2026,12,2,11,tzinfo=LOCAL_TZ)
    request=ChatRequest(question='Tưới từ 22 giờ ngày mai đến 2 giờ ngày kế tiếp?',
        dashboard_window={'start':'2026-12-02T00:00:00+07:00','end':'2026-12-02T06:00:00+07:00'})
    parsed=ChatService._local_understanding(request.question,reference,afternoon_start_hour=12,afternoon_end_hour=18)
    assert ChatService._apply_dashboard_window(request,parsed,reference) is None
    assert parsed.time_start==datetime(2026,12,3,22,tzinfo=LOCAL_TZ)
    assert parsed.time_end==datetime(2026,12,4,2,tzinfo=LOCAL_TZ)


def test_chieu_nay_accepts_common_chieu_nay_spelling() -> None:
    reference = datetime(2026, 10, 24, 10, 30, tzinfo=LOCAL_TZ)
    understanding = ChatService._local_understanding(
        "chiều này có cần tưới nước không",
        reference,
        afternoon_start_hour=12,
        afternoon_end_hour=18,
    )

    assert understanding.time_start == datetime(2026, 10, 24, 12, tzinfo=LOCAL_TZ)
    assert understanding.time_end == datetime(2026, 10, 24, 18, tzinfo=LOCAL_TZ)


def test_chieu_nay_after_the_configured_end_is_not_silently_moved_to_tomorrow() -> None:
    reference = datetime(2026, 10, 24, 19, 0, tzinfo=LOCAL_TZ)
    understanding = ChatService._local_understanding(
        "Chiều nay có cần tưới nước không?",
        reference,
        afternoon_start_hour=12,
        afternoon_end_hour=18,
    )

    assert understanding.period_is_past
    assert understanding.time_start.date() == reference.date()
    assert understanding.time_end.date() == reference.date()


def test_dashboard_window_supplies_omitted_period_and_keeps_utc_boundaries() -> None:
    request = ChatRequest(
        question="Khoảng đang xem có cần chú ý gì?",
        crop="ngo",
        crop_age_days=12,
        growth_stage="cây con",
        latitude=14.5,
        longitude=109.0,
        dashboard_window={
            "start": "2026-10-24T05:00:00Z",
            "end": "2026-10-24T11:00:00Z",
            "label": "Khoảng biểu đồ đã chọn",
            "timezone": "Asia/Ho_Chi_Minh",
        },
    )
    selected = ChatService._apply_dashboard_window(
        request,
        RequestUnderstanding(intent="farm_support", time_label="Ngày mai"),
        datetime(2026, 10, 24, 4, tzinfo=timezone.utc),
    )

    assert selected is not None
    assert selected.time_start == datetime(2026, 10, 24, 5, tzinfo=timezone.utc)
    assert selected.time_end == datetime(2026, 10, 24, 11, tzinfo=timezone.utc)
    assert selected.time_label == "Khoảng biểu đồ đã chọn"
    assert not selected.period_is_past


def test_dashboard_window_rejects_timezone_less_or_oversized_ranges() -> None:
    for window in [
        {"start": "2026-10-24T12:00:00", "end": "2026-10-24T18:00:00"},
        {"start": "2026-10-01T00:00:00Z", "end": "2026-10-17T00:00:00Z"},
    ]:
        try:
            ChatRequest(question="Khoảng này thế nào?", dashboard_window=window)
        except ValidationError:
            continue
        raise AssertionError("Dashboard window without a timezone or over 15 days must be rejected.")


def test_dashboard_window_is_json_serializable_when_chat_persists_user_message(monkeypatch) -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    class MessagePersisted(Exception):
        pass

    try:
        with Session(engine) as session:
            service = ChatService(session)
            service.settings = SimpleNamespace(rag_v2_enabled=True)
            original_add_message = service.conversations.add_message

            def stop_after_persisting(*args, **kwargs):
                original_add_message(*args, **kwargs)
                raise MessagePersisted

            monkeypatch.setattr(service.conversations, "add_message", stop_after_persisting)
            request = ChatRequest(
                question="Ngày mai có mưa không?", crop="cai_xanh", crop_age_days=12,
                rag_version="v2", advisory_usage_mode="published", production_system="upland", age_basis="DAS",
                latitude=13.795775, longitude=109.171601,
                dashboard_window={"start": "2026-11-14T15:00:00+07:00", "end": "2026-11-14T21:00:00+07:00"},
            )

            with pytest.raises(MessagePersisted):
                asyncio.run(service.respond(request))

            message = session.scalar(select(Message))
            assert message is not None
            assert message.message_metadata["dashboard_window"]["start"] == "2026-11-14T08:00:00Z"
            assert message.message_metadata["crop_age_days"] == 12
    finally:
        engine.dispose()


def test_hourly_context_is_missing_rather_than_reused_for_an_out_of_horizon_dashboard_window() -> None:
    reference = datetime(2026, 10, 24, 0, tzinfo=timezone.utc)

    assert ChatService._hourly_hours_for_window(
        datetime(2026, 10, 27, 0, tzinfo=timezone.utc), reference, 168
    ) == 73  # points 0..72 include the selected end; 72 points stop at hour 71
    assert ChatService._hourly_hours_for_window(
        datetime(2026, 11, 8, 0, tzinfo=timezone.utc), reference, 168
    ) is None


def test_dashboard_chat_context_keeps_growth_stage_and_server_weather_provenance() -> None:
    service = object.__new__(ChatService)
    instant = datetime(2026, 10, 24, 6, tzinfo=timezone.utc)
    weather = WeatherContextResponse(
        status="partial",
        coverage="partial",
        limitations=["Forecast thiếu một số biến dự kiến."],
        source="ecmwf_open_data_ifs_control",
        run_time=instant,
        model_version="weather-mos-v8",
        values=[ForecastValueResponse(
            target="2t", raw_value=300.0, corrected_value=300.5, unit="K",
            valid_time=instant, interval_start=instant, interval_end=instant,
            lead_time_hours=18, quality_flags={"physical_constraint_applied": True},
        )],
    )
    request = ChatRequest(
        question="Khoảng biểu đồ này có gì đáng chú ý?", crop="ngo", crop_age_days=12,
        growth_stage="cây con", latitude=14.5, longitude=109.0,
        dashboard_window={"start": "2026-10-24T05:00:00Z", "end": "2026-10-24T11:00:00Z"},
    )
    context = service._build_context(
        request,
        RequestUnderstanding(intent="farm_support", time_label="Khoảng biểu đồ"),
        weather,
        service._weather_evidence(weather),
        [],
    )

    assert "growth_stage=cây con" in context
    assert "FORECAST PROVENANCE AND QUALITY FLAGS" in context
    assert "ecmwf_open_data_ifs_control" in context
    assert "physical_constraint_applied" in context


def test_irrigation_fallback_does_not_apply_rainy_season_source_without_confirmation() -> None:
    reference = datetime(2026, 10, 24, 10, 30, tzinfo=LOCAL_TZ)
    understanding = ChatService._local_understanding(
        "Chiều nay có cần tưới nước không?",
        reference,
        afternoon_start_hour=12,
        afternoon_end_hour=18,
    )
    service = object.__new__(ChatService)
    weather = WeatherContextResponse(
        status="partial",
        coverage="partial",
        limitations=[],
        grid_latitude=14.5,
        grid_longitude=109.0,
        distance_km=3.668,
    )
    chunk = RetrievedChunk(
        source_id="source-1",
        document_id="document-1",
        chunk_id="chunk-1",
        text="Trong mùa mưa có thể giảm số lần tưới và cần làm giàn che.",
        title="Hướng dẫn ngò",
        source_org=None,
        source_url=None,
        published_date=None,
        page_or_section=None,
        crop_tags=["ngo"],
        score=0.8,
    )
    response = service._irrigation_fallback_response(
        ChatRequest(
            question="Chiều nay có cần tưới nước không?",
            crop="ngo",
            location_label="Phường Hoài Nhơn",
            latitude=14.501588,
            longitude=109.0340344,
        ),
        "conversation-1",
        understanding,
        weather,
        datetime(2026, 10, 24, 5, tzinfo=timezone.utc),
        datetime(2026, 10, 24, 11, tzinfo=timezone.utc),
        [chunk],
    )

    assert response.status == "answered"
    assert "không có chỉ số forecast phù hợp" in response.answer
    assert "guard" not in response.summary.casefold()
    assert "rag" not in response.summary.casefold()
    assert "không dùng riêng hướng dẫn" not in response.summary.casefold()
    assert response.follow_up_question is None
    assert response.missing_information == []
    assert response.sources == []
    assert response.conditional_actions == []
    assert any("điều kiện mùa đó" in limitation for limitation in response.limitations)
    assert any(item.kind == "humidity" and item.availability == "missing" for item in response.weather_evidence)


def test_irrigation_fallback_marks_missing_forecast_without_turning_soil_into_a_blocker() -> None:
    service = object.__new__(ChatService)
    understanding = ChatService._local_understanding(
        "Chiều nay có cần tưới nước cho ngò không?",
        datetime(2026, 10, 24, 10, 30, tzinfo=LOCAL_TZ),
        afternoon_start_hour=12,
        afternoon_end_hour=18,
    )
    weather = WeatherContextResponse(
        status="missing",
        coverage="none",
        limitations=["Không có forecast khớp khoảng hỏi."],
    )
    chunk = RetrievedChunk(
        source_id="source-1", document_id="document-1", chunk_id="chunk-1",
        text="Trong mùa mưa có thể giảm số lần tưới.", title="Hướng dẫn ngò",
        source_org=None, source_url=None, published_date=None, page_or_section=None,
        crop_tags=["ngo"], score=0.8,
    )
    response = service._irrigation_fallback_response(
        ChatRequest(question="Chiều nay có cần tưới nước cho ngò không?", crop="ngo", latitude=14.5, longitude=109.0),
        "conversation-1", understanding, weather,
        datetime(2026, 10, 24, 5, tzinfo=timezone.utc), datetime(2026, 10, 24, 11, tzinfo=timezone.utc), [chunk],
    )

    assert "không có chỉ số forecast phù hợp" in response.summary
    assert response.status == "answered"
    assert response.conditional_actions == []
    assert response.sources == []
    assert response.follow_up_question is None
    assert response.missing_information == []
    assert "Không có forecast khớp khoảng hỏi." in response.limitations
    assert any("điều kiện mùa đó" in limitation for limitation in response.limitations)


def test_irrigation_fallback_does_not_invent_action_when_rag_is_missing() -> None:
    service = object.__new__(ChatService)
    understanding = ChatService._local_understanding(
        "Chiều nay có cần tưới nước cho ngò không?",
        datetime(2026, 10, 24, 10, 30, tzinfo=LOCAL_TZ),
        afternoon_start_hour=12,
        afternoon_end_hour=18,
    )
    weather = WeatherContextResponse(status="partial", coverage="partial", limitations=["Forecast chỉ có một phần biến."])
    response = service._irrigation_fallback_response(
        ChatRequest(question="Chiều nay có cần tưới nước cho ngò không?", crop="ngo", latitude=14.5, longitude=109.0),
        "conversation-1", understanding, weather,
        datetime(2026, 10, 24, 5, tzinfo=timezone.utc), datetime(2026, 10, 24, 11, tzinfo=timezone.utc), [],
    )

    assert response.status == "answered"
    assert response.conditional_actions == []
    assert response.sources == []
    assert response.follow_up_question is None
    assert any("Chưa có hướng dẫn chăm sóc" in limitation for limitation in response.limitations)


def test_rainy_season_source_cannot_support_today_action_even_when_candidate_cites_it() -> None:
    """Synthetic fixture: daily rain and a rainy season are deliberately distinct."""
    service = object.__new__(ChatService)
    seasonal = RetrievedChunk(
        source_id="seasonal-source", document_id="document-1", chunk_id="chunk-1",
        text="Trong mùa mưa có thể giảm số lần tưới.", title="Nguồn theo mùa",
        source_org=None, source_url=None, published_date=None, page_or_section=None,
        crop_tags=["ngo"], score=0.9,
    )
    candidate = GeneratedConditionalAction(
        condition="Chiều nay có mưa dự báo", action="Giảm số lần tưới.",
        reason="Nguồn nói có thể giảm tưới trong mùa mưa.",
        practical_check="Theo dõi vườn.", source_ids=["seasonal-source"],
    )

    candidate.evidence_quotes = [GeneratedEvidenceQuote(citation_id="seasonal-source", quote=seasonal.text)]
    actions, source_ids, chunks = service._resolve_irrigation_actions([candidate], [seasonal])

    assert actions == []
    assert source_ids == []
    assert chunks == []


def test_context_distinguishes_precipitation_forecast_from_rainy_season_source() -> None:
    """Synthetic fixture: this verifies context semantics, not a live forecast."""
    service = object.__new__(ChatService)
    start = datetime(2026, 10, 24, 5, tzinfo=timezone.utc)
    weather = WeatherContextResponse(
        status="partial", coverage="partial", limitations=[], requested_start=start, requested_end=start.replace(hour=11),
        values=[
            ForecastValueResponse(
                target="tp", raw_value=2.0, corrected_value=2.0, unit="kg m**-2",
                valid_time=start.replace(hour=6), interval_start=start.replace(hour=0), interval_end=start.replace(hour=6),
                lead_time_hours=18, quality_flags={},
            )
        ],
    )
    seasonal = RetrievedChunk(
        source_id="seasonal-source", document_id="document-1", chunk_id="chunk-1",
        text="Trong mùa mưa có thể giảm số lần tưới.", title="Nguồn theo mùa",
        source_org=None, source_url=None, published_date=None, page_or_section=None,
        crop_tags=["ngo"], score=0.9,
    )
    context = service._build_context(
        ChatRequest(question="Chiều nay có cần tưới không?", crop="ngo", crop_age_days=12, latitude=14.5, longitude=109.0),
        RequestUnderstanding(intent="farm_support", time_label="Chiều nay"),
        weather,
        service._weather_evidence(weather),
        [seasonal],
    )

    assert "A precipitation forecast confirms only the listed forecast interval" in context
    assert "EVIDENCE RULE: Cite a complete sentence or bullet verbatim" in context


def test_directly_applicable_source_can_supply_action_without_soil_follow_up() -> None:
    """Synthetic RAG fixture, not a claim about the repository's current corpus."""
    service = object.__new__(ChatService)
    direct = RetrievedChunk(
        source_id="direct-source", document_id="document-2", chunk_id="chunk-2",
        text="Khi điều kiện nêu trong hướng dẫn được xác nhận, thực hiện thao tác đã nêu.",
        title="Nguồn giả lập dùng cho hồi quy", source_org=None, source_url=None,
        published_date=None, page_or_section=None, crop_tags=["ngo"], score=0.9,
    )
    candidate = GeneratedConditionalAction(
        condition="Điều kiện trong forecast và tài liệu đều đã được xác nhận", action="Thực hiện thao tác đã nêu.",
        reason="Nguồn mô tả đúng điều kiện và thao tác.", practical_check="Kiểm tra lại điều kiện đã nêu.",
        source_ids=["direct-source"],
    )

    candidate.evidence_quotes = [GeneratedEvidenceQuote(citation_id="direct-source", quote=direct.text)]
    actions, source_ids, chunks = service._resolve_irrigation_actions([candidate], [direct])

    assert len(actions) == 1
    assert source_ids == ["direct-source"]
    assert [chunk.chunk_id for chunk in chunks] == ["chunk-2"]
    assert "đất" not in actions[0].practical_check.casefold()


def test_crop_age_is_required_but_soil_details_are_not() -> None:
    request = ChatRequest(question="Có cần tưới không?", crop="ngo", latitude=14.5, longitude=109.0)
    assert ChatService._required_missing(request) == ["Cần cung cấp tuổi cây."]
    assert ChatService._required_missing(
        ChatRequest(question="Có cần tưới không?", crop="ngo", crop_age_days=12, latitude=14.5, longitude=109.0)
    ) == []


def test_weather_evidence_derives_relative_humidity_from_temperature_and_dew_point_not_soil_moisture() -> None:
    instant = datetime(2026, 10, 24, 6, tzinfo=timezone.utc)
    weather = WeatherContextResponse(
        status="partial",
        coverage="partial",
        limitations=[],
        values=[
            ForecastValueResponse(target="2t", raw_value=300.0, corrected_value=300.0, unit="K", valid_time=instant, interval_start=instant, interval_end=instant, lead_time_hours=18, quality_flags={}),
            ForecastValueResponse(target="2d", raw_value=294.0, corrected_value=294.0, unit="K", valid_time=instant, interval_start=instant, interval_end=instant, lead_time_hours=18, quality_flags={}),
            ForecastValueResponse(target="10u", raw_value=3.0, corrected_value=3.0, unit="m s**-1", valid_time=instant, interval_start=instant, interval_end=instant, lead_time_hours=18, quality_flags={}),
            ForecastValueResponse(target="10v", raw_value=4.0, corrected_value=4.0, unit="m s**-1", valid_time=instant, interval_start=instant, interval_end=instant, lead_time_hours=18, quality_flags={}),
        ],
    )

    evidence = ChatService._weather_evidence(weather)
    by_kind = {item.kind: item for item in evidence}

    assert by_kind["temperature"].display_value == "26,9 °C"
    assert by_kind["humidity"].availability == "available"
    assert by_kind["humidity"].origin == "derived_from_corrected_model"
    assert "Magnus" in by_kind["humidity"].calculation
    assert "độ ẩm đất" in by_kind["humidity"].interpretation
    assert by_kind["wind"].display_value == "5 m/s"


def test_weather_evidence_keeps_partial_precipitation_intervals_without_summing_or_apportioning() -> None:
    start = datetime(2026, 10, 24, 5, tzinfo=timezone.utc)
    weather = WeatherContextResponse(
        status="partial",
        coverage="partial",
        limitations=[],
        requested_start=start,
        requested_end=start.replace(hour=11),
        values=[
            ForecastValueResponse(target="tp", raw_value=2.0, corrected_value=2.0, unit="kg m**-2", valid_time=start.replace(hour=6), interval_start=start.replace(hour=0), interval_end=start.replace(hour=6), lead_time_hours=18, quality_flags={}),
            ForecastValueResponse(target="tp", raw_value=3.0, corrected_value=3.0, unit="kg m**-2", valid_time=start.replace(hour=12), interval_start=start.replace(hour=6), interval_end=start.replace(hour=12), lead_time_hours=24, quality_flags={}),
        ],
    )

    evidence = ChatService._weather_evidence(weather)
    precipitation = [item for item in evidence if item.kind == "precipitation"]

    assert len(precipitation) == 2
    assert all(item.availability == "available" for item in precipitation)
    assert all(item.coverage == "partial_interval" for item in precipitation)
    assert [item.value for item in precipitation] == [2.0, 3.0]
    assert [item.overlap_fraction for item in precipitation] == [1 / 6, 5 / 6]
    assert all("không được chia tỷ lệ" in item.interpretation for item in precipitation)


def test_solar_explanation_keeps_net_energy_units_and_full_interval_without_a_shading_decision():
    start=datetime(2026,10,24,5,tzinfo=timezone.utc)
    item=ForecastValueResponse(target='ssr',raw_value=60.,corrected_value=60.,unit='J m**-2',
        valid_time=start.replace(hour=6),interval_start=start.replace(hour=0),
        interval_end=start.replace(hour=6),lead_time_hours=6,quality_flags={})
    weather=WeatherContextResponse(status='partial',limitations=[],requested_start=start,
        requested_end=start.replace(hour=7),values=[item])
    solar=next(r for r in ChatService._weather_evidence(weather) if r.target=='ssr')
    assert solar.value==60. and solar.unit=='J/m²'
    assert solar.interval_start==item.interval_start and solar.interval_end==item.interval_end
    assert solar.coverage=='partial_interval' and 'không được chia tỷ lệ' in solar.interpretation
    assert 'trừ phần phản xạ' in solar.interpretation and 'không phải phần trăm' in solar.interpretation
    assert 'chưa đủ để kết luận' in solar.interpretation
    assert all(t not in solar.interpretation for t in ('nắng gắt','phải che','nên tưới'))


def test_mixed_chunk_keeps_independent_instruction_but_rejects_seasonal_clause() -> None:
    """Synthetic fixture: one chunk deliberately has two independently scoped bullets."""
    service = object.__new__(ChatService)
    mixed = _synthetic_chunk(
        "mixed-source",
        "mixed-chunk",
        "Trong mùa mưa có thể giảm số lần tưới.\nKhi vừa bón thúc, tưới rửa bằng nước ngay.",
    )
    independent = GeneratedConditionalAction(
        condition="Vừa bón thúc theo đúng hướng dẫn",
        action="Tưới rửa bằng nước ngay.",
        reason="Đây là thao tác được nêu riêng sau khi bón thúc.",
        practical_check="Chỉ thực hiện sau lần bón thúc.",
        source_ids=["mixed-source"],
        evidence_quotes=[GeneratedEvidenceQuote(
            citation_id="mixed-chunk",
            quote="Khi vừa bón thúc, tưới rửa bằng nước ngay.",
        )],
    )
    seasonal = GeneratedConditionalAction(
        condition="Có mưa dự báo hôm nay",
        action="Giảm số lần tưới.",
        reason="Câu đầu của tài liệu nói về mùa mưa.",
        practical_check="Theo dõi vườn.",
        source_ids=["mixed-source"],
        evidence_quotes=[GeneratedEvidenceQuote(
            citation_id="mixed-chunk",
            quote="Trong mùa mưa có thể giảm số lần tưới.",
        )],
    )

    actions, source_ids, chunks = service._resolve_irrigation_actions([independent, seasonal], [mixed])

    assert len(actions) == 1
    assert actions[0].action == independent.action
    assert source_ids == ["mixed-source"]
    assert [item.chunk_id for item in chunks] == ["mixed-chunk"]


def test_evidence_from_two_chunks_can_support_one_action() -> None:
    """Synthetic fixture: combining two cited facts does not require one perfect chunk."""
    service = object.__new__(ChatService)
    crop_stage = _synthetic_chunk(
        "stage-source",
        "stage-chunk",
        "Với ngò non, kiểm tra cây trước khi thực hiện chăm sóc.",
    )
    practice = _synthetic_chunk(
        "practice-source",
        "practice-chunk",
        "Khi vừa bón thúc, tưới rửa bằng nước ngay.",
    )
    candidate = GeneratedConditionalAction(
        condition="Ngò non vừa được bón thúc",
        action="Tưới rửa bằng nước ngay.",
        reason="Một nguồn xác định bối cảnh cây, nguồn còn lại nêu thao tác sau bón thúc.",
        practical_check="Chỉ thực hiện khi vừa bón thúc.",
        source_ids=["stage-source", "practice-source"],
        evidence_quotes=[
            GeneratedEvidenceQuote(citation_id="stage-chunk", quote=crop_stage.text),
            GeneratedEvidenceQuote(citation_id="practice-chunk", quote=practice.text),
        ],
    )

    actions, source_ids, chunks = service._resolve_irrigation_actions([candidate], [crop_stage, practice])

    assert len(actions) == 1
    assert source_ids == ["stage-source", "practice-source"]
    assert [item.chunk_id for item in chunks] == ["stage-chunk", "practice-chunk"]


def test_forecast_without_care_evidence_remains_customer_facing_and_useful() -> None:
    """Synthetic forecast fixture; it confirms wording, not a live agronomic conclusion."""
    service = object.__new__(ChatService)
    instant = datetime(2026, 10, 24, 6, tzinfo=timezone.utc)
    weather = WeatherContextResponse(
        status="partial",
        coverage="partial",
        limitations=[],
        requested_start=datetime(2026, 10, 24, 5, tzinfo=timezone.utc),
        requested_end=datetime(2026, 10, 24, 11, tzinfo=timezone.utc),
        values=[ForecastValueResponse(
            target="2t", raw_value=303.6, corrected_value=303.6, unit="K",
            valid_time=instant, interval_start=instant, interval_end=instant,
            lead_time_hours=18, quality_flags={},
        )],
    )
    understanding = RequestUnderstanding(intent="farm_support", time_label="Chiều nay")
    response = service._irrigation_fallback_response(
        ChatRequest(
            question="Chiều nay có cần tưới nước cho ngò không?",
            crop="ngo", crop_age_days=12, location_label="Hoài Nhơn", latitude=14.5, longitude=109.0,
        ),
        "conversation-1", understanding, weather,
        weather.requested_start, weather.requested_end, [],
    )

    assert response.status == "answered"
    assert response.conditional_actions == []
    assert response.follow_up_question is None
    assert "nhiệt độ" in response.weather_narrative.casefold()
    assert "guard" not in response.summary.casefold()
    assert "rag" not in response.summary.casefold()
    assert "action validation" not in response.summary.casefold()


def test_v2_hourly_rain_summary_excludes_the_hour_before_selected_window() -> None:
    start = datetime(2026, 11, 15, 0, tzinfo=timezone.utc)
    points = []
    for hour, rain in enumerate((5.0, 0.4, 0.0)):
        interval_end = start + timedelta(hours=hour)
        points.append(HourlyWeatherPoint(
            valid_time=interval_end,
            precipitation_interval_start=interval_end - timedelta(hours=1),
            precipitation_interval_end=interval_end,
            et0_interval_start=interval_end - timedelta(hours=1),
            et0_interval_end=interval_end,
            radiation_interval_start=interval_end - timedelta(hours=1),
            radiation_interval_end=interval_end,
            precipitation_mm=rain,
        ))
    hourly = HourlyWeatherContextResponse(
        status="available", requested_latitude=14, requested_longitude=109,
        hours_requested=3, points=points,
    )

    narrative = ChatService._hourly_rain_narrative(hourly, start, start + timedelta(hours=2))

    assert "2 khoảng giờ" in narrative
    assert "0,4 mm" in narrative
    assert "5,4 mm" not in narrative
    assert "Open-Meteo" in narrative
    assert "Lịch tưới trong khung này cần xem lại" in ChatService._forecast_only_irrigation_summary(
        hourly, start, start + timedelta(hours=2),
    )

    zero_hourly = hourly.model_copy(update={
        "points": [point.model_copy(update={"precipitation_mm": 0.0}) for point in points],
    })
    assert ChatService._complete_hourly_rain_total(zero_hourly, start, start + timedelta(hours=2)) == 0.0
    assert "Không có căn cứ từ lượng mưa dự báo để hoãn" in ChatService._forecast_only_irrigation_summary(
        zero_hourly, start, start + timedelta(hours=2),
    )
    assert ChatService._complete_hourly_rain_total(hourly.model_copy(update={"points": points[::2]}), start, start + timedelta(hours=2)) is None


def test_v2_weather_only_irrigation_uses_complete_hourly_rain_without_soil_gate() -> None:
    service = object.__new__(ChatService)
    service.settings = SimpleNamespace(rag_v2_release_id="test-release")
    start = datetime(2026, 11, 15, 0, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)
    hourly = HourlyWeatherContextResponse(
        status="available", requested_latitude=14, requested_longitude=109,
        hours_requested=1, points=[HourlyWeatherPoint(
            valid_time=end, precipitation_interval_start=start, precipitation_interval_end=end,
            et0_interval_start=start, et0_interval_end=end,
            radiation_interval_start=start, radiation_interval_end=end,
            precipitation_mm=0.0,
        )],
    )
    weather = WeatherContextResponse(
        status="missing", coverage="none", limitations=[],
        requested_start=start, requested_end=end,
    )
    response = service._non_advisory_v2_response(
        request=ChatRequest(
            question="Có cần tưới không?", crop="cai_xanh", crop_age_days=12,
            latitude=14, longitude=109, rag_version="v2", production_system="upland", age_basis="DAS",
        ),
        conversation_id="test-conversation", understanding=RequestUnderstanding(intent="farm_support"),
        weather=weather, hourly_weather=hourly, weather_resolution=None,
        weather_evidence=[], decision=DecisionAssessment(basis="knowledge_unavailable", summary="Chưa có căn cứ"),
        time_start=start, time_end=end, time_notes=[], chunks=[], topic_relevant=False,
    )

    assert response.decision.basis == "weather_only"
    assert "Không có căn cứ từ lượng mưa dự báo để hoãn" in response.answer
    assert "độ ẩm vùng rễ" not in response.answer
    assert response.sources == []
