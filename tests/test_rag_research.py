"""Mathematical/contract fixtures; NOT expert gold or research observations."""
import importlib.util
import math
from pathlib import Path
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"pipelines/knowledge"))
from research_benchmark import BM25, excluded_soil_text, filter_reason, normalize_query, rrf
from research_scoring import UnannotatedError, eval_case, paired_family_ci, validate_qrels


def test_unannotated_is_not_unanswerable():
    with pytest.raises(UnannotatedError):
        validate_qrels([{"qid":"fixture","answerable":None,"grades":{}}],[])


@pytest.mark.parametrize("bad",[True,1.5,-1,4,"3"])
def test_reject_invalid_grade_types(bad):
    row={"qid":"fixture","answerable":True,"grades":{"a":bad},"reviewer_id":"fixture_only","reviewed_at":"fixture","source_revision":"fixture","annotation_method":"INDEPENDENT_HUMAN_SINGLE"}
    with pytest.raises(ValueError):
        validate_qrels([row],["a"])


def test_metric_formula_independent_hand_calculation():
    result=eval_case({"answerable":True,"grades":{"a":3,"b":1}},{"ranked_fact_ids":["x","a","b"]},3)
    assert result["hit"]==1 and result["recall"]==1
    assert result["precision"]==pytest.approx(2/3)
    assert result["mrr"]==.5
    expected=(7/math.log2(3)+1/math.log2(4))/(7+1/math.log2(3))
    assert result["ndcg"]==pytest.approx(expected)


def test_duplicate_beyond_k_rejected():
    with pytest.raises(ValueError):
        eval_case({"answerable":True,"grades":{"a":1}},{"ranked_fact_ids":["a","b","a"]},1)


def test_negative_does_not_get_fake_recall():
    assert eval_case({"answerable":False,"grades":{}},{"ranked_fact_ids":[]},5)["recall"] is None


def test_rrf_exact_and_deterministic():
    ranking,scores=rrf([["a","b"],["b","c"]],60)
    assert ranking[0]=="b"
    assert scores["b"]==pytest.approx(1/62+1/61)


def test_bm25_prefers_matching_passage():
    score=BM25(["mưa tưới", "thu hoạch lá"]).score("mưa")
    assert score[0]>score[1]==0


@pytest.mark.parametrize("passage,excluded",[("Độ ẩm đất 70%",True),("Well drained soil",True),("Rau trồng trên đất",True),("Cấy 15 DAT",False),("Nhiệt độ không khí 25 C",False)])
def test_no_soil_passage_gate_keeps_explicit_age_acronym(passage,excluded):
    assert excluded_soil_text(passage)==excluded


def test_normalization_adds_no_soil_or_age_conversion():
    q={"question":"cải xanh 15 ngày tuổi","crop_id":"cai_xanh","age_days":15,"age_basis":"DAS","intent":"GROWTH_STAGE"}
    output=normalize_query(q,"Q2")
    assert "soil" not in output and "DAS" in output and "DAT" not in output
    assert "irrigation" not in output


def test_scope_does_not_convert_das_dat_or_infer_stage():
    r={"crop_id":"cai_xanh","production_system":"upland","review_status":"PUBLISHED","fact_payload":{"fact_scope":"AGE_SPECIFIC"},"_source_age":{"age_basis":"DAT","age_min_days":1,"age_max_days":30}}
    q={"crop_id":"cai_xanh","age_days":15,"age_basis":"DAS"}
    assert filter_reason(r,q)=="AGE_MISMATCH"
    r["fact_payload"]["fact_scope"]="STAGE_SPECIFIC"
    assert filter_reason(r,q)=="STAGE_UNCONFIRMED"


def test_family_ci_reproducible_and_insufficient_family():
    assert paired_family_ci([1],["a"])["status"]=="NOT_AVAILABLE"
    assert paired_family_ci([1,2],["a","b"],repeats=50)==paired_family_ci([1,2],["a","b"],repeats=50)


def test_seed_split_has_no_family_overlap():
    import json
    path=ROOT/"reports/rag_benchmark/dataset/queries_v1.jsonl"
    if not path.exists():
        pytest.skip("Requires generated research input pack")
    rows=[json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
    mapping={}
    for row in rows:
        mapping.setdefault(row["family_id"],set()).add(row["split"])
    assert len(rows)==300 and all(len(v)==1 for v in mapping.values())
    assert {s:sum(r["split"]==s for r in rows) for s in ("development","validation","test")}=={"development":60,"validation":60,"test":180}


@pytest.mark.parametrize("mutation,reason",[
    ({"citation_ids":[1,1]},"DUPLICATE_CITATION_ID"),
    ({"reasoning":"Bản tin mưa 38 mm, xác suất 0,2%."},"RAIN_VALUE_UNIT_MISMATCH"),
    ({"reasoning":"Xem https://research.invalid"},"MODEL_AUTHORED_URL"),
    ({"reasoning":"Hãy cung cấp loại đất."},"FORBIDDEN_SOIL_OR_HISTORY_REQUEST"),
])
def test_staging_gate_rejects_explicit_contract_violations(mutation,reason):
    from research_generation import strict_mechanical_gate
    packet={"advice_plan":{"weather_summary":{"rain_mm":.2,"max_hourly_rain_probability":38}}}
    answer={"main_answer":"fixture decision", "citation_ids":[1],"reasoning":"Mưa 0,2 mm, xác suất 38%.",**mutation}
    assert strict_mechanical_gate(packet,answer)==(False,reason)


@pytest.mark.parametrize("prior,watering",[("Cải xanh 15 ngày tuổi ở giai đoạn nào?",False),("Cải xanh 15 ngay tuoi ở giai đoạn nào?",False),("Sáng mai có nên tưới cải xanh?",True)])
def test_followup_age_homograph_staging_repair_preserves_real_watering(prior,watering):
    from copy import deepcopy
    from app.schemas.chat import ChatRequest
    from research_generation import resolve_followup_staging
    request=ChatRequest(question="Còn ngày mai thì sao?",crop="cai_xanh",crop_age_days=15,age_basis="DAS",latitude=14.49,longitude=109.02,production_system="upland",rag_version="v2")
    previous={**request.model_dump(mode="json"),"question":prior}
    before=deepcopy(previous)
    resolved=resolve_followup_staging(request,previous)
    assert ("tưới" in resolved.question)==watering
    assert (resolved.crop_age_days,resolved.age_basis)==(15,"DAS")
    assert previous==before
