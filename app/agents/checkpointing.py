from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.engine.url import make_url

from app.agents.graph import build_research_graph
from app.config.settings import Settings, get_settings


def make_research_thread_id(cycle_id: str) -> str:
    return f"research-{cycle_id}"


def sqlalchemy_url_to_psycopg_url(database_url: str) -> str:
    url = make_url(database_url)
    if not url.drivername.startswith("postgresql"):
        raise ValueError("LangGraph Postgres checkpointer requires a PostgreSQL database URL.")
    url = url.set(drivername="postgresql")
    query = dict(url.query)
    query.setdefault("sslmode", "disable")
    return url.set(query=query).render_as_string(hide_password=False)


def get_langgraph_database_url(settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    if settings.langgraph_database_url:
        return settings.langgraph_database_url
    return sqlalchemy_url_to_psycopg_url(settings.database_url)


@contextmanager
def research_graph_runtime(
    *,
    settings: Settings | None = None,
    setup: bool | None = None,
) -> Iterator:
    settings = settings or get_settings()
    if settings.langgraph_checkpointer == "postgres":
        from langgraph.checkpoint.postgres import PostgresSaver

        db_uri = get_langgraph_database_url(settings)
        with PostgresSaver.from_conn_string(db_uri) as checkpointer:
            should_setup = settings.langgraph_setup_checkpointer if setup is None else setup
            if should_setup:
                checkpointer.setup()
            yield build_research_graph(checkpointer=checkpointer)
        return

    yield build_research_graph(checkpointer=InMemorySaver())


def _snapshot_to_dict(snapshot) -> dict[str, Any]:
    return {
        "values": getattr(snapshot, "values", {}),
        "next": list(getattr(snapshot, "next", ()) or ()),
        "config": getattr(snapshot, "config", {}),
        "metadata": getattr(snapshot, "metadata", {}),
        "created_at": getattr(snapshot, "created_at", None),
        "tasks": [str(task) for task in getattr(snapshot, "tasks", ()) or ()],
        "interrupts": [str(interrupt) for interrupt in getattr(snapshot, "interrupts", ()) or ()],
    }


def get_research_checkpoint_summary(
    *,
    thread_id: str,
    settings: Settings | None = None,
    history_limit: int = 12,
) -> dict[str, Any]:
    settings = settings or get_settings()
    if settings.langgraph_checkpointer != "postgres":
        return {
            "enabled": False,
            "thread_id": thread_id,
            "latest": None,
            "history": [],
            "error": "当前 LANGGRAPH_CHECKPOINTER 不是 postgres。",
        }

    try:
        with research_graph_runtime(settings=settings, setup=False) as graph:
            config = {"configurable": {"thread_id": thread_id}}
            latest = graph.get_state(config)
            history = []
            for index, item in enumerate(graph.get_state_history(config)):
                if index >= history_limit:
                    break
                history.append(item)
    except Exception as exc:
        return {
            "enabled": True,
            "thread_id": thread_id,
            "latest": None,
            "history": [],
            "error": str(exc),
        }

    return {
        "enabled": True,
        "thread_id": thread_id,
        "latest": _snapshot_to_dict(latest) if latest else None,
        "history": [_snapshot_to_dict(item) for item in history],
        "error": None,
    }
