from __future__ import annotations

from typing import Any


def build_technical_analysis(market_snapshot: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    risk_flags: list[str] = []
    for symbol, snapshot in sorted((market_snapshot or {}).items()):
        if not isinstance(snapshot, dict):
            continue
        last_close = _as_float(snapshot.get("last_close"))
        ma_20 = _as_float(snapshot.get("ma_20"))
        ma_50 = _as_float(snapshot.get("ma_50"))
        ma_200 = _as_float(snapshot.get("ma_200"))
        return_20d = _as_float(snapshot.get("return_20d"))
        volatility_20d = _as_float(snapshot.get("volatility_20d"))
        above_ma50 = _above(last_close, ma_50)
        above_ma200 = _above(last_close, ma_200)
        trend_score = _trend_score(last_close, ma_20, ma_50, ma_200, return_20d)
        row_flags: list[str] = []
        if above_ma200 is False:
            row_flags.append("below_200d")
        if above_ma50 is False:
            row_flags.append("below_50d")
        if volatility_20d is not None and volatility_20d >= 0.55:
            row_flags.append("high_volatility")
        if return_20d is not None and return_20d <= -0.08:
            row_flags.append("sharp_20d_drawdown")
        rows.append(
            {
                "symbol": symbol,
                "last_close": last_close,
                "ma_20": ma_20,
                "ma_50": ma_50,
                "ma_200": ma_200,
                "above_ma50": above_ma50,
                "above_ma200": above_ma200,
                "return_20d": return_20d,
                "volatility_20d": volatility_20d,
                "trend_score": trend_score,
                "trend_label": _trend_label(trend_score, above_ma200),
                "risk_flags": row_flags,
            }
        )
        risk_flags.extend(f"{symbol}:{flag}" for flag in row_flags)
    return {
        "rows": rows,
        "regime": _market_regime(rows),
        "risk_flags": risk_flags,
        "correlation_matrix": build_correlation_proxy([row["symbol"] for row in rows]),
    }


def build_correlation_proxy(symbols: list[str]) -> dict[str, dict[str, float]]:
    matrix: dict[str, dict[str, float]] = {}
    for left in symbols:
        matrix[left] = {}
        for right in symbols:
            if left == right:
                value = 1.0
            elif {left, right} <= {"SPY", "QQQ"}:
                value = 0.92
            elif "QQQ" in {left, right} and {left, right} & {"AAPL", "MSFT", "NVDA"}:
                value = 0.86
            elif "SPY" in {left, right}:
                value = 0.78
            else:
                value = 0.68
            matrix[left][right] = value
    return matrix


def _trend_score(
    last_close: float | None,
    ma_20: float | None,
    ma_50: float | None,
    ma_200: float | None,
    return_20d: float | None,
) -> float:
    score = 0.0
    for moving_average, weight in [(ma_20, 0.25), (ma_50, 0.35), (ma_200, 0.4)]:
        if last_close is None or moving_average is None:
            continue
        score += weight if last_close >= moving_average else -weight
    if return_20d is not None:
        score += max(-0.2, min(0.2, return_20d * 2.0))
    return round(score, 4)


def _trend_label(score: float, above_ma200: bool | None) -> str:
    if above_ma200 is False and score < -0.2:
        return "downtrend"
    if score >= 0.45:
        return "uptrend"
    if score <= -0.45:
        return "risk_off"
    return "mixed"


def _market_regime(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "unknown"
    positive = sum(1 for row in rows if float(row.get("trend_score") or 0.0) > 0.25)
    negative = sum(1 for row in rows if float(row.get("trend_score") or 0.0) < -0.25)
    if positive and negative:
        return "mixed"
    if positive >= max(1, len(rows) * 0.6):
        return "risk_on"
    if negative >= max(1, len(rows) * 0.5):
        return "risk_off"
    return "mixed"


def _above(left: float | None, right: float | None) -> bool | None:
    if left is None or right is None:
        return None
    return left >= right


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
