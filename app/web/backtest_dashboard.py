from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import BacktestExperiment, BacktestStep
from app.db.session import session_scope
from app.jobs.backtest_job import BacktestJob

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
router = APIRouter()


def build_backtest_dashboard_state(*, session: Session) -> dict[str, Any]:
    experiments = list(
        session.scalars(
            select(BacktestExperiment).order_by(desc(BacktestExperiment.id)).limit(30)
        )
    )
    return {
        "summary": _summary(experiments),
        "experiments": [_compact_experiment(row) for row in experiments],
        "latest": _compact_experiment(experiments[0]) if experiments else None,
        "form_defaults": _form_defaults(),
    }


def build_backtest_detail_state(
    *,
    session: Session,
    experiment_id: int,
) -> dict[str, Any]:
    experiment = session.get(BacktestExperiment, experiment_id)
    if experiment is None:
        raise HTTPException(status_code=404, detail="Backtest experiment not found")
    steps = list(
        session.scalars(
            select(BacktestStep)
            .where(BacktestStep.experiment_id == experiment_id)
            .order_by(BacktestStep.as_of)
        )
    )
    return {
        "experiment": _compact_experiment(experiment, include_report=True),
        "steps": [_compact_step(row) for row in steps],
        "step_count": len(steps),
    }


@router.get("/backtests", response_class=HTMLResponse)
def backtests_home(
    request: Request,
    notice: str | None = None,
    error: str | None = None,
):
    with session_scope() as session:
        state = build_backtest_dashboard_state(session=session)
    return templates.TemplateResponse(
        request,
        "backtests.html",
        {"state": state, "notice": notice, "error": error},
    )


@router.get("/api/backtests")
def backtests_api():
    with session_scope() as session:
        state = build_backtest_dashboard_state(session=session)
    return JSONResponse(jsonable_encoder(state))


@router.get("/backtests/{experiment_id}", response_class=HTMLResponse)
def backtest_detail(request: Request, experiment_id: int):
    with session_scope() as session:
        state = build_backtest_detail_state(session=session, experiment_id=experiment_id)
    return templates.TemplateResponse(request, "backtest_detail.html", {"state": state})


@router.get("/api/backtests/{experiment_id}")
def backtest_detail_api(experiment_id: int):
    with session_scope() as session:
        state = build_backtest_detail_state(session=session, experiment_id=experiment_id)
    return JSONResponse(jsonable_encoder(state))


@router.get("/backtests/{experiment_id}.md", response_class=PlainTextResponse)
def backtest_report_markdown(experiment_id: int):
    with session_scope() as session:
        experiment = session.get(BacktestExperiment, experiment_id)
        if experiment is None:
            raise HTTPException(status_code=404, detail="Backtest experiment not found")
        return PlainTextResponse(experiment.report_markdown or "")


@router.post("/backtests/run")
async def run_backtest(request: Request):
    form = _parse_urlencoded_body(await request.body())
    try:
        params = _parse_backtest_form(form)
        result = BacktestJob().run(**params)
    except ValueError as exc:
        return RedirectResponse(
            url=f"/backtests?error={_notice(str(exc))}",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(
            url=f"/backtests?error={_notice(f'回测失败：{exc}')}",
            status_code=303,
        )
    return RedirectResponse(
        url=f"/backtests/{result['experiment_id']}?notice={_notice('回测已完成')}",
        status_code=303,
    )


@router.post("/backtests/run_demo")
def run_demo_backtest():
    job = BacktestJob()
    result = job.run(
        name=f"demo-{date.today().isoformat()}",
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 16),
        watchlist=["SPY", "QQQ"],
        initial_cash=100_000.0,
        seed_demo_data_enabled=True,
    )
    experiment_id = result["experiment_id"]
    return RedirectResponse(
        url=f"/backtests/{experiment_id}?notice={_notice('演示回测已完成')}",
        status_code=303,
    )


def _summary(experiments: list[BacktestExperiment]) -> dict[str, Any]:
    finished = [row for row in experiments if row.status == "finished"]
    latest = experiments[0] if experiments else None
    return {
        "experiment_count": len(experiments),
        "finished_count": len(finished),
        "latest_status": latest.status if latest else "-",
        "latest_return": (
            (latest.metrics_json or {}).get("total_return") if latest else None
        ),
    }


def _compact_experiment(
    row: BacktestExperiment,
    *,
    include_report: bool = False,
) -> dict[str, Any]:
    payload = {
        "id": row.id,
        "name": row.name,
        "status": row.status,
        "strategy_name": row.strategy_name,
        "start_date": row.start_date,
        "end_date": row.end_date,
        "initial_cash": row.initial_cash,
        "watchlist": row.watchlist_json or [],
        "metrics": row.metrics_json or {},
        "quality": row.quality_json or {},
        "error": row.error,
        "created_at": row.created_at,
        "ended_at": row.ended_at,
        "detail_url": f"/backtests/{row.id}",
        "markdown_url": f"/backtests/{row.id}.md",
    }
    if include_report:
        payload["report_markdown"] = row.report_markdown or ""
        payload["parameters"] = row.parameters_json or {}
        payload["data_policy"] = row.data_policy_json or {}
    return payload


def _compact_step(row: BacktestStep) -> dict[str, Any]:
    return {
        "id": row.id,
        "sim_cycle_id": row.sim_cycle_id,
        "as_of": row.as_of,
        "status": row.status,
        "equity": row.equity,
        "cash": row.cash,
        "step_return": row.step_return,
        "signals": row.signals_json or [],
        "orders": row.orders_json or [],
        "positions": row.positions_json or {},
        "structured_report": row.structured_report_json or {},
        "research_output": row.research_output_json or {},
        "research_input": row.research_input_json or {},
    }


def _form_defaults() -> dict[str, Any]:
    return {
        "name": f"backtest-{date.today().isoformat()}",
        "start_date": "2026-01-05",
        "end_date": "2026-01-16",
        "watchlist": "SPY,QQQ",
        "initial_cash": 100_000,
        "benchmark_symbol": "SPY",
        "news_lookback_days": 3,
        "commission_per_order": 1.0,
        "slippage_bps": 2.0,
        "min_order_notional": 100.0,
        "max_single_order_notional": 1_000_000.0,
        "max_symbol_weight": 0.9,
        "max_portfolio_gross_exposure": 1.0,
        "seed_demo_data": True,
    }


def _parse_urlencoded_body(body: bytes) -> dict[str, str]:
    parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True)
    return {key: values[-1] if values else "" for key, values in parsed.items()}


def _parse_backtest_form(form: dict[str, str]) -> dict[str, Any]:
    start_date = _parse_date(_form_value(form, "start_date"), "开始日期")
    end_date = _parse_date(_form_value(form, "end_date"), "结束日期")
    if start_date > end_date:
        raise ValueError("开始日期不能晚于结束日期")
    return {
        "name": _form_value(form, "name", _form_defaults()["name"]),
        "start_date": start_date,
        "end_date": end_date,
        "watchlist": _parse_watchlist(_form_value(form, "watchlist", "SPY,QQQ")),
        "initial_cash": _parse_positive_float(
            _form_value(form, "initial_cash", "100000"),
            "初始资金",
        ),
        "benchmark_symbol": _form_value(form, "benchmark_symbol", "SPY").upper(),
        "news_lookback_days": _parse_positive_int(
            _form_value(form, "news_lookback_days", "3"),
            "新闻窗口",
        ),
        "commission_per_order": _parse_non_negative_float(
            _form_value(form, "commission_per_order", "1"),
            "单笔佣金",
        ),
        "slippage_bps": _parse_non_negative_float(
            _form_value(form, "slippage_bps", "2"),
            "滑点",
        ),
        "min_order_notional": _parse_positive_float(
            _form_value(form, "min_order_notional", "100"),
            "最小订单金额",
        ),
        "max_single_order_notional": _parse_positive_float(
            _form_value(form, "max_single_order_notional", "1000000"),
            "最大单笔金额",
        ),
        "max_symbol_weight": _parse_weight(
            _form_value(form, "max_symbol_weight", "0.9"),
            "单标的上限",
        ),
        "max_portfolio_gross_exposure": _parse_weight(
            _form_value(form, "max_portfolio_gross_exposure", "1.0"),
            "总敞口上限",
        ),
        "seed_demo_data_enabled": bool(form.get("seed_demo_data")),
    }


def _form_value(form: dict[str, str], key: str, default: str = "") -> str:
    value = form.get(key, default)
    return str(value).strip()


def _parse_date(value: str, label: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{label}格式需要是 YYYY-MM-DD") from exc


def _parse_watchlist(value: str) -> list[str]:
    symbols = [item.strip().upper() for item in value.split(",") if item.strip()]
    if not symbols:
        raise ValueError("标的列表不能为空")
    return symbols


def _parse_positive_int(value: str, label: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{label}必须是整数") from exc
    if parsed <= 0:
        raise ValueError(f"{label}必须大于 0")
    return parsed


def _parse_positive_float(value: str, label: str) -> float:
    parsed = _parse_float(value, label)
    if parsed <= 0:
        raise ValueError(f"{label}必须大于 0")
    return parsed


def _parse_non_negative_float(value: str, label: str) -> float:
    parsed = _parse_float(value, label)
    if parsed < 0:
        raise ValueError(f"{label}不能小于 0")
    return parsed


def _parse_weight(value: str, label: str) -> float:
    parsed = _parse_positive_float(value, label)
    if parsed > 1:
        raise ValueError(f"{label}不能大于 1")
    return parsed


def _parse_float(value: str, label: str) -> float:
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(f"{label}必须是数字") from exc


def _notice(value: str) -> str:
    return quote(value, safe="")
