import httpx
import pytest

from mcp_servers import ddg_server as gateway


@pytest.fixture
def cfg(monkeypatch):
    values = {"TAVILY_API_KEY": "test-only", "WEB_SEARCH_MAX_RESULTS": "2"}
    monkeypatch.setattr(gateway, "settings", lambda: values)
    return values


@pytest.mark.asyncio
async def test_tavily(cfg, monkeypatch):
    async def post(self, url, headers, json):
        assert headers["Authorization"] == "Bearer test-only"
        assert json == dict(query="test", max_results=2, search_depth="basic")
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "results": [
                    {"url": "https://example.org", "title": "Documentation", "content": "data"}
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    result = await gateway.web_search("test")
    assert result["source"] == "tavily" and result["results"][0]["description"] == "data"
    assert (await gateway.web_search_suggest("test"))["suggestions"] == ["Documentation"]


@pytest.mark.asyncio
async def test_failover(cfg, monkeypatch):
    async def fetch(p, *args):
        if p == "tavily":
            raise TimeoutError
        if p == "exa":
            return []
        return [{"url": "https://example.org", "excerpts": ["ok"]}] * 2

    monkeypatch.setattr(gateway, "fetch", fetch)
    result = await gateway.web_search("test")
    assert result["source"] == "parallel" and result["total"] == 1
    assert [a["status"] for a in result["attempts"]] == ["timeout", "empty", "ok"]


@pytest.mark.asyncio
async def test_no_fake_results(cfg, monkeypatch):
    async def fail(*args):
        raise RuntimeError("test-only")

    monkeypatch.setattr(gateway, "fetch", fail)
    cfg.pop("TAVILY_API_KEY")
    result = await gateway.web_search("test")
    assert result["attempts"][0]["status"] == "missing_key"
    assert not result["results"] and result["error"] and "test-only" not in str(result)
    cfg["WEB_SEARCH_ENABLED"] = "false"
    assert (await gateway.web_search("test"))["attempts"] == []


def test_exa():
    from types import SimpleNamespace

    reply = SimpleNamespace(
        isError=False,
        structuredContent=None,
        content=[
            SimpleNamespace(text="Title: Docs\nURL: https://example.org\nHighlights:\nExample")
        ],
    )
    assert gateway.parse_mcp(reply) == [
        dict(url="https://example.org", title="Docs", content="Example")
    ]
