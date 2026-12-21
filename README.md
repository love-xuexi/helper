# 知识中台提效助手

> 基于知识库 API 的智能问答系统，支持 RAG 检索、引用来源标注、反馈评价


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


> 下方原有配置和接口说明部分仍描述旧版内网知识库，本地模式以顶部双知识库说明为准；尚未迁移的上传接口请勿使用。

## ✨ 核心特性

- 🤖 **智能问答** - 调用知识库 API 完成混合语义检索，LLM 基于检索结果生成回答
- 📎 **引用标注** - 检索命中时附带引用来源（文档名称、片段ID、相似度），可溯源核实，减少幻觉
- 👍 **反馈评价** - 点赞/不喜欢按钮 + 结构化负反馈收集（回答不准确、文档已过时等），反馈数据入库
- 🐞 **Bug 上报** - 支持分类上报 Bug（检索问题/生成问题/模型配置问题/其他），可上传附件，关联会话上下文
- 📊 **管理后台** - 可视化管理页面，查看 Bug 列表、反馈记录、会话历史，支持 Bug 状态管理
- 💬 **多轮对话** - 保留最近 3-5 轮上下文，支持多轮问答
- 📚 **知识库管理** - 列出知识库、查看文档列表、上传文档（支持 PDF/Word/Excel/图片等）
- 🌐 **现代界面** - 参考 ChatGPT/Claude 风格，简洁好用

## 🏗️ 架构说明

```
用户提问
  ↓
[知识库 API] → 检索相关片段（混合语义检索 + 重排，由知识库平台完成）
  ↓
[上下文构建] → 格式化为带编号的参考资料
  ↓
[LLM] → 基于上下文生成回答，内联标注 [1][2] 引用编号
  ↓
返回 答案 + 引用来源 + message_id
  ↓
用户可点赞/不喜欢 → 反馈数据存入 SQLite
```

**与旧版区别**：不再需要本地 Milvus 向量库、Embedding 服务、Rerank 服务，本地模式在应用内运行向量检索。

## 🚀 快速开始

### 环境要求
- Python 3.11、3.12 或 3.13
- Chat LLM API Key（DeepSeek / OpenAI / Qwen 等兼容接口）
- 内网知识库 API 可达（默认地址已配置）

### 安装和启动（Windows）

```powershell
# 1. 克隆项目并进入目录
cd helper

# 2. 编辑配置文件
notepad .env
# 填入 CHAT_API_KEY 等配置（参考 .env.example）

# 3. 一键启动
.\start-windows.bat

# 4. 停止服务
.\stop-windows.bat
```

### 访问服务
- **Web 界面**: http://localhost:9983
- **管理后台**: http://localhost:9983/admin
- **API 文档**: http://localhost:9983/docs

> 默认端口 `9983`（见 `app/config.py` 的 `port` 与 `.env` 的 `PORT`）。启动脚本会自动检查该端口的健康状态。如需修改端口，改 `PORT` 即可，无需改动脚本。

## 📡 API 接口

### 核心接口

| 功能 | 方法 | 路径 | 说明 |
|------|------|------|------|
| 流式对话 | POST | `/api/chat_stream` | SSE 流式输出，含引用来源 |
| 快速对话 | POST | `/api/chat` | 一次性返回答案 + 引用 |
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
| 上传文档 | POST | `/api/upload` | multipart 上传文档到知识库 |
| 手动检索 | POST | `/api/kb/retrieve` | 调试用：直接检索知识库片段 |
| 健康检查 | GET | `/api/health` | 服务状态 + KB API 连通性 + 反馈库 |

### 使用示例

> 对话接口请求体字段使用 camelCase 别名：`Id`（会话 ID）、`Question`（用户问题）。
> 反馈接口字段：`sessionId`、`messageId`、`rating`（`like`/`dislike`）、`feedbackTags`、`feedbackDescription`、`chunkIds`。

```bash
# 流式对话
curl -X POST "http://localhost:9983/api/chat_stream" \
  -H "Content-Type: application/json" \
  -d '{"Id":"session-123","Question":"寿险投保规则是什么？"}' \
  --no-buffer

# 上传文档到知识库（multipart）
curl -X POST "http://localhost:9983/api/upload" \
  -F "file=@docs/policy.pdf" \
  -F "kbId=your-kb-id"

# 提交反馈
curl -X POST "http://localhost:9983/api/feedback" \
  -H "Content-Type: application/json" \
  -d '{
    "sessionId":"session-123",
    "messageId":"msg-456",
    "rating":"dislike",
    "feedbackTags":["回答不准确"],
    "feedbackDescription":"回答中提到的体检标准和实际不符",
    "chunkIds":["859cffd18e948c98"]
  }'

# 上报 Bug（支持附件）
curl -X POST "http://localhost:9983/api/bug/report" \
  -F "reporter=张三" \
  -F "category=检索问题" \
  -F "title=搜索结果不相关" \
  -F "content=查询寿险投保规则时返回了无关文档" \
  -F "session_id=session-123" \
  -F "attachment=@screenshot.png"

# 更新 Bug 状态
curl -X PUT "http://localhost:9983/api/bug/1/status?status=已解决"
```

## ⚙️ 配置说明

通过 `.env` 文件配置（参考 `.env.example`）：

### 必填配置

```bash
# Chat LLM 配置（用于生成回答）
CHAT_PROVIDER=deepseek
CHAT_API_KEY=sk-your-api-key
CHAT_BASE_URL=https://api.deepseek.com/v1
CHAT_MODEL=deepseek-chat

# 知识库 API 配置（内网地址，默认已填好）
KB_RETRIEVAL_BASE_URL=http://10.8.192.79:5353
KB_MANAGEMENT_BASE_URL=http://10.8.192.79:5354
KB_FAQ_BASE_URL=http://10.8.192.79:6000
KB_API_TOKEN=kbmp-i94DZSu3_pUMxcA0seYAe-Hcod3_EJRf
KB_BOTCODE=25d4c12e46834cc39bc211b84a9b2462
```

### 可选配置

```bash
# 知识库检索参数
# 默认检索的知识库 ID 列表（逗号分隔，留空则使用 botcode 关联的默认库）
KB_DEFAULT_KB_IDS=
# 检索返回的片段数量上限
KB_TOP_K=5
# 检索相似度阈值（低于此值的片段将被过滤）
KB_SIMILARITY_THRESHOLD=0.3
# KB API 请求超时（秒）
KB_TIMEOUT_SECONDS=30
# FAQ 检索用 botcode 与渠道
KB_FAQ_BOTCODE=a2a45e52569f48ac9a2a2ca1d1e2718c
KB_FAQ_CHANNEL=1

# 反馈数据库路径（SQLite）

FEEDBACK_DB_PATH=./data/feedback.db

# 可选：反馈数据外部推送 API（留空则仅本地存储）

FEEDBACK_EXTERNAL_API_URL=

FEEDBACK_EXTERNAL_API_TOKEN=


# Bug 数据库路径（SQLite）

BUG_DB_PATH=./data/bug.db

# Bug 附件存储目录

BUG_UPLOAD_DIR=./data/uploads

# 会话持久化（memory 或 postgres）
SESSION_CHECKPOINT_BACKEND=memory
# 会话元数据 + 消息记录的 SQLite 路径（memory 后端使用，重启后保留）
SESSION_DB_PATH=./data/chat_sessions.db
# 当后端为 postgres 时使用
POSTGRES_DSN=postgresql://superbiz:superbiz_dev@localhost:5432/super_biz_agent
POSTGRES_CONNECT_TIMEOUT_SECONDS=10
```

> 旧的 Milvus / Embedding / Rerank / 分块配置（`MILVUS_*`、`EMBEDDING_*`、`RERANK_*`、`CHUNK_*`）已不再使用，仅在 `.env.example` 中保留以便兼容，可忽略。

## 📁 项目结构

```
helper/
├── app/                                # 应用核心
│   ├── main.py                         # FastAPI 应用入口
│   ├── config.py                       # 配置管理
│   ├── api/                            # API 路由层
│   │   ├── chat.py                     # 对话接口（RAG + 引用 + 会话历史）
│   │   ├── feedback.py                 # 反馈评价接口
│   │   ├── bug.py                      # Bug 上报接口
│   │   ├── file.py                     # 文件上传 + 知识库管理
│   │   ├── admin.py                    # 管理后台聚合接口（时间线）
│   │   ├── health.py                   # 健康检查
│   │   └── aiops.py                    # AIOps（预留）
│   ├── services/                       # 业务服务层
│   │   ├── kb_api_client.py            # 知识库 API 客户端
│   │   ├── rag_agent_service.py        # RAG 问答服务（检索 + 生成）
│   │   ├── feedback_service.py         # 反馈评价服务（SQLite）
│   │   └── bug_service.py              # Bug 上报服务（SQLite + 附件）
│   ├── models/                         # 数据模型
│   ├── core/                           # 核心组件
│   │   ├── llm_factory.py              # LLM 工厂
│   │   └── session_persistence.py      # 会话持久化（SQLite + Checkpointer）
│   └── tools/                           # 工具模块
├── static/                             # Web 前端
│   ├── index.html                      # 主页面
│   ├── admin.html                      # 管理后台页面
│   ├── app.js                          # 前端逻辑
│   └── styles.css                      # 样式表
├── data/                               # 数据目录（反馈数据库）
│   ├── feedback.db                    # 反馈评价数据库（SQLite）
│   ├── bug.db                         # Bug 上报数据库（SQLite）
│   ├── chat_sessions.db               # 会话历史数据库（SQLite）
│   └── uploads/                       # Bug 附件存储目录
├── .env                                # 环境变量配置
├── .env.example                        # 环境变量模板
├── start-windows.bat                   # Windows 启动脚本
├── stop-windows.bat                    # Windows 停止脚本
└── pyproject.toml                      # 项目配置
```

## 🎯 功能模块

### 1. 智能问答与多模态检索

- **混合语义检索**：默认使用向量与关键词检索，通过 RRF 合并候选，取前 5 条，预留重排接口
- **多源异构解析**：托管知识库平台支持 PDF、Word、Excel、图片等多种格式
- **上下文管理**：保留最近 3-5 轮对话历史，支持多轮问答
- **结构化答案生成**：AI 基于检索文档生成回答，强制要求附带引用来源 [1][2]，未命中时允许通用回答

### 2. 精细化反馈与评价系统

- **多维评价机制**：每条回答下方设置"点赞"与"不喜欢"按钮
- **结构化负反馈收集**：点击"不喜欢"时弹出结构化选项（回答不准确、文档已过时、逻辑不清晰、未解决实际问题等），并预留文本框补充详细描述
- **反馈数据入库**：将用户原始提问、AI回答、评价标签、详细描述及关联的知识片段ID存入反馈数据库

### 2.5 Bug 上报与管理

- **分类上报**：支持四种分类（检索问题、生成问题、模型配置问题、其他）
- **附件上传**：Bug 上报时可附带截图或日志文件（最大 20MB）
- **上下文关联**：自动关联当前会话 ID、用户问题和 AI 回答，便于追溯
- **状态管理**：Bug 状态流转（待处理 → 处理中 → 已解决 → 已关闭）
- **管理后台**：提供 `/admin` 页面，可视化查看 Bug 列表、反馈记录、会话历史，支持筛选和状态更新

### 3. 知识库自进化（预留，后续实现）

- 优质问答自动沉淀
- 知识盲区与纠错预警
- 黄金测试集自动化评估

### 4. 运维助手进阶（预留，最终形态）

- NL2SQL / 工具调用（Function Calling）
- 智能运维建议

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
