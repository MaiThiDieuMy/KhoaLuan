"""Saved advisory exports preserve content, authorization and source provenance."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import re
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pymupdf
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.routes.advisory_documents import router
from app.core import security
from app.core.database import Base, get_db
from app.core.security import CurrentActor, require_user_or_admin
from app.models import AdviceTrace, Conversation
from app.services.agronomy.advisory_document import (
    AdvisoryDocumentUnavailable, SavedAdvisory, build_advisory_html, load_saved_advisory, render_advisory_pdf,
)


CREATED = datetime(2026, 11, 16, 2, 30, tzinfo=timezone.utc)
ANSWER = """Cân nhắc bố trí tưới vào sáng mai theo dự báo đã cung cấp.

Lý do: cửa sổ sáng có mưa dự báo thấp. Đây là kế hoạch theo dự báo, chưa xác định lượng nước cần tưới.

Cách thực hiện: theo dõi bản tin cập nhật trước khi chốt lịch.

Lưu ý: khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương."""


def saved_advisory(answer=ANSWER):
    return SavedAdvisory(trace_id="TEST-trace", created_at=CREATED,
        request={"question": "Sáng mai có nên tưới cải xanh 12 DAS không?", "crop": "cai_xanh",
            "crop_age_days": 12, "age_basis": "DAS", "location_label": "Hoài Nhơn, Gia Lai", "latitude": 14.5, "longitude": 109},
        response={"conversation_id": "TEST-conversation", "answer": answer, "crop": "cai_xanh",
            "time_start": "2026-11-17T22:00:00+00:00", "time_end": "2026-11-18T03:00:00+00:00",
            "weather_narrative": "Nhiệt độ dự báo 27°C, độ ẩm tương đối 80%. Mưa được ghi theo đúng khoảng thời gian.",
            "weather_source": {"source": "ecmwf_open_data_mos"}, "hourly_weather": {"provider": "open_meteo"},
            "limitations": ["Không xác định lượng nước tưới chính xác."],
            "agronomic_advisory": {"mode": "reference", "crop_profile": {"name_vi": "Cải xanh"},
                "growth_stage": {"resolution_status": "STAGE_ESTIMATED", "estimated_stage": {"stage_name_vi": "Cây con"}}},
            "sources": [{"title": "Hướng dẫn kỹ thuật rau ăn lá", "source_org": "Đơn vị phát hành trong kết quả đã lưu",
                "source_url": "https://example.test/goc/tai-lieu.pdf", "locator": {"printed_page": 201, "pdf_page_zero_based": 209, "section": "Tưới và chăm sóc"},
                "verification_status": "REVIEW_REQUIRED"}]})


@pytest.mark.parametrize('source', ['ECMWF_IFS_oper_step0_and_prior_cycle_6h_candidate', 'private-model-v99'])
def test_export_metadata_uses_forecast_purpose_without_internal_model_names(source):
    saved=saved_advisory()
    saved.response['weather_source']={'source':source}
    original=deepcopy(saved.response)
    html=build_advisory_html(saved)
    assert source not in html and 'Dự báo sử dụng' in html
    assert '12 ngày sau gieo' in html
    assert saved.response==original


@pytest.fixture
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as value:
        yield value
    engine.dispose()


def seed(session, *, user_id="TEST-owner", snapshot=True):
    advisory = saved_advisory()
    session.add(Conversation(conversation_id="TEST-conversation", user_id=user_id, title="TEST advisory"))
    trace = AdviceTrace(trace_id="TEST-trace", conversation_id="TEST-conversation", created_at=CREATED,
        request_normalized={**advisory.request, **({"response_snapshot": advisory.response} if snapshot else {})},
        weather_context={}, document_chunk_ids=[], prompt_version="TEST-only")
    session.add(trace)
    session.commit()
    return trace


def user(identifier):
    return CurrentActor(role="user", user=SimpleNamespace(user_id=identifier))


@pytest.fixture
def client(session):
    api = FastAPI()
    api.include_router(router, prefix="/api")

    def db():
        yield session

    api.dependency_overrides[get_db] = db
    api.dependency_overrides[require_user_or_admin] = lambda: user("TEST-owner")
    return TestClient(api)


def test_export_uses_exact_snapshot_creation_time_and_original_source_links():
    advisory = saved_advisory()
    before = deepcopy(advisory.response)
    html = build_advisory_html(advisory)
    assert "16/11/2026 09:30 (GMT+7)" in html
    assert "18/11/2026 05:00 (GMT+7)" in html
    assert "Cải xanh · 12 ngày sau gieo" in html and "Hoài Nhơn, Gia Lai" in html
    assert "Trang in: 201" in html and "Trang PDF: 210 (chỉ số gốc: 209)" in html
    assert "Đơn vị phát hành trong kết quả đã lưu" in html
    assert "https://example.test/goc/tai-lieu.pdf" in html
    assert "STAGE_ESTIMATED" not in html and "TEST-trace" not in html
    assert advisory.response == before
    for paragraph in ANSWER.split("\n\n"):
        assert paragraph in html


def test_saved_structured_sections_render_once_without_new_content():
    from app.services.agronomy.presentation import render_sections
    saved = saved_advisory()
    label = "Khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương."
    sections = {"main_answer":"Kiểm tra tấm che đã có.", "reasons":["Dự báo đang xét đã lưu."],
                "steps":["Đối chiếu điều kiện nguồn. [1]"], "notes":["Chưa xác nhận tổn hại."],
                "sources":[], "reference_label":label}
    saved.response.update(advisory_sections=sections, advisory_mode="reference", answer=render_sections(sections,"reference"))
    html=build_advisory_html(saved)
    assert html.count(label)==1
    for key in ('main_answer','reasons','steps','notes'):
        for value in sections[key] if isinstance(sections[key],list) else [sections[key]]:
            assert html.count(value)==1


def test_vietnamese_pdf_is_searchable_embeds_fonts_and_has_original_pdf_link():
    payload = render_advisory_pdf(saved_advisory())
    assert payload.startswith(b"%PDF-")
    with pymupdf.open(stream=payload, filetype="pdf") as pdf:
        text = " ".join(page.get_text() for page in pdf)
        normalize = lambda value: re.sub(r"\s+", " ", value).strip()
        assert normalize(ANSWER) in normalize(text)
        assert "Cải xanh" in text and "Đơn vị phát hành" in text and "Hoài Nhơn" in text
        assert "�" not in text
        assert all(page.get_fonts() for page in pdf)
        links = [link.get("uri") for page in pdf for link in page.get_links()]
        assert set(links) == {"https://example.test/goc/tai-lieu.pdf"}
        assert "Trang 1/" in pdf[0].get_text()


def test_long_saved_answer_paginates_without_clipping_or_repeating_content():
    answer = "\n\n".join(f"Mục {number}: Cải xanh cần được chăm sóc theo nội dung đã lưu; đây là câu tiếng Việt để kiểm tra phân trang." for number in range(90))
    with pymupdf.open(stream=render_advisory_pdf(saved_advisory(answer)), filetype="pdf") as pdf:
        assert len(pdf) >= 3
        text = " ".join(page.get_text() for page in pdf)
        for number in range(90):
            assert text.count(f"Mục {number}:") == 1
        for page in pdf:
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    assert line["bbox"][0] >= 39
                    assert line["bbox"][2] <= page.rect.width - 39
                    assert line["bbox"][3] <= page.rect.height - 14


def test_long_original_source_url_wraps_and_remains_clickable():
    advisory = saved_advisory()
    url = "https://example.test/" + "tai-lieu-nong-nghiep/" * 20 + "huong-dan.pdf?reference=original"
    advisory.response["sources"][0]["source_url"] = url
    with pymupdf.open(stream=render_advisory_pdf(advisory), filetype="pdf") as pdf:
        links = {link.get("uri") for page in pdf for link in page.get_links()}
        assert links == {url}
        for page in pdf:
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    assert line["bbox"][2] <= page.rect.width - 39


def test_html_escapes_saved_user_text_and_never_links_unsafe_or_snapshot_urls():
    advisory = saved_advisory("<script>alert('test')</script> Nội dung đã lưu")
    advisory.response["sources"] = [{"title": "<img src='https://evil.test/x'>", "source_url": "javascript:alert(1)",
        "document_url": "/api/documents/source-snapshot.pdf", "locator": {}}]
    html = build_advisory_html(advisory)
    assert "<script>" not in html and "<img" not in html and "&lt;script&gt;" in html
    assert "href=" not in html and "source-snapshot.pdf" not in html


def test_export_does_not_append_uncited_candidates_or_invent_source_metadata():
    advisory = saved_advisory()
    advisory.response["sources"] = [{"title": "Nguồn đã lưu", "source_url": "https://example.test/original"}]
    advisory.response["agronomic_advisory"]["evidence"] = [{"title": "UNSELECTED CANDIDATE", "source_url": "https://example.test/pending"}]
    html = build_advisory_html(advisory)
    assert "UNSELECTED CANDIDATE" not in html and "/pending" not in html
    assert "Đơn vị ban hành chưa được ghi" in html
    assert "Chưa ghi mức kiểm chứng" in html
    assert "Vị trí tham khảo chưa được ghi" in html


def test_only_owner_or_admin_can_load_saved_advisory(session):
    seed(session)
    assert load_saved_advisory(session, "TEST-trace", user("TEST-owner")).response["answer"] == ANSWER
    assert load_saved_advisory(session, "TEST-trace", CurrentActor(role="admin", admin_username="TEST-admin"))
    for actor in [user("OTHER-user"), CurrentActor(role="user"), CurrentActor(role="unknown")]:
        with pytest.raises(LookupError):
            load_saved_advisory(session, "TEST-trace", actor)
    with pytest.raises(LookupError):
        load_saved_advisory(session, "MISSING", user("TEST-owner"))


def test_preview_without_owner_is_admin_only(session):
    seed(session, user_id=None)
    with pytest.raises(LookupError):
        load_saved_advisory(session, "TEST-trace", user("TEST-owner"))
    assert load_saved_advisory(session, "TEST-trace", CurrentActor(role="admin"))


def test_legacy_trace_is_not_reconstructed_from_latest_conversation(session):
    seed(session, snapshot=False)
    with pytest.raises(AdvisoryDocumentUnavailable, match="snapshot"):
        load_saved_advisory(session, "TEST-trace", user("TEST-owner"))


def test_pdf_and_html_routes_are_private_and_preserve_snapshot(session, client):
    trace = seed(session)
    before = deepcopy(trace.request_normalized)
    response = client.get("/api/advisories/TEST-trace/document.pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")
    assert response.headers["content-disposition"] == 'attachment; filename="phieu-tu-van-TESTtrace.pdf"'
    assert response.headers["cache-control"] == "private, no-store"
    html = client.get("/api/advisories/TEST-trace/document.html")
    assert html.status_code == 200 and "default-src 'none'" in html.headers["content-security-policy"]
    assert trace.request_normalized == before


def test_foreign_missing_and_legacy_route_errors_do_not_expose_private_text(session, client):
    trace = seed(session)
    client.app.dependency_overrides[require_user_or_admin] = lambda: user("OTHER-user")
    assert client.get("/api/advisories/TEST-trace/document.pdf").status_code == 404
    assert client.get("/api/advisories/MISSING/document.pdf").status_code == 404
    client.app.dependency_overrides[require_user_or_admin] = lambda: user("TEST-owner")
    trace.request_normalized = {"question": "Private question"}
    session.commit()
    response = client.get("/api/advisories/TEST-trace/document.pdf")
    assert response.status_code == 409
    assert "Private question" not in response.text


def test_anonymous_document_request_needs_authentication(session, client, monkeypatch):
    seed(session)
    client.app.dependency_overrides.pop(require_user_or_admin)
    monkeypatch.setattr(security, "get_settings", lambda: SimpleNamespace(environment="production",
        admin_local_bypass=False, admin_api_key="TEST-secret", admin_cookie_name="TEST-admin", user_cookie_name="TEST-user"))
    response = client.get("/api/advisories/TEST-trace/document.pdf")
    assert response.status_code == 401
    assert "Cân nhắc" not in response.text


def test_document_renderer_has_no_network_or_source_pdf_distribution(monkeypatch):
    import socket

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Document export must never contact a provider or source URL")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    payload = render_advisory_pdf(saved_advisory())
    assert payload.startswith(b"%PDF-")
    assert payload != b"ORIGINAL SOURCE PDF"
