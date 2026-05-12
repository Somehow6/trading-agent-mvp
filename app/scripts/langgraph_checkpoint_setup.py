from __future__ import annotations

from sqlalchemy.engine.url import make_url

from app.agents.checkpointing import get_langgraph_database_url, research_graph_runtime
from app.config.settings import get_settings


def mask_database_url(database_url: str) -> str:
    url = make_url(database_url)
    if url.password:
        url = url.set(password="***")
    return str(url)


def main() -> None:
    settings = get_settings()
    if settings.langgraph_checkpointer != "postgres":
        print("LANGGRAPH_CHECKPOINTER is not postgres; nothing to set up.")
        return

    with research_graph_runtime(settings=settings, setup=True):
        pass
    print(
        "LangGraph Postgres checkpointer is ready: "
        f"{mask_database_url(get_langgraph_database_url(settings))}"
    )


if __name__ == "__main__":
    main()
