from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.repositories import (
    AccountSnapshotRepository,
    OrderRepository,
    OrderStatusEventRepository,
    PositionSnapshotRepository,
)
from app.db.session import session_scope
from app.execution.alpaca_broker import AlpacaBroker

SessionFactory = Callable[[], AbstractContextManager[Session]]
OPEN_ORDER_STATUSES = {
    "new",
    "accepted",
    "pending_new",
    "partially_filled",
    "pending_replace",
    "pending_cancel",
    "held",
}


def make_reconciliation_cycle_id() -> str:
    return f"reconciliation-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"


class ReconciliationJob:
    def __init__(
        self,
        *,
        broker: AlpacaBroker,
        session_factory: SessionFactory = session_scope,
        settings: Settings | None = None,
    ):
        self.broker = broker
        self.session_factory = session_factory
        self.settings = settings or get_settings()

    @classmethod
    def from_settings(
        cls,
        *,
        settings: Settings | None = None,
        session_factory: SessionFactory = session_scope,
    ) -> ReconciliationJob:
        settings = settings or get_settings()
        return cls(
            broker=AlpacaBroker.from_settings(settings),
            session_factory=session_factory,
            settings=settings,
        )

    def run(self, *, cycle_id: str | None = None) -> dict[str, Any]:
        cycle_id = cycle_id or make_reconciliation_cycle_id()
        account = self.broker.get_account_summary()
        warnings: list[str] = []
        stale_open_orders: list[dict[str, Any]] = []
        cancel_requested: list[dict[str, Any]] = []

        with self.session_factory() as session:
            order_repo = OrderRepository(session)
            event_repo = OrderStatusEventRepository(session)
            account_snapshot = AccountSnapshotRepository(session).save(
                cycle_id=cycle_id,
                account=account,
                raw_json={
                    "equity": account.equity,
                    "cash": account.cash,
                    "buying_power": account.buying_power,
                    "portfolio_value": account.portfolio_value,
                },
            )
            local_orders = order_repo.list_all_with_broker_ids()
            synced_orders = []
            for order in local_orders:
                broker_order = self.broker.get_order_by_id(str(order.broker_order_id))
                if broker_order is None:
                    warnings.append(f"Broker order not found: {order.broker_order_id}")
                    continue
                before_status = order.status
                order_repo.update_from_broker_order(order, broker_order)
                event_repo.save_from_broker_order(order=order, broker_order=broker_order)
                order_status = str(order.status)
                age_minutes = self._order_age_minutes(order.submitted_at)
                is_stale = (
                    order_status in OPEN_ORDER_STATUSES
                    and age_minutes >= self.settings.stale_order_cancel_minutes
                )
                if is_stale:
                    stale_payload = {
                        "order_id": order.id,
                        "client_order_id": order.client_order_id,
                        "broker_order_id": order.broker_order_id,
                        "symbol": order.symbol,
                        "side": order.side,
                        "status": order.status,
                        "age_minutes": round(age_minutes, 1),
                    }
                    stale_open_orders.append(stale_payload)
                    warnings.append(
                        f"Open order is stale: {order.client_order_id} age={round(age_minutes, 1)}m"
                    )
                    if self.settings.auto_cancel_stale_orders and order.broker_order_id:
                        self.broker.cancel_order_by_id(str(order.broker_order_id))
                        event_repo.save_from_broker_order(
                            order=order,
                            broker_order={
                                **broker_order,
                                "status": order.status,
                                "cancel_requested_at": datetime.now(UTC).isoformat(),
                            },
                            event_type="cancel_requested",
                        )
                        cancel_requested.append(stale_payload)
                synced_orders.append(
                    {
                        "order_id": order.id,
                        "client_order_id": order.client_order_id,
                        "broker_order_id": order.broker_order_id,
                        "before_status": before_status,
                        "after_status": order.status,
                        "symbol": order.symbol,
                        "side": order.side,
                        "qty": order.qty,
                    }
                )

            positions = self.broker.get_positions_summary()
            saved_positions = PositionSnapshotRepository(session).save_many(
                cycle_id=cycle_id,
                positions=positions,
            )

        return {
            "cycle_id": cycle_id,
            "account": {
                "equity": account.equity,
                "cash": account.cash,
                "buying_power": account.buying_power,
                "portfolio_value": account.portfolio_value,
            },
            "synced_orders": synced_orders,
            "positions": positions,
            "saved": {
                "order_status_events": len(synced_orders) + len(cancel_requested),
                "account_snapshots": 1 if account_snapshot else 0,
                "position_snapshots": len(saved_positions),
            },
            "open_orders": [
                order for order in synced_orders if order["after_status"] in OPEN_ORDER_STATUSES
            ],
            "stale_open_orders": stale_open_orders,
            "cancel_requested": cancel_requested,
            "warnings": warnings,
        }

    @staticmethod
    def _order_age_minutes(submitted_at: datetime) -> float:
        observed_at = submitted_at
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        return max(0.0, (datetime.now(UTC) - observed_at).total_seconds() / 60.0)
