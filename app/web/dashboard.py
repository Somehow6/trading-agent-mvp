from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy import desc, func, select
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session

from app.agents.checkpointing import (
    get_research_checkpoint_summary,
    make_research_thread_id,
)
from app.committee.closed_loop import build_investment_committee_loop
from app.config.settings import Settings, get_settings
from app.db.models import (
    AccountSnapshot,
    BacktestExperiment,
    BacktestRun,
    CatalystEvent,
    CostUsage,
    CoverageWorkspace,
    DailyReport,
    FundamentalSnapshot,
    JobRun,
    LLMEvent,
    NewsDocument,
    NewsItem,
    OrderProposal,
    OrderRecord,
    OrderStatusEvent,
    PositionSnapshot,
    ResearchTraceEntry,
    RiskDecision,
    Signal,
    StrategyRun,
    ThesisLog,
)
from app.db.repositories import SystemControlRepository
from app.db.session import session_scope
from app.execution.alpaca_broker import AlpacaBroker
from app.execution.trading_guard import TradingGuard
from app.jobs.progress import clamp_percent, progress_from_result
from app.web.backtest_dashboard import router as backtest_router
from app.web.job_actions import (
    RERUNNABLE_JOB_STATUSES,
    create_dashboard_job_run,
    create_dashboard_rerun_job,
    dashboard_action_label,
    execute_dashboard_job,
    refresh_job_run_health,
    set_auto_trading_control,
)

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Trading Agent Dashboard")
app.include_router(backtest_router)
app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static",
)
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


STATUS_LABELS = {
    "ok": "正常",
    "queued": "排队中",
    "success": "成功",
    "finished": "已完成",
    "started": "运行中",
    "running": "运行中",
    "pending": "等待中",
    "submitted": "已提交",
    "accepted": "已受理",
    "approved": "已通过",
    "rejected": "已拒绝",
    "failed": "失败",
    "error": "错误",
    "retrying": "等待重试",
    "timed_out": "已超时",
    "skipped": "已跳过",
    "filled": "已成交",
    "canceled": "已取消",
    "new": "新订单",
    "open": "开启",
    "paused": "已暂停",
    "blocked": "已阻断",
    "fetched": "已抓取",
    "partial": "部分正文",
    "missing_key": "缺少 Key",
    "disabled": "未启用",
    "mock": "Mock",
    "mock_fallback": "Mock 回退",
    "historical_backfill": "历史回填",
    "current_cycle": "本批次",
    "pass": "通过",
    "warn": "警告",
    "critical": "关键",
    "warning": "提示",
    "active": "跟踪中",
}


AGENT_LABELS = {
    "collect_context": "上下文整理",
    "supervisor_plan": "主管规划",
    "market_regime_agent": "市场结构 Agent",
    "news_event_agent": "新闻事件 Agent",
    "risk_agent": "风险 Agent",
    "event_materiality_agent": "事件重要性 Agent",
    "research_dossier_agent": "深挖档案 Agent",
    "supervisor_synthesis": "主管汇总",
    "report_agent": "日报 Agent",
}


DASHBOARD_NAV_ITEMS = [
    {"href": "#overview", "label": "概览", "meta": "总览"},
    {"href": "#committee", "label": "投资委员会", "meta": "闭环"},
    {"href": "#brief", "label": "核心结论", "meta": "信号"},
    {"href": "#source-audit", "label": "数据质量", "meta": "审计"},
    {"href": "#evidence", "label": "证据", "meta": "证据"},
    {"href": "#signals", "label": "研究链路", "meta": "链路"},
    {"href": "#workbench", "label": "研究工作台", "meta": "记忆"},
    {"href": "#runs", "label": "后台任务", "meta": "任务"},
    {"href": "#execution", "label": "执行层", "meta": "纸面"},
]

DETAIL_TABLE_FIELDS = {
    "events": [
        "id",
        "symbol",
        "event_type",
        "direction",
        "confidence",
        "risk_flags",
        "summary",
        "sources",
        "created_at",
    ],
    "news": [
        "id",
        "symbol",
        "title",
        "source",
        "url",
        "published_at",
        "text",
        "created_at",
    ],
}


def status_label(value: Any) -> str:
    if value is None:
        return "无"
    return STATUS_LABELS.get(str(value), str(value))


def agent_label(value: Any) -> str:
    if value is None:
        return "未知 Agent"
    return AGENT_LABELS.get(str(value), str(value))


def action_label(value: Any) -> str:
    if value is None:
        return "未知任务"
    return dashboard_action_label(str(value))


def bool_label(value: Any) -> str:
    if value is True:
        return "已开盘"
    if value is False:
        return "未开盘"
    return "未知"


def evidence_quality_label(value: Any) -> str:
    status = str(get_field(value, "status", "") or "")
    return {
        "pass": "可用",
        "ok": "可用",
        "warn": "需复核",
        "warning": "需复核",
        "fail": "不足",
        "failed": "不足",
        "missing": "待补充",
        "pending": "待补充",
    }.get(status, status_label(status) if status else "未知")


def risk_review_label(value: Any) -> str:
    status = str(get_field(value, "status", "") or "")
    return {
        "pass": "无重大风险标志",
        "ok": "无重大风险标志",
        "warn": "有风险提示",
        "warning": "有风险提示",
        "fail": "未通过",
        "failed": "未通过",
        "blocked": "已阻断",
        "pending": "待评估",
    }.get(status, status_label(status) if status else "未知")


def json_pretty(value: Any) -> str:
    return json.dumps(value or {}, ensure_ascii=False, indent=2, default=str)


def render_markdown(value: Any) -> Markup:
    text = str(value or "").strip()
    if not text:
        return Markup("")

    def inline(markdown_text: str) -> str:
        safe = escape(markdown_text, quote=True)
        safe = re.sub(
            r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]+)\)",
            r'<a href="\2" target="_blank" rel="noreferrer">\1</a>',
            safe,
        )
        safe = re.sub(r"`([^`]+)`", r"<code>\1</code>", safe)
        safe = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", safe)
        safe = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", safe)
        return safe

    def split_table_cells(line: str) -> list[str]:
        table_line = line.strip()
        if table_line.startswith("|"):
            table_line = table_line[1:]
        if table_line.endswith("|"):
            table_line = table_line[:-1]
        return [cell.strip() for cell in table_line.split("|")]

    def is_table_separator(line: str) -> bool:
        stripped = line.strip()
        if "|" not in stripped:
            return False
        cells = split_table_cells(stripped)
        return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)

    def is_table_row(line: str) -> bool:
        stripped = line.strip()
        return stripped.startswith("|") and stripped.endswith("|") and "|" in stripped[1:-1]

    def render_table(header_line: str, row_lines: list[str]) -> str:
        headers = split_table_cells(header_line)
        body_rows = [split_table_cells(line) for line in row_lines]
        column_count = max(len(headers), *(len(row) for row in body_rows), 1)
        headers = headers + [""] * (column_count - len(headers))
        rendered = ['<div class="markdown-table-wrap"><table class="markdown-table">']
        rendered.append("<thead><tr>")
        rendered.extend(f"<th>{inline(header)}</th>" for header in headers)
        rendered.append("</tr></thead>")
        rendered.append("<tbody>")
        for row in body_rows:
            row = row + [""] * (column_count - len(row))
            rendered.append("<tr>")
            rendered.extend(f"<td>{inline(cell)}</td>" for cell in row[:column_count])
            rendered.append("</tr>")
        rendered.append("</tbody></table></div>")
        return "".join(rendered)

    html_parts: list[str] = []
    list_mode: str | None = None

    def close_list() -> None:
        nonlocal list_mode
        if list_mode:
            html_parts.append(f"</{list_mode}>")
            list_mode = None

    lines = text.splitlines()
    index = 0
    while index < len(lines):
        raw_line = lines[index]
        line = raw_line.strip()
        if not line:
            close_list()
            index += 1
            continue

        if is_table_row(line) and index + 1 < len(lines) and is_table_separator(lines[index + 1]):
            close_list()
            table_rows: list[str] = []
            index += 2
            while index < len(lines) and is_table_row(lines[index]):
                table_rows.append(lines[index])
                index += 1
            html_parts.append(render_table(line, table_rows))
            continue

        heading_match = re.match(r"^(#{1,4})\s+(.+)$", line)
        if heading_match:
            close_list()
            level = min(len(heading_match.group(1)) + 1, 5)
            html_parts.append(f"<h{level}>{inline(heading_match.group(2))}</h{level}>")
            index += 1
            continue

        if re.fullmatch(r"-{3,}", line):
            close_list()
            html_parts.append("<hr>")
            index += 1
            continue

        quote_match = re.match(r"^>\s+(.+)$", line)
        if quote_match:
            close_list()
            html_parts.append(f"<blockquote>{inline(quote_match.group(1))}</blockquote>")
            index += 1
            continue

        bullet_match = re.match(r"^[-*]\s+(.+)$", line)
        if bullet_match:
            if list_mode != "ul":
                close_list()
                list_mode = "ul"
                html_parts.append("<ul>")
            html_parts.append(f"<li>{inline(bullet_match.group(1))}</li>")
            index += 1
            continue

        ordered_match = re.match(r"^\d+[.)]\s+(.+)$", line)
        if ordered_match:
            if list_mode != "ol":
                close_list()
                list_mode = "ol"
                html_parts.append("<ol>")
            html_parts.append(f"<li>{inline(ordered_match.group(1))}</li>")
            index += 1
            continue

        close_list()
        html_parts.append(f"<p>{inline(line)}</p>")
        index += 1

    close_list()
    return Markup("\n".join(html_parts))


def notice_url(message: str) -> str:
    return quote(message, safe="")


templates.env.globals["status_label"] = status_label
templates.env.globals["agent_label"] = agent_label
templates.env.globals["action_label"] = action_label
templates.env.globals["bool_label"] = bool_label
templates.env.globals["evidence_quality_label"] = evidence_quality_label
templates.env.globals["risk_review_label"] = risk_review_label
templates.env.globals["json_pretty"] = json_pretty
templates.env.globals["render_markdown"] = render_markdown


def mask_database_url(database_url: str) -> str:
    try:
        url = make_url(database_url)
        if url.password:
            url = url.set(password="***")
        return str(url)
    except Exception:
        return database_url


def encode_value(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def row_dict(row: Any | None, fields: Sequence[str]) -> dict[str, Any] | None:
    if row is None:
        return None
    return {field: encode_value(getattr(row, field)) for field in fields}


def list_recent_rows(session: Session, model, fields: Sequence[str], limit: int = 12) -> list[dict]:
    rows = session.scalars(select(model).order_by(desc(model.id)).limit(limit)).all()
    return [row_dict(row, fields) for row in rows if row is not None]


def serialize_report(row: DailyReport | None, selected_report_id: int | None = None) -> dict | None:
    report = row_dict(
        row,
        ["id", "cycle_id", "report_date", "report_type", "title", "content", "created_at"],
    )
    if report is None:
        return None
    report["display_title"] = display_report_title(report)
    report["url"] = f"/?report_id={report['id']}#research-report"
    report["markdown_url"] = f"/reports/{report['id']}.md"
    report["html_url"] = f"/reports/{report['id']}.html"
    report["cycle_url"] = f"/cycles/{report['cycle_id']}" if report.get("cycle_id") else None
    report["selected"] = int(report["id"]) == selected_report_id
    return report


def display_report_title(report: dict[str, Any]) -> str:
    title = str(report.get("title") or "").strip()
    report_date = report.get("report_date") or ""
    if title.startswith("Trading Agent Daily Report"):
        return f"投资研究日报 - {report_date}"
    return title or f"投资研究日报 - {report_date}"


def list_recent_reports(
    session: Session,
    *,
    selected_report_id: int | None,
    limit: int = 12,
) -> list[dict]:
    rows = session.scalars(select(DailyReport).order_by(desc(DailyReport.id)).limit(limit)).all()
    return [
        report
        for report in (serialize_report(row, selected_report_id=selected_report_id) for row in rows)
        if report is not None
    ]


def fallback_progress_percent(status: Any) -> int:
    if status in {"finished", "skipped"}:
        return 100
    if status in {"running", "started"}:
        return 2
    return 0


def serialize_progress_step(raw_step: Any) -> dict[str, Any] | None:
    if not isinstance(raw_step, dict):
        return None
    label = str(raw_step.get("label") or raw_step.get("id") or "步骤")
    return {
        "id": str(raw_step.get("id") or label),
        "label": label,
        "status": str(raw_step.get("status") or "pending"),
        "percent": clamp_percent(raw_step.get("percent")),
        "message": raw_step.get("message"),
        "updated_at": raw_step.get("updated_at"),
    }


def serialize_job_progress(job: JobRun, row: dict[str, Any]) -> dict[str, Any]:
    raw_progress = progress_from_result(job.result_json)
    percent = clamp_percent(
        raw_progress.get("percent")
        if raw_progress
        else fallback_progress_percent(row.get("status"))
    )
    raw_steps = raw_progress.get("steps") if isinstance(raw_progress.get("steps"), list) else []
    steps = [
        step
        for step in (serialize_progress_step(raw_step) for raw_step in raw_steps)
        if step is not None
    ]
    if not steps:
        status = str(row.get("status") or "queued")
        steps = [
            {
                "id": status,
                "label": row.get("status_label") or status_label(status),
                "status": status,
                "percent": percent,
                "message": row.get("error"),
                "updated_at": row.get("heartbeat_at") or row.get("created_at"),
            }
        ]
    current_step_label = str(
        raw_progress.get("current_step_label")
        or row.get("status_label")
        or row.get("job_type_label")
        or "任务进度"
    )
    return {
        "status": str(raw_progress.get("status") or row.get("status") or "queued"),
        "current_step": str(raw_progress.get("current_step") or steps[-1]["id"]),
        "current_step_label": current_step_label,
        "percent": percent,
        "message": raw_progress.get("message") or row.get("error") or current_step_label,
        "steps": steps,
        "events": (
            raw_progress.get("events", [])
            if isinstance(raw_progress.get("events"), list)
            else []
        ),
        "updated_at": (
            raw_progress.get("updated_at") or row.get("heartbeat_at") or row.get("created_at")
        ),
    }


def get_selected_report(session: Session, report_id: int | None) -> DailyReport | None:
    if report_id is not None:
        report = session.get(DailyReport, report_id)
        if report is not None:
            return report
    return get_latest(session, DailyReport)


def serialize_job_run(job: JobRun) -> dict[str, Any]:
    row = row_dict(
        job,
        [
            "id",
            "parent_job_id",
            "job_type",
            "status",
            "cycle_id",
            "attempt_count",
            "max_attempts",
            "timeout_seconds",
            "started_at",
            "heartbeat_at",
            "next_run_at",
            "locked_by",
            "lock_expires_at",
            "ended_at",
            "error",
            "created_at",
        ],
    )
    if row is None:
        return {}
    row["job_type_label"] = action_label(row["job_type"])
    row["status_label"] = status_label(row["status"])
    row["detail_url"] = f"/jobs/{row['id']}"
    row["cycle_url"] = f"/cycles/{row['cycle_id']}" if row.get("cycle_id") else None
    row["retry_url"] = f"/jobs/{row['id']}/rerun"
    row["can_rerun"] = row["status"] in RERUNNABLE_JOB_STATUSES
    row["progress"] = serialize_job_progress(job, row)
    return row


def list_recent_job_runs(session: Session, limit: int = 12) -> list[dict]:
    jobs = session.scalars(select(JobRun).order_by(desc(JobRun.id)).limit(limit)).all()
    return [serialize_job_run(job) for job in jobs]


def count_rows(session: Session, model) -> int:
    return int(session.scalar(select(func.count()).select_from(model)) or 0)


def count_grouped(session: Session, model, field_name: str) -> dict[str, int]:
    field = getattr(model, field_name)
    rows = session.execute(select(field, func.count()).group_by(field)).all()
    return {str(key): int(count) for key, count in rows}


def get_latest(session: Session, model):
    return session.scalar(select(model).order_by(desc(model.id)).limit(1))


def list_by_cycle(
    session: Session,
    model,
    cycle_id: str,
    fields: Sequence[str],
    limit: int = 100,
) -> list[dict]:
    rows = session.scalars(
        select(model).where(model.cycle_id == cycle_id).order_by(desc(model.id)).limit(limit)
    ).all()
    return [row_dict(row, fields) for row in rows if row is not None]


def load_broker_summary(settings: Settings) -> dict[str, Any]:
    try:
        broker = AlpacaBroker.from_settings(settings)
        account = broker.get_account_summary()
        clock = broker.get_clock()
        return {
            "ok": True,
            "account": {
                "equity": account.equity,
                "cash": account.cash,
                "buying_power": account.buying_power,
                "portfolio_value": account.portfolio_value,
            },
            "clock": clock,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "account": None,
            "clock": None,
        }


def load_execution_guard(settings: Settings, control: dict[str, Any]) -> dict[str, Any]:
    try:
        broker = AlpacaBroker.from_settings(settings)
        guard = TradingGuard(broker=broker, settings=settings).check_paper_execution_allowed(
            control=control,
        )
        return guard.to_dict()
    except Exception as exc:
        return {
            "allowed": False,
            "reason": f"无法执行下单准入检查：{exc}",
            "checks": [],
            "control": control,
            "clock": None,
            "account": None,
        }


def extract_latest_research(run: StrategyRun | None) -> dict[str, Any]:
    metadata = run.metadata_json if run and run.metadata_json else {}
    return {
        "daily_summary": metadata.get("daily_summary", ""),
        "supervisor_plan": metadata.get("supervisor_plan", {}),
        "market_regime_report": metadata.get("market_regime_report", {}),
        "risk_assessment": metadata.get("risk_assessment", {}),
        "agent_trace": metadata.get("agent_trace", []),
        "research_errors": metadata.get("research_errors", []),
        "market_snapshot": metadata.get("market_snapshot", {}),
        "source_audit": metadata.get("source_audit", []),
        "source_audit_summary": metadata.get("source_audit_summary", {}),
        "event_materiality": metadata.get("event_materiality", []),
        "research_dossiers": metadata.get("research_dossiers", []),
        "evidence_expansion": metadata.get("evidence_expansion", {}),
        "technical_analysis": metadata.get("technical_analysis", {}),
        "research_validation": metadata.get("research_validation", {}),
        "research_trace_summary": metadata.get("research_trace_summary", {}),
        "usage_summary": metadata.get("usage_summary", {}),
        "model_catalog": metadata.get("model_catalog", {}),
    }


def get_field(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, dict):
        return row.get(key, default)
    return getattr(row, key, default)


def ensure_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def clean_markdown_line(value: str) -> str:
    line = value.strip()
    line = re.sub(r"^#{1,6}\s+", "", line)
    line = re.sub(r"^[-*]\s+", "", line)
    line = re.sub(r"^\d+[.)]\s+", "", line)
    line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
    line = re.sub(r"`([^`]+)`", r"\1", line)
    return line.strip()


def first_report_lines(value: Any, *, limit: int = 3) -> list[str]:
    lines: list[str] = []
    for raw_line in str(value or "").splitlines():
        line = clean_markdown_line(raw_line)
        if not line or line in {"---", "***"} or "|" in line:
            continue
        if len(line) > 180:
            line = f"{line[:177]}..."
        lines.append(line)
        if len(lines) >= limit:
            break
    return lines


def build_brief_state(
    *,
    selected_report: DailyReport | None,
    report_context: dict[str, Any],
    latest_research: dict[str, Any],
    counts: dict[str, int],
) -> dict[str, Any]:
    events = ensure_list(report_context.get("events"))
    signals = ensure_list(report_context.get("signals"))
    orders = ensure_list(report_context.get("orders"))
    documents = ensure_list(report_context.get("documents"))
    source_summary = report_context.get("source_audit_summary") or latest_research.get(
        "source_audit_summary",
        {},
    )
    if not documents:
        documents = []

    conclusions: list[dict[str, str]] = []
    structured_conclusions = ensure_list(
        (report_context.get("structured_report") or {}).get("core_conclusions")
    )
    for item in structured_conclusions[:4]:
        conclusions.append(
            {
                "label": str(get_field(item, "symbol") or get_field(item, "theme") or "全局"),
                "text": str(get_field(item, "summary") or "暂无结构化结论。"),
                "meta": " · ".join(
                    str(part)
                    for part in [
                        get_field(item, "direction"),
                        get_field(item, "materiality_level"),
                        get_field(item, "evidence_strength"),
                    ]
                    if part not in (None, "")
                ),
            }
        )
    for event in events[:4]:
        if len(conclusions) >= 4:
            break
        label = str(get_field(event, "symbol") or get_field(event, "event_type") or "全局")
        meta_parts = [
            str(part)
            for part in (
                get_field(event, "event_type"),
                get_field(event, "direction"),
                get_field(event, "confidence"),
            )
            if part not in (None, "")
        ]
        conclusions.append(
            {
                "label": label,
                "text": str(get_field(event, "summary") or "暂无事件摘要。"),
                "meta": " · ".join(meta_parts),
            }
        )

    if not conclusions and selected_report:
        conclusions = [
            {"label": "报告", "text": line, "meta": str(selected_report.report_date)}
            for line in first_report_lines(selected_report.content, limit=4)
        ]

    if not conclusions:
        conclusions = [
            {
                "label": "待生成",
                "text": "运行研究链路并生成日报后，这里会优先展示核心结论和证据线索。",
                "meta": "研究链路",
            }
        ]

    risk = latest_research.get("risk_assessment") or {}
    first_signal = signals[0] if signals else None
    posture = str(get_field(first_signal, "signal") or risk.get("overall_risk_level") or "等待研究")
    confidence = (
        get_field(first_signal, "confidence", risk.get("confidence", "-"))
        if first_signal
        else risk.get("confidence", "-")
    )

    return {
        "title": selected_report.title if selected_report else "尚未生成研究日报",
        "report_date": selected_report.report_date if selected_report else "-",
        "report_type": selected_report.report_type if selected_report else "-",
        "created_at": selected_report.created_at if selected_report else "-",
        "cycle_id": selected_report.cycle_id if selected_report else None,
        "conclusions": conclusions,
        "posture": posture,
        "confidence": confidence,
        "stats": [
            {"label": "成功信源", "value": len(source_summary.get("ok_sources", []))},
            {"label": "结构化事件", "value": len(events) or counts.get("llm_events", 0)},
            {"label": "正文证据", "value": len(documents) or counts.get("news_documents", 0)},
            {"label": "策略信号", "value": len(signals) or counts.get("signals", 0)},
            {"label": "订单记录", "value": len(orders) or counts.get("orders", 0)},
        ],
    }


def build_dashboard_state(
    *,
    session: Session,
    settings: Settings | None = None,
    include_broker: bool = True,
    report_id: int | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    latest_run = get_latest(session, StrategyRun)
    selected_report = get_selected_report(session, report_id)
    selected_report_id = int(selected_report.id) if selected_report else None
    broker = load_broker_summary(settings) if include_broker else {"ok": None}
    auto_trading_control = SystemControlRepository(session).get_auto_trading_control(
        default_enabled=settings.auto_trading_enabled,
    )
    execution_guard = (
        load_execution_guard(settings, auto_trading_control)
        if include_broker
        else {
            "allowed": None,
            "reason": "broker summary disabled",
            "checks": [],
            "control": auto_trading_control,
            "clock": None,
            "account": None,
        }
    )
    counts = {
        "job_runs": count_rows(session, JobRun),
        "strategy_runs": count_rows(session, StrategyRun),
        "llm_events": count_rows(session, LLMEvent),
        "signals": count_rows(session, Signal),
        "order_proposals": count_rows(session, OrderProposal),
        "risk_decisions": count_rows(session, RiskDecision),
        "orders": count_rows(session, OrderRecord),
        "position_snapshots": count_rows(session, PositionSnapshot),
        "account_snapshots": count_rows(session, AccountSnapshot),
        "daily_reports": count_rows(session, DailyReport),
        "news_documents": count_rows(session, NewsDocument),
        "research_trace_entries": count_rows(session, ResearchTraceEntry),
        "thesis_logs": count_rows(session, ThesisLog),
        "coverage_workspaces": count_rows(session, CoverageWorkspace),
        "fundamental_snapshots": count_rows(session, FundamentalSnapshot),
        "catalyst_events": count_rows(session, CatalystEvent),
        "backtest_runs": count_rows(session, BacktestRun),
        "backtest_experiments": count_rows(session, BacktestExperiment),
        "cost_usage": count_rows(session, CostUsage),
    }
    report_context = (
        selected_report.raw_json if selected_report and selected_report.raw_json else {}
    )
    latest_research = extract_latest_research(latest_run)

    return {
        "config": {
            "trading_mode": settings.trading_mode,
            "watchlist": settings.watchlist,
            "llm_provider": settings.llm_provider,
            "llm_model": settings.llm_model,
            "model_fallback_chain": settings.model_fallback_chain,
            "alpaca_data_feed": settings.alpaca_data_feed,
            "fundamentals_provider_mode": settings.fundamentals_provider_mode,
            "catalyst_provider_mode": settings.catalyst_provider_mode,
            "require_market_open_for_paper_execution": (
                settings.require_market_open_for_paper_execution
            ),
            "auto_cancel_stale_orders": settings.auto_cancel_stale_orders,
            "stale_order_cancel_minutes": settings.stale_order_cancel_minutes,
            "database_url": mask_database_url(settings.database_url),
        },
        "controls": {
            "auto_trading": auto_trading_control,
            "execution_guard": execution_guard,
        },
        "dashboard_nav": DASHBOARD_NAV_ITEMS,
        "broker": broker,
        "counts": counts,
        "status_breakdown": {
            "job_runs": count_grouped(session, JobRun, "status"),
            "strategy_runs": count_grouped(session, StrategyRun, "status"),
            "order_proposals": count_grouped(session, OrderProposal, "status"),
            "orders": count_grouped(session, OrderRecord, "status"),
        },
        "latest_run": row_dict(
            latest_run,
            ["id", "cycle_id", "mode", "status", "started_at", "ended_at", "error"],
        ),
        "latest_research": latest_research,
        "selected_report": serialize_report(
            selected_report,
            selected_report_id=selected_report_id,
        ),
        "latest_report": serialize_report(
            get_latest(session, DailyReport),
            selected_report_id=selected_report_id,
        ),
        "report_context": report_context,
        "brief": build_brief_state(
            selected_report=selected_report,
            report_context=report_context,
            latest_research=latest_research,
            counts=counts,
        ),
        "committee_loop": build_investment_committee_loop(
            session=session,
            selected_report=selected_report,
            latest_run=latest_run,
            report_context=report_context,
        ),
        "recent": {
            "runs": list_recent_rows(
                session,
                StrategyRun,
                ["id", "cycle_id", "mode", "status", "started_at", "ended_at", "error"],
            ),
            "job_runs": list_recent_job_runs(session, limit=8),
            "events": list_recent_rows(
                session,
                LLMEvent,
                [
                    "id",
                    "cycle_id",
                    "symbol",
                    "event_type",
                    "direction",
                    "confidence",
                    "risk_flags",
                    "summary",
                    "created_at",
                ],
            ),
            "signals": list_recent_rows(
                session,
                Signal,
                [
                    "id",
                    "cycle_id",
                    "strategy_name",
                    "symbol",
                    "signal",
                    "target_weight",
                    "confidence",
                    "created_at",
                ],
            ),
            "proposals": list_recent_rows(
                session,
                OrderProposal,
                [
                    "id",
                    "cycle_id",
                    "strategy_name",
                    "symbol",
                    "side",
                    "qty",
                    "notional",
                    "order_type",
                    "limit_price",
                    "status",
                    "created_at",
                ],
            ),
            "risk_decisions": list_recent_rows(
                session,
                RiskDecision,
                [
                    "id",
                    "cycle_id",
                    "proposal_id",
                    "approved",
                    "reason",
                    "rules_triggered",
                    "created_at",
                ],
            ),
            "orders": list_recent_rows(
                session,
                OrderRecord,
                [
                    "id",
                    "cycle_id",
                    "client_order_id",
                    "broker_order_id",
                    "symbol",
                    "side",
                    "qty",
                    "notional",
                    "order_type",
                    "limit_price",
                    "status",
                    "submitted_at",
                    "updated_at",
                ],
            ),
            "order_events": list_recent_rows(
                session,
                OrderStatusEvent,
                [
                    "id",
                    "cycle_id",
                    "client_order_id",
                    "broker_order_id",
                    "event_type",
                    "status",
                    "observed_at",
                ],
            ),
            "positions": list_recent_rows(
                session,
                PositionSnapshot,
                [
                    "id",
                    "cycle_id",
                    "symbol",
                    "qty",
                    "market_value",
                    "cost_basis",
                    "unrealized_pl",
                    "ts",
                ],
            ),
            "account_snapshots": list_recent_rows(
                session,
                AccountSnapshot,
                [
                    "id",
                    "cycle_id",
                    "equity",
                    "cash",
                    "buying_power",
                    "portfolio_value",
                    "ts",
                ],
            ),
            "reports": list_recent_rows(
                session,
                DailyReport,
                ["id", "cycle_id", "report_date", "report_type", "title", "created_at"],
            ),
            "news_documents": list_recent_rows(
                session,
                NewsDocument,
                [
                    "id",
                    "cycle_id",
                    "symbol",
                    "source",
                    "document_type",
                    "title",
                    "url",
                    "status",
                    "word_count",
                    "summary",
                    "evidence_json",
                    "fetched_at",
                    "error",
                ],
            ),
            "research_trace": list_recent_rows(
                session,
                ResearchTraceEntry,
                [
                    "id",
                    "cycle_id",
                    "phase",
                    "entry_type",
                    "tool_name",
                    "summary",
                    "created_at",
                ],
                limit=12,
            ),
            "thesis_logs": list_recent_rows(
                session,
                ThesisLog,
                [
                    "id",
                    "symbol",
                    "theme",
                    "cycle_id",
                    "report_id",
                    "thesis",
                    "confidence",
                    "reflection",
                    "status",
                    "review_date",
                    "created_at",
                ],
                limit=12,
            ),
            "fundamental_snapshots": list_recent_rows(
                session,
                FundamentalSnapshot,
                [
                    "id",
                    "cycle_id",
                    "symbol",
                    "provider",
                    "status",
                    "as_of",
                    "financials_json",
                    "ratios_json",
                ],
                limit=12,
            ),
            "catalyst_events": list_recent_rows(
                session,
                CatalystEvent,
                [
                    "id",
                    "cycle_id",
                    "symbol",
                    "event_type",
                    "event_date",
                    "title",
                    "source",
                    "importance",
                ],
                limit=12,
            ),
            "backtest_runs": list_recent_rows(
                session,
                BacktestRun,
                [
                    "id",
                    "name",
                    "status",
                    "start_date",
                    "end_date",
                    "metrics_json",
                    "created_at",
                ],
                limit=8,
            ),
            "backtest_experiments": list_recent_rows(
                session,
                BacktestExperiment,
                [
                    "id",
                    "name",
                    "status",
                    "strategy_name",
                    "start_date",
                    "end_date",
                    "metrics_json",
                    "quality_json",
                    "created_at",
                ],
                limit=8,
            ),
            "cost_usage": list_recent_rows(
                session,
                CostUsage,
                [
                    "id",
                    "cycle_id",
                    "usage_type",
                    "provider",
                    "model",
                    "quantity",
                    "unit",
                    "estimated_cost_usd",
                    "created_at",
                ],
                limit=12,
            ),
            "report_list": list_recent_reports(
                session,
                selected_report_id=selected_report_id,
                limit=14,
            ),
        },
    }


def build_job_detail_state(*, session: Session, job_run_id: int) -> dict[str, Any]:
    job = session.get(JobRun, job_run_id)
    if job is None:
        return {
            "job": None,
            "result_json": {},
        }
    return {
        "job": {
            **serialize_job_run(job),
            "result_json": job.result_json or {},
        },
        "result_json": job.result_json or {},
    }


def build_cycle_detail_state(
    *,
    session: Session,
    cycle_id: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    run = session.scalar(select(StrategyRun).where(StrategyRun.cycle_id == cycle_id).limit(1))
    related_jobs = session.scalars(
        select(JobRun).where(JobRun.cycle_id == cycle_id).order_by(desc(JobRun.id)).limit(20)
    ).all()
    reports = list_by_cycle(
        session,
        DailyReport,
        cycle_id,
        ["id", "report_date", "report_type", "title", "content", "created_at"],
    )
    metadata = run.metadata_json if run and run.metadata_json else {}
    thread_id = metadata.get("langgraph_thread_id") or make_research_thread_id(cycle_id)
    return {
        "config": {
            "trading_mode": settings.trading_mode,
            "watchlist": settings.watchlist,
        },
        "cycle_id": cycle_id,
        "run": row_dict(
            run,
            ["id", "cycle_id", "mode", "status", "started_at", "ended_at", "error"],
        ),
        "research": {
            "daily_summary": metadata.get("daily_summary", ""),
            "supervisor_plan": metadata.get("supervisor_plan", {}),
            "market_regime_report": metadata.get("market_regime_report", {}),
            "risk_assessment": metadata.get("risk_assessment", {}),
            "agent_trace": metadata.get("agent_trace", []),
            "research_errors": metadata.get("research_errors", []),
            "market_snapshot": metadata.get("market_snapshot", {}),
            "technical_analysis": metadata.get("technical_analysis", {}),
            "research_validation": metadata.get("research_validation", {}),
            "research_trace_summary": metadata.get("research_trace_summary", {}),
            "usage_summary": metadata.get("usage_summary", {}),
            "langgraph_thread_id": thread_id,
            "langgraph_checkpointer": metadata.get("langgraph_checkpointer"),
            "source_audit": metadata.get("source_audit", []),
            "source_audit_summary": metadata.get("source_audit_summary", {}),
        },
        "checkpoints": get_research_checkpoint_summary(
            thread_id=thread_id,
            settings=settings,
        ),
        "job_runs": [serialize_job_run(job) for job in related_jobs],
        "news": list_by_cycle(
            session,
            NewsItem,
            cycle_id,
            DETAIL_TABLE_FIELDS["news"],
        ),
        "events": list_by_cycle(session, LLMEvent, cycle_id, DETAIL_TABLE_FIELDS["events"]),
        "signals": list_by_cycle(
            session,
            Signal,
            cycle_id,
            [
                "id",
                "strategy_name",
                "symbol",
                "signal",
                "target_weight",
                "confidence",
                "metadata_json",
                "created_at",
            ],
        ),
        "proposals": list_by_cycle(
            session,
            OrderProposal,
            cycle_id,
            [
                "id",
                "strategy_name",
                "symbol",
                "side",
                "qty",
                "notional",
                "order_type",
                "limit_price",
                "reason",
                "status",
                "metadata_json",
                "created_at",
            ],
        ),
        "risk_decisions": list_by_cycle(
            session,
            RiskDecision,
            cycle_id,
            [
                "id",
                "proposal_id",
                "approved",
                "reason",
                "adjusted_qty",
                "adjusted_notional",
                "adjusted_limit_price",
                "rules_triggered",
                "created_at",
            ],
        ),
        "orders": list_by_cycle(
            session,
            OrderRecord,
            cycle_id,
            [
                "id",
                "client_order_id",
                "broker_order_id",
                "symbol",
                "side",
                "qty",
                "notional",
                "order_type",
                "limit_price",
                "status",
                "submitted_at",
                "updated_at",
            ],
        ),
        "order_events": list_by_cycle(
            session,
            OrderStatusEvent,
            cycle_id,
            [
                "id",
                "client_order_id",
                "broker_order_id",
                "event_type",
                "status",
                "observed_at",
            ],
        ),
        "positions": list_by_cycle(
            session,
            PositionSnapshot,
            cycle_id,
            [
                "id",
                "symbol",
                "qty",
                "market_value",
                "cost_basis",
                "unrealized_pl",
                "ts",
            ],
        ),
        "account_snapshots": list_by_cycle(
            session,
            AccountSnapshot,
            cycle_id,
            [
                "id",
                "equity",
                "cash",
                "buying_power",
                "portfolio_value",
                "ts",
            ],
        ),
        "research_trace": list_by_cycle(
            session,
            ResearchTraceEntry,
            cycle_id,
            ["id", "phase", "entry_type", "tool_name", "summary", "created_at"],
        ),
        "fundamental_snapshots": list_by_cycle(
            session,
            FundamentalSnapshot,
            cycle_id,
            ["id", "symbol", "provider", "status", "as_of", "financials_json", "ratios_json"],
        ),
        "catalyst_events": list_by_cycle(
            session,
            CatalystEvent,
            cycle_id,
            ["id", "symbol", "event_type", "event_date", "title", "source", "importance"],
        ),
        "cost_usage": list_by_cycle(
            session,
            CostUsage,
            cycle_id,
            ["id", "usage_type", "provider", "model", "quantity", "unit", "estimated_cost_usd"],
        ),
        "reports": reports,
        "latest_report": reports[0] if reports else None,
    }


@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    notice: str | None = None,
    error: str | None = None,
    report_id: int | None = None,
):
    refresh_job_run_health()
    with session_scope() as session:
        state = build_dashboard_state(session=session, report_id=report_id)
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "state": state,
            "notice": notice,
            "error": error,
        },
    )


@app.get("/api/dashboard")
def dashboard_api(include_broker: bool = True, report_id: int | None = None):
    refresh_job_run_health()
    with session_scope() as session:
        state = build_dashboard_state(
            session=session,
            include_broker=include_broker,
            report_id=report_id,
        )
    return JSONResponse(jsonable_encoder(state))


@app.get("/reports/{report_id}.md", response_class=PlainTextResponse)
def report_markdown_export(report_id: int):
    with session_scope() as session:
        report = session.get(DailyReport, report_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found")
        return PlainTextResponse(
            report.content,
            headers={
                "Content-Disposition": (
                    f'inline; filename="trading-agent-report-{report_id}.md"'
                )
            },
        )


@app.get("/reports/{report_id}.html", response_class=HTMLResponse)
def report_html_export(report_id: int):
    with session_scope() as session:
        report = session.get(DailyReport, report_id)
        if report is None:
            raise HTTPException(status_code=404, detail="Report not found")
        body = render_markdown(report.content)
        return HTMLResponse(
            "<!doctype html><html><head><meta charset=\"utf-8\">"
            f"<title>{escape(report.title)}</title>"
            "<link rel=\"stylesheet\" href=\"/static/styles.css\">"
            "</head><body><main class=\"exported-report markdown-body\">"
            f"{body}</main></body></html>"
        )


@app.get("/cycles/{cycle_id}", response_class=HTMLResponse)
def cycle_detail(request: Request, cycle_id: str):
    refresh_job_run_health()
    with session_scope() as session:
        state = build_cycle_detail_state(session=session, cycle_id=cycle_id)
    return templates.TemplateResponse(
        request,
        "cycle_detail.html",
        {
            "state": state,
        },
    )


@app.get("/api/cycles/{cycle_id}")
def cycle_detail_api(cycle_id: str):
    refresh_job_run_health()
    with session_scope() as session:
        state = build_cycle_detail_state(session=session, cycle_id=cycle_id)
    return JSONResponse(jsonable_encoder(state))


@app.get("/jobs/{job_run_id}", response_class=HTMLResponse)
def job_detail(
    request: Request,
    job_run_id: int,
    notice: str | None = None,
    error: str | None = None,
):
    refresh_job_run_health()
    with session_scope() as session:
        state = build_job_detail_state(session=session, job_run_id=job_run_id)
    return templates.TemplateResponse(
        request,
        "job_detail.html",
        {
            "state": state,
            "notice": notice,
            "error": error,
        },
    )


@app.get("/api/jobs/{job_run_id}")
def job_detail_api(job_run_id: int):
    refresh_job_run_health()
    with session_scope() as session:
        state = build_job_detail_state(session=session, job_run_id=job_run_id)
    return JSONResponse(jsonable_encoder(state))


@app.get("/api/jobs")
def jobs_api():
    refresh_job_run_health()
    with session_scope() as session:
        jobs = list_recent_job_runs(session, limit=20)
    return JSONResponse(jsonable_encoder({"jobs": jobs}))


@app.post("/actions/{action}")
def dashboard_action(
    action: str,
    background_tasks: BackgroundTasks,
    confirmed: str | None = None,
):
    try:
        if action == "paper_execution" and confirmed != "paper":
            raise ValueError("纸面下单需要先勾选确认框。")
        job_run_id = create_dashboard_job_run(action)
        background_tasks.add_task(execute_dashboard_job, job_run_id, action)
        action_label = dashboard_action_label(action)
        return RedirectResponse(
            url=f"/?notice={notice_url(f'{action_label}已启动：任务 #{job_run_id}')}",
            status_code=303,
        )
    except Exception as exc:
        action_label = dashboard_action_label(action)
        return RedirectResponse(
            url=f"/?error={notice_url(f'{action_label}失败：{str(exc)[:240]}')}",
            status_code=303,
        )


@app.post("/controls/auto_trading/{state}")
def toggle_auto_trading(state: str):
    try:
        if state not in {"enabled", "paused"}:
            raise ValueError("Unknown control state.")
        control = set_auto_trading_control(enabled=state == "enabled")
        label = "已恢复自动下单" if control["enabled"] else "已暂停自动下单"
        return RedirectResponse(
            url=f"/?notice={notice_url(label)}",
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(
            url=f"/?error={notice_url(f'更新执行开关失败：{str(exc)[:240]}')}",
            status_code=303,
        )


@app.post("/jobs/{job_run_id}/rerun")
def rerun_dashboard_job(job_run_id: int, background_tasks: BackgroundTasks):
    try:
        new_job_run_id, action = create_dashboard_rerun_job(job_run_id)
        background_tasks.add_task(execute_dashboard_job, new_job_run_id, action)
        action_label = dashboard_action_label(action)
        return RedirectResponse(
            url=(
                f"/jobs/{new_job_run_id}"
                f"?notice={notice_url(f'{action_label}重跑已启动：任务 #{new_job_run_id}')}"
            ),
            status_code=303,
        )
    except Exception as exc:
        return RedirectResponse(
            url=f"/jobs/{job_run_id}?error={notice_url(f'重跑失败：{str(exc)[:240]}')}",
            status_code=303,
        )
