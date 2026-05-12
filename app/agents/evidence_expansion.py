from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil
from typing import Any

import httpx

from app.config.settings import Settings, get_settings
from app.data.news_provider import (
    SYMBOL_NEWSAPI_ALIASES,
    NewsProviderConfig,
    domain_from_url,
    is_blocked_news_url,
    isoformat_or_none,
    normalize_title,
    normalize_url,
    parse_datetime,
    redact_sensitive_text,
    secret_text,
    truncate_text,
    utc_now,
)

LOW_VALUE_DEEP_DOMAINS = {
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "msn.com",
}


@dataclass
class EvidenceExpansionResult:
    items: list[dict[str, Any]] = field(default_factory=list)
    queries: list[dict[str, Any]] = field(default_factory=list)
    audit: dict[str, Any] = field(default_factory=dict)


class EventEvidenceExpander:
    """Fetch targeted evidence for events that passed materiality review."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
    ):
        self.settings = settings or get_settings()
        self.config = NewsProviderConfig.from_settings(self.settings)
        self.api_key = secret_text(self.settings.tavily_api_key)
        self.http_client = http_client or httpx.Client(timeout=self.config.timeout_seconds)

    @property
    def search_url(self) -> str:
        return f"{self.config.tavily_base_url}/search"

    @property
    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def expand(
        self,
        *,
        events: list[dict[str, Any]],
        materiality: list[dict[str, Any]],
        max_events: int = 3,
        max_queries_per_event: int = 3,
    ) -> EvidenceExpansionResult:
        material_events = [
            item
            for item in materiality
            if item.get("should_expand")
            and str(item.get("materiality_level")) in {"high", "critical"}
        ]
        material_events = sorted(
            material_events,
            key=lambda item: float(item.get("materiality_score") or 0.0),
            reverse=True,
        )[:max_events]
        if not material_events:
            return EvidenceExpansionResult(
                audit={
                    "source": "tavily_deep",
                    "status": "skipped",
                    "enabled": True,
                    "configured": bool(self.api_key),
                    "fetched_items": 0,
                    "selected_items": 0,
                    "error": None,
                }
            )
        if not self.api_key:
            return EvidenceExpansionResult(
                audit={
                    "source": "tavily_deep",
                    "status": "missing_key",
                    "enabled": True,
                    "configured": False,
                    "fetched_items": 0,
                    "selected_items": 0,
                    "error": None,
                }
            )

        items: list[dict[str, Any]] = []
        query_records: list[dict[str, Any]] = []
        errors: list[str] = []
        for material_event in material_events:
            event_index = int(material_event.get("event_index") or 0)
            event = events[event_index - 1] if 0 < event_index <= len(events) else {}
            queries = self._queries_for_event(event, material_event)[:max_queries_per_event]
            for query in queries:
                query_records.append(
                    {
                        "event_index": event_index,
                        "symbol": material_event.get("symbol") or event.get("symbol"),
                        "query": query,
                    }
                )
                try:
                    items.extend(
                        self._search_query(
                            query=query,
                            event=event,
                            material_event=material_event,
                        )
                    )
                except Exception as exc:
                    errors.append(redact_sensitive_text(str(exc)) or str(exc))

        return EvidenceExpansionResult(
            items=items,
            queries=query_records,
            audit={
                "source": "tavily_deep",
                "status": "ok" if not errors else "partial",
                "enabled": True,
                "configured": True,
                "fetched_items": len(items),
                "selected_items": len(items),
                "error": "; ".join(errors[:3]) if errors else None,
            },
        )

    def discover_watchlist(
        self,
        *,
        watchlist: list[str],
        max_results_per_symbol: int = 3,
    ) -> EvidenceExpansionResult:
        if not self.api_key:
            return EvidenceExpansionResult(
                audit={
                    "source": "tavily_discovery",
                    "status": "missing_key",
                    "enabled": True,
                    "configured": False,
                    "fetched_items": 0,
                    "selected_items": 0,
                    "error": None,
                }
            )

        items: list[dict[str, Any]] = []
        query_records: list[dict[str, Any]] = []
        errors: list[str] = []
        for symbol in watchlist:
            query = self._discovery_query_for_symbol(symbol)
            query_records.append({"symbol": symbol, "query": query})
            try:
                items.extend(
                    self._search_query(
                        query=query,
                        event={"symbol": symbol},
                        material_event={
                            "event_index": None,
                            "symbol": symbol,
                            "materiality_level": "discovery",
                        },
                        max_results=max_results_per_symbol,
                    )
                )
            except Exception as exc:
                errors.append(redact_sensitive_text(str(exc)) or str(exc))

        for item in items:
            raw_json = item.get("raw_json")
            if isinstance(raw_json, dict):
                raw_json["provider"] = "tavily_discovery"
                raw_json["discovery"] = True

        return EvidenceExpansionResult(
            items=items,
            queries=query_records,
            audit={
                "source": "tavily_discovery",
                "status": "ok" if not errors else "partial",
                "enabled": True,
                "configured": True,
                "fetched_items": len(items),
                "selected_items": len(items),
                "error": "; ".join(errors[:3]) if errors else None,
            },
        )

    def _queries_for_event(
        self,
        event: dict[str, Any],
        material_event: dict[str, Any],
    ) -> list[str]:
        queries = [
            str(query).strip()
            for query in material_event.get("search_queries", [])
            if str(query).strip()
        ]
        if queries:
            return queries

        symbol = str(material_event.get("symbol") or event.get("symbol") or "").strip()
        summary_terms = " ".join(str(event.get("summary") or "").split()[:14])
        base = f"{symbol} {summary_terms}".strip()
        return [
            f"{base} official announcement SEC filing",
            f"{base} Reuters Bloomberg Wall Street Journal",
            f"{base} analyst reaction business impact",
        ]

    def _search_query(
        self,
        *,
        query: str,
        event: dict[str, Any],
        material_event: dict[str, Any],
        max_results: int | None = None,
    ) -> list[dict[str, Any]]:
        days = max(3, ceil(self.config.lookback_hours / 24))
        response = self.http_client.post(
            self.search_url,
            headers=self.headers,
            json={
                "query": query,
                "topic": self.config.tavily_topic,
                "search_depth": "advanced",
                "max_results": max_results or max(2, self.config.tavily_max_results_per_query),
                "days": days,
                "include_answer": False,
                "include_raw_content": (
                    "markdown" if self.config.tavily_include_raw_content else False
                ),
                "include_favicon": True,
            },
        )
        response.raise_for_status()
        payload = response.json()
        now = utc_now()
        fetched: list[dict[str, Any]] = []
        for row in payload.get("results", []):
            title = normalize_title(row.get("title"))
            url = normalize_url(row.get("url"))
            if not title or not url:
                continue
            if not self._is_acceptable_result(title=title, url=url):
                continue
            published_at = isoformat_or_none(
                row.get("published_date") or row.get("published_at") or row.get("published")
            )
            published_dt = parse_datetime(published_at)
            if published_dt and published_dt > now:
                continue
            raw_content = truncate_text(row.get("raw_content"), self.config.raw_content_max_chars)
            content = row.get("content")
            raw_json = dict(row)
            raw_json.update(
                {
                    "provider": "tavily_deep",
                    "query": query,
                    "usage": payload.get("usage", {}),
                    "deep_event_index": material_event.get("event_index"),
                    "deep_event_materiality": material_event,
                }
            )
            if raw_content is not None:
                raw_json["raw_content"] = raw_content
            fetched.append(
                {
                    "symbol": material_event.get("symbol") or event.get("symbol"),
                    "title": title,
                    "source": f"tavily:{domain_from_url(url)}"[:128],
                    "url": url,
                    "published_at": published_at,
                    "text": truncate_text(content or raw_content, 1800),
                    "raw_json": raw_json,
                }
            )
        return fetched

    def _discovery_query_for_symbol(self, symbol: str) -> str:
        aliases = SYMBOL_NEWSAPI_ALIASES.get(symbol.upper(), [symbol.upper()])
        alias_terms = " OR ".join(f'"{alias}"' for alias in aliases[:3])
        strategic_terms = (
            "market-moving material news earnings guidance revenue margin AI "
            "supply chain chip foundry TSMC Intel regulation antitrust SEC filing "
            "analyst rating Reuters Bloomberg CNBC The Verge"
        )
        return f"latest {alias_terms} {strategic_terms}"

    def _is_acceptable_result(self, *, title: str, url: str) -> bool:
        if is_blocked_news_url(url):
            return False
        domain = domain_from_url(url)
        if domain in LOW_VALUE_DEEP_DOMAINS:
            return False
        lowered_title = title.lower()
        if lowered_title in {"instagram", "facebook"}:
            return False
        if lowered_title.startswith("financial analysis for "):
            return False
        return True
