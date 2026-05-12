from __future__ import annotations

from app.config.settings import Settings
from app.data.document_fetcher import NewsDocumentFetcher, html_to_text


class FakeResponse:
    def __init__(self, text: str, content_type: str = "text/html"):
        self.text = text
        self.headers = {"content-type": content_type}

    def raise_for_status(self) -> None:
        return None


class FakeHttpClient:
    def __init__(self, text: str):
        self.text = text
        self.calls = []

    def get(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(self.text)


class FakeNewsItem:
    id = 1
    source = "sec"
    title = "AAPL SEC 10-Q"
    url = "https://www.sec.gov/Archives/edgar/data/1/aapl-10q.htm"
    raw_json = {}


class FakeTavilyNewsItem:
    id = 2
    source = "tavily:reuters.com"
    title = "NVIDIA AI chip demand update"
    url = "https://www.reuters.com/technology/nvidia-ai-chip-demand"
    raw_json = {
        "raw_json": {
            "raw_content": (
                "NVIDIA AI chip demand remains strong as cloud customers keep spending. "
                "The article also discusses data center demand and semiconductor supply. "
            )
            * 20
        }
    }


def test_html_to_text_removes_scripts_and_normalizes() -> None:
    text = html_to_text("<html><script>bad()</script><p>Hello</p><p>World</p></html>")

    assert "bad" not in text
    assert "Hello World" in text


def test_news_document_fetcher_extracts_sec_evidence() -> None:
    html = """
    <html><head><title>Quarterly Report</title></head>
    <body><h1>Item 2. Management's Discussion</h1>
    <p>Results of operations improved as revenue increased materially during the quarter.</p>
    <p>Liquidity remains sufficient, but risk factors include supply chain disruption.</p>
    </body></html>
    """
    fetcher = NewsDocumentFetcher(
        settings=Settings(_env_file=None, NEWS_FULL_TEXT_MAX_CHARS=10_000),
        http_client=FakeHttpClient(html),
    )

    result = fetcher.fetch(FakeNewsItem())

    assert result.status in {"fetched", "partial"}
    assert result.document_type == "sec_filing"
    assert result.title == "Quarterly Report"
    assert result.word_count > 10
    assert result.evidence_json
    assert any("revenue" in item["snippet"].lower() for item in result.evidence_json)


def test_news_document_fetcher_reuses_tavily_raw_content() -> None:
    fetcher = NewsDocumentFetcher(
        settings=Settings(_env_file=None, NEWS_FULL_TEXT_MAX_CHARS=10_000),
        http_client=FakeHttpClient("<html><body>should not fetch</body></html>"),
    )

    result = fetcher.fetch(FakeTavilyNewsItem())

    assert result.status == "fetched"
    assert result.extraction_method == "provider_raw_content"
    assert result.word_count > 80
    assert "cloud customers" in result.full_text
    assert fetcher.http_client.calls == []
