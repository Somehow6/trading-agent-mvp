from __future__ import annotations

import argparse
import json

from app.config.settings import get_settings
from app.data.alpaca_market_data import AlpacaMarketData


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Alpaca market data smoke test.")
    parser.add_argument(
        "--symbols",
        default=None,
        help="Comma-separated symbols. Defaults to WATCHLIST.",
    )
    parser.add_argument("--days", type=int, default=260)
    parser.add_argument(
        "--show-bars",
        action="store_true",
        help="Print the latest raw bar per symbol.",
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

    market_data = AlpacaMarketData.from_settings(settings)
    bars = market_data.get_daily_bars(symbols, days=args.days)
    snapshot = market_data.get_snapshot_features(symbols, days=args.days)

    print(
        json.dumps(
            {
                "symbols": symbols,
                "feed": settings.alpaca_data_feed,
                "bar_count": int(len(bars)),
                "snapshot": snapshot,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
    )

    if args.show_bars and not bars.empty:
        latest = bars.sort_values("ts").groupby("symbol").tail(1)
        print("\n== latest_bars ==")
        print(latest.to_json(orient="records", date_format="iso", indent=2))


if __name__ == "__main__":
    main()
