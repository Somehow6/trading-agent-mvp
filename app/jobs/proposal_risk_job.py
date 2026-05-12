from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.repositories import OrderProposalRepository, RiskDecisionRepository
from app.db.session import session_scope
from app.execution.alpaca_broker import AlpacaBroker
from app.jobs.research_signal_job import ResearchSignalJob
from app.risk.risk_engine import RiskEngine, RiskResult
from app.strategy.portfolio import OrderProposalDraft, PortfolioEngine
from app.strategy.spy_trend import TargetPosition

SessionFactory = Callable[[], AbstractContextManager[Session]]


class ProposalRiskJob:
    def __init__(
        self,
        *,
        research_signal_job: ResearchSignalJob,
        broker: AlpacaBroker,
        session_factory: SessionFactory = session_scope,
        settings: Settings | None = None,
    ):
        self.research_signal_job = research_signal_job
        self.broker = broker
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self.portfolio = PortfolioEngine(min_order_notional=self.settings.min_order_notional)
        self.risk = RiskEngine(
            max_single_order_notional=self.settings.max_single_order_notional,
            max_symbol_weight=self.settings.max_symbol_weight,
            min_order_notional=self.settings.min_order_notional,
            allow_market_orders=self.settings.allow_market_orders,
            max_portfolio_gross_exposure=self.settings.max_portfolio_gross_exposure,
            high_volatility_cutoff=self.settings.high_volatility_cutoff,
            high_correlation_cutoff=self.settings.high_correlation_cutoff,
        )

    @classmethod
    def from_settings(
        cls,
        *,
        settings: Settings | None = None,
        session_factory: SessionFactory = session_scope,
    ) -> ProposalRiskJob:
        settings = settings or get_settings()
        return cls(
            research_signal_job=ResearchSignalJob.from_settings(
                settings=settings,
                session_factory=session_factory,
            ),
            broker=AlpacaBroker.from_settings(settings),
            session_factory=session_factory,
            settings=settings,
        )

    def run(self, *, watchlist: list[str] | None = None) -> dict[str, Any]:
        research_result = self.research_signal_job.run(watchlist=watchlist)
        cycle_id = research_result["cycle_id"]
        account = self.broker.get_account_summary()
        current_positions = self.broker.get_positions_value()
        prices = self._extract_prices(research_result["market_snapshot"])
        targets = [self._target_from_dict(raw) for raw in research_result["targets"]]
        proposal_drafts = self.portfolio.build_order_proposals(
            strategy_name=self.research_signal_job.strategy.name,
            targets=targets,
            account_equity=account.equity,
            current_positions=current_positions,
            prices=prices,
        )
        risk_results = [
            self.risk.check_order(
                proposal,
                account_equity=account.equity,
                current_positions=current_positions,
                cash=account.cash,
                market_snapshot=research_result.get("market_snapshot", {}),
                correlation_matrix=(
                    research_result.get("technical_analysis", {}).get("correlation_matrix", {})
                ),
            )
            for proposal in proposal_drafts
        ]

        saved_summary = self._save_proposals_and_decisions(
            cycle_id=cycle_id,
            proposal_drafts=proposal_drafts,
            risk_results=risk_results,
        )

        return {
            **research_result,
            "account": {
                "equity": account.equity,
                "cash": account.cash,
                "buying_power": account.buying_power,
            },
            "current_positions": current_positions,
            "order_proposals": [
                {
                    **proposal.to_record(),
                    "status": "approved" if risk_result.approved else "rejected",
                }
                for proposal, risk_result in zip(proposal_drafts, risk_results, strict=True)
            ],
            "risk_decisions": [
                {
                    "approved": result.approved,
                    "reason": result.reason,
                    "rules_triggered": result.rules_triggered,
                    "metadata_json": result.metadata_json,
                }
                for result in risk_results
            ],
            "saved": {
                **research_result["saved"],
                **saved_summary,
            },
        }

    def _save_proposals_and_decisions(
        self,
        *,
        cycle_id: str,
        proposal_drafts: list[OrderProposalDraft],
        risk_results: list[RiskResult],
    ) -> dict[str, int]:
        with self.session_factory() as session:
            saved_proposals = OrderProposalRepository(session).save_many(
                cycle_id,
                [proposal.to_record() for proposal in proposal_drafts],
            )
            decision_records = []
            for proposal_row, risk_result in zip(saved_proposals, risk_results, strict=True):
                proposal_row.status = "approved" if risk_result.approved else "rejected"
                decision_records.append(
                    {
                        "proposal_id": proposal_row.id,
                        "approved": risk_result.approved,
                        "reason": risk_result.reason,
                        "adjusted_qty": risk_result.adjusted_qty,
                        "adjusted_notional": risk_result.adjusted_notional,
                        "adjusted_limit_price": risk_result.adjusted_limit_price,
                        "rules_triggered": risk_result.rules_triggered,
                        "metadata_json": risk_result.metadata_json,
                    }
                )
            saved_decisions = RiskDecisionRepository(session).save_many(cycle_id, decision_records)

        return {
            "order_proposals": len(saved_proposals),
            "risk_decisions": len(saved_decisions),
        }

    @staticmethod
    def _extract_prices(market_snapshot: dict) -> dict[str, float]:
        return {
            symbol: float(snapshot["last_close"])
            for symbol, snapshot in market_snapshot.items()
            if "last_close" in snapshot
        }

    @staticmethod
    def _target_from_dict(raw: dict) -> TargetPosition:
        return TargetPosition(
            symbol=raw["symbol"],
            target_weight=float(raw["target_weight"]),
            signal=raw["signal"],
            confidence=float(raw["confidence"]),
            reason=raw["reason"],
            metadata_json=dict(raw.get("metadata_json", {})),
        )
