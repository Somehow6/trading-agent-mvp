from app.jobs.scheduler import build_scheduler, describe_scheduled_jobs


def test_describe_scheduled_jobs_lists_core_jobs() -> None:
    specs = describe_scheduled_jobs()

    assert [spec["name"] for spec in specs] == [
        "reconciliation",
        "daily_report",
    ]


def test_build_scheduler_registers_jobs_without_starting() -> None:
    calls = []
    scheduler = build_scheduler(
        jobs={
            "paper_execution": lambda: calls.append("paper_execution"),
            "reconciliation": lambda: calls.append("reconciliation"),
            "daily_report": lambda: calls.append("daily_report"),
        }
    )

    assert {job.id for job in scheduler.get_jobs()} == {
        "reconciliation",
        "daily_report",
    }
    assert calls == []
