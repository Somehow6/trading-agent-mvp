from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import Settings
from app.db.models import Base, NewsDocument, NewsItem
from app.jobs.news_document_job import NewsDocumentJob


class FakeResult:
    def to_record(self):
        return {
            "document_type": "news_article",
            "title": "Fetched Article",
            "status": "fetched",
            "extraction_method": "fake",
            "content_hash": "abc",
            "text_chars": 120,
            "word_count": 20,
            "full_text": "full text",
            "summary": "summary",
            "evidence_json": [{"label": "lead", "snippet": "summary"}],
            "raw_json": {},
            "error": None,
        }


class FakeFetcher:
    def fetch(self, news_item):
        return FakeResult()


def make_session_factory():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    local_session = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    @contextmanager
    def session_scope() -> Generator[Session, None, None]:
        session = local_session()
        try:
            yield session
            session.commit()
        finally:
            session.close()

    return session_scope, local_session


def test_news_document_job_fetches_recent_news_items() -> None:
    session_factory, local_session = make_session_factory()
    with session_factory() as session:
        session.add(
            NewsItem(
                cycle_id="cycle-1",
                symbol="AAPL",
                title="Apple article",
                source="newsapi:Example",
                url="https://example.com/article",
                text="snippet",
                raw_json={},
            )
        )

    job = NewsDocumentJob(
        session_factory=session_factory,
        fetcher=FakeFetcher(),
        settings=Settings(_env_file=None, NEWS_DOCUMENT_FETCH_LIMIT=5),
    )
    result = job.run()

    assert result["saved"]["news_documents"] == 1
    assert result["status_counts"]["fetched"] == 1
    with local_session() as session:
        document = session.scalar(select(NewsDocument))
        assert document is not None
        assert document.title == "Fetched Article"
        assert document.news_item_id == 1


def test_news_document_job_can_fetch_one_cycle_only() -> None:
    session_factory, local_session = make_session_factory()
    with session_factory() as session:
        session.add_all(
            [
                NewsItem(
                    cycle_id="cycle-1",
                    symbol="AAPL",
                    title="Apple article",
                    source="newsapi:Example",
                    url="https://example.com/apple",
                    text="snippet",
                    raw_json={},
                ),
                NewsItem(
                    cycle_id="cycle-2",
                    symbol="MSFT",
                    title="Microsoft article",
                    source="guardian:Business",
                    url="https://example.com/microsoft",
                    text="snippet",
                    raw_json={},
                ),
            ]
        )

    job = NewsDocumentJob(
        session_factory=session_factory,
        fetcher=FakeFetcher(),
        settings=Settings(_env_file=None, NEWS_DOCUMENT_FETCH_LIMIT=5),
    )
    result = job.run(cycle_id="cycle-2")

    assert result["cycle_id"] == "cycle-2"
    assert result["saved"]["news_documents"] == 1
    with local_session() as session:
        document = session.scalar(select(NewsDocument))
        assert document is not None
        assert document.cycle_id == "cycle-2"
        assert document.symbol == "MSFT"
