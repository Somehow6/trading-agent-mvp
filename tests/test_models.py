from sqlalchemy import create_engine

from app.db.models import Base, StrategyRun


def test_metadata_contains_core_tables() -> None:
    expected_tables = {
        "strategy_runs",
        "system_controls",
        "market_bars",
        "news_items",
        "news_documents",
        "llm_events",
        "signals",
        "order_proposals",
        "risk_decisions",
        "orders",
        "order_status_events",
        "position_snapshots",
        "account_snapshots",
        "daily_reports",
        "research_trace_entries",
        "thesis_logs",
        "coverage_workspaces",
        "fundamental_snapshots",
        "catalyst_events",
        "backtest_runs",
        "backtest_experiments",
        "backtest_steps",
        "cost_usage",
    }

    assert expected_tables.issubset(Base.metadata.tables.keys())


def test_models_create_on_sqlite_for_shape_check() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(
            StrategyRun.__table__.insert().values(
                cycle_id="test-cycle",
                mode="research_only",
                status="started",
                metadata_json={},
            )
        )

        row = connection.execute(StrategyRun.__table__.select()).first()

    assert row is not None
    assert row.cycle_id == "test-cycle"
