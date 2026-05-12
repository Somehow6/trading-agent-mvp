from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from apscheduler.schedulers.blocking import BlockingScheduler

from app.config.settings import Settings, get_settings
from app.jobs.daily_report_pipeline_job import DailyReportPipelineJob
from app.jobs.paper_execution_job import PaperExecutionJob
from app.jobs.reconciliation import ReconciliationJob

JobName = Literal["paper_execution", "reconciliation", "daily_report"]


@dataclass(frozen=True)
class ScheduledJobSpec:
    name: JobName
    description: str
    day_of_week: str
    hour: str
    minute: str


DEFAULT_JOB_SPECS: tuple[ScheduledJobSpec, ...] = (
    ScheduledJobSpec(
        name="reconciliation",
        description="Sync broker order status, account, and positions.",
        day_of_week="mon-fri",
        hour="10,11,12,13,14,15,16",
        minute="20",
    ),
    ScheduledJobSpec(
        name="daily_report",
        description="Run research, fetch evidence, and save daily report.",
        day_of_week="mon-fri",
        hour="16",
        minute="30",
    ),
)


def run_paper_execution() -> dict:
    return PaperExecutionJob.from_settings().run()


def run_reconciliation() -> dict:
    return ReconciliationJob.from_settings().run()


def run_daily_report() -> dict:
    return DailyReportPipelineJob.from_settings().run()


def job_callable_map() -> dict[JobName, Callable[[], dict]]:
    return {
        "paper_execution": run_paper_execution,
        "reconciliation": run_reconciliation,
        "daily_report": run_daily_report,
    }


def build_scheduler(
    *,
    settings: Settings | None = None,
    jobs: dict[JobName, Callable[[], dict]] | None = None,
) -> BlockingScheduler:
    settings = settings or get_settings()
    jobs = jobs or job_callable_map()
    scheduler = BlockingScheduler(timezone=settings.timezone)
    for spec in DEFAULT_JOB_SPECS:
        scheduler.add_job(
            jobs[spec.name],
            "cron",
            id=spec.name,
            name=spec.description,
            day_of_week=spec.day_of_week,
            hour=spec.hour,
            minute=spec.minute,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
        )
    return scheduler


def describe_scheduled_jobs() -> list[dict[str, str]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "day_of_week": spec.day_of_week,
            "hour": spec.hour,
            "minute": spec.minute,
        }
        for spec in DEFAULT_JOB_SPECS
    ]
