from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime

from app.agents.graph import build_research_graph
from app.config.settings import get_settings
from app.data.alpaca_market_data import AlpacaMarketData
from app.data.news_provider import MockNewsProvider


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LangGraph research agent smoke test.")
    parser.add_argument(
        "--symbols",
        default=None,
        help="Comma-separated symbols. Defaults to WATCHLIST.",
    )
    parser.add_argument("--days", type=int, default=260)
    parser.add_argument("--skip-market-data", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    watchlist = (
        [symbol.strip().upper() for symbol in args.symbols.split(",") if symbol.strip()]
        if args.symbols
        else settings.watchlist
    )
    as_of = datetime.now(UTC).isoformat()

    if args.skip_market_data:
        market_snapshot = {}
    else:
        market_data = AlpacaMarketData.from_settings(settings)
        market_snapshot = market_data.get_snapshot_features(watchlist, days=args.days)

    news_items = MockNewsProvider().get_recent_news(watchlist)
    graph = build_research_graph()
    initial_state = {
        "watchlist": watchlist,
        "market_snapshot": market_snapshot,
        "news_items": news_items,
        "as_of": as_of,
        "raw_research_notes": "",
        "events": [],
        "daily_summary": "",
        "errors": [],
        "model_name": settings.llm_model,
        "agent_trace": [],
    }
    result = graph.invoke(
        initial_state,
        config={"configurable": {"thread_id": f"research-smoke-{as_of}"}},
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
