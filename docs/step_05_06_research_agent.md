# Step 5-6: Mock News + LangGraph Research Agent

这一步把第一版 LLM research loop 跑起来。当前已经在 Step 14 升级为多 Agent 版本；本页保留基础 smoke test 和安全边界说明。

## 当前能力

已经实现：

- `MockNewsProvider`：返回固定新闻，避免 MVP 被外部新闻 API 卡住。
- `ResearchGraph`：LangGraph workflow，多 Agent supervisor 编排。
- DeepSeek OpenAI-compatible 接入。
- JSON Output：关键 Agent 节点要求模型返回 JSON object。
- Pydantic 校验：模型输出必须符合 `StructuredEvent` schema。
- Guardrail：低置信度事件会被强制改成 `neutral` 并追加 `low_confidence`。
- 中文研究摘要：基于结构化事件、市场结构和风险评估生成摘要。

## Graph 节点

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

详细多 Agent 设计见 [step_14_multi_agent_research.md](step_14_multi_agent_research.md)。

## DeepSeek 配置

`.env` 中使用：

```env
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=你的 DeepSeek API key
DEEPSEEK_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-v4-flash
```

DeepSeek 官方 API 是 OpenAI-compatible。当前实现用 `langchain-openai` 的 `ChatOpenAI`，通过 `base_url` 指向 DeepSeek。

事件抽取节点启用：

```python
model_kwargs={"response_format": {"type": "json_object"}}
```

同时 prompt 中明确包含 `JSON` 和示例结构，避免 JSON mode 返回空白或无效内容。

## Smoke Test

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.research_agent_smoke_test
```

只测试 graph 和 LLM，不拉行情：

```bash
python -m app.scripts.research_agent_smoke_test --skip-market-data
```

指定 watchlist：

```bash
python -m app.scripts.research_agent_smoke_test --symbols SPY,QQQ,NVDA
```

## 安全边界

Research Agent 只做：

- 事件抽取
- 风险提示
- 中文摘要

它不做：

- 买卖建议
- 目标仓位
- 下单
- 风控审批

后续策略层只允许 LLM 事件降低风险暴露，不能让 LLM 直接把仓位从 0 提升到目标仓位。

## 下一步

下一步是把 Research Agent 输出写入数据库，并实现 SPY trend strategy：

```text
market_snapshot + llm_events
  -> strategy target
  -> order proposal
  -> risk decision
```
