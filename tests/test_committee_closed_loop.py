from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.committee.closed_loop import build_investment_committee_loop
from app.db.models import (
    AccountSnapshot,
    BacktestExperiment,
    Base,
    DailyReport,
    MarketBar,
    OrderRecord,
    Signal,
    StrategyRun,
)


def make_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)
    return session_factory()


def test_committee_loop_links_research_to_feedback() -> None:
    session = make_session()
    now = datetime(2026, 5, 10, 14, 30, tzinfo=UTC)
    cycle_id = "cycle-loop"
    report_context = {
        "latest_cycle_id": cycle_id,
        "documents": [{"evidence_id": "D1"}],
        "pre_report_validation": {"status": "pass", "warnings": []},
        "report_validation": {"status": "pass", "warnings": []},
        "structured_report": {
            "investment_committee": {
                "symbol": "QQQ",
                "rating": "Hold",
                "action": "QQQ: 策略目标权重 40%，维持既有暴露并等待新增证据。",
                "confidence": 0.55,
                "thesis": "Trend constructive but macro evidence is incomplete.",
                "evidence_ids": ["D1"],
                "risk_flags": [],
            }
        },
    }
    run = StrategyRun(
        cycle_id=cycle_id,
        mode="paper_auto",
        status="finished",
        started_at=now,
        ended_at=now,
        metadata_json={},
    )
    report = DailyReport(
        cycle_id=cycle_id,
        report_date=date(2026, 5, 10),
        report_type="postmarket",
        title="Loop Report",
        content="# 交易系统日报",
        raw_json=report_context,
    )
    signal = Signal(
        cycle_id=cycle_id,
        strategy_name="spy_trend_v1",
        symbol="QQQ",
        ts=now,
        signal="target_long",
        target_weight=0.4,
        confidence=0.8,
    )
    session.add_all(
        [
            run,
            report,
            signal,
            OrderRecord(
                cycle_id=cycle_id,
                client_order_id="order-loop",
                symbol="QQQ",
                side="buy",
                qty=1,
                notional=400,
                order_type="market",
                status="filled",
            ),
            BacktestExperiment(
                name="loop-backtest",
                status="finished",
                strategy_name="spy_trend_v1",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 1, 31),
                initial_cash=100_000,
                watchlist_json=["SPY", "QQQ"],
                metrics_json={"total_return": 0.04, "max_drawdown": -0.02, "sharpe": 1.1},
                quality_json={"status": "pass"},
            ),
            MarketBar(
                cycle_id=cycle_id,
                symbol="QQQ",
                timeframe="1D",
                ts=now - timedelta(days=1),
                open=100,
                high=101,
                low=99,
                close=100,
                volume=1000,
            ),
            MarketBar(
                cycle_id=cycle_id,
                symbol="QQQ",
                timeframe="1D",
                ts=now + timedelta(days=1),
                open=102,
                high=103,
                low=101,
                close=102,
                volume=1000,
            ),
            AccountSnapshot(
                cycle_id="prev",
                equity=100_000,
                cash=50_000,
                buying_power=100_000,
                portfolio_value=100_000,
                ts=now - timedelta(days=1),
            ),
            AccountSnapshot(
                cycle_id=cycle_id,
                equity=101_000,
                cash=49_000,
                buying_power=99_000,
                portfolio_value=101_000,
                ts=now,
            ),
        ]
    )
    session.commit()

    loop = build_investment_committee_loop(
        session=session,
        selected_report=report,
        latest_run=run,
        report_context=report_context,
    )

    assert [stage["key"] for stage in loop["stages"]] == [
        "research",
        "conclusion",
        "position",
        "backtest",
        "live_performance",
        "feedback",
    ]
    assert loop["decision"]["rating"] == "Hold"
    assert loop["decision"]["target_weight"] == 0.4
    assert loop["evidence_gate"]["status"] == "pass"
    assert loop["backtest"]["status"] == "pass"
    assert loop["live_performance"]["status"] == "pass"
    assert loop["live_performance"]["return_label"] == "2.00%"
    assert loop["score"] >= 80


def test_committee_loop_feedback_flags_missing_evidence_and_backtest() -> None:
    session = make_session()
    report_context = {
        "latest_cycle_id": "cycle-weak",
        "pre_report_validation": {"status": "fail", "warnings": ["no documents"]},
        "structured_report": {
            "investment_committee": {
                "symbol": "QQQ",
                "rating": "Overweight",
                "action": "QQQ: 策略目标权重 80%。",
                "confidence": 0.9,
                "evidence_ids": [],
                "risk_flags": ["weak evidence"],
            }
        },
    }
    report = DailyReport(
        cycle_id="cycle-weak",
        report_date=date(2026, 5, 10),
        report_type="postmarket",
        title="Weak Report",
        content="# 交易系统日报",
        raw_json=report_context,
    )
    session.add(report)
    session.commit()

    loop = build_investment_committee_loop(
        session=session,
        selected_report=report,
        latest_run=None,
        report_context=report_context,
    )

    assert loop["evidence_gate"]["status"] == "warn"
    assert loop["backtest"]["status"] == "missing"
    assert any("先补一手证据" in item for item in loop["feedback"]["improvements"])
    assert any("参数化回测" in item for item in loop["feedback"]["improvements"])
