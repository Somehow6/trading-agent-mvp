# Step 22: 新闻正文与 SEC 证据层

这一阶段解决一个关键问题：日报不能只看标题、摘要和 Agent 结论，还要能看到可追溯的调研材料。

## API 能力边界

当前接入的信源分两类：

1. 新闻 API：Finnhub / NewsAPI 主要提供新闻元数据、标题、摘要、URL 和少量正文片段。
2. SEC：不需要 API key，但需要合规 `User-Agent`；submissions API 提供 filing 元数据，完整 filing 正文可以通过 SEC Archives URL 获取。

因此系统采用的策略是：

```text
news_items
  -> 读取 URL
  -> 抓取 HTML / XML
  -> 清洗正文
  -> 抽取 summary + evidence snippets
  -> 写入 news_documents
  -> 进入 DailyReportJob 上下文
  -> 首页展示“正文证据库”
```

注意：网页默认展示摘要和证据片段，不直接铺开完整长文。这样更适合学习、复盘和引用，也避免 UI 被长文章淹没。

## 新增数据表

新增表：

```text
news_documents
```

核心字段：

- `news_item_id`：关联原始新闻。
- `cycle_id` / `symbol` / `source`：用于按批次和标的追踪。
- `document_type`：`news_article` 或 `sec_filing`。
- `status`：`fetched` / `partial` / `failed` / `skipped`。
- `full_text`：清洗后的正文，默认最多保留 `NEWS_FULL_TEXT_MAX_CHARS`。
- `summary`：可读摘要。
- `evidence_json`：可引用证据片段。
- `content_hash`：用于追踪正文变化。

迁移文件：

```text
alembic/versions/0005_news_documents.py
```

## 正文抓取器

实现位置：

```text
app/data/document_fetcher.py
```

能力：

- 支持普通新闻 HTML。
- 支持 SEC HTML / XML filing。
- 清理 `script/style/nav/header/footer/svg` 等非正文区域。
- 对 SEC iXBRL 隐藏 taxonomy 区域做过滤。
- 对长 SEC filing 跳过目录区，优先抓取正文里的：
  - `risk factors`
  - `management's discussion`
  - `results of operations`
  - `liquidity`
  - `legal proceedings`
  - `revenue`
  - `net income`
- 生成证据片段，供日报和首页展示。

## 后台任务

实现位置：

```text
app/jobs/news_document_job.py
app/scripts/news_document_smoke_test.py
```

运行：

```bash
python -m app.scripts.news_document_smoke_test --limit 8
```

强制刷新已抓过的新闻：

```bash
python -m app.scripts.news_document_smoke_test --limit 8 --force
```

Dashboard 顶部新增：

```text
抓取正文
```

点击后会创建后台任务，并把最近的新闻 / SEC filing 转成正文证据。

## 日报接入

实现位置：

```text
app/jobs/daily_report_job.py
app/reports/daily_report.py
```

日报上下文现在新增：

```json
{
  "documents": [
    {
      "symbol": "AAPL",
      "source": "sec",
      "document_type": "sec_filing",
      "title": "10-Q",
      "url": "...",
      "status": "fetched",
      "word_count": 12630,
      "summary": "...",
      "evidence_json": [...]
    }
  ]
}
```

日报 prompt 会要求模型在合适时输出“调研依据”部分，引用 SEC 文件和新闻正文证据，而不是只复述事件结论。

## 首页展示

实现位置：

```text
app/web/templates/dashboard.html
app/web/static/styles.css
app/web/dashboard.py
```

首页新增：

- 报告依据里的 `正文` 数量。
- “正文证据库”面板。
- 每条证据展示：
  - 标的
  - 来源
  - 文档类型
  - 字数
  - 摘要
  - 证据片段
  - 原文链接

## 配置

```env
NEWS_DOCUMENT_FETCH_LIMIT=20
NEWS_FULL_TEXT_MAX_CHARS=80000
NEWS_HTTP_TIMEOUT_SECONDS=20
SEC_USER_AGENT=TradingAgentMVP your_email@example.com
```

## 本次验证

真实抓取：

```bash
python -m app.scripts.news_document_smoke_test --limit 8 --force
```

结果：

```text
candidates: 8
fetched: 8
```

覆盖内容：

- NVDA SEC Form 4 / 8-K
- MSFT SEC 8-K / 10-Q
- AAPL SEC 8-K / 10-Q
- NewsAPI 新闻正文 URL

重新生成日报：

```bash
python -m app.scripts.daily_report_smoke_test
```

结果：

```text
report_id: 6
日报包含“调研依据”章节
```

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

## 当前限制

1. 不是所有新闻网站都允许直接抓取正文；遇到 paywall、反爬或跳转页会标记为 `failed/skipped`。
2. NewsAPI / Finnhub 自身并不等同于全文数据库，很多时候只能提供标题、摘要和原文 URL。
3. SEC filing 的表格和 iXBRL 结构很复杂，当前是轻量清洗，不是完整财报解析器。
4. 目前 UI 展示摘要和证据片段；完整正文保存在数据库，后续可做独立文档详情页。
5. 下一步可以给每条正文做 ticker relevance score 和 source reliability score，进一步减少无关新闻。
