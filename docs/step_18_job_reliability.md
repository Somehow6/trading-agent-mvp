# Step 18: 后台任务可靠性层

这一步把 Web Dashboard 触发的后台任务从“简单执行”升级成可观察、可重试、可防重入的任务系统。

## 目标

当前覆盖：

- 同一任务类型防并发：PostgreSQL advisory lock。
- 自动重试：失败后按配置重试。
- 心跳续期：运行中的任务定期更新 `heartbeat_at` 和 `lock_expires_at`。
- 卡住检测：页面/API 刷新时会把心跳过期任务标记为 `timed_out`。
- 手动重跑：失败、超时、跳过、完成的任务可以创建子任务重跑。
- UI 可视化：首页、Cycle 详情页、Job 详情页展示尝试次数、心跳、锁、重跑入口。

## 新增字段

迁移文件：

```text
alembic/versions/0003_job_run_reliability.py
```

`job_runs` 新增：

- `parent_job_id`：手动重跑时指向原任务。
- `attempt_count`：已执行次数。
- `max_attempts`：最大尝试次数。
- `timeout_seconds`：心跳过期阈值。
- `heartbeat_at`：最近心跳。
- `next_run_at`：下一次自动重试时间。
- `locked_by`：当前运行者标识。
- `lock_expires_at`：心跳锁过期时间。

执行迁移：

```bash
alembic upgrade head
```

## 配置

```env
JOB_MAX_ATTEMPTS=2
JOB_RETRY_BACKOFF_SECONDS=5
JOB_TIMEOUT_SECONDS=900
JOB_HEARTBEAT_INTERVAL_SECONDS=20
```

说明：

- `JOB_MAX_ATTEMPTS=2` 表示首次执行失败后还会自动重试 1 次。
- `JOB_RETRY_BACKOFF_SECONDS` 会乘以当前 attempt，例如第一次失败后等待 5 秒，第二次失败后等待 10 秒。
- `JOB_TIMEOUT_SECONDS` 是心跳过期阈值，不是强制杀死 Python 函数。
- `JOB_HEARTBEAT_INTERVAL_SECONDS` 应明显小于 timeout。

## 状态流转

```text
queued
  -> running
  -> finished

running
  -> retrying
  -> running
  -> failed

running / retrying
  -> timed_out

queued
  -> skipped
```

`skipped` 主要用于同类型任务已经持有 advisory lock 的情况。例如两个 `paper_execution` 同时启动，后启动的任务会被跳过，避免重复下单。

## 并发保护

执行器在任务开始前使用：

```text
pg_try_advisory_lock(hash(job_type))
```

锁粒度是 `job_type`：

- `research`
- `proposals`
- `paper_execution`
- `reconciliation`
- `daily_report`

因此同一类任务不会并发运行，不同类任务可以并行。

## 手动重跑

入口：

```text
/jobs/{job_run_id}
```

可重跑状态：

- `finished`
- `failed`
- `timed_out`
- `skipped`

点击“重跑任务”会创建一条新的 `job_runs`，并把新任务的 `parent_job_id` 指向原任务。

## 当前边界

这一步解决的是“发现任务断了、避免重复跑、失败可重试”。它还不是完整 worker 队列：

1. 超时检测不会强制中断仍在运行的 Python 函数。真实强中断需要独立 worker 进程或任务队列。
2. 如果整个 Web 进程重启，正在运行的后台任务会停止；下次页面/API 刷新会把旧任务标记为 `timed_out`。
3. 自动重试发生在同一个后台执行线程里，不是持久化延迟队列。
4. 这一步没有做交易日历判断、订单撤单、真实新闻源。

## 验证

单元测试覆盖：

- 自动失败重试后成功。
- advisory lock 忙时任务进入 `skipped`。
- 心跳过期任务进入 `timed_out`。

运行：

```bash
ruff check .
python -m compileall -q app tests
pytest -q
```

当前验证结果：

```text
49 passed
```

## 下一步

下一层建议做：

1. 交易日历驱动调度：只在 Alpaca market open 时执行交易任务。
2. 全局 kill switch：暂停自动下单，但允许研究和对账继续跑。
3. `paper_execution` 前端二次确认。
4. 订单生命周期管理：open order 轮询、超时撤单、partial fill 同步。
