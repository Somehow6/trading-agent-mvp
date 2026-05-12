from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    Base,
    DailyReport,
    LLMEvent,
    NewsDocument,
    OrderRecord,
    Signal,
    StrategyRun,
)
from app.jobs.daily_report_job import (
    DailyReportJob,
    build_evidence_quality_summary,
    build_market_snapshot_analysis,
    select_report_documents,
)
from app.reports.daily_report import normalize_report_content


class FakeGenerator:
    def generate(self, context: dict):
        assert context["latest_cycle_id"] == "cycle-1"
        assert len(context["events"]) == 1
        assert len(context["signals"]) == 1
        assert len(context["orders"]) == 1
        return "Fake Daily Report", "日报内容"


class InspectingGenerator:
    def generate(self, context: dict):
        assert context["latest_cycle_id"] == "cycle-2"
        assert [event["cycle_id"] for event in context["events"]] == ["cycle-2"]
        assert context["documents"][0]["cycle_id"] == "cycle-2"
        assert context["document_coverage"]["cycle_document_count"] == 1
        return "Cycle Report", "cycle report body"


class EvidenceAuditGenerator:
    def generate(self, context: dict):
        assert context["latest_cycle_id"] == "cycle-3"
        assert context["source_audit_summary"]["missing_key_sources"] == ["newsapi"]
        assert context["events"][0]["evidence_id"] == "E1"
        scopes = {
            document["title"]: document["evidence_scope"]
            for document in context["documents"]
        }
        assert scopes["Fresh cycle document"] == "current_cycle"
        assert scopes["Historical macro document"] == "historical_backfill"
        assert all(document["evidence_id"].startswith("D") for document in context["documents"])
        assert context["document_coverage"]["selected_cycle_document_count"] == 1
        assert context["document_coverage"]["backfill_document_count"] == 1
        return "Evidence Audit Report", "body"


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


def seed_report_context(session_factory) -> None:
    now = datetime.now(UTC)
    with session_factory() as session:
        session.add(
            StrategyRun(
                cycle_id="cycle-1",
                mode="paper_auto",
                status="finished",
                metadata_json={"daily_summary": "summary"},
            )
        )
        session.add(
            LLMEvent(
                cycle_id="cycle-1",
                symbol="SPY",
                event_type="macro",
                direction="neutral",
                confidence=0.5,
                risk_flags=["rates"],
                summary="Rates in focus.",
                sources=["mock"],
                model_name="test-model",
                raw_response={},
            )
        )
        session.add(
            Signal(
                cycle_id="cycle-1",
                strategy_name="spy_trend_v1",
                symbol="QQQ",
                ts=now,
                signal="target_long",
                target_weight=0.4,
                confidence=1.0,
                metadata_json={},
            )
        )
        session.add(
            OrderRecord(
                cycle_id="cycle-1",
                client_order_id="client-1",
                broker_order_id="broker-1",
                symbol="QQQ",
                side="buy",
                qty=59,
                notional=39_771.9,
                order_type="limit",
                limit_price=670.73,
                status="accepted",
                raw_response={},
            )
        )


def test_daily_report_job_saves_report() -> None:
    session_factory, local_session = make_session_factory()
    seed_report_context(session_factory)
    job = DailyReportJob(session_factory=session_factory, generator=FakeGenerator())

    result = job.run()

    assert result["title"] == "Fake Daily Report"
    assert result["content"] == "日报内容"

    with local_session() as session:
        report = session.scalar(select(DailyReport))
        assert report.title == "Fake Daily Report"
        assert report.cycle_id == "cycle-1"
        assert report.raw_json["engineering_committee_loop"]["stages"][0]["key"] == "research"
        assert report.raw_json["engineering_committee_loop"]["position_plan"]["symbol"] == "QQQ"


def test_daily_report_job_prefers_requested_cycle_context() -> None:
    session_factory, local_session = make_session_factory()
    now = datetime.now(UTC)
    with session_factory() as session:
        session.add_all(
            [
                StrategyRun(
                    cycle_id="cycle-1",
                    mode="research_only",
                    status="finished",
                    metadata_json={"watchlist": ["AAPL"]},
                ),
                StrategyRun(
                    cycle_id="cycle-2",
                    mode="research_only",
                    status="finished",
                    metadata_json={"watchlist": ["MSFT"]},
                ),
                LLMEvent(
                    cycle_id="cycle-1",
                    symbol="AAPL",
                    event_type="product",
                    direction="neutral",
                    confidence=0.5,
                    risk_flags=[],
                    summary="Old event.",
                    sources=[],
                    model_name="test-model",
                    raw_response={},
                ),
                LLMEvent(
                    cycle_id="cycle-2",
                    symbol="MSFT",
                    event_type="earnings",
                    direction="neutral",
                    confidence=0.7,
                    risk_flags=[],
                    summary="Current event.",
                    sources=["https://example.com/msft"],
                    model_name="test-model",
                    raw_response={},
                ),
                Signal(
                    cycle_id="cycle-2",
                    strategy_name="spy_trend_v1",
                    symbol="QQQ",
                    ts=now,
                    signal="target_long",
                    target_weight=0.4,
                    confidence=1.0,
                    metadata_json={},
                ),
                NewsDocument(
                    news_item_id=None,
                    cycle_id="cycle-2",
                    symbol="MSFT",
                    source="guardian:Business",
                    document_type="news_article",
                    title="MSFT article",
                    url="https://example.com/msft",
                    status="fetched",
                    extraction_method="test",
                    content_hash="hash",
                    text_chars=1000,
                    word_count=180,
                    full_text="full text",
                    summary="summary",
                    evidence_json=[],
                    raw_json={},
                    error=None,
                ),
            ]
        )

    job = DailyReportJob(session_factory=session_factory, generator=InspectingGenerator())
    result = job.run(cycle_id="cycle-2")

    assert result["title"] == "Cycle Report"
    with local_session() as session:
        report = session.scalar(select(DailyReport).where(DailyReport.cycle_id == "cycle-2"))
        assert report is not None
        assert report.raw_json["document_coverage"]["uses_cycle_documents"]


def test_daily_report_context_labels_source_audit_and_backfill_documents() -> None:
    session_factory, local_session = make_session_factory()
    now = datetime.now(UTC)
    with session_factory() as session:
        session.add(
            StrategyRun(
                cycle_id="cycle-3",
                mode="research_only",
                status="finished",
                metadata_json={
                    "watchlist": ["AAPL"],
                    "source_audit": [
                        {
                            "source": "guardian",
                            "provider": "GuardianContentProvider",
                            "status": "ok",
                            "enabled": True,
                            "configured": True,
                            "fetched_items": 1,
                            "selected_items": 1,
                            "error": None,
                        },
                        {
                            "source": "newsapi",
                            "provider": "newsapi",
                            "status": "missing_key",
                            "enabled": True,
                            "configured": False,
                            "fetched_items": 0,
                            "selected_items": 0,
                            "error": "NEWSAPI_API_KEY is not set.",
                        },
                    ],
                    "source_audit_summary": {
                        "ok_sources": ["guardian"],
                        "missing_key_sources": ["newsapi"],
                        "uses_mock": False,
                    },
                },
            )
        )
        session.add_all(
            [
                LLMEvent(
                    cycle_id="cycle-3",
                    symbol="AAPL",
                    event_type="earnings",
                    direction="neutral",
                    confidence=0.6,
                    risk_flags=[],
                    summary="AAPL event.",
                    sources=[],
                    model_name="test-model",
                    raw_response={},
                ),
                Signal(
                    cycle_id="cycle-3",
                    strategy_name="spy_trend_v1",
                    symbol="QQQ",
                    ts=now,
                    signal="target_long",
                    target_weight=0.4,
                    confidence=1.0,
                    metadata_json={},
                ),
                NewsDocument(
                    news_item_id=None,
                    cycle_id="cycle-3",
                    symbol="AAPL",
                    source="guardian:Business",
                    document_type="news_article",
                    title="Fresh cycle document",
                    url="https://example.com/aapl-fresh",
                    status="fetched",
                    extraction_method="test",
                    content_hash="fresh",
                    text_chars=1000,
                    word_count=220,
                    full_text="full text",
                    summary="fresh summary",
                    evidence_json=[],
                    raw_json={},
                    error=None,
                ),
                NewsDocument(
                    news_item_id=None,
                    cycle_id="cycle-old",
                    symbol=None,
                    source="fred",
                    document_type="news_article",
                    title="Historical macro document",
                    url="https://fred.stlouisfed.org/",
                    status="fetched",
                    extraction_method="test",
                    content_hash="old",
                    text_chars=1000,
                    word_count=220,
                    full_text="macro text",
                    summary="macro summary",
                    evidence_json=[],
                    raw_json={},
                    error=None,
                ),
            ]
        )

    job = DailyReportJob(session_factory=session_factory, generator=EvidenceAuditGenerator())
    result = job.run(cycle_id="cycle-3")

    assert result["title"] == "Evidence Audit Report"
    with local_session() as session:
        report = session.scalar(select(DailyReport).where(DailyReport.cycle_id == "cycle-3"))
        assert report is not None
        assert report.raw_json["document_coverage"]["uses_backfill_documents"] is True


def test_select_report_documents_keeps_source_diversity() -> None:
    documents = [
        SimpleNamespace(
            id=index,
            symbol="AAPL",
            source=source,
            document_type="news_article",
            title=f"{source} document",
            summary="summary",
            url=f"https://example.com/{index}",
            word_count=500,
        )
        for index, source in enumerate(
            [
                "sec",
                "sec",
                "sec",
                "sec",
                "finnhub:Yahoo",
                "fmp:profile",
                "fred",
                "tavily:reuters.com",
                "guardian:Business",
            ],
            start=1,
        )
    ]

    selected = select_report_documents(
        documents=documents,
        event_source_urls=set(),
        limit=6,
    )
    selected_sources = {str(document.source).split(":", 1)[0] for document in selected}

    assert {"fred", "fmp", "tavily", "guardian"}.issubset(selected_sources)


def test_evidence_quality_summary_flags_thin_core_dossiers() -> None:
    documents = [
        SimpleNamespace(id=1, source="tavily:msn.com", url="https://msn.com/x", word_count=25),
        SimpleNamespace(id=2, source="sec", url="https://sec.gov/x", word_count=800),
    ]
    dossiers = [
        {
            "event_index": 1,
            "report_priority": "core",
            "corroboration_status": "single_source",
        },
        {
            "event_index": 2,
            "report_priority": "core",
            "corroboration_status": "partially_confirmed",
        },
    ]

    summary = build_evidence_quality_summary(documents, dossiers)

    assert summary["quality_counts"]["weak"] == 1
    assert summary["quality_counts"]["official"] == 1
    assert summary["thin_core_event_indexes"] == [1]


def test_market_snapshot_analysis_flags_symbols_below_ma200() -> None:
    analysis = build_market_snapshot_analysis(
        {
            "MSFT": {"last_close": 414.965, "ma_50": 398.12, "ma_200": 464.37},
            "SPY": {"last_close": 737.54, "ma_50": 683.68, "ma_200": 670.51},
        }
    )

    assert analysis["symbols_below_ma200"] == ["MSFT"]
    assert analysis["all_symbols_above_ma200"] is False


def test_normalize_report_content_strips_llm_preamble() -> None:
    content = "好的，以下是报告。\n\n# 交易系统日报\n\n## 1. 今日核心结论"

    assert normalize_report_content(content).startswith("# 交易系统日报")
