# Step 27: 重大事件深挖链路

这一阶段把日报从“新闻摘要”推进到“事件研究档案”。

## 目标

如果系统发现 Apple/Intel 芯片代工、NVIDIA 大型基础设施合作、美伊冲突这类重大事件，不能只引用第一条新闻标题就写结论。现在链路会先判断事件重要性，再对高重要性事件做定向搜索和证据整理。

## 新链路

```text
ResearchSignalJob
  -> 拉行情与基础新闻
  -> Tavily watchlist strategic discovery
  -> 初轮 LangGraph 研究
       -> event_materiality_agent
       -> research_dossier_agent
  -> 对 high/critical 事件做 Tavily deep expansion
  -> 合并、去重、过滤低价值网页
  -> 终轮 LangGraph 研究
  -> 保存 events / event_materiality / research_dossiers / evidence_expansion
  -> 抓正文
  -> 生成日报
```

## 事件重要性

`event_materiality_agent` 会按这些维度给事件打分：

- 是否影响收入、利润率、供应链、监管、资本开支、利率或组合风险。
- 对 watchlist 标的是否真正 material。
- 是否只是普通合作伙伴认证、分析师观点或低影响新闻。
- 是否需要继续搜索网页补证据。

高重要性事件会生成 `research_questions` 和 `search_queries`，供深搜使用。

## 研究档案

`research_dossier_agent` 会为事件输出：

- `report_priority`: core / supporting / monitor / exclude
- `corroboration_status`: confirmed / partially_confirmed / conflicting / single_source / insufficient
- claim-level 来源、证据质量、影响路径和缺口
- contradictions 和 data_gaps

日报只能把高重要性且证据不薄的事件放进核心结论。单一来源、短摘要、聚合页或弱证据必须降级。

## 信息源过滤

新闻候选现在会过滤低价值页面：

- 社交页：Facebook / Instagram / YouTube
- 行情页：Yahoo quote / research landing page
- MSN stock detail
- Slashdot firehose 聚合页

provider 错误入库前会脱敏，避免 API key 出现在 `source_audit.error`。

## 日报 guardrail

`DailyReportJob` 会生成 `market_snapshot_analysis`，包括每个标的是否高于 50 日和 200 日均线。报告 prompt 要求以它为准，例如 MSFT 低于 200 日均线时，禁止写“所有标的都站上 200 日均线”。

LLM 输出还会经过 `normalize_report_content()` 清理，确保日报直接从 `# 交易系统日报` 开始，不带“好的，以下是...”之类前言。

## 第三轮验证结果

临时库：

```text
/private/tmp/trading_agent_research_refactor_round3.sqlite
```

实际生成的 2026-05-09 报告已经满足这些检查：

- 无寒暄前言。
- MSFT 被正确标为低于 200 日均线。
- Apple/Intel 芯片代工被识别为高重要性供应链事件，但标注为初步消息和条款缺失。
- NVIDIA/IREN、NVIDIA/Corning 被作为核心事件深挖。
- FMP API key 在失败审计中被脱敏。
- 低价值社交页和行情页不再进入核心证据。
