# Step 24: Research Data Quality Sources

本步骤把研究系统从“标题聚合”推进到“多信源研究层”。

目标不是增加越多 API 越好，而是先让 Agent 输入满足三件事：

1. 足够新：普通新闻默认只看最近 `NEWS_LOOKBACK_HOURS` 小时。
2. 足够相关：进入 Agent 前先做 ticker / 研究主题过滤。
3. 足够有证据：优先选择 SEC、Tavily 原文、GDELT 全球新闻和高质量新闻域名。

## 已接入信源

### Tavily Search

用途：

- 实时网页搜索。
- 获取比 NewsAPI 更完整的摘要和 `raw_content`。
- 补充公司新闻、宏观事件、分析师观点和行业主题。

配置：

```env
TAVILY_API_KEY=
TAVILY_BASE_URL=https://api.tavily.com
NEWS_ENABLE_TAVILY=false
NEWS_TAVILY_TOPIC=finance
NEWS_TAVILY_SEARCH_DEPTH=basic
NEWS_TAVILY_INCLUDE_RAW_CONTENT=true
NEWS_TAVILY_MAX_RESULTS_PER_QUERY=3
NEWS_RESEARCH_TOPICS=Federal Reserve,inflation,Treasury yields,oil prices,crude oil,Middle East,Iran,tariffs,semiconductor,artificial intelligence,S&P 500
NEWS_MARKET_IMPACT_TERMS=earnings,revenue,guidance,outlook,margin,EPS,sales,profit,forecast,SEC filing,10-Q,10-K,8-K,analyst rating,upgrade,downgrade,price target,regulation,lawsuit,antitrust,investigation,product launch,partnership,acquisition,merger,CEO,CFO,capex,capital expenditure,demand,supply chain,tariff,sanctions,interest rates,inflation,Treasury yields,oil prices,geopolitical,market volatility
```

免费额度下建议：

- `NEWS_TAVILY_SEARCH_DEPTH=basic`
- `NEWS_TAVILY_MAX_RESULTS_PER_QUERY=3`
- 每日或低频运行，不要分钟级循环

为了避免把聊天里的 key 写死到文件里，当前 `.env` 只放了空位。重置 Tavily key 后，把新 key 填到 `TAVILY_API_KEY`，再把 `NEWS_ENABLE_TAVILY=true`。

### GDELT DOC

用途：

- 免费公共接口，无需 API key。
- 覆盖全球新闻，适合地缘政治、能源、宏观、供应链、监管等主题。
- 当前作为 `GLOBAL` 新闻进入 Agent，不直接归因到单一股票。

配置：

```env
NEWS_ENABLE_GDELT=true
NEWS_GDELT_MAX_RECORDS=20
NEWS_GDELT_TIMESPAN_HOURS=36
NEWS_GDELT_QUERY=
```

默认情况下，GDELT query 会由 `NEWS_RESEARCH_TOPICS` 自动生成。如果你需要完全手写 GDELT 查询，再填写 `NEWS_GDELT_QUERY` 覆盖自动查询。

GDELT 返回的是文章列表元数据，不保证正文完整。后续仍会经过 `NewsDocumentJob` 抓正文。

## 通用过滤设计

新闻过滤现在拆成两组配置：

- `NEWS_RESEARCH_TOPICS`：系统当前要研究的领域。比如宏观美股、半导体、AI infra、软件安全、生物医药都应该在这里配置。
- `NEWS_MARKET_IMPACT_TERMS`：通用“市场影响”词表，例如 earnings、guidance、SEC filing、analyst rating、regulation、lawsuit、capex、supply chain。它不绑定具体行业。

如果要把系统切到半导体领域，可以这样改：

```env
WATCHLIST=NVDA,AMD,TSM,ASML,AVGO,AMAT,LRCX
NEWS_RESEARCH_TOPICS=semiconductor,AI accelerator,data center,GPU,HBM,advanced packaging,foundry,wafer equipment,export controls
```

如果要切到 AI 应用公司调研，可以这样改：

```env
WATCHLIST=MSFT,GOOGL,META,AMZN,NVDA,PLTR,CRM
NEWS_RESEARCH_TOPICS=artificial intelligence,AI agents,inference,cloud capex,data center,enterprise software,LLM,AI regulation
```

也就是说，代码层只负责“新鲜度、来源、去重、证据深度、市场影响”这些通用规则；研究领域由配置决定。

## 信息源质量评分

新增函数：

```python
score_news_quality(item)
```

评分会写入每条新闻的：

```json
raw_json._quality
```

评分维度：

- `freshness_score`：越新越高；无时间戳会降权。
- `source_score`：SEC / Tavily / GDELT / Finnhub / NewsAPI 按可靠性分层。
- `relevance_score`：根据 ticker、`NEWS_RESEARCH_TOPICS` 和通用 market-impact 词表匹配。
- `depth_score`：有正文或长摘要的新闻更高。
- `score`：0-100 总分。

`dedupe_and_limit_news_items()` 现在会按质量和时间排序，再做 URL 去重、相关性过滤和每个标的的数量限制。

## Tavily 原文复用

如果 Tavily 搜索结果带有 `raw_content`，`NewsDocumentFetcher` 会直接把它保存成 `news_documents`，不再重复访问原网站。

这样有两个好处：

- 避免很多新闻站反爬、跳转、cookie wall 导致正文抓取失败。
- 免费额度更可控，因为 Search 阶段拿到的正文可以复用。

## 当前推荐运行方式

只看信源输出：

```bash
python -m app.scripts.news_provider_smoke_test --symbols SPY,QQQ,AAPL,MSFT,NVDA --limit 80
```

抓取正文：

```bash
python -m app.scripts.news_document_smoke_test --limit 20
```

生成研究信号：

```bash
python -m app.scripts.research_signal_job_smoke_test
```

生成日报：

```bash
python -m app.scripts.daily_report_smoke_test
```

## 已接入后的扩展 API

后续已经接入：

1. FMP：财报、基本面、earnings calendar。
2. FRED：宏观时间序列。
3. Guardian Open Platform：高质量新闻全文。

配置和说明见 `docs/step_25_fmp_fred_guardian_sources.md`。
