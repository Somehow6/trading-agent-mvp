from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import Settings
from app.db.models import Base, DailyReport, LLMEvent, Signal, StrategyRun
from app.db.repositories import JobRunRepository
from app.web.dashboard import (
    build_cycle_detail_state,
    build_dashboard_state,
    build_job_detail_state,
    display_report_title,
    evidence_quality_label,
    mask_database_url,
    render_markdown,
    risk_review_label,
)
from app.web.job_actions import (
    canonical_dashboard_action,
    dashboard_action_label,
)


def make_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)
    return session_factory()


def memory_settings() -> Settings:
    return Settings(_env_file=None, LANGGRAPH_CHECKPOINTER="memory")


def test_mask_database_url_hides_password() -> None:
    masked = mask_database_url("postgresql+psycopg://postgres:secret@localhost:5432/trading")

    assert "secret" not in masked
    assert "***" in masked


def test_render_markdown_handles_daily_report_format() -> None:
    html = str(render_markdown("## 标题\n\n- **风险**：高\n1. `SPY` neutral"))

    assert "<h3>标题</h3>" in html
    assert "<ul>" in html
    assert "<strong>风险</strong>" in html
    assert "<ol>" in html
    assert "<code>SPY</code>" in html


def test_render_markdown_handles_tables_and_links() -> None:
    html = str(
        render_markdown(
            "\n".join(
                [
                    "| 标的 | 方向 | 来源 |",
                    "|------|------|------|",
                    "| AAPL | 中性 | [10-Q](https://www.sec.gov/example) |",
                ]
            )
        )
    )

    assert '<table class="markdown-table">' in html
    assert "<th>标的</th>" in html
    assert "<td>AAPL</td>" in html
    assert 'href="https://www.sec.gov/example"' in html


def test_dashboard_action_labels_keep_legacy_alias_out_of_templates() -> None:
    assert canonical_dashboard_action("research_report") == "daily_report"
    assert dashboard_action_label("research_report") == "生成日报"
    assert dashboard_action_label("daily_report") == "生成日报"


def test_dashboard_template_keeps_report_as_popup_layer() -> None:
    template = Path("app/web/templates/dashboard.html").read_text()

    assert "工程化投资委员会" in template
    assert "决策闭环" in template
    assert "打开研究报告" in template
    assert "data-report-dialog" in template
    assert "<dialog" in template


def test_dashboard_template_does_not_expose_internal_copy_in_overview() -> None:
    template = Path("app/web/templates/dashboard.html").read_text()
    forbidden_phrases = [
        "首页先回答",
        "研究报告保留为",
        "闭环主线是",
        "Closed Loop Decision System",
        "Engineering Committee",
        "Engineering Investment Committee",
        "证据门",
        "风险门",
        "门禁",
    ]

    for phrase in forbidden_phrases:
        assert phrase not in template

    assert "<h2>{{ state.brief.title }}</h2>" not in template


def test_dashboard_status_labels_use_plain_user_language() -> None:
    assert evidence_quality_label({"status": "pass"}) == "可用"
    assert evidence_quality_label({"status": "warn"}) == "需复核"
    assert risk_review_label({"status": "pass"}) == "无重大风险标志"
    assert risk_review_label({"status": "warn"}) == "有风险提示"


def test_display_report_title_localizes_legacy_generated_title() -> None:
    assert (
        display_report_title(
            {
                "title": "Trading Agent Daily Report - 2026-05-09",
                "report_date": date(2026, 5, 9),
            }
        )
        == "投资研究日报 - 2026-05-09"
    )
    assert (
        display_report_title({"title": "自定义报告", "report_date": date(2026, 5, 9)})
        == "自定义报告"
    )


def test_build_dashboard_state_reads_latest_research() -> None:
    session = make_session()
    now = datetime.now(UTC)
    session.add(
        StrategyRun(
            cycle_id="cycle-1",
            mode="paper_auto",
            status="finished",
            started_at=now,
            ended_at=now,
            metadata_json={
                "daily_summary": "summary",
                "agent_trace": [{"agent": "risk_agent", "status": "ok"}],
                "risk_assessment": {"overall_risk_level": "medium"},
                "source_audit": [{"source": "guardian", "status": "ok"}],
                "source_audit_summary": {"ok_sources": ["guardian"], "uses_mock": False},
            },
        )
    )
    session.add(
        LLMEvent(
            cycle_id="cycle-1",
            symbol="SPY",
            event_type="macro",
            direction="neutral",
            confidence=0.5,
            risk_flags=["rates"],
            summary="Rates remain in focus.",
            sources=["mock"],
            model_name="test",
        )
    )
    session.add(
        Signal(
            cycle_id="cycle-1",
            strategy_name="spy-trend-v1",
            symbol="QQQ",
            ts=now,
            signal="target_long",
            target_weight=0.4,
            confidence=1.0,
        )
    )
    session.add(
        DailyReport(
            cycle_id="cycle-1",
            report_date=date(2026, 5, 3),
            report_type="postmarket",
            title="Report",
            content="## Daily report content.",
            raw_json={
                "events": [{"symbol": "SPY", "summary": "Macro risk"}],
                "signals": [{"symbol": "QQQ", "target_weight": 0.4}],
                "source_audit_summary": {"ok_sources": ["guardian"], "uses_mock": False},
                "structured_report": {
                    "investment_committee": {
                        "symbol": "QQQ",
                        "rating": "Hold",
                        "action": "QQQ: 策略目标权重 40%，维持既有暴露。",
                        "confidence": 0.55,
                        "evidence_ids": ["D1"],
                        "risk_flags": [],
                    }
                },
            },
        )
    )
    session.commit()

    state = build_dashboard_state(
        session=session,
        settings=memory_settings(),
        include_broker=False,
    )

    assert state["counts"]["strategy_runs"] == 1
    assert state["counts"]["llm_events"] == 1
    assert state["counts"]["signals"] == 1
    assert state["latest_run"]["cycle_id"] == "cycle-1"
    assert state["latest_research"]["daily_summary"] == "summary"
    assert state["latest_research"]["agent_trace"][0]["agent"] == "risk_agent"
    assert state["latest_research"]["source_audit_summary"]["ok_sources"] == ["guardian"]
    assert state["latest_report"]["title"] == "Report"
    assert state["selected_report"]["title"] == "Report"
    assert state["report_context"]["events"][0]["symbol"] == "SPY"
    assert state["committee_loop"]["decision"]["rating"] == "Hold"
    assert state["committee_loop"]["stages"][0]["key"] == "research"
    assert state["brief"]["stats"][0] == {"label": "成功信源", "value": 1}
    assert state["dashboard_nav"][0] == {
        "href": "#overview",
        "label": "概览",
        "meta": "总览",
    }
    assert state["dashboard_nav"][-1]["href"] == "#execution"
    assert state["recent"]["report_list"][0]["selected"] is True


def test_build_dashboard_state_can_select_historical_report() -> None:
    session = make_session()
    older = DailyReport(
        cycle_id="cycle-old",
        report_date=date(2026, 5, 1),
        report_type="postmarket",
        title="Older Report",
        content="older",
        raw_json={"events": []},
    )
    latest = DailyReport(
        cycle_id="cycle-new",
        report_date=date(2026, 5, 2),
        report_type="postmarket",
        title="Latest Report",
        content="latest",
        raw_json={"events": []},
    )
    session.add_all([older, latest])
    session.commit()

    state = build_dashboard_state(
        session=session,
        settings=memory_settings(),
        include_broker=False,
        report_id=older.id,
    )

    assert state["selected_report"]["title"] == "Older Report"
    selected = [row for row in state["recent"]["report_list"] if row["selected"]]
    assert selected[0]["id"] == older.id


def test_build_cycle_detail_state_groups_cycle_records() -> None:
    session = make_session()
    now = datetime.now(UTC)
    session.add(
        StrategyRun(
            cycle_id="cycle-detail",
            mode="paper_auto",
            status="finished",
            started_at=now,
            ended_at=now,
            metadata_json={
                "daily_summary": "cycle summary",
                "market_snapshot": {"SPY": {"last_close": 100.0}},
            },
        )
    )
    session.add(
        Signal(
            cycle_id="cycle-detail",
            strategy_name="spy-trend-v1",
            symbol="QQQ",
            ts=now,
            signal="target_long",
            target_weight=0.4,
            confidence=1.0,
        )
    )
    session.commit()

    state = build_cycle_detail_state(
        session=session,
        cycle_id="cycle-detail",
        settings=memory_settings(),
    )

    assert state["run"]["cycle_id"] == "cycle-detail"
    assert state["research"]["daily_summary"] == "cycle summary"
    assert state["research"]["market_snapshot"]["SPY"]["last_close"] == 100.0
    assert state["research"]["langgraph_thread_id"] == "research-cycle-detail"
    assert state["checkpoints"]["enabled"] is False
    assert state["signals"][0]["symbol"] == "QQQ"


def test_job_run_repository_lifecycle() -> None:
    session = make_session()
    repo = JobRunRepository(session)
    job_run = repo.create_queued("research")
    session.commit()

    repo.mark_running(job_run)
    repo.mark_finished(
        job_run,
        cycle_id="cycle-job",
        result_json={"cycle_id": "cycle-job", "saved": {"signals": 1}},
    )
    session.commit()

    saved = repo.get(job_run.id)
    assert saved is not None
    assert saved.status == "finished"
    assert saved.cycle_id == "cycle-job"
    assert saved.result_json["saved"]["signals"] == 1


def test_build_job_detail_state_adds_labels_and_urls() -> None:
    session = make_session()
    repo = JobRunRepository(session)
    job_run = repo.create_queued("reconciliation")
    repo.mark_running(job_run)
    repo.mark_finished(
        job_run,
        cycle_id="reconciliation-cycle",
        result_json={
            "cycle_id": "reconciliation-cycle",
            "progress": {
                "current_step": "reconciliation.sync",
                "current_step_label": "账户对账",
                "percent": 64,
                "message": "同步 Paper 账户订单。",
                "steps": [
                    {
                        "id": "reconciliation.sync",
                        "label": "账户对账",
                        "status": "running",
                        "percent": 64,
                        "message": "同步 Paper 账户订单。",
                    }
                ],
            },
        },
    )
    session.commit()

    state = build_job_detail_state(session=session, job_run_id=job_run.id)

    assert state["job"]["job_type_label"] == "盘后对账"
    assert state["job"]["status_label"] == "已完成"
    assert state["job"]["detail_url"] == f"/jobs/{job_run.id}"
    assert state["job"]["cycle_url"] == "/cycles/reconciliation-cycle"
    assert state["result_json"]["cycle_id"] == "reconciliation-cycle"
    assert state["job"]["progress"]["percent"] == 64
    assert state["job"]["progress"]["current_step_label"] == "账户对账"
    assert state["job"]["progress"]["steps"][0]["label"] == "账户对账"
