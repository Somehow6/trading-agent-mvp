from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pandas as pd
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

from app.config.settings import Settings, get_settings
from app.execution.alpaca_broker import secret_value, validate_alpaca_credentials


@dataclass(frozen=True)
class SymbolSnapshot:
    symbol: str
    last_close: float
    ma_50: float
    ma_200: float
    return_20d: float
    return_60d: float
    volatility_20d: float
    last_bar_ts: str
    source: str

    def as_dict(self) -> dict[str, float | str]:
        return {
            "last_close": self.last_close,
            "ma_50": self.ma_50,
            "ma_200": self.ma_200,
            "return_20d": self.return_20d,
            "return_60d": self.return_60d,
            "volatility_20d": self.volatility_20d,
            "last_bar_ts": self.last_bar_ts,
            "source": self.source,
        }


def parse_data_feed(value: str | None) -> DataFeed:
    normalized = (value or "iex").strip().lower()
    try:
        return DataFeed(normalized)
    except ValueError as exc:
        allowed = ", ".join(feed.value for feed in DataFeed)
        raise ValueError(f"Unsupported ALPACA_DATA_FEED={value!r}. Allowed: {allowed}") from exc


class AlpacaMarketData:
    def __init__(
        self,
        api_key: str,
        secret_key: str,
        feed: DataFeed = DataFeed.IEX,
    ):
        self.feed = feed
        self.client = StockHistoricalDataClient(api_key, secret_key)

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> AlpacaMarketData:
        settings = settings or get_settings()
        api_key = secret_value(settings.alpaca_api_key)
        secret_key = secret_value(settings.alpaca_secret_key)
        validate_alpaca_credentials(api_key, secret_key)
        return cls(
            api_key=api_key,
            secret_key=secret_key,
            feed=parse_data_feed(settings.alpaca_data_feed),
        )

    def get_daily_bars(self, symbols: list[str], days: int = 260) -> pd.DataFrame:
        end = datetime.now(UTC)
        start = end - timedelta(days=days * 2)
        request = StockBarsRequest(
            symbol_or_symbols=[symbol.upper() for symbol in symbols],
            timeframe=TimeFrame.Day,
            start=start,
            end=end,
            adjustment=Adjustment.ALL,
            feed=self.feed,
        )
        bars = self.client.get_stock_bars(request)
        df = bars.df.reset_index()
        if df.empty:
            return df
        df = df.rename(columns={"timestamp": "ts"})
        return df.sort_values(["symbol", "ts"]).reset_index(drop=True)

    def get_snapshot_features(self, symbols: list[str], days: int = 260) -> dict[str, dict]:
        bars = self.get_daily_bars(symbols, days=days)
        return build_snapshot_features(bars, source=f"alpaca:{self.feed.value}")


def build_snapshot_features(bars: pd.DataFrame, source: str = "alpaca:iex") -> dict[str, dict]:
    required_columns = {"symbol", "ts", "close"}
    missing = required_columns - set(bars.columns)
    if missing:
        raise ValueError(f"Bars dataframe missing required columns: {sorted(missing)}")

    snapshots: dict[str, dict] = {}
    for symbol, sub in bars.groupby("symbol"):
        ordered = sub.sort_values("ts").reset_index(drop=True)
        if len(ordered) < 200:
            continue

        close = ordered["close"].astype(float)
        returns = close.pct_change()
        snapshot = SymbolSnapshot(
            symbol=symbol,
            last_close=round(float(close.iloc[-1]), 4),
            ma_50=round(float(close.rolling(50).mean().iloc[-1]), 4),
            ma_200=round(float(close.rolling(200).mean().iloc[-1]), 4),
            return_20d=round(float(close.iloc[-1] / close.iloc[-21] - 1.0), 6),
            return_60d=round(float(close.iloc[-1] / close.iloc[-61] - 1.0), 6),
            volatility_20d=round(float(returns.tail(20).std() * (252**0.5)), 6),
            last_bar_ts=str(ordered["ts"].iloc[-1]),
            source=source,
        )
        snapshots[symbol] = snapshot.as_dict()

    return snapshots
