"""Add isolated, additive relational storage for Agro-RAG V2.

This migration intentionally creates only ``agro_*`` tables.  It neither
modifies nor reads legacy ``documents``/``advice_traces`` rows and has no
Qdrant or object-store side effects.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261031_04"
down_revision = "20261025_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agro_sources",
        sa.Column("source_id", sa.String(length=36), primary_key=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("source_org", sa.String(length=255), nullable=True),
        sa.Column("canonical_url", sa.String(length=2048), nullable=False),
        sa.Column("crop_id", sa.String(length=64), nullable=False),
        sa.Column("production_system", sa.String(length=64), nullable=False),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("source_metadata", sa.JSON(), nullable=False),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("canonical_url", "crop_id", "production_system", name="uq_agro_source_scope"),
    )
    op.create_index("ix_agro_sources_scope_status", "agro_sources", ["crop_id", "production_system", "lifecycle_status"])

    op.create_table(
        "agro_source_versions",
        sa.Column("source_version_id", sa.String(length=36), primary_key=True),
        sa.Column("source_id", sa.String(length=36), sa.ForeignKey("agro_sources.source_id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("object_path", sa.String(length=512), nullable=False),
        sa.Column("extracted_text_path", sa.String(length=512), nullable=True),
        sa.Column("locator", sa.JSON(), nullable=False),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source_id", "version_number", name="uq_agro_source_version_number"),
        sa.UniqueConstraint("source_id", "content_hash", name="uq_agro_source_version_hash"),
    )
    op.create_index("ix_agro_source_versions_status", "agro_source_versions", ["lifecycle_status"])

    op.create_table(
        "agro_evidence",
        sa.Column("evidence_id", sa.String(length=36), primary_key=True),
        sa.Column("source_version_id", sa.String(length=36), sa.ForeignKey("agro_source_versions.source_version_id", ondelete="CASCADE"), nullable=False),
        sa.Column("crop_id", sa.String(length=64), nullable=False),
        sa.Column("production_system", sa.String(length=64), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("locator", sa.JSON(), nullable=False),
        sa.Column("evidence_kind", sa.String(length=64), nullable=False),
        sa.Column("age_basis", sa.String(length=16), nullable=True),
        sa.Column("age_min_days", sa.Integer(), nullable=True),
        sa.Column("age_max_days", sa.Integer(), nullable=True),
        sa.Column("stage_code", sa.String(length=64), nullable=True),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("reviewer", sa.String(length=120), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agro_evidence_retrieval_scope", "agro_evidence", ["crop_id", "production_system", "review_status", "age_basis"])
    op.create_index("ix_agro_evidence_source_version", "agro_evidence", ["source_version_id"])

    op.create_table(
        "agro_facts",
        sa.Column("fact_id", sa.String(length=36), primary_key=True),
        sa.Column("evidence_id", sa.String(length=36), sa.ForeignKey("agro_evidence.evidence_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_version_id", sa.String(length=36), sa.ForeignKey("agro_source_versions.source_version_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("crop_id", sa.String(length=64), nullable=False),
        sa.Column("production_system", sa.String(length=64), nullable=False),
        sa.Column("release_id", sa.String(length=120), nullable=False),
        sa.Column("fact_type", sa.String(length=64), nullable=False),
        sa.Column("fact_payload", sa.JSON(), nullable=False),
        sa.Column("age_basis", sa.String(length=16), nullable=True),
        sa.Column("age_min_days", sa.Integer(), nullable=True),
        sa.Column("age_max_days", sa.Integer(), nullable=True),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agro_facts_release_scope", "agro_facts", ["release_id", "crop_id", "production_system", "review_status"])
    op.create_index("ix_agro_facts_evidence", "agro_facts", ["evidence_id"])

    op.create_table(
        "agro_ingest_runs",
        sa.Column("run_id", sa.String(length=36), primary_key=True),
        sa.Column("release_id", sa.String(length=120), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("requested_by", sa.String(length=120), nullable=False),
        sa.Column("source_count", sa.Integer(), nullable=False),
        sa.Column("evidence_count", sa.Integer(), nullable=False),
        sa.Column("vector_count", sa.Integer(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agro_ingest_runs_release_status", "agro_ingest_runs", ["release_id", "status", "started_at"])


def downgrade() -> None:
    op.drop_index("ix_agro_ingest_runs_release_status", table_name="agro_ingest_runs")
    op.drop_table("agro_ingest_runs")
    op.drop_index("ix_agro_facts_evidence", table_name="agro_facts")
    op.drop_index("ix_agro_facts_release_scope", table_name="agro_facts")
    op.drop_table("agro_facts")
    op.drop_index("ix_agro_evidence_source_version", table_name="agro_evidence")
    op.drop_index("ix_agro_evidence_retrieval_scope", table_name="agro_evidence")
    op.drop_table("agro_evidence")
    op.drop_index("ix_agro_source_versions_status", table_name="agro_source_versions")
    op.drop_table("agro_source_versions")
    op.drop_index("ix_agro_sources_scope_status", table_name="agro_sources")
    op.drop_table("agro_sources")
