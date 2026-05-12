from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.repositories import OrderProposalRepository, OrderRepository
from app.db.session import session_scope
from app.execution.alpaca_broker import AlpacaBroker
from app.execution.order_manager import OrderManager
from app.execution.trading_guard import TradingGuard
from app.jobs.proposal_risk_job import ProposalRiskJob

SessionFactory = Callable[[], AbstractContextManager[Session]]


class PaperExecutionJob:
    def __init__(
        self,
        *,
        proposal_risk_job: ProposalRiskJob,
        broker: AlpacaBroker,
        session_factory: SessionFactory = session_scope,
        settings: Settings | None = None,
    ):
        self.proposal_risk_job = proposal_risk_job
        self.broker = broker
        self.session_factory = session_factory
        self.settings = settings or get_settings()

    @classmethod
    def from_settings(
        cls,
        *,
        settings: Settings | None = None,
        session_factory: SessionFactory = session_scope,
    ) -> PaperExecutionJob:
        settings = settings or get_settings()
        broker = AlpacaBroker.from_settings(settings)
        return cls(
            proposal_risk_job=ProposalRiskJob.from_settings(
                settings=settings,
                session_factory=session_factory,
            ),
            broker=broker,
            session_factory=session_factory,
            settings=settings,
        )

    def run(self, *, watchlist: list[str] | None = None) -> dict[str, Any]:
        guard = TradingGuard(
            broker=self.broker,
            settings=self.settings,
            session_factory=self.session_factory,
        ).check_paper_execution_allowed()
        if not guard.allowed:
            return {
                "cycle_id": None,
                "status": "skipped",
                "skipped": True,
                "reason": guard.reason,
                "guard": guard.to_dict(),
                "watchlist": watchlist or self.settings.watchlist,
                "submitted_orders": [],
                "saved": {
                    "orders": 0,
                },
            }

        proposal_result = self.proposal_risk_job.run(watchlist=watchlist)
        cycle_id = proposal_result["cycle_id"]
        submitted_orders = []

        with self.session_factory() as session:
            proposals = OrderProposalRepository(session).list_by_cycle_and_status(
                cycle_id,
                "approved",
            )
            manager = OrderManager(
                broker=self.broker,
                order_repository=OrderRepository(session),
            )
            for proposal in proposals:
                order_record, source = manager.submit_if_not_exists(proposal)
                submitted_orders.append(
                    {
                        "source": source,
                        "order_id": order_record.id,
                        "client_order_id": order_record.client_order_id,
                        "broker_order_id": order_record.broker_order_id,
                        "symbol": order_record.symbol,
                        "side": order_record.side,
                        "qty": order_record.qty,
                        "limit_price": order_record.limit_price,
                        "status": order_record.status,
                    }
                )

        return {
            **proposal_result,
            "guard": guard.to_dict(),
            "submitted_orders": submitted_orders,
            "saved": {
                **proposal_result["saved"],
                "orders": len(submitted_orders),
            },
        }
