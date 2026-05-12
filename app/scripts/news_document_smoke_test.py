from __future__ import annotations

import argparse
import json

from app.jobs.news_document_job import NewsDocumentJob


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fetch article/SEC full text for recent news.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Refetch recent items even when a news_documents row already exists.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    result = NewsDocumentJob().run(limit=args.limit, force=args.force)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
