# 智矿云 · 智慧矿山安全生产与无人化运营平台

> FastAPI + SQLAlchemy 后端 + Vue3 前端 + 本地 RAG 知识库 + 工具调用型 Agent
> 后端 `http://127.0.0.1:8010` ｜ 前端 `http://localhost:5173` ｜ 接口前缀 `/api/v1` ｜ 在线文档 `/docs`

---

## 1. 项目简介与目标用户

围绕煤矿「安全监测 — 人员定位 — 无人化作业 — 生产调度 — 设备运维 — 规范问答」六类日常业务，提供一套可登录、可增删改查、可检索规范条文、可由 AI 智能体调用工具完成多步任务的系统。

| 角色 | 典型用户 | 关心的事 |
|---|---|---|
| `admin` 管理员 | 矿级信息主管 | 全部模块 + 用户/矿山/知识库维护 |
| `safety` 安全员 | 安全科 | 环境指标、报警处置、人员定位 |
| `dispatcher` 调度员 | 生产调度室 | 产量计划、无人化作业任务派发 |
| `maintainer` 维修工 | 机电队 | 设备台账、健康度与检修 |

---

## 2. 功能清单

| # | 模块 | 路由 | 页面 | 主要能力 | 可见角色 |
|---|---|---|---|---|---|
| 1 | 运营看板 | `/dashboard` | Dashboard.vue | 本月产量、人员、报警、设备概览与图表 | 全部 |
| 2 | 安全监测 | `/safety` | Safety.vue | 环境指标上报/增删改查、超限自动生成报警、报警处置、**每日自动刷新 + 3000 条上限** | admin, safety |
| 3 | 人员定位 | `/personnel` | Personnel.vue | 人员轨迹、区域分布、今日打卡 | admin, safety |
| 4 | 无人化作业 | `/operations` | Operations.vue | 任务 CRUD、类型↔设备编号强校验、2 天自动完成 | admin, dispatcher |
| 5 | 生产调度 | `/production` | Production.vue | 产量计划 CRUD、按日惰性推进、趋势统计 | admin, dispatcher |
| 6 | 设备运维 | `/devices` | Devices.vue | 设备台账 CRUD、健康度按日衰减、状态统计 | admin, maintainer |
| 7 | 规范问答助手 | `/agent` | Agent.vue | RAG + Agent 统一链路：模型自主调用 6 个工具、多步推理、引用与工具轨迹；回答按「结论 / 依据 / 提示」三段式呈现，工具明细可折叠；会话历史服务端持久化（换设备不丢失） | 全部 |
| 8 | 多智能体协同研判 | `/multi-agent` | MultiAgent.vue | 协调 + 专业子 Agent + 审核的多角色协同：共享事实板、并行子任务、汇总审核，全过程可视化 | 全部 |
| 9 | 检索与评估 | `/agent-eval` | AgentSearch.vue | 独立检索（可调 K / 模式 / 权重）+ 固定题集跑分、规则矩阵、对比视图 | admin |
| 10 | 系统管理 | `/system` | System.vue | 矿山、用户、角色的增删改查 | admin |

其余页面：文档列表 `/agent-docs`、模型服务 `/models`、智能体编排 `/orchestration`、MCP 协议服务 `/mcp`（仅 admin 可见后三者）。智能体编排页提供两种方式：**表单配置**控制在线问答的检索条数、温度与提示词等全局参数；**画布编排**（`FlowDesigner.vue`）是可拖拽、可连线的 DAG 编辑器，内置「接收问题 / 知识检索 / 工具调用 / 条件分支 / 大模型回答 / 输出答案」6 类节点，支持多方案保存与启用、结构校验、按拓扑序**真实执行**并逐步回放轨迹（含 true/false 分支）；试运行独立展示，不改变 `/agent/ask-agent` 默认链路。该页另有「七大智能体架构 · 选型对照」展示区：Single Agent、ReAct、Plan & Execute、Orchestrator + Workers、Router + Skills、Blackboard、Graph / Workflow，逐一标注本项目「已落地 / 部分借鉴 / 未采用」与代码证据，用于架构选型讲解。操作日志已并入「系统管理」页的第三个 Tab（排在「矿山管理」之后），侧边栏不再单列入入口，`/logs` 仍可直接访问。

> 智能体运行记录不设独立页面：每次问答的完整轨迹仍写入 `t_agent_run`，可通过 `GET /api/v1/agent/agent-runs` 按用户隔离查询；问答操作在「操作日志」中可查。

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
- **惰性结算**（除安全监测每日刷新外不依赖定时任务，查询时按距上次结算的天数一次性补齐）：产量计划每日 +10%、设备健康度按「设备 id + 日期」为随机种子每日下降 **8.00%~10.00 个百分点**（同日多次查询稳定）、作业任务创建满 2 天自动置为「已完成」并回填结束时间。
- **设备健康度循环**（`app/services/devices.py` 的 `apply_health()`）：健康度 ≤ 40% 判「停机」；停机后次日健康度置 0 作为等待日，再次日恢复 100% 并继续逐日衰减；状态阈值 ≥70% 正常、≤40% 停机、其余告警。健康度与状态不接受人工设置，统一由结算函数维护。
- **取消的任务不参与自动结算**。

### 安全监测数据：每日自动刷新与容量上限

`t_safety_metric` 由后台守护线程（`app/services/safety_refresh.py`）维护，不依赖 APScheduler/Celery，随 FastAPI 生命周期启停：

| 行为 | 规则 |
|---|---|
| 生成 | 每天 `SAFETY_REFRESH_TIME`（默认 `00:05`，服务器本地时间）为每个矿山生成 `SAFETY_REFRESH_BATCH`（默认 40）条模拟采集记录，采集时间分散在过去 24 小时，指标值均低于报警阈值，不会凭空刷出超限报警 |
| 幂等 / 补跑 | `t_safety_refresh_log` 记录每天的批次，服务重启不会重复生成；若服务在刷新点之后才启动，会立即补跑当天批次（`SAFETY_REFRESH_CATCH_UP=false` 可关闭补跑）。**「刷新」不等于「造数据」**：不带 `force` 的刷新当天已有批次即跳过，重复点击不会新增记录 |
| 容量上限 | 全库最多 `SAFETY_METRIC_MAX_ROWS`（默认 **3000**）条；超出时**严格按 `collect_time` 删除最旧的记录**，同一时刻才优先删自动数据。自动刷新、页面新增、`/safety/report` 上报三个入口都会触发裁剪 |
| 来源标记 | 新增 `source` 列：`auto`=自动刷新、`manual`=人工录入；旧库启动时自动 `ALTER TABLE` 补列，历史数据统一标为 `manual` |
| 前端 | 「安全监测 → 监测数据管理」显示自动刷新状态、当前/上限条数、今日已生成批次数、上次与下次刷新时间；「**刷新数据**」只重载列表并补跑当天缺失批次（幂等，不新增数据）；admin 另有「**生成一批（+40）**」，点击需二次确认，仅用于演示容量上限清理；页面每 60 秒静默检查状态变化 |
| 接口 | `GET /api/v1/safety/refresh-status`（状态，`admin` / `safety`）；`POST /api/v1/safety/refresh`（幂等刷新，`admin` / `safety`）；`POST /api/v1/safety/refresh?force=true`（强制生成一批，**仅 admin**） |

所有参数在 `backend/.env` 或环境变量中配置，样例见 `backend/.env.example`。关闭 `SAFETY_REFRESH_ENABLED` 只停自动生成，上限裁剪仍然生效。

---

## 3. 技术栈

**后端**：FastAPI · SQLAlchemy 2.0 · Pydantic v2 · Uvicorn · python-jose(JWT) · bcrypt · fastembed(ONNX 本地向量) · OpenAI SDK（DashScope 兼容接口）· langsmith（可选追踪）

**数据与检索**：SQLite（默认，可切 MySQL）· BAAI/bge-small-zh-v1.5（512 维，本地离线推理）· 余弦相似度 + 关键词混合检索

**前端**：Vue 3 · Vite 5 · Vue Router · Pinia · Element Plus · ECharts · Axios · Day.js

---

## 4. 目录结构

```
zhikuangyun/
├── backend/
│   ├── app/
│   │   ├── main.py                入口：建表、旧库兼容补丁、CORS、注册 20 个路由（前缀 /api/v1）
│   │   ├── config.py              配置：读取 .env，支持环境变量覆盖
│   │   ├── database.py            引擎与会话
│   │   ├── models/                19 个模块 / 26 个 ORM 类：业务实体 + RAG / 评估 / Agent / 多智能体 / 会话 / 安全刷新日志 / 可视化编排
│   │   ├── schemas/               Pydantic 请求与响应模型
│   │   ├── routers/               20 个路由模块：auth/safety/personnel/operations/
│   │   │                          production/devices/dashboard/system/logs/
│   │   │                          agent/agent_online/agent_vector/agent_doc/
│   │   │                          agent_eval/agent_agent/agent_multi/agent_session/
│   │   │                          agent_flow/model_service/mcp
│   │   ├── services/              业务逻辑层：production/devices/operation/renumber/safety_refresh
│   │   └── core/                  security/deps/embedding/vector_store/chunker/
│   │                             tools/apispace/observ/search_cache/audit/zones
│   ├── data/zhikuangyun.db        SQLite 数据库文件（首次启动生成，gitignored）
│   ├── eval/                      RAG 固定评测问题集（21 题）与跑分报告
│   ├── scripts/                   init_db / build_vector_index / eval_rag / refresh_*
│   ├── tests/                     pytest：基础 4 + Agent 14 + MCP 12 + 多智能体 7 + 安全刷新 13 = 50 项
│   ├── requirements.txt
│   └── .env.example               配置样例（含 DASHSCOPE / APISPACE / LangSmith / 安全刷新参数）
├── frontend/
│   ├── src/
│   │   ├── views/                 16 个页面（见功能清单）
│   │   ├── api/                    axios 接口封装
│   │   ├── router/                路由 + beforeEach 鉴权与角色守卫
│   │   ├── stores/                Pinia（auth、agentRun）
│   │   └── layouts/               MainLayout（左侧菜单按角色过滤）
│   └── package.json
├── docs/                         design / 智能体流程图 / RAG 设计说明 / 过程记录
├── docker-compose.yml            Docker 编排（backend / frontend，含 healthcheck）
├── start.bat / stop.bat           一键启停（Windows）
└── README.md                     本文档（项目根）
```

> 说明：根目录 `.venv`（Python 环境）与 `.model_cache/fastembed`（离线向量模型，约 90 MB）均被 `.gitignore` 忽略。`start.bat` 优先使用 `.venv`；Docker 部署改用命名卷 `embed-cache` 持久化模型缓存，**不依赖任何宿主机绝对路径**。

---

## 5. 快速开始

### 5.1 环境要求

- Python 3.9+（推荐 3.10 以上；`start.bat` 自动探测项目 `.venv` 或 PATH 中的解释器）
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
| `APP_HOST` / `APP_PORT` | 监听地址与端口 | 代码默认 `0.0.0.0` / `8000`；`.env.example` 样例与 `start.bat` 设为 `8010` |
| `CORS_ORIGINS` | 允许的前端源，逗号分隔 | `http://localhost:5173,...` |
| `DASHSCOPE_API_KEY` / `DASHSCOPE_MODEL` | 在线大模型密钥与模型（Agent / 在线 RAG 必需） | 空 / `qwen3.8-max` |
| `APISPACE_TOKEN` | 气象灾害预警、分钟级降水预报两个外部工具 | 空（明确报错，不伪造数据） |
| `LANGSMITH_API_KEY` / `LANGSMITH_PROJECT` | 可选运行追踪 | 空（自动降级） |

> 🔒 **安全提醒**：`config.py` 中 JWT 密钥默认值仅供本地演示，**部署前必须通过 `.env` 覆盖为高强度随机值**（`python -c "import secrets;print(secrets.token_urlsafe(32))"`）。`.env` 不要提交进仓库，所有密钥只从环境或 `.env` 读取，也可在前端「模型服务管理」页写入数据库。

### 5.4 初始化数据库

```bash
cd backend
python scripts/init_db.py
python scripts/build_vector_index.py     # 建条文向量索引
```

`init_db.py` 创建表并写入演示数据（1 座矿山、4 个账号、32 条规范条文，以及若干指标/人员/设备/产量/任务记录）。**幂等**：已有数据时跳过，不会重复写入。

### 5.5 启动

**方式一：一键启动（推荐）**：双击项目根目录 `start.bat`。自动探测 Python → 释放 8010/5173 端口 → 首次运行自动建库 → 启动后端与前端 → **HTTP 级健康检查** → 打开浏览器。停止请双击 `stop.bat`。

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

### 5.7 容器部署（可复现）

```bash
copy backend\.env.example backend\.env     # 自行填写 JWT_SECRET_KEY 与所需密钥
docker compose up --build -d
# 后端 http://localhost:8000/docs ｜ 前端 http://localhost:8080
```

compose 含后端 `healthcheck`，前端等待 `service_healthy` 后才启动；业务库与向量模型缓存用命名卷持久化；nginx 关闭缓冲以支持 SSE 流式问答。

### 5.8 云托管（腾讯云 CloudBase CloudRun，可选）

仓库内 `cloudbaserc.json` 与 `nginx.cloudbase.conf` 对应 CloudBase 云托管环境 `legitimate-takin-d7et01s1ad539da` 的服务 `zhikuangyun`；构建上下文为仓库根目录（`Dockerfile` 即镜像定义），公开端口 80，环境变量按 `backend/.env.example` 注入。

- 镜像为前后端合一：Stage 1 用 Node 构建前端，Stage 2 用 Python 承载 uvicorn，容器内 nginx 托管静态资源并把 `/api/` 反代到 `127.0.0.1:8000`；
- `start.sh` 先跑 `init_db`（幂等）再拉起 uvicorn 与 nginx，容器主进程为 nginx；nginx 已关闭代理缓冲，SSE 流式问答在云端同样逐块下发；
- 容器内固定 `DATABASE_URL=sqlite:////app/data/zhikuangyun.db` 与 `EMBED_CACHE_DIR=/app/.model_cache/fastembed`。**云托管无持久化卷、冷启动只读镜像内数据**：`Dockerfile` 用 `COPY backend/` 把知识库库文件 `backend/data/zhikuangyun.db` 和 `COPY .model_cache/fastembed` 把 bge 模型一并固化进镜像（`.dockerignore` 已对前者放行），查询时文本转向量与库中向量必须配套，因此**每次同步必须把本地 db 原样打进镜像，不增删改任何内容**；
- 部署方式为本地源码打包：`tcb cloudrun deploy -e legitimate-takin-d7et01s1ad539da -s zhikuangyun --source . --port 80 --min-num 0 --max-num 5 --force`。Gitee 仓库不含 db 与模型缓存，其 Webhook 自动构建会因 `COPY .model_cache/fastembed` 失败，**不要依赖源码仓库自动部署**；
- 当前运行规格 0.5 核 / 1 G；伸缩为自定义定时模式：每天 08:00–18:00 保持 1 个实例，其余时段最小实例数 0（无流量约 30 分钟后缩容，冷启动较慢）。规格与定时规则通过云 API `tcbr.SubmitServerConfigChangeDiff` 设置；若重新执行上述 `deploy`（带 `--min-num 0`）覆盖了规则，需用 `DescribeCloudRunServerDetail` 复查并重新应用。

---

## 6. 演示账号

初始化脚本内置的测试账号（**仅用于本地演示，部署到任何非本地环境前必须改密**）：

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
python scripts/eval_rag.py               # 跑固定问题集并生成评估报告（需后端已启动）
```

索引状态：`GET /api/v1/agent/vector-status`（注意是连字符，不是 `/vector/status`）。

### 7.2 导入资料

问答助手页 → 「资料管理（RAG）」或 `/agent-docs` → 上传 `.txt` / `.md` / `.markdown` / `.pdf` / `.docx` / `.doc`。导入后自动完成「读取 → 分块 → 向量化 → 建索引」，可查看分块内容、重建索引、删除（删除会同步清除该资料的向量）。PDF / Word 分别用 PyMuPDF / python-docx 抽取纯文本后走同一分块流程。

### 7.3 独立检索

`/agent-eval`（别名 `/agent-search`，仅 admin）→「检索测试」：输入问题 → 选模式 → 调 K（1~10）→ 查看命中片段、来源与三路分数。**只检索不生成**，用于区分「检索问题」与「生成问题」。

### 7.4 评测记录

- 问题集：`backend/eval/rag_eval_set.json`（v2.0，21 题；其中基线 10 题为 6 直接 + 2 同义改写 + 2 资料外）
- 报告：`backend/eval/rag_eval_report.md`（2026-10-29 的 **10 题基线**运行结果，含检索命中率、有依据回答比例、三种模式对比）
- 题集已扩充到 21 题，现有报告是 10 题基线的历史结果；重跑 `python scripts/eval_rag.py` 可生成最新报告。评估脚本只跑离线链路、不调用大模型。

### 7.5 向量化与向量存储（设计说明）

**做了向量化，且为本地离线**：使用 `BAAI/bge-small-zh-v1.5`（512 维 float32，约 90 MB），由 `fastembed` 做 ONNX 推理，不依赖 PyTorch、不调用任何外部接口。

**向量库去哪了（关键：没有独立向量数据库）**：向量以 **float32 BLOB 字段存放在同一个关系型数据库里**：

| 内容 | 表 | 字段 |
|---|---|---|
| 条文向量 | `t_spec_article_vec` | `vec`（BLOB，512×4 字节）+ `article_id` / `model` / `dim` |
| 上传资料片段向量 | `t_spec_chunk_vec` | `vec`（BLOB） |

检索时从库读出全部向量，在内存用 numpy 计算余弦相似度。**业务数据与向量同在一个数据库文件内**；模型权重缓存位于项目根 `.model_cache/fastembed/`（gitignored，首次运行自动下载），也可由 `EMBED_CACHE_DIR` 指定。

> 设计取舍：极致简单、完全离线、零额外服务，适合中小规模与单机部署；数据量增长到千万级时需替换为专业向量库（见「已知限制」第 1 点）。

### 7.6 RAG 设计选型说明（为什么这样设计）

**① 为什么用 SQLite + numpy，而不用 FAISS / Milvus？** 规模匹配（约千级片段，毫秒级）、零原生编译依赖、向量与业务同库同事务、可 `SELECT`/`JOIN` 排查召回原因、升级路径清晰。

**①-补 语料大了以后怎么压住耗时：`core/search_cache`** 把文本、分词结果、`(N,512)` 连续向量矩阵做成进程内快照，靠**数据库签名校验**（行数 / id 摘要 / 正文总字数）自动失效。实测单次检索 184 ms → **7.8 ms**；21 题全套评估 15.6 s → **0.41 s**。

**② 为什么是句子感知分块？** 先按句末标点切句（保证不断句），再贪心合并到 ≤300 字（bge 最佳输入 ≤512 token），相邻片段留 60 字重叠（保跨边界关键句仍能召回）。规程文本条款结构强，无需 embedding 语义切分。

**③ 为什么用混合检索（语义 0.55 + 关键词 0.45）？** 纯向量擅长同义改写但易漏精确条号，纯关键词反之；权重与 `vec_floor=0.30` 由固定题集调参确定。离线问答、检索测试、RAG 测评共用 `run_search` 内核；**在线 `ask-online` 走 `vector_store.search_all`（纯语义召回，无低分过滤），口径与离线不同，属已知限制**。

### 7.7 迭代说明（项目一 → 项目二）

完整内容见 `docs/迭代说明-项目二.md`。要点：新增资料入库（6 种格式 + 空/超限/查重校验）、句子感知分块、本地向量化与 BLOB 存储、独立检索接口、双模式问答与引用、索引同步、固定评估问题集与 11 条机器规则。**RAG 作为独立 `/agent` 路由组接入，项目一业务代码零改动**。

### 7.8 AI 智能体（项目三：Agent 工具调用）

**RAG + Agent 已整合为一条链路**：对话页只有一个入口，固定走 `POST /agent/ask-agent`。RAG 知识检索是模型可自主调用的工具之一（`knowledge_search`），与业务查询、安全态势、实时天气、气象灾害预警、短时降水预报在同一条 ReAct 链路里多步串联；模型服务不可用时自动降级为本地混合检索。

**架构与数据流**（一次提问）：
```
用户提问 → JWT 鉴权 → SSE 流式请求 /agent/ask-agent
  → 组装 messages（系统提示词 + 6 个工具 schema）
  → ReAct 循环（最多 5 轮，总墙钟 180s）：
      Qwen(tools=TOOL_SCHEMAS, tool_choice=auto)
      ├─ 模型给出 tool_calls → 参数 Pydantic 校验 + 角色/矿山权限校验 → 真实执行
      ├─ ToolResult(ok, content, citations) → SSE tool/tool_result → 结果回灌 role=tool
      └─ 模型不再调用 → 最终回答按 SSE 分块推送 + 引用 + done(status, termination_reason)
  → 落库：t_agent_run（工具链、状态、终止原因、耗时，参数脱敏）+ QaLog(source="agent")
  → t_agent_run 落库，GET /agent/agent-runs 按用户隔离查询（不再设独立页面）
```

**六个真实工具**（`app/core/tools.py`，全部只读，其中 3 个访问外部服务）：

| 工具 | 作用 | 复用 / 允许角色 |
|---|---|---|
| `knowledge_search` | RAG 检索规范条文与上传资料片段 | `search_all` + `to_citation` / 全部角色 |
| `business_query` | 查实时业务数据（报警/指标/产量/人员） | ORM + `effective_mine` / 按 entity 对齐业务路由角色 |
| `safety_summary` | 安全态势快照（报警分级、安全天数、关键指标、产量完成率） | ORM 聚合 / admin, safety |
| `weather_query` | 城市实时天气 | Open-Meteo 公共接口，无需密钥 / 全部角色 |
| `weather_alarm_query` | 官方气象灾害预警 | APISpace（国家预警中心数据）/ 全部角色 |
| `rainfall_nowcast_query` | 未来 2 小时分钟级降水预报 | APISpace / 全部角色 |

> **权限一致性**：Agent 工具直接读 ORM、不经过业务路由，因此 `call_tool` 内用 `check_tool_permission` 复用与 `safety.py` / `production.py` 相同的角色规则（alerts/metrics/personnel → admin+safety；production → admin+dispatcher），再叠加 `effective_mine` 矿山隔离。低权限角色通过工具查受保护数据会被明确拒绝，系统提示词也禁止绕过权限。

> **执行边界与失败判定**：`MAX_TOOL_ROUNDS=5` + `AGENT_TOTAL_TIMEOUT=180s`；达到轮数上限、超时、连续失败 2 次停止重试都会推 SSE `type=notice` 并在前端气泡显示。工具返回 `ToolResult(ok=bool)`，外部服务异常、零密钥、接口结构异常一律 `ok=False`，不再用文本前缀猜测，杜绝「失败被标成成功」。

> **运行可观察性**：`t_agent_run` 记录工具名、脱敏参数、状态、结果摘要、耗时、错误、终止原因；成功/超时/异常/达上限/客户端中止都留痕。`GET /agent/agent-runs` 非 admin 强制按 `user_id` 过滤。LangSmith 为可选旁路追踪（未配置 Key 时降级为空装饰器），入参脱敏以落库与 SSE 两侧的 `redact_args` 为准。

工具层权限、失败判定、执行边界与运行记录均有自动化用例覆盖（`backend/tests/test_agent.py`，14 项）。

**已知限制**：在线模型凭据已配置（数据库 `t_model_provider` 默认服务商 + `.env` 的 APISpace / LangSmith），实测 function calling 与端到端多步调用均可用；默认服务商为第三方兼容接口，官方备用可在「模型服务管理」切换，另一 DeepSeek 备用账户余额不足；APISpace 两接口需分别订阅；多轮调用较慢（实测一次 4 工具约 60 s）。

---

### 7.9 MCP 协议服务（扩展能力，不改变主链路）

项目三原本是「模型 → OpenAI function calling → 进程内 `call_tool()`」，工具只能被本项目模型使用。MCP 扩展在外面补一层标准协议，让**同一批工具**可被任意兼容客户端运行时发现、调用与复用。

**代码位置**：`backend/app/mcp/`（`protocol.py` JSON-RPC 与会话 / `registry.py` 原语清单 / `server.py` 分发 / `client.py` 客户端）、`backend/app/routers/mcp.py`、`backend/scripts/mcp_stdio_server.py`、`frontend/src/views/Mcp.vue`、根目录 `mcp.json.example`。**不引入任何第三方 MCP SDK 与新依赖**。

**协议方法**：`initialize`（版本协商、能力声明、`Mcp-Session-Id`）、`ping`、`tools/list` / `tools/call`、`resources/list` / `templates/list` / `read` / `subscribe` / `unsubscribe`、`prompts/list` / `get`、`logging/setLevel`、`completion/complete`、`notifications/*`；错误码 -32601 / -32602 / -32603 齐全。

**三种传输**：Streamable HTTP（`POST / GET / DELETE /api/v1/mcp`，支持 JSON 与 SSE 响应、批量请求、通知 202、JWT 鉴权）、stdio（独立进程，供外部 MCP 客户端拉起）、inprocess（Agent 主链路低延迟复用，但仍走完整 JSON-RPC 握手）。

**原语清单**：6 个工具（schema 由 `TOOL_SCHEMAS` 转换，执行仍调 `app.core.tools.call_tool`，参数强校验、角色/矿山权限、脱敏、失败不虚报完全一致）、6 个只读资源 + 2 个 URI 模板（表结构、知识库统计、最近运行、安全概览、编排配置、能力声明）、4 个场景提示词（处置研判 / 交接班 / 引用核查 / 工具规划）。

**Agent 接入**：`POST /agent/ask-agent` 增加可选 `tool_source=mcp`（默认 `local`，原链路零改动）；mcp 模式下 `tools/list` 的 schema 喂给模型，每次执行走 `tools/call`，SSE 新增 `type=mcp` 握手事件与 `source=mcp` 标记，`t_agent_run.tool_trace` 记录来源。前端「智能问答」页可切换工具来源；「MCP 协议服务」页可现场跑握手、调工具、读资源、取提示词并逐帧查看 JSON-RPC 报文。

**实测**：协议 12 个用例 + 全量 `pytest` **50 passed**；真模型一次问答 59.5 s，**7 次工具调用全部 `source=mcp`**，`status=success`，落库 2261 字答案；三种传输握手均成功（inprocess 5 ms / http 110 ms / stdio 2.7 s）。

**设计说明**：工具调用循环为自行实现（未引入 LangChain 等编排框架），换取对权限校验、失败判定与 SSE 事件的完全控制；MCP 层不新增依赖，只做协议适配，价值落在**运行时工具发现、跨进程复用、模型与工具解耦**。默认链路仍是 local，MCP 是可选能力，不等同于「智能体编排」页。

---

## 8. 接口概览

统一前缀 `/api/v1`，分组如下（完整参数见 `/docs`）：

| 分组 | 主要接口 |
|---|---|
| `/auth` | `POST /login`、`POST /refresh`、`GET /me` |
| `/dashboard` | `GET /overview` |
| `/safety` | `POST /report`、`/alerts` CRUD、`/metrics` CRUD、`GET /overview`、`GET /refresh-status`、`POST /refresh`（幂等刷新 / `?force=true` 仅 admin 生成演示数据） |
| `/personnel` | `POST /checkin`、`GET /positions`、`/tracks` CRUD |
| `/operations`、`/production`、`/devices` | 任务 / 计划 / 设备 CRUD 与统计 |
| `/system`（含操作日志 Tab）、`/logs` | 用户与矿山管理、操作日志（admin） |
| `/agent` | `POST /ask`（离线）、`POST /ask-hybrid`、`POST /ask-online`（SSE）、`POST /ask-agent`（SSE）、`GET /history`、`GET /hot-questions` |
| `/agent` 检索与资料 | `POST /search`（独立检索）、`GET /vector-status`、`POST /reindex`、`/documents` CRUD 与分块、`/articles` CRUD |
| `/agent` 评估与记录 | `/eval/*`（用例、运行、对比、人工评价）、`GET /agent/agent-runs`（按用户隔离） |
| `/agent` 会话历史 | `GET /agent/sessions`（列表）、`GET /agent/sessions/{sid}`、`PUT /agent/sessions/{sid}`（upsert）、`DELETE /agent/sessions/{sid}`（按用户隔离，服务端持久化） |
| `/agent` 画布编排 | `GET /flow`、`GET /flow/list`、`PUT /flow`、`POST /flow/activate`、`DELETE /flow/{flow_id}`（保存/切换/删除均仅 admin）、`POST /flow/validate`、`POST /flow/run`（拓扑执行与逐步轨迹回放） |
| `/model-service` | 服务商 CRUD、连接测试、编排配置 |
| `/mcp` | `POST /mcp`（Streamable HTTP JSON-RPC）、`GET /status`、`/meta`、`/tools`、`/resources`、`/prompts`、`POST /invoke`、`/resources/read`、`/prompts/get`、`GET /trace` |

鉴权：除登录外均需 `Authorization: Bearer <access_token>`；`require_roles(...)` 在路由层做角色校验，Agent 工具在 `call_tool` 内做等价校验。

---

## 9. 代码索引

| 能力 | 实现位置 |
|---|---|
| 鉴权与角色控制 | `core/security.py`、`core/deps.py`；路由层 `require_roles` |
| 业务 CRUD 与分页筛选 | `routers/*.py`、`models/` ORM、`schemas/` 校验 |
| 业务约束（设备编号 ↔ 作业类型） | `services/operation.py`，前后端同一规则源 |
| 文档格式校验与解析 | `routers/agent_doc.py` 的 `_read_upload`（PyMuPDF / python-docx） |
| 句子感知分块 | `core/chunker.py`（切句 → 贪心合并 → 重叠，参数可调可查看） |
| 向量化与向量存储 | `core/embedding.py` + `core/vector_store.py`（float32 BLOB + 余弦相似度） |
| 混合检索与缓存 | `vector_store.run_search`、`core/search_cache.py`（进程内快照 + 数据库签名失效） |
| 引用与拒答 | `vector_store.to_citation()`、`routers/agent.py` 低分档返回「未检索到可靠依据」 |
| 索引同步 | `vector_store.delete_doc_vecs()` / `reindex_chunks()` |
| 固定评测集 | `backend/eval` + `routers/agent_eval.py` |
| Agent 工具与多步调用 | `core/tools.py`（6 个工具）、`routers/agent_agent.py`（`tool_choice=auto`、`role=tool` 回灌） |
| 参数校验与权限 | `core/tools.py` 的 `TOOL_ARGS_MODELS` / `check_tool_permission` / `effective_mine` |
| 执行边界与失败判定 | `MAX_TOOL_ROUNDS` / `AGENT_TOTAL_TIMEOUT` / `MAX_CONSECUTIVE_FAILURES` / `ToolResult` |
| 运行记录 | `models/agent_run.py`、`GET /agent/agent-runs`、`core/observ.py` |
| 多智能体协同 | `routers/agent_multi.py`、`models/multi_agent_run.py`（主记录 + 子步骤） |
| 画布编排（DAG 编辑与执行） | `routers/agent_flow.py`（`validate_graph` / `run_flow` / 方案 CRUD）、`models/agent_flow.py`、`frontend/src/components/FlowDesigner.vue` |
| MCP 协议服务 | `backend/app/mcp/`、`routers/mcp.py`、`scripts/mcp_stdio_server.py` |

> 设计文档见 [`docs/design.md`](docs/design.md)；智能体流程与节点说明见 [`docs/智能体流程图.md`](docs/智能体流程图.md)。

---

## 10. 已知限制

1. **向量检索为全表内存扫描**：当前规模（32 条条文 + 少量上传片段）无压力，数据量增长后需换 FAISS / pgvector。
2. **默认 SQLite**：写入并发能力有限；生产建议改 `DATABASE_URL` 切 MySQL。
3. **矿山级数据隔离已启用**：非 admin 忽略传入 `mine_id`、只看自身所属矿山；Agent 工具另叠加角色级校验。
4. **演示条文为节选（32 条）**，资料外问题会明确提示未检索到；PDF 引用只到「资料名 + 片段编号」，**无页码元数据**。
5. **在线与离线检索口径不一致**：`ask-online` 用 `search_all` 纯语义召回且无低分阈值过滤，与离线 `run_search` 的混合检索不同；资料外问题依赖提示词软约束。
6. **自动化测试**：`backend/tests` 共 50 个 pytest 用例（基础 4 + Agent 14 + MCP 12 + 多智能体 7 + 安全刷新 13）；业务 CRUD、分页非法参数、状态机仍缺自动化覆盖，靠现场演示验证。
7. **在线问答与 Agent 需自备密钥**：`DASHSCOPE_API_KEY` 缺失时 Agent 降级为本地 RAG（不产生工具调用）；APISpace 两接口需分别订阅 `APISPACE_TOKEN`。
8. **惰性结算**：状态推进发生在查询时，长期不访问的任务不会自动完成；作业任务状态枚举无「失败」，不绑定真实设备执行结果。设备健康度每次查询按日期补跑，随机衰减由「设备 id + 日期」确定，同日稳定。
9. **幂等与重试**：资料上传有 SHA-256 查重（409）与事务保护；业务写接口尚无全局幂等键与自动重试。
10. **部署**：本地 `docker-compose.yml` 含 healthcheck 与命名卷，凭据全部由 `backend/.env` 提供，首次容器启动需联网下载约 90 MB 向量模型；云托管则无持久化卷，db 与模型缓存已固化进镜像（见 5.8），不再现场下载。`start.bat` 的 HTTP 健康检查依赖系统 `curl`，缺失时回退端口检查。
11. **画布编排边界**：支持顺序、true/false 条件分支与逐步回放，不支持循环、检查点与人工审批；`/flow/run` 是独立试运行入口，启用方案不会改写 `/agent/ask-agent` 默认 ReAct 链路；试运行需先在「模型服务管理」配置默认服务商密钥。

---

## 11. 常见问题

| 现象 | 处理 |
|---|---|
| 端口 8010/5173 被占用 | `start.bat` 会自动释放；或手动改 `.env` 的 `APP_PORT`、`vite.config.js` 的端口 |
| 首次检索很慢 | 首次需加载/下载 bge 模型（约 90 MB），之后常驻内存 |
| 登录后立刻掉线 | 检查 `JWT_SECRET_KEY` 是否变更后未重启；令牌默认 24 小时有效 |
| Agent 只回答、不调用工具 | 检查 `DASHSCOPE_API_KEY` 或「模型服务管理」默认服务商；缺密钥时前端自动降级本地 RAG |
| 外部预警/降水工具报失败 | 确认 `APISPACE_TOKEN` 已配置且两个接口分别订阅；工具会如实报错，不会伪造数据 |
| 数据库想重来 | 删除 `backend/data/zhikuangyun.db` 后重跑 `python scripts/init_db.py` |
| 前端改了没生效 | 确认 Vite 开发服务器在运行；生产模式需 `npm run build` |
