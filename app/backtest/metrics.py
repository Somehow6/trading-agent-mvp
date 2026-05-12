from __future__ import annotations

from math import sqrt
from statistics import fmean, pstdev
from typing import Any

from app.backtest.schemas import BacktestStepResult


def compute_backtest_metrics(
    *,
    steps: list[BacktestStepResult],
    initial_cash: float,
) -> dict[str, Any]:
    if not steps:
        return {
            "status": "empty",
            "step_count": 0,
            "initial_cash": initial_cash,
            "final_equity": initial_cash,
            "total_return": 0.0,
        }
    equity_curve = [float(step.equity) for step in steps]
    returns = _returns(equity_curve, initial_cash)
    trade_count = sum(
        1
        for step in steps
        for order in step.orders
        if order.get("status") == "filled"
    )
    rejected_count = sum(
        1
        for step in steps
        for order in step.orders
        if order.get("status") == "rejected"
    )
    final_equity = equity_curve[-1]
    return {
        "status": "ok",
        "step_count": len(steps),
        "initial_cash": round(initial_cash, 2),
        "final_equity": round(final_equity, 2),
        "total_return": round((final_equity - initial_cash) / initial_cash, 6),
        "annualized_return": _annualized_return(returns),
        "annualized_volatility": _annualized_volatility(returns),
        "sharpe": _sharpe(returns),
        "max_drawdown": _max_drawdown([initial_cash, *equity_curve]),
        "win_rate": _win_rate(returns),
        "trade_count": trade_count,
        "rejected_order_count": rejected_count,
        "avg_step_return": round(fmean(returns), 6) if returns else 0.0,
        "exposure_rate": _exposure_rate(steps),
    }


def _returns(equity_curve: list[float], initial_cash: float) -> list[float]:
    previous = initial_cash
    rows: list[float] = []
    for equity in equity_curve:
        rows.append((equity - previous) / previous if previous else 0.0)
        previous = equity
    return rows


def _annualized_return(returns: list[float]) -> float | None:
    if not returns:
        return None
    compounded = 1.0
    for value in returns:
        compounded *= 1.0 + value
    periods = len(returns)
    if periods <= 0:
        return None
    return round(compounded ** (252 / periods) - 1.0, 6)


def _annualized_volatility(returns: list[float]) -> float | None:
    if len(returns) < 2:
        return None
    return round(pstdev(returns) * sqrt(252), 6)


def _sharpe(returns: list[float]) -> float | None:
    volatility = _annualized_volatility(returns)
    if not volatility:
        return None
    mean_return = fmean(returns) * 252
    return round(mean_return / volatility, 6)


def _max_drawdown(equity_curve: list[float]) -> float:
    peak = equity_curve[0]
    max_drawdown = 0.0
    for equity in equity_curve:
        peak = max(peak, equity)
        if peak:
            max_drawdown = min(max_drawdown, (equity - peak) / peak)
    return round(max_drawdown, 6)


def _win_rate(returns: list[float]) -> float | None:
    non_zero = [value for value in returns if value != 0.0]
    if not non_zero:
        return None
    wins = [value for value in non_zero if value > 0]
    return round(len(wins) / len(non_zero), 6)


def _exposure_rate(steps: list[BacktestStepResult]) -> float:
    if not steps:
        return 0.0
    exposed = [
        step
        for step in steps
        if float(step.positions.get("gross_exposure") or 0.0) > 0.0
    ]
    return round(len(exposed) / len(steps), 6)
