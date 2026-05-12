# Step 17: LangGraph PostgreSQL 持久化

这一步把 ResearchGraph 的 checkpointer 从进程内存切换为 PostgreSQL。这样 Web 进程、后台任务或调度器重启后，LangGraph 的 thread state 和每一步 checkpoint 仍然可以查询，后续也能继续扩展 human-in-the-loop、失败恢复和 time travel debugging。

## 新增依赖

```toml
langgraph-checkpoint-postgres
psycopg[binary,pool]
```

`langgraph-checkpoint-postgres` 提供 `PostgresSaver`，`psycopg_pool` 是它连接 PostgreSQL 时需要的连接池依赖。

## 环境变量

```env
LANGGRAPH_CHECKPOINTER=postgres
LANGGRAPH_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/trading?sslmode=disable
LANGGRAPH_SETUP_CHECKPOINTER=false
```

说明：

- `LANGGRAPH_CHECKPOINTER=memory`：本地快速测试，进程退出后 checkpoint 丢失。
- `LANGGRAPH_CHECKPOINTER=postgres`：长期运行推荐配置。
- `LANGGRAPH_DATABASE_URL` 使用 psycopg 原生 URL，不使用 SQLAlchemy driver 后缀。
- `LANGGRAPH_SETUP_CHECKPOINTER=false` 表示普通运行时不自动建表，避免每次任务启动都做 schema 检查。

## 初始化 checkpoint 表

第一次启用 Postgres checkpointer 前执行：

```bash
python -m app.scripts.langgraph_checkpoint_setup
```

执行后数据库会出现 LangGraph 自己的表：

```text
checkpoint_blobs
checkpoint_migrations
checkpoint_writes
checkpoints
```

这些表由 LangGraph 管理，和业务表 `strategy_runs`、`llm_events`、`signals` 等互相独立。

## 运行方式

ResearchSignalJob 会根据 settings 自动选择 checkpointer：

```python
with research_graph_runtime(settings=settings) as graph:
    result = graph.invoke(
        initial_state,
        config={"configurable": {"thread_id": thread_id}},
        durability="sync",
    )
```

每个 cycle 的 thread id 规则是：

```text
research-{cycle_id}
```

例如：

```text
research-research-signals-20260503T111530
```

`durability="sync"` 会让 graph 步骤完成时同步写入 checkpoint，更适合交易类任务的第一版。之后如果追求吞吐，可以评估异步 durability，但需要单独处理宕机窗口。

## 页面查看

Cycle 详情页现在新增了“LangGraph 持久化”区块：

```text
/cycles/{cycle_id}
```

可以看到：

- thread id。
- 当前 checkpointer。
- checkpoint history 数量。
- latest state 的 `next` 和 `created_at`。
- 最近 checkpoint metadata。
- 如果配置错误或表未初始化，会显示错误信息。

JSON API 也包含同样信息：

```text
/api/cycles/{cycle_id}
```

## 验证命令

初始化：

```bash
python -m app.scripts.langgraph_checkpoint_setup
```

跑一次 research/signal：

```bash
python -m app.scripts.research_signal_job_smoke_test --symbols SPY,QQQ,NVDA
```

查询 checkpoint 摘要：

```bash
python - <<'PY'
from app.agents.checkpointing import get_research_checkpoint_summary

summary = get_research_checkpoint_summary(
    thread_id="research-research-signals-20260503T111530",
    history_limit=20,
)
print(summary["enabled"])
print(summary["error"])
print(len(summary["history"]))
print((summary["latest"] or {}).get("next"))
PY
```

正常结果应该是：

```text
True
None
大于 0
[]
```

`next=[]` 表示 graph 已经执行到终点。history 数量大于 0 表示每一步 state 已经写入 PostgreSQL。

## 当前验证结果

本地已经完成一次真实 smoke：

- Watchlist：`SPY, QQQ, NVDA`
- LLM：DeepSeek OpenAI-compatible API
- Checkpointer：`postgres`
- Structured events：4
- Signals：1
- Checkpoint history：9
- Latest state：包含 `agent_trace`、`events`、`daily_summary`、`market_regime_report`、`risk_assessment` 等字段

## 注意事项

1. 不要把 SQLAlchemy URL 直接 `str(url)` 后传给 `PostgresSaver`，SQLAlchemy 默认会把密码渲染成 `***`。运行时连接串需要使用 `render_as_string(hide_password=False)`，日志和 UI 展示时再单独脱敏。
2. 普通测试应显式使用 memory checkpointer，避免单元测试依赖本机 PostgreSQL。
3. `PostgresSaver.setup()` 只在初始化脚本里执行，常规 research job 不自动建表。
4. 这一步只解决 LangGraph state 持久化，不等于完整任务恢复。下一步要做的是把后台 job 的失败重试、卡住检测和 resume 操作接进 UI。
