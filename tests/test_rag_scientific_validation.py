"""Contract fixtures only. These tests never create research/human gold."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unicodedata

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines/knowledge"))
from research_annotation import ReviewSession, human_id, weighted_kappa
from research_audit import digest
from research_generation import strict_mechanical_gate
from research_validation import mutation_cases, normalized, source_check


@pytest.fixture
def packet():
    rows = [json.loads(s) for s in (ROOT / "reports/rag_benchmark/llm_generation/fixed_cases.jsonl").read_text(encoding="utf-8").splitlines()]
    return next(c["packet"] for c in rows if c["case_id"] == "mustard15" and c["mode"] == "reference")


def test_seeded_generated_contract_properties_and_no_mutation(packet):
    counts = {}
    for case_id, kind, p, answer in mutation_cases(packet, count=40):
        before = deepcopy((p, answer))
        accepted, reason = strict_mechanical_gate(p, answer)
        assert accepted == (kind == "VALID"), (case_id, reason)
        assert (p, answer) == before
        counts[kind] = counts.get(kind, 0) + 1
    assert len(counts) == 22 and set(counts.values()) == {40}


def test_normalization_preserves_accents_and_units():
    assert normalized(unicodedata.normalize("NFD", "Độ ẩm\n 25%")) == normalized("Độ ẩm 25%")
    assert normalized("Độ ẩm") != normalized("Do am")
    assert normalized("25 mm") != normalized("25%")


def test_source_hash_and_xml_bounded_anchor():
    raw = b'<article><fig id="fig3"><caption>seed imbibition</caption></fig><fig id="fig4">other stage</fig></article>'
    ev = {"statement": "seed imbibition", "locator": {"xml_id": "fig3"}}
    assert source_check(raw, digest(raw), ev)["accepted"]
    assert not source_check(raw, "bad", ev)["accepted"]
    assert not source_check(raw, digest(raw), {**ev, "locator": {"xml_id": "fig4"}})["accepted"]


def test_printed_header_match_and_wrong_explicit_page():
    import pymupdf
    doc = pymupdf.open()
    for printed, text in [(25, "verified statement"), (26, "another statement")]:
        page = doc.new_page()
        page.insert_text((280, 25), str(printed))
        page.insert_text((60, 160), text)
    raw = doc.tobytes()
    doc.close()
    ev = {"statement": "verified statement", "locator": {"printed_page": 25}}
    assert source_check(raw, digest(raw), ev)["verified_pdf_pages_zero_based"] == [0]
    bom = b'\xef\xbb\xbf\xef\xbb\xbf' + raw
    assert source_check(bom, digest(bom), ev)["reason"] == "VERIFIER_PDF_BOM_MISDETECTION"
    wrong = source_check(raw, digest(raw), {**ev, "locator": {"pdf_page_zero_based": 1}})
    assert not wrong["accepted"] and wrong["classification"] == "TRUE_LOCATOR_ERROR"
    assert not source_check(raw, digest(raw), {**ev, "locator": {"pdf_page_zero_based": True}})["accepted"]


def test_table_requires_caption_binding():
    raw = b'<p>Table 7</p><table><tr><td>Lettuce</td><td>75</td></tr></table>'
    ev = {"statement": "Lettuce 75", "locator": {"table": "Table 7"}}
    assert source_check(raw, digest(raw), ev)["accepted"]
    assert not source_check(raw, digest(raw), {**ev, "locator": {"table": "Table 8"}})["accepted"]


def test_heading_number_normalization_and_absent_anchor():
    raw = '<article><p>b. Trong mùa mưa:</p><p>câu nguồn đã xác minh</p></article>'.encode()
    ev = {"statement": "câu nguồn đã xác minh", "locator": {"section": "6.b Trong mùa mưa"}}
    assert source_check(raw, digest(raw), ev)["classification"] == "NORMALIZATION_FALSE_POSITIVE"
    assert source_check(raw, digest(raw), {**ev, "locator": {"section": "Giới thiệu"}})["classification"] == "TRUE_LOCATOR_ERROR"


def test_multipage_statement_ignores_only_real_printed_marker():
    import pymupdf
    doc = pymupdf.open()
    for printed, statement in [(202, "A continuous verified"), (203, "statement spans pages.")]:
        page = doc.new_page()
        page.insert_text((280, 25), str(printed))
        page.insert_text((60, 160), statement)
    raw = doc.tobytes()
    doc.close()
    ev = {"statement": "A continuous verified statement spans pages.", "locator": {"pdf_pages_zero_based": [0, 1], "printed_pages": [202, 203]}}
    result = source_check(raw, digest(raw), ev)
    assert result["accepted"] and result["reason"] == "VERIFIER_MULTIPAGE_LOCATOR_UNSUPPORTED"


def test_url_allowlist_and_stage_uncertainty(packet):
    good = {"main_answer": packet["advice_plan"]["direct_answer"], "reasoning": packet["advice_plan"]["default_reasoning"], "citation_ids": [1]}
    packet["advice_plan"]["citations"][0]["source_url"] = "https://source.example/"
    assert strict_mechanical_gate(packet, {**good, "reasoning": good["reasoning"] + " https://source.example/"})[0]
    assert not strict_mechanical_gate(packet, {**good, "reasoning": good["reasoning"] + " https://source.example/new"})[0]
    packet["advice_plan"]["stage_estimate"]["supported"] = True
    assert strict_mechanical_gate(packet, {**good, "reasoning": good["reasoning"] + " Cây đang ở giai đoạn cây con."}) == (False, "STAGE_CERTAINTY_INCREASED")


@pytest.mark.parametrize("window,label", [
    ({"start": "2026-11-17T16:00:00+00:00", "end": "2026-11-17T19:00:00+00:00"}, "23:00 ngày 17/11/2026 đến 02:00 ngày 18/11/2026"),
    ({"start": "2026-11-16T23:00:00+00:00", "end": "2026-11-17T05:00:00+00:00"}, "06:00–12:00 ngày 17/11/2026"),
])
def test_local_window_and_midnight_boundaries(packet, window, label):
    packet["advice_plan"]["time_window"] = {**window, "label": label}
    body = packet["advice_plan"]["default_reasoning"].replace("06:00–12:00 ngày 17/11/2026", label)
    packet["advice_plan"]["default_reasoning"] = body
    answer = {"main_answer": packet["advice_plan"]["direct_answer"], "reasoning": body + " Bản tin có giới hạn.", "citation_ids": [1]}
    assert strict_mechanical_gate(packet, answer)[0]
    bad = {**answer, "reasoning": answer["reasoning"] + " Lúc 16:00."}
    assert strict_mechanical_gate(packet, bad) == (False, "TIME_WINDOW_CHANGED")


@pytest.fixture
def session(tmp_path):
    # Uses the frozen eligible corpus but writes only an isolated test database.
    s = ReviewSession(tmp_path / "fixture.sqlite")
    yield s
    s.db.close()


def development_question(session):
    return next(q for q in session.queries if session.queries[q]["split"] == "development" and session.pool.get(("reference", q)))


def fill_question(session, reviewer, qid, grade=0):
    for fid in session.pool[("reference", qid)]:
        session.grade(reviewer, "reference", qid, fid, grade, "TEST FIXTURE ONLY, not human review")
    positive = any(g > 0 for g in session.get(reviewer, "reference", qid)["grades"].values())
    session.question(reviewer, "reference", qid, positive, "TEST FIXTURE ONLY corpus rationale")
    session.finish(reviewer, "reference", qid)


def test_blind_view_no_suggestions_snapshot_verified(session, tmp_path):
    key = next(iter(session.catalog))
    candidate = session.blind_candidate(*key)
    assert not set(candidate) & {"rank", "score", "method", "review_status", "verification_status", "grade"}
    # Source-byte fixtures stay portable; do not require downloaded raw sources.
    raw = b'<article>TEST FIXTURE ONLY immutable snapshot</article>'
    session.cache = tmp_path / "cache"
    (session.cache / "raw").mkdir(parents=True)
    source_hash = digest(raw)
    session.catalog[key]["source_hash"] = source_hash
    path = session.cache / "raw" / (source_hash + ".html")
    path.write_bytes(raw)
    assert digest(session.snapshot(*key).read_bytes()) == source_hash
    path.write_bytes(b'tampered')
    with pytest.raises(ValueError, match="SHA256"):
        session.snapshot(*key)


def test_draft_resume_outside_pool_export_and_split_lock(session, tmp_path):
    qid = development_question(session)
    fid = session.pool[("reference", qid)][0]
    reviewer = "test_human_identity_only"
    session.grade(reviewer, "reference", qid, fid, 0, "TEST FIXTURE ONLY")
    with pytest.raises(ValueError, match="ungraded|NOT_EVALUATED"):
        session.finish(reviewer, "reference", qid)
    resumed = ReviewSession(session.path)
    assert resumed.get(reviewer, "reference", qid)["grades"][fid] == 0
    outside = next(fid for (mode, fid) in session.catalog if mode == "reference" and fid not in session.pool[(mode, qid)])
    resumed.grade(reviewer, "reference", qid, outside, 2, "TEST FIXTURE ONLY source inspected")
    fill_question(resumed, reviewer, qid)
    # fill_question labels only pooled rows; retain outside-pool positive.
    resumed.question(reviewer, "reference", qid, True, "TEST FIXTURE ONLY")
    resumed.finish(reviewer, "reference", qid)
    coverage = resumed.export(reviewer, tmp_path / "export")
    assert coverage["reference"]["questions_completed"] == 1
    docs = [json.loads(s) for s in (tmp_path / "export/qrels_reference.jsonl").read_text(encoding="utf-8").splitlines()]
    assert docs[0]["grades"][outside] == 2
    assert not (tmp_path / "export/qrels_published.jsonl").read_text(encoding="utf-8")
    test_qid = next(q for q in session.queries if session.queries[q]["split"] == "test")
    with pytest.raises(ValueError, match="TEST_LOCKED"):
        resumed.question(reviewer, "reference", test_qid, False, "TEST FIXTURE ONLY", "test")
    with pytest.raises(ValueError, match="belongs"):
        resumed.question(reviewer, "reference", test_qid, False, "TEST FIXTURE ONLY", "development")
    resumed.db.close()


def test_empty_export_not_evaluated_and_no_fake_reviewer(session, tmp_path):
    with pytest.raises(ValueError):
        human_id("codex-expert")
    session.export("test_human_identity_only", tmp_path / "empty")
    assert json.loads((tmp_path / "empty/coverage.json").read_text())["status"] == "NOT_EVALUATED"


def test_independent_agreement_disputes_adjudication(session, tmp_path):
    qid = development_question(session)
    fill_question(session, "test_person_a", qid, 0)
    fill_question(session, "test_person_b", qid, 1)
    result = session.agreement("test_person_a", "test_person_b", tmp_path / "agreement")
    assert result["candidate_agreement"] == 0 and result["answerability_agreement"] == 0
    doc = session.get("test_person_b", "reference", qid)
    signed = {**doc, "reviewer_id": "test_adjudicator", "rationale": "TEST FIXTURE ONLY adjudication"}
    session.adjudicate("test_person_a", "test_person_b", signed)
    adjudicated = session.get("test_adjudicator", "reference", qid)
    assert adjudicated["annotation_method"] == "INDEPENDENT_HUMAN_ADJUDICATED"
    assert len(adjudicated["independent_review_hashes"]) == 2
    assert weighted_kappa([(0, 0), (1, 1), (2, 2), (3, 3)]) == 1
    assert weighted_kappa([]) is None


def test_crossed_blind_pack_has_resolvable_sources_without_engine_gold():
    import csv
    output = ROOT / "reports/rag_benchmark/validation_runs/scientific_validation_20261122_v3"
    if not (output / "generation_human_contexts.jsonl").exists():
        pytest.skip("Requires generated offline follow-up pack")
    contexts = {r["context_id"]: r for r in [json.loads(s) for s in (output / "generation_human_contexts.jsonl").read_text(encoding="utf-8").splitlines()]}
    with (output / "generation_human_review_blind.csv").open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 35 and len(contexts) == 7
    assert not set(rows[0]) & {"arm", "variant", "method", "fallback", "accepted", "case_id"}
    assert all(not r["reviewer_id"] and not r["correctness"] and r["context_id"] in contexts for r in rows)
    for context in contexts.values():
        assert not set(context) & {"advice_plan", "decision", "default_reasoning", "stage_estimate", "main_answer"}
        assert all(e["source_title"] and e["source_url"] and e["locator"] and e["source_hash"] for e in context["evidence"])
