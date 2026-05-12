# Step 16: Cycle 详情页 + 后台任务状态

这一步把 Web Dashboard 从“总览页面”扩展成可以复盘单次运行的控制台，并让网页按钮触发的任务写入 `job_runs` 状态表。

## 新增数据表

`job_runs` 记录从网页触发的任务：

- `job_type`：任务类型，例如 `research`、`proposals`、`reconciliation`。
- `status`：`queued`、`running`、`finished`、`failed`。
- `cycle_id`：任务产生或关联的 strategy cycle。
- `started_at` / `ended_at`。
- `error`。
- `result_json`：任务输出摘要。

迁移文件：

```text
alembic/versions/0002_job_runs.py
```

执行迁移：

```bash
alembic upgrade head
```

## 后台任务

首页按钮现在不再同步等待任务结束。点击按钮后：

1. 创建一条 `job_runs`，状态为 `queued`。
2. 页面立即返回。
3. FastAPI `BackgroundTasks` 在后台执行对应 job。
4. 任务开始时状态改为 `running`。
5. 成功后状态改为 `finished`，并写入 `cycle_id` 和 `result_json`。
6. 失败后进入自动重试；重试耗尽后状态改为 `failed`，并写入 `error`。
7. 如果心跳超时，页面/API 刷新时会标记为 `timed_out`。

首页的“后台任务”表会每 4 秒自动轮询 `/api/jobs`，因此任务状态会从“排队中 / 运行中”自动更新到“已完成 / 失败”，不需要手动刷新页面。

任务表还会展示尝试次数、最近心跳和重跑入口。详细机制见 `docs/step_18_job_reliability.md`。

当前支持：

- `运行研究链路`
- `生成订单建议`
- `盘后对账`
- `生成日报`
- `纸面下单`

## Cycle 详情页

入口：

```text
/cycles/{cycle_id}
```

JSON API：

```text
/api/cycles/{cycle_id}
```

详情页展示同一个 `cycle_id` 下的：

- strategy run 元数据。
- 关联后台任务。
- Agent trace。
- 风险评估。
- 研究摘要。
- 行情快照。
- supervisor plan。
- 新闻输入。
- LLM 结构化事件。
- 策略信号。
- 订单建议。
- 风控结果。
- 实际订单。
- 订单状态事件。
- 日报。

## Job 详情页

入口：

```text
/jobs/{job_run_id}
```

JSON API：

```text
/api/jobs/{job_run_id}
```

Job 详情页展示：

- 任务编号。
- 任务类型。
- 当前状态。
- 创建、开始、结束时间。
- 关联 `cycle_id`。
- 错误信息。
- `result_json` 完整输出。

## 使用方式

启动 Web：

```bash
python -m app.scripts.web_app --host 127.0.0.1 --port 8000
```

打开：

```text
http://127.0.0.1:8000
```

在首页点击最新批次、信号、事件或订单里的批次链接，即可进入详情页。

## 下一步建议

1. 给 `paper_execute` 加前端二次确认。
2. 做 per-cycle 图表：信号目标仓位、订单状态时间线、事件置信度。
3. 将 LangGraph checkpoint 和 job resume 操作打通。
4. 增加任务队列 worker 进程，支持真正的跨进程延迟重试。
