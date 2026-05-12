from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.db.session import session_scope
from app.jobs.daily_report_job import DailyReportJob
from app.jobs.news_document_job import NewsDocumentJob
from app.jobs.research_signal_job import ResearchSignalJob

SessionFactory = Callable[[], AbstractContextManager[Session]]


class DailyReportPipelineJob:
    """Generate the daily report from a fresh research cycle."""

    def __init__(
        self,
        *,
        research_signal_job: ResearchSignalJob,
        news_document_job: NewsDocumentJob,
        daily_report_job: DailyReportJob,
        settings: Settings | None = None,
    ):
        self.research_signal_job = research_signal_job
        self.news_document_job = news_document_job
        self.daily_report_job = daily_report_job
        self.settings = settings or get_settings()

    @classmethod
    def from_settings(
        cls,
        *,
        settings: Settings | None = None,
        session_factory: SessionFactory = session_scope,
    ) -> DailyReportPipelineJob:
        settings = settings or get_settings()
        return cls(
            research_signal_job=ResearchSignalJob.from_settings(
                settings=settings,
                session_factory=session_factory,
            ),
            news_document_job=NewsDocumentJob(
                settings=settings,
                session_factory=session_factory,
            ),
            daily_report_job=DailyReportJob(
                settings=settings,
                session_factory=session_factory,
            ),
            settings=settings,
        )

    def run(
        self,
        *,
        watchlist: list[str] | None = None,
        report_type: str = "postmarket",
        progress: Any | None = None,
    ) -> dict[str, Any]:
        if progress:
            progress.update(
                "daily_report.research",
                "研究链路",
                6,
                message="拉取行情、新闻并运行研究 Agent。",
            )
        research_result = (
            self.research_signal_job.run(watchlist=watchlist, progress=progress)
            if progress
            else self.research_signal_job.run(watchlist=watchlist)
        )
        cycle_id = research_result["cycle_id"]
        saved_news_items = int(research_result.get("saved", {}).get("news_items") or 0)
        document_limit = max(
            self.settings.news_document_fetch_limit,
            saved_news_items,
            self.settings.news_max_items_per_symbol * max(1, len(research_result["watchlist"]) + 1),
        )
        if progress:
            progress.update(
                "daily_report.documents",
                "正文证据",
                73,
                message="抓取本批次新闻正文，补齐报告证据。",
            )
        document_result = (
            self.news_document_job.run(
                cycle_id=cycle_id,
                limit=document_limit,
                progress=progress,
                progress_start=74,
                progress_end=84,
            )
            if progress
            else self.news_document_job.run(
                cycle_id=cycle_id,
                limit=document_limit,
            )
        )
        if progress:
            progress.update(
                "daily_report.report",
                "生成日报",
                86,
                message="汇总研究结果、正文证据和交易上下文。",
            )
        report_result = (
            self.daily_report_job.run(
                cycle_id=cycle_id,
                report_type=report_type,
                progress=progress,
                progress_start=86,
                progress_end=98,
            )
            if progress
            else self.daily_report_job.run(
                cycle_id=cycle_id,
                report_type=report_type,
            )
        )

        return {
            "cycle_id": cycle_id,
            "watchlist": research_result["watchlist"],
            "research": research_result,
            "news_documents": document_result,
            "daily_report": {
                "report_id": report_result["report_id"],
                "report_date": report_result["report_date"],
                "title": report_result["title"],
                "context": {
                    "latest_cycle_id": report_result["context"].get("latest_cycle_id"),
                    "document_coverage": report_result["context"].get("document_coverage", {}),
                },
            },
            "saved": {
                "news_items": saved_news_items,
                "news_documents": document_result.get("saved", {}).get("news_documents", 0),
                "llm_events": research_result.get("saved", {}).get("llm_events", 0),
                "signals": research_result.get("saved", {}).get("signals", 0),
                "daily_reports": 1,
            },
            "errors": research_result.get("errors", []),
        }
