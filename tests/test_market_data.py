from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from app.data.alpaca_market_data import build_snapshot_features, parse_data_feed


def test_parse_data_feed_accepts_iex() -> None:
    assert parse_data_feed("iex").value == "iex"


def test_parse_data_feed_rejects_unknown_feed() -> None:
    with pytest.raises(ValueError):
        parse_data_feed("unknown")


def test_build_snapshot_features() -> None:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    rows = []
    for index in range(220):
        rows.append(
            {
                "symbol": "SPY",
                "ts": start + timedelta(days=index),
                "close": 100 + index,
            }
        )

    snapshot = build_snapshot_features(pd.DataFrame(rows), source="test")

    assert set(snapshot) == {"SPY"}
    assert snapshot["SPY"]["last_close"] == 319.0
    assert snapshot["SPY"]["ma_50"] > snapshot["SPY"]["ma_200"]
    assert snapshot["SPY"]["return_20d"] > 0
    assert snapshot["SPY"]["source"] == "test"
