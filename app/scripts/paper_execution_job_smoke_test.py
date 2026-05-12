from __future__ import annotations

import argparse
import json

from app.config.settings import get_settings
from app.jobs.paper_execution_job import PaperExecutionJob
from app.scripts.research_signal_job_smoke_test import make_sqlite_session_factory


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run full Alpaca paper execution loop.")
    parser.add_argument(
        "--symbols",
        default=None,
        help="Comma-separated symbols. Defaults to WATCHLIST.",
    )
    parser.add_argument(
        "--sqlite-path",
        default=None,
        help="Optional local SQLite DB path for smoke tests when Postgres is unavailable.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    settings = get_settings()
    watchlist = (
        [symbol.strip().upper() for symbol in args.symbols.split(",") if symbol.strip()]
        if args.symbols
        else settings.watchlist
    )
    session_factory = make_sqlite_session_factory(args.sqlite_path) if args.sqlite_path else None
    job = (
        PaperExecutionJob.from_settings(settings=settings, session_factory=session_factory)
        if session_factory
        else PaperExecutionJob.from_settings(settings=settings)
    )
    result = job.run(watchlist=watchlist)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
