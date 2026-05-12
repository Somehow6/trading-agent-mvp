from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base, OrderProposal
from app.db.repositories import OrderRepository
from app.execution.order_manager import OrderManager, make_client_order_id


class FakeBroker:
    def __init__(self):
        self.submitted: list[dict] = []

    def get_order_by_client_order_id(self, client_order_id: str):
        return None

    def submit_limit_order(self, symbol, side, qty, limit_price, client_order_id):
        order = {
            "id": f"broker-{len(self.submitted) + 1}",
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


def make_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)()


def add_proposal(session: Session) -> OrderProposal:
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
    session.flush()
    return proposal


def test_make_client_order_id_is_stable() -> None:
    session = make_session()
    proposal = add_proposal(session)

    assert make_client_order_id(proposal) == make_client_order_id(proposal)


def test_order_manager_submits_once_and_reuses_db_record() -> None:
    session = make_session()
    proposal = add_proposal(session)
    broker = FakeBroker()
    manager = OrderManager(broker=broker, order_repository=OrderRepository(session))

    first, first_source = manager.submit_if_not_exists(proposal)
    second, second_source = manager.submit_if_not_exists(proposal)

    assert first_source == "submitted"
    assert second_source == "existing_db"
    assert first.id == second.id
    assert len(broker.submitted) == 1
    assert proposal.status == "submitted"
