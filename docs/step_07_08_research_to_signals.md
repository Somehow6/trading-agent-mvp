# Step 7-8: Research Output Persistence + SPY Trend Strategy

这一步把 research agent 的输出写入数据库，并实现第一版确定性策略。

## 当前能力

已经实现：

- `NewsItemRepository`：保存 mock/news 输入。
- `LLMEventRepository`：保存结构化 LLM events。
- `SignalRepository`：保存策略信号和目标仓位。
- `ResearchSignalJob`：串起行情、新闻、ResearchGraph、策略和数据库写入。
- `SpyTrendStrategy`：根据 SPY 是否站上 MA200 决定 QQQ 目标仓位。

## Job 流程

```text
create cycle_id
  -> fetch Alpaca market snapshot
  -> fetch mock news
  -> run LangGraph Research Agent
  -> save strategy_runs metadata
  -> save news_items
  -> save llm_events
  -> run SPY trend strategy
  -> save signals
```

这一步仍然不会下单。

## 策略规则

第一版策略：

```text
if SPY last_close > SPY ma_200:
    QQQ target_weight = 0.8
else:
    QQQ target_weight = 0.0
```

LLM 事件只允许降仓：

```text
if target_weight > 0 and research risk flags detected:
    target_weight *= 0.5
```

注意：LLM 不能把 `0.0` 仓位提升到 `0.8`。

## PostgreSQL Smoke Test

需要先启动 Docker Desktop：

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
docker compose up -d
source .venv/bin/activate
alembic upgrade head
python -m app.scripts.research_signal_job_smoke_test
```

## SQLite Smoke Test

如果 Docker 没启动，可以用 SQLite 临时文件验证完整流程：

```bash
source .venv/bin/activate
python -m app.scripts.research_signal_job_smoke_test \
  --sqlite-path /tmp/trading_agent_research_signals.sqlite
```

这会调用：

- Alpaca Market Data
- MockNewsProvider
- DeepSeek
- LangGraph
- SQLite 持久化
- SPY trend strategy

## 验收标准

输出中应该看到：

```json
{
  "saved": {
    "news_items": 3,
    "llm_events": 3,
    "signals": 1
  },
  "targets": [
    {
      "symbol": "QQQ",
      "target_weight": 0.4
    }
  ],
  "errors": []
}
```

`target_weight` 可能是：

- `0.8`：SPY 在 MA200 上方，且无触发降仓的研究风险。
- `0.4`：SPY 在 MA200 上方，但研究风险触发降仓。
- `0.0`：SPY 在 MA200 下方。

## 下一步

下一步是实现：

```text
target positions
  -> order proposals
  -> risk decisions
```

仍然先不自动提交 broker 订单，先把订单建议和风控拒绝/通过原因写进数据库。
