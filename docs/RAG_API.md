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
## A2 按需检索

普通聊天在本地模式下先排除简单寒暄、关闭知识库的请求，再识别论文或运维主题。模糊问题由当前聊天模型生成结构化的检索范围和查询词，可能多消耗一次模型调用。超时或不支持结构化输出时回退原问题。仅允许在请求范围内缩小选择。自然语言限制为常见说法匹配，严格限库请显式传 kb_ids。

对“继续”“加一列局限性”等追问，优先使用同一会话最近十条消息中的用户问题作为主题，按本轮范围重新检索。无主题先澄清。明确要求依据笔记却没有命中时说明缺少资料。一般问题可正常回答。此处没有实现长期记忆。

普通问答与 Agent 的本地检索共用 [agentic.py](../app/rag/agentic.py)。按固定文档清单识别点名对象，缺失时每轮最多追加两次定向检索，按库和片段 ID 去重，优先让不同文档获得展示位置。缓存只在当前请求有效。研究员、写作角色可自主调用工具，是否调用仍取决于模型。引用字段包含 kb_id、document_id、id、section 和 document，表示提供给模型的候选依据，暂未验证每项结论是否得到原文支持。

原始 /api/kb/retrieve 及检索测试页保持原检索逻辑，可独立对比改写前后的结果。自动补查仅覆盖已识别的固定文档，不对任意资料做完整性保证。

## 任务状态

[任务判定与数据边界](TASK_COMPLETION.md)说明了完成状态、部分结果、审核费用和本地任务记录。微信仅展示用户可读的结果与缺项。

## 长查询

本地向量与混合检索在 BGE 输入超过 512 tokens 时压缩检索词，原问题保留在 query，实际压缩内容通过 retrieval_query 返回。接口原有 2000 字符上限不变。
