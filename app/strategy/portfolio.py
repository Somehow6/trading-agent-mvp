from __future__ import annotations

from dataclasses import dataclass, field
from math import floor
from typing import Any

from app.strategy.spy_trend import TargetPosition


@dataclass(frozen=True)
class OrderProposalDraft:
    strategy_name: str
    symbol: str
    side: str
    qty: float
    notional: float
    order_type: str
    limit_price: float
    reason: str
    metadata_json: dict[str, Any] = field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        return {
            "strategy_name": self.strategy_name,
            "symbol": self.symbol,
            "side": self.side,
            "qty": self.qty,
            "notional": self.notional,
            "order_type": self.order_type,
            "limit_price": self.limit_price,
            "reason": self.reason,
            "status": "proposed",
            "metadata_json": self.metadata_json,
        }


class PortfolioEngine:
    def __init__(self, min_order_notional: float = 100.0):
        self.min_order_notional = min_order_notional

    def build_order_proposals(
        self,
        *,
        strategy_name: str,
        targets: list[TargetPosition],
        account_equity: float,
        current_positions: dict[str, float],
        prices: dict[str, float],
    ) -> list[OrderProposalDraft]:
        proposals: list[OrderProposalDraft] = []
        for target in targets:
            price = prices.get(target.symbol)
            if price is None or price <= 0:
                continue

            target_value = account_equity * target.target_weight
            current_value = current_positions.get(target.symbol, 0.0)
            diff = target_value - current_value
            if abs(diff) < self.min_order_notional:
                continue

            side = "buy" if diff > 0 else "sell"
            qty = float(floor(abs(diff) / price))
            if qty <= 0:
                continue
            notional = round(qty * price, 2)
            limit_price = self._reference_limit_price(side=side, price=price)
            proposals.append(
                OrderProposalDraft(
                    strategy_name=strategy_name,
                    symbol=target.symbol,
                    side=side,
                    qty=qty,
                    notional=notional,
                    order_type="limit",
                    limit_price=limit_price,
                    reason=target.reason,
                    metadata_json={
                        "target_weight": target.target_weight,
                        "target_value": round(target_value, 2),
                        "current_value": round(current_value, 2),
                        "reference_price": price,
                    },
                )
            )
        return proposals

    @staticmethod
    def _reference_limit_price(*, side: str, price: float) -> float:
        multiplier = 0.995 if side == "buy" else 1.005
        return round(price * multiplier, 2)
