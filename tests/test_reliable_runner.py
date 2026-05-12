from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import Settings
from app.db.models import Base, utc_now
from app.db.repositories import JobRunRepository
from app.jobs import reliable_runner
from app.jobs.reliable_runner import execute_reliable_job, expire_stale_job_runs


def make_session_factory(tmp_path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'jobs.sqlite'}", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    @contextmanager
    def scoped_session() -> Generator[Session, None, None]:
        session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    return engine, scoped_session


def test_execute_reliable_job_retries_and_finishes(tmp_path) -> None:
    engine, scoped_session = make_session_factory(tmp_path)
    settings = Settings(
        _env_file=None,
        JOB_RETRY_BACKOFF_SECONDS=0,
        JOB_HEARTBEAT_INTERVAL_SECONDS=1,
    )
    with scoped_session() as session:
        job = JobRunRepository(session).create_queued(
            "research",
            max_attempts=2,
            timeout_seconds=30,
        )
        job_id = job.id

    calls = 0

    def action(_action: str) -> dict:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("temporary failure")
        return {"cycle_id": "cycle-retry", "ok": True}

    execute_reliable_job(
        job_run_id=job_id,
        action="research",
        run_action=action,
        settings=settings,
        db_engine=engine,
        session_factory=scoped_session,
    )

    with scoped_session() as session:
        saved = JobRunRepository(session).get(job_id)
        assert saved is not None
        assert saved.status == "finished"
        assert saved.attempt_count == 2
        assert saved.cycle_id == "cycle-retry"
        assert saved.result_json["ok"] is True


def test_execute_reliable_job_persists_live_progress(tmp_path) -> None:
    engine, scoped_session = make_session_factory(tmp_path)
    settings = Settings(
        _env_file=None,
        JOB_RETRY_BACKOFF_SECONDS=0,
        JOB_HEARTBEAT_INTERVAL_SECONDS=1,
    )
    with scoped_session() as session:
        job = JobRunRepository(session).create_queued(
            "daily_report",
            max_attempts=1,
            timeout_seconds=30,
        )
        job_id = job.id

    def action(_action: str, progress) -> dict:
        progress.update(
            "research.discovery",
            "网页发现",
            25,
            message="搜索重大事件补充信息。",
        )
        return {"cycle_id": "cycle-progress", "ok": True}

    execute_reliable_job(
        job_run_id=job_id,
        action="daily_report",
        run_action=action,
        settings=settings,
        db_engine=engine,
        session_factory=scoped_session,
    )

    with scoped_session() as session:
        saved = JobRunRepository(session).get(job_id)
        assert saved is not None
        assert saved.status == "finished"
        assert saved.result_json["progress"]["percent"] == 100
        assert saved.result_json["progress"]["current_step_label"] == "完成"
        step_labels = [step["label"] for step in saved.result_json["progress"]["steps"]]
        assert "网页发现" in step_labels


def test_execute_reliable_job_skips_when_lock_is_busy(tmp_path, monkeypatch) -> None:
    engine, scoped_session = make_session_factory(tmp_path)
    settings = Settings(_env_file=None)
    with scoped_session() as session:
        job = JobRunRepository(session).create_queued("daily_report")
        job_id = job.id

    @contextmanager
    def busy_lock(*args, **kwargs):
        yield False

    monkeypatch.setattr(reliable_runner, "advisory_job_lock", busy_lock)

    execute_reliable_job(
        job_run_id=job_id,
        action="daily_report",
        run_action=lambda _action: {"cycle_id": "should-not-run"},
        settings=settings,
        db_engine=engine,
        session_factory=scoped_session,
    )

    with scoped_session() as session:
        saved = JobRunRepository(session).get(job_id)
        assert saved is not None
        assert saved.status == "skipped"
        assert "同类型任务正在运行" in (saved.error or "")


def test_expire_stale_job_runs_marks_timed_out(tmp_path) -> None:
    _engine, scoped_session = make_session_factory(tmp_path)
    with scoped_session() as session:
        repo = JobRunRepository(session)
        job = repo.create_queued("reconciliation", timeout_seconds=1)
        repo.mark_running(job, locked_by="test")
        job.lock_expires_at = utc_now() - timedelta(seconds=1)
        job_id = job.id

    expired = expire_stale_job_runs(session_factory=scoped_session)

    with scoped_session() as session:
        saved = JobRunRepository(session).get(job_id)
        assert expired == [job_id]
        assert saved is not None
        assert saved.status == "timed_out"
