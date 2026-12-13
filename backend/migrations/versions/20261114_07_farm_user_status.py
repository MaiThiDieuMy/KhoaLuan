"""Allow administrators to suspend customer sign-in without deleting data."""

from alembic import op
import sqlalchemy as sa


revision = "20261114_07"
down_revision = "20261113_06"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("farm_users", sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("farm_users", "disabled_at")
