from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

import httpx

from app.config.settings import Settings


class CatalystProviderProtocol(Protocol):
    provider_name: str

    def get_events(self, symbols: list[str]) -> list[dict[str, Any]]:
        """Return normalized upcoming catalyst events."""


class DisabledCatalystProvider:
    provider_name = "disabled"

    def get_events(self, symbols: list[str]) -> list[dict[str, Any]]:
        return []


class MockCatalystProvider:
    provider_name = "mock"

    def get_events(self, symbols: list[str]) -> list[dict[str, Any]]:
        today = datetime.now(UTC).date()
        events: list[dict[str, Any]] = []
        for index, symbol in enumerate(symbols):
            if symbol in {"SPY", "QQQ"}:
                events.append(
                    _event(
                        symbol=symbol,
                        event_type="macro_watch",
                        event_date=today + timedelta(days=1 + index),
                        title=f"{symbol} index risk watch",
                        source=self.provider_name,
                        importance="medium",
                    )
                )
            else:
                events.append(
                    _event(
                        symbol=symbol,
                        event_type="earnings_window",
                        event_date=today + timedelta(days=7 + index),
                        title=f"{symbol} next earnings window placeholder",
                        source=self.provider_name,
                        importance="medium",
                    )
                )
        return events


class FMPCatalystProvider:
    provider_name = "fmp"

    def __init__(self, *, api_key: str | None, base_url: str, timeout_seconds: float):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def get_events(self, symbols: list[str]) -> list[dict[str, Any]]:
        if not self.api_key:
            return [
                _event(
                    symbol=symbol,
                    event_type="provider_status",
                    event_date=None,
                    title="FMP catalyst provider missing API key",
                    source=self.provider_name,
                    importance="low",
                    raw_json={"status": "missing_key"},
                )
                for symbol in symbols
            ]
        events: list[dict[str, Any]] = []
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for symbol in symbols:
                events.extend(self._get_symbol_events(client=client, symbol=symbol))
        return events

    def _get_symbol_events(self, *, client: httpx.Client, symbol: str) -> list[dict[str, Any]]:
        try:
            response = client.get(
                f"{self.base_url}/earning-calendar?symbol={symbol}&apikey={self.api_key}"
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            return [
                _event(
                    symbol=symbol,
                    event_type="provider_error",
                    event_date=None,
                    title=f"FMP catalyst fetch failed for {symbol}",
                    source=self.provider_name,
                    importance="low",
                    raw_json={"error": str(exc)},
                )
            ]
        rows = payload if isinstance(payload, list) else []
        normalized: list[dict[str, Any]] = []
        for row in rows[:3]:
            event_date = _parse_date(row.get("date") or row.get("fiscalDateEnding"))
            normalized.append(
                _event(
                    symbol=symbol,
                    event_type="earnings",
                    event_date=event_date,
                    title=f"{symbol} earnings calendar",
                    source=self.provider_name,
                    importance="high",
                    raw_json=row,
                )
            )
        return normalized


def build_catalyst_provider(settings: Settings) -> CatalystProviderProtocol:
    if settings.catalyst_provider_mode == "disabled":
        return DisabledCatalystProvider()
    if settings.catalyst_provider_mode == "fmp":
        return FMPCatalystProvider(
            api_key=(
                settings.fmp_api_key.get_secret_value()
                if settings.fmp_api_key is not None
                else None
            ),
            base_url=settings.fmp_base_url,
            timeout_seconds=settings.news_http_timeout_seconds,
        )
    return MockCatalystProvider()


def _event(
    *,
    symbol: str | None,
    event_type: str,
    event_date: date | None,
    title: str,
    source: str,
    importance: str,
    raw_json: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "symbol": symbol.upper() if symbol else None,
        "event_type": event_type,
        "event_date": event_date,
        "title": title,
        "source": source,
        "importance": importance,
        "raw_json": raw_json or {},
    }


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)).date()
    except ValueError:
        return None
