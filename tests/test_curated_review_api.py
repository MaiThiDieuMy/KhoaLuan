"""Project review records real actors and never grants rights implicitly."""
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.routes import admin
from app.core.database import Base, get_db
from app.core.security import require_admin
from app.main import app
from app.models import AdminOperation, AgroSource


def test_curated_review_is_admin_only():
    assert TestClient(app).get("/api/admin/rag-v2/curated-review").status_code == 401


def test_curated_admin_review_requires_explicit_rights_and_records_actor(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(AgroSource(source_id="source-one", title="Source", canonical_url="https://example.org/source",
                               crop_id="cai_xanh", production_system="upland"))
        session.commit()

    def db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[require_admin] = lambda: "project-owner"
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(rag_v2_write_enabled=True,
                                                                         rag_v2_release_id="agro_v2_r1",
                                                                         agro_curated_release_id=""))
    monkeypatch.setattr(admin, "_curated_review_rows", lambda _session: [{
        "source_id": "source-one", "source_version_id": "version-one", "source_sha256": "abc",
        "source_url": "https://example.org/source", "fact_id": "fact-one", "evidence_id": "evidence-one",
    }])
    client = TestClient(app)
    source_url = "/api/admin/rag-v2/curated-review/sources/source-one/rights"
    try:
        denied = client.post(source_url, json={"decision": "RIGHTS_VERIFIED", "reason": "Permission confirmed",
            "snapshot_allowed": True, "quote_allowed": True, "embedding_allowed": True,
            "excerpt_publication_allowed": True})
        assert denied.status_code == 422
        with Session(engine) as session:
            assert session.scalars(select(AdminOperation)).all() == []
        saved = client.post(source_url, json={"decision": "NEEDS_REVIEW", "reason": "No reuse permission found",
            "snapshot_allowed": False, "quote_allowed": False, "embedding_allowed": False,
            "excerpt_publication_allowed": False})
        assert saved.status_code == 200
        fact = client.post("/api/admin/rag-v2/curated-review/facts/fact-one", json={
            "decision": "NEEDS_REVIEW", "reason": "Local applicability is uncertain",
            "applicability": "Upland leafy vegetables only"})
        assert fact.status_code == 200
        with Session(engine) as session:
            rows = session.scalars(select(AdminOperation).order_by(AdminOperation.created_at)).all()
            assert [row.operation_type for row in rows] == ["curated_source_rights", "curated_fact_review"]
            assert all(row.actor == "project-owner" and row.completed_at is not None for row in rows)
            assert rows[1].payload["fact_id"] == "fact-one"
            assert rows[1].payload["evidence_id"] == "evidence-one"
            assert rows[1].payload["source_hash"] == "abc"
    finally:
        app.dependency_overrides.clear()
