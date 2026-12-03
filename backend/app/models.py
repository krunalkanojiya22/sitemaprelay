import uuid
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

ROLE_CHECK = "role IN ('owner', 'editor')"
Timestamp = DateTime(timezone=True)
EMBEDDING_DIMENSION = 768


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(Timestamp, server_default=func.now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_operator: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    created_at: Mapped[datetime] = created()


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = created()


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (CheckConstraint(ROLE_CHECK, name="role"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = created()


class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = created()
    last_seen_at: Mapped[datetime] = mapped_column(Timestamp, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(Timestamp)


class Invitation(Base):
    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint(ROLE_CHECK, name="role"),
        CheckConstraint("redeemed_at IS NULL OR revoked_at IS NULL", name="single_outcome"),
        Index(
            "uq_invitations_open_email",
            "workspace_id",
            "email",
            unique=True,
            postgresql_where=text("redeemed_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(Timestamp)
    redeemed_at: Mapped[datetime | None] = mapped_column(Timestamp)
    redeemed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    revoked_at: Mapped[datetime | None] = mapped_column(Timestamp)


class PasswordReset(Base):
    __tablename__ = "password_resets"

    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(Timestamp)
    used_at: Mapped[datetime | None] = mapped_column(Timestamp)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = pk()
    # No foreign keys: history must outlive the rows it describes.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    actor_user_id: Mapped[uuid.UUID | None]
    actor: Mapped[str] = mapped_column(String(254))
    action: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = created()


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(Timestamp, primary_key=True, index=True)
    count: Mapped[int]


def site_id_column(**kwargs) -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), **kwargs)


class Site(Base):
    __tablename__ = "sites"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_verification', 'active', 'disabled', 'deleting')", name="status"
        ),
        CheckConstraint("status != 'active' OR verified_at IS NOT NULL", name="active_verified"),
        # One active site per origin across every workspace.
        Index(
            "uq_sites_active_origin",
            "origin",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "uq_sites_workspace_origin",
            "workspace_id",
            "origin",
            unique=True,
            postgresql_where=text("status != 'deleting'"),
        ),
    )

    id: Mapped[uuid.UUID] = pk()
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    site_key: Mapped[str] = mapped_column(String(64), unique=True)
    origin: Mapped[str] = mapped_column(String(300))
    sitemap_url: Mapped[str | None] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(24))
    # Bumped whenever running jobs must stop publishing.
    generation: Mapped[int] = mapped_column(default=1, server_default=text("1"))
    verified_at: Mapped[datetime | None] = mapped_column(Timestamp)
    next_sync_at: Mapped[datetime | None] = mapped_column(Timestamp)
    install_checked_at: Mapped[datetime | None] = mapped_column(Timestamp)
    install_report: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    last_successful_sync_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = created()


class SiteHost(Base):
    __tablename__ = "site_hosts"
    __table_args__ = (
        UniqueConstraint("site_id", "host"),
        Index(
            "uq_site_hosts_primary",
            "site_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
    )

    id: Mapped[uuid.UUID] = pk()
    site_id: Mapped[uuid.UUID] = site_id_column()
    host: Mapped[str] = mapped_column(String(253))
    is_primary: Mapped[bool]
    token: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(Timestamp)
    verified_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = created()


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (
        UniqueConstraint("site_id", "id"),
        UniqueConstraint("site_id", "url"),
        Index("ix_pages_search_vector", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = pk()
    site_id: Mapped[uuid.UUID] = site_id_column()
    url: Mapped[str] = mapped_column(String(2000))
    title: Mapped[str] = mapped_column(String(300))
    headings: Mapped[list] = mapped_column(JSONB)
    content_hash: Mapped[str] = mapped_column(String(64))
    snippet_limit: Mapped[int | None]
    # Weighted title (A), headings (B) and body (C).
    search_vector: Mapped[str] = mapped_column(TSVECTOR)
    last_indexed_at: Mapped[datetime] = mapped_column(Timestamp)


class Source(Base):
    """A URL listed in the sitemap. Several sources can share one canonical page."""

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("site_id", "id"),
        UniqueConstraint("site_id", "url"),
        ForeignKeyConstraint(["site_id", "page_id"], ["pages.site_id", "pages.id"]),
        CheckConstraint("state IN ('pending', 'indexed', 'skipped', 'failed')", name="state"),
        Index("ix_sources_site_id_canonical_url", "site_id", "canonical_url"),
        Index("ix_sources_site_id_page_id", "site_id", "page_id"),
    )

    id: Mapped[uuid.UUID] = pk()
    site_id: Mapped[uuid.UUID] = site_id_column()
    url: Mapped[str] = mapped_column(String(2000))
    state: Mapped[str] = mapped_column(String(16))
    reason_code: Mapped[str | None] = mapped_column(String(64))
    page_id: Mapped[uuid.UUID | None]
    # The last eligible copy; kept through temporary failures.
    canonical_url: Mapped[str | None] = mapped_column(String(2000))
    document: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    content_hash: Mapped[str | None] = mapped_column(String(64))
    extractor_version: Mapped[int | None]
    etag: Mapped[str | None] = mapped_column(String(500))
    last_modified: Mapped[str | None] = mapped_column(String(100))
    fetched_at: Mapped[datetime | None] = mapped_column(Timestamp)
    listed_run_id: Mapped[uuid.UUID | None]  # latest discovery that listed the URL
    processed_run_id: Mapped[uuid.UUID | None]  # latest run that counted an outcome


class Passage(Base):
    __tablename__ = "passages"
    __table_args__ = (
        UniqueConstraint("site_id", "id"),
        ForeignKeyConstraint(
            ["site_id", "page_id"], ["pages.site_id", "pages.id"], ondelete="CASCADE"
        ),
        Index("ix_passages_site_id_page_id", "site_id", "page_id"),
        Index("ix_passages_search_vector", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = pk()
    site_id: Mapped[uuid.UUID] = site_id_column()
    page_id: Mapped[uuid.UUID]
    ordinal: Mapped[int]
    heading: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    # Hash of exactly what is embedded (title, heading, text); older vectors never match.
    embed_hash: Mapped[str] = mapped_column(String(64))
    search_vector: Mapped[str] = mapped_column(TSVECTOR)


class EmbeddingTask(Base):
    """Passages waiting for an embedding."""

    __tablename__ = "embedding_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["site_id", "passage_id"], ["passages.site_id", "passages.id"], ondelete="CASCADE"
        ),
    )

    site_id: Mapped[uuid.UUID] = site_id_column(primary_key=True)
    passage_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    created_at: Mapped[datetime] = created()


class PassageEmbedding(Base):
    __tablename__ = "passage_embeddings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["site_id", "passage_id"], ["passages.site_id", "passages.id"], ondelete="CASCADE"
        ),
    )

    site_id: Mapped[uuid.UUID] = site_id_column(primary_key=True)
    passage_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    model: Mapped[str] = mapped_column(String(100))
    revision: Mapped[str] = mapped_column(String(100))
    input_hash: Mapped[str] = mapped_column(String(64))
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSION))
    created_at: Mapped[datetime] = created()


class SearchStat(Base):
    """Daily search counts per site. Queries themselves are never stored."""

    __tablename__ = "search_stats"
    __table_args__ = (CheckConstraint("mode IN ('keyword', 'hybrid')", name="mode"),)

    site_id: Mapped[uuid.UUID] = site_id_column(primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), primary_key=True)
    # Why semantic retrieval was not used; "none" when nothing went wrong.
    fallback: Mapped[str] = mapped_column(String(32), primary_key=True)
    count: Mapped[int]


class SyncRun(Base):
    __tablename__ = "sync_runs"
    __table_args__ = (
        CheckConstraint("trigger IN ('initial', 'manual', 'scheduled', 'enabled')", name="trigger"),
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name="status",
        ),
        Index(
            "uq_sync_runs_active_site",
            "site_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("ix_sync_runs_site_id_created_at", "site_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = pk()
    site_id: Mapped[uuid.UUID] = site_id_column()
    generation: Mapped[int]
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    run_after: Mapped[datetime] = mapped_column(Timestamp)
    lease_token: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(Timestamp)
    discovery_complete: Mapped[bool | None]
    discovered: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    indexed: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    unchanged: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    skipped: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    failed: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    removed: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    failure_code: Mapped[str | None] = mapped_column(String(64))
    failure_message: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = created()
    started_at: Mapped[datetime | None] = mapped_column(Timestamp)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp)
