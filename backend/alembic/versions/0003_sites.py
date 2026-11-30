"""Sites, verified hosts, sources, pages, passages, embedding queue and sync runs."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_sites"
down_revision = "0002_identity"
branch_labels = None
depends_on = None


def ts(name, nullable=True, default=False):
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=nullable,
        server_default=sa.func.now() if default else None,
    )


def uid(name="id", nullable=False):
    return sa.Column(name, sa.Uuid(), nullable=nullable)


def text_col(name, length=None, nullable=False):
    return sa.Column(name, sa.String(length) if length else sa.Text(), nullable=nullable)


def num(name, nullable=False, default=None):
    return sa.Column(
        name,
        sa.Integer(),
        nullable=nullable,
        server_default=sa.text(default) if default else None,
    )


def site_fk(table):
    return sa.ForeignKeyConstraint(
        ["site_id"], ["sites.id"], name=f"fk_{table}_site_id", ondelete="CASCADE"
    )


def upgrade() -> None:
    op.create_table(
        "sites",
        uid(),
        uid("workspace_id"),
        text_col("site_key", 64),
        text_col("origin", 300),
        text_col("sitemap_url", 2000, True),
        text_col("status", 24),
        num("generation", default="1"),
        ts("verified_at"),
        ts("next_sync_at"),
        ts("last_successful_sync_at"),
        ts("created_at", False, True),
        sa.PrimaryKeyConstraint("id", name="pk_sites"),
        sa.UniqueConstraint("site_key", name="uq_sites_site_key"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name="fk_sites_workspace_id", ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "status IN ('pending_verification', 'active', 'disabled', 'deleting')",
            name=op.f("ck_sites_status"),
        ),
        sa.CheckConstraint(
            "status != 'active' OR verified_at IS NOT NULL",
            name=op.f("ck_sites_active_verified"),
        ),
    )
    op.create_index("ix_sites_workspace_id", "sites", ["workspace_id"])
    op.create_index(
        "uq_sites_active_origin",
        "sites",
        ["origin"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "uq_sites_workspace_origin",
        "sites",
        ["workspace_id", "origin"],
        unique=True,
        postgresql_where=sa.text("status != 'deleting'"),
    )

    op.create_table(
        "site_hosts",
        uid(),
        uid("site_id"),
        text_col("host", 253),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        text_col("token", 64),
        ts("expires_at", False),
        ts("verified_at"),
        ts("created_at", False, True),
        sa.PrimaryKeyConstraint("id", name="pk_site_hosts"),
        sa.UniqueConstraint("site_id", "host", name="uq_site_hosts_site_id_host"),
        site_fk("site_hosts"),
    )
    op.create_index(
        "uq_site_hosts_primary",
        "site_hosts",
        ["site_id"],
        unique=True,
        postgresql_where=sa.text("is_primary"),
    )

    op.create_table(
        "pages",
        uid(),
        uid("site_id"),
        text_col("url", 2000),
        text_col("title", 300),
        sa.Column("headings", postgresql.JSONB(), nullable=False),
        text_col("content_hash", 64),
        num("snippet_limit", True),
        ts("last_indexed_at", False),
        sa.PrimaryKeyConstraint("id", name="pk_pages"),
        sa.UniqueConstraint("site_id", "id", name="uq_pages_site_id_id"),
        sa.UniqueConstraint("site_id", "url", name="uq_pages_site_id_url"),
        site_fk("pages"),
    )

    op.create_table(
        "sources",
        uid(),
        uid("site_id"),
        text_col("url", 2000),
        text_col("state", 16),
        text_col("reason_code", 64, True),
        uid("page_id", True),
        text_col("canonical_url", 2000, True),
        sa.Column("document", postgresql.JSONB(), nullable=True),
        text_col("content_hash", 64, True),
        num("extractor_version", True),
        text_col("etag", 500, True),
        text_col("last_modified", 100, True),
        ts("fetched_at"),
        uid("listed_run_id", True),
        uid("processed_run_id", True),
        sa.PrimaryKeyConstraint("id", name="pk_sources"),
        sa.UniqueConstraint("site_id", "id", name="uq_sources_site_id_id"),
        sa.UniqueConstraint("site_id", "url", name="uq_sources_site_id_url"),
        site_fk("sources"),
        sa.ForeignKeyConstraint(
            ["site_id", "page_id"],
            ["pages.site_id", "pages.id"],
            name="fk_sources_site_id_page_id",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'indexed', 'skipped', 'failed')",
            name=op.f("ck_sources_state"),
        ),
    )
    op.create_index("ix_sources_site_id_canonical_url", "sources", ["site_id", "canonical_url"])
    op.create_index("ix_sources_site_id_page_id", "sources", ["site_id", "page_id"])

    op.create_table(
        "passages",
        uid(),
        uid("site_id"),
        uid("page_id"),
        num("ordinal"),
        text_col("heading", 300),
        text_col("text"),
        text_col("content_hash", 64),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_passages"),
        sa.UniqueConstraint("site_id", "id", name="uq_passages_site_id_id"),
        site_fk("passages"),
        sa.ForeignKeyConstraint(
            ["site_id", "page_id"],
            ["pages.site_id", "pages.id"],
            name="fk_passages_site_id_page_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_passages_site_id_page_id", "passages", ["site_id", "page_id"])
    op.create_index(
        "ix_passages_search_vector", "passages", ["search_vector"], postgresql_using="gin"
    )

    op.create_table(
        "embedding_tasks",
        uid("site_id"),
        uid("passage_id"),
        ts("created_at", False, True),
        sa.PrimaryKeyConstraint("site_id", "passage_id", name="pk_embedding_tasks"),
        site_fk("embedding_tasks"),
        sa.ForeignKeyConstraint(
            ["site_id", "passage_id"],
            ["passages.site_id", "passages.id"],
            name="fk_embedding_tasks_site_id_passage_id",
            ondelete="CASCADE",
        ),
    )

    counters = ("discovered", "indexed", "unchanged", "skipped", "failed", "removed")
    op.create_table(
        "sync_runs",
        uid(),
        uid("site_id"),
        num("generation"),
        text_col("trigger", 16),
        text_col("status", 16),
        num("attempts", default="0"),
        ts("run_after", False),
        text_col("lease_token", 64, True),
        ts("lease_expires_at"),
        sa.Column("discovery_complete", sa.Boolean(), nullable=True),
        *[num(name, default="0") for name in counters],
        text_col("failure_code", 64, True),
        text_col("failure_message", 500, True),
        ts("created_at", False, True),
        ts("started_at"),
        ts("finished_at"),
        sa.PrimaryKeyConstraint("id", name="pk_sync_runs"),
        site_fk("sync_runs"),
        sa.CheckConstraint(
            "trigger IN ('initial', 'manual', 'scheduled', 'enabled')",
            name=op.f("ck_sync_runs_trigger"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')",
            name=op.f("ck_sync_runs_status"),
        ),
    )
    op.create_index(
        "uq_sync_runs_active_site",
        "sync_runs",
        ["site_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index("ix_sync_runs_site_id_created_at", "sync_runs", ["site_id", "created_at"])


def downgrade() -> None:
    for table in (
        "sync_runs",
        "embedding_tasks",
        "passages",
        "sources",
        "pages",
        "site_hosts",
        "sites",
    ):
        op.drop_table(table)
