import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parents[2]

SOURCE_REGISTRY_JSONL = (
    PROJECT_ROOT
    / "data"
    / "agri_rag"
    / "vetting"
    / "source_registry.jsonl"
)

CORPUS_DIR = PROJECT_ROOT / "data" / "agri_rag" / "corpus"
RAW_DIR = CORPUS_DIR / "raw"
CLEAN_DIR = CORPUS_DIR / "clean"
METADATA_DIR = CORPUS_DIR / "metadata"
FAILED_DIR = CORPUS_DIR / "failed"

CORPUS_DOCUMENTS_JSONL = CORPUS_DIR / "corpus_documents.jsonl"
SUMMARY_JSON = CORPUS_DIR / "corpus_collection_summary.json"
PROGRESS_JSON = CORPUS_DIR / "corpus_collection_progress.json"

ELIGIBLE_SOURCE_TIERS = {
    "CORE",
    "SUPPORTING",
}

REQUIRED_WEATHER_VARIABLES = [
    "air_temperature",
    "rainfall",
    "relative_humidity",
    "wind_speed",
    "wind_gust",
    "solar_radiation_or_sunlight",
    "soil_moisture",
    "evapotranspiration_et0",
]

REQUIRED_SCENARIOS = [
    "heavy_rain",
    "prolonged_rain",
    "post_rain",
    "waterlogging",
    "wet_soil",
    "dry_spell",
    "hot_weather",
    "strong_sun",
    "hot_dry_wind",
    "high_humidity",
    "leaf_wetness",
    "strong_wind",
    "rainy_season",
    "cold_weather",
    "weather_change",
    "storm_typhoon",
    "drought",
    "heatwave",
]

REQUEST_ATTEMPTS = 3
DEFAULT_CONNECT_TIMEOUT_SECONDS = 10
DEFAULT_TIMEOUT_SECONDS = 30
DEFAULT_DOMAIN_DELAY_SECONDS = 1.5
MIN_CHARACTER_COUNT = 400
MIN_WORD_COUNT = 60

AGRICULTURAL_TEXT_MARKERS = (
    "nông nghiệp",
    "nong nghiep",
    "trồng",
    "trong",
    "canh tác",
    "canh tac",
    "cây trồng",
    "cay trong",
    "rau",
    "crop",
    "crops",
    "vegetable",
    "vegetables",
    "cultivation",
    "agriculture",
    "agronomy",
    "irrigation",
    "drainage",
    "soil",
    "disease",
    "pest",
    "growth",
    "yield",
    "plant",
)

ERROR_PAGE_MARKERS = (
    "access denied",
    "forbidden",
    "not found",
    "page not found",
    "enable javascript",
    "captcha",
    "sign in",
    "log in",
    "đăng nhập",
    "dang nhap",
)

HTML_SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "svg",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
    "button",
}

FAILURE_REASONS = {
    "HTTP_ERROR",
    "HTTP_401",
    "HTTP_403",
    "HTTP_404",
    "HTTP_410",
    "HTTP_429",
    "HTTP_5XX",
    "CONNECT_TIMEOUT",
    "READ_TIMEOUT",
    "CONNECTION_ERROR",
    "DNS_ERROR",
    "OTHER_HTTP_ERROR",
    "TIMEOUT",
    "ROBOTS_OR_BLOCKED",
    "EMPTY_CONTENT",
    "PDF_EXTRACTION_FAILED",
    "UNSUPPORTED_CONTENT",
    "TOO_SHORT",
    "OTHER",
}

HTML_EXTRACTION_METHODS = {
    "TRAFILATURA",
    "DOM_FALLBACK",
    "JSON_LD",
    "GENERIC_HTML_FALLBACK",
}

TRANSIENT_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}
NO_RETRY_HTTP_STATUSES = {401, 403, 404, 410}

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "application/pdf;q=0.8,text/plain;q=0.7,*/*;q=0.5"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.7,en;q=0.6",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
}

PROVENANCE_ARRAY_FIELDS = [
    "crop_keys",
    "scenarios",
    "weather_variables",
    "actions",
    "discovery_rounds",
    "query_families",
]

PROVENANCE_SINGULAR_FIELDS = {
    "crop_keys": "crop_key",
    "scenarios": "scenario",
    "weather_variables": "weather_variable",
    "actions": "action",
    "discovery_rounds": "discovery_round",
    "query_families": "query_family",
}

CORPUS_SCHEMA_DEFAULTS = {
    "source_id": "",
    "canonical_url": "",
    "original_url": "",
    "requested_url": "",
    "final_url": "",
    "title": "",
    "source_tier": "",
    "source_weight": "",
    "source_category": "",
    "authority_level": "",
    "publisher_name": "",
    "publisher_verified": "",
    "content_fit": "",
    "crop_key": "",
    "crop_keys": [],
    "scenario": "",
    "scenarios": [],
    "weather_variable": "",
    "weather_variables": [],
    "action": "",
    "actions": [],
    "discovery_round": "",
    "discovery_rounds": [],
    "query_family": "",
    "query_families": [],
    "content_type": "",
    "fetch_status": "",
    "http_status": "",
    "attempt_count": 0,
    "extraction_status": "",
    "extraction_method": "",
    "extraction_attempts": [],
    "extraction_attempt_details": [],
    "failure_reason": "",
    "failure_message": "",
    "failure_detail": "",
    "duplicate_of": "",
    "source_ids": [],
    "duplicate_source_ids": [],
    "raw_path": "",
    "clean_path": "",
    "metadata_path": "",
    "failed_path": "",
    "retrieved_at": "",
    "character_count": 0,
    "word_count": 0,
    "content_hash": "",
    "content_similarity_signature": "",
}

ARTICLE_CONTAINER_SELECTORS = [
    "article",
    "main",
    ".article-content",
    ".article-body",
    ".post-content",
    ".blog-content",
    ".entry-content",
    ".content",
    '[itemprop="articleBody"]',
]


class CorpusCollectionError(Exception):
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
        self.reason = reason if reason in FAILURE_REASONS else "OTHER"
        self.message = message
        self.detail = detail
        self.attempts = list(attempts or [])
        self.attempt_details = list(attempt_details or [])
        self.http_status = http_status
        self.attempt_count = attempt_count
        self.final_url = final_url
        super().__init__(f"{self.reason}: {self.message}")


class BasicHTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        tag = tag.casefold()
        if tag in HTML_SKIP_TAGS:
            self.skip_depth += 1
            return
        if tag in {"p", "br", "div", "section", "article", "main", "li"}:
            self.parts.append("\n")
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n")

    def handle_endtag(self, tag):
        tag = tag.casefold()
        if tag in HTML_SKIP_TAGS and self.skip_depth:
            self.skip_depth -= 1
            return
        if tag in {"p", "div", "section", "article", "main", "li"}:
            self.parts.append("\n")
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n")

    def handle_data(self, data):
        if self.skip_depth:
            return
        text = data.strip()
        if text:
            self.parts.append(text)
            self.parts.append(" ")

    def text(self):
        return normalize_text("".join(self.parts))


def configure_stdout():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def repo_path(path):
    if not path:
        return ""
    try:
        return str(Path(path).resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def read_jsonl(path):
    if not path.exists():
        raise FileNotFoundError(f"Missing JSONL file: {path}")

    rows = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSONL at {path}:{line_number}: {error}"
                ) from error
    return rows


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2, sort_keys=True)


def read_json(path):
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def ensure_corpus_dirs():
    for path in (RAW_DIR, CLEAN_DIR, METADATA_DIR, FAILED_DIR):
        path.mkdir(parents=True, exist_ok=True)


def parse_json_list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if not isinstance(value, str) or not value.strip():
        return []
    text = value.strip()
    if text[0] not in "[{":
        return [text]
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return []
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        return [payload]
    return []


def append_unique(values, value):
    if value is None:
        return
    value = str(value).strip()
    if value and value not in values:
        values.append(value)


def registry_references(row):
    references = []
    for value in parse_json_list(row.get("query_references_json")):
        if isinstance(value, dict):
            references.append(value)
    for value in parse_json_list(row.get("query_references")):
        if isinstance(value, dict):
            references.append(value)
    return references


def registry_values(row, field):
    values = []
    append_unique(values, row.get(field))

    aggregate_fields = {
        "crop_key": ("crop_keys_json", "crop_keys"),
        "scenario": ("scenarios_json", "weather_hazards_json", "scenarios", "weather_hazards"),
        "weather_variable": ("weather_variables_json", "weather_variables"),
        "action": ("actions_json", "actions"),
        "discovery_round": ("discovery_rounds_json", "discovery_rounds"),
        "query_family": ("query_families_json", "query_families"),
    }
    for aggregate_field in aggregate_fields.get(field, ()):
        for value in parse_json_list(row.get(aggregate_field)):
            if not isinstance(value, dict):
                append_unique(values, value)

    for reference in registry_references(row):
        value = reference.get(field)
        if not value and field == "scenario":
            value = reference.get("weather_scenario")
        append_unique(values, value)

    return values


def source_id(row):
    candidate_id = str(row.get("candidate_id") or "").strip()
    if candidate_id:
        return candidate_id
    url = str(row.get("canonical_url") or row.get("url") or "").strip()
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12].upper()
    return f"SRC-{digest}"


def safe_source_id(row):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", source_id(row)).strip("_")


def eligible_sources(rows):
    return [
        row
        for row in rows
        if row.get("source_tier") in ELIGIBLE_SOURCE_TIERS
    ]


def content_type_hint(row):
    source_type = str(row.get("source_type") or "").casefold()
    url = str(row.get("canonical_url") or row.get("url") or "")
    path = urlsplit(url).path.casefold()
    if source_type == "pdf" or path.endswith(".pdf"):
        return "pdf"
    return "html"


def detect_content_kind(content_type, body, row, final_url=""):
    content_type_lower = (content_type or "").casefold()
    final_path = urlsplit(final_url or "").path.casefold()
    body_head = (body or b"")[:2048].lstrip().lower()
    hint = content_type_hint(row)

    if body_head.startswith(b"%pdf"):
        return "PDF"
    if (
        body_head.startswith(b"<!doctype html")
        or body_head.startswith(b"<html")
        or b"<html" in body_head[:512]
    ):
        return "HTML"
    if "application/pdf" in content_type_lower or final_path.endswith(".pdf"):
        return "PDF"
    if "html" in content_type_lower:
        return "HTML"
    if "text/plain" in content_type_lower:
        return "TEXT"
    if hint == "pdf":
        return "PDF"
    return "UNSUPPORTED"


def raw_extension(content_type, body, row, final_url=""):
    kind = detect_content_kind(content_type, body, row, final_url=final_url)
    if kind == "PDF":
        return ".pdf"
    if kind == "HTML":
        return ".html"
    if kind == "TEXT":
        return ".txt"
    return ".bin"


def charset_from_content_type(content_type):
    match = re.search(r"charset=([^;]+)", content_type or "", flags=re.I)
    if match:
        return match.group(1).strip("\"' ")
    return "utf-8"


def decode_body(body, content_type):
    encoding = charset_from_content_type(content_type)
    try:
        return body.decode(encoding, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def normalize_text(text):
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    lines = [line.strip() for line in text.split("\n")]
    cleaned_lines = []
    previous_line = None
    for line in lines:
        if not line:
            if cleaned_lines and cleaned_lines[-1] != "":
                cleaned_lines.append("")
            continue
        if line == previous_line:
            continue
        cleaned_lines.append(line)
        previous_line = line
    cleaned = "\n".join(cleaned_lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def normalized_content_signature(text):
    normalized = str(text or "").casefold()
    normalized = re.sub(r"https?://\S+", " ", normalized)
    normalized = re.sub(r"[^\w\s%°.,/-]+", " ", normalized, flags=re.UNICODE)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def content_hash(text):
    return hashlib.sha256(
        normalized_content_signature(text).encode("utf-8")
    ).hexdigest()


def content_similarity_signature(text, token_limit=240):
    tokens = re.findall(r"\w+", normalized_content_signature(text), flags=re.UNICODE)
    return " ".join(tokens[:token_limit])


def word_count(text):
    return len(re.findall(r"\w+", text or "", flags=re.UNICODE))


def has_any(text, terms):
    text = str(text or "").casefold()
    return any(term.casefold() in text for term in terms)


def validate_clean_text(text, row):
    characters = len(text)
    words = word_count(text)
    folded = text.casefold()

    if not text.strip():
        raise CorpusCollectionError("EMPTY_CONTENT", "extracted text is empty")

    if has_any(folded[:3000], ERROR_PAGE_MARKERS):
        raise CorpusCollectionError(
            "EMPTY_CONTENT",
            "extracted text appears to be a login/error/block page",
        )

    if characters < MIN_CHARACTER_COUNT or words < MIN_WORD_COUNT:
        raise CorpusCollectionError(
            "TOO_SHORT",
            f"extracted text is too short ({characters} characters, {words} words)",
        )

    if not has_any(folded, AGRICULTURAL_TEXT_MARKERS):
        raise CorpusCollectionError(
            "EMPTY_CONTENT",
            "extracted text lacks meaningful agricultural markers",
        )

    return True


def http_failure_reason(status_code):
    try:
        status_code = int(status_code)
    except (TypeError, ValueError):
        return "OTHER_HTTP_ERROR"
    if status_code == 403:
        return "HTTP_403"
    if status_code == 401:
        return "HTTP_401"
    if status_code == 404:
        return "HTTP_404"
    if status_code == 410:
        return "HTTP_410"
    if status_code == 429:
        return "HTTP_429"
    if 500 <= status_code <= 599:
        return "HTTP_5XX"
    return "OTHER_HTTP_ERROR"


def retry_after_seconds(value, now=None):
    if not value:
        return None
    text = str(value).strip()
    if text.isdigit():
        return max(0.0, float(text))
    try:
        retry_at = parsedate_to_datetime(text)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return max(0.0, (retry_at - current).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def truncate_detail(text, limit=500):
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


class FetchClient:
    def __init__(
        self,
        session=None,
        connect_timeout=DEFAULT_CONNECT_TIMEOUT_SECONDS,
        read_timeout=DEFAULT_TIMEOUT_SECONDS,
        max_attempts=REQUEST_ATTEMPTS,
        domain_delay=DEFAULT_DOMAIN_DELAY_SECONDS,
        sleep_func=time.sleep,
        monotonic_func=time.monotonic,
    ):
        if session is None:
            try:
                import requests
            except ImportError as error:
                raise RuntimeError(
                    "requests is not installed; install dependencies with pip install -r requirements.txt"
                ) from error
            session = requests.Session()

        self.session = session
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self.max_attempts = max_attempts
        self.domain_delay = domain_delay
        self.sleep = sleep_func
        self.monotonic = monotonic_func
        self.last_request_at = {}

        headers = getattr(self.session, "headers", None)
        if headers is not None:
            headers.update(BROWSER_HEADERS)

    def throttle(self, url):
        if self.domain_delay <= 0:
            return
        domain = (urlsplit(url).netloc or "").casefold()
        if not domain:
            return
        current = self.monotonic()
        previous = self.last_request_at.get(domain)
        if previous is not None:
            wait_seconds = self.domain_delay - (current - previous)
            if wait_seconds > 0:
                self.sleep(wait_seconds)
        self.last_request_at[domain] = self.monotonic()

    def request_once(self, url):
        return self.session.get(
            url,
            headers=BROWSER_HEADERS,
            timeout=(self.connect_timeout, self.read_timeout),
            allow_redirects=True,
        )

    def backoff_delay(self, attempt, response=None):
        retry_after = None
        if response is not None:
            headers = getattr(response, "headers", {}) or {}
            retry_after = retry_after_seconds(headers.get("Retry-After"))
        if retry_after is not None:
            return min(retry_after, 10.0)
        return float(2 ** (attempt - 1))

    def error_from_response(self, response, attempt_count):
        status = getattr(response, "status_code", "")
        final_url = getattr(response, "url", "") or ""
        reason = http_failure_reason(status)
        return CorpusCollectionError(
            reason,
            f"HTTP {status} while fetching {final_url or 'source URL'}",
            detail=truncate_detail(getattr(response, "text", "") or ""),
            http_status=status,
            attempt_count=attempt_count,
            final_url=final_url,
        )

    def error_from_exception(self, error, attempt_count, url):
        module = error.__class__.__module__
        name = error.__class__.__name__
        text = str(error)
        final_url = url
        if "requests" in module:
            if name == "ConnectTimeout":
                reason = "CONNECT_TIMEOUT"
            elif name == "ReadTimeout":
                reason = "READ_TIMEOUT"
            elif name == "Timeout":
                reason = "TIMEOUT"
            elif name in {"ConnectionError", "SSLError", "ProxyError"}:
                folded = text.casefold()
                if any(token in folded for token in ("name or service not known", "nodename nor servname", "temporary failure in name resolution", "getaddrinfo", "dns")):
                    reason = "DNS_ERROR"
                else:
                    reason = "CONNECTION_ERROR"
            else:
                reason = "OTHER"
            return CorpusCollectionError(
                reason,
                f"{name} while fetching {url}",
                detail=truncate_detail(text),
                attempt_count=attempt_count,
                final_url=final_url,
            )
        if isinstance(error, TimeoutError):
            return CorpusCollectionError(
                "TIMEOUT",
                f"timeout while fetching {url}",
                detail=truncate_detail(text),
                attempt_count=attempt_count,
                final_url=final_url,
            )
        return CorpusCollectionError(
            "OTHER",
            f"network error while fetching {url}: {text}",
            detail=truncate_detail(text),
            attempt_count=attempt_count,
            final_url=final_url,
        )

    def is_transient_exception(self, error):
        module = error.__class__.__module__
        name = error.__class__.__name__
        if "requests" in module:
            return name in {
                "ConnectTimeout",
                "ReadTimeout",
                "Timeout",
                "ConnectionError",
                "SSLError",
                "ProxyError",
            }
        return isinstance(error, TimeoutError)

    def fetch(self, url):
        last_error = None
        for attempt in range(1, self.max_attempts + 1):
            self.throttle(url)
            response = None
            try:
                response = self.request_once(url)
                status = int(getattr(response, "status_code", 0) or 0)
                if 200 <= status < 300:
                    return {
                        "body": getattr(response, "content", b"") or b"",
                        "content_type": response.headers.get("Content-Type", ""),
                        "final_url": getattr(response, "url", "") or url,
                        "http_status": status,
                        "attempt_count": attempt,
                    }

                last_error = self.error_from_response(response, attempt)
                if status in NO_RETRY_HTTP_STATUSES or status not in TRANSIENT_HTTP_STATUSES:
                    raise last_error
            except CorpusCollectionError:
                raise
            except Exception as error:
                last_error = self.error_from_exception(error, attempt, url)
                if not self.is_transient_exception(error):
                    raise last_error from error

            if attempt < self.max_attempts:
                self.sleep(self.backoff_delay(attempt, response=response))

        if last_error:
            raise last_error
        raise CorpusCollectionError(
            "OTHER",
            f"unknown fetch failure for {url}",
            attempt_count=self.max_attempts,
            final_url=url,
        )


def fetch_url(url, timeout, attempts=REQUEST_ATTEMPTS):
    client = FetchClient(read_timeout=timeout, max_attempts=attempts)
    return client.fetch(url)


def extraction_attempt(method, text, row, note=""):
    normalized = normalize_text(text)
    attempt = {
        "method": method,
        "characters": len(normalized),
        "words": word_count(normalized),
        "status": "FAILED",
        "reason": "",
        "message": "",
        "note": note,
    }
    try:
        validate_clean_text(normalized, row)
    except CorpusCollectionError as error:
        attempt["reason"] = error.reason
        attempt["message"] = error.message
        attempt["detail"] = error.detail
        return normalized, attempt, error
    attempt["status"] = "SUCCESS"
    return normalized, attempt, None


def html_failure_detail(attempt_details):
    compact = []
    for detail in attempt_details:
        compact.append(
            {
                "method": detail.get("method", ""),
                "status": detail.get("status", ""),
                "reason": detail.get("reason", ""),
                "message": detail.get("message", ""),
                "characters": detail.get("characters", 0),
                "words": detail.get("words", 0),
                "note": detail.get("note", ""),
            }
        )
    return json.dumps(compact, ensure_ascii=False)


def bs4_soup(html):
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return None
    return BeautifulSoup(html, "html.parser")


def clean_soup_boilerplate(soup):
    for element in soup.select(
        "script, style, noscript, svg, nav, header, footer, aside, form, "
        "button, iframe, .menu, .navbar, .navigation, .breadcrumb, .breadcrumbs, "
        ".comment, .comments, .related, .sidebar, .widget, .advertisement, .ads"
    ):
        element.decompose()


def soup_text(element):
    for tag in element.find_all(
        [
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "p",
            "li",
            "tr",
            "table",
            "section",
            "article",
            "br",
        ]
    ):
        tag.insert_before("\n")
        tag.insert_after("\n")
    return normalize_text(element.get_text("\n", strip=True))


def dom_fallback_texts(html):
    soup = bs4_soup(html)
    if soup is None:
        return []

    clean_soup_boilerplate(soup)
    candidates = []
    seen = set()
    for selector in ARTICLE_CONTAINER_SELECTORS:
        for element in soup.select(selector):
            text = soup_text(element)
            signature = normalized_content_signature(text)
            if signature and signature not in seen:
                seen.add(signature)
                candidates.append((selector, text))

    candidates.sort(key=lambda item: len(item[1]), reverse=True)
    return candidates


def generic_html_texts(html):
    soup = bs4_soup(html)
    if soup is not None:
        clean_soup_boilerplate(soup)
        if soup.body:
            return [("body", soup_text(soup.body))]

    parser = BasicHTMLTextExtractor()
    parser.feed(html)
    return [("html_parser", parser.text())]


def json_ld_nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from json_ld_nodes(item)
    elif isinstance(value, dict):
        yield value
        graph = value.get("@graph")
        if graph is not None:
            yield from json_ld_nodes(graph)


def json_ld_type_names(node):
    raw_type = node.get("@type") or node.get("type") or ""
    if isinstance(raw_type, list):
        values = raw_type
    else:
        values = [raw_type]
    return {str(value).casefold() for value in values}


def json_ld_article_texts(html):
    soup = bs4_soup(html)
    script_texts = []
    if soup is not None:
        for script in soup.find_all("script"):
            script_type = script.get("type") or ""
            if "ld+json" in script_type.casefold():
                script_texts.append(script.string or script.get_text(" ", strip=True))
    else:
        pattern = re.compile(
            r"<script[^>]+type=[\"'][^\"']*ld\+json[^\"']*[\"'][^>]*>(.*?)</script>",
            flags=re.IGNORECASE | re.DOTALL,
        )
        script_texts = pattern.findall(html)

    candidates = []
    for script_text in script_texts:
        try:
            payload = json.loads(script_text.strip())
        except json.JSONDecodeError:
            continue
        for node in json_ld_nodes(payload):
            type_names = json_ld_type_names(node)
            if not type_names.intersection(
                {
                    "article",
                    "blogposting",
                    "newsarticle",
                    "techarticle",
                    "report",
                }
            ):
                continue
            article_body = node.get("articleBody") or node.get("text") or ""
            if isinstance(article_body, list):
                article_body = "\n".join(str(item) for item in article_body)
            parts = [
                node.get("headline") or node.get("name") or "",
                node.get("description") or "",
                article_body,
            ]
            text = normalize_text("\n\n".join(str(part) for part in parts if part))
            if text:
                candidates.append(text)
    candidates.sort(key=len, reverse=True)
    return candidates


def extract_html_text(html, url, row):
    attempt_details = []
    attempted_methods = []
    best_error = None
    best_text_length = 0

    try:
        import trafilatura
    except ImportError:
        trafilatura = None

    attempted_methods.append("TRAFILATURA")
    if trafilatura is not None:
        extracted = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=True,
            favor_precision=True,
        )
        text, detail, error = extraction_attempt(
            "TRAFILATURA",
            extracted or "",
            row,
            note="main-text extraction",
        )
        attempt_details.append(detail)
        if error is None:
            return text, "TRAFILATURA", attempted_methods, attempt_details
        best_error = error
        best_text_length = len(text)
    else:
        attempt_details.append(
            {
                "method": "TRAFILATURA",
                "characters": 0,
                "words": 0,
                "status": "SKIPPED",
                "reason": "OTHER",
                "message": "trafilatura is not installed",
                "note": "install dependencies with pip install -r requirements.txt",
            }
        )

    attempted_methods.append("DOM_FALLBACK")
    for selector, candidate_text in dom_fallback_texts(html):
        text, detail, error = extraction_attempt(
            "DOM_FALLBACK",
            candidate_text,
            row,
            note=f"selector={selector}",
        )
        attempt_details.append(detail)
        if error is None:
            return text, "DOM_FALLBACK", attempted_methods, attempt_details
        if best_error is None or len(text) > best_text_length:
            best_error = error
            best_text_length = len(text)

    attempted_methods.append("JSON_LD")
    for candidate_text in json_ld_article_texts(html):
        text, detail, error = extraction_attempt(
            "JSON_LD",
            candidate_text,
            row,
            note="schema.org article body",
        )
        attempt_details.append(detail)
        if error is None:
            return text, "JSON_LD", attempted_methods, attempt_details
        best_error = error
        best_text_length = max(best_text_length, len(text))

    attempted_methods.append("GENERIC_HTML_FALLBACK")
    for selector, candidate_text in generic_html_texts(html):
        text, detail, error = extraction_attempt(
            "GENERIC_HTML_FALLBACK",
            candidate_text,
            row,
            note=f"selector={selector}",
        )
        attempt_details.append(detail)
        if error is None:
            return text, "GENERIC_HTML_FALLBACK", attempted_methods, attempt_details
        if best_error is None or len(text) > best_text_length:
            best_error = error
            best_text_length = len(text)

    if not attempt_details:
        raise CorpusCollectionError(
            "EMPTY_CONTENT",
            "HTML extraction failed; no extractor produced text",
            detail="no extraction attempts produced text",
            attempts=attempted_methods,
            attempt_details=attempt_details,
        )

    if best_error is None:
        best_error = CorpusCollectionError(
            "EMPTY_CONTENT",
            "HTML extraction failed after all fallback stages",
        )

    raise CorpusCollectionError(
        best_error.reason,
        "HTML extraction failed after TRAFILATURA, DOM_FALLBACK, JSON_LD, and GENERIC_HTML_FALLBACK",
        detail=html_failure_detail(attempt_details),
        attempts=attempted_methods,
        attempt_details=attempt_details,
    )


def extract_pdf_text(body):
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise CorpusCollectionError(
            "PDF_EXTRACTION_FAILED",
            "pypdf is not installed; install dependencies with pip install -r requirements.txt",
        ) from error

    try:
        reader = PdfReader(BytesIO(body))
        parts = []
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if page_text.strip():
                parts.append(f"[Page {page_number}]\n{page_text.strip()}")
        text = normalize_text("\n\n".join(parts))
    except Exception as error:
        raise CorpusCollectionError("PDF_EXTRACTION_FAILED", str(error)) from error

    if not text:
        raise CorpusCollectionError(
            "PDF_EXTRACTION_FAILED",
            "PDF text extraction returned no text; document may be scanned",
        )
    return text, "PDF_TEXT"


def extract_text(body, content_type, row, final_url=""):
    if not body:
        raise CorpusCollectionError(
            "EMPTY_CONTENT",
            "HTTP body is empty",
            detail="fetch succeeded but returned zero bytes",
        )

    kind = detect_content_kind(content_type, body, row, final_url=final_url)
    if kind == "PDF":
        text, method = extract_pdf_text(body)
        validate_clean_text(text, row)
        detail = {
            "method": method,
            "characters": len(text),
            "words": word_count(text),
            "status": "SUCCESS",
            "reason": "",
            "message": "",
            "note": "PDF text extraction",
        }
        return text, method, [method], [detail]
    if kind == "HTML":
        html = decode_body(body, content_type)
        if not html.strip():
            raise CorpusCollectionError(
                "EMPTY_CONTENT",
                "decoded HTML body is empty",
                detail=f"content_type={content_type or 'unknown'}",
            )
        return extract_html_text(
            html,
            row.get("canonical_url") or row.get("url") or "",
            row,
        )
    if kind == "TEXT":
        text = normalize_text(decode_body(body, content_type))
        validate_clean_text(text, row)
        detail = {
            "method": "PLAIN_TEXT",
            "characters": len(text),
            "words": word_count(text),
            "status": "SUCCESS",
            "reason": "",
            "message": "",
            "note": "plain text response",
        }
        return text, "PLAIN_TEXT", ["PLAIN_TEXT"], [detail]
    raise CorpusCollectionError(
        "UNSUPPORTED_CONTENT",
        f"unsupported content type: {content_type or 'unknown'}",
        detail=f"detected_kind={kind}; final_url={final_url or ''}",
    )


def base_metadata(row, raw_path="", clean_path="", metadata_path="", failed_path=""):
    crops = registry_values(row, "crop_key")
    scenarios = registry_values(row, "scenario")
    weather_variables = registry_values(row, "weather_variable")
    actions = registry_values(row, "action")
    discovery_rounds = registry_values(row, "discovery_round")
    query_families = registry_values(row, "query_family")

    return {
        "source_id": source_id(row),
        "canonical_url": row.get("canonical_url") or row.get("url") or "",
        "original_url": row.get("url") or row.get("canonical_url") or "",
        "requested_url": row.get("canonical_url") or row.get("url") or "",
        "final_url": "",
        "title": row.get("title") or "",
        "source_tier": row.get("source_tier") or "",
        "source_weight": row.get("source_weight") or "",
        "source_category": row.get("source_category") or "",
        "authority_level": row.get("authority_level") or "",
        "publisher_name": row.get("publisher_name") or "",
        "publisher_verified": row.get("publisher_verified"),
        "content_fit": row.get("content_fit") or "",
        "crop_key": row.get("crop_key") or (crops[0] if crops else ""),
        "crop_keys": crops,
        "scenario": row.get("scenario") or (scenarios[0] if scenarios else ""),
        "scenarios": scenarios,
        "weather_variable": row.get("weather_variable") or (weather_variables[0] if weather_variables else ""),
        "weather_variables": weather_variables,
        "action": row.get("action") or (actions[0] if actions else ""),
        "actions": actions,
        "discovery_round": row.get("discovery_round") or (discovery_rounds[0] if discovery_rounds else ""),
        "discovery_rounds": discovery_rounds,
        "query_family": row.get("query_family") or (query_families[0] if query_families else ""),
        "query_families": query_families,
        "retrieved_at": "",
        "content_type": "",
        "fetch_status": "",
        "http_status": "",
        "attempt_count": 0,
        "raw_path": repo_path(raw_path),
        "clean_path": repo_path(clean_path),
        "metadata_path": repo_path(metadata_path),
        "failed_path": repo_path(failed_path),
        "extraction_status": "",
        "extraction_method": "",
        "extraction_attempts": [],
        "extraction_attempt_details": [],
        "character_count": 0,
        "word_count": 0,
        "content_hash": "",
        "duplicate_of": "",
        "failure_reason": "",
        "failure_message": "",
        "failure_detail": "",
        "source_ids": [source_id(row)],
        "duplicate_source_ids": [],
    }


def metadata_paths(row, raw_extension_value=".html"):
    name = safe_source_id(row)
    return {
        "raw": RAW_DIR / f"{name}{raw_extension_value}",
        "clean": CLEAN_DIR / f"{name}.txt",
        "metadata": METADATA_DIR / f"{name}.json",
        "failed": FAILED_DIR / f"{name}.json",
    }


def write_document_metadata(metadata):
    metadata_path = PROJECT_ROOT / metadata["metadata_path"]
    write_json(metadata_path, metadata)


def write_failed_metadata(metadata):
    failed_path = PROJECT_ROOT / metadata["failed_path"]
    write_json(failed_path, metadata)


def duplicate_lookup(existing_documents):
    by_hash = {}
    for document in existing_documents:
        if document.get("extraction_status") != "SUCCESS":
            continue
        source = document.get("duplicate_of") or document.get("source_id")
        if document.get("content_hash"):
            by_hash.setdefault(document["content_hash"], source)
    return by_hash


def check_duplicate(metadata, text, existing_documents):
    by_hash = duplicate_lookup(existing_documents)
    exact_hash = content_hash(text)
    signature = content_similarity_signature(text)

    if exact_hash in by_hash:
        return by_hash[exact_hash], exact_hash, signature

    return "", exact_hash, signature


def collect_one_source(row, existing_documents, fetch_client):
    url = row.get("canonical_url") or row.get("url") or ""
    if not url:
        raise CorpusCollectionError("OTHER", "source has no URL")

    fetched = fetch_client.fetch(url)
    body = fetched["body"]
    content_type = fetched["content_type"]
    extension = raw_extension(
        content_type,
        body,
        row,
        final_url=fetched.get("final_url", ""),
    )
    paths = metadata_paths(row, extension)
    metadata = base_metadata(
        row,
        raw_path=paths["raw"],
        clean_path=paths["clean"],
        metadata_path=paths["metadata"],
        failed_path=paths["failed"],
    )
    metadata["retrieved_at"] = utc_now()
    metadata["content_type"] = content_type or "unknown"
    metadata["fetch_status"] = "SUCCESS"
    metadata["http_status"] = fetched.get("http_status", "")
    metadata["attempt_count"] = fetched.get("attempt_count", 0)
    metadata["final_url"] = fetched.get("final_url", "") or url

    paths["raw"].parent.mkdir(parents=True, exist_ok=True)
    paths["raw"].write_bytes(body)

    try:
        text, method, attempts, attempt_details = extract_text(
            body,
            content_type,
            row,
            final_url=fetched.get("final_url", ""),
        )
    except CorpusCollectionError as error:
        error.http_status = error.http_status or fetched.get("http_status", "")
        error.attempt_count = error.attempt_count or fetched.get("attempt_count", 0)
        error.final_url = error.final_url or fetched.get("final_url", "") or url
        error.fetch_status = "SUCCESS"
        raise

    duplicate_of, exact_hash, signature = check_duplicate(
        metadata,
        text,
        existing_documents,
    )
    metadata["content_hash"] = exact_hash
    metadata["content_similarity_signature"] = signature
    metadata["character_count"] = len(text)
    metadata["word_count"] = word_count(text)
    metadata["extraction_attempts"] = attempts
    metadata["extraction_attempt_details"] = attempt_details

    if duplicate_of:
        metadata["extraction_status"] = "DUPLICATE"
        metadata["extraction_method"] = method
        metadata["duplicate_of"] = duplicate_of
        metadata["clean_path"] = ""
        write_document_metadata(metadata)
        return metadata

    paths["clean"].parent.mkdir(parents=True, exist_ok=True)
    paths["clean"].write_text(text + "\n", encoding="utf-8")

    metadata["extraction_status"] = "SUCCESS"
    metadata["extraction_method"] = method
    write_document_metadata(metadata)
    return metadata


def failed_document(row, error):
    paths = metadata_paths(row, ".failed")
    metadata = base_metadata(
        row,
        raw_path="",
        clean_path="",
        metadata_path=paths["metadata"],
        failed_path=paths["failed"],
    )
    metadata["retrieved_at"] = utc_now()
    metadata["extraction_status"] = "FAILED"
    metadata["extraction_method"] = ""
    if isinstance(error, CorpusCollectionError):
        metadata["fetch_status"] = getattr(error, "fetch_status", "") or "FAILED"
        metadata["failure_reason"] = error.reason
        metadata["failure_message"] = error.message
        metadata["failure_detail"] = error.detail
        metadata["extraction_attempts"] = error.attempts
        metadata["extraction_attempt_details"] = error.attempt_details
        metadata["http_status"] = error.http_status
        metadata["attempt_count"] = error.attempt_count
        metadata["final_url"] = error.final_url
    else:
        metadata["failure_reason"] = "OTHER"
        metadata["failure_message"] = str(error)
        metadata["failure_detail"] = ""
    write_failed_metadata(metadata)
    write_document_metadata(metadata)
    return metadata


def load_existing_corpus(path):
    if not path.exists():
        return []
    return [normalize_corpus_record(row) for row in read_jsonl(path)]


def stable_unique(values):
    output = []
    for value in values or []:
        if value is None:
            continue
        text = str(value).strip()
        if text and text not in output:
            output.append(text)
    return sorted(output)


def normalize_corpus_record(row):
    normalized = dict(row or {})
    for field, default in CORPUS_SCHEMA_DEFAULTS.items():
        if field not in normalized:
            normalized[field] = list(default) if isinstance(default, list) else default

    for field in PROVENANCE_ARRAY_FIELDS + [
        "source_ids",
        "duplicate_source_ids",
        "extraction_attempts",
        "extraction_attempt_details",
    ]:
        if not isinstance(normalized.get(field), list):
            normalized[field] = parse_json_list(normalized.get(field))

    for field in PROVENANCE_ARRAY_FIELDS + ["source_ids", "duplicate_source_ids"]:
        normalized[field] = stable_unique(normalized.get(field))

    sid = normalized.get("source_id") or source_id(normalized)
    normalized["source_id"] = sid
    if sid not in normalized["source_ids"]:
        normalized["source_ids"] = stable_unique(normalized["source_ids"] + [sid])

    method_map = {
        "html_parser": "GENERIC_HTML_FALLBACK",
        "pypdf": "PDF_TEXT",
        "PYPDF": "PDF_TEXT",
        "content_duplicate_detection": "CONTENT_DUPLICATE",
    }
    method = normalized.get("extraction_method")
    normalized["extraction_method"] = method_map.get(method, method)

    if normalized.get("extraction_status") in {"SUCCESS", "DUPLICATE"}:
        normalized["failure_reason"] = ""
        normalized["failure_message"] = ""
        normalized["failure_detail"] = ""
        normalized["fetch_status"] = normalized.get("fetch_status") or "SUCCESS"
    elif normalized.get("extraction_status") == "FAILED":
        normalized["fetch_status"] = normalized.get("fetch_status") or "FAILED"

    for array_field, singular_field in PROVENANCE_SINGULAR_FIELDS.items():
        values = normalized.get(array_field) or []
        if normalized.get(singular_field):
            values = [normalized[singular_field]] + values
        values = stable_unique(values)
        normalized[array_field] = values
        normalized[singular_field] = normalized.get(singular_field) or (values[0] if values else "")

    return normalized


def resolve_duplicate_target(source_id_value, document_by_id):
    seen = set()
    current = source_id_value
    while current:
        if current in seen:
            return "", "duplicate cycle detected"
        seen.add(current)
        document = document_by_id.get(current)
        if not document:
            return "", "duplicate target missing"
        status = document.get("extraction_status")
        if status == "SUCCESS":
            return current, ""
        if status != "DUPLICATE":
            return "", "duplicate target is not SUCCESS"
        current = document.get("duplicate_of") or ""
    return "", "duplicate target empty"


def merge_document_provenance(target, source):
    changed = False
    for field in PROVENANCE_ARRAY_FIELDS:
        before = list(target.get(field) or [])
        merged = stable_unique(before + list(source.get(field) or []))
        if merged != before:
            target[field] = merged
            singular = PROVENANCE_SINGULAR_FIELDS[field]
            target[singular] = target.get(singular) or (merged[0] if merged else "")
            changed = True

    before_sources = list(target.get("source_ids") or [])
    merged_sources = stable_unique(before_sources + [source.get("source_id")] + list(source.get("source_ids") or []))
    if merged_sources != before_sources:
        target["source_ids"] = merged_sources
        changed = True

    before_duplicates = list(target.get("duplicate_source_ids") or [])
    merged_duplicates = stable_unique(before_duplicates + [source.get("source_id")] + list(source.get("duplicate_source_ids") or []))
    if merged_duplicates != before_duplicates:
        target["duplicate_source_ids"] = merged_duplicates
        changed = True

    return changed


def propagate_duplicate_provenance(documents):
    document_by_id = corpus_document_map(documents)
    merge_count = 0
    issues = []

    for document in documents:
        if document.get("extraction_status") != "DUPLICATE":
            continue
        duplicate_id = document.get("source_id") or ""
        target_id, issue = resolve_duplicate_target(document.get("duplicate_of") or "", document_by_id)
        if issue:
            issues.append(f"{duplicate_id}: {issue}")
            continue
        if document.get("duplicate_of") != target_id:
            document["duplicate_of"] = target_id
        target = document_by_id[target_id]
        if merge_document_provenance(target, document):
            merge_count += 1

    return merge_count, issues


def reconcile_progress(progress, documents):
    progress["completed_source_ids"] = stable_unique(
        successful_document_ids(documents) | valid_duplicate_document_ids(documents)
    )
    progress["failed_source_ids"] = stable_unique(
        document.get("source_id")
        for document in documents
        if document.get("source_id") and document.get("extraction_status") == "FAILED"
    )
    progress["duplicate_source_ids"] = stable_unique(valid_duplicate_document_ids(documents))
    progress["updated_at"] = utc_now()
    return progress


def load_progress(path):
    progress = read_json(path)
    if progress.get("stage") != "A5":
        return new_progress()
    progress.setdefault("stage", "A5")
    progress.setdefault("mode", "corpus_collection")
    progress.setdefault("started_at", utc_now())
    progress.setdefault("completed_source_ids", [])
    progress.setdefault("failed_source_ids", [])
    progress.setdefault("duplicate_source_ids", [])
    progress.setdefault("processed_sources", 0)
    progress.setdefault("failures", [])
    return progress


def new_progress():
    return {
        "stage": "A5",
        "mode": "corpus_collection",
        "started_at": utc_now(),
        "completed_source_ids": [],
        "failed_source_ids": [],
        "duplicate_source_ids": [],
        "processed_sources": 0,
        "failures": [],
    }


def append_progress_unique(progress, field, value):
    values = progress.setdefault(field, [])
    if value and value not in values:
        values.append(value)


def remove_progress_value(progress, field, value):
    values = progress.setdefault(field, [])
    progress[field] = [item for item in values if item != value]


def corpus_document_map(documents):
    mapped = {}
    for document in documents:
        if document.get("source_id"):
            mapped[document["source_id"]] = document
    return mapped


def successful_document_ids(documents):
    return {
        document.get("source_id")
        for document in documents
        if document.get("source_id")
        and document.get("extraction_status") == "SUCCESS"
    }


def valid_duplicate_document_ids(documents):
    document_by_id = corpus_document_map(documents)
    valid = set()
    for document in documents:
        if document.get("extraction_status") != "DUPLICATE":
            continue
        target_id, issue = resolve_duplicate_target(
            document.get("duplicate_of") or "",
            document_by_id,
        )
        if not issue and target_id:
            valid.add(document.get("source_id"))
    return valid


def failed_document_ids(documents, progress):
    failed = {
        document.get("source_id")
        for document in documents
        if document.get("source_id") and document.get("extraction_status") == "FAILED"
    }
    failed.update(progress.get("failed_source_ids", []) or [])
    return {value for value in failed if value}


def completed_document_ids(documents, progress):
    completed = {
        value
        for value in (progress.get("completed_source_ids", []) or [])
        if value
    }
    completed.update(successful_document_ids(documents))
    completed.update(valid_duplicate_document_ids(documents))
    completed.difference_update(failed_document_ids(documents, progress))
    return completed


def select_pending_rows(eligible_rows, documents, progress, args):
    if args.retry_failed:
        retry_ids = failed_document_ids(documents, progress)
        already_completed = successful_document_ids(documents) | valid_duplicate_document_ids(documents)
        return [
            row
            for row in eligible_rows
            if source_id(row) in retry_ids and source_id(row) not in already_completed
        ]

    if getattr(args, "recover_coverage_gaps", False):
        gaps = coverage_gaps_after_extraction(canonical_success_documents(documents))
        gap_values = set(gaps["crop"]) | set(gaps["scenario"]) | set(gaps["weather_variable"])
        retry_ids = failed_document_ids(documents, progress)
        return [
            row
            for row in eligible_rows
            if source_id(row) in retry_ids
            and (
                set(registry_values(row, "crop_key"))
                | set(registry_values(row, "scenario"))
                | set(registry_values(row, "weather_variable"))
            ).intersection(gap_values)
        ]

    completed = completed_document_ids(documents, progress)
    pending = [
        row
        for row in eligible_rows
        if args.force or source_id(row) not in completed
    ]
    if not args.all:
        pending = pending[: args.limit]
    return pending


def source_type_group(row):
    hint = content_type_hint(row)
    return "PDF" if hint == "pdf" else "HTML"


def document_content_kind(document):
    content_type = str(document.get("content_type") or "").casefold()
    final_url = str(document.get("final_url") or document.get("canonical_url") or "")
    raw_path = str(document.get("raw_path") or "").casefold()
    method = str(document.get("extraction_method") or "")
    if method == "PDF_TEXT" or "application/pdf" in content_type or final_url.casefold().endswith(".pdf") or raw_path.endswith(".pdf"):
        return "PDF"
    if method in HTML_EXTRACTION_METHODS or "html" in content_type or raw_path.endswith(".html"):
        return "HTML"
    if method == "PLAIN_TEXT":
        return "TEXT"
    return "UNKNOWN"


def canonical_success_documents(documents):
    return [
        document
        for document in documents
        if document.get("extraction_status") == "SUCCESS"
    ]


def metadata_file_path(value):
    if not value:
        return None
    path = Path(value)
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def integrity_audit(registry_rows, eligible_rows, documents, progress):
    issues = []
    eligible_ids = {source_id(row) for row in eligible_rows}
    document_ids = [document.get("source_id") for document in documents if document.get("source_id")]
    document_by_id = corpus_document_map(documents)
    status_counts = Counter(document.get("extraction_status") for document in documents)

    if len(eligible_ids) != len(eligible_rows):
        issues.append("eligible source IDs are not unique")
    duplicates = [sid for sid, count in Counter(document_ids).items() if count > 1]
    if duplicates:
        issues.append(f"duplicate corpus source IDs: {', '.join(sorted(duplicates)[:10])}")

    unknown_documents = sorted(set(document_ids) - eligible_ids)
    if unknown_documents:
        issues.append(f"corpus records not present in eligible A4 sources: {', '.join(unknown_documents[:10])}")

    known_statuses = {"SUCCESS", "FAILED", "DUPLICATE"}
    unknown_statuses = sorted(
        str(status)
        for status in status_counts
        if status and status not in known_statuses
    )
    if unknown_statuses:
        issues.append(f"unknown extraction statuses: {', '.join(unknown_statuses)}")

    for document in documents:
        sid = document.get("source_id") or ""
        status = document.get("extraction_status")
        for field in PROVENANCE_ARRAY_FIELDS:
            values = document.get(field) or []
            if values != stable_unique(values):
                issues.append(f"{sid}: provenance field {field} is not deterministic/unique")

        if status == "SUCCESS":
            if document.get("failure_reason"):
                issues.append(f"{sid}: SUCCESS has failure_reason")
            clean_path = metadata_file_path(document.get("clean_path"))
            if not clean_path or not clean_path.exists():
                issues.append(f"{sid}: SUCCESS missing clean file")
                continue
            try:
                clean_text = clean_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                issues.append(f"{sid}: clean file is not valid UTF-8")
                continue
            actual_words = word_count(clean_text)
            recorded_words = int(document.get("word_count") or 0)
            if abs(actual_words - recorded_words) > max(5, int(recorded_words * 0.03)):
                issues.append(f"{sid}: word_count mismatch clean={actual_words} metadata={recorded_words}")

        if status == "DUPLICATE":
            target_id, issue = resolve_duplicate_target(document.get("duplicate_of") or "", document_by_id)
            if issue:
                issues.append(f"{sid}: {issue}")
            elif document.get("duplicate_of") != target_id:
                issues.append(f"{sid}: duplicate chain should resolve directly to {target_id}")

    success_clean_paths = {
        str(metadata_file_path(document.get("clean_path")).resolve())
        for document in documents
        if document.get("extraction_status") == "SUCCESS"
        and metadata_file_path(document.get("clean_path"))
    }
    if CLEAN_DIR.exists():
        for clean_file in CLEAN_DIR.glob("*.txt"):
            if str(clean_file.resolve()) not in success_clean_paths:
                issues.append(f"clean file has no SUCCESS registry row: {repo_path(clean_file)}")

    completed_ids = set(progress.get("completed_source_ids", []) or [])
    failed_ids = set(progress.get("failed_source_ids", []) or [])
    duplicate_ids = set(progress.get("duplicate_source_ids", []) or [])
    success_ids = successful_document_ids(documents)
    valid_duplicate_ids = valid_duplicate_document_ids(documents)
    failed_registry_ids = {
        document.get("source_id")
        for document in documents
        if document.get("extraction_status") == "FAILED"
    }

    stale_completed_failed = sorted((completed_ids & failed_registry_ids) | (completed_ids & failed_ids))
    if stale_completed_failed:
        issues.append(f"checkpoint marks FAILED rows completed: {', '.join(stale_completed_failed[:10])}")
    invalid_duplicate_progress = sorted(duplicate_ids - valid_duplicate_ids)
    if invalid_duplicate_progress:
        issues.append(f"checkpoint duplicate ids without valid SUCCESS target: {', '.join(invalid_duplicate_progress[:10])}")

    pending_ids = sorted(eligible_ids - set(document_ids))
    return {
        "issue_count": len(issues),
        "issues": issues,
        "status_counts": {
            str(key): value
            for key, value in sorted(status_counts.items(), key=lambda item: str(item[0]))
        },
        "eligible_sources": len(eligible_ids),
        "pending_sources": len(pending_ids),
        "success_sources": len(success_ids),
        "failed_sources": len(failed_registry_ids),
        "duplicate_sources": len(valid_duplicate_ids),
        "checkpoint_completed": len(completed_ids),
        "checkpoint_failed": len(failed_ids),
        "checkpoint_duplicates": len(duplicate_ids),
    }


def build_summary(
    registry_rows,
    eligible_rows,
    documents,
    progress,
    dry_run=False,
    output_path=CORPUS_DOCUMENTS_JSONL,
    summary_path=SUMMARY_JSON,
    progress_path=PROGRESS_JSON,
):
    accepted_documents = canonical_success_documents(documents)
    duplicate_documents = [
        document
        for document in documents
        if document.get("extraction_status") == "DUPLICATE"
    ]
    failed_documents = [
        document
        for document in documents
        if document.get("extraction_status") == "FAILED"
    ]

    successful_or_duplicate = [
        document
        for document in documents
        if document.get("extraction_status") in {"SUCCESS", "DUPLICATE"}
    ]

    coverage_gaps = coverage_gaps_after_extraction(accepted_documents)
    audit = integrity_audit(registry_rows, eligible_rows, documents, progress)
    if dry_run:
        status = "A5_DRY_RUN_READY"
    elif audit["issue_count"]:
        status = "A5_AUDIT_FAILED"
    elif any(coverage_gaps.values()):
        status = "A5_REPLACEMENT_SOURCE_REQUIRED"
    else:
        status = "A5_READY_FOR_A6"

    summary = {
        "generated_at": utc_now(),
        "stage": "A5",
        "mode": "dry_run" if dry_run else "corpus_collection",
        "status": status,
        "registry_rows": len(registry_rows),
        "eligible_sources": len(eligible_rows),
        "core_sources": sum(1 for row in eligible_rows if row.get("source_tier") == "CORE"),
        "supporting_sources": sum(1 for row in eligible_rows if row.get("source_tier") == "SUPPORTING"),
        "completed": len(successful_or_duplicate) + len(failed_documents),
        "successful_extraction": len(accepted_documents),
        "failed": len(failed_documents),
        "duplicates": len(duplicate_documents),
        "html": sum(1 for row in eligible_rows if source_type_group(row) == "HTML"),
        "pdf": sum(1 for row in eligible_rows if source_type_group(row) == "PDF"),
        "html_success": sum(1 for document in accepted_documents if document_content_kind(document) == "HTML"),
        "pdf_success": sum(1 for document in accepted_documents if document_content_kind(document) == "PDF"),
        "total_clean_documents": len(accepted_documents),
        "total_words": sum(int(document.get("word_count") or 0) for document in accepted_documents),
        "by_crop": count_document_values(accepted_documents, "crop_keys"),
        "by_scenario": count_document_values(accepted_documents, "scenarios"),
        "by_weather_variable": count_document_values(accepted_documents, "weather_variables"),
        "coverage_gaps": coverage_gaps,
        "integrity_audit": audit,
        "extraction_methods": dict(sorted(Counter(
            document.get("extraction_method")
            for document in documents
            if document.get("extraction_method")
        ).items())),
        "failure_reasons": dict(sorted(Counter(document.get("failure_reason") for document in failed_documents if document.get("failure_reason")).items())),
        "progress": progress,
        "outputs": {
            "raw_dir": str(RAW_DIR),
            "clean_dir": str(CLEAN_DIR),
            "metadata_dir": str(METADATA_DIR),
            "failed_dir": str(FAILED_DIR),
            "corpus_documents_jsonl": str(output_path),
            "summary_json": str(summary_path),
            "progress_json": str(progress_path),
        },
    }
    return summary


def count_document_values(documents, field):
    counts = Counter()
    for document in documents:
        for value in document.get(field, []) or []:
            if value:
                counts[value] += 1
    return dict(sorted(counts.items()))


def coverage_gaps_after_extraction(documents):
    crop_values = set()
    scenario_values = set()
    variable_values = set()

    for document in documents:
        crop_values.update(document.get("crop_keys", []) or [])
        scenario_values.update(document.get("scenarios", []) or [])
        variable_values.update(document.get("weather_variables", []) or [])

    required_crops = {
        "cai_xanh",
        "ngo",
        "cai_cuc",
        "rau_muong",
        "xa_lach",
    }
    required_variables = set(REQUIRED_WEATHER_VARIABLES)
    required_scenarios = set(REQUIRED_SCENARIOS)

    return {
        "crop": sorted(required_crops - crop_values),
        "scenario": sorted(required_scenarios - scenario_values),
        "weather_variable": sorted(required_variables - variable_values),
    }


def print_summary(summary):
    print("=" * 80)
    print("AGRI RAG - A5 CORPUS COLLECTION")
    print("=" * 80)
    print(f"Eligible sources       : {summary['eligible_sources']}")
    print(f"CORE sources           : {summary['core_sources']}")
    print(f"SUPPORTING sources     : {summary['supporting_sources']}")
    print()
    print(f"Completed              : {summary['completed']}")
    print(f"Successful extraction  : {summary['successful_extraction']}")
    print(f"Failed                 : {summary['failed']}")
    print(f"Duplicates             : {summary['duplicates']}")
    print()
    print(f"HTML                   : {summary['html']}")
    print(f"PDF                    : {summary['pdf']}")
    print(f"HTML success           : {summary.get('html_success', 0)}")
    print(f"PDF success            : {summary.get('pdf_success', 0)}")
    print(f"Total clean documents  : {summary['total_clean_documents']}")
    print(f"Total words            : {summary['total_words']}")
    print()
    print("Coverage gaps after successful extraction:")
    for label in ("crop", "scenario", "weather_variable"):
        values = summary["coverage_gaps"][label]
        print(f"  {label:<16}: {', '.join(values) if values else 'none'}")
    if summary.get("extraction_methods"):
        print()
        print("Extraction methods:")
        for method, count in summary["extraction_methods"].items():
            print(f"  {method:<16}: {count}")
    print()
    print(f"Duplicate provenance merges: {summary.get('duplicate_provenance_merges', 0)}")
    print(f"Audit issues          : {summary.get('integrity_audit', {}).get('issue_count', 0)}")
    print(f"Final status          : {summary.get('status')}")


def run_self_tests():
    class FakeResponse:
        def __init__(
            self,
            status_code=200,
            content=b"<html></html>",
            url="https://example.org/page",
            headers=None,
            text="",
        ):
            self.status_code = status_code
            self.content = content
            self.url = url
            self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
            self.text = text

    class FakeSession:
        def __init__(self, outcomes):
            self.outcomes = list(outcomes)
            self.calls = []
            self.headers = {}

        def get(self, url, headers=None, timeout=None, allow_redirects=True):
            self.calls.append(
                {
                    "url": url,
                    "headers": headers or {},
                    "timeout": timeout,
                    "allow_redirects": allow_redirects,
                }
            )
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

    ConnectTimeout = type("ConnectTimeout", (Exception,), {})
    ConnectTimeout.__module__ = "requests.exceptions"

    response_200 = FakeResponse(
        status_code=200,
        content=b"<html><main>ok</main></html>",
        url="https://example.org/page",
    )
    session = FakeSession([response_200])
    client = FetchClient(
        session=session,
        sleep_func=lambda seconds: None,
        domain_delay=0,
    )
    fetched = client.fetch("https://example.org/page")
    assert fetched["http_status"] == 200
    assert fetched["final_url"] == "https://example.org/page"
    assert fetched["attempt_count"] == 1
    assert session.calls[0]["allow_redirects"] is True
    assert session.calls[0]["headers"]["Accept-Language"].startswith("vi-VN")
    assert session.calls[0]["timeout"] == (
        DEFAULT_CONNECT_TIMEOUT_SECONDS,
        DEFAULT_TIMEOUT_SECONDS,
    )

    redirected = FakeResponse(
        status_code=200,
        content=b"redirected",
        url="https://example.org/final",
    )
    client = FetchClient(
        session=FakeSession([redirected]),
        sleep_func=lambda seconds: None,
        domain_delay=0,
    )
    assert client.fetch("https://example.org/start")["final_url"] == "https://example.org/final"

    sleep_calls = []
    client = FetchClient(
        session=FakeSession([ConnectTimeout("temporary timeout"), response_200]),
        sleep_func=lambda seconds: sleep_calls.append(seconds),
        domain_delay=0,
    )
    assert client.fetch("https://example.org/timeout")["attempt_count"] == 2
    assert sleep_calls == [1.0]

    sleep_calls = []
    response_429 = FakeResponse(
        status_code=429,
        url="https://example.org/rate",
        headers={"Retry-After": "2", "Content-Type": "text/html"},
    )
    client = FetchClient(
        session=FakeSession([response_429, response_200]),
        sleep_func=lambda seconds: sleep_calls.append(seconds),
        domain_delay=0,
    )
    assert client.fetch("https://example.org/rate")["attempt_count"] == 2
    assert sleep_calls == [2.0]

    sleep_calls = []
    response_500 = FakeResponse(status_code=500, url="https://example.org/error")
    client = FetchClient(
        session=FakeSession([response_500, response_200]),
        sleep_func=lambda seconds: sleep_calls.append(seconds),
        domain_delay=0,
    )
    assert client.fetch("https://example.org/error")["attempt_count"] == 2
    assert sleep_calls == [1.0]

    response_403 = FakeResponse(status_code=403, url="https://example.org/forbidden")
    session = FakeSession([response_403, response_200])
    client = FetchClient(
        session=session,
        sleep_func=lambda seconds: None,
        domain_delay=0,
    )
    try:
        client.fetch("https://example.org/forbidden")
    except CorpusCollectionError as error:
        assert error.reason == "HTTP_403"
        assert error.http_status == 403
        assert error.attempt_count == 1
    else:
        raise AssertionError("HTTP 403 was retried or accepted")
    assert len(session.calls) == 1

    clock = {"value": 0.0}
    throttled_sleeps = []

    def fake_monotonic():
        return clock["value"]

    def fake_sleep(seconds):
        throttled_sleeps.append(seconds)
        clock["value"] += seconds

    client = FetchClient(
        session=FakeSession([response_200, response_200]),
        sleep_func=fake_sleep,
        monotonic_func=fake_monotonic,
        domain_delay=1.5,
    )
    client.fetch("https://example.org/a")
    client.fetch("https://example.org/b")
    assert throttled_sleeps == [1.5]

    row = {
        "candidate_id": "TEST",
        "canonical_url": "https://example.org/rau",
        "source_tier": "SUPPORTING",
        "crop_keys_json": json.dumps(["rau_muong"], ensure_ascii=False),
        "weather_variables_json": json.dumps(["wind_gust"], ensure_ascii=False),
        "query_references_json": json.dumps(
            [
                {
                    "crop_key": "cai_xanh",
                    "scenario": "storm_typhoon",
                    "weather_variable": "wind_speed",
                    "action": "crop_protection",
                    "discovery_round": 3,
                    "query_family": "targeted_weather_gap",
                }
            ],
            ensure_ascii=False,
        ),
    }
    assert registry_values(row, "crop_key") == ["rau_muong", "cai_xanh"]
    assert registry_values(row, "weather_variable") == ["wind_gust", "wind_speed"]
    assert registry_values(row, "discovery_round") == ["3"]

    long_agri_text = (
        "Kỹ thuật trồng rau màu trong nông nghiệp cần tưới nước, thoát nước, "
        "quản lý đất, phòng trừ sâu bệnh và theo dõi sinh trưởng cây trồng. "
        * 8
    )
    validate_clean_text(long_agri_text, row)

    article_response = FakeResponse(
        status_code=200,
        content=(
            "<html><body><main><h1>Kỹ thuật rau màu</h1><p>"
            + long_agri_text
            + "</p></main></body></html>"
        ).encode("utf-8"),
        url="https://example.org/article",
    )
    client = FetchClient(
        session=FakeSession([article_response]),
        sleep_func=lambda seconds: None,
        domain_delay=0,
    )
    fetched = client.fetch("https://example.org/article")
    text, method, _, _ = extract_text(
        fetched["body"],
        fetched["content_type"],
        row,
    )
    assert method in HTML_EXTRACTION_METHODS
    assert "Kỹ thuật rau màu" in text

    response_404 = FakeResponse(
        status_code=404,
        url="https://example.org/missing",
        text="not found",
    )
    try:
        FetchClient(
            session=FakeSession([response_404]),
            sleep_func=lambda seconds: None,
            domain_delay=0,
        ).fetch("https://example.org/missing")
    except CorpusCollectionError as error:
        assert error.reason == "HTTP_404"
        assert error.http_status == 404
        assert error.final_url == "https://example.org/missing"
        assert error.attempt_count == 1
    else:
        raise AssertionError("HTTP 404 was not recorded as a fetch failure")

    FakeConnectionError = type("ConnectionError", (Exception,), {})
    FakeConnectionError.__module__ = "requests.exceptions"
    dns_error = FakeConnectionError("Temporary failure in name resolution: getaddrinfo")
    try:
        FetchClient(
            session=FakeSession([dns_error, dns_error, dns_error]),
            sleep_func=lambda seconds: None,
            domain_delay=0,
        ).fetch("https://missing.example.org")
    except CorpusCollectionError as error:
        assert error.reason == "DNS_ERROR"
    else:
        raise AssertionError("DNS-like connection failure was not classified")

    assert detect_content_kind("text/html", b"<!doctype html><html></html>", row) == "HTML"
    assert detect_content_kind("application/pdf", b"%PDF-1.4", row) == "PDF"
    assert detect_content_kind("application/octet-stream", b"%PDF-1.4", row, "https://example.org/doc.html") == "PDF"
    assert detect_content_kind("application/pdf", b"<html></html>", row, "https://example.org/doc.pdf") == "HTML"

    class FakeTrafilatura:
        text = long_agri_text

        @staticmethod
        def extract(*args, **kwargs):
            return FakeTrafilatura.text

    sentinel = object()
    original_trafilatura = sys.modules.get("trafilatura", sentinel)
    sys.modules["trafilatura"] = FakeTrafilatura
    try:
        html = f"""
        <html><body><nav>Menu</nav><article><h1>Kỹ thuật trồng rau</h1>
        <p>{long_agri_text}</p></article><footer>Footer</footer></body></html>
        """
        text, method, attempts, details = extract_html_text(
            html,
            "https://example.org",
            row,
        )
        assert method == "TRAFILATURA"
        assert attempts == ["TRAFILATURA"]
        assert details[0]["status"] == "SUCCESS"
        assert "Kỹ thuật trồng rau màu" in text

        FakeTrafilatura.text = "Kỹ thuật trồng rau."
        dom_html = f"""
        <html><body><nav>Menu</nav><div class="article-content">
        <h1>Phục hồi rau màu sau mưa bão</h1>
        <p>{long_agri_text}</p>
        </div><footer>Footer</footer></body></html>
        """
        text, method, attempts, details = extract_html_text(
            dom_html,
            "https://example.org",
            row,
        )
        assert method == "DOM_FALLBACK"
        assert attempts == ["TRAFILATURA", "DOM_FALLBACK"]
        assert "Menu" not in text
        assert "Footer" not in text
        assert "Phục hồi rau màu" in text

        article_html = f"""
        <html><body><main><h1>Kỹ thuật tưới rau</h1>
        <ul><li>Tưới nước theo độ ẩm đất.</li><li>Thoát nước sau mưa.</li></ul>
        <p>{long_agri_text}</p></main></body></html>
        """
        text, method, _, _ = extract_html_text(article_html, "https://example.org", row)
        assert method == "DOM_FALLBACK"
        assert "Tưới nước theo độ ẩm đất" in text

        FakeTrafilatura.text = ""
        nav_only_html = """
        <html><body><nav>Trang chủ Danh mục Liên hệ</nav>
        <footer>Copyright Cookie login</footer></body></html>
        """
        try:
            extract_html_text(nav_only_html, "https://example.org", row)
        except CorpusCollectionError as error:
            assert error.reason in {"EMPTY_CONTENT", "TOO_SHORT"}
            assert "GENERIC_HTML_FALLBACK" in error.detail
        else:
            raise AssertionError("navigation-only HTML was not rejected")

        json_ld_html = """
        <html><body><nav>Menu</nav>
        <script type="application/ld+json">
        {
          "@type": "Article",
          "headline": "Quản lý rau màu trong thời tiết bất lợi",
          "articleBody": "%s"
        }
        </script>
        </body></html>
        """ % long_agri_text
        text, method, attempts, _ = extract_html_text(
            json_ld_html,
            "https://example.org",
            row,
        )
        assert method == "JSON_LD"
        assert attempts == ["TRAFILATURA", "DOM_FALLBACK", "JSON_LD"]

        generic_html = f"""
        <html><body><div><h1>Hướng dẫn canh tác rau màu</h1>
        <p>{long_agri_text}</p></div></body></html>
        """
        text, method, attempts, _ = extract_html_text(
            generic_html,
            "https://example.org",
            row,
        )
        assert method == "GENERIC_HTML_FALLBACK"
        assert attempts == [
            "TRAFILATURA",
            "DOM_FALLBACK",
            "JSON_LD",
            "GENERIC_HTML_FALLBACK",
        ]
    finally:
        if original_trafilatura is sentinel:
            sys.modules.pop("trafilatura", None)
        else:
            sys.modules["trafilatura"] = original_trafilatura

    class FakePdfPage:
        def __init__(self, text):
            self._text = text

        def extract_text(self):
            return self._text

    class FakePdfReader:
        pages = [FakePdfPage(long_agri_text), FakePdfPage("Trang 2\n" + long_agri_text)]

        def __init__(self, stream):
            pass

    class FakeEmptyPdfReader:
        pages = [FakePdfPage("")]

        def __init__(self, stream):
            pass

    class FakePdfModule:
        PdfReader = FakePdfReader

    original_pypdf = sys.modules.get("pypdf", sentinel)
    sys.modules["pypdf"] = FakePdfModule
    try:
        text, method = extract_pdf_text(b"%PDF-1.4 fake")
        assert method == "PDF_TEXT"
        assert "[Page 1]" in text
        FakePdfModule.PdfReader = FakeEmptyPdfReader
        try:
            extract_pdf_text(b"%PDF-1.4 fake empty")
        except CorpusCollectionError as error:
            assert error.reason == "PDF_EXTRACTION_FAILED"
        else:
            raise AssertionError("empty/scanned PDF did not fail safely")
    finally:
        if original_pypdf is sentinel:
            sys.modules.pop("pypdf", None)
        else:
            sys.modules["pypdf"] = original_pypdf

    try:
        validate_clean_text("login access denied", row)
    except CorpusCollectionError as error:
        assert error.reason == "EMPTY_CONTENT"
    else:
        raise AssertionError("login/error page was not rejected")

    document = base_metadata(row)
    document["extraction_status"] = "SUCCESS"
    document["source_id"] = "DOC-1"
    document["content_hash"] = content_hash(long_agri_text)
    document["content_similarity_signature"] = content_similarity_signature(long_agri_text)
    duplicate_of, _, _ = check_duplicate(base_metadata(row), long_agri_text, [document])
    assert duplicate_of == "DOC-1"

    canonical = normalize_corpus_record(
        {
            "source_id": "CANON",
            "extraction_status": "SUCCESS",
            "clean_path": "",
            "word_count": 0,
            "weather_variables": [],
            "crop_keys": ["cai_xanh"],
        }
    )
    duplicate = normalize_corpus_record(
        {
            "source_id": "DUP",
            "extraction_status": "DUPLICATE",
            "duplicate_of": "CANON",
            "weather_variables": ["rainfall"],
            "scenarios": ["heavy_rain"],
            "actions": ["drainage"],
        }
    )
    merge_count, merge_issues = propagate_duplicate_provenance([canonical, duplicate])
    assert merge_count == 1
    assert not merge_issues
    assert "rainfall" in canonical["weather_variables"]
    assert "DUP" in canonical["duplicate_source_ids"]
    assert not coverage_gaps_after_extraction([canonical])["weather_variable"].count("rainfall")

    eligible = [
        {"candidate_id": "FAILED", "canonical_url": "https://example.org/failed"},
        {"candidate_id": "OK", "canonical_url": "https://example.org/ok"},
    ]
    documents = [
        {"source_id": source_id(eligible[0]), "extraction_status": "FAILED"},
        {"source_id": source_id(eligible[1]), "extraction_status": "SUCCESS"},
    ]
    progress = {
        "completed_source_ids": [source_id(eligible[0]), source_id(eligible[1])],
        "failed_source_ids": [source_id(eligible[0])],
    }
    retry_args = argparse.Namespace(retry_failed=True, all=False, limit=None, force=False)
    retry_rows = select_pending_rows(eligible, documents, progress, retry_args)
    assert [source_id(row) for row in retry_rows] == [source_id(eligible[0])]
    normal_args = argparse.Namespace(retry_failed=False, recover_coverage_gaps=False, all=False, limit=10, force=False)
    normal_rows = select_pending_rows(eligible, documents, progress, normal_args)
    assert [source_id(row) for row in normal_rows] == [source_id(eligible[0])]
    assert source_id(eligible[1]) not in [source_id(row) for row in retry_rows]


def run_dry_run(args):
    run_self_tests()
    registry_rows = read_jsonl(args.registry)
    eligible_rows = eligible_sources(registry_rows)
    documents = load_existing_corpus(args.output)
    duplicate_merge_count, duplicate_issues = propagate_duplicate_provenance(documents)
    summary = build_summary(
        registry_rows,
        eligible_rows,
        documents,
        new_progress(),
        dry_run=True,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    summary["duplicate_provenance_merges"] = duplicate_merge_count
    summary["duplicate_provenance_issues"] = duplicate_issues
    print_summary(summary)
    print()
    print("Dry run: no corpus files written and no URLs fetched.")
    return summary


def run_audit(args):
    run_self_tests()
    ensure_corpus_dirs()
    registry_rows = read_jsonl(args.registry)
    eligible_rows = eligible_sources(registry_rows)
    documents = load_existing_corpus(args.output)
    progress = load_progress(args.progress)
    summary = save_outputs(
        documents,
        progress,
        registry_rows,
        eligible_rows,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    print_summary(summary)
    issues = summary.get("integrity_audit", {}).get("issues", [])
    if issues:
        print()
        print("Audit issue samples:")
        for issue in issues[:20]:
            print(f"  - {issue}")
    print()
    print(f"Corpus registry        : {args.output}")
    print(f"Summary                : {args.summary}")
    print(f"Checkpoint             : {args.progress}")
    return summary


def save_outputs(
    documents,
    progress,
    registry_rows,
    eligible_rows,
    output_path=CORPUS_DOCUMENTS_JSONL,
    summary_path=SUMMARY_JSON,
    progress_path=PROGRESS_JSON,
):
    documents = [normalize_corpus_record(document) for document in documents]
    duplicate_merge_count, duplicate_issues = propagate_duplicate_provenance(documents)
    reconcile_progress(progress, documents)
    write_jsonl(output_path, documents)
    write_json(progress_path, progress)
    summary = build_summary(
        registry_rows,
        eligible_rows,
        documents,
        progress,
        dry_run=False,
        output_path=output_path,
        summary_path=summary_path,
        progress_path=progress_path,
    )
    summary["duplicate_provenance_merges"] = duplicate_merge_count
    summary["duplicate_provenance_issues"] = duplicate_issues
    write_json(summary_path, summary)
    for document in documents:
        if document.get("metadata_path"):
            write_document_metadata(document)
    return summary


def run_collection(args):
    run_self_tests()
    ensure_corpus_dirs()
    registry_rows = read_jsonl(args.registry)
    eligible_rows = eligible_sources(registry_rows)
    documents = load_existing_corpus(args.output)
    propagate_duplicate_provenance(documents)
    document_by_id = corpus_document_map(documents)
    progress = new_progress() if args.force else load_progress(args.progress)

    completed = completed_document_ids(documents, progress)
    previously_failed = failed_document_ids(documents, progress)
    pending_rows = select_pending_rows(eligible_rows, documents, progress, args)
    retry_source_ids = (
        {source_id(row) for row in pending_rows}
        if args.retry_failed or args.recover_coverage_gaps
        else set()
    )
    fetch_client = FetchClient(
        connect_timeout=args.connect_timeout,
        read_timeout=args.timeout,
        max_attempts=REQUEST_ATTEMPTS,
        domain_delay=args.domain_delay,
    )

    print("=" * 80)
    print("AGRI RAG - A5 CORPUS COLLECTION")
    print("=" * 80)
    print(f"Eligible sources       : {len(eligible_rows)}")
    print(f"Already completed      : {len(completed)}")
    if args.retry_failed:
        print(f"Failed eligible retry  : {len(previously_failed)}")
    if args.recover_coverage_gaps:
        gaps = coverage_gaps_after_extraction(canonical_success_documents(documents))
        print("Coverage gaps targeted :")
        for label in ("crop", "scenario", "weather_variable"):
            values = gaps[label]
            print(f"  {label:<16}: {', '.join(values) if values else 'none'}")
    print(f"Selected this run      : {len(pending_rows)}")
    print(f"Checkpoint             : {args.progress}")

    for index, row in enumerate(pending_rows, start=1):
        sid = source_id(row)
        print(f"[{index}/{len(pending_rows)}] {sid} | {row.get('source_tier')} | {row.get('title', '')[:100]}")
        try:
            metadata = collect_one_source(
                row,
                list(document_by_id.values()),
                fetch_client=fetch_client,
            )
            document_by_id[sid] = metadata
            if metadata["extraction_status"] == "DUPLICATE":
                append_progress_unique(progress, "duplicate_source_ids", sid)
            append_progress_unique(progress, "completed_source_ids", sid)
            remove_progress_value(progress, "failed_source_ids", sid)
        except Exception as error:
            metadata = failed_document(row, error)
            document_by_id[sid] = metadata
            append_progress_unique(progress, "failed_source_ids", sid)
            remove_progress_value(progress, "completed_source_ids", sid)
            progress.setdefault("failures", []).append(
                {
                    "source_id": sid,
                    "url": row.get("canonical_url") or row.get("url") or "",
                    "reason": metadata["failure_reason"],
                    "message": metadata["failure_message"],
                    "detail": metadata.get("failure_detail", ""),
                }
            )

        progress["processed_sources"] = int(progress.get("processed_sources") or 0) + 1
        progress["updated_at"] = utc_now()
        progress["last_source_id"] = sid
        save_outputs(
            list(document_by_id.values()),
            progress,
            registry_rows,
            eligible_rows,
            output_path=args.output,
            summary_path=args.summary,
            progress_path=args.progress,
        )

    summary = save_outputs(
        list(document_by_id.values()),
        progress,
        registry_rows,
        eligible_rows,
        output_path=args.output,
        summary_path=args.summary,
        progress_path=args.progress,
    )
    print_summary(summary)
    print()
    print(f"Corpus registry        : {args.output}")
    print(f"Summary                : {args.summary}")
    print(f"Checkpoint             : {args.progress}")

    if args.retry_failed or args.recover_coverage_gaps:
        retried_documents = [
            document_by_id.get(sid)
            for sid in retry_source_ids
            if document_by_id.get(sid)
        ]
        recovered = [
            document
            for document in retried_documents
            if document.get("extraction_status") in {"SUCCESS", "DUPLICATE"}
        ]
        still_failed = [
            document
            for document in retried_documents
            if document.get("extraction_status") == "FAILED"
        ]
        print()
        print("Recovery/retry report:")
        print(f"  retried           : {len(retry_source_ids)}")
        print(f"  recovered         : {len(recovered)}")
        print(f"  still failed      : {len(still_failed)}")
        print("  failure reasons   :")
        reason_counts = Counter(
            document.get("failure_reason")
            for document in still_failed
            if document.get("failure_reason")
        )
        if reason_counts:
            for reason, count in sorted(reason_counts.items()):
                print(f"    {reason:<18}: {count}")
        else:
            print("    none")
        print("  extraction methods:")
        method_counts = Counter(
            document.get("extraction_method")
            for document in recovered
            if document.get("extraction_method")
        )
        for method in ("TRAFILATURA", "DOM_FALLBACK", "JSON_LD"):
            print(f"    {method:<18}: {method_counts.get(method, 0)}")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Stage A5 corpus collection from frozen A4 source tiers."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Audit eligible A4 sources and run local self-tests without fetching URLs.",
    )
    mode.add_argument(
        "--all",
        action="store_true",
        help="Collect all pending eligible sources with checkpoint/resume.",
    )
    mode.add_argument(
        "--limit",
        type=int,
        help="Collect at most this many pending eligible sources.",
    )
    mode.add_argument(
        "--retry-failed",
        action="store_true",
        help="Retry only sources currently marked FAILED in the A5 corpus registry/checkpoint.",
    )
    mode.add_argument(
        "--recover-coverage-gaps",
        action="store_true",
        help="Retry only FAILED sources whose provenance could fill current corpus coverage gaps.",
    )
    mode.add_argument(
        "--audit",
        action="store_true",
        help="Run deterministic A5 integrity audit and refresh summary without fetching URLs.",
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=SOURCE_REGISTRY_JSONL,
        help="Frozen A4 source registry JSONL.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=CORPUS_DOCUMENTS_JSONL,
        help="A5 corpus document registry JSONL.",
    )
    parser.add_argument(
        "--summary",
        type=Path,
        default=SUMMARY_JSON,
        help="A5 corpus collection summary JSON.",
    )
    parser.add_argument(
        "--progress",
        type=Path,
        default=PROGRESS_JSON,
        help="A5 corpus collection checkpoint JSON.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Read timeout in seconds per source.",
    )
    parser.add_argument(
        "--connect-timeout",
        type=int,
        default=DEFAULT_CONNECT_TIMEOUT_SECONDS,
        help="Connect timeout in seconds per source.",
    )
    parser.add_argument(
        "--domain-delay",
        type=float,
        default=DEFAULT_DOMAIN_DELAY_SECONDS,
        help="Minimum delay in seconds between requests to the same domain.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Redownload sources even if they are already completed in the checkpoint/corpus registry.",
    )
    return parser.parse_args()


def main():
    configure_stdout()
    args = parse_args()

    if args.timeout < 1:
        raise SystemExit("--timeout must be at least 1.")

    if args.connect_timeout < 1:
        raise SystemExit("--connect-timeout must be at least 1.")

    if args.domain_delay < 0:
        raise SystemExit("--domain-delay must be non-negative.")

    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be at least 1.")

    if args.audit:
        run_audit(args)
        return

    if args.dry_run or (
        not args.all
        and args.limit is None
        and not args.retry_failed
        and not args.recover_coverage_gaps
    ):
        run_dry_run(args)
        return

    run_collection(args)


if __name__ == "__main__":
    main()
