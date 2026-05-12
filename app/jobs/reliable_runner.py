from __future__ import annotations

import hashlib
import inspect
import os
import socket
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.config.settings import Settings, get_settings
from app.db.models import utc_now
from app.db.repositories import JobRunRepository
from app.db.session import engine as default_engine
from app.db.session import session_scope
from app.jobs.progress import ProgressReporter, progress_from_result

RunAction = Callable[..., dict[str, Any]]
SessionFactory = Callable

TERMINAL_JOB_STATUSES = {"finished", "failed", "timed_out", "skipped"}
RERUNNABLE_JOB_STATUSES = {"finished", "failed", "timed_out", "skipped"}


def advisory_lock_key(job_type: str) -> int:
    digest = hashlib.sha256(f"job-run:{job_type}".encode()).digest()[:8]
    return int.from_bytes(digest, byteorder="big", signed=True)


@contextmanager
def advisory_job_lock(
    job_type: str,
    *,
    db_engine: Engine = default_engine,
):
    conn = db_engine.connect()
    acquired = True
    lock_key = advisory_lock_key(job_type)
    try:
        if conn.dialect.name == "postgresql":
            acquired = bool(
                conn.scalar(
                    text("select pg_try_advisory_lock(:lock_key)"),
                    {"lock_key": lock_key},
                )
            )
        yield acquired
    finally:
        if acquired and conn.dialect.name == "postgresql":
            conn.scalar(
                text("select pg_advisory_unlock(:lock_key)"),
                {"lock_key": lock_key},
            )
        conn.close()


def make_lock_owner(job_run_id: int, action: str) -> str:
    hostname = socket.gethostname().split(".")[0]
    return f"{hostname}:{os.getpid()}:{action}:job-{job_run_id}"


class JobHeartbeat:
    def __init__(
        self,
        *,
        job_run_id: int,
        locked_by: str,
        interval_seconds: int,
        session_factory: SessionFactory = session_scope,
    ):
        self.job_run_id = job_run_id
        self.locked_by = locked_by
        self.interval_seconds = max(1, interval_seconds)
        self.session_factory = session_factory
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            with self.session_factory() as session:
                repo = JobRunRepository(session)
                job_run = repo.get(self.job_run_id)
                if job_run is None or job_run.status != "running":
                    return
                repo.mark_heartbeat(job_run, locked_by=self.locked_by)


def expire_stale_job_runs(*, session_factory: SessionFactory = session_scope) -> list[int]:
    with session_factory() as session:
        expired = JobRunRepository(session).expire_stale_jobs()
        return [int(job.id) for job in expired]


def call_run_action(
    run_action: RunAction,
    action: str,
    progress: ProgressReporter,
) -> dict[str, Any]:
    try:
        signature = inspect.signature(run_action)
    except (TypeError, ValueError):
        return run_action(action)

    parameters = signature.parameters
    if "progress" in parameters or any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    ):
        return run_action(action, progress=progress)

    positional_parameters = [
        parameter
        for parameter in parameters.values()
        if parameter.kind
        in {
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        }
    ]
    if len(positional_parameters) >= 2:
        return run_action(action, progress)
    return run_action(action)


def merge_result_progress(
    result: dict[str, Any],
    progress: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(result or {})
    if progress:
        merged["progress"] = progress
    return merged


def execute_reliable_job(
    *,
    job_run_id: int,
    action: str,
    run_action: RunAction,
    settings: Settings | None = None,
    db_engine: Engine = default_engine,
    session_factory: SessionFactory = session_scope,
) -> None:
    settings = settings or get_settings()
    lock_owner = make_lock_owner(job_run_id, action)
    expire_stale_job_runs(session_factory=session_factory)
    progress = ProgressReporter(
        job_run_id=job_run_id,
        action=action,
        session_factory=session_factory,
    )

    with advisory_job_lock(action, db_engine=db_engine) as acquired:
        if not acquired:
            progress.skip("同类型任务正在运行，本次任务已跳过。")
            with session_factory() as session:
                repo = JobRunRepository(session)
                job_run = repo.get(job_run_id)
                if job_run is not None:
                    repo.mark_skipped(
                        job_run,
                        "同类型任务正在运行，本次任务已跳过。",
                    )
            return

        while True:
            with session_factory() as session:
                repo = JobRunRepository(session)
                job_run = repo.get(job_run_id)
                if job_run is None or job_run.status in TERMINAL_JOB_STATUSES:
                    return
                repo.mark_running(job_run, locked_by=lock_owner)
                attempt_count = int(job_run.attempt_count)
                max_attempts = int(job_run.max_attempts)
                timeout_seconds = int(job_run.timeout_seconds)
            progress.start(message="任务进入执行队列，正在初始化。")

            heartbeat = JobHeartbeat(
                job_run_id=job_run_id,
                locked_by=lock_owner,
                interval_seconds=min(settings.job_heartbeat_interval_seconds, timeout_seconds),
                session_factory=session_factory,
            )
            heartbeat.start()
            try:
                result = call_run_action(run_action, action, progress)
            except Exception as exc:
                heartbeat.stop()
                error = str(exc)
                should_retry = attempt_count < max_attempts
                if should_retry:
                    progress.retrying(error)
                else:
                    progress.fail(error)
                with session_factory() as session:
                    repo = JobRunRepository(session)
                    job_run = repo.get(job_run_id)
                    if job_run is None:
                        return
                    if should_retry:
                        delay = max(0, settings.job_retry_backoff_seconds) * attempt_count
                        next_run_at = utc_now() + timedelta(seconds=delay)
                        repo.mark_retrying(
                            job_run,
                            error=error,
                            next_run_at=next_run_at,
                        )
                    else:
                        repo.mark_failed(job_run, error)
                if should_retry:
                    if delay > 0:
                        time.sleep(delay)
                    continue
                return

            heartbeat.stop()
            if result.get("skipped"):
                progress_snapshot = progress.skip(
                    str(result.get("reason") or "任务被执行守卫跳过。")
                )
            else:
                progress_snapshot = progress.complete(message="任务已完成。")
            result_with_progress = merge_result_progress(result, progress_snapshot)
            with session_factory() as session:
                repo = JobRunRepository(session)
                job_run = repo.get(job_run_id)
                if job_run is not None:
                    stored_progress = progress_from_result(job_run.result_json)
                    if stored_progress:
                        result_with_progress = merge_result_progress(result, stored_progress)
                    cycle_id = result.get("cycle_id") or result.get("context", {}).get(
                        "latest_cycle_id"
                    )
                    if result.get("skipped"):
                        repo.mark_skipped(
                            job_run,
                            str(result.get("reason") or "任务被执行守卫跳过。"),
                            cycle_id=str(cycle_id) if cycle_id else None,
                            result_json=result_with_progress,
                        )
                    else:
                        repo.mark_finished(
                            job_run,
                            cycle_id=str(cycle_id) if cycle_id else None,
                            result_json=result_with_progress,
                        )
            return
