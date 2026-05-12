# Step 21: Research Report Dashboard

这一阶段把首页从工程控制台进一步调整为 Research-first Dashboard。

目标：

- 首页优先展示研究日报，而不是执行控制。
- 日报内容按 Markdown 渲染，方便阅读和学习。
- 提供历史日报列表，可以快速切换不同报告。
- 显示日报引用的结构化事件和策略信号，帮助用户理解结论来源。
- 显示正文证据库，让用户能看到新闻 / SEC filing 的调研依据。

## 首页信息结构

新的首页第一屏顺序：

1. 系统概览指标。
2. 研究日报阅读区。
3. 历史报告列表。
4. 日报引用的事件、信号和正文证据。
5. 最新运行、券商连接、后台任务、Agent 流程。
6. 订单、持仓、账户快照。
7. 执行控制。

执行控制被下移，因为当前阶段重点是调研质量和日报学习，而不是自动下单。

## Markdown 渲染

实现位置：

```text
app/web/dashboard.py
```

新增 `render_markdown()`，支持日报常用格式：

- `#` / `##` / `###` 标题
- `-` / `*` 无序列表
- `1.` 有序列表
- Markdown 表格
- Markdown 链接
- 引用块
- 分隔线
- `**bold**`
- `*emphasis*`
- inline code

渲染前会先做 HTML escape，再插入允许的基础标签。

## 历史日报切换

首页支持：

```text
/?report_id=<daily_report_id>#research-report
```

默认展示最新日报。右侧历史列表展示最近 14 条报告，点击后切换当前阅读内容。

API 同步支持：

```text
/api/dashboard?report_id=<daily_report_id>
```

## 日报上下文

日报生成时保存的 `raw_json` 会作为首页学习材料来源，当前展示：

- `events`
- `signals`
- `orders`
- `positions`
- `documents`

首页现在会显示：

- 日报引用的事件数量。
- 日报引用的信号数量。
- 日报引用的正文数量。
- 最近几条结构化事件。
- 最近几条策略信号。
- 最近几条新闻 / SEC filing 证据片段。

## 验收

测试：

```bash
pytest -q
ruff check app tests
```

当前结果：

```text
63 passed
All checks passed
```
