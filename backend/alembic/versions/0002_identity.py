"""Users, workspaces, sessions, invitations, password resets, audit, auth limits."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_identity"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

ROLE_CHECK = "role IN ('owner', 'editor')"


def ts(name, nullable=False, default=False):
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default else None,
    )


def uid(name="id", *fk, nullable=False):
    return sa.Column(name, sa.Uuid(), *fk, nullable=nullable)


def ref(table, ondelete="CASCADE"):
    return sa.ForeignKey(f"{table}.id", ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "users",
        uid(),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_operator", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        ts("created_at", default=True),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
    )
    op.create_table(
        "workspaces",
        uid(),
        sa.Column("name", sa.String(80), nullable=False),
        ts("created_at", default=True),
        sa.PrimaryKeyConstraint("id", name="pk_workspaces"),
    )
    op.create_table(
        "memberships",
        uid("workspace_id", ref("workspaces")),
        uid("user_id", ref("users")),
        sa.Column("role", sa.String(16), nullable=False),
        ts("created_at", default=True),
        sa.PrimaryKeyConstraint("workspace_id", "user_id", name="pk_memberships"),
        sa.CheckConstraint(ROLE_CHECK, name=op.f("ck_memberships_role")),
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_table(
        "sessions",
        uid(),
        uid("user_id", ref("users")),
        sa.Column("token_hash", sa.String(64), nullable=False),
        ts("created_at", default=True),
        ts("last_seen_at", default=True),
        ts("expires_at"),
        sa.PrimaryKeyConstraint("id", name="pk_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"])
    op.create_table(
        "invitations",
        uid(),
        uid("workspace_id", ref("workspaces")),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        uid("created_by", ref("users", "SET NULL"), nullable=True),
        ts("created_at", default=True),
        ts("expires_at"),
        ts("redeemed_at", nullable=True),
        uid("redeemed_by", ref("users", "SET NULL"), nullable=True),
        ts("revoked_at", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_invitations"),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
        sa.CheckConstraint(ROLE_CHECK, name=op.f("ck_invitations_role")),
        sa.CheckConstraint(
            "redeemed_at IS NULL OR revoked_at IS NULL",
            name=op.f("ck_invitations_single_outcome"),
        ),
    )
    op.create_index("ix_invitations_workspace_id", "invitations", ["workspace_id"])
    op.create_index(
        "uq_invitations_open_email",
        "invitations",
        ["workspace_id", "email"],
        unique=True,
        postgresql_where=sa.text("redeemed_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_table(
        "password_resets",
        uid(),
        uid("user_id", ref("users")),
        sa.Column("token_hash", sa.String(64), nullable=False),
        ts("created_at", default=True),
        ts("expires_at"),
        ts("used_at", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_password_resets"),
        sa.UniqueConstraint("token_hash", name="uq_password_resets_token_hash"),
    )
    op.create_index("ix_password_resets_user_id", "password_resets", ["user_id"])
    op.create_table(
        "audit_events",
        uid(),
        uid("workspace_id", nullable=True),
        uid("actor_user_id", nullable=True),
        sa.Column("actor", sa.String(254), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        ts("created_at", default=True),
        sa.PrimaryKeyConstraint("id", name="pk_audit_events"),
    )
    op.create_index("ix_audit_events_workspace_id", "audit_events", ["workspace_id"])
    op.create_table(
        "auth_attempts",
        sa.Column("key", sa.String(64), nullable=False),
        ts("window_start"),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("key", "window_start", name="pk_auth_attempts"),
    )
    op.create_index("ix_auth_attempts_window_start", "auth_attempts", ["window_start"])


def downgrade() -> None:
    for table in (
        "auth_attempts",
        "audit_events",
        "password_resets",
        "invitations",
        "sessions",
        "memberships",
        "workspaces",
        "users",
    ):
        op.drop_table(table)
