import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parents[2]

CANDIDATES_JSONL = (
    PROJECT_ROOT
    / "data"
    / "agri_rag"
    / "candidates"
    / "candidate_documents.jsonl"
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "agri_rag" / "vetting"

REGISTRY_CSV = OUTPUT_DIR / "source_registry.csv"
REGISTRY_JSONL = OUTPUT_DIR / "source_registry.jsonl"
SUMMARY_JSON = OUTPUT_DIR / "source_vetting_summary.json"
SELECTION_SUMMARY_JSON = OUTPUT_DIR / "source_selection_summary.json"
MANUAL_REVIEW_QUEUE_CSV = OUTPUT_DIR / "manual_review_queue.csv"


VALID_SOURCE_CATEGORIES = {
    "government",
    "university",
    "research_institute",
    "international_organization",
    "scholarly",
    "agricultural_extension",
    "news_media",
    "commercial_agriculture",
    "blog_forum",
    "social_media",
    "unknown",
}

VALID_AUTHORITY_LEVELS = {
    "HIGH",
    "MEDIUM",
    "LOW",
    "UNKNOWN",
}

VALID_GEOGRAPHIC_SCOPES = {
    "VIETNAM",
    "LOCAL_VIETNAM",
    "SOUTHEAST_ASIA",
    "TROPICAL",
    "GLOBAL",
    "UNKNOWN",
}

VALID_TECHNICAL_RELEVANCE = {
    "HIGH",
    "MEDIUM",
    "LOW",
}

VALID_CONTENT_FIT = {
    "DIRECT",
    "SUPPORTING",
    "OFF_TOPIC",
}

VALID_VETTING_STATUS = {
    "APPROVED",
    "REVIEW",
    "REJECTED",
}

VALID_SOURCE_TIERS = {
    "CORE",
    "SUPPORTING",
    "EXCLUDED",
    "MANUAL_REVIEW",
}

SOURCE_TIER_WEIGHTS = {
    "CORE": 1.0,
    "SUPPORTING": 0.7,
    "MANUAL_REVIEW": 0.0,
    "EXCLUDED": 0.0,
}

VALID_MANUAL_DECISIONS = {
    "",
    "KEEP",
    "DROP",
    "REVIEW",
}

REGISTRY_FIELDS = [
    "candidate_id",
    "title",
    "url",
    "canonical_url",
    "source_domain",
    "source_type",
    "language",
    "discovery_channel",
    "crop_key",
    "crop_scope",
    "scenario",
    "weather_variable",
    "action",
    "relevance_status",
    "relevance_score",
    "content_fit",
    "content_fit_reason",
    "publisher_name",
    "publisher_type",
    "publisher_verified",
    "publisher_evidence",
    "publisher_domain_relevance",
    "source_category",
    "authority_level",
    "authority_evidence",
    "geographic_scope",
    "technical_relevance",
    "vetting_status",
    "vetting_reason",
    "source_tier",
    "usage_reason",
    "source_weight",
    "verification_status",
    "verification_notes",
    "manual_decision",
    "manual_note",
    "final_use_status",
    "query_id",
    "original_query_id",
    "original_query_text",
    "search_variant_text",
    "search_variant_type",
    "retrieved_at",
    "matched_crop_terms_json",
    "matched_scenario_terms_json",
    "matched_action_terms_json",
    "relevance_reasons_json",
    "matched_weather_variable_terms_json",
    "crop_keys_json",
    "scenarios_json",
    "weather_variables_json",
    "weather_hazards_json",
    "actions_json",
    "discovery_rounds_json",
    "query_families_json",
    "query_references_json",
]

SOCIAL_DOMAINS = {
    "facebook.com",
    "m.facebook.com",
    "tiktok.com",
    "youtube.com",
    "youtu.be",
    "instagram.com",
    "threads.net",
    "x.com",
    "twitter.com",
}

INTERNATIONAL_ORGANIZATION_DOMAINS = {
    "fao.org",
    "cgiar.org",
    "irri.org",
    "worldbank.org",
    "ifad.org",
    "adb.org",
}

NEWS_DOMAIN_MARKERS = [
    "vnexpress",
    "tuoitre",
    "thanhnien",
    "dantri",
    "nld",
    "vietnamnet",
    "laodong",
    "baomoi",
]

BLOG_FORUM_MARKERS = [
    "blog",
    "forum",
    "wordpress",
    "blogspot",
    "reddit",
    "quora",
]

AGRICULTURE_DOMAIN_MARKERS = [
    "nongnghiep",
    "nongsan",
    "khuyennong",
    "plant",
    "agri",
    "agriculture",
    "horticulture",
    "crop",
]

RESEARCH_DOMAIN_MARKERS = [
    "vaas",
    "iasvn",
    "sofri",
    "nomafsi",
    "iasvn",
    "research",
    "institute",
]

UNSUITABLE_MARKERS = [
    "xoso",
    "xo-so",
    "xổ số",
    "lottery",
    "casino",
    "betting",
    "dream",
    "giac mo",
    "giấc mơ",
    "mo thay",
    "mơ thấy",
    "tu vi",
    "tử vi",
]


def configure_stdout():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def utc_now():
    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_text(text):
    text = str(text or "")
    text = text.casefold()
    text = re.sub(
        r"\s+",
        " ",
        text,
    )
    return text.strip()


def load_jsonl(path):
    if not path.exists():
        raise FileNotFoundError(
            f"Missing A3 candidate registry: {path}. Run Stage A3 first."
        )

    rows = []
    with path.open(
        "r",
        encoding="utf-8",
    ) as file:
        for line_number, line in enumerate(
            file,
            start=1,
        ):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(
                    json.loads(line)
                )
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSONL at {path}:{line_number}: {error}"
                ) from error

    return rows


def write_jsonl(path, rows):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    with path.open(
        "w",
        encoding="utf-8",
    ) as file:
        for row in rows:
            file.write(
                json.dumps(
                    row,
                    ensure_ascii=False,
                    sort_keys=True,
                )
                + "\n"
            )


def write_json(path, payload):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    with path.open(
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            payload,
            file,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )


def write_csv(path, rows):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    with path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=REGISTRY_FIELDS,
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    field: row.get(
                        field,
                        "",
                    )
                    for field in REGISTRY_FIELDS
                }
            )


def json_field(value):
    return json.dumps(
        value or [],
        ensure_ascii=False,
        sort_keys=True,
    )


def append_unique_value(values, value):
    if value is None:
        return
    value = str(value).strip()
    if value and value not in values:
        values.append(value)


def candidate_reference_values(candidate, field):
    values = []
    append_unique_value(
        values,
        candidate.get(field),
    )

    plural_fields = {
        "crop_key": ("crop_keys",),
        "scenario": ("scenarios", "weather_hazards"),
        "weather_variable": ("weather_variables",),
        "action": ("actions",),
        "discovery_round": ("discovery_rounds",),
        "query_family": ("query_families",),
    }
    for plural_field in plural_fields.get(field, ()):
        for value in candidate.get(plural_field, []) or []:
            append_unique_value(values, value)

    for reference in candidate.get("query_references", []) or []:
        if not isinstance(reference, dict):
            continue
        value = reference.get(field)
        if not value and field == "scenario":
            value = reference.get("weather_scenario")
        append_unique_value(values, value)

    return values


def effective_domain(candidate):
    domain = candidate.get(
        "source_domain",
        "",
    )
    if domain:
        return domain.casefold().removeprefix("www.")

    url = candidate.get(
        "canonical_url",
        "",
    ) or candidate.get(
        "url",
        "",
    )
    return urlsplit(
        url
    ).netloc.casefold().removeprefix("www.")


def metadata_text(candidate):
    parts = [
        candidate.get("title", ""),
        candidate.get("snippet", ""),
        candidate.get("abstract", ""),
        " ".join(candidate.get("subjects", []) or []),
        candidate.get("source_domain", ""),
        candidate.get("source_type", ""),
        candidate.get("url", ""),
    ]
    return normalize_text(
        " ".join(parts)
    )


def has_any(text, markers):
    return any(
        marker in text
        for marker in markers
    )


def domain_matches(domain, domains):
    return any(
        domain == item
        or domain.endswith(
            "." + item
        )
        for item in domains
    )


def classify_source_category(candidate):
    domain = effective_domain(candidate)
    text = metadata_text(candidate)
    source_type = normalize_text(
        candidate.get(
            "source_type",
            "",
        )
    )
    discovery_channel = normalize_text(
        candidate.get(
            "discovery_channel",
            "",
        )
    )

    if domain_matches(
        domain,
        SOCIAL_DOMAINS,
    ):
        return (
            "social_media",
            "domain is a social-media platform; classification is preliminary",
        )

    if has_any(
        text,
        UNSUITABLE_MARKERS,
    ):
        return (
            "unknown",
            "metadata contains non-agricultural spam/lottery markers",
        )

    if has_any(
        text,
        AUTHORITY_STUDY_SHARING_MARKERS,
    ):
        return (
            "blog_forum",
            "metadata matches student/study-material sharing platform markers",
        )

    if (
        source_type == "scholarly_record"
        or discovery_channel == "scholarly"
        or domain == "doi.org"
    ):
        return (
            "scholarly",
            "candidate came from scholarly metadata",
        )

    if domain_matches(
        domain,
        INTERNATIONAL_ORGANIZATION_DOMAINS,
    ):
        return (
            "international_organization",
            "domain matches a known international organization pattern",
        )

    if "khuyennong" in domain:
        return (
            "agricultural_extension",
            "domain contains agricultural-extension marker",
        )

    if domain.endswith(".edu.vn") or domain.endswith(".edu"):
        return (
            "unknown",
            "education-like domain suffix alone does not verify a university publisher",
        )

    if has_any(
        domain,
        RESEARCH_DOMAIN_MARKERS,
    ):
        return (
            "research_institute",
            "domain contains research-institute marker",
        )

    if domain.endswith(".gov.vn") or ".gov." in domain:
        return (
            "government",
            "domain indicates government; authority still requires review",
        )

    if has_any(
        domain,
        NEWS_DOMAIN_MARKERS,
    ):
        return (
            "news_media",
            "domain matches news-media marker",
        )

    if has_any(
        domain,
        BLOG_FORUM_MARKERS,
    ):
        return (
            "blog_forum",
            "domain matches blog/forum marker",
        )

    if has_any(
        domain,
        AGRICULTURE_DOMAIN_MARKERS,
    ):
        return (
            "commercial_agriculture",
            "domain contains agricultural marker but ownership is not verified",
        )

    return (
        "unknown",
        "publisher identity cannot be determined from A3 metadata",
    )


def classify_authority(source_category):
    if source_category in {
        "international_organization",
        "university",
        "research_institute",
    }:
        return "HIGH"

    if source_category in {
        "government",
        "scholarly",
        "agricultural_extension",
    }:
        return "MEDIUM"

    if source_category in {
        "commercial_agriculture",
        "news_media",
        "blog_forum",
        "social_media",
    }:
        return "LOW"

    return "UNKNOWN"


def classify_geographic_scope(candidate):
    text = metadata_text(candidate)
    domain = effective_domain(candidate)

    if has_any(
        text,
        [
            "binh dinh",
            "bình định",
            "gia lai",
            "quy nhon",
            "quy nhơn",
        ],
    ):
        return "LOCAL_VIETNAM"

    if (
        domain.endswith(".vn")
        or has_any(
            text,
            [
                "vietnam",
                "viet nam",
                "việt nam",
            ],
        )
    ):
        return "VIETNAM"

    if has_any(
        text,
        [
            "southeast asia",
            "south-east asia",
            "đông nam á",
            "asean",
        ],
    ):
        return "SOUTHEAST_ASIA"

    if has_any(
        text,
        [
            "tropical",
            "subtropical",
            "humid tropics",
            "nhiệt đới",
        ],
    ):
        return "TROPICAL"

    if has_any(
        text,
        [
            "global",
            "worldwide",
            "international",
        ],
    ):
        return "GLOBAL"

    return "UNKNOWN"


def classify_technical_relevance(candidate):
    relevance_status = candidate.get(
        "relevance_status",
        "",
    )
    try:
        relevance_score = int(
            candidate.get(
                "relevance_score",
                0,
            )
        )
    except (TypeError, ValueError):
        relevance_score = 0

    if relevance_status == "direct_match" and relevance_score >= 7:
        return "HIGH"

    if relevance_status == "direct_match":
        return "MEDIUM"

    if relevance_status == "supporting_match" and relevance_score >= 4:
        return "MEDIUM"

    return "LOW"


def list_field(candidate, field):
    value = candidate.get(
        field,
        [],
    )
    if isinstance(value, list):
        return value
    return []


def agriculturally_related(candidate):
    text = metadata_text(candidate)
    return bool(
        list_field(
            candidate,
            "matched_crop_terms",
        )
        or list_field(
            candidate,
            "matched_action_terms",
        )
        or list_field(
            candidate,
            "matched_scenario_terms",
        )
        or has_any(
            text,
            AGRICULTURE_DOMAIN_MARKERS,
        )
        or has_any(
            text,
            [
                "agriculture",
                "agricultural",
                "agronomy",
                "crop",
                "plant",
                "vegetable",
                "horticulture",
                "nông nghiệp",
                "cây trồng",
                "rau",
                "canh tác",
                "chăm sóc",
            ],
        )
    )


def classify_content_fit(candidate):
    relevance_status = candidate.get(
        "relevance_status",
        "",
    )
    matched_crop_terms = list_field(
        candidate,
        "matched_crop_terms",
    )
    matched_scenario_terms = list_field(
        candidate,
        "matched_scenario_terms",
    )
    matched_action_terms = list_field(
        candidate,
        "matched_action_terms",
    )
    text = metadata_text(candidate)

    if relevance_status == "rejected_irrelevant":
        return (
            "OFF_TOPIC",
            "A3 relevance status is rejected_irrelevant",
        )

    if not matched_crop_terms:
        return (
            "OFF_TOPIC",
            "no matched crop/group alias in available metadata",
        )

    if has_any(
        text,
        UNSUITABLE_MARKERS,
    ):
        return (
            "OFF_TOPIC",
            "metadata contains unrelated spam/lottery/lifestyle marker",
        )

    if matched_scenario_terms and (
        relevance_status == "direct_match"
        or matched_action_terms
    ):
        return (
            "DIRECT",
            "matched requested crop/group and weather scenario/action evidence",
        )

    if matched_scenario_terms:
        return (
            "DIRECT",
            "matched requested crop/group and weather scenario evidence",
        )

    if matched_action_terms and agriculturally_related(candidate):
        return (
            "SUPPORTING",
            "matched crop/group and agricultural action evidence, but exact scenario is not clear",
        )

    if agriculturally_related(candidate):
        return (
            "SUPPORTING",
            "agriculturally related to the crop/group, but does not directly match the scenario",
        )

    return (
        "OFF_TOPIC",
        "available metadata does not show agricultural scenario/action relevance",
    )


def unsuitable_for_trusted_source(candidate, source_category):
    text = metadata_text(candidate)

    if candidate.get("relevance_status") == "rejected_irrelevant":
        return True

    if source_category == "social_media":
        return True

    if has_any(
        text,
        UNSUITABLE_MARKERS,
    ):
        return True

    return False


def classify_vetting_status(
    candidate,
    content_fit,
    content_fit_reason,
    source_category,
    authority_level,
    technical_relevance,
    category_reason,
):
    reasons = [
        category_reason,
        f"technical_relevance={technical_relevance}",
        f"authority_level={authority_level}",
    ]

    if content_fit == "OFF_TOPIC":
        return (
            "REJECTED",
            "; ".join(
                [
                    *reasons,
                    f"content_fit_reason={content_fit_reason}",
                    "content does not fit the requested crop/weather topic",
                ]
            ),
        )

    if unsuitable_for_trusted_source(
        candidate,
        source_category,
    ):
        return (
            "REJECTED",
            "; ".join(
                [
                    *reasons,
                    "clearly unsuitable for automatic trusted-source use",
                ]
            ),
        )

    if (
        technical_relevance == "HIGH"
        and authority_level == "HIGH"
    ):
        return (
            "APPROVED",
            "; ".join(
                [
                    *reasons,
                    "strong metadata candidate for later ingestion",
                ]
            ),
        )

    return (
        "REVIEW",
        "; ".join(
            [
                *reasons,
                "requires human review before corpus ingestion",
            ]
        ),
    )


def final_use_status(manual_decision):
    if manual_decision == "KEEP":
        return "INCLUDE"

    if manual_decision == "DROP":
        return "EXCLUDE"

    return "PENDING_MANUAL"


def build_registry_row(candidate):
    source_category, category_reason = classify_source_category(candidate)
    content_fit, content_fit_reason = classify_content_fit(
        candidate
    )
    authority_level = classify_authority(source_category)
    geographic_scope = classify_geographic_scope(candidate)
    technical_relevance = classify_technical_relevance(candidate)
    vetting_status, vetting_reason = classify_vetting_status(
        candidate,
        content_fit,
        content_fit_reason,
        source_category,
        authority_level,
        technical_relevance,
        category_reason,
    )
    manual_decision = ""
    manual_note = ""

    return {
        "candidate_id": candidate.get("candidate_id", ""),
        "title": candidate.get("title", ""),
        "url": candidate.get("url", ""),
        "canonical_url": candidate.get("canonical_url", ""),
        "source_domain": effective_domain(candidate),
        "source_type": candidate.get("source_type", ""),
        "language": candidate.get("language", ""),
        "discovery_channel": candidate.get("discovery_channel", ""),
        "crop_key": candidate.get("crop_key", ""),
        "crop_scope": candidate.get("crop_scope", ""),
        "scenario": candidate.get("scenario", ""),
        "weather_variable": candidate.get("weather_variable", ""),
        "action": candidate.get("action", ""),
        "relevance_status": candidate.get("relevance_status", ""),
        "relevance_score": candidate.get("relevance_score", ""),
        "content_fit": content_fit,
        "content_fit_reason": content_fit_reason,
        "source_category": source_category,
        "authority_level": authority_level,
        "geographic_scope": geographic_scope,
        "technical_relevance": technical_relevance,
        "vetting_status": vetting_status,
        "vetting_reason": vetting_reason,
        "manual_decision": manual_decision,
        "manual_note": manual_note,
        "final_use_status": final_use_status(manual_decision),
        "query_id": candidate.get("query_id", ""),
        "original_query_id": candidate.get("original_query_id", ""),
        "original_query_text": candidate.get("original_query_text", ""),
        "search_variant_text": candidate.get("search_variant_text", ""),
        "search_variant_type": candidate.get("search_variant_type", ""),
        "retrieved_at": candidate.get("retrieved_at", ""),
        "matched_crop_terms_json": json_field(
            candidate.get("matched_crop_terms", [])
        ),
        "matched_scenario_terms_json": json_field(
            candidate.get("matched_scenario_terms", [])
        ),
        "matched_action_terms_json": json_field(
            candidate.get("matched_action_terms", [])
        ),
        "relevance_reasons_json": json_field(
            candidate.get("relevance_reasons", [])
        ),
        "matched_weather_variable_terms_json": json_field(
            candidate.get("matched_weather_variable_terms", [])
        ),
        "crop_keys_json": json_field(
            candidate_reference_values(candidate, "crop_key")
        ),
        "scenarios_json": json_field(
            candidate_reference_values(candidate, "scenario")
        ),
        "weather_variables_json": json_field(
            candidate_reference_values(candidate, "weather_variable")
        ),
        "weather_hazards_json": json_field(
            candidate.get("weather_hazards", [])
        ),
        "actions_json": json_field(
            candidate_reference_values(candidate, "action")
        ),
        "discovery_rounds_json": json_field(
            candidate_reference_values(candidate, "discovery_round")
        ),
        "query_families_json": json_field(
            candidate_reference_values(candidate, "query_family")
        ),
        "query_references_json": json_field(
            candidate.get("query_references", [])
        ),
    }


def build_registry(candidates):
    return [
        build_registry_row(candidate)
        for candidate in candidates
    ]


def count_by(rows, field):
    return dict(
        sorted(
            Counter(
                row.get(field, "")
                for row in rows
            ).items()
        )
    )


def approved_gap_values(registry_rows, field):
    all_values = {
        row.get(field, "")
        for row in registry_rows
        if row.get(field, "")
    }
    approved_values = {
        row.get(field, "")
        for row in registry_rows
        if row.get("vetting_status") == "APPROVED"
        and row.get(field, "")
    }
    return sorted(
        all_values - approved_values
    )


def coverage_summary(registry_rows):
    approved_count = sum(
        1
        for row in registry_rows
        if row.get("vetting_status") == "APPROVED"
    )
    review_count = sum(
        1
        for row in registry_rows
        if row.get("vetting_status") == "REVIEW"
    )
    rejected_count = sum(
        1
        for row in registry_rows
        if row.get("vetting_status") == "REJECTED"
    )
    crops_with_no_approved_sources = approved_gap_values(
        registry_rows,
        "crop_key",
    )
    scenarios_with_no_approved_sources = approved_gap_values(
        registry_rows,
        "scenario",
    )

    return {
        "candidate_count": len(registry_rows),
        "approved_count": approved_count,
        "review_count": review_count,
        "rejected_count": rejected_count,
        "by_crop_key": count_by(
            registry_rows,
            "crop_key",
        ),
        "by_scenario": count_by(
            registry_rows,
            "scenario",
        ),
        "by_source_category": count_by(
            registry_rows,
            "source_category",
        ),
        "by_authority_level": count_by(
            registry_rows,
            "authority_level",
        ),
        "by_content_fit": count_by(
            registry_rows,
            "content_fit",
        ),
        "crops_with_no_approved_sources": crops_with_no_approved_sources,
        "scenarios_with_no_approved_sources": scenarios_with_no_approved_sources,
        "coverage_gap": bool(
            crops_with_no_approved_sources
            or scenarios_with_no_approved_sources
        ),
    }


def duplicate_values(values):
    counts = Counter(values)
    return sorted(
        value
        for value, count in counts.items()
        if value and count > 1
    )


def audit_registry(candidates, registry_rows):
    issues = []

    candidate_ids = [
        candidate.get("candidate_id", "")
        for candidate in candidates
    ]
    registry_ids = [
        row.get("candidate_id", "")
        for row in registry_rows
    ]

    if len(candidates) != len(registry_rows):
        issues.append({
            "type": "A4_CANDIDATE_COUNT_MISMATCH",
            "input_candidate_count": len(candidates),
            "output_registry_count": len(registry_rows),
        })

    duplicate_candidate_ids = duplicate_values(candidate_ids)
    duplicate_registry_ids = duplicate_values(registry_ids)

    for candidate_id in duplicate_candidate_ids:
        issues.append({
            "type": "A4_DUPLICATE_INPUT_CANDIDATE_ID",
            "candidate_id": candidate_id,
        })

    for candidate_id in duplicate_registry_ids:
        issues.append({
            "type": "A4_DUPLICATE_REGISTRY_CANDIDATE_ID",
            "candidate_id": candidate_id,
        })

    input_id_set = set(candidate_ids)
    output_id_set = set(registry_ids)

    for candidate_id in sorted(input_id_set - output_id_set):
        issues.append({
            "type": "A4_CANDIDATE_REMOVED",
            "candidate_id": candidate_id,
        })

    input_by_id = {
        candidate.get("candidate_id", ""): candidate
        for candidate in candidates
    }

    for row in registry_rows:
        candidate_id = row.get(
            "candidate_id",
            "",
        )
        candidate = input_by_id.get(
            candidate_id,
            {},
        )

        if not candidate_id:
            issues.append({
                "type": "A4_EMPTY_CANDIDATE_ID",
            })

        if row.get("url", "") != candidate.get("url", ""):
            issues.append({
                "type": "A4_URL_NOT_PRESERVED",
                "candidate_id": candidate_id,
            })

        if row.get("vetting_status") not in VALID_VETTING_STATUS:
            issues.append({
                "type": "A4_INVALID_VETTING_STATUS",
                "candidate_id": candidate_id,
                "vetting_status": row.get("vetting_status", ""),
            })

        if row.get("authority_level") not in VALID_AUTHORITY_LEVELS:
            issues.append({
                "type": "A4_INVALID_AUTHORITY_LEVEL",
                "candidate_id": candidate_id,
                "authority_level": row.get("authority_level", ""),
            })

        if row.get("source_category") not in VALID_SOURCE_CATEGORIES:
            issues.append({
                "type": "A4_INVALID_SOURCE_CATEGORY",
                "candidate_id": candidate_id,
                "source_category": row.get("source_category", ""),
            })

        if row.get("geographic_scope") not in VALID_GEOGRAPHIC_SCOPES:
            issues.append({
                "type": "A4_INVALID_GEOGRAPHIC_SCOPE",
                "candidate_id": candidate_id,
                "geographic_scope": row.get("geographic_scope", ""),
            })

        if row.get("technical_relevance") not in VALID_TECHNICAL_RELEVANCE:
            issues.append({
                "type": "A4_INVALID_TECHNICAL_RELEVANCE",
                "candidate_id": candidate_id,
                "technical_relevance": row.get("technical_relevance", ""),
            })

        if row.get("content_fit") not in VALID_CONTENT_FIT:
            issues.append({
                "type": "A4_INVALID_CONTENT_FIT",
                "candidate_id": candidate_id,
                "content_fit": row.get("content_fit", ""),
            })

        if (
            row.get("content_fit") == "OFF_TOPIC"
            and row.get("vetting_status") != "REJECTED"
        ):
            issues.append({
                "type": "A4_OFF_TOPIC_NOT_REJECTED",
                "candidate_id": candidate_id,
                "vetting_status": row.get("vetting_status", ""),
            })

        manual_decision = row.get(
            "manual_decision",
            "",
        )
        if manual_decision != "":
            issues.append({
                "type": "A4_MANUAL_DECISION_NOT_BLANK",
                "candidate_id": candidate_id,
                "manual_decision": manual_decision,
            })

        if manual_decision not in VALID_MANUAL_DECISIONS:
            issues.append({
                "type": "A4_INVALID_MANUAL_DECISION",
                "candidate_id": candidate_id,
                "manual_decision": manual_decision,
            })

        if row.get("manual_note", "") != "":
            issues.append({
                "type": "A4_MANUAL_NOTE_NOT_BLANK",
                "candidate_id": candidate_id,
            })

        if row.get("final_use_status") != "PENDING_MANUAL":
            issues.append({
                "type": "A4_INVALID_INITIAL_FINAL_USE_STATUS",
                "candidate_id": candidate_id,
                "final_use_status": row.get("final_use_status", ""),
            })

    return issues


def build_summary(candidates, registry_rows, audit_issues, dry_run):
    coverage = coverage_summary(
        registry_rows
    )

    if audit_issues:
        status = "A4_AUDIT_FAILED"
    elif coverage["coverage_gap"]:
        status = "A4_COVERAGE_GAPS"
    else:
        status = "A4_REGISTRY_READY"

    return {
        "generated_at": utc_now(),
        "stage": "A4",
        "dry_run": dry_run,
        "status": status,
        "input_candidate_count": len(candidates),
        "output_registry_count": len(registry_rows),
        "coverage": coverage,
        "audit": {
            "issue_count": len(audit_issues),
            "issues": audit_issues,
        },
        "outputs": {
            "source_registry_csv": str(REGISTRY_CSV),
            "source_registry_jsonl": str(REGISTRY_JSONL),
            "source_vetting_summary_json": str(SUMMARY_JSON),
        },
    }


def print_counter(title, values):
    print()
    print(title)
    for key, value in values.items():
        print(f"  {key:<28} {value}")


def print_summary(summary):
    coverage = summary["coverage"]

    print("=" * 80)
    print("AGRI RAG - A4 SOURCE VETTING REGISTRY")
    print("=" * 80)
    print(f"Status                 : {summary['status']}")
    print(f"Input candidates       : {summary['input_candidate_count']}")
    print(f"Output registry rows   : {summary['output_registry_count']}")
    print(f"Approved               : {coverage['approved_count']}")
    print(f"Review                 : {coverage['review_count']}")
    print(f"Rejected               : {coverage['rejected_count']}")
    print(f"Coverage gap           : {coverage['coverage_gap']}")
    print(f"Audit issues           : {summary['audit']['issue_count']}")

    print_counter(
        "By crop key:",
        coverage["by_crop_key"],
    )
    print_counter(
        "By scenario:",
        coverage["by_scenario"],
    )
    print_counter(
        "By source category:",
        coverage["by_source_category"],
    )
    print_counter(
        "By authority level:",
        coverage["by_authority_level"],
    )
    print_counter(
        "By content fit:",
        coverage["by_content_fit"],
    )

    print()
    print("Crops with no approved sources:")
    if coverage["crops_with_no_approved_sources"]:
        for crop_key in coverage["crops_with_no_approved_sources"]:
            print(f"  - {crop_key}")
    else:
        print("  none")

    print()
    print("Scenarios with no approved sources:")
    if coverage["scenarios_with_no_approved_sources"]:
        for scenario in coverage["scenarios_with_no_approved_sources"]:
            print(f"  - {scenario}")
    else:
        print("  none")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Stage A4 source vetting registry, A4.1 authority enrichment, and A4.2 source selection."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build and summarize the registry without writing outputs.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=CANDIDATES_JSONL,
        help="A3 candidate document registry JSONL.",
    )
    parser.add_argument(
        "--enrich-authority",
        action="store_true",
        help="Verify publisher/source authority for DIRECT and SUPPORTING registry rows.",
    )
    parser.add_argument(
        "--select-sources",
        action="store_true",
        help="Run deterministic A4.2 final source usage selection without network calls.",
    )
    parser.add_argument(
        "--recompute-content-fit",
        action="store_true",
        help="Recompute A4 content_fit/content_fit_reason from existing registry metadata and provenance without network calls.",
    )
    parser.add_argument(
        "--sync-candidates",
        action="store_true",
        help="Incrementally add new A3 candidates into A4 and merge new provenance without network calls.",
    )
    parser.add_argument(
        "--registry",
        type=Path,
        default=SOURCE_REGISTRY_JSONL,
        help="A4 source registry JSONL to enrich in place.",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=SOURCE_REGISTRY_CSV,
        help="A4 source registry CSV mirror to write.",
    )
    parser.add_argument(
        "--summary",
        type=Path,
        default=SOURCE_VETTING_SUMMARY_JSON,
        help="A4/A4.1 source-vetting summary JSON to write.",
    )
    parser.add_argument(
        "--selection-summary",
        type=Path,
        default=SOURCE_SELECTION_SUMMARY_JSON,
        help="A4.2 source-selection summary JSON to write.",
    )
    parser.add_argument(
        "--manual-review-queue",
        type=Path,
        default=MANUAL_REVIEW_QUEUE_CSV,
        help="A4.2 manual-review queue CSV to write.",
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=AUTHORITY_ENRICHMENT_PROGRESS_JSON,
        help="A4.1 authority enrichment checkpoint JSON.",
    )
    parser.add_argument(
        "--reset-authority-checkpoint",
        action="store_true",
        help="Ignore the A4.1 checkpoint and verify useful rows again without deleting registry data.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum unfinished useful rows to enrich in this run.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Enrich all unfinished useful rows.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="Metadata verification timeout in seconds per URL.",
    )
    return parser.parse_args()


def run_normal_a4(args):
    configure_stdout()

    candidates = load_jsonl(
        args.input
    )
    registry_rows = build_registry(
        candidates
    )
    audit_issues = audit_registry(
        candidates,
        registry_rows,
    )
    summary = build_summary(
        candidates,
        registry_rows,
        audit_issues,
        args.dry_run,
    )

    print_summary(
        summary
    )

    if args.dry_run:
        print()
        print("Dry run: no registry files written.")
        return

    write_csv(
        REGISTRY_CSV,
        registry_rows,
    )
    write_jsonl(
        REGISTRY_JSONL,
        registry_rows,
    )
    write_json(
        SUMMARY_JSON,
        summary,
    )

    print()
    print(f"Registry CSV           : {REGISTRY_CSV}")
    print(f"Registry JSONL         : {REGISTRY_JSONL}")
    print(f"Summary JSON           : {SUMMARY_JSON}")


# A4 content-fit V2: a crop name alone is not enough. The source metadata must
# also show cultivation context and query-relevant scenario/action/effect value.
_CONTENT_FIT_CROP_ALIASES = {
    "cai_xanh": ("cải xanh", "cai xanh", "mustard greens", "mustard green", "brassica juncea"),
    "ngo": ("ngò rí", "ngo ri", "rau mùi", "rau mui", "coriander", "cilantro", "coriandrum sativum"),
    "cai_cuc": ("cải cúc", "cai cuc", "tần ô", "tan o", "crown daisy", "glebionis coronaria"),
    "rau_muong": ("rau muống", "rau muong", "water spinach", "morning glory", "ipomoea aquatica"),
    "xa_lach": ("xà lách", "xa lach", "lettuce", "lactuca sativa"),
    "leafy_vegetable": ("rau ăn lá", "rau an la", "leafy vegetable", "leafy vegetables", "leafy greens", "leaf vegetable", "leaf vegetables"),
    "herb_vegetable": ("rau gia vị", "rau gia vi", "cây gia vị", "cay gia vi", "culinary herb", "culinary herbs", "herb vegetable", "herb vegetables"),
    "short_cycle_vegetable": ("rau ngắn ngày", "rau ngan ngay", "rau màu ngắn ngày", "rau mau ngan ngay", "short duration vegetable", "short duration vegetables", "short cycle vegetable", "short cycle vegetables"),
    "general_vegetable": ("rau", "cây rau", "cay rau", "rau màu", "rau mau", "hoa màu", "hoa mau", "vegetable", "vegetables", "vegetable crop", "vegetable crops", "crop", "crops"),
}
_CONTENT_FIT_GROUP_ALIASES = (
    "rau",
    "cây rau",
    "cay rau",
    "rau màu",
    "rau mau",
    "hoa màu",
    "hoa mau",
    "rau ăn lá",
    "rau an la",
    "rau gia vị",
    "rau gia vi",
    "rau ngắn ngày",
    "rau ngan ngay",
    "leafy vegetable",
    "leafy vegetables",
    "leafy greens",
    "vegetable crop",
    "vegetable crops",
    "vegetables",
    "culinary herbs",
    "short cycle vegetables",
)
_CONTENT_FIT_AGRI_TERMS = (
    "nông nghiệp", "nong nghiep", "khuyến nông", "khuyen nong", "canh tác", "canh tac",
    "kỹ thuật trồng", "ky thuat trong", "cách trồng", "cach trong", "trồng rau", "trong rau",
    "cây trồng", "cay trong", "gieo trồng", "gieo trong", "chăm sóc", "cham soc",
    "đất trồng", "dat trong", "ruộng", "ruong", "vườn", "vuon", "mùa vụ", "mua vu",
    "bón phân", "bon phan", "tưới", "tuoi", "thoát nước", "thoat nuoc", "sâu bệnh", "sau benh",
    "phòng trừ", "phong tru", "agriculture", "agricultural", "cultivation", "crop", "crops",
    "horticulture", "growing", "field trial", "yield", "irrigation", "drainage", "soil moisture",
    "plant disease", "plant growth", "fertilizer", "pest", "pathogen", "waterlogging",
    "rau màu", "rau mau", "hoa màu", "hoa mau", "cây rau", "cay rau", "cây trồng",
    "cay trong", "lúa", "lua", "ruộng lúa", "ruong lua", "chết khô", "chet kho",
    "thiệt hại", "thiet hai", "phát triển", "phat trien", "sinh trưởng", "sinh truong",
    "disease", "resistance", "postharvest recovery", "plant development",
)
_CONTENT_FIT_GUIDANCE_TERMS = (
    "hướng dẫn trồng", "huong dan trong", "kỹ thuật trồng", "ky thuat trong", "cách trồng",
    "cach trong", "kỹ thuật chăm sóc", "ky thuat cham soc", "chăm sóc", "cham soc",
    "phòng trừ", "phong tru", "biện pháp", "bien phap", "canh tác", "canh tac",
    "growing guide", "cultivation guide", "management", "control measure", "extension",
)
_CONTENT_FIT_SCENARIO_TERMS = {
    "heavy_rain": ("mưa lớn", "mua lon", "mưa nhiều", "mua nhieu", "heavy rain", "rainfall", "flooding", "ngập", "ngap", "úng", "ung", "waterlogging"),
    "prolonged_rain": ("mưa kéo dài", "mua keo dai", "mưa dầm", "mua dam", "prolonged rain", "rainfall", "ngập úng", "ngap ung", "ẩm ướt", "am uot", "waterlogging"),
    "post_rain": ("sau mưa", "sau mua", "post-rain", "after rain", "rainfall", "wetness", "ẩm ướt", "am uot", "waterlogging", "moisture"),
    "hot_weather": ("nắng nóng", "nang nong", "thời tiết nóng", "thoi tiet nong", "heat", "high temperature", "heat stress", "hot weather"),
    "high_humidity": ("ẩm cao", "am cao", "độ ẩm cao", "do am cao", "humidity", "moisture", "leaf wetness", "disease"),
    "drought": ("hạn", "han", "khô hạn", "kho han", "thiếu nước", "thieu nuoc", "nắng nóng", "nang nong", "drought", "dry spell", "water deficit"),
    "cold_weather": ("rét", "ret", "lạnh", "lanh", "cold", "low temperature", "chilling"),
    "storm_typhoon": ("bão", "bao", "áp thấp nhiệt đới", "ap thap nhiet doi", "gió bão", "gio bao", "mưa bão", "mua bao", "trước bão", "truoc bao", "sau bão", "sau bao", "storm", "typhoon", "tropical depression"),
    "heatwave": ("nắng nóng kéo dài", "nang nong keo dai", "nắng nóng cực đoan", "nang nong cuc doan", "đợt nóng", "dot nong", "stress nhiệt", "stress nhiet", "heatwave", "extreme heat", "heat stress"),
    "waterlogging": ("ngập úng", "ngap ung", "úng nước", "ung nuoc", "waterlogging", "flooding", "inundation"),
    "wet_soil": ("đất ướt", "dat uot", "ẩm đất", "am dat", "độ ẩm đất", "do am dat", "wet soil", "soil moisture"),
    "dry_spell": ("khô hạn", "kho han", "thiếu nước", "thieu nuoc", "dry spell", "water deficit"),
    "strong_sun": ("nắng gắt", "nang gat", "ánh nắng", "anh nang", "strong sun", "sunlight", "light intensity"),
    "hot_dry_wind": ("gió nóng", "gio nong", "gió khô", "gio kho", "hot dry wind"),
    "strong_wind": ("gió mạnh", "gio manh", "wind damage", "strong wind"),
    "rainy_season": ("mùa mưa", "mua mua", "rainy season"),
    "leaf_wetness": ("ướt lá", "uot la", "ẩm lá", "am la", "leaf wetness"),
    "weather_change": ("thay đổi thời tiết", "thay doi thoi tiet", "biến đổi khí hậu", "bien doi khi hau", "weather change", "climate change"),
}
_CONTENT_FIT_WEATHER_VARIABLE_TERMS = {
    "air_temperature": ("nhiệt độ", "nhiet do", "nhiệt độ không khí", "nhiet do khong khi", "temperature", "air temperature", "thermal", "heat stress"),
    "rainfall": ("lượng mưa", "luong mua", "mưa", "mua", "rainfall", "precipitation"),
    "relative_humidity": ("độ ẩm không khí", "do am khong khi", "độ ẩm tương đối", "do am tuong doi", "humidity", "relative humidity"),
    "wind_speed": ("tốc độ gió", "toc do gio", "gió mạnh", "gio manh", "wind speed", "wind damage"),
    "wind_gust": ("gió giật", "gio giat", "gust", "wind gust"),
    "solar_radiation_or_sunlight": ("ánh sáng", "anh sang", "ánh nắng", "anh nang", "bức xạ mặt trời", "buc xa mat troi", "sunlight", "solar radiation", "light intensity", "irradiance"),
    "soil_moisture": ("độ ẩm đất", "do am dat", "ẩm đất", "am dat", "soil moisture", "soil water content"),
    "evapotranspiration_et0": ("et0", "bốc thoát hơi", "boc thoat hoi", "evapotranspiration", "reference evapotranspiration", "crop evapotranspiration", "water requirement"),
}
_CONTENT_FIT_VARIABLE_RELATIONSHIP_TERMS = (
    "ngưỡng", "nguong", "thích hợp", "thich hop", "phù hợp", "phu hop", "nhu cầu",
    "nhu cau", "ảnh hưởng", "anh huong", "gây stress", "gay stress", "gây hại",
    "gay hai", "threshold", "suitable", "optimum", "optimal", "requirement",
    "response", "relationship", "stress", "damage", "water need",
)
_CONTENT_FIT_ACTION_TERMS = (
    "tưới", "tuoi", "thoát nước", "thoat nuoc", "ảnh hưởng", "anh huong", "tác động", "tac dong",
    "vàng lá", "vang la", "thối rễ", "thoi re", "héo", "heo", "bệnh", "benh", "nấm", "nam",
    "sâu", "sau", "phòng trừ", "phong tru", "irrigation", "watering", "drainage", "care",
    "management", "effect", "impact", "stress", "yellowing", "root rot", "wilting", "disease",
    "pathogen", "pest", "khôi phục", "khoi phuc", "phục hồi", "phuc hoi",
    "chết khô", "chet kho", "thiệt hại", "thiet hai", "cháy lá", "chay la",
    "chết", "chet", "nguy cơ", "nguy co",
    "che nắng", "che nang", "lưới che", "luoi che", "giữ ẩm", "giu am",
    "che phủ", "che phu", "thu hoạch trước bão", "thu hoach truoc bao",
)
_CONTENT_FIT_NEGATIVE_RULES = (
    ("health/medicine", ("sức khỏe", "suc khoe", "bài thuốc", "bai thuoc", "chữa bệnh", "chua benh", "dược liệu", "duoc lieu", "y học", "y hoc", "giảm cân", "giam can", "tác dụng của", "tac dung cua", "lợi ích của", "loi ich cua")),
    ("recipe/food/nutrition", ("món ăn", "mon an", "công thức", "cong thuc", "nấu", "nau", "xào", "xao", "luộc", "luoc", "ăn rau", "an rau", "giá trị dinh dưỡng", "gia tri dinh duong", "calories", "nutrition facts", "recipe")),
    ("food price/news", ("giá rau", "gia rau", "giá thực phẩm", "gia thuc pham", "giá hôm nay", "gia hom nay", "food price", "market price")),
    ("chemical/food safety", ("an toàn thực phẩm", "an toan thuc pham", "dư lượng", "du luong", "ngộ độc", "ngo doc", "hóa chất", "hoa chat", "food safety", "chemical residue")),
    ("lottery/entertainment", ("xổ số", "xo so", "lô đề", "lo de", "mơ thấy", "mo thay", "giải mã giấc mơ", "giai ma giac mo", "lottery", "dream meaning")),
)
_CONTENT_FIT_SOCIAL_TERMS = ("youtube.com", "youtu.be", "pinterest.", "facebook.com", "tiktok.com", "instagram.com", "shorts")
_CONTENT_FIT_PRODUCT_TERMS = (
    "mua hạt giống", "mua hat giong", "bán hạt giống", "ban hat giong",
    "giá bán", "gia ban", "hạt giống", "hat giong", "seed packet", "seeds for sale",
    "shop", "cart", "đặt hàng", "dat hang",
)
_CONTENT_FIT_GENERIC_TERMS = ("các loại rau", "cac loai rau", "rau trồng tại nhà", "rau trong tai nha", "rau phổ biến", "rau pho bien", "danh sách", "danh sach", "tổng hợp", "tong hop", "home vegetable", "vegetables to grow", "list of vegetables")


def _content_fit_text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return " ".join(_content_fit_text(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_content_fit_text(item) for item in value.values())
    return str(value)


def _content_fit_parse_json(value):
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text or text[0] not in "[{":
        return value
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return value


def _content_fit_references(candidate):
    references = []
    for field in ("query_references", "query_references_json"):
        value = _content_fit_parse_json(candidate.get(field))
        if isinstance(value, list):
            references.extend(item for item in value if isinstance(item, dict))
    return references


def _content_fit_terms(value):
    value = _content_fit_parse_json(value)
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        terms = []
        for item in value:
            terms.extend(_content_fit_terms(item))
        return terms
    if isinstance(value, dict):
        terms = []
        for item in value.values():
            terms.extend(_content_fit_terms(item))
        return terms
    text = str(value).strip()
    return [text.lower()] if text else []


def _content_fit_terms_from_row(candidate, field_name):
    terms = []
    terms.extend(_content_fit_terms(candidate.get(field_name)))
    if not field_name.endswith("_json"):
        terms.extend(_content_fit_terms(candidate.get(f"{field_name}_json")))
    for reference in _content_fit_references(candidate):
        terms.extend(_content_fit_terms(reference.get(field_name)))
    return sorted(set(term for term in terms if term))


def _content_fit_fields(candidate, keys):
    parts = []
    for key in keys:
        parts.append(_content_fit_text(_content_fit_parse_json(candidate.get(key))))
    for field_name in (
        "matched_crop_terms",
        "matched_scenario_terms",
        "matched_weather_variable_terms",
        "matched_action_terms",
    ):
        parts.extend(_content_fit_terms_from_row(candidate, field_name))
    return " ".join(parts).lower()


def _content_fit_has_any(text, terms):
    return any(term in text for term in terms)


def _content_fit_crop_aliases(candidate):
    crop_scope = str(candidate.get("crop_scope") or "").strip()
    crop_keys = _content_fit_terms_from_row(candidate, "crop_key")
    crop_key = str(candidate.get("crop_key") or "").strip()
    if crop_key:
        crop_keys.append(crop_key.lower())

    aliases = []
    for key in sorted(set(crop_keys)):
        aliases.extend(_CONTENT_FIT_CROP_ALIASES.get(key, ()))

    if crop_scope == "crop_group" or not aliases:
        aliases.extend(_CONTENT_FIT_GROUP_ALIASES)
    return tuple(sorted(set(alias.lower() for alias in aliases if alias)))


def _content_fit_valid_matches(candidate, field_name, allowed_terms, metadata_text):
    allowed = tuple(term.lower() for term in allowed_terms)
    return [
        term
        for term in _content_fit_terms_from_row(candidate, field_name)
        if term in allowed and term in metadata_text
    ]


def _content_fit_scenario_terms(candidate):
    scenarios = _content_fit_terms_from_row(candidate, "scenario")
    if not scenarios:
        scenarios = _content_fit_terms(candidate.get("weather_hazards_json"))
    scenario = str(candidate.get("scenario") or "").strip()
    if scenario:
        scenarios.append(scenario.lower())
    terms = list(_CONTENT_FIT_SCENARIO_TERMS.get(scenario, ()))
    for scenario_value in scenarios:
        terms.extend(_CONTENT_FIT_SCENARIO_TERMS.get(scenario_value, ()))
        terms.append(scenario_value.replace("_", " "))
    return tuple(term.lower() for term in terms)


def _content_fit_weather_variable_terms(candidate):
    variables = _content_fit_terms_from_row(candidate, "weather_variable")
    if not variables:
        variables = _content_fit_terms(candidate.get("weather_variables_json"))
    terms = []
    for variable in variables:
        terms.extend(_CONTENT_FIT_WEATHER_VARIABLE_TERMS.get(variable, ()))
        terms.append(variable.replace("_", " "))
    return tuple(term.lower() for term in terms)


def _content_fit_action_terms(candidate):
    actions = _content_fit_terms_from_row(candidate, "action")
    action = str(candidate.get("action") or "").strip()
    if action:
        actions.append(action.lower())
    terms = list(_CONTENT_FIT_ACTION_TERMS)
    for action_value in actions:
        terms.append(action_value.replace("_", " "))
    return tuple(term.lower() for term in terms)


def _content_fit_negative_label(text):
    for label, terms in _CONTENT_FIT_NEGATIVE_RULES:
        if _content_fit_has_any(text, terms):
            return label
    return ""


def classify_content_fit(candidate, *args, **kwargs):
    title_text = _content_fit_fields(candidate, ("title",))
    metadata_text = _content_fit_fields(candidate, ("title", "snippet", "abstract", "subject", "subjects"))
    negative_text = _content_fit_fields(candidate, ("title", "snippet", "abstract", "subject", "subjects", "url", "canonical_url", "source_domain"))
    crop_scope = str(candidate.get("crop_scope") or "").strip()

    crop_aliases = _content_fit_crop_aliases(candidate)
    valid_crop_matches = _content_fit_valid_matches(candidate, "matched_crop_terms", crop_aliases, metadata_text)
    crop_in_title = _content_fit_has_any(title_text, crop_aliases)
    has_crop_evidence = bool(valid_crop_matches or _content_fit_has_any(metadata_text, crop_aliases))

    has_agri_context = _content_fit_has_any(metadata_text, _CONTENT_FIT_AGRI_TERMS)
    has_guidance = _content_fit_has_any(metadata_text, _CONTENT_FIT_GUIDANCE_TERMS)

    scenario_terms = _content_fit_scenario_terms(candidate)
    weather_variable_terms = _content_fit_weather_variable_terms(candidate)
    action_terms = _content_fit_action_terms(candidate)
    scenario_matches = _content_fit_valid_matches(candidate, "matched_scenario_terms", scenario_terms, metadata_text)
    weather_variable_matches = _content_fit_valid_matches(candidate, "matched_weather_variable_terms", weather_variable_terms, metadata_text)
    action_matches = _content_fit_valid_matches(candidate, "matched_action_terms", action_terms, metadata_text)
    has_scenario = bool(scenario_matches or _content_fit_has_any(metadata_text, scenario_terms))
    has_weather_variable = bool(weather_variable_matches or _content_fit_has_any(metadata_text, weather_variable_terms))
    has_variable_relationship = bool(
        has_weather_variable
        and _content_fit_has_any(
            metadata_text,
            _CONTENT_FIT_VARIABLE_RELATIONSHIP_TERMS,
        )
    )
    has_action_or_effect = bool(action_matches or _content_fit_has_any(metadata_text, action_terms))
    has_query_value = has_scenario or has_variable_relationship or has_action_or_effect

    negative_label = _content_fit_negative_label(negative_text)
    if negative_label:
        return "OFF_TOPIC", f"primary topic appears to be {negative_label}, not cultivation guidance"

    if _content_fit_has_any(negative_text, _CONTENT_FIT_PRODUCT_TERMS) and not (has_query_value and has_guidance):
        return "OFF_TOPIC", "product or seed-sales page without query-relevant cultivation guidance"

    if _content_fit_has_any(negative_text, _CONTENT_FIT_SOCIAL_TERMS) and not (has_agri_context and has_query_value):
        return "OFF_TOPIC", "social or entertainment result without agricultural scenario relevance"

    if "rhode island" in negative_text and not has_query_value:
        return "OFF_TOPIC", "unrelated gardening geography/topic without query-relevant evidence"

    if not has_crop_evidence:
        return "OFF_TOPIC", "no valid crop or crop-group evidence in source metadata"

    if not has_agri_context:
        return "OFF_TOPIC", "crop mention lacks agricultural or cultivation context"

    if _content_fit_has_any(metadata_text, _CONTENT_FIT_GENERIC_TERMS) and not (crop_in_title and has_query_value):
        return "OFF_TOPIC", "generic article appears to merely mention the crop"

    if crop_scope == "crop_group" and has_query_value:
        return "SUPPORTING", "broader crop-group agronomic/weather guidance supports the target decision"

    if (has_scenario or has_weather_variable) and has_action_or_effect:
        return "DIRECT", "crop, cultivation context, and scenario/action/effect evidence are present"

    if has_query_value:
        return "SUPPORTING", "crop and cultivation context are present with weaker query-relevant evidence"

    return "OFF_TOPIC", "crop and cultivation context are present, but query scenario/action evidence is missing"


import json
import sys
from pathlib import Path

try:
    PROJECT_ROOT
except NameError:
    PROJECT_ROOT = Path(__file__).resolve().parents[2]

AUTHORITY_VETTING_DIR = PROJECT_ROOT / "data" / "agri_rag" / "vetting"

try:
    SOURCE_REGISTRY_JSONL
except NameError:
    SOURCE_REGISTRY_JSONL = AUTHORITY_VETTING_DIR / "source_registry.jsonl"

try:
    SOURCE_REGISTRY_CSV
except NameError:
    SOURCE_REGISTRY_CSV = AUTHORITY_VETTING_DIR / "source_registry.csv"

try:
    SOURCE_VETTING_SUMMARY_JSON
except NameError:
    SOURCE_VETTING_SUMMARY_JSON = AUTHORITY_VETTING_DIR / "source_vetting_summary.json"

try:
    SOURCE_SELECTION_SUMMARY_JSON
except NameError:
    SOURCE_SELECTION_SUMMARY_JSON = AUTHORITY_VETTING_DIR / "source_selection_summary.json"

try:
    MANUAL_REVIEW_QUEUE_CSV
except NameError:
    MANUAL_REVIEW_QUEUE_CSV = AUTHORITY_VETTING_DIR / "manual_review_queue.csv"

AUTHORITY_ENRICHMENT_PROGRESS_JSON = (
    PROJECT_ROOT
    / "data"
    / "agri_rag"
    / "vetting"
    / "source_authority_enrichment_progress.json"
)

AUTHORITY_ENRICHMENT_CATEGORIES = {
    "government",
    "agricultural_extension",
    "university",
    "research_institute",
    "international_organization",
    "scholarly",
    "news_media",
    "commercial_agriculture",
    "blog_forum",
    "social_media",
    "unknown",
}

AUTHORITY_ENRICHMENT_REQUIRED_VARIABLES = [
    "air_temperature",
    "rainfall",
    "relative_humidity",
    "wind_speed",
    "wind_gust",
    "solar_radiation_or_sunlight",
    "soil_moisture",
    "evapotranspiration_et0",
]

AUTHORITY_METADATA_MAX_BYTES = 262144
AUTHORITY_ENRICHMENT_RULE_VERSION = "A4_1_AUTHORITY_V2"

VALID_PUBLISHER_DOMAIN_RELEVANCE = {
    "AGRICULTURAL",
    "GENERAL",
    "NON_AGRICULTURAL",
    "UNKNOWN",
}

AUTHORITY_HIGH_ELIGIBLE_CATEGORIES = {
    "government",
    "university",
    "research_institute",
    "international_organization",
    "scholarly",
}

AUTHORITY_MEDIUM_CAP_CATEGORIES = {
    "agricultural_extension",
    "news_media",
    "commercial_agriculture",
}

AUTHORITY_LOW_CAP_CATEGORIES = {
    "blog_forum",
    "social_media",
}

AUTHORITY_NON_AGRICULTURAL_MARKERS = [
    "nhà xinh",
    "nha xinh",
    "nội thất",
    "noi that",
    "furniture",
    "interior",
    "home decor",
    "sofa",
    "architecture",
    "real estate",
    "bất động sản",
    "bat dong san",
    "health",
    "medicine",
    "recipe",
    "nutrition",
    "food price",
    "lottery",
    "entertainment",
]

AUTHORITY_AGRICULTURAL_DOMAIN_MARKERS = [
    "nông nghiệp",
    "nong nghiep",
    "khuyến nông",
    "khuyen nong",
    "trồng trọt",
    "trong trot",
    "bảo vệ thực vật",
    "bao ve thuc vat",
    "plant protection",
    "agricultural extension",
    "crop science",
    "crop protection",
    "horticulture",
    "agronomy",
    "vegetable research",
    "seed",
    "fertilizer",
    "irrigation",
]

AUTHORITY_AGRI_TECHNICAL_MARKERS = [
    "technical bulletin",
    "extension bulletin",
    "crop guide",
    "cultivation guide",
    "plant protection",
    "crop management",
    "agricultural technology",
    "kỹ thuật",
    "ky thuat",
    "quy trình",
    "quy trinh",
    "hướng dẫn kỹ thuật",
    "huong dan ky thuat",
]

AUTHORITY_NEWS_MARKERS = [
    "news",
    "newspaper",
    "magazine",
    "press",
    "tin tức",
    "tin tuc",
    "báo",
    "bao",
]

AUTHORITY_STUDY_SHARING_MARKERS = [
    "studocu",
    "course hero",
    "coursehero",
    "scribd",
    "docsity",
    "study material",
    "study-material",
    "student document",
    "student documents",
    "lecture notes",
    "assignment",
    "exam prep",
    "tài liệu sinh viên",
    "tai lieu sinh vien",
]

AUTHORITY_NEWS_PUBLISHER_MARKERS = [
    "newspaper",
    "magazine",
    "press",
    "báo ",
    "bao ",
    "tuổi trẻ",
    "tuoi tre",
    "vnexpress",
    "thanh niên",
    "thanh nien",
    "dân trí",
    "dan tri",
    "vietnamnet",
    "lao động",
    "lao dong",
]

AUTHORITY_GOVERNMENT_AGENCY_MARKERS = [
    "bộ nông nghiệp",
    "bo nong nghiep",
    "ministry of agriculture",
    "mard",
    "cục trồng trọt",
    "cuc trong trot",
    "chi cục trồng trọt",
    "chi cuc trong trot",
    "chi cục bảo vệ thực vật",
    "chi cuc bao ve thuc vat",
    "sở nông nghiệp",
    "so nong nghiep",
    "department of agriculture",
    "plant protection department",
]

AUTHORITY_UNIVERSITY_INSTITUTION_MARKERS = [
    "trường đại học",
    "truong dai hoc",
    "đại học",
    "dai hoc",
    "university of",
    "college of agriculture",
    "academy of agriculture",
    "học viện nông nghiệp",
    "hoc vien nong nghiep",
]

AUTHORITY_RESEARCH_INSTITUTION_MARKERS = [
    "viện nghiên cứu",
    "vien nghien cuu",
    "research institute",
    "institute of agricultural",
    "research center",
    "trung tâm nghiên cứu",
    "trung tam nghien cuu",
]


def authority_now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def authority_read_jsonl(path):
    rows = []
    if not path.exists():
        raise FileNotFoundError(f"Missing source registry: {path}")
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSONL at {path}:{line_number}: {error}") from error
    return rows


def authority_write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def authority_write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2, sort_keys=True)


def authority_read_json(path):
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def authority_csv_fieldnames(rows):
    preferred = [
        "candidate_id",
        "title",
        "url",
        "canonical_url",
        "source_domain",
        "source_type",
        "language",
        "discovery_channel",
        "crop_key",
        "crop_scope",
        "scenario",
        "weather_variable",
        "action",
        "relevance_status",
        "relevance_score",
        "content_fit",
        "content_fit_reason",
        "publisher_name",
        "publisher_type",
        "publisher_verified",
        "publisher_evidence",
        "publisher_domain_relevance",
        "source_category",
        "authority_level",
        "authority_evidence",
        "geographic_scope",
        "technical_relevance",
        "vetting_status",
        "vetting_reason",
        "source_tier",
        "usage_reason",
        "source_weight",
        "verification_status",
        "verification_notes",
        "manual_decision",
        "manual_note",
        "final_use_status",
        "query_id",
        "original_query_id",
        "original_query_text",
        "search_variant_text",
        "search_variant_type",
        "retrieved_at",
        "matched_crop_terms_json",
        "matched_scenario_terms_json",
        "matched_weather_variable_terms_json",
        "matched_action_terms_json",
        "relevance_reasons_json",
        "crop_keys_json",
        "scenarios_json",
        "weather_variables_json",
        "weather_hazards_json",
        "actions_json",
        "discovery_rounds_json",
        "query_families_json",
        "query_references_json",
    ]
    seen = set(preferred)
    fieldnames = list(preferred)
    for row in rows:
        for key in row:
            if key not in seen:
                seen.add(key)
                fieldnames.append(key)
    return fieldnames


def authority_csv_value(value):
    if isinstance(value, (dict, list, tuple, set)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return ""
    return value


def authority_write_csv(path, rows):
    import csv

    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = authority_csv_fieldnames(rows)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: authority_csv_value(row.get(key, "")) for key in fieldnames})


def authority_flatten(value):
    if value is None:
        return ""
    if isinstance(value, dict):
        return " ".join(authority_flatten(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return " ".join(authority_flatten(item) for item in value)
    return str(value)


def authority_row_text(row, fields):
    return " ".join(authority_flatten(row.get(field)) for field in fields).casefold()


def authority_domain(row):
    domain = row.get("source_domain") or ""
    if domain:
        return str(domain).casefold()
    url = row.get("canonical_url") or row.get("url") or ""
    try:
        from urllib.parse import urlsplit

        return urlsplit(url).netloc.casefold()
    except Exception:
        return ""


def authority_candidate_key(row):
    return (
        row.get("candidate_id")
        or row.get("canonical_url")
        or row.get("url")
        or ""
    )


def authority_is_potentially_useful(row):
    return row.get("content_fit") in {"DIRECT", "SUPPORTING"}


def authority_preserve_manual_fields(row):
    row["manual_decision"] = row.get("manual_decision", "")
    row["manual_note"] = row.get("manual_note", "")
    return row


def authority_request_metadata(url, timeout):
    import re
    from html import unescape
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    if not url:
        return {
            "status": "SKIPPED",
            "notes": "missing URL",
            "metadata": {},
        }

    if str(url).casefold().split("?", 1)[0].endswith(".pdf"):
        return {
            "status": "METADATA_ONLY",
            "notes": "PDF URL skipped; authority inferred only from existing metadata",
            "metadata": {},
        }

    request = Request(
        url,
        headers={
            "User-Agent": "KhoaLuan-A4.1-SourceAuthorityMetadata/1.0",
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.8,*/*;q=0.2",
            "Range": f"bytes=0-{AUTHORITY_METADATA_MAX_BYTES - 1}",
        },
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            raw = response.read(AUTHORITY_METADATA_MAX_BYTES)
    except HTTPError as error:
        return {
            "status": "ERROR",
            "notes": f"HTTP {error.code} while verifying URL metadata",
            "metadata": {},
        }
    except URLError as error:
        return {
            "status": "ERROR",
            "notes": f"Network error while verifying URL metadata: {error.reason}",
            "metadata": {},
        }
    except Exception as error:
        return {
            "status": "ERROR",
            "notes": f"Provider error while verifying URL metadata: {error}",
            "metadata": {},
        }

    charset_match = re.search(r"charset=([^;]+)", content_type, flags=re.I)
    charset = charset_match.group(1).strip() if charset_match else "utf-8"
    try:
        html = raw.decode(charset, errors="replace")
    except LookupError:
        html = raw.decode("utf-8", errors="replace")

    metadata = authority_extract_html_metadata(html)
    metadata["content_type"] = content_type
    metadata["bytes_read"] = len(raw)

    return {
        "status": "VERIFIED_METADATA",
        "notes": "Fetched limited page metadata only; no document corpus was downloaded",
        "metadata": metadata,
    }


def authority_clean_html_text(text):
    import re
    from html import unescape

    text = re.sub(r"<[^>]+>", " ", text or "")
    text = unescape(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def authority_meta_attributes(tag):
    import re
    from html import unescape

    attributes = {}
    for key, quote, value in re.findall(r'([a-zA-Z_:.-]+)\s*=\s*(["\'])(.*?)\2', tag, flags=re.S):
        attributes[key.casefold()] = unescape(value).strip()
    return attributes


def authority_jsonld_names(value):
    names = []
    if isinstance(value, dict):
        name = value.get("name")
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
        for key in ("publisher", "provider", "author", "sourceOrganization", "isPartOf"):
            names.extend(authority_jsonld_names(value.get(key)))
        for item in value.values():
            if isinstance(item, (dict, list)):
                names.extend(authority_jsonld_names(item))
    elif isinstance(value, list):
        for item in value:
            names.extend(authority_jsonld_names(item))
    return names


def authority_extract_jsonld_publishers(html):
    import re

    publishers = []
    for raw_script in re.findall(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html or "",
        flags=re.I | re.S,
    ):
        raw_script = authority_clean_html_text(raw_script)
        try:
            payload = json.loads(raw_script)
        except json.JSONDecodeError:
            continue
        for name in authority_jsonld_names(payload):
            if name and name not in publishers:
                publishers.append(name)
    return publishers


def authority_extract_html_metadata(html):
    import re

    metadata = {}
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html or "", flags=re.I | re.S)
    if title_match:
        metadata["html_title"] = authority_clean_html_text(title_match.group(1))

    meta_values = {}
    for tag in re.findall(r"<meta\b[^>]*>", html or "", flags=re.I | re.S):
        attributes = authority_meta_attributes(tag)
        key = (
            attributes.get("name")
            or attributes.get("property")
            or attributes.get("itemprop")
            or ""
        ).casefold()
        content = attributes.get("content", "")
        if key and content:
            meta_values[key] = content

    metadata["meta"] = meta_values
    metadata["jsonld_publishers"] = authority_extract_jsonld_publishers(html)
    return metadata


def authority_metadata_text(row, metadata):
    meta = metadata.get("meta", {}) if isinstance(metadata, dict) else {}
    parts = [
        row.get("title"),
        row.get("url"),
        row.get("canonical_url"),
        row.get("source_domain"),
        row.get("source_type"),
        row.get("doi"),
        row.get("abstract"),
        row.get("subjects"),
        metadata.get("html_title", "") if isinstance(metadata, dict) else "",
        " ".join(str(value) for value in meta.values()),
        " ".join(metadata.get("jsonld_publishers", [])) if isinstance(metadata, dict) else "",
    ]
    return authority_flatten(parts).casefold()


def authority_publisher_identity_text(row, metadata, publisher_name=""):
    meta = metadata.get("meta", {}) if isinstance(metadata, dict) else {}
    parts = [
        authority_domain(row),
        publisher_name,
        meta.get("publisher"),
        meta.get("article:publisher"),
        meta.get("og:site_name"),
        meta.get("application-name"),
        " ".join(metadata.get("jsonld_publishers", [])) if isinstance(metadata, dict) else "",
    ]
    return authority_flatten(parts).casefold()


def authority_publisher_name(row, metadata):
    meta = metadata.get("meta", {}) if isinstance(metadata, dict) else {}
    candidates = [
        meta.get("publisher"),
        meta.get("article:publisher"),
        meta.get("og:site_name"),
        meta.get("application-name"),
        meta.get("author"),
    ]
    candidates.extend(metadata.get("jsonld_publishers", []) if isinstance(metadata, dict) else [])

    for candidate in candidates:
        if candidate and str(candidate).strip():
            return str(candidate).strip(), "page metadata"

    if row.get("doi") or str(row.get("source_type", "")).casefold() in {
        "journal-article",
        "proceedings-article",
        "book-chapter",
        "scholarly_record",
    }:
        return "Scholarly publisher from DOI/Crossref metadata", "scholarly metadata"

    return authority_domain(row), "domain only"


def authority_contains_any(text, terms):
    return any(term in text for term in terms)


def authority_classify_publisher_legacy(row, metadata, publisher_name, evidence_source):
    text = authority_metadata_text(row, metadata)
    domain = authority_domain(row)
    source_type = str(row.get("source_type", "")).casefold()
    discovery_channel = str(row.get("discovery_channel", "")).casefold()
    has_page_metadata = evidence_source != "domain only"

    if authority_contains_any(domain, ["youtube.com", "youtu.be", "facebook.com", "pinterest.", "tiktok.com", "instagram.com"]):
        return "social_media", bool(has_page_metadata), "social platform domain and metadata"

    if row.get("doi") or discovery_channel == "scholarly" or source_type in {
        "journal-article",
        "proceedings-article",
        "book-chapter",
        "scholarly_record",
    }:
        return "scholarly", bool(row.get("doi") or has_page_metadata), "scholarly DOI/Crossref/source-type metadata"

    if authority_contains_any(text, ["food and agriculture organization", "fao", "cgiar", "irri", "world vegetable center", "worldveg", "international rice research institute", "world bank"]):
        return "international_organization", bool(has_page_metadata or authority_contains_any(domain, ["fao.org", "cgiar.org", "irri.org", "worldveg.org", "worldbank.org"])), "recognized international organization identity"

    if authority_contains_any(text, ["bộ nông nghiệp", "bo nong nghiep", "ministry of agriculture", "mard", "cục trồng trọt", "cuc trong trot", "sở nông nghiệp", "so nong nghiep", "department of agriculture", "plant protection department"]):
        return "government", bool(has_page_metadata), "government agricultural organization named in metadata"

    if authority_contains_any(text, ["khuyến nông", "khuyen nong", "agricultural extension", "extension service", "extension center"]):
        return "agricultural_extension", bool(has_page_metadata), "agricultural extension organization named in metadata"

    if authority_contains_any(text, ["đại học", "dai hoc", "university", "college of agriculture", "academy"]):
        return "university", bool(has_page_metadata), "university identity named in metadata"

    if authority_contains_any(text, ["viện nghiên cứu", "vien nghien cuu", "research institute", "institute of agricultural", "research center", "trung tâm nghiên cứu", "trung tam nghien cuu"]):
        return "research_institute", bool(has_page_metadata), "research organization named in metadata"

    if authority_contains_any(text, ["báo ", "bao ", "news", "newspaper", "magazine", "press"]):
        return "news_media", bool(has_page_metadata), "news/media identity named in metadata"

    if authority_contains_any(text, ["công ty", "cong ty", "company", "seed", "hạt giống", "hat giong", "fertilizer", "phân bón", "phan bon", "agriculture company", "shop"]):
        return "commercial_agriculture", bool(has_page_metadata), "commercial agriculture markers in metadata"

    if authority_contains_any(text, ["blog", "forum", "diễn đàn", "dien dan", "wordpress", "blogspot"]):
        return "blog_forum", bool(has_page_metadata), "blog/forum markers in metadata"

    return "unknown", False, "publisher identity could not be verified from page/site metadata"


def authority_level_for_legacy(row, publisher_type, publisher_verified):
    source_type = str(row.get("source_type", "")).casefold()

    if not publisher_verified:
        return "UNKNOWN", "publisher identity is not sufficiently verified"

    if publisher_type in {
        "government",
        "university",
        "research_institute",
        "international_organization",
    }:
        return "HIGH", f"verified {publisher_type} source"

    if publisher_type == "scholarly":
        if row.get("doi") and source_type == "journal-article":
            return "HIGH", "verified DOI journal-article scholarly source"
        return "MEDIUM", "verified scholarly/proceedings source with authority limitations"

    if publisher_type == "agricultural_extension":
        return "MEDIUM", "verified agricultural extension or technical organization"

    if publisher_type in {
        "commercial_agriculture",
        "news_media",
        "blog_forum",
        "social_media",
    }:
        return "LOW", f"verified {publisher_type} source without strong authority"

    return "UNKNOWN", "authority cannot be determined"


def authority_publisher_domain_relevance(identity_text, domain):
    if authority_contains_any(identity_text, AUTHORITY_NON_AGRICULTURAL_MARKERS):
        return "NON_AGRICULTURAL"

    if authority_contains_any(domain, ["fao.org", "cgiar.org", "irri.org", "worldveg.org", "worldbank.org"]):
        return "AGRICULTURAL"

    if authority_contains_any(identity_text, AUTHORITY_AGRICULTURAL_DOMAIN_MARKERS):
        return "AGRICULTURAL"

    if authority_contains_any(identity_text, AUTHORITY_NEWS_MARKERS):
        return "GENERAL"

    if domain:
        return "GENERAL"

    return "UNKNOWN"


def authority_classify_publisher(row, metadata, publisher_name, evidence_source):
    domain = authority_domain(row)
    identity_text = authority_publisher_identity_text(row, metadata, publisher_name)
    source_type = str(row.get("source_type", "")).casefold()
    discovery_channel = str(row.get("discovery_channel", "")).casefold()
    has_page_metadata = evidence_source != "domain only"
    domain_relevance = authority_publisher_domain_relevance(identity_text, domain)

    if authority_contains_any(domain, ["youtube.com", "youtu.be", "facebook.com", "pinterest.", "tiktok.com", "instagram.com"]):
        return "social_media", "social_media", bool(domain), "social platform domain and metadata", "GENERAL"

    if authority_contains_any(identity_text, AUTHORITY_STUDY_SHARING_MARKERS):
        return "blog_forum", "blog_forum", bool(has_page_metadata or domain), "student/study-material sharing platform; not a university publisher", "GENERAL"

    if (
        authority_contains_any(domain, NEWS_DOMAIN_MARKERS)
        or authority_contains_any(identity_text, AUTHORITY_NEWS_PUBLISHER_MARKERS)
    ):
        return "news_media", "news_media", bool(has_page_metadata or domain), "news/media publisher identity; not a government agency", "GENERAL"

    if row.get("doi") or discovery_channel == "scholarly" or source_type in {
        "journal-article",
        "proceedings-article",
        "book-chapter",
        "scholarly_record",
    }:
        return "scholarly", "scholarly", bool(row.get("doi") or has_page_metadata), "scholarly DOI/Crossref/source-type metadata", "AGRICULTURAL"

    if authority_contains_any(identity_text, ["food and agriculture organization", "fao", "cgiar", "irri", "world vegetable center", "worldveg", "international rice research institute", "world bank"]):
        verified = bool(has_page_metadata or authority_contains_any(domain, ["fao.org", "cgiar.org", "irri.org", "worldveg.org", "worldbank.org"]))
        return "international_organization", "international_organization", verified, "recognized international organization identity", "AGRICULTURAL"

    if authority_contains_any(identity_text, AUTHORITY_GOVERNMENT_AGENCY_MARKERS):
        return "government", "government", bool(has_page_metadata), "government agricultural organization named in publisher metadata", "AGRICULTURAL"

    if authority_contains_any(identity_text, ["khuyến nông", "khuyen nong", "agricultural extension", "extension service", "extension center"]):
        return "agricultural_extension", "agricultural_extension", bool(has_page_metadata), "agricultural extension organization named in publisher metadata", "AGRICULTURAL"

    if (
        has_page_metadata
        and authority_contains_any(identity_text, AUTHORITY_UNIVERSITY_INSTITUTION_MARKERS)
    ):
        return "university", "university", bool(has_page_metadata), "university identity named in publisher metadata", domain_relevance

    if (
        has_page_metadata
        and authority_contains_any(identity_text, AUTHORITY_RESEARCH_INSTITUTION_MARKERS)
    ):
        return "research_institute", "research_institute", bool(has_page_metadata), "research organization named in publisher metadata", domain_relevance

    if authority_contains_any(identity_text, AUTHORITY_NEWS_MARKERS):
        return "news_media", "news_media", bool(has_page_metadata or domain), "news/media identity named in publisher metadata", domain_relevance

    if authority_contains_any(identity_text, ["blog", "forum", "diễn đàn", "dien dan", "wordpress", "blogspot"]):
        return "blog_forum", "blog_forum", bool(has_page_metadata or domain), "blog/forum markers in publisher metadata", domain_relevance

    if authority_contains_any(identity_text, ["công ty", "cong ty", "company", "corp", "ltd", "jsc", "shop", "store"]):
        if domain_relevance == "AGRICULTURAL":
            return "commercial", "commercial_agriculture", bool(has_page_metadata or domain), "commercial agricultural publisher identity", domain_relevance
        return "commercial", "unknown", bool(has_page_metadata or domain), "commercial publisher identity without agricultural authority relevance", domain_relevance

    if domain_relevance == "NON_AGRICULTURAL":
        return "commercial", "unknown", bool(has_page_metadata or domain), "verified non-agricultural publisher/domain identity", domain_relevance

    if authority_contains_any(identity_text, ["seed", "hạt giống", "hat giong", "fertilizer", "phân bón", "phan bon", "agriculture company", "agri business"]):
        return "commercial", "commercial_agriculture", bool(has_page_metadata or domain), "commercial agriculture markers in publisher metadata", "AGRICULTURAL"

    if has_page_metadata:
        return "general_publisher", "unknown", True, "publisher identity verified but authority domain is not established", domain_relevance

    return "unknown", "unknown", False, "publisher identity could not be verified from page/site metadata", domain_relevance


def authority_level_for(row, publisher_type, source_category, publisher_verified, publisher_domain_relevance):
    source_type = str(row.get("source_type", "")).casefold()

    if publisher_domain_relevance == "NON_AGRICULTURAL" and publisher_verified:
        return "LOW", "verified publisher is non-agricultural; article relevance does not create authority"

    if not publisher_verified:
        return "UNKNOWN", "publisher identity is not sufficiently verified"

    if source_category in {
        "government",
        "university",
        "research_institute",
        "international_organization",
    }:
        return "HIGH", f"verified {source_category} source"

    if source_category == "scholarly":
        if row.get("doi") and source_type == "journal-article":
            return "HIGH", "verified DOI journal-article scholarly source"
        return "MEDIUM", "verified scholarly/proceedings source with authority limitations"

    if source_category == "agricultural_extension":
        return "MEDIUM", "verified agricultural extension or technical organization"

    if source_category == "news_media":
        if publisher_domain_relevance == "AGRICULTURAL":
            return "MEDIUM", "agricultural news/professional publication; capped below HIGH"
        return "LOW", "generic news/media source; verified identity is not agricultural authority"

    if source_category == "commercial_agriculture":
        if publisher_domain_relevance == "AGRICULTURAL":
            return "MEDIUM", "commercial agriculture source; capped below HIGH"
        return "LOW", "commercial source without agricultural authority evidence"

    if source_category in AUTHORITY_LOW_CAP_CATEGORIES:
        return "LOW", f"verified {source_category} source; capped at LOW"

    if publisher_type == "commercial":
        return "LOW", "generic commercial publisher is not an agricultural authority"

    return "UNKNOWN", "authority cannot be determined"


def authority_vetting_status(row, authority_level, publisher_verified):
    if row.get("content_fit") == "OFF_TOPIC":
        return "REJECTED", "content_fit is OFF_TOPIC"

    if row.get("content_fit") not in {"DIRECT", "SUPPORTING"}:
        return "REVIEW", "content fit is not finalized"

    if publisher_verified and authority_level == "HIGH":
        return "APPROVED", "content is useful and verified authority is HIGH"

    return "REVIEW", "potentially useful source requires manual review because authority is incomplete or below HIGH"


def authority_assess_metadata_only(row, metadata):
    publisher_name, evidence_source = authority_publisher_name(row, metadata)
    (
        publisher_type,
        source_category,
        publisher_verified,
        publisher_evidence,
        publisher_domain_relevance,
    ) = authority_classify_publisher(
        row,
        metadata,
        publisher_name,
        evidence_source,
    )
    authority_level, authority_evidence = authority_level_for(
        row,
        publisher_type,
        source_category,
        publisher_verified,
        publisher_domain_relevance,
    )
    vetting_status, vetting_reason = authority_vetting_status(
        row,
        authority_level,
        publisher_verified,
    )
    return {
        "publisher_name": publisher_name,
        "publisher_type": publisher_type,
        "publisher_verified": publisher_verified,
        "publisher_evidence": publisher_evidence,
        "publisher_domain_relevance": publisher_domain_relevance,
        "source_category": source_category,
        "authority_level": authority_level,
        "authority_evidence": authority_evidence,
        "vetting_status": vetting_status,
        "vetting_reason": vetting_reason,
    }


def authority_regression_test_issues():
    cases = [
        {
            "name": "non_agricultural_commercial_site_cannot_be_high",
            "row": {
                "content_fit": "DIRECT",
                "source_domain": "nhaxinhplaza.vn",
                "canonical_url": "https://nhaxinhplaza.vn/canh-tac-ngo-ri",
                "title": "Canh tác ngò rí",
                "source_type": "web_page",
            },
            "metadata": {
                "meta": {
                    "og:site_name": "Nhà Xinh",
                    "description": "Nội thất, sofa và trang trí nhà cửa.",
                },
                "jsonld_publishers": ["Nhà Xinh"],
            },
            "forbidden_authority": "HIGH",
            "expected_domain_relevance": "NON_AGRICULTURAL",
        },
        {
            "name": "generic_news_metadata_cannot_be_high",
            "row": {
                "content_fit": "DIRECT",
                "source_domain": "tin39.com",
                "canonical_url": "https://tin39.com/vung-trong-hoa-rau",
                "title": "Vùng trồng hoa, rau",
                "source_type": "web_page",
            },
            "metadata": {
                "meta": {
                    "og:site_name": "Tin39 News",
                    "description": "Tin tức tổng hợp.",
                },
                "jsonld_publishers": ["Tin39"],
            },
            "forbidden_authority": "HIGH",
        },
        {
            "name": "publisher_verified_does_not_imply_high",
            "row": {
                "content_fit": "SUPPORTING",
                "source_domain": "example-content.vn",
                "canonical_url": "https://example-content.vn/rau",
                "title": "Kỹ thuật rau",
                "source_type": "web_page",
            },
            "metadata": {
                "meta": {
                    "og:site_name": "General Publisher",
                },
                "jsonld_publishers": ["General Publisher"],
            },
            "forbidden_authority": "HIGH",
            "expected_verified": True,
        },
        {
            "name": "study_sharing_platform_is_not_university",
            "row": {
                "content_fit": "DIRECT",
                "source_domain": "studocu.vn",
                "canonical_url": "https://www.studocu.vn/document/example",
                "title": "Ánh sáng LED đến sinh trưởng xà lách",
                "source_type": "web_page",
            },
            "metadata": {
                "meta": {
                    "og:site_name": "Studocu",
                    "description": "Student documents, lecture notes, and university study material sharing platform.",
                },
                "jsonld_publishers": ["Studocu"],
            },
            "forbidden_authority": "HIGH",
            "expected_source_category": "blog_forum",
        },
        {
            "name": "news_publisher_is_not_government_agency",
            "row": {
                "content_fit": "DIRECT",
                "source_domain": "tuoitre.vn",
                "canonical_url": "https://tuoitre.vn/cham-soc-rau-mau-han-han.htm",
                "title": "Tập trung chăm sóc lúa, rau màu trong hạn hán",
                "source_type": "web_page",
            },
            "metadata": {
                "meta": {
                    "og:site_name": "Tuổi Trẻ Online",
                    "article:publisher": "https://www.facebook.com/baotuoitre",
                    "description": "Báo Tuổi Trẻ đưa tin nông nghiệp.",
                },
                "jsonld_publishers": ["Tuổi Trẻ Online"],
            },
            "forbidden_authority": "HIGH",
            "expected_source_category": "news_media",
        },
        {
            "name": "verified_agricultural_government_can_be_high",
            "row": {
                "content_fit": "DIRECT",
                "source_domain": "chicucttbvtvhcm.gov.vn",
                "canonical_url": "https://chicucttbvtvhcm.gov.vn/ky-thuat-rau",
                "title": "Kỹ thuật trồng rau mùa mưa",
                "source_type": "web_page",
            },
            "metadata": {
                "meta": {
                    "og:site_name": "Chi cục trồng trọt và bảo vệ thực vật thành phố Hồ Chí Minh",
                    "description": "Cơ quan quản lý trồng trọt, bảo vệ thực vật và hướng dẫn kỹ thuật nông nghiệp.",
                },
                "jsonld_publishers": [
                    "Chi cục trồng trọt và bảo vệ thực vật thành phố Hồ Chí Minh"
                ],
            },
            "expected_authority": "HIGH",
            "expected_source_category": "government",
            "expected_verified": True,
            "expected_domain_relevance": "AGRICULTURAL",
        },
    ]

    issues = []
    for case in cases:
        assessment = authority_assess_metadata_only(
            dict(case["row"]),
            dict(case["metadata"]),
        )
        if assessment["authority_level"] == case.get("forbidden_authority"):
            issues.append({
                "case": case["name"],
                "type": "AUTHORITY_REGRESSION_HIGH_FALSE_POSITIVE",
                "assessment": assessment,
            })
        if case.get("expected_domain_relevance") and assessment["publisher_domain_relevance"] != case["expected_domain_relevance"]:
            issues.append({
                "case": case["name"],
                "type": "AUTHORITY_REGRESSION_DOMAIN_RELEVANCE_MISMATCH",
                "expected": case["expected_domain_relevance"],
                "actual": assessment["publisher_domain_relevance"],
            })
        if case.get("expected_verified") is not None and assessment["publisher_verified"] is not case["expected_verified"]:
            issues.append({
                "case": case["name"],
                "type": "AUTHORITY_REGRESSION_VERIFICATION_MISMATCH",
                "expected": case["expected_verified"],
                "actual": assessment["publisher_verified"],
            })
        if case.get("expected_source_category") and assessment["source_category"] != case["expected_source_category"]:
            issues.append({
                "case": case["name"],
                "type": "AUTHORITY_REGRESSION_SOURCE_CATEGORY_MISMATCH",
                "expected": case["expected_source_category"],
                "actual": assessment["source_category"],
            })
        if case.get("expected_authority") and assessment["authority_level"] != case["expected_authority"]:
            issues.append({
                "case": case["name"],
                "type": "AUTHORITY_REGRESSION_AUTHORITY_LEVEL_MISMATCH",
                "expected": case["expected_authority"],
                "actual": assessment["authority_level"],
            })

    return issues


def assert_authority_regressions():
    regression_issues = authority_regression_test_issues()
    if regression_issues:
        print("A4.1 ERROR: authority regression tests failed.", file=sys.stderr)
        for issue in regression_issues:
            print(json.dumps(issue, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)


def authority_final_use_status(row):
    manual_decision = str(row.get("manual_decision", "")).strip().upper()
    if manual_decision == "KEEP":
        return "INCLUDE"
    if manual_decision == "DROP":
        return "EXCLUDE"
    return row.get("final_use_status") or "PENDING_MANUAL"


AUTHORITY_GENERATED_FIELDS = [
    "publisher_name",
    "publisher_type",
    "publisher_verified",
    "publisher_evidence",
    "publisher_domain_relevance",
    "source_category",
    "authority_level",
    "authority_evidence",
    "vetting_status",
    "vetting_reason",
    "verification_status",
    "verification_notes",
    "authority_enriched_at",
    "authority_rule_version",
]


def authority_reset_generated_fields(row):
    manual_decision = row.get("manual_decision", "")
    manual_note = row.get("manual_note", "")
    for field in AUTHORITY_GENERATED_FIELDS:
        row.pop(field, None)
    row["manual_decision"] = manual_decision
    row["manual_note"] = manual_note
    return row


def authority_enrich_row(row, timeout):
    authority_preserve_manual_fields(row)
    authority_reset_generated_fields(row)
    metadata_result = authority_request_metadata(
        row.get("canonical_url") or row.get("url") or "",
        timeout,
    )
    metadata = metadata_result.get("metadata", {})
    publisher_name, evidence_source = authority_publisher_name(row, metadata)
    (
        publisher_type,
        source_category,
        publisher_verified,
        publisher_evidence,
        publisher_domain_relevance,
    ) = authority_classify_publisher(
        row,
        metadata,
        publisher_name,
        evidence_source,
    )
    authority_level, authority_evidence = authority_level_for(
        row,
        publisher_type,
        source_category,
        publisher_verified,
        publisher_domain_relevance,
    )
    vetting_status, vetting_reason = authority_vetting_status(
        row,
        authority_level,
        publisher_verified,
    )

    row["publisher_name"] = publisher_name
    row["publisher_type"] = publisher_type
    row["publisher_verified"] = publisher_verified
    row["publisher_evidence"] = publisher_evidence
    row["publisher_domain_relevance"] = publisher_domain_relevance
    row["source_category"] = source_category
    row["authority_level"] = authority_level
    row["authority_evidence"] = authority_evidence
    row["vetting_status"] = vetting_status
    row["vetting_reason"] = vetting_reason
    row["verification_status"] = metadata_result["status"]
    row["verification_notes"] = metadata_result["notes"]
    row["authority_enriched_at"] = authority_now()
    row["authority_rule_version"] = AUTHORITY_ENRICHMENT_RULE_VERSION
    normalize_authority_classification(row)
    row["final_use_status"] = authority_final_use_status(row)
    return row


def authority_blank_summary():
    return {
        "APPROVED": 0,
        "REVIEW": 0,
        "REJECTED": 0,
    }


def authority_status_counts(rows, field):
    grouped = {}
    for row in rows:
        key = row.get(field) or ""
        status = row.get("vetting_status") or ""
        if key not in grouped:
            grouped[key] = authority_blank_summary()
        if status in grouped[key]:
            grouped[key][status] += 1
    return dict(sorted(grouped.items()))


def authority_reference_values(row, field):
    values = []
    direct_value = row.get(field)
    if direct_value:
        values.append(str(direct_value))
    for reference in row.get("query_references", []):
        value = reference.get(field)
        if value:
            values.append(str(value))
    return sorted(set(values))


def authority_status_counts_from_references(rows, field):
    grouped = {}
    for row in rows:
        status = row.get("vetting_status") or ""
        for value in authority_reference_values(row, field):
            if value not in grouped:
                grouped[value] = authority_blank_summary()
            if status in grouped[value]:
                grouped[value][status] += 1
    return dict(sorted(grouped.items()))


def authority_values_with_no_approved(rows, field, required_values=None):
    grouped = authority_status_counts_from_references(rows, field)
    values = sorted(set(required_values or grouped.keys()))
    return [
        value
        for value in values
        if grouped.get(value, {}).get("APPROVED", 0) == 0
    ]


def authority_audit_rows(rows):
    high_rows = [
        row
        for row in rows
        if row.get("authority_level") == "HIGH"
    ]
    suspicious = []

    for row in high_rows:
        source_category = row.get("source_category") or "unknown"
        domain_relevance = row.get("publisher_domain_relevance") or "UNKNOWN"
        publisher_type = row.get("publisher_type") or "unknown"
        reason = ""

        if source_category in {
            "blog_forum",
            "social_media",
            "unknown",
        }:
            reason = f"HIGH authority is not allowed for source_category={source_category}"
        elif (
            source_category in {"university", "research_institute"}
            and not selection_bool(row.get("publisher_verified"))
        ):
            reason = "HIGH university/research authority lacks verified institutional identity"
        elif source_category in {
            "news_media",
            "commercial_agriculture",
        }:
            reason = f"HIGH authority exceeds category ceiling for source_category={source_category}"
        elif domain_relevance == "NON_AGRICULTURAL":
            reason = "HIGH authority is not allowed for NON_AGRICULTURAL publisher_domain_relevance"
        elif publisher_type in {
            "commercial",
            "general_publisher",
        }:
            reason = f"HIGH authority is not allowed for publisher_type={publisher_type}"

        if reason:
            suspicious.append({
                "candidate_id": authority_candidate_key(row),
                "source_domain": row.get("source_domain") or "",
                "publisher_name": row.get("publisher_name") or "",
                "publisher_type": publisher_type,
                "source_category": source_category,
                "publisher_domain_relevance": domain_relevance,
                "authority_level": row.get("authority_level") or "",
                "vetting_status": row.get("vetting_status") or "",
                "reason": reason,
            })

    level_counts = Counter(
        row.get("authority_level") or "UNKNOWN"
        for row in rows
    )
    approved_total = sum(
        1
        for row in rows
        if row.get("vetting_status") == "APPROVED"
    )

    return {
        "high_total": level_counts.get("HIGH", 0),
        "medium_total": level_counts.get("MEDIUM", 0),
        "low_total": level_counts.get("LOW", 0),
        "unknown_total": level_counts.get("UNKNOWN", 0),
        "approved_total": approved_total,
        "high_by_source_category": dict(
            sorted(
                Counter(
                    row.get("source_category") or "unknown"
                    for row in high_rows
                ).items()
            )
        ),
        "high_by_publisher_domain_relevance": dict(
            sorted(
                Counter(
                    row.get("publisher_domain_relevance") or "UNKNOWN"
                    for row in high_rows
                ).items()
            )
        ),
        "suspicious_high_cases": suspicious,
        "suspicious_high_count": len(suspicious),
    }


def authority_print_audit(rows):
    audit = authority_audit_rows(rows)
    print()
    print("Authority audit:")
    print(f"  HIGH total            : {audit['high_total']}")
    print(f"  MEDIUM total          : {audit['medium_total']}")
    print(f"  LOW total             : {audit['low_total']}")
    print(f"  UNKNOWN total         : {audit['unknown_total']}")
    print(f"  APPROVED total        : {audit['approved_total']}")

    print("  HIGH by source_category:")
    if audit["high_by_source_category"]:
        for key, value in audit["high_by_source_category"].items():
            print(f"    {key:<32} {value}")
    else:
        print("    none")

    print("  HIGH by publisher_domain_relevance:")
    if audit["high_by_publisher_domain_relevance"]:
        for key, value in audit["high_by_publisher_domain_relevance"].items():
            print(f"    {key:<32} {value}")
    else:
        print("    none")

    print("  Suspicious HIGH cases:")
    if audit["suspicious_high_cases"]:
        for case in audit["suspicious_high_cases"][:20]:
            print(
                "    "
                f"{case['candidate_id']} | "
                f"{case['source_domain']} | "
                f"{case['source_category']} | "
                f"{case['publisher_domain_relevance']} | "
                f"{case['reason']}"
            )
    else:
        print("    none")


def authority_build_summary(rows, progress):
    source_category_counts = authority_status_counts(rows, "source_category")
    authority_level_counts = authority_status_counts(rows, "authority_level")
    publisher_domain_relevance_counts = authority_status_counts(rows, "publisher_domain_relevance")
    crop_counts = authority_status_counts_from_references(rows, "crop_key")
    scenario_counts = authority_status_counts_from_references(rows, "scenario")
    variable_counts = authority_status_counts_from_references(rows, "weather_variable")
    authority_audit = authority_audit_rows(rows)

    return {
        "generated_at": authority_now(),
        "stage": "A4.1",
        "status": "A4_1_AUTHORITY_ENRICHED",
        "total_registry_rows": len(rows),
        "potentially_useful_rows": sum(1 for row in rows if authority_is_potentially_useful(row)),
        "off_topic_rows_skipped": sum(1 for row in rows if row.get("content_fit") == "OFF_TOPIC"),
        "approved_count": sum(1 for row in rows if row.get("vetting_status") == "APPROVED"),
        "review_count": sum(1 for row in rows if row.get("vetting_status") == "REVIEW"),
        "rejected_count": sum(1 for row in rows if row.get("vetting_status") == "REJECTED"),
        "by_crop_key": crop_counts,
        "by_scenario": scenario_counts,
        "by_weather_variable": variable_counts,
        "by_source_category": source_category_counts,
        "by_authority_level": authority_level_counts,
        "by_publisher_domain_relevance": publisher_domain_relevance_counts,
        "crops_with_no_approved_sources": authority_values_with_no_approved(rows, "crop_key"),
        "scenarios_with_no_approved_sources": authority_values_with_no_approved(rows, "scenario"),
        "weather_variables_with_no_approved_sources": authority_values_with_no_approved(
            rows,
            "weather_variable",
            AUTHORITY_ENRICHMENT_REQUIRED_VARIABLES,
        ),
        "authority_audit": authority_audit,
        "progress": progress,
        "outputs": {
            "source_registry_jsonl": str(SOURCE_REGISTRY_JSONL),
            "source_registry_csv": str(SOURCE_REGISTRY_CSV),
            "source_vetting_summary_json": str(SOURCE_VETTING_SUMMARY_JSON),
            "authority_enrichment_progress_json": str(AUTHORITY_ENRICHMENT_PROGRESS_JSON),
        },
    }


def authority_save_outputs(rows, progress, registry_jsonl, registry_csv, summary_json, checkpoint_json):
    authority_write_jsonl(registry_jsonl, rows)
    authority_write_csv(registry_csv, rows)
    authority_write_json(checkpoint_json, progress)
    authority_write_json(
        summary_json,
        authority_build_summary(rows, progress),
    )


def authority_load_progress(path):
    progress = authority_read_json(path)
    if progress.get("stage") != "A4.1":
        progress = {}
    progress.setdefault("stage", "A4.1")
    progress.setdefault("mode", "authority_enrichment")
    progress.setdefault("started_at", authority_now())
    progress.setdefault("completed_candidate_ids", [])
    progress.setdefault("failed_candidate_ids", [])
    progress.setdefault("provider_errors", [])
    progress.setdefault("processed_rows", 0)
    return progress


def authority_new_progress():
    return {
        "stage": "A4.1",
        "mode": "authority_enrichment",
        "authority_rule_version": AUTHORITY_ENRICHMENT_RULE_VERSION,
        "started_at": authority_now(),
        "completed_candidate_ids": [],
        "failed_candidate_ids": [],
        "provider_errors": [],
        "processed_rows": 0,
    }


def authority_row_has_enrichment(row):
    return bool(
        row.get("authority_rule_version") == AUTHORITY_ENRICHMENT_RULE_VERSION
        and (
            row.get("verification_status")
            or row.get("authority_enriched_at")
        )
    )


def authority_load_compatible_progress(path, rows, reset=False):
    if reset:
        progress = authority_new_progress()
        progress["reset_at"] = authority_now()
        progress["reset_reason"] = "requested by --reset-authority-checkpoint"
        return progress

    if not path.exists():
        raise FileNotFoundError(
            f"Missing authority checkpoint: {path}. Use --reset-authority-checkpoint to initialize a new checkpoint without deleting registry data."
        )

    try:
        progress = authority_read_json(path)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Invalid authority checkpoint JSON: {path}: {error}"
        ) from error

    if progress.get("stage") != "A4.1":
        raise ValueError(
            f"Incompatible authority checkpoint stage in {path}: {progress.get('stage')!r}"
        )

    progress.setdefault("mode", "authority_enrichment")
    progress["authority_rule_version"] = AUTHORITY_ENRICHMENT_RULE_VERSION
    progress.setdefault("started_at", authority_now())
    progress.setdefault("completed_candidate_ids", [])
    progress.setdefault("failed_candidate_ids", [])
    progress.setdefault("provider_errors", [])
    progress.setdefault("processed_rows", 0)

    eligible_by_key = {
        authority_candidate_key(row): row
        for row in rows
        if authority_is_potentially_useful(row)
    }
    compatible_completed = []
    stale_completed = []
    unknown_completed = []

    for candidate_id in progress.get("completed_candidate_ids", []):
        row = eligible_by_key.get(candidate_id)
        if row is None:
            unknown_completed.append(candidate_id)
            continue
        if authority_row_has_enrichment(row):
            compatible_completed.append(candidate_id)
        else:
            stale_completed.append(candidate_id)

    progress["completed_candidate_ids"] = compatible_completed
    progress["stale_completed_candidate_ids_ignored"] = stale_completed
    progress["unknown_completed_candidate_ids_ignored"] = unknown_completed
    progress["checkpoint_compatible"] = not stale_completed
    return progress


def authority_short_text(text, limit=120):
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def authority_print_diagnostics(
    *,
    rows,
    eligible_indexes,
    completed_count,
    pending_count,
    selected_count,
    checkpoint_path,
    reset_checkpoint,
    progress,
):
    print("=" * 48)
    print("A4.1 SOURCE AUTHORITY ENRICHMENT")
    print("=" * 48)
    print(f"Registry rows          : {len(rows)}")
    print(f"Eligible rows          : {len(eligible_indexes)}")
    print(f"Already completed      : {completed_count}")
    print(f"Remaining              : {pending_count}")
    print(f"Selected this run      : {selected_count}")
    print(f"Checkpoint             : {checkpoint_path}")
    if reset_checkpoint:
        print("Checkpoint state       : reset requested; registry data preserved")
    elif progress.get("stale_completed_candidate_ids_ignored"):
        print(
            "Checkpoint state       : "
            f"{len(progress['stale_completed_candidate_ids_ignored'])} stale completed IDs ignored"
        )
    elif progress.get("unknown_completed_candidate_ids_ignored"):
        print(
            "Checkpoint state       : "
            f"{len(progress['unknown_completed_candidate_ids_ignored'])} unknown completed IDs ignored"
        )
    else:
        print("Checkpoint state       : compatible")


def authority_enrich_registry(args):
    try:
        rows = authority_read_jsonl(args.registry)
    except (FileNotFoundError, ValueError) as error:
        print(f"A4.1 ERROR: {error}", file=sys.stderr)
        raise SystemExit(2) from error

    regression_issues = authority_regression_test_issues()
    if regression_issues:
        print("A4.1 ERROR: authority regression tests failed.", file=sys.stderr)
        for issue in regression_issues:
            print(json.dumps(issue, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)

    try:
        progress = authority_load_compatible_progress(
            args.checkpoint,
            rows,
            reset=args.reset_authority_checkpoint,
        )
    except (FileNotFoundError, ValueError) as error:
        print(f"A4.1 ERROR: {error}", file=sys.stderr)
        raise SystemExit(2) from error

    completed = set(progress.get("completed_candidate_ids", []))
    eligible_indexes = [
        index
        for index, row in enumerate(rows)
        if authority_is_potentially_useful(row)
    ]
    pending_indexes = [
        index
        for index in eligible_indexes
        if authority_candidate_key(rows[index]) not in completed
    ]
    pending_count = len(pending_indexes)

    if not args.all:
        pending_indexes = pending_indexes[: args.limit]

    progress["updated_at"] = authority_now()
    progress["total_registry_rows"] = len(rows)
    progress["eligible_rows"] = len(eligible_indexes)
    progress["already_completed"] = len(completed)
    progress["remaining_before_run"] = pending_count
    progress["selected_this_run"] = len(pending_indexes)

    authority_print_diagnostics(
        rows=rows,
        eligible_indexes=eligible_indexes,
        completed_count=len(completed),
        pending_count=pending_count,
        selected_count=len(pending_indexes),
        checkpoint_path=args.checkpoint,
        reset_checkpoint=args.reset_authority_checkpoint,
        progress=progress,
    )

    if not pending_indexes:
        if pending_count == 0:
            print("No rows selected: all eligible DIRECT/SUPPORTING rows are already checkpointed as enriched.")
            print("To re-verify from the beginning, run with --reset-authority-checkpoint.")
        else:
            print("No rows selected: --limit selected zero rows.")
        authority_save_outputs(
            rows,
            progress,
            args.registry,
            args.csv,
            args.summary,
            args.checkpoint,
        )
        authority_print_audit(rows)
        return

    for offset, row_index in enumerate(pending_indexes, start=1):
        row = rows[row_index]
        candidate_key = authority_candidate_key(row)
        print(
            f"[{offset}/{len(pending_indexes)}] "
            f"{authority_domain(row) or 'unknown-domain'} | "
            f"{authority_short_text(row.get('title'))}"
        )
        try:
            authority_enrich_row(row, args.timeout)
        except Exception as error:
            authority_preserve_manual_fields(row)
            row["publisher_name"] = row.get("publisher_name", "")
            row["publisher_type"] = row.get("publisher_type", "unknown")
            row["publisher_verified"] = False
            row["publisher_evidence"] = row.get("publisher_evidence", "")
            row["publisher_domain_relevance"] = row.get("publisher_domain_relevance", "UNKNOWN")
            row["authority_level"] = "UNKNOWN"
            row["authority_evidence"] = "authority enrichment failed"
            row["verification_status"] = "ERROR"
            row["verification_notes"] = str(error)
            row["vetting_status"] = "REVIEW"
            row["vetting_reason"] = "potentially useful source could not be verified automatically"
            row["authority_rule_version"] = AUTHORITY_ENRICHMENT_RULE_VERSION
            row["final_use_status"] = authority_final_use_status(row)
            progress["failed_candidate_ids"].append(candidate_key)
            progress["provider_errors"].append({
                "candidate_id": candidate_key,
                "url": row.get("canonical_url") or row.get("url") or "",
                "error": str(error),
            })

        print(f"  verification_status : {row.get('verification_status', '')}")
        print(f"  publisher           : {row.get('publisher_name', '')}")
        print(f"  authority           : {row.get('authority_level', '')}")

        if candidate_key not in progress["completed_candidate_ids"]:
            progress["completed_candidate_ids"].append(candidate_key)
        progress["processed_rows"] += 1
        progress["updated_at"] = authority_now()
        progress["last_candidate_id"] = candidate_key
        progress["current_index"] = offset

        authority_save_outputs(
            rows,
            progress,
            args.registry,
            args.csv,
            args.summary,
            args.checkpoint,
        )

    progress["updated_at"] = authority_now()
    progress["completed_rows"] = len(progress["completed_candidate_ids"])
    progress["remaining_after_run"] = max(
        0,
        len(eligible_indexes) - len(set(progress["completed_candidate_ids"])),
    )
    authority_save_outputs(
        rows,
        progress,
        args.registry,
        args.csv,
        args.summary,
        args.checkpoint,
    )
    authority_print_audit(rows)


PROVENANCE_AGGREGATE_FIELDS = {
    "crop_key": ("crop_keys_json", "crop_keys"),
    "scenario": ("scenarios_json", "weather_hazards_json", "scenarios", "weather_hazards"),
    "weather_variable": ("weather_variables_json", "weather_variables"),
    "action": ("actions_json", "actions"),
    "discovery_round": ("discovery_rounds_json", "discovery_rounds"),
    "query_family": ("query_families_json", "query_families"),
}

MATCHED_TERM_FIELDS = (
    ("matched_crop_terms", "matched_crop_terms_json"),
    ("matched_scenario_terms", "matched_scenario_terms_json"),
    ("matched_weather_variable_terms", "matched_weather_variable_terms_json"),
    ("matched_action_terms", "matched_action_terms_json"),
)


def registry_json_list(value):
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


def registry_references(row):
    references = []
    for field in ("query_references", "query_references_json"):
        for value in registry_json_list(row.get(field)):
            if isinstance(value, dict):
                references.append(value)
    return references


def registry_append_unique(values, value):
    if value is None:
        return
    value = str(value).strip()
    if value and value not in values:
        values.append(value)


def registry_values_for_field(row, field):
    values = []
    registry_append_unique(values, row.get(field))

    for aggregate_field in PROVENANCE_AGGREGATE_FIELDS.get(field, ()):
        for value in registry_json_list(row.get(aggregate_field)):
            if isinstance(value, dict):
                continue
            registry_append_unique(values, value)

    for reference in registry_references(row):
        value = reference.get(field)
        if not value and field == "scenario":
            value = reference.get("weather_scenario")
        registry_append_unique(values, value)

    return values


def refresh_registry_provenance(row):
    for field, aggregate_fields in PROVENANCE_AGGREGATE_FIELDS.items():
        values = registry_values_for_field(row, field)
        json_fields = [
            aggregate_field
            for aggregate_field in aggregate_fields
            if aggregate_field.endswith("_json")
        ]
        for json_field in json_fields:
            row[json_field] = json_field_value(values)

        if field in {"scenario", "weather_variable"} and not row.get(field) and values:
            row[field] = values[0]

    for source_field, json_field in MATCHED_TERM_FIELDS:
        row[json_field] = json_field_value(
            _content_fit_terms_from_row(row, source_field)
        )

    return row


def json_field_value(values):
    normalized = []
    for value in values or []:
        if isinstance(value, dict):
            continue
        registry_append_unique(normalized, value)
    return json.dumps(normalized, ensure_ascii=False, sort_keys=True)


def content_fit_regression_test_issues():
    issues = []
    cases = [
        {
            "name": "heat_damage_to_crops_not_off_topic",
            "row": {
                "title": "Nắng nóng gay gắt, nhiều ruộng lúa, rau màu có nguy cơ chết khô",
                "crop_key": "general_vegetable",
                "crop_scope": "crop_group",
                "scenario": "drought",
                "matched_crop_terms": ["rau màu", "rau"],
                "matched_action_terms": ["chết khô"],
                "source_domain": "vaas.vn",
                "relevance_status": "supporting_match",
            },
            "forbidden": "OFF_TOPIC",
        },
        {
            "name": "post_typhoon_crop_recovery_not_off_topic",
            "row": {
                "title": "Làm thế nào để khôi phục hoa màu sau bão?",
                "crop_key": "general_vegetable",
                "crop_scope": "crop_group",
                "scenario": "storm_typhoon",
                "matched_crop_terms": ["hoa màu", "rau"],
                "matched_scenario_terms": ["sau bão", "bão"],
                "matched_action_terms": ["khôi phục"],
                "source_domain": "nongnghiepvietnam.edu.vn",
                "relevance_status": "direct_match",
            },
            "forbidden": "OFF_TOPIC",
        },
        {
            "name": "human_health_recipe_stays_off_topic",
            "row": {
                "title": "Cải cúc có tác dụng chữa bệnh gì và cách nấu món canh cải cúc",
                "crop_key": "cai_cuc",
                "crop_scope": "crop_specific",
                "scenario": "high_humidity",
                "matched_crop_terms": ["cải cúc"],
                "matched_scenario_terms": [],
                "source_domain": "suckhoe.example",
                "relevance_status": "direct_match",
            },
            "expected": "OFF_TOPIC",
        },
    ]

    for case in cases:
        row = dict(case["row"])
        content_fit, reason = classify_content_fit(row)
        if case.get("expected") and content_fit != case["expected"]:
            issues.append({
                "case": case["name"],
                "type": "CONTENT_FIT_REGRESSION",
                "expected": case["expected"],
                "actual": content_fit,
                "reason": reason,
            })
        if case.get("forbidden") and content_fit == case["forbidden"]:
            issues.append({
                "case": case["name"],
                "type": "CONTENT_FIT_FALSE_NEGATIVE",
                "forbidden": case["forbidden"],
                "actual": content_fit,
                "reason": reason,
            })

    solar_manual_row = {
        "candidate_id": "TEST-SOLAR-MANUAL",
        "canonical_url": "https://example.org/solar",
        "title": "Ánh sáng mạnh gây cháy lá rau ăn lá",
        "source_tier": "MANUAL_REVIEW",
        "weather_variable": "",
        "matched_weather_variable_terms": ["ánh sáng"],
        "query_references_json": json.dumps(
            [
                {
                    "discovery_round": 2,
                    "query_family": "weather_variable",
                    "weather_variable": "solar_radiation_or_sunlight",
                    "crop_key": "leafy_vegetable",
                    "scenario": "",
                    "action": "shade",
                    "matched_weather_variable_terms": ["ánh sáng"],
                }
            ],
            ensure_ascii=False,
        ),
    }
    refresh_registry_provenance(solar_manual_row)
    solar_coverage = selection_coverage_by_field(
        [solar_manual_row],
        "weather_variable",
        SOURCE_SELECTION_REQUIRED_WEATHER_VARIABLES,
    )
    if solar_coverage["solar_radiation_or_sunlight"]["MANUAL_REVIEW"] != 1:
        issues.append({
            "case": "solar_radiation_or_sunlight_provenance_survives",
            "type": "WEATHER_VARIABLE_PROVENANCE_LOST",
            "coverage": solar_coverage["solar_radiation_or_sunlight"],
        })
    if "solar_radiation_or_sunlight" not in selection_gaps(solar_coverage):
        issues.append({
            "case": "solar_radiation_or_sunlight_manual_only_is_still_gap",
            "type": "WEATHER_VARIABLE_FALSELY_COVERED",
            "coverage": solar_coverage["solar_radiation_or_sunlight"],
        })

    weak_solar_supporting_row = {
        "candidate_id": "TEST-WEAK-SOLAR",
        "canonical_url": "https://example.org/weak-solar",
        "title": "Screening for resistance to big-vein disease of lettuce",
        "source_tier": "SUPPORTING",
        "weather_variable": "",
        "query_references_json": json.dumps(
            [
                {
                    "discovery_round": 2,
                    "query_family": "weather_variable",
                    "weather_variable": "solar_radiation_or_sunlight",
                    "crop_key": "xa_lach",
                    "scenario": "",
                    "action": "variable_response",
                    "matched_weather_variable_terms": [],
                    "relevance_reasons": ["missing weather variable terms"],
                }
            ],
            ensure_ascii=False,
        ),
    }
    refresh_registry_provenance(weak_solar_supporting_row)
    weak_solar_coverage = selection_coverage_by_field(
        [weak_solar_supporting_row],
        "weather_variable",
        SOURCE_SELECTION_REQUIRED_WEATHER_VARIABLES,
    )
    if weak_solar_coverage["solar_radiation_or_sunlight"]["SUPPORTING"] != 0:
        issues.append({
            "case": "weak_solar_query_reference_does_not_create_coverage",
            "type": "WEATHER_VARIABLE_FALSE_COVERAGE",
            "coverage": weak_solar_coverage["solar_radiation_or_sunlight"],
        })

    multi_ref_row = {
        "candidate_id": "TEST-MULTI-REF",
        "canonical_url": "https://example.org/shared",
        "source_tier": "SUPPORTING",
        "query_references_json": json.dumps(
            [
                {
                    "discovery_round": 2,
                    "query_family": "weather_variable",
                    "weather_variable": "solar_radiation_or_sunlight",
                    "crop_key": "xa_lach",
                    "scenario": "",
                    "action": "shade",
                },
                {
                    "discovery_round": 2,
                    "query_family": "weather_hazard",
                    "weather_variable": "",
                    "crop_key": "general_vegetable",
                    "scenario": "storm_typhoon",
                    "action": "storm_recovery",
                },
            ],
            ensure_ascii=False,
        ),
    }
    refresh_registry_provenance(multi_ref_row)
    if set(registry_values_for_field(multi_ref_row, "crop_key")) != {
        "general_vegetable",
        "xa_lach",
    }:
        issues.append({
            "case": "multiple_query_crop_provenance_preserved",
            "type": "MULTI_QUERY_PROVENANCE_LOST",
            "values": registry_values_for_field(multi_ref_row, "crop_key"),
        })
    if registry_values_for_field(multi_ref_row, "weather_variable") != [
        "solar_radiation_or_sunlight",
    ]:
        issues.append({
            "case": "multiple_query_weather_variable_provenance_preserved",
            "type": "MULTI_QUERY_PROVENANCE_LOST",
            "values": registry_values_for_field(multi_ref_row, "weather_variable"),
        })
    if registry_values_for_field(multi_ref_row, "scenario") != [
        "storm_typhoon",
    ]:
        issues.append({
            "case": "multiple_query_scenario_provenance_preserved",
            "type": "MULTI_QUERY_PROVENANCE_LOST",
            "values": registry_values_for_field(multi_ref_row, "scenario"),
        })

    return issues


def assert_content_fit_regressions():
    issues = content_fit_regression_test_issues()
    if not issues:
        return
    print("A4 content-fit/provenance regression tests failed.", file=sys.stderr)
    for issue in issues:
        print(json.dumps(issue, ensure_ascii=False, sort_keys=True), file=sys.stderr)
    raise SystemExit(2)


def source_selection_regression_test_issues():
    issues = []

    stale_studocu_row = {
        "candidate_id": "TEST-STALE-STUDOCU",
        "content_fit": "DIRECT",
        "technical_relevance": "HIGH",
        "relevance_status": "direct_match",
        "manual_decision": "",
        "source_domain": "studocu.vn",
        "source_category": "university",
        "publisher_type": "university",
        "publisher_name": "Studocu",
        "publisher_verified": True,
        "publisher_evidence": "university identity named in publisher metadata",
        "publisher_domain_relevance": "GENERAL",
        "authority_level": "HIGH",
        "authority_evidence": "verified university source",
        "source_tier": "CORE",
    }
    normalize_authority_classification(stale_studocu_row)
    apply_source_selection(stale_studocu_row)
    if (
        stale_studocu_row["source_category"] == "university"
        or stale_studocu_row["authority_level"] == "HIGH"
        or stale_studocu_row["source_tier"] == "CORE"
    ):
        issues.append({
            "case": "stale_studocu_high_core_is_downgraded",
            "type": "AUTHORITY_FALSE_POSITIVE_REGRESSION",
            "row": stale_studocu_row,
        })

    stale_news_row = {
        "candidate_id": "TEST-STALE-TUOITRE",
        "content_fit": "DIRECT",
        "technical_relevance": "HIGH",
        "relevance_status": "direct_match",
        "manual_decision": "",
        "source_domain": "tuoitre.vn",
        "source_category": "government",
        "publisher_type": "government",
        "publisher_name": "https://www.facebook.com/baotuoitre",
        "publisher_verified": True,
        "publisher_evidence": "government agricultural organization named in publisher metadata",
        "publisher_domain_relevance": "AGRICULTURAL",
        "authority_level": "HIGH",
        "authority_evidence": "verified government source",
        "source_tier": "CORE",
    }
    normalize_authority_classification(stale_news_row)
    apply_source_selection(stale_news_row)
    if (
        stale_news_row["source_category"] == "government"
        or stale_news_row["authority_level"] == "HIGH"
        or stale_news_row["source_tier"] == "CORE"
    ):
        issues.append({
            "case": "stale_news_government_high_core_is_downgraded",
            "type": "AUTHORITY_FALSE_POSITIVE_REGRESSION",
            "row": stale_news_row,
        })

    core_keep_row = {
        "candidate_id": "TEST-MANUAL-KEEP-CORE",
        "content_fit": "DIRECT",
        "technical_relevance": "HIGH",
        "relevance_status": "direct_match",
        "manual_decision": "KEEP",
        "source_category": "government",
        "publisher_type": "government",
        "publisher_verified": True,
        "publisher_name": "Chi cục trồng trọt và bảo vệ thực vật",
        "publisher_evidence": "official agricultural government agency metadata",
        "publisher_domain_relevance": "AGRICULTURAL",
        "authority_level": "HIGH",
        "authority_evidence": "verified government agricultural source",
        "matched_crop_terms_json": json.dumps(["rau màu"], ensure_ascii=False),
        "matched_scenario_terms_json": json.dumps(["hạn hán"], ensure_ascii=False),
    }
    apply_source_selection(core_keep_row)
    if core_keep_row["source_tier"] != "CORE":
        issues.append({
            "case": "manual_keep_with_verified_strong_authority_is_core",
            "type": "MANUAL_DECISION_REGRESSION",
            "actual": core_keep_row["source_tier"],
        })

    supporting_keep_row = {
        "candidate_id": "TEST-MANUAL-KEEP-SUPPORTING",
        "content_fit": "SUPPORTING",
        "technical_relevance": "MEDIUM",
        "relevance_status": "supporting_match",
        "manual_decision": "KEEP",
        "source_category": "news_media",
        "publisher_type": "news_media",
        "publisher_verified": True,
        "publisher_name": "Agricultural News",
        "publisher_evidence": "publisher metadata",
        "publisher_domain_relevance": "GENERAL",
        "authority_level": "LOW",
        "authority_evidence": "news/media source; capped below HIGH",
        "matched_crop_terms_json": json.dumps(["rau màu"], ensure_ascii=False),
        "matched_action_terms_json": json.dumps(["chăm sóc"], ensure_ascii=False),
    }
    apply_source_selection(supporting_keep_row)
    if supporting_keep_row["source_tier"] != "SUPPORTING":
        issues.append({
            "case": "manual_keep_useful_source_is_supporting_without_core_authority",
            "type": "MANUAL_DECISION_REGRESSION",
            "actual": supporting_keep_row["source_tier"],
        })

    drop_row = {
        "candidate_id": "TEST-MANUAL-DROP",
        "content_fit": "DIRECT",
        "manual_decision": "DROP",
        "source_category": "scholarly",
        "authority_level": "MEDIUM",
    }
    apply_source_selection(drop_row)
    if drop_row["source_tier"] != "EXCLUDED":
        issues.append({
            "case": "manual_drop_is_excluded",
            "type": "MANUAL_DECISION_REGRESSION",
            "actual": drop_row["source_tier"],
        })

    review_row = {
        "candidate_id": "TEST-MANUAL-REVIEW",
        "content_fit": "DIRECT",
        "manual_decision": "REVIEW",
        "source_category": "scholarly",
        "authority_level": "MEDIUM",
    }
    apply_source_selection(review_row)
    if review_row["source_tier"] != "MANUAL_REVIEW":
        issues.append({
            "case": "manual_review_is_manual_review",
            "type": "MANUAL_DECISION_REGRESSION",
            "actual": review_row["source_tier"],
        })

    coverage_rows = [
        {
            "candidate_id": "TEST-COVERAGE-MANUAL",
            "title": "Wind gust damage in vegetable crops",
            "source_tier": "MANUAL_REVIEW",
            "weather_variable": "wind_gust",
            "matched_weather_variable_terms_json": json.dumps(["wind gust"]),
            "query_references_json": json.dumps(
                [
                    {
                        "weather_variable": "wind_gust",
                        "matched_weather_variable_terms": ["wind gust"],
                    }
                ],
                ensure_ascii=False,
            ),
        },
        {
            "candidate_id": "TEST-COVERAGE-EXCLUDED",
            "title": "Wind gust damage in vegetable crops",
            "source_tier": "EXCLUDED",
            "weather_variable": "wind_gust",
            "matched_weather_variable_terms_json": json.dumps(["wind gust"]),
            "query_references_json": json.dumps(
                [
                    {
                        "weather_variable": "wind_gust",
                        "matched_weather_variable_terms": ["wind gust"],
                    }
                ],
                ensure_ascii=False,
            ),
        },
    ]
    coverage = selection_coverage_by_field(
        coverage_rows,
        "weather_variable",
        ["wind_gust"],
    )
    if coverage["wind_gust"]["usable_count"] != 0:
        issues.append({
            "case": "coverage_counts_only_core_supporting",
            "type": "COVERAGE_REGRESSION",
            "coverage": coverage["wind_gust"],
        })
    if "wind_gust" not in selection_gaps(coverage):
        issues.append({
            "case": "manual_and_excluded_do_not_close_gap",
            "type": "COVERAGE_GAP_REGRESSION",
            "coverage": coverage["wind_gust"],
        })

    supporting_coverage_row = {
        "candidate_id": "TEST-COVERAGE-SUPPORTING",
        "title": "Wind gust damage in vegetable crops",
        "source_tier": "SUPPORTING",
        "weather_variable": "wind_gust",
        "matched_weather_variable_terms_json": json.dumps(["wind gust"]),
        "query_references_json": json.dumps(
            [
                {
                    "weather_variable": "wind_gust",
                    "matched_weather_variable_terms": ["wind gust"],
                }
            ],
            ensure_ascii=False,
        ),
    }
    supporting_coverage = selection_coverage_by_field(
        [supporting_coverage_row],
        "weather_variable",
        ["wind_gust"],
    )
    if supporting_coverage["wind_gust"]["usable_count"] != 1:
        issues.append({
            "case": "supporting_source_closes_coverage_gap",
            "type": "COVERAGE_REGRESSION",
            "coverage": supporting_coverage["wind_gust"],
        })

    return issues


def assert_source_selection_regressions():
    issues = source_selection_regression_test_issues()
    if not issues:
        return
    print("A4 source-selection regression tests failed.", file=sys.stderr)
    for issue in issues:
        print(json.dumps(issue, ensure_ascii=False, sort_keys=True), file=sys.stderr)
    raise SystemExit(2)


def run_recompute_content_fit(args):
    try:
        rows = authority_read_jsonl(args.registry)
    except (FileNotFoundError, ValueError) as error:
        print(f"A4 content-fit ERROR: {error}", file=sys.stderr)
        raise SystemExit(2) from error

    assert_content_fit_regressions()

    before_counts = Counter(row.get("content_fit") or "" for row in rows)
    changed_rows = 0
    for row in rows:
        old_fit = row.get("content_fit")
        old_reason = row.get("content_fit_reason")
        refresh_registry_provenance(row)
        content_fit, content_fit_reason = classify_content_fit(row)
        if old_fit != content_fit or old_reason != content_fit_reason:
            changed_rows += 1
        row["content_fit"] = content_fit
        row["content_fit_reason"] = content_fit_reason

    after_counts = Counter(row.get("content_fit") or "" for row in rows)
    authority_write_jsonl(args.registry, rows)
    authority_write_csv(args.csv, rows)

    print("=" * 80)
    print("AGRI RAG - A4 CONTENT-FIT RECOMPUTE")
    print("=" * 80)
    print(f"Registry rows          : {len(rows)}")
    print(f"Rows changed           : {changed_rows}")
    print(f"Before DIRECT          : {before_counts.get('DIRECT', 0)}")
    print(f"Before SUPPORTING      : {before_counts.get('SUPPORTING', 0)}")
    print(f"Before OFF_TOPIC       : {before_counts.get('OFF_TOPIC', 0)}")
    print(f"After DIRECT           : {after_counts.get('DIRECT', 0)}")
    print(f"After SUPPORTING       : {after_counts.get('SUPPORTING', 0)}")
    print(f"After OFF_TOPIC        : {after_counts.get('OFF_TOPIC', 0)}")
    print(f"Registry JSONL         : {args.registry}")
    print(f"Registry CSV           : {args.csv}")


SOURCE_SELECTION_REQUIRED_CROP_KEYS = [
    "cai_xanh",
    "cai_cuc",
    "ngo",
    "rau_muong",
    "xa_lach",
]

SOURCE_SELECTION_REQUIRED_SCENARIOS = [
    "storm_typhoon",
    "drought",
    "heatwave",
]

SOURCE_SELECTION_REQUIRED_WEATHER_VARIABLES = [
    "air_temperature",
    "rainfall",
    "relative_humidity",
    "wind_speed",
    "wind_gust",
    "solar_radiation_or_sunlight",
    "soil_moisture",
    "evapotranspiration_et0",
]

SOURCE_SELECTION_CORE_CATEGORIES = {
    "government",
    "university",
    "research_institute",
    "international_organization",
    "scholarly",
}

SOURCE_SELECTION_SUPPORTING_CATEGORIES = {
    "agricultural_extension",
    "commercial_agriculture",
    "news_media",
    "scholarly",
}

SOURCE_SELECTION_BAD_EVIDENCE_MARKERS = (
    "could not be verified",
    "not sufficiently verified",
    "authority cannot be determined",
    "without agricultural authority",
    "verification failed",
)

SOURCE_SELECTION_SCHOLARLY_SOURCE_TYPES = {
    "journal-article",
    "proceedings-article",
    "book-chapter",
    "scholarly_record",
}

MANUAL_REVIEW_QUEUE_FIELDS = [
    "review_priority",
    "title",
    "url",
    "source_domain",
    "source_category",
    "content_fit",
    "authority_level",
    "publisher_name",
    "publisher_verified",
    "verification_status",
    "authority_evidence",
    "authority_warning",
    "crop_keys",
    "scenarios",
    "weather_variables",
    "manual_decision",
    "manual_note",
]

MANUAL_REVIEW_PRIORITY1_CATEGORIES = {
    "government",
    "agricultural_extension",
    "research_institute",
    "university",
    "international_organization",
    "scholarly",
}


def selection_bool(value):
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {
        "true",
        "1",
        "yes",
        "y",
    }


def authority_existing_identity_text(row):
    return normalize_text(
        authority_flatten(
            [
                row.get("source_domain"),
                row.get("publisher_name"),
                row.get("publisher_type"),
                row.get("publisher_evidence"),
                row.get("authority_evidence"),
                row.get("verification_status"),
                row.get("verification_notes"),
            ]
        )
    )


def authority_row_is_study_sharing_platform(row):
    identity_text = authority_existing_identity_text(
        row
    )
    return authority_contains_any(
        identity_text,
        AUTHORITY_STUDY_SHARING_MARKERS,
    )


def authority_row_is_news_publisher(row):
    domain = authority_domain(row)
    identity_text = authority_existing_identity_text(
        row
    )
    return bool(
        authority_contains_any(
            domain,
            NEWS_DOMAIN_MARKERS,
        )
        or authority_contains_any(
            identity_text,
            AUTHORITY_NEWS_PUBLISHER_MARKERS,
        )
    )


def authority_row_has_verified_ag_government_identity(row):
    if not selection_bool(row.get("publisher_verified")):
        return False
    if authority_row_is_news_publisher(row):
        return False
    identity_text = authority_existing_identity_text(
        row
    )
    return bool(
        authority_contains_any(
            identity_text,
            AUTHORITY_GOVERNMENT_AGENCY_MARKERS,
        )
        and (
            row.get("publisher_domain_relevance") == "AGRICULTURAL"
            or authority_contains_any(
                identity_text,
                AUTHORITY_AGRICULTURAL_DOMAIN_MARKERS,
            )
        )
    )


def authority_row_has_verified_university_identity(row):
    if not selection_bool(row.get("publisher_verified")):
        return False
    if authority_row_is_study_sharing_platform(row) or authority_row_is_news_publisher(row):
        return False
    identity_text = authority_existing_identity_text(
        row
    )
    return authority_contains_any(
        identity_text,
        AUTHORITY_UNIVERSITY_INSTITUTION_MARKERS,
    )


def authority_row_has_verified_research_identity(row):
    if not selection_bool(row.get("publisher_verified")):
        return False
    if authority_row_is_study_sharing_platform(row) or authority_row_is_news_publisher(row):
        return False
    identity_text = authority_existing_identity_text(
        row
    )
    return authority_contains_any(
        identity_text,
        AUTHORITY_RESEARCH_INSTITUTION_MARKERS,
    )


def authority_news_domain_relevance(row):
    identity_text = authority_existing_identity_text(
        row
    )
    if authority_contains_any(
        identity_text,
        AUTHORITY_AGRICULTURAL_DOMAIN_MARKERS,
    ):
        return "AGRICULTURAL"
    return "GENERAL"


def normalize_authority_classification(row):
    changed = False

    def set_field(field, value):
        nonlocal changed
        if row.get(field) != value:
            row[field] = value
            changed = True

    if authority_row_is_study_sharing_platform(row):
        set_field("source_category", "blog_forum")
        set_field("publisher_type", "blog_forum")
        set_field("publisher_verified", bool(row.get("source_domain") or row.get("publisher_name")))
        set_field("publisher_domain_relevance", "GENERAL")
        set_field("authority_level", "LOW")
        set_field(
            "authority_evidence",
            "student/study-material sharing platform; not a verified university or research publisher",
        )
    elif authority_row_is_news_publisher(row):
        domain_relevance = authority_news_domain_relevance(row)
        set_field("source_category", "news_media")
        set_field("publisher_type", "news_media")
        set_field("publisher_verified", bool(row.get("source_domain") or row.get("publisher_name")))
        set_field("publisher_domain_relevance", domain_relevance)
        if domain_relevance == "AGRICULTURAL":
            set_field("authority_level", "MEDIUM")
            set_field(
                "authority_evidence",
                "agriculture-focused news/media publisher; capped below HIGH",
            )
        else:
            set_field("authority_level", "LOW")
            set_field(
                "authority_evidence",
                "news/media publisher; not a government agricultural authority",
            )
    elif row.get("source_category") == "government":
        if authority_row_has_verified_ag_government_identity(row):
            set_field("publisher_type", "government")
            set_field("publisher_domain_relevance", "AGRICULTURAL")
            set_field("authority_level", "HIGH")
            set_field("authority_evidence", "verified government agricultural source")
        elif not selection_bool(row.get("publisher_verified")):
            set_field("authority_level", "UNKNOWN")
            set_field(
                "authority_evidence",
                "government/HIGH requires verified publisher identity as an official agricultural government agency",
            )
        else:
            set_field("authority_level", "MEDIUM")
            set_field(
                "authority_evidence",
                "verified government-like publisher lacks sufficient agricultural agency evidence for HIGH",
            )
    elif row.get("source_category") == "university":
        if authority_row_has_verified_university_identity(row):
            set_field("publisher_type", "university")
            if row.get("publisher_domain_relevance") == "NON_AGRICULTURAL":
                set_field("authority_level", "LOW")
                set_field(
                    "authority_evidence",
                    "verified university identity is non-agricultural for this source",
                )
            else:
                set_field("authority_level", "HIGH")
                set_field("authority_evidence", "verified university source")
        else:
            set_field("source_category", "unknown")
            if not row.get("publisher_type"):
                set_field("publisher_type", "unknown")
            set_field("authority_level", "UNKNOWN")
            set_field(
                "authority_evidence",
                ".edu/university wording does not verify publisher identity as a university or research institution",
            )
    elif row.get("source_category") == "research_institute":
        if authority_row_has_verified_research_identity(row):
            set_field("publisher_type", "research_institute")
            if row.get("publisher_domain_relevance") == "NON_AGRICULTURAL":
                set_field("authority_level", "LOW")
                set_field(
                    "authority_evidence",
                    "verified research identity is non-agricultural for this source",
                )
            else:
                set_field("authority_level", "HIGH")
                set_field("authority_evidence", "verified research institute source")
        else:
            set_field("source_category", "unknown")
            if not row.get("publisher_type"):
                set_field("publisher_type", "unknown")
            set_field("authority_level", "UNKNOWN")
            set_field(
                "authority_evidence",
                "research/HIGH requires verified institutional publisher identity",
            )
    elif row.get("authority_level") == "HIGH" and row.get("source_category") in {
        "news_media",
        "commercial_agriculture",
        "blog_forum",
        "social_media",
        "unknown",
    }:
        if row.get("source_category") in {"blog_forum", "social_media"}:
            set_field("authority_level", "LOW")
            set_field("authority_evidence", f"{row.get('source_category')} source; capped below HIGH")
        elif row.get("source_category") == "news_media":
            set_field("authority_level", "LOW")
            set_field("authority_evidence", "news/media source; capped below HIGH")
        elif row.get("source_category") == "commercial_agriculture":
            set_field("authority_level", "MEDIUM")
            set_field("authority_evidence", "commercial agriculture source; capped below HIGH")
        else:
            set_field("authority_level", "UNKNOWN")
            set_field("authority_evidence", "authority cannot be determined")

    if changed:
        vetting_status, vetting_reason = authority_vetting_status(
            row,
            row.get("authority_level"),
            selection_bool(row.get("publisher_verified")),
        )
        row["vetting_status"] = vetting_status
        row["vetting_reason"] = vetting_reason

    return changed


def selection_row_text(row, fields):
    return normalize_text(
        " ".join(str(row.get(field) or "") for field in fields)
    )


def selection_base_metadata_text(row):
    return normalize_text(
        " ".join(
            _content_fit_text(_content_fit_parse_json(row.get(field)))
            for field in (
                "title",
                "snippet",
                "abstract",
                "subject",
                "subjects",
            )
        )
    )


def selection_json_list(value):
    return registry_json_list(value)


def selection_reference_values(row, field):
    return registry_values_for_field(row, field)


def selection_value_terms(field, value):
    value = str(value or "").strip()
    if not value:
        return ()
    if field == "crop_key":
        terms = list(_CONTENT_FIT_CROP_ALIASES.get(value, ()))
        if value in {
            "general_vegetable",
            "leafy_vegetable",
            "herb_vegetable",
            "short_cycle_vegetable",
        }:
            terms.extend(_CONTENT_FIT_GROUP_ALIASES)
        return tuple(term.lower() for term in terms if term)
    if field == "scenario":
        terms = list(_CONTENT_FIT_SCENARIO_TERMS.get(value, ()))
        terms.append(value.replace("_", " "))
        return tuple(term.lower() for term in terms if term)
    if field == "weather_variable":
        terms = list(_CONTENT_FIT_WEATHER_VARIABLE_TERMS.get(value, ()))
        terms.append(value.replace("_", " "))
        return tuple(term.lower() for term in terms if term)
    return (value.lower(),)


def selection_reference_value(reference, field):
    value = reference.get(field)
    if not value and field == "scenario":
        value = reference.get("weather_scenario")
    return str(value or "").strip()


def selection_reference_has_value_evidence(row, reference, field, value, metadata_text):
    if selection_reference_value(reference, field) != value:
        return False

    if field == "crop_key":
        return bool(reference.get("matched_crop_terms")) or has_any(
            metadata_text,
            selection_value_terms(field, value),
        )

    if field == "scenario":
        return bool(reference.get("matched_scenario_terms")) or has_any(
            metadata_text,
            selection_value_terms(field, value),
        )

    if field == "weather_variable":
        return bool(reference.get("matched_weather_variable_terms")) or has_any(
            metadata_text,
            selection_value_terms(field, value),
        )

    return True


def selection_row_has_value_evidence(row, field, value):
    value = str(value or "").strip()
    if not value:
        return False

    if field not in {"crop_key", "scenario", "weather_variable"}:
        return True

    metadata_text = selection_base_metadata_text(row)
    for reference in registry_references(row):
        if selection_reference_has_value_evidence(
            row,
            reference,
            field,
            value,
            metadata_text,
        ):
            return True

    matched_field_by_coverage_field = {
        "crop_key": "matched_crop_terms",
        "scenario": "matched_scenario_terms",
        "weather_variable": "matched_weather_variable_terms",
    }
    value_terms = selection_value_terms(field, value)
    if has_any(metadata_text, value_terms):
        return True

    matched_terms = _content_fit_terms_from_row(
        row,
        matched_field_by_coverage_field[field],
    )
    return bool(set(matched_terms).intersection(value_terms))


def selection_has_credible_evidence(row):
    evidence = selection_row_text(
        row,
        (
            "publisher_name",
            "publisher_type",
            "publisher_evidence",
            "authority_evidence",
            "source_category",
            "source_type",
            "discovery_channel",
            "verification_status",
        ),
    )
    if not evidence:
        return False
    return not has_any(evidence, SOURCE_SELECTION_BAD_EVIDENCE_MARKERS)


def selection_has_useful_agricultural_content(row):
    if row.get("content_fit") not in {"DIRECT", "SUPPORTING"}:
        return False

    if row.get("technical_relevance") in {"HIGH", "MEDIUM"}:
        return True

    if row.get("relevance_status") in {"direct_match", "supporting_match"}:
        return True

    return bool(
        row.get("matched_crop_terms_json")
        or row.get("matched_scenario_terms_json")
        or row.get("matched_action_terms_json")
    )


def selection_has_scholarly_evidence(row):
    source_type = str(row.get("source_type") or "").casefold()
    discovery_channel = str(row.get("discovery_channel") or "").casefold()
    evidence = selection_row_text(
        row,
        (
            "publisher_evidence",
            "authority_evidence",
            "verification_notes",
            "source_type",
            "discovery_channel",
        ),
    )
    return bool(
        row.get("doi")
        or source_type in SOURCE_SELECTION_SCHOLARLY_SOURCE_TYPES
        or discovery_channel == "scholarly"
        or "doi" in evidence
        or "crossref" in evidence
        or "scholarly" in evidence
    )


def selection_is_low_blog_or_social(row):
    source_category = row.get("source_category")
    publisher_type = row.get("publisher_type")
    return (
        row.get("authority_level") == "LOW"
        and (
            source_category in {"blog_forum", "social_media"}
            or publisher_type in {"blog_forum", "social_media"}
        )
    )


def selection_is_low_non_ag_commercial(row):
    if row.get("authority_level") != "LOW":
        return False
    if row.get("publisher_domain_relevance") != "NON_AGRICULTURAL":
        return False
    return row.get("publisher_type") in {
        "commercial",
        "general_publisher",
    } or row.get("source_category") in {
        "commercial_agriculture",
        "unknown",
    }


def selection_core_reason(row):
    if row.get("content_fit") not in {"DIRECT", "SUPPORTING"}:
        return ""
    if row.get("authority_level") != "HIGH":
        return ""
    if row.get("source_category") not in SOURCE_SELECTION_CORE_CATEGORIES:
        return ""
    if not selection_bool(row.get("publisher_verified")):
        return ""
    if not selection_has_credible_evidence(row):
        return ""
    if not selection_has_useful_agricultural_content(row):
        return ""

    source_category = row.get("source_category")
    if source_category == "government":
        return "verified government agricultural source with credible authority evidence"
    if source_category in {"university", "research_institute"}:
        return "verified university/research institute source with relevant technical content"
    if source_category == "international_organization":
        return "recognized international agricultural organization with relevant content"
    if source_category == "scholarly" and selection_has_scholarly_evidence(row):
        return "credible scholarly source with DOI/Crossref/source-type evidence and relevant agricultural content"

    return ""


def selection_supporting_reason(row):
    if row.get("content_fit") not in {"DIRECT", "SUPPORTING"}:
        return ""
    if row.get("authority_level") != "MEDIUM":
        return ""
    if not selection_has_useful_agricultural_content(row):
        return ""

    source_category = row.get("source_category")
    domain_relevance = row.get("publisher_domain_relevance") or "UNKNOWN"

    if source_category == "scholarly" and selection_has_scholarly_evidence(row):
        return "verified relevant scholarly source classified MEDIUM; usable as lower-weight supporting evidence"
    if source_category == "agricultural_extension":
        return "agricultural extension or technical organization classified MEDIUM"
    if source_category == "commercial_agriculture" and domain_relevance == "AGRICULTURAL":
        return "agriculture-specific technical/commercial source classified MEDIUM"
    if source_category == "news_media" and domain_relevance == "AGRICULTURAL":
        return "agriculture-focused professional/news source classified MEDIUM"

    if (
        source_category in SOURCE_SELECTION_SUPPORTING_CATEGORIES
        and domain_relevance == "AGRICULTURAL"
    ):
        return "agricultural technical source classified MEDIUM"

    return ""


def classify_source_tier(row):
    content_fit = row.get("content_fit")
    manual_decision = str(row.get("manual_decision") or "").strip().upper()

    if manual_decision == "DROP":
        return (
            "EXCLUDED",
            "manual_decision=DROP",
        )

    if manual_decision == "REVIEW":
        return (
            "MANUAL_REVIEW",
            "manual_decision=REVIEW",
        )

    if manual_decision == "KEEP":
        core_reason = selection_core_reason(row)
        if core_reason:
            return (
                "CORE",
                f"manual_decision=KEEP; {core_reason}",
            )
        if selection_has_useful_agricultural_content(row):
            return (
                "SUPPORTING",
                "manual_decision=KEEP; useful technical/agricultural content kept below CORE because authority evidence is not sufficient for CORE",
            )
        return (
            "MANUAL_REVIEW",
            "manual_decision=KEEP but automatic rules still lack useful technical/agricultural evidence",
        )

    if content_fit == "OFF_TOPIC":
        return (
            "EXCLUDED",
            "content_fit is OFF_TOPIC; source is not eligible for corpus use",
        )

    if selection_is_low_blog_or_social(row):
        return (
            "EXCLUDED",
            "LOW-authority blog/forum/social source is excluded by default",
        )

    if selection_is_low_non_ag_commercial(row):
        return (
            "EXCLUDED",
            "LOW-authority non-agricultural commercial source is excluded by default",
        )

    core_reason = selection_core_reason(row)
    if core_reason:
        return (
            "CORE",
            core_reason,
        )

    supporting_reason = selection_supporting_reason(row)
    if supporting_reason:
        return (
            "SUPPORTING",
            supporting_reason,
        )

    if content_fit in {"DIRECT", "SUPPORTING"}:
        verification_status = row.get("verification_status") or ""
        if verification_status == "ERROR":
            return (
                "MANUAL_REVIEW",
                "potentially useful source has verification ERROR; not automatically rejected",
            )
        return (
            "MANUAL_REVIEW",
            "potentially useful source lacks sufficient authority evidence for automatic corpus use",
        )

    return (
        "MANUAL_REVIEW",
        "source cannot be safely classified automatically",
    )


def apply_source_selection(row):
    source_tier, usage_reason = classify_source_tier(row)
    row["source_tier"] = source_tier
    row["usage_reason"] = usage_reason
    row["source_weight"] = SOURCE_TIER_WEIGHTS[source_tier]
    return row


def selection_blank_counts():
    return {
        "CORE": 0,
        "SUPPORTING": 0,
        "MANUAL_REVIEW": 0,
        "EXCLUDED": 0,
        "usable_count": 0,
    }


def selection_coverage_by_field(rows, field, required_values=None):
    values = set(required_values or [])
    row_values = []

    for row in rows:
        values_for_row = [
            value
            for value in selection_reference_values(row, field)
            if selection_row_has_value_evidence(row, field, value)
        ]
        row_values.append(values_for_row)
        values.update(values_for_row)

    coverage = {
        value: selection_blank_counts()
        for value in sorted(values)
        if value
    }

    for row, values_for_row in zip(rows, row_values):
        source_tier = row.get("source_tier") or "MANUAL_REVIEW"
        if source_tier not in VALID_SOURCE_TIERS:
            source_tier = "MANUAL_REVIEW"
        for value in values_for_row:
            if not value:
                continue
            coverage.setdefault(value, selection_blank_counts())
            coverage[value][source_tier] += 1
            if source_tier in {"CORE", "SUPPORTING"}:
                coverage[value]["usable_count"] += 1

    return dict(sorted(coverage.items()))


def selection_gaps(coverage):
    return [
        value
        for value, counts in coverage.items()
        if counts.get("CORE", 0) == 0
        and counts.get("SUPPORTING", 0) == 0
    ]


def selection_expected_coverage(rows):
    return {
        "by_crop_key": selection_coverage_by_field(
            rows,
            "crop_key",
            SOURCE_SELECTION_REQUIRED_CROP_KEYS,
        ),
        "by_scenario": selection_coverage_by_field(
            rows,
            "scenario",
            SOURCE_SELECTION_REQUIRED_SCENARIOS,
        ),
        "by_weather_variable": selection_coverage_by_field(
            rows,
            "weather_variable",
            SOURCE_SELECTION_REQUIRED_WEATHER_VARIABLES,
        ),
    }


def selection_expected_gaps(expected_coverage):
    return {
        "crop_key": selection_gaps(expected_coverage["by_crop_key"]),
        "scenario": selection_gaps(expected_coverage["by_scenario"]),
        "weather_variable": selection_gaps(expected_coverage["by_weather_variable"]),
    }


def selection_coverage_summary_audit(rows, summary):
    expected_coverage = selection_expected_coverage(rows)
    expected_gaps = selection_expected_gaps(expected_coverage)
    actual_coverage = summary.get("coverage", {})
    actual_gaps = actual_coverage.get(
        "gaps_when_core_and_supporting_are_zero",
        {},
    )
    issues = []

    coverage_keys = {
        "crop_key": "by_crop_key",
        "scenario": "by_scenario",
        "weather_variable": "by_weather_variable",
    }
    for label, coverage_key in coverage_keys.items():
        if actual_coverage.get(coverage_key) != expected_coverage[coverage_key]:
            issues.append({
                "type": "A4_2_COVERAGE_SUMMARY_MISMATCH",
                "field": label,
            })
        if actual_gaps.get(label, []) != expected_gaps[label]:
            issues.append({
                "type": "A4_2_COVERAGE_GAP_MISMATCH",
                "field": label,
                "expected": expected_gaps[label],
                "actual": actual_gaps.get(label, []),
            })

    return issues


def selection_count_by(rows, field):
    return dict(
        sorted(
            Counter(row.get(field) or "" for row in rows).items()
        )
    )


def selection_audit(rows):
    issues = []
    for row in rows:
        candidate_id = authority_candidate_key(row)
        source_tier = row.get("source_tier")
        source_weight = row.get("source_weight")

        if source_tier not in VALID_SOURCE_TIERS:
            issues.append({
                "type": "A4_2_INVALID_SOURCE_TIER",
                "candidate_id": candidate_id,
                "source_tier": source_tier,
            })
            continue

        expected_weight = SOURCE_TIER_WEIGHTS[source_tier]
        try:
            numeric_weight = float(source_weight)
        except (TypeError, ValueError):
            numeric_weight = None
        if numeric_weight != expected_weight:
            issues.append({
                "type": "A4_2_INVALID_SOURCE_WEIGHT",
                "candidate_id": candidate_id,
                "source_tier": source_tier,
                "source_weight": source_weight,
                "expected_source_weight": expected_weight,
            })

        if row.get("content_fit") == "OFF_TOPIC" and source_tier != "EXCLUDED":
            issues.append({
                "type": "A4_2_OFF_TOPIC_NOT_EXCLUDED",
                "candidate_id": candidate_id,
                "source_tier": source_tier,
            })

        if source_tier == "CORE" and row.get("authority_level") != "HIGH":
            issues.append({
                "type": "A4_2_CORE_WITHOUT_HIGH_AUTHORITY",
                "candidate_id": candidate_id,
                "authority_level": row.get("authority_level"),
            })

        if source_tier == "CORE" and not selection_has_credible_evidence(row):
            issues.append({
                "type": "A4_2_CORE_WITHOUT_CREDIBLE_EVIDENCE",
                "candidate_id": candidate_id,
            })

    return issues


def build_source_selection_summary(rows, audit_issues):
    authority_audit = authority_audit_rows(rows)
    expected_coverage = selection_expected_coverage(rows)
    crop_coverage = expected_coverage["by_crop_key"]
    scenario_coverage = expected_coverage["by_scenario"]
    weather_variable_coverage = expected_coverage["by_weather_variable"]
    tier_counts = selection_count_by(rows, "source_tier")

    coverage_gaps = selection_expected_gaps(expected_coverage)

    summary = {
        "generated_at": authority_now(),
        "stage": "A4.2",
        "status": "A4_2_SOURCE_SELECTION_READY" if not audit_issues else "A4_2_AUDIT_FAILED",
        "total_registry_rows": len(rows),
        "core_count": tier_counts.get("CORE", 0),
        "supporting_count": tier_counts.get("SUPPORTING", 0),
        "manual_review_count": tier_counts.get("MANUAL_REVIEW", 0),
        "excluded_count": tier_counts.get("EXCLUDED", 0),
        "by_source_tier": tier_counts,
        "by_content_fit": selection_count_by(rows, "content_fit"),
        "by_authority_level": selection_count_by(rows, "authority_level"),
        "by_source_category": selection_count_by(rows, "source_category"),
        "by_publisher_domain_relevance": selection_count_by(rows, "publisher_domain_relevance"),
        "coverage": {
            "by_crop_key": crop_coverage,
            "by_scenario": scenario_coverage,
            "by_weather_variable": weather_variable_coverage,
            "gaps_when_core_and_supporting_are_zero": coverage_gaps,
        },
        "audit": {
            "issue_count": len(audit_issues),
            "issues": audit_issues,
        },
        "authority_audit_warnings": {
            "suspicious_high_count": authority_audit["suspicious_high_count"],
            "high_by_source_category": authority_audit["high_by_source_category"],
            "high_by_publisher_domain_relevance": authority_audit["high_by_publisher_domain_relevance"],
            "suspicious_high_cases": authority_audit["suspicious_high_cases"],
        },
        "outputs": {
            "source_registry_jsonl": str(SOURCE_REGISTRY_JSONL),
            "source_registry_csv": str(SOURCE_REGISTRY_CSV),
            "source_selection_summary_json": str(SOURCE_SELECTION_SUMMARY_JSON),
        },
    }
    coverage_audit_issues = selection_coverage_summary_audit(rows, summary)
    if coverage_audit_issues:
        summary["audit"]["issues"].extend(coverage_audit_issues)
        summary["audit"]["issue_count"] = len(summary["audit"]["issues"])
        summary["status"] = "A4_2_AUDIT_FAILED"
    return summary


def print_source_selection_summary(summary):
    print("=" * 80)
    print("AGRI RAG - A4.2 SOURCE SELECTION")
    print("=" * 80)
    print(f"Status                 : {summary['status']}")
    print(f"Registry rows          : {summary['total_registry_rows']}")
    print(f"CORE                   : {summary['core_count']}")
    print(f"SUPPORTING             : {summary['supporting_count']}")
    print(f"MANUAL_REVIEW          : {summary['manual_review_count']}")
    print(f"EXCLUDED               : {summary['excluded_count']}")
    print(f"Audit issues           : {summary['audit']['issue_count']}")
    print(f"Authority warnings     : {summary['authority_audit_warnings']['suspicious_high_count']}")
    print(f"Manual queue size      : {summary.get('manual_review_queue_size', 0)}")

    gaps = summary["coverage"]["gaps_when_core_and_supporting_are_zero"]
    print()
    print("Coverage gaps where CORE == 0 and SUPPORTING == 0:")
    for label in ("crop_key", "scenario", "weather_variable"):
        values = gaps[label]
        print(f"  {label:<16}: {', '.join(values) if values else 'none'}")


def manual_review_authority_warning(row):
    source_category = row.get("source_category") or "unknown"
    domain_relevance = row.get("publisher_domain_relevance") or "UNKNOWN"

    if (
        row.get("authority_level") == "HIGH"
        and source_category in {"university", "research_institute"}
        and not selection_bool(row.get("publisher_verified"))
    ):
        return "HIGH university/research authority lacks verified institutional identity"

    if row.get("authority_level") == "HIGH" and domain_relevance == "UNKNOWN":
        return "HIGH authority has UNKNOWN publisher_domain_relevance; inspect publisher evidence"

    if row.get("verification_status") == "ERROR":
        return "metadata verification ERROR; source requires manual authority review"

    return ""


def manual_review_row_touches_gap(row, coverage_gaps):
    scenario_values = set(registry_values_for_field(row, "scenario"))
    variable_values = set(registry_values_for_field(row, "weather_variable"))
    return bool(
        scenario_values.intersection(coverage_gaps.get("scenario", []))
        or variable_values.intersection(coverage_gaps.get("weather_variable", []))
    )


def manual_review_priority(row, coverage_gaps):
    priority1 = row.get("source_category") in MANUAL_REVIEW_PRIORITY1_CATEGORIES
    priority2 = (
        row.get("content_fit") == "DIRECT"
        or manual_review_row_touches_gap(row, coverage_gaps)
    )
    priority3 = (
        row.get("authority_level") == "MEDIUM"
        or selection_bool(row.get("publisher_verified"))
    )

    if priority1:
        label = "P1"
        rank = 1
    elif priority2:
        label = "P2"
        rank = 2
    elif priority3:
        label = "P3"
        rank = 3
    else:
        label = "P4"
        rank = 4

    return (
        label,
        (
            rank,
            -int(priority2),
            -int(priority3),
            str(row.get("source_domain") or ""),
            str(row.get("title") or ""),
            authority_candidate_key(row),
        ),
    )


def build_manual_review_queue(rows, coverage_gaps):
    queue_rows = []
    for row in rows:
        if row.get("source_tier") != "MANUAL_REVIEW":
            continue
        if row.get("content_fit") not in {"DIRECT", "SUPPORTING"}:
            continue

        review_priority, sort_key = manual_review_priority(row, coverage_gaps)
        queue_rows.append(
            (
                sort_key,
                {
                    "review_priority": review_priority,
                    "title": row.get("title") or "",
                    "url": row.get("url") or row.get("canonical_url") or "",
                    "source_domain": row.get("source_domain") or "",
                    "source_category": row.get("source_category") or "",
                    "content_fit": row.get("content_fit") or "",
                    "authority_level": row.get("authority_level") or "",
                    "publisher_name": row.get("publisher_name") or "",
                    "publisher_verified": authority_csv_value(row.get("publisher_verified")),
                    "verification_status": row.get("verification_status") or "",
                    "authority_evidence": row.get("authority_evidence") or "",
                    "authority_warning": manual_review_authority_warning(row),
                    "crop_keys": " | ".join(registry_values_for_field(row, "crop_key")),
                    "scenarios": " | ".join(registry_values_for_field(row, "scenario")),
                    "weather_variables": " | ".join(registry_values_for_field(row, "weather_variable")),
                    "manual_decision": row.get("manual_decision") or "",
                    "manual_note": row.get("manual_note") or "",
                },
            )
        )

    return [
        row
        for _, row in sorted(queue_rows, key=lambda item: item[0])
    ]


def write_manual_review_queue(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=MANUAL_REVIEW_QUEUE_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def run_source_selection(args):
    try:
        rows = authority_read_jsonl(args.registry)
    except (FileNotFoundError, ValueError) as error:
        print(f"A4.2 ERROR: {error}", file=sys.stderr)
        raise SystemExit(2) from error

    assert_authority_regressions()
    assert_content_fit_regressions()
    assert_source_selection_regressions()

    for row in rows:
        refresh_registry_provenance(row)
        normalize_authority_classification(row)
        apply_source_selection(row)

    audit_issues = selection_audit(rows)
    summary = build_source_selection_summary(rows, audit_issues)
    manual_review_queue = build_manual_review_queue(
        rows,
        summary["coverage"]["gaps_when_core_and_supporting_are_zero"],
    )
    summary["outputs"] = {
        "source_registry_jsonl": str(args.registry),
        "source_registry_csv": str(args.csv),
        "source_selection_summary_json": str(args.selection_summary),
        "manual_review_queue_csv": str(args.manual_review_queue),
    }
    summary["manual_review_queue_size"] = len(manual_review_queue)

    authority_write_jsonl(args.registry, rows)
    authority_write_csv(args.csv, rows)
    write_manual_review_queue(args.manual_review_queue, manual_review_queue)
    authority_write_json(args.selection_summary, summary)

    print_source_selection_summary(summary)
    print()
    print(f"Registry JSONL         : {args.registry}")
    print(f"Registry CSV           : {args.csv}")
    print(f"Selection summary JSON : {args.selection_summary}")
    print(f"Manual review queue    : {args.manual_review_queue}")

    if audit_issues:
        raise SystemExit(2)


PROVENANCE_SYNC_FIELDS = {
    "crop_key": "crop_keys_json",
    "scenario": "scenarios_json",
    "weather_variable": "weather_variables_json",
    "action": "actions_json",
    "discovery_round": "discovery_rounds_json",
    "query_family": "query_families_json",
}

NEW_ROW_AUTHORITY_DEFAULTS = {
    "publisher_name": "",
    "publisher_type": "unknown",
    "publisher_verified": False,
    "publisher_evidence": "",
    "publisher_domain_relevance": "UNKNOWN",
    "authority_evidence": "",
    "verification_status": "",
    "verification_notes": "",
}


def sync_normalized_key(value):
    value = str(value or "").strip()
    if not value:
        return ""
    parts = urlsplit(value)
    if parts.scheme and parts.netloc:
        path = parts.path.rstrip("/") or "/"
        return f"{parts.scheme.casefold()}://{parts.netloc.casefold()}{path}"
    return value


def sync_source_keys(row):
    keys = []
    for field in (
        "canonical_url",
        "candidate_id",
        "url",
    ):
        key = sync_normalized_key(
            row.get(field)
        )
        if key and key not in keys:
            keys.append(key)
    return keys


def sync_index_existing_rows(rows):
    index = {}
    for row_index, row in enumerate(rows):
        for key in sync_source_keys(row):
            index.setdefault(
                key,
                row_index,
            )
    return index


def sync_json_values(row, json_field, values):
    existing_values = [
        value
        for value in registry_json_list(row.get(json_field))
        if not isinstance(value, dict)
    ]
    before = list(existing_values)
    for value in values:
        registry_append_unique(
            existing_values,
            value,
        )
    row[json_field] = json_field_value(
        existing_values
    )
    return existing_values != before


def sync_reference_key(reference):
    return json.dumps(
        reference,
        ensure_ascii=False,
        sort_keys=True,
    )


def sync_merge_query_references(row, candidate):
    references = registry_references(row)
    seen = {
        sync_reference_key(reference)
        for reference in references
    }
    changed = False

    for reference in candidate.get("query_references", []) or []:
        if not isinstance(reference, dict):
            continue
        key = sync_reference_key(reference)
        if key in seen:
            continue
        references.append(reference)
        seen.add(key)
        changed = True

    if changed:
        row["query_references_json"] = json.dumps(
            references,
            ensure_ascii=False,
            sort_keys=True,
        )

    return changed


def sync_merge_candidate_provenance(row, candidate):
    changed = sync_merge_query_references(
        row,
        candidate,
    )

    for field, json_field in PROVENANCE_SYNC_FIELDS.items():
        if sync_json_values(
            row,
            json_field,
            candidate_reference_values(
                candidate,
                field,
            ),
        ):
            changed = True

    for singular_field in (
        "crop_key",
        "crop_scope",
        "scenario",
        "weather_variable",
        "action",
    ):
        if not row.get(singular_field) and candidate.get(singular_field):
            row[singular_field] = candidate.get(singular_field)
            changed = True

    before_refresh = {
        field: row.get(field)
        for field in (
            "crop_keys_json",
            "scenarios_json",
            "weather_variables_json",
            "weather_hazards_json",
            "actions_json",
            "discovery_rounds_json",
            "query_families_json",
            "matched_crop_terms_json",
            "matched_scenario_terms_json",
            "matched_weather_variable_terms_json",
            "matched_action_terms_json",
        )
    }
    refresh_registry_provenance(row)
    after_refresh = {
        field: row.get(field)
        for field in before_refresh
    }
    return changed or before_refresh != after_refresh


def sync_new_registry_row(candidate):
    row = build_registry_row(
        candidate
    )
    for field, value in NEW_ROW_AUTHORITY_DEFAULTS.items():
        row.setdefault(
            field,
            value,
        )
    row.setdefault(
        "manual_decision",
        "",
    )
    row.setdefault(
        "manual_note",
        "",
    )
    refresh_registry_provenance(row)
    normalize_authority_classification(row)
    apply_source_selection(row)
    return row


def build_sync_summary(
    *,
    candidates,
    existing_rows,
    existing_matched,
    new_rows_added,
    provenance_updated,
    final_rows,
    registry_jsonl,
    registry_csv,
    summary_json,
):
    return {
        "generated_at": utc_now(),
        "stage": "A4",
        "mode": "sync_candidates",
        "a3_candidates": len(candidates),
        "existing_a4_rows": existing_rows,
        "existing_matched": existing_matched,
        "new_rows_added": new_rows_added,
        "provenance_updated": provenance_updated,
        "final_a4_rows": len(final_rows),
        "outputs": {
            "source_registry_jsonl": str(registry_jsonl),
            "source_registry_csv": str(registry_csv),
            "source_vetting_summary_json": str(summary_json),
        },
    }


def print_sync_summary(summary):
    print("=" * 80)
    print("AGRI RAG - A4 INCREMENTAL CANDIDATE SYNC")
    print("=" * 80)
    print(f"A3 candidates       : {summary['a3_candidates']}")
    print(f"Existing A4 rows    : {summary['existing_a4_rows']}")
    print(f"Existing matched    : {summary['existing_matched']}")
    print(f"New rows added      : {summary['new_rows_added']}")
    print(f"Provenance updated  : {summary['provenance_updated']}")
    print(f"Final A4 rows       : {summary['final_a4_rows']}")


def run_sync_candidates(args):
    try:
        candidates = load_jsonl(args.input)
    except (FileNotFoundError, ValueError) as error:
        print(f"A4 sync ERROR: {error}", file=sys.stderr)
        raise SystemExit(2) from error

    try:
        rows = authority_read_jsonl(args.registry)
    except (FileNotFoundError, ValueError) as error:
        print(f"A4 sync ERROR: {error}", file=sys.stderr)
        raise SystemExit(2) from error

    assert_authority_regressions()
    assert_content_fit_regressions()

    existing_row_count = len(rows)
    row_index = sync_index_existing_rows(
        rows
    )
    existing_matched_keys = set()
    new_rows_added = 0
    provenance_updated = 0

    for candidate in candidates:
        matched_index = None
        for key in sync_source_keys(candidate):
            if key in row_index:
                matched_index = row_index[key]
                existing_matched_keys.add(matched_index)
                break

        if matched_index is None:
            new_row = sync_new_registry_row(
                candidate
            )
            rows.append(new_row)
            new_index = len(rows) - 1
            for key in sync_source_keys(new_row):
                row_index.setdefault(
                    key,
                    new_index,
                )
            new_rows_added += 1
            continue

        if sync_merge_candidate_provenance(
            rows[matched_index],
            candidate,
        ):
            provenance_updated += 1

    summary = build_sync_summary(
        candidates=candidates,
        existing_rows=existing_row_count,
        existing_matched=len(existing_matched_keys),
        new_rows_added=new_rows_added,
        provenance_updated=provenance_updated,
        final_rows=rows,
        registry_jsonl=args.registry,
        registry_csv=args.csv,
        summary_json=args.summary,
    )

    authority_write_jsonl(
        args.registry,
        rows,
    )
    authority_write_csv(
        args.csv,
        rows,
    )
    authority_write_json(
        args.summary,
        summary,
    )

    print_sync_summary(
        summary
    )
    print()
    print(f"Registry JSONL      : {args.registry}")
    print(f"Registry CSV        : {args.csv}")
    print(f"Sync summary JSON   : {args.summary}")


def main():
    configure_stdout()
    args = parse_args()

    selected_modes = sum(
        bool(value)
        for value in (
            args.enrich_authority,
            args.select_sources,
            args.recompute_content_fit,
            args.sync_candidates,
        )
    )
    if selected_modes > 1:
        raise SystemExit(
            "--enrich-authority, --select-sources, --recompute-content-fit, and --sync-candidates cannot be used together."
        )

    if args.sync_candidates:
        run_sync_candidates(args)
        return

    if args.recompute_content_fit:
        run_recompute_content_fit(args)
        return

    if args.select_sources:
        run_source_selection(args)
        return

    if args.enrich_authority:
        if args.limit < 1:
            raise SystemExit("--limit must be at least 1.")
        authority_enrich_registry(args)
        return

    run_normal_a4(args)


if __name__ == "__main__":
    main()
