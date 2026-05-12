"""add research workbench tables

Revision ID: 0006_research_workbench
Revises: 0005_news_documents
Create Date: 2026-05-10 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_research_workbench"
down_revision: str | None = "0005_news_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "research_trace_entries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cycle_id", sa.String(length=64), nullable=False),
        sa.Column("phase", sa.String(length=64), nullable=False),
        sa.Column("entry_type", sa.String(length=64), nullable=False),
        sa.Column("tool_name", sa.String(length=128), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_research_trace_entries"),
    )
    op.create_index("ix_research_trace_entries_cycle_id", "research_trace_entries", ["cycle_id"])
    op.create_index("ix_research_trace_entries_phase", "research_trace_entries", ["phase"])
    op.create_index(
        "ix_research_trace_entries_entry_type",
        "research_trace_entries",
        ["entry_type"],
    )
    op.create_index("ix_research_trace_entries_tool_name", "research_trace_entries", ["tool_name"])

    op.create_table(
        "thesis_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=16), nullable=False),
        sa.Column("theme", sa.String(length=128), nullable=False),
        sa.Column("cycle_id", sa.String(length=64), nullable=True),
        sa.Column("report_id", sa.Integer(), nullable=True),
        sa.Column("thesis", sa.Text(), nullable=False),
        sa.Column("conclusion", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("catalysts_json", sa.JSON(), nullable=False),
        sa.Column("risks_json", sa.JSON(), nullable=False),
        sa.Column("reference_prices_json", sa.JSON(), nullable=False),
        sa.Column("outcome_json", sa.JSON(), nullable=False),
        sa.Column("reflection", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("review_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["daily_reports.id"], name="fk_thesis_logs_report_id_daily_reports"),
        sa.PrimaryKeyConstraint("id", name="pk_thesis_logs"),
    )
    op.create_index("ix_thesis_logs_symbol", "thesis_logs", ["symbol"])
    op.create_index("ix_thesis_logs_theme", "thesis_logs", ["theme"])
    op.create_index("ix_thesis_logs_cycle_id", "thesis_logs", ["cycle_id"])
    op.create_index("ix_thesis_logs_report_id", "thesis_logs", ["report_id"])
    op.create_index("ix_thesis_logs_status", "thesis_logs", ["status"])
    op.create_index("ix_thesis_logs_review_date", "thesis_logs", ["review_date"])

    op.create_table(
        "coverage_workspaces",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("theme", sa.String(length=128), nullable=False),
        sa.Column("watchlist_json", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_coverage_workspaces"),
        sa.UniqueConstraint("slug", name="uq_coverage_workspaces_slug"),
    )
    op.create_index("ix_coverage_workspaces_slug", "coverage_workspaces", ["slug"])

    op.create_table(
        "fundamental_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cycle_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("financials_json", sa.JSON(), nullable=False),
        sa.Column("ratios_json", sa.JSON(), nullable=False),
        sa.Column("raw_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_fundamental_snapshots"),
    )
    op.create_index("ix_fundamental_snapshots_cycle_id", "fundamental_snapshots", ["cycle_id"])
    op.create_index("ix_fundamental_snapshots_symbol", "fundamental_snapshots", ["symbol"])
    op.create_index("ix_fundamental_snapshots_provider", "fundamental_snapshots", ["provider"])
    op.create_index("ix_fundamental_snapshots_as_of", "fundamental_snapshots", ["as_of"])
    op.create_index("ix_fundamental_snapshots_status", "fundamental_snapshots", ["status"])

    op.create_table(
        "catalyst_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cycle_id", sa.String(length=64), nullable=True),
        sa.Column("symbol", sa.String(length=16), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=128), nullable=False),
        sa.Column("importance", sa.String(length=32), nullable=False),
        sa.Column("raw_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_catalyst_events"),
    )
    op.create_index("ix_catalyst_events_cycle_id", "catalyst_events", ["cycle_id"])
    op.create_index("ix_catalyst_events_symbol", "catalyst_events", ["symbol"])
    op.create_index("ix_catalyst_events_event_type", "catalyst_events", ["event_type"])
    op.create_index("ix_catalyst_events_event_date", "catalyst_events", ["event_date"])
    op.create_index("ix_catalyst_events_source", "catalyst_events", ["source"])
    op.create_index("ix_catalyst_events_importance", "catalyst_events", ["importance"])

    op.create_table(
        "backtest_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("parameters_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_backtest_runs"),
    )
    op.create_index("ix_backtest_runs_name", "backtest_runs", ["name"])
    op.create_index("ix_backtest_runs_status", "backtest_runs", ["status"])
    op.create_index("ix_backtest_runs_start_date", "backtest_runs", ["start_date"])
    op.create_index("ix_backtest_runs_end_date", "backtest_runs", ["end_date"])

    op.create_table(
        "cost_usage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cycle_id", sa.String(length=64), nullable=True),
        sa.Column("usage_type", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("quantity", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_cost_usage"),
    )
    op.create_index("ix_cost_usage_cycle_id", "cost_usage", ["cycle_id"])
    op.create_index("ix_cost_usage_usage_type", "cost_usage", ["usage_type"])
    op.create_index("ix_cost_usage_provider", "cost_usage", ["provider"])
    op.create_index("ix_cost_usage_model", "cost_usage", ["model"])


def downgrade() -> None:
    op.drop_index("ix_cost_usage_model", table_name="cost_usage")
    op.drop_index("ix_cost_usage_provider", table_name="cost_usage")
    op.drop_index("ix_cost_usage_usage_type", table_name="cost_usage")
    op.drop_index("ix_cost_usage_cycle_id", table_name="cost_usage")
    op.drop_table("cost_usage")

    op.drop_index("ix_backtest_runs_end_date", table_name="backtest_runs")
    op.drop_index("ix_backtest_runs_start_date", table_name="backtest_runs")
    op.drop_index("ix_backtest_runs_status", table_name="backtest_runs")
    op.drop_index("ix_backtest_runs_name", table_name="backtest_runs")
    op.drop_table("backtest_runs")

    op.drop_index("ix_catalyst_events_importance", table_name="catalyst_events")
    op.drop_index("ix_catalyst_events_source", table_name="catalyst_events")
    op.drop_index("ix_catalyst_events_event_date", table_name="catalyst_events")
    op.drop_index("ix_catalyst_events_event_type", table_name="catalyst_events")
    op.drop_index("ix_catalyst_events_symbol", table_name="catalyst_events")
    op.drop_index("ix_catalyst_events_cycle_id", table_name="catalyst_events")
    op.drop_table("catalyst_events")

    op.drop_index("ix_fundamental_snapshots_status", table_name="fundamental_snapshots")
    op.drop_index("ix_fundamental_snapshots_as_of", table_name="fundamental_snapshots")
    op.drop_index("ix_fundamental_snapshots_provider", table_name="fundamental_snapshots")
    op.drop_index("ix_fundamental_snapshots_symbol", table_name="fundamental_snapshots")
    op.drop_index("ix_fundamental_snapshots_cycle_id", table_name="fundamental_snapshots")
    op.drop_table("fundamental_snapshots")

    op.drop_index("ix_coverage_workspaces_slug", table_name="coverage_workspaces")
    op.drop_table("coverage_workspaces")

    op.drop_index("ix_thesis_logs_review_date", table_name="thesis_logs")
    op.drop_index("ix_thesis_logs_status", table_name="thesis_logs")
    op.drop_index("ix_thesis_logs_report_id", table_name="thesis_logs")
    op.drop_index("ix_thesis_logs_cycle_id", table_name="thesis_logs")
    op.drop_index("ix_thesis_logs_theme", table_name="thesis_logs")
    op.drop_index("ix_thesis_logs_symbol", table_name="thesis_logs")
    op.drop_table("thesis_logs")

    op.drop_index("ix_research_trace_entries_tool_name", table_name="research_trace_entries")
    op.drop_index("ix_research_trace_entries_entry_type", table_name="research_trace_entries")
    op.drop_index("ix_research_trace_entries_phase", table_name="research_trace_entries")
    op.drop_index("ix_research_trace_entries_cycle_id", table_name="research_trace_entries")
    op.drop_table("research_trace_entries")
