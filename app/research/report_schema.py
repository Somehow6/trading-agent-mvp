from __future__ import annotations

from typing import Any


def build_structured_report_payload(
    context: dict[str, Any],
    *,
    content: str | None = None,
) -> dict[str, Any]:
    events = _ensure_list(context.get("events"))
    event_materiality = _materiality_by_index(_ensure_list(context.get("event_materiality")))
    dossiers = _dossier_by_index(_ensure_list(context.get("research_dossiers")))
    signals = _ensure_list(context.get("signals"))
    catalysts = _ensure_list(context.get("catalyst_events"))
    thesis_history = _ensure_list(context.get("thesis_history"))
    core_conclusions = [
        _conclusion_from_event(index, event, event_materiality.get(index), dossiers.get(index))
        for index, event in enumerate(events, start=1)
        if _is_core_event(event_materiality.get(index), dossiers.get(index))
    ]
    if not core_conclusions:
        core_conclusions = [
            _conclusion_from_event(index, event, event_materiality.get(index), dossiers.get(index))
            for index, event in enumerate(events[:3], start=1)
        ]
    trade_ideas = [_trade_idea_from_signal(signal) for signal in signals[:8]]
    watch_items = _build_watch_items(events, catalysts, thesis_history)
    risk_register = _build_risk_register(context)
    return {
        "schema_version": "2026-05-10",
        "cycle_id": context.get("latest_cycle_id"),
        "report_date": context.get("report_date"),
        "status": "draft" if content is None else "generated",
        "core_conclusions": core_conclusions[:5],
        "investment_committee": _build_investment_committee(
            core_conclusions=core_conclusions[:5],
            trade_ideas=trade_ideas,
            watch_items=watch_items,
            risk_register=risk_register,
            context=context,
        ),
        "trade_ideas": trade_ideas,
        "watch_items": watch_items,
        "risk_register": risk_register,
        "evidence_policy": {
            "require_evidence_ids": True,
            "primary_prefixes": ["D", "E"],
            "downgrade_single_source": True,
        },
        "generated_content_chars": len(content or ""),
    }


def _conclusion_from_event(
    index: int,
    event: dict[str, Any],
    materiality: dict[str, Any] | None,
    dossier: dict[str, Any] | None,
) -> dict[str, Any]:
    evidence_ids = [str(event.get("evidence_id") or f"E{index}")]
    for claim in _ensure_list((dossier or {}).get("claims"))[:3]:
        for url in _ensure_list(claim.get("source_urls"))[:2]:
            evidence_ids.append(str(url))
    data_gaps = _ensure_list((dossier or {}).get("data_gaps"))
    contradictions = _ensure_list((dossier or {}).get("contradictions"))
    return {
        "symbol": event.get("symbol") or "GLOBAL",
        "theme": event.get("event_type") or "market_event",
        "summary": event.get("summary") or "",
        "direction": event.get("direction") or "neutral",
        "confidence": _as_float(event.get("confidence"), default=0.0),
        "materiality_level": (materiality or dossier or {}).get("materiality_level", "unknown"),
        "materiality_score": _as_float((materiality or dossier or {}).get("materiality_score")),
        "evidence_ids": _dedupe(evidence_ids),
        "evidence_strength": _evidence_strength(dossier),
        "impact_path": _impact_path(event, dossier),
        "uncertainties": data_gaps + contradictions,
        "invalidation_triggers": _build_invalidation_triggers(event, data_gaps),
    }


def _trade_idea_from_signal(signal: dict[str, Any]) -> dict[str, Any]:
    metadata = signal.get("metadata_json") or {}
    return {
        "symbol": signal.get("symbol"),
        "strategy_name": signal.get("strategy_name"),
        "signal": signal.get("signal"),
        "target_weight": _as_float(signal.get("target_weight")),
        "confidence": _as_float(signal.get("confidence"), default=0.0),
        "reason": metadata.get("reason") or metadata.get("summary") or "",
        "risk_overrides": _ensure_list(metadata.get("risk_flags")),
    }


def _build_investment_committee(
    *,
    core_conclusions: list[dict[str, Any]],
    trade_ideas: list[dict[str, Any]],
    watch_items: list[dict[str, Any]],
    risk_register: list[dict[str, Any]],
    context: dict[str, Any],
) -> dict[str, Any]:
    primary_trade = trade_ideas[0] if trade_ideas else {}
    primary_conclusion = core_conclusions[0] if core_conclusions else {}
    evidence_ids = _dedupe(
        [
            str(evidence_id)
            for conclusion in core_conclusions[:3]
            for evidence_id in _ensure_list(conclusion.get("evidence_ids"))
            if evidence_id
        ]
    )
    risk_flags = _dedupe(
        [
            str(risk.get("risk"))
            for risk in risk_register
            if risk.get("risk")
        ]
        + [
            str(flag)
            for idea in trade_ideas[:3]
            for flag in _ensure_list(idea.get("risk_overrides"))
            if flag
        ]
    )
    if not evidence_ids:
        risk_flags = _dedupe(risk_flags + ["暂无结构化证据编号，投委会结论只能保持观察"])
    rating = _committee_rating(primary_trade, primary_conclusion, risk_flags, evidence_ids)
    confidence = _committee_confidence(primary_trade, primary_conclusion, evidence_ids)
    return {
        "rating": rating,
        "action": _committee_action(primary_trade, rating, evidence_ids),
        "confidence": confidence,
        "symbol": primary_trade.get("symbol") or primary_conclusion.get("symbol") or "PORTFOLIO",
        "thesis": _committee_thesis(primary_conclusion, primary_trade),
        "evidence_ids": evidence_ids[:8],
        "risk_flags": risk_flags[:8],
        "counterpoints": _committee_counterpoints(core_conclusions, context),
        "invalidation_triggers": _dedupe(
            [
                str(trigger)
                for conclusion in core_conclusions[:3]
                for trigger in _ensure_list(conclusion.get("invalidation_triggers"))
                if trigger
            ]
        )[:8],
        "next_watch": [
            {
                "symbol": item.get("symbol"),
                "title": item.get("title"),
                "reason": item.get("reason"),
            }
            for item in watch_items[:6]
        ],
        "policy": {
            "not_investment_advice": True,
            "requires_evidence_ids": True,
            "requires_counterpoints": True,
            "requires_position_implication": True,
        },
    }


def _committee_rating(
    trade_idea: dict[str, Any],
    conclusion: dict[str, Any],
    risk_flags: list[str],
    evidence_ids: list[str],
) -> str:
    signal = str(trade_idea.get("signal") or "").lower()
    target_weight = _as_float(trade_idea.get("target_weight"), default=0.0) or 0.0
    direction = str(conclusion.get("direction") or "").lower()
    evidence_strength = str(conclusion.get("evidence_strength") or "").lower()
    if not evidence_ids and target_weight > 0:
        return "Hold"
    if signal in {"sell", "target_short"} or direction == "bearish" and target_weight <= 0:
        return "Sell" if evidence_strength == "strong" else "Underweight"
    if target_weight <= 0:
        return "Underweight" if risk_flags else "Hold"
    if target_weight >= 0.75 and direction == "bullish" and evidence_strength == "strong":
        return "Buy"
    if target_weight >= 0.5 and direction in {"bullish", "neutral", ""}:
        return "Overweight"
    if target_weight >= 0.2:
        return "Hold" if risk_flags else "Overweight"
    return "Hold"


def _committee_action(
    trade_idea: dict[str, Any],
    rating: str,
    evidence_ids: list[str],
) -> str:
    symbol = trade_idea.get("symbol") or "组合"
    target_weight = _as_float(trade_idea.get("target_weight"))
    if target_weight is None:
        return f"{symbol}: 暂无策略目标权重，维持观察。"
    if not evidence_ids and target_weight > 0:
        return (
            f"{symbol}: 策略目标权重 {target_weight:.0%}，"
            "但当前缺少结构化证据编号，暂不升级为加仓结论。"
        )
    if rating in {"Buy", "Overweight"}:
        return (
            f"{symbol}: 策略目标权重 {target_weight:.0%}，"
            "仅在风险评估与证据质量满足要求时增加或维持暴露。"
        )
    if rating == "Underweight":
        return f"{symbol}: 策略目标权重 {target_weight:.0%}，优先控制暴露并等待风险信号缓和。"
    if rating == "Sell":
        return f"{symbol}: 策略目标权重 {target_weight:.0%}，研究结论偏防御，需说明退出触发条件。"
    return f"{symbol}: 策略目标权重 {target_weight:.0%}，维持既有暴露并等待新增证据。"


def _committee_confidence(
    trade_idea: dict[str, Any],
    conclusion: dict[str, Any],
    evidence_ids: list[str],
) -> float:
    trade_confidence = _as_float(trade_idea.get("confidence"), default=0.0) or 0.0
    conclusion_confidence = _as_float(conclusion.get("confidence"), default=0.0) or 0.0
    confidence = max(trade_confidence, conclusion_confidence)
    if not evidence_ids:
        confidence = min(confidence, 0.45)
    evidence_strength = str(conclusion.get("evidence_strength") or "").lower()
    if evidence_strength == "weak":
        confidence = min(confidence, 0.55)
    elif evidence_strength == "medium":
        confidence = min(confidence, 0.75)
    return round(confidence, 2)


def _committee_thesis(conclusion: dict[str, Any], trade_idea: dict[str, Any]) -> str:
    summary = str(conclusion.get("summary") or "").strip()
    impact_path = str(conclusion.get("impact_path") or "").strip()
    reason = str(trade_idea.get("reason") or "").strip()
    parts = [part for part in [summary, impact_path, reason] if part]
    return " ".join(parts) or "当前证据不足以形成明确研究主线。"


def _committee_counterpoints(
    core_conclusions: list[dict[str, Any]],
    context: dict[str, Any],
) -> list[str]:
    counterpoints = [
        str(item)
        for conclusion in core_conclusions[:3]
        for item in _ensure_list(conclusion.get("uncertainties"))
        if item
    ]
    if not core_conclusions:
        counterpoints.append("暂无结构化事件支撑，需要补充一手证据")
    validation = context.get("pre_report_validation") or context.get("research_validation") or {}
    counterpoints.extend(str(item) for item in _ensure_list(validation.get("warnings")) if item)
    return _dedupe(counterpoints)[:8]


def _build_watch_items(
    events: list[dict[str, Any]],
    catalysts: list[dict[str, Any]],
    thesis_history: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    watch_items: list[dict[str, Any]] = []
    for catalyst in catalysts[:6]:
        watch_items.append(
            {
                "symbol": catalyst.get("symbol") or "GLOBAL",
                "title": catalyst.get("title"),
                "event_date": catalyst.get("event_date"),
                "source": catalyst.get("source"),
                "reason": "scheduled_catalyst",
            }
        )
    for event in events[:4]:
        watch_items.append(
            {
                "symbol": event.get("symbol") or "GLOBAL",
                "title": event.get("summary"),
                "event_date": None,
                "source": ", ".join(map(str, _ensure_list(event.get("sources"))[:2])),
                "reason": "research_event",
            }
        )
    for thesis in thesis_history[:4]:
        watch_items.append(
            {
                "symbol": thesis.get("symbol"),
                "title": thesis.get("thesis"),
                "event_date": thesis.get("review_date"),
                "source": "thesis_memory",
                "reason": "open_thesis_review",
            }
        )
    return watch_items[:10]


def _build_risk_register(context: dict[str, Any]) -> list[dict[str, Any]]:
    risks: list[dict[str, Any]] = []
    risk_assessment = ((context.get("latest_run") or {}).get("metadata_json") or {}).get(
        "risk_assessment",
        {},
    )
    for flag in _ensure_list(risk_assessment.get("risk_flags")):
        risks.append({"scope": "portfolio", "risk": flag, "source": "risk_agent"})
    for row in _ensure_list((context.get("technical_analysis") or {}).get("rows")):
        for flag in _ensure_list(row.get("risk_flags")):
            risks.append({"scope": row.get("symbol"), "risk": flag, "source": "technical"})
    for warning in _ensure_list((context.get("pre_report_validation") or {}).get("warnings")):
        risks.append({"scope": "evidence", "risk": warning, "source": "validation"})
    return risks[:12]


def _materiality_by_index(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    return {
        int(row.get("event_index") or 0): row
        for row in rows
        if int(row.get("event_index") or 0) > 0
    }


def _dossier_by_index(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    return {
        int(row.get("event_index") or 0): row
        for row in rows
        if int(row.get("event_index") or 0) > 0
    }


def _is_core_event(
    materiality: dict[str, Any] | None,
    dossier: dict[str, Any] | None,
) -> bool:
    level = str((materiality or dossier or {}).get("materiality_level") or "")
    priority = str((dossier or {}).get("report_priority") or "")
    corroboration = str((dossier or {}).get("corroboration_status") or "")
    if priority == "core" and corroboration not in {"single_source", "insufficient"}:
        return True
    return level in {"high", "critical"} and corroboration not in {"single_source", "insufficient"}


def _evidence_strength(dossier: dict[str, Any] | None) -> str:
    if not dossier:
        return "unknown"
    corroboration = str(dossier.get("corroboration_status") or "")
    if corroboration == "confirmed":
        return "strong"
    if corroboration in {"partially_confirmed", "conflicting"}:
        return "medium"
    return "weak"


def _impact_path(event: dict[str, Any], dossier: dict[str, Any] | None) -> str:
    if dossier and dossier.get("one_line_assessment"):
        return str(dossier["one_line_assessment"])
    symbol = event.get("symbol") or "portfolio"
    direction = event.get("direction") or "neutral"
    return (
        f"{symbol} event is classified as {direction}; monitor transmission into "
        "index risk and target weights."
    )


def _build_invalidation_triggers(event: dict[str, Any], data_gaps: list[Any]) -> list[str]:
    triggers = [str(item) for item in data_gaps[:3]]
    if event.get("direction") == "bullish":
        triggers.append("price action fails to confirm bullish interpretation")
    elif event.get("direction") == "bearish":
        triggers.append("follow-up data contradicts bearish interpretation")
    else:
        triggers.append("new primary evidence changes event direction")
    return triggers


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _ensure_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_float(value: Any, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
