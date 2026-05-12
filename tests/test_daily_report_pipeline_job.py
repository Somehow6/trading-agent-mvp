from app.config.settings import Settings
from app.jobs.daily_report_pipeline_job import DailyReportPipelineJob


class FakeResearchSignalJob:
    def run(self, watchlist=None):
        return {
            "cycle_id": "cycle-1",
            "watchlist": watchlist or ["SPY", "QQQ"],
            "saved": {"news_items": 12, "llm_events": 2, "signals": 1},
            "errors": [],
        }


class FakeNewsDocumentJob:
    def __init__(self):
        self.cycle_id = None
        self.limit = None

    def run(self, *, cycle_id=None, limit=None):
        self.cycle_id = cycle_id
        self.limit = limit
        return {"cycle_id": cycle_id, "saved": {"news_documents": 9}}


class FakeDailyReportJob:
    def __init__(self):
        self.cycle_id = None

    def run(self, *, cycle_id=None, report_type="postmarket"):
        self.cycle_id = cycle_id
        return {
            "report_id": 1,
            "report_date": "2026-05-08",
            "title": "Report",
            "context": {
                "latest_cycle_id": cycle_id,
                "document_coverage": {"cycle_document_count": 9},
            },
        }


def test_daily_report_pipeline_runs_documents_and_report_for_same_cycle() -> None:
    news_document_job = FakeNewsDocumentJob()
    daily_report_job = FakeDailyReportJob()
    job = DailyReportPipelineJob(
        research_signal_job=FakeResearchSignalJob(),
        news_document_job=news_document_job,
        daily_report_job=daily_report_job,
        settings=Settings(
            _env_file=None,
            NEWS_DOCUMENT_FETCH_LIMIT=5,
            NEWS_MAX_ITEMS_PER_SYMBOL=4,
        ),
    )

    result = job.run(watchlist=["SPY", "QQQ"])

    assert result["cycle_id"] == "cycle-1"
    assert news_document_job.cycle_id == "cycle-1"
    assert daily_report_job.cycle_id == "cycle-1"
    assert news_document_job.limit == 12
    assert result["saved"]["news_documents"] == 9
