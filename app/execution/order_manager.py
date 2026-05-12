from __future__ import annotations

import hashlib
from typing import Any

from app.db.models import OrderProposal, OrderRecord
from app.db.repositories import OrderRepository


def make_client_order_id(proposal: OrderProposal) -> str:
    raw = (
        f"{proposal.cycle_id}:{proposal.id}:{proposal.strategy_name}:"
        f"{proposal.symbol}:{proposal.side}:{proposal.qty}:{proposal.limit_price}"
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    prefix = proposal.strategy_name.replace("_", "-")[:24]
    return f"{prefix}-{digest}"


class OrderManager:
    def __init__(self, broker, order_repository: OrderRepository):
        self.broker = broker
        self.order_repository = order_repository

    def submit_if_not_exists(self, proposal: OrderProposal) -> tuple[OrderRecord, str]:
        client_order_id = make_client_order_id(proposal)
        existing = self.order_repository.get_by_client_order_id(client_order_id)
        if existing is not None:
            return existing, "existing_db"

        fallback_order = self._fallback_order(proposal)
        broker_order = self.broker.get_order_by_client_order_id(client_order_id)
        source = "existing_broker"
        if broker_order is None:
            broker_order = self.broker.submit_limit_order(
                symbol=proposal.symbol,
                side=proposal.side,
                qty=float(proposal.qty),
                limit_price=float(proposal.limit_price),
                client_order_id=client_order_id,
            )
            source = "submitted"

        record = self.order_repository.save_broker_order(
            cycle_id=proposal.cycle_id,
            proposal_id=proposal.id,
            client_order_id=client_order_id,
            broker_order=broker_order,
            fallback_order=fallback_order,
        )
        proposal.status = "submitted"
        return record, source

    @staticmethod
    def _fallback_order(proposal: OrderProposal) -> dict[str, Any]:
        return {
            "symbol": proposal.symbol,
            "side": proposal.side,
            "qty": proposal.qty,
            "notional": proposal.notional,
            "order_type": proposal.order_type,
            "limit_price": proposal.limit_price,
        }
