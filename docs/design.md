# 智矿云 · 智慧矿山安全生产与无人化运营平台 — 设计文档

> 本文档用于课程验收与答辩。请结合 `README.md` 的运行说明、`backend/tests/` 自动化测试与 `docs/验收记录.md` 一起阅读。
> 第 10 节的「本人负责模块」需学生按实际情况确认填写。

## 1. 业务主题与目标用户

面向煤矿等矿山企业的**安全生产与无人化运营**场景，为安全监测员、调度员、设备运维人员、企业管理者提供：

- 安全监测数据上报、报警与看板；
- 井下人员定位与考勤；
- 无人化作业任务编排与状态流转；
- 生产调度与产量统计；
- 设备健康度评估与台账管理；
- 基于《煤矿安全规程》等资料的 **RAG 问答**与**检索测试**；
- 由模型自主调用工具的 **Agent 多步任务**（业务数据 + 规范依据 + 外部气象）；
- 固定问题集的**评估与对比**（命中率 / 有依据率 / 机器规则）与**运行记录追溯**。

## 2. 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 后端 | FastAPI + SQLAlchemy | 路由 / 服务 / 模型 / 视图分层 |
| 数据库 | SQLite（默认）/ MySQL | 通过 `DATABASE_URL` 切换 |
| 向量 | SQLite BLOB 存向量 + 内存余弦 | 规模小，够用；大库换 FAISS / pgvector |
| 嵌入 | BAAI/bge-small-zh-v1.5 | 512 维，L2 归一化，本地 ONNX |
| 大模型 | 通义千问（DashScope OpenAI 兼容接口） | 在线问答与 Agent 工具选择；离线模式无需密钥 |
| Agent | 自实现 ReAct 循环 + function calling | `tool_choice=auto`，不依赖 LangChain |
| 前端 | Vue3 + Vite + Pinia + Element Plus + ECharts | SSE 流式展示工具调用与推理轨迹 |

## 3. 分层与目录

```
backend/app/
  routers/      # 路由：接收请求、鉴权、参数校验、响应包装（20 个模块，含 agent_flow）
  services/     # 业务规则：状态机、健康度、进度、编号重排
  models/       # ORM 模型（19 个模块 / 26 个类，与数据库表一一对应）
  schemas/      # Pydantic 请求/响应结构
  core/         # 基础设施：安全、依赖注入、分块、向量、嵌入、工具、追踪、审计
frontend/src/
  views/        # 16 个页面：Dashboard / Safety / Personnel / Operations / Production /
                # Devices / System / Agent / AgentSearch / KnowledgeDocs /
                # MultiAgent / Mcp / ModelService / Orchestration / Logs / Login
  components/   # FlowDesigner.vue：画布编排（6 类节点、DAG 连线、校验与试运行回放）
  api/          # 对后端的请求封装
  stores/       # Pinia 状态（含登录态、角色、令牌）
```

## 4. RAG 数据流（对应项目二 R-01~R-09）

```
上传资料(.txt/.md/.markdown/.pdf/.docx/.doc)
   → _read_upload 按扩展名抽取纯文本（PDF 用 PyMuPDF，Word 用 python-docx）
   → 校验空文件 / 20MB / 200 万字 / SHA-256 查重
   → chunk_text 句末切分 + 贪心合并 + 重叠（300 字 / 60 字，可调）
   → 每个 chunk 生成 bge 向量，存 SpecChunk（doc_id / chunk_index）+ 向量 BLOB
   → 更新/删除资料时先删旧 chunk 与向量再提交（R-08 索引同步）
检索：query → bge 向量 → hybrid(向量 0.55 + 关键词 0.45，vec_floor=0.30) → TopK + 来源 + 分数
问答：检索结果作为上下文拼入 prompt → 离线模板 / 在线大模型；引用含 doc_name/article_no/chunk_index
评估：固定 21 题（v2.0，基线 10 题 = 6 直接 + 2 改写 + 2 资料外），记录命中、有依据、11 条机器规则、人工判断
```

## 5. 权限与数据隔离（对应项目一 F-06、项目三 A-04、项目四 C-04）

- 认证：`core/security` 做 bcrypt 哈希 + JWT；`get_current_user` 解析令牌并查库；`require_roles` 做角色门禁。
- 矿山级隔离：`core/deps.effective_mine(user, requested)`——admin 可指定 `mine_id`（为空看全部）；非 admin 忽略传入值，强制只看自身所属矿山。
- **工具级角色一致性**：Agent 工具直接读 ORM，不经过业务路由，故 `core/tools.check_tool_permission` 复用与 `safety.py` / `production.py` 相同的规则（alerts/metrics/personnel → admin+safety；production → admin+dispatcher；safety_summary → admin+safety）。知识检索与公共气象为共享资源，对所有登录角色开放。
- **个人数据隔离**：`QaLog` 历史与 `AgentRun` 运行记录均按 `user_id` 过滤，非 admin 只能看自己的；工具参数经 `redact_args` 脱敏后落库与推送前端。
- 适用接口：安全监测、人员定位、作业任务、生产调度、设备台账、运营看板、Agent 工具、运行记录。

## 6. 端到端演示入口（综合项目 C-02/C-03）

普通用户：登录 → 看板 / 业务模块 → 规范问答页提出综合问题（如「当前瓦斯报警该按哪条规程处置」）→ 观察工具步骤（业务查询 → 知识检索）→ 查看引用来源 → 通过 `GET /api/v1/agent/agent-runs` 核对工具链、状态与终止原因（运行记录不设独立页面，问答操作可在「系统管理 → 操作日志」查看）。

管理/安全角色：资料管理上传新文档 → 检索测试调参 → RAG 评估跑分与对比 → 模型服务与编排配置 → 操作日志。画布编排演示：智能体编排页切到「画布编排」→ 拖拽节点并连线 → 校验链路 → 保存并启用方案 → 输入问题试运行，逐节点查看执行轨迹；该入口独立于默认问答链路，不改变 `/agent/ask-agent` 的行为。

异常演示：未登录访问被拒；低权限角色经工具查受保护数据被拒；非 admin 跨矿山 `mine_id` 被忽略；断开外部密钥触发工具失败并确认「✗ 失败」与停止重试提示；删除资料后失效内容不再召回；刷新/重启后数据保留。

## 7. 部署（项目四 C-07）

- 本地：`start.bat`（探测项目 `.venv` 或 PATH 中的 Python、释放端口、初始化库、启动前后端、HTTP 级健康检查）；`stop.bat`。
- 容器：`docker-compose.yml` 编排 `backend`（uvicorn）+ `frontend`（nginx，反代 `/api`→backend）；后端含 `healthcheck`，前端 `depends_on: condition: service_healthy`；业务库与向量模型缓存用命名卷持久化；nginx 关闭缓冲以支持 SSE。
- 配置：`backend/.env.example` 给出 `DATABASE_URL` / `JWT_SECRET_KEY` / `DASHSCOPE_API_KEY` / `APISPACE_TOKEN` / `LANGSMITH_API_KEY` 等占位；**compose 不内置任何密钥**，全部从 `backend/.env` 读取，该文件被 `.gitignore` 与 `.dockerignore` 排除。
- 云托管（CloudBase CloudRun，环境 `legitimate-takin-d7et01s1ad539da` / 服务 `zhikuangyun`）：无持久化卷，`Dockerfile` 把 `backend/data/zhikuangyun.db` 与 `.model_cache/fastembed` 固化进镜像，冷启动只使用镜像内数据；每次同步须本地 db 原样入镜像，不能经接口逐条导入。部署用 `tcb cloudrun deploy -e ... -s zhikuangyun --source . --port 80 --min-num 0 --max-num 5 --force`（Gitee 源码仓库不含 db 和模型，Webhook 构建会失败）。当前规格 0.5 核 / 1 G，每天 08:00–18:00 保 1 实例、其余时段最小 0 实例（定时规则由云 API 维护，重新部署后需复查）。

## 8. 自动化测试（项目四 C-06）

`backend/tests/`（pytest，共 50 项）：

- `test_basic.py`（4 项）：登录成功、未授权拒绝、评估用例播种、跨矿山隔离回归；
- `test_agent.py`（14 项）：工具角色策略与业务实体权限、共享工具开放范围、非法参数拒绝、外部失败判定、零密钥失败判定、参数脱敏、运行记录字段、Agent 接口鉴权、运行记录按用户隔离；
- `test_mcp.py`（12 项）、`test_multi_agent.py`（7 项）、`test_safety_refresh.py`（13 项）：MCP 协议与三种传输、多智能体角色协同、安全监测每日刷新与 3000 条上限。

运行：`cd backend && pytest -q`。RAG 另有 `scripts/eval_rag.py` 固定题集跑分（需后端已启动）。

## 9. 已知限制（务必如实说明）

1. 向量为全表内存扫描，大数据量需换专业向量库；`core/search_cache` 已缓解重复开销。
2. 默认 SQLite，并发写入有限；无数据库迁移工具，靠 `create_all` 与幂等 `ALTER TABLE` 兼容补丁。
3. 在线问答与 Agent 依赖 `DASHSCOPE_API_KEY`；缺密钥时前端降级本地 RAG，A-02/A-03 无法演示。
4. APISpace 两个外部工具需分别订阅并配置 `APISPACE_TOKEN`；未配置时明确报错、不伪造数据。
5. PDF 引用无页码元数据；在线 RAG 检索口径与离线混合检索不一致且无低分过滤。
6. 演示条文为节选（32 条）；任务状态为惰性模拟推进，状态枚举无「失败」。
7. 业务写接口尚无全局幂等键与自动重试；资料上传已有 SHA-256 查重与事务保护。
8. 业务 CRUD / 分页非法参数 / 状态机仍缺自动化用例，需现场演示验证。
9. 画布编排只支持顺序与条件分支，无循环、检查点与人工审批；试运行独立于默认 `/agent/ask-agent` 链路，且需配置默认模型服务商密钥。

## 10. 迭代说明与本人贡献

> 四阶段每次迭代的新增内容、修改原因与对上一版的影响；完整版见 `docs/迭代说明-项目二.md`、`-项目三.md`、`-项目四.md`。

| 阶段 | 新增内容 | 修改原因 | 对上一版影响 |
|---|---|---|---|
| 项目一 | 8 类业务实体 CRUD、分页筛选、JWT + bcrypt 认证、业务约束（设备编号前缀、阈值联动报警）、四层代码结构与 `.env` 配置 | 建立「请求 → 校验 → 业务 → 持久化 → 响应」的基本后端能力 | 基线版本，SQLite 建表 + 幂等种子数据 |
| 项目二 | 资料入库（6 格式）、句子感知分块、本地向量化与 BLOB 存储、独立检索、双模式问答与引用、索引同步、固定评估集与机器规则 | 让回答能从真实资料中找到依据，且检索与生成可分别验证 | RAG 独立挂在 `/agent` 路由组，业务代码零改动；新增 6 张表与模型缓存 |
| 项目三 | 6 个只读工具、Qwen `tool_choice=auto` 自实现 ReAct 循环、多步结果回灌、SSE 工具轨迹、AgentRun 运行记录、LangSmith 可选追踪 | 让模型根据任务自主选择工具，用真实工具结果完成多步任务 | 独立新增 `routers/agent_agent.py` 与 `core/tools.py`，RAG 内核未改；前端整合为单一入口 |
| 项目四 | 完整用户流程与运行记录页；补齐工具级角色权限、Pydantic 参数强校验、结构化失败判定、总超时与明确终止、有限重试、记录脱敏与用户隔离；可复现部署与四阶段交付文档 | 统一权限口径、消除「失败被标成成功」与越权风险，使各模块协同形成可实际使用的系统 | 工具返回类型改为 `ToolResult`，`t_agent_run` 增 4 列并提供幂等 `ALTER TABLE` 补丁；业务与 RAG 内核零改动 |

**后续扩展（不计入必过项）**：多智能体协同研判（协调 + 3 专业子 Agent + 审核，共享事实板）、MCP 协议层（JSON-RPC / tools / resources / prompts，三种传输）与可视化画布编排（`routers/agent_flow.py` + `components/FlowDesigner.vue`，6 类节点组成 DAG、结构校验后按拓扑序真实执行并回放轨迹）。三者均独立新增，未改动项目三 A-01~A-08 的默认主链路；详见 `README.md` 7.9 节与第 2 节。

**本人负责模块**：待学生按实际情况填写确认（例如：后端全部模块 / 前端全部页面 / 文档与验证）。
**本人完成的关键代码/设计**：待学生按实际情况填写确认（建议写明 `core/tools.py` 工具契约、`routers/agent_agent.py` 执行循环、`core/vector_store.py` 检索内核、`Agent.vue` 流式交互等具体文件，便于现场代码阅读抽查）。
