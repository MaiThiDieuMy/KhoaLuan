"""Add customer accounts, saved garden locations and conversation ownership."""

from alembic import op
import sqlalchemy as sa


revision = "20261111_05"
down_revision = "20261031_04"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "farm_users",
        sa.Column("user_id", sa.String(length=36), primary_key=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("location_label", sa.String(length=500), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("email", name="uq_farm_users_email"),
    )
    op.create_table(
        "farm_user_sessions",
        sa.Column("session_id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("farm_users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("token_hash", name="uq_farm_user_sessions_token_hash"),
    )
    op.create_index("ix_farm_user_sessions_user_expires", "farm_user_sessions", ["user_id", "expires_at"])
    op.create_index("ix_farm_user_sessions_expires_at", "farm_user_sessions", ["expires_at"])
    op.add_column("conversations", sa.Column("user_id", sa.String(length=36), nullable=True))
    op.create_foreign_key("fk_conversations_user_id", "conversations", "farm_users", ["user_id"], ["user_id"], ondelete="SET NULL")
    op.create_index("ix_conversations_user_updated", "conversations", ["user_id", "updated_at"])


def downgrade() -> None:
    op.drop_index("ix_conversations_user_updated", table_name="conversations")
    op.drop_constraint("fk_conversations_user_id", "conversations", type_="foreignkey")
    op.drop_column("conversations", "user_id")
    op.drop_index("ix_farm_user_sessions_expires_at", table_name="farm_user_sessions")
    op.drop_index("ix_farm_user_sessions_user_expires", table_name="farm_user_sessions")
    op.drop_table("farm_user_sessions")
    op.drop_table("farm_users")
