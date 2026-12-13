"""Add durable allow-listed admin operations."""
from alembic import op
import sqlalchemy as sa


revision = "20261025_02"
down_revision = "20261023_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_operations",
        sa.Column("operation_id", sa.String(length=36), primary_key=True),
        sa.Column("operation_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("progress", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("error_message", sa.Text()),
        sa.Column("actor", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_admin_operations_status_created", "admin_operations", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_admin_operations_status_created", table_name="admin_operations")
    op.drop_table("admin_operations")
