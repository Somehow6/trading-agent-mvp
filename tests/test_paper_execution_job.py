from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import Settings
from app.db.models import Base, OrderProposal, OrderRecord
from app.jobs.paper_execution_job import PaperExecutionJob


@dataclass
class FakeOrder:
    id: int
    client_order_id: str
    broker_order_id: str
    symbol: str
    side: str
    qty: float
    limit_price: float
    status: str


class FakeBroker:
    def __init__(self):
        self.submitted = []

    def get_clock(self):
        return {"is_open": True, "next_open": "2026-05-06T09:30:00-04:00"}

    def get_account_summary(self):
        return type(
            "FakeAccount",
            (),
            {
                "status": "ACTIVE",
                "trading_blocked": False,
                "account_blocked": False,
                "transfers_blocked": False,
            },
        )()

    def get_order_by_client_order_id(self, client_order_id: str):
        return None

    def submit_limit_order(self, symbol, side, qty, limit_price, client_order_id):
        order = {
            "id": "broker-1",
            "client_order_id": client_order_id,
            "symbol": symbol,
            "side": side,
            "qty": str(qty),
            "type": "limit",
            "limit_price": str(limit_price),
            "status": "accepted",
        }
        self.submitted.append(order)
        return order


class FakeProposalRiskJob:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    def run(self, watchlist: list[str] | None = None) -> dict:
        with self.session_factory() as session:
            proposal = OrderProposal(
                cycle_id="cycle-1",
                strategy_name="spy_trend_v1",
                symbol="QQQ",
                side="buy",
                qty=59,
                notional=39_771.9,
                order_type="limit",
                limit_price=670.73,
                reason="test",
                status="approved",
                metadata_json={},
            )
            session.add(proposal)
        return {
            "cycle_id": "cycle-1",
            "saved": {"order_proposals": 1, "risk_decisions": 1},
            "watchlist": watchlist or ["SPY", "QQQ"],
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


def test_paper_execution_job_submits_approved_proposals() -> None:
    session_factory, local_session = make_session_factory()
    broker = FakeBroker()
    job = PaperExecutionJob(
        proposal_risk_job=FakeProposalRiskJob(session_factory),
        broker=broker,
        session_factory=session_factory,
        settings=Settings(_env_file=None, TRADING_MODE="paper_auto"),
    )

    result = job.run(watchlist=["SPY", "QQQ"])

    assert result["saved"]["orders"] == 1
    assert len(result["submitted_orders"]) == 1
    assert result["submitted_orders"][0]["status"] == "accepted"
    assert len(broker.submitted) == 1

    with local_session() as session:
        assert session.scalar(select(OrderRecord)).status == "accepted"
        assert session.scalar(select(OrderProposal)).status == "submitted"


def test_paper_execution_job_skips_when_market_closed() -> None:
    session_factory, local_session = make_session_factory()
    broker = FakeBroker()
    broker.get_clock = lambda: {"is_open": False, "next_open": "2026-05-07T09:30:00-04:00"}
    job = PaperExecutionJob(
        proposal_risk_job=FakeProposalRiskJob(session_factory),
        broker=broker,
        session_factory=session_factory,
        settings=Settings(_env_file=None, TRADING_MODE="paper_auto"),
    )

    result = job.run(watchlist=["SPY", "QQQ"])

    assert result["skipped"] is True
    assert result["submitted_orders"] == []
    assert len(broker.submitted) == 0
    with local_session() as session:
        assert session.scalar(select(OrderRecord)) is None
