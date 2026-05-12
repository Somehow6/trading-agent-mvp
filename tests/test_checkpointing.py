from __future__ import annotations

import pytest

from app.agents.checkpointing import (
    get_langgraph_database_url,
    get_research_checkpoint_summary,
    make_research_thread_id,
    sqlalchemy_url_to_psycopg_url,
)
from app.config.settings import Settings


def test_make_research_thread_id_is_stable() -> None:
    assert make_research_thread_id("20260503T120000") == "research-20260503T120000"


def test_sqlalchemy_url_to_psycopg_url_normalizes_driver_and_sslmode() -> None:
    result = sqlalchemy_url_to_psycopg_url(
        "postgresql+psycopg://postgres:postgres@localhost:5432/trading"
    )

    assert result == "postgresql://postgres:postgres@localhost:5432/trading?sslmode=disable"


def test_sqlalchemy_url_to_psycopg_url_preserves_existing_sslmode() -> None:
    result = sqlalchemy_url_to_psycopg_url(
        "postgresql+psycopg://postgres:postgres@localhost:5432/trading?sslmode=require"
    )

    assert result == "postgresql://postgres:postgres@localhost:5432/trading?sslmode=require"


def test_sqlalchemy_url_to_psycopg_url_rejects_non_postgres() -> None:
    with pytest.raises(ValueError):
        sqlalchemy_url_to_psycopg_url("sqlite+pysqlite:///:memory:")


def test_get_langgraph_database_url_uses_override() -> None:
    settings = Settings(
        _env_file=None,
        LANGGRAPH_DATABASE_URL="postgresql://example/app?sslmode=disable",
    )

    assert get_langgraph_database_url(settings) == "postgresql://example/app?sslmode=disable"


def test_checkpoint_summary_reports_memory_mode_without_db_access() -> None:
    settings = Settings(_env_file=None, LANGGRAPH_CHECKPOINTER="memory")

    summary = get_research_checkpoint_summary(thread_id="research-test", settings=settings)

    assert summary["enabled"] is False
    assert summary["thread_id"] == "research-test"
    assert summary["history"] == []
