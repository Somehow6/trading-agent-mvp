"""add p0 execution controls

Revision ID: 0004_p0_execution_controls
Revises: 0003_job_run_reliability
Create Date: 2026-05-06 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_p0_execution_controls"
down_revision: str | None = "0003_job_run_reliability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "system_controls",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_system_controls"),
        sa.UniqueConstraint("key", name="uq_system_controls_key"),
    )
    op.create_index("ix_system_controls_key", "system_controls", ["key"])

    op.create_table(
        "account_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cycle_id", sa.String(length=64), nullable=True),
        sa.Column("equity", sa.Float(), nullable=False),
        sa.Column("cash", sa.Float(), nullable=False),
        sa.Column("buying_power", sa.Float(), nullable=False),
        sa.Column("portfolio_value", sa.Float(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_account_snapshots"),
    )
    op.create_index("ix_account_snapshots_cycle_id", "account_snapshots", ["cycle_id"])
    op.create_index("ix_account_snapshots_ts", "account_snapshots", ["ts"])


def downgrade() -> None:
    op.drop_index("ix_account_snapshots_ts", table_name="account_snapshots")
    op.drop_index("ix_account_snapshots_cycle_id", table_name="account_snapshots")
    op.drop_table("account_snapshots")
    op.drop_index("ix_system_controls_key", table_name="system_controls")
    op.drop_table("system_controls")
