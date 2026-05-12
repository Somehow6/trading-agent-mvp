from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.agents.checkpointing import make_research_thread_id, research_graph_runtime
from app.agents.evidence_expansion import EventEvidenceExpander
from app.config.settings import Settings, get_settings
from app.data.alpaca_market_data import AlpacaMarketData
from app.data.catalyst_provider import CatalystProviderProtocol, build_catalyst_provider
from app.data.fundamentals_provider import (
    FundamentalsProviderProtocol,
    build_fundamentals_provider,
)
from app.data.news_provider import (
    NewsProviderConfig,
    NewsProviderProtocol,
    build_news_provider,
    dedupe_and_limit_news_items,
    source_audit_summary,
)
from app.db.repositories import (
    CatalystEventRepository,
    CostUsageRepository,
    FundamentalSnapshotRepository,
    LLMEventRepository,
    NewsItemRepository,
    ResearchTraceRepository,
    SignalRepository,
    StrategyRunRepository,
)
from app.db.session import session_scope
from app.research.cost_tracking import estimate_research_usage_entries, summarize_usage
from app.research.model_catalog import build_model_catalog
from app.research.technicals import build_technical_analysis
from app.research.tracing import ResearchTraceBuffer
from app.research.validation import validate_research_result
from app.strategy.spy_trend import SpyTrendStrategy

SessionFactory = Callable[[], AbstractContextManager[Session]]


def make_cycle_id(prefix: str = "research-signals") -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    return f"{prefix}-{stamp}"


class ResearchSignalJob:
    def __init__(
        self,
        *,
        market_data: AlpacaMarketData,
        news_provider: NewsProviderProtocol,
        fundamentals_provider: FundamentalsProviderProtocol | None = None,
        catalyst_provider: CatalystProviderProtocol | None = None,
        session_factory: SessionFactory = session_scope,
        settings: Settings | None = None,
    ):
        self.market_data = market_data
        self.news_provider = news_provider
        self.session_factory = session_factory
        self.settings = settings or get_settings()
        self.fundamentals_provider = fundamentals_provider or build_fundamentals_provider(
            self.settings
        )
        self.catalyst_provider = catalyst_provider or build_catalyst_provider(self.settings)
        self.strategy = SpyTrendStrategy()

    @classmethod
    def from_settings(
        cls,
        *,
        settings: Settings | None = None,
        session_factory: SessionFactory = session_scope,
    ) -> ResearchSignalJob:
        settings = settings or get_settings()
        return cls(
            market_data=AlpacaMarketData.from_settings(settings),
            news_provider=build_news_provider(settings),
            fundamentals_provider=build_fundamentals_provider(settings),
            catalyst_provider=build_catalyst_provider(settings),
            session_factory=session_factory,
            settings=settings,
        )

    def run(
        self,
        *,
        watchlist: list[str] | None = None,
        cycle_id: str | None = None,
        progress: Any | None = None,
    ) -> dict[str, Any]:
        watchlist = watchlist or self.settings.watchlist
        cycle_id = cycle_id or make_cycle_id()
        as_of = datetime.now(UTC).isoformat()
        trace = ResearchTraceBuffer()
        trace.add(
            "start",
            "input",
            "Research cycle started.",
            payload={"cycle_id": cycle_id, "watchlist": watchlist, "as_of": as_of},
        )

        if progress:
            progress.update(
                "research.market_snapshot",
                "行情快照",
                8,
                message="读取 watchlist 行情特征。",
            )
        market_snapshot = self.market_data.get_snapshot_features(watchlist)
        technical_analysis = build_technical_analysis(market_snapshot)
        trace.add(
            "market_data",
            "snapshot",
            f"Loaded market snapshot for {len(market_snapshot)} symbols.",
            payload={"symbols": sorted(market_snapshot.keys())},
            tool_name="AlpacaMarketData",
        )
        trace.add(
            "technical_analysis",
            "derived",
            "Derived deterministic technical-analysis snapshot.",
            payload={
                "regime": technical_analysis.get("regime"),
                "risk_flags": technical_analysis.get("risk_flags", []),
            },
        )
        if progress:
            progress.update(
                "research.fundamentals",
                "基本面与催化",
                11,
                message="读取基本面快照、催化日历和技术面派生指标。",
            )
        fundamental_snapshots = self._safe_get_fundamentals(watchlist, trace)
        catalyst_events = self._safe_get_catalysts(watchlist, trace)
        if progress:
            progress.update(
                "research.base_news",
                "基础新闻",
                14,
                message="抓取 watchlist 近期新闻。",
            )
        base_news_items = self.news_provider.get_recent_news(watchlist)
        trace.add(
            "news",
            "source_fetch",
            f"Loaded {len(base_news_items)} base news items.",
            payload={"news_count": len(base_news_items)},
            tool_name=type(self.news_provider).__name__,
        )
        evidence_expander = EventEvidenceExpander(settings=self.settings)
        if progress:
            progress.update(
                "research.discovery",
                "网页发现",
                22,
                message="搜索补充信息源和潜在重大事件。",
            )
        discovery_result = evidence_expander.discover_watchlist(watchlist=watchlist)
        trace.add(
            "evidence_expansion",
            "discovery",
            f"Discovered {len(discovery_result.items)} supplemental news items.",
            payload={
                "queries": discovery_result.queries,
                "audit": discovery_result.audit,
            },
            tool_name="EventEvidenceExpander",
        )
        discovery_news_items = self._merge_base_and_expanded_news(
            base_news_items=base_news_items,
            expanded_news_items=discovery_result.items,
        )
        source_audit = list(getattr(self.news_provider, "source_audit", []) or [])
        source_audit = [dict(entry) for entry in source_audit]
        if discovery_result.audit:
            source_audit.append(dict(discovery_result.audit))
        if progress:
            progress.update(
                "research.initial_graph",
                "第一轮研判",
                34,
                message="运行研究 Agent，抽取事件、风险和初步结论。",
            )
        initial_graph_result = self._run_research_graph(
            cycle_id=cycle_id,
            watchlist=watchlist,
            market_snapshot=market_snapshot,
            news_items=discovery_news_items,
            as_of=as_of,
        )
        if progress:
            progress.update(
                "research.deep_expansion",
                "重大事件深挖",
                48,
                message="对高重要性事件继续检索网页和原始材料。",
            )
        expansion_result = evidence_expander.expand(
            events=initial_graph_result.get("events", []),
            materiality=initial_graph_result.get("event_materiality", []),
        )
        trace.add(
            "evidence_expansion",
            "deep_dive",
            f"Expanded high-materiality events with {len(expansion_result.items)} items.",
            payload={"queries": expansion_result.queries, "audit": expansion_result.audit},
            tool_name="EventEvidenceExpander",
        )
        news_items = self._merge_base_and_expanded_news(
            base_news_items=discovery_news_items,
            expanded_news_items=expansion_result.items,
        )
        if expansion_result.audit:
            source_audit.append(dict(expansion_result.audit))
        source_audit_summary_payload = source_audit_summary(source_audit)
        if progress:
            progress.update(
                "research.final_graph",
                "最终研判",
                60,
                message="合并新增证据并生成最终研究结论。",
            )
        graph_result = (
            self._run_research_graph(
                cycle_id=cycle_id,
                watchlist=watchlist,
                market_snapshot=market_snapshot,
                news_items=news_items,
                as_of=as_of,
            )
            if expansion_result.items
            else initial_graph_result
        )
        trace.extend_agent_trace(graph_result.get("agent_trace", []))
        events = graph_result["events"]
        targets = self.strategy.generate_targets(market_snapshot, events)
        trace.add(
            "strategy",
            "targets",
            f"Generated {len(targets)} target positions.",
            payload={"strategy": self.strategy.name},
        )
        signal_records = [
            target.to_signal_record(
                cycle_id=cycle_id,
                strategy_name=self.strategy.name,
                ts=as_of,
            )
            for target in targets
        ]
        research_validation = validate_research_result(
            graph_result=graph_result,
            news_items=news_items,
            source_audit_summary=source_audit_summary_payload,
            market_snapshot=market_snapshot,
            technical_analysis=technical_analysis,
            fundamentals=fundamental_snapshots,
            catalysts=catalyst_events,
        )
        trace.add(
            "validation",
            research_validation["status"],
            "Validated research result before persistence.",
            payload=research_validation,
        )
        usage_entries = estimate_research_usage_entries(
            settings=self.settings,
            cycle_id=cycle_id,
            trace_summary=trace.summary(),
            news_item_count=len(news_items),
            event_count=len(events),
        )
        usage_summary = summarize_usage(usage_entries)
        model_catalog = build_model_catalog(self.settings)

        if progress:
            progress.update(
                "research.persist",
                "保存研究结果",
                68,
                message="写入事件、信号和信息源审计。",
            )
        with self.session_factory() as session:
            run_repo = StrategyRunRepository(session)
            existing_run = run_repo.get_by_cycle_id(cycle_id)
            if existing_run is not None:
                raise ValueError(f"strategy_run already exists for cycle_id={cycle_id}")

            run = run_repo.create_started(
                cycle_id=cycle_id,
                mode=self.settings.trading_mode,
                metadata_json={
                    "watchlist": watchlist,
                    "market_snapshot": market_snapshot,
                    "technical_analysis": technical_analysis,
                    "fundamental_snapshots": fundamental_snapshots,
                    "catalyst_events": catalyst_events,
                    "daily_summary": graph_result["daily_summary"],
                    "research_errors": graph_result["errors"],
                    "research_validation": research_validation,
                    "supervisor_plan": graph_result.get("supervisor_plan", {}),
                    "market_regime_report": graph_result.get("market_regime_report", {}),
                    "risk_assessment": graph_result.get("risk_assessment", {}),
                    "event_materiality": graph_result.get("event_materiality", []),
                    "research_dossiers": graph_result.get("research_dossiers", []),
                    "evidence_expansion": {
                        "base_news_items": len(base_news_items),
                        "discovery_news_items": len(discovery_result.items),
                        "expanded_news_items": len(expansion_result.items),
                        "final_news_items": len(news_items),
                        "discovery_queries": discovery_result.queries,
                        "queries": expansion_result.queries,
                        "discovery_audit": discovery_result.audit,
                        "audit": expansion_result.audit,
                    },
                    "agent_trace": graph_result.get("agent_trace", []),
                    "langgraph_thread_id": graph_result.get("langgraph_thread_id"),
                    "langgraph_checkpointer": graph_result.get("langgraph_checkpointer"),
                    "source_audit": source_audit,
                    "source_audit_summary": source_audit_summary_payload,
                    "research_trace_summary": trace.summary(),
                    "usage_summary": usage_summary,
                    "model_catalog": model_catalog,
                },
            )
            saved_news = NewsItemRepository(session).save_many(cycle_id, news_items)
            saved_trace = ResearchTraceRepository(session).save_many(
                cycle_id,
                trace.to_records(),
            )
            saved_fundamentals = FundamentalSnapshotRepository(session).save_many(
                cycle_id=cycle_id,
                snapshots=fundamental_snapshots,
            )
            saved_catalysts = CatalystEventRepository(session).save_many(
                cycle_id=cycle_id,
                events=catalyst_events,
            )
            saved_usage = CostUsageRepository(session).save_many(
                cycle_id=cycle_id,
                entries=usage_entries,
            )
            saved_events = LLMEventRepository(session).save_many(
                cycle_id=cycle_id,
                events=events,
                model_name=graph_result["model_name"],
                raw_response={
                    "daily_summary": graph_result["daily_summary"],
                    "errors": graph_result["errors"],
                    "research_validation": research_validation,
                    "technical_analysis": technical_analysis,
                    "fundamental_snapshots": fundamental_snapshots,
                    "catalyst_events": catalyst_events,
                    "supervisor_plan": graph_result.get("supervisor_plan", {}),
                    "market_regime_report": graph_result.get("market_regime_report", {}),
                    "risk_assessment": graph_result.get("risk_assessment", {}),
                    "event_materiality": graph_result.get("event_materiality", []),
                    "research_dossiers": graph_result.get("research_dossiers", []),
                    "evidence_expansion": {
                        "base_news_items": len(base_news_items),
                        "discovery_news_items": len(discovery_result.items),
                        "expanded_news_items": len(expansion_result.items),
                        "final_news_items": len(news_items),
                        "discovery_queries": discovery_result.queries,
                        "queries": expansion_result.queries,
                        "discovery_audit": discovery_result.audit,
                        "audit": expansion_result.audit,
                    },
                    "agent_trace": graph_result.get("agent_trace", []),
                    "langgraph_thread_id": graph_result.get("langgraph_thread_id"),
                    "langgraph_checkpointer": graph_result.get("langgraph_checkpointer"),
                    "source_audit": source_audit,
                    "source_audit_summary": source_audit_summary_payload,
                    "research_trace_summary": trace.summary(),
                    "usage_summary": usage_summary,
                    "model_catalog": model_catalog,
                },
            )
            saved_signals = SignalRepository(session).save_many(cycle_id, signal_records)
            run_repo.mark_finished(run, status="finished")

        if progress:
            progress.update(
                "research.done",
                "研究链路完成",
                72,
                message="研究批次已保存，进入正文证据阶段。",
                status="finished",
            )

        return {
            "cycle_id": cycle_id,
            "watchlist": watchlist,
            "market_snapshot": market_snapshot,
            "events": events,
            "daily_summary": graph_result["daily_summary"],
            "targets": [target.__dict__ for target in targets],
            "saved": {
                "news_items": len(saved_news),
                "llm_events": len(saved_events),
                "signals": len(saved_signals),
                "research_trace_entries": len(saved_trace),
                "fundamental_snapshots": len(saved_fundamentals),
                "catalyst_events": len(saved_catalysts),
                "cost_usage": len(saved_usage),
            },
            "source_audit": source_audit,
            "source_audit_summary": source_audit_summary_payload,
            "technical_analysis": technical_analysis,
            "fundamental_snapshots": fundamental_snapshots,
            "catalyst_events": catalyst_events,
            "research_validation": research_validation,
            "usage_summary": usage_summary,
            "model_catalog": model_catalog,
            "evidence_expansion": {
                "base_news_items": len(base_news_items),
                "discovery_news_items": len(discovery_result.items),
                "expanded_news_items": len(expansion_result.items),
                "final_news_items": len(news_items),
                "discovery_queries": discovery_result.queries,
                "queries": expansion_result.queries,
                "discovery_audit": discovery_result.audit,
                "audit": expansion_result.audit,
            },
            "errors": graph_result["errors"],
            "agent_trace": graph_result.get("agent_trace", []),
            "langgraph_thread_id": graph_result.get("langgraph_thread_id"),
            "langgraph_checkpointer": graph_result.get("langgraph_checkpointer"),
        }

    def _safe_get_fundamentals(
        self,
        watchlist: list[str],
        trace: ResearchTraceBuffer,
    ) -> list[dict[str, Any]]:
        try:
            rows = self.fundamentals_provider.get_snapshots(watchlist)
            trace.add(
                "fundamentals",
                "provider_fetch",
                f"Loaded {len(rows)} fundamental snapshots.",
                payload={"provider": self.fundamentals_provider.provider_name},
                tool_name=type(self.fundamentals_provider).__name__,
            )
            return rows
        except Exception as exc:
            trace.add(
                "fundamentals",
                "error",
                "Fundamental provider failed.",
                payload={"error": str(exc)},
                tool_name=type(self.fundamentals_provider).__name__,
            )
            return [
                {
                    "symbol": symbol,
                    "provider": getattr(self.fundamentals_provider, "provider_name", "unknown"),
                    "status": "error",
                    "as_of": datetime.now(UTC).isoformat(),
                    "financials_json": {},
                    "ratios_json": {},
                    "raw_json": {"error": str(exc)},
                }
                for symbol in watchlist
            ]

    def _safe_get_catalysts(
        self,
        watchlist: list[str],
        trace: ResearchTraceBuffer,
    ) -> list[dict[str, Any]]:
        try:
            rows = self.catalyst_provider.get_events(watchlist)
            trace.add(
                "catalysts",
                "provider_fetch",
                f"Loaded {len(rows)} catalyst events.",
                payload={"provider": self.catalyst_provider.provider_name},
                tool_name=type(self.catalyst_provider).__name__,
            )
            return rows
        except Exception as exc:
            trace.add(
                "catalysts",
                "error",
                "Catalyst provider failed.",
                payload={"error": str(exc)},
                tool_name=type(self.catalyst_provider).__name__,
            )
            return []

    def _run_research_graph(
        self,
        *,
        cycle_id: str,
        watchlist: list[str],
        market_snapshot: dict,
        news_items: list[dict],
        as_of: str,
    ) -> dict:
        initial_state = {
            "watchlist": watchlist,
            "market_snapshot": market_snapshot,
            "news_items": news_items,
            "as_of": as_of,
            "raw_research_notes": "",
            "events": [],
            "daily_summary": "",
            "errors": [],
            "model_name": self.settings.llm_model,
            "event_materiality": [],
            "research_dossiers": [],
            "agent_trace": [],
        }
        thread_id = make_research_thread_id(cycle_id)
        with research_graph_runtime(settings=self.settings) as graph:
            result = graph.invoke(
                initial_state,
                config={"configurable": {"thread_id": thread_id}},
                durability="sync",
            )
        result["langgraph_thread_id"] = thread_id
        result["langgraph_checkpointer"] = self.settings.langgraph_checkpointer
        return result

    def _merge_base_and_expanded_news(
        self,
        *,
        base_news_items: list[dict],
        expanded_news_items: list[dict],
    ) -> list[dict]:
        if not expanded_news_items:
            return base_news_items
        config = NewsProviderConfig.from_settings(self.settings)
        return dedupe_and_limit_news_items(
            [*base_news_items, *expanded_news_items],
            max_items_per_symbol=max(config.max_items_per_symbol, 12),
            config=config,
        )
