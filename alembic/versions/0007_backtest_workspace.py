"""add backtest workspace tables

Revision ID: 0007_backtest_workspace
Revises: 0006_research_workbench
Create Date: 2026-05-10 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_backtest_workspace"
down_revision: str | None = "0006_research_workbench"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "backtest_experiments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("strategy_name", sa.String(length=128), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("initial_cash", sa.Float(), nullable=False),
        sa.Column("watchlist_json", sa.JSON(), nullable=False),
        sa.Column("data_policy_json", sa.JSON(), nullable=False),
        sa.Column("parameters_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("report_markdown", sa.Text(), nullable=True),
        sa.Column("quality_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_backtest_experiments"),
    )
    op.create_index("ix_backtest_experiments_name", "backtest_experiments", ["name"])
    op.create_index("ix_backtest_experiments_status", "backtest_experiments", ["status"])
    op.create_index(
        "ix_backtest_experiments_strategy_name",
        "backtest_experiments",
        ["strategy_name"],
    )
    op.create_index(
        "ix_backtest_experiments_start_date",
        "backtest_experiments",
        ["start_date"],
    )
    op.create_index("ix_backtest_experiments_end_date", "backtest_experiments", ["end_date"])

    op.create_table(
        "backtest_steps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("experiment_id", sa.Integer(), nullable=False),
        sa.Column("sim_cycle_id", sa.String(length=96), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("market_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("research_input_json", sa.JSON(), nullable=False),
        sa.Column("research_output_json", sa.JSON(), nullable=False),
        sa.Column("structured_report_json", sa.JSON(), nullable=False),
        sa.Column("signals_json", sa.JSON(), nullable=False),
        sa.Column("orders_json", sa.JSON(), nullable=False),
        sa.Column("positions_json", sa.JSON(), nullable=False),
        sa.Column("cash", sa.Float(), nullable=False),
        sa.Column("equity", sa.Float(), nullable=False),
        sa.Column("portfolio_value", sa.Float(), nullable=False),
        sa.Column("step_return", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["experiment_id"],
            ["backtest_experiments.id"],
            name="fk_backtest_steps_experiment_id_backtest_experiments",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_backtest_steps"),
    )
    op.create_index("ix_backtest_steps_experiment_id", "backtest_steps", ["experiment_id"])
    op.create_index("ix_backtest_steps_sim_cycle_id", "backtest_steps", ["sim_cycle_id"])
    op.create_index("ix_backtest_steps_as_of", "backtest_steps", ["as_of"])
    op.create_index("ix_backtest_steps_status", "backtest_steps", ["status"])


def downgrade() -> None:
    op.drop_index("ix_backtest_steps_status", table_name="backtest_steps")
    op.drop_index("ix_backtest_steps_as_of", table_name="backtest_steps")
    op.drop_index("ix_backtest_steps_sim_cycle_id", table_name="backtest_steps")
    op.drop_index("ix_backtest_steps_experiment_id", table_name="backtest_steps")
    op.drop_table("backtest_steps")

    op.drop_index("ix_backtest_experiments_end_date", table_name="backtest_experiments")
    op.drop_index("ix_backtest_experiments_start_date", table_name="backtest_experiments")
    op.drop_index("ix_backtest_experiments_strategy_name", table_name="backtest_experiments")
    op.drop_index("ix_backtest_experiments_status", table_name="backtest_experiments")
    op.drop_index("ix_backtest_experiments_name", table_name="backtest_experiments")
    op.drop_table("backtest_experiments")
