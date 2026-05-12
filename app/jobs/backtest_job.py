from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.backtest.demo_data import seed_demo_backtest_data
from app.backtest.engine import BacktestEngine
from app.backtest.historical import HistoricalDataPortal, available_history_summary
from app.backtest.research_adapter import DeterministicBacktestResearchRunner
from app.backtest.schemas import BacktestConfig
from app.config.settings import Settings, get_settings
from app.db.repositories import BacktestExperimentRepository, BacktestStepRepository
from app.db.session import session_scope

SessionFactory = Callable[[], AbstractContextManager[Session]]


class BacktestJob:
    def __init__(
        self,
        *,
        session_factory: SessionFactory = session_scope,
        settings: Settings | None = None,
    ):
        self.session_factory = session_factory
        self.settings = settings or get_settings()

    def run(
        self,
        *,
        name: str,
        start_date: date,
        end_date: date,
        watchlist: list[str] | None = None,
        initial_cash: float = 100_000.0,
        strategy_name: str = "spy_trend_v1",
        benchmark_symbol: str | None = None,
        news_lookback_days: int = 3,
        commission_per_order: float = 1.0,
        slippage_bps: float = 2.0,
        min_order_notional: float = 100.0,
        max_single_order_notional: float = 1_000_000.0,
        max_symbol_weight: float = 0.9,
        max_portfolio_gross_exposure: float = 1.0,
        seed_demo_data_enabled: bool = False,
        progress: Any | None = None,
    ) -> dict[str, Any]:
        config = BacktestConfig(
            name=_slug(name),
            start_date=start_date,
            end_date=end_date,
            watchlist=watchlist or self.settings.watchlist,
            initial_cash=initial_cash,
            strategy_name=strategy_name,
            benchmark_symbol=benchmark_symbol or self.settings.evaluation_benchmark_symbol,
            news_lookback_days=news_lookback_days,
            commission_per_order=commission_per_order,
            slippage_bps=slippage_bps,
            min_order_notional=min_order_notional,
            max_single_order_notional=max_single_order_notional,
            max_symbol_weight=max_symbol_weight,
            max_portfolio_gross_exposure=max_portfolio_gross_exposure,
            seed_demo_data=seed_demo_data_enabled,
        )
        if progress:
            progress.update(
                "backtest.prepare",
                "准备回测",
                10,
                message="创建回测实验并读取历史数据。",
            )
        with self.session_factory() as session:
            experiment_repo = BacktestExperimentRepository(session)
            experiment = experiment_repo.create_started(
                name=config.name,
                strategy_name=config.strategy_name,
                start_date=config.start_date,
                end_date=config.end_date,
                initial_cash=config.initial_cash,
                watchlist=config.watchlist,
                data_policy_json=config.data_policy_json(),
                parameters_json={
                    **config.parameters_json(),
                    "history_summary_before_run": available_history_summary(
                        session,
                        symbols=config.watchlist,
                    ),
                },
            )
            try:
                seeded = (
                    seed_demo_backtest_data(
                        session,
                        start_date=config.start_date,
                        end_date=config.end_date,
                        watchlist=config.watchlist,
                    )
                    if seed_demo_data_enabled
                    else {"market_bars": 0, "news_items": 0}
                )
                if progress:
                    progress.update(
                        "backtest.run",
                        "历史模拟",
                        35,
                        message="按 as_of 重建上下文并执行模拟交易。",
                    )
                engine = BacktestEngine(
                    data_portal=HistoricalDataPortal(session),
                    research_runner=DeterministicBacktestResearchRunner(),
                )
                result = engine.run(config)
                BacktestStepRepository(session).save_many(
                    experiment_id=experiment.id,
                    steps=[step.to_record() for step in result.steps],
                )
                experiment_repo.mark_finished(
                    experiment,
                    metrics_json=result.metrics,
                    report_markdown=result.report_markdown,
                    quality_json={
                        **result.quality,
                        "seeded": seeded,
                        "history_summary_after_run": available_history_summary(
                            session,
                            symbols=config.watchlist,
                        ),
                    },
                )
            except Exception as exc:
                experiment_repo.mark_failed(experiment, str(exc))
                raise
        if progress:
            progress.update(
                "backtest.done",
                "回测完成",
                95,
                message="回测实验、步骤和报告已保存。",
                status="finished",
            )
        return {
            "experiment_id": experiment.id,
            "name": experiment.name,
            "status": experiment.status,
            "metrics": experiment.metrics_json,
            "quality": experiment.quality_json,
            "report_markdown": experiment.report_markdown,
            "saved": {
                "backtest_experiments": 1,
                "backtest_steps": len(result.steps),
            },
        }


def _slug(value: str) -> str:
    return "-".join(part for part in str(value).strip().lower().split() if part) or "backtest"
