from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from math import sqrt
from statistics import fmean, pstdev
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import MarketBar, NewsItem


class HistoricalDataPortal:
    """Point-in-time data access for historical simulation."""

    def __init__(self, session: Session):
        self.session = session

    def simulation_dates(
        self,
        *,
        start_date: date,
        end_date: date,
        symbols: list[str],
    ) -> list[datetime]:
        stmt = (
            select(MarketBar.ts)
            .where(MarketBar.symbol.in_([symbol.upper() for symbol in symbols]))
            .where(MarketBar.ts >= _as_of_datetime(start_date))
            .where(MarketBar.ts <= _as_of_datetime(end_date))
            .order_by(MarketBar.ts)
        )
        dates = sorted({row.date() for row in self.session.scalars(stmt)})
        return [_as_of_datetime(row) for row in dates]

    def market_snapshot(self, *, symbols: list[str], as_of: datetime) -> dict[str, Any]:
        snapshot: dict[str, Any] = {}
        for symbol in symbols:
            bars = self._bars_until(symbol=symbol, as_of=as_of, limit=260)
            if not bars:
                continue
            closes = [float(bar.close) for bar in bars]
            last = bars[-1]
            snapshot[symbol.upper()] = {
                "last_close": float(last.close),
                "ma_20": _moving_average(closes, 20),
                "ma_50": _moving_average(closes, 50),
                "ma_200": _moving_average(closes, 200),
                "return_20d": _window_return(closes, 20),
                "return_60d": _window_return(closes, 60),
                "volatility_20d": _annualized_volatility(closes[-21:]),
                "last_bar_ts": last.ts.isoformat(),
                "point_in_time_as_of": as_of.isoformat(),
            }
        return snapshot

    def news_items(
        self,
        *,
        symbols: list[str],
        as_of: datetime,
        lookback_days: int,
    ) -> list[dict[str, Any]]:
        since = as_of - timedelta(days=max(1, lookback_days))
        stmt = (
            select(NewsItem)
            .where(NewsItem.published_at.is_not(None))
            .where(NewsItem.published_at <= as_of)
            .where(NewsItem.published_at >= since)
            .where(
                (NewsItem.symbol.in_([symbol.upper() for symbol in symbols]))
                | (NewsItem.symbol.is_(None))
            )
            .order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
            .limit(50)
        )
        return [_compact_news(row) for row in self.session.scalars(stmt)]

    def prices(self, *, symbols: list[str], as_of: datetime) -> dict[str, float]:
        snapshot = self.market_snapshot(symbols=symbols, as_of=as_of)
        return {
            symbol: float(row["last_close"])
            for symbol, row in snapshot.items()
            if row.get("last_close") is not None
        }

    def _bars_until(self, *, symbol: str, as_of: datetime, limit: int) -> list[MarketBar]:
        stmt = (
            select(MarketBar)
            .where(
                and_(
                    MarketBar.symbol == symbol.upper(),
                    MarketBar.ts <= as_of,
                    MarketBar.timeframe == "1D",
                )
            )
            .order_by(MarketBar.ts.desc())
            .limit(limit)
        )
        return list(reversed(list(self.session.scalars(stmt))))


def available_history_summary(
    session: Session,
    *,
    symbols: list[str],
) -> dict[str, Any]:
    summary: dict[str, Any] = {"symbols": {}, "bar_count": 0, "news_count": 0}
    for symbol in symbols:
        stmt = select(MarketBar).where(MarketBar.symbol == symbol.upper()).order_by(MarketBar.ts)
        bars = list(session.scalars(stmt))
        summary["symbols"][symbol.upper()] = {
            "bar_count": len(bars),
            "first_ts": bars[0].ts.isoformat() if bars else None,
            "last_ts": bars[-1].ts.isoformat() if bars else None,
        }
        summary["bar_count"] += len(bars)
    summary["news_count"] = len(
        list(
            session.scalars(
                select(NewsItem).where(
                    (NewsItem.symbol.in_([symbol.upper() for symbol in symbols]))
                    | (NewsItem.symbol.is_(None))
                )
            )
        )
    )
    return summary


def _compact_news(row: NewsItem) -> dict[str, Any]:
    return {
        "symbol": row.symbol,
        "title": row.title,
        "source": row.source,
        "url": row.url,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "text": row.text,
        "raw_json": row.raw_json or {},
    }


def _moving_average(values: list[float], window: int) -> float:
    subset = values[-window:] if len(values) >= window else values
    return round(fmean(subset), 4)


def _window_return(values: list[float], window: int) -> float | None:
    if len(values) < 2:
        return None
    start_index = max(0, len(values) - window - 1)
    start = values[start_index]
    end = values[-1]
    if start == 0:
        return None
    return round((end - start) / start, 6)


def _annualized_volatility(values: list[float]) -> float | None:
    if len(values) < 3:
        return None
    returns = [
        (values[index] - values[index - 1]) / values[index - 1]
        for index in range(1, len(values))
        if values[index - 1] != 0
    ]
    if len(returns) < 2:
        return None
    return round(pstdev(returns) * sqrt(252), 6)


def _as_of_datetime(value: date) -> datetime:
    return datetime.combine(value, time(hour=21), tzinfo=UTC)
