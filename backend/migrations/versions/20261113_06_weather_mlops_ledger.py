"""Add the durable Weather MLOps control ledger.

Revision ID: 20261113_06
Revises: 20261111_05
"""

from alembic import op
import sqlalchemy as sa


revision = "20261113_06"
down_revision = "20261111_05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weather_mlops_runs",
        sa.Column("mlops_run_id", sa.String(length=36), primary_key=True),
        sa.Column("task_type", sa.String(length=48), nullable=False),
        sa.Column("cohort_key", sa.String(length=160), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_product", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("input_manifest", sa.JSON(), nullable=False),
        sa.Column("output_manifest", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("task_type", "cohort_key", name="uq_weather_mlops_task_cohort"),
    )
    op.create_index(
        "ix_weather_mlops_status_schedule",
        "weather_mlops_runs",
        ["status", "scheduled_for", "next_retry_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_weather_mlops_status_schedule", table_name="weather_mlops_runs")
    op.drop_table("weather_mlops_runs")
