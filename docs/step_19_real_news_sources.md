# Step 19: 真实新闻源与 SEC EDGAR 接入

这一步把 ResearchGraph 的新闻输入从 mock 数据替换成多信源真实数据。

## 当前信源

已接入：

- SEC EDGAR submissions：公司 filings，例如 `8-K`、`10-Q`、`10-K`、`Form 4`。
- Finnhub company news：按股票代码拉公司新闻。
- NewsAPI everything：按 ticker/公司关键词搜索新闻。
- Tavily Search：实时网页搜索，可返回更长正文片段。
- GDELT DOC：免费全球新闻搜索，补充宏观、地缘政治、能源和监管主题。
- Mock provider：保留为无 key 或离线测试 fallback。

统一入口：

```text
app/data/news_provider.py
```

Research job 通过：

```python
build_news_provider(settings)
```

自动选择信源，不再直接实例化 `MockNewsProvider`。

## 配置

```env
NEWS_PROVIDER_MODE=composite
FINNHUB_API_KEY=...
NEWSAPI_API_KEY=...
TAVILY_API_KEY=...
SEC_USER_AGENT=TradingAgentMVP your_email@example.com
NEWS_LOOKBACK_HOURS=36
NEWS_SEC_LOOKBACK_DAYS=7
NEWS_MAX_ITEMS_PER_SYMBOL=8
NEWS_ENABLE_FINNHUB=true
NEWS_ENABLE_NEWSAPI=true
NEWS_ENABLE_SEC=true
NEWS_ENABLE_TAVILY=true
NEWS_ENABLE_GDELT=true
NEWS_ENABLE_FMP=true
NEWS_ENABLE_FRED=true
NEWS_ENABLE_GUARDIAN=true
NEWS_RESEARCH_TOPICS=Federal Reserve,inflation,Treasury yields,oil prices,crude oil,Middle East,Iran,tariffs,semiconductor,artificial intelligence,S&P 500
NEWS_MARKET_IMPACT_TERMS=earnings,revenue,guidance,outlook,margin,EPS,sales,profit,forecast,SEC filing,10-Q,10-K,8-K,analyst rating,upgrade,downgrade,price target,regulation,lawsuit,antitrust,investigation,product launch,partnership,acquisition,merger,CEO,CFO,capex,capital expenditure,demand,supply chain,tariff,sanctions,interest rates,inflation,Treasury yields,oil prices,geopolitical,market volatility
NEWS_HTTP_TIMEOUT_SECONDS=20
```

说明：

- `SEC_USER_AGENT` 不需要申请 key，但必须声明应用和联系方式。
- `NEWS_LOOKBACK_HOURS` 用于 Finnhub / NewsAPI。当前默认 36 小时，用来覆盖前一晚、盘前和当日新闻，同时避免普通新闻过期。
- `NEWS_SEC_LOOKBACK_DAYS` 单独用于 SEC。当前默认 7 天，避免很旧的 Form 4 / 8-K 被当成当日新闻喂给 Agent。
- `NEWS_MAX_ITEMS_PER_SYMBOL` 是进入 Agent 前每个 symbol 的最大新闻条数。
- `NEWS_RESEARCH_TOPICS` 决定系统当前研究领域；切换到半导体、AI、软件或医药时优先改这个配置，不需要改代码。
- Tavily / GDELT、主题驱动过滤和质量评分的详细说明见 `docs/step_24_research_data_quality_sources.md`。
- FMP / FRED / Guardian 的扩展说明见 `docs/step_25_fmp_fred_guardian_sources.md`。

## 合并策略

`CompositeNewsProvider` 会：

1. 依次调用 SEC、Finnhub、NewsAPI、Tavily、GDELT。
2. 某个 provider 失败时只记录 warning，不让整个 research job 失败。
3. 按 URL 去重；没有 URL 时用 `symbol + title + published_at` 去重。
4. 屏蔽无效新闻链接，例如 `consent.yahoo.com`。
5. 按来源均衡保留，避免 Finnhub 高频新闻挤掉 SEC filings。
6. 对每条新闻写入 `raw_json._quality`，包含新鲜度、来源可靠性、相关性和正文深度评分。
7. 最终按质量评分和 `published_at` 输出。

输出格式仍然兼容原来的 `news_items` 表：

```json
{
  "symbol": "AAPL",
  "title": "...",
  "source": "sec|finnhub:Yahoo|newsapi:Reuters|tavily:reuters.com|gdelt:example.com",
  "url": "...",
  "published_at": "...",
  "text": "...",
  "raw_json": {}
}
```

## SEC Filing 映射

当前关注表单：

```text
8-K
10-K
10-Q
6-K
20-F
4
SC 13D
SC 13G
13F-HR
```

事件含义：

- `8-K`：重大事件或财报披露。
- `10-Q`：季度报告。
- `10-K` / `20-F`：年度报告。
- `4`：内幕交易。
- `SC 13D` / `SC 13G`：持股披露。
- `13F-HR`：机构持仓披露。

## 验证命令

只验证信源，不调用 LLM：

```bash
python -m app.scripts.news_provider_smoke_test \
  --symbols AAPL,MSFT,NVDA \
  --limit 80
```

当前验证结果：

```text
provider = CompositeNewsProvider
count = 24
source_counts = {"finnhub": 12, "newsapi": 6, "sec": 6}
blocked_present = False
```

跑完整 research/signal：

```bash
python -m app.scripts.research_signal_job_smoke_test \
  --symbols AAPL,MSFT,NVDA
```

已验证：

- 保存 `news_items`: 24
- 生成 `llm_events`: 14
- Agent trace 全部 `ok`
- `sources` 中包含真实 SEC / Finnhub / NewsAPI URL

## 当前限制

1. Finnhub 有时会把 broader tech news 挂到某个相关 ticker 下；当前已有轻量关键词相关性过滤，后续需要更精细的 relevance scoring / rerank。
2. NewsAPI 有些来源会返回跳转或授权页，当前已过滤 `consent.yahoo.com`，之后可以扩展 blocklist。
3. 新闻正文和 SEC filing 证据抽取已经在 Step 22 接入，但仍要注意版权、paywall 和速率限制。
4. SEC filings 当前是轻量正文清洗和证据片段抽取，不是完整 XBRL 财报解析器。
5. 多信源结果直接喂给 LLM，后续可以先做 embedding/rerank，减少噪音和 token 成本。

## 下一步建议

下一步应该做“新闻质量层”：

1. 对每条新闻做 ticker relevance score。
2. 给 SEC filings 单独加更细的 rule-based event extractor。
3. 增加 source reliability 权重。
4. UI 增加信源筛选和来源统计。
5. 把无关新闻从 Agent 输入中过滤掉。
