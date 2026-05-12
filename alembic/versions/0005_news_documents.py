"""add news documents

Revision ID: 0005_news_documents
Revises: 0004_p0_execution_controls
Create Date: 2026-05-07 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_news_documents"
down_revision: str | None = "0004_p0_execution_controls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "news_documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("news_item_id", sa.Integer(), nullable=True),
        sa.Column("cycle_id", sa.String(length=64), nullable=True),
        sa.Column("symbol", sa.String(length=16), nullable=True),
        sa.Column("source", sa.String(length=128), nullable=False),
        sa.Column("document_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("extraction_method", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("text_chars", sa.Integer(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        sa.Column("full_text", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("raw_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["news_item_id"],
            ["news_items.id"],
            name="fk_news_documents_news_item_id_news_items",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_news_documents"),
        sa.UniqueConstraint("news_item_id", name="uq_news_documents_news_item_id"),
    )
    op.create_index("ix_news_documents_news_item_id", "news_documents", ["news_item_id"])
    op.create_index("ix_news_documents_cycle_id", "news_documents", ["cycle_id"])
    op.create_index("ix_news_documents_symbol", "news_documents", ["symbol"])
    op.create_index("ix_news_documents_source", "news_documents", ["source"])
    op.create_index("ix_news_documents_document_type", "news_documents", ["document_type"])
    op.create_index("ix_news_documents_status", "news_documents", ["status"])
    op.create_index("ix_news_documents_content_hash", "news_documents", ["content_hash"])


def downgrade() -> None:
    op.drop_index("ix_news_documents_content_hash", table_name="news_documents")
    op.drop_index("ix_news_documents_status", table_name="news_documents")
    op.drop_index("ix_news_documents_document_type", table_name="news_documents")
    op.drop_index("ix_news_documents_source", table_name="news_documents")
    op.drop_index("ix_news_documents_symbol", table_name="news_documents")
    op.drop_index("ix_news_documents_cycle_id", table_name="news_documents")
    op.drop_index("ix_news_documents_news_item_id", table_name="news_documents")
    op.drop_table("news_documents")
