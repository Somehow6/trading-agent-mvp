from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    llm_provider: Literal["openai", "deepseek"] = Field(
        default="openai",
        validation_alias="LLM_PROVIDER",
    )
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    deepseek_api_key: SecretStr | None = Field(default=None, validation_alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field(
        default="https://api.deepseek.com",
        validation_alias="DEEPSEEK_BASE_URL",
    )
    llm_model: str = Field(default="gpt-4.1-mini", validation_alias="LLM_MODEL")

    alpaca_api_key: SecretStr | None = Field(default=None, validation_alias="ALPACA_API_KEY")
    alpaca_secret_key: SecretStr | None = Field(default=None, validation_alias="ALPACA_SECRET_KEY")
    alpaca_base_url: str = Field(
        default="https://paper-api.alpaca.markets",
        validation_alias="ALPACA_BASE_URL",
    )
    alpaca_data_feed: str = Field(default="iex", validation_alias="ALPACA_DATA_FEED")

    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/trading",
        validation_alias="DATABASE_URL",
    )
    langgraph_checkpointer: Literal["memory", "postgres"] = Field(
        default="memory",
        validation_alias="LANGGRAPH_CHECKPOINTER",
    )
    langgraph_database_url: str | None = Field(
        default=None,
        validation_alias="LANGGRAPH_DATABASE_URL",
    )
    langgraph_setup_checkpointer: bool = Field(
        default=False,
        validation_alias="LANGGRAPH_SETUP_CHECKPOINTER",
    )

    news_provider_mode: Literal[
        "mock",
        "finnhub",
        "newsapi",
        "sec",
        "tavily",
        "gdelt",
        "fmp",
        "fred",
        "guardian",
        "composite",
    ] = Field(
        default="mock",
        validation_alias="NEWS_PROVIDER_MODE",
    )
    finnhub_api_key: SecretStr | None = Field(default=None, validation_alias="FINNHUB_API_KEY")
    newsapi_api_key: SecretStr | None = Field(default=None, validation_alias="NEWSAPI_API_KEY")
    tavily_api_key: SecretStr | None = Field(default=None, validation_alias="TAVILY_API_KEY")
    tavily_base_url: str = Field(
        default="https://api.tavily.com",
        validation_alias="TAVILY_BASE_URL",
    )
    fmp_api_key: SecretStr | None = Field(default=None, validation_alias="FMP_API_KEY")
    fmp_base_url: str = Field(
        default="https://financialmodelingprep.com/stable",
        validation_alias="FMP_BASE_URL",
    )
    fundamentals_provider_mode: Literal["disabled", "mock", "fmp"] = Field(
        default="mock",
        validation_alias="FUNDAMENTALS_PROVIDER_MODE",
    )
    catalyst_provider_mode: Literal["disabled", "mock", "fmp"] = Field(
        default="mock",
        validation_alias="CATALYST_PROVIDER_MODE",
    )
    fred_api_key: SecretStr | None = Field(default=None, validation_alias="FRED_API_KEY")
    fred_base_url: str = Field(
        default="https://api.stlouisfed.org/fred",
        validation_alias="FRED_BASE_URL",
    )
    guardian_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="GUARDIAN_API_KEY",
    )
    guardian_base_url: str = Field(
        default="https://content.guardianapis.com",
        validation_alias="GUARDIAN_BASE_URL",
    )
    sec_user_agent: str = Field(
        default="TradingAgentMVP contact@example.com",
        validation_alias="SEC_USER_AGENT",
    )
    news_lookback_hours: int = Field(default=36, validation_alias="NEWS_LOOKBACK_HOURS")
    news_sec_lookback_days: int = Field(default=7, validation_alias="NEWS_SEC_LOOKBACK_DAYS")
    news_max_items_per_symbol: int = Field(
        default=8,
        validation_alias="NEWS_MAX_ITEMS_PER_SYMBOL",
    )
    news_enable_finnhub: bool = Field(default=True, validation_alias="NEWS_ENABLE_FINNHUB")
    news_enable_newsapi: bool = Field(default=True, validation_alias="NEWS_ENABLE_NEWSAPI")
    news_enable_sec: bool = Field(default=True, validation_alias="NEWS_ENABLE_SEC")
    news_enable_tavily: bool = Field(default=True, validation_alias="NEWS_ENABLE_TAVILY")
    news_enable_gdelt: bool = Field(default=True, validation_alias="NEWS_ENABLE_GDELT")
    news_enable_fmp: bool = Field(default=True, validation_alias="NEWS_ENABLE_FMP")
    news_enable_fred: bool = Field(default=True, validation_alias="NEWS_ENABLE_FRED")
    news_enable_guardian: bool = Field(
        default=True,
        validation_alias="NEWS_ENABLE_GUARDIAN",
    )
    news_tavily_topic: Literal["general", "news", "finance"] = Field(
        default="finance",
        validation_alias="NEWS_TAVILY_TOPIC",
    )
    news_tavily_search_depth: Literal["basic", "advanced"] = Field(
        default="basic",
        validation_alias="NEWS_TAVILY_SEARCH_DEPTH",
    )
    news_tavily_include_raw_content: bool = Field(
        default=True,
        validation_alias="NEWS_TAVILY_INCLUDE_RAW_CONTENT",
    )
    news_tavily_max_results_per_query: int = Field(
        default=3,
        validation_alias="NEWS_TAVILY_MAX_RESULTS_PER_QUERY",
    )
    news_research_topics_csv: str = Field(
        default=(
            "Federal Reserve,inflation,Treasury yields,oil prices,crude oil,Middle East,"
            "Iran,tariffs,semiconductor,artificial intelligence,S&P 500"
        ),
        validation_alias="NEWS_RESEARCH_TOPICS",
    )
    news_market_impact_terms_csv: str = Field(
        default=(
            "earnings,revenue,guidance,outlook,margin,EPS,sales,profit,forecast,"
            "SEC filing,10-Q,10-K,8-K,analyst rating,upgrade,downgrade,price target,"
            "regulation,lawsuit,antitrust,investigation,product launch,partnership,"
            "acquisition,merger,CEO,CFO,capex,capital expenditure,demand,supply chain,"
            "tariff,sanctions,interest rates,inflation,Treasury yields,oil prices,"
            "geopolitical,market volatility"
        ),
        validation_alias="NEWS_MARKET_IMPACT_TERMS",
    )
    news_gdelt_max_records: int = Field(default=20, validation_alias="NEWS_GDELT_MAX_RECORDS")
    news_gdelt_timespan_hours: int = Field(
        default=36,
        validation_alias="NEWS_GDELT_TIMESPAN_HOURS",
    )
    news_gdelt_query: str = Field(
        default="",
        validation_alias="NEWS_GDELT_QUERY",
    )
    news_fmp_stock_news_limit: int = Field(
        default=40,
        validation_alias="NEWS_FMP_STOCK_NEWS_LIMIT",
    )
    news_fmp_enable_profiles: bool = Field(
        default=True,
        validation_alias="NEWS_FMP_ENABLE_PROFILES",
    )
    news_fred_series_csv: str = Field(
        default="DGS10,DGS2,FEDFUNDS,CPIAUCSL,UNRATE,PCEPI",
        validation_alias="NEWS_FRED_SERIES",
    )
    news_guardian_page_size: int = Field(
        default=8,
        validation_alias="NEWS_GUARDIAN_PAGE_SIZE",
    )
    news_http_timeout_seconds: float = Field(
        default=20.0,
        validation_alias="NEWS_HTTP_TIMEOUT_SECONDS",
    )
    news_document_fetch_limit: int = Field(
        default=20,
        validation_alias="NEWS_DOCUMENT_FETCH_LIMIT",
    )
    news_full_text_max_chars: int = Field(
        default=80_000,
        validation_alias="NEWS_FULL_TEXT_MAX_CHARS",
    )

    trading_mode: Literal["research_only", "paper_propose", "paper_auto"] = Field(
        default="research_only",
        validation_alias="TRADING_MODE",
    )
    watchlist_csv: str = Field(default="SPY,QQQ,AAPL,MSFT,NVDA", validation_alias="WATCHLIST")
    timezone: str = Field(default="America/New_York", validation_alias="TIMEZONE")

    max_single_order_notional: float = Field(
        default=1000.0,
        validation_alias="MAX_SINGLE_ORDER_NOTIONAL",
    )
    min_order_notional: float = Field(default=100.0, validation_alias="MIN_ORDER_NOTIONAL")
    max_symbol_weight: float = Field(default=0.8, validation_alias="MAX_SYMBOL_WEIGHT")
    max_portfolio_gross_exposure: float = Field(
        default=1.0,
        validation_alias="MAX_PORTFOLIO_GROSS_EXPOSURE",
    )
    high_volatility_cutoff: float = Field(
        default=0.55,
        validation_alias="HIGH_VOLATILITY_CUTOFF",
    )
    high_correlation_cutoff: float = Field(
        default=0.85,
        validation_alias="HIGH_CORRELATION_CUTOFF",
    )
    allow_market_orders: bool = Field(default=False, validation_alias="ALLOW_MARKET_ORDERS")
    auto_trading_enabled: bool = Field(default=True, validation_alias="AUTO_TRADING_ENABLED")
    require_market_open_for_paper_execution: bool = Field(
        default=True,
        validation_alias="REQUIRE_MARKET_OPEN_FOR_PAPER_EXECUTION",
    )
    auto_cancel_stale_orders: bool = Field(
        default=False,
        validation_alias="AUTO_CANCEL_STALE_ORDERS",
    )
    stale_order_cancel_minutes: int = Field(
        default=120,
        validation_alias="STALE_ORDER_CANCEL_MINUTES",
    )

    job_max_attempts: int = Field(default=2, validation_alias="JOB_MAX_ATTEMPTS")
    job_retry_backoff_seconds: int = Field(
        default=5,
        validation_alias="JOB_RETRY_BACKOFF_SECONDS",
    )
    job_timeout_seconds: int = Field(default=900, validation_alias="JOB_TIMEOUT_SECONDS")
    job_heartbeat_interval_seconds: int = Field(
        default=20,
        validation_alias="JOB_HEARTBEAT_INTERVAL_SECONDS",
    )

    langfuse_secret_key: SecretStr | None = Field(
        default=None,
        validation_alias="LANGFUSE_SECRET_KEY",
    )
    langfuse_public_key: SecretStr | None = Field(
        default=None,
        validation_alias="LANGFUSE_PUBLIC_KEY",
    )
    langfuse_host: str = Field(
        default="https://us.cloud.langfuse.com",
        validation_alias="LANGFUSE_HOST",
    )
    model_fallback_chain_csv: str = Field(
        default="",
        validation_alias="MODEL_FALLBACK_CHAIN",
    )
    report_workflows_enabled: bool = Field(
        default=True,
        validation_alias="REPORT_WORKFLOWS_ENABLED",
    )
    thesis_review_days: int = Field(default=5, validation_alias="THESIS_REVIEW_DAYS")
    evaluation_benchmark_symbol: str = Field(
        default="SPY",
        validation_alias="EVALUATION_BENCHMARK_SYMBOL",
    )

    @property
    def watchlist(self) -> list[str]:
        return [
            symbol.strip().upper() for symbol in self.watchlist_csv.split(",") if symbol.strip()
        ]

    @property
    def news_research_topics(self) -> list[str]:
        return parse_csv_terms(self.news_research_topics_csv)

    @property
    def news_market_impact_terms(self) -> list[str]:
        return parse_csv_terms(self.news_market_impact_terms_csv)

    @property
    def news_fred_series(self) -> list[str]:
        return [term.upper() for term in parse_csv_terms(self.news_fred_series_csv)]

    @property
    def model_fallback_chain(self) -> list[str]:
        configured = parse_csv_terms(self.model_fallback_chain_csv)
        if configured:
            return configured
        if self.llm_provider == "deepseek":
            return [self.llm_model, "deepseek-chat", "gpt-4.1-mini"]
        return [self.llm_model, "gpt-4.1-mini"]

    @property
    def llm_api_key(self) -> SecretStr | None:
        if self.llm_provider == "deepseek":
            return self.deepseek_api_key
        return self.openai_api_key

    @property
    def llm_base_url(self) -> str | None:
        if self.llm_provider == "deepseek":
            return self.deepseek_base_url
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()


def parse_csv_terms(value: str) -> list[str]:
    return [term.strip() for term in value.split(",") if term.strip()]
