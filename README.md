# Trading Agent MVP

这是一个 Alpaca Paper Trading + LangGraph multi-agent research workflow 的第一版项目底座。

当前已经完成：

1. 项目骨架、依赖配置、环境变量样例、Docker Compose。
2. PostgreSQL 数据库模型、SQLAlchemy session、repository、Alembic 初始迁移。
3. Alpaca Paper account/position/order smoke test。
4. Alpaca Market Data 日线拉取和 snapshot features。
5. LangGraph 多 Agent ResearchGraph，使用 DeepSeek OpenAI-compatible API。
6. SPY trend strategy、order proposal、risk decision。
7. Alpaca Paper limit order execution、幂等 `client_order_id`。
8. Reconciliation 和 DeepSeek 中文日报。
9. APScheduler 定时任务。
10. FastAPI Web Dashboard。
11. LangGraph PostgreSQL checkpointer，可在 Cycle 详情页查看 checkpoint 状态和历史。
12. 后台任务可靠性层：自动重试、心跳、超时检测、手动重跑、同类任务防并发。
13. 真实新闻源：SEC EDGAR、Finnhub、NewsAPI 多信源合并分析。
14. P0 执行护栏：交易时段准入、Kill Switch、Paper 下单确认、订单状态同步、账户快照。
15. Research-first 首页：Markdown 日报阅读、历史报告切换、日报引用事件和信号展示。
16. 新闻正文与 SEC 证据层：正文抓取、证据片段、日报调研依据和首页证据库。
17. 日报阅读体验与研究深度优化：历史报告排版、Markdown 表格、研究型日报 prompt、正文优先级筛选。
18. 数据质量审计：信源成功/失败/缺 key、Mock 回退、历史回填证据和 claim-level 证据编号提示。
19. 默认调度研究优先：定时任务默认只跑日报与对账，Paper execution 保留为手动触发。
20. 重大事件深挖链路：watchlist strategic discovery、事件重要性评估、Tavily 深搜扩展、research dossier、行情一致性 guardrail。
21. 独立回测工作区：`/backtests` 通过明确 research interface 复用研究、策略和风控，但用 point-in-time 历史数据和 SimulatedBroker 隔离模拟结果。
22. 投委会结论卡：研究日报先给出结构化评级、行动含义、证据、反方风险、失效条件和下一步观察，再展开长文分析。

## 当前目录

```text
trading-agent-mvp/
  app/
    config/        # 环境变量与设置
    db/            # SQLAlchemy models, session, repositories
    data/          # Alpaca market data / mock news providers
    agents/        # LangGraph multi-agent research workflow
    strategy/      # deterministic strategy
    risk/          # risk rules
    execution/     # broker / order manager
    jobs/          # research, proposal, paper execution, reconciliation, report jobs
    backtest/      # point-in-time replay, simulated broker, metrics, reports
    reports/       # daily report generation
    monitoring/    # 后续放 logging/alerts
  alembic/         # 数据库迁移
  docs/            # 实现说明
  tests/           # 基础测试
```

## 本地启动

先进入项目目录：

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
```

创建环境变量文件：

```bash
cp .env.example .env
```

启动 PostgreSQL：

```bash
docker compose up -d
```

创建 Python 虚拟环境并安装依赖：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

执行数据库迁移：

```bash
alembic upgrade head
```

做一次配置检查：

```bash
python -m app.main
```

运行测试：

```bash
pytest
```

## 你现在需要准备

下一步是 Alpaca Paper smoke test，所以你需要准备：

- Alpaca Paper account。
- Paper API key。
- Paper API secret。
- 确认 `.env` 中：

```env
ALPACA_API_KEY=...
ALPACA_SECRET_KEY=...
ALPACA_BASE_URL=https://paper-api.alpaca.markets
ALPACA_DATA_FEED=iex
```

`https://paper-api.alpaca.markets/v2` 是 endpoint，不是 API key。API key 需要从 Alpaca dashboard 的 paper trading key 页面复制。

LLM key 可以稍后到 LangGraph Research Agent 那一步再填。DeepSeek 配置示例：

```env
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=...
DEEPSEEK_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-v4-flash
```

## Alpaca Paper Smoke Test

填好 `.env` 后，可以先跑只读检查：

```bash
python -m app.scripts.alpaca_smoke_test
```

确认只读检查通过后，再提交一笔会立即取消的 paper limit order：

```bash
python -m app.scripts.alpaca_smoke_test \
  --symbol QQQ \
  --side buy \
  --qty 1 \
  --limit-price 300 \
  --submit-test-order \
  --cancel-after-submit
```

详细说明见 [docs/step_03_alpaca_smoke_test.md](docs/step_03_alpaca_smoke_test.md)。

## Market Data Smoke Test

```bash
python -m app.scripts.market_data_smoke_test --show-bars
```

详细说明见 [docs/step_04_market_data.md](docs/step_04_market_data.md)。

## Research Agent Smoke Test

当前 ResearchGraph 是多 Agent workflow：

```text
collect_context
  -> supervisor_plan
  -> market_regime_agent
  -> news_event_agent
  -> risk_agent
  -> supervisor_synthesis
  -> report_agent
```

```bash
python -m app.scripts.research_agent_smoke_test
```

不拉行情、只验证 graph 和 LLM：

```bash
python -m app.scripts.research_agent_smoke_test --skip-market-data
```

详细说明见 [docs/step_05_06_research_agent.md](docs/step_05_06_research_agent.md) 和 [docs/step_14_multi_agent_research.md](docs/step_14_multi_agent_research.md)。

## Research To Signals Smoke Test

PostgreSQL 版本：

```bash
docker compose up -d
alembic upgrade head
python -m app.scripts.research_signal_job_smoke_test
```

Docker 没启动时，可以用 SQLite 临时文件：

```bash
python -m app.scripts.research_signal_job_smoke_test \
  --sqlite-path /tmp/trading_agent_research_signals.sqlite
```

详细说明见 [docs/step_07_08_research_to_signals.md](docs/step_07_08_research_to_signals.md)。

## Real News Sources

当前 ResearchGraph 支持多信源新闻输入：

```env
NEWS_PROVIDER_MODE=composite
FINNHUB_API_KEY=...
NEWSAPI_API_KEY=...
TAVILY_API_KEY=...
SEC_USER_AGENT=TradingAgentMVP your_email@example.com
NEWS_ENABLE_FINNHUB=true
NEWS_ENABLE_NEWSAPI=true
NEWS_ENABLE_SEC=true
NEWS_ENABLE_TAVILY=true
NEWS_ENABLE_GDELT=true
NEWS_ENABLE_FMP=true
NEWS_ENABLE_FRED=true
NEWS_ENABLE_GUARDIAN=true
NEWS_RESEARCH_TOPICS=Federal Reserve,inflation,Treasury yields,oil prices,crude oil,Middle East,Iran,tariffs,semiconductor,artificial intelligence,S&P 500
```

只验证信源：

```bash
python -m app.scripts.news_provider_smoke_test \
  --symbols AAPL,MSFT,NVDA \
  --limit 80
```

详细说明见 [docs/step_19_real_news_sources.md](docs/step_19_real_news_sources.md)。
Tavily / GDELT 和新闻质量评分见 [docs/step_24_research_data_quality_sources.md](docs/step_24_research_data_quality_sources.md)。
FMP / FRED / Guardian 接入见 [docs/step_25_fmp_fred_guardian_sources.md](docs/step_25_fmp_fred_guardian_sources.md)。

## News Documents Evidence

NewsAPI / Finnhub 主要提供标题、摘要、URL 和少量正文片段；SEC submissions 提供 filing 元数据，完整 filing 正文通过 SEC Archives URL 获取。系统现在会额外抓取原文 URL，清洗正文，生成摘要和证据片段，并保存到 `news_documents`。

抓取最近新闻 / SEC 文件正文：

```bash
python -m app.scripts.news_document_smoke_test --limit 8
```

重新抓取已存在记录：

```bash
python -m app.scripts.news_document_smoke_test --limit 8 --force
```

Dashboard 顶部也有“抓取正文”按钮。日报会读取正文证据，在首页“正文证据库”和日报“调研依据”里展示。

详细说明见 [docs/step_22_news_documents_evidence.md](docs/step_22_news_documents_evidence.md)。

## Proposal + Risk Smoke Test

这一步生成订单建议和风控结果，但不会提交 Alpaca 订单：

```bash
python -m app.scripts.proposal_risk_job_smoke_test
```

详细说明见 [docs/step_09_order_proposals_risk.md](docs/step_09_order_proposals_risk.md)。

## Paper Execution Smoke Test

这一步会提交真实 Alpaca Paper order。提交前会经过 P0 执行守卫：

- `TRADING_MODE=paper_auto`
- Kill Switch 已开启
- Alpaca market clock 显示已开盘
- Alpaca account 未被限制交易

```bash
python -m app.scripts.paper_execution_job_smoke_test
```

详细说明见 [docs/step_10_paper_execution.md](docs/step_10_paper_execution.md)。

## Reconciliation Smoke Test

同步 Alpaca Paper 订单状态和持仓快照：

```bash
python -m app.scripts.reconciliation_smoke_test
```

详细说明见 [docs/step_11_reconciliation.md](docs/step_11_reconciliation.md)。

## Daily Report Smoke Test

生成并保存 DeepSeek 中文日报：

```bash
python -m app.scripts.daily_report_smoke_test
```

详细说明见 [docs/step_12_daily_report.md](docs/step_12_daily_report.md)。

## Scheduler

查看调度计划：

```bash
python -m app.scripts.scheduler_app list
```

启动长期调度：

```bash
python -m app.scripts.scheduler_app start
```

## Web Dashboard

启动本地 GUI：

```bash
python -m app.scripts.web_app --host 127.0.0.1 --port 8000
```

打开：

```text
http://127.0.0.1:8000
```

Dashboard 是中文界面，可以查看最新运行批次、Multi-Agent 流程、风险评估、策略信号、订单、持仓、日报和正文证据，并手动触发研究链路、抓取正文、订单建议、对账、日报和纸面下单。

任务按钮会创建后台任务记录，最近任务状态会显示在首页。点击批次链接可进入 Cycle 详情页，复盘该批次的行情快照、Agent 输出、信号、订单建议、风控、订单、账户快照、持仓和日报。

首页“执行控制”区域可以暂停/恢复自动下单。Paper 下单需要勾选确认框；如果市场未开盘或 Kill Switch 暂停，后台任务会被标记为 `skipped`，不会提交订单。

首页现在优先展示研究日报。日报会按 Markdown 渲染，支持表格、链接和引用块；右侧可以切换历史报告，下面会展示该日报引用的结构化事件、策略信号和正文证据库。

详细说明见 [docs/step_15_web_dashboard.md](docs/step_15_web_dashboard.md)、[docs/step_16_cycle_detail_jobs.md](docs/step_16_cycle_detail_jobs.md)、[docs/step_21_research_report_dashboard.md](docs/step_21_research_report_dashboard.md)、[docs/step_22_news_documents_evidence.md](docs/step_22_news_documents_evidence.md)、[docs/step_23_report_readability_depth.md](docs/step_23_report_readability_depth.md)、[docs/step_32_system_coupling_review.md](docs/step_32_system_coupling_review.md) 和 [docs/step_33_engineering_investment_committee.md](docs/step_33_engineering_investment_committee.md)。

首页现在以工程化投资委员会为主视图，直接展示研究、结论、仓位、回测、真实表现和反馈改进的闭环状态。完整研究报告仍然保留，但作为“打开研究报告”按钮弹出的解释层，而不是压过决策闭环的主内容。

## Backtest Workspace

回测系统是独立页面，不混在研究日报首页里：

```text
http://127.0.0.1:8000/backtests
```

它通过 `app/research/interfaces.py` 复用研究输入/输出契约、技术分析、结构化报告、策略和风控语义，但使用 point-in-time 历史数据、`SimulatedBroker` 和 `backtest_*` 专属表保存结果。这样研究系统后续优化时，只要接口契约稳定，回测系统就不需要依赖日报页面或 live job 的内部实现。

页面内可以直接填写日期区间、标的列表、初始资金、Benchmark、新闻窗口、手续费、滑点和仓位上限，点击“按参数运行回测”后会按这些参数创建实验。也可以用脚本跑一组可复现的样例：

```bash
python -m app.scripts.backtest_smoke_test \
  --seed-demo-data \
  --name demo-backtest \
  --start-date 2026-01-05 \
  --end-date 2026-01-16
```

详细说明见 [docs/step_30_backtest_workspace.md](docs/step_30_backtest_workspace.md)。

## LangGraph PostgreSQL Checkpointer

长期运行时建议启用 Postgres checkpointer：

```env
LANGGRAPH_CHECKPOINTER=postgres
LANGGRAPH_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/trading?sslmode=disable
LANGGRAPH_SETUP_CHECKPOINTER=false
```

首次启用前初始化 LangGraph checkpoint 表：

```bash
python -m app.scripts.langgraph_checkpoint_setup
```

之后运行 research/signal job 时，ResearchGraph 的每一步 state 会写入 PostgreSQL。Cycle 详情页会展示 thread id、checkpoint history 数量、latest state 和错误信息。

详细说明见 [docs/step_17_langgraph_postgres_checkpoint.md](docs/step_17_langgraph_postgres_checkpoint.md)。

## Background Job Reliability

Web Dashboard 触发的任务现在会写入可靠任务状态：

- `attempt_count / max_attempts`
- `heartbeat_at`
- `next_run_at`
- `locked_by`
- `lock_expires_at`
- `parent_job_id`

同一任务类型使用 PostgreSQL advisory lock 防并发，失败会自动重试，心跳过期会被标记为 `timed_out`。失败、超时、跳过、完成的任务可以在 Job 详情页手动重跑。

配置：

```env
JOB_MAX_ATTEMPTS=2
JOB_RETRY_BACKOFF_SECONDS=5
JOB_TIMEOUT_SECONDS=900
JOB_HEARTBEAT_INTERVAL_SECONDS=20
```

详细说明见 [docs/step_18_job_reliability.md](docs/step_18_job_reliability.md)。

## P0 Execution Controls

P0 护栏覆盖真实闭环运行前最重要的执行控制：

- Alpaca market clock 交易时段准入。
- Dashboard 全局 Kill Switch。
- Paper 下单二次确认。
- 对账时同步订单状态、标记 stale open order。
- 保存账户快照和持仓快照。

配置：

```env
AUTO_TRADING_ENABLED=true
REQUIRE_MARKET_OPEN_FOR_PAPER_EXECUTION=true
AUTO_CANCEL_STALE_ORDERS=false
STALE_ORDER_CANCEL_MINUTES=120
```

详细说明见 [docs/step_20_p0_execution_controls.md](docs/step_20_p0_execution_controls.md)。

详细说明见 [docs/step_13_scheduler.md](docs/step_13_scheduler.md)。

## MVP 安全边界

当前默认：

```env
TRADING_MODE=paper_auto
ALLOW_MARKET_ORDERS=false
MAX_SINGLE_ORDER_NOTIONAL=50000
```

第一版不会支持 live trading。后续即使接 paper auto，下单也会走订单提案、风控审核、幂等检查和数据库记录。
