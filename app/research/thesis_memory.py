from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import DailyReport, utc_now
from app.db.repositories import ThesisLogRepository


class ThesisMemoryService:
    def __init__(self, session: Session, *, review_days: int = 5):
        self.session = session
        self.review_days = max(1, review_days)
        self.repo = ThesisLogRepository(session)

    def save_from_report(self, report: DailyReport, context: dict[str, Any]) -> dict[str, Any]:
        self.refresh_outcome_reflections(context)
        entries = build_thesis_entries(
            report=report,
            context=context,
            review_days=self.review_days,
        )
        rows = self.repo.save_many(entries)
        return {
            "saved_thesis_logs": len(rows),
            "symbols": sorted({row.symbol for row in rows}),
        }

    def refresh_outcome_reflections(self, context: dict[str, Any]) -> int:
        market_prices = extract_reference_prices(context)
        updated = 0
        for thesis in self.repo.list_active(limit=100):
            symbol = thesis.symbol
            previous_price = _as_float((thesis.reference_prices_json or {}).get(symbol))
            current_price = _as_float(market_prices.get(symbol))
            if previous_price is None or current_price is None or previous_price == 0:
                continue
            return_since_open = (current_price - previous_price) / previous_price
            thesis.outcome_json = {
                "current_price": current_price,
                "reference_price": previous_price,
                "return_since_reference": round(return_since_open, 6),
                "observed_at": utc_now().isoformat(),
            }
            thesis.reflection = _reflection_text(return_since_open)
            thesis.updated_at = utc_now()
            updated += 1
        if updated:
            self.session.flush()
        return updated


def build_thesis_entries(
    *,
    report: DailyReport,
    context: dict[str, Any],
    review_days: int,
) -> list[dict[str, Any]]:
    structured = context.get("structured_report") or {}
    reference_prices = extract_reference_prices(context)
    catalysts = _ensure_list(context.get("catalyst_events"))
    entries: list[dict[str, Any]] = []
    review_date = (utc_now() + timedelta(days=review_days)).date()
    for conclusion in _ensure_list(structured.get("core_conclusions"))[:8]:
        symbol = str(conclusion.get("symbol") or "GLOBAL").upper()
        entries.append(
            {
                "symbol": symbol,
                "theme": conclusion.get("theme") or "market_thesis",
                "cycle_id": context.get("latest_cycle_id"),
                "report_id": report.id,
                "thesis": conclusion.get("summary") or "",
                "conclusion": conclusion.get("impact_path") or "",
                "confidence": conclusion.get("confidence") or 0.0,
                "evidence_ids": conclusion.get("evidence_ids") or [],
                "catalysts_json": [
                    catalyst
                    for catalyst in catalysts
                    if str(catalyst.get("symbol") or "GLOBAL").upper() in {symbol, "GLOBAL"}
                ][:5],
                "risks_json": conclusion.get("uncertainties") or [],
                "reference_prices_json": reference_prices,
                "outcome_json": {},
                "status": "active",
                "review_date": review_date,
            }
        )
    return entries


def extract_reference_prices(context: dict[str, Any]) -> dict[str, float]:
    latest_run = context.get("latest_run") or {}
    metadata = latest_run.get("metadata_json") or {}
    market_snapshot = metadata.get("market_snapshot") or {}
    prices: dict[str, float] = {}
    for symbol, snapshot in market_snapshot.items():
        if not isinstance(snapshot, dict):
            continue
        price = _as_float(snapshot.get("last_close"))
        if price is not None:
            prices[str(symbol).upper()] = price
    for row in _ensure_list((context.get("market_snapshot_analysis") or {}).get("rows")):
        price = _as_float(row.get("last_close"))
        if row.get("symbol") and price is not None:
            prices[str(row["symbol"]).upper()] = price
    return prices


def compact_thesis_log(row: Any) -> dict[str, Any]:
    return {
        "id": getattr(row, "id", None),
        "symbol": getattr(row, "symbol", None),
        "theme": getattr(row, "theme", None),
        "cycle_id": getattr(row, "cycle_id", None),
        "report_id": getattr(row, "report_id", None),
        "thesis": getattr(row, "thesis", None),
        "conclusion": getattr(row, "conclusion", None),
        "confidence": getattr(row, "confidence", None),
        "evidence_ids": getattr(row, "evidence_ids", []),
        "outcome_json": getattr(row, "outcome_json", {}),
        "reflection": getattr(row, "reflection", None),
        "status": getattr(row, "status", None),
        "review_date": getattr(row, "review_date", None),
        "created_at": getattr(row, "created_at", None),
    }


def _reflection_text(return_since_open: float) -> str:
    if return_since_open > 0.03:
        return "Price action has moved materially in favor of the thesis."
    if return_since_open < -0.03:
        return "Price action has moved materially against the thesis."
    return "Price action remains within the normal review band."


def _ensure_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
