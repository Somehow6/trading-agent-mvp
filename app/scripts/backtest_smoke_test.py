from __future__ import annotations

import argparse
import json
from datetime import date

from app.jobs.backtest_job import BacktestJob


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run deterministic backtest smoke test.")
    parser.add_argument("--name", default="smoke-backtest")
    parser.add_argument("--start-date", default="2026-01-05")
    parser.add_argument("--end-date", default="2026-01-16")
    parser.add_argument("--initial-cash", type=float, default=100_000.0)
    parser.add_argument("--watchlist", default="SPY,QQQ")
    parser.add_argument("--seed-demo-data", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    watchlist = [symbol.strip().upper() for symbol in args.watchlist.split(",") if symbol.strip()]
    result = BacktestJob().run(
        name=args.name,
        start_date=date.fromisoformat(args.start_date),
        end_date=date.fromisoformat(args.end_date),
        watchlist=watchlist,
        initial_cash=args.initial_cash,
        seed_demo_data_enabled=args.seed_demo_data,
    )
    print(
        json.dumps(
            {
                "experiment_id": result["experiment_id"],
                "metrics": result["metrics"],
                "quality": result["quality"],
                "report_head": "\n".join((result["report_markdown"] or "").splitlines()[:18]),
            },
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
