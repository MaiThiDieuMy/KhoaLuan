"""initial decision-engine schema

Revision ID: 20261022_01
Revises:
Create Date: 2026-10-22
"""
from alembic import op
import sqlalchemy as sa


revision = "20261022_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weather_grids",
        sa.Column("grid_id", sa.String(length=36), primary_key=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("service_metadata", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("latitude", "longitude", name="uq_weather_grid_coordinate"),
    )
    op.create_table(
        "forecast_runs",
        sa.Column("run_id", sa.String(length=36), primary_key=True),
        sa.Column("run_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("model_version", sa.String(length=120), nullable=False),
        sa.Column("processing_version", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("source_hash", sa.String(length=64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("run_time", "source", "model_version", "processing_version", name="uq_forecast_run_identity"),
    )
    op.create_index("ix_forecast_runs_status_time", "forecast_runs", ["status", "run_time"])
    op.create_table(
        "forecast_values",
        sa.Column("value_id", sa.String(length=36), primary_key=True),
        sa.Column("run_id", sa.String(length=36), sa.ForeignKey("forecast_runs.run_id", ondelete="CASCADE"), nullable=False),
        sa.Column("grid_id", sa.String(length=36), sa.ForeignKey("weather_grids.grid_id"), nullable=False),
        sa.Column("valid_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lead_time_hours", sa.Integer(), nullable=False),
        sa.Column("target", sa.String(length=32), nullable=False),
        sa.Column("raw_value", sa.Float(), nullable=False),
        sa.Column("corrected_value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=64), nullable=False),
        sa.Column("interval_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interval_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quality_flags", sa.JSON(), nullable=False),
        sa.UniqueConstraint("run_id", "grid_id", "valid_time", "target", "interval_start", "interval_end", name="uq_forecast_value_identity"),
    )
    op.create_index("ix_forecast_values_lookup", "forecast_values", ["run_id", "grid_id", "valid_time"])
    op.create_table(
        "forecast_import_jobs",
        sa.Column("job_id", sa.String(length=36), primary_key=True),
        sa.Column("object_path", sa.String(length=512), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=128)),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("run_time", sa.DateTime(timezone=True)),
        sa.Column("model_version", sa.String(length=120), nullable=False),
        sa.Column("processing_version", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "documents",
        sa.Column("document_id", sa.String(length=36), primary_key=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("source_org", sa.String(length=255)),
        sa.Column("source_url", sa.String(length=2048)),
        sa.Column("published_date", sa.String(length=32)),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("object_path", sa.String(length=512), nullable=False),
        sa.Column("clean_text_path", sa.String(length=512)),
        sa.Column("content_hash", sa.String(length=64)),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("crop_tags", sa.JSON(), nullable=False),
        sa.Column("knowledge_group", sa.String(length=64)),
        sa.Column("geography", sa.String(length=255)),
        sa.Column("ingestion_error", sa.Text()),
    )
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"])
    op.create_index("ix_documents_status", "documents", ["status"])
    op.create_table(
        "conversations",
        sa.Column("conversation_id", sa.String(length=36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.String(length=500)),
    )
    op.create_table(
        "messages",
        sa.Column("message_id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.conversation_id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("message_metadata", sa.JSON(), nullable=False),
    )
    op.create_index("ix_messages_conversation_created", "messages", ["conversation_id", "created_at"])
    op.create_table(
        "advice_traces",
        sa.Column("trace_id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("conversations.conversation_id"), nullable=False),
        sa.Column("request_normalized", sa.JSON(), nullable=False),
        sa.Column("weather_context", sa.JSON(), nullable=False),
        sa.Column("forecast_run_id", sa.String(length=36), sa.ForeignKey("forecast_runs.run_id")),
        sa.Column("model_version", sa.String(length=120)),
        sa.Column("document_chunk_ids", sa.JSON(), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("llm_model", sa.String(length=120)),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("advice_traces")
    op.drop_index("ix_messages_conversation_created", table_name="messages")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_index("ix_documents_status", table_name="documents")
    op.drop_index("ix_documents_content_hash", table_name="documents")
    op.drop_table("documents")
    op.drop_table("forecast_import_jobs")
    op.drop_index("ix_forecast_values_lookup", table_name="forecast_values")
    op.drop_table("forecast_values")
    op.drop_index("ix_forecast_runs_status_time", table_name="forecast_runs")
    op.drop_table("forecast_runs")
    op.drop_table("weather_grids")
