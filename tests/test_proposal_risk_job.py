from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base, OrderProposal, RiskDecision
from app.jobs.proposal_risk_job import ProposalRiskJob


@dataclass
class FakeAccount:
    equity: float = 100_000.0
    cash: float = 100_000.0
    buying_power: float = 200_000.0


class FakeBroker:
    def get_account_summary(self) -> FakeAccount:
        return FakeAccount()

    def get_positions_value(self) -> dict[str, float]:
        return {}


class FakeResearchSignalJob:
    strategy = type("Strategy", (), {"name": "spy_trend_v1"})()

    def run(self, watchlist: list[str] | None = None) -> dict:
        return {
            "cycle_id": "cycle-1",
            "watchlist": watchlist or ["SPY", "QQQ"],
            "market_snapshot": {"QQQ": {"last_close": 500.0}},
            "events": [],
            "daily_summary": "",
            "targets": [
                {
                    "symbol": "QQQ",
                    "target_weight": 0.01,
                    "signal": "target_long",
                    "confidence": 1.0,
                    "reason": "test",
                    "metadata_json": {},
                }
            ],
            "saved": {"news_items": 0, "llm_events": 0, "signals": 1},
            "errors": [],
        }


def make_session_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    local_session = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    @contextmanager
    def session_scope() -> Generator[Session, None, None]:
        session = local_session()
        try:
            yield session
            session.commit()
        finally:
            session.close()

    return session_scope, local_session


def test_proposal_risk_job_saves_proposal_and_decision() -> None:
    session_factory, local_session = make_session_factory()
    job = ProposalRiskJob(
        research_signal_job=FakeResearchSignalJob(),
        broker=FakeBroker(),
        session_factory=session_factory,
    )

    result = job.run(watchlist=["SPY", "QQQ"])

    assert result["saved"]["order_proposals"] == 1
    assert result["saved"]["risk_decisions"] == 1
    assert result["risk_decisions"][0]["approved"]

    with local_session() as session:
        assert session.scalar(select(OrderProposal)).status == "approved"
        assert session.scalar(select(RiskDecision)).approved
