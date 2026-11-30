"""Page keyword vectors, passage embeddings and search counts."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0004_search"
down_revision = "0003_sites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pages", sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True))
    op.execute(
        """
        UPDATE pages p SET search_vector =
          setweight(to_tsvector('english', p.title), 'A') ||
          setweight(to_tsvector('english', coalesce(
            (SELECT string_agg(h, ' ') FROM jsonb_array_elements_text(p.headings) h), '')), 'B') ||
          setweight(to_tsvector('english', coalesce(
            (SELECT string_agg(s.text, ' ' ORDER BY s.ordinal) FROM passages s
             WHERE s.site_id = p.site_id AND s.page_id = p.id), '')), 'C')
        """
    )
    op.alter_column("pages", "search_vector", nullable=False)
    op.create_index("ix_pages_search_vector", "pages", ["search_vector"], postgresql_using="gin")

    op.add_column("passages", sa.Column("embed_hash", sa.String(64), nullable=True))
    # Must equal app.publishing.embedding_input().
    op.execute(
        """
        UPDATE passages s SET embed_hash = encode(sha256(convert_to(
          p.title || E'\\n' || s.heading || E'\\n' || s.text, 'UTF8')), 'hex')
        FROM pages p WHERE p.site_id = s.site_id AND p.id = s.page_id
        """
    )
    op.alter_column("passages", "embed_hash", nullable=False)

    op.add_column(
        "embedding_tasks",
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_table(
        "passage_embeddings",
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("passage_id", sa.Uuid(), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("revision", sa.String(100), nullable=False),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("embedding", Vector(768), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("site_id", "passage_id", name="pk_passage_embeddings"),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name="fk_passage_embeddings_site_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["site_id", "passage_id"],
            ["passages.site_id", "passages.id"],
            name="fk_passage_embeddings_site_id_passage_id",
            ondelete="CASCADE",
        ),
    )
    op.create_table(
        "search_stats",
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("fallback", sa.String(32), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("site_id", "day", "mode", "fallback", name="pk_search_stats"),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name="fk_search_stats_site_id", ondelete="CASCADE"
        ),
        sa.CheckConstraint("mode IN ('keyword', 'hybrid')", name=op.f("ck_search_stats_mode")),
    )


def downgrade() -> None:
    op.drop_table("search_stats")
    op.drop_table("passage_embeddings")
    op.drop_column("embedding_tasks", "attempts")
    op.drop_column("passages", "embed_hash")
    op.drop_index("ix_pages_search_vector", table_name="pages")
    op.drop_column("pages", "search_vector")
