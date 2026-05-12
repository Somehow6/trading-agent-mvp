from __future__ import annotations

from typing import NotRequired, TypedDict


class ResearchState(TypedDict):
    watchlist: list[str]
    market_snapshot: dict
    news_items: list[dict]
    as_of: str
    raw_research_notes: str
    events: list[dict]
    daily_summary: str
    errors: list[str]
    model_name: str
    supervisor_plan: NotRequired[dict]
    market_regime_report: NotRequired[dict]
    news_events: NotRequired[list[dict]]
    risk_assessment: NotRequired[dict]
    event_materiality: NotRequired[list[dict]]
    research_dossiers: NotRequired[list[dict]]
    agent_trace: NotRequired[list[dict]]
