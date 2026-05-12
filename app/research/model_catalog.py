from __future__ import annotations

from typing import Any

from app.config.settings import Settings

MODEL_CAPABILITIES = {
    "deepseek-v4-flash": {
        "json_mode": True,
        "tool_calling": False,
        "vision": False,
        "notes": "Configured DeepSeek flash model for fast structured research.",
    },
    "deepseek-chat": {
        "json_mode": True,
        "tool_calling": False,
        "vision": False,
        "notes": "DeepSeek fallback chat model.",
    },
    "gpt-4.1-mini": {
        "json_mode": True,
        "tool_calling": True,
        "vision": True,
        "notes": "OpenAI fallback with strong structured output support.",
    },
}


def build_model_catalog(settings: Settings) -> dict[str, Any]:
    primary = settings.llm_model
    fallback_chain = _dedupe(settings.model_fallback_chain)
    if primary not in fallback_chain:
        fallback_chain.insert(0, primary)
    return {
        "provider": settings.llm_provider,
        "primary_model": primary,
        "base_url": settings.llm_base_url,
        "fallback_chain": fallback_chain,
        "capabilities": {
            model: MODEL_CAPABILITIES.get(
                model,
                {
                    "json_mode": True,
                    "tool_calling": False,
                    "vision": False,
                    "notes": "No explicit catalog entry; treated as generic chat model.",
                },
            )
            for model in fallback_chain
        },
    }


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = str(value).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result
