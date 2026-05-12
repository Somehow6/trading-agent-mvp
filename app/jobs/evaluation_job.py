from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import date
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.models import MarketBar, Signal
from app.db.repositories import BacktestRunRepository
from app.db.session import session_scope
from app.research.evaluation import evaluate_signal_records, evaluation_parameters

SessionFactory = Callable[[], AbstractContextManager[Session]]


class EvaluationJob:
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
        start_date: date | None = None,
        end_date: date | None = None,
        progress: Any | None = None,
    ) -> dict[str, Any]:
        if progress:
            progress.update(
                "evaluation.load",
                "研究评估",
                20,
                message="读取历史信号和行情记录。",
            )
        with self.session_factory() as session:
            repo = BacktestRunRepository(session)
            run = repo.create_started(
                name="stored_signal_forward_return_proxy",
                start_date=start_date,
                end_date=end_date,
                parameters_json=evaluation_parameters(
                    start_date=start_date,
                    end_date=end_date,
                    benchmark_symbol=self.settings.evaluation_benchmark_symbol,
                ),
            )
            try:
                signals = list(
                    session.scalars(select(Signal).order_by(desc(Signal.id)).limit(500))
                )
                bars = list(
                    session.scalars(select(MarketBar).order_by(desc(MarketBar.ts)).limit(2_000))
                )
                payload = evaluate_signal_records(
                    signals=signals,
                    market_bars=bars,
                    benchmark_symbol=self.settings.evaluation_benchmark_symbol,
                )
                repo.mark_finished(
                    run,
                    metrics_json=payload["metrics"],
                    result_json=payload["result"],
                )
            except Exception as exc:
                repo.mark_failed(run, str(exc))
                raise
        if progress:
            progress.update(
                "evaluation.done",
                "研究评估完成",
                92,
                message="评估结果已保存。",
                status="finished",
            )
        return {
            "backtest_run_id": run.id,
            "metrics": run.metrics_json,
            "result": run.result_json,
            "saved": {"backtest_runs": 1},
        }
