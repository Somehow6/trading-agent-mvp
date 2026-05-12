# Step 10: Alpaca Paper Execution

这一步完成第一版 paper trading 执行闭环。

## 当前能力

已经实现：

- `OrderManager`：生成稳定 `client_order_id`，先查本地 DB，再查 Alpaca，最后才提交订单。
- `PaperExecutionJob`：串起 research、signals、proposal、risk、paper order submission。
- `orders` 表写入：保存 broker order id、client order id、symbol、side、qty、limit price、status、raw response。
- 只提交 `risk_decisions.approved=true` 对应的 proposal。

## 流程

```text
ResearchSignalJob
  -> ProposalRiskJob
  -> approved order_proposals
  -> OrderManager
  -> Alpaca Paper submit limit order
  -> orders table
```

## 当前 paper 参数

`.env` 当前偏向功能跑通：

```env
TRADING_MODE=paper_auto
MAX_SINGLE_ORDER_NOTIONAL=50000
MAX_SYMBOL_WEIGHT=0.8
ALLOW_MARKET_ORDERS=false
```

仍然只用 limit order，不用 market order。

## Smoke Test

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.paper_execution_job_smoke_test
```

这会提交真实 Alpaca Paper order。

## 验收标准

输出中应该看到：

```json
{
  "saved": {
    "orders": 1
  },
  "submitted_orders": [
    {
      "source": "submitted",
      "symbol": "QQQ",
      "side": "buy",
      "status": "accepted"
    }
  ]
}
```

如果同一个 proposal 再提交一次，`source` 应该变成：

- `existing_db`：本地 DB 已经有订单。
- `existing_broker`：Alpaca 已经有同一个 `client_order_id`，但本地 DB 缺记录。

## 下一步

下一步是订单状态同步与对账：

```text
Alpaca orders
  -> update orders.status
  -> append order_status_events
  -> position snapshots
```
