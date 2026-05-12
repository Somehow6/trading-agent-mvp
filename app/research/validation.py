from __future__ import annotations

from typing import Any


def validate_research_result(
    *,
    graph_result: dict[str, Any],
    news_items: list[dict[str, Any]],
    source_audit_summary: dict[str, Any],
    market_snapshot: dict[str, Any],
    technical_analysis: dict[str, Any] | None = None,
    fundamentals: list[dict[str, Any]] | None = None,
    catalysts: list[dict[str, Any]] | None = None,
    min_news_items: int = 3,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    events = _ensure_list(graph_result.get("events"))
    summary = str(graph_result.get("daily_summary") or "").strip()
    checks.append(_check("market_snapshot", bool(market_snapshot), "行情快照存在"))
    checks.append(_check("summary", bool(summary), "研究摘要存在"))
    checks.append(_check("events", bool(events), f"结构化事件 {len(events)} 条"))
    checks.append(
        _check(
            "news_items",
            len(news_items) >= min_news_items,
            f"新闻候选 {len(news_items)} 条，门槛 {min_news_items} 条",
        )
    )
    source_count = len(source_audit_summary.get("ok_sources", []) or [])
    checks.append(_check("source_health", source_count > 0, f"成功信源 {source_count} 个"))
    if source_audit_summary.get("uses_mock"):
        warnings.append("source_audit_summary indicates mock data was used")
    missing_key_sources = source_audit_summary.get("missing_key_sources") or []
    if missing_key_sources:
        warnings.append(f"missing api keys: {', '.join(map(str, missing_key_sources))}")
    event_source_count = sum(1 for event in events if event.get("sources"))
    if events and event_source_count < len(events):
        warnings.append("some structured events do not carry source URLs")
    fundamentals = fundamentals or []
    catalysts = catalysts or []
    technical_rows = _ensure_list((technical_analysis or {}).get("rows"))
    checks.append(
        _check(
            "technical_analysis",
            bool(technical_rows),
            f"技术面快照 {len(technical_rows)} 条",
            severity="warning",
        )
    )
    if fundamentals:
        weak_fundamentals = [
            item.get("symbol")
            for item in fundamentals
            if item.get("status") not in {"ok", "mock"}
        ]
        if weak_fundamentals:
            warnings.append(f"fundamental snapshots incomplete: {weak_fundamentals}")
    else:
        warnings.append("fundamental snapshot provider returned no rows")
    if not catalysts:
        warnings.append("catalyst calendar returned no rows")
    return _validation_payload(checks=checks, warnings=warnings)


def validate_daily_report_context(context: dict[str, Any]) -> dict[str, Any]:
    documents = _ensure_list(context.get("documents"))
    events = _ensure_list(context.get("events"))
    signals = _ensure_list(context.get("signals"))
    document_coverage = context.get("document_coverage") or {}
    evidence_quality = context.get("evidence_quality") or {}
    checks = [
        _check("cycle", bool(context.get("latest_cycle_id")), "报告绑定研究批次"),
        _check("events", bool(events), f"事件上下文 {len(events)} 条"),
        _check("signals", bool(signals), f"策略信号 {len(signals)} 条", severity="warning"),
        _check("documents", bool(documents), f"入选正文证据 {len(documents)} 条"),
        _check(
            "current_cycle_documents",
            int(document_coverage.get("selected_cycle_document_count") or 0) > 0,
            "包含本批次正文证据",
            severity="warning",
        ),
        _check(
            "structured_report",
            bool(context.get("structured_report")),
            "结构化结论 payload 已生成",
        ),
    ]
    warnings: list[str] = []
    if document_coverage.get("uses_backfill_documents"):
        warnings.append("report context uses historical backfill documents")
    weak_ids = evidence_quality.get("weak_document_ids") or []
    if weak_ids:
        warnings.append(f"weak evidence documents selected: {', '.join(map(str, weak_ids))}")
    missing_symbols = document_coverage.get("selected_missing_symbols") or []
    if missing_symbols:
        warnings.append(f"selected document coverage misses symbols: {missing_symbols}")
    return _validation_payload(checks=checks, warnings=warnings)


def validate_generated_report(context: dict[str, Any], content: str) -> dict[str, Any]:
    content = str(content or "")
    structured = context.get("structured_report") or {}
    committee = structured.get("investment_committee") or {}
    required_evidence = {
        str(evidence_id)
        for conclusion in _ensure_list(structured.get("core_conclusions"))
        for evidence_id in _ensure_list(conclusion.get("evidence_ids"))
        if evidence_id
    }
    committee_evidence = {
        str(evidence_id)
        for evidence_id in _ensure_list(committee.get("evidence_ids"))
        if evidence_id
    }
    cited_evidence = [evidence_id for evidence_id in required_evidence if evidence_id in content]
    cited_committee_evidence = [
        evidence_id for evidence_id in committee_evidence if evidence_id in content
    ]
    checks = [
        _check("markdown_heading", content.lstrip().startswith("# 交易系统日报"), "包含标准标题"),
        _check("body_length", len(content) >= 800, f"报告正文 {len(content)} 字符"),
        _check(
            "investment_committee_card",
            "投委会结论卡" in content and bool(committee),
            "包含投委会结论卡",
        ),
        _check(
            "committee_rating",
            not committee or str(committee.get("rating") or "") in content,
            "报告引用结构化评级",
            severity="warning",
        ),
        _check(
            "committee_action",
            not committee or "行动含义" in content,
            "报告解释行动含义",
            severity="warning",
        ),
        _check(
            "committee_counterpoints",
            not committee or any(term in content for term in ["反方", "风险", "不确定"]),
            "报告包含反方或风险",
            severity="warning",
        ),
        _check(
            "data_quality_section",
            "数据质量" in content,
            "包含数据质量提示",
            severity="warning",
        ),
        _check(
            "evidence_citations",
            not required_evidence or bool(cited_evidence),
            f"引用结构化证据 {len(cited_evidence)}/{len(required_evidence)}",
            severity="warning",
        ),
        _check(
            "committee_evidence_citations",
            not committee_evidence or bool(cited_committee_evidence),
            f"引用投委会证据 {len(cited_committee_evidence)}/{len(committee_evidence)}",
            severity="warning",
        ),
    ]
    warnings: list[str] = []
    context_status = (context.get("pre_report_validation") or {}).get("status")
    if "证据不足" not in content and context_status != "pass":
        warnings.append(
            "context validation was not clean, but report does not mention evidence gaps"
        )
    return _validation_payload(checks=checks, warnings=warnings)


def _validation_payload(
    *,
    checks: list[dict[str, Any]],
    warnings: list[str],
) -> dict[str, Any]:
    failed_critical = [
        check for check in checks if check["status"] == "fail" and check["severity"] == "critical"
    ]
    failed_warning = [check for check in checks if check["status"] == "fail"]
    status = "fail" if failed_critical else "warn" if warnings or failed_warning else "pass"
    return {
        "status": status,
        "checks": checks,
        "warnings": warnings,
        "failed_checks": [check["name"] for check in failed_warning],
    }


def _check(
    name: str,
    ok: bool,
    detail: str,
    *,
    severity: str = "critical",
) -> dict[str, Any]:
    return {
        "name": name,
        "status": "pass" if ok else "fail",
        "severity": severity,
        "detail": detail,
    }


def _ensure_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
