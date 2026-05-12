from __future__ import annotations

from typing import Any

from app.backtest.schemas import BacktestConfig, BacktestStepResult


def generate_backtest_report(
    *,
    config: BacktestConfig,
    metrics: dict[str, Any],
    steps: list[BacktestStepResult],
) -> str:
    sample_steps = steps[:2] + steps[-2:] if len(steps) > 4 else steps
    sample_lines = "\n".join(_step_line(step) for step in sample_steps)
    return f"""# 回测实验报告

## 1. 实验定义
- 名称：{config.name}
- 区间：{config.start_date} 至 {config.end_date}
- Watchlist：{", ".join(config.watchlist)}
- 初始资金：${config.initial_cash:,.2f}
- 策略：{config.strategy_name}

## 2. Point-in-Time 数据隔离
- 行情规则：每个模拟周期只读取 `ts <= as_of` 的历史 bar。
- 新闻规则：只读取 `published_at <= as_of` 且位于 lookback 窗口内的新闻。
- 执行规则：订单只通过 SimulatedBroker 撮合，不触碰 Alpaca 或真实订单表。
- 结果隔离：回测产物写入 backtest 专属表，不写入真实 daily_reports / orders。

## 3. 核心指标
| 指标 | 数值 |
|---|---:|
| 周期数 | {metrics.get("step_count", 0)} |
| 期末权益 | ${float(metrics.get("final_equity") or 0):,.2f} |
| 总收益 | {_pct(metrics.get("total_return"))} |
| 年化收益 | {_pct(metrics.get("annualized_return"))} |
| 年化波动 | {_pct(metrics.get("annualized_volatility"))} |
| 最大回撤 | {_pct(metrics.get("max_drawdown"))} |
| Sharpe | {metrics.get("sharpe")} |
| 胜率 | {_pct(metrics.get("win_rate"))} |
| 成交数 | {metrics.get("trade_count", 0)} |
| 拒单数 | {metrics.get("rejected_order_count", 0)} |

## 4. 决策样本
{sample_lines or "- 无模拟决策。"}

## 5. 结果解读
- 这份报告验证的是研究-信号-风控-模拟执行链路在历史时间线中的行为，不是收益承诺。
- 若数据源缺少真实 point-in-time 基本面或完整新闻正文，应把结果视为流程验证和策略诊断。
- 若后续接入 LLM 历史研究，需要继续保证检索层不能访问 `as_of` 之后的信息。

## 6. 成本与执行假设
- 单笔佣金：${config.commission_per_order:.2f}
- 滑点：{config.slippage_bps:.2f} bps
- 最大单笔名义金额：${config.max_single_order_notional:,.2f}
- 最大标的权重：{config.max_symbol_weight:.2f}
""".strip()


def validate_backtest_report(
    *,
    report_markdown: str,
    metrics: dict[str, Any],
    steps: list[BacktestStepResult],
) -> dict[str, Any]:
    checks = [
        _check("point_in_time_disclosure", "Point-in-Time" in report_markdown),
        _check("execution_isolation", "SimulatedBroker" in report_markdown),
        _check("metrics_table", "最大回撤" in report_markdown and "Sharpe" in report_markdown),
        _check("cost_model", "滑点" in report_markdown and "佣金" in report_markdown),
        _check("decision_samples", "## 4. 决策样本" in report_markdown),
        _check("has_steps", bool(steps)),
        _check("has_equity", metrics.get("final_equity") is not None),
        _check(
            "research_replay_validation",
            all(
                (step.research_output.get("validation") or {}).get("status") != "fail"
                for step in steps
            ),
        ),
    ]
    failed = [check["name"] for check in checks if check["status"] == "fail"]
    return {
        "status": "pass" if not failed else "fail",
        "checks": checks,
        "failed_checks": failed,
        "expectation": "institutional_backtest_report_baseline",
    }


def _step_line(step: BacktestStepResult) -> str:
    main_signal = step.signals[0] if step.signals else {}
    order_statuses = ", ".join(
        f"{order.get('symbol')} {order.get('side')} {order.get('status')}"
        for order in step.orders
    )
    return (
        f"- {step.as_of}: equity ${step.equity:,.2f}, "
        f"signal {main_signal.get('signal', '-')}, "
        f"target {main_signal.get('target_weight', '-')}, "
        f"orders {order_statuses or 'none'}."
    )


def _pct(value: Any) -> str:
    if value is None:
        return "-"
    return f"{float(value) * 100:.2f}%"


def _check(name: str, ok: bool) -> dict[str, str]:
    return {"name": name, "status": "pass" if ok else "fail"}
