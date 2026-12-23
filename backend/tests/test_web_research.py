"""Run public research against synthetic results only. Network calls are intercepted."""
import json
import uuid
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.modules.studio import router, web_research as web


QUERY = web.WebQuery(query="public judgment index", site="sci.gov.in", time_range="year", language="hi")
ENTRY = {"title": "Public <b>judgment</b> index", "url": "https://example.sci.gov.in/decisions",
         "content": "The registry publishes an index of decisions.", "publishedDate": "2026-03-14T14:00:00Z"}


def mock_search(monkeypatch, handle):
    original = httpx.AsyncClient
    monkeypatch.setattr(web.settings, "web_search_url", "http://websearch:8080/search")
    monkeypatch.setattr(web.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handle), **kw))


@pytest.mark.parametrize("extra", [
    {"query": "  "}, {"query": "a" * 401}, {"case_id": str(uuid.uuid4())}, {"history": []},
    {"document_id": "private"}, {"site": "unlisted.example"}, {"time_range": "unknown"},
    {"url": "https://example.org/search"},
])
def test_public_query_schema_excludes_private_inputs(extra):
    with pytest.raises(ValidationError):
        web.WebQuery.model_validate({"query": "Public search", **extra})


def test_result_urls_scope_and_deduplication():
    rows = [None, {}, {"url": ENTRY["url"]}] + [{**ENTRY, "url": url} for url in (
        "javascript:alert(1)", "//sample.net", "file:///etc", "http://sci.gov.in/1",
        "https://sci.gov.in@other.example.org/", "https://other.example.org@sci.gov.in/",
        "https://127.0.0.1/s", "https://[::1]/", "https://local/", "https://sci.gov.in:3000/",
        "https://test.local/", "https://sci.gov.in\\@local/", "https://[invalid/",
    )]
    assert web.select_sources(rows, web.WebQuery(query="test")) == []
    rows.extend([{**ENTRY, "url": "https://sci.gov.in.evil.example/"},
                 {**ENTRY, "url": "https://notsci.gov.in/"},
                 ENTRY, {**ENTRY, "url": ENTRY["url"] + "/?utm_source=feed#page=1"}])
    sources = web.select_sources(rows, QUERY)
    assert sources == [{"n": 1, "url": ENTRY["url"], "title": "Public judgment index",
                        "domain": "example.sci.gov.in", "published": "2026-03-14",
                        "government_domain": True, "snippet": ENTRY["content"]}]


def test_ranking_limits_and_dates():
    secondary = [{**ENTRY, "url": f"https://example.org/{i}", "publishedDate": "unknown"} for i in range(10)]
    sources = web.select_sources([*secondary, ENTRY], web.WebQuery(query="judgment index"))
    assert [s["n"] for s in sources] == list(range(1, 9))
    assert sources[0]["url"] == ENTRY["url"]
    assert sources[1]["published"] is None and not sources[1]["government_domain"]


def test_portal_footers_do_not_become_evidence():
    rows = [{**ENTRY, "content": "2 days ago · Content Owned by Example Court."},
            {**ENTRY, "url": "https://www.sci.gov.in/index",
             "content": "Find the registry list of judgments. Content owned by Example Court."}]
    result = web.select_sources(rows, QUERY)
    assert [r["snippet"] for r in result] == ["Find the registry list of judgments.", ""]
    assert not web.supported_findings({"2": "No supporting excerpt."}, result)


@pytest.mark.asyncio
async def test_web_stream_sends_only_public_terms_and_limits_model_sources(monkeypatch):
    calls = []

    async def provider(req):
        calls.append("search")
        assert req.method == "POST" and str(req.url) == "http://websearch:8080/search"
        assert "authorization" not in req.headers and "cookie" not in req.headers
        assert parse_qs(req.content.decode()) == {"q": ["public judgment index site:sci.gov.in"],
            "format": ["json"], "categories": ["general"], "language": ["en-IN"],
            "safesearch": ["1"], "time_range": ["year"]}
        return httpx.Response(200, json={"results": [ENTRY], "unresponsive_engines": [["example", "timeout"]]})

    async def model(messages, **kwargs):
        calls.append("summary")
        assert "Hindi" in messages[0][1]
        public = json.loads(messages[1][1])
        assert set(public) == {"question", "sources"}
        assert public["question"] == QUERY.query
        assert public["sources"][0]["snippet"] == ENTRY["content"]
        assert "url" not in public["sources"][0]
        return {"1": "The registry publishes a decision index.", "99": "No matching source."}

    async def committed():
        calls.append("release")

    mock_search(monkeypatch, provider)
    monkeypatch.setattr(web.llm, "complete_json", model)
    monkeypatch.setattr(web.settings, "rate_limits_enabled", False)
    db = SimpleNamespace(commit=committed, info={})
    user = SimpleNamespace(id=uuid.uuid4(), tenant_id=uuid.uuid4())
    response = await router.research_web(QUERY, user, db)
    assert "no-store" in response.headers["cache-control"]
    first = json.loads(await anext(response.body_iterator))
    assert first["type"] == "sources" and first["partial"] and first["searched_at"]
    assert calls == ["release", "search"]
    summary, done = [json.loads(line) async for line in response.body_iterator]
    assert calls[-1] == "summary"
    assert summary == {"type": "summary", "status": "ready", "findings": [
        {"point": "The registry publishes a decision index.", "source": 1, "quote": ENTRY["content"]}]}
    assert done == {"type": "done"}


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["timeout", "redirect", "invalid", "oversized", "engines_down", "rate_limit"])
async def test_provider_failures_are_safe(monkeypatch, mode):
    async def provider(req):
        if mode == "timeout":
            raise httpx.ReadTimeout("private details")
        if mode == "redirect":
            return httpx.Response(302, headers={"location": "https://example.org"})
        if mode == "invalid":
            return httpx.Response(200, json={"results": "private details"})
        if mode == "oversized":
            return httpx.Response(200, content=b"x" * 1_000_001)
        if mode == "engines_down":
            return httpx.Response(200, json={"results": [], "unresponsive_engines": ["provider"]})
        return httpx.Response(429, text="private details")

    mock_search(monkeypatch, provider)
    with pytest.raises(AppError) as failure:
        await web.search(QUERY)
    assert failure.value.status_code == 503 and "private details" not in failure.value.message


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["", "http://provider.example/", "https://admin:password@example.org"])
async def test_disabled_or_unsafe_provider(monkeypatch, url):
    monkeypatch.setattr(web.settings, "web_search_url", url)
    with pytest.raises(AppError) as failure:
        await web.search(QUERY)
    assert failure.value.status_code == 503


@pytest.mark.asyncio
async def test_empty_results_and_model_outage(monkeypatch):
    async def provider(req):
        return httpx.Response(200, json={"results": []})

    async def unavailable(*a, **kw):
        return None

    mock_search(monkeypatch, provider)
    assert (await web.search(QUERY))["sources"] == []
    monkeypatch.setattr(web.llm, "complete_json", unavailable)
    assert (await web.summarize(QUERY, []))["status"] == "insufficient"
    sources = web.select_sources([ENTRY], QUERY)
    assert (await web.summarize(QUERY, sources))["status"] == "unavailable"


def test_citations_cannot_supply_links_numbers_or_invented_quotes():
    sources = web.select_sources([ENTRY], QUERY)
    for result in ({"1": "See https://example.org/"}, {"1": "See [2]"}, {"0": "Wrong reference"},
                   {"1": "Section 456"}, {"1": {"quote": "fake"}}, {"8": "Other"}):
        assert not web.supported_findings(result, sources)
    findings = web.supported_findings({"1": "First finding: an index of decisions", "quote": "fake"}, sources)
    assert findings[0]["point"] == "an index of decisions"
    assert findings[0]["quote"] == "an index of decisions"
