# Step 25: Research-first UI 重构

本步骤把 Web 首页从“交易控制台”重构为“市场研究日报 / 新闻情报工作台”。

## 目标

- 第一屏优先回答研究结论、证据覆盖度和报告时间。
- 交易、券商连接、订单执行降级到底部 Execution Layer。
- 证据、事件、策略信号被组织成同一条研究链路，而不是分散后台表。
- 页面壳、展示 view-model、业务任务执行保持解耦，避免后续新闻源或报告 prompt 改动时牵连 UI。

## 结构边界

展示派生数据集中在：

```text
app/web/dashboard.py
```

新增 `build_brief_state()`，只从已有 `DailyReport.raw_json`、`latest_research` 和 counts 中整理首页所需的摘要，不改变新闻抓取、日报生成、交易执行等业务流程。

共享页面壳集中在：

```text
app/web/templates/base.html
```

首页、批次详情、任务详情都通过 `base.html` 继承同一套 topbar、通知和主内容框架。

首页信息架构集中在：

```text
app/web/templates/dashboard.html
```

首页现在分为：

- `brief-hero`：市场研究日报第一屏。
- `insight-strip`：研究覆盖度指标。
- `conclusion-grid`：核心结论。
- `report-workspace`：报告阅读器 + 历史报告侧栏。
- `Evidence & Impact`：事件影响、策略含义、正文证据。
- `Research Pipeline`：Agent 流程、风险评估、研究摘要。
- `Operations`：后台任务。
- `Execution Layer`：券商连接、订单建议、对账、Paper 执行。

视觉系统集中在：

```text
app/web/static/styles.css
```

保留 `.panel`、`.grid`、`.table-grid` 等旧类兼容详情页；新增 `.brief-hero`、`.report-workspace`、`.surface-panel`、`.evidence-ledger` 等研究工作台组件类。

## 验收

已验证：

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m ruff check app/web tests/test_web_dashboard.py
.venv/bin/python -c "from app.web.dashboard import templates; [templates.env.get_template(name) for name in ('base.html','dashboard.html','cycle_detail.html','job_detail.html')]"
```

结果：

```text
75 passed
All checks passed
templates parsed
```
