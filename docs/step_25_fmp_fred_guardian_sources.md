# Step 25: FMP / FRED / Guardian Data Sources

本步骤接入三个免费 key 数据源，让研究日报获得更完整的公司、宏观和高质量新闻正文。

## 已接入数据源

### FMP / Financial Modeling Prep

用途：

- 公司相关新闻：`/news/stock-latest`
- 公司 profile 快照：`/profile`
- 给 Agent 提供公司所属行业、sector、market cap、beta、价格、公司描述等基本面上下文。

配置：

```env
FMP_API_KEY=
FMP_BASE_URL=https://financialmodelingprep.com/stable
NEWS_ENABLE_FMP=true
NEWS_FMP_STOCK_NEWS_LIMIT=40
NEWS_FMP_ENABLE_PROFILES=true
```

输出形式：

- `source=fmp:<publisher>`：FMP stock news。
- `source=fmp:profile`：公司基本面快照。

### FRED

用途：

- 宏观时间序列快照。
- 当前默认拉取：
  - `DGS10`：10 年期美债收益率
  - `DGS2`：2 年期美债收益率
  - `FEDFUNDS`：有效联邦基金利率
  - `CPIAUCSL`：CPI
  - `UNRATE`：失业率
  - `PCEPI`：PCE 价格指数

配置：

```env
FRED_API_KEY=
FRED_BASE_URL=https://api.stlouisfed.org/fred
NEWS_ENABLE_FRED=true
NEWS_FRED_SERIES=DGS10,DGS2,FEDFUNDS,CPIAUCSL,UNRATE,PCEPI
```

输出形式：

- `source=fred`
- 作为 `GLOBAL` 宏观快照进入 Agent，不直接归因到单个股票。
- `raw_json.series` 会保存每个 series 的最新值、上一期值和变化。

### Guardian Open Platform

用途：

- 高质量全文新闻。
- 使用 `show-fields=headline,trailText,bodyText,byline,thumbnail,wordcount` 拉正文。
- 适合宏观、地缘政治、监管、科技行业背景研究。

配置：

```env
GUARDIAN_API_KEY=
GUARDIAN_BASE_URL=https://content.guardianapis.com
NEWS_ENABLE_GUARDIAN=true
NEWS_GUARDIAN_PAGE_SIZE=8
```

输出形式：

- `source=guardian:<section>`
- `raw_json.raw_content` 保存 Guardian 的 `bodyText`。
- `NewsDocumentFetcher` 会直接复用 Guardian 正文，不重复抓取网页。

## 与主题过滤的关系

这三个数据源都复用 `NEWS_RESEARCH_TOPICS` 和 `NEWS_MARKET_IMPACT_TERMS`：

```env
NEWS_RESEARCH_TOPICS=Federal Reserve,inflation,Treasury yields,oil prices,crude oil,Middle East,Iran,tariffs,semiconductor,artificial intelligence,S&P 500
NEWS_MARKET_IMPACT_TERMS=earnings,revenue,guidance,outlook,margin,EPS,sales,profit,forecast,SEC filing,10-Q,10-K,8-K,analyst rating,upgrade,downgrade,price target,regulation,lawsuit,antitrust,investigation,product launch,partnership,acquisition,merger,CEO,CFO,capex,capital expenditure,demand,supply chain,tariff,sanctions,interest rates,inflation,Treasury yields,oil prices,geopolitical,market volatility
```

如果系统切换到半导体研究，只需要调整：

```env
WATCHLIST=NVDA,AMD,TSM,ASML,AVGO,AMAT,LRCX
NEWS_RESEARCH_TOPICS=semiconductor,AI accelerator,data center,GPU,HBM,advanced packaging,foundry,wafer equipment,export controls
```

FMP / Guardian / Tavily / GDELT 的查询和过滤都会自动跟随新主题。

## 验证命令

只验证信源：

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

## 注意事项

- FMP 免费额度有限，当前只拉一次 `stock-latest`，profile 按 watchlist 每个 symbol 一次。
- FRED 是宏观 series，不是新闻；系统会把它封装成一条宏观快照。
- Guardian Developer key 每日额度有限，当前默认只取 8 条文章。
