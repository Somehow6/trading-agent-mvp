from app.agents.nodes import (
    _fallback_event_materiality,
    _fallback_research_dossiers,
    collect_context_node,
    guardrail_node,
    supervisor_synthesis_node,
)
from app.agents.state import ResearchState


def test_collect_context_node_builds_notes() -> None:
    state: ResearchState = {
        "watchlist": ["SPY"],
        "market_snapshot": {"SPY": {"last_close": 100.0}},
        "news_items": [{"symbol": "SPY", "title": "Test", "source": "mock"}],
        "as_of": "2026-05-02T00:00:00Z",
        "raw_research_notes": "",
        "events": [],
        "daily_summary": "",
        "errors": [],
        "model_name": "test",
    }

    result = collect_context_node(state)

    assert "WATCHLIST" in result["raw_research_notes"]
    assert "MARKET SNAPSHOT" in result["raw_research_notes"]
    assert "NEWS ITEMS" in result["raw_research_notes"]
    assert result["agent_trace"][0]["agent"] == "collect_context"


def test_guardrail_sets_low_confidence_event_to_neutral() -> None:
    state: ResearchState = {
        "watchlist": ["SPY"],
        "market_snapshot": {},
        "news_items": [],
        "as_of": "2026-05-02T00:00:00Z",
        "raw_research_notes": "",
        "events": [
            {
                "symbol": "SPY",
                "event_type": "macro",
                "direction": "bullish",
                "confidence": 0.2,
                "risk_flags": [],
                "summary": "Weak evidence.",
                "sources": ["mock"],
            }
        ],
        "daily_summary": "",
        "errors": [],
        "model_name": "test",
    }

    result = guardrail_node(state)

    assert result["events"][0]["direction"] == "neutral"
    assert "low_confidence" in result["events"][0]["risk_flags"]


def test_supervisor_synthesis_adds_risk_event_and_applies_guardrail() -> None:
    state: ResearchState = {
        "watchlist": ["SPY", "QQQ"],
        "market_snapshot": {},
        "news_items": [],
        "as_of": "2026-05-02T00:00:00Z",
        "raw_research_notes": "",
        "events": [],
        "news_events": [
            {
                "symbol": "QQQ",
                "event_type": "market_move",
                "direction": "bullish",
                "confidence": 0.3,
                "risk_flags": [],
                "summary": "Weak momentum evidence.",
                "sources": ["mock"],
            }
        ],
        "risk_assessment": {
            "overall_risk_level": "medium",
            "confidence": 0.7,
            "risk_flags": ["trend_risk"],
            "exposure_modifier": 0.5,
            "notes": ["SPY trend risk is elevated."],
        },
        "daily_summary": "",
        "errors": [],
        "model_name": "test",
        "agent_trace": [],
    }

    result = supervisor_synthesis_node(state)

    assert len(result["events"]) == 2
    assert result["events"][0]["direction"] == "neutral"
    assert "low_confidence" in result["events"][0]["risk_flags"]
    assert result["events"][1]["event_type"] == "macro"
    assert result["events"][1]["risk_flags"] == ["trend_risk"]
    assert result["agent_trace"][-1]["agent"] == "supervisor_synthesis"


def test_materiality_fallback_expands_high_impact_supply_chain_event() -> None:
    state: ResearchState = {
        "watchlist": ["AAPL"],
        "market_snapshot": {},
        "news_items": [],
        "as_of": "2026-05-02T00:00:00Z",
        "raw_research_notes": "",
        "events": [
            {
                "symbol": "AAPL",
                "event_type": "product",
                "direction": "bullish",
                "confidence": 0.75,
                "risk_flags": ["supply_chain_risk"],
                "summary": "Apple and Intel reach chip foundry agreement.",
                "sources": ["https://example.com/apple-intel"],
            }
        ],
        "daily_summary": "",
        "errors": [],
        "model_name": "test",
    }

    result = _fallback_event_materiality(state)

    assert result.events[0].materiality_level in {"high", "critical"}
    assert result.events[0].should_expand is True
    assert result.events[0].search_queries


def test_research_dossier_fallback_marks_single_source_core_as_thin() -> None:
    state: ResearchState = {
        "watchlist": ["AAPL"],
        "market_snapshot": {},
        "news_items": [],
        "as_of": "2026-05-02T00:00:00Z",
        "raw_research_notes": "",
        "events": [
            {
                "symbol": "AAPL",
                "event_type": "product",
                "direction": "bullish",
                "confidence": 0.75,
                "risk_flags": ["supply_chain_risk"],
                "summary": "Apple and Intel reach chip foundry agreement.",
                "sources": ["https://example.com/apple-intel"],
            }
        ],
        "event_materiality": [
            {
                "event_index": 1,
                "symbol": "AAPL",
                "materiality_level": "high",
                "materiality_score": 0.82,
                "should_expand": True,
                "research_questions": ["What is confirmed?"],
                "search_queries": ["Apple Intel chip foundry agreement"],
            }
        ],
        "daily_summary": "",
        "errors": [],
        "model_name": "test",
    }

    result = _fallback_research_dossiers(state)

    assert result.dossiers[0].report_priority == "core"
    assert result.dossiers[0].corroboration_status == "single_source"
