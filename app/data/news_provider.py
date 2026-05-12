from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from math import ceil
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
from pydantic import SecretStr

from app.config.settings import Settings, get_settings

logger = logging.getLogger(__name__)

SEC_COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
FINNHUB_COMPANY_NEWS_URL = "https://finnhub.io/api/v1/company-news"
NEWSAPI_EVERYTHING_URL = "https://newsapi.org/v2/everything"
GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
FRED_SERIES_OBSERVATIONS_PATH = "/series/observations"
GUARDIAN_SEARCH_PATH = "/search"

SEC_FORMS_OF_INTEREST = {
    "8-K",
    "10-K",
    "10-Q",
    "6-K",
    "20-F",
    "4",
    "SC 13D",
    "SC 13G",
    "13F-HR",
}

SYMBOL_NEWSAPI_ALIASES = {
    "SPY": ["SPY ETF", "SPDR S&P 500 ETF", "S&P 500"],
    "QQQ": ["QQQ ETF", "Invesco QQQ", "Nasdaq 100"],
    "AAPL": ["AAPL", "Apple stock", "Apple earnings"],
    "MSFT": ["MSFT", "Microsoft stock", "Microsoft earnings"],
    "NVDA": ["NVDA", "NVIDIA stock", "NVIDIA earnings"],
}

SYMBOL_RELEVANCE_TERMS = {
    "SPY": [
        "spy",
        "spdr",
        "s&p 500",
        "sp 500",
        "stock market",
        "wall street",
        "dow",
        "nasdaq",
        "vix",
        "treasury",
        "fed",
        "rate",
        "oil",
        "middle east",
        "mideast",
        "iran",
        "uae",
        "hormuz",
    ],
    "QQQ": [
        "qqq",
        "invesco",
        "nasdaq 100",
        "nasdaq",
        "technology",
        "tech",
        "ai",
        "semiconductor",
        "chip",
        "nvidia",
        "microsoft",
        "apple",
        "amd",
        "palantir",
        "meta",
        "amazon",
    ],
    "AAPL": [
        "aapl",
        "apple",
        "iphone",
        "ipad",
        "mac",
        "siri",
        "ios",
        "app store",
        "tim cook",
    ],
    "MSFT": [
        "msft",
        "microsoft",
        "azure",
        "openai",
        "windows",
        "copilot",
        "office",
        "linkedin",
        "xbox",
    ],
    "NVDA": [
        "nvda",
        "nvidia",
        "gpu",
        "cuda",
        "blackwell",
        "semiconductor",
        "ai chip",
        "data center",
        "datacenter",
        "amd",
    ],
}

DEFAULT_RESEARCH_TOPICS = (
    "Federal Reserve",
    "inflation",
    "Treasury yields",
    "oil prices",
    "crude oil",
    "Middle East",
    "Iran",
    "tariffs",
    "semiconductor",
    "artificial intelligence",
    "S&P 500",
)

DEFAULT_MARKET_IMPACT_TERMS = (
    "earnings",
    "revenue",
    "guidance",
    "outlook",
    "margin",
    "eps",
    "sales",
    "profit",
    "forecast",
    "sec filing",
    "10-q",
    "10-k",
    "8-k",
    "analyst rating",
    "upgrade",
    "downgrade",
    "price target",
    "regulation",
    "lawsuit",
    "antitrust",
    "investigation",
    "product launch",
    "partnership",
    "acquisition",
    "merger",
    "ceo",
    "cfo",
    "capex",
    "capital expenditure",
    "demand",
    "supply chain",
    "tariff",
    "sanctions",
    "interest rates",
    "market volatility",
)

GENERAL_CONTEXT_TERMS = (
    "federal reserve",
    "fomc",
    "inflation",
    "cpi",
    "pce",
    "treasury",
    "yield",
    "rate cut",
    "rate hike",
    "oil",
    "crude",
    "middle east",
    "mideast",
    "iran",
    "hormuz",
    "tariff",
    "semiconductor",
    "chip",
    "artificial intelligence",
    "jobs report",
    "nonfarm payrolls",
    "s&p 500",
    "sp 500",
    "stock market",
    "wall street",
    "geopolitical",
    "supply chain",
)

BLOCKED_NEWS_URL_PATTERNS = (
    "consent.yahoo.com",
    "facebook.com/",
    "instagram.com/",
    "youtube.com/",
    "finance.yahoo.com/quote/",
    "finance.yahoo.com/research",
    "msn.com/en-us/money/stockdetails",
    "slashdot.org/firehose",
)

SOURCE_RELIABILITY_BASE = {
    "sec": 0.96,
    "tavily": 0.8,
    "guardian": 0.86,
    "fmp": 0.76,
    "gdelt": 0.74,
    "fred": 0.92,
    "finnhub": 0.7,
    "newsapi": 0.58,
    "mock": 0.2,
}

AUDIT_SOURCE_ORDER = (
    "sec",
    "finnhub",
    "newsapi",
    "tavily",
    "gdelt",
    "fmp",
    "fred",
    "guardian",
    "mock",
)

HIGH_QUALITY_SOURCE_TERMS = (
    "sec.gov",
    "reuters",
    "bloomberg",
    "wsj",
    "ft.com",
    "cnbc",
    "marketwatch",
    "investors.com",
    "seekingalpha",
    "theguardian",
    "guardianapis",
    "apnews",
)

FRED_SERIES_LABELS = {
    "DGS10": "10-Year Treasury yield",
    "DGS2": "2-Year Treasury yield",
    "FEDFUNDS": "Effective Federal Funds Rate",
    "CPIAUCSL": "Consumer Price Index",
    "UNRATE": "Unemployment Rate",
    "PCEPI": "PCE Price Index",
    "CORESTICKM159SFRBATL": "Sticky Price CPI less Food and Energy",
    "T10Y2Y": "10Y-2Y Treasury spread",
    "VIXCLS": "CBOE Volatility Index",
}

LOW_RELEVANCE_NEWS_KEYWORDS = (
    "pypi",
    "accessibility",
    "home improvement",
    "service robotics",
    "coupon",
    "lottery",
    "celebrity",
    "stock quote",
    "financial analysis for",
    "instagram",
    "facebook",
    "youtube",
)


class NewsProviderProtocol(Protocol):
    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        pass


@dataclass(frozen=True)
class NewsProviderConfig:
    lookback_hours: int = 36
    sec_lookback_days: int = 7
    max_items_per_symbol: int = 8
    timeout_seconds: float = 20.0
    tavily_base_url: str = "https://api.tavily.com"
    tavily_topic: str = "finance"
    tavily_search_depth: str = "basic"
    tavily_include_raw_content: bool = True
    tavily_max_results_per_query: int = 3
    research_topics: tuple[str, ...] = DEFAULT_RESEARCH_TOPICS
    market_impact_terms: tuple[str, ...] = DEFAULT_MARKET_IMPACT_TERMS
    fmp_base_url: str = "https://financialmodelingprep.com/stable"
    fmp_stock_news_limit: int = 40
    fmp_enable_profiles: bool = True
    fred_base_url: str = "https://api.stlouisfed.org/fred"
    fred_series: tuple[str, ...] = ("DGS10", "DGS2", "FEDFUNDS", "CPIAUCSL", "UNRATE", "PCEPI")
    guardian_base_url: str = "https://content.guardianapis.com"
    guardian_page_size: int = 8
    gdelt_max_records: int = 20
    gdelt_timespan_hours: int = 36
    gdelt_query: str = ""
    raw_content_max_chars: int = 80_000

    @classmethod
    def from_settings(cls, settings: Settings) -> NewsProviderConfig:
        return cls(
            lookback_hours=max(1, settings.news_lookback_hours),
            sec_lookback_days=max(1, settings.news_sec_lookback_days),
            max_items_per_symbol=max(1, settings.news_max_items_per_symbol),
            timeout_seconds=max(1.0, settings.news_http_timeout_seconds),
            tavily_base_url=settings.tavily_base_url.rstrip("/"),
            tavily_topic=settings.news_tavily_topic,
            tavily_search_depth=settings.news_tavily_search_depth,
            tavily_include_raw_content=settings.news_tavily_include_raw_content,
            tavily_max_results_per_query=max(1, settings.news_tavily_max_results_per_query),
            research_topics=tuple(settings.news_research_topics) or DEFAULT_RESEARCH_TOPICS,
            market_impact_terms=(
                tuple(settings.news_market_impact_terms) or DEFAULT_MARKET_IMPACT_TERMS
            ),
            fmp_base_url=settings.fmp_base_url.rstrip("/"),
            fmp_stock_news_limit=max(1, min(100, settings.news_fmp_stock_news_limit)),
            fmp_enable_profiles=settings.news_fmp_enable_profiles,
            fred_base_url=settings.fred_base_url.rstrip("/"),
            fred_series=tuple(settings.news_fred_series),
            guardian_base_url=settings.guardian_base_url.rstrip("/"),
            guardian_page_size=max(1, min(50, settings.news_guardian_page_size)),
            gdelt_max_records=max(1, min(250, settings.news_gdelt_max_records)),
            gdelt_timespan_hours=max(1, settings.news_gdelt_timespan_hours),
            gdelt_query=settings.news_gdelt_query,
            raw_content_max_chars=max(1000, settings.news_full_text_max_chars),
        )


def secret_text(value: SecretStr | None) -> str | None:
    return value.get_secret_value() if value is not None else None


def utc_now() -> datetime:
    return datetime.now(UTC)


def parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, UTC)
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return datetime.fromtimestamp(int(text), UTC)
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        for pattern in ("%Y%m%dT%H%M%SZ", "%Y%m%d%H%M%S"):
            try:
                return datetime.strptime(text, pattern).replace(tzinfo=UTC)
            except ValueError:
                continue
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def isoformat_or_none(value: Any) -> str | None:
    parsed = parse_datetime(value)
    return parsed.isoformat() if parsed else None


def source_datetime(item: dict) -> datetime:
    return parse_datetime(item.get("published_at")) or datetime.min.replace(tzinfo=UTC)


def list_get(values: list | tuple | None, index: int, default=None):
    if values is None or index >= len(values):
        return default
    return values[index]


def normalize_url(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip()


def is_blocked_news_url(value: str | None) -> bool:
    normalized = normalize_url(value)
    if not normalized:
        return False
    lowered = normalized.lower()
    return any(pattern in lowered for pattern in BLOCKED_NEWS_URL_PATTERNS)


def normalize_title(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def normalized_terms(values: tuple[str, ...] | list[str]) -> list[str]:
    return [str(value).strip().lower() for value in values if str(value).strip()]


def research_topics(config: NewsProviderConfig | None = None) -> list[str]:
    config = config or NewsProviderConfig()
    return normalized_terms(config.research_topics or DEFAULT_RESEARCH_TOPICS)


def market_impact_terms(config: NewsProviderConfig | None = None) -> list[str]:
    config = config or NewsProviderConfig()
    return normalized_terms(config.market_impact_terms or DEFAULT_MARKET_IMPACT_TERMS)


def symbol_relevance_terms(
    symbol: str,
    config: NewsProviderConfig | None = None,
) -> list[str]:
    symbol = symbol.upper()
    aliases = SYMBOL_RELEVANCE_TERMS.get(symbol, [symbol.lower()])
    return normalized_terms(
        [symbol, *aliases, *research_topics(config), *market_impact_terms(config)]
    )


def global_relevance_terms(config: NewsProviderConfig | None = None) -> list[str]:
    topics = research_topics(config)
    return topics or normalized_terms(GENERAL_CONTEXT_TERMS)


def global_context_or_impact_terms(config: NewsProviderConfig | None = None) -> list[str]:
    return normalized_terms([*GENERAL_CONTEXT_TERMS, *market_impact_terms(config)])


def matches_any_relevance_term(text: str, terms: list[str]) -> bool:
    return any(matches_relevance_term(text, term) for term in terms)


def is_relevant_news_item(item: dict, *, config: NewsProviderConfig | None = None) -> bool:
    symbol = str(item.get("symbol") or "").upper()
    if not symbol or symbol == "GLOBAL" or item.get("source") == "sec":
        if item.get("source") == "sec":
            return True
        text = " ".join(
            str(value or "")
            for value in [
                item.get("title"),
                item.get("text"),
                item.get("url"),
            ]
        ).lower()
        return matches_any_relevance_term(
            text,
            global_relevance_terms(config),
        ) and matches_any_relevance_term(
            text,
            global_context_or_impact_terms(config),
        )
    terms = symbol_relevance_terms(symbol, config)
    text = " ".join(
        str(value or "")
        for value in [
            item.get("title"),
            item.get("text"),
            item.get("url"),
        ]
    ).lower()
    return matches_any_relevance_term(text, terms)


def matches_relevance_term(text: str, term: str) -> bool:
    normalized = term.lower()
    if re.fullmatch(r"[a-z0-9]+", normalized):
        return re.search(rf"(?<![a-z0-9]){re.escape(normalized)}(?![a-z0-9])", text) is not None
    return normalized in text


def source_group(value: str | None) -> str:
    return str(value or "unknown").split(":", 1)[0].lower()


def provider_audit_source(provider: Any) -> str:
    return str(getattr(provider, "audit_source", provider.__class__.__name__)).lower()


def redact_sensitive_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value)
    text = re.sub(
        r"(?i)([?&](?:apikey|api_key|apiKey|token|access_token|key)=)[^&\s'\"<>]+",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?bearer\s+)[A-Za-z0-9._~+/=-]+",
        r"\1[REDACTED]",
        text,
    )
    return text


def make_source_audit_entry(
    *,
    source: str,
    provider: str | None = None,
    status: str,
    enabled: bool,
    configured: bool,
    fetched_items: int = 0,
    selected_items: int = 0,
    error: str | None = None,
) -> dict[str, Any]:
    return {
        "source": source,
        "provider": provider or source,
        "status": status,
        "enabled": enabled,
        "configured": configured,
        "fetched_items": fetched_items,
        "selected_items": selected_items,
        "error": redact_sensitive_text(error),
    }


def source_audit_summary(entries: list[dict[str, Any]]) -> dict[str, Any]:
    status_counts: dict[str, int] = {}
    enabled_sources: list[str] = []
    ok_sources: list[str] = []
    failed_sources: list[str] = []
    missing_key_sources: list[str] = []
    disabled_sources: list[str] = []
    for entry in entries:
        source = str(entry.get("source") or "unknown")
        status = str(entry.get("status") or "unknown")
        status_counts[status] = status_counts.get(status, 0) + 1
        if entry.get("enabled"):
            enabled_sources.append(source)
        if status == "ok":
            ok_sources.append(source)
        elif status == "failed":
            failed_sources.append(source)
        elif status == "missing_key":
            missing_key_sources.append(source)
        elif status == "disabled":
            disabled_sources.append(source)
    return {
        "total_sources": len(entries),
        "enabled_sources": sorted(set(enabled_sources)),
        "ok_sources": sorted(set(ok_sources)),
        "failed_sources": sorted(set(failed_sources)),
        "missing_key_sources": sorted(set(missing_key_sources)),
        "disabled_sources": sorted(set(disabled_sources)),
        "status_counts": status_counts,
        "fetched_items": sum(int(entry.get("fetched_items") or 0) for entry in entries),
        "selected_items": sum(int(entry.get("selected_items") or 0) for entry in entries),
        "uses_mock": any(str(entry.get("source")) == "mock" for entry in entries),
    }


def domain_from_url(value: str | None) -> str:
    if not value:
        return "unknown"
    parsed = urlparse(value)
    hostname = parsed.hostname or "unknown"
    return hostname.removeprefix("www.").lower()


def parse_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def truncate_text(value: str | None, max_chars: int) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "..."


def score_news_quality(
    item: dict,
    *,
    now: datetime | None = None,
    config: NewsProviderConfig | None = None,
) -> dict[str, Any]:
    now = now or utc_now()
    published_dt = parse_datetime(item.get("published_at"))
    if published_dt:
        age_hours = max(0.0, (now - published_dt).total_seconds() / 3600)
        if age_hours <= 6:
            freshness_score = 1.0
        elif age_hours <= 24:
            freshness_score = 0.86
        elif age_hours <= 48:
            freshness_score = 0.66
        elif age_hours <= 24 * 7:
            freshness_score = 0.38
        else:
            freshness_score = 0.12
    else:
        age_hours = None
        freshness_score = 0.18

    source = source_group(item.get("source"))
    source_text = " ".join(
        str(value or "") for value in [item.get("source"), item.get("url"), item.get("title")]
    ).lower()
    source_score = SOURCE_RELIABILITY_BASE.get(source, 0.42)
    if any(term in source_text for term in HIGH_QUALITY_SOURCE_TERMS):
        source_score = max(source_score, 0.88)

    symbol = str(item.get("symbol") or "").upper()
    body = " ".join(
        str(value or "") for value in [item.get("title"), item.get("text"), item.get("url")]
    ).lower()
    terms = symbol_relevance_terms(symbol, config) if symbol else global_relevance_terms(config)
    hit_count = sum(1 for term in terms if matches_relevance_term(body, term))
    relevance_score = min(1.0, 0.42 + hit_count * 0.16)

    text_length = len(str(item.get("text") or ""))
    if text_length >= 3000:
        depth_score = 1.0
    elif text_length >= 800:
        depth_score = 0.82
    elif text_length >= 160:
        depth_score = 0.58
    else:
        depth_score = 0.28

    penalty = 0.0
    if any(keyword in body for keyword in LOW_RELEVANCE_NEWS_KEYWORDS):
        penalty += 0.2
    if is_blocked_news_url(item.get("url")):
        penalty += 0.4

    score = (
        0.34 * freshness_score
        + 0.28 * source_score
        + 0.26 * relevance_score
        + 0.12 * depth_score
        - penalty
    )
    return {
        "score": round(max(0.0, min(1.0, score)) * 100, 2),
        "freshness_score": round(freshness_score, 3),
        "source_score": round(source_score, 3),
        "relevance_score": round(relevance_score, 3),
        "depth_score": round(depth_score, 3),
        "age_hours": round(age_hours, 2) if age_hours is not None else None,
    }


def newsapi_query_for_symbol(symbol: str) -> str:
    aliases = SYMBOL_NEWSAPI_ALIASES.get(
        symbol.upper(),
        [symbol.upper(), f"{symbol.upper()} stock"],
    )
    return " OR ".join(f'"{alias}"' for alias in aliases)


def tavily_query_for_symbol(
    symbol: str,
    *,
    config: NewsProviderConfig | None = None,
) -> str:
    aliases = SYMBOL_NEWSAPI_ALIASES.get(
        symbol.upper(),
        [symbol.upper(), f"{symbol.upper()} stock"],
    )
    joined = " OR ".join(f'"{alias}"' for alias in aliases[:3])
    topics = " ".join(research_topics(config)[:12])
    impact_terms = " ".join(market_impact_terms(config)[:16])
    return f"latest market-moving news about {joined} stock {topics} {impact_terms}"


def tavily_macro_query(
    symbols: list[str],
    *,
    config: NewsProviderConfig | None = None,
) -> str:
    tickers = " ".join(symbol.upper() for symbol in symbols)
    topics = " ".join(research_topics(config)[:16])
    impact_terms = " ".join(market_impact_terms(config)[:18])
    return f"latest market-moving research news for US stocks {topics} {impact_terms} {tickers}"


def guardian_query(symbols: list[str], *, config: NewsProviderConfig) -> str:
    terms = [*research_topics(config)[:12], *symbols[:12]]
    quoted = [quote_query_term(term) for term in terms if quote_query_term(term)]
    if not quoted:
        quoted = [quote_query_term(term) for term in DEFAULT_RESEARCH_TOPICS]
    return " OR ".join(quoted[:24])


def quote_query_term(term: str) -> str:
    cleaned = term.strip()
    if not cleaned:
        return ""
    if re.fullmatch(r"[A-Za-z0-9_.-]+", cleaned):
        return cleaned
    escaped = cleaned.replace('"', "")
    return f'"{escaped}"'


def gdelt_query_for_config(config: NewsProviderConfig, symbols: list[str]) -> str:
    if config.gdelt_query.strip():
        return config.gdelt_query.strip()
    terms = [*research_topics(config), *symbols]
    quoted = [quote_query_term(term) for term in terms if quote_query_term(term)]
    if not quoted:
        quoted = [quote_query_term(term) for term in DEFAULT_RESEARCH_TOPICS]
    return f"({' OR '.join(quoted[:24])}) sourcelang:eng"


def sec_form_label(form: str) -> str:
    labels = {
        "8-K": "material event",
        "10-K": "annual report",
        "10-Q": "quarterly report",
        "6-K": "foreign issuer report",
        "20-F": "annual report",
        "4": "insider transaction",
        "SC 13D": "beneficial ownership",
        "SC 13G": "beneficial ownership",
        "13F-HR": "institutional holdings",
    }
    return labels.get(form, "filing")


def build_sec_filing_url(
    cik: str,
    accession: str | None,
    primary_document: str | None,
) -> str | None:
    if not accession:
        return None
    cik_number = str(int(cik))
    accession_no_dash = accession.replace("-", "")
    if primary_document:
        return (
            "https://www.sec.gov/Archives/edgar/data/"
            f"{cik_number}/{accession_no_dash}/{primary_document}"
        )
    return (
        "https://www.sec.gov/Archives/edgar/data/"
        f"{cik_number}/{accession_no_dash}/{accession}-index.html"
    )


def dedupe_and_limit_news_items(
    items: list[dict],
    *,
    max_items_per_symbol: int,
    config: NewsProviderConfig | None = None,
) -> list[dict]:
    now = utc_now()
    seen: set[str] = set()
    candidates_by_symbol: dict[str, list[dict]] = defaultdict(list)
    ordered = sorted(
        items,
        key=lambda item: (
            score_news_quality(item, now=now, config=config)["score"],
            source_datetime(item),
        ),
        reverse=True,
    )
    for item in ordered:
        symbol = str(item.get("symbol") or "GLOBAL").upper()
        title = normalize_title(item.get("title"))
        if not title:
            continue
        if not is_relevant_news_item(item, config=config):
            continue
        url = normalize_url(item.get("url"))
        if is_blocked_news_url(url):
            continue
        key = url.lower() if url else f"{symbol}:{title.lower()}:{item.get('published_at')}"
        if key in seen:
            continue
        seen.add(key)
        raw_json = item.get("raw_json", {})
        if isinstance(raw_json, dict):
            raw_json = dict(raw_json)
        else:
            raw_json = {"source_payload": raw_json}
        raw_json["_quality"] = score_news_quality(item, now=now, config=config)
        candidates_by_symbol[symbol].append(
            {
                "symbol": None if symbol == "GLOBAL" else symbol,
                "title": title,
                "source": str(item.get("source") or "unknown")[:128],
                "url": url,
                "published_at": item.get("published_at"),
                "text": item.get("text"),
                "raw_json": raw_json,
            }
        )
    result: list[dict] = []
    for _symbol, candidates in candidates_by_symbol.items():
        selected: list[dict] = []
        selected_keys: set[int] = set()
        sources: list[str] = []
        for item in candidates:
            source = source_group(item.get("source"))
            if source not in sources:
                sources.append(source)
        source_quota = max(1, max_items_per_symbol // max(1, len(sources)))
        for source in sources:
            source_items = [
                (index, item)
                for index, item in enumerate(candidates)
                if source_group(item.get("source")) == source
            ]
            for index, item in source_items[:source_quota]:
                if len(selected) >= max_items_per_symbol:
                    break
                selected.append(item)
                selected_keys.add(index)
        for index, item in enumerate(candidates):
            if len(selected) >= max_items_per_symbol:
                break
            if index not in selected_keys:
                selected.append(item)
                selected_keys.add(index)
        result.extend(selected)
    return sorted(result, key=source_datetime, reverse=True)


class MockNewsProvider:
    audit_source = "mock"

    def __init__(
        self,
        *,
        source_plan: list[dict[str, Any]] | None = None,
        audit_status: str = "mock",
        audit_error: str | None = None,
    ):
        self.source_plan = list(source_plan or [])
        self.source_audit: list[dict[str, Any]] = []
        self.audit_status = audit_status
        self.audit_error = audit_error

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        now = utc_now().isoformat()
        requested = {symbol.upper() for symbol in symbols}
        items = [
            {
                "symbol": "NVDA",
                "title": "NVIDIA shares remain sensitive to AI capex commentary",
                "source": "mock",
                "url": "mock://news/nvda-ai-capex",
                "published_at": now,
                "text": (
                    "Analysts highlighted that NVIDIA may remain volatile as investors "
                    "watch hyperscaler AI capital expenditure guidance."
                ),
            },
            {
                "symbol": "QQQ",
                "title": "Large-cap technology ETF tracks broad risk-on tone",
                "source": "mock",
                "url": "mock://news/qqq-risk-on",
                "published_at": now,
                "text": (
                    "QQQ has recently traded above its medium-term moving averages, "
                    "but macro uncertainty remains a risk for growth stocks."
                ),
            },
            {
                "symbol": "SPY",
                "title": "Broad market trend remains constructive while rates stay in focus",
                "source": "mock",
                "url": "mock://news/spy-macro",
                "published_at": now,
                "text": (
                    "The broad market remains supported by trend indicators, while "
                    "investors continue to monitor inflation and rate expectations."
                ),
            },
        ]
        result = [
            item for item in items if item["symbol"] is None or item["symbol"].upper() in requested
        ]
        self.source_audit = [
            *self.source_plan,
            make_source_audit_entry(
                source="mock",
                provider=self.__class__.__name__,
                status=self.audit_status,
                enabled=True,
                configured=True,
                fetched_items=len(result),
                selected_items=len(result),
                error=self.audit_error,
            ),
        ]
        return result


class FinnhubCompanyNewsProvider:
    audit_source = "finnhub"

    def __init__(
        self,
        *,
        api_key: str,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.api_key = api_key
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        end = utc_now()
        start = end - timedelta(hours=self.config.lookback_hours)
        items: list[dict] = []
        for symbol in symbols:
            response = self.http_client.get(
                FINNHUB_COMPANY_NEWS_URL,
                params={
                    "symbol": symbol.upper(),
                    "from": start.date().isoformat(),
                    "to": end.date().isoformat(),
                    "token": self.api_key,
                },
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, list):
                continue
            for row in payload:
                published_at = isoformat_or_none(row.get("datetime"))
                published_dt = parse_datetime(published_at)
                if (
                    not published_dt
                    or published_dt < start
                    or published_dt > end + timedelta(hours=1)
                ):
                    continue
                title = normalize_title(row.get("headline"))
                if not title:
                    continue
                source_name = row.get("source") or "finnhub"
                items.append(
                    {
                        "symbol": symbol.upper(),
                        "title": title,
                        "source": f"finnhub:{source_name}"[:128],
                        "url": normalize_url(row.get("url")),
                        "published_at": published_at,
                        "text": row.get("summary"),
                        "raw_json": row,
                    }
                )
        return items


class NewsApiProvider:
    audit_source = "newsapi"

    def __init__(
        self,
        *,
        api_key: str,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.api_key = api_key
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        end = utc_now()
        start = end - timedelta(hours=self.config.lookback_hours)
        items: list[dict] = []
        for symbol in symbols:
            response = self.http_client.get(
                NEWSAPI_EVERYTHING_URL,
                params={
                    "q": newsapi_query_for_symbol(symbol),
                    "from": start.isoformat(),
                    "to": end.isoformat(),
                    "language": "en",
                    "sortBy": "publishedAt",
                    "pageSize": self.config.max_items_per_symbol,
                    "apiKey": self.api_key,
                },
            )
            response.raise_for_status()
            payload = response.json()
            for row in payload.get("articles", []):
                published_at = isoformat_or_none(row.get("publishedAt"))
                published_dt = parse_datetime(published_at)
                if (
                    not published_dt
                    or published_dt < start
                    or published_dt > end + timedelta(hours=1)
                ):
                    continue
                title = normalize_title(row.get("title"))
                if not title:
                    continue
                source = row.get("source") or {}
                source_name = source.get("name") or "newsapi"
                items.append(
                    {
                        "symbol": symbol.upper(),
                        "title": title,
                        "source": f"newsapi:{source_name}"[:128],
                        "url": normalize_url(row.get("url")),
                        "published_at": published_at,
                        "text": row.get("description") or row.get("content"),
                        "raw_json": row,
                    }
                )
        return items


class TavilySearchProvider:
    audit_source = "tavily"

    def __init__(
        self,
        *,
        api_key: str,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.api_key = api_key
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)

    @property
    def search_url(self) -> str:
        return f"{self.config.tavily_base_url}/search"

    @property
    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        end = utc_now()
        start = end - timedelta(hours=self.config.lookback_hours)
        days = max(1, ceil(self.config.lookback_hours / 24))
        queries: list[tuple[str | None, str]] = [
            (None, tavily_macro_query(symbols, config=self.config))
        ]
        queries.extend(
            (symbol.upper(), tavily_query_for_symbol(symbol, config=self.config))
            for symbol in symbols
        )

        items: list[dict] = []
        for symbol, query in queries:
            response = self.http_client.post(
                self.search_url,
                headers=self.headers,
                json={
                    "query": query,
                    "topic": self.config.tavily_topic,
                    "search_depth": self.config.tavily_search_depth,
                    "max_results": self.config.tavily_max_results_per_query,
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
            for row in payload.get("results", []):
                title = normalize_title(row.get("title"))
                url = normalize_url(row.get("url"))
                if not title:
                    continue
                published_at = isoformat_or_none(
                    row.get("published_date") or row.get("published_at") or row.get("published")
                )
                published_dt = parse_datetime(published_at)
                if published_dt and (
                    published_dt < start or published_dt > end + timedelta(hours=1)
                ):
                    continue
                raw_content = truncate_text(
                    row.get("raw_content"),
                    self.config.raw_content_max_chars,
                )
                content = row.get("content")
                raw_json = dict(row)
                if raw_content is not None:
                    raw_json["raw_content"] = raw_content
                raw_json["provider"] = "tavily"
                raw_json["query"] = query
                raw_json["usage"] = payload.get("usage", {})
                items.append(
                    {
                        "symbol": symbol,
                        "title": title,
                        "source": f"tavily:{domain_from_url(url)}"[:128],
                        "url": url,
                        "published_at": published_at,
                        "text": truncate_text(content or raw_content, 1800),
                        "raw_json": raw_json,
                    }
                )
        return items


class GdeltDocProvider:
    audit_source = "gdelt"

    def __init__(
        self,
        *,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        end = utc_now()
        start = end - timedelta(hours=self.config.gdelt_timespan_hours)
        query = gdelt_query_for_config(self.config, symbols)
        response = self.http_client.get(
            GDELT_DOC_URL,
            params={
                "query": query,
                "mode": "artlist",
                "format": "json",
                "maxrecords": self.config.gdelt_max_records,
                "timespan": f"{self.config.gdelt_timespan_hours}h",
                "sort": "datedesc",
            },
        )
        response.raise_for_status()
        payload = response.json()
        items: list[dict] = []
        for row in payload.get("articles", []):
            title = normalize_title(row.get("title"))
            url = normalize_url(row.get("url"))
            if not title:
                continue
            published_at = isoformat_or_none(
                row.get("seendate") or row.get("date") or row.get("published_at")
            )
            published_dt = parse_datetime(published_at)
            if not published_dt or published_dt < start or published_dt > end + timedelta(hours=1):
                continue
            domain = row.get("domain") or domain_from_url(url)
            source_country = row.get("sourceCountry") or row.get("sourcecountry")
            language = row.get("language")
            text_parts = [
                f"Global news coverage from {domain}.",
                f"Source country: {source_country or 'unknown'}.",
                f"Language: {language or 'unknown'}.",
            ]
            items.append(
                {
                    "symbol": None,
                    "title": title,
                    "source": f"gdelt:{domain}"[:128],
                    "url": url,
                    "published_at": published_at,
                    "text": " ".join(text_parts),
                    "raw_json": {
                        "provider": "gdelt",
                        "query": query,
                        **row,
                    },
                }
            )
        return items


class FmpNewsProvider:
    audit_source = "fmp"

    def __init__(
        self,
        *,
        api_key: str,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.api_key = api_key
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        end = utc_now()
        start = end - timedelta(hours=self.config.lookback_hours)
        requested = {symbol.upper() for symbol in symbols}
        items = self.get_stock_news(requested, start=start, end=end)
        if self.config.fmp_enable_profiles:
            items.extend(self.get_company_profiles(symbols, as_of=end))
        return items

    def get_stock_news(
        self,
        requested: set[str],
        *,
        start: datetime,
        end: datetime,
    ) -> list[dict]:
        response = self.http_client.get(
            f"{self.config.fmp_base_url}/news/stock-latest",
            params={
                "page": 0,
                "limit": self.config.fmp_stock_news_limit,
                "apikey": self.api_key,
            },
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            return []

        items: list[dict] = []
        for row in payload:
            title = normalize_title(row.get("title") or row.get("headline"))
            if not title:
                continue
            published_at = isoformat_or_none(
                row.get("publishedDate") or row.get("published_at") or row.get("date")
            )
            published_dt = parse_datetime(published_at)
            if published_dt and (published_dt < start or published_dt > end + timedelta(hours=1)):
                continue
            related_symbols = fmp_row_symbols(row, requested)
            body = " ".join(
                str(value or "")
                for value in [title, row.get("text"), row.get("content"), row.get("site")]
            )
            if not related_symbols and not matches_any_relevance_term(
                body.lower(),
                global_relevance_terms(self.config),
            ):
                continue
            source_name = row.get("publisher") or row.get("site") or domain_from_url(row.get("url"))
            for symbol in related_symbols or [None]:
                items.append(
                    {
                        "symbol": symbol,
                        "title": title,
                        "source": f"fmp:{source_name}"[:128],
                        "url": normalize_url(row.get("url")),
                        "published_at": published_at,
                        "text": row.get("text") or row.get("content"),
                        "raw_json": {
                            "provider": "fmp",
                            **row,
                        },
                    }
                )
        return items

    def get_company_profiles(self, symbols: list[str], *, as_of: datetime) -> list[dict]:
        items: list[dict] = []
        for symbol in symbols:
            response = self.http_client.get(
                f"{self.config.fmp_base_url}/profile",
                params={"symbol": symbol.upper(), "apikey": self.api_key},
            )
            response.raise_for_status()
            payload = response.json()
            rows = payload if isinstance(payload, list) else []
            if not rows:
                continue
            row = rows[0]
            title = f"{symbol.upper()} FMP company profile snapshot"
            text = fmp_profile_text(symbol.upper(), row)
            items.append(
                {
                    "symbol": symbol.upper(),
                    "title": title,
                    "source": "fmp:profile",
                    "url": row.get("website"),
                    "published_at": as_of.isoformat(),
                    "text": text,
                    "raw_json": {
                        "provider": "fmp",
                        "profile": row,
                    },
                }
            )
        return items


def fmp_row_symbols(row: dict, requested: set[str]) -> list[str]:
    values = [
        row.get("symbol"),
        row.get("symbols"),
        row.get("ticker"),
        row.get("tickers"),
    ]
    found: set[str] = set()
    for value in values:
        if isinstance(value, list):
            candidates = [str(item).upper() for item in value]
        else:
            candidates = re.split(r"[,;\s]+", str(value or "").upper())
        found.update(candidate for candidate in candidates if candidate in requested)
    text = " ".join(
        str(value or "")
        for value in [row.get("title"), row.get("text"), row.get("content"), row.get("url")]
    ).lower()
    for symbol in requested:
        if matches_relevance_term(text, symbol.lower()):
            found.add(symbol)
    return sorted(found)


def fmp_profile_text(symbol: str, row: dict) -> str:
    fields = {
        "company": row.get("companyName") or row.get("companyName"),
        "sector": row.get("sector"),
        "industry": row.get("industry"),
        "market_cap": row.get("marketCap"),
        "price": row.get("price"),
        "beta": row.get("beta"),
        "range": row.get("range"),
        "exchange": row.get("exchangeShortName") or row.get("exchange"),
        "country": row.get("country"),
        "ceo": row.get("ceo"),
    }
    parts = [f"{symbol} profile from FMP."]
    parts.extend(f"{key}: {value}." for key, value in fields.items() if value not in {None, ""})
    description = normalize_title(row.get("description"))
    if description:
        parts.append(f"description: {description[:900]}.")
    return " ".join(parts)


class FredMacroProvider:
    audit_source = "fred"

    def __init__(
        self,
        *,
        api_key: str,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.api_key = api_key
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        observations = []
        for series_id in self.config.fred_series:
            try:
                result = self.get_latest_observation(series_id)
            except Exception as exc:
                logger.warning(
                    "fred_series_failed",
                    extra={
                        "series_id": series_id,
                        "error": str(exc),
                    },
                )
                continue
            if result is not None:
                observations.append(result)
        if not observations:
            return []
        text = fred_snapshot_text(observations)
        return [
            {
                "symbol": None,
                "title": "FRED macro snapshot: rates, inflation and labor indicators",
                "source": "fred",
                "url": "https://fred.stlouisfed.org/",
                "published_at": utc_now().isoformat(),
                "text": text,
                "raw_json": {
                    "provider": "fred",
                    "series": observations,
                    "watchlist": symbols,
                },
            }
        ]

    def get_latest_observation(self, series_id: str) -> dict | None:
        response = self.http_client.get(
            f"{self.config.fred_base_url}{FRED_SERIES_OBSERVATIONS_PATH}",
            params={
                "series_id": series_id,
                "api_key": self.api_key,
                "file_type": "json",
                "sort_order": "desc",
                "limit": 3,
            },
        )
        response.raise_for_status()
        payload = response.json()
        observations = [
            row
            for row in payload.get("observations", [])
            if parse_float(row.get("value")) is not None
        ]
        if not observations:
            return None
        latest = observations[0]
        previous = observations[1] if len(observations) > 1 else None
        latest_value = parse_float(latest.get("value"))
        previous_value = parse_float(previous.get("value")) if previous else None
        return {
            "series_id": series_id,
            "label": FRED_SERIES_LABELS.get(series_id, series_id),
            "date": latest.get("date"),
            "value": latest_value,
            "previous_date": previous.get("date") if previous else None,
            "previous_value": previous_value,
            "delta": (
                round(latest_value - previous_value, 4)
                if latest_value is not None and previous_value is not None
                else None
            ),
            "url": f"https://fred.stlouisfed.org/series/{series_id}",
        }


def fred_snapshot_text(observations: list[dict]) -> str:
    parts = [
        "FRED macro snapshot for market research. "
        "Use this as macro context, not as a standalone trading signal."
    ]
    for item in observations:
        value = item.get("value")
        delta = item.get("delta")
        delta_text = f", change {delta}" if delta is not None else ""
        parts.append(
            f"{item['label']} ({item['series_id']}) latest {value} "
            f"on {item.get('date')}{delta_text}."
        )
    return " ".join(parts)


class GuardianContentProvider:
    audit_source = "guardian"

    def __init__(
        self,
        *,
        api_key: str,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.api_key = api_key
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        end = utc_now()
        start = end - timedelta(hours=self.config.lookback_hours)
        response = self.http_client.get(
            f"{self.config.guardian_base_url}{GUARDIAN_SEARCH_PATH}",
            params={
                "api-key": self.api_key,
                "q": guardian_query(symbols, config=self.config),
                "from-date": start.date().isoformat(),
                "to-date": end.date().isoformat(),
                "order-by": "newest",
                "page-size": self.config.guardian_page_size,
                "show-fields": "headline,trailText,bodyText,byline,thumbnail,wordcount",
            },
        )
        response.raise_for_status()
        payload = response.json()
        results = payload.get("response", {}).get("results", [])
        if not isinstance(results, list):
            return []

        items: list[dict] = []
        for row in results:
            fields = row.get("fields") or {}
            title = normalize_title(fields.get("headline") or row.get("webTitle"))
            if not title:
                continue
            published_at = isoformat_or_none(row.get("webPublicationDate"))
            published_dt = parse_datetime(published_at)
            if not published_dt or published_dt < start or published_dt > end + timedelta(hours=1):
                continue
            body_text = normalize_title(fields.get("bodyText"))
            trail_text = normalize_title(fields.get("trailText"))
            text = body_text or trail_text
            symbol = guardian_symbol_for_row(row, symbols, self.config)
            if symbol is None and not is_relevant_news_item(
                {
                    "symbol": None,
                    "title": title,
                    "text": text,
                    "url": row.get("webUrl"),
                    "source": "guardian",
                },
                config=self.config,
            ):
                continue
            section = row.get("sectionName") or row.get("sectionId") or "guardian"
            raw_json = {
                "provider": "guardian",
                "raw_content": body_text,
                **row,
            }
            items.append(
                {
                    "symbol": symbol,
                    "title": title,
                    "source": f"guardian:{section}"[:128],
                    "url": normalize_url(row.get("webUrl")),
                    "published_at": published_at,
                    "text": truncate_text(text, 2400),
                    "raw_json": raw_json,
                }
            )
        return items


def guardian_symbol_for_row(
    row: dict,
    symbols: list[str],
    config: NewsProviderConfig,
) -> str | None:
    fields = row.get("fields") or {}
    text = " ".join(
        str(value or "")
        for value in [
            fields.get("headline"),
            row.get("webTitle"),
            fields.get("trailText"),
            fields.get("bodyText"),
            row.get("webUrl"),
        ]
    ).lower()
    for symbol in symbols:
        if matches_any_relevance_term(text, symbol_relevance_terms(symbol, config)):
            return symbol.upper()
    return None


class SecEdgarProvider:
    audit_source = "sec"

    def __init__(
        self,
        *,
        user_agent: str,
        config: NewsProviderConfig,
        http_client=None,
    ):
        self.user_agent = user_agent
        self.config = config
        self.http_client = http_client or httpx.Client(timeout=config.timeout_seconds)
        self._ticker_cik_map: dict[str, dict[str, str]] | None = None

    @property
    def headers(self) -> dict[str, str]:
        return {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "application/json",
        }

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        end = utc_now()
        start = end - timedelta(days=self.config.sec_lookback_days)
        ticker_map = self.get_ticker_cik_map()
        items: list[dict] = []
        for symbol in symbols:
            row = ticker_map.get(symbol.upper())
            if not row:
                continue
            items.extend(self.get_company_filings(symbol.upper(), row, start=start))
        return items

    def get_ticker_cik_map(self) -> dict[str, dict[str, str]]:
        if self._ticker_cik_map is not None:
            return self._ticker_cik_map
        response = self.http_client.get(SEC_COMPANY_TICKERS_URL, headers=self.headers)
        response.raise_for_status()
        payload = response.json()
        ticker_map: dict[str, dict[str, str]] = {}
        if isinstance(payload, dict) and "fields" in payload and "data" in payload:
            fields = list(payload["fields"])
            for values in payload["data"]:
                row = dict(zip(fields, values, strict=False))
                ticker = str(row.get("ticker", "")).upper()
                cik = str(row.get("cik", "")).zfill(10)
                if ticker and cik.strip("0"):
                    ticker_map[ticker] = {
                        "cik": cik,
                        "title": str(row.get("name") or row.get("title") or ticker),
                    }
        elif isinstance(payload, dict):
            for values in payload.values():
                ticker = str(values.get("ticker", "")).upper()
                cik = str(values.get("cik_str", "")).zfill(10)
                if ticker and cik.strip("0"):
                    ticker_map[ticker] = {
                        "cik": cik,
                        "title": str(values.get("title") or ticker),
                    }
        self._ticker_cik_map = ticker_map
        return ticker_map

    def get_company_filings(
        self,
        symbol: str,
        company: dict[str, str],
        *,
        start: datetime,
    ) -> list[dict]:
        cik = company["cik"]
        response = self.http_client.get(
            SEC_SUBMISSIONS_URL.format(cik=cik),
            headers=self.headers,
        )
        response.raise_for_status()
        payload = response.json()
        recent = payload.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        items: list[dict] = []
        for index, form in enumerate(forms):
            form = str(form)
            if form not in SEC_FORMS_OF_INTEREST:
                continue
            published_at = isoformat_or_none(
                list_get(recent.get("acceptanceDateTime"), index)
            ) or isoformat_or_none(list_get(recent.get("filingDate"), index))
            published_dt = parse_datetime(published_at)
            if published_dt and published_dt < start:
                continue
            accession = list_get(recent.get("accessionNumber"), index)
            primary_doc = list_get(recent.get("primaryDocument"), index)
            description = list_get(recent.get("primaryDocDescription"), index)
            filing_date = list_get(recent.get("filingDate"), index)
            report_date = list_get(recent.get("reportDate"), index)
            items_field = list_get(recent.get("items"), index)
            label = sec_form_label(form)
            title = f"{symbol} SEC {form}: {description or label}"
            text = (
                f"{company.get('title', symbol)} filed SEC form {form} ({label}). "
                f"Filing date: {filing_date or 'unknown'}; "
                f"report date: {report_date or 'unknown'}; "
                f"items: {items_field or 'n/a'}."
            )
            raw_json = {
                "cik": cik,
                "company": company,
                "form": form,
                "accessionNumber": accession,
                "filingDate": filing_date,
                "reportDate": report_date,
                "acceptanceDateTime": list_get(recent.get("acceptanceDateTime"), index),
                "primaryDocument": primary_doc,
                "primaryDocDescription": description,
                "items": items_field,
            }
            items.append(
                {
                    "symbol": symbol,
                    "title": title,
                    "source": "sec",
                    "url": build_sec_filing_url(cik, accession, primary_doc),
                    "published_at": published_at,
                    "text": text,
                    "raw_json": raw_json,
                }
            )
        return items


class CompositeNewsProvider:
    def __init__(
        self,
        providers: list[NewsProviderProtocol],
        *,
        config: NewsProviderConfig,
        source_plan: list[dict[str, Any]] | None = None,
    ):
        self.providers = providers
        self.config = config
        self.source_plan = list(source_plan or [])
        self.source_audit: list[dict[str, Any]] = []

    def get_recent_news(self, symbols: list[str]) -> list[dict]:
        items: list[dict] = []
        run_entries: list[dict[str, Any]] = []
        for provider in self.providers:
            source = provider_audit_source(provider)
            try:
                provider_items = provider.get_recent_news(symbols)
                items.extend(provider_items)
                run_entries.append(
                    make_source_audit_entry(
                        source=source,
                        provider=provider.__class__.__name__,
                        status="ok",
                        enabled=True,
                        configured=True,
                        fetched_items=len(provider_items),
                    )
                )
            except Exception as exc:
                logger.warning(
                    "news_provider_failed",
                    extra={
                        "provider": provider.__class__.__name__,
                        "error": str(exc),
                    },
                )
                run_entries.append(
                    make_source_audit_entry(
                        source=source,
                        provider=provider.__class__.__name__,
                        status="failed",
                        enabled=True,
                        configured=True,
                        error=str(exc)[:400],
                    )
                )
        selected = dedupe_and_limit_news_items(
            items,
            max_items_per_symbol=self.config.max_items_per_symbol,
            config=self.config,
        )
        selected_counts: dict[str, int] = {}
        for item in selected:
            source = source_group(item.get("source"))
            selected_counts[source] = selected_counts.get(source, 0) + 1
        audited: list[dict[str, Any]] = [dict(entry) for entry in self.source_plan]
        for entry in run_entries:
            entry["selected_items"] = selected_counts.get(str(entry["source"]), 0)
            audited.append(entry)
        self.source_audit = sorted(
            audited,
            key=lambda entry: (
                AUDIT_SOURCE_ORDER.index(str(entry.get("source")))
                if str(entry.get("source")) in AUDIT_SOURCE_ORDER
                else len(AUDIT_SOURCE_ORDER),
                str(entry.get("source")),
            ),
        )
        return selected


def build_news_provider(settings: Settings | None = None) -> NewsProviderProtocol:
    settings = settings or get_settings()
    config = NewsProviderConfig.from_settings(settings)
    mode = settings.news_provider_mode
    finnhub_key = secret_text(settings.finnhub_api_key)
    newsapi_key = secret_text(settings.newsapi_api_key)
    tavily_key = secret_text(settings.tavily_api_key)
    fmp_key = secret_text(settings.fmp_api_key)
    fred_key = secret_text(settings.fred_api_key)
    guardian_key = secret_text(settings.guardian_api_key)

    if mode == "mock":
        return MockNewsProvider()
    if mode == "finnhub":
        if not finnhub_key:
            raise ValueError("FINNHUB_API_KEY must be set when NEWS_PROVIDER_MODE=finnhub.")
        return FinnhubCompanyNewsProvider(api_key=finnhub_key, config=config)
    if mode == "newsapi":
        if not newsapi_key:
            raise ValueError("NEWSAPI_API_KEY must be set when NEWS_PROVIDER_MODE=newsapi.")
        return NewsApiProvider(api_key=newsapi_key, config=config)
    if mode == "sec":
        return SecEdgarProvider(user_agent=settings.sec_user_agent, config=config)
    if mode == "tavily":
        if not tavily_key:
            raise ValueError("TAVILY_API_KEY must be set when NEWS_PROVIDER_MODE=tavily.")
        return TavilySearchProvider(api_key=tavily_key, config=config)
    if mode == "gdelt":
        return GdeltDocProvider(config=config)
    if mode == "fmp":
        if not fmp_key:
            raise ValueError("FMP_API_KEY must be set when NEWS_PROVIDER_MODE=fmp.")
        return FmpNewsProvider(api_key=fmp_key, config=config)
    if mode == "fred":
        if not fred_key:
            raise ValueError("FRED_API_KEY must be set when NEWS_PROVIDER_MODE=fred.")
        return FredMacroProvider(api_key=fred_key, config=config)
    if mode == "guardian":
        if not guardian_key:
            raise ValueError("GUARDIAN_API_KEY must be set when NEWS_PROVIDER_MODE=guardian.")
        return GuardianContentProvider(api_key=guardian_key, config=config)

    providers: list[NewsProviderProtocol] = []
    source_plan: list[dict[str, Any]] = []
    if settings.news_enable_sec:
        providers.append(SecEdgarProvider(user_agent=settings.sec_user_agent, config=config))
    else:
        source_plan.append(
            make_source_audit_entry(
                source="sec",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if settings.news_enable_finnhub and finnhub_key:
        providers.append(FinnhubCompanyNewsProvider(api_key=finnhub_key, config=config))
    elif settings.news_enable_finnhub:
        source_plan.append(
            make_source_audit_entry(
                source="finnhub",
                status="missing_key",
                enabled=True,
                configured=False,
                error="FINNHUB_API_KEY is not set.",
            )
        )
    else:
        source_plan.append(
            make_source_audit_entry(
                source="finnhub",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if settings.news_enable_newsapi and newsapi_key:
        providers.append(NewsApiProvider(api_key=newsapi_key, config=config))
    elif settings.news_enable_newsapi:
        source_plan.append(
            make_source_audit_entry(
                source="newsapi",
                status="missing_key",
                enabled=True,
                configured=False,
                error="NEWSAPI_API_KEY is not set.",
            )
        )
    else:
        source_plan.append(
            make_source_audit_entry(
                source="newsapi",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if settings.news_enable_tavily and tavily_key:
        providers.append(TavilySearchProvider(api_key=tavily_key, config=config))
    elif settings.news_enable_tavily:
        source_plan.append(
            make_source_audit_entry(
                source="tavily",
                status="missing_key",
                enabled=True,
                configured=False,
                error="TAVILY_API_KEY is not set.",
            )
        )
    else:
        source_plan.append(
            make_source_audit_entry(
                source="tavily",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if settings.news_enable_gdelt:
        providers.append(GdeltDocProvider(config=config))
    else:
        source_plan.append(
            make_source_audit_entry(
                source="gdelt",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if settings.news_enable_fmp and fmp_key:
        providers.append(FmpNewsProvider(api_key=fmp_key, config=config))
    elif settings.news_enable_fmp:
        source_plan.append(
            make_source_audit_entry(
                source="fmp",
                status="missing_key",
                enabled=True,
                configured=False,
                error="FMP_API_KEY is not set.",
            )
        )
    else:
        source_plan.append(
            make_source_audit_entry(
                source="fmp",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if settings.news_enable_fred and fred_key:
        providers.append(FredMacroProvider(api_key=fred_key, config=config))
    elif settings.news_enable_fred:
        source_plan.append(
            make_source_audit_entry(
                source="fred",
                status="missing_key",
                enabled=True,
                configured=False,
                error="FRED_API_KEY is not set.",
            )
        )
    else:
        source_plan.append(
            make_source_audit_entry(
                source="fred",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if settings.news_enable_guardian and guardian_key:
        providers.append(GuardianContentProvider(api_key=guardian_key, config=config))
    elif settings.news_enable_guardian:
        source_plan.append(
            make_source_audit_entry(
                source="guardian",
                status="missing_key",
                enabled=True,
                configured=False,
                error="GUARDIAN_API_KEY is not set.",
            )
        )
    else:
        source_plan.append(
            make_source_audit_entry(
                source="guardian",
                status="disabled",
                enabled=False,
                configured=False,
            )
        )
    if not providers:
        return MockNewsProvider(
            source_plan=source_plan,
            audit_status="mock_fallback",
            audit_error="No configured real news providers were available.",
        )
    return CompositeNewsProvider(providers, config=config, source_plan=source_plan)


NewsProvider = CompositeNewsProvider
