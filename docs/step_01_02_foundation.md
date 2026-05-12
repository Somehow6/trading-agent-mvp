# Step 1-2: 项目底座与数据库

本文档对应第一版实现路径里的前两步：

1. 搭项目骨架。
2. 建数据库模型和迁移。

## Step 1: 项目骨架

当前项目已经包含：

- `pyproject.toml`：Python 3.11+ 项目定义和依赖。
- `.env.example`：本地运行所需环境变量样例。
- `docker-compose.yml`：本地 PostgreSQL 16。
- `app/config/settings.py`：用 `pydantic-settings` 读取配置。
- `app/main.py`：最小配置检查入口。
- 分层目录：`data`、`agents`、`strategy`、`risk`、`execution`、`jobs`、`reports`、`monitoring`。

设计原则：

- LLM 和交易执行解耦。
- 配置集中从 `.env` 读取。
- `TRADING_MODE` 默认是 `research_only`。
- 第一版只允许 paper trading，不提供 live 自动交易开关。

## Step 2: 数据库模型

当前数据库使用 SQLAlchemy 2.0 declarative models，并通过 Alembic 管理迁移。

核心表如下：

| 表名 | 用途 |
|---|---|
| `strategy_runs` | 每次 job/cycle 的运行主记录 |
| `market_bars` | 行情 bar 数据 |
| `news_items` | 新闻、RSS、公告等原始输入 |
| `llm_events` | Research Agent 输出的结构化事件 |
| `signals` | 策略输出的目标仓位/信号 |
| `order_proposals` | 组合层生成的订单提案 |
| `risk_decisions` | 风控审核结果 |
| `orders` | 实际提交或准备提交给 broker 的订单记录 |
| `order_status_events` | broker 订单状态变化日志 |
| `position_snapshots` | 持仓快照 |
| `daily_reports` | 盘后日报 |

### 为什么加 `cycle_id`

几乎所有关键表都有 `cycle_id`，用于把一次完整闭环串起来：

```text
strategy_run
  -> market/news input
  -> llm_events
  -> signals
  -> order_proposals
  -> risk_decisions
  -> orders
  -> order_status_events
  -> position_snapshots/report
```

后面排查问题时，可以通过一个 `cycle_id` 复盘整次运行。

### 为什么拆 `order_proposals` 和 `orders`

自动交易里，“生成订单建议”和“真的发给券商”必须分开：

- `order_proposals` 保存策略想做什么。
- `risk_decisions` 保存风控为什么同意或拒绝。
- `orders` 保存实际 broker 订单。

这样 `research_only` / `paper_propose` / `paper_auto` 三种模式可以共用同一套数据结构。

### 迁移命令

启动数据库后执行：

```bash
alembic upgrade head
```

如果后续模型变化，生成迁移：

```bash
alembic revision --autogenerate -m "describe change"
```

再应用：

```bash
alembic upgrade head
```

## 下一步要做什么

下一步是 Alpaca Paper smoke test：

1. 读取 account。
2. 读取 clock/calendar。
3. 读取 positions。
4. 提交一笔很小的 paper limit order。
5. 查询并记录订单状态。
6. 验证 `client_order_id` 幂等逻辑。

你需要先准备 Alpaca paper API key/secret，并填入 `.env`。
