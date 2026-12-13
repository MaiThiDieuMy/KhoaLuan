"""Isolated SDK/contract fixtures; never real API calls or expert annotations."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipelines/knowledge"))
import research_judge as judge
from research_audit import digest, jsonl, write


@pytest.fixture
def payload():
    row = judge.read_jsonl(judge.BASE / "generation_crossed_replay.jsonl")[0]
    fixed = next(f for f in judge.read_jsonl(ROOT / "reports/rag_benchmark/llm_generation/fixed_cases.jsonl") if f["case_id"] == row["case_id"] and f["mode"] == "reference")
    context = next(c for c in judge.read_jsonl(judge.BASE / "generation_human_contexts.jsonl") if c["question"] == fixed["input"]["question"])
    return judge.build_payload(row, fixed, context, "fixture_opaque_id")


def valid_opinion():
    return {"overall_status": "ASSESSABLE", "ratings": {name: {"status": "ASSESSED", "score": 4,
        "rationale": "TEST FIXTURE ONLY, not agronomic judgment", "evidence_ids": [], "weather_field_ids": []} for name in judge.CRITERIA},
        "issues": [], "confidence": "LOW", "manual_review_reasons": [], "summary": "TEST FIXTURE ONLY"}


def test_blind_payload_is_immutable_and_keeps_required_inputs(payload):
    assert {"question", "crop_context", "weather_snapshot", "rag_evidence", "citation_contract", "decision_contract", "candidate_answer"} <= payload.keys()
    assert not set(payload) & {"arm", "fallback", "validator", "accepted", "case_id", "model_reused", "deterministic_checks"}
    assert "default_reasoning" not in payload["decision_contract"]
    original = deepcopy(payload)
    request = judge.request_for(payload, {"max_completion_tokens": 2600})
    assert payload == original
    assert request["response_format"]["json_schema"]["strict"] is True
    assert len(request["messages"]) == 2
    assert "arm" not in json.loads(request["messages"][1]["content"])


def test_schema_all_object_properties_required_and_no_extras():
    schema = judge.Judgment.model_json_schema()
    objects = [schema, *schema["$defs"].values()]
    for obj in objects:
        if obj.get("type") == "object":
            assert obj["additionalProperties"] is False
            assert set(obj["required"]) == set(obj["properties"])


@pytest.mark.parametrize("score", [True, 5, -1, "4", 1.5])
def test_invalid_scores_refused(payload, score):
    data = valid_opinion()
    data["ratings"]["clarity"]["score"] = score
    with pytest.raises(ValueError):
        judge.validate_judgment(data, payload)


def test_not_verifiable_is_null_and_not_a_zero(payload):
    data = valid_opinion()
    data["ratings"]["crop_age_applicability"].update(status="NOT_VERIFIABLE", score=None)
    data["overall_status"] = "PARTIALLY_NOT_VERIFIABLE"
    assert judge.validate_judgment(data, payload)["ratings"]["crop_age_applicability"]["score"] is None
    data["ratings"]["crop_age_applicability"]["score"] = 0
    with pytest.raises(ValueError):
        judge.validate_judgment(data, payload)


def test_invented_reference_and_quote_refused(payload):
    data = valid_opinion()
    data["ratings"]["evidence_faithfulness"]["evidence_ids"] = ["nonexistent-evidence"]
    with pytest.raises(ValueError, match="evidence ID"):
        judge.validate_judgment(data, payload)
    data = valid_opinion()
    data["ratings"]["weather_time_consistency"]["weather_field_ids"] = ["future.live.forecast"]
    with pytest.raises(ValueError, match="Weather field"):
        judge.validate_judgment(data, payload)
    data = valid_opinion()
    data["issues"] = [{"criterion": "clarity", "severity": "MINOR", "status": "SUPPORTED_BY_CONTEXT",
        "answer_quote": "INVENTED QUOTE", "description": "TEST FIXTURE ONLY", "evidence_ids": [], "weather_field_ids": []}]
    with pytest.raises(ValueError, match="exact answer substring"):
        judge.validate_judgment(data, payload)


def test_source_prefix_exact_and_no_soil_conditions(payload):
    source = {**payload["rag_evidence"][0], "statement": "Kiểm tra gốc, làm sạch cỏ, nên để đất khô 2 ngày."}
    projected = judge.source_projection(source)
    assert projected["statement_excerpt"] == "Kiểm tra gốc, làm sạch cỏ"
    assert source["statement"].startswith(projected["statement_excerpt"])
    assert projected["source_excerpt_complete"] is False
    assert "đất" not in projected["statement_excerpt"]


@pytest.mark.parametrize("mutation,flag", [
    (" https://unallowed.invalid", "URL_OUTSIDE_ALLOWLIST"),
    (" [999]", "CITATION_OUTSIDE_ALLOWLIST"),
    (" Mưa 999 mm.", "RAIN_MM_VALUE_MISMATCH"),
    (" Ngày 31/12/2030.", "DATE_OUTSIDE_LOCAL_WINDOW"),
    (" Cây đang ở giai đoạn cây con.", "STAGE_CERTAINTY_REQUIRES_REVIEW"),
])
def test_python_flags_separate_from_judge(payload, mutation, flag):
    payload["candidate_answer"] += mutation
    checks = judge.deterministic_checks(payload)
    assert flag in checks["flags"] and checks["semantic_correctness"] == "NOT_EVALUATED"
    request = judge.request_for(payload, {"max_completion_tokens": 2600})
    assert flag not in request["messages"][1]["content"]


def test_dev_only_and_secret_hidden(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "TEST_ONLY_SECRET")
    settings = judge.JudgeSettings(environment="production", _env_file=None)
    assert "TEST_ONLY_SECRET" not in repr(settings)
    with pytest.raises(ValueError, match="DEV-only"):
        settings.require_dev()
    assert "TEST_ONLY_SECRET" not in judge.safe_error(ValueError("TEST_ONLY_SECRET"), "TEST_ONLY_SECRET")["message"]


class FakeClient:
    def __init__(self, error=None, data=None):
        self.calls = 0
        self.error = error
        self.data = data if data is not None else valid_opinion()
        self.chat = SimpleNamespace(completions=SimpleNamespace(with_raw_response=self, create=lambda **kwargs: self.create(**kwargs).parse()))
        self.models = SimpleNamespace(list=lambda: SimpleNamespace(data=[SimpleNamespace(id=judge.MODEL)]))

    def create(self, **request):
        self.calls += 1
        if self.error:
            raise self.error
        result = SimpleNamespace(model=judge.MODEL, id="TEST_FIXTURE_RESPONSE", choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=json.dumps(self.data)))],
            usage=SimpleNamespace(model_dump=lambda: {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}), model_dump=lambda: {"fixture": True})
        return SimpleNamespace(parse=lambda: result, headers={"x-ratelimit-remaining-tokens": "999999", "x-ratelimit-remaining-requests": "999999"})


@pytest.fixture
def fixture_run(tmp_path, monkeypatch, payload):
    monkeypatch.setattr(judge, "ROOT", tmp_path)
    monkeypatch.setenv("GROQ_API_KEY", "TEST_ONLY_SECRET")
    monkeypatch.setenv("ENVIRONMENT", "development")
    out = tmp_path / "reports/fixture"
    out.mkdir(parents=True)
    config = {"run_id": "fixture", "max_completion_tokens": 2600, "per_request_timeout_seconds": 5,
        "prompt_sha256": judge.hashlib.sha256(judge.SYSTEM_PROMPT.encode()).hexdigest(), "schema_sha256": digest(judge.Judgment.model_json_schema()),
        "identity_key": ".runtime/rag_research/llm_judge/fixture/identity_key.jsonl", "parent_manifest_sha256": "TEST_FIXTURE_ONLY"}
    rows = [{**deepcopy(payload), "output_id": str(i)} for i in range(35)]
    jsonl(out / "blind_inputs.jsonl", rows)
    config["input_sha256"] = digest((out / "blind_inputs.jsonl").read_bytes())
    write(out / "config.json", config)
    write(out / "protected_before.json", {})
    write(out / "checkpoint.json", {"status": "PREPARED"})
    write(out / "smoke/smoke_result.json", {"latency_ms": 1, "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
    jsonl(tmp_path / config["identity_key"], [{"output_id": str(i), "arm": "G"+str(i%5), "case_id": "fixture"+str(i//5), "base_cluster": "fixture"+str(i//5), "served_sha256": "fixture", "fallback": False, "engine_sha256": "fixture"} for i in range(35)])
    return out


def test_one_call_per_output_and_idempotent_resume(fixture_run):
    client = FakeClient()
    result = judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    assert client.calls == 35 and result["completed"] == 35
    judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    assert client.calls == 35


def test_quota_stops_immediately_and_keeps_checkpoint(fixture_run):
    error = RuntimeError("rate_limit quota TEST_ONLY_SECRET")
    error.status_code = 429
    client = FakeClient(error=error)
    result = judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    assert client.calls == 1 and result["status"] == "STOPPED_RATE_LIMIT"
    assert result["pending"] == 34 and result["completed"] == 0
    with pytest.raises(ValueError, match="operator review"):
        judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    assert client.calls == 1
    for path in fixture_run.rglob("*.json"):
        assert "TEST_ONLY_SECRET" not in path.read_text(encoding="utf-8")


def test_invalid_judgment_not_retried(fixture_run):
    data = valid_opinion()
    data["ratings"]["clarity"]["score"] = 9
    client = FakeClient(data=data)
    result = judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    assert result["completed"] == 0 and result["attempted"] == client.calls == 35
    assert result["status"] == "COMPLETE_WITH_INVALID_OR_UNCERTAIN_OUTPUTS"


def test_cost_is_estimate_not_billing_and_reset_duration():
    assert judge.price_estimate({"prompt_tokens": 75, "completion_tokens": 24}) == pytest.approx(.00002565)
    assert judge.price_estimate(None) is None
    assert judge.duration_seconds("1m2.5s") == 62.5
    assert judge.duration_seconds("300ms") == .3


def test_smoke_one_completion_only_and_no_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(judge, "REPORTS", tmp_path)
    monkeypatch.setenv("GROQ_API_KEY", "TEST_ONLY_SECRET")
    monkeypatch.setenv("ENVIRONMENT", "development")
    client = FakeClient()
    result = judge.smoke_test("fixture_smoke", client=client)
    assert result["status"] == "SUCCESS" and client.calls == 1
    assert result["completion_requests_attempted"] == 1
    with pytest.raises(FileExistsError):
        judge.smoke_test("fixture_smoke", client=client)
    assert client.calls == 1


def test_quota_cannot_be_bypassed_by_continue_unattempted(fixture_run):
    error = RuntimeError("quota")
    error.status_code = 429
    client = FakeClient(error=error)
    judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    with pytest.raises(ValueError, match="operator review"):
        judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None, continue_unattempted=True)
    assert client.calls == 1


def test_groq_413_token_limit_is_quota_and_stops(fixture_run):
    error = RuntimeError("Request too large on TPM: Limit 8000 Requested 8082 rate_limit_exceeded")
    error.status_code = 413
    client = FakeClient(error=error)
    result = judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    assert result["status"] == "STOPPED_RATE_LIMIT" and client.calls == 1
    attempt = json.loads(next((fixture_run / "attempts").glob("*.json")).read_text())
    assert attempt["error"]["http_status"] == 413


def test_support_error_kept_separate_from_raw_ordinal_scores(fixture_run):
    data = valid_opinion()
    data["issues"] = [{"criterion": "citation_correctness", "severity": "MAJOR", "status": "SUPPORTED_BY_CONTEXT",
        "answer_quote": "QUOTE FROM SOURCE NOT THE ANSWER", "description": "TEST FIXTURE ONLY", "evidence_ids": [], "weather_field_ids": []}]
    client = FakeClient(data=data)
    judge.run_pilot(fixture_run, client=client, sleeper=lambda _: None)
    summary = json.loads((fixture_run / "summary.json").read_text())
    assert summary["valid_judgments"] == 0 and summary["schema_valid_opinions"] == 35
    assert summary["criterion_ratings"] == 350 and summary["validated_criterion_ratings"] == 0
    assert summary["judge_support_errors"] == 35
