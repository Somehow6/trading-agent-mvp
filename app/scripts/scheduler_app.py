from __future__ import annotations

import argparse
import json

from app.jobs.scheduler import (
    build_scheduler,
    describe_scheduled_jobs,
    job_callable_map,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Trading agent scheduler.")
    parser.add_argument(
        "mode",
        choices=["list", "once", "start"],
        help="list jobs, run one job once, or start the blocking scheduler.",
    )
    parser.add_argument(
        "--job",
        choices=["paper_execution", "reconciliation", "daily_report"],
        default=None,
        help="Required for mode=once.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.mode == "list":
        print(json.dumps(describe_scheduled_jobs(), ensure_ascii=False, indent=2))
        return

    if args.mode == "once":
        if args.job is None:
            raise SystemExit("--job is required when mode=once.")
        result = job_callable_map()[args.job]()
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return

    scheduler = build_scheduler()
    scheduler.start()


if __name__ == "__main__":
    main()
