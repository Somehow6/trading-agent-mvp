from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MarketBar, NewsItem


def seed_demo_backtest_data(
    session: Session,
    *,
    start_date: date,
    end_date: date,
    watchlist: list[str],
) -> dict[str, int]:
    seeded_bars = 0
    seeded_news = 0
    history_start = start_date - timedelta(days=70)
    trading_days = _weekdays(history_start, end_date)
    for index, day in enumerate(trading_days):
        for symbol in watchlist:
            if _bar_exists(session, symbol=symbol, day=day):
                continue
            close = _price(symbol=symbol, index=index)
            session.add(
                MarketBar(
                    cycle_id=None,
                    symbol=symbol.upper(),
                    timeframe="1D",
                    ts=datetime.combine(day, time(hour=21), tzinfo=UTC),
                    open=round(close * 0.996, 4),
                    high=round(close * 1.012, 4),
                    low=round(close * 0.988, 4),
                    close=close,
                    volume=1_000_000 + index * 10_000,
                    source="backtest_demo",
                    raw_json={"seed": "demo_backtest"},
                )
            )
            seeded_bars += 1
    for offset, title, symbol in [
        (0, "AI demand optimism supports growth equities", "QQQ"),
        (2, "Fed inflation risk pressures duration-sensitive technology", "SPY"),
        (5, "Earnings beat narrative improves mega-cap sentiment", "QQQ"),
        (8, "Macro risk cools as rates stabilize", "SPY"),
    ]:
        published_day = start_date + timedelta(days=offset)
        if published_day > end_date or _news_exists(session, title=title):
            continue
        session.add(
            NewsItem(
                cycle_id=None,
                symbol=symbol,
                title=title,
                source="backtest_demo",
                url=f"demo://backtest/{published_day.isoformat()}/{symbol}",
                published_at=datetime.combine(published_day, time(hour=14), tzinfo=UTC),
                text=title,
                raw_json={"seed": "demo_backtest"},
            )
        )
        seeded_news += 1
    session.flush()
    return {"market_bars": seeded_bars, "news_items": seeded_news}


def _weekdays(start_date: date, end_date: date) -> list[date]:
    rows: list[date] = []
    current = start_date
    while current <= end_date:
        if current.weekday() < 5:
            rows.append(current)
        current += timedelta(days=1)
    return rows


def _price(*, symbol: str, index: int) -> float:
    base = {
        "SPY": 420.0,
        "QQQ": 350.0,
        "AAPL": 180.0,
        "MSFT": 310.0,
        "NVDA": 450.0,
    }.get(symbol.upper(), 100.0)
    trend = index * (0.75 if symbol.upper() in {"SPY", "QQQ"} else 0.35)
    shock = -8.0 if 48 <= index <= 52 and symbol.upper() in {"SPY", "QQQ"} else 0.0
    rebound = 5.0 if index > 55 and symbol.upper() == "QQQ" else 0.0
    return round(base + trend + shock + rebound, 4)


def _bar_exists(session: Session, *, symbol: str, day: date) -> bool:
    ts = datetime.combine(day, time(hour=21), tzinfo=UTC)
    return (
        session.scalar(
            select(MarketBar.id)
            .where(MarketBar.symbol == symbol.upper())
            .where(MarketBar.timeframe == "1D")
            .where(MarketBar.ts == ts)
            .where(MarketBar.source == "backtest_demo")
            .limit(1)
        )
        is not None
    )


def _news_exists(session: Session, *, title: str) -> bool:
    return (
        session.scalar(
            select(NewsItem.id)
            .where(NewsItem.title == title)
            .where(NewsItem.source == "backtest_demo")
            .limit(1)
        )
        is not None
    )
