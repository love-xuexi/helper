# 知识中台提效助手

> 支持本地双知识库、自动路由、动态任务委派和微信私聊的个人助手。


[个人 AI 助手迭代计划](docs/AGENT_ROADMAP.md) · 八阶段目标、当前进度与验收清单

[统一 Agent 入口与任务执行重构计划](docs/AGENT_REFACTOR_PLAN.md) · 自动路由、Agentic RAG、动态子任务、完成判定与代码精简（[A0 基线已建立](docs/AGENT_BASELINE.md)，[A1 自动路由](docs/AUTOMATIC_ENTRY.md) 已接入）

[微信附件处理与成果交付计划](docs/WEIXIN_TASK_PLAN.md) · 从 PDF 精读到 Word 回传，含隔离、补领和后台任务（待实施）

## 动态委派

主助手按任务决定是否委派、并发数量和依赖。每请求最多创建 6 个子任务，最多同时运行 3 个。见 [A4 动态委派及权限说明](docs/DYNAMIC_AGENTS.md)。

## 任务完成判定

统一入口返回任务状态与缺项。查找指定篇数的论文时，助手会使用已有来源定向补查。详见 [A3 任务完成判定与限制](docs/TASK_COMPLETION.md)。

## 自动路由

Web 和微信共用 POST /api/chat，无需选择模式。默认本地规则，可选 ROUTER_MODEL。实时信息类问题可能触发联网搜索，详情见[自动路由与隐私边界](docs/AUTOMATIC_ENTRY.md)。

## A2 按需检索

普通聊天根据问题选择检索范围，明确追问先恢复主题。获授权的子任务可调用知识工具。见[检索规则与限制](docs/RAG_API.md)。

## 本地双知识库

默认使用 Qdrant Local、BGE-small-zh-v1.5 和 BM25。论文与 AIOps 各 5 篇，聊天框可联合检索、单选或全部关闭。无有效命中时使用通用聊天。

1. 使用 Python 3.12，保留已有 `.env`。新环境从 `.env.example` 复制，填写聊天模型 Key。独立检索不需要 Key。
2. 运维文档位于 `aiops-docs/`，论文位于 `data/knowledge/paper/`。论文仅保存在本机，新克隆需按 [固定文件清单](app/rag/ingestion.py) 放入原文或设置 `KB_PAPER_DIR`。
3. 双击 `start-windows.bat`。首次会下载约 95 MB 的 ONNX 权重。访问 [聊天](http://localhost:9983)、[检索测试](http://localhost:9983/static/retrieval.html) 或 [API 文档](http://localhost:9983/docs)。退出用 `stop-windows.bat`。

向量化在本机完成。发送聊天请求会把问题、会话上下文和命中的片段发往配置的模型服务。调试接口能读取原文，仅在可信环境使用。

详见 [架构与维护](docs/RAG_ARCHITECTURE.md)、[接口](docs/RAG_API.md)、[实测结果](docs/RAG_EVALUATION.md)。

## 个人微信 ClawBot

Windows 下先运行 start-windows.bat，再运行 start-weixin.bat，首次在本机扫码。新增受邀人时双击 manage-weixin.bat，选择 1，管理员先扫码实名授权，受邀人再扫绑定码。各账号独立私聊，共享知识库、工具和费用。默认双库，直接提问即可自动路由。详见 [微信接入与隐私](docs/WEIXIN.md)。

## 多 Agent 回答

微信只取最终答案。简单实时热搜优先读取百度榜单，其他联网任务使用搜索工具；关闭 WEB_SEARCH_ENABLED 同时关闭榜单直查。详见 [问题分析与验收](docs/AGENT_ANSWERS.md)。

## 联网搜索 MCP

本机 8107 端口保留 ddg 连接名与 web_search、web_search_suggest 两个工具。AIOps 和多 Agent 的 Researcher 可以使用，普通 RAG 聊天未绑定搜索工具。参见 [工具清单](docs/MCP_STATUS.md)。

在 .env 填写 TAVILY_API_KEY，保存后下次调用读取，进程环境变量优先。默认走 Tavily Search API 的 basic 档，失败或缺 Key 时依次请求 Exa 和 Parallel 的远程 MCP。每次调用受 WEB_SEARCH_MAX_RESULTS 和单家 WEB_SEARCH_TIMEOUT 限制。WEB_SEARCH_PROXY 默认为本机 7897 代理，直连时留空。清空 WEB_SEARCH_FALLBACK 可禁止向备用服务发送查询。WEB_SEARCH_ENABLED=false 关闭搜索。

检索词会发送到实际尝试的外部服务，勿包含密钥和内部日志。返回 source、attempts 及 results，每条包含 title、url、description。全部失败时返回空列表与 error。建议工具使用结果标题，可能产生搜索费用。region 仅保留接口兼容性。

## 聊天推理强度

当前 CHAT_PROVIDER=openai、CHAT_MODEL=qwen3.7-plus 时，在 .env 中设置 CHAT_REASONING_EFFORT，保存后先停止再启动服务。普通与流式请求共用配置。auto 沿用平台默认，off 发送 enable_thinking=false，low 开启思考并设置 thinking_budget=4096。low 是本项目的预算映射，详见[千问兼容接口](https://platform.qianwenai.com/docs/api-reference/chat/openai-chat)。其他模型不注入这两个参数。

## 可选的千问托管知识库

切换到 `KB_PROVIDER=qianwen` 时使用千问 AI 平台的 OpenAI 兼容对话接口和知识库底层检索。复制模板为 `.env`（若已存在请勿覆盖），填写 `DASHSCOPE_API_KEY`、`KB_DEFAULT_KB_IDS`；后者是千问平台知识库 ID，多个 ID 用逗号分隔。也可用 `CHAT_API_KEY`、`QIANWEN_KB_API_KEY` 分别覆盖共享 Key。按实际账号套餐检查 `CHAT_BASE_URL`、`CHAT_MODEL` 及权限，不要把 Key 提交到 Git。

在[千问知识库](https://platform.qianwenai.com/docs/agent-infra/rag/getting-started/quickstart)创建知识库、上传可用文档并等待导入完成，复制知识库 ID。检索调用[底层检索接口](https://platform.qianwenai.com/docs/agent-infra/rag/integration/third-party)，直接返回召回结果，本层不做重排；`KB_TOP_K` 和 `KB_SIMILARITY_THRESHOLD` 控制本地结果数量和阈值。多个库分别查询后按返回分数合并，跨库分数未必可比。

当前已适配检索、知识库列表、文档列表；应用内文件上传尚未迁移，请在平台控制台导入。旧 FAQ 和按 ID 检索不支持。知识库或模型缺配置时不能进行真实问答；RAG 检索失败时现有逻辑会降级为空上下文，需查看服务日志和 `/api/health`。运维 MCP 仍为本地演示服务，与千问知识库迁移无关。

Windows 可使用 Python 3.12 建立环境：`C:\Users\GUDGA\AppData\Local\Programs\Python\Python312\python.exe -m venv .venv`，安装 uv 后用 `uv sync --locked --extra dev --python C:\Users\GUDGA\AppData\Local\Programs\Python\Python312\python.exe` 同步锁定依赖，然后运行 `.\.venv\Scripts\python.exe -m app.run_server`。浏览器访问 `http://127.0.0.1:9983`。完整功能还需可用的模型、知识库、依赖和网络。


## 安装与维护

Windows 使用 Python 3.12 和 `start-windows.bat`。依赖统一维护在 `pyproject.toml`，推荐用 `uv sync --locked --extra dev` 复现开发环境。使用 pip 时可在项目根目录执行 `pip install -r requirements.txt`。详细变更见 [A5 清理清单与验证](docs/PROJECT_CLEANUP.md)。

- 主应用入口为 [app/main.py](app/main.py)，Web 和微信经 [统一助手服务](app/services/assistant_service.py) 自动选择执行策略。
- 离线切分和向量化使用 [ingestion.py](app/rag/ingestion.py)，检索与重排扩展使用 [pipeline.py](app/rag/pipeline.py)。
- 搜索和模拟运维服务位于 [mcp_servers](mcp_servers)，当前权限见 [工具清单](docs/MCP_STATUS.md)。
- 聊天、检索与后台入口分别为 [首页](http://localhost:9983/)、[检索测试](http://localhost:9983/static/retrieval.html)、[管理后台](http://localhost:9983/admin)。

## 📡 API 接口

### 核心接口

| 功能 | 方法 | 路径 | 说明 |
|------|------|------|------|
| 流式对话 | POST | `/api/chat_stream` | SSE 流式输出，含引用来源 |
| 统一对话 | POST | `/api/chat` | JSON 或 SSE，返回答案、引用和任务状态 |
| 清空会话 | POST | `/api/chat/clear` | 清空指定会话历史 |
| 会话列表 | GET | `/api/chat/sessions` | 获取所有会话摘要 |
| 会话历史 | GET | `/api/chat/session/{id}` | 获取指定会话消息 |
| 提交反馈 | POST | `/api/feedback` | 点赞/不喜欢 + 结构化负反馈 |
| 反馈列表 | GET | `/api/feedback` | 分页查询，支持 `rating` 过滤、`limit`/`offset` 分页 |
| 反馈统计 | GET | `/api/feedback/stats` | 点赞率、标签分布等 |
| 负反馈标签 | GET | `/api/feedback/tags` | 获取预设负反馈选项 |
| 反馈详情 | GET | `/api/feedback/{id}` | 获取单条反馈 |
| 按消息查反馈 | GET | `/api/feedback/message/{message_id}` | 查询某条回答的反馈状态 |
| 删除反馈 | DELETE | `/api/feedback/{id}` | 删除单条反馈 |
| Bug分类 | GET | `/api/bug/categories` | 获取预设分类与状态列表 |
| 上报Bug | POST | `/api/bug/report` | multipart 上报 Bug（支持附件） |
| Bug列表 | GET | `/api/bug/list` | 支持状态/分类过滤、分页 |
| Bug详情 | GET | `/api/bug/{id}` | 获取单条 Bug 详情 |
| 更新Bug状态 | PUT | `/api/bug/{id}/status` | 更新 Bug 状态 |
| Bug统计 | GET | `/api/bug/stats` | 总数、状态分布、分类分布 |
| Bug时间线 | GET | `/api/bug/timeline` | Bug 按时间倒序（管理后台用） |
| 全部时间线 | GET | `/api/admin/timeline` | Bug + 反馈合并，按时间倒序 |
| 反馈时间线 | GET | `/api/feedback/timeline` | 反馈按时间倒序（管理后台用） |
| 知识库列表 | GET | `/api/knowledge-bases` | 列出所有知识库 |
| 文档列表 | GET | `/api/knowledge-bases/{kb_id}/docs` | 指定知识库的文档 |
| 兼容上传 | POST | `/api/upload` | 仅适用旧外部知识库，本地双库和千问托管库不支持 |
| 手动检索 | POST | `/api/kb/retrieve` | 调试用：直接检索知识库片段 |
| 健康检查 | GET | `/api/health` | 服务状态 + KB API 连通性 + 反馈库 |

### 使用示例与配置

参阅 [本地检索与聊天请求](docs/RAG_API.md)、[自动路由](docs/AUTOMATIC_ENTRY.md)、[任务状态](docs/TASK_COMPLETION.md) 及 [.env.example](.env.example)。本机双库不需要旧内网令牌。请不要将真实密钥放在文档或版本控制中。

## 功能模块

### 精细化反馈与评价系统

- **多维评价机制**：每条回答下方设置"点赞"与"不喜欢"按钮
- **结构化负反馈收集**：点击"不喜欢"时弹出结构化选项（回答不准确、文档已过时、逻辑不清晰、未解决实际问题等），并预留文本框补充详细描述
- **反馈数据入库**：将用户原始提问、AI回答、评价标签、详细描述及关联的知识片段ID存入反馈数据库

### Bug 上报与管理

- **分类上报**：支持四种分类（检索问题、生成问题、模型配置问题、其他）
- **附件上传**：Bug 上报时可附带截图或日志文件（最大 20MB）
- **上下文关联**：自动关联当前会话 ID、用户问题和 AI 回答，便于追溯
- **状态管理**：Bug 状态流转（待处理 → 处理中 → 已解决 → 已关闭）
- **管理后台**：提供 `/admin` 页面，可视化查看 Bug 列表、反馈记录、会话历史，支持筛选和状态更新

## 📝 开发指南

### 代码质量

```bash
# 格式化（ruff，line-length=100）
ruff format app/
ruff check --fix app/

# 代码检查
ruff check app/

# 类型检查
pyright app/
```

### 反馈数据查看

反馈数据存储在 `./data/feedback.db`（SQLite）。

Windows 默认未安装 `sqlite3` 命令行工具，推荐使用项目自带的 Python 环境查询：

```powershell
# 查看所有反馈（最近 20 条）
.\.venv\Scripts\python.exe -c "import sqlite3,json; c=sqlite3.connect('data/feedback.db'); c.row_factory=sqlite3.Row; rows=c.execute('SELECT id,rating,feedback_tags,feedback_description,created_at FROM feedback ORDER BY created_at DESC LIMIT 20').fetchall(); print(json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=2))"

# 查看统计（点赞 / 不喜欢 数量）
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('data/feedback.db'); print(c.execute('SELECT rating, COUNT(*) FROM feedback GROUP BY rating').fetchall())"
```

若已安装 `sqlite3` 命令行工具，也可直接使用：

```bash
sqlite3 data/feedback.db "SELECT id, rating, feedback_tags, feedback_description, created_at FROM feedback ORDER BY created_at DESC LIMIT 20;"
sqlite3 data/feedback.db "SELECT rating, COUNT(*) FROM feedback GROUP BY rating;"
```

## 📄 许可证

MIT License

## 微信用户管理

升级后停止旧微信桥接及主服务，依次运行 start-windows.bat、start-weixin.bat。打开 [本机管理后台](http://localhost:9983/admin) 的「微信用户」，可查看已有账号、邀请朋友、启停受邀账号、查看请求与 Token、设置每日次数和估费上限。保留 manage-weixin.bat。请先阅读[计费范围和隐私说明](docs/WEIXIN.md#微信用户后台)。

- `start-weixin.bat` 在后台启动并释放终端，启动提示仅表示进程已创建。本人日志追加到 `data/weixin/bridge.log`，受邀账号仍使用各自日志。登录失效时运行 `start-weixin.bat --login`，扫码窗口仍会弹出。停止全部桥接用 `stop-weixin.bat`。
