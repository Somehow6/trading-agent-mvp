from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any


def evaluate_signal_records(
    *,
    signals: list[Any],
    market_bars: list[Any],
    benchmark_symbol: str = "SPY",
) -> dict[str, Any]:
    signal_rows = [_compact_signal(signal) for signal in signals]
    bars_by_symbol = _bars_by_symbol(market_bars)
    forward_returns: list[dict[str, Any]] = []
    for signal in signal_rows:
        symbol = signal["symbol"]
        bars = bars_by_symbol.get(symbol) or bars_by_symbol.get(benchmark_symbol) or []
        estimated_return = _estimate_forward_return(bars)
        forward_returns.append(
            {
                "cycle_id": signal.get("cycle_id"),
                "symbol": symbol,
                "signal": signal.get("signal"),
                "target_weight": signal.get("target_weight"),
                "confidence": signal.get("confidence"),
                "estimated_forward_return": estimated_return,
                "weighted_return": (
                    estimated_return * float(signal.get("target_weight") or 0.0)
                    if estimated_return is not None
                    else None
                ),
            }
        )
    weighted_returns = [
        row["weighted_return"] for row in forward_returns if row["weighted_return"] is not None
    ]
    hit_rate_rows = [
        row
        for row in forward_returns
        if row["estimated_forward_return"] is not None
        and float(row.get("target_weight") or 0.0) != 0.0
    ]
    hits = [
        row
        for row in hit_rate_rows
        if (float(row["target_weight"]) > 0 and float(row["estimated_forward_return"]) > 0)
        or (float(row["target_weight"]) < 0 and float(row["estimated_forward_return"]) < 0)
    ]
    metrics = {
        "signal_count": len(signal_rows),
        "symbols": sorted({row["symbol"] for row in signal_rows}),
        "avg_confidence": _average(row.get("confidence") for row in signal_rows),
        "avg_target_weight": _average(row.get("target_weight") for row in signal_rows),
        "avg_weighted_forward_return": _average(weighted_returns),
        "directional_hit_rate": round(len(hits) / len(hit_rate_rows), 4) if hit_rate_rows else None,
        "price_coverage_rate": (
            round(len(hit_rate_rows) / len(signal_rows), 4) if signal_rows else 0.0
        ),
    }
    return {
        "metrics": metrics,
        "result": {
            "benchmark_symbol": benchmark_symbol,
            "forward_returns": forward_returns,
            "bar_symbols": sorted(bars_by_symbol.keys()),
        },
    }


def _compact_signal(signal: Any) -> dict[str, Any]:
    if isinstance(signal, dict):
        return dict(signal)
    return {
        "cycle_id": getattr(signal, "cycle_id", None),
        "symbol": getattr(signal, "symbol", None),
        "signal": getattr(signal, "signal", None),
        "target_weight": getattr(signal, "target_weight", None),
        "confidence": getattr(signal, "confidence", None),
    }


def _bars_by_symbol(market_bars: list[Any]) -> dict[str, list[Any]]:
    rows: dict[str, list[Any]] = defaultdict(list)
    for bar in market_bars:
        symbol = getattr(bar, "symbol", None) if not isinstance(bar, dict) else bar.get("symbol")
        if symbol:
            rows[str(symbol).upper()].append(bar)
    for symbol in rows:
        rows[symbol].sort(key=_bar_timestamp)
    return rows


def _estimate_forward_return(bars: list[Any]) -> float | None:
    if len(bars) < 2:
        return None
    first_close = _as_float(_bar_value(bars[0], "close"))
    last_close = _as_float(_bar_value(bars[-1], "close"))
    if first_close in (None, 0.0) or last_close is None:
        return None
    return round((last_close - first_close) / first_close, 6)


def _bar_timestamp(bar: Any) -> Any:
    return _bar_value(bar, "ts")


def _bar_value(bar: Any, key: str) -> Any:
    if isinstance(bar, dict):
        return bar.get(key)
    return getattr(bar, key, None)


def _average(values: Any) -> float | None:
    clean = [_as_float(value) for value in values]
    clean = [value for value in clean if value is not None]
    return round(sum(clean) / len(clean), 6) if clean else None


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def evaluation_parameters(
    *,
    start_date: date | None,
    end_date: date | None,
    benchmark_symbol: str,
) -> dict[str, Any]:
    return {
        "start_date": str(start_date) if start_date else None,
        "end_date": str(end_date) if end_date else None,
        "benchmark_symbol": benchmark_symbol,
        "method": "stored_signal_forward_return_proxy",
    }
