from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import Settings
from app.db.models import AccountSnapshot, Base, OrderRecord, OrderStatusEvent, PositionSnapshot
from app.jobs.reconciliation import ReconciliationJob


@dataclass
class FakeAccount:
    equity: float = 100_000.0
    cash: float = 60_000.0
    buying_power: float = 120_000.0
    portfolio_value: float = 100_000.0


class FakeBroker:
    def __init__(self):
        self.canceled: list[str] = []

    def get_account_summary(self) -> FakeAccount:
        return FakeAccount()

    def get_order_by_id(self, order_id: str):
        return {
            "id": order_id,
            "client_order_id": "client-1",
            "symbol": "QQQ",
            "side": "buy",
            "qty": "59",
            "type": "limit",
            "limit_price": "670.73",
            "status": "filled",
        }

    def get_positions_summary(self) -> list[dict]:
        return [
            {
                "symbol": "QQQ",
                "qty": 59,
                "market_value": 39_900.0,
                "cost_basis": 39_571.0,
                "unrealized_pl": 329.0,
                "current_price": 676.27,
                "raw_json": {"symbol": "QQQ"},
            }
        ]

    def cancel_order_by_id(self, order_id: str) -> None:
        self.canceled.append(order_id)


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


def seed_order(session_factory) -> None:
    with session_factory() as session:
        session.add(
            OrderRecord(
                cycle_id="cycle-1",
                client_order_id="client-1",
                broker_order_id="broker-1",
                symbol="QQQ",
                side="buy",
                qty=59,
                notional=39_771.9,
                order_type="limit",
                limit_price=670.73,
                status="accepted",
                raw_response={},
                submitted_at=datetime.now(UTC) - timedelta(minutes=180),
            )
        )


def test_reconciliation_updates_order_and_saves_position_snapshot() -> None:
    session_factory, local_session = make_session_factory()
    seed_order(session_factory)
    job = ReconciliationJob(broker=FakeBroker(), session_factory=session_factory)

    result = job.run(cycle_id="recon-1")

    assert result["saved"]["order_status_events"] == 1
    assert result["saved"]["account_snapshots"] == 1
    assert result["saved"]["position_snapshots"] == 1
    assert result["synced_orders"][0]["before_status"] == "accepted"
    assert result["synced_orders"][0]["after_status"] == "filled"

    with local_session() as session:
        assert session.scalar(select(OrderRecord)).status == "filled"
        assert session.scalar(select(OrderStatusEvent)).status == "filled"
        assert session.scalar(select(PositionSnapshot)).symbol == "QQQ"
        assert session.scalar(select(AccountSnapshot)).equity == 100_000.0


def test_reconciliation_flags_and_optionally_cancels_stale_open_order() -> None:
    session_factory, local_session = make_session_factory()
    seed_order(session_factory)
    broker = FakeBroker()
    broker.get_order_by_id = lambda order_id: {
        "id": order_id,
        "client_order_id": "client-1",
        "symbol": "QQQ",
        "side": "buy",
        "qty": "59",
        "type": "limit",
        "limit_price": "670.73",
        "status": "accepted",
    }
    job = ReconciliationJob(
        broker=broker,
        session_factory=session_factory,
        settings=Settings(
            _env_file=None,
            STALE_ORDER_CANCEL_MINUTES=30,
            AUTO_CANCEL_STALE_ORDERS=True,
        ),
    )

    result = job.run(cycle_id="recon-stale")

    assert len(result["stale_open_orders"]) == 1
    assert result["cancel_requested"][0]["broker_order_id"] == "broker-1"
    assert broker.canceled == ["broker-1"]
    assert result["saved"]["order_status_events"] == 2

    with local_session() as session:
        events = session.scalars(select(OrderStatusEvent).order_by(OrderStatusEvent.id)).all()
        assert [event.event_type for event in events] == ["broker_sync", "cancel_requested"]
