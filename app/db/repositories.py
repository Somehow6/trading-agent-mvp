from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Generic, TypeVar

from sqlalchemy import Select, desc, select
from sqlalchemy.orm import Session

from app.db.models import (
    AccountSnapshot,
    BacktestExperiment,
    BacktestRun,
    BacktestStep,
    Base,
    CatalystEvent,
    CostUsage,
    CoverageWorkspace,
    DailyReport,
    FundamentalSnapshot,
    JobRun,
    LLMEvent,
    NewsDocument,
    NewsItem,
    OrderProposal,
    OrderRecord,
    OrderStatusEvent,
    PositionSnapshot,
    ResearchTraceEntry,
    RiskDecision,
    Signal,
    StrategyRun,
    SystemControl,
    ThesisLog,
    utc_now,
)

ModelT = TypeVar("ModelT", bound=Base)
AUTO_TRADING_CONTROL_KEY = "auto_trading"


def parse_optional_datetime(value: str | datetime | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def json_safe(value):
    return json.loads(json.dumps(value, default=str))


class BaseRepository(Generic[ModelT]):
    def __init__(self, session: Session, model: type[ModelT]):
        self.session = session
        self.model = model

    def add(self, instance: ModelT) -> ModelT:
        self.session.add(instance)
        self.session.flush()
        return instance

    def add_many(self, instances: list[ModelT]) -> list[ModelT]:
        self.session.add_all(instances)
        self.session.flush()
        return instances

    def get(self, object_id: int) -> ModelT | None:
        return self.session.get(self.model, object_id)

    def list_recent(self, limit: int = 50) -> list[ModelT]:
        stmt: Select[tuple[ModelT]] = select(self.model).order_by(desc(self.model.id)).limit(limit)
        return list(self.session.scalars(stmt))

    def list_by_cycle(self, cycle_id: str, limit: int = 50) -> list[ModelT]:
        stmt: Select[tuple[ModelT]] = (
            select(self.model)
            .where(self.model.cycle_id == cycle_id)
            .order_by(desc(self.model.id))
            .limit(limit)
        )
        return list(self.session.scalars(stmt))


class StrategyRunRepository(BaseRepository[StrategyRun]):
    def __init__(self, session: Session):
        super().__init__(session, StrategyRun)

    def get_by_cycle_id(self, cycle_id: str) -> StrategyRun | None:
        return self.session.scalar(select(StrategyRun).where(StrategyRun.cycle_id == cycle_id))

    def get_latest_finished(self) -> StrategyRun | None:
        return self.session.scalar(
            select(StrategyRun)
            .where(StrategyRun.status == "finished")
            .order_by(desc(StrategyRun.id))
            .limit(1)
        )

    def create_started(
        self,
        cycle_id: str,
        mode: str,
        metadata_json: dict | None = None,
    ) -> StrategyRun:
        return self.add(
            StrategyRun(
                cycle_id=cycle_id,
                mode=mode,
                status="started",
                metadata_json=json_safe(metadata_json or {}),
            )
        )

    def mark_finished(
        self,
        run: StrategyRun,
        status: str = "finished",
        error: str | None = None,
    ) -> None:
        run.status = status
        run.error = error
        run.ended_at = utc_now()
        self.session.flush()


class JobRunRepository(BaseRepository[JobRun]):
    def __init__(self, session: Session):
        super().__init__(session, JobRun)

    def create_queued(
        self,
        job_type: str,
        *,
        parent_job_id: int | None = None,
        max_attempts: int = 1,
        timeout_seconds: int = 900,
    ) -> JobRun:
        return self.add(
            JobRun(
                parent_job_id=parent_job_id,
                job_type=job_type,
                status="queued",
                attempt_count=0,
                max_attempts=max(1, max_attempts),
                timeout_seconds=max(1, timeout_seconds),
                result_json={},
            )
        )

    def mark_running(
        self,
        job_run: JobRun,
        *,
        locked_by: str | None = None,
    ) -> None:
        now = utc_now()
        job_run.status = "running"
        job_run.attempt_count = int(job_run.attempt_count or 0) + 1
        job_run.started_at = now
        job_run.heartbeat_at = now
        job_run.next_run_at = None
        job_run.ended_at = None
        job_run.error = None
        job_run.locked_by = locked_by
        job_run.lock_expires_at = now + timedelta(seconds=max(1, job_run.timeout_seconds))
        self.session.flush()

    def mark_heartbeat(
        self,
        job_run: JobRun,
        *,
        locked_by: str | None = None,
    ) -> None:
        now = utc_now()
        job_run.heartbeat_at = now
        if locked_by:
            job_run.locked_by = locked_by
        job_run.lock_expires_at = now + timedelta(seconds=max(1, job_run.timeout_seconds))
        self.session.flush()

    def mark_finished(
        self,
        job_run: JobRun,
        *,
        cycle_id: str | None,
        result_json: dict,
    ) -> None:
        job_run.status = "finished"
        job_run.cycle_id = cycle_id
        job_run.result_json = json_safe(result_json)
        job_run.heartbeat_at = utc_now()
        job_run.next_run_at = None
        job_run.locked_by = None
        job_run.lock_expires_at = None
        job_run.ended_at = utc_now()
        self.session.flush()

    def mark_failed(self, job_run: JobRun, error: str) -> None:
        job_run.status = "failed"
        job_run.error = error
        job_run.next_run_at = None
        job_run.locked_by = None
        job_run.lock_expires_at = None
        job_run.ended_at = utc_now()
        self.session.flush()

    def mark_retrying(
        self,
        job_run: JobRun,
        *,
        error: str,
        next_run_at: datetime,
    ) -> None:
        job_run.status = "retrying"
        job_run.error = error
        job_run.heartbeat_at = utc_now()
        job_run.next_run_at = next_run_at
        job_run.lock_expires_at = next_run_at + timedelta(seconds=max(1, job_run.timeout_seconds))
        self.session.flush()

    def mark_skipped(
        self,
        job_run: JobRun,
        reason: str,
        *,
        cycle_id: str | None = None,
        result_json: dict | None = None,
    ) -> None:
        job_run.status = "skipped"
        job_run.error = reason
        job_run.cycle_id = cycle_id
        if result_json is not None:
            job_run.result_json = json_safe(result_json)
        job_run.next_run_at = None
        job_run.locked_by = None
        job_run.lock_expires_at = None
        job_run.ended_at = utc_now()
        self.session.flush()

    def mark_timed_out(self, job_run: JobRun, reason: str | None = None) -> None:
        job_run.status = "timed_out"
        job_run.error = reason or "Job heartbeat timed out."
        job_run.next_run_at = None
        job_run.locked_by = None
        job_run.lock_expires_at = None
        job_run.ended_at = utc_now()
        self.session.flush()

    def clone_for_rerun(
        self,
        job_run: JobRun,
        *,
        max_attempts: int,
        timeout_seconds: int,
    ) -> JobRun:
        return self.create_queued(
            job_run.job_type,
            parent_job_id=job_run.id,
            max_attempts=max_attempts,
            timeout_seconds=timeout_seconds,
        )

    def expire_stale_jobs(self, now: datetime | None = None) -> list[JobRun]:
        now = now or utc_now()
        stale_jobs = list(
            self.session.scalars(
                select(JobRun)
                .where(JobRun.status.in_(["running", "retrying"]))
                .where(JobRun.lock_expires_at.is_not(None))
                .where(JobRun.lock_expires_at < now)
                .order_by(JobRun.id)
            )
        )
        for job_run in stale_jobs:
            self.mark_timed_out(
                job_run,
                f"Job heartbeat expired at {job_run.lock_expires_at}.",
            )
        return stale_jobs


class SystemControlRepository(BaseRepository[SystemControl]):
    def __init__(self, session: Session):
        super().__init__(session, SystemControl)

    def get_by_key(self, key: str) -> SystemControl | None:
        return self.session.scalar(select(SystemControl).where(SystemControl.key == key))

    def set_value(self, key: str, value_json: dict) -> SystemControl:
        control = self.get_by_key(key)
        if control is None:
            control = self.add(SystemControl(key=key, value_json=json_safe(value_json)))
        else:
            control.value_json = json_safe(value_json)
            control.updated_at = utc_now()
            self.session.flush()
        return control

    def get_auto_trading_control(self, *, default_enabled: bool = True) -> dict:
        control = self.get_by_key(AUTO_TRADING_CONTROL_KEY)
        if control is None:
            return {
                "enabled": bool(default_enabled),
                "reason": "default",
                "updated_by": "settings",
                "updated_at": None,
            }
        value = dict(control.value_json or {})
        return {
            "enabled": bool(value.get("enabled", default_enabled)),
            "reason": value.get("reason", ""),
            "updated_by": value.get("updated_by", "system"),
            "updated_at": control.updated_at.isoformat(),
        }

    def set_auto_trading_enabled(
        self,
        *,
        enabled: bool,
        reason: str,
        updated_by: str = "dashboard",
    ) -> dict:
        control = self.set_value(
            AUTO_TRADING_CONTROL_KEY,
            {
                "enabled": bool(enabled),
                "reason": reason,
                "updated_by": updated_by,
            },
        )
        value = dict(control.value_json or {})
        return {
            "enabled": bool(value.get("enabled", enabled)),
            "reason": value.get("reason", reason),
            "updated_by": value.get("updated_by", updated_by),
            "updated_at": control.updated_at.isoformat(),
        }


class OrderRepository(BaseRepository[OrderRecord]):
    def __init__(self, session: Session):
        super().__init__(session, OrderRecord)

    def get_by_client_order_id(self, client_order_id: str) -> OrderRecord | None:
        return self.session.scalar(
            select(OrderRecord).where(OrderRecord.client_order_id == client_order_id)
        )

    def save_broker_order(
        self,
        *,
        cycle_id: str,
        proposal_id: int | None,
        client_order_id: str,
        broker_order: dict,
        fallback_order: dict,
    ) -> OrderRecord:
        order = OrderRecord(
            cycle_id=cycle_id,
            proposal_id=proposal_id,
            client_order_id=client_order_id,
            broker_order_id=str(broker_order.get("id")) if broker_order.get("id") else None,
            symbol=str(broker_order.get("symbol") or fallback_order["symbol"]),
            side=str(broker_order.get("side") or fallback_order["side"]),
            qty=float(broker_order.get("qty") or fallback_order["qty"]),
            notional=fallback_order.get("notional"),
            order_type=str(broker_order.get("type") or fallback_order["order_type"]),
            limit_price=float(broker_order.get("limit_price") or fallback_order["limit_price"]),
            status=str(broker_order.get("status", "submitted")),
            raw_response=broker_order,
        )
        return self.add(order)

    def list_all_with_broker_ids(self) -> list[OrderRecord]:
        return list(
            self.session.scalars(
                select(OrderRecord)
                .where(OrderRecord.broker_order_id.is_not(None))
                .order_by(OrderRecord.id)
            )
        )

    def update_from_broker_order(self, order: OrderRecord, broker_order: dict) -> OrderRecord:
        order.status = str(broker_order.get("status", order.status))
        order.raw_response = broker_order
        order.updated_at = utc_now()
        if broker_order.get("qty") is not None:
            order.qty = float(broker_order["qty"])
        if broker_order.get("limit_price") is not None:
            order.limit_price = float(broker_order["limit_price"])
        self.session.flush()
        return order


class OrderStatusEventRepository(BaseRepository[OrderStatusEvent]):
    def __init__(self, session: Session):
        super().__init__(session, OrderStatusEvent)

    def save_from_broker_order(
        self,
        *,
        order: OrderRecord,
        broker_order: dict,
        event_type: str = "broker_sync",
    ) -> OrderStatusEvent:
        return self.add(
            OrderStatusEvent(
                order_id=order.id,
                cycle_id=order.cycle_id,
                client_order_id=order.client_order_id,
                broker_order_id=order.broker_order_id,
                event_type=event_type,
                status=broker_order.get("status"),
                raw_event=broker_order,
                observed_at=utc_now(),
            )
        )


class OrderProposalRepository(BaseRepository[OrderProposal]):
    def __init__(self, session: Session):
        super().__init__(session, OrderProposal)

    def save_many(self, cycle_id: str, proposals: Sequence[dict]) -> list[OrderProposal]:
        rows = [
            OrderProposal(
                cycle_id=cycle_id,
                strategy_name=proposal["strategy_name"],
                symbol=proposal["symbol"],
                side=proposal["side"],
                qty=proposal.get("qty"),
                notional=proposal.get("notional"),
                order_type=proposal["order_type"],
                limit_price=proposal.get("limit_price"),
                reason=proposal["reason"],
                status=proposal.get("status", "proposed"),
                metadata_json=dict(proposal.get("metadata_json", {})),
            )
            for proposal in proposals
        ]
        return self.add_many(rows)

    def list_by_cycle_and_status(self, cycle_id: str, status: str) -> list[OrderProposal]:
        return list(
            self.session.scalars(
                select(OrderProposal)
                .where(OrderProposal.cycle_id == cycle_id)
                .where(OrderProposal.status == status)
                .order_by(OrderProposal.id)
            )
        )


class RiskDecisionRepository(BaseRepository[RiskDecision]):
    def __init__(self, session: Session):
        super().__init__(session, RiskDecision)

    def save_many(self, cycle_id: str, decisions: Sequence[dict]) -> list[RiskDecision]:
        rows = [
            RiskDecision(
                cycle_id=cycle_id,
                proposal_id=decision["proposal_id"],
                approved=bool(decision["approved"]),
                reason=decision["reason"],
                adjusted_qty=decision.get("adjusted_qty"),
                adjusted_notional=decision.get("adjusted_notional"),
                adjusted_limit_price=decision.get("adjusted_limit_price"),
                rules_triggered=list(decision.get("rules_triggered", [])),
                metadata_json=dict(decision.get("metadata_json", {})),
            )
            for decision in decisions
        ]
        return self.add_many(rows)


class PositionSnapshotRepository(BaseRepository[PositionSnapshot]):
    def __init__(self, session: Session):
        super().__init__(session, PositionSnapshot)

    def save_many(
        self,
        *,
        cycle_id: str,
        positions: Sequence[dict],
        ts: datetime | None = None,
    ) -> list[PositionSnapshot]:
        observed_at = ts or utc_now()
        rows = [
            PositionSnapshot(
                cycle_id=cycle_id,
                symbol=position["symbol"],
                qty=float(position["qty"]),
                market_value=float(position["market_value"]),
                cost_basis=(
                    float(position["cost_basis"])
                    if position.get("cost_basis") is not None
                    else None
                ),
                unrealized_pl=float(position["unrealized_pl"]),
                ts=observed_at,
                raw_json=dict(position.get("raw_json", position)),
            )
            for position in positions
        ]
        return self.add_many(rows)


class AccountSnapshotRepository(BaseRepository[AccountSnapshot]):
    def __init__(self, session: Session):
        super().__init__(session, AccountSnapshot)

    def save(
        self,
        *,
        cycle_id: str,
        account,
        raw_json: dict | None = None,
        ts: datetime | None = None,
    ) -> AccountSnapshot:
        observed_at = ts or utc_now()
        row = AccountSnapshot(
            cycle_id=cycle_id,
            equity=float(account.equity),
            cash=float(account.cash),
            buying_power=float(account.buying_power),
            portfolio_value=float(account.portfolio_value),
            ts=observed_at,
            raw_json=json_safe(raw_json or {}),
        )
        return self.add(row)


class NewsItemRepository(BaseRepository[NewsItem]):
    def __init__(self, session: Session):
        super().__init__(session, NewsItem)

    def save_many(self, cycle_id: str, items: Sequence[dict]) -> list[NewsItem]:
        rows = [
            NewsItem(
                cycle_id=cycle_id,
                symbol=item.get("symbol"),
                title=item["title"],
                source=item["source"],
                url=item.get("url"),
                published_at=parse_optional_datetime(item.get("published_at")),
                text=item.get("text"),
                raw_json=dict(item),
            )
            for item in items
        ]
        return self.add_many(rows)


class NewsDocumentRepository(BaseRepository[NewsDocument]):
    def __init__(self, session: Session):
        super().__init__(session, NewsDocument)

    def get_by_news_item_id(self, news_item_id: int) -> NewsDocument | None:
        return self.session.scalar(
            select(NewsDocument).where(NewsDocument.news_item_id == news_item_id)
        )

    def list_fetch_candidates(
        self,
        limit: int = 20,
        *,
        include_existing: bool = False,
        cycle_id: str | None = None,
    ) -> list[NewsItem]:
        stmt = (
            select(NewsItem)
            .where(NewsItem.url.is_not(None))
            .order_by(desc(NewsItem.id))
            .limit(limit)
        )
        if cycle_id is not None:
            stmt = stmt.where(NewsItem.cycle_id == cycle_id)
        if not include_existing:
            existing = select(NewsDocument.news_item_id).where(
                NewsDocument.news_item_id.is_not(None)
            )
            stmt = stmt.where(NewsItem.id.not_in(existing))
        return list(self.session.scalars(stmt))

    def save_or_update_from_result(
        self,
        *,
        news_item: NewsItem,
        result: dict,
    ) -> NewsDocument:
        existing = self.get_by_news_item_id(news_item.id)
        payload = {
            "news_item_id": news_item.id,
            "cycle_id": news_item.cycle_id,
            "symbol": news_item.symbol,
            "source": news_item.source,
            "document_type": result["document_type"],
            "title": result.get("title") or news_item.title,
            "url": news_item.url,
            "status": result["status"],
            "extraction_method": result["extraction_method"],
            "content_hash": result.get("content_hash"),
            "text_chars": int(result.get("text_chars") or 0),
            "word_count": int(result.get("word_count") or 0),
            "full_text": result.get("full_text"),
            "summary": result.get("summary"),
            "evidence_json": list(result.get("evidence_json") or []),
            "raw_json": json_safe(result.get("raw_json") or {}),
            "error": result.get("error"),
            "fetched_at": utc_now(),
        }
        if existing is None:
            return self.add(NewsDocument(**payload))
        for key, value in payload.items():
            setattr(existing, key, value)
        self.session.flush()
        return existing

    def list_recent_usable(
        self,
        limit: int = 10,
        *,
        cycle_id: str | None = None,
    ) -> list[NewsDocument]:
        stmt = (
            select(NewsDocument)
            .where(NewsDocument.status.in_(["fetched", "partial"]))
            .order_by(desc(NewsDocument.id))
            .limit(limit)
        )
        if cycle_id is not None:
            stmt = stmt.where(NewsDocument.cycle_id == cycle_id)
        return list(self.session.scalars(stmt))


class LLMEventRepository(BaseRepository[LLMEvent]):
    def __init__(self, session: Session):
        super().__init__(session, LLMEvent)

    def save_many(
        self,
        cycle_id: str,
        events: Sequence[dict],
        model_name: str,
        raw_response: dict | None = None,
    ) -> list[LLMEvent]:
        rows = [
            LLMEvent(
                cycle_id=cycle_id,
                symbol=event.get("symbol"),
                event_type=event["event_type"],
                direction=event["direction"],
                confidence=float(event["confidence"]),
                risk_flags=list(event.get("risk_flags", [])),
                summary=event["summary"],
                sources=list(event.get("sources", [])),
                model_name=model_name,
                raw_response=raw_response or {},
            )
            for event in events
        ]
        return self.add_many(rows)


class SignalRepository(BaseRepository[Signal]):
    def __init__(self, session: Session):
        super().__init__(session, Signal)

    def save_many(self, cycle_id: str, signals: Sequence[dict]) -> list[Signal]:
        rows = [
            Signal(
                cycle_id=cycle_id,
                strategy_name=signal["strategy_name"],
                symbol=signal["symbol"],
                ts=parse_optional_datetime(signal.get("ts")) or utc_now(),
                signal=signal["signal"],
                target_weight=float(signal["target_weight"]),
                confidence=float(signal["confidence"]),
                metadata_json=dict(signal.get("metadata_json", {})),
            )
            for signal in signals
        ]
        return self.add_many(rows)


class DailyReportRepository(BaseRepository[DailyReport]):
    def __init__(self, session: Session):
        super().__init__(session, DailyReport)

    def save_report(
        self,
        *,
        report_date: date,
        title: str,
        content: str,
        cycle_id: str | None = None,
        report_type: str = "postmarket",
        raw_json: dict | None = None,
    ) -> DailyReport:
        return self.add(
            DailyReport(
                cycle_id=cycle_id,
                report_date=report_date,
                report_type=report_type,
                title=title,
                content=content,
                raw_json=json_safe(raw_json or {}),
            )
        )


class ResearchTraceRepository(BaseRepository[ResearchTraceEntry]):
    def __init__(self, session: Session):
        super().__init__(session, ResearchTraceEntry)

    def save_many(
        self,
        cycle_id: str,
        entries: Sequence[dict],
    ) -> list[ResearchTraceEntry]:
        rows = [
            ResearchTraceEntry(
                cycle_id=cycle_id,
                phase=str(entry.get("phase") or "unknown"),
                entry_type=str(entry.get("entry_type") or "note"),
                tool_name=entry.get("tool_name"),
                summary=str(entry.get("summary") or ""),
                payload_json=json_safe(entry.get("payload_json") or entry.get("payload") or {}),
            )
            for entry in entries
        ]
        return self.add_many(rows) if rows else []


class ThesisLogRepository(BaseRepository[ThesisLog]):
    def __init__(self, session: Session):
        super().__init__(session, ThesisLog)

    def save_many(self, entries: Sequence[dict]) -> list[ThesisLog]:
        rows = [
            ThesisLog(
                symbol=str(entry["symbol"]).upper(),
                theme=str(entry.get("theme") or "market_thesis"),
                cycle_id=entry.get("cycle_id"),
                report_id=entry.get("report_id"),
                thesis=str(entry.get("thesis") or ""),
                conclusion=str(entry.get("conclusion") or ""),
                confidence=float(entry.get("confidence") or 0.0),
                evidence_ids=list(entry.get("evidence_ids") or []),
                catalysts_json=json_safe(entry.get("catalysts_json") or []),
                risks_json=list(entry.get("risks_json") or []),
                reference_prices_json=json_safe(entry.get("reference_prices_json") or {}),
                outcome_json=json_safe(entry.get("outcome_json") or {}),
                reflection=entry.get("reflection"),
                status=str(entry.get("status") or "active"),
                review_date=entry.get("review_date"),
            )
            for entry in entries
        ]
        return self.add_many(rows) if rows else []

    def list_recent_by_symbol(self, symbol: str, limit: int = 10) -> list[ThesisLog]:
        return list(
            self.session.scalars(
                select(ThesisLog)
                .where(ThesisLog.symbol == symbol.upper())
                .order_by(desc(ThesisLog.id))
                .limit(limit)
            )
        )

    def list_active(self, limit: int = 50) -> list[ThesisLog]:
        return list(
            self.session.scalars(
                select(ThesisLog)
                .where(ThesisLog.status == "active")
                .order_by(desc(ThesisLog.id))
                .limit(limit)
            )
        )


class CoverageWorkspaceRepository(BaseRepository[CoverageWorkspace]):
    def __init__(self, session: Session):
        super().__init__(session, CoverageWorkspace)

    def get_by_slug(self, slug: str) -> CoverageWorkspace | None:
        return self.session.scalar(
            select(CoverageWorkspace).where(CoverageWorkspace.slug == slug)
        )

    def get_or_create_default(self, watchlist: Sequence[str]) -> CoverageWorkspace:
        normalized = [str(symbol).upper() for symbol in watchlist if str(symbol).strip()]
        slug = "core-" + "-".join(normalized).lower() if normalized else "core-watchlist"
        workspace = self.get_by_slug(slug)
        if workspace is None:
            workspace = self.add(
                CoverageWorkspace(
                    slug=slug,
                    name="Core Watchlist Research",
                    theme="core_watchlist",
                    watchlist_json=normalized,
                    notes="Automatically maintained workspace for the current watchlist.",
                )
            )
        else:
            workspace.watchlist_json = normalized
            workspace.updated_at = utc_now()
            self.session.flush()
        return workspace


class FundamentalSnapshotRepository(BaseRepository[FundamentalSnapshot]):
    def __init__(self, session: Session):
        super().__init__(session, FundamentalSnapshot)

    def save_many(
        self,
        *,
        cycle_id: str,
        snapshots: Sequence[dict],
    ) -> list[FundamentalSnapshot]:
        rows = [
            FundamentalSnapshot(
                cycle_id=cycle_id,
                symbol=str(snapshot["symbol"]).upper(),
                provider=str(snapshot.get("provider") or "unknown"),
                as_of=parse_optional_datetime(snapshot.get("as_of")) or utc_now(),
                status=str(snapshot.get("status") or "ok"),
                financials_json=json_safe(snapshot.get("financials_json") or {}),
                ratios_json=json_safe(snapshot.get("ratios_json") or {}),
                raw_json=json_safe(snapshot.get("raw_json") or snapshot),
            )
            for snapshot in snapshots
        ]
        return self.add_many(rows) if rows else []


class CatalystEventRepository(BaseRepository[CatalystEvent]):
    def __init__(self, session: Session):
        super().__init__(session, CatalystEvent)

    def save_many(
        self,
        *,
        cycle_id: str | None,
        events: Sequence[dict],
    ) -> list[CatalystEvent]:
        rows = [
            CatalystEvent(
                cycle_id=cycle_id,
                symbol=(
                    str(event.get("symbol")).upper()
                    if event.get("symbol") is not None
                    else None
                ),
                event_type=str(event.get("event_type") or "other"),
                event_date=event.get("event_date"),
                title=str(event.get("title") or ""),
                source=str(event.get("source") or "unknown"),
                importance=str(event.get("importance") or "medium"),
                raw_json=json_safe(event.get("raw_json") or event),
            )
            for event in events
        ]
        return self.add_many(rows) if rows else []


class BacktestRunRepository(BaseRepository[BacktestRun]):
    def __init__(self, session: Session):
        super().__init__(session, BacktestRun)

    def create_started(
        self,
        *,
        name: str,
        start_date: date | None = None,
        end_date: date | None = None,
        parameters_json: dict | None = None,
    ) -> BacktestRun:
        return self.add(
            BacktestRun(
                name=name,
                status="started",
                start_date=start_date,
                end_date=end_date,
                parameters_json=json_safe(parameters_json or {}),
                metrics_json={},
                result_json={},
            )
        )

    def mark_finished(
        self,
        run: BacktestRun,
        *,
        metrics_json: dict,
        result_json: dict,
    ) -> None:
        run.status = "finished"
        run.metrics_json = json_safe(metrics_json)
        run.result_json = json_safe(result_json)
        run.ended_at = utc_now()
        self.session.flush()

    def mark_failed(self, run: BacktestRun, error: str) -> None:
        run.status = "failed"
        run.error = error
        run.ended_at = utc_now()
        self.session.flush()


class BacktestExperimentRepository(BaseRepository[BacktestExperiment]):
    def __init__(self, session: Session):
        super().__init__(session, BacktestExperiment)

    def create_started(
        self,
        *,
        name: str,
        strategy_name: str,
        start_date: date,
        end_date: date,
        initial_cash: float,
        watchlist: Sequence[str],
        data_policy_json: dict,
        parameters_json: dict,
    ) -> BacktestExperiment:
        return self.add(
            BacktestExperiment(
                name=name,
                status="started",
                strategy_name=strategy_name,
                start_date=start_date,
                end_date=end_date,
                initial_cash=float(initial_cash),
                watchlist_json=[str(symbol).upper() for symbol in watchlist],
                data_policy_json=json_safe(data_policy_json),
                parameters_json=json_safe(parameters_json),
                metrics_json={},
                quality_json={},
            )
        )

    def mark_finished(
        self,
        experiment: BacktestExperiment,
        *,
        metrics_json: dict,
        report_markdown: str,
        quality_json: dict,
    ) -> None:
        experiment.status = "finished"
        experiment.metrics_json = json_safe(metrics_json)
        experiment.report_markdown = report_markdown
        experiment.quality_json = json_safe(quality_json)
        experiment.ended_at = utc_now()
        experiment.updated_at = utc_now()
        self.session.flush()

    def mark_failed(self, experiment: BacktestExperiment, error: str) -> None:
        experiment.status = "failed"
        experiment.error = error
        experiment.ended_at = utc_now()
        experiment.updated_at = utc_now()
        self.session.flush()


class BacktestStepRepository(BaseRepository[BacktestStep]):
    def __init__(self, session: Session):
        super().__init__(session, BacktestStep)

    def save_many(
        self,
        *,
        experiment_id: int,
        steps: Sequence[dict],
    ) -> list[BacktestStep]:
        rows = [
            BacktestStep(
                experiment_id=experiment_id,
                sim_cycle_id=str(step["sim_cycle_id"]),
                as_of=parse_optional_datetime(step.get("as_of")) or utc_now(),
                status=str(step.get("status") or "finished"),
                market_snapshot_json=json_safe(step.get("market_snapshot_json") or {}),
                research_input_json=json_safe(step.get("research_input_json") or {}),
                research_output_json=json_safe(step.get("research_output_json") or {}),
                structured_report_json=json_safe(step.get("structured_report_json") or {}),
                signals_json=json_safe(step.get("signals_json") or []),
                orders_json=json_safe(step.get("orders_json") or []),
                positions_json=json_safe(step.get("positions_json") or {}),
                cash=float(step.get("cash") or 0.0),
                equity=float(step.get("equity") or 0.0),
                portfolio_value=float(step.get("portfolio_value") or 0.0),
                step_return=float(step.get("step_return") or 0.0),
            )
            for step in steps
        ]
        return self.add_many(rows) if rows else []

    def list_by_experiment(self, experiment_id: int, limit: int = 500) -> list[BacktestStep]:
        return list(
            self.session.scalars(
                select(BacktestStep)
                .where(BacktestStep.experiment_id == experiment_id)
                .order_by(BacktestStep.as_of)
                .limit(limit)
            )
        )


class CostUsageRepository(BaseRepository[CostUsage]):
    def __init__(self, session: Session):
        super().__init__(session, CostUsage)

    def save_many(
        self,
        *,
        cycle_id: str | None,
        entries: Sequence[dict],
    ) -> list[CostUsage]:
        rows = [
            CostUsage(
                cycle_id=cycle_id,
                usage_type=str(entry.get("usage_type") or "unknown"),
                provider=str(entry.get("provider") or "unknown"),
                model=entry.get("model"),
                quantity=float(entry.get("quantity") or 0.0),
                unit=str(entry.get("unit") or "count"),
                estimated_cost_usd=float(entry.get("estimated_cost_usd") or 0.0),
                metadata_json=json_safe(entry.get("metadata_json") or {}),
            )
            for entry in entries
        ]
        return self.add_many(rows) if rows else []
