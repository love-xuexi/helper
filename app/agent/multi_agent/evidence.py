"""Bounded evidence shared by workers and the final answer."""

import json
import re

from app.services.completion import current


def text_of(msg):
    content = msg.content
    if isinstance(content, str):
        return content.strip()
    return "\n".join(x if isinstance(x, str) else x.get("text", "") for x in content).strip()


def evidence_for(msg):
    if getattr(msg, "status", "") == "error":
        return ""
    text = text_of(msg)
    if msg.name == "web_search_suggest":
        return ""
    if msg.name == "web_search":
        data = getattr(msg, "artifact", None)
        if not isinstance(data, dict) or "results" not in data:
            try:
                data = json.loads(text)
            except ValueError:
                return ""
        if not isinstance(data, dict) or data.get("source") == "mock":
            return ""
        if task := current.get():
            task.capture(data)
        rows = []
        for x in data.get("results") or []:
            if isinstance(x, dict) and str(x.get("url", "")).startswith(("http://", "https://")):
                rows.append(
                    f"{x.get('title', '')} {x['url']}\n{str(x.get('description', ''))[:550]}"
                )
        return "\n".join(rows[:5])
    return text[:2000]


def context(results):
    parts = []
    for r in results:
        excerpts = "\n".join(r.get("evidence", []))[:6000]
        parts.append(f"任务 {r['worker']}：{r.get('subtask', '')[:400]}")
        failure = r.get("failure")
        if failure:
            parts.append(f"{r['worker']} 未完成：{failure}")
        parts.append(f"{r['worker']}：{r['result'][:3000]}\n来源材料：{excerpts}")
    return "\n\n".join(parts)


def usable(text):
    return bool(
        text
        and not re.search(
            r"任务执行报告|根据 Worker|执行轮次|现在让我|接下来我将|^\s*让我.*搜索|^\s*我将.*查询|\[需从",
            text,
            re.I,
        )
    )
