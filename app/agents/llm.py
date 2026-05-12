from __future__ import annotations

from langchain_openai import ChatOpenAI

from app.config.settings import Settings, get_settings
from app.execution.alpaca_broker import secret_value


def build_chat_model(
    *,
    json_mode: bool = False,
    temperature: float = 0.0,
    settings: Settings | None = None,
) -> ChatOpenAI:
    settings = settings or get_settings()
    api_key = secret_value(settings.llm_api_key)
    if not api_key or api_key == "sk-xxx":
        raise ValueError(f"Missing API key for LLM_PROVIDER={settings.llm_provider}.")

    model_kwargs = {}
    if json_mode:
        model_kwargs["response_format"] = {"type": "json_object"}

    return ChatOpenAI(
        model=settings.llm_model,
        api_key=api_key,
        base_url=settings.llm_base_url,
        temperature=temperature,
        timeout=90,
        max_retries=2,
        model_kwargs=model_kwargs,
    )
