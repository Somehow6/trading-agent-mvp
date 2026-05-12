from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.risk.risk_engine import RiskResult
from app.strategy.portfolio import OrderProposalDraft


@dataclass
class SimulatedBroker:
    cash: float
    commission_per_order: float = 1.0
    slippage_bps: float = 2.0
    positions: dict[str, float] = field(default_factory=dict)

    def current_positions_value(self, prices: dict[str, float]) -> dict[str, float]:
        return {
            symbol: round(qty * float(prices.get(symbol, 0.0)), 2)
            for symbol, qty in self.positions.items()
            if qty != 0.0
        }

    def equity(self, prices: dict[str, float]) -> float:
        return round(self.cash + sum(self.current_positions_value(prices).values()), 2)

    def execute(
        self,
        *,
        proposals: list[OrderProposalDraft],
        risk_results: list[RiskResult],
        prices: dict[str, float],
        as_of: str,
    ) -> list[dict[str, Any]]:
        orders: list[dict[str, Any]] = []
        for proposal, risk_result in zip(proposals, risk_results, strict=True):
            if not risk_result.approved:
                orders.append(_rejected_order(proposal, risk_result, as_of=as_of))
                continue
            price = float(prices.get(proposal.symbol) or 0.0)
            if price <= 0:
                orders.append(
                    {
                        **_base_order(proposal, as_of=as_of),
                        "status": "rejected",
                        "reason": "No executable point-in-time price.",
                    }
                )
                continue
            fill_price = self._fill_price(side=proposal.side, price=price)
            qty = float(risk_result.adjusted_qty or proposal.qty)
            gross_notional = round(qty * fill_price, 2)
            if proposal.side == "buy":
                total_cost = gross_notional + self.commission_per_order
                if total_cost > self.cash:
                    orders.append(
                        {
                            **_base_order(proposal, as_of=as_of),
                            "status": "rejected",
                            "reason": "Insufficient simulated cash.",
                            "fill_price": fill_price,
                        }
                    )
                    continue
                self.cash = round(self.cash - total_cost, 2)
                self.positions[proposal.symbol] = self.positions.get(proposal.symbol, 0.0) + qty
            else:
                held_qty = self.positions.get(proposal.symbol, 0.0)
                fill_qty = min(qty, held_qty)
                gross_notional = round(fill_qty * fill_price, 2)
                self.positions[proposal.symbol] = round(held_qty - fill_qty, 8)
                self.cash = round(self.cash + gross_notional - self.commission_per_order, 2)
                qty = fill_qty
            orders.append(
                {
                    **_base_order(proposal, as_of=as_of),
                    "status": "filled",
                    "qty": qty,
                    "fill_price": fill_price,
                    "gross_notional": gross_notional,
                    "commission": self.commission_per_order,
                    "cash_after": self.cash,
                    "risk": risk_result.metadata_json,
                }
            )
        return orders

    def snapshot(self, prices: dict[str, float]) -> dict[str, Any]:
        values = self.current_positions_value(prices)
        return {
            "cash": round(self.cash, 2),
            "positions_qty": {symbol: round(qty, 6) for symbol, qty in self.positions.items()},
            "positions_value": values,
            "equity": self.equity(prices),
            "gross_exposure": round(sum(max(0.0, value) for value in values.values()), 2),
        }

    def _fill_price(self, *, side: str, price: float) -> float:
        slippage = self.slippage_bps / 10_000
        multiplier = 1.0 + slippage if side == "buy" else 1.0 - slippage
        return round(price * multiplier, 4)


def _base_order(proposal: OrderProposalDraft, *, as_of: str) -> dict[str, Any]:
    return {
        "as_of": as_of,
        "symbol": proposal.symbol,
        "side": proposal.side,
        "qty": proposal.qty,
        "requested_notional": proposal.notional,
        "order_type": proposal.order_type,
        "limit_price": proposal.limit_price,
        "reason": proposal.reason,
    }


def _rejected_order(
    proposal: OrderProposalDraft,
    risk_result: RiskResult,
    *,
    as_of: str,
) -> dict[str, Any]:
    return {
        **_base_order(proposal, as_of=as_of),
        "status": "rejected",
        "reason": risk_result.reason,
        "rules_triggered": risk_result.rules_triggered,
        "risk": risk_result.metadata_json,
    }
