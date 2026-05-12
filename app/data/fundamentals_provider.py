from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from app.config.settings import Settings


class FundamentalsProviderProtocol(Protocol):
    provider_name: str

    def get_snapshots(self, symbols: list[str]) -> list[dict[str, Any]]:
        """Return normalized fundamental snapshots for symbols."""


class DisabledFundamentalsProvider:
    provider_name = "disabled"

    def get_snapshots(self, symbols: list[str]) -> list[dict[str, Any]]:
        return [
            _snapshot(symbol=symbol, provider=self.provider_name, status="disabled")
            for symbol in symbols
        ]


class MockFundamentalsProvider:
    provider_name = "mock"

    def get_snapshots(self, symbols: list[str]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for index, symbol in enumerate(symbols):
            rows.append(
                _snapshot(
                    symbol=symbol,
                    provider=self.provider_name,
                    status="mock",
                    financials_json={
                        "revenue_growth_yoy": round(0.03 + index * 0.01, 4),
                        "gross_margin": round(0.42 + index * 0.02, 4),
                        "free_cash_flow_margin": round(0.18 + index * 0.01, 4),
                    },
                    ratios_json={
                        "pe": round(19.0 + index * 3.5, 2),
                        "ev_to_sales": round(4.0 + index * 0.8, 2),
                        "net_debt_to_ebitda": round(0.5 + index * 0.2, 2),
                    },
                )
            )
        return rows


class FMPFundamentalsProvider:
    provider_name = "fmp"

    def __init__(self, *, api_key: str | None, base_url: str, timeout_seconds: float):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def get_snapshots(self, symbols: list[str]) -> list[dict[str, Any]]:
        if not self.api_key:
            return [
                _snapshot(symbol=symbol, provider=self.provider_name, status="missing_key")
                for symbol in symbols
            ]
        rows: list[dict[str, Any]] = []
        with httpx.Client(timeout=self.timeout_seconds) as client:
            for symbol in symbols:
                rows.append(self._get_symbol_snapshot(client=client, symbol=symbol))
        return rows

    def _get_symbol_snapshot(self, *, client: httpx.Client, symbol: str) -> dict[str, Any]:
        try:
            profile = self._get_json(client, f"/profile?symbol={symbol}")
            ratios = self._get_json(client, f"/ratios-ttm?symbol={symbol}")
            quote = self._get_json(client, f"/quote?symbol={symbol}")
        except Exception as exc:
            return _snapshot(
                symbol=symbol,
                provider=self.provider_name,
                status="error",
                raw_json={"error": str(exc)},
            )
        return _snapshot(
            symbol=symbol,
            provider=self.provider_name,
            status="ok",
            financials_json={
                "profile": _first(profile),
                "quote": _first(quote),
            },
            ratios_json=_first(ratios),
            raw_json={"profile": profile, "ratios": ratios, "quote": quote},
        )

    def _get_json(self, client: httpx.Client, path: str) -> Any:
        separator = "&" if "?" in path else "?"
        response = client.get(f"{self.base_url}{path}{separator}apikey={self.api_key}")
        response.raise_for_status()
        return response.json()


def build_fundamentals_provider(settings: Settings) -> FundamentalsProviderProtocol:
    if settings.fundamentals_provider_mode == "disabled":
        return DisabledFundamentalsProvider()
    if settings.fundamentals_provider_mode == "fmp":
        return FMPFundamentalsProvider(
            api_key=(
                settings.fmp_api_key.get_secret_value()
                if settings.fmp_api_key is not None
                else None
            ),
            base_url=settings.fmp_base_url,
            timeout_seconds=settings.news_http_timeout_seconds,
        )
    return MockFundamentalsProvider()


def _snapshot(
    *,
    symbol: str,
    provider: str,
    status: str,
    financials_json: dict[str, Any] | None = None,
    ratios_json: dict[str, Any] | None = None,
    raw_json: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "symbol": symbol.upper(),
        "provider": provider,
        "status": status,
        "as_of": datetime.now(UTC).isoformat(),
        "financials_json": financials_json or {},
        "ratios_json": ratios_json or {},
        "raw_json": raw_json or {},
    }


def _first(value: Any) -> Any:
    if isinstance(value, list) and value:
        return value[0]
    return value if isinstance(value, dict) else {}
