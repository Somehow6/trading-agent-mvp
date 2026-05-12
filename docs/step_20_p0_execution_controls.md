# Step 20: P0 Execution Controls

这一阶段补齐真实闭环运行前最重要的 P0 护栏：

- 交易时段准入：Paper 下单前读取 Alpaca market clock。
- 全局 Kill Switch：可从网页暂停/恢复自动下单。
- Paper 下单二次确认：避免误触提交订单。
- 订单生命周期同步：对账时持续同步 broker order status。
- 账户快照：即使没有持仓，也保存账户权益、现金和购买力。

## 新增数据表

`system_controls`

保存系统级控制项。当前使用 key `auto_trading`：

```json
{
  "enabled": true,
  "reason": "用户在控制台恢复自动下单",
  "updated_by": "dashboard"
}
```

`account_snapshots`

保存每次对账时的账户状态：

- `equity`
- `cash`
- `buying_power`
- `portfolio_value`
- `cycle_id`
- `ts`

迁移文件：

```text
alembic/versions/0004_p0_execution_controls.py
```

执行：

```bash
alembic upgrade head
```

## 新增配置

```env
AUTO_TRADING_ENABLED=true
REQUIRE_MARKET_OPEN_FOR_PAPER_EXECUTION=true
AUTO_CANCEL_STALE_ORDERS=false
STALE_ORDER_CANCEL_MINUTES=120
```

含义：

- `AUTO_TRADING_ENABLED`：没有数据库控制记录时的默认自动下单状态。
- `REQUIRE_MARKET_OPEN_FOR_PAPER_EXECUTION`：为 true 时，Paper 下单必须在 Alpaca clock 显示开盘时才允许。
- `AUTO_CANCEL_STALE_ORDERS`：是否自动撤销超时未成交订单。默认 false，只标记 warning。
- `STALE_ORDER_CANCEL_MINUTES`：订单 open 多久后视为 stale。

## 执行守卫

核心实现：

```text
app/execution/trading_guard.py
```

`PaperExecutionJob` 在真正生成并提交订单前会执行：

1. `TRADING_MODE` 必须是 `paper_auto`。
2. Kill Switch 必须开启。
3. 如果开启时段校验，Alpaca market clock 必须是 `is_open=true`。
4. Alpaca account 不能处于 `trading_blocked` 或 `account_blocked`。

如果任一条件失败，任务返回：

```json
{
  "skipped": true,
  "reason": "...",
  "submitted_orders": [],
  "saved": {"orders": 0}
}
```

后台任务系统会把这类结果标记为 `skipped`，方便在 Job 详情页复盘。

## 网页变化

首页新增“执行控制”区域：

- 显示自动下单开关状态。
- 显示当前下单准入判断。
- 显示每条 guard check 的结果。
- 提供“暂停自动下单 / 恢复自动下单”按钮。
- Paper 下单必须勾选确认框。

普通研究链路、订单建议、对账、日报不会被 Kill Switch 阻断。Kill Switch 只阻断会向 Alpaca Paper 提交订单的 `paper_execution`。

## 订单生命周期同步

`ReconciliationJob` 现在会：

1. 保存账户快照。
2. 遍历本地有 `broker_order_id` 的订单。
3. 调用 Alpaca 查询最新订单状态。
4. 更新本地 `orders.status`。
5. 写入 `order_status_events`。
6. 标记超时 open order。
7. 如果 `AUTO_CANCEL_STALE_ORDERS=true`，向 Alpaca 发起撤单请求并记录 `cancel_requested` 事件。

当前 open-like 状态：

```text
new, accepted, pending_new, partially_filled, pending_replace, pending_cancel, held
```

## 调度变化

`reconciliation` 不再只在 16:20 ET 跑一次，而是在美股交易日：

```text
10:20, 11:20, 12:20, 13:20, 14:20, 15:20, 16:20 ET
```

这样 Paper 下单后的订单状态不会等到盘后才同步。

## 验收

已增加/更新测试：

- `tests/test_trading_guard.py`
- `tests/test_paper_execution_job.py`
- `tests/test_reconciliation.py`
- `tests/test_web_dashboard.py`
- `tests/test_models.py`

全量验证：

```bash
pytest -q
ruff check app tests
```

当前结果：

```text
58 passed
All checks passed
```
