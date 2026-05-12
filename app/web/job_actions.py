from __future__ import annotations

from typing import Any

from app.config.settings import get_settings
from app.db.repositories import JobRunRepository
from app.db.session import session_scope
from app.execution.trading_guard import TradingGuard
from app.jobs.daily_report_pipeline_job import DailyReportPipelineJob
from app.jobs.evaluation_job import EvaluationJob
from app.jobs.news_document_job import NewsDocumentJob
from app.jobs.paper_execution_job import PaperExecutionJob
from app.jobs.proposal_risk_job import ProposalRiskJob
from app.jobs.reconciliation import ReconciliationJob
from app.jobs.reliable_runner import (
    RERUNNABLE_JOB_STATUSES,
    execute_reliable_job,
    expire_stale_job_runs,
)
from app.jobs.research_signal_job import ResearchSignalJob

ACTION_LABELS = {
    "research": "研究链路",
    "proposals": "订单建议",
    "paper_execution": "纸面交易下单",
    "reconciliation": "盘后对账",
    "daily_report": "生成日报",
    "news_documents": "抓取正文",
    "evaluation": "研究评估",
}

LEGACY_ACTION_ALIASES = {
    "research_report": "daily_report",
}


def canonical_dashboard_action(action: str) -> str:
    return LEGACY_ACTION_ALIASES.get(str(action), str(action))


def dashboard_action_label(action: str) -> str:
    canonical = canonical_dashboard_action(action)
    return ACTION_LABELS.get(canonical, canonical)


def run_dashboard_action(action: str, progress: Any | None = None) -> dict[str, Any]:
    settings = get_settings()
    action = canonical_dashboard_action(action)
    if action == "daily_report":
        return DailyReportPipelineJob.from_settings(settings=settings).run(progress=progress)
    if action == "research":
        return ResearchSignalJob.from_settings(settings=settings).run(progress=progress)
    if action == "proposals":
        if progress:
            progress.update(
                "proposals.generate",
                "生成订单建议",
                20,
                message="基于最新研究信号生成候选订单。",
            )
        result = ProposalRiskJob.from_settings(settings=settings).run()
        if progress:
            progress.update(
                "proposals.done",
                "订单建议完成",
                92,
                message="订单建议与风控结果已保存。",
                status="finished",
            )
        return result
    if action == "paper_execution":
        if progress:
            progress.update(
                "paper_execution.submit",
                "纸面下单",
                20,
                message="读取已通过风控的订单并提交到 Paper 账户。",
            )
        result = PaperExecutionJob.from_settings(settings=settings).run()
        if progress:
            progress.update(
                "paper_execution.done",
                "纸面下单完成",
                92,
                message="Paper execution 结果已保存。",
                status="finished",
            )
        return result
    if action == "reconciliation":
        if progress:
            progress.update(
                "reconciliation.sync",
                "账户对账",
                20,
                message="同步 Paper 账户订单、持仓和账户快照。",
            )
        result = ReconciliationJob.from_settings(settings=settings).run()
        if progress:
            progress.update(
                "reconciliation.done",
                "对账完成",
                92,
                message="账户状态已同步。",
                status="finished",
            )
        return result
    if action == "news_documents":
        return NewsDocumentJob(settings=settings).run(progress=progress)
    if action == "evaluation":
        return EvaluationJob(settings=settings).run(progress=progress)
    raise ValueError(f"Unknown dashboard action: {action}")


def set_auto_trading_control(enabled: bool) -> dict[str, Any]:
    reason = "用户在控制台恢复自动下单" if enabled else "用户在控制台暂停自动下单"
    return TradingGuard(settings=get_settings()).set_auto_trading_enabled(
        enabled=enabled,
        reason=reason,
        updated_by="dashboard",
    )


def create_dashboard_job_run(action: str, *, parent_job_id: int | None = None) -> int:
    action = canonical_dashboard_action(action)
    if action not in ACTION_LABELS:
        raise ValueError(f"Unknown dashboard action: {action}")
    settings = get_settings()
    with session_scope() as session:
        job_run = JobRunRepository(session).create_queued(
            action,
            parent_job_id=parent_job_id,
            max_attempts=settings.job_max_attempts,
            timeout_seconds=settings.job_timeout_seconds,
        )
        return int(job_run.id)


def create_dashboard_rerun_job(job_run_id: int) -> tuple[int, str]:
    settings = get_settings()
    with session_scope() as session:
        repo = JobRunRepository(session)
        job_run = repo.get(job_run_id)
        if job_run is None:
            raise ValueError(f"Job run not found: {job_run_id}")
        if job_run.status not in RERUNNABLE_JOB_STATUSES:
            raise ValueError(f"Job #{job_run_id} 当前状态不能重跑：{job_run.status}")
        rerun = repo.clone_for_rerun(
            job_run,
            max_attempts=settings.job_max_attempts,
            timeout_seconds=settings.job_timeout_seconds,
        )
        return int(rerun.id), rerun.job_type


def execute_dashboard_job(job_run_id: int, action: str) -> None:
    execute_reliable_job(
        job_run_id=job_run_id,
        action=canonical_dashboard_action(action),
        run_action=run_dashboard_action,
    )


def refresh_job_run_health() -> None:
    expire_stale_job_runs()
