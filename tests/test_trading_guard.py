from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import Settings
from app.db.models import Base
from app.execution.trading_guard import TradingGuard


class FakeBroker:
    def __init__(self, *, is_open: bool = True):
        self.is_open = is_open

    def get_clock(self):
        return {
            "is_open": self.is_open,
            "next_open": "2026-05-06T09:30:00-04:00",
        }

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

    return session_scope


def test_trading_guard_allows_paper_auto_when_market_open() -> None:
    guard = TradingGuard(
        broker=FakeBroker(is_open=True),
        settings=Settings(_env_file=None, TRADING_MODE="paper_auto"),
        session_factory=make_session_factory(),
    )

    result = guard.check_paper_execution_allowed()

    assert result.allowed is True
    assert result.reason == "允许提交 Alpaca Paper 订单。"


def test_trading_guard_blocks_when_kill_switch_paused() -> None:
    session_factory = make_session_factory()
    guard = TradingGuard(
        broker=FakeBroker(is_open=True),
        settings=Settings(_env_file=None, TRADING_MODE="paper_auto"),
        session_factory=session_factory,
    )

    guard.set_auto_trading_enabled(enabled=False, reason="test pause")
    result = guard.check_paper_execution_allowed()

    assert result.allowed is False
    assert "Kill Switch" in result.reason


def test_trading_guard_blocks_when_market_closed() -> None:
    guard = TradingGuard(
        broker=FakeBroker(is_open=False),
        settings=Settings(_env_file=None, TRADING_MODE="paper_auto"),
        session_factory=make_session_factory(),
    )

    result = guard.check_paper_execution_allowed()

    assert result.allowed is False
    assert "未开盘" in result.reason
