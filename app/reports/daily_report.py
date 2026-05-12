from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from app.agents.llm import build_chat_model


class DailyReportGenerator(Protocol):
    def generate(self, context: dict[str, Any]) -> tuple[str, str]:
        """Return title and report content."""


@dataclass
class LLMDailyReportGenerator:
    model_name: str

    def generate(self, context: dict[str, Any]) -> tuple[str, str]:
        llm = build_chat_model(json_mode=False, temperature=0.15)
        prompt = f"""
你是一个谨慎、细致的交易系统研究日报助手。请只基于下面 JSON 上下文写中文日报。

核心要求：
- 不要给投资建议。
- 不要使用“必须买入/必须卖出”等措辞。
- 不要编造上下文没有给出的新闻、价格、财务数据或来源。
- 不要只写表面结论；每个重要主题都要解释“为什么重要”和“怎样传导到标的/组合”。
- 如果证据不足，请明确写“证据不足”或“需要继续观察”，不要强行下结论。
- 如果上下文包含 documents/evidence_json，请把它们作为“调研依据”，用自己的话概括，不要长篇复制原文。
- 如果上下文包含 event_materiality / research_dossiers / evidence_expansion，
  必须把高重要性事件作为报告主线；低重要性事件只能放入观察项或忽略。
- 不要把单一来源、短摘要、聚合页或弱证据写成确定结论。
- 必须在报告开头写“数据质量提示”：说明 source_audit_summary、
  source_audit、document_coverage、evidence_quality 中的缺 key、失败源、mock、
  历史回填、正文覆盖率、弱证据和选中文档缺失标的。
- 每条核心结论必须标出证据编号，例如“证据：D12, E3；强度：中等”。
  D 表示 documents.id，E 表示结构化事件序号。
- 每条核心结论必须说明：事实、影响路径、不确定性、反方证据或缺口。
- 如果上下文包含 market_snapshot_analysis，必须以它为准；例如
  symbols_below_ma200 非空时，禁止写“所有标的均站上 200 日均线”。
- 如果上下文包含 structured_report，必须优先使用其中的 core_conclusions、
  investment_committee、core_conclusions、trade_ideas、watch_items 和 risk_register
  组织报告主线。
- 必须在“今日核心结论”之前写“投委会结论卡”，这不是投资建议，而是系统研究结论：
  包含评级、行动含义、置信度、主证据、反方/风险、失效条件和下一步观察。
- 评级只能使用 structured_report.investment_committee.rating；不要自行发明更激进的评级。
- 行动含义必须来自 structured_report.investment_committee.action，并说明受风险评估和证据质量约束。
- 必须明确“为什么不是相反结论”：写出反方证据、数据缺口或风险标志。
- 如果上下文包含 pre_report_validation / report_validation / research_validation，
  必须把失败或 warning 写入数据质量提示，不能隐藏证据和流程缺口。
- 如果上下文包含 fundamental_snapshots、catalyst_events、technical_analysis 或
  thesis_history，必须在相应主题里区分基本面、催化、技术面和已有 thesis 的证据。
- 如果上下文包含 available_workflows，只把它当作报告模板能力说明，不要把未执行的
  workflow 写成事实。
- 如果上下文包含 previous_committee_feedback，必须在数据质量提示或明日观察清单里说明
  上一轮闭环反馈要求这轮优先改进什么。
- 如果 documents 里的 evidence_scope 是 historical_backfill，
  必须明确称为“历史回填资料”，不能把它写成今日新证据。
- 如果没有持仓、订单未成交或没有相关数据，请明确说明。
- 输出 Markdown。
- 直接从 "# 交易系统日报" 开始，不要写“好的”“以下是”等寒暄前言。

请按这个结构输出：

# 交易系统日报

## 0. 投委会结论卡
- 评级：使用 structured_report.investment_committee.rating。
- 行动含义：使用 structured_report.investment_committee.action；强调这是研究系统结论，不是投资建议。
- 置信度：给出 structured_report.investment_committee.confidence，并解释证据强弱如何影响置信度。
- 主证据：列出 evidence_ids，引用 D/E 编号。
- 反方与风险：列出 risk_flags、counterpoints 和关键不确定性。
- 失效条件：列出 invalidation_triggers。
- 下一步观察：列出 next_watch 中最关键的 3-5 项。

## 1. 今日核心结论
- 用 3-5 条 bullet 写清楚今天最重要的市场判断、组合暴露和主要风险。
- 只允许把 materiality 为 high/critical 且证据不薄的事件放入核心结论。
- 每条都要带上置信度或证据强弱，例如“证据较强 / 中等 / 偏弱”，并列出证据编号。

## 1.1 数据质量提示
- 列出成功信源、失败信源、缺 key 信源、是否使用 mock。
- 说明本批次新正文数量、历史回填数量、正文覆盖率、选中文档缺失标的和弱证据数量。
- 说明重大事件是否触发了 evidence_expansion，以及深挖搜索是否拿到了额外材料。
- 如果本次没有可用正文或主要依赖标题/摘要，必须醒目标注证据偏弱。

## 2. 研究主线与事件重要性
- 用表格列出 high/critical 事件：事件、重要性、证据状态、已确认事实、缺口、组合影响。
- 对低重要性但被模型提到的事件，明确放入“观察项”，不要提升到核心主线。

## 3. 市场状态与组合含义
- 用表格列出主要标的的趋势状态、20日表现、波动率、关键背离。
- 表格后写 2-4 段解释：市场是风险偏好、风险收缩还是分化；哪些标的在贡献风险。

## 4. 重大主题深挖
至少包含以下子节；如果上下文没有足够材料，也要说明缺口：

### 4.1 地缘政治 / 宏观
写成研究笔记，而不是一句话总结。必须包含：
- 事实链：发生了什么，来源是什么。
- 影响路径：例如油价、利率、风险偏好、指数、科技股估值。
- 关联标的：SPY / QQQ / AAPL / MSFT / NVDA 哪些更相关，为什么。
- 证据与不确定性：哪些证据可靠，哪些只是弱信号。
- 次日观察点：还需要看什么数据或新闻确认。

### 4.2 公司事件与新闻
按 AAPL、MSFT、NVDA、SPY、QQQ 或上下文里的标的分组。每个相关标的尽量包含：
- 事件摘要：财报、SEC filing、产品、监管、分析师、市场新闻。
- 对业务或估值的可能含义。
- 对组合风险或策略信号的含义。
- 证据来源：优先引用 documents/evidence_json、SEC filing、新闻 URL。
- 不确定性：这条新闻还不能说明什么。
- 如果 research_dossiers 指出某事件只是中低重要性或单一来源，必须降级处理。

### 4.3 行业 / 分析师 / 市场信号
总结科技、AI、指数 ETF、分析师观点和市场情绪。要区分事实、观点和模型推断。

## 5. 结构化事件清单
用 Markdown 表格列出事件、方向、置信度、风险标志、来源。表格后写一句解释哪些事件最值得继续追踪。

## 6. 策略信号、订单与持仓
- 解释策略为什么给出当前目标权重。
- 解释 LLM 风险标志如何影响降仓或过滤。
- 列出订单状态、持仓、未实现盈亏和异常。

## 7. 调研依据
- 列出本次报告使用的关键文档和新闻。
- 对每个关键来源写 1-2 句“它提供了什么证据”。
- 如果来源只提供标题/摘要而没有正文，要说明证据较弱。
- 按来源质量分组：官方/一手数据、可信媒体、聚合/弱来源。

## 8. 明日观察清单
写 5-8 条具体观察项，避免泛泛而谈。例如“观察油价是否继续上行并压制 QQQ 风险偏好”。

上下文 JSON：
{json.dumps(context, ensure_ascii=False, indent=2, default=str)}
""".strip()
        title = f"投资研究日报 - {context['report_date']}"
        try:
            response = llm.invoke(
                [
                    (
                        "system",
                        "You write careful Chinese research-style trading-system daily reports.",
                    ),
                    ("user", prompt),
                ]
            )
            return title, normalize_report_content(str(response.content))
        except Exception as exc:
            fallback = DeterministicDailyReportGenerator(
                model_name=f"{self.model_name}-fallback"
            )
            fallback_title, fallback_content = fallback.generate(
                {**context, "llm_generation_error": _safe_error(exc)}
            )
            return fallback_title or title, fallback_content


@dataclass
class DeterministicDailyReportGenerator:
    model_name: str = "deterministic-report-fallback"

    def generate(self, context: dict[str, Any]) -> tuple[str, str]:
        title = f"投资研究日报 - {context['report_date']}"
        structured = context.get("structured_report") or {}
        committee = structured.get("investment_committee") or {}
        core_conclusions = _ensure_list(structured.get("core_conclusions"))
        trade_ideas = _ensure_list(structured.get("trade_ideas"))
        events = _ensure_list(context.get("events"))
        documents = _ensure_list(context.get("documents"))
        technical_rows = _ensure_list((context.get("technical_analysis") or {}).get("rows"))
        source_audit_summary = context.get("source_audit_summary") or {}
        document_coverage = context.get("document_coverage") or {}
        report_validation = context.get("pre_report_validation") or {}
        previous_feedback = context.get("previous_committee_feedback") or {}
        llm_error = context.get("llm_generation_error")
        action_text = committee.get("action", "暂无明确行动含义，维持观察。")
        counterpoints_text = _join(
            committee.get("counterpoints"),
            empty="暂无额外反方证据，但仍需继续观察",
        )
        coverage_line = (
            f"本批次正文：{document_coverage.get('selected_cycle_document_count', 0)}；"
            f"历史回填：{document_coverage.get('backfill_document_count', 0)}；"
            f"全文覆盖率：{document_coverage.get('selected_full_text_rate', 0)}"
        )
        validation_line = (
            f"预报告校验：{report_validation.get('status', 'unknown')}；"
            f"warnings：{_join(report_validation.get('warnings'), empty='无')}"
        )
        llm_status_line = (
            f"LLM 生成失败，已使用确定性 fallback 报告：{llm_error}"
            if llm_error
            else "LLM 生成状态：正常或未记录异常。"
        )
        content = f"""
# 交易系统日报

## 0. 投委会结论卡
- 评级：{committee.get("rating", "Hold")}
- 行动含义：{action_text} 这是研究系统结论，不是投资建议。
- 置信度：{committee.get("confidence", 0)}。该置信度受证据强弱、结构化事件置信度和策略信号共同约束。
- 主证据：{_join(committee.get("evidence_ids"), empty="暂无结构化证据编号")}
- 反方与风险：{_join(committee.get("risk_flags"), empty="暂无显式风险标志")}；{counterpoints_text}
- 失效条件：{_join(committee.get("invalidation_triggers"), empty="新增一手证据改变事件方向")}
- 下一步观察：{_watch_lines(committee.get("next_watch"))}

## 1. 今日核心结论
{_conclusion_lines(core_conclusions)}

## 1.1 数据质量提示
- 成功信源：{_join(source_audit_summary.get("ok_sources"), empty="无")}
- 失败信源：{_join(source_audit_summary.get("failed_sources"), empty="无")}
- 缺 key 信源：{_join(source_audit_summary.get("missing_key_sources"), empty="无")}
- 是否使用 mock：{source_audit_summary.get("uses_mock", False)}
- {coverage_line}
- {validation_line}
- 上一轮闭环反馈：{_join(previous_feedback.get("improvements"), empty="无")}
- {llm_status_line}

## 2. 研究主线与事件重要性
| 事件 | 重要性 | 证据状态 | 已确认事实 | 缺口 | 组合影响 |
|---|---:|---|---|---|---|
{_event_table_rows(core_conclusions)}

## 3. 市场状态与组合含义
| 标的 | 趋势 | 20日表现 | 波动率 | 风险标志 |
|---|---:|---:|---:|---|
{_technical_table_rows(technical_rows)}

当前市场判断以结构化事件和技术面快照为基础。若主要证据来自标题、摘要或历史回填，结论只能作为研究优先级和风险提示，不能升级为确定性判断。组合含义应服从风险评估、证据质量和现有持仓约束。

## 4. 重大主题深挖

### 4.1 地缘政治 / 宏观
{_macro_note(events)}

### 4.2 公司事件与新闻
{_company_note(events)}

### 4.3 行业 / 分析师 / 市场信号
结构化事件、新闻正文和技术面信号需要分层看待：事实负责确认发生了什么，观点负责解释可能影响，策略信号负责表达当前规则系统如何响应。若证据只来自单一来源或缺少正文，报告将其降级为观察项。

## 5. 结构化事件清单
| 事件 | 方向 | 置信度 | 风险标志 | 来源 |
|---|---:|---:|---|---|
{_raw_event_rows(events)}

## 6. 策略信号、订单与持仓
{_trade_lines(trade_ideas)}

## 7. 调研依据
{_document_lines(documents)}

## 8. 明日观察清单
{_next_watch_lines(committee.get("next_watch"))}
{_previous_feedback_lines(previous_feedback)}
""".strip()
        return title, normalize_report_content(content)


def compact_model_row(row, fields: list[str]) -> dict[str, Any]:
    return {field: getattr(row, field) for field in fields}


def normalize_report_content(content: str) -> str:
    text = str(content or "").strip()
    marker = "# 交易系统日报"
    if marker in text and not text.startswith(marker):
        text = text[text.index(marker) :]
    if text.startswith("```markdown"):
        text = text.removeprefix("```markdown").strip()
    if text.startswith("```"):
        text = text.removeprefix("```").strip()
    if text.endswith("```"):
        text = text.removesuffix("```").strip()
    return text


def _safe_error(exc: Exception) -> str:
    message = str(exc)
    return message[:500]


def _ensure_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _join(value: Any, *, empty: str = "-") -> str:
    rows = [str(item) for item in _ensure_list(value) if str(item).strip()]
    return "、".join(rows) if rows else empty


def _conclusion_lines(conclusions: list[dict[str, Any]]) -> str:
    if not conclusions:
        return "- 暂无足够高质量证据形成核心结论；需要继续观察。"
    lines = []
    for row in conclusions[:5]:
        evidence = _join(row.get("evidence_ids"), empty="证据不足")
        lines.append(
            "- "
            f"{row.get('symbol', 'GLOBAL')}：{row.get('summary', '')} "
            f"方向 {row.get('direction', 'neutral')}，"
            f"证据强度 {row.get('evidence_strength', 'unknown')}，证据：{evidence}。"
        )
    return "\n".join(lines)


def _event_table_rows(conclusions: list[dict[str, Any]]) -> str:
    if not conclusions:
        return "| 暂无核心事件 | - | - | - | 证据不足 | 维持观察 |"
    return "\n".join(
        "| "
        f"{row.get('summary', '')} | "
        f"{row.get('materiality_level', 'unknown')} | "
        f"{row.get('evidence_strength', 'unknown')} | "
        f"{row.get('direction', 'neutral')} | "
        f"{_join(row.get('uncertainties'), empty='暂无')} | "
        f"{row.get('impact_path', '')} |"
        for row in conclusions[:8]
    )


def _technical_table_rows(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "| 暂无技术面快照 | - | - | - | 数据缺口 |"
    return "\n".join(
        "| "
        f"{row.get('symbol', '-')} | "
        f"{row.get('trend_label', '-')} | "
        f"{row.get('return_20d', '-')} | "
        f"{row.get('volatility_20d', '-')} | "
        f"{_join(row.get('risk_flags'), empty='无')} |"
        for row in rows[:12]
    )


def _raw_event_rows(events: list[dict[str, Any]]) -> str:
    if not events:
        return "| 暂无结构化事件 | neutral | 0 | 无 | - |"
    return "\n".join(
        "| "
        f"{event.get('summary', '')} | "
        f"{event.get('direction', 'neutral')} | "
        f"{event.get('confidence', 0)} | "
        f"{_join(event.get('risk_flags'), empty='无')} | "
        f"{_join(event.get('sources'), empty='-')} |"
        for event in events[:12]
    )


def _macro_note(events: list[dict[str, Any]]) -> str:
    macro_events = [
        event for event in events if str(event.get("event_type", "")).lower() in {"macro", "market"}
    ]
    if not macro_events:
        return "本次上下文没有足够宏观或地缘政治一手证据。宏观部分维持观察，不强行上升为核心主线。"
    return " ".join(
        f"{event.get('summary', '')} 来源：{_join(event.get('sources'), empty='-')}。"
        for event in macro_events[:3]
    )


def _company_note(events: list[dict[str, Any]]) -> str:
    company_events = [
        event
        for event in events
        if str(event.get("event_type", "")).lower() not in {"macro", "market"}
    ]
    if not company_events:
        return "本次上下文没有足够公司级事件正文，不能形成公司事件强结论。"
    return " ".join(
        f"{event.get('symbol', 'GLOBAL')}：{event.get('summary', '')}。"
        for event in company_events[:6]
    )


def _trade_lines(trade_ideas: list[dict[str, Any]]) -> str:
    if not trade_ideas:
        return "- 暂无策略信号、订单或持仓上下文。"
    return "\n".join(
        "- "
        f"{idea.get('symbol', '-')}：{idea.get('signal', '-')}，"
        f"目标权重 {idea.get('target_weight', '-')}，"
        f"置信度 {idea.get('confidence', '-')}，"
        f"原因：{idea.get('reason', '未记录')}。"
        for idea in trade_ideas[:8]
    )


def _document_lines(documents: list[dict[str, Any]]) -> str:
    if not documents:
        return "- 暂无可用正文证据；本报告只能依赖结构化事件和来源审计。"
    return "\n".join(
        "- "
        f"{document.get('evidence_id', 'D?')}：{document.get('title', '')} "
        f"({document.get('source', '-')})，质量：{document.get('quality_label', '-') }。"
        for document in documents[:12]
    )


def _watch_lines(items: Any) -> str:
    rows = _ensure_list(items)
    if not rows:
        return "暂无明确观察项"
    return "；".join(str(item.get("title") or item.get("symbol") or item) for item in rows[:5])


def _next_watch_lines(items: Any) -> str:
    rows = _ensure_list(items)
    if not rows:
        return "- 继续观察是否有新的一手证据改变事件方向。\n- 继续观察策略信号是否与风险评估一致。"
    return "\n".join(
        f"- {item.get('symbol', 'GLOBAL')}：{item.get('title', '')} ({item.get('reason', 'watch')})"
        for item in rows[:8]
    )


def _previous_feedback_lines(feedback: dict[str, Any]) -> str:
    improvements = _ensure_list(feedback.get("improvements"))
    if not improvements:
        return ""
    return "\n".join(f"- 上一轮反馈：{item}" for item in improvements[:4])
