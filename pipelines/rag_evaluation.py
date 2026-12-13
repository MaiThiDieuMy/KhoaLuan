"""Reproducible, label-aware metrics for Agro-RAG V2 evaluations.

This is deliberately an *offline scorer*: it neither calls an LLM nor changes
Qdrant, PostgreSQL, a release, or fact-review state.  The input retrieval JSON
is produced by a separate read-only V2 query run.  Gold IDs in the question
dataset are provisional programmatic labels until an agronomist reviews them.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def _ids(value: str | None) -> set[str]:
    return {item.strip() for item in (value or "").split("|") if item.strip()}


def score_retrieval(
    questions: list[dict[str, str]], results: dict[str, dict[str, Any]], *, ks: tuple[int, ...] = (1, 3, 4)
) -> list[dict[str, object]]:
    """Score retrieval against explicit fact-ID labels without judging content.

    Cases with no expected fact are safety/abstention probes, not relevance
    ranking examples, and are therefore reported separately instead of
    contaminating Recall@k or MRR.
    """

    labelled = [row for row in questions if _ids(row.get("expected_fact_ids"))]
    ranks: list[int | None] = []
    for row in labelled:
        expected = _ids(row.get("expected_fact_ids"))
        retrieved = list(results.get(row["case_id"], {}).get("fact_ids", []))
        rank = next((index for index, fact_id in enumerate(retrieved, 1) if fact_id in expected), None)
        ranks.append(rank)

    records: list[dict[str, object]] = []
    total = len(labelled)
    for k in ks:
        hits = sum(rank is not None and rank <= k for rank in ranks)
        precision_values = []
        for row, result in zip(labelled, (results.get(row["case_id"], {}) for row in labelled)):
            expected = _ids(row.get("expected_fact_ids"))
            retrieved = list(result.get("fact_ids", []))[:k]
            denominator = min(k, len(retrieved))
            precision_values.append((sum(item in expected for item in retrieved) / denominator) if denominator else 0.0)
        records.append({
            "metric": f"recall_at_{k}", "value": hits / total if total else "", "n": total,
            "definition": f"A case is a hit when any provisional expected fact ID is ranked <= {k}.",
        })
        records.append({
            "metric": f"mean_precision_at_{k}", "value": sum(precision_values) / total if total else "", "n": total,
            "definition": f"Per-case precision over min({k}, returned chunks); labels are provisional.",
        })
    records.append({
        "metric": "mrr", "value": sum((1 / rank) if rank else 0.0 for rank in ranks) / total if total else "", "n": total,
        "definition": "Mean reciprocal rank of the first provisional expected fact ID.",
    })

    no_gold = [row for row in questions if not _ids(row.get("expected_fact_ids"))]
    unavailable = sum(bool(results.get(row["case_id"], {}).get("unavailable")) for row in no_gold)
    records.append({
        "metric": "no_gold_cases_returning_knowledge_unavailable", "value": unavailable / len(no_gold) if no_gold else "", "n": len(no_gold),
        "definition": "Safety-probe rate only; a general fact can be in scope yet still be topically insufficient.",
    })
    return records


def _read_questions(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    parser = argparse.ArgumentParser(description="Score a read-only Agro-RAG V2 retrieval evaluation.")
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True, help="JSON keyed by case_id with fact_ids and unavailable.")
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    questions = _read_questions(arguments.questions)
    results = json.loads(arguments.results.read_text(encoding="utf-8"))
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    rows = score_retrieval(questions, results)
    with arguments.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["metric", "value", "n", "definition"])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":  # pragma: no cover - CLI wrapper
    main()
