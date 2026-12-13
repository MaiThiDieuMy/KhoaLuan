from __future__ import annotations

from pipelines.rag_evaluation import score_retrieval


def test_score_retrieval_keeps_no_gold_safety_probes_out_of_ranking_metrics() -> None:
    questions = [
        {"case_id": "labelled", "expected_fact_ids": "fact-1"},
        {"case_id": "safety", "expected_fact_ids": ""},
    ]
    results = {
        "labelled": {"fact_ids": ["other", "fact-1"], "unavailable": False},
        "safety": {"fact_ids": [], "unavailable": True},
    }
    values = {row["metric"]: row for row in score_retrieval(questions, results)}
    assert values["recall_at_1"]["n"] == 1
    assert values["recall_at_1"]["value"] == 0.0
    assert values["recall_at_3"]["value"] == 1.0
    assert values["mrr"]["value"] == 0.5
    assert values["no_gold_cases_returning_knowledge_unavailable"]["value"] == 1.0
