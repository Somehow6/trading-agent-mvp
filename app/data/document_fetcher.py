from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from typing import Any

import httpx

from app.config.settings import Settings, get_settings
from app.data.news_provider import is_blocked_news_url

SEC_KEYWORDS = (
    "risk factors",
    "management's discussion",
    "management’s discussion",
    "results of operations",
    "liquidity",
    "legal proceedings",
    "item 2.02",
    "item 5.02",
    "revenue",
    "net income",
    "guidance",
    "outlook",
    "insider",
)


class _TextExtractor(HTMLParser):
    block_tags = {
        "article",
        "body",
        "br",
        "div",
        "h1",
        "h2",
        "h3",
        "h4",
        "li",
        "p",
        "section",
        "table",
        "td",
        "th",
        "tr",
    }
    skip_tags = {
        "aside",
        "footer",
        "form",
        "header",
        "nav",
        "noscript",
        "script",
        "style",
        "svg",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        tag_name = tag.split(":", 1)[-1].lower()
        if tag_name in self.skip_tags or tag_name in {"hidden", "references", "resources"}:
            self._skip_depth += 1
        if tag_name in self.block_tags:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag_name = tag.split(":", 1)[-1].lower()
        if (
            tag_name in self.skip_tags or tag_name in {"hidden", "references", "resources"}
        ) and self._skip_depth:
            self._skip_depth -= 1
        if tag_name in self.block_tags:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self.parts.append(text)

    def text(self) -> str:
        return normalize_text(" ".join(self.parts))


def normalize_text(value: str | None) -> str:
    text = unescape(value or "")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(\.|\?|!)([A-Z])", r"\1 \2", text)
    return text


def extract_title(html: str, fallback: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return fallback
    return normalize_text(re.sub(r"<[^>]+>", " ", match.group(1))) or fallback


def html_to_text(html: str) -> str:
    cleaned = re.sub(
        r"<(script|style|noscript|svg)\b[^>]*>.*?</\1>",
        " ",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    parser = _TextExtractor()
    parser.feed(cleaned)
    return parser.text()


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)?", text))


def content_hash(text: str) -> str | None:
    if not text:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def summarize_text(text: str, max_chars: int = 1400) -> str:
    if len(text) <= max_chars:
        return text
    boundary = text.rfind(". ", 0, max_chars)
    if boundary < max_chars * 0.55:
        boundary = max_chars
    return text[:boundary].strip() + "..."


def summarize_document(
    text: str,
    *,
    document_type: str,
    evidence: list[dict[str, str]],
    max_chars: int = 1400,
) -> str:
    if document_type == "sec_filing" and evidence:
        parts = []
        seen: set[str] = set()
        for item in evidence[:4]:
            snippet = normalize_text(item.get("snippet", ""))
            if not snippet:
                continue
            key = snippet[:100]
            if key in seen:
                continue
            seen.add(key)
            label = item.get("label") or "evidence"
            parts.append(f"{label}: {snippet}")
        if parts:
            return summarize_text(" ".join(parts), max_chars=max_chars)
    return summarize_text(text, max_chars=max_chars)


def provider_raw_content(news_item) -> str | None:
    raw_json = getattr(news_item, "raw_json", {}) or {}
    if not isinstance(raw_json, dict):
        return None

    candidates = [
        raw_json.get("raw_content"),
        raw_json.get("content"),
        raw_json.get("text"),
    ]
    nested = raw_json.get("raw_json")
    if isinstance(nested, dict):
        candidates.extend(
            [
                nested.get("raw_content"),
                nested.get("content"),
                nested.get("text"),
            ]
        )
    for value in candidates:
        text = normalize_text(value)
        if len(text) >= 120:
            return text
    return None


def snippet_around(
    text: str,
    needle: str,
    window: int = 420,
    *,
    min_index: int = 0,
) -> str | None:
    index = text.lower().find(needle.lower(), min_index)
    if index < 0:
        return None
    start = max(0, index - window // 2)
    end = min(len(text), index + window // 2)
    snippet = text[start:end].strip()
    return ("..." if start else "") + snippet + ("..." if end < len(text) else "")


def build_evidence(text: str, *, document_type: str, url: str | None) -> list[dict[str, str]]:
    evidence: list[dict[str, str]] = []
    if not text:
        return evidence

    if document_type == "sec_filing":
        min_index = 5000 if len(text) > 20_000 else 0
        for keyword in SEC_KEYWORDS:
            snippet = snippet_around(text, keyword, min_index=min_index)
            if snippet is None and min_index:
                snippet = snippet_around(text, keyword)
            if snippet:
                evidence.append(
                    {
                        "label": keyword,
                        "snippet": snippet,
                        "url": url or "",
                    }
                )
            if len(evidence) >= 6:
                break

    if not evidence:
        sentences = re.split(r"(?<=[.!?])\s+", text)
        for sentence in sentences:
            normalized = normalize_text(sentence)
            if len(normalized) >= 80:
                evidence.append(
                    {
                        "label": "lead",
                        "snippet": normalized[:520],
                        "url": url or "",
                    }
                )
            if len(evidence) >= 4:
                break
    return evidence


@dataclass
class DocumentFetchResult:
    document_type: str
    title: str
    status: str
    extraction_method: str
    content_hash: str | None = None
    text_chars: int = 0
    word_count: int = 0
    full_text: str | None = None
    summary: str | None = None
    evidence_json: list[dict[str, str]] | None = None
    raw_json: dict[str, Any] | None = None
    error: str | None = None

    def to_record(self) -> dict[str, Any]:
        return {
            "document_type": self.document_type,
            "title": self.title,
            "status": self.status,
            "extraction_method": self.extraction_method,
            "content_hash": self.content_hash,
            "text_chars": self.text_chars,
            "word_count": self.word_count,
            "full_text": self.full_text,
            "summary": self.summary,
            "evidence_json": self.evidence_json or [],
            "raw_json": self.raw_json or {},
            "error": self.error,
        }


class NewsDocumentFetcher:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
    ):
        self.settings = settings or get_settings()
        self.http_client = http_client or httpx.Client(
            timeout=self.settings.news_http_timeout_seconds,
            follow_redirects=True,
        )

    def fetch(self, news_item) -> DocumentFetchResult:
        url = getattr(news_item, "url", None)
        title = getattr(news_item, "title", "")
        source = str(getattr(news_item, "source", "") or "")
        document_type = "sec_filing" if source.lower() == "sec" else "news_article"
        provided_text = provider_raw_content(news_item)

        if source.lower().startswith(("tavily:", "guardian:")) and provided_text:
            cleaned = provided_text[: max(1000, self.settings.news_full_text_max_chars)]
            evidence = build_evidence(cleaned, document_type=document_type, url=url)
            return DocumentFetchResult(
                document_type=document_type,
                title=title,
                status="fetched",
                extraction_method="provider_raw_content",
                content_hash=content_hash(cleaned),
                text_chars=len(cleaned),
                word_count=word_count(cleaned),
                full_text=cleaned,
                summary=summarize_document(
                    cleaned,
                    document_type=document_type,
                    evidence=evidence,
                ),
                evidence_json=evidence,
                raw_json={
                    "url": url,
                    "source_title": title,
                    "source": source,
                    "truncated_to": self.settings.news_full_text_max_chars,
                },
            )

        if not url:
            return self._skipped(document_type, title, "missing_url")
        if is_blocked_news_url(url) or not url.startswith(("http://", "https://")):
            return self._skipped(document_type, title, "blocked_or_unsupported_url")

        try:
            response = self.http_client.get(url, headers=self._headers(document_type))
            response.raise_for_status()
        except Exception as exc:
            return DocumentFetchResult(
                document_type=document_type,
                title=title,
                status="failed",
                extraction_method="http_fetch",
                raw_json={"url": url},
                error=str(exc)[:800],
            )

        content_type = response.headers.get("content-type", "")
        if "html" not in content_type and "xml" not in content_type and not response.text:
            return self._skipped(document_type, title, f"unsupported_content_type:{content_type}")

        raw_text = html_to_text(response.text)
        cleaned = raw_text[: max(1000, self.settings.news_full_text_max_chars)]
        wc = word_count(cleaned)
        status = "fetched" if wc >= 80 else "partial"
        if wc < 20:
            status = "failed"

        extracted_title = extract_title(response.text, title)
        evidence = build_evidence(cleaned, document_type=document_type, url=url)
        summary = summarize_document(cleaned, document_type=document_type, evidence=evidence)
        return DocumentFetchResult(
            document_type=document_type,
            title=extracted_title,
            status=status,
            extraction_method="html_text_extractor",
            content_hash=content_hash(cleaned),
            text_chars=len(cleaned),
            word_count=wc,
            full_text=cleaned if status in {"fetched", "partial"} else None,
            summary=summary if cleaned else None,
            evidence_json=evidence,
            raw_json={
                "url": url,
                "content_type": content_type,
                "source_title": title,
                "truncated_to": self.settings.news_full_text_max_chars,
            },
            error=None if status in {"fetched", "partial"} else "too_little_text_extracted",
        )

    def _headers(self, document_type: str) -> dict[str, str]:
        return {
            "User-Agent": self.settings.sec_user_agent
            if document_type == "sec_filing"
            else f"{self.settings.sec_user_agent} research-document-fetcher",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

    @staticmethod
    def _skipped(document_type: str, title: str, reason: str) -> DocumentFetchResult:
        return DocumentFetchResult(
            document_type=document_type,
            title=title,
            status="skipped",
            extraction_method="preflight",
            raw_json={},
            error=reason,
        )
