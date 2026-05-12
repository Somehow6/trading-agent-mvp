from __future__ import annotations

from typing import Any

from app.backtest.historical import HistoricalDataPortal
from app.backtest.metrics import compute_backtest_metrics
from app.backtest.report import generate_backtest_report, validate_backtest_report
from app.backtest.schemas import BacktestConfig, BacktestResult, BacktestStepResult
from app.backtest.simulator import SimulatedBroker
from app.research.interfaces import ResearchCycleInput, ResearchCycleRunner
from app.risk.risk_engine import RiskEngine
from app.strategy.portfolio import PortfolioEngine
from app.strategy.spy_trend import TargetPosition


class BacktestEngine:
    def __init__(
        self,
        *,
        data_portal: HistoricalDataPortal,
        research_runner: ResearchCycleRunner,
    ):
        self.data_portal = data_portal
        self.research_runner = research_runner

    def run(self, config: BacktestConfig) -> BacktestResult:
        dates = self.data_portal.simulation_dates(
            start_date=config.start_date,
            end_date=config.end_date,
            symbols=config.watchlist,
        )
        if not dates:
            raise ValueError("No historical market bars found for the requested backtest window.")
        broker = SimulatedBroker(
            cash=config.initial_cash,
            commission_per_order=config.commission_per_order,
            slippage_bps=config.slippage_bps,
        )
        portfolio = PortfolioEngine(min_order_notional=config.min_order_notional)
        risk = RiskEngine(
            max_single_order_notional=config.max_single_order_notional,
            max_symbol_weight=config.max_symbol_weight,
            min_order_notional=config.min_order_notional,
            max_portfolio_gross_exposure=config.max_portfolio_gross_exposure,
        )
        steps: list[BacktestStepResult] = []
        previous_equity = config.initial_cash
        for as_of in dates:
            sim_cycle_id = f"bt-{config.name}-{as_of.strftime('%Y%m%d')}"
            market_snapshot = self.data_portal.market_snapshot(
                symbols=config.watchlist,
                as_of=as_of,
            )
            news_items = self.data_portal.news_items(
                symbols=config.watchlist,
                as_of=as_of,
                lookback_days=config.news_lookback_days,
            )
            research_input = ResearchCycleInput(
                cycle_id=sim_cycle_id,
                as_of=as_of,
                watchlist=config.watchlist,
                market_snapshot=market_snapshot,
                news_items=news_items,
                source_audit=[
                    {
                        "source": "historical_store",
                        "status": "ok",
                        "fetched_items": len(news_items),
                        "selected_items": len(news_items),
                    }
                ],
                source_audit_summary={
                    "ok_sources": ["historical_store"],
                    "failed_sources": [],
                    "missing_key_sources": [],
                    "uses_mock": False,
                    "total_sources": 1,
                },
            )
            research_output = self.research_runner.run_cycle(research_input)
            prices = {
                symbol: float(snapshot["last_close"])
                for symbol, snapshot in market_snapshot.items()
                if snapshot.get("last_close") is not None
            }
            proposals = portfolio.build_order_proposals(
                strategy_name=config.strategy_name,
                targets=[_target_from_dict(row) for row in research_output.targets],
                account_equity=broker.equity(prices),
                current_positions=broker.current_positions_value(prices),
                prices=prices,
            )
            risk_results = [
                risk.check_order(
                    proposal,
                    account_equity=broker.equity(prices),
                    current_positions=broker.current_positions_value(prices),
                    cash=broker.cash,
                    market_snapshot=market_snapshot,
                    correlation_matrix=research_output.technical_analysis.get(
                        "correlation_matrix",
                        {},
                    ),
                )
                for proposal in proposals
            ]
            orders = broker.execute(
                proposals=proposals,
                risk_results=risk_results,
                prices=prices,
                as_of=as_of.isoformat(),
            )
            positions = broker.snapshot(prices)
            equity = float(positions["equity"])
            step_return = (equity - previous_equity) / previous_equity if previous_equity else 0.0
            previous_equity = equity
            steps.append(
                BacktestStepResult(
                    sim_cycle_id=sim_cycle_id,
                    as_of=as_of,
                    market_snapshot=market_snapshot,
                    research_input=research_input.to_context(),
                    research_output=research_output.to_context(),
                    structured_report=research_output.structured_report,
                    signals=research_output.signals,
                    orders=orders,
                    positions=positions,
                    cash=float(positions["cash"]),
                    equity=equity,
                    portfolio_value=equity,
                    step_return=round(step_return, 6),
                )
            )
        metrics = compute_backtest_metrics(steps=steps, initial_cash=config.initial_cash)
        report_markdown = generate_backtest_report(
            config=config,
            metrics=metrics,
            steps=steps,
        )
        quality = validate_backtest_report(
            report_markdown=report_markdown,
            metrics=metrics,
            steps=steps,
        )
        return BacktestResult(
            config=config,
            steps=steps,
            metrics=metrics,
            report_markdown=report_markdown,
            quality=quality,
        )


def _target_from_dict(raw: dict[str, Any]) -> TargetPosition:
    return TargetPosition(
        symbol=str(raw["symbol"]),
        target_weight=float(raw["target_weight"]),
        signal=str(raw["signal"]),
        confidence=float(raw["confidence"]),
        reason=str(raw["reason"]),
        metadata_json=dict(raw.get("metadata_json", {})),
    )
