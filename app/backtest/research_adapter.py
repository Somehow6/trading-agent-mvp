from __future__ import annotations

from typing import Any

from app.research.interfaces import ResearchCycleInput, ResearchCycleOutput
from app.research.report_schema import build_structured_report_payload
from app.research.technicals import build_technical_analysis
from app.research.validation import validate_research_result
from app.strategy.spy_trend import SpyTrendStrategy


class DeterministicBacktestResearchRunner:
    """Research runner for historical replay.

    It uses the same normalized research input/output contract as the live
    pipeline, but keeps the default backtest deterministic and point-in-time.
    A future LLM-backed runner can implement the same interface.
    """

    def __init__(self, *, strategy: SpyTrendStrategy | None = None):
        self.strategy = strategy or SpyTrendStrategy()

    def run_cycle(self, research_input: ResearchCycleInput) -> ResearchCycleOutput:
        technical_analysis = build_technical_analysis(research_input.market_snapshot)
        events = build_point_in_time_events(research_input)
        targets = self.strategy.generate_targets(research_input.market_snapshot, events)
        signals = [
            target.to_signal_record(
                cycle_id=research_input.cycle_id,
                strategy_name=self.strategy.name,
                ts=research_input.as_of.isoformat(),
            )
            for target in targets
        ]
        materiality = _materiality(events)
        dossiers = _dossiers(events, materiality)
        context = {
            "report_date": research_input.as_of.date().isoformat(),
            "latest_cycle_id": research_input.cycle_id,
            "events": [
                {**event, "cycle_id": research_input.cycle_id, "evidence_id": f"E{index}"}
                for index, event in enumerate(events, start=1)
            ],
            "signals": signals,
            "documents": [],
            "document_coverage": {
                "selected_document_count": 0,
                "selected_cycle_document_count": 0,
                "uses_backfill_documents": False,
            },
            "source_audit_summary": research_input.source_audit_summary,
            "event_materiality": materiality,
            "research_dossiers": dossiers,
            "technical_analysis": technical_analysis,
            "fundamental_snapshots": research_input.fundamental_snapshots,
            "catalyst_events": research_input.catalyst_events,
        }
        structured_report = build_structured_report_payload(context)
        validation = validate_research_result(
            graph_result={
                "events": events,
                "daily_summary": _summary(events, research_input.market_snapshot),
            },
            news_items=research_input.news_items,
            source_audit_summary=research_input.source_audit_summary,
            market_snapshot=research_input.market_snapshot,
            technical_analysis=technical_analysis,
            fundamentals=research_input.fundamental_snapshots,
            catalysts=research_input.catalyst_events,
            min_news_items=0,
        )
        return ResearchCycleOutput(
            cycle_id=research_input.cycle_id,
            as_of=research_input.as_of,
            daily_summary=_summary(events, research_input.market_snapshot),
            events=events,
            signals=signals,
            targets=[target.__dict__ for target in targets],
            technical_analysis=technical_analysis,
            structured_report=structured_report,
            validation=validation,
            metadata_json={
                "event_materiality": materiality,
                "research_dossiers": dossiers,
                "runner": "deterministic_backtest",
            },
        )


def build_point_in_time_events(research_input: ResearchCycleInput) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for item in research_input.news_items[:8]:
        title = str(item.get("title") or "")
        text = str(item.get("text") or "")
        joined = f"{title} {text}".lower()
        direction = "neutral"
        confidence = 0.55
        risk_flags: list[str] = []
        if any(term in joined for term in ["inflation", "rate", "fed", "shock", "risk"]):
            direction = "bearish"
            confidence = 0.72
            risk_flags.append("macro_risk")
        if any(term in joined for term in ["earnings beat", "ai demand", "growth", "optimism"]):
            direction = "bullish"
            confidence = 0.68
        fallback_source = (
            f"{item.get('source', 'historical')}:{item.get('published_at')}"
        )
        events.append(
            {
                "symbol": item.get("symbol") or "SPY",
                "event_type": "macro" if "macro_risk" in risk_flags else "market_move",
                "direction": direction,
                "confidence": confidence,
                "risk_flags": risk_flags,
                "summary": title or text[:180] or "Point-in-time market event.",
                "sources": [item.get("url") or fallback_source],
            }
        )
    if events:
        return events
    spy = research_input.market_snapshot.get("SPY", {})
    direction = "bullish" if _above_ma200(spy) else "bearish"
    return [
        {
            "symbol": "SPY",
            "event_type": "market_move",
            "direction": direction,
            "confidence": 0.55,
            "risk_flags": [] if direction == "bullish" else ["below_ma200"],
            "summary": "No fresh news in the point-in-time window; fallback to market regime.",
            "sources": ["market_snapshot"],
        }
    ]


def _materiality(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, event in enumerate(events, start=1):
        score = 0.5 + float(event.get("confidence") or 0.0) * 0.3
        if event.get("risk_flags"):
            score += 0.12
        level = "high" if score >= 0.72 else "medium"
        rows.append(
            {
                "event_index": index,
                "symbol": event.get("symbol"),
                "materiality_level": level,
                "materiality_score": round(min(score, 0.95), 4),
                "should_expand": False,
                "rationale": ["deterministic point-in-time backtest scoring"],
            }
        )
    return rows


def _dossiers(
    events: list[dict[str, Any]],
    materiality: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    materiality_by_index = {row["event_index"]: row for row in materiality}
    dossiers: list[dict[str, Any]] = []
    for index, event in enumerate(events, start=1):
        material = materiality_by_index[index]
        dossiers.append(
            {
                "event_index": index,
                "symbol": event.get("symbol"),
                "event_summary": event.get("summary"),
                "materiality_level": material["materiality_level"],
                "materiality_score": material["materiality_score"],
                "report_priority": "core" if material["materiality_level"] == "high" else "monitor",
                "corroboration_status": "single_source",
                "claims": [
                    {
                        "claim": event.get("summary"),
                        "support": "partial",
                        "source_urls": event.get("sources", []),
                        "source_quality": "historical",
                        "implication": "Used only inside this historical replay step.",
                        "confidence": event.get("confidence", 0.0),
                    }
                ],
                "data_gaps": ["Backtest replay used stored historical inputs only."],
                "contradictions": [],
                "one_line_assessment": event.get("summary", ""),
            }
        )
    return dossiers


def _summary(events: list[dict[str, Any]], market_snapshot: dict[str, Any]) -> str:
    spy = market_snapshot.get("SPY", {})
    regime = "above MA200" if _above_ma200(spy) else "below MA200"
    main_event = events[0]["summary"] if events else "No event."
    return f"Point-in-time replay: SPY is {regime}. Main historical input: {main_event}"


def _above_ma200(snapshot: dict[str, Any]) -> bool:
    try:
        return float(snapshot.get("last_close")) >= float(snapshot.get("ma_200"))
    except (TypeError, ValueError):
        return False
