# Step 15: 中文 Web Dashboard

这一步新增一个轻量中文 Web GUI，用来查看交易 Agent 当前状态，并手动触发已有 job。界面风格参考苹果官网的简约、留白、克制动效和清晰层级，但定位是交易操作台，不使用大图 hero，也不做产品宣传页。

## 启动

```bash
cd /Users/harrywang/agent_workspace/trading-agent-mvp
source .venv/bin/activate
python -m app.scripts.web_app --host 127.0.0.1 --port 8000
```

浏览器访问：

```text
http://127.0.0.1:8000
```

JSON API：

```text
http://127.0.0.1:8000/api/dashboard
```

## 当前页面

第一版页面包含：

- Alpaca Paper 账户概览。
- 最新运行批次。
- 最新 Multi-Agent 流程。
- 最新风险评估。
- 最新研究摘要。
- 最近策略信号。
- 最近订单。
- 最近 LLM 结构化事件。
- 最近持仓快照。
- 最新日报。

## 手动触发按钮

页面右上角提供：

- `运行研究链路`：运行 `ResearchSignalJob`，拉行情、跑 multi-agent research、生成 signal 并落库。
- `生成订单建议`：运行 `ProposalRiskJob`，在 research 基础上生成 order proposals 和 risk decisions。
- `盘后对账`：同步 Alpaca Paper order status 和 positions snapshot。
- `生成日报`：运行日报流水线，包含研究链路、正文抓取、证据审计和 LLM 日报落库。
- `纸面下单`：运行完整 paper execution，会真实提交 Alpaca Paper order。

`纸面下单` 仍然是 paper account，但会向 Alpaca Paper API 发送订单。

## 视觉原则

- 中文优先，英文枚举只保留在底层数据里。
- 操作台优先，不使用大幅宣传图或营销式 hero。
- 浅色背景、细边界、少量阴影、充足留白。
- 卡片半径控制在 8px 内，保证工具界面紧凑、工整。
- 重要操作按钮保持明确文案，避免图标含义不清。

## 技术实现

新增模块：

```text
app/web/dashboard.py
app/web/templates/dashboard.html
app/web/static/styles.css
app/scripts/web_app.py
```

后端使用 FastAPI + Jinja2：

- `GET /` 渲染 dashboard。
- `GET /api/dashboard` 返回 dashboard JSON。
- `POST /actions/{action}` 创建后台任务，然后回到 dashboard。
- `GET /cycles/{cycle_id}` 查看单个批次详情。
- `GET /api/cycles/{cycle_id}` 返回单个批次 JSON。

当前没有单独做前端框架，目的是先快速接进现有 Python 闭环。后续如果需要更强交互，可以在这个 API 上接 React/Vue 或 HTMX。

Cycle 详情页和后台任务状态见 [step_16_cycle_detail_jobs.md](step_16_cycle_detail_jobs.md)。

## 下一步建议

1. 将 job 触发改成后台任务队列，避免长任务阻塞浏览器请求。
2. 加入 per-cycle 详情页，点击 cycle 查看完整 market snapshot、Agent state、events、signals、orders。
3. 加入 websocket 或轮询，让订单状态和 job 状态自动刷新。
4. 加入图表：equity curve、仓位变化、信号历史、事件置信度分布。
5. 加入用户权限，避免外部误触发 paper execution。
