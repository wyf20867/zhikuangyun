# 智矿云 · 智慧矿山安全生产与无人化运营平台

> FastAPI + SQLAlchemy 后端 + Vue3 前端 + 本地 RAG 知识库问答
> 后端 `http://127.0.0.1:8010` ｜ 前端 `http://localhost:5173` ｜ 接口前缀 `/api/v1` ｜ 在线文档 `/docs`

---

## 1. 项目简介与目标用户

围绕煤矿「安全监测 — 人员定位 — 无人化作业 — 生产调度 — 设备运维 — 规范问答」六类日常业务，提供一套可登录、可增删改查、可检索规范条文的系统。

| 角色 | 典型用户 | 关心的事 |
|---|---|---|
| `admin` 管理员 | 矿级信息主管 | 全部模块 + 用户/矿山/知识库维护 |
| `safety` 安全员 | 安全科 | 环境指标、报警处置、人员定位 |
| `dispatcher` 调度员 | 生産调度室 | 产量计划、无人化作业任务派发 |
| `maintainer` 维修工 | 机电队 | 设备台账、健康度与检修 |

---

## 2. 功能清单

| # | 模块 | 路由 | 页面 | 主要能力 | 可见角色 |
|---|---|---|---|---|---|
| 1 | 运营看板 | `/dashboard` | Dashboard.vue | 本月产量、人员、报警、设备概览与图表 | 全部 |
| 2 | 安全监测 | `/safety` | Safety.vue | 环境指标上报/增删改查、超限自动生成报警、报警处置 | admin, safety |
| 3 | 人员定位 | `/personnel` | Personnel.vue | 人员轨迹、区域分布、今日打卡 | admin, safety |
| 4 | 无人化作业 | `/operations` | Operations.vue | 任务 CRUD、类型↔设备编号强校验、2 天自动完成 | admin, dispatcher |
| 5 | 生产调度 | `/production` | Production.vue | 产量计划 CRUD、按日惰性推进、趋势统计 | admin, dispatcher |
| 6 | 设备运维 | `/devices` | Devices.vue | 设备台账 CRUD、健康度按日衰减、状态统计 | admin, maintainer |
| 7 | 规范问答助手 | `/agent` | Agent.vue | 离线/在线双模式 RAG 问答，带条文引用 | 全部 |
| 8 | 检索测试 | `/agent-search` | AgentSearch.vue | 独立检索：可调 K 与模式，展示命中片段/来源/分数，历史记录 | 全部 |
| 9 | 系统管理 | `/system` | System.vue | 矿山、用户、角色的增删改查 | admin |

### 核心业务规则（可现场演示）

- **设备编号 ↔ 作业类型强制绑定**（`app/services/operation.py`，前后端同一规则源）

  | 作业类型 | 前缀 | 示例 |
  |---|---|---|
  | 运输作业 | `YSZY-` | YSZY-001 |
  | 掘进作业 | `JJYZ-` | JJYZ-001 |
  | 巡检作业 | `XJZY-` | XJZY-001 |
  | 支护作业 | `ZHZY-` | ZHZY-001 |

  新建/编辑均校验（编辑用变更后的最终类型+编号），不符返回 400；编号留空时按「同类型最大流水 +1」自动生成。
- **超限自动生成报警**：上报瓦斯 > 1.0、一氧化碳 > 24.0、粉尘 > 4.0 时自动落一条 3 级报警。
- **惰性结算**（无定时任务，查询时按距上次结算的天数一次性补齐）：产量计划每日 +10%、设备健康度每日 -7.2%、作业任务创建满 2 天自动置为「已完成」并回填结束时间。
- **取消的任务不参与自动结算**。

---

## 3. 技术栈

**后端**：FastAPI · SQLAlchemy 2.0 · Pydantic v2 · Uvicorn · python-jose(JWT) · bcrypt · fastembed(ONNX 本地向量)

**数据与检索**：SQLite（默认，可切 MySQL）· BAAI/bge-small-zh-v1.5（512 维，本地离线推理）· 余弦相似度检索

**前端**：Vue 3 · Vite 5 · Vue Router · Pinia · Element Plus · ECharts · Axios · Day.js

---

## 4. 目录结构

```
zhikuangyun/
├── backend/
│   ├── app/
│   │   ├── main.py                入口：建表、CORS、注册 12 个路由（前缀 /api/v1）
│   │   ├── config.py              配置：读取 .env，支持环境变量覆盖
│   │   ├── database.py            引擎与会话
│   │   ├── models/                11 张表 ORM：user/mine/safety/alert/personnel/
│   │   │                          operation/production/device/spec/spec_vec/spec_doc
│   │   ├── schemas/               Pydantic 请求与响应模型
│   │   ├── routers/               12 个路由模块：auth/safety/personnel/operations/
│   │   │                          production/devices/dashboard/system/
│   │   │                          agent/agent_online/agent_vector/agent_doc
│   │   ├── services/              业务逻辑层：production/devices/operation/renumber
│   │   └── core/
│   │       ├── security.py        bcrypt 密码哈希 + JWT 签发/校验
│   │       ├── deps.py            依赖注入：get_current_user / require_roles
│   │       ├── embedding.py       bge-small-zh-v1.5 向量化（L2 归一化）
│   │       ├── vector_store.py    向量建索引/检索/删除同步
│   │       ├── chunker.py         分块：句子切分 + 贪心合并 + 重叠
│   │       └── zones.py           区域字典
│   ├── data/zhikuangyun.db        SQLite 数据库文件（首次启动生成）
│   ├── eval/                      RAG 固定评测问题集与跑分报告
│   ├── scripts/                   init_db / build_vector_index / eval_rag / refresh_data
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── views/                 10 个页面（见功能清单）
│   │   ├── api/                    axios 接口封装
│   │   ├── router/                路由 + beforeEach 鉴权与角色守卫
│   │   ├── stores/                Pinia（auth 等）
│   │   └── layouts/               MainLayout（左侧菜单按角色过滤）
│   └── package.json
├── docs/                         设计说明、迭代说明、RAG 双模式设计
├── docker-compose.yml            Docker 编排（backend / frontend）
├── start.bat / stop.bat           一键启停（Windows）
└── README.md
```

> 说明：`../.venv`（Python 环境）与 `../.model_cache`（离线向量模型）位于项目根目录且已被 `../.gitignore` 忽略；二者路径被 `start.bat`、`../docker-compose.yml`、`../backend/app/core/embedding.py` 引用，请勿移动或删除。

---

## 5. 快速开始

### 5.1 环境要求

- Python 3.9+（推荐 3.10 以上；`start.bat` 会自动探测可用的解释器）
- Node.js 18+（Vite 5 要求）
- 首次建向量索引需联网下载模型约 90 MB（之后完全离线）

### 5.2 安装依赖

```bash
# 后端
cd backend
pip install -r requirements.txt

# 前端
cd frontend
npm install
```

### 5.3 配置

```bash
cd backend
copy .env.example .env     # Windows：copy；Linux/macOS：cp .env.example .env
```

`.env` 关键项：

| 变量 | 说明 | 默认 |
|---|---|---|
| `DATABASE_URL` | 数据库连接；切 MySQL 改此行 | `sqlite:///./data/zhikuangyun.db` |
| `JWT_SECRET_KEY` | JWT 签名密钥 | **必须自行更换** |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | 访问令牌有效期 | 1440（24 小时） |
| `APP_HOST` / `APP_PORT` | 监听地址与端口 | `0.0.0.0` / `8010` |
| `CORS_ORIGINS` | 允许的前端源，逗号分隔 | `http://localhost:5173,...` |

> 🔒 **安全提醒**：`config.py` 中的 JWT 密钥默认值仅供本地演示，**部署前必须通过 `.env` 覆盖为高强度随机值**（`python -c "import secrets;print(secrets.token_urlsafe(32))"`）。`.env` 不要提交进仓库。

### 5.4 初始化数据库

```bash
cd backend
python scripts/init_db.py
```

脚本会创建表并写入演示数据（1 座矿山、4 个账号、32 条规范条文，以及若干指标/人员/设备/产量/任务记录）。**幂等**：已有数据时跳过，不会重复写入。

### 5.5 启动

**方式一：一键启动（推荐）**

双击项目根目录 `start.bat`：自动探测 Python → 释放 8010/5173 端口 → 首次运行自动建库 → 启动后端与前端 → 健康检查 → 打开浏览器。停止请双击 `stop.bat`。

**方式二：手动启动**

```bash
# 终端 1：后端
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# 终端 2：前端
cd frontend
npm run dev
```

访问 <http://localhost:5173>；接口文档 <http://127.0.0.1:8010/docs>。

### 5.6 构建前端产物（可选）

```bash
cd frontend && npm run build     # 输出到 frontend/dist
```

---

## 6. 演示账号

初始化脚本内置的测试账号（**仅用于演示与验收，部署到任何非本地环境前必须改密**）：

| 账号 | 密码 | 角色 | 可进入 |
|---|---|---|---|
| `admin` | `admin123` | 管理员 | 全部模块 + 系统管理 |
| `safety` | `safety123` | 安全员 | 看板、安全监测、人员定位、问答 |
| `dispatcher` | `disp123` | 调度员 | 看板、无人化作业、生产调度、问答 |
| `maintainer` | `maint123` | 维修工 | 看板、设备运维、问答 |

数据来源：`scripts/init_db.py` 种子数据（演示用，非真实生产数据）；规范条文取自《煤矿安全规程》等公开规程的节选，见 `app/data/spec_seed.py`。

---

## 7. RAG 知识库使用

### 7.1 建立向量索引

```bash
cd backend
python scripts/build_vector_index.py     # 首次会下载 bge-small-zh-v1.5（约 90 MB）
python scripts/eval_rag.py               # 跑固定问题集并生成评估报告
```

索引状态可在问答助手页右侧面板或 `GET /api/v1/agent/vector/status` 查看。

### 7.2 导入资料

问答助手页 → 「资料管理（RAG）」→ 上传 `.txt` / `.md` / `.markdown` / `.pdf` / `.docx` / `.doc`。导入后自动完成「读取 → 分块 → 向量化 → 建索引」，可查看分块内容、重建索引、删除（删除会同步清除该资料的向量，失效内容不再被召回）。PDF / Word 分别用 PyMuPDF / python-docx 抽取纯文本后走同一分块流程。

### 7.3 独立检索

`/agent-search` 页：输入问题 → 选模式（融合/语义/关键词）→ 调 K（1~10）→ 查看命中片段、来源与三路分数，支持历史记录回填重跑。**只检索不生成**，用于区分「检索问题」与「生成问题」。

### 7.4 评测记录

- 问题集：`../backend/eval/rag_eval_set.json`
- 报告：`../backend/eval/rag_eval_report.md`（10 题：6 直接 + 2 同义改写 + 2 资料外，含检索命中率、有依据回答比例、三种模式对比）

### 7.5 向量化与向量存储（设计说明）

**做了向量化，且为本地离线**：使用 `BAAI/bge-small-zh-v1.5`（512 维 float32，约 90 MB），由 `fastembed` 做 ONNX 推理，不依赖 PyTorch、不调用任何外部接口。

**何时向量化**：
- 条文：全量重建 `POST /api/v1/agent/reindex`；新增条文即时建向量（无需手动全量重建）；改/删同步。
- 上传资料：导入后自动「读取 → 分块 → 向量化 → 建索引」，删除资料同步清除其向量。

**向量库去哪了（关键：没有独立向量数据库）**：本项目未使用 FAISS / Milvus / Qdrant 等向量引擎，向量直接以 **float32 二进制（BLOB）字段存放在同一个关系型数据库里**：

| 内容 | 表 | 字段 |
|---|---|---|
| 条文向量 | `t_spec_article_vec` | `vec`（BLOB，512×4 字节）+ `article_id` / `model` / `dim` |
| 上传资料片段向量 | `t_spec_chunk_vec` | `vec`（BLOB） |

检索时从库读出全部向量，在内存用 numpy 计算余弦相似度（`core/vector_store.cosine_matrix`）。**业务数据与向量同在一个数据库文件内**。

**具体位置**：
- 默认 SQLite：`../backend/data/zhikuangyun.db`（业务数据 + 向量 BLOB 均在其中；已被 `../.gitignore` 忽略，不进仓库）。
- 也可切 MySQL：改 `DATABASE_URL` 即可，向量仍以 BLOB 存储。
- 模型权重（造向量的工具，非向量本身）：`D:\zhikuangyun\.model_cache\fastembed\`（约 90 MB，gitignored，首次运行自动下载）。

> 设计取舍：极致简单、完全离线、零额外服务，适合答辩规模；数据量增长到千万级时需替换为专业向量库（见「已知限制」第 1 点）。

### 7.6 RAG 设计选型说明（为什么这样设计）

**① 为什么用 SQLite + numpy，而不用 FAISS / Milvus？**
- **规模匹配**：当前 32 条条文 + 30 份资料共约 1000 个片段，全表载入内存算余弦在毫秒级；FAISS 的近似最近邻（ANN）优势在**百万级**才显现，本项目用不上。
- **零额外依赖、装得最稳**：FAISS 是带原生编译的库，在 Windows / 矿区内网易踩坑；SQLite + numpy 本就在技术栈内，离线环境一定能跑。
- **向量与业务同库同事务**：向量以 BLOB 存进同一 SQLite 文件，新增/删除条文与向量在一个事务内同步，避免"向量库与业务库对不上"的经典坑。
- **可调试可核查**：向量就在表里，能 `SELECT`、能 `JOIN` 业务字段、能看分数，排查"为什么召回这条"一目了然。
- **升级路径**：万级规模后切 `pgvector` / `FAISS` 即可（见「已知限制」第 1 点）。

**①-补 语料大了以后怎么压住耗时：`core/search_cache`**
- 片段从十几块涨到近千块后，每次检索都重做「读全量分块 + 逐块分词 + 逐行反序列化向量」，单次检索从 40ms 涨到 180ms，全套评估（每题 4 次检索）从 1 秒涨到 15.6 秒。
- 现在把这些一次性开销摊到「语料变化时」：文本、分词结果、`(N,512)` 连续向量矩阵各存一份进程内快照，检索只剩集合求交 + 一次矩阵乘。
- 一致性靠**数据库签名校验**（各表行数 / id 摘要 / 正文总字数合计）：上传、删除、重建索引、改条文都会让签名变化并自动重建，不依赖调用方记得清缓存；向量写入路径另有显式 `invalidate()` 兜底。
- 实测：单次检索 184ms → **7.8ms**；21 题全套评估 15.6s → **0.41s**（检索命中率、有据率、机器规则结果与优化前逐题一致）。

**② 为什么是句子感知分块，而非字数硬切、也非 embedding 语义分块？**
- 先按句末标点（`。！？；`）切句（**保证不断句、语义完整**），再贪心合并到 ≤300 字（bge 最佳输入 ≤512 token），相邻片段留 60 字重叠（保跨边界关键句仍能召回）。
- **不做 embedding 语义切分**：规程文本条款结构强，句子本身就是最小语义单元；语义切分（embedding 检测主题转折）计算成本高、收益小、还引入不稳定。更贴合的增强是"按条/款结构化切分"（可选扩展）。

**③ 为什么用混合检索（hybrid = 语义 0.55 + 关键词 0.45）？**
- 纯向量检索擅长同义改写但易漏精确条号/术语；纯关键词反之。
- hybrid 兼顾两者：同义改写可召回、精确条号可命中；权重 0.55/0.45 与语义阈值 0.30 由评测题集调参确定。
- 一处内核 `run_search` 被**离线问答 / 检索测试 / 在线问答 / RAG 测评**四路共用，调参所见即所得。

### 7.7 迭代说明（项目一 → 项目二）

**项目一（已保留的基础能力）**：FastAPI 业务系统——安全监测/人员定位/无人化作业/生产调度/设备运维/系统管理六模块 CRUD、分页筛选、JWT 认证 + bcrypt 密码哈希、业务约束（设备编号前缀规则、报警阈值联动）。

**项目二新增（相对项目一）**：
- **资料入库**：支持 `.txt/.md/.markdown/.pdf/.docx/.doc`，空文件/超限/不支持格式均有 400 反馈；
- **分块与向量化**：句子感知分块（300 字 + 60 重叠）+ 本地离线向量化（`bge-small-zh-v1.5`，fastembed ONNX，不联网）；
- **向量存储**：以 BLOB 存入同一 SQLite 库（条文 `t_spec_article_vec` / 资料 `t_spec_chunk_vec`）；
- **独立检索**：`/agent-search` 可调 K / 模式 / 权重 / 阈值，返回 Top-K + 来源 + 分数；
- **双模式问答**：离线（模板）+ 在线（SSE 流式），均返回可核查引用（条号/原文/分数/来源）；
- **评测闭环**：固定题集 14 题 + 11 条机器规则（R1–R11）+ 对比视图 + 报告导出。

**修改原因及对上一版本的影响**：RAG 作为独立 `/agent` 路由组接入，不影响原有业务；向量与业务同库，新增条文即时建向量、删除资料同步清向量（R-08），保证"调参/增删"对检索结果即时生效。

### 7.8 AI 智能体（项目三：Agent 工具调用）

**RAG + Agent 已整合为一条链路**：对话页不再提供「智能问答 / AI 智能体」二选一，只有一个入口，固定走 `POST /agent/ask-agent`。RAG 知识检索是模型可自主调用的工具之一（`knowledge_search`），与业务查询、安全态势、天气查询在同一条 ReAct 链路里多步串联；模型服务不可用时自动降级为本地混合检索，用户无需切换引擎、会话历史也不再分桶。

**架构与数据流**（一次提问）：
```
用户提问 → SSE 流式请求 /agent/ask-agent
  → ReAct 循环（最多 5 轮）：
      Qwen(tools=[knowledge_search, business_query, weather_query, safety_summary], tool_choice=auto)
      ├─ 模型给出 tool_calls → call_tool() 真实执行 → 结果回灌 role=tool 消息 → 下一轮
      ├─ 模型不再调用 → 最终回答按 SSE 分块推送
      └─ 模型服务不可用 → 自动降级本地混合检索（RAG 兜底），仍在同一条会话内
  → 落库：AgentRun（工具调用链 JSON）+ QaLog(source="agent")
```

**四个真实工具**（`app/core/tools.py`）：
| 工具 | 作用 | 复用 |
|---|---|---|
| `knowledge_search` | **RAG 检索**规范条文与上传资料片段，回答的引用来源 | `search_all` + `to_citation` |
| `business_query` | 查实时业务数据（未处理报警/最新监测指标/产量计划/井下人员），按角色矿山隔离 | `effective_mine` + ORM |
| `weather_query` | 查城市实时天气（户外作业条件判断） | Open-Meteo 公共接口 |
| `safety_summary` | **业务域综合快照**：未处理报警分级统计、距上次严重报警天数、关键监测指标、产量完成率 | ORM 聚合 |

> **RAG 与 Agent 的整合点**：`knowledge_search` 就是把 RAG 检索能力封装成一个可被模型自主调用的工具，因此「项目三：RAG + Agent」在此合并为同一条链路——模型根据问题自主决定何时检索规范、何时查业务库、何时看整体态势，必要时多轮串联（如"当前瓦斯报警该按哪条规程处置"→ 先 `business_query` 取报警、再 `knowledge_search` 取处置条文、最后综合作答）。

**运行可观察性（LangSmith，对应验收 A-07 / 10 分）**：
- 每个工具函数用 `@observe` 装饰（`app/core/observ.py`），有 `LANGSMITH_API_KEY` 时自动把「工具名 / 入参 / 返回内容 / 耗时 / 成功·失败」上报到 LangSmith 项目（默认 `智矿云-Agent`）；
- 未配置 Key 时自动降级为空装饰器，**不影响任何业务与离线运行**；`args_to_ignore` 已屏蔽 `db`/`user` 等不可序列化对象；
- 配置方式：在 `.env` 或 Docker 环境设置
  ```
  LANGSMITH_API_KEY=lsv2_xxx
  LANGSMITH_PROJECT=智矿云-Agent   # 可选，默认即此
  ```
  Docker 版已透传这两个变量（`../docker-compose.yml`）。

**对标验收项 A-01~A-08**：
- A-01 至少两个真实工具（实际 4 个，含 RAG 检索与业务查询两类不同用途）；A-02 模型自主选工具与参数（`tool_choice=auto`）；
- A-03 多步依赖调用（如"当前瓦斯报警该按哪条规程处置"→ 先查业务数据、再检索条文、再综合作答）；
- A-04 工具内 `effective_mine` 数据隔离；A-05 `MAX_TOOL_ROUNDS=5` 防死循环；
- A-06 工具异常转错误文本回灌模型，接口不 500；A-07 `t_agent_run` 落完整工具调用链（`GET /agent/agent-runs` 可查）+ LangSmith 运行链路；
- A-08 离线/在线问答代码零改动，智能体为独立路由 `routers/agent_agent.py`。

**已知限制**：依赖 `DASHSCOPE_API_KEY`（与在线模式相同）；多轮调用比单轮慢（实测一次 4 工具调用约 60s）；`business_query` 查询条数与轮数均设上限保护上下文长度。

---

## 8. 接口概览

统一前缀 `/api/v1`，分组如下（完整参数见 `/docs`）：

| 分组 | 主要接口 |
|---|---|
| `/auth` | 登录、刷新令牌、当前用户信息 |
| `/dashboard` | 运营总览（本月产量、人员、报警、设备） |
| `/safety` | 指标上报、指标 CRUD、报警 CRUD 与处置 |
| `/personnel` | 人员轨迹、区域分布、今日打卡 |
| `/operations` | 作业任务 CRUD、状态推进 |
| `/production` | 产量计划 CRUD、统计、趋势 |
| `/devices` | 设备 CRUD、健康度 |
| `/system` | 矿山管理、用户管理 |
| `/agent` | 离线问答、常用问题、分类、历史 |
| `/agent/online` | 在线大模型问答（SSE 流式） |
| `/agent/vector` | 向量索引状态与重建 |
| `/agent/doc` | 资料上传、列表、分块、索引、删除 |

鉴权：除登录外均需 `Authorization: Bearer <access_token>`；`require_roles(...)` 在路由层做角色校验。

---

## 9. 验收对照（便于自查/答辩定位）

| 要求 | 实现位置 |
|---|---|
| 业务实体 CRUD / 分页筛选 | 各 `routers/*.py` 列表接口（`page` / `page_size` + 业务筛选） |
| 数据持久化 | SQLAlchemy + SQLite 文件，重启后保留 |
| 请求校验 | `schemas/` Pydantic 模型 + 业务层校验 |
| 业务约束 | `services/operation.py` 设备编号前缀规则；报警阈值联动 |
| 认证与受保护接口 | `core/security.py`（bcrypt + JWT）、`core/deps.py` |
| 分层与配置 | routers / services / models / schemas 四层；`config.py` 读 `.env` |
| R-01 文档格式校验 | `routers/agent_doc.py` 的 `_read_upload` |
| R-02 分块 | `core/chunker.py`（句子切分 + 贪心合并 + 重叠，参数可调可查看） |
| R-03 向量与来源 | `core/embedding.py` + `core/vector_store.py`，引用带 `doc_name`/`article_no`/`chunk_index` |
| R-04 独立检索 | `GET/POST /api/v1/agent/.../search` + `/agent-search` 页（K、模式可调） |
| R-05 检索结果作上下文 | `routers/agent_online.py` 的 `_retrieve_context` 与 prompt 拼装 |
| R-06 引用来源 | `vector_store.to_citation()`，前端可点击回溯原文 |
| R-07 资料不足不伪造 | `routers/agent.py` 低分档直接返回「未检索到可靠依据」且不展示弱匹配引用 |
| R-08 索引同步 | `vector_store.delete_doc_vecs()` / `reindex_chunks()` |
| R-09 固定评测集 | `../backend/eval` |

> **RAG 一致性说明**：离线问答与在线问答**均返回可核查引用**（条号 / 原文 / 分数 / 来源类型，前端可点击回溯）；离线问答复用与「检索测试」「RAG 评估」**相同的混合检索内核**（`routers/agent_doc.run_search`），覆盖内置条文与上传资料，三处召回一致；**新增条文经 `POST /api/v1/agent/articles` 后即时建立向量索引**，无需手动全量重建。
>
> **「检索测试」与「RAG 测评」的关系（不冲突，互补）**：两者共用同一混合检索内核，结果天然一致。「检索测试」是**定性探索**工具（自由输入问题、调 K/模式，肉眼看召回与分数，用于调参排查）；「RAG 测评」是**定量考核**工具（固定题集 + 11 条机器规则 R1–R11，一键运行得出命中率/有依据率/规则通过率，可 A/B 对比、导出报告）。一个给"人手感"，一个给"指标"，彼此印证而非重复。

> 📄 RAG 双模式（离线 + 在线 SSE）的完整设计说明见本项目 `docs/施工规范问答助手—离线+在线双模式(RAG).md`。

---

## 10. 已知限制

1. **向量检索为全表内存扫描**：每次检索把所有向量载入内存做余弦计算（`vector_store.load_matrix`）。当前规模（32 条条文 + 少量上传片段）无压力，数据量增长后需换成专业向量库（FAISS / Milvus / pgvector）。
2. **默认 SQLite**：写入并发能力有限；生产建议改 `DATABASE_URL` 切 MySQL。
3. **`POST /api/v1/safety/report` 已补鉴权**：现需 `admin` / `safety` 角色（依赖 `_guard`），非 admin 写入的监测/报警数据强制归属到其所属矿山（见第 4 条）。
4. **矿山级数据隔离已启用**：所有业务列表 / 看板接口通过 `core/deps.effective_mine(user, requested)` 强制——`admin` 可指定 `mine_id`（为空看全部），**非 admin 忽略传入的 `mine_id`、只看自身所属矿山**；创建类接口同样把数据归属到当前用户矿山。控制台未做跨矿山越权读取。
5. **演示条文为节选（32 条）**，覆盖面有限，资料外问题会明确提示未检索到。
6. **自动化测试**：`../backend/tests` 下已有 pytest 用例（认证鉴权、评估用例播种、矿山级隔离回归），在 `backend` 目录运行 `pytest -q`；另保留 `scripts/eval_rag.py` 做 RAG 跑分。
7. **在线问答模式**需自备大模型服务与密钥，密钥只放 `.env`、不进仓库；无密钥时可用离线模式完整演示。
8. **惰性结算**意味着状态推进发生在查询时：长期不访问的任务不会自动完成，直到下次有人查询列表。
9. **「智能体 / Agent」命名说明**：`/agent` 路由组历史上是纯 RAG 问答助手；现在对话页已把 RAG 与 Agent **整合为一条链路**（单一入口，`POST /agent/ask-agent`），工具集含 RAG 检索 `knowledge_search`、业务查询 `business_query`、天气 `weather_query` 与安全态势 `safety_summary`，模型自主选工具、多步推理，模型不可用时自动降级本地检索。答辩时按「一条链路 + 工具调用 + 多步执行」演示项目三能力。会话历史按账号隔离、单一桶存储；知识库概览展示内置规范条文总数（32 条）与上传资料数（3 份）两个口径。
10. **部署**：提供 `Dockerfile`（后端）、`../frontend/Dockerfile` + `nginx.docker.conf`（前端）、`../docker-compose.yml`（编排前后端，前端经 `/api` 反代到后端）。本地仍可用 `start.bat` / `stop.bat` 一键启停。

---

## 11. 常见问题

| 现象 | 处理 |
|---|---|
| 端口 8010/5173 被占用 | `start.bat` 会自动释放；或手动改 `.env` 的 `APP_PORT`、`vite.config.js` 的端口 |
| 首次检索很慢 | 首次需加载/下载 bge 模型（约 90 MB），之后常驻内存 |
| 登录后立刻掉线 | 检查 `JWT_SECRET_KEY` 是否变更后未重启；令牌默认 24 小时有效 |
| 数据库想重来 | 删除 `../backend/data/zhikuangyun.db` 后重跑 `python scripts/init_db.py` |
| 前端改了没生效 | 确认 Vite 开发服务器在运行；生产模式需 `npm run build` |
