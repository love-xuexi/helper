"""Direct lookup for simple current ranking questions. Fail closed on stale data."""

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone

import httpx
from loguru import logger

BOARD = "https://top.baidu.com/board?tab=realtime"
CST = timezone(timedelta(hours=8))


def requested_count(task):
    if len(task) > 70 or not re.search(r"热搜|热榜|最热的?新闻|热门新闻", task):
        return 0
    if re.search(
        r"微博|抖音|知乎|小红书|微信|头条|全网|各平台|对比|分析|原因|为什么|昨日|昨天|上周|本周|历史|报告|总结|搜索引擎|[年月日]\d|\d{4}|[A-Za-z]{4,}",
        task,
    ):
        return 0
    # Only answer an unqualified chart query. Leave topic-specific requests to the agent.
    rest = re.sub(
        r"你知道|请问|告诉我|请|帮我|看看|查一下|查查|查|百度|今天|今日|现在|当前|实时|最新|热搜榜?|热门新闻|热榜|最热|新闻|第一名?|排行|排名|前[一二两三四五六七八九十\d]+|什么|哪些|哪个|有|是|的|吗|了|在|条|个|名|[，。！？、,.?!\s]",
        "",
        task,
    )
    if rest:
        return 0
    match = re.search(r"前(\d+|[一二两三四五六七八九十])", task)
    if not match:
        return 1
    n = match[1].replace("两", "二")
    count = int(n) if n.isdigit() else "〇一二三四五六七八九十".index(n)
    return count if 1 <= count <= 10 else 0


def render_board(page, count, now):
    payload = json.loads(page.split("<!--s-data:", 1)[1].split("-->", 1)[0])
    card = payload["data"]["cards"][0]
    updated = datetime.fromtimestamp(int(card["updateTime"]), CST)
    age = (now - updated).total_seconds()
    if not -120 <= age <= 3600 or updated.date() != now.date():
        return None
    rows = [x for x in card["content"] if not x.get("isTop")][:count]
    if len(rows) != count or any(
        int(x["index"]) != i or not x["word"].strip() for i, x in enumerate(rows)
    ):
        return None
    stamp = updated.strftime("%m月%d日 %H:%M")
    if count == 1:
        row = rows[0]
        text = f"百度实时热搜第一名是「{row['word']}」。"
        if str(row.get("hotScore", "")).isdigit():
            text += f"热搜指数 {int(row['hotScore']):,}。"
        if row.get("desc"):
            text += "\n" + row["desc"].strip()[:200]
    else:
        text = (
            f"百度实时热搜前 {count} 名"
            + "\n"
            + "\n".join(f"{i}. {x['word']}" for i, x in enumerate(rows, 1))
        )
    return f"{text}\n\n百度热搜 · {stamp}（北京时间）\n{BOARD}"


async def current_board(task):
    count = requested_count(task)
    if not count:
        return None
    from mcp_servers.ddg_server import settings

    cfg = settings()
    if cfg.get("WEB_SEARCH_ENABLED", "true").lower() not in {"true", "1", "yes"}:
        return None
    for proxy in dict.fromkeys([None, cfg.get("WEB_SEARCH_PROXY") or None]):
        try:
            async with (
                asyncio.timeout(6),
                httpx.AsyncClient(trust_env=False, proxy=proxy) as client,
            ):
                response = await client.get(BOARD)
                return render_board(response.raise_for_status().text, count, datetime.now(CST))
        except Exception as exc:
            logger.warning("实时榜单不可用 {}", type(exc).__name__)
    return None
