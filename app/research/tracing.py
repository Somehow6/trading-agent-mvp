from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class ResearchTraceEntryDraft:
    phase: str
    entry_type: str
    summary: str
    payload_json: dict[str, Any] = field(default_factory=dict)
    tool_name: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_record(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "entry_type": self.entry_type,
            "tool_name": self.tool_name,
            "summary": self.summary,
            "payload_json": self.payload_json,
            "created_at": self.created_at,
        }


class ResearchTraceBuffer:
    def __init__(self) -> None:
        self._entries: list[ResearchTraceEntryDraft] = []

    def add(
        self,
        phase: str,
        entry_type: str,
        summary: str,
        *,
        payload: dict[str, Any] | None = None,
        tool_name: str | None = None,
    ) -> None:
        self._entries.append(
            ResearchTraceEntryDraft(
                phase=phase,
                entry_type=entry_type,
                tool_name=tool_name,
                summary=summary,
                payload_json=payload or {},
            )
        )

    def extend_agent_trace(self, items: list[dict[str, Any]]) -> None:
        for item in items:
            agent = str(item.get("agent") or "agent")
            status = str(item.get("status") or "unknown")
            summary = str(item.get("summary") or agent)
            self.add(
                "agent_graph",
                status,
                summary,
                payload=item,
                tool_name=agent,
            )

    def to_records(self) -> list[dict[str, Any]]:
        return [entry.to_record() for entry in self._entries]

    def summary(self) -> dict[str, Any]:
        by_phase: dict[str, int] = {}
        by_type: dict[str, int] = {}
        for entry in self._entries:
            by_phase[entry.phase] = by_phase.get(entry.phase, 0) + 1
            by_type[entry.entry_type] = by_type.get(entry.entry_type, 0) + 1
        return {
            "entry_count": len(self._entries),
            "by_phase": by_phase,
            "by_type": by_type,
            "latest": [entry.to_record() for entry in self._entries[-8:]],
        }
