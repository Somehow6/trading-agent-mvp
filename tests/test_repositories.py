from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base, LLMEvent, NewsItem, ResearchTraceEntry, Signal, StrategyRun
from app.db.repositories import (
    CatalystEventRepository,
    CostUsageRepository,
    FundamentalSnapshotRepository,
    LLMEventRepository,
    NewsItemRepository,
    ResearchTraceRepository,
    SignalRepository,
    StrategyRunRepository,
    ThesisLogRepository,
)


def make_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, class_=Session)()


def test_repositories_persist_research_outputs() -> None:
    session = make_session()

    run = StrategyRunRepository(session).create_started(
        cycle_id="cycle-1",
        mode="research_only",
        metadata_json={"watchlist": ["SPY"], "as_of": date(2026, 5, 10)},
    )
    news = NewsItemRepository(session).save_many(
        "cycle-1",
        [
            {
                "symbol": "SPY",
                "title": "Mock title",
                "source": "mock",
                "published_at": "2026-05-02T00:00:00Z",
            }
        ],
    )
    events = LLMEventRepository(session).save_many(
        "cycle-1",
        [
            {
                "symbol": "SPY",
                "event_type": "macro",
                "direction": "neutral",
                "confidence": 0.5,
                "risk_flags": ["inflation"],
                "summary": "Rates remain in focus.",
                "sources": ["mock://news"],
            }
        ],
        model_name="test-model",
    )
    signals = SignalRepository(session).save_many(
        "cycle-1",
        [
            {
                "strategy_name": "spy_trend_v1",
                "symbol": "QQQ",
                "signal": "target_long",
                "target_weight": 0.8,
                "confidence": 1.0,
                "metadata_json": {"reason": "test"},
            }
        ],
    )
    trace_entries = ResearchTraceRepository(session).save_many(
        "cycle-1",
        [
            {
                "phase": "validation",
                "entry_type": "pass",
                "summary": "ok",
                "payload_json": {"status": "pass"},
            }
        ],
    )
    fundamentals = FundamentalSnapshotRepository(session).save_many(
        cycle_id="cycle-1",
        snapshots=[
            {
                "symbol": "SPY",
                "provider": "mock",
                "status": "mock",
                "financials_json": {"revenue_growth_yoy": 0.1},
                "ratios_json": {"pe": 20},
            }
        ],
    )
    catalysts = CatalystEventRepository(session).save_many(
        cycle_id="cycle-1",
        events=[
            {
                "symbol": "SPY",
                "event_type": "macro_watch",
                "title": "FOMC watch",
                "source": "mock",
                "importance": "medium",
            }
        ],
    )
    theses = ThesisLogRepository(session).save_many(
        [
            {
                "symbol": "SPY",
                "theme": "macro",
                "cycle_id": "cycle-1",
                "thesis": "Rates matter.",
                "conclusion": "Watch duration.",
                "confidence": 0.6,
            }
        ]
    )
    usage = CostUsageRepository(session).save_many(
        cycle_id="cycle-1",
        entries=[
            {
                "usage_type": "llm_input_estimate",
                "provider": "deepseek",
                "model": "deepseek-v4-flash",
                "quantity": 1000,
                "unit": "token",
                "estimated_cost_usd": 0.001,
            }
        ],
    )
    StrategyRunRepository(session).mark_finished(run)
    session.commit()

    assert len(news) == 1
    assert len(events) == 1
    assert len(signals) == 1
    assert len(trace_entries) == 1
    assert len(fundamentals) == 1
    assert len(catalysts) == 1
    assert len(theses) == 1
    assert len(usage) == 1
    assert session.scalar(select(StrategyRun).where(StrategyRun.cycle_id == "cycle-1")).status
    assert session.scalar(select(StrategyRun)).metadata_json["as_of"] == "2026-05-10"
    assert session.scalar(select(NewsItem)).symbol == "SPY"
    assert session.scalar(select(LLMEvent)).model_name == "test-model"
    assert session.scalar(select(Signal)).target_weight == 0.8
    assert session.scalar(select(ResearchTraceEntry)).entry_type == "pass"
