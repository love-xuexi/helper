# A5 代码与依赖清理

基线提交为 `55441f3`。本轮清理项目源码与依赖声明，保留已有会话数据、知识库、微信绑定、模型文件、用户环境和手工记录。

## 删除依据和替代路径

| 范围 | 处理与验收 |
|---|---|
| Milvus 客户端、vector_store_manager、vector_index_service、vector_search_service、vector-database.yml | 主应用已通过 LocalKbClient 使用 [Qdrant 管理器](../app/rag/manager.py)，没有保留的业务入口导入这些模块。删除代码和 MILVUS_* 配置。未操作外部数据库或部署 |
| document_splitter_service | 切分和长度检查集中到 [ingestion.py](../app/rag/ingestion.py)。迁移测试使用实际 BGE tokenizer 验证每个片段和标题 |
| rag_retrieval_service | [pipeline.py](../app/rag/pipeline.py) 统一候选召回和重排扩展。长向量查询按实际模型限制压缩，保留原 query，有压缩时附 retrieval_query。BM25 单独检索不受影响 |
| 旧测试模块 | 在 [本地检索测试](../tests/rag/test_rag.py) 验证长查询保留故障标识、切分预算、重排输入和输出。保留独立 Embedding、输入保护和重排适配器测试，去除无人使用的服务单例 |
| Web 手动模式 | 删除两条不再调用的旧请求、进度渲染分支和模式按钮样式。保留历史 agent 和 multi_agent JSON 展示与当前 SSE 渲染 |
| 依赖 | 移除 pymilvus、langchain-milvus、langchain-community、langchain-text-splitters、dashscope、duckduckgo-search、aiohttp、aiofiles 的直接声明。显式声明 NumPy。部分包仍可能作为传递依赖存在 |
| 安装与版本 | 以 pyproject.toml 与 uv.lock 为准，requirements.txt 引用当前项目。应用默认版本与包版本统一为 1.2.1。旧环境按原脚本启动，不强制卸载已有包 |
| 文档 | README 删除过时的内网配置示例和旧项目目录树。旧版分析、规划记录只作历史资料，不作为安装入口 |

## 兼容范围

- 浏览器只向 /api/chat 发送用户问题。未取得全部外部调用方的迁移确认，因此保留 /api/aiops、/api/chat_stream 与微信旧前缀转换。它们共用自动入口，不再独立调度。删除这些适配器前需验证旧客户端已迁移。
- 保留千问托管库及外部 KB 客户端。OpenAI 兼容 Embedding、NVIDIA 重排适配器可单独实例化，当前本地主链路仍使用 BGE 和 NoOpReranker。没有自动开启付费重排。
- 历史文档中已移除模块的路径对应基线提交。若其他项目仍直接导入这些私有模块，可先用 `git show 55441f3:路径` 查阅旧实现。需要整体恢复时，将本次变更作为一组回退，并配套使用当时的锁文件。

## 验证方式

在独立 Windows Python 3.12 虚拟环境中进行以下验证，避免旧包干扰。安装前按 README 放好论文和模型资源，并设置独立 QDRANT_PATH、SESSION_DB_PATH、FEEDBACK_DB_PATH、BUG_DB_PATH 及临时端口以避免与运行中的实例冲突。

```powershell
uv sync --locked --extra dev
uv pip check
uv run --locked --extra dev python -m pytest -o addopts= -q --disable-warnings
node --check static/app.js
```

本机独立启动 `app.run_server`，验证 /、/api/health、/docs、/static/app.js 和 /static/retrieval.html 均为 200。/api/kb/status 返回 paper 218 片段、aiops 104 片段，两库均 ready。验证了 5 个 MCP 服务的模块导入，没有启动第二套微信或 MCP 进程。未使用真实微信消息、搜索或付费对话验证。

隔离环境全量回归 117 项通过，11 条警告。uv pip check、JavaScript 语法和本地文档链接检查通过。未执行真实用户的历史消息浏览器交互测试。
