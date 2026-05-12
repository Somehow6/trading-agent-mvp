from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class BacktestConfig:
    name: str
    start_date: date
    end_date: date
    watchlist: list[str]
    initial_cash: float = 100_000.0
    strategy_name: str = "spy_trend_v1"
    benchmark_symbol: str = "SPY"
    news_lookback_days: int = 3
    commission_per_order: float = 1.0
    slippage_bps: float = 2.0
    min_order_notional: float = 100.0
    max_single_order_notional: float = 1_000_000.0
    max_symbol_weight: float = 0.9
    max_portfolio_gross_exposure: float = 1.0
    seed_demo_data: bool = False

    def parameters_json(self) -> dict[str, Any]:
        return {
            "benchmark_symbol": self.benchmark_symbol,
            "news_lookback_days": self.news_lookback_days,
            "commission_per_order": self.commission_per_order,
            "slippage_bps": self.slippage_bps,
            "min_order_notional": self.min_order_notional,
            "max_single_order_notional": self.max_single_order_notional,
            "max_symbol_weight": self.max_symbol_weight,
            "max_portfolio_gross_exposure": self.max_portfolio_gross_exposure,
            "seed_demo_data": self.seed_demo_data,
        }

    def data_policy_json(self) -> dict[str, Any]:
        return {
            "mode": "point_in_time",
            "market_data_rule": "latest market bar with ts <= as_of",
            "news_rule": "published_at <= as_of and within lookback window",
            "execution_rule": "orders filled by simulated broker only",
            "live_tables_polluted": False,
        }


@dataclass
class BacktestStepResult:
    sim_cycle_id: str
    as_of: Any
    market_snapshot: dict[str, Any]
    research_input: dict[str, Any]
    research_output: dict[str, Any]
    structured_report: dict[str, Any]
    signals: list[dict[str, Any]]
    orders: list[dict[str, Any]]
    positions: dict[str, Any]
    cash: float
    equity: float
    portfolio_value: float
    step_return: float

    def to_record(self) -> dict[str, Any]:
        return {
            "sim_cycle_id": self.sim_cycle_id,
            "as_of": self.as_of,
            "status": "finished",
            "market_snapshot_json": self.market_snapshot,
            "research_input_json": self.research_input,
            "research_output_json": self.research_output,
            "structured_report_json": self.structured_report,
            "signals_json": self.signals,
            "orders_json": self.orders,
            "positions_json": self.positions,
            "cash": self.cash,
            "equity": self.equity,
            "portfolio_value": self.portfolio_value,
            "step_return": self.step_return,
        }


@dataclass
class BacktestResult:
    config: BacktestConfig
    steps: list[BacktestStepResult] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    report_markdown: str = ""
    quality: dict[str, Any] = field(default_factory=dict)
