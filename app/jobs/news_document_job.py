from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.data.document_fetcher import NewsDocumentFetcher
from app.db.repositories import NewsDocumentRepository
from app.db.session import session_scope

SessionFactory = Callable[[], AbstractContextManager[Session]]


class NewsDocumentJob:
    def __init__(
        self,
        *,
        session_factory: SessionFactory = session_scope,
        fetcher: NewsDocumentFetcher | None = None,
        settings: Settings | None = None,
    ):
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self.fetcher = fetcher or NewsDocumentFetcher(settings=self.settings)

    def run(
        self,
        *,
        limit: int | None = None,
        force: bool = False,
        cycle_id: str | None = None,
        progress: Any | None = None,
        progress_start: int = 10,
        progress_end: int = 90,
    ) -> dict[str, Any]:
        limit = max(1, limit or self.settings.news_document_fetch_limit)
        if progress:
            progress.update(
                "documents.select",
                "筛选正文候选",
                progress_start,
                message="查找需要抓取正文的新闻和材料。",
            )
        with self.session_factory() as session:
            repo = NewsDocumentRepository(session)
            candidates = repo.list_fetch_candidates(
                limit=limit,
                include_existing=force,
                cycle_id=cycle_id,
            )

        saved = []
        status_counts: dict[str, int] = {}
        total_candidates = len(candidates)
        if progress and not candidates:
            progress.update(
                "documents.done",
                "正文证据完成",
                progress_end,
                message="没有新的正文候选需要抓取。",
                status="finished",
            )
        for index, news_item in enumerate(candidates, start=1):
            if progress:
                title = getattr(news_item, "title", "") or getattr(news_item, "url", "")
                progress.update(
                    "documents.fetch",
                    "抓取正文",
                    progress_start
                    + ((index - 1) / max(1, total_candidates)) * (progress_end - progress_start),
                    message=f"{index}/{total_candidates} {str(title)[:80]}",
                )
            result = self.fetcher.fetch(news_item)
            with self.session_factory() as session:
                repo = NewsDocumentRepository(session)
                merged_item = session.merge(news_item)
                document = repo.save_or_update_from_result(
                    news_item=merged_item,
                    result=result.to_record(),
                )
                saved.append(
                    {
                        "id": document.id,
                        "news_item_id": document.news_item_id,
                        "symbol": document.symbol,
                        "source": document.source,
                        "title": document.title,
                        "status": document.status,
                        "document_type": document.document_type,
                        "word_count": document.word_count,
                        "text_chars": document.text_chars,
                        "url": document.url,
                        "error": document.error,
                    }
                )
                status_counts[document.status] = status_counts.get(document.status, 0) + 1

        if progress and candidates:
            progress.update(
                "documents.done",
                "正文证据完成",
                progress_end,
                message=f"已处理 {len(saved)} 条正文候选。",
                status="finished",
            )

        return {
            "cycle_id": cycle_id,
            "requested_limit": limit,
            "force": force,
            "candidates": len(candidates),
            "saved": {
                "news_documents": len(saved),
            },
            "status_counts": status_counts,
            "documents": saved,
        }
