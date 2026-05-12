from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import (
    AccountSnapshot,
    BacktestExperiment,
    DailyReport,
    MarketBar,
    OrderRecord,
    PositionSnapshot,
    Signal,
    StrategyRun,
)


def build_investment_committee_loop(
    *,
    session: Session,
    selected_report: DailyReport | None,
    latest_run: StrategyRun | None,
    report_context: dict[str, Any],
) -> dict[str, Any]:
    """Build the research-to-feedback control loop without depending on web state."""
    cycle_id = _cycle_id(selected_report, latest_run, report_context)
    signals = _cycle_rows(session, Signal, cycle_id, limit=20)
    orders = _cycle_rows(session, OrderRecord, cycle_id, limit=20)
    latest_signal = signals[0] if signals else None
    committee = (report_context.get("structured_report") or {}).get("investment_committee") or {}
    decision = _decision_card(committee, latest_signal)
    position_plan = _position_plan(decision, latest_signal, orders)
    backtest = _latest_backtest(session)
    live_performance = _live_performance(session, latest_signal)
    evidence_gate = _evidence_gate(report_context, committee)
    risk_gate = _risk_gate(report_context, committee)
    feedback = _feedback(
        evidence_gate=evidence_gate,
        risk_gate=risk_gate,
        decision=decision,
        backtest=backtest,
        live_performance=live_performance,
        orders=orders,
    )
    stages = [
        _stage(
            "research",
            "研究",
            bool(cycle_id and selected_report),
            "已绑定研究批次和日报" if cycle_id and selected_report else "等待完整研究日报",
            artifact=cycle_id or "-",
        ),
        _stage(
            "conclusion",
            "结论",
            bool(committee.get("rating")),
            _join_nonempty([committee.get("rating"), committee.get("action")])
            or "等待投委会结论卡",
            artifact=committee.get("symbol") or decision["symbol"],
        ),
        _stage(
            "position",
            "仓位",
            latest_signal is not None,
            position_plan["summary"],
            artifact=position_plan["target_weight_label"],
        ),
        _stage(
            "backtest",
            "回测",
            backtest["status"] == "pass",
            backtest["summary"],
            artifact=backtest["name"],
        ),
        _stage(
            "live_performance",
            "真实表现",
            live_performance["status"] == "pass",
            live_performance["summary"],
            artifact=live_performance["return_label"],
        ),
        _stage(
            "feedback",
            "反馈改进",
            feedback["status"] == "pass",
            feedback["summary"],
            artifact=str(len(feedback["improvements"])),
        ),
    ]
    return {
        "schema_version": "2026-05-10",
        "cycle_id": cycle_id,
        "decision": decision,
        "position_plan": position_plan,
        "evidence_gate": evidence_gate,
        "risk_gate": risk_gate,
        "backtest": backtest,
        "live_performance": live_performance,
        "feedback": feedback,
        "stages": stages,
        "score": _loop_score(stages),
    }


def _cycle_id(
    selected_report: DailyReport | None,
    latest_run: StrategyRun | None,
    report_context: dict[str, Any],
) -> str | None:
    return (
        (selected_report.cycle_id if selected_report else None)
        or report_context.get("latest_cycle_id")
        or (latest_run.cycle_id if latest_run else None)
    )


def _cycle_rows(session: Session, model, cycle_id: str | None, *, limit: int) -> list[Any]:
    if not cycle_id:
        return []
    return list(
        session.scalars(
            select(model)
            .where(model.cycle_id == cycle_id)
            .order_by(desc(model.id))
            .limit(limit)
        )
    )


def _decision_card(committee: dict[str, Any], latest_signal: Signal | None) -> dict[str, Any]:
    symbol = (
        committee.get("symbol")
        or (latest_signal.symbol if latest_signal else None)
        or "PORTFOLIO"
    )
    target_weight = _as_float(
        latest_signal.target_weight if latest_signal else None,
        default=_target_from_action(committee.get("action")),
    )
    confidence = _as_float(
        committee.get("confidence"),
        default=_as_float(latest_signal.confidence if latest_signal else None, default=0.0),
    )
    rating = str(committee.get("rating") or "Pending")
    return {
        "symbol": symbol,
        "rating": rating,
        "action": committee.get("action") or "等待研究结论，不主动调整仓位。",
        "confidence": round(confidence or 0.0, 2),
        "target_weight": target_weight,
        "target_weight_label": _pct(target_weight),
        "thesis": committee.get("thesis") or "等待结构化研究主线。",
        "policy": committee.get("policy") or {},
    }


def _position_plan(
    decision: dict[str, Any],
    latest_signal: Signal | None,
    orders: list[OrderRecord],
) -> dict[str, Any]:
    target_weight = decision.get("target_weight")
    latest_order = orders[0] if orders else None
    if latest_signal is None:
        summary = "暂无策略信号，仓位层维持观察。"
        status = "pending"
    elif latest_order is None:
        summary = (
            f"{decision['symbol']} 目标仓位 {decision['target_weight_label']}，"
            "尚未生成订单记录。"
        )
        status = "warn"
    else:
        summary = (
            f"{decision['symbol']} 目标仓位 {decision['target_weight_label']}，"
            f"最近订单 {latest_order.side} / {latest_order.status}。"
        )
        status = (
            "pass"
            if latest_order.status in {"filled", "accepted", "submitted", "new"}
            else "warn"
        )
    return {
        "status": status,
        "symbol": decision["symbol"],
        "target_weight": target_weight,
        "target_weight_label": decision["target_weight_label"],
        "latest_signal": _signal_payload(latest_signal),
        "latest_order_status": latest_order.status if latest_order else None,
        "summary": summary,
    }


def _latest_backtest(session: Session) -> dict[str, Any]:
    experiment = session.scalar(
        select(BacktestExperiment).order_by(desc(BacktestExperiment.id)).limit(1)
    )
    if experiment is None:
        return {
            "status": "missing",
            "name": "-",
            "summary": "尚未运行参数化回测，无法用历史实验约束当前结论。",
            "metrics": {},
            "detail_url": "/backtests",
        }
    metrics = experiment.metrics_json or {}
    quality = experiment.quality_json or {}
    passed = experiment.status == "finished" and quality.get("status") != "fail"
    total_return = _as_float(metrics.get("total_return"), default=0.0) or 0.0
    max_drawdown = _as_float(metrics.get("max_drawdown"), default=0.0) or 0.0
    summary = (
        f"{experiment.name}: 收益 {_pct(total_return)}，"
        f"最大回撤 {_pct(max_drawdown)}，质量 {quality.get('status') or experiment.status}。"
    )
    return {
        "status": "pass" if passed else "warn",
        "name": experiment.name,
        "experiment_id": experiment.id,
        "summary": summary,
        "metrics": metrics,
        "quality": quality,
        "detail_url": f"/backtests/{experiment.id}",
    }


def _live_performance(session: Session, latest_signal: Signal | None) -> dict[str, Any]:
    latest_account = session.scalar(
        select(AccountSnapshot)
        .order_by(desc(AccountSnapshot.ts), desc(AccountSnapshot.id))
        .limit(1)
    )
    previous_account = None
    if latest_account is not None:
        previous_account = session.scalar(
            select(AccountSnapshot)
            .where(AccountSnapshot.id != latest_account.id)
            .order_by(desc(AccountSnapshot.ts), desc(AccountSnapshot.id))
            .limit(1)
        )
    account_return = None
    if latest_account and previous_account and previous_account.equity:
        account_return = (latest_account.equity - previous_account.equity) / previous_account.equity

    signal_return = _signal_forward_return(session, latest_signal)
    latest_position = None
    if latest_signal is not None:
        latest_position = session.scalar(
            select(PositionSnapshot)
            .where(PositionSnapshot.symbol == latest_signal.symbol)
            .order_by(desc(PositionSnapshot.ts), desc(PositionSnapshot.id))
            .limit(1)
        )
    return_label = _pct(signal_return if signal_return is not None else account_return)
    if signal_return is not None:
        summary = f"{latest_signal.symbol} 信号后价格表现 {return_label}。"
        status = "pass"
    elif account_return is not None:
        summary = f"账户权益较上一快照变化 {return_label}。"
        status = "pass"
    elif latest_position is not None:
        summary = f"{latest_position.symbol} 未实现盈亏 ${latest_position.unrealized_pl:.2f}。"
        status = "warn"
    else:
        summary = "缺少足够账户、持仓或行情快照，真实表现等待回填。"
        status = "missing"
    return {
        "status": status,
        "summary": summary,
        "return": signal_return if signal_return is not None else account_return,
        "return_label": return_label,
        "account_equity": latest_account.equity if latest_account else None,
        "position_unrealized_pl": latest_position.unrealized_pl if latest_position else None,
    }


def _signal_forward_return(session: Session, latest_signal: Signal | None) -> float | None:
    if latest_signal is None:
        return None
    entry = session.scalar(
        select(MarketBar)
        .where(MarketBar.symbol == latest_signal.symbol, MarketBar.ts <= latest_signal.ts)
        .order_by(desc(MarketBar.ts), desc(MarketBar.id))
        .limit(1)
    )
    latest = session.scalar(
        select(MarketBar)
        .where(MarketBar.symbol == latest_signal.symbol, MarketBar.ts > latest_signal.ts)
        .order_by(desc(MarketBar.ts), desc(MarketBar.id))
        .limit(1)
    )
    if entry is None or latest is None or not entry.close:
        return None
    return (latest.close - entry.close) / entry.close


def _evidence_gate(report_context: dict[str, Any], committee: dict[str, Any]) -> dict[str, Any]:
    validation = report_context.get("pre_report_validation") or {}
    evidence_ids = [str(item) for item in committee.get("evidence_ids") or [] if item]
    documents = report_context.get("documents") or []
    ok = bool(evidence_ids) and validation.get("status") in {None, "pass", "warn"}
    if ok:
        summary = f"主证据 {len(evidence_ids)} 条，正文证据 {len(documents)} 条。"
    else:
        summary = "证据质量需复核：缺少结构化证据编号或上下文校验不干净。"
    return {
        "status": "pass" if ok else "warn",
        "evidence_ids": evidence_ids,
        "document_count": len(documents),
        "validation_status": validation.get("status"),
        "summary": summary,
    }


def _risk_gate(report_context: dict[str, Any], committee: dict[str, Any]) -> dict[str, Any]:
    risk_flags = [str(item) for item in committee.get("risk_flags") or [] if item]
    validation = report_context.get("report_validation") or {}
    hard_fail = validation.get("status") == "fail"
    status = "fail" if hard_fail else "warn" if risk_flags else "pass"
    summary = (
        f"风险标志：{'、'.join(risk_flags[:4])}"
        if risk_flags
        else "未发现投委会级别风险标志。"
    )
    return {
        "status": status,
        "risk_flags": risk_flags,
        "report_validation_status": validation.get("status"),
        "summary": summary,
    }


def _feedback(
    *,
    evidence_gate: dict[str, Any],
    risk_gate: dict[str, Any],
    decision: dict[str, Any],
    backtest: dict[str, Any],
    live_performance: dict[str, Any],
    orders: list[OrderRecord],
) -> dict[str, Any]:
    improvements: list[str] = []
    if evidence_gate["status"] != "pass":
        improvements.append("先补一手证据和结构化证据编号，再允许结论升级为加仓。")
    if risk_gate["status"] != "pass":
        improvements.append("把风险标志转成明确失效条件，并在下一轮报告中复核。")
    if backtest["status"] != "pass":
        improvements.append("运行参数化回测，并比较收益、回撤、Sharpe 和质量门。")
    elif (_as_float((backtest.get("metrics") or {}).get("total_return"), default=0.0) or 0.0) < 0:
        improvements.append("回测收益为负，先做参数扫描或降低目标仓位。")
    if live_performance["status"] != "pass":
        improvements.append("补齐账户、持仓或后续行情快照，才能评价真实表现。")
    if any(order.status in {"rejected", "canceled"} for order in orders):
        improvements.append("最近订单存在拒绝或取消，优先复盘执行约束和订单尺寸。")
    if decision["rating"] in {"Buy", "Overweight"} and evidence_gate["status"] != "pass":
        improvements.append("评级偏积极但证据质量不足，自动降级为观察或 Hold。")
    if not improvements:
        improvements.append("闭环可运行；下一轮重点比较真实表现与回测假设偏差。")
    status = (
        "pass"
        if len(improvements) == 1 and improvements[0].startswith("闭环可运行")
        else "warn"
    )
    return {
        "status": status,
        "summary": improvements[0],
        "improvements": improvements[:6],
    }


def _stage(
    key: str,
    label: str,
    ok: bool,
    summary: str,
    *,
    artifact: str | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": "pass" if ok else "warn",
        "summary": summary,
        "artifact": artifact or "-",
    }


def _loop_score(stages: list[dict[str, Any]]) -> int:
    if not stages:
        return 0
    return round(100 * sum(1 for stage in stages if stage["status"] == "pass") / len(stages))


def _signal_payload(signal: Signal | None) -> dict[str, Any] | None:
    if signal is None:
        return None
    return {
        "cycle_id": signal.cycle_id,
        "symbol": signal.symbol,
        "signal": signal.signal,
        "target_weight": signal.target_weight,
        "confidence": signal.confidence,
        "ts": signal.ts,
    }


def _target_from_action(action: Any) -> float | None:
    text = str(action or "")
    if "80%" in text:
        return 0.8
    if "40%" in text:
        return 0.4
    if "20%" in text:
        return 0.2
    return None


def _as_float(value: Any, *, default: float | None = None) -> float | None:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _pct(value: Any) -> str:
    parsed = _as_float(value)
    return "-" if parsed is None else f"{parsed * 100:.2f}%"


def _join_nonempty(parts: list[Any]) -> str:
    return " · ".join(str(part) for part in parts if part not in {None, ""})
