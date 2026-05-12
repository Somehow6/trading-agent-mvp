from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class NewsItem(BaseModel):
    symbol: str | None = None
    title: str
    source: str
    url: str | None = None
    published_at: str | None = None
    text: str | None = None


class StructuredEvent(BaseModel):
    symbol: str | None = None
    event_type: Literal[
        "earnings",
        "macro",
        "regulation",
        "product",
        "lawsuit",
        "analyst_rating",
        "market_move",
        "other",
    ]
    direction: Literal["bullish", "bearish", "neutral"]
    confidence: float = Field(ge=0.0, le=1.0)
    risk_flags: list[str] = Field(default_factory=list)
    summary: str = Field(min_length=1)
    sources: list[str] = Field(default_factory=list)


class ExtractedEvents(BaseModel):
    events: list[StructuredEvent] = Field(default_factory=list)


class EventMateriality(BaseModel):
    event_index: int = Field(ge=1)
    symbol: str | None = None
    materiality_level: Literal["low", "medium", "high", "critical"] = "low"
    materiality_score: float = Field(default=0.0, ge=0.0, le=1.0)
    should_expand: bool = False
    rationale: list[str] = Field(default_factory=list)
    research_questions: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)


class EventMaterialityAssessment(BaseModel):
    events: list[EventMateriality] = Field(default_factory=list)


class ResearchClaim(BaseModel):
    claim: str = Field(min_length=1)
    support: Literal["confirmed", "partial", "conflicting", "weak", "unverified"] = "weak"
    source_urls: list[str] = Field(default_factory=list)
    source_quality: Literal[
        "official",
        "primary",
        "reputable_media",
        "market_data",
        "aggregator",
        "weak",
        "unknown",
    ] = "unknown"
    implication: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class EventResearchDossier(BaseModel):
    event_index: int = Field(ge=1)
    symbol: str | None = None
    event_summary: str = ""
    materiality_level: Literal["low", "medium", "high", "critical"] = "low"
    materiality_score: float = Field(default=0.0, ge=0.0, le=1.0)
    report_priority: Literal["core", "supporting", "monitor", "exclude"] = "monitor"
    corroboration_status: Literal[
        "confirmed",
        "partially_confirmed",
        "conflicting",
        "single_source",
        "insufficient",
    ] = "insufficient"
    source_mix: list[str] = Field(default_factory=list)
    research_questions: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    claims: list[ResearchClaim] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    data_gaps: list[str] = Field(default_factory=list)
    one_line_assessment: str = ""


class EventResearchDossiers(BaseModel):
    dossiers: list[EventResearchDossier] = Field(default_factory=list)


class SupervisorPlan(BaseModel):
    objective: str = "Extract market-relevant events and summarize risk."
    agents: list[str] = Field(default_factory=list)
    focus_symbols: list[str] = Field(default_factory=list)
    risk_questions: list[str] = Field(default_factory=list)


class MarketRegimeReport(BaseModel):
    regime: Literal["risk_on", "risk_off", "mixed", "unknown"] = "unknown"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    observations: list[str] = Field(default_factory=list)
    risk_flags: list[str] = Field(default_factory=list)


class RiskAssessment(BaseModel):
    overall_risk_level: Literal["low", "medium", "high", "unknown"] = "unknown"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    risk_flags: list[str] = Field(default_factory=list)
    exposure_modifier: float = Field(default=1.0, ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)


class ResearchResult(BaseModel):
    events: list[StructuredEvent] = Field(default_factory=list)
    daily_summary: str = ""
    errors: list[str] = Field(default_factory=list)
