from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import utc_now
from app.db.repositories import JobRunRepository, json_safe
from app.db.session import session_scope

SessionFactory = Callable[[], AbstractContextManager[Session]]

EVENT_LIMIT = 24


def clamp_percent(value: int | float | None) -> int:
    if value is None:
        return 0
    return max(0, min(100, int(round(float(value)))))


def progress_from_result(result_json: Any) -> dict[str, Any]:
    if not isinstance(result_json, dict):
        return {}
    progress = result_json.get("progress")
    return progress if isinstance(progress, dict) else {}


class ProgressReporter:
    """Persist coarse job progress in job_runs.result_json for live UI polling."""

    def __init__(
        self,
        *,
        job_run_id: int,
        action: str,
        session_factory: SessionFactory = session_scope,
    ):
        self.job_run_id = job_run_id
        self.action = action
        self.session_factory = session_factory

    def start(self, *, label: str | None = None, message: str | None = None) -> dict[str, Any]:
        return self._write(
            step_id="start",
            label=label or "启动任务",
            percent=1,
            status="running",
            message=message or "任务开始执行。",
            reset=True,
        )

    def update(
        self,
        step_id: str,
        label: str,
        percent: int | float,
        *,
        message: str | None = None,
        status: str = "running",
    ) -> dict[str, Any]:
        return self._write(
            step_id=step_id,
            label=label,
            percent=percent,
            status=status,
            message=message,
        )

    def complete(self, *, message: str | None = None) -> dict[str, Any]:
        return self._write(
            step_id="finished",
            label="完成",
            percent=100,
            status="finished",
            message=message or "任务已完成。",
        )

    def skip(self, message: str) -> dict[str, Any]:
        return self._write(
            step_id="skipped",
            label="已跳过",
            percent=100,
            status="skipped",
            message=message,
        )

    def retrying(self, message: str) -> dict[str, Any]:
        return self._write(
            step_id="retrying",
            label="等待重试",
            percent=None,
            status="retrying",
            message=message,
        )

    def fail(self, message: str) -> dict[str, Any]:
        return self._write(
            step_id="failed",
            label="失败",
            percent=None,
            status="failed",
            message=message,
        )

    def snapshot(self) -> dict[str, Any]:
        with self.session_factory() as session:
            job_run = JobRunRepository(session).get(self.job_run_id)
            if job_run is None:
                return {}
            return progress_from_result(job_run.result_json)

    def _write(
        self,
        *,
        step_id: str,
        label: str,
        percent: int | float | None,
        status: str,
        message: str | None,
        reset: bool = False,
    ) -> dict[str, Any]:
        now = utc_now()
        timestamp = now.isoformat()
        with self.session_factory() as session:
            repo = JobRunRepository(session)
            job_run = repo.get(self.job_run_id)
            if job_run is None:
                return {}

            payload = dict(job_run.result_json) if isinstance(job_run.result_json, dict) else {}
            previous = {} if reset else progress_from_result(payload)
            resolved_percent = (
                clamp_percent(percent)
                if percent is not None
                else clamp_percent(previous.get("percent"))
            )
            steps = _merge_steps(
                previous.get("steps"),
                step_id=step_id,
                label=label,
                status=status,
                percent=resolved_percent,
                message=message,
                updated_at=timestamp,
            )
            events = (
                list(previous.get("events", []))
                if isinstance(previous.get("events"), list)
                else []
            )
            events.append(
                {
                    "step_id": step_id,
                    "label": label,
                    "status": status,
                    "percent": resolved_percent,
                    "message": message,
                    "updated_at": timestamp,
                }
            )
            progress = {
                "action": self.action,
                "status": status,
                "current_step": step_id,
                "current_step_label": label,
                "percent": resolved_percent,
                "message": message or label,
                "steps": steps,
                "events": events[-EVENT_LIMIT:],
                "updated_at": timestamp,
                "attempt_count": int(job_run.attempt_count or 0),
            }
            payload["progress"] = progress
            job_run.result_json = json_safe(payload)
            job_run.heartbeat_at = now
            job_run.lock_expires_at = now + timedelta(seconds=max(1, job_run.timeout_seconds))
            session.flush()
            return progress


def _merge_steps(
    raw_steps: Any,
    *,
    step_id: str,
    label: str,
    status: str,
    percent: int,
    message: str | None,
    updated_at: str,
) -> list[dict[str, Any]]:
    steps = [dict(step) for step in raw_steps] if isinstance(raw_steps, list) else []
    for step in steps:
        if step.get("id") != step_id and step.get("status") == "running":
            step["status"] = "finished"

    for step in steps:
        if step.get("id") == step_id:
            step.update(
                {
                    "label": label,
                    "status": status,
                    "percent": percent,
                    "message": message,
                    "updated_at": updated_at,
                }
            )
            return steps

    steps.append(
        {
            "id": step_id,
            "label": label,
            "status": status,
            "percent": percent,
            "message": message,
            "updated_at": updated_at,
        }
    )
    return steps
