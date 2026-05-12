# Step 26: Daily Report Pipeline Refactor

## 为什么新增 API 没进入 05-07 日报

05-07 的报告不是数据源适配器不可用，而是链路没有串起来：

1. FMP / FRED / Guardian / Tavily 的 provider 已经实现，但 `.env` 里没有显式打开对应 `NEWS_ENABLE_*` 开关。
2. 首页原来的动作被拆得太细：`运行研究链路`、`抓取正文`、`生成日报` 互相独立。
3. `DailyReportJob` 原来只取 `news_documents` 里“最近可用正文”，没有优先绑定到本次 `cycle_id`。
4. 如果只点击 `生成日报`，系统可能会拿旧 cycle 的正文补上下文，新增来源自然不会出现在报告里。

## 重构后的日报语义

现在不再区分“普通日报”和“额外的完整入口”。用户侧只有一个主动作：

```text
生成日报
```

对应后台 action：

```text
daily_report
```

它默认执行完整链路：

```text
ResearchSignalJob
  -> 拉行情
  -> 调用多信源 NewsProvider
  -> 运行 LangGraph multi-agent research
  -> 保存 news_items / events / signals

NewsDocumentJob(cycle_id=本次 cycle)
  -> 只抓本次 cycle 的 news_items 正文
  -> 保存 news_documents

DailyReportJob(cycle_id=本次 cycle)
  -> 优先使用本次 cycle 的 events / signals / documents
  -> 不足时才回填最近可用正文
  -> 生成日报
```

`DailyReportJob` 现在是流水线内部的最后一步，负责把已经绑定到 cycle 的上下文写成报告；用户入口和定时任务都通过 `DailyReportPipelineJob` 执行日报流水线。

## 配置变化

已把这些 provider 默认设为启用；没有 key 的 provider 会自动跳过：

```env
NEWS_ENABLE_FINNHUB=true
NEWS_ENABLE_NEWSAPI=true
NEWS_ENABLE_SEC=true
NEWS_ENABLE_TAVILY=true
NEWS_ENABLE_GDELT=true
NEWS_ENABLE_FMP=true
NEWS_ENABLE_FRED=true
NEWS_ENABLE_GUARDIAN=true
```

本地 `.env` 也已经加入这些开关。之后只要 key 存在，composite provider 就会参与研究链路。

## 日报证据审计

`DailyReport.raw_json` 现在会保存：

```json
{
  "source_audit": [
    {
      "source": "guardian",
      "status": "ok",
      "fetched_items": 8,
      "selected_items": 3
    },
    {
      "source": "newsapi",
      "status": "missing_key",
      "error": "NEWSAPI_API_KEY is not set."
    }
  ],
  "source_audit_summary": {
    "ok_sources": ["guardian", "sec", "gdelt"],
    "failed_sources": [],
    "missing_key_sources": ["newsapi"],
    "uses_mock": false
  },
  "document_coverage": {
    "selected_document_count": 16,
    "cycle_document_count": 12,
    "selected_cycle_document_count": 12,
    "backfill_document_count": 4,
    "selected_full_text_count": 14,
    "selected_full_text_rate": 0.875,
    "source_counts": {"sec": 4, "guardian": 3},
    "cycle_source_counts": {"fmp": 4, "fred": 1},
    "symbol_counts": {"AAPL": 3, "MSFT": 2},
    "missing_symbols": [],
    "uses_backfill_documents": true
  }
}
```

首页会展示来源分布、标的覆盖、缺失标的、本批次正文数量、历史回填数量、缺 key / 失败信源和是否使用 mock。报告 prompt 也会要求每条核心结论标注证据编号，例如 `D12`（正文文档）和 `E3`（结构化事件），并把历史回填资料明确标为“历史回填”，避免用户误以为全部证据都是当日新鲜调研。

## 使用方式

日常看调研只需要点：

```text
生成日报
```

`运行研究链路` 和 `抓取正文` 仍保留为排查工具，但它们不是主流程。只有定位数据源、正文抓取或 agent 输出问题时才单独使用：

```text
运行研究链路
抓取正文
```

这样可以保证新增 API、正文抓取和日报生成绑定在同一个 `cycle_id` 上。
