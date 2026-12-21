# 本地 RAG API

服务地址为 http://127.0.0.1:9983 。使用现有 code、data 包装，参数错误返回 HTTP 422。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/knowledge-bases | 库列表及统计 |
| GET | /api/knowledge-bases/{kb_id}/docs | 文档列表 |
| GET | /api/knowledge-bases/{kb_id}/stats | 文档与片段数、当前集合、错误和重建状态 |
| POST | /api/knowledge-bases/{kb_id}/rebuild | 仅重建指定库，等待完成，失败返回 503 |
| GET | /api/kb/status | 双库状态，ready、bm25_only 或 failed |
| POST | /api/kb/retrieve | JSON 或表单检索 |
| POST | /api/chat | [自动路由](AUTOMATIC_ENTRY.md)，默认 JSON，stream=true 返回 SSE，allow_web=false 禁用联网工具 |
| POST | /api/chat_stream | 兼容旧客户端，固定 SSE，统一自动路由 |
| GET | /api/health | 服务健康检查 |

## 检索

```json
{"query":"BNRM 和 NormBT 有什么区别？","kb_ids":["paper"],"retrieval_mode":"hybrid","top_k":5,"fetch_k":20,"enable_rerank":false,"debug":true}
```

兼容表单 query 和逗号分隔的 kb_ids。JSON 缺省使用 KB_DEFAULT_IDS，空数组禁用检索。可选 paper、aiops。模式为 vector、bm25、hybrid。top_k 为 1 至 100，fetch_k 为 1 至 200，实际候选数至少为 top_k。当前未配置重排，显式启用会返回错误。

data.chunks 包含原文、文档、章节、库 ID、各路排名和得分、最终排名。未参与的分数为 null。data.total 为截断前可用片段数，timing_ms 单位为毫秒。当前始终返回诊断字段，debug 为兼容参数。混合模式降级时返回 degraded 和实际模式。

## 问答

```json
{"Id":"example","Question":"如何排查磁盘告警？","kb_ids":["aiops"],"retrieval_mode":"hybrid","top_k":5}
```

两种问答沿用现有 Id、Question 和引用结构。SSE 中检索时发送 retrieving、search_results，随后输出 content 和 done。无命中或关闭检索时允许模型正常回答。单独检索可用于验证资料来源，不消耗生成模型额度。