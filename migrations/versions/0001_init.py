"""Initial schema: sd_item, ai_extract, tag_link, review_l1."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None

SHARED = (
    sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
    sa.Column("org_id", sa.Uuid(as_uuid=True), nullable=False),
    sa.Column("site_id", sa.Uuid(as_uuid=True), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("created_by", sa.String(128), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
)


def _json() -> sa.types.TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    # The platform convention is PostgreSQL 16 with pgvector. Creating the
    # extension and the nullable embedding column is guarded by dialect so the
    # same migration can run against SQLite for the offline test suite.
    pgvector = op.get_bind().dialect.name == "postgresql"
    if pgvector:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "sd_item",
        *SHARED,
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
    )
    if pgvector:
        # No writer in this ticket fills this column; it is the landing place for
        # the S3-MATCH semantic matching ticket that consumes these items.
        op.execute("ALTER TABLE sd_item ADD COLUMN embedding vector(1024)")
    op.create_table(
        "ai_extract",
        *SHARED,
        sa.Column("item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("sd_item.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("payload", _json(), nullable=False),
        sa.Column("dropped", _json(), nullable=False),
        sa.Column("confidence", _json(), nullable=False),
        sa.Column("needs_confirm", _json(), nullable=False),
        sa.Column("model_name", sa.String(120), nullable=False),
        sa.Column("prompt_version", sa.String(120), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("record_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_table(
        "tag_link",
        *SHARED,
        sa.Column("item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("sd_item.id"), nullable=False),
        sa.Column("extract_id", sa.Uuid(as_uuid=True), sa.ForeignKey("ai_extract.id"), nullable=False),
        sa.Column("tag_code", sa.String(64), nullable=False),
        sa.Column("approved_by", sa.String(128), nullable=False),
    )
    op.create_table(
        "review_l1",
        *SHARED,
        sa.Column("extract_id", sa.Uuid(as_uuid=True), sa.ForeignKey("ai_extract.id"), nullable=False),
        sa.Column("item_id", sa.Uuid(as_uuid=True), sa.ForeignKey("sd_item.id"), nullable=False),
        sa.Column("level", sa.String(16), nullable=False, server_default="L1"),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("source", sa.String(32), nullable=False, server_default="ai_extract"),
    )
    op.create_index("ix_ai_extract_item_id", "ai_extract", ["item_id"])
    op.create_index("ix_tag_link_extract_id", "tag_link", ["extract_id"])
    op.create_index("ix_review_l1_extract_id", "review_l1", ["extract_id"])


def downgrade() -> None:
    op.drop_index("ix_review_l1_extract_id", table_name="review_l1")
    op.drop_index("ix_tag_link_extract_id", table_name="tag_link")
    op.drop_index("ix_ai_extract_item_id", table_name="ai_extract")
    op.drop_table("review_l1")
    op.drop_table("tag_link")
    op.drop_table("ai_extract")
    op.drop_table("sd_item")