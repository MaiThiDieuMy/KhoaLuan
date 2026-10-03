import argparse
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

from . import corpus_collection as a5


PROJECT_ROOT = Path(__file__).resolve().parents[2]

CANDIDATE_REGISTRY_JSONL = (
    PROJECT_ROOT / "data" / "agri_rag" / "candidates" / "candidate_documents.jsonl"
)
SOURCE_REGISTRY_JSONL = (
    PROJECT_ROOT / "data" / "agri_rag" / "vetting" / "source_registry.jsonl"
)
VETTED_CORPUS_JSONL = (
    PROJECT_ROOT / "data" / "agri_rag" / "corpus" / "corpus_documents.jsonl"
)

ARCHIVE_DIR = PROJECT_ROOT / "data" / "agri_rag" / "archive"
ARCHIVE_RAW_DIR = ARCHIVE_DIR / "raw"
ARCHIVE_CLEAN_DIR = ARCHIVE_DIR / "clean"
ARCHIVE_FAILED_DIR = ARCHIVE_DIR / "failed"

ARCHIVE_DOCUMENTS_JSONL = ARCHIVE_DIR / "archive_documents.jsonl"
ARCHIVE_SUMMARY_JSON = ARCHIVE_DIR / "archive_collection_summary.json"
ARCHIVE_PROGRESS_JSON = ARCHIVE_DIR / "archive_collection_progress.json"

ARCHIVE_STATES = {"SUCCESS", "FAILED", "DUPLICATE", "PENDING"}

TRANSIENT_NETWORK_FAILURES = {
    "CONNECTION_ERROR",
    "CONNECT_TIMEOUT",
    "DNS_ERROR",
    "READ_TIMEOUT",
    "TIMEOUT",
    "HTTP_429",
    "HTTP_5XX",
}
EXTRACTION_RECOVERABLE_FAILURES = {"EMPTY_CONTENT", "TOO_SHORT"}
PDF_RECOVERABLE_FAILURES = {"PDF_EXTRACTION_FAILED"}
PERMANENT_OR_BLOCKED_FAILURES = {
    "HTTP_401",
    "HTTP_403",
    "HTTP_404",
    "HTTP_410",
    "ROBOTS_OR_BLOCKED",
}
RECOVERABLE_FAILURE_CLASSES = {
    "TRANSIENT_NETWORK",
    "EXTRACTION_RECOVERABLE",
    "PDF_RECOVERABLE",
}
ARCHIVE_EXTRACTION_METHODS = {
    "TRAFILATURA",
    "DOM_FALLBACK",
    "JSON_LD",
    "GENERIC_HTML_FALLBACK",
    "BODY_TEXT_FALLBACK",
}
JS_RENDER_MARKERS = (
    "__next",
    "__nuxt",
    "id=\"root\"",
    "id='root'",
    "app-root",
    "data-reactroot",
    "enable javascript",
    "please enable javascript",
    "window.__initial_state__",
    "webpackjson",
)


class ArchiveCollectionError(Exception):
    def __init__(
        self,
        reason,
        message,
        detail="",
        attempts=None,
        attempt_details=None,
        http_status="",
        attempt_count=0,
        final_url="",
    ):
        self.reason = reason
        self.message = message
        self.detail = detail
        self.attempts = list(attempts or [])
        self.attempt_details = list(attempt_details or [])
        self.http_status = http_status
        self.attempt_count = attempt_count
        self.final_url = final_url
        super().__init__(f"{self.reason}: {self.message}")


def configure_stdout():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def read_jsonl(path):
    return a5.read_jsonl(path)


def write_jsonl(path, rows):
    a5.write_jsonl(path, rows)


def write_json(path, payload):
    a5.write_json(path, payload)


def read_json(path):
    return a5.read_json(path)


def utc_now():
    return a5.utc_now()


def repo_path(path):
    return a5.repo_path(path)


def ensure_archive_dirs():
    for directory in (ARCHIVE_RAW_DIR, ARCHIVE_CLEAN_DIR, ARCHIVE_FAILED_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def source_id(row):
    return a5.source_id(row)


def safe_source_id(row):
    return a5.safe_source_id(row)


def normalized_key(value):
    if not value:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    return text.rstrip("/").casefold()


def source_keys(row):
    keys = []
    for field in ("candidate_id", "canonical_url", "url", "doi"):
        key = normalized_key(row.get(field))
        if key and key not in keys:
            keys.append(key)
    return keys


def index_rows(rows):
    indexed = {}
    for row in rows:
        for key in source_keys(row):
            indexed.setdefault(key, row)
    return indexed


def merged_source_row(candidate, source_row):
    row = dict(candidate)
    if source_row:
        for key in (
            "source_tier",
            "source_weight",
            "vetting_status",
            "content_fit",
            "authority_level",
            "source_category",
            "publisher_name",
            "publisher_verified",
        ):
            row[key] = source_row.get(key, row.get(key, ""))
        for key in (
            "crop_key",
            "scenario",
            "weather_variable",
            "action",
            "crop_scope",
        ):
            if source_row.get(key):
                row[key] = source_row[key]
        for key in (
            "crop_keys_json",
            "scenarios_json",
            "weather_variables_json",
            "actions_json",
            "discovery_rounds_json",
            "query_families_json",
            "query_references_json",
        ):
            if source_row.get(key):
                row[key] = source_row[key]

    row.setdefault("source_tier", "UNVETTED")
    row.setdefault("source_weight", 0.0)
    row.setdefault("vetting_status", "")
    row.setdefault("content_fit", "")
    row.setdefault("authority_level", "")
    row.setdefault("source_category", "")
    return row


def load_archive_sources(candidate_path, source_registry_path):
    candidates = read_jsonl(candidate_path)
    source_rows = read_jsonl(source_registry_path)
    source_index = index_rows(source_rows)
    rows = []
    for candidate in candidates:
        matched = None
        for key in source_keys(candidate):
            matched = source_index.get(key)
            if matched:
                break
        rows.append(merged_source_row(candidate, matched))
    return candidates, source_rows, rows


def archive_paths(row, extension=".html"):
    name = safe_source_id(row)
    return {
        "raw": ARCHIVE_RAW_DIR / f"{name}{extension}",
        "clean": ARCHIVE_CLEAN_DIR / f"{name}.txt",
        "failed": ARCHIVE_FAILED_DIR / f"{name}.json",
    }


def resolved_project_path(path_value):
    if not path_value:
        return None
    path = Path(path_value)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def add_attempt_detail(attempt_details, method, text, row, note):
    try:
        text, detail, error = a5.extraction_attempt(method, text, row, note=note)
    except AttributeError:
        text = a5.normalize_text(text)
        detail = {
            "method": method,
            "characters": len(text),
            "words": a5.word_count(text),
            "status": "SUCCESS",
            "reason": "",
            "message": "",
            "note": note,
        }
        error = None
        try:
            a5.validate_clean_text(text, row)
        except a5.CorpusCollectionError as validation_error:
            detail["status"] = "FAILED"
            detail["reason"] = validation_error.reason
            detail["message"] = validation_error.message
            detail["detail"] = validation_error.detail
            error = validation_error
    attempt_details.append(detail)
    return text, error


def looks_js_render_required(html, extracted_text=""):
    folded_html = str(html or "").casefold()
    folded_text = str(extracted_text or "").casefold()
    if len(folded_text.strip()) > 300:
        return False
    if any(marker in folded_html for marker in JS_RENDER_MARKERS):
        return True
    body_text = re.sub(r"<[^>]+>", " ", folded_html)
    body_text = re.sub(r"\s+", " ", body_text).strip()
    script_count = folded_html.count("<script")
    return script_count >= 8 and len(body_text) < 1000


def body_text_fallback(html, row):
    soup = a5.bs4_soup(html)
    if soup is not None:
        a5.clean_soup_boilerplate(soup)
        for element in soup.select(
            "[hidden], [aria-hidden='true'], .hidden, .modal, .popup, .cookie, "
            ".cookies, .login, .register, .cart, .product-grid, .products, "
            ".pagination, .share, .social, .tag, .tags"
        ):
            element.decompose()

        body = soup.body or soup
        blocks = []
        seen = set()
        for tag in body.find_all(
            [
                "h1",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
                "p",
                "li",
                "blockquote",
                "td",
                "th",
                "figcaption",
                "div",
                "section",
            ]
        ):
            text = a5.normalize_text(tag.get_text(" ", strip=True))
            if len(text) < 25:
                continue
            signature = a5.normalized_content_signature(text)
            if not signature or signature in seen:
                continue
            seen.add(signature)
            blocks.append(text)

        if blocks:
            return a5.normalize_text("\n\n".join(blocks))
        return a5.soup_text(body)

    parser = a5.BasicHTMLTextExtractor()
    parser.feed(html)
    return parser.text()


def extract_pdf_text_secondary(body):
    try:
        from pdfminer.high_level import extract_text
    except ImportError as error:
        raise ArchiveCollectionError(
            "PDF_EXTRACTION_FAILED",
            "secondary PDF parser pdfminer.six is not installed",
            detail="install pdfminer.six if another text-PDF pass is needed",
        ) from error

    try:
        from io import BytesIO

        text = a5.normalize_text(extract_text(BytesIO(body)) or "")
    except Exception as error:
        raise ArchiveCollectionError(
            "PDF_EXTRACTION_FAILED",
            "secondary PDF parser failed",
            detail=str(error),
        ) from error

    if not text.strip():
        raise ArchiveCollectionError(
            "SCANNED_PDF_OCR_REQUIRED",
            "secondary PDF parser returned no text",
            detail="PDF appears to require OCR; OCR is intentionally out of scope for A5B",
        )
    return text, "PDF_TEXT_SECONDARY"


def extract_archive_text(body, content_type, row, final_url=""):
    try:
        return a5.extract_text(body, content_type, row, final_url=final_url)
    except a5.CorpusCollectionError as primary_error:
        kind = a5.detect_content_kind(content_type, body, row, final_url=final_url)
        attempts = list(primary_error.attempts or [])
        attempt_details = list(primary_error.attempt_details or [])

        if kind == "PDF" and primary_error.reason == "PDF_EXTRACTION_FAILED":
            if "PDF_TEXT_SECONDARY" not in attempts:
                attempts.append("PDF_TEXT_SECONDARY")
            try:
                text, method = extract_pdf_text_secondary(body)
                a5.validate_clean_text(text, row)
            except (a5.CorpusCollectionError, ArchiveCollectionError) as error:
                if isinstance(error, ArchiveCollectionError):
                    error.attempts = attempts
                    error.attempt_details = attempt_details
                raise
            detail = {
                "method": method,
                "characters": len(text),
                "words": a5.word_count(text),
                "status": "SUCCESS",
                "reason": "",
                "message": "",
                "note": "secondary text-PDF extraction",
            }
            attempt_details.append(detail)
            return text, method, attempts, attempt_details

        if kind == "HTML" and primary_error.reason in EXTRACTION_RECOVERABLE_FAILURES:
            html = a5.decode_body(body, content_type)
            if "BODY_TEXT_FALLBACK" not in attempts:
                attempts.append("BODY_TEXT_FALLBACK")
            candidate_text = body_text_fallback(html, row)
            text, fallback_error = add_attempt_detail(
                attempt_details,
                "BODY_TEXT_FALLBACK",
                candidate_text,
                row,
                note="visible body text after boilerplate removal",
            )
            if fallback_error is None:
                return text, "BODY_TEXT_FALLBACK", attempts, attempt_details

            reason = fallback_error.reason
            message = (
                "HTML extraction failed after A5 fallbacks and BODY_TEXT_FALLBACK"
            )
            if looks_js_render_required(html, text):
                reason = "JS_RENDER_REQUIRED"
                message = "HTML appears to require JavaScript rendering"
            raise ArchiveCollectionError(
                reason,
                message,
                detail=a5.html_failure_detail(attempt_details),
                attempts=attempts,
                attempt_details=attempt_details,
                final_url=final_url,
            ) from fallback_error

        raise


def list_values(row, singular_field):
    return a5.registry_values(row, singular_field)


def base_archive_record(row):
    crops = list_values(row, "crop_key")
    scenarios = list_values(row, "scenario")
    variables = list_values(row, "weather_variable")
    actions = list_values(row, "action")
    rounds = list_values(row, "discovery_round")
    families = list_values(row, "query_family")
    sid = source_id(row)

    return {
        "source_id": sid,
        "canonical_url": row.get("canonical_url") or row.get("url") or "",
        "original_url": row.get("url") or row.get("canonical_url") or "",
        "final_url": "",
        "title": row.get("title") or "",
        "source_tier": row.get("source_tier") or "",
        "source_weight": row.get("source_weight") or "",
        "vetting_status": row.get("vetting_status") or "",
        "content_fit": row.get("content_fit") or "",
        "authority_level": row.get("authority_level") or "",
        "source_category": row.get("source_category") or "",
        "publisher_name": row.get("publisher_name") or "",
        "publisher_verified": row.get("publisher_verified", ""),
        "crop_key": row.get("crop_key") or (crops[0] if crops else ""),
        "crop_keys": crops,
        "scenario": row.get("scenario") or (scenarios[0] if scenarios else ""),
        "scenarios": scenarios,
        "weather_variable": row.get("weather_variable")
        or (variables[0] if variables else ""),
        "weather_variables": variables,
        "action": row.get("action") or (actions[0] if actions else ""),
        "actions": actions,
        "discovery_round": row.get("discovery_round")
        or (rounds[0] if rounds else ""),
        "discovery_rounds": rounds,
        "query_family": row.get("query_family") or (families[0] if families else ""),
        "query_families": families,
        "content_type": "",
        "http_status": "",
        "attempt_count": 0,
        "extraction_status": "PENDING",
        "extraction_method": "",
        "extraction_attempts": [],
        "failure_reason": "",
        "failure_detail": "",
        "duplicate_of": "",
        "raw_path": "",
        "clean_path": "",
        "character_count": 0,
        "word_count": 0,
        "archive_origin": "",
        "retrieved_at": "",
        "content_hash": "",
        "content_similarity_signature": "",
    }


def load_existing_archive(path):
    if not path.exists():
        return []
    return [normalize_archive_record(row) for row in read_jsonl(path)]


def normalize_archive_record(row):
    record = base_archive_record(row)
    record.update(row)
    if record.get("extraction_status") not in ARCHIVE_STATES:
        record["extraction_status"] = "PENDING"
    for field in (
        "crop_keys",
        "scenarios",
        "weather_variables",
        "actions",
        "discovery_rounds",
        "query_families",
        "extraction_attempts",
    ):
        if not isinstance(record.get(field), list):
            record[field] = a5.parse_json_list(record.get(field))
    for field in (
        "crop_keys",
        "scenarios",
        "weather_variables",
        "actions",
        "discovery_rounds",
        "query_families",
    ):
        record[field] = a5.stable_unique(record.get(field))
    return record


def archive_document_map(rows):
    return {
        row["source_id"]: row
        for row in rows
        if row.get("source_id")
    }


def vetted_corpus_maps(rows):
    success_by_id = {}
    duplicate_by_id = {}
    for row in rows:
        normalized = a5.normalize_corpus_record(row)
        if normalized.get("extraction_status") == "SUCCESS":
            success_by_id[normalized["source_id"]] = normalized
        elif normalized.get("extraction_status") == "DUPLICATE":
            duplicate_by_id[normalized["source_id"]] = normalized
    return success_by_id, duplicate_by_id


def duplicate_lookup(archive_rows):
    by_hash = {}
    for row in archive_rows:
        if row.get("extraction_status") != "SUCCESS":
            continue
        if row.get("content_hash"):
            by_hash.setdefault(row["content_hash"], row["source_id"])
    return by_hash


def copy_existing_clean_content(source_doc, archive_record):
    clean_path = Path(source_doc.get("clean_path") or "")
    if not clean_path.is_absolute():
        clean_path = PROJECT_ROOT / clean_path
    if not clean_path.exists():
        raise FileNotFoundError(f"Missing vetted clean file: {clean_path}")

    paths = archive_paths(archive_record, ".reused")
    paths["clean"].parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(clean_path, paths["clean"])
    text = paths["clean"].read_text(encoding="utf-8")

    archive_record.update(
        {
            "final_url": source_doc.get("final_url") or archive_record["canonical_url"],
            "content_type": source_doc.get("content_type") or "",
            "http_status": source_doc.get("http_status") or "",
            "attempt_count": source_doc.get("attempt_count") or 0,
            "extraction_status": "SUCCESS",
            "extraction_method": source_doc.get("extraction_method") or "REUSED_VETTED_CORPUS",
            "extraction_attempts": source_doc.get("extraction_attempts") or [],
            "failure_reason": "",
            "failure_detail": "",
            "duplicate_of": "",
            "raw_path": source_doc.get("raw_path") or "",
            "clean_path": repo_path(paths["clean"]),
            "character_count": len(text),
            "word_count": a5.word_count(text),
            "archive_origin": "existing_vetted_corpus",
            "retrieved_at": utc_now(),
            "content_hash": source_doc.get("content_hash") or a5.content_hash(text),
            "content_similarity_signature": source_doc.get(
                "content_similarity_signature"
            )
            or a5.content_similarity_signature(text),
        }
    )
    return archive_record


def preview_existing_clean_content(source_doc, archive_record):
    archive_record.update(
        {
            "final_url": source_doc.get("final_url") or archive_record["canonical_url"],
            "content_type": source_doc.get("content_type") or "",
            "http_status": source_doc.get("http_status") or "",
            "attempt_count": source_doc.get("attempt_count") or 0,
            "extraction_status": "SUCCESS",
            "extraction_method": source_doc.get("extraction_method")
            or "REUSED_VETTED_CORPUS",
            "extraction_attempts": source_doc.get("extraction_attempts") or [],
            "failure_reason": "",
            "failure_detail": "",
            "duplicate_of": "",
            "raw_path": source_doc.get("raw_path") or "",
            "clean_path": source_doc.get("clean_path") or "",
            "character_count": source_doc.get("character_count") or 0,
            "word_count": source_doc.get("word_count") or 0,
            "archive_origin": "existing_vetted_corpus",
            "retrieved_at": source_doc.get("retrieved_at") or "",
            "content_hash": source_doc.get("content_hash") or "",
            "content_similarity_signature": source_doc.get(
                "content_similarity_signature"
            )
            or "",
        }
    )
    return archive_record


def reuse_existing_duplicate(source_doc, archive_record):
    archive_record.update(
        {
            "final_url": source_doc.get("final_url") or archive_record["canonical_url"],
            "content_type": source_doc.get("content_type") or "",
            "http_status": source_doc.get("http_status") or "",
            "attempt_count": source_doc.get("attempt_count") or 0,
            "extraction_status": "DUPLICATE",
            "extraction_method": "CONTENT_DUPLICATE",
            "duplicate_of": source_doc.get("duplicate_of") or "",
            "raw_path": source_doc.get("raw_path") or "",
            "clean_path": "",
            "character_count": source_doc.get("character_count") or 0,
            "word_count": source_doc.get("word_count") or 0,
            "archive_origin": "existing_vetted_corpus",
            "retrieved_at": utc_now(),
            "content_hash": source_doc.get("content_hash") or "",
            "content_similarity_signature": source_doc.get(
                "content_similarity_signature"
            )
            or "",
        }
    )
    return archive_record


def collect_archive_source(row, archive_record, fetch_client, existing_rows):
    url = row.get("canonical_url") or row.get("url") or ""
    if not url:
        raise a5.CorpusCollectionError("OTHER", "source has no URL")

    fetched = fetch_client.fetch(url)
    body = fetched["body"]
    content_type = fetched["content_type"]
    extension = a5.raw_extension(
        content_type,
        body,
        row,
        final_url=fetched.get("final_url", ""),
    )
    paths = archive_paths(row, extension)
    paths["raw"].parent.mkdir(parents=True, exist_ok=True)
    paths["raw"].write_bytes(body)

    try:
        text, method, attempts, attempt_details = extract_archive_text(
            body,
            content_type,
            row,
            final_url=fetched.get("final_url", ""),
        )
    except a5.CorpusCollectionError as error:
        error.http_status = error.http_status or fetched.get("http_status", "")
        error.attempt_count = error.attempt_count or fetched.get("attempt_count", 0)
        error.final_url = error.final_url or fetched.get("final_url", "") or url
        error.fetch_status = "SUCCESS"
        raise

    exact_hash = a5.content_hash(text)
    signature = a5.content_similarity_signature(text)
    duplicate_of = duplicate_lookup(existing_rows).get(exact_hash, "")

    archive_record.update(
        {
            "final_url": fetched.get("final_url", "") or url,
            "content_type": content_type or "unknown",
            "http_status": fetched.get("http_status", ""),
            "attempt_count": fetched.get("attempt_count", 0),
            "extraction_attempts": attempts,
            "raw_path": repo_path(paths["raw"]),
            "character_count": len(text),
            "word_count": a5.word_count(text),
            "archive_origin": "archive_fetch",
            "retrieved_at": utc_now(),
            "content_hash": exact_hash,
            "content_similarity_signature": signature,
        }
    )

    if duplicate_of:
        archive_record["extraction_status"] = "DUPLICATE"
        archive_record["extraction_method"] = "CONTENT_DUPLICATE"
        archive_record["duplicate_of"] = duplicate_of
        archive_record["clean_path"] = ""
        return archive_record

    paths["clean"].parent.mkdir(parents=True, exist_ok=True)
    paths["clean"].write_text(text + "\n", encoding="utf-8")
    archive_record["extraction_status"] = "SUCCESS"
    archive_record["extraction_method"] = method
    archive_record["duplicate_of"] = ""
    archive_record["clean_path"] = repo_path(paths["clean"])
    return archive_record


def collect_archive_source_from_raw(row, archive_record, existing_rows):
    raw_path = resolved_project_path(archive_record.get("raw_path"))
    if not raw_path or not raw_path.exists():
        raise ArchiveCollectionError(
            "OTHER",
            "failed archive row has no reusable raw file",
            detail=f"raw_path={archive_record.get('raw_path') or ''}",
        )

    body = raw_path.read_bytes()
    content_type = archive_record.get("content_type") or ""
    final_url = archive_record.get("final_url") or archive_record.get("canonical_url") or ""

    text, method, attempts, attempt_details = extract_archive_text(
        body,
        content_type,
        row,
        final_url=final_url,
    )

    exact_hash = a5.content_hash(text)
    signature = a5.content_similarity_signature(text)
    duplicate_of = duplicate_lookup(existing_rows).get(exact_hash, "")
    paths = archive_paths(row, raw_path.suffix or ".raw")

    archive_record.update(
        {
            "extraction_attempts": attempts,
            "raw_path": repo_path(raw_path),
            "character_count": len(text),
            "word_count": a5.word_count(text),
            "archive_origin": archive_record.get("archive_origin") or "archive_fetch",
            "retrieved_at": utc_now(),
            "content_hash": exact_hash,
            "content_similarity_signature": signature,
            "failure_reason": "",
            "failure_detail": "",
        }
    )

    if duplicate_of:
        archive_record["extraction_status"] = "DUPLICATE"
        archive_record["extraction_method"] = "CONTENT_DUPLICATE"
        archive_record["duplicate_of"] = duplicate_of
        archive_record["clean_path"] = ""
        return archive_record

    paths["clean"].parent.mkdir(parents=True, exist_ok=True)
    paths["clean"].write_text(text + "\n", encoding="utf-8")
    archive_record["extraction_status"] = "SUCCESS"
    archive_record["extraction_method"] = method
    archive_record["duplicate_of"] = ""
    archive_record["clean_path"] = repo_path(paths["clean"])
    return archive_record


def failed_archive_record(archive_record, error):
    archive_record["extraction_status"] = "FAILED"
    archive_record["retrieved_at"] = utc_now()
    archive_record["archive_origin"] = archive_record.get("archive_origin") or "archive_fetch"
    if isinstance(error, (a5.CorpusCollectionError, ArchiveCollectionError)):
        archive_record["failure_reason"] = error.reason
        archive_record["failure_detail"] = error.detail or error.message
        archive_record["http_status"] = error.http_status
        archive_record["attempt_count"] = error.attempt_count
        archive_record["final_url"] = error.final_url
        archive_record["extraction_attempts"] = error.attempts
    else:
        archive_record["failure_reason"] = "OTHER"
        archive_record["failure_detail"] = str(error)
    path = archive_paths(archive_record, ".failed")["failed"]
    path.parent.mkdir(parents=True, exist_ok=True)
    archive_record["raw_path"] = archive_record.get("raw_path", "")
    archive_record["clean_path"] = ""
    a5.write_json(path, archive_record)
    return archive_record


def build_full_archive_records(
    source_rows,
    existing_archive,
    vetted_success,
    vetted_duplicates,
    materialize_reuse=True,
):
    archive_by_id = archive_document_map(existing_archive)
    records = []
    reused = 0
    reused_duplicates = 0
    for row in source_rows:
        sid = source_id(row)
        current = archive_by_id.get(sid) or base_archive_record(row)
        current = normalize_archive_record({**base_archive_record(row), **current})
        if current.get("extraction_status") == "PENDING":
            if sid in vetted_success:
                if materialize_reuse:
                    current = copy_existing_clean_content(vetted_success[sid], current)
                else:
                    current = preview_existing_clean_content(vetted_success[sid], current)
                reused += 1
            elif sid in vetted_duplicates:
                current = reuse_existing_duplicate(vetted_duplicates[sid], current)
                reused_duplicates += 1
        records.append(current)
    return records, reused, reused_duplicates


def read_progress(path):
    if not path.exists():
        return {
            "stage": "A5B",
            "mode": "archive_collection",
            "started_at": utc_now(),
            "completed_source_ids": [],
            "failed_source_ids": [],
            "processed_sources": 0,
        }
    progress = read_json(path)
    if progress.get("stage") != "A5B":
        raise ValueError(f"Incompatible archive checkpoint stage: {progress.get('stage')}")
    progress.setdefault("completed_source_ids", [])
    progress.setdefault("failed_source_ids", [])
    progress.setdefault("processed_sources", 0)
    return progress


def reconcile_progress(progress, archive_rows):
    progress["completed_source_ids"] = a5.stable_unique(
        row["source_id"]
        for row in archive_rows
        if row.get("extraction_status") in {"SUCCESS", "DUPLICATE"}
    )
    progress["failed_source_ids"] = a5.stable_unique(
        row["source_id"]
        for row in archive_rows
        if row.get("extraction_status") == "FAILED"
    )
    progress["pending_source_ids"] = a5.stable_unique(
        row["source_id"]
        for row in archive_rows
        if row.get("extraction_status") == "PENDING"
    )
    progress["updated_at"] = utc_now()
    return progress


def pending_archive_rows(archive_rows):
    return [
        row
        for row in archive_rows
        if row.get("extraction_status") in {"PENDING", "FAILED"}
    ]


def is_suitable_other_http_error(row):
    reason = row.get("failure_reason") or ""
    if reason != "OTHER_HTTP_ERROR":
        return False
    status = row.get("http_status") or ""
    try:
        status_code = int(status)
    except (TypeError, ValueError):
        status_code = 0
    if status_code in {408, 425, 429} or 500 <= status_code <= 599:
        return True
    detail = str(row.get("failure_detail") or "").casefold()
    return any(
        marker in detail
        for marker in (
            "temporar",
            "timeout",
            "timed out",
            "rate limit",
            "too many requests",
            "service unavailable",
            "bad gateway",
            "gateway timeout",
        )
    )


def failure_recovery_class(row):
    reason = row.get("failure_reason") or ""
    if reason in TRANSIENT_NETWORK_FAILURES:
        return "TRANSIENT_NETWORK"
    if is_suitable_other_http_error(row):
        return "TRANSIENT_NETWORK"
    if reason in EXTRACTION_RECOVERABLE_FAILURES:
        return "EXTRACTION_RECOVERABLE"
    if reason in PDF_RECOVERABLE_FAILURES:
        return "PDF_RECOVERABLE"
    if reason in PERMANENT_OR_BLOCKED_FAILURES:
        return "PERMANENT_OR_BLOCKED"
    if reason in {"JS_RENDER_REQUIRED", "SCANNED_PDF_OCR_REQUIRED"}:
        return "NON_HTTP_UNRECOVERABLE"
    return "OTHER_UNRECOVERED"


def recoverable_archive_rows(archive_rows):
    return [
        row
        for row in archive_rows
        if row.get("extraction_status") == "FAILED"
        and failure_recovery_class(row) in RECOVERABLE_FAILURE_CLASSES
    ]


def recovery_class_counts(archive_rows):
    failed_rows = [
        row for row in archive_rows if row.get("extraction_status") == "FAILED"
    ]
    return dict(
        sorted(Counter(failure_recovery_class(row) for row in failed_rows).items())
    )


def archive_audit(candidates, source_rows, archive_rows, vetted_corpus_before):
    issues = []
    candidate_ids = [source_id(row) for row in source_rows]
    archive_ids = [row.get("source_id") for row in archive_rows]
    if len(candidate_ids) != len(set(candidate_ids)):
        issues.append("A3 candidate source IDs are not unique")
    duplicate_archive_ids = [
        sid for sid, count in Counter(archive_ids).items() if sid and count > 1
    ]
    if duplicate_archive_ids:
        issues.append(f"duplicate archive source IDs: {duplicate_archive_ids[:10]}")
    missing = sorted(set(candidate_ids) - set(archive_ids))
    extra = sorted(set(archive_ids) - set(candidate_ids))
    if missing:
        issues.append(f"archive missing candidates: {missing[:10]}")
    if extra:
        issues.append(f"archive contains non-candidate rows: {extra[:10]}")

    archive_by_id = archive_document_map(archive_rows)
    for row in archive_rows:
        sid = row.get("source_id")
        status = row.get("extraction_status")
        if status not in ARCHIVE_STATES:
            issues.append(f"{sid}: invalid status {status}")
        if status == "SUCCESS":
            clean_path = Path(row.get("clean_path") or "")
            if not clean_path.is_absolute():
                clean_path = PROJECT_ROOT / clean_path
            if not clean_path.exists():
                issues.append(f"{sid}: SUCCESS clean_path missing")
            else:
                try:
                    clean_path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    issues.append(f"{sid}: clean text is not valid UTF-8")
        if status == "DUPLICATE":
            target = archive_by_id.get(row.get("duplicate_of"))
            if not target:
                issues.append(f"{sid}: duplicate target missing")
            elif target.get("extraction_status") != "SUCCESS":
                issues.append(f"{sid}: duplicate target is not SUCCESS")

    source_index = {source_id(row): row for row in source_rows}
    for row in archive_rows:
        source_row = source_index.get(row.get("source_id"))
        if not source_row:
            continue
        for field in ("source_tier", "vetting_status", "content_fit", "authority_level"):
            if str(row.get(field, "")) != str(source_row.get(field, "")):
                issues.append(f"{row.get('source_id')}: A4 label changed for {field}")

    after_rows = read_jsonl(VETTED_CORPUS_JSONL) if VETTED_CORPUS_JSONL.exists() else []
    if json.dumps(vetted_corpus_before, sort_keys=True, ensure_ascii=False) != json.dumps(
        after_rows,
        sort_keys=True,
        ensure_ascii=False,
    ):
        issues.append("existing vetted A5A corpus changed during archive operation")

    counts = Counter(row.get("extraction_status") for row in archive_rows)
    represented = sum(counts.get(state, 0) for state in ARCHIVE_STATES)
    if represented != len(candidates):
        issues.append(
            f"state counts do not reconcile with candidates: {represented} != {len(candidates)}"
        )

    return {
        "issue_count": len(issues),
        "issues": issues,
        "state_counts": dict(sorted(counts.items())),
        "candidate_count": len(candidates),
        "archive_rows": len(archive_rows),
    }


def build_summary(
    candidates,
    source_rows,
    archive_rows,
    progress,
    vetted_reusable_success,
    vetted_reusable_duplicates,
    vetted_corpus_before,
    dry_run=False,
    output_path=ARCHIVE_DOCUMENTS_JSONL,
    summary_path=ARCHIVE_SUMMARY_JSON,
    progress_path=ARCHIVE_PROGRESS_JSON,
):
    counts = Counter(row.get("extraction_status") for row in archive_rows)
    success_rows = [row for row in archive_rows if row.get("extraction_status") == "SUCCESS"]
    failure_rows = [row for row in archive_rows if row.get("extraction_status") == "FAILED"]
    recovery_counts = recovery_class_counts(archive_rows)
    audit = archive_audit(candidates, source_rows, archive_rows, vetted_corpus_before)
    return {
        "generated_at": utc_now(),
        "stage": "A5B",
        "mode": "dry_run" if dry_run else "archive_collection",
        "total_candidates": len(candidates),
        "archive_registry_rows": len(archive_rows),
        "existing_vetted_success_reusable": vetted_reusable_success,
        "existing_vetted_duplicate_reusable": vetted_reusable_duplicates,
        "existing_vetted_corpus_reusable": vetted_reusable_success
        + vetted_reusable_duplicates,
        "remaining_to_fetch": sum(
            1 for row in archive_rows if row.get("archive_origin") != "existing_vetted_corpus"
        ),
        "success": counts.get("SUCCESS", 0),
        "failed": counts.get("FAILED", 0),
        "duplicate": counts.get("DUPLICATE", 0),
        "pending": counts.get("PENDING", 0),
        "html": sum(1 for row in success_rows if a5.document_content_kind(row) == "HTML"),
        "pdf": sum(1 for row in success_rows if a5.document_content_kind(row) == "PDF"),
        "total_archive_clean_documents": len(success_rows),
        "total_archive_words": sum(int(row.get("word_count") or 0) for row in success_rows),
        "by_source_tier": dict(sorted(Counter(row.get("source_tier") or "UNVETTED" for row in archive_rows).items())),
        "failure_reasons": dict(sorted(Counter(row.get("failure_reason") for row in failure_rows if row.get("failure_reason")).items())),
        "failure_recovery_classes": recovery_counts,
        "recoverable_failed": sum(
            recovery_counts.get(name, 0) for name in RECOVERABLE_FAILURE_CLASSES
        ),
        "permanently_blocked_or_dead": recovery_counts.get(
            "PERMANENT_OR_BLOCKED", 0
        ),
        "audit": audit,
        "progress": progress,
        "outputs": {
            "raw_dir": str(ARCHIVE_RAW_DIR),
            "clean_dir": str(ARCHIVE_CLEAN_DIR),
            "failed_dir": str(ARCHIVE_FAILED_DIR),
            "archive_documents_jsonl": str(output_path),
            "summary_json": str(summary_path),
            "progress_json": str(progress_path),
        },
    }


def save_outputs(archive_rows, progress, summary, output_path, summary_path, progress_path):
    ensure_archive_dirs()
    write_jsonl(output_path, archive_rows)
    write_json(progress_path, progress)
    write_json(summary_path, summary)


def print_summary(summary):
    print("=" * 80)
    print("AGRI RAG - A5B FULL CANDIDATE ARCHIVE")
    print("=" * 80)
    print(f"Total candidates             : {summary['total_candidates']}")
    print(f"Archive registry rows        : {summary['archive_registry_rows']}")
    print(f"Existing vetted reusable     : {summary['existing_vetted_corpus_reusable']}")
    print(f"  SUCCESS clean reusable     : {summary['existing_vetted_success_reusable']}")
    print(f"  DUPLICATE reusable         : {summary['existing_vetted_duplicate_reusable']}")
    print(f"Remaining to fetch           : {summary['remaining_to_fetch']}")
    print()
    print(f"SUCCESS                      : {summary['success']}")
    print(f"FAILED                       : {summary['failed']}")
    print(f"DUPLICATE                    : {summary['duplicate']}")
    print(f"PENDING                      : {summary['pending']}")
    print()
    print(f"HTML                         : {summary['html']}")
    print(f"PDF                          : {summary['pdf']}")
    print(f"Total archive clean documents: {summary['total_archive_clean_documents']}")
    print(f"Total archive words          : {summary['total_archive_words']}")
    print()
    print("By source tier:")
    for tier in ("CORE", "SUPPORTING", "MANUAL_REVIEW", "EXCLUDED", "UNVETTED"):
        print(f"  {tier:<14}: {summary['by_source_tier'].get(tier, 0)}")
    if summary["failure_reasons"]:
        print()
        print("Failure reasons:")
        for reason, count in summary["failure_reasons"].items():
            print(f"  {reason:<18}: {count}")
    if summary["failure_recovery_classes"]:
        print()
        print("Failure recovery classes:")
        for name, count in summary["failure_recovery_classes"].items():
            print(f"  {name:<24}: {count}")
        print(f"  {'RECOVERABLE_TOTAL':<24}: {summary['recoverable_failed']}")
    print()
    print(f"Audit issues                 : {summary['audit']['issue_count']}")


def prepare_archive_state(args, materialize_reuse=True):
    candidates, a4_rows, source_rows = load_archive_sources(args.candidates, args.registry)
    vetted_rows = read_jsonl(args.vetted_corpus) if args.vetted_corpus.exists() else []
    vetted_success, vetted_duplicates = vetted_corpus_maps(vetted_rows)
    existing_archive = load_existing_archive(args.output)
    archive_rows, reused_success, reused_duplicates = build_full_archive_records(
        source_rows,
        existing_archive,
        vetted_success,
        vetted_duplicates,
        materialize_reuse=materialize_reuse,
    )
    progress = read_progress(args.progress)
    reconcile_progress(progress, archive_rows)
    return {
        "candidates": candidates,
        "a4_rows": a4_rows,
        "source_rows": source_rows,
        "archive_rows": archive_rows,
        "progress": progress,
        "vetted_reusable_success": len(vetted_success),
        "vetted_reusable_duplicates": len(vetted_duplicates),
        "vetted_corpus_before": vetted_rows,
    }


def run_self_tests():
    assert normalized_key("HTTPS://Example.Org/a/") == "https://example.org/a"
    candidate = {
        "candidate_id": "C1",
        "canonical_url": "https://example.org/a",
        "title": "Rau và thời tiết",
        "crop_key": "xa_lach",
    }
    a4_row = {
        "candidate_id": "C1",
        "source_tier": "EXCLUDED",
        "vetting_status": "REJECTED",
        "content_fit": "OFF_TOPIC",
        "authority_level": "LOW",
        "source_category": "blog_forum",
        "crop_keys_json": "[\"xa_lach\"]",
    }
    merged = merged_source_row(candidate, a4_row)
    assert merged["source_tier"] == "EXCLUDED"
    assert merged["content_fit"] == "OFF_TOPIC"
    record = base_archive_record(merged)
    assert record["extraction_status"] == "PENDING"
    assert record["crop_keys"] == ["xa_lach"]

    text = "Kỹ thuật trồng rau trong nông nghiệp cần tưới nước và thoát nước. " * 20
    source_doc = {
        "source_id": "C1",
        "extraction_status": "SUCCESS",
        "clean_path": "data/agri_rag/corpus/clean/C1.txt",
        "content_hash": a5.content_hash(text),
        "content_similarity_signature": a5.content_similarity_signature(text),
        "word_count": a5.word_count(text),
        "extraction_method": "DOM_FALLBACK",
    }
    copied = preview_existing_clean_content(source_doc, record)
    assert copied["archive_origin"] == "existing_vetted_corpus"
    assert copied["extraction_status"] == "SUCCESS"
    assert copied["clean_path"] == "data/agri_rag/corpus/clean/C1.txt"

    article_sentence = (
        "Vegetable crop cultivation requires irrigation, drainage, soil moisture "
        "monitoring, disease prevention, and careful plant growth management "
        "after heavy rain or strong sunlight. "
    )
    article_html = (
        "<html><body><nav>menu menu menu</nav><main>"
        f"<h1>Vegetable crop weather management</h1><p>{article_sentence * 8}</p>"
        "</main></body></html>"
    )
    fallback_text = body_text_fallback(article_html, merged)
    a5.validate_clean_text(fallback_text, merged)
    assert "Vegetable crop weather management" in fallback_text

    nav_html = "<html><body><nav>home products login cart</nav></body></html>"
    nav_text = body_text_fallback(nav_html, merged)
    try:
        a5.validate_clean_text(nav_text, merged)
    except a5.CorpusCollectionError as error:
        assert error.reason in {"EMPTY_CONTENT", "TOO_SHORT"}
    else:
        raise AssertionError("navigation-only HTML should be rejected")

    failed_rows = [
        {"source_id": "F1", "extraction_status": "FAILED", "failure_reason": "HTTP_403"},
        {"source_id": "F2", "extraction_status": "FAILED", "failure_reason": "TOO_SHORT"},
        {"source_id": "F3", "extraction_status": "FAILED", "failure_reason": "HTTP_5XX"},
        {"source_id": "F4", "extraction_status": "FAILED", "failure_reason": "PDF_EXTRACTION_FAILED"},
        {"source_id": "S1", "extraction_status": "SUCCESS", "failure_reason": ""},
    ]
    assert failure_recovery_class(failed_rows[0]) == "PERMANENT_OR_BLOCKED"
    assert failure_recovery_class(failed_rows[1]) == "EXTRACTION_RECOVERABLE"
    assert failure_recovery_class(failed_rows[2]) == "TRANSIENT_NETWORK"
    assert failure_recovery_class(failed_rows[3]) == "PDF_RECOVERABLE"
    assert [row["source_id"] for row in recoverable_archive_rows(failed_rows)] == [
        "F2",
        "F3",
        "F4",
    ]


def run_dry_run(args):
    run_self_tests()
    state = prepare_archive_state(args, materialize_reuse=False)
    summary = build_summary(
        state["candidates"],
        state["source_rows"],
        state["archive_rows"],
        state["progress"],
        state["vetted_reusable_success"],
        state["vetted_reusable_duplicates"],
        state["vetted_corpus_before"],
        dry_run=True,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    print_summary(summary)
    print()
    print("Dry run: no network calls and no archive registry files written.")
    return summary


def run_audit(args):
    run_self_tests()
    state = prepare_archive_state(args, materialize_reuse=True)
    summary = build_summary(
        state["candidates"],
        state["source_rows"],
        state["archive_rows"],
        state["progress"],
        state["vetted_reusable_success"],
        state["vetted_reusable_duplicates"],
        state["vetted_corpus_before"],
        dry_run=False,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    save_outputs(
        state["archive_rows"],
        state["progress"],
        summary,
        args.output,
        args.summary,
        args.progress,
    )
    print_summary(summary)
    return summary


def run_collection(args):
    run_self_tests()
    ensure_archive_dirs()
    state = prepare_archive_state(args, materialize_reuse=True)
    archive_rows = state["archive_rows"]
    archive_by_id = archive_document_map(archive_rows)
    source_by_id = {source_id(row): row for row in state["source_rows"]}
    pending = pending_archive_rows(archive_rows)
    if not args.all:
        pending = pending[: args.limit]

    fetch_client = a5.FetchClient(
        connect_timeout=args.connect_timeout,
        read_timeout=args.timeout,
        max_attempts=a5.REQUEST_ATTEMPTS,
        domain_delay=args.domain_delay,
    )

    print("=" * 80)
    print("AGRI RAG - A5B FULL CANDIDATE ARCHIVE")
    print("=" * 80)
    print(f"Total candidates       : {len(state['candidates'])}")
    print(f"Already represented    : {len(archive_rows) - len(pending_archive_rows(archive_rows))}")
    print(f"Selected this run      : {len(pending)}")
    print(f"Checkpoint             : {args.progress}")

    initial_summary = build_summary(
        state["candidates"],
        state["source_rows"],
        archive_rows,
        state["progress"],
        state["vetted_reusable_success"],
        state["vetted_reusable_duplicates"],
        state["vetted_corpus_before"],
        dry_run=False,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    save_outputs(
        archive_rows,
        state["progress"],
        initial_summary,
        args.output,
        args.summary,
        args.progress,
    )

    for index, archive_record in enumerate(pending, start=1):
        sid = archive_record["source_id"]
        source_row = source_by_id[sid]
        print(f"[{index}/{len(pending)}] {sid} | {archive_record.get('source_tier')} | {archive_record.get('title', '')[:100]}")
        try:
            updated = collect_archive_source(
                source_row,
                archive_record,
                fetch_client,
                list(archive_by_id.values()),
            )
        except Exception as error:
            updated = failed_archive_record(archive_record, error)
        archive_by_id[sid] = updated

        state["progress"]["processed_sources"] = int(
            state["progress"].get("processed_sources") or 0
        ) + 1
        state["progress"]["last_source_id"] = sid
        reconcile_progress(state["progress"], list(archive_by_id.values()))
        summary = build_summary(
            state["candidates"],
            state["source_rows"],
            list(archive_by_id.values()),
            state["progress"],
            state["vetted_reusable_success"],
            state["vetted_reusable_duplicates"],
            state["vetted_corpus_before"],
            dry_run=False,
            output_path=args.output,
            summary_path=args.summary,
            progress_path=args.progress,
        )
        save_outputs(
            list(archive_by_id.values()),
            state["progress"],
            summary,
            args.output,
            args.summary,
            args.progress,
        )

    final_rows = [
        archive_by_id[source_id(row)]
        for row in state["source_rows"]
        if source_id(row) in archive_by_id
    ]
    summary = build_summary(
        state["candidates"],
        state["source_rows"],
        final_rows,
        state["progress"],
        state["vetted_reusable_success"],
        state["vetted_reusable_duplicates"],
        state["vetted_corpus_before"],
        dry_run=False,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    save_outputs(final_rows, state["progress"], summary, args.output, args.summary, args.progress)
    print_summary(summary)
    return summary


def run_recover_failed(args):
    run_self_tests()
    ensure_archive_dirs()
    state = prepare_archive_state(args, materialize_reuse=True)
    archive_rows = state["archive_rows"]
    archive_by_id = archive_document_map(archive_rows)
    source_by_id = {source_id(row): row for row in state["source_rows"]}
    selected = recoverable_archive_rows(archive_rows)
    class_counts = recovery_class_counts(archive_rows)

    fetch_client = a5.FetchClient(
        connect_timeout=args.connect_timeout,
        read_timeout=args.timeout,
        max_attempts=a5.REQUEST_ATTEMPTS,
        domain_delay=args.domain_delay,
    )

    print("=" * 80)
    print("AGRI RAG - A5B FINAL ARCHIVE RECOVERY")
    print("=" * 80)
    print(f"Total candidates             : {len(state['candidates'])}")
    print(f"Current FAILED               : {sum(class_counts.values())}")
    print(f"Recoverable selected         : {len(selected)}")
    print(f"Permanently blocked/dead     : {class_counts.get('PERMANENT_OR_BLOCKED', 0)}")
    print(f"Checkpoint                   : {args.progress}")
    if class_counts:
        print("Failure recovery classes:")
        for name, count in class_counts.items():
            print(f"  {name:<24}: {count}")

    initial_summary = build_summary(
        state["candidates"],
        state["source_rows"],
        archive_rows,
        state["progress"],
        state["vetted_reusable_success"],
        state["vetted_reusable_duplicates"],
        state["vetted_corpus_before"],
        dry_run=False,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    initial_summary["mode"] = "archive_recovery"
    save_outputs(
        archive_rows,
        state["progress"],
        initial_summary,
        args.output,
        args.summary,
        args.progress,
    )

    recovered = 0
    still_failed = 0
    methods = Counter()
    for index, archive_record in enumerate(selected, start=1):
        sid = archive_record["source_id"]
        source_row = source_by_id[sid]
        recovery_class = failure_recovery_class(archive_record)
        print(
            f"[{index}/{len(selected)}] {sid} | {recovery_class} | "
            f"{archive_record.get('title', '')[:100]}"
        )
        try:
            if recovery_class in {"EXTRACTION_RECOVERABLE", "PDF_RECOVERABLE"}:
                try:
                    updated = collect_archive_source_from_raw(
                        source_row,
                        archive_record,
                        list(archive_by_id.values()),
                    )
                except ArchiveCollectionError as raw_error:
                    if raw_error.reason not in {"OTHER"}:
                        raise
                    updated = collect_archive_source(
                        source_row,
                        archive_record,
                        fetch_client,
                        list(archive_by_id.values()),
                    )
            else:
                updated = collect_archive_source(
                    source_row,
                    archive_record,
                    fetch_client,
                    list(archive_by_id.values()),
                )
        except Exception as error:
            updated = failed_archive_record(archive_record, error)

        archive_by_id[sid] = updated
        if updated.get("extraction_status") in {"SUCCESS", "DUPLICATE"}:
            recovered += 1
        else:
            still_failed += 1
        if updated.get("extraction_method"):
            methods[updated["extraction_method"]] += 1

        state["progress"]["processed_sources"] = int(
            state["progress"].get("processed_sources") or 0
        ) + 1
        state["progress"]["last_source_id"] = sid
        state["progress"]["last_recovery_class"] = recovery_class
        reconcile_progress(state["progress"], list(archive_by_id.values()))
        summary = build_summary(
            state["candidates"],
            state["source_rows"],
            list(archive_by_id.values()),
            state["progress"],
            state["vetted_reusable_success"],
            state["vetted_reusable_duplicates"],
            state["vetted_corpus_before"],
            dry_run=False,
            output_path=args.output,
            summary_path=args.summary,
            progress_path=args.progress,
        )
        summary["mode"] = "archive_recovery"
        summary["recovery_run"] = {
            "retried": index,
            "recovered": recovered,
            "still_failed": still_failed,
            "methods": dict(sorted(methods.items())),
        }
        save_outputs(
            list(archive_by_id.values()),
            state["progress"],
            summary,
            args.output,
            args.summary,
            args.progress,
        )

    final_rows = [
        archive_by_id[source_id(row)]
        for row in state["source_rows"]
        if source_id(row) in archive_by_id
    ]
    summary = build_summary(
        state["candidates"],
        state["source_rows"],
        final_rows,
        state["progress"],
        state["vetted_reusable_success"],
        state["vetted_reusable_duplicates"],
        state["vetted_corpus_before"],
        dry_run=False,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    summary["mode"] = "archive_recovery"
    summary["recovery_run"] = {
        "retried": len(selected),
        "recovered": recovered,
        "still_failed": still_failed,
        "methods": dict(sorted(methods.items())),
    }
    save_outputs(final_rows, state["progress"], summary, args.output, args.summary, args.progress)
    print_summary(summary)
    print()
    print("Recovery run:")
    print(f"  retried       : {len(selected)}")
    print(f"  recovered     : {recovered}")
    print(f"  still failed  : {still_failed}")
    if methods:
        print("  methods:")
        for method, count in sorted(methods.items()):
            print(f"    {method:<20}: {count}")
    return summary


def parse_args():
    parser = argparse.ArgumentParser(
        description="Stage A5B full candidate archive collection."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--all", action="store_true")
    mode.add_argument("--limit", type=int)
    mode.add_argument("--audit", action="store_true")
    mode.add_argument("--recover-failed", action="store_true")
    parser.add_argument("--candidates", type=Path, default=CANDIDATE_REGISTRY_JSONL)
    parser.add_argument("--registry", type=Path, default=SOURCE_REGISTRY_JSONL)
    parser.add_argument("--vetted-corpus", type=Path, default=VETTED_CORPUS_JSONL)
    parser.add_argument("--output", type=Path, default=ARCHIVE_DOCUMENTS_JSONL)
    parser.add_argument("--summary", type=Path, default=ARCHIVE_SUMMARY_JSON)
    parser.add_argument("--progress", type=Path, default=ARCHIVE_PROGRESS_JSON)
    parser.add_argument("--timeout", type=int, default=a5.DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument(
        "--connect-timeout",
        type=int,
        default=a5.DEFAULT_CONNECT_TIMEOUT_SECONDS,
    )
    parser.add_argument(
        "--domain-delay",
        type=float,
        default=a5.DEFAULT_DOMAIN_DELAY_SECONDS,
    )
    return parser.parse_args()


def main():
    configure_stdout()
    args = parse_args()
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be at least 1.")
    if args.timeout < 1:
        raise SystemExit("--timeout must be at least 1.")
    if args.connect_timeout < 1:
        raise SystemExit("--connect-timeout must be at least 1.")
    if args.domain_delay < 0:
        raise SystemExit("--domain-delay must be non-negative.")

    if args.audit:
        run_audit(args)
    elif args.recover_failed:
        run_recover_failed(args)
    elif args.all or args.limit:
        run_collection(args)
    else:
        run_dry_run(args)


if __name__ == "__main__":
    main()
