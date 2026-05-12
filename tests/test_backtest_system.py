from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import Settings
from app.db.models import (
    BacktestExperiment,
    BacktestStep,
    Base,
    DailyReport,
    OrderRecord,
    StrategyRun,
)
from app.jobs.backtest_job import BacktestJob
from app.web.backtest_dashboard import (
    _parse_backtest_form,
    build_backtest_dashboard_state,
    build_backtest_detail_state,
)


def make_session_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    local_session = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    @contextmanager
    def session_scope() -> Generator[Session, None, None]:
        session = local_session()
        try:
            yield session
            session.commit()
        finally:
            session.close()

    return session_scope, local_session


def test_backtest_job_runs_point_in_time_simulation_without_live_table_pollution() -> None:
    session_factory, local_session = make_session_factory()
    job = BacktestJob(
        session_factory=session_factory,
        settings=Settings(
            _env_file=None,
            WATCHLIST="SPY,QQQ",
            EVALUATION_BENCHMARK_SYMBOL="SPY",
        ),
    )

    result = job.run(
        name="demo test",
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 16),
        watchlist=["SPY", "QQQ"],
        seed_demo_data_enabled=True,
    )

    assert result["saved"]["backtest_experiments"] == 1
    assert result["saved"]["backtest_steps"] >= 8
    assert result["quality"]["status"] == "pass"
    assert "Point-in-Time 数据隔离" in result["report_markdown"]

    with local_session() as session:
        experiment = session.scalar(select(BacktestExperiment))
        first_step = session.scalars(
            select(BacktestStep)
            .where(BacktestStep.experiment_id == experiment.id)
            .order_by(BacktestStep.as_of)
        ).first()

        assert experiment.status == "finished"
        assert experiment.metrics_json["trade_count"] >= 1
        assert "research_replay_validation" not in result["quality"]["failed_checks"]
        assert first_step.research_input_json["mode"] == "backtest"
        assert first_step.research_output_json["validation"]["status"] != "fail"
        assert all(
            item["published_at"] <= first_step.as_of.isoformat()
            for item in first_step.research_input_json["news_items"]
        )
        assert session.scalar(select(StrategyRun)) is None
        assert session.scalar(select(DailyReport)) is None
        assert session.scalar(select(OrderRecord)) is None


def test_backtest_job_accepts_configurable_parameters() -> None:
    session_factory, local_session = make_session_factory()
    result = BacktestJob(
        session_factory=session_factory,
        settings=Settings(_env_file=None, WATCHLIST="SPY,QQQ"),
    ).run(
        name="custom config",
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 9),
        watchlist=["SPY", "QQQ"],
        initial_cash=50_000,
        news_lookback_days=5,
        commission_per_order=2.5,
        slippage_bps=4.0,
        min_order_notional=250,
        max_single_order_notional=25_000,
        max_symbol_weight=0.7,
        max_portfolio_gross_exposure=0.8,
        seed_demo_data_enabled=True,
    )

    with local_session() as session:
        experiment = session.scalar(select(BacktestExperiment))

    assert result["status"] == "finished"
    assert experiment.initial_cash == 50_000
    assert experiment.parameters_json["news_lookback_days"] == 5
    assert experiment.parameters_json["commission_per_order"] == 2.5
    assert experiment.parameters_json["slippage_bps"] == 4.0
    assert experiment.parameters_json["max_symbol_weight"] == 0.7
    assert experiment.parameters_json["max_portfolio_gross_exposure"] == 0.8


def test_backtest_form_parser_accepts_user_parameters() -> None:
    params = _parse_backtest_form(
        {
            "name": "User Backtest",
            "start_date": "2026-01-05",
            "end_date": "2026-01-16",
            "watchlist": "spy, qqq",
            "initial_cash": "75000",
            "benchmark_symbol": "spy",
            "news_lookback_days": "4",
            "commission_per_order": "0.5",
            "slippage_bps": "1.5",
            "min_order_notional": "200",
            "max_single_order_notional": "50000",
            "max_symbol_weight": "0.6",
            "max_portfolio_gross_exposure": "0.85",
            "seed_demo_data": "1",
        }
    )

    assert params["name"] == "User Backtest"
    assert params["watchlist"] == ["SPY", "QQQ"]
    assert params["initial_cash"] == 75_000
    assert params["benchmark_symbol"] == "SPY"
    assert params["news_lookback_days"] == 4
    assert params["seed_demo_data_enabled"] is True


def test_backtest_homepage_exposes_parameterized_run_form() -> None:
    template = Path("app/web/templates/backtests.html").read_text()

    assert "参数化回测" in template
    assert "基础参数" in template
    assert "交易假设" in template
    assert "风险约束" in template
    assert "按参数运行回测" in template
    assert "运行演示回测" not in template


def test_backtest_detail_exposes_experiment_parameters() -> None:
    template = Path("app/web/templates/backtest_detail.html").read_text()

    assert "实验参数" in template
    assert "state.experiment.watchlist" in template
    assert "params.news_lookback_days" in template
    assert "params.max_portfolio_gross_exposure" in template


def test_backtest_dashboard_state_is_separate_from_research_dashboard() -> None:
    session_factory, local_session = make_session_factory()
    BacktestJob(
        session_factory=session_factory,
        settings=Settings(_env_file=None, WATCHLIST="SPY,QQQ"),
    ).run(
        name="dashboard demo",
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 9),
        watchlist=["SPY", "QQQ"],
        seed_demo_data_enabled=True,
    )

    with local_session() as session:
        state = build_backtest_dashboard_state(session=session)
        detail = build_backtest_detail_state(
            session=session,
            experiment_id=state["latest"]["id"],
        )

    assert state["summary"]["experiment_count"] == 1
    assert state["form_defaults"]["start_date"] == "2026-01-05"
    assert state["latest"]["detail_url"].startswith("/backtests/")
    assert detail["experiment"]["data_policy"]["live_tables_polluted"] is False
    assert detail["steps"]
