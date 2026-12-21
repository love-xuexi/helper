# A0 · 重构前的回归基线

> 这是历史基线。当前检索、依赖与已删除模块见 [A5 清理记录](PROJECT_CLEANUP.md)。

基准提交 `e1ca653`。改造前在项目根目录运行以下命令，71 项通过，11 条警告，138.29 秒。新增 9 项后全量 80 项通过，11 条警告，123.61 秒。测试用例的运行耗时不能当作在线请求延迟。

```powershell
.\.venv\Scripts\python.exe -m pytest -o addopts= -q --disable-warnings
```

快速回归可在命令末尾追加 `tests/test_agent_baseline.py tests/test_agent_answers.py tests/test_weixin.py tests/test_web_search.py tests/test_rag_session_history.py`。完整回归还包含本地 Qdrant 与 BGE，首次需准备模型资源。

## 入口和调用成本

| 路径 | 当前行为 | 可复现的调用样本 |
|---|---|---|
| Web 与微信普通文字 | /api/chat 或 /api/chat_stream → RagAgentService，按会话取历史 | 纯聊天一次模型生成。微信默认传双库，显式空列表跳过检索 |
| Web 单 Agent | /api/aiops → aiops_service → planner、executor、replanner | 模拟规划一次、步骤执行一次、重规划一次、生成一次，共 4 次。分节点输入固定，未估计工具循环 |
| 微信 /agent 与 Web 多 Agent | /api/aiops → multi_agent_service → Supervisor 图 | 模拟派发到 writer 一次，写作一次，最终综合一次，共 3 次。累计派发达 6 时只再综合一次 |
| 搜索失败 | ddg_server.web_search | 测试中模拟超时、空、成功，3 次供应商尝试。全失败应无伪造结果 |
| 微信额度 | wx_usage.reserve / record | test_wx_admin 使用模拟入出价每百万 10 和 20，500 输入加 100 输出记 0.007，实际费用取决于价格配置 |

新增调用记录器仅保留合成消息，未向外部模型或搜索服务发请求。费用按输入和输出分别计价相加。未取得真实推理 token、线上账单与延迟，不能用模拟次数推断实际成本。A1 用同一批输入对照自动路由，记录总调用次数、每题 token、费用、P50/P95 与完成率，缺失用量标未知。

## 提示词与调用方

标识按调用位置稳定分配。当前 [提示词快照](PROMPT_SNAPSHOT.md) 早于多 Agent 修复，以代码和捕获的消息为准。

| 标识 | 调用方 | 输入 | 输出 |
|---|---|---|---|
| chat.answer | rag_agent_service.query / query_stream | 问题、授权片段、会话历史 | 正文，来源由服务组装 |
| ops.plan | aiops/planner.planner | messages、tools_description、experience_context | Plan.steps |
| ops.execute | aiops/executor.executor | 当前步骤、工具 | 工具调用或结果文本 |
| ops.replan | aiops/replanner.replanner | messages、tools_description | Act.action、new_steps |
| ops.answer | aiops/replanner._generate_response | 原任务、执行历史 | Response.response |
| team.route | multi_agent/supervisor.supervisor | task、worker_desc、worker_results_text | SupervisorDecision |
| team.research | workers.make_worker_node(researcher) | 任务、子任务、已有证据 | 工具调用或研究结果 |
| team.analyze | workers.make_worker_node(analyst) | 同上 | 工具调用或分析 |
| team.execute | workers.make_worker_node(executor) | 同上 | 工具调用或执行结果 |
| team.write | workers.make_worker_node(writer) | 同上 | 工具调用或草稿 |
| team.answer | supervisor._generate_final_report | 时间、任务、证据 | final_report 或兜底文本 |

微信自身没有独立系统提示词。tests/test_weixin.py 捕获桥接请求、去重和用户归属。tests/test_rag_session_history.py 检查普通模型输入。tests/test_agent_baseline.py 捕获单 Agent 各节点、多 Agent 图和四个 Worker 的输入。Writer 与最终综合共享 ANSWER_PROMPT。恶意资料用例检查消息角色隔离，不代表模型一定拒绝攻击。

## 已知差距与后续改断言时机

| 当前观察 | 检查方法 | 目标 |
|---|---|---|
| 微信模式影响路径和会话后缀 | test_weixin.test_routes | A1 两端统一任务入口，保留账号隔离 |
| 相同的 BNRM 和 NormBT 问题双库覆盖两篇，运维库为空。知识工具固定请求运维库 | test_a0_scope_and_followup、test_legacy_tool_scope | A2 按授权范围动态查库 |
| “上一个问题继续”裸检索误召回 NormBT | test_a0_scope_and_followup | A2 无上文先澄清，不依赖原始检索过滤追问 |
| 请求十篇只返回六篇也能结束，缺少业务完成标志 | test_graph_cost_and_missing_criteria、test_dispatch_limit_stops_without_more_workers | A3 先核验再补查或标记 partial |
| 固定角色且 writer 后立即综合 | test_graph_cost_and_missing_criteria | A4 验证动态委派和资源限制 |

上述测试刻画旧行为，迁移对应阶段时替换旧行为断言，保留原问题与结果用于对照。[30 条评估场景](../tests/agent_cases.csv)每组 5 条，覆盖直答、知识、联网、顺序、并行与失败追问。acceptance 为预期目标，尚未逐条做线上评分。含已知回归问题，不作为独立泛化测试集。

## 依赖清单

| 路径 | 已知依赖与处置 |
|---|---|
| app/rag、services/kb_api_client.py、tools/knowledge_tool.py | 本地检索、外部适配、工具共用，保留。A2 修改范围传递 |
| app/core/milvus_client.py、services/vector_*.py、vector-database.yml | 旧向量链路。app/config.py 保留配置，pyproject.toml 直接依赖 pymilvus 和 langchain-milvus。核对部署与动态加载后才可成组移除并更新 uv.lock |
| services/document_splitter_service.py、rag_retrieval_service.py、rerank_service.py | 各有同名测试，不能凭本地主链路未使用就删。先迁移必要的切分、过滤和排序测试 |
| app/agent/aiops、multi_agent、services/*agent_service.py | 当前运行入口。A1 先适配，A3 保留证据与停止条件，A4 再替换固定路由 |
| static/app.js、app/weixin.py、app/api/aiops.py | 前端三态、微信重绑和旧 SSE 均依赖现有模式。迁移历史展示及请求后才能删分支 |
| project-docs、历史分析稿、配置示例 | 人工记录待逐项核对，保留独有信息。缓存与用户数据不列入源码删除范围 |

复查时用 `git grep -n -E 'milvus|vector_store_manager|rag_retrieval_service|document_splitter_service|rerank_service' -- app tests pyproject.toml '*.bat' '*.yml'`，另查运行环境、脚本与外部调用。A0 未批准或执行任何删除。
