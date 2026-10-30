# 智矿云 · 智慧矿山安全生产与无人化运营平台 — 设计文档

> 本文档用于课程验收与答辩。请结合 `README.md` 的运行说明与 `backend/tests/` 自动化测试一起阅读。
> 学生应在此补充「本人负责的模块」与「迭代说明」（见文末模板）。

## 1. 业务主题与目标用户

面向煤矿等矿山企业的**安全生产与无人化运营**场景，为安全监测员、调度员、设备运维人员、企业管理者提供：

- 安全监测数据上报、报警与看板；
- 井下人员定位与考勤；
- 无人化作业任务编排与状态流转；
- 生产调度与产量统计；
- 设备健康度评估与台账管理；
- 基于《煤矿安全规程》等资料的 **RAG 问答**与**检索测试**；
- 固定问题集的**评估与对比**（命中率 / 有依据率 / 机器规则）。

## 2. 技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 后端 | FastAPI + SQLAlchemy | 路由 / 服务 / 模型 / 视图分层 |
| 数据库 | SQLite（默认）/ MySQL | 通过 `DATABASE_URL` 切换 |
| 向量 | SQLite BLOB 存向量 + 内存余弦 | 规模小，够用；大库换 FAISS/ pgvector |
| 嵌入 | BAAI/bge-small-zh-v1.5 | 512 维，L2 归一化 |
| 大模型 | 通义千问（OpenAI 兼容接口） | 在线问答；离线模式无需密钥 |
| 前端 | Vue3 + Vite + Pinia + Element Plus + ECharts | |

## 3. 分层与目录

```
backend/app/
  routers/      # 路由：接收请求、鉴权、参数校验、响应包装
  services/     # 业务规则：状态机、健康度、进度、编号重排
  models/       # ORM 模型（与数据库表一一对应）
  schemas/      # Pydantic 请求/响应结构
  core/         # 基础设施：安全、依赖注入、分块、向量、嵌入
frontend/src/
  views/        # 页面（Dashboard / Safety / Personnel / Operations / Production / Devices / System / Agent / AgentSearch / Login）
  api/          # 对后端的请求封装
  stores/       # Pinia 状态（含登录态、角色、令牌）
```

## 4. RAG 数据流（对应项目二 R-01~R-09）

```
上传资料(.txt/.md/.pdf/.docx/.doc)
   → _read_upload 按扩展名抽取纯文本（PDF 用 PyMuPDF，Word 用 python-docx）
   → chunk_text 句末切分 + 贪心合并 + 重叠（DEFAULT_SIZE=300, OVERLAP=60，可调）
   → 每个 chunk 生成 bge 向量，存 SpecChunk（含 doc_id / chunk_index）+ 向量 BLOB
   → 更新/删除资料时先删旧 chunk 与向量再提交（R-08 索引同步）
检索：query → bge 向量 → hybrid(向量 0.55 + 关键词 0.45，vec_floor=0.30) → TopK 候选 + 来源 + 分数
问答：检索结果作为上下文拼入 prompt → 离线模板生成 / 在线大模型生成；引用返回 doc_name/article_no/chunk_index
评估：固定 14 题（直接/同义改写/资料外/上传资料），记录检索命中、有依据、机器规则、人工判断
```

## 5. 权限与数据隔离（对应项目一 F-06、项目四 C-04）

- 认证：`core/security` 做 bcrypt 哈希 + JWT；`get_current_user` 解析令牌并查库；`require_roles` 做角色门禁。
- 矿山级隔离：`core/deps.effective_mine(user, requested)`——
  - `admin`：可使用请求中的 `mine_id`（为空表示看全部）；
  - 非 `admin`：**忽略传入的 `mine_id`，强制只看自身所属矿山**，且创建类接口把数据归属到当前用户矿山。
- 适用接口：安全监测、人员定位、作业任务、生产调度、设备台账、运营看板。

## 6. 端到端演示入口（综合项目四 C-02/C-03）

普通用户：登录 → 安全看板 → 人员定位 → 作业任务 → 生产/设备 → 规范问答（RAG）。
管理/安全角色：资料管理上传新文档 → 检索测试调参 → RAG 评估跑分与对比。
异常演示：未登录访问被拒；非 admin 跨矿山 `mine_id` 参数被忽略；删除资料后失效内容不再召回。

## 7. 部署（项目四 C-07）

- 本地：`start.bat`（自动探测 Python、释放端口、初始化库、启动前后端）；`stop.bat`。
- 容器：`docker-compose.yml` 编排 `backend`（uvicorn）+ `frontend`（nginx，反代 `/api`→backend）。
  后端镜像在构建时执行 `python -m scripts.init_db` 建表并写入演示数据与 admin 账号。
- 配置：`backend/.env.example` 给出 `DATABASE_URL` / `JWT_SECRET` / `DASHSCOPE_API_KEY` 等，密钥不入库。

## 8. 自动化测试（项目四 C-06 / 项目一文档项）

`backend/tests/`（pytest）：登录成功、未授权拒绝、RAG 评估用例播种、矿山级隔离回归。
运行：`cd backend && pytest -q`。

## 9. 已知限制（务必如实说明）

1. 向量为全表内存扫描，大数据量需换专业向量库。
2. 默认 SQLite，并发写入有限。
3. 「智能体 / Agent」指 RAG 问答助手，**非**课程项目三定义的「工具调用 + 多步推理」型 Agent，该能力尚未实现。
4. 演示条文为节选，覆盖面有限。
5. 在线问答依赖外部大模型密钥。

## 10. 迭代说明与本人贡献（学生填写）

> 项目一→四的每次迭代新增了什么、为何修改、对上一版的影响，请在此如实填写；团队项目需逐人说明负责模块。

| 阶段 | 新增内容 | 修改原因 | 对上一版影响 |
|---|---|---|---|
| 项目一 |  |  |  |
| 项目二 |  |  |  |
| 项目三 |  |  |  |
| 项目四 |  |  |  |

**本人负责模块**：____________________  **本人完成的关键代码/设计**：____________________
