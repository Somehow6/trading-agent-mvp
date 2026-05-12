"""add job run reliability fields

Revision ID: 0003_job_run_reliability
Revises: 0002_job_runs
Create Date: 2026-05-04 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_job_run_reliability"
down_revision: str | None = "0002_job_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_runs", sa.Column("parent_job_id", sa.Integer(), nullable=True))
    op.add_column(
        "job_runs",
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "job_runs",
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "job_runs",
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="900"),
    )
    op.add_column("job_runs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("job_runs", sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("job_runs", sa.Column("locked_by", sa.String(length=128), nullable=True))
    op.add_column(
        "job_runs",
        sa.Column("lock_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_job_runs_parent_job_id_job_runs",
        "job_runs",
        "job_runs",
        ["parent_job_id"],
        ["id"],
    )
    op.create_index("ix_job_runs_parent_job_id", "job_runs", ["parent_job_id"])
    op.create_index("ix_job_runs_heartbeat_at", "job_runs", ["heartbeat_at"])
    op.create_index("ix_job_runs_next_run_at", "job_runs", ["next_run_at"])
    op.create_index("ix_job_runs_lock_expires_at", "job_runs", ["lock_expires_at"])


def downgrade() -> None:
    op.drop_index("ix_job_runs_lock_expires_at", table_name="job_runs")
    op.drop_index("ix_job_runs_next_run_at", table_name="job_runs")
    op.drop_index("ix_job_runs_heartbeat_at", table_name="job_runs")
    op.drop_index("ix_job_runs_parent_job_id", table_name="job_runs")
    op.drop_constraint("fk_job_runs_parent_job_id_job_runs", "job_runs", type_="foreignkey")
    op.drop_column("job_runs", "lock_expires_at")
    op.drop_column("job_runs", "locked_by")
    op.drop_column("job_runs", "next_run_at")
    op.drop_column("job_runs", "heartbeat_at")
    op.drop_column("job_runs", "timeout_seconds")
    op.drop_column("job_runs", "max_attempts")
    op.drop_column("job_runs", "attempt_count")
    op.drop_column("job_runs", "parent_job_id")
