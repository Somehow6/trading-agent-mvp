from datetime import UTC, datetime

from app.config.settings import Settings
from app.data.catalyst_provider import MockCatalystProvider
from app.data.fundamentals_provider import MockFundamentalsProvider
from app.reports.daily_report import DeterministicDailyReportGenerator
from app.research.cost_tracking import estimate_research_usage_entries, summarize_usage
from app.research.evaluation import evaluate_signal_records
from app.research.model_catalog import build_model_catalog
from app.research.report_schema import build_structured_report_payload
from app.research.technicals import build_technical_analysis
from app.research.tracing import ResearchTraceBuffer
from app.research.validation import (
    validate_daily_report_context,
    validate_generated_report,
    validate_research_result,
)
from app.research.workflows import list_report_workflows


def test_research_validation_and_schema_build_structured_payload() -> None:
    context = {
        "latest_cycle_id": "cycle-1",
        "report_date": "2026-05-10",
        "events": [
            {
                "symbol": "SPY",
                "event_type": "macro",
                "direction": "neutral",
                "confidence": 0.7,
                "summary": "Rates remain the key risk.",
                "sources": ["https://example.com"],
                "evidence_id": "E1",
            }
        ],
        "signals": [
            {
                "symbol": "QQQ",
                "strategy_name": "spy_trend_v1",
                "signal": "target_long",
                "target_weight": 0.4,
                "confidence": 0.8,
                "metadata_json": {"reason": "trend"},
            }
        ],
        "documents": [{"evidence_id": "D1", "status": "fetched"}],
        "document_coverage": {"selected_cycle_document_count": 1},
        "event_materiality": [
            {"event_index": 1, "materiality_level": "high", "materiality_score": 0.8}
        ],
        "research_dossiers": [
            {
                "event_index": 1,
                "report_priority": "core",
                "corroboration_status": "confirmed",
                "one_line_assessment": "Rates affect index multiples.",
            }
        ],
    }
    context["structured_report"] = build_structured_report_payload(context)
    validation = validate_daily_report_context(context)

    assert validation["status"] == "pass"
    assert context["structured_report"]["core_conclusions"][0]["symbol"] == "SPY"
    assert context["structured_report"]["investment_committee"]["rating"] in {
        "Buy",
        "Overweight",
        "Hold",
        "Underweight",
        "Sell",
    }
    assert context["structured_report"]["investment_committee"]["evidence_ids"]
    assert context["structured_report"]["trade_ideas"][0]["symbol"] == "QQQ"
    generated_validation = validate_generated_report(
        context,
        """
# 交易系统日报

## 0. 投委会结论卡
- 评级：Hold
- 行动含义：QQQ 策略目标权重 40%，这是研究系统结论，不是投资建议。
- 置信度：0.75，证据强度中等。
- 主证据：E1, https://example.com
- 反方与风险：rates，估值传导仍有不确定性。
- 失效条件：new primary evidence changes event direction
- 下一步观察：Rates remain the key risk.

## 1. 今日核心结论
- Rates remain the key risk. 证据：E1；强度：中等。

## 1.1 数据质量提示
- source audit clean.

## 2. 研究主线与事件重要性
| 事件 | 重要性 | 证据状态 | 已确认事实 | 缺口 | 组合影响 |
|---|---|---|---|---|---|
| Rates remain the key risk. | high | confirmed | rates | no primary macro release | QQQ risk |

## 3. 市场状态与组合含义
当前市场结论仍需结合技术面确认。

## 4. 重大主题深挖
### 4.1 地缘政治 / 宏观
暂无重大地缘政治证据。宏观风险仍是利率路径。
### 4.2 公司事件与新闻
暂无公司一手事件。
### 4.3 行业 / 分析师 / 市场信号
科技股风险偏好受利率影响。

## 5. 结构化事件清单
| 事件 | 方向 | 置信度 | 风险标志 | 来源 |
|---|---|---|---|---|
| Rates remain the key risk. | neutral | 0.7 | rates | E1 |

## 6. 策略信号、订单与持仓
策略目标权重来自 trend 信号。

## 7. 调研依据
- E1 提供结构化事件证据。

## 8. 明日观察清单
- 观察利率变化是否继续压制 QQQ 风险偏好。
""",
    )
    assert generated_validation["status"] in {"pass", "warn"}
    assert "investment_committee_card" not in generated_validation["failed_checks"]


def test_deterministic_report_fallback_emits_committee_card() -> None:
    context = {
        "report_date": "2026-05-10",
        "structured_report": {
            "investment_committee": {
                "rating": "Hold",
                "action": "QQQ: 策略目标权重 40%，维持既有暴露并等待新增证据。",
                "confidence": 0.55,
                "evidence_ids": ["E1"],
                "risk_flags": ["macro_risk"],
                "counterpoints": ["fundamental snapshot provider returned no rows"],
                "invalidation_triggers": ["new primary evidence changes event direction"],
                "next_watch": [
                    {"symbol": "QQQ", "title": "watch rates", "reason": "research_event"}
                ],
            },
            "core_conclusions": [
                {
                    "symbol": "QQQ",
                    "summary": "Rates remain the key risk.",
                    "direction": "neutral",
                    "evidence_strength": "weak",
                    "evidence_ids": ["E1"],
                    "uncertainties": ["single source"],
                    "materiality_level": "high",
                    "impact_path": "Rates affect duration-heavy equities.",
                }
            ],
            "trade_ideas": [
                {
                    "symbol": "QQQ",
                    "signal": "target_long",
                    "target_weight": 0.4,
                    "confidence": 0.8,
                    "reason": "trend remains constructive",
                }
            ],
        },
        "events": [
            {
                "summary": "Rates remain the key risk.",
                "direction": "neutral",
                "confidence": 0.7,
                "risk_flags": ["macro_risk"],
                "sources": ["E1"],
            }
        ],
        "technical_analysis": {"rows": []},
        "source_audit_summary": {"ok_sources": ["mock"], "uses_mock": False},
        "document_coverage": {},
        "pre_report_validation": {"status": "warn", "warnings": ["coverage low"]},
        "documents": [],
        "llm_generation_error": "Insufficient Balance",
        "previous_committee_feedback": {
            "improvements": ["补齐真实表现快照后再评估仓位。"]
        },
    }

    _, content = DeterministicDailyReportGenerator().generate(context)
    validation = validate_generated_report(context, content)

    assert "## 0. 投委会结论卡" in content
    assert "Insufficient Balance" in content
    assert "补齐真实表现快照" in content
    assert validation["status"] in {"pass", "warn"}
    assert "investment_committee_card" not in validation["failed_checks"]


def test_investment_committee_downgrades_when_evidence_is_missing() -> None:
    context = {
        "latest_cycle_id": "cycle-no-evidence",
        "report_date": "2026-05-10",
        "events": [],
        "signals": [
            {
                "symbol": "QQQ",
                "strategy_name": "spy_trend_v1",
                "signal": "target_long",
                "target_weight": 0.8,
                "confidence": 1.0,
                "metadata_json": {"reason": "technical trend only"},
            }
        ],
    }

    committee = build_structured_report_payload(context)["investment_committee"]

    assert committee["rating"] == "Hold"
    assert committee["confidence"] == 0.45
    assert committee["evidence_ids"] == []
    assert "暂不升级为加仓结论" in committee["action"]
    assert committee["risk_flags"] == ["暂无结构化证据编号，投委会结论只能保持观察"]


def test_technical_provider_model_cost_and_evaluation_helpers() -> None:
    market_snapshot = {
        "SPY": {"last_close": 500, "ma_20": 490, "ma_50": 480, "ma_200": 450, "return_20d": 0.03},
        "QQQ": {
            "last_close": 400,
            "ma_20": 410,
            "ma_50": 420,
            "ma_200": 430,
            "volatility_20d": 0.6,
        },
    }
    technical = build_technical_analysis(market_snapshot)
    fundamentals = MockFundamentalsProvider().get_snapshots(["SPY", "QQQ"])
    catalysts = MockCatalystProvider().get_events(["SPY", "QQQ"])
    validation = validate_research_result(
        graph_result={"events": [{"sources": ["x"]}], "daily_summary": "summary"},
        news_items=[{"title": "a"}, {"title": "b"}, {"title": "c"}],
        source_audit_summary={"ok_sources": ["mock"], "uses_mock": False},
        market_snapshot=market_snapshot,
        technical_analysis=technical,
        fundamentals=fundamentals,
        catalysts=catalysts,
    )
    settings = Settings(_env_file=None, LLM_PROVIDER="deepseek", LLM_MODEL="deepseek-v4-flash")
    trace = ResearchTraceBuffer()
    trace.add("agent_graph", "pass", "ok")
    usage = estimate_research_usage_entries(
        settings=settings,
        cycle_id="cycle-1",
        trace_summary=trace.summary(),
        news_item_count=3,
        event_count=1,
    )
    evaluation = evaluate_signal_records(
        signals=[
            {
                "cycle_id": "cycle-1",
                "symbol": "QQQ",
                "signal": "target_long",
                "target_weight": 0.5,
                "confidence": 0.8,
            }
        ],
        market_bars=[
            {"symbol": "QQQ", "close": 100.0, "ts": datetime(2026, 5, 1, tzinfo=UTC)},
            {"symbol": "QQQ", "close": 104.0, "ts": datetime(2026, 5, 2, tzinfo=UTC)},
        ],
    )

    assert technical["regime"] == "mixed"
    assert validation["status"] == "pass"
    assert build_model_catalog(settings)["primary_model"] == "deepseek-v4-flash"
    assert summarize_usage(usage)["estimated_cost_usd"] > 0
    assert evaluation["metrics"]["directional_hit_rate"] == 1.0
    assert list_report_workflows()
