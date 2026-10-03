import argparse
import csv
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from . import corpus_collection as a5


PROJECT_ROOT = Path(__file__).resolve().parents[2]

ARCHIVE_DOCUMENTS_JSONL = (
    PROJECT_ROOT / "data" / "agri_rag" / "archive" / "archive_documents.jsonl"
)
SOURCE_REGISTRY_JSONL = (
    PROJECT_ROOT / "data" / "agri_rag" / "vetting" / "source_registry.jsonl"
)

PROFILE_DIR = PROJECT_ROOT / "data" / "agri_rag" / "profile"
TRUSTED_DATASET_JSONL = PROFILE_DIR / "trusted_dataset.jsonl"
EXTENDED_DATASET_JSONL = PROFILE_DIR / "extended_dataset.jsonl"
FULL_ARCHIVE_DATASET_JSONL = PROFILE_DIR / "full_archive_dataset.jsonl"
PROFILE_SUMMARY_JSON = PROFILE_DIR / "archive_profile_summary.json"
PROFILE_BY_DOMAIN_CSV = PROFILE_DIR / "archive_profile_by_domain.csv"
PROFILE_BY_CROP_CSV = PROFILE_DIR / "archive_profile_by_crop.csv"
PROFILE_BY_SCENARIO_CSV = PROFILE_DIR / "archive_profile_by_scenario.csv"
PROFILE_BY_WEATHER_VARIABLE_CSV = (
    PROFILE_DIR / "archive_profile_by_weather_variable.csv"
)
PROFILE_BY_ACTION_CSV = PROFILE_DIR / "archive_profile_by_action.csv"
PROFILE_DOCUMENTS_CSV = PROFILE_DIR / "archive_profile_documents.csv"

SOURCE_TIERS = ("CORE", "SUPPORTING", "MANUAL_REVIEW", "EXCLUDED")
CONTENT_FITS = ("DIRECT", "SUPPORTING", "OFF_TOPIC")
AUTHORITY_LEVELS = ("HIGH", "MEDIUM", "LOW", "UNKNOWN")
SOURCE_CATEGORIES = (
    "government",
    "agricultural_extension",
    "university",
    "research_institute",
    "scholarly",
    "news_media",
    "commercial_agriculture",
    "blog_forum",
    "social_media",
    "unknown",
    "others",
)

EXPECTED_CROPS = ("cai_xanh", "cai_cuc", "ngo", "rau_muong", "xa_lach")
EXPECTED_SCENARIOS = (
    "heavy_rain",
    "prolonged_rain",
    "post_rain",
    "waterlogging",
    "wet_soil",
    "dry_spell",
    "hot_weather",
    "heatwave",
    "strong_sun",
    "hot_dry_wind",
    "high_humidity",
    "leaf_wetness",
    "strong_wind",
    "storm_typhoon",
    "drought",
    "cold_weather",
    "weather_change",
    "rainy_season",
)
EXPECTED_WEATHER_VARIABLES = (
    "air_temperature",
    "rainfall",
    "relative_humidity",
    "wind_speed",
    "wind_gust",
    "solar_radiation_or_sunlight",
    "soil_moisture",
    "evapotranspiration_et0",
)
EXPECTED_ACTIONS = (
    "irrigation",
    "fertilization",
    "spraying",
    "planting",
    "drainage",
    "crop_protection",
    "recovery",
)
ACTION_ALIASES = {
    "spraying": {"spraying", "spray_window", "spray", "pesticide_application"},
    "recovery": {"recovery", "storm_recovery", "plant_recovery"},
}

SHORT_DOCUMENT_WORDS = 200
VERY_LONG_DOCUMENT_WORDS = 10000
DOMAIN_EXCESSIVE_FRACTION = 0.20


def configure_stdout():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def read_jsonl(path):
    return a5.read_jsonl(path)


def write_jsonl(path, rows):
    a5.write_jsonl(path, rows)


def write_json(path, payload):
    a5.write_json(path, payload)


def write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def stable_unique(values):
    return a5.stable_unique(values)


def repo_path(path):
    return a5.repo_path(path)


def resolve_project_path(path_value):
    path = Path(str(path_value or ""))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def parse_list_value(row, field):
    values = []
    singular = row.get(field)
    if singular not in (None, ""):
        values.append(str(singular).strip())

    plural = f"{field}s"
    json_field = f"{plural}_json"
    for source_field in (plural, json_field):
        raw = row.get(source_field)
        for value in a5.parse_json_list(raw):
            if not isinstance(value, dict):
                values.append(str(value).strip())

    return stable_unique(values)


def profile_values(row, field):
    aggregate_field = {
        "crop_key": "crop_keys",
        "scenario": "scenarios",
        "weather_variable": "weather_variables",
        "action": "actions",
    }.get(field)
    values = []
    if aggregate_field and isinstance(row.get(aggregate_field), list):
        values.extend(row.get(aggregate_field) or [])
    values.extend(parse_list_value(row, field))
    return stable_unique(values)


def source_domain(row):
    for field in ("final_url", "canonical_url", "original_url", "url"):
        url = row.get(field) or ""
        domain = urlsplit(url).netloc.casefold()
        if domain:
            return domain[4:] if domain.startswith("www.") else domain
    return ""


def normalized_category(value):
    category = str(value or "unknown").strip() or "unknown"
    return category if category in SOURCE_CATEGORIES[:-1] else "others"


def canonical_success_documents(archive_rows):
    rows = []
    for row in archive_rows:
        if row.get("extraction_status") != "SUCCESS":
            continue
        if row.get("duplicate_of"):
            continue
        rows.append(row)
    return rows


def read_clean_text(row):
    clean_path = resolve_project_path(row.get("clean_path"))
    text = clean_path.read_text(encoding="utf-8")
    return text, clean_path


def quality_flags(row, word_count):
    flags = []
    if word_count < SHORT_DOCUMENT_WORDS:
        flags.append("SHORT_DOCUMENT")
    if word_count > VERY_LONG_DOCUMENT_WORDS:
        flags.append("VERY_LONG_DOCUMENT")
    authority = row.get("authority_level") or "UNKNOWN"
    if authority == "LOW":
        flags.append("LOW_AUTHORITY")
    if authority in {"", "UNKNOWN"}:
        flags.append("UNKNOWN_AUTHORITY")
    if row.get("content_fit") == "OFF_TOPIC":
        flags.append("OFF_TOPIC_ARCHIVE")
    category = normalized_category(row.get("source_category"))
    if category == "commercial_agriculture":
        flags.append("COMMERCIAL_SOURCE")
    if category == "news_media":
        flags.append("NEWS_SOURCE")
    if category == "social_media":
        flags.append("SOCIAL_SOURCE")
    return flags


def profiled_document(row):
    text, clean_path = read_clean_text(row)
    words = a5.word_count(text)
    crops = profile_values(row, "crop_key")
    scenarios = profile_values(row, "scenario")
    variables = profile_values(row, "weather_variable")
    actions = profile_values(row, "action")
    actions = normalize_actions(actions)
    return {
        "source_id": row.get("source_id") or a5.source_id(row),
        "canonical_url": row.get("canonical_url") or row.get("final_url") or "",
        "final_url": row.get("final_url") or "",
        "title": row.get("title") or "",
        "clean_path": repo_path(clean_path),
        "source_domain": source_domain(row),
        "source_tier": row.get("source_tier") or "",
        "content_fit": row.get("content_fit") or "",
        "authority_level": row.get("authority_level") or "UNKNOWN",
        "source_category": normalized_category(row.get("source_category")),
        "publisher_name": row.get("publisher_name") or "",
        "language": row.get("language") or "",
        "word_count": words,
        "character_count": len(text),
        "crop_keys": crops,
        "scenarios": scenarios,
        "weather_variables": variables,
        "actions": actions,
        "quality_flags": quality_flags(row, words),
    }


def merge_a4_metadata(archive_row, source_row):
    if not source_row:
        return dict(archive_row)
    merged = dict(archive_row)
    for field in (
        "source_tier",
        "source_weight",
        "vetting_status",
        "content_fit",
        "authority_level",
        "source_category",
        "publisher_name",
        "publisher_verified",
        "language",
        "crop_key",
        "scenario",
        "weather_variable",
        "action",
        "crop_keys_json",
        "scenarios_json",
        "weather_variables_json",
        "weather_hazards_json",
        "actions_json",
        "query_references_json",
    ):
        if source_row.get(field) not in (None, ""):
            merged[field] = source_row[field]
    return merged


def normalize_actions(actions):
    values = set(actions or [])
    for canonical, aliases in ACTION_ALIASES.items():
        if values.intersection(aliases):
            values.add(canonical)
    return stable_unique(values)


def distribution(rows, field, expected_values=()):
    counts = {value: {"document_count": 0, "word_count": 0} for value in expected_values}
    for row in rows:
        values = row.get(field)
        if isinstance(values, list):
            items = values or ["NONE"]
        else:
            items = [str(values or "UNKNOWN")]
        for value in items:
            key = str(value or "UNKNOWN")
            counts.setdefault(key, {"document_count": 0, "word_count": 0})
            counts[key]["document_count"] += 1
            counts[key]["word_count"] += int(row.get("word_count") or 0)
    return dict(sorted(counts.items()))


def coverage_rows(rows, values, field):
    output = []
    for value in values:
        matched = [row for row in rows if value in (row.get(field) or [])]
        output.append(
            {
                "value": value,
                "document_count": len(matched),
                "word_count": sum(int(row.get("word_count") or 0) for row in matched),
                "source_tier_distribution": dict(
                    sorted(Counter(row.get("source_tier") or "UNKNOWN" for row in matched).items())
                ),
                "authority_distribution": dict(
                    sorted(Counter(row.get("authority_level") or "UNKNOWN" for row in matched).items())
                ),
            }
        )
    return output


def coverage_map(rows, values, field):
    return {row["value"]: row for row in coverage_rows(rows, values, field)}


def coverage_gaps(rows):
    return {
        "crop": [
            value
            for value in EXPECTED_CROPS
            if not any(value in (row.get("crop_keys") or []) for row in rows)
        ],
        "scenario": [
            value
            for value in EXPECTED_SCENARIOS
            if not any(value in (row.get("scenarios") or []) for row in rows)
        ],
        "weather_variable": [
            value
            for value in EXPECTED_WEATHER_VARIABLES
            if not any(value in (row.get("weather_variables") or []) for row in rows)
        ],
        "action": [
            value
            for value in EXPECTED_ACTIONS
            if not any(value in (row.get("actions") or []) for row in rows)
        ],
    }


def dataset_summary(rows):
    return {
        "documents": len(rows),
        "words": sum(int(row.get("word_count") or 0) for row in rows),
        "coverage_gaps": coverage_gaps(rows),
    }


def trusted_dataset(rows):
    return [row for row in rows if row.get("source_tier") in {"CORE", "SUPPORTING"}]


def extended_dataset(rows):
    output = []
    for row in rows:
        if row.get("source_tier") in {"CORE", "SUPPORTING"}:
            output.append(row)
            continue
        if (
            row.get("source_tier") == "MANUAL_REVIEW"
            and row.get("content_fit") in {"DIRECT", "SUPPORTING"}
            and row.get("authority_level") in {"HIGH", "MEDIUM"}
        ):
            output.append(row)
    return output


def manifest_row(row, dataset_name):
    return {
        "dataset": dataset_name,
        "source_id": row["source_id"],
        "canonical_url": row["canonical_url"],
        "final_url": row["final_url"],
        "title": row["title"],
        "clean_path": row["clean_path"],
        "source_domain": row["source_domain"],
        "source_tier": row["source_tier"],
        "content_fit": row["content_fit"],
        "authority_level": row["authority_level"],
        "source_category": row["source_category"],
        "publisher_name": row["publisher_name"],
        "language": row["language"],
        "word_count": row["word_count"],
        "character_count": row["character_count"],
        "crop_keys": row["crop_keys"],
        "scenarios": row["scenarios"],
        "weather_variables": row["weather_variables"],
        "actions": row["actions"],
        "quality_flags": row["quality_flags"],
    }


def length_profile(rows):
    words = sorted(int(row.get("word_count") or 0) for row in rows)
    if not words:
        return {
            "minimum_words": 0,
            "maximum_words": 0,
            "median_words": 0,
            "mean_words": 0,
            "p25_words": 0,
            "p75_words": 0,
            "p90_words": 0,
            "buckets": {},
        }
    return {
        "minimum_words": min(words),
        "maximum_words": max(words),
        "median_words": round(statistics.median(words), 2),
        "mean_words": round(statistics.mean(words), 2),
        "p25_words": percentile(words, 25),
        "p75_words": percentile(words, 75),
        "p90_words": percentile(words, 90),
        "buckets": {
            "<200": sum(1 for word_count in words if word_count < 200),
            "200-500": sum(1 for word_count in words if 200 <= word_count < 500),
            "500-1000": sum(1 for word_count in words if 500 <= word_count < 1000),
            "1000-3000": sum(1 for word_count in words if 1000 <= word_count < 3000),
            "3000-5000": sum(1 for word_count in words if 3000 <= word_count < 5000),
            ">5000": sum(1 for word_count in words if word_count > 5000),
        },
    }


def percentile(sorted_values, percentage):
    if not sorted_values:
        return 0
    if len(sorted_values) == 1:
        return sorted_values[0]
    index = (len(sorted_values) - 1) * (percentage / 100)
    lower = int(index)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = index - lower
    return round(sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * fraction, 2)


def aggregate_by_single(rows, field, expected_values=()):
    values = list(expected_values)
    buckets = {
        value: {
            "value": value,
            "document_count": 0,
            "word_count": 0,
        }
        for value in values
    }
    for row in rows:
        value = row.get(field) or "UNKNOWN"
        if field == "source_category":
            value = normalized_category(value)
        buckets.setdefault(
            value,
            {"value": value, "document_count": 0, "word_count": 0},
        )
        buckets[value]["document_count"] += 1
        buckets[value]["word_count"] += int(row.get("word_count") or 0)
    return list(buckets.values())


def aggregate_by_list(rows, field, expected_values=()):
    buckets = {
        value: {
            "value": value,
            "document_count": 0,
            "word_count": 0,
            "source_tier_distribution_json": "{}",
            "authority_distribution_json": "{}",
        }
        for value in expected_values
    }
    matched_rows = defaultdict(list)
    for row in rows:
        for value in row.get(field) or []:
            matched_rows[value].append(row)
            buckets.setdefault(
                value,
                {
                    "value": value,
                    "document_count": 0,
                    "word_count": 0,
                    "source_tier_distribution_json": "{}",
                    "authority_distribution_json": "{}",
                },
            )
    for value, matched in matched_rows.items():
        buckets[value]["document_count"] = len(matched)
        buckets[value]["word_count"] = sum(int(row.get("word_count") or 0) for row in matched)
        buckets[value]["source_tier_distribution_json"] = json.dumps(
            dict(sorted(Counter(row.get("source_tier") or "UNKNOWN" for row in matched).items())),
            ensure_ascii=False,
            sort_keys=True,
        )
        buckets[value]["authority_distribution_json"] = json.dumps(
            dict(sorted(Counter(row.get("authority_level") or "UNKNOWN" for row in matched).items())),
            ensure_ascii=False,
            sort_keys=True,
        )
    return sorted(buckets.values(), key=lambda item: item["value"])


def domain_rows(rows):
    buckets = defaultdict(list)
    for row in rows:
        buckets[row.get("source_domain") or "UNKNOWN"].append(row)
    output = []
    total_docs = len(rows) or 1
    for domain, matched in buckets.items():
        document_count = len(matched)
        output.append(
            {
                "source_domain": domain,
                "document_count": document_count,
                "word_count": sum(int(row.get("word_count") or 0) for row in matched),
                "document_fraction": round(document_count / total_docs, 4),
                "excessive_concentration": document_count / total_docs
                >= DOMAIN_EXCESSIVE_FRACTION,
                "source_category_distribution_json": json.dumps(
                    dict(sorted(Counter(row.get("source_category") or "unknown" for row in matched).items())),
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                "publisher_distribution_json": json.dumps(
                    dict(sorted(Counter(row.get("publisher_name") or "UNKNOWN" for row in matched).items())),
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            }
        )
    return sorted(output, key=lambda item: (-item["document_count"], item["source_domain"]))


def document_csv_rows(rows):
    output = []
    for row in rows:
        output.append(
            {
                "source_id": row["source_id"],
                "title": row["title"],
                "canonical_url": row["canonical_url"],
                "clean_path": row["clean_path"],
                "source_domain": row["source_domain"],
                "source_tier": row["source_tier"],
                "content_fit": row["content_fit"],
                "authority_level": row["authority_level"],
                "source_category": row["source_category"],
                "publisher_name": row["publisher_name"],
                "language": row["language"],
                "word_count": row["word_count"],
                "character_count": row["character_count"],
                "quality_flags": "|".join(row["quality_flags"]),
                "crop_keys": "|".join(row["crop_keys"]),
                "scenarios": "|".join(row["scenarios"]),
                "weather_variables": "|".join(row["weather_variables"]),
                "actions": "|".join(row["actions"]),
            }
        )
    return output


def build_profile(archive_path, registry_path):
    archive_rows = read_jsonl(archive_path)
    source_rows = read_jsonl(registry_path)
    source_ids = {row.get("source_id") or row.get("candidate_id") for row in source_rows}
    source_index = {
        row.get("source_id") or row.get("candidate_id") or a5.source_id(row): row
        for row in source_rows
    }
    success_rows = canonical_success_documents(archive_rows)
    profiled_rows = [
        profiled_document(
            merge_a4_metadata(
                row,
                source_index.get(row.get("source_id") or row.get("candidate_id")),
            )
        )
        for row in success_rows
    ]
    profiled_rows.sort(key=lambda row: row["source_id"])

    trusted_rows = trusted_dataset(profiled_rows)
    extended_rows = extended_dataset(profiled_rows)
    full_rows = list(profiled_rows)
    domains = domain_rows(full_rows)
    top_domains_by_count = domains[:30]
    top_domains_by_words = sorted(domains, key=lambda item: (-item["word_count"], item["source_domain"]))[:30]
    short_docs = [
        row for row in full_rows if "SHORT_DOCUMENT" in row["quality_flags"]
    ]
    very_long_docs = [
        row for row in full_rows if "VERY_LONG_DOCUMENT" in row["quality_flags"]
    ]

    summary = {
        "generated_at": a5.utc_now(),
        "stage": "A5C",
        "input_archive_documents": str(archive_path),
        "input_source_registry": str(registry_path),
        "archive_rows": len(archive_rows),
        "source_registry_rows": len(source_rows),
        "source_registry_source_ids": len(source_ids),
        "canonical_success_documents": len(full_rows),
        "total_words": sum(int(row.get("word_count") or 0) for row in full_rows),
        "datasets": {
            "trusted_dataset": dataset_summary(trusted_rows),
            "extended_dataset": dataset_summary(extended_rows),
            "full_archive_dataset": dataset_summary(full_rows),
        },
        "distributions": {
            "source_tier": distribution(full_rows, "source_tier", SOURCE_TIERS),
            "content_fit": distribution(full_rows, "content_fit", CONTENT_FITS),
            "authority_level": distribution(full_rows, "authority_level", AUTHORITY_LEVELS),
            "source_category": distribution(full_rows, "source_category", SOURCE_CATEGORIES),
            "crop_key": coverage_map(full_rows, EXPECTED_CROPS, "crop_keys"),
            "scenario": coverage_map(full_rows, EXPECTED_SCENARIOS, "scenarios"),
            "weather_variable": coverage_map(
                full_rows, EXPECTED_WEATHER_VARIABLES, "weather_variables"
            ),
            "action": coverage_map(full_rows, EXPECTED_ACTIONS, "actions"),
            "language": distribution(full_rows, "language"),
        },
        "length_profile": length_profile(full_rows),
        "suspiciously_short_documents": [
            {
                "source_id": row["source_id"],
                "word_count": row["word_count"],
                "title": row["title"],
                "canonical_url": row["canonical_url"],
            }
            for row in short_docs
        ],
        "very_long_documents": [
            {
                "source_id": row["source_id"],
                "word_count": row["word_count"],
                "title": row["title"],
                "canonical_url": row["canonical_url"],
            }
            for row in very_long_docs
        ],
        "domain_concentration": {
            "top_30_by_document_count": top_domains_by_count,
            "top_30_by_word_count": top_domains_by_words,
            "excessive_domain_fraction_threshold": DOMAIN_EXCESSIVE_FRACTION,
            "excessive_domains": [
                row for row in domains if row.get("excessive_concentration")
            ],
        },
        "source_category_concentration": aggregate_by_single(
            full_rows, "source_category", SOURCE_CATEGORIES
        ),
        "publisher_concentration": aggregate_by_single(full_rows, "publisher_name"),
        "quality_flag_counts": dict(
            sorted(Counter(flag for row in full_rows for flag in row["quality_flags"]).items())
        ),
        "outputs": {
            "trusted_dataset": str(TRUSTED_DATASET_JSONL),
            "extended_dataset": str(EXTENDED_DATASET_JSONL),
            "full_archive_dataset": str(FULL_ARCHIVE_DATASET_JSONL),
            "summary": str(PROFILE_SUMMARY_JSON),
            "by_domain_csv": str(PROFILE_BY_DOMAIN_CSV),
            "by_crop_csv": str(PROFILE_BY_CROP_CSV),
            "by_scenario_csv": str(PROFILE_BY_SCENARIO_CSV),
            "by_weather_variable_csv": str(PROFILE_BY_WEATHER_VARIABLE_CSV),
            "by_action_csv": str(PROFILE_BY_ACTION_CSV),
            "documents_csv": str(PROFILE_DOCUMENTS_CSV),
        },
    }
    audit = audit_profile(archive_rows, full_rows, trusted_rows, extended_rows)
    summary["audit"] = audit
    return {
        "archive_rows": archive_rows,
        "full_rows": full_rows,
        "trusted_rows": trusted_rows,
        "extended_rows": extended_rows,
        "summary": summary,
        "domains": domains,
    }


def audit_profile(archive_rows, full_rows, trusted_rows, extended_rows):
    issues = []
    success_rows = canonical_success_documents(archive_rows)
    success_ids = [row.get("source_id") for row in success_rows]
    full_ids = [row.get("source_id") for row in full_rows]
    if len(full_rows) != len(success_rows):
        issues.append(
            f"profiled SUCCESS row count mismatch: {len(full_rows)} != {len(success_rows)}"
        )
    if len(full_ids) != len(set(full_ids)):
        issues.append("duplicate source IDs in full archive dataset")
    if sorted(full_ids) != sorted(success_ids):
        issues.append("not every canonical SUCCESS document is profiled exactly once")

    failed_count = sum(1 for row in archive_rows if row.get("extraction_status") == "FAILED")
    duplicate_count = sum(1 for row in archive_rows if row.get("extraction_status") == "DUPLICATE")
    if any(row.get("extraction_status") == "FAILED" for row in full_rows):
        issues.append("FAILED row included in profiled usable documents")
    if any(row.get("extraction_status") == "DUPLICATE" for row in full_rows):
        issues.append("DUPLICATE row included in profiled usable documents")

    for row in full_rows:
        clean_path = resolve_project_path(row.get("clean_path"))
        if not clean_path.exists():
            issues.append(f"{row['source_id']}: clean_path missing")
            continue
        try:
            clean_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            issues.append(f"{row['source_id']}: clean_path is not valid UTF-8")
        for field in ("crop_keys", "scenarios", "weather_variables", "actions"):
            if row.get(field) != sorted(row.get(field) or []):
                issues.append(f"{row['source_id']}: metadata array not deterministic: {field}")

    full_id_set = set(full_ids)
    trusted_ids = [row["source_id"] for row in trusted_rows]
    extended_ids = [row["source_id"] for row in extended_rows]
    if len(trusted_ids) != len(set(trusted_ids)):
        issues.append("duplicate source IDs in trusted dataset")
    if len(extended_ids) != len(set(extended_ids)):
        issues.append("duplicate source IDs in extended dataset")
    if not set(trusted_ids).issubset(full_id_set):
        issues.append("trusted_dataset is not a subset of full_archive_dataset")
    if not set(extended_ids).issubset(full_id_set):
        issues.append("extended_dataset is not a subset of full_archive_dataset")

    return {
        "issue_count": len(issues),
        "issues": issues,
        "canonical_success_rows": len(success_rows),
        "failed_rows_excluded": failed_count,
        "duplicate_rows_excluded": duplicate_count,
    }


def merge_audits(primary, secondary):
    issues = list(primary.get("issues") or []) + list(secondary.get("issues") or [])
    merged = dict(primary)
    merged["issues"] = issues
    merged["issue_count"] = len(issues)
    merged["manifest_checks"] = secondary
    return merged


def audit_manifest_outputs(profile):
    issues = []
    expected = {
        TRUSTED_DATASET_JSONL: profile["trusted_rows"],
        EXTENDED_DATASET_JSONL: profile["extended_rows"],
        FULL_ARCHIVE_DATASET_JSONL: profile["full_rows"],
    }
    full_ids = {row["source_id"] for row in profile["full_rows"]}
    for path, expected_rows in expected.items():
        dataset_name = path.stem
        if not path.exists():
            issues.append(f"{dataset_name}: manifest file missing")
            continue
        rows = read_jsonl(path)
        ids = [row.get("source_id") for row in rows]
        expected_ids = [row.get("source_id") for row in expected_rows]
        if ids != expected_ids:
            issues.append(f"{dataset_name}: manifest source_id order/content mismatch")
        if len(ids) != len(set(ids)):
            issues.append(f"{dataset_name}: duplicate source IDs")
        if not set(ids).issubset(full_ids):
            issues.append(f"{dataset_name}: not a subset of full_archive_dataset")
        for row in rows:
            clean_path = resolve_project_path(row.get("clean_path"))
            if not clean_path.exists():
                issues.append(f"{dataset_name}/{row.get('source_id')}: clean_path missing")
                continue
            try:
                clean_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                issues.append(
                    f"{dataset_name}/{row.get('source_id')}: clean_path is not valid UTF-8"
                )
            for field in ("crop_keys", "scenarios", "weather_variables", "actions"):
                values = row.get(field) or []
                if values != sorted(values):
                    issues.append(
                        f"{dataset_name}/{row.get('source_id')}: metadata array not deterministic: {field}"
                    )
    return {
        "issue_count": len(issues),
        "issues": issues,
        "checked_manifests": [str(path) for path in expected],
    }


def write_profile_outputs(profile):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    write_jsonl(
        TRUSTED_DATASET_JSONL,
        [manifest_row(row, "trusted_dataset") for row in profile["trusted_rows"]],
    )
    write_jsonl(
        EXTENDED_DATASET_JSONL,
        [manifest_row(row, "extended_dataset") for row in profile["extended_rows"]],
    )
    write_jsonl(
        FULL_ARCHIVE_DATASET_JSONL,
        [manifest_row(row, "full_archive_dataset") for row in profile["full_rows"]],
    )
    write_json(PROFILE_SUMMARY_JSON, profile["summary"])
    write_csv(
        PROFILE_BY_DOMAIN_CSV,
        profile["domains"],
        [
            "source_domain",
            "document_count",
            "word_count",
            "document_fraction",
            "excessive_concentration",
            "source_category_distribution_json",
            "publisher_distribution_json",
        ],
    )
    write_csv(
        PROFILE_BY_CROP_CSV,
        aggregate_by_list(profile["full_rows"], "crop_keys", EXPECTED_CROPS),
        [
            "value",
            "document_count",
            "word_count",
            "source_tier_distribution_json",
            "authority_distribution_json",
        ],
    )
    write_csv(
        PROFILE_BY_SCENARIO_CSV,
        aggregate_by_list(profile["full_rows"], "scenarios", EXPECTED_SCENARIOS),
        [
            "value",
            "document_count",
            "word_count",
            "source_tier_distribution_json",
            "authority_distribution_json",
        ],
    )
    write_csv(
        PROFILE_BY_WEATHER_VARIABLE_CSV,
        aggregate_by_list(
            profile["full_rows"], "weather_variables", EXPECTED_WEATHER_VARIABLES
        ),
        [
            "value",
            "document_count",
            "word_count",
            "source_tier_distribution_json",
            "authority_distribution_json",
        ],
    )
    write_csv(
        PROFILE_BY_ACTION_CSV,
        aggregate_by_list(profile["full_rows"], "actions", EXPECTED_ACTIONS),
        [
            "value",
            "document_count",
            "word_count",
            "source_tier_distribution_json",
            "authority_distribution_json",
        ],
    )
    write_csv(
        PROFILE_DOCUMENTS_CSV,
        document_csv_rows(profile["full_rows"]),
        [
            "source_id",
            "title",
            "canonical_url",
            "clean_path",
            "source_domain",
            "source_tier",
            "content_fit",
            "authority_level",
            "source_category",
            "publisher_name",
            "language",
            "word_count",
            "character_count",
            "quality_flags",
            "crop_keys",
            "scenarios",
            "weather_variables",
            "actions",
        ],
    )


def print_gaps(name, gaps):
    print(f"{name}:")
    for field in ("crop", "scenario", "weather_variable", "action"):
        values = gaps.get(field) or []
        print(f"  {field:<16}: {', '.join(values) if values else 'none'}")


def print_summary(summary):
    datasets = summary["datasets"]
    print("=" * 80)
    print("AGRI RAG - A5C DATA PROFILING AND DATASET SELECTION")
    print("=" * 80)
    print(f"Canonical SUCCESS documents : {summary['canonical_success_documents']}")
    print(f"Total words                 : {summary['total_words']}")
    print()
    for name in ("trusted_dataset", "extended_dataset", "full_archive_dataset"):
        dataset = datasets[name]
        print(f"{name}:")
        print(f"  documents: {dataset['documents']}")
        print(f"  words    : {dataset['words']}")
    print()
    print("Coverage gaps:")
    for name in ("trusted_dataset", "extended_dataset", "full_archive_dataset"):
        print_gaps(name, datasets[name]["coverage_gaps"])
    print()
    print("Top source domains:")
    for row in summary["domain_concentration"]["top_30_by_document_count"][:10]:
        print(
            f"  {row['source_domain']:<35} "
            f"{row['document_count']:>4} docs  {row['word_count']:>8} words"
        )
    print()
    print(f"Short documents             : {len(summary['suspiciously_short_documents'])}")
    print(f"Very long documents         : {len(summary['very_long_documents'])}")
    print(f"Audit issues                : {summary['audit']['issue_count']}")


def run_build(args):
    profile = build_profile(args.archive, args.registry)
    write_profile_outputs(profile)
    manifest_audit = audit_manifest_outputs(profile)
    profile["summary"]["audit"] = merge_audits(
        profile["summary"]["audit"], manifest_audit
    )
    write_json(PROFILE_SUMMARY_JSON, profile["summary"])
    print_summary(profile["summary"])
    return profile["summary"]


def run_audit(args):
    profile = build_profile(args.archive, args.registry)
    manifest_audit = audit_manifest_outputs(profile)
    profile["summary"]["audit"] = merge_audits(
        profile["summary"]["audit"], manifest_audit
    )
    print_summary(profile["summary"])
    return profile["summary"]


def parse_args():
    parser = argparse.ArgumentParser(
        description="Stage A5C data profiling and final dataset selection."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--audit", action="store_true")
    parser.add_argument("--archive", type=Path, default=ARCHIVE_DOCUMENTS_JSONL)
    parser.add_argument("--registry", type=Path, default=SOURCE_REGISTRY_JSONL)
    return parser.parse_args()


def main():
    configure_stdout()
    args = parse_args()
    if args.build:
        run_build(args)
    else:
        run_audit(args)


if __name__ == "__main__":
    main()
