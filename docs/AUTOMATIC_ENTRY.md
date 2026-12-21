# A1 自动路由与迁移

重启主服务与各微信桥接，刷新网页。保留已有凭证，无需重新扫码。Web 和微信只提交问题，知识库选择仍有效。旧命令和旧接口仅兼容输入，不再用于强制指定策略。

## 接口

`POST /api/chat` 请求示例

```json
{"Id":"demo","Question":"比较 BNRM 和 NormBT","kb_ids":["paper"],"stream":true,"allow_web":false}
```

- 默认 JSON，沿用 data.answer、citations、message_id。stream 为 true 返回 SSE。普通问答逐段生成，计划执行与多 Agent 等待最终结果，发送一条 content 和一条 done。错误走 error。done 代表响应结束，任务完成程度见 [A3 状态字段](TASK_COMPLETION.md)。
- 旧 /api/chat_stream 固定 SSE。/api/aiops 忽略 multi_agent 标志，输出 report 和 complete，不再推送中间调度事件。空任务保留模拟运维诊断并附带 diagnosis.report。/api/chat 不接受空问题。
- 当前会话 ID 用于统一展示历史。计划执行和多 Agent 各次使用独立图线程，普通对话延续原有聊天检查点。跨执行策略的追问恢复尚未实现，不合并旧模式历史。

## 路由与隐私

[统一服务](../app/services/assistant_service.py)先判断联网限制，再按关键词处理实时查询、搜索和并行研究，交给多 Agent。顺序任务、告警分析交给现有 Plan-and-Execute，其余默认普通问答。规则可能误判，尤其是混合任务。运维 MCP 数据和操作为模拟。普通聊天使用 [A2 按需检索](RAG_API.md)，明确追问可以从同一会话最近问题恢复检索主题。

ROUTER_MODEL 留空不触发独立模型调用。填写与现有聊天服务兼容、支持结构化输出的模型名后，规则未明确分类的问题可额外发给该模型，最多取前 1500 字符，6 秒超时或输出异常回退普通问答。独立模型可能产生费用，未做真实供应商质量对比。

默认允许搜索，搜索词可能发给第三方。请求 allow_web=false 强制走没有联网工具的普通聊天。自然语言限制依赖规则匹配，不能替代显式参数。该参数不关闭配置的远端聊天模型或外部知识库。全局关闭搜索需按原配置禁用 WEB_SEARCH_ENABLED 并重启相关服务。kb_ids 省略时使用默认范围，空数组禁用知识检索。旧接口和微信不提供独立 allow_web 开关。

[协议测试](../tests/test_automatic_entry.py)使用模拟服务检查三种策略、JSON/SSE、旧入口、范围和模型错误回退。真实模型、微信投递、上线延迟应单独验收。
