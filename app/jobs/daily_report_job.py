from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.committee.closed_loop import build_investment_committee_loop
from app.config.settings import Settings, get_settings
from app.db.repositories import (
    CatalystEventRepository,
    CostUsageRepository,
    CoverageWorkspaceRepository,
    DailyReportRepository,
    FundamentalSnapshotRepository,
    LLMEventRepository,
    NewsDocumentRepository,
    OrderRepository,
    OrderStatusEventRepository,
    PositionSnapshotRepository,
    ResearchTraceRepository,
    SignalRepository,
    StrategyRunRepository,
    ThesisLogRepository,
    json_safe,
)
from app.db.session import session_scope
from app.reports.daily_report import (
    DailyReportGenerator,
    LLMDailyReportGenerator,
    compact_model_row,
)
from app.research.model_catalog import build_model_catalog
from app.research.report_schema import build_structured_report_payload
from app.research.thesis_memory import ThesisMemoryService, compact_thesis_log
from app.research.validation import validate_daily_report_context, validate_generated_report
from app.research.workflows import list_report_workflows

SessionFactory = Callable[[], AbstractContextManager[Session]]

DOCUMENT_PRIORITY_KEYWORDS = (
    "10-q",
    "8-k",
    "form 4",
    "earnings",
    "revenue",
    "risk factors",
    "management",
    "iran",
    "uae",
    "mideast",
    "middle east",
    "hormuz",
    "oil",
    "geopolitical",
    "ai",
    "valuation",
    "apple",
    "microsoft",
    "nvidia",
    "qqq",
    "s&p",
    "sp 500",
)

LOW_RELEVANCE_KEYWORDS = (
    "pypi",
    "accessibility",
    "home improvement",
    "everquote",
    "service robotics",
)

DOCUMENT_SOURCE_BONUS = {
    "sec": 60,
    "fred": 36,
    "guardian": 32,
    "tavily": 28,
    "fmp": 24,
    "gdelt": 24,
    "finnhub": 14,
    "newsapi": 6,
}

DIVERSITY_SOURCE_ORDER = (
    "fred",
    "fmp",
    "tavily",
    "guardian",
    "gdelt",
    "sec",
    "finnhub",
    "newsapi",
)


class DailyReportJob:
    def __init__(
        self,
        *,
        session_factory: SessionFactory = session_scope,
        generator: DailyReportGenerator | None = None,
        settings: Settings | None = None,
    ):
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self.generator = generator or LLMDailyReportGenerator(model_name=self.settings.llm_model)

    def run(
        self,
        *,
        report_type: str = "postmarket",
        cycle_id: str | None = None,
        progress: Any | None = None,
        progress_start: int = 82,
        progress_end: int = 98,
    ) -> dict[str, Any]:
        report_date = datetime.now(UTC).date()
        if progress:
            progress.update(
                "report.context",
                "组织报告上下文",
                progress_start,
                message="汇总事件、信号、正文证据和执行记录。",
            )
        with self.session_factory() as session:
            context = self._build_context(
                session=session,
                report_date=str(report_date),
                cycle_id=cycle_id,
            )
            context["available_workflows"] = list_report_workflows(
                enabled=self.settings.report_workflows_enabled
            )
            context["model_catalog"] = build_model_catalog(self.settings)
            self._prepare_pre_generation_context(context)
            if progress:
                progress.update(
                    "report.generate",
                    "撰写研究日报",
                    progress_start + (progress_end - progress_start) * 0.55,
                    message="调用 LLM 生成日报正文和标题。",
                )
            title, content = self.generator.generate(context)
            self._attach_generated_report_context(context, content)
            if progress:
                progress.update(
                    "report.save",
                    "保存日报",
                    progress_start + (progress_end - progress_start) * 0.88,
                    message="保存报告正文和证据上下文。",
                )
            report = DailyReportRepository(session).save_report(
                report_date=report_date,
                title=title,
                content=content,
                cycle_id=context.get("latest_cycle_id"),
                report_type=report_type,
                raw_json=context,
            )
            thesis_summary = ThesisMemoryService(
                session,
                review_days=self.settings.thesis_review_days,
            ).save_from_report(report, context)
            context["thesis_memory_summary"] = thesis_summary
            latest_run = (
                StrategyRunRepository(session).get_by_cycle_id(context["latest_cycle_id"])
                if context.get("latest_cycle_id")
                else None
            )
            context["engineering_committee_loop"] = build_investment_committee_loop(
                session=session,
                selected_report=report,
                latest_run=latest_run,
                report_context=context,
            )
            report.raw_json = json_safe(context)

        if progress:
            progress.update(
                "report.done",
                "日报完成",
                progress_end,
                message="日报已保存。",
                status="finished",
            )

        return {
            "report_id": report.id,
            "report_date": str(report.report_date),
            "title": report.title,
            "content": report.content,
            "context": context,
        }

    @staticmethod
    def _prepare_pre_generation_context(context: dict[str, Any]) -> None:
        context["structured_report"] = build_structured_report_payload(context)
        context["pre_report_validation"] = validate_daily_report_context(context)
        # Rebuild after validation so the committee card can include evidence gaps.
        context["structured_report"] = build_structured_report_payload(context)

    @staticmethod
    def _attach_generated_report_context(context: dict[str, Any], content: str) -> None:
        context["structured_report"] = build_structured_report_payload(
            context,
            content=content,
        )
        context["report_validation"] = validate_generated_report(context, content)

    @staticmethod
    def _build_context(
        *,
        session: Session,
        report_date: str,
        cycle_id: str | None = None,
    ) -> dict[str, Any]:
        run_repo = StrategyRunRepository(session)
        latest_run = (
            run_repo.get_by_cycle_id(cycle_id) if cycle_id else run_repo.get_latest_finished()
        )
        resolved_cycle_id = latest_run.cycle_id if latest_run else cycle_id

        events = list_for_report(LLMEventRepository(session), resolved_cycle_id, limit=20)
        signals = list_for_report(SignalRepository(session), resolved_cycle_id, limit=20)
        orders = list_for_report(OrderRepository(session), resolved_cycle_id, limit=20)
        order_events = list_for_report(
            OrderStatusEventRepository(session),
            resolved_cycle_id,
            limit=20,
        )
        positions = list_for_report(
            PositionSnapshotRepository(session), resolved_cycle_id, limit=20
        )
        fundamental_snapshots = list_for_report(
            FundamentalSnapshotRepository(session),
            resolved_cycle_id,
            limit=40,
        )
        catalyst_events = list_for_report(
            CatalystEventRepository(session),
            resolved_cycle_id,
            limit=40,
        )
        research_trace = list_for_report(
            ResearchTraceRepository(session),
            resolved_cycle_id,
            limit=80,
        )
        cost_usage = list_for_report(
            CostUsageRepository(session),
            resolved_cycle_id,
            limit=40,
        )

        document_repo = NewsDocumentRepository(session)
        cycle_documents = (
            document_repo.list_recent_usable(80, cycle_id=resolved_cycle_id)
            if resolved_cycle_id
            else []
        )
        cycle_document_ids = {
            int(getattr(document, "id", 0) or 0) for document in cycle_documents
        }
        latest_run_metadata = (
            latest_run.metadata_json if latest_run and latest_run.metadata_json else {}
        )
        raw_watchlist = latest_run_metadata.get("watchlist", [])
        if not isinstance(raw_watchlist, list):
            raw_watchlist = []
        watchlist = [
            str(symbol).upper()
            for symbol in raw_watchlist
            if str(symbol).strip()
        ]
        workspace = (
            CoverageWorkspaceRepository(session).get_or_create_default(watchlist)
            if watchlist
            else None
        )
        thesis_history = [
            compact_thesis_log(row)
            for row in ThesisLogRepository(session).list_active(limit=40)
            if not watchlist or row.symbol in set(watchlist) or row.symbol == "GLOBAL"
        ]
        previous_reports = DailyReportRepository(session).list_recent(1)
        previous_committee_loop = (
            (previous_reports[0].raw_json or {}).get("engineering_committee_loop")
            if previous_reports
            else {}
        )
        research_dossiers = list(latest_run_metadata.get("research_dossiers", []))
        event_source_urls = {
            str(source) for event in events for source in (event.sources or []) if source
        }
        event_source_urls.update(collect_dossier_source_urls(research_dossiers))
        backfill_documents = document_repo.list_recent_usable(80)
        all_documents = merge_documents_by_id(cycle_documents + backfill_documents)
        documents = select_report_documents(
            documents=all_documents,
            event_source_urls=event_source_urls,
            limit=16,
        )
        document_coverage = build_document_coverage(
            selected_documents=documents,
            cycle_documents=cycle_documents,
            latest_run=latest_run,
        )
        return {
            "report_date": report_date,
            "latest_cycle_id": resolved_cycle_id,
            "latest_run": (
                compact_model_row(
                    latest_run,
                    ["cycle_id", "mode", "status", "started_at", "ended_at", "metadata_json"],
                )
                if latest_run
                else None
            ),
            "source_audit": (
                list(latest_run_metadata.get("source_audit", []))
                if latest_run
                else []
            ),
            "source_audit_summary": (
                dict(latest_run_metadata.get("source_audit_summary", {}))
                if latest_run
                else {}
            ),
            "event_materiality": list(latest_run_metadata.get("event_materiality", [])),
            "research_dossiers": research_dossiers,
            "evidence_expansion": dict(latest_run_metadata.get("evidence_expansion", {})),
            "technical_analysis": dict(latest_run_metadata.get("technical_analysis", {})),
            "fundamental_snapshots": [
                compact_model_row(
                    snapshot,
                    [
                        "id",
                        "cycle_id",
                        "symbol",
                        "provider",
                        "as_of",
                        "status",
                        "financials_json",
                        "ratios_json",
                    ],
                )
                for snapshot in fundamental_snapshots
            ],
            "catalyst_events": [
                compact_model_row(
                    event,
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
                )
                for event in catalyst_events
            ],
            "research_trace": [
                compact_model_row(
                    entry,
                    [
                        "id",
                        "cycle_id",
                        "phase",
                        "entry_type",
                        "tool_name",
                        "summary",
                        "payload_json",
                        "created_at",
                    ],
                )
                for entry in research_trace
            ],
            "research_validation": dict(latest_run_metadata.get("research_validation", {})),
            "usage_summary": dict(latest_run_metadata.get("usage_summary", {})),
            "cost_usage": [
                compact_model_row(
                    entry,
                    [
                        "id",
                        "cycle_id",
                        "usage_type",
                        "provider",
                        "model",
                        "quantity",
                        "unit",
                        "estimated_cost_usd",
                        "metadata_json",
                        "created_at",
                    ],
                )
                for entry in cost_usage
            ],
            "thesis_history": thesis_history,
            "previous_committee_feedback": (previous_committee_loop or {}).get("feedback", {}),
            "coverage_workspace": (
                compact_model_row(
                    workspace,
                    ["id", "slug", "name", "theme", "watchlist_json", "updated_at"],
                )
                if workspace
                else None
            ),
            "market_snapshot_analysis": build_market_snapshot_analysis(
                latest_run_metadata.get("market_snapshot", {})
            ),
            "events": [
                {
                    **compact_model_row(
                        event,
                        [
                            "cycle_id",
                            "symbol",
                            "event_type",
                            "direction",
                            "confidence",
                            "risk_flags",
                            "summary",
                            "sources",
                        ],
                    ),
                    "evidence_id": f"E{index}",
                }
                for index, event in enumerate(events, start=1)
            ],
            "signals": [
                compact_model_row(
                    signal,
                    [
                        "cycle_id",
                        "strategy_name",
                        "symbol",
                        "signal",
                        "target_weight",
                        "confidence",
                        "metadata_json",
                    ],
                )
                for signal in signals
            ],
            "orders": [
                compact_model_row(
                    order,
                    [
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
                    ],
                )
                for order in orders
            ],
            "order_status_events": [
                compact_model_row(
                    event,
                    [
                        "cycle_id",
                        "client_order_id",
                        "broker_order_id",
                        "event_type",
                        "status",
                        "observed_at",
                    ],
                )
                for event in order_events
            ],
            "positions": [
                compact_model_row(
                    position,
                    [
                        "cycle_id",
                        "symbol",
                        "qty",
                        "market_value",
                        "cost_basis",
                        "unrealized_pl",
                        "ts",
                    ],
                )
                for position in positions
            ],
            "documents": [
                compact_document_for_report(document, cycle_document_ids=cycle_document_ids)
                for document in documents
            ],
            "document_coverage": document_coverage,
            "evidence_quality": build_evidence_quality_summary(documents, research_dossiers),
        }


def list_for_report(repository: Any, cycle_id: str | None, *, limit: int) -> list[Any]:
    if cycle_id:
        return repository.list_by_cycle(cycle_id, limit)
    return repository.list_recent(limit)


def merge_documents_by_id(documents: list[Any]) -> list[Any]:
    seen: set[int] = set()
    merged: list[Any] = []
    for document in documents:
        document_id = int(getattr(document, "id", 0) or 0)
        if document_id in seen:
            continue
        seen.add(document_id)
        merged.append(document)
    return merged


def collect_dossier_source_urls(research_dossiers: list[dict[str, Any]]) -> set[str]:
    urls: set[str] = set()
    for dossier in research_dossiers:
        for claim in dossier.get("claims", []) or []:
            for url in claim.get("source_urls", []) or []:
                if isinstance(url, str) and url.startswith(("http://", "https://")):
                    urls.add(url)
    return urls


def compact_document_for_report(document: Any, *, cycle_document_ids: set[int]) -> dict[str, Any]:
    document_id = int(getattr(document, "id", 0) or 0)
    in_current_cycle = document_id in cycle_document_ids
    quality_label = document_quality_label(document)
    return {
        **compact_model_row(
            document,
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
            ],
        ),
        "evidence_id": f"D{document_id}" if document_id else "D?",
        "evidence_scope": "current_cycle" if in_current_cycle else "historical_backfill",
        "is_current_cycle": in_current_cycle,
        "quality_label": quality_label,
    }


def source_group(value: Any) -> str:
    return str(value or "unknown").split(":", 1)[0].lower()


def document_quality_label(document: Any) -> str:
    source = str(getattr(document, "source", "") or "").lower()
    url = str(getattr(document, "url", "") or "").lower()
    word_count = int(getattr(document, "word_count", 0) or 0)
    if word_count and word_count < 120:
        return "weak"
    if source == "sec" or "sec.gov" in url:
        return "official"
    if source == "fred" or "fred.stlouisfed.org" in url:
        return "primary"
    if any(
        domain in url
        for domain in [
            "reuters.com",
            "bloomberg.com",
            "wsj.com",
            "ft.com",
            "cnbc.com",
            "theguardian.com",
            "theverge.com",
            "globenewswire.com",
            "businesswire.com",
            "prnewswire.com",
        ]
    ):
        return "reputable_media"
    if source.startswith(("newsapi", "finnhub", "tavily")):
        return "aggregator"
    return "unknown"


def build_evidence_quality_summary(
    documents: list[Any],
    research_dossiers: list[dict[str, Any]],
) -> dict[str, Any]:
    quality_counts = Counter(document_quality_label(document) for document in documents)
    weak_documents = [
        f"D{int(getattr(document, 'id', 0) or 0)}"
        for document in documents
        if document_quality_label(document) == "weak"
    ]
    core_dossiers = [
        dossier
        for dossier in research_dossiers
        if dossier.get("report_priority") == "core"
        and dossier.get("corroboration_status") not in {"insufficient", "single_source"}
    ]
    thin_core_dossiers = [
        dossier
        for dossier in research_dossiers
        if dossier.get("report_priority") == "core"
        and dossier.get("corroboration_status") in {"insufficient", "single_source"}
    ]
    return {
        "quality_counts": dict(quality_counts),
        "weak_document_ids": weak_documents,
        "core_dossier_count": len(core_dossiers),
        "thin_core_dossier_count": len(thin_core_dossiers),
        "core_event_indexes": [dossier.get("event_index") for dossier in core_dossiers],
        "thin_core_event_indexes": [
            dossier.get("event_index") for dossier in thin_core_dossiers
        ],
    }


def build_market_snapshot_analysis(market_snapshot: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    symbols_below_ma50: list[str] = []
    symbols_below_ma200: list[str] = []
    for symbol, snapshot in sorted((market_snapshot or {}).items()):
        if not isinstance(snapshot, dict):
            continue
        last_close = parse_float(snapshot.get("last_close"))
        ma_50 = parse_float(snapshot.get("ma_50"))
        ma_200 = parse_float(snapshot.get("ma_200"))
        above_ma50 = last_close is not None and ma_50 is not None and last_close >= ma_50
        above_ma200 = last_close is not None and ma_200 is not None and last_close >= ma_200
        if ma_50 is not None and not above_ma50:
            symbols_below_ma50.append(str(symbol))
        if ma_200 is not None and not above_ma200:
            symbols_below_ma200.append(str(symbol))
        rows.append(
            {
                "symbol": symbol,
                "last_close": last_close,
                "ma_50": ma_50,
                "ma_200": ma_200,
                "above_ma50": above_ma50,
                "above_ma200": above_ma200,
                "trend_label": (
                    "above_50_and_200"
                    if above_ma50 and above_ma200
                    else "below_200"
                    if not above_ma200 and ma_200 is not None
                    else "mixed_or_incomplete"
                ),
            }
        )
    return {
        "rows": rows,
        "symbols_below_ma50": symbols_below_ma50,
        "symbols_below_ma200": symbols_below_ma200,
        "all_symbols_above_ma200": not symbols_below_ma200 and bool(rows),
    }


def parse_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_document_coverage(
    *,
    selected_documents: list[Any],
    cycle_documents: list[Any],
    latest_run: Any | None,
) -> dict[str, Any]:
    watchlist = []
    if latest_run and latest_run.metadata_json:
        raw_watchlist = latest_run.metadata_json.get("watchlist", [])
        if isinstance(raw_watchlist, list):
            watchlist = [str(symbol).upper() for symbol in raw_watchlist]

    selected_symbols = [
        str(getattr(document, "symbol", "") or "GLOBAL").upper() for document in selected_documents
    ]
    cycle_symbols = [
        str(getattr(document, "symbol", "") or "GLOBAL").upper() for document in cycle_documents
    ]
    selected_sources = [
        source_group(getattr(document, "source", None)) for document in selected_documents
    ]
    cycle_sources = [
        source_group(getattr(document, "source", None)) for document in cycle_documents
    ]
    selected_full_text = [
        document
        for document in selected_documents
        if str(getattr(document, "status", "")) in {"fetched", "partial"}
        and int(getattr(document, "word_count", 0) or 0) >= 120
    ]
    cycle_document_ids = {int(getattr(document, "id", 0) or 0) for document in cycle_documents}
    selected_cycle_documents = [
        document
        for document in selected_documents
        if int(getattr(document, "id", 0) or 0) in cycle_document_ids
    ]
    selected_backfill_documents = [
        document
        for document in selected_documents
        if int(getattr(document, "id", 0) or 0) not in cycle_document_ids
    ]
    backfill_fetched_at = [
        str(getattr(document, "fetched_at", "") or "")
        for document in selected_backfill_documents
        if getattr(document, "fetched_at", None)
    ]

    missing_symbols = [
        symbol
        for symbol in watchlist
        if symbol not in set(selected_symbols) and symbol not in set(cycle_symbols)
    ]
    selected_missing_symbols = [
        symbol for symbol in watchlist if symbol not in set(selected_symbols)
    ]

    return {
        "selected_document_count": len(selected_documents),
        "cycle_document_count": len(cycle_documents),
        "selected_cycle_document_count": len(selected_cycle_documents),
        "backfill_document_count": len(selected_backfill_documents),
        "selected_full_text_count": len(selected_full_text),
        "selected_full_text_rate": (
            round(len(selected_full_text) / len(selected_documents), 3)
            if selected_documents
            else 0.0
        ),
        "source_counts": dict(Counter(selected_sources)),
        "cycle_source_counts": dict(Counter(cycle_sources)),
        "symbol_counts": dict(Counter(selected_symbols)),
        "cycle_symbol_counts": dict(Counter(cycle_symbols)),
        "missing_symbols": missing_symbols,
        "selected_missing_symbols": selected_missing_symbols,
        "uses_cycle_documents": bool(cycle_documents),
        "uses_backfill_documents": bool(selected_backfill_documents),
        "backfill_oldest_fetched_at": min(backfill_fetched_at) if backfill_fetched_at else None,
        "backfill_newest_fetched_at": max(backfill_fetched_at) if backfill_fetched_at else None,
    }


def select_report_documents(
    *,
    documents: list[Any],
    event_source_urls: set[str],
    limit: int = 16,
) -> list[Any]:
    def score(document: Any) -> tuple[int, int]:
        text = " ".join(
            str(value or "")
            for value in [
                getattr(document, "symbol", ""),
                getattr(document, "source", ""),
                getattr(document, "document_type", ""),
                getattr(document, "title", ""),
                getattr(document, "summary", ""),
                getattr(document, "url", ""),
            ]
        ).lower()
        value = 0
        if getattr(document, "url", None) in event_source_urls:
            value += 90
        source_name = str(getattr(document, "source", "") or "").split(":", 1)[0].lower()
        value += DOCUMENT_SOURCE_BONUS.get(source_name, 0)
        if getattr(document, "document_type", "") == "sec_filing":
            value += 45
        if str(getattr(document, "source", "")).lower() == "sec":
            value += 20
        value += sum(8 for keyword in DOCUMENT_PRIORITY_KEYWORDS if keyword in text)
        value -= sum(12 for keyword in LOW_RELEVANCE_KEYWORDS if keyword in text)
        if int(getattr(document, "word_count", 0) or 0) >= 500:
            value += 5
        if int(getattr(document, "word_count", 0) or 0) < 120:
            value -= 10
        return (value, int(getattr(document, "id", 0) or 0))

    ranked_documents = sorted(documents, key=score, reverse=True)
    selected: list[Any] = []
    selected_ids: set[int] = set()

    def add_document(document: Any) -> None:
        document_id = int(getattr(document, "id", 0) or 0)
        if document_id in selected_ids or len(selected) >= limit:
            return
        selected_ids.add(document_id)
        selected.append(document)

    for source_name in DIVERSITY_SOURCE_ORDER:
        for document in ranked_documents:
            if source_group(getattr(document, "source", None)) == source_name:
                add_document(document)
                break

    for document in ranked_documents:
        add_document(document)
        if len(selected) >= limit:
            break

    return selected
