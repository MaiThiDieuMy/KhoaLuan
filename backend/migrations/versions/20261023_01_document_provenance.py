"""Add source provenance and retrieval scope for crawled documents.

Revision ID: 20261023_01
Revises: 20261022_01
Create Date: 2026-10-23
"""
from alembic import op
import sqlalchemy as sa


revision = "20261023_01"
down_revision = "20261022_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("ingest_text_path", sa.String(length=512), nullable=True))
    op.add_column(
        "documents",
        sa.Column("retrieval_scope", sa.String(length=32), nullable=False, server_default="advisory"),
    )
    op.add_column(
        "documents",
        sa.Column("source_metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )
    op.alter_column("documents", "retrieval_scope", server_default=None)
    op.alter_column("documents", "source_metadata", server_default=None)


def downgrade() -> None:
    op.drop_column("documents", "source_metadata")
    op.drop_column("documents", "retrieval_scope")
    op.drop_column("documents", "ingest_text_path")
