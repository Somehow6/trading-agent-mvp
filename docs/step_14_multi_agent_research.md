# Step 14: Multi-Agent ResearchGraph

这一步把原来的单一 Research Agent 升级为多 Agent workflow。目标不是增加花哨程度，而是把金融研究拆成可审计、可测试、可回放的职责边界。

## 调研结论

参考的官方方案：

- LangChain/LangGraph multi-agent overview: https://docs.langchain.com/oss/python/langchain/multi-agent/index
- Subagents / supervisor pattern: https://docs.langchain.com/oss/python/langchain/multi-agent/subagents
- Router pattern: https://docs.langchain.com/oss/python/langchain/multi-agent/router
- Handoffs pattern: https://docs.langchain.com/oss/python/langchain/multi-agent/handoffs
- LangGraph custom workflow: https://docs.langchain.com/oss/python/langchain/multi-agent/custom-workflow
- LangGraph persistence: https://docs.langchain.com/oss/python/langgraph/persistence
- LangGraph durable execution: https://docs.langchain.com/oss/python/langgraph/durable-execution

官方文档里比较适合我们的点：

- Multi-agent 适合把复杂任务拆成专门上下文，避免一个 Agent 同时承担所有职责。
- Subagents/supervisor 模式强调集中控制和上下文隔离。
- Router 模式强调路由到专家节点，然后汇总结果。
- Custom workflow 允许用 LangGraph 把确定性逻辑和 Agent 节点混合在同一个 graph 中。
- Persistence/checkpointer 会保存每一步状态，后续可以用于人工审批、恢复、调试和回放。

暂时没有采用自由 handoff，因为 handoff 更适合客服、销售、问答等“当前对话状态切换”。交易研究更需要固定审计链路：先看行情结构，再抽新闻事件，再做风险评估，最后汇总。

## 当前 Graph

```text
collect_context
  -> supervisor_plan
  -> market_regime_agent
  -> news_event_agent
  -> risk_agent
  -> supervisor_synthesis
  -> report_agent
  -> END
```

## Agent 分工

`supervisor_plan`

- 输入 watchlist、market snapshot、news items。
- 输出研究目标、需要调用的专家、重点 symbols、风险问题。
- 失败时使用 deterministic fallback。

`market_regime_agent`

- 只看行情快照。
- 输出 `risk_on|risk_off|mixed|unknown`、置信度、观察和风险 flags。
- 失败时用 SPY `last_close` vs `ma_200` 做 fallback。

`news_event_agent`

- 只做新闻/上下文事件抽取。
- 输出 `StructuredEvent` 列表。
- 不决定仓位、不审批订单。

`risk_agent`

- 读取 market regime 和 extracted events。
- 输出整体风险等级、风险 flags、`exposure_modifier` 风险提示。
- 这个 modifier 只是研究提示，不直接驱动下单。

`supervisor_synthesis`

- 确定性汇总节点，不调用 LLM。
- 校验所有事件，低置信度事件改成 `neutral` 并追加 `low_confidence`。
- 如果风险 Agent 输出风险 flags，或整体风险为 `medium|high|unknown`，会追加一个 synthetic macro risk event。
- 去重后写入最终 `events`，保持下游策略兼容。

`report_agent`

- 基于市场结构、风险评估、最终 events 和行情快照生成中文摘要。
- 不输出买卖建议。

## State 字段

新增中间状态：

```python
supervisor_plan: dict
market_regime_report: dict
news_events: list[dict]
risk_assessment: dict
agent_trace: list[dict]
```

保留原下游字段：

```python
events: list[dict]
daily_summary: str
errors: list[str]
model_name: str
```

所以策略、风控、下单链路仍然读取 `events` 和 `daily_summary`，不需要重写。

## 持久化

`ResearchSignalJob` 会把以下内容写入 `strategy_runs.metadata_json` 和 `llm_events.raw_response`：

- `supervisor_plan`
- `market_regime_report`
- `risk_assessment`
- `agent_trace`
- `daily_summary`
- `errors`

当前 graph 仍使用 `InMemorySaver`。长期部署时建议切到 PostgreSQL checkpointer，让每个节点的 state snapshot 可以跨进程恢复。

## 测试

基础单测：

```bash
pytest tests/test_research_agent.py
```

全量测试：

```bash
pytest
```

只测 graph + DeepSeek，不拉行情：

```bash
python -m app.scripts.research_agent_smoke_test --skip-market-data
```

真实行情 + DeepSeek：

```bash
python -m app.scripts.research_agent_smoke_test
```

完整 research -> signal -> DB：

```bash
python -m app.scripts.research_signal_job_smoke_test
```

## 下一步建议

1. 把 `market_regime_agent` 和 `news_event_agent` 改成并行 fan-out，然后统一汇总。
2. 接入真实新闻源：Finnhub、SEC RSS、OpenBB 或公司 press releases。
3. 将 `InMemorySaver` 替换为 PostgreSQL checkpointer。
4. 在 `supervisor_synthesis` 后加入 human approval interrupt，用于 paper_auto 前的人工审批。
5. 将 `agent_trace` 接入 Langfuse 或 UI，方便查看每个 Agent 的输入输出和成本。
