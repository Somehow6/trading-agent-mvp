from __future__ import annotations

import argparse
import json

from app.jobs.daily_report_job import DailyReportJob
from app.jobs.daily_report_pipeline_job import DailyReportPipelineJob
from app.scripts.research_signal_job_smoke_test import make_sqlite_session_factory


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate and save a daily report.")
    parser.add_argument(
        "--sqlite-path",
        default=None,
        help="Optional local SQLite DB path for smoke tests when Postgres is unavailable.",
    )
    parser.add_argument(
        "--from-existing-context",
        action="store_true",
        help="Debug only: generate a report from the latest saved context without fresh research.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    session_factory = make_sqlite_session_factory(args.sqlite_path) if args.sqlite_path else None
    if args.from_existing_context:
        job = (
            DailyReportJob(session_factory=session_factory) if session_factory else DailyReportJob()
        )
    else:
        job = (
            DailyReportPipelineJob.from_settings(session_factory=session_factory)
            if session_factory
            else DailyReportPipelineJob.from_settings()
        )
    result = job.run()
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
