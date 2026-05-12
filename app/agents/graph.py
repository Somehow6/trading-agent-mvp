from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph

from app.agents.nodes import (
    collect_context_node,
    event_materiality_agent_node,
    market_regime_agent_node,
    news_event_agent_node,
    report_agent_node,
    research_dossier_agent_node,
    risk_agent_node,
    supervisor_plan_node,
    supervisor_synthesis_node,
)
from app.agents.state import ResearchState


def build_research_graph(checkpointer=None):
    checkpointer = checkpointer or InMemorySaver()
    graph = StateGraph(ResearchState)
    graph.add_node("collect_context", collect_context_node)
    graph.add_node("supervisor_plan", supervisor_plan_node)
    graph.add_node("market_regime_agent", market_regime_agent_node)
    graph.add_node("news_event_agent", news_event_agent_node)
    graph.add_node("risk_agent", risk_agent_node)
    graph.add_node("supervisor_synthesis", supervisor_synthesis_node)
    graph.add_node("event_materiality_agent", event_materiality_agent_node)
    graph.add_node("research_dossier_agent", research_dossier_agent_node)
    graph.add_node("report_agent", report_agent_node)
    graph.set_entry_point("collect_context")
    graph.add_edge("collect_context", "supervisor_plan")
    graph.add_edge("supervisor_plan", "market_regime_agent")
    graph.add_edge("market_regime_agent", "news_event_agent")
    graph.add_edge("news_event_agent", "risk_agent")
    graph.add_edge("risk_agent", "supervisor_synthesis")
    graph.add_edge("supervisor_synthesis", "event_materiality_agent")
    graph.add_edge("event_materiality_agent", "research_dossier_agent")
    graph.add_edge("research_dossier_agent", "report_agent")
    graph.add_edge("report_agent", END)
    return graph.compile(checkpointer=checkpointer)
