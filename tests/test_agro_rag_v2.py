from __future__ import annotations

import asyncio
import hashlib
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.models import AgroEvidence, AgroFact, AgroSourceVersion
from app.repositories.agro_rag_v2 import AgroRagV2Repository
from app.schemas.chat import ChatRequest
from app.services.agro_rag_v2.retrieval import (
    AgroRagV2Unavailable,
    UnsupportedCropError,
    V2KnowledgeRetriever,
    V2ScopeError,
    enrich_weather_query,
)
from app.services.chat.service import ChatService
from app.services.agro_rag_v2.risk import (
    FactScope,
    eligible_facts,
    evaluate_weather_modifiers,
    reference_comparisons,
)
from pipelines.knowledge import ingest as legacy_ingest
from pipelines.knowledge import agro_rag_v2 as v2_pipeline


def test_review_asset_cache_requires_exact_acquisition_hash(tmp_path):
    import hashlib
    candidate = {"canonical_url": "https://example.test/source.pdf", "asset_filename": "source.pdf"}
    key = hashlib.sha256(candidate["canonical_url"].encode()).hexdigest()[:16]
    (tmp_path / (key + ".pdf")).write_bytes(b"fixture original")
    with pytest.raises(ValueError, match="SHA-256"):
        v2_pipeline._review_source_asset(candidate, tmp_path)
    candidate["verified_sha256"] = hashlib.sha256(b"fixture original").hexdigest()
    assert v2_pipeline._review_source_asset(candidate, tmp_path)[0] == b"fixture original"
    (tmp_path / (key + ".pdf")).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="SHA-256"):
        v2_pipeline._review_source_asset(candidate, tmp_path)


def test_review_reimport_ignores_line_wrapping_but_keeps_age_basis():
    from sqlalchemy import create_engine, select, func
    from sqlalchemy.orm import Session
    from app.core.database import Base
    from app.models import AgroSource

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        source = AgroSource(source_id="s1", title="Fixture", canonical_url="https://example.test/source",
                            crop_id="ngo", production_system="upland", source_metadata={})
        version = AgroSourceVersion(source_version_id="v1", source_id="s1", content_hash="a" * 64,
                                    object_path="raw", locator={})
        session.add_all([source, version])
        session.flush()
        session.add(AgroEvidence(evidence_id="e1", source_version_id="v1", crop_id="ngo", production_system="upland",
                                 statement="Fixture  with\nline wrapping.", locator={"section": "1"}, evidence_kind="TEST",
                                 age_basis="DAS", age_min_days=5, age_max_days=7, review_status="REVIEW_REQUIRED"))
        session.flush()
        seed = {"locator": {"section": "1"}, "age_basis": "DAS", "age_min_days": 5, "age_max_days": 7}
        arguments = dict(session=session, source=source, version=version,
                         evidence_seeds=[(seed, "Fixture with line wrapping.")], crop_id="ngo", production_system="upland",
                         settings=SimpleNamespace(rag_v2_release_id="test"))
        assert v2_pipeline._repair_existing_candidate(**arguments)["evidence_created"] == 0
        seed["age_basis"] = "DAT"
        assert v2_pipeline._repair_existing_candidate(**arguments)["evidence_created"] == 1
        assert session.scalar(select(func.count()).select_from(AgroEvidence)) == 2


def test_review_import_reuses_only_checksum_valid_snapshot_with_exact_excerpt(monkeypatch) -> None:
    raw = b"archived technical page"
    source = SimpleNamespace(source_id="source-1")
    version = SimpleNamespace(object_path="raw", extracted_text_path="text", lifecycle_status="REVIEW_REQUIRED",
                              content_hash=hashlib.sha256(raw).hexdigest())

    class Session:
        def scalar(self, statement):
            return source

        def scalars(self, statement):
            return SimpleNamespace(all=lambda: [version])

    objects = {"raw": raw, "text": b"Exact agronomic excerpt."}
    monkeypatch.setattr(v2_pipeline, "ObjectStore", lambda: SimpleNamespace(get_bytes=objects.__getitem__))
    candidate = {"canonical_url": "https://example.org/source", "crop_id": "cai_xanh",
                 "production_system": "upland", "evidence_seeds": [
                     {"statement": "Exact agronomic excerpt.", "locator": {"section": "Care"}}]}
    assert v2_pipeline._verified_existing_snapshot(Session(), candidate)[0] is source
    objects["raw"] = b"corrupted snapshot"
    assert v2_pipeline._verified_existing_snapshot(Session(), candidate) is None
    objects["raw"] = raw
    candidate["evidence_seeds"][0]["statement"] = "Unsupported claim"
    assert v2_pipeline._verified_existing_snapshot(Session(), candidate) is None


def test_pending_import_preserves_published_source_scope_and_rights(monkeypatch):
    source = SimpleNamespace(lifecycle_status="PUBLISHED", source_metadata={
        "validation": {"geography": "Reviewed original scope"}, "license_notes": "Existing review"})
    candidate = {"crop_id": "cai_xanh", "production_system": "upland", "validation_status": "VALIDATED_FOR_REVIEW",
                 "title": "Fixture", "canonical_url": "https://example.test/source", "asset_filename": "source.html",
                 "evidence_seeds": [{"statement": "Fixture", "locator": {"section": "1"}}],
                 "validation": {"geography": "Proposed different scope"}, "license_notes": "Unreviewed notes"}
    monkeypatch.setattr(v2_pipeline, "_verified_existing_snapshot", lambda session, item: (source, object(), []))
    monkeypatch.setattr(v2_pipeline, "_repair_existing_candidate", lambda *args, **kwargs: {})
    result = v2_pipeline._import_candidate(SimpleNamespace(scalar=lambda statement: source), candidate, object())
    assert result["source_asset"] == "verified_minio_snapshot"
    assert source.source_metadata == {"validation": {"geography": "Reviewed original scope"}, "license_notes": "Existing review"}


@pytest.mark.parametrize("state", ["REJECTED", "SUPERSEDED"])
def test_import_never_reopens_rejected_source_or_acquires_it(monkeypatch, state):
    source = SimpleNamespace(source_id="protected-source", lifecycle_status=state,
                             source_metadata={"reason": "Existing reviewer decision"})
    candidate = {"crop_id": "cai_xanh", "production_system": "upland", "validation_status": "VALIDATED_FOR_REVIEW",
                 "title": "Fixture", "canonical_url": "https://example.test/source", "asset_filename": "source.html",
                 "evidence_seeds": [{"statement": "Fixture", "locator": {"section": "1"}}]}
    def forbidden(*args, **kwargs):
        pytest.fail("Protected source must be skipped before source acquisition or repair")
    monkeypatch.setattr(v2_pipeline, "_verified_existing_snapshot", forbidden)
    monkeypatch.setattr(v2_pipeline, "_review_source_asset", forbidden)
    result = v2_pipeline._import_candidate(SimpleNamespace(scalar=lambda statement: source), candidate, object())
    assert result["result"] == "skipped_rejected_source"
    assert source.lifecycle_status == state and source.source_metadata == {"reason": "Existing reviewer decision"}


def test_fact_draft_type_length_checked_before_database_write():
    with pytest.raises(ValueError, match="64-character"):
        v2_pipeline._validate_fact_drafts([({"fact_drafts": [{"fact_type": "x" * 65,
            "fact_payload": {"fact_scope": "CROP_GENERAL"}}]}, "Fixture")])


def test_primary_jats_xml_preserves_caption_without_fetching_dtd(monkeypatch):
    monkeypatch.setattr(v2_pipeline.urllib.request, "urlopen", lambda *args, **kwargs: pytest.fail("XML parsing must not fetch a DTD"))
    parts = legacy_ingest.extract_parts(b'<!DOCTYPE article SYSTEM "https://example.test/dtd"><article><fig id="fig3"><caption><p>second <italic>true</italic> leaf unfolded</p></caption></fig></article>', "primary.xml")
    assert "second true leaf unfolded" in " ".join(parts[0].text.split())
    with pytest.raises(legacy_ingest.ExtractionError, match="entity"):
        legacy_ingest.extract_parts(b'<!DOCTYPE x [<!ENTITY ext SYSTEM "file:///secret">]><x>&ext;</x>', "source.xml")


def _settings(**changes):
    values = {
        "qdrant_collection": "agri_knowledge",
        "rag_v2_collection": "agro_knowledge_v2",
        "rag_v2_release_id": "agro_v2_r1",
        "rag_v2_allowed_crops": "cai_xanh,xa_lach,rau_muong",
        "rag_v2_top_k": 6,
        "rag_v2_score_threshold": 0.35,
        "qdrant_url": "http://unused",
    }
    values.update(changes)
    values["rag_v2_crop_ids"] = frozenset(values["rag_v2_allowed_crops"].split(","))
    return SimpleNamespace(**values)


def test_v2_defaults_are_disabled_and_separate_from_v1() -> None:
    settings = Settings(_env_file=None)
    assert settings.rag_v1_writes_enabled is False
    assert settings.rag_v2_enabled is False
    assert settings.rag_v2_collection != settings.qdrant_collection
    assert settings.rag_v2_crop_ids == {"cai_xanh", "xa_lach", "rau_muong", "ngo", "cai_cuc"}


def test_v2_weather_query_anchors_keep_the_question_and_add_matching_topic() -> None:
    enriched = enrich_weather_query("Xà lách 15 DAS có nguy cơ nóng không ngày mai?")
    assert enriched.startswith("Xà lách 15 DAS")
    assert "temperature heat cold" in enriched
    assert "rain precipitation" not in enriched


def test_v2_missing_collection_is_fail_closed_and_never_created() -> None:
    class Client:
        def __init__(self) -> None:
            self.created = False

        def collection_exists(self, name: str) -> bool:
            assert name == "agro_knowledge_v2"
            return False

        def create_collection(self, **kwargs) -> None:
            self.created = True

    client = Client()
    retriever = V2KnowledgeRetriever(client=client, embedder=SimpleNamespace(), settings=_settings())
    with pytest.raises(AgroRagV2Unavailable, match="not provisioned"):
        retriever.search("test", crop_id="cai_xanh", production_system="upland", age_basis="DAS", age_days=12)
    assert client.created is False


def test_v2_search_uses_all_mandatory_server_side_filters() -> None:
    captured = []

    class Client:
        def collection_exists(self, name: str) -> bool:
            return True

        def query_points(self, **kwargs):
            captured.append(kwargs)
            payload = {
                "is_active": True,
                "review_status": "PUBLISHED",
                "release_id": "agro_v2_r1",
                "source_id": "source-1",
                "source_version_id": "version-1",
                "evidence_ids": ["evidence-1"],
                "fact_ids": ["fact-1"],
                "chunk_id": "evidence-1",
                "text": "Evidence text.",
                "title": "Verified source",
                "locator": {"section": "1"},
                "crop_id": "rau_muong",
                "production_system": "upland",
                "age_basis": "DAS",
                "age_min_days": 10,
                "age_max_days": 15,
                "fact_scope": "AGE_SPECIFIC",
                "stage_code": "EARLY_VEGETATIVE",
            }
            return SimpleNamespace(points=[SimpleNamespace(payload=payload, score=0.9)])

    retriever = V2KnowledgeRetriever(
        client=Client(), embedder=SimpleNamespace(encode_query=lambda question: [0.1, 0.2]), settings=_settings()
    )
    rows = retriever.search("rau muong", crop_id="rau_muong", production_system="upland", age_basis="DAS", age_days=12)
    assert [row.source_id for row in rows] == ["source-1"]
    mandatory = {"is_active", "review_status", "release_id", "crop_id", "production_system", "fact_scope"}
    assert all(mandatory <= {condition.key for condition in query["query_filter"].must} for query in captured)
    assert any("age_basis" in {condition.key for condition in query["query_filter"].must} for query in captured)
    assert all(query["collection_name"] == "agro_knowledge_v2" for query in captured)


def test_v2_scope_rejects_unsupported_crop_and_aquatic_rau_muong() -> None:
    class Client:
        def collection_exists(self, name: str) -> bool:
            return True

    retriever = V2KnowledgeRetriever(client=Client(), embedder=SimpleNamespace(), settings=_settings())
    with pytest.raises(UnsupportedCropError):
        retriever.search("ngo", crop_id="ngo", production_system="upland", age_basis="DAS", age_days=12)
    with pytest.raises(V2ScopeError, match="upland"):
        retriever.search("rau muong", crop_id="rau_muong", production_system="aquatic", age_basis="DAS", age_days=12)


def _v2_point(
    fact_scope: str,
    fact_id: str,
    *,
    crop_id: str = "xa_lach",
    age_basis: str | None = None,
    age_min_days: int | None = None,
    age_max_days: int | None = None,
    stage_code: str | None = None,
    review_status: str = "PUBLISHED",
) -> SimpleNamespace:
    return SimpleNamespace(
        score=0.9,
        payload={
            "is_active": True,
            "review_status": review_status,
            "release_id": "agro_v2_r1",
            "source_id": f"source-{fact_id}",
            "source_version_id": "version-1",
            "evidence_ids": [f"evidence-{fact_id}"],
            "fact_ids": [fact_id],
            "chunk_id": fact_id,
            "text": f"Evidence for {fact_id}.",
            "title": "Verified V2 source",
            "locator": {"section": fact_id},
            "crop_id": crop_id,
            "production_system": "upland",
            "age_basis": age_basis,
            "age_min_days": age_min_days,
            "age_max_days": age_max_days,
            "fact_scope": fact_scope,
            "stage_code": stage_code,
        },
    )


def test_v2_age_resolver_uses_age_then_matching_stage_then_general() -> None:
    queries = []

    class Client:
        def collection_exists(self, _name: str) -> bool:
            return True

        def query_points(self, **kwargs):
            queries.append(kwargs)
            scope = next(item.match.value for item in kwargs["query_filter"].must if item.key == "fact_scope")
            points = {
                "AGE_SPECIFIC": [_v2_point("AGE_SPECIFIC", "age", age_basis="DAS", age_min_days=10, age_max_days=20, stage_code="TRUE_LEAVES")],
                "STAGE_SPECIFIC": [_v2_point("STAGE_SPECIFIC", "stage", stage_code="TRUE_LEAVES")],
                "CROP_GENERAL": [_v2_point("CROP_GENERAL", "general")],
            }[scope]
            return SimpleNamespace(points=points)

    retriever = V2KnowledgeRetriever(
        client=Client(), embedder=SimpleNamespace(encode_query=lambda _question: [0.1]), settings=_settings()
    )
    rows = retriever.search("nhiet do", crop_id="xa_lach", production_system="upland", age_basis="DAS", age_days=15)
    assert [item.fact_scope for item in rows] == ["AGE_SPECIFIC", "STAGE_SPECIFIC", "CROP_GENERAL"]
    stage_query = queries[1]
    stage_match = next(item.match.any for item in stage_query["query_filter"].must if item.key == "stage_code")
    assert stage_match == ["TRUE_LEAVES"]


@pytest.mark.parametrize(
    ("crop_id", "age_days", "general_fact_id"),
    [
        ("cai_xanh", 12, "cai-general"),
        ("xa_lach", 15, "lettuce-temperature-general"),
        ("rau_muong", 20, "rau-muong-general"),
    ],
)
def test_v2_returns_general_context_without_inventing_a_stage(
    crop_id: str, age_days: int, general_fact_id: str
) -> None:
    queries = []

    class Client:
        def collection_exists(self, _name: str) -> bool:
            return True

        def query_points(self, **kwargs):
            queries.append(kwargs)
            scope = next(item.match.value for item in kwargs["query_filter"].must if item.key == "fact_scope")
            points = [_v2_point("CROP_GENERAL", general_fact_id, crop_id=crop_id)] if scope == "CROP_GENERAL" else []
            return SimpleNamespace(points=points)

    retriever = V2KnowledgeRetriever(
        client=Client(), embedder=SimpleNamespace(encode_query=lambda _question: [0.1]), settings=_settings()
    )
    rows = retriever.search("weather", crop_id=crop_id, production_system="upland", age_basis="DAS", age_days=age_days)
    assert [item.fact_scope for item in rows] == ["CROP_GENERAL"]
    assert all(
        not any(condition.key == "stage_code" for condition in query["query_filter"].must) for query in queries
    )


def test_v2_retrieval_rejects_review_required_points_even_if_a_client_returns_them() -> None:
    class Client:
        def collection_exists(self, _name: str) -> bool:
            return True

        def query_points(self, **_kwargs):
            return SimpleNamespace(points=[_v2_point("CROP_GENERAL", "staged", review_status="REVIEW_REQUIRED")])

    retriever = V2KnowledgeRetriever(
        client=Client(), embedder=SimpleNamespace(encode_query=lambda _question: [0.1]), settings=_settings()
    )
    with pytest.raises(AgroRagV2Unavailable, match="no approved V2 fact"):
        retriever.search("weather", crop_id="xa_lach", production_system="upland", age_basis="DAS", age_days=15)


def test_disabled_v2_chat_returns_unavailable_without_touching_v1_retriever() -> None:
    service = ChatService(SimpleNamespace())
    service.settings = SimpleNamespace(rag_v2_enabled=False, rag_v2_release_id="agro_v2_r1")
    request = ChatRequest(
        question="Can I water today?",
        crop="cai_xanh",
        crop_age_days=12,
        production_system="upland",
        age_basis="DAS",
        rag_version="v2",
        latitude=13.7,
        longitude=109.2,
    )
    response = asyncio.run(service.respond(request))
    assert response.status == "unavailable"
    assert response.knowledge_version == "v2"
    assert "No V1 fallback" in response.missing_information[0]


def test_v1_write_guard_blocks_legacy_ingest(monkeypatch) -> None:
    monkeypatch.setattr(legacy_ingest, "get_settings", lambda: SimpleNamespace(rag_v1_writes_enabled=False))
    with pytest.raises(legacy_ingest.LegacyWriteBlockedError):
        legacy_ingest.require_v1_writes_enabled("test")


def test_review_import_seed_validation_rejects_bad_excerpt_before_storage() -> None:
    seeds = [
        {"statement": "exact source sentence", "locator": {"section": "1"}},
        {"statement": "not present", "locator": {"section": "2"}},
    ]
    with pytest.raises(ValueError, match="could not be verified"):
        v2_pipeline._verified_evidence_seeds(seeds, "Exact source sentence.", "source-1")


def test_review_import_reuses_equivalent_extracted_text_despite_wrapper_churn(monkeypatch) -> None:
    version = SimpleNamespace(source_version_id="version-1", extracted_text_path="v2/source/extracted.txt")

    class Session:
        def scalars(self, _statement):
            return SimpleNamespace(all=lambda: [version])

    class Store:
        def get_bytes(self, object_path: str) -> bytes:
            assert object_path == "v2/source/extracted.txt"
            return b"The same source text, with   harmless whitespace."

    monkeypatch.setattr(v2_pipeline, "ObjectStore", lambda: Store())
    found = v2_pipeline._source_version_with_same_extracted_text(
        Session(), "source-1", "The same source text, with harmless whitespace."
    )
    assert found is version


def test_fact_creation_creates_review_required_draft_with_immutable_scope_and_citation() -> None:
    evidence = SimpleNamespace(
        evidence_id="evidence-1",
        source_version_id="version-1",
        crop_id="cai_xanh",
        production_system="upland",
        age_basis="DAS",
        age_min_days=10,
        age_max_days=15,
        stage_code="EARLY_VEGETATIVE",
        review_status="APPROVED",
        locator={"section": "2"},
        statement="Reviewed source statement.",
    )
    source_version = SimpleNamespace(source_version_id="version-1")

    class Session:
        def __init__(self) -> None:
            self.added = None

        def get(self, model, item_id):
            if model is AgroEvidence:
                return evidence
            if model is AgroSourceVersion:
                return source_version
            return None

        def scalar(self, statement):
            return None

        def add(self, item) -> None:
            self.added = item

        def flush(self) -> None:
            return None

    fact = AgroRagV2Repository(Session()).create_fact(
        "evidence-1",
        release_id="agro_v2_r1",
        fact_type="evidence_statement",
        fact_payload={
            "claim_type": "lifecycle_observation",
            "applicability": "test scope",
            "limitations": "test limits",
            "ignored": False,
        },
    )
    assert fact.crop_id == "cai_xanh"
    assert fact.age_basis == "DAS"
    assert fact.fact_payload["citation_locator"] == {"section": "2"}
    assert fact.fact_payload["evidence_statement"] == "Reviewed source statement."
    assert fact.review_status == "REVIEW_REQUIRED"


@pytest.mark.parametrize(
    ("stage_code", "payload_scope", "expected_scope"),
    [
        ("TWO_TO_THREE_TRUE_LEAVES", "STAGE_SPECIFIC", "STAGE_SPECIFIC"),
        (None, "CROP_GENERAL", "CROP_GENERAL"),
    ],
)
def test_fact_creation_preserves_stage_or_general_scope_without_inventing_days(
    stage_code: str | None, payload_scope: str, expected_scope: str
) -> None:
    evidence = SimpleNamespace(
        evidence_id="evidence-2", source_version_id="version-1", crop_id="xa_lach", production_system="upland",
        age_basis=None, age_min_days=None, age_max_days=None, stage_code=stage_code, review_status="REVIEW_REQUIRED",
        locator={"section": "source"}, statement="Source statement.",
    )
    source_version = SimpleNamespace(source_version_id="version-1")

    class Session:
        def get(self, model, _item_id):
            return evidence if model is AgroEvidence else source_version if model is AgroSourceVersion else None

        def scalar(self, _statement):
            return None

        def add(self, _item):
            return None

        def flush(self):
            return None

    fact = AgroRagV2Repository(Session()).create_fact(
        "evidence-2", release_id="agro_v2_r1", fact_type=f"{payload_scope.lower()}_test",
        fact_payload={
            "fact_scope": payload_scope,
            "claim_type": "source_observation",
            "applicability": "source scope",
            "limitations": "no age was supplied",
            "inference_risk": "do not infer an age",
            "weather_advisory_usefulness": "review context only",
        },
    )
    assert fact.age_basis is None and fact.age_min_days is None and fact.age_max_days is None
    assert fact.fact_payload["fact_scope"] == expected_scope
    assert fact.fact_payload.get("stage_code") == stage_code


def test_publish_rejects_fact_that_has_not_received_explicit_fact_approval() -> None:
    fact = SimpleNamespace(
        fact_id="fact-1", evidence_id="evidence-1", source_version_id="version-1",
        release_id="agro_v2_r1", review_status="REVIEW_REQUIRED",
    )
    evidence = SimpleNamespace(review_status="APPROVED")

    class Session:
        def get(self, model, item_id):
            if model is AgroFact:
                return fact
            if model is AgroEvidence:
                return evidence
            return None

    with pytest.raises(ValueError, match="explicit fact approval"):
        AgroRagV2Repository(Session()).publish_fact("fact-1", release_id="agro_v2_r1", reviewer="reviewer")


def test_fact_draft_contract_requires_applicability_and_limits() -> None:
    with pytest.raises(ValueError, match="applicability"):
        v2_pipeline._validate_fact_drafts([
            ({
                "age_basis": "DAS", "age_min_days": 1, "age_max_days": 2,
                "fact_drafts": [{"fact_type": "test", "fact_payload": {"claim_type": "test", "limitations": "known"}}],
            }, "source statement")
        ])


def test_staged_fact_manifest_requires_an_explicit_scope() -> None:
    with pytest.raises(ValueError, match="explicit fact_payload.fact_scope"):
        v2_pipeline._validate_staged_fact_drafts([
            {
                "evidence_id": "evidence-1",
                "fact_type": "context",
                "fact_payload": {
                    "claim_type": "source_context",
                    "applicability": "source scope",
                    "limitations": "known limits",
                },
            }
        ])


def test_weather_risk_requires_an_approved_age_scoped_cited_fact() -> None:
    fact = FactScope(
        fact_id="fact-1", evidence_id="evidence-1", crop_id="cai_xanh", production_system="upland",
        release_id="agro_v2_r1", age_basis="DAS", age_min_days=10, age_max_days=15, review_status="APPROVED",
        payload={
            "weather_condition": {"kind": "precipitation", "operator": ">=", "value": 5.0},
            "citation_locator": {"section": "weather response"},
        },
    )
    facts = eligible_facts([fact], crop_id="cai_xanh", production_system="upland", release_id="agro_v2_r1", age_basis="DAS", age_days=12)
    assert [item.fact_id for item in facts] == ["fact-1"]
    assert len(evaluate_weather_modifiers(facts, [{"kind": "precipitation", "value": 7.0}])) == 1
    assert not eligible_facts([fact], crop_id="cai_xanh", production_system="upland", release_id="agro_v2_r1", age_basis="DAS", age_days=16)


def test_weather_risk_never_uses_uncited_or_unapproved_condition() -> None:
    fact = FactScope(
        fact_id="fact-2", evidence_id="evidence-2", crop_id="xa_lach", production_system="upland",
        release_id="agro_v2_r1", age_basis="DAT", age_min_days=1, age_max_days=20, review_status="REVIEW_REQUIRED",
        payload={"weather_condition": {"kind": "temperature", "operator": ">", "value": 1.0}},
    )
    assert not eligible_facts([fact], crop_id="xa_lach", production_system="upland", release_id="agro_v2_r1", age_basis="DAT", age_days=5)


def test_weather_risk_never_treats_crop_general_context_as_an_age_specific_threshold() -> None:
    fact = FactScope(
        fact_id="general-temperature", evidence_id="evidence-general", crop_id="xa_lach", production_system="upland",
        release_id="agro_v2_r1", age_basis=None, age_min_days=None, age_max_days=None, review_status="PUBLISHED",
        payload={
            "fact_scope": "CROP_GENERAL",
            "weather_condition": {"kind": "temperature", "operator": ">=", "value": 25.0},
            "citation_locator": {"section": "source statement"},
        },
    )
    eligible = eligible_facts(
        [fact], crop_id="xa_lach", production_system="upland", release_id="agro_v2_r1", age_basis="DAS", age_days=15
    )
    assert eligible == []
    assert evaluate_weather_modifiers(eligible, [{"kind": "temperature", "value": 30.0}]) == []


def test_crop_general_reference_comparison_is_not_an_age_specific_risk() -> None:
    fact = FactScope(
        fact_id="general-reference", evidence_id="evidence-general", crop_id="xa_lach", production_system="upland",
        release_id="agro_v2_r1", age_basis=None, age_min_days=None, age_max_days=None, review_status="APPROVED",
        payload={
            "fact_scope": "CROP_GENERAL",
            "weather_dimensions": ["temperature"],
            "measurements": [{"variable": "source_growth_temperature", "min": 15, "max": 25, "unit": "°C"}],
            "citation_locator": {"page": 25, "section": "temperature"},
        },
    )
    comparisons = reference_comparisons([fact], [{"kind": "temperature", "value": 30.0, "unit": "°C"}])
    assert [(item.relation, item.reference_min, item.reference_max) for item in comparisons] == [("above_reference", 15.0, 25.0)]
    assert "not an age-specific" in comparisons[0].disclaimer
    assert evaluate_weather_modifiers([fact], [{"kind": "temperature", "value": 30.0}]) == []


def test_crop_general_reference_requires_matching_unit_and_supported_dimension() -> None:
    fact = FactScope(
        fact_id="general-kc", evidence_id="evidence-kc", crop_id="xa_lach", production_system="upland",
        release_id="agro_v2_r1", age_basis=None, age_min_days=None, age_max_days=None, review_status="PUBLISHED",
        payload={
            "fact_scope": "CROP_GENERAL",
            "weather_dimensions": ["water"],
            "measurements": [{"variable": "Kc_initial", "min": 0.4, "max": 0.5, "unit": "coefficient"}],
            "citation_locator": {"table": "Kc"},
        },
    )
    assert reference_comparisons([fact], [{"kind": "water", "value": 0.7, "unit": "coefficient"}]) == []


@pytest.mark.parametrize(
    ("kind", "variable", "minimum", "maximum", "unit", "observed"),
    [
        ("temperature", "source_growth_temperature", 15, 25, "°C", 30),
        ("humidity", "source_air_relative_humidity", 65, 75, "percent", 60),
        ("light", "source_daylight_duration", 10, 12, "hours_per_day", 11),
    ],
)
def test_general_reference_outputs_a_comparison_not_a_risk(
    kind: str, variable: str, minimum: int, maximum: int, unit: str, observed: int
) -> None:
    fact = FactScope(
        fact_id=f"general-{kind}", evidence_id=f"evidence-{kind}", crop_id="xa_lach", production_system="upland",
        release_id="agro_v2_r1", age_basis=None, age_min_days=None, age_max_days=None, review_status="PUBLISHED",
        payload={
            "fact_scope": "CROP_GENERAL", "weather_dimensions": [kind],
            "measurements": [{"variable": variable, "min": minimum, "max": maximum, "unit": unit}],
            "citation_locator": {"section": kind},
        },
    )
    comparison = reference_comparisons([fact], [{"kind": kind, "value": observed, "unit": unit}])
    assert len(comparison) == 1
    assert comparison[0].relation in {"below_reference", "within_reference", "above_reference"}
    assert evaluate_weather_modifiers([fact], [{"kind": kind, "value": observed}]) == []


@pytest.mark.parametrize("kind", ["rain", "wind", "water"])
def test_general_context_without_a_cited_numeric_relation_creates_no_automatic_risk(kind: str) -> None:
    fact = FactScope(
        fact_id=f"general-{kind}", evidence_id=f"evidence-{kind}", crop_id="rau_muong", production_system="upland",
        release_id="agro_v2_r1", age_basis=None, age_min_days=None, age_max_days=None, review_status="APPROVED",
        payload={"fact_scope": "CROP_GENERAL", "weather_dimensions": [kind], "citation_locator": {"section": kind}},
    )
    assert reference_comparisons([fact], [{"kind": kind, "value": 10.0, "unit": "mm"}]) == []
    assert evaluate_weather_modifiers([fact], [{"kind": kind, "value": 10.0}]) == []


@pytest.mark.parametrize(
    ("crop_id", "age_days"),
    [
        ("cai_xanh", 7), ("cai_xanh", 12), ("cai_xanh", 25),
        ("xa_lach", 5), ("xa_lach", 15), ("xa_lach", 30),
        ("rau_muong", 10), ("rau_muong", 20), ("rau_muong", 30),
    ],
)
def test_farmer_age_cases_do_not_surface_review_required_v2_facts(crop_id: str, age_days: int) -> None:
    """Real user age cases remain unavailable until the source/fact review gate.

    This deliberately has no weather fixture: the test proves that staged V2
    evidence cannot be turned into a weather claim or silently fall back to V1.
    """
    staged = FactScope(
        fact_id=f"{crop_id}-{age_days}", evidence_id="review-evidence", crop_id=crop_id,
        production_system="upland", release_id="agro_v2_r1", age_basis="DAS",
        age_min_days=0, age_max_days=90, review_status="REVIEW_REQUIRED",
        payload={"citation_locator": {"source": "real V2 review queue"}},
    )
    assert not eligible_facts(
        [staged], crop_id=crop_id, production_system="upland", release_id="agro_v2_r1",
        age_basis="DAS", age_days=age_days,
    )
