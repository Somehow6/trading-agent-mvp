# Step 12: Daily Report

这一步生成并保存系统日报。

## 当前能力

`DailyReportJob` 会从数据库聚合：

- 最近一次 `strategy_runs`
- 最近的 `llm_events`
- 最近的 `signals`
- 最近的 `orders`
- 最近的 `order_status_events`
- 最近的 `position_snapshots`

然后调用 DeepSeek 生成中文 Markdown 日报，并写入 `daily_reports`。

## Smoke Test

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.daily_report_smoke_test
```

输出会包含：

```json
{
  "report_id": 1,
  "title": "...",
  "content": "...",
  "context": {}
}
```

## 注意

日报不提供投资建议，只总结：

- 市场状态
- 结构化事件
- 策略信号
- 订单状态
- 持仓情况
- 异常和不确定性

## 下一步

下一步是 APScheduler：

```text
10:05 ET paper execution
16:20 ET reconciliation
16:30 ET daily report
```
