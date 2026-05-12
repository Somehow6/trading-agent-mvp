# Step 11: Order Status Sync + Reconciliation

这一步把 Alpaca Paper 订单状态和持仓状态同步回本地数据库。

## 当前能力

已经实现：

- 从本地 `orders` 读取 `broker_order_id`。
- 调用 Alpaca `get_order_by_id` 获取最新状态。
- 更新 `orders.status` 和 `orders.raw_response`。
- 追加 `order_status_events`。
- 拉取 Alpaca 当前持仓。
- 保存 `position_snapshots`。

## 流程

```text
local orders
  -> Alpaca get_order_by_id
  -> update orders
  -> insert order_status_events
  -> Alpaca positions
  -> insert position_snapshots
```

## Smoke Test

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.reconciliation_smoke_test
```

输出中应该看到：

```json
{
  "synced_orders": [
    {
      "before_status": "accepted",
      "after_status": "accepted"
    }
  ],
  "saved": {
    "order_status_events": 1,
    "position_snapshots": 0
  }
}
```

当前如果订单还没成交，`positions` 可能为空，这很正常。

## 下一步

下一步可以做两个方向：

1. `DailyReportJob`：基于行情、事件、订单、持仓、异常生成日报。
2. `Scheduler`：用 APScheduler 串起盘前、盘中、盘后任务。
