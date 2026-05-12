from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx

from app.config.settings import Settings
from app.data.news_provider import (
    CompositeNewsProvider,
    FinnhubCompanyNewsProvider,
    FmpNewsProvider,
    FredMacroProvider,
    GdeltDocProvider,
    GuardianContentProvider,
    MockNewsProvider,
    NewsProviderConfig,
    SecEdgarProvider,
    TavilySearchProvider,
    build_news_provider,
    dedupe_and_limit_news_items,
    gdelt_query_for_config,
    make_source_audit_entry,
    score_news_quality,
    tavily_query_for_symbol,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self.payload


class FakeHttpClient:
    def __init__(self, routes: dict[str, object]):
        self.routes = routes
        self.calls = []

    def get(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        for key, payload in self.routes.items():
            if key in url:
                return FakeResponse(payload)
        raise AssertionError(f"Unexpected URL: {url}")

    def post(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        for key, payload in self.routes.items():
            if key in url:
                return FakeResponse(payload)
        raise AssertionError(f"Unexpected URL: {url}")


class FakeFlakyFredHttpClient:
    def __init__(self):
        self.calls = []

    def get(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        series_id = kwargs["params"]["series_id"]
        if series_id == "DGS10":
            request = httpx.Request("GET", url)
            response = httpx.Response(500, request=request, text="server error")
            raise httpx.HTTPStatusError(
                "server error",
                request=request,
                response=response,
            )
        return FakeResponse(
            {
                "observations": [
                    {"date": "2026-05-07", "value": "3.64"},
                    {"date": "2026-05-06", "value": "3.60"},
                ]
            }
        )


class FakeAuditProvider:
    audit_source = "finnhub"

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        return [
            {
                "symbol": "AAPL",
                "title": "Apple earnings guidance improves",
                "source": "finnhub:Reuters",
                "url": "https://example.com/aapl-guidance",
                "published_at": datetime.now(UTC).isoformat(),
                "text": "Apple earnings guidance and revenue improved.",
            }
        ]


class FakeFailingAuditProvider:
    audit_source = "tavily"

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        raise RuntimeError("provider unavailable")


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def test_finnhub_provider_normalizes_company_news() -> None:
    epoch = int(datetime.now(UTC).timestamp())
    client = FakeHttpClient(
        {
            "company-news": [
                {
                    "datetime": epoch,
                    "headline": "Apple reports stronger services revenue",
                    "summary": "Services revenue helped offset hardware softness.",
                    "source": "Reuters",
                    "url": "https://example.com/aapl",
                }
            ]
        }
    )
    provider = FinnhubCompanyNewsProvider(
        api_key="test-token",
        config=NewsProviderConfig(lookback_hours=48, max_items_per_symbol=4),
        http_client=client,
    )

    items = provider.get_recent_news(["AAPL"])

    assert items[0]["symbol"] == "AAPL"
    assert items[0]["source"] == "finnhub:Reuters"
    assert items[0]["title"] == "Apple reports stronger services revenue"
    assert items[0]["url"] == "https://example.com/aapl"


def test_source_audit_entry_redacts_query_api_keys() -> None:
    entry = make_source_audit_entry(
        source="fmp",
        status="failed",
        enabled=True,
        configured=True,
        error="Client error for https://example.com/news?apikey=secret123&limit=40",
    )

    assert "secret123" not in str(entry["error"])
    assert "apikey=[REDACTED]" in str(entry["error"])


def test_dedupe_filters_low_value_social_and_quote_pages() -> None:
    items = [
        {
            "symbol": "AAPL",
            "title": "Financial Analysis for AAPL",
            "source": "tavily:finance.yahoo.com",
            "url": "https://finance.yahoo.com/quote/AAPL/",
            "published_at": now_iso(),
            "text": "Apple stock quote.",
        },
        {
            "symbol": "AAPL",
            "title": "Apple supplier signs major chip foundry agreement",
            "source": "tavily:theverge.com",
            "url": "https://www.theverge.com/apple-chip-foundry",
            "published_at": now_iso(),
            "text": "Apple supply chain chip foundry agreement with market impact.",
        },
    ]

    selected = dedupe_and_limit_news_items(
        items,
        max_items_per_symbol=4,
        config=NewsProviderConfig(),
    )

    assert len(selected) == 1
    assert selected[0]["title"] == "Apple supplier signs major chip foundry agreement"


def test_finnhub_provider_uses_hourly_lookback_not_sec_window() -> None:
    now = datetime.now(UTC)
    fresh_epoch = int((now - timedelta(hours=2)).timestamp())
    stale_epoch = int((now - timedelta(days=10)).timestamp())
    client = FakeHttpClient(
        {
            "company-news": [
                {
                    "datetime": stale_epoch,
                    "headline": "Old Apple item",
                    "summary": "This should be filtered by the normal news window.",
                    "source": "Reuters",
                    "url": "https://example.com/old",
                },
                {
                    "datetime": fresh_epoch,
                    "headline": "Fresh Apple item",
                    "summary": "This should remain.",
                    "source": "Reuters",
                    "url": "https://example.com/fresh",
                },
            ]
        }
    )
    provider = FinnhubCompanyNewsProvider(
        api_key="test-token",
        config=NewsProviderConfig(
            lookback_hours=48,
            sec_lookback_days=45,
            max_items_per_symbol=4,
        ),
        http_client=client,
    )

    items = provider.get_recent_news(["AAPL"])

    assert [item["title"] for item in items] == ["Fresh Apple item"]
    call_params = client.calls[0][1]["params"]
    assert call_params["from"] >= (now - timedelta(days=3)).date().isoformat()
    assert call_params["from"] != (now - timedelta(days=45)).date().isoformat()


def test_newsapi_provider_filters_provider_side_stale_items() -> None:
    now = datetime.now(UTC)
    client = FakeHttpClient(
        {
            "everything": {
                "articles": [
                    {
                        "publishedAt": (now - timedelta(days=8)).isoformat(),
                        "title": "Old Microsoft item",
                        "description": "Old.",
                        "source": {"name": "Example"},
                        "url": "https://example.com/old-msft",
                    },
                    {
                        "publishedAt": (now - timedelta(hours=3)).isoformat(),
                        "title": "Fresh Microsoft item",
                        "description": "Fresh.",
                        "source": {"name": "Example"},
                        "url": "https://example.com/fresh-msft",
                    },
                ]
            }
        }
    )
    from app.data.news_provider import NewsApiProvider

    provider = NewsApiProvider(
        api_key="test-token",
        config=NewsProviderConfig(lookback_hours=48, max_items_per_symbol=4),
        http_client=client,
    )

    items = provider.get_recent_news(["MSFT"])

    assert [item["title"] for item in items] == ["Fresh Microsoft item"]


def test_sec_provider_normalizes_recent_filings() -> None:
    timestamp = now_iso()
    today = timestamp[:10]
    client = FakeHttpClient(
        {
            "company_tickers_exchange": {
                "fields": ["cik", "name", "ticker", "exchange"],
                "data": [[320193, "Apple Inc.", "AAPL", "Nasdaq"]],
            },
            "CIK0000320193": {
                "filings": {
                    "recent": {
                        "form": ["8-K", "S-1"],
                        "accessionNumber": [
                            "0000320193-26-000001",
                            "0000320193-26-000002",
                        ],
                        "filingDate": [today, today],
                        "acceptanceDateTime": [timestamp, timestamp],
                        "primaryDocument": ["aapl-8k.htm", "aapl-s1.htm"],
                        "primaryDocDescription": ["Current report", "Registration"],
                        "reportDate": [today, today],
                        "items": ["2.02", ""],
                    }
                }
            },
        }
    )
    provider = SecEdgarProvider(
        user_agent="TradingAgentMVP test@example.com",
        config=NewsProviderConfig(lookback_hours=48, max_items_per_symbol=4),
        http_client=client,
    )

    items = provider.get_recent_news(["AAPL"])

    assert len(items) == 1
    assert items[0]["source"] == "sec"
    assert items[0]["symbol"] == "AAPL"
    assert "SEC 8-K" in items[0]["title"]
    assert "Archives/edgar/data/320193" in items[0]["url"]


def test_tavily_provider_normalizes_search_results() -> None:
    now = datetime.now(UTC)
    client = FakeHttpClient(
        {
            "/search": {
                "results": [
                    {
                        "title": "NVIDIA AI chip demand lifts semiconductor shares",
                        "url": "https://www.reuters.com/technology/nvidia-ai-chip-demand",
                        "content": "NVIDIA demand supported AI chip stocks.",
                        "raw_content": "NVIDIA demand supported AI chip stocks. " * 20,
                        "published_date": now.isoformat(),
                        "score": 0.88,
                    }
                ],
                "usage": {"credits": 1},
            }
        }
    )
    provider = TavilySearchProvider(
        api_key="test-token",
        config=NewsProviderConfig(lookback_hours=24, max_items_per_symbol=5),
        http_client=client,
    )

    items = provider.get_recent_news(["NVDA"])

    assert len(items) >= 1
    assert items[0]["source"].startswith("tavily:")
    assert items[0]["url"] == "https://www.reuters.com/technology/nvidia-ai-chip-demand"
    assert items[0]["raw_json"]["provider"] == "tavily"
    assert client.calls[0][1]["json"]["include_raw_content"] == "markdown"


def test_gdelt_provider_normalizes_article_list() -> None:
    now = datetime.now(UTC)
    gdelt_date = now.strftime("%Y%m%dT%H%M%SZ")
    client = FakeHttpClient(
        {
            "api/v2/doc/doc": {
                "articles": [
                    {
                        "title": "Oil prices rise as Middle East tensions hit markets",
                        "url": "https://example.com/macro/oil",
                        "domain": "example.com",
                        "seendate": gdelt_date,
                        "sourceCountry": "United States",
                        "language": "English",
                    }
                ]
            }
        }
    )
    provider = GdeltDocProvider(
        config=NewsProviderConfig(gdelt_timespan_hours=24, gdelt_max_records=10),
        http_client=client,
    )

    items = provider.get_recent_news(["SPY", "QQQ"])

    assert len(items) == 1
    assert items[0]["symbol"] is None
    assert items[0]["source"] == "gdelt:example.com"
    assert items[0]["published_at"] == now.replace(microsecond=0).isoformat()
    assert client.calls[0][1]["params"]["mode"] == "artlist"


def test_fmp_provider_normalizes_stock_news_and_profiles() -> None:
    now = datetime.now(UTC)
    client = FakeHttpClient(
        {
            "news/stock-latest": [
                {
                    "symbol": "NVDA",
                    "publishedDate": now.isoformat(),
                    "title": "NVIDIA guidance improves as data center demand rises",
                    "text": "NVIDIA data center demand and guidance improved.",
                    "site": "Reuters",
                    "url": "https://example.com/nvda-guidance",
                }
            ],
            "profile": [
                {
                    "symbol": "NVDA",
                    "companyName": "NVIDIA Corporation",
                    "sector": "Technology",
                    "industry": "Semiconductors",
                    "marketCap": 3_000_000_000_000,
                    "price": 120,
                    "beta": 1.8,
                    "website": "https://www.nvidia.com",
                }
            ],
        }
    )
    provider = FmpNewsProvider(
        api_key="test-token",
        config=NewsProviderConfig(
            lookback_hours=24,
            fmp_enable_profiles=True,
            fmp_stock_news_limit=10,
        ),
        http_client=client,
    )

    items = provider.get_recent_news(["NVDA"])

    assert [item["source"] for item in items] == ["fmp:Reuters", "fmp:profile"]
    assert items[0]["symbol"] == "NVDA"
    assert "Semiconductors" in items[1]["text"]


def test_fred_provider_builds_macro_snapshot() -> None:
    client = FakeHttpClient(
        {
            "series/observations": {
                "observations": [
                    {"date": "2026-05-07", "value": "4.15"},
                    {"date": "2026-05-06", "value": "4.10"},
                ]
            }
        }
    )
    provider = FredMacroProvider(
        api_key="test-token",
        config=NewsProviderConfig(fred_series=("DGS10",)),
        http_client=client,
    )

    items = provider.get_recent_news(["SPY"])

    assert len(items) == 1
    assert items[0]["source"] == "fred"
    assert "10-Year Treasury yield" in items[0]["text"]
    assert items[0]["raw_json"]["series"][0]["delta"] == 0.05


def test_fred_provider_skips_failed_series() -> None:
    provider = FredMacroProvider(
        api_key="test-token",
        config=NewsProviderConfig(fred_series=("DGS10", "FEDFUNDS")),
        http_client=FakeFlakyFredHttpClient(),
    )

    items = provider.get_recent_news(["SPY"])

    assert len(items) == 1
    assert items[0]["raw_json"]["series"][0]["series_id"] == "FEDFUNDS"


def test_guardian_provider_normalizes_full_text_articles() -> None:
    now = datetime.now(UTC)
    client = FakeHttpClient(
        {
            "/search": {
                "response": {
                    "results": [
                        {
                            "sectionName": "Business",
                            "webTitle": "AI chip supply chain pressure hits markets",
                            "webUrl": "https://www.theguardian.com/business/ai-chip",
                            "webPublicationDate": now.isoformat(),
                            "fields": {
                                "headline": "AI chip supply chain pressure hits markets",
                                "trailText": "Semiconductor supply chain pressure moved markets.",
                                "bodyText": "Semiconductor supply chain pressure moved markets. "
                                * 20,
                                "wordcount": "240",
                            },
                        }
                    ]
                }
            }
        }
    )
    provider = GuardianContentProvider(
        api_key="test-token",
        config=NewsProviderConfig(
            lookback_hours=24,
            research_topics=("semiconductor", "supply chain"),
            guardian_page_size=5,
        ),
        http_client=client,
    )

    items = provider.get_recent_news(["NVDA"])

    assert len(items) == 1
    assert items[0]["source"] == "guardian:Business"
    assert items[0]["raw_json"]["provider"] == "guardian"
    assert "raw_content" in items[0]["raw_json"]
    assert client.calls[0][1]["params"]["show-fields"].startswith("headline")


def test_dedupe_and_limit_news_items() -> None:
    items = [
        {
            "symbol": "NVDA",
            "title": "NVIDIA launches product",
            "source": "newsapi",
            "url": "https://example.com/1",
            "published_at": "2026-05-06T10:00:00+00:00",
        },
        {
            "symbol": "NVDA",
            "title": "NVIDIA duplicate",
            "source": "finnhub",
            "url": "https://example.com/1",
            "published_at": "2026-05-06T11:00:00+00:00",
        },
        {
            "symbol": "NVDA",
            "title": "NVIDIA reports earnings",
            "source": "sec",
            "url": "https://example.com/2",
            "published_at": "2026-05-06T09:00:00+00:00",
        },
        {
            "symbol": "NVDA",
            "title": "Blocked consent page",
            "source": "newsapi",
            "url": "https://consent.yahoo.com/v2/collectConsent?sessionId=abc",
            "published_at": "2026-05-06T12:00:00+00:00",
        },
    ]

    result = dedupe_and_limit_news_items(items, max_items_per_symbol=1)

    assert len(result) == 1
    assert result[0]["title"] == "NVIDIA reports earnings"
    assert result[0]["raw_json"]["_quality"]["source_score"] >= 0.9


def test_dedupe_filters_symbol_irrelevant_items() -> None:
    items = [
        {
            "symbol": "AAPL",
            "title": "toss-browser-bridge added to PyPI",
            "source": "newsapi:Pypi.org",
            "url": "https://pypi.org/project/toss-browser-bridge/",
            "published_at": "2026-05-06T12:00:00+00:00",
            "text": "Unofficial read-only browser bridge for Toss Securities web.",
        },
        {
            "symbol": "AAPL",
            "title": "Apple explores new chip suppliers",
            "source": "finnhub:Yahoo",
            "url": "https://example.com/apple-chip-suppliers",
            "published_at": "2026-05-06T12:05:00+00:00",
            "text": "Apple is reviewing chip supply chain risk.",
        },
        {
            "symbol": "SPY",
            "title": "Corporate training app launches",
            "source": "newsapi:Example",
            "url": "https://example.com/corporate-training",
            "published_at": "2026-05-06T12:10:00+00:00",
            "text": "This contains corporate, but should not match by substring.",
        },
    ]

    result = dedupe_and_limit_news_items(items, max_items_per_symbol=4)

    assert [item["title"] for item in result] == ["Apple explores new chip suppliers"]


def test_dedupe_filters_irrelevant_global_items() -> None:
    items = [
        {
            "symbol": None,
            "title": "What are the most AI-proof jobs?",
            "source": "gdelt:localtv.example",
            "url": "https://example.com/ai-proof-jobs",
            "published_at": "2026-05-07T12:00:00+00:00",
            "text": "Local employment feature.",
        },
        {
            "symbol": None,
            "title": "Crude oil rises as Middle East tensions hit markets",
            "source": "gdelt:marketpulse.example",
            "url": "https://example.com/crude-oil-middle-east",
            "published_at": "2026-05-07T12:05:00+00:00",
            "text": "Oil and Middle East tensions moved global risk assets.",
        },
    ]

    result = dedupe_and_limit_news_items(items, max_items_per_symbol=4)

    assert [item["title"] for item in result] == [
        "Crude oil rises as Middle East tensions hit markets"
    ]


def test_research_topics_drive_global_filtering() -> None:
    config = NewsProviderConfig(
        research_topics=("semiconductor", "advanced packaging"),
        market_impact_terms=("earnings", "guidance", "supply chain"),
    )
    items = [
        {
            "symbol": None,
            "title": "Crude oil rises as Middle East tensions hit markets",
            "source": "gdelt:marketpulse.example",
            "url": "https://example.com/crude-oil-middle-east",
            "published_at": "2026-05-07T12:05:00+00:00",
            "text": "Oil and Middle East tensions moved global risk assets.",
        },
        {
            "symbol": None,
            "title": "Semiconductor guidance improves on advanced packaging demand",
            "source": "gdelt:reuters.example",
            "url": "https://example.com/semiconductor-guidance",
            "published_at": "2026-05-07T12:10:00+00:00",
            "text": "Semiconductor supply chain and advanced packaging demand improved.",
        },
    ]

    result = dedupe_and_limit_news_items(items, max_items_per_symbol=4, config=config)

    assert [item["title"] for item in result] == [
        "Semiconductor guidance improves on advanced packaging demand"
    ]


def test_research_topics_drive_tavily_and_gdelt_queries() -> None:
    config = NewsProviderConfig(
        research_topics=("semiconductor", "HBM", "advanced packaging"),
        market_impact_terms=("earnings", "guidance"),
    )

    tavily_query = tavily_query_for_symbol("NVDA", config=config)
    gdelt_query = gdelt_query_for_config(config, ["NVDA", "AMD"])

    assert "advanced packaging" in tavily_query
    assert '"advanced packaging"' in gdelt_query
    assert "NVDA" in gdelt_query


def test_dedupe_adds_quality_metadata_and_prefers_better_source() -> None:
    now = datetime.now(UTC)
    items = [
        {
            "symbol": "NVDA",
            "title": "NVIDIA AI chip demand update",
            "source": "newsapi:UnknownBlog",
            "url": "https://blog.example.com/nvda",
            "published_at": now.isoformat(),
            "text": "NVIDIA AI chip demand update.",
        },
        {
            "symbol": "NVDA",
            "title": "NVIDIA AI chip demand update from Reuters",
            "source": "tavily:reuters.com",
            "url": "https://www.reuters.com/technology/nvda-demand",
            "published_at": now.isoformat(),
            "text": "NVIDIA AI chip demand update. " * 80,
        },
    ]

    result = dedupe_and_limit_news_items(items, max_items_per_symbol=1)

    assert result[0]["source"] == "tavily:reuters.com"
    assert result[0]["raw_json"]["_quality"]["score"] > 80


def test_score_news_quality_penalizes_missing_freshness() -> None:
    fresh = {
        "symbol": "MSFT",
        "title": "Microsoft Azure growth supports AI demand",
        "source": "tavily:reuters.com",
        "url": "https://www.reuters.com/technology/msft-azure",
        "published_at": datetime.now(UTC).isoformat(),
        "text": "Microsoft Azure growth supports AI demand. " * 60,
    }
    stale = dict(fresh, published_at="2026-01-01T00:00:00+00:00")

    assert score_news_quality(fresh)["score"] > score_news_quality(stale)["score"]


def test_build_news_provider_builds_composite() -> None:
    settings = Settings(
        _env_file=None,
        NEWS_PROVIDER_MODE="composite",
        NEWS_ENABLE_SEC=True,
        NEWS_ENABLE_FINNHUB=True,
        NEWS_ENABLE_NEWSAPI=True,
        NEWS_ENABLE_TAVILY=True,
        NEWS_ENABLE_GDELT=True,
        NEWS_ENABLE_FMP=True,
        NEWS_ENABLE_FRED=True,
        NEWS_ENABLE_GUARDIAN=True,
        FINNHUB_API_KEY="finnhub-key",
        NEWSAPI_API_KEY="newsapi-key",
        TAVILY_API_KEY="tavily-key",
        FMP_API_KEY="fmp-key",
        FRED_API_KEY="fred-key",
        GUARDIAN_API_KEY="guardian-key",
        SEC_USER_AGENT="TradingAgentMVP test@example.com",
    )

    provider = build_news_provider(settings)

    assert isinstance(provider, CompositeNewsProvider)
    assert len(provider.providers) == 8


def test_mock_provider_distinguishes_explicit_mock_from_fallback() -> None:
    explicit = MockNewsProvider()
    explicit.get_recent_news(["SPY"])

    fallback = MockNewsProvider(
        audit_status="mock_fallback",
        audit_error="No configured real news providers were available.",
    )
    fallback.get_recent_news(["SPY"])

    assert explicit.source_audit[-1]["status"] == "mock"
    assert explicit.source_audit[-1]["error"] is None
    assert fallback.source_audit[-1]["status"] == "mock_fallback"
    assert fallback.source_audit[-1]["error"]


def test_composite_news_provider_records_source_audit() -> None:
    provider = CompositeNewsProvider(
        [FakeAuditProvider(), FakeFailingAuditProvider()],
        config=NewsProviderConfig(max_items_per_symbol=4),
        source_plan=[
            make_source_audit_entry(
                source="newsapi",
                status="missing_key",
                enabled=True,
                configured=False,
                error="NEWSAPI_API_KEY is not set.",
            )
        ],
    )

    items = provider.get_recent_news(["AAPL"])

    assert [item["source"] for item in items] == ["finnhub:Reuters"]
    audit_by_source = {entry["source"]: entry for entry in provider.source_audit}
    assert audit_by_source["finnhub"]["status"] == "ok"
    assert audit_by_source["finnhub"]["fetched_items"] == 1
    assert audit_by_source["finnhub"]["selected_items"] == 1
    assert audit_by_source["tavily"]["status"] == "failed"
    assert audit_by_source["newsapi"]["status"] == "missing_key"
