from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.strategy.portfolio import OrderProposalDraft


@dataclass(frozen=True)
class RiskResult:
    approved: bool
    reason: str
    adjusted_qty: float | None = None
    adjusted_notional: float | None = None
    adjusted_limit_price: float | None = None
    rules_triggered: list[str] = field(default_factory=list)
    metadata_json: dict[str, Any] = field(default_factory=dict)


class RiskEngine:
    def __init__(
        self,
        *,
        max_single_order_notional: float,
        max_symbol_weight: float,
        min_order_notional: float,
        allow_market_orders: bool = False,
        max_portfolio_gross_exposure: float = 1.0,
        high_volatility_cutoff: float = 0.55,
        high_correlation_cutoff: float = 0.85,
    ):
        self.max_single_order_notional = max_single_order_notional
        self.max_symbol_weight = max_symbol_weight
        self.min_order_notional = min_order_notional
        self.allow_market_orders = allow_market_orders
        self.max_portfolio_gross_exposure = max_portfolio_gross_exposure
        self.high_volatility_cutoff = high_volatility_cutoff
        self.high_correlation_cutoff = high_correlation_cutoff

    def check_order(
        self,
        proposal: OrderProposalDraft,
        *,
        account_equity: float,
        current_positions: dict[str, float],
        cash: float | None = None,
        market_snapshot: dict[str, Any] | None = None,
        correlation_matrix: dict[str, dict[str, float]] | None = None,
    ) -> RiskResult:
        triggered: list[str] = []
        if proposal.side not in {"buy", "sell"}:
            return RiskResult(
                False,
                f"Invalid order side: {proposal.side}",
                rules_triggered=["side"],
            )

        if proposal.order_type == "market" and not self.allow_market_orders:
            return RiskResult(
                False,
                "Market orders are disabled.",
                rules_triggered=["market_order"],
            )

        if proposal.notional < self.min_order_notional:
            return RiskResult(
                False,
                f"Order notional below minimum: {proposal.notional}",
                rules_triggered=["min_order_notional"],
            )

        if proposal.notional > self.max_single_order_notional:
            return RiskResult(
                False,
                f"Order notional exceeds max single order limit: {proposal.notional}",
                rules_triggered=["max_single_order_notional"],
            )

        if cash is not None and proposal.side == "buy" and proposal.notional > cash:
            return RiskResult(
                False,
                "Buy proposal would exceed available cash.",
                rules_triggered=["cash_available"],
                metadata_json={"cash": round(float(cash), 2)},
            )

        current_value = current_positions.get(proposal.symbol, 0.0)
        if proposal.side == "sell" and proposal.notional > current_value + 1:
            return RiskResult(
                False,
                "Sell proposal would exceed current long position value.",
                rules_triggered=["no_short"],
            )

        projected_value = (
            current_value + proposal.notional
            if proposal.side == "buy"
            else max(0.0, current_value - proposal.notional)
        )
        projected_weight = projected_value / account_equity if account_equity > 0 else 0.0
        gross_exposure = (
            sum(max(0.0, value) for value in current_positions.values()) + proposal.notional
            if proposal.side == "buy"
            else sum(max(0.0, value) for value in current_positions.values())
        )
        gross_weight = gross_exposure / account_equity if account_equity > 0 else 0.0
        if gross_weight > self.max_portfolio_gross_exposure:
            return RiskResult(
                False,
                f"Projected gross exposure exceeds limit: {gross_weight:.4f}",
                rules_triggered=["max_portfolio_gross_exposure"],
                metadata_json={
                    "projected_gross_exposure": round(gross_exposure, 2),
                    "projected_gross_weight": round(gross_weight, 6),
                },
            )

        symbol_snapshot = (market_snapshot or {}).get(proposal.symbol) or {}
        volatility_20d = _as_float(symbol_snapshot.get("volatility_20d"))
        if (
            volatility_20d is not None
            and volatility_20d >= self.high_volatility_cutoff
            and proposal.notional > self.max_single_order_notional * 0.5
        ):
            return RiskResult(
                False,
                "High-volatility symbol exceeds reduced notional cap.",
                rules_triggered=["high_volatility_cap"],
                metadata_json={
                    "volatility_20d": round(volatility_20d, 6),
                    "reduced_notional_cap": round(self.max_single_order_notional * 0.5, 2),
                },
            )

        correlated_positions = _high_correlation_positions(
            proposal.symbol,
            current_positions,
            correlation_matrix or {},
            threshold=self.high_correlation_cutoff,
        )
        if correlated_positions and projected_weight > self.max_symbol_weight * 0.75:
            return RiskResult(
                False,
                "Proposal concentrates exposure in highly correlated positions.",
                rules_triggered=["correlated_exposure"],
                metadata_json={"correlated_positions": correlated_positions},
            )

        if projected_weight > self.max_symbol_weight:
            triggered.append("max_symbol_weight")
            return RiskResult(
                False,
                f"Projected symbol weight exceeds limit: {projected_weight:.4f}",
                rules_triggered=triggered,
                metadata_json={
                    "projected_symbol_value": round(projected_value, 2),
                    "projected_symbol_weight": round(projected_weight, 6),
                },
            )

        return RiskResult(
            True,
            "Approved by deterministic risk rules.",
            adjusted_qty=proposal.qty,
            adjusted_notional=proposal.notional,
            adjusted_limit_price=proposal.limit_price,
            metadata_json={
                "projected_symbol_value": round(projected_value, 2),
                "projected_symbol_weight": round(projected_weight, 6),
                "projected_gross_weight": round(gross_weight, 6),
                "volatility_20d": volatility_20d,
                "correlated_positions": correlated_positions,
            },
        )


def _high_correlation_positions(
    symbol: str,
    current_positions: dict[str, float],
    correlation_matrix: dict[str, dict[str, float]],
    *,
    threshold: float,
) -> list[dict[str, Any]]:
    symbol_correlations = correlation_matrix.get(symbol, {})
    rows: list[dict[str, Any]] = []
    for other_symbol, market_value in current_positions.items():
        if other_symbol == symbol or market_value <= 0:
            continue
        correlation = _as_float(symbol_correlations.get(other_symbol))
        if correlation is not None and correlation >= threshold:
            rows.append(
                {
                    "symbol": other_symbol,
                    "market_value": round(float(market_value), 2),
                    "correlation": round(correlation, 4),
                }
            )
    return rows


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
