from __future__ import annotations

import argparse
import json
from collections import Counter

from app.config.settings import get_settings
from app.data.news_provider import build_news_provider


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch recent news from configured providers.")
    parser.add_argument(
        "--symbols",
        default=None,
        help="Comma-separated symbols. Defaults to WATCHLIST.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum items to print.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    symbols = (
        [symbol.strip().upper() for symbol in args.symbols.split(",") if symbol.strip()]
        if args.symbols
        else settings.watchlist
    )
    provider = build_news_provider(settings)
    items = provider.get_recent_news(symbols)
    source_counts = Counter(item.get("source", "unknown").split(":", 1)[0] for item in items)
    payload = {
        "provider": provider.__class__.__name__,
        "symbols": symbols,
        "count": len(items),
        "source_counts": dict(source_counts),
        "items": items[: max(0, args.limit)],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
