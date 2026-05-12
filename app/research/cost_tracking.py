from __future__ import annotations

from typing import Any

from app.config.settings import Settings

MODEL_COST_PER_1K = {
    "deepseek-v4-flash": {"input": 0.00014, "output": 0.00028},
    "deepseek-chat": {"input": 0.00014, "output": 0.00028},
    "gpt-4.1-mini": {"input": 0.0004, "output": 0.0016},
}


def estimate_research_usage_entries(
    *,
    settings: Settings,
    cycle_id: str,
    trace_summary: dict[str, Any],
    news_item_count: int,
    event_count: int,
    document_count: int = 0,
) -> list[dict[str, Any]]:
    graph_entries = int((trace_summary.get("by_phase") or {}).get("agent_graph") or 0)
    estimated_input_tokens = max(1_000, news_item_count * 420 + document_count * 900)
    estimated_output_tokens = max(600, event_count * 220 + graph_entries * 140)
    rates = MODEL_COST_PER_1K.get(settings.llm_model, {"input": 0.0, "output": 0.0})
    input_cost = estimated_input_tokens / 1_000 * rates["input"]
    output_cost = estimated_output_tokens / 1_000 * rates["output"]
    return [
        {
            "cycle_id": cycle_id,
            "usage_type": "llm_input_estimate",
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "quantity": estimated_input_tokens,
            "unit": "token",
            "estimated_cost_usd": round(input_cost, 6),
            "metadata_json": {
                "method": "deterministic_estimate",
                "news_item_count": news_item_count,
                "document_count": document_count,
            },
        },
        {
            "cycle_id": cycle_id,
            "usage_type": "llm_output_estimate",
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "quantity": estimated_output_tokens,
            "unit": "token",
            "estimated_cost_usd": round(output_cost, 6),
            "metadata_json": {
                "method": "deterministic_estimate",
                "event_count": event_count,
                "graph_trace_entries": graph_entries,
            },
        },
    ]


def summarize_usage(entries: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "entry_count": len(entries),
        "estimated_cost_usd": round(
            sum(float(entry.get("estimated_cost_usd") or 0.0) for entry in entries),
            6,
        ),
        "by_type": {
            str(entry.get("usage_type")): float(entry.get("quantity") or 0.0)
            for entry in entries
        },
    }
