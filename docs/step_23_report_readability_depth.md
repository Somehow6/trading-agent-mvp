# Step 23: 日报阅读体验与研究深度优化

这一阶段修复两个体验问题：

1. 首页历史报告排版松散，长标题容易挤成一串链接。
2. 日报 Markdown 表格没有被渲染成真正表格，阅读体验差。
3. 日报内容偏概览，地缘政治、公司事件和行业信号缺少事实链和影响路径。

## 首页历史报告

实现位置：

```text
app/web/templates/dashboard.html
app/web/static/styles.css
```

调整：

- 历史报告从普通 `div + a` 改成 `ol > li > a`。
- 即使 CSS 缓存或局部样式失效，也会天然纵向排列。
- 新增 `report-link / report-date / report-title / report-subtitle` 样式。
- 标题单行截断，避免把侧栏撑开。
- 静态资源加版本 query，减少浏览器缓存旧 CSS 的概率。

## Markdown 表格渲染

实现位置：

```text
app/web/dashboard.py
```

`render_markdown()` 现在支持：

- Markdown table
- Markdown link
- blockquote
- horizontal rule
- 原有标题、列表、粗体、斜体、inline code

示例：

```markdown
| 标的 | 方向 | 来源 |
|------|------|------|
| AAPL | 中性 | [10-Q](https://www.sec.gov/example) |
```

会渲染为带横向滚动容器的 HTML table。

## 日报内容深度

实现位置：

```text
app/reports/daily_report.py
app/jobs/daily_report_job.py
```

日报 prompt 已从“概览型日报”改为“研究型日报”，要求包含：

1. 今日核心结论。
2. 市场状态与组合含义。
3. 重大主题深挖。
4. 结构化事件清单。
5. 策略信号、订单与持仓。
6. 调研依据。
7. 明日观察清单。

每个重大主题必须尽量说明：

- 事实链。
- 影响路径。
- 关联标的。
- 证据与不确定性。
- 次日观察点。

如果证据不足，要求明确说明，而不是强行下结论。

## 文档优先级筛选

日报不再只拿“最近抓取”的正文。现在会从最近可用正文中筛选更适合日报的材料：

- SEC filing 优先。
- 与结构化事件来源 URL 匹配的文档优先。
- 地缘政治、油价、中东、AI、财报、估值、AAPL/MSFT/NVDA/QQQ/SPY 相关文档优先。
- 明显低相关的网页降低优先级。

这让报告能同时看到公司 SEC 文件和宏观新闻，例如中东/油价新闻不会被最近抓取的普通科技新闻挤掉。

## 本次验证

补充抓取正文：

```bash
python -m app.scripts.news_document_smoke_test --limit 30
```

结果：

```text
candidates: 30
fetched: 27
failed: 3
```

重新生成日报：

```bash
python -m app.scripts.daily_report_smoke_test
```

结果：

```text
report_id: 7
content length: 8905
```

浏览器检查：

```text
historyLinks: 7
markdownTables: 2
evidenceCards: 8
console errors: 0
```

测试：

```bash
pytest -q
ruff check app tests
```
