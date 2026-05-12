from __future__ import annotations

import json

from app.agents.llm import build_chat_model
from app.agents.prompts import (
    EVENT_EXTRACTION_SYSTEM_PROMPT,
    EVENT_EXTRACTION_USER_TEMPLATE,
    EVENT_MATERIALITY_SYSTEM_PROMPT,
    EVENT_MATERIALITY_USER_TEMPLATE,
    MARKET_REGIME_SYSTEM_PROMPT,
    MARKET_REGIME_USER_TEMPLATE,
    NEWS_EVENT_SYSTEM_PROMPT,
    NEWS_EVENT_USER_TEMPLATE,
    REPORT_AGENT_SYSTEM_PROMPT,
    REPORT_AGENT_USER_TEMPLATE,
    RESEARCH_DOSSIER_SYSTEM_PROMPT,
    RESEARCH_DOSSIER_USER_TEMPLATE,
    RISK_AGENT_SYSTEM_PROMPT,
    RISK_AGENT_USER_TEMPLATE,
    SUPERVISOR_PLAN_SYSTEM_PROMPT,
    SUPERVISOR_PLAN_USER_TEMPLATE,
)
from app.agents.schemas import (
    EventMateriality,
    EventMaterialityAssessment,
    EventResearchDossier,
    EventResearchDossiers,
    ExtractedEvents,
    MarketRegimeReport,
    RiskAssessment,
    StructuredEvent,
    SupervisorPlan,
)
from app.agents.state import ResearchState
from app.config.settings import get_settings

SPECIALIST_AGENTS = [
    "market_regime_agent",
    "news_event_agent",
    "risk_agent",
    "event_materiality_agent",
    "research_dossier_agent",
    "report_agent",
]


def _json_dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def _ensure_agent_trace(state: ResearchState) -> list[dict]:
    if not state.get("agent_trace"):
        state["agent_trace"] = []
    return state["agent_trace"]


def _append_trace(
    state: ResearchState,
    *,
    agent: str,
    status: str,
    summary: str,
    metadata: dict | None = None,
) -> None:
    _ensure_agent_trace(state).append(
        {
            "agent": agent,
            "status": status,
            "summary": summary,
            "metadata": metadata or {},
        }
    )


def _invoke_json_agent(
    state: ResearchState,
    *,
    agent: str,
    schema,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.0,
):
    settings = get_settings()
    state["model_name"] = settings.llm_model
    llm = build_chat_model(json_mode=True, temperature=temperature, settings=settings)

    try:
        response = llm.invoke(
            [
                ("system", system_prompt),
                ("user", user_prompt),
            ]
        )
        parsed = schema.model_validate_json(str(response.content))
        _append_trace(state, agent=agent, status="ok", summary="JSON output validated.")
        return parsed
    except Exception as exc:
        state["errors"].append(f"{agent}_failed: {exc}")
        _append_trace(state, agent=agent, status="error", summary=str(exc))
        return None


def _fallback_supervisor_plan(state: ResearchState) -> SupervisorPlan:
    return SupervisorPlan(
        objective="Extract market-relevant events, assess regime risk, and summarize uncertainty.",
        agents=SPECIALIST_AGENTS,
        focus_symbols=state["watchlist"],
        risk_questions=[
            "Is SPY above or below major trend measures?",
            "Are there watchlist-specific news events with material risk?",
            "Are any risk flags strong enough to reduce exposure?",
        ],
    )


def _fallback_market_regime_report(state: ResearchState) -> MarketRegimeReport:
    snapshot = state.get("market_snapshot", {})
    spy = snapshot.get("SPY") or snapshot.get("spy")
    if not spy:
        return MarketRegimeReport(
            regime="unknown",
            confidence=0.1,
            observations=["SPY snapshot is missing, so regime confidence is low."],
            risk_flags=["missing_market_snapshot"],
        )

    last_close = spy.get("last_close")
    ma_200 = spy.get("ma_200")
    if last_close is None or ma_200 is None:
        return MarketRegimeReport(
            regime="unknown",
            confidence=0.2,
            observations=["SPY last_close or ma_200 is missing."],
            risk_flags=["incomplete_market_snapshot"],
        )

    if float(last_close) > float(ma_200):
        return MarketRegimeReport(
            regime="risk_on",
            confidence=0.6,
            observations=[f"SPY last_close {last_close} is above MA200 {ma_200}."],
            risk_flags=[],
        )
    return MarketRegimeReport(
        regime="risk_off",
        confidence=0.6,
        observations=[f"SPY last_close {last_close} is below MA200 {ma_200}."],
        risk_flags=["trend_risk"],
    )


def _fallback_risk_assessment(state: ResearchState) -> RiskAssessment:
    market_report = MarketRegimeReport.model_validate(state.get("market_regime_report") or {})
    events = [StructuredEvent.model_validate(event) for event in state.get("news_events", [])]
    risk_flags = set(market_report.risk_flags)
    for event in events:
        risk_flags.update(event.risk_flags)

    severe_flags = {"macro_shock", "high_volatility", "regulation", "trend_risk"}
    if risk_flags & severe_flags or market_report.regime == "risk_off":
        risk_level = "medium"
        exposure_modifier = 0.5
    elif market_report.regime == "unknown":
        risk_level = "unknown"
        exposure_modifier = 0.5
    else:
        risk_level = "low"
        exposure_modifier = 1.0

    return RiskAssessment(
        overall_risk_level=risk_level,
        confidence=max(market_report.confidence, 0.3),
        risk_flags=sorted(risk_flags),
        exposure_modifier=exposure_modifier,
        notes=[
            "Fallback deterministic risk assessment was used because the LLM risk agent failed."
        ],
    )


def _fallback_event_materiality(state: ResearchState) -> EventMaterialityAssessment:
    material_events: list[EventMateriality] = []
    high_impact_terms = (
        "earnings",
        "revenue",
        "guidance",
        "margin",
        "regulation",
        "lawsuit",
        "antitrust",
        "merger",
        "acquisition",
        "supply",
        "chip",
        "foundry",
        "tariff",
        "sanction",
        "inflation",
        "treasury",
        "oil",
        "hormuz",
        "fed",
    )
    for index, raw_event in enumerate(state.get("events", []), start=1):
        try:
            event = StructuredEvent.model_validate(raw_event)
        except Exception:
            continue
        text = " ".join(
            [event.event_type, event.summary, " ".join(event.risk_flags)]
        ).lower()
        hit_count = sum(1 for term in high_impact_terms if term in text)
        if event.event_type in {"macro", "regulation", "earnings", "lawsuit"}:
            hit_count += 2
        score = min(1.0, 0.22 + event.confidence * 0.45 + hit_count * 0.08)
        if score >= 0.78:
            level = "critical"
        elif score >= 0.62:
            level = "high"
        elif score >= 0.42:
            level = "medium"
        else:
            level = "low"
        should_expand = level in {"high", "critical"}
        symbol = event.symbol or ""
        event_terms = " ".join(event.summary.split()[:12])
        queries = []
        if should_expand:
            queries = [
                f"{symbol} {event_terms} official announcement SEC filing".strip(),
                f"{symbol} {event_terms} Reuters Bloomberg analyst reaction".strip(),
            ]
        material_events.append(
            EventMateriality(
                event_index=index,
                symbol=event.symbol,
                materiality_level=level,
                materiality_score=round(score, 3),
                should_expand=should_expand,
                rationale=[
                    "Deterministic materiality fallback based on event type, confidence, and "
                    "market-impact terms."
                ],
                research_questions=[
                    "What is confirmed by primary or reputable sources?",
                    "What changes the business, macro, or portfolio-risk thesis?",
                ]
                if should_expand
                else [],
                search_queries=queries,
            )
        )
    return EventMaterialityAssessment(events=material_events)


def _fallback_research_dossiers(state: ResearchState) -> EventResearchDossiers:
    materiality_by_index = {
        int(item.get("event_index") or 0): item for item in state.get("event_materiality", [])
    }
    dossiers: list[EventResearchDossier] = []
    for index, raw_event in enumerate(state.get("events", []), start=1):
        try:
            event = StructuredEvent.model_validate(raw_event)
        except Exception:
            continue
        materiality = materiality_by_index.get(index, {})
        level = materiality.get("materiality_level", "low")
        score = float(materiality.get("materiality_score") or 0.0)
        if level in {"critical", "high"}:
            priority = "core"
        elif level == "medium":
            priority = "supporting"
        else:
            priority = "monitor"
        source_count = len([source for source in event.sources if source])
        if source_count >= 2 and event.confidence >= 0.6:
            corroboration = "partially_confirmed"
        elif source_count == 1:
            corroboration = "single_source"
        else:
            corroboration = "insufficient"
        dossiers.append(
            EventResearchDossier(
                event_index=index,
                symbol=event.symbol,
                event_summary=event.summary,
                materiality_level=level,
                materiality_score=score,
                report_priority=priority,
                corroboration_status=corroboration,
                source_mix=["unknown"],
                research_questions=list(materiality.get("research_questions") or []),
                search_queries=list(materiality.get("search_queries") or []),
                claims=[
                    {
                        "claim": event.summary,
                        "support": "partial" if source_count else "weak",
                        "source_urls": event.sources,
                        "source_quality": "unknown",
                        "implication": (
                            "Needs source-quality review before being used as a core thesis."
                        ),
                        "confidence": event.confidence,
                    }
                ],
                data_gaps=[
                    "No LLM dossier was produced; deterministic fallback used."
                ],
                one_line_assessment=(
                    f"{level} materiality event with {corroboration} evidence."
                ),
            )
        )
    return EventResearchDossiers(dossiers=dossiers)


def _market_snapshot_guardrails(market_snapshot: dict) -> dict:
    symbols_below_ma200: list[str] = []
    symbols_below_ma50: list[str] = []
    rows: list[dict] = []
    for symbol, snapshot in sorted((market_snapshot or {}).items()):
        if not isinstance(snapshot, dict):
            continue
        last_close = _parse_float(snapshot.get("last_close"))
        ma_50 = _parse_float(snapshot.get("ma_50"))
        ma_200 = _parse_float(snapshot.get("ma_200"))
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
            }
        )
    return {
        "rows": rows,
        "symbols_below_ma50": symbols_below_ma50,
        "symbols_below_ma200": symbols_below_ma200,
        "hard_rules": [
            (
                "Do not claim all symbols are above MA200 when "
                "symbols_below_ma200 is non-empty."
            ),
            "Call out below-MA200 symbols as structural/technical exceptions.",
        ],
    }


def _parse_float(value) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def collect_context_node(state: ResearchState) -> ResearchState:
    notes = [
        f"AS_OF: {state['as_of']}",
        "WATCHLIST:",
        ", ".join(state["watchlist"]),
        "",
        "MARKET SNAPSHOT:",
        json.dumps(state["market_snapshot"], ensure_ascii=False, indent=2, default=str),
        "",
        "NEWS ITEMS:",
    ]
    for item in state["news_items"]:
        notes.append(json.dumps(item, ensure_ascii=False, default=str))
    state["raw_research_notes"] = "\n".join(notes)
    _append_trace(
        state,
        agent="collect_context",
        status="ok",
        summary=(
            f"Prepared notes for {len(state['watchlist'])} symbols and "
            f"{len(state['news_items'])} news items."
        ),
    )
    return state


def supervisor_plan_node(state: ResearchState) -> ResearchState:
    prompt = SUPERVISOR_PLAN_USER_TEMPLATE.format(
        watchlist_json=_json_dumps(state["watchlist"]),
        market_snapshot_json=_json_dumps(state["market_snapshot"]),
        news_items_json=_json_dumps(state["news_items"]),
    )
    parsed = _invoke_json_agent(
        state,
        agent="supervisor_plan",
        schema=SupervisorPlan,
        system_prompt=SUPERVISOR_PLAN_SYSTEM_PROMPT,
        user_prompt=prompt,
    )
    if parsed is None:
        parsed = _fallback_supervisor_plan(state)
        _append_trace(
            state,
            agent="supervisor_plan",
            status="fallback",
            summary="Used deterministic supervisor plan.",
        )
    state["supervisor_plan"] = parsed.model_dump()
    return state


def market_regime_agent_node(state: ResearchState) -> ResearchState:
    prompt = MARKET_REGIME_USER_TEMPLATE.format(
        supervisor_plan_json=_json_dumps(state.get("supervisor_plan", {})),
        market_snapshot_json=_json_dumps(state["market_snapshot"]),
    )
    parsed = _invoke_json_agent(
        state,
        agent="market_regime_agent",
        schema=MarketRegimeReport,
        system_prompt=MARKET_REGIME_SYSTEM_PROMPT,
        user_prompt=prompt,
    )
    if parsed is None:
        parsed = _fallback_market_regime_report(state)
        _append_trace(
            state,
            agent="market_regime_agent",
            status="fallback",
            summary="Used deterministic SPY/MA200 regime fallback.",
        )
    state["market_regime_report"] = parsed.model_dump()
    return state


def news_event_agent_node(state: ResearchState) -> ResearchState:
    prompt = NEWS_EVENT_USER_TEMPLATE.format(notes=state["raw_research_notes"])
    parsed = _invoke_json_agent(
        state,
        agent="news_event_agent",
        schema=ExtractedEvents,
        system_prompt=NEWS_EVENT_SYSTEM_PROMPT,
        user_prompt=prompt,
    )
    if parsed is None:
        parsed = ExtractedEvents(events=[])
    state["news_events"] = [event.model_dump() for event in parsed.events]
    return state


def risk_agent_node(state: ResearchState) -> ResearchState:
    prompt = RISK_AGENT_USER_TEMPLATE.format(
        supervisor_plan_json=_json_dumps(state.get("supervisor_plan", {})),
        market_regime_report_json=_json_dumps(state.get("market_regime_report", {})),
        events_json=_json_dumps(state.get("news_events", [])),
    )
    parsed = _invoke_json_agent(
        state,
        agent="risk_agent",
        schema=RiskAssessment,
        system_prompt=RISK_AGENT_SYSTEM_PROMPT,
        user_prompt=prompt,
    )
    if parsed is None:
        parsed = _fallback_risk_assessment(state)
        _append_trace(
            state,
            agent="risk_agent",
            status="fallback",
            summary="Used deterministic risk aggregation fallback.",
        )
    state["risk_assessment"] = parsed.model_dump()
    return state


def extract_events_node(state: ResearchState) -> ResearchState:
    settings = get_settings()
    state["model_name"] = settings.llm_model
    llm = build_chat_model(json_mode=True, temperature=0.0, settings=settings)
    prompt = EVENT_EXTRACTION_USER_TEMPLATE.format(notes=state["raw_research_notes"])

    try:
        response = llm.invoke(
            [
                ("system", EVENT_EXTRACTION_SYSTEM_PROMPT),
                ("user", prompt),
            ]
        )
        parsed = ExtractedEvents.model_validate_json(str(response.content))
        state["events"] = [event.model_dump() for event in parsed.events]
    except Exception as exc:
        state["errors"].append(f"extract_events_failed: {exc}")
        state["events"] = []
    return state


def supervisor_synthesis_node(state: ResearchState) -> ResearchState:
    risk_assessment = RiskAssessment.model_validate(state.get("risk_assessment") or {})
    events: list[StructuredEvent] = []
    for raw_event in state.get("news_events", []):
        try:
            events.append(StructuredEvent.model_validate(raw_event))
        except Exception as exc:
            state["errors"].append(f"supervisor_synthesis_invalid_event: {exc}")

    if risk_assessment.risk_flags or risk_assessment.overall_risk_level in {
        "medium",
        "high",
        "unknown",
    }:
        summary = "; ".join(risk_assessment.notes[:3]) or (
            f"Risk agent assessed overall risk as {risk_assessment.overall_risk_level}."
        )
        events.append(
            StructuredEvent(
                symbol=None,
                event_type="macro",
                direction="neutral",
                confidence=risk_assessment.confidence,
                risk_flags=risk_assessment.risk_flags,
                summary=summary,
                sources=["agent:risk_agent", "agent:market_regime_agent"],
            )
        )

    deduped: list[StructuredEvent] = []
    seen: set[tuple[str | None, str, str]] = set()
    for event in events:
        if event.confidence < 0.4:
            event.direction = "neutral"
            if "low_confidence" not in event.risk_flags:
                event.risk_flags.append("low_confidence")
        event.risk_flags = sorted(set(event.risk_flags))
        key = (event.symbol, event.event_type, event.summary[:120])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(event)

    state["events"] = [event.model_dump() for event in deduped]
    _append_trace(
        state,
        agent="supervisor_synthesis",
        status="ok",
        summary=f"Synthesized {len(state['events'])} final events.",
    )
    return state


def event_materiality_agent_node(state: ResearchState) -> ResearchState:
    prompt = EVENT_MATERIALITY_USER_TEMPLATE.format(
        watchlist_json=_json_dumps(state["watchlist"]),
        market_snapshot_json=_json_dumps(state["market_snapshot"]),
        events_json=_json_dumps(state.get("events", [])),
    )
    parsed = _invoke_json_agent(
        state,
        agent="event_materiality_agent",
        schema=EventMaterialityAssessment,
        system_prompt=EVENT_MATERIALITY_SYSTEM_PROMPT,
        user_prompt=prompt,
    )
    if parsed is None:
        parsed = _fallback_event_materiality(state)
        _append_trace(
            state,
            agent="event_materiality_agent",
            status="fallback",
            summary="Used deterministic materiality scoring.",
        )
    state["event_materiality"] = [event.model_dump() for event in parsed.events]
    return state


def research_dossier_agent_node(state: ResearchState) -> ResearchState:
    prompt = RESEARCH_DOSSIER_USER_TEMPLATE.format(
        watchlist_json=_json_dumps(state["watchlist"]),
        market_snapshot_json=_json_dumps(state["market_snapshot"]),
        events_json=_json_dumps(state.get("events", [])),
        materiality_json=_json_dumps(state.get("event_materiality", [])),
        news_items_json=_json_dumps(state.get("news_items", [])),
    )
    parsed = _invoke_json_agent(
        state,
        agent="research_dossier_agent",
        schema=EventResearchDossiers,
        system_prompt=RESEARCH_DOSSIER_SYSTEM_PROMPT,
        user_prompt=prompt,
        temperature=0.05,
    )
    if parsed is None:
        parsed = _fallback_research_dossiers(state)
        _append_trace(
            state,
            agent="research_dossier_agent",
            status="fallback",
            summary="Used deterministic dossier fallback.",
        )
    state["research_dossiers"] = [dossier.model_dump() for dossier in parsed.dossiers]
    return state


def guardrail_node(state: ResearchState) -> ResearchState:
    filtered = []
    for raw_event in state["events"]:
        event = StructuredEvent.model_validate(raw_event)
        if event.confidence < 0.4:
            event.direction = "neutral"
            if "low_confidence" not in event.risk_flags:
                event.risk_flags.append("low_confidence")
        filtered.append(event.model_dump())
    state["events"] = filtered
    return state


def report_agent_node(state: ResearchState) -> ResearchState:
    llm = build_chat_model(json_mode=False, temperature=0.2)
    events_json = json.dumps(state["events"], ensure_ascii=False, indent=2, default=str)
    market_snapshot_json = json.dumps(
        state["market_snapshot"],
        ensure_ascii=False,
        indent=2,
        default=str,
    )
    prompt = REPORT_AGENT_USER_TEMPLATE.format(
        watchlist_json=_json_dumps(state["watchlist"]),
        market_regime_report_json=_json_dumps(state.get("market_regime_report", {})),
        risk_assessment_json=_json_dumps(state.get("risk_assessment", {})),
        events_json=events_json,
        event_materiality_json=_json_dumps(state.get("event_materiality", [])),
        research_dossiers_json=_json_dumps(state.get("research_dossiers", [])),
        market_snapshot_guardrails_json=_json_dumps(
            _market_snapshot_guardrails(state["market_snapshot"])
        ),
        market_snapshot_json=market_snapshot_json,
    )

    try:
        response = llm.invoke(
            [
                ("system", REPORT_AGENT_SYSTEM_PROMPT),
                ("user", prompt),
            ]
        )
        state["daily_summary"] = str(response.content)
        _append_trace(
            state,
            agent="report_agent",
            status="ok",
            summary="Generated Chinese research summary.",
        )
    except Exception as exc:
        state["errors"].append(f"report_agent_failed: {exc}")
        state["daily_summary"] = ""
        _append_trace(state, agent="report_agent", status="error", summary=str(exc))
    return state


def summarize_node(state: ResearchState) -> ResearchState:
    return report_agent_node(state)
