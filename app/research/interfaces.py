from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class ResearchCycleInput:
    """Point-in-time research input shared by live and backtest runners."""

    cycle_id: str
    as_of: datetime
    watchlist: list[str]
    market_snapshot: dict[str, Any]
    news_items: list[dict[str, Any]] = field(default_factory=list)
    fundamental_snapshots: list[dict[str, Any]] = field(default_factory=list)
    catalyst_events: list[dict[str, Any]] = field(default_factory=list)
    source_audit: list[dict[str, Any]] = field(default_factory=list)
    source_audit_summary: dict[str, Any] = field(default_factory=dict)
    mode: str = "backtest"

    def to_context(self) -> dict[str, Any]:
        return {
            "cycle_id": self.cycle_id,
            "as_of": self.as_of.isoformat(),
            "watchlist": self.watchlist,
            "market_snapshot": self.market_snapshot,
            "news_items": self.news_items,
            "fundamental_snapshots": self.fundamental_snapshots,
            "catalyst_events": self.catalyst_events,
            "source_audit": self.source_audit,
            "source_audit_summary": self.source_audit_summary,
            "mode": self.mode,
        }


@dataclass(frozen=True)
class ResearchCycleOutput:
    """Normalized research output consumed by execution, reports, and backtests."""

    cycle_id: str
    as_of: datetime
    daily_summary: str
    events: list[dict[str, Any]]
    signals: list[dict[str, Any]]
    targets: list[dict[str, Any]]
    technical_analysis: dict[str, Any]
    structured_report: dict[str, Any]
    validation: dict[str, Any]
    errors: list[str] = field(default_factory=list)
    metadata_json: dict[str, Any] = field(default_factory=dict)

    def to_context(self) -> dict[str, Any]:
        return {
            "cycle_id": self.cycle_id,
            "as_of": self.as_of.isoformat(),
            "daily_summary": self.daily_summary,
            "events": self.events,
            "signals": self.signals,
            "targets": self.targets,
            "technical_analysis": self.technical_analysis,
            "structured_report": self.structured_report,
            "validation": self.validation,
            "errors": self.errors,
            "metadata_json": self.metadata_json,
        }


class ResearchCycleRunner(Protocol):
    def run_cycle(self, research_input: ResearchCycleInput) -> ResearchCycleOutput:
        """Run one point-in-time research cycle."""
