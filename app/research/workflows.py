from __future__ import annotations

from typing import Any

REPORT_WORKFLOWS: dict[str, dict[str, Any]] = {
    "morning_brief": {
        "name": "盘前快报",
        "description": "整理隔夜新闻、宏观风险、技术面和今日催化。",
        "required_data": ["market_snapshot", "news_items", "catalyst_events"],
        "output_sections": ["核心结论", "今日观察", "风险提示"],
    },
    "earnings_preview": {
        "name": "财报预览",
        "description": "在财报或指引前聚焦预期、估值敏感度和风险情境。",
        "required_data": ["fundamental_snapshots", "catalyst_events", "research_dossiers"],
        "output_sections": ["预期分歧", "关键指标", "反方情境"],
    },
    "earnings_reaction": {
        "name": "财报反应",
        "description": "财报后比较事实、指引、价格反应和仓位含义。",
        "required_data": ["news_documents", "market_snapshot", "signals"],
        "output_sections": ["事实变化", "市场反应", "组合含义"],
    },
    "thesis_update": {
        "name": "投资主题复盘",
        "description": "对已有 thesis 做证据更新、反证检查和下一次 review。",
        "required_data": ["thesis_history", "documents", "market_snapshot"],
        "output_sections": ["原 thesis", "新增证据", "更新结论"],
    },
    "sector_overview": {
        "name": "行业概览",
        "description": "按主题聚合 watchlist 新闻、基本面和市场结构。",
        "required_data": ["news_items", "fundamental_snapshots", "technical_analysis"],
        "output_sections": ["行业主线", "标的分化", "风险排序"],
    },
    "single_stock_deep_dive": {
        "name": "单票深挖",
        "description": "围绕一个标的做事件、基本面、技术面和催化验证。",
        "required_data": ["documents", "fundamental_snapshots", "catalyst_events"],
        "output_sections": ["事实链", "影响路径", "跟踪清单"],
    },
}


def list_report_workflows(enabled: bool = True) -> list[dict[str, Any]]:
    if not enabled:
        return []
    return [
        {"slug": slug, **payload}
        for slug, payload in sorted(REPORT_WORKFLOWS.items(), key=lambda item: item[0])
    ]
