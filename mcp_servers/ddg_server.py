"""Web search gateway. Retain the ddg module and MCP names for existing clients."""

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from dotenv import dotenv_values
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp import FastMCP

ENV = Path(__file__).resolve().parents[1] / ".env"
mcp = FastMCP("WebSearch")


def settings():
    # Read per call so rotating the key does not require a restart.
    return {**dotenv_values(ENV, interpolate=False), **os.environ}


def normalize(items, count):
    results = []
    seen = set()
    for item in items:
        url = str(item.get("url") or "").strip()
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or url in seen:
            continue
        seen.add(url)
        description = item.get("content") or " ".join(item.get("excerpts") or [])
        results.append(
            {
                "url": url,
                "title": str(item.get("title") or parsed.hostname)[:300],
                "description": str(description).strip()[:1200],
            }
        )
        if len(results) >= count:
            break
    return results


def parse_mcp(reply):
    if reply.isError:
        raise ValueError("remote tool error")
    if reply.structuredContent and "results" in reply.structuredContent:
        return reply.structuredContent["results"]
    items = []
    for block in reply.content:
        text = getattr(block, "text", "")
        if text.lstrip().startswith("{"):
            items.extend(json.loads(text).get("results", []))
            continue
        for section in re.split(r"(?m)^Title:\s*", text)[1:]:
            match = re.search(r"(?m)^URL:\s*(https?://\S+)", section)
            if match:
                body = section[match.end() :].strip()
                body = re.split(r"(?m)^(?:Highlights|Text):\s*", body, maxsplit=1)[-1]
                items.append(dict(title=section.splitlines()[0], url=match[1], content=body))
    return items


async def fetch(provider, query, count, cfg, client):
    if provider == "tavily":
        response = await client.post(
            "https://api.tavily.com/search",
            headers={"Authorization": "Bearer " + cfg["TAVILY_API_KEY"].strip()},
            json={
                "query": query,
                "max_results": count,
                "search_depth": cfg.get("TAVILY_SEARCH_DEPTH", "basic"),
            },
        )
        response.raise_for_status()
        return response.json()["results"]
    if provider == "exa":
        url = cfg.get("EXA_MCP_URL", "https://mcp.exa.ai/mcp")
        tool, args = "web_search_exa", dict(query=query, objective=query, numResults=count)
    elif provider == "parallel":
        url = cfg.get("PARALLEL_MCP_URL", "https://mcp.parallel.ai/mcp")
        tool, args = "web_search", dict(objective=query, search_queries=[query])
    else:
        raise ValueError("unsupported provider")
    async with streamable_http_client(url, http_client=client) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            return parse_mcp(await session.call_tool(tool, args))


@mcp.tool()
async def web_search(query: str, count: int = 5, region: str = "cn-zh") -> dict[str, Any]:
    """联网搜索，返回真实来源、标题、网址和摘要。region 仅保留兼容。失败时不要编造来源。"""
    cfg = settings()
    query = query.strip()
    output = dict(query=query, source=None, results=[], total=0, attempts=[])
    if cfg.get("WEB_SEARCH_ENABLED", "true").lower() not in {"true", "1", "yes"}:
        return {**output, "error": "联网搜索已关闭"}
    if not query:
        return {**output, "error": "搜索词不能为空"}
    try:
        limit = max(1, min(20, count, int(cfg.get("WEB_SEARCH_MAX_RESULTS", "5"))))
        timeout = float(cfg.get("WEB_SEARCH_TIMEOUT", "15"))
        if not 0 < timeout <= 120:
            raise ValueError
    except ValueError:
        return {**output, "error": "搜索数量或超时配置无效"}
    chain = [
        cfg.get("WEB_SEARCH_PROVIDER", "tavily"),
        *cfg.get("WEB_SEARCH_FALLBACK", "exa,parallel").split(","),
    ]
    for provider in dict.fromkeys(x.strip().lower() for x in chain if x.strip()):
        attempt = {"provider": provider}
        output["attempts"].append(attempt)
        if provider == "tavily" and not (cfg.get("TAVILY_API_KEY") or "").strip():
            attempt["status"] = "missing_key"
            continue
        proxy = cfg.get("WEB_SEARCH_PROXY") or None
        if provider in ("exa", "parallel") and urlsplit(
            cfg.get(provider.upper() + "_MCP_URL", "")
        ).hostname in ("localhost", "127.0.0.1", "::1"):
            proxy = None
        try:
            async with (
                asyncio.timeout(timeout),
                httpx.AsyncClient(
                    proxy=proxy,
                    timeout=timeout,
                    trust_env=False,
                    follow_redirects=provider != "tavily",
                ) as client,
            ):
                rows = normalize(await fetch(provider, query, limit, cfg, client), limit)
            if rows:
                attempt["status"] = "ok"
                return {**output, "source": provider, "results": rows, "total": len(rows)}
            attempt["status"] = "empty"
        except httpx.HTTPStatusError as exc:
            attempt["status"] = f"http_{exc.response.status_code}"
        except TimeoutError:
            attempt["status"] = "timeout"
        except Exception as exc:
            # Never expose request headers, keys or provider response bodies.
            attempt["status"] = type(exc).__name__
    return {**output, "error": "所有搜索服务均未返回有效结果，请检查 attempts、网络和额度。"}


@mcp.tool()
async def web_search_suggest(query: str) -> dict[str, Any]:
    """从实际检索结果标题提取相关搜索建议，会消耗一次搜索请求。"""
    data = await web_search(query)
    titles = list(dict.fromkeys(row["title"] for row in data.pop("results")))
    return {**data, "suggestions": titles, "total": len(titles)}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(mcp.streamable_http_app(), host="127.0.0.1", port=8107)
