from __future__ import annotations

import argparse
import json
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import get_settings
from app.db.models import Base
from app.db.session import session_scope
from app.jobs.research_signal_job import ResearchSignalJob


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run research agent and save signals.")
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


def make_sqlite_session_factory(path: str):
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite+pysqlite:///{db_path}", future=True)
    Base.metadata.create_all(engine)
    local_session = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    @contextmanager
    def sqlite_session_scope() -> Generator[Session, None, None]:
        session = local_session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    return sqlite_session_scope


def main() -> None:
    args = parse_args()
    settings = get_settings()
    watchlist = (
        [symbol.strip().upper() for symbol in args.symbols.split(",") if symbol.strip()]
        if args.symbols
        else settings.watchlist
    )
    selected_session_scope = (
        make_sqlite_session_factory(args.sqlite_path) if args.sqlite_path else session_scope
    )

    job = ResearchSignalJob.from_settings(
        settings=settings,
        session_factory=selected_session_scope,
    )
    result = job.run(watchlist=watchlist)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
