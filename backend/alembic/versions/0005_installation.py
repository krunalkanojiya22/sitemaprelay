"""Last installation check per site."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_installation"
down_revision = "0004_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sites", sa.Column("install_checked_at", sa.DateTime(timezone=True)))
    op.add_column("sites", sa.Column("install_report", postgresql.JSONB()))


def downgrade() -> None:
    op.drop_column("sites", "install_report")
    op.drop_column("sites", "install_checked_at")
