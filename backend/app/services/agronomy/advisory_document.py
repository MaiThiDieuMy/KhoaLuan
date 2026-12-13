"""Read-only, Unicode advisory documents from the exact persisted Chat result.

This module does not call an LLM, forecast service, object store or source URL.
The document is a presentation of the saved response, not a new recommendation
or a redistributed source document. Legacy traces without a response snapshot
are deliberately not reconstructed from a conversation's most recent message.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pymupdf
from sqlalchemy.orm import Session

from app.core.security import CurrentActor
from app.models import AdviceTrace, Conversation


FONTS = Path(__file__).with_name("assets") / "fonts"
LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
CROP_NAMES = {"cai_xanh": "Cải xanh", "xa_lach": "Xà lách", "rau_muong": "Rau muống cạn",
              "ngo": "Ngò rí", "cai_cuc": "Cải cúc"}
SOURCE_NAMES = {"ecmwf_open_data_mos": "Dự báo thời tiết đã lưu", "open_meteo_hourly": "Dự báo từng giờ · Open-Meteo",
                "ecmwf_open_data_ifs_control": "Dự báo thời tiết đã lưu",
                "ECMWF_IFS_oper_step0_and_prior_cycle_6h_candidate": "Xu hướng nhiều ngày · mỗi 6 giờ · đang thử nghiệm",
                "open_meteo": "Open-Meteo"}
AGE_NAMES = {"DAS": "sau gieo", "DAT": "sau trồng", "DAC": "sau cắt"}
STATUS_NAMES = {"PUBLISHED": "Đã qua cổng công bố của hệ thống",
                "REVIEW_REQUIRED": "Có nguồn liên kết; đang chờ thẩm định",
                "APPROVED": "Đã duyệt bản ghi; chưa xác nhận công bố",
                "TECHNICALLY_VERIFIED": "Đã kiểm tra kỹ thuật; chưa thẩm định nông học",
                "EXACT_SNAPSHOT_VERIFIED": "Đã kiểm tra bản lưu gốc, nguyên văn và vị trí trích; chưa thẩm định riêng cho địa phương",
                "RESEARCH_PREVIEW": "Nguồn dành cho thử nghiệm của quản trị viên; chưa thẩm định nông học",
                "EVIDENCE_LINKED_REFERENCE": "Nguồn liên kết đã kiểm tra kỹ thuật; chưa thẩm định riêng cho địa phương"}
MODE_NAMES = {"published": "Tri thức đã qua cổng công bố của hệ thống",
              "published_runtime": "Tri thức đã qua cổng công bố của hệ thống",
              "reference": "Khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương.",
              "reference_advisory": "Khuyến nghị tham khảo từ tài liệu nông nghiệp; chưa được thẩm định riêng cho địa phương.",
              "preview": "RESEARCH PREVIEW - NOT AGRONOMICALLY VALIDATED - NOT FOR FIELD APPLICATION"}


class AdvisoryDocumentUnavailable(ValueError):
    """The exact saved response is unavailable; generation would be misleading."""


@dataclass(frozen=True)
class SavedAdvisory:
    trace_id: str
    created_at: datetime
    request: dict[str, Any]
    response: dict[str, Any]


def load_saved_advisory(session: Session, trace_id: str, actor: CurrentActor) -> SavedAdvisory:
    """Authorize the conversation owner or admin before exposing its snapshot."""
    trace = session.get(AdviceTrace, trace_id)
    conversation = session.get(Conversation, trace.conversation_id) if trace else None
    is_admin = actor.role == "admin"
    is_owner = bool(actor.role == "user" and actor.user and conversation
                    and conversation.user_id == actor.user.user_id)
    if not trace or not conversation or not (is_admin or is_owner):
        # Foreign IDs use the same error as absent IDs, avoiding existence leaks.
        raise LookupError("Advisory was not found.")
    normalized = trace.request_normalized or {}
    snapshot = normalized.get("response_snapshot")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("answer"), str) or not snapshot["answer"].strip():
        raise AdvisoryDocumentUnavailable("This advisory has no saved response snapshot. Create a new advisory to export it.")
    if snapshot.get("conversation_id") not in {None, trace.conversation_id}:
        raise AdvisoryDocumentUnavailable("The saved advisory snapshot has inconsistent provenance.")
    return SavedAdvisory(trace_id=trace.trace_id, created_at=trace.created_at,
                         request={key: value for key, value in normalized.items() if key != "response_snapshot"},
                         response=snapshot)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _date(value: Any) -> str:
    if not value:
        return ""
    try:
        instant = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        instant = instant.replace(tzinfo=timezone.utc) if instant.tzinfo is None else instant
        return instant.astimezone(LOCAL_TZ).strftime("%d/%m/%Y %H:%M") + " (GMT+7)"
    except (TypeError, ValueError):
        return _text(value)


def _paragraphs(value: Any) -> str:
    # Treat all saved/user/source text as plain text, never HTML or instructions.
    return "".join("<p>" + escape(part).replace("\n", "<br/>") + "</p>"
                   for part in re.split(r"\n\s*\n", _text(value)) if part.strip())


def _safe_url(value: Any) -> str | None:
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        return None
    try:
        parts = urlsplit(value)
        return value if parts.scheme in {"https", "http"} and parts.netloc and not parts.username and not parts.password else None
    except ValueError:
        return None


def _locator(source: dict) -> str:
    locator = source.get("locator")
    if isinstance(locator, dict):
        labels = {"printed_page": "Trang in", "printed_pages": "Trang in", "pdf_page": "Trang PDF",
                  "pdf_page_number": "Trang PDF", "page": "Trang", "pages": "Trang",
                  "section": "Mục", "source_locator": "Vị trí", "table": "Bảng", "figure": "Hình",
                  "chapter": "Chương", "paragraph": "Đoạn"}
        values = []
        for key, value in locator.items():
            if value is None or value == "":
                continue
            if key == "pdf_page_zero_based" and isinstance(value, int) and value >= 0:
                values.append(f"Trang PDF: {value + 1} (chỉ số gốc: {value})")
            elif key in labels and isinstance(value, (str, int, float)):
                values.append(f"{labels[key]}: {value}")
            elif key in labels and isinstance(value, list):
                values.append(f"{labels[key]}: " + ", ".join(str(item) for item in value if isinstance(item, (str, int, float))))
        if values:
            return "; ".join(values)
    # Old page_or_section can contain a serialized locator; do not expose JSON.
    plain = _text(source.get("page_or_section"))
    if plain and not plain.startswith(("{", "[")):
        return plain
    return "Vị trí tham khảo chưa được ghi trong kết quả đã lưu."


def _sources(response: dict) -> list[dict]:
    # The response's selected citations are authoritative. Do not append every
    # candidate from an engine trace or use current catalog data during export.
    sources = response.get("sources")
    return [row for row in sources if isinstance(row, dict)] if isinstance(sources, list) else []


def _mode_label(response: dict) -> str:
    advisory = response.get("agronomic_advisory") or {}
    sections = response.get("advisory_sections") or {}
    if isinstance(sections, dict):
        supplied = _text(sections.get("knowledge_label") or sections.get("reference_label"))
        if supplied:
            return supplied
    supplied = _text(response.get("reference_label") or advisory.get("knowledge_label") or advisory.get("reference_label"))
    return supplied or MODE_NAMES.get(advisory.get("mode"), "Trạng thái thẩm định chưa được ghi trong kết quả đã lưu.")


def build_advisory_html(saved: SavedAdvisory, *, embedded_font: bool = False) -> str:
    """Render saved fields only; typography and labels add no agronomic claims."""
    response, request = saved.response, saved.request
    advisory = response.get("agronomic_advisory") or {}
    crop = response.get("crop") or request.get("crop")
    profile = advisory.get("crop_profile") or {}
    crop_name = CROP_NAMES.get(crop) or _text(profile.get("name_vi")) or "Cây trồng chưa được ghi"
    age = request.get("crop_age_days")
    age_text = f"{age} ngày" + (f" {AGE_NAMES[request['age_basis']]}" if request.get("age_basis") in AGE_NAMES else "") if age is not None else "Chưa ghi tuổi"
    location = response.get("location") or {}
    place = _text(location.get("label")) or _text(request.get("location_label"))
    if not place and request.get("latitude") is not None and request.get("longitude") is not None:
        place = f"{request['latitude']}, {request['longitude']}"
    window = (_date(response.get("time_start")), _date(response.get("time_end")))
    if not window[0] and isinstance(request.get("resolved_time_window"), dict):
        window = (_date(request["resolved_time_window"].get("start")), _date(request["resolved_time_window"].get("end")))
    period = " - ".join(value for value in window if value) or "Khoảng thời gian chưa được ghi"
    metadata = [("Cây và tuổi", crop_name + " · " + age_text), ("Địa điểm", place or "Chưa ghi địa điểm"),
                ("Ngày giờ tạo tư vấn", _date(saved.created_at)), ("Khoảng dự báo", period)]
    stage = advisory.get("growth_stage") or advisory.get("stage_estimate") or {}
    stage_name = _text(stage.get("stage_name_vi"))
    if not stage_name:
        value = stage.get("estimated_stage") or stage.get("stage") or {}
        stage_name = _text(value.get("stage_name_vi")) if isinstance(value, dict) else ""
    if stage_name:
        metadata.append(("Giai đoạn dự kiến", stage_name))
    weather_source = response.get("weather_source") or {}
    weather = response.get("weather") or {}
    hourly = response.get("hourly_weather") or {}
    provider_names = [SOURCE_NAMES.get(name, "Dự báo thời tiết đã lưu") for name in (weather_source.get("source") or weather.get("source"),
                                                              hourly.get("provider")) if isinstance(name, str) and name]
    if provider_names:
        metadata.append(("Dự báo sử dụng", "; ".join(dict.fromkeys(provider_names))))
    content = '<div class="eyebrow">NÔNG TRẠI · PHIẾU TƯ VẤN</div><h1>' + escape(crop_name) + '</h1>'
    content += '<div class="status">' + escape(_mode_label(response)) + '</div>'
    content += '<div class="meta">' + "".join('<p><b>' + escape(key) + ": </b>" + escape(value) + "</p>" for key, value in metadata) + "</div>"
    question = _text(request.get("question"))
    if question:
        content += '<h2>Câu hỏi</h2>' + _paragraphs(question)
    # Structured sections are literal saved strings. Use them only when they
    # reconstruct the exact saved answer; otherwise retain the legacy text.
    sections = response.get("advisory_sections")
    structured = False
    if isinstance(sections, dict) and isinstance(sections.get("main_answer"), str):
        from app.services.agronomy.presentation import render_sections
        structured = render_sections(sections, response.get("advisory_mode")) == response["answer"]
    if structured:
        content += '<h2>Nội dung tư vấn</h2>' + _paragraphs(sections["main_answer"])
        for label, key in (("Lý do", "reasons"), ("Cách thực hiện", "steps"),
                           ("Tham khảo có điều kiện", "conditional_references"), ("Lưu ý", "notes")):
            values = sections.get(key) or []
            if values:
                content += '<h2>' + label + '</h2>' + ''.join(_paragraphs(value) for value in values)
    else:
        content += '<h2>Nội dung tư vấn</h2><div class="answer">' + _paragraphs(response["answer"]) + '</div>'
    narrative = _text(response.get("weather_narrative"))
    if narrative and narrative not in response["answer"]:
        content += '<h2>Tóm tắt dự báo đã sử dụng</h2>' + _paragraphs(narrative)
    limits = response.get("limitations") or []
    additional = [value for value in limits if isinstance(value, str) and value.strip() and value not in response["answer"]]
    if additional and not structured:
        content += '<h2>Lưu ý và giới hạn đã ghi</h2>' + "".join(_paragraphs(value) for value in dict.fromkeys(additional))
    sources = _sources(response)
    if sources:
        content += '<h2>Tài liệu tham khảo</h2>'
        for number, source in enumerate(sources, 1):
            title = _text(source.get("title")) or _text(source.get("source_title")) or "Tài liệu đã được trích dẫn"
            org = _text(source.get("source_org") or source.get("source_organization"))
            verification = source.get("verification_status") or source.get("source_verification_status") or source.get("review_status")
            verified_label = STATUS_NAMES.get(verification, _text(verification)) or "Chưa ghi mức kiểm chứng trong kết quả đã lưu"
            content += '<div class="source"><h3>' + escape(f"[{number}] {title}") + '</h3>'
            content += '<p>' + escape(org or "Đơn vị ban hành chưa được ghi") + '<br/>' + escape(_locator(source))
            content += '<br/>' + escape(verified_label) + '</p>'
            url = _safe_url(source.get("source_url"))
            if url:
                # No proxy or MinIO URL: this opens only the cited original.
                content += '<p class="url"><a href="' + escape(url, quote=True) + '">' + escape(url) + '</a></p>'
            content += '</div>'
    font_css = """@font-face { font-family: Advisory; src: url(DejaVuSans.ttf); }
        @font-face { font-family: Advisory; src: url(DejaVuSans-Bold.ttf); font-weight: bold; }""" if embedded_font else ""
    css = font_css + """
        @page { size: A4; margin: 18mm; }
        body { font-family: Advisory, 'DejaVu Sans', Arial, sans-serif; font-size: 11pt; line-height: 1.4; color: #182e27; margin: 0; padding: 0; }
        .eyebrow { color: #497563; font-size: 8pt; letter-spacing: 1px; margin-bottom: 7pt; }
        h1 { font-size: 25pt; line-height: 1.2; margin: 0 0 12pt; }
        h2 { color: #225e44; font-size: 13pt; margin-top: 14pt; margin-bottom: 6pt; page-break-after: avoid; }
        h3 { font-size: 10.5pt; margin: 11pt 0 4pt; page-break-after: avoid; }
        p { margin: 0 0 8pt; orphans: 2; widows: 2; }
        .status { background: #eef5ef; border-left: 3pt solid #447e57; padding: 9pt; font-size: 9pt; margin-bottom: 15pt; }
        .meta { font-size: 9.5pt; margin-bottom: 12pt; }
        .meta p { margin-bottom: 3pt; padding-bottom: 3pt; border-bottom: 0.5pt solid #e2e9e2; }
        a { color: #176f4b; text-decoration: underline; }
        .url { font-size: 8.5pt; overflow-wrap: anywhere; word-break: break-all; }
        .source { margin-bottom: 9pt; page-break-inside: avoid; }
        @media screen { body { max-width: 760px; margin: 28px auto; padding: 0 20px; } }
        """
    return '<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Phiếu tư vấn nông nghiệp</title><style>' + css + '</style></head><body>' + content + '</body></html>'


def render_advisory_pdf(saved: SavedAdvisory) -> bytes:
    """Paginate with locally bundled Vietnamese fonts; all source links stay live."""
    regular, bold = FONTS / "DejaVuSans.ttf", FONTS / "DejaVuSans-Bold.ttf"
    if not regular.is_file() or not bold.is_file():
        raise AdvisoryDocumentUnavailable("Vietnamese document fonts are unavailable.")
    font = pymupdf.Font(fontfile=str(regular))
    if not all(font.has_glyph(ord(char)) for char in "Cải xanh ạệướĐưỡể"):
        raise AdvisoryDocumentUnavailable("The document font cannot render Vietnamese.")
    archive = pymupdf.Archive(str(FONTS))
    story = pymupdf.Story(build_advisory_html(saved, embedded_font=True), archive=archive, em=11)
    box = pymupdf.Rect(0, 0, 595.28, 841.89)
    body = pymupdf.Rect(43, 43, box.width - 43, box.height - 49)
    pages = 0

    def page_rect(_number, _filled):
        nonlocal pages
        pages += 1
        if pages > 100:
            raise AdvisoryDocumentUnavailable("The saved advisory exceeds the document page limit.")
        return box, body, None

    document = story.write_with_links(page_rect)
    try:
        for number, page in enumerate(document, 1):
            page.insert_font(fontname="AdvisoryFooter", fontfile=str(regular))
            page.draw_line((43, box.height - 34), (box.width - 43, box.height - 34), color=(0.85, 0.89, 0.86), width=0.5)
            page.insert_text((43, box.height - 21), "Phiếu tư vấn · " + _date(saved.created_at),
                             fontname="AdvisoryFooter", fontsize=7, color=(0.3, 0.4, 0.34))
            page.insert_text((box.width - 95, box.height - 21), f"Trang {number}/{len(document)}",
                             fontname="AdvisoryFooter", fontsize=7, color=(0.3, 0.4, 0.34))
        document.set_metadata({"title": "Phiếu tư vấn nông nghiệp", "author": "Nông trại",
                               "subject": "Kết quả tư vấn đã lưu", "creator": "Nông trại"})
        document.subset_fonts()
        return document.tobytes(garbage=4, deflate=True)
    finally:
        document.close()
