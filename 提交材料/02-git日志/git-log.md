# Git 提交日志（完整版）

> 导出时间：2026-11-13 15:14:16　|　分支：`master`　|　共 12 次提交


本文件由 `git log --date=iso --numstat` 生成，供《实战项目要求》第三项「git 日志」提交使用。

## 一、提交总览

| # | Commit | 日期 | 作者 | 提交信息 | 文件数 | 行变更 |
|---:|---|---|---|---|---:|---:|
| 1 | `7ac6ec0` | 2026-11-13 | wyf20867 | feat: 接入 MCP 协议服务与多智能体协同研判 | 54 | +7410/-383 |
| 2 | `50bb652` | 2026-11-09 | wyf20867 | docs(acceptance): 补入在线凭据与 Agent 端到端真实实测结果，消除待密钥占位 | 1 | +64/-14 |
| 3 | `ab3d0a9` | 2026-11-09 | wyf20867 | feat(agent): 补齐项目三/四验收缺口：工具级权限、结构化失败判定、执行边界、运行记录与交付文档 | 28 | +2369/-353 |
| 4 | `7c25c26` | 2026-11-07 | wyf20867 | feat(rag): 优化检索链路并改进知识库与人员定位页面 | 19 | +1124/-389 |
| 5 | `30090bb` | 2026-11-06 | wyf20867 | 删除文件 stop.bat | 1 | +0/-27 |
| 6 | `26eae83` | 2026-11-06 | wyf20867 | 删除文件 start.bat | 1 | +0/-104 |
| 7 | `1a0561f` | 2026-11-06 | wyf20867 | 删除文件 智矿云.url | 1 | +0/-3 |
| 8 | `2445e16` | 2026-11-06 | wyf20867 | 更改 | 14 | +2781/-0 |
| 9 | `677259f` | 2026-11-06 | wyf20867 | 更改 | 34 | +1788/-1042 |
| 10 | `e26f399` | 2026-10-30 | wyf20867 | chore: 补充忽略 Vite 临时文件规则 | 1 | +1/-0 |
| 11 | `dfd37e4` | 2026-10-30 | wyf20867 | chore: 忽略并移除 Vite 运行时临时文件 | 1 | +0/-27 |
| 12 | `04357e9` | 2026-10-30 | wyf20867 | chore: 初始化智矿云项目（煤矿施工安全智能管理系统） | 102 | +17114/-0 |

## 二、逐次提交明细

### 1. feat: 接入 MCP 协议服务与多智能体协同研判

- **Commit**：`7ac6ec0fe9b430c0844191b73b28cf34670c3c05`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-13 15:10:08 +0800
- **变更**：54 个文件，新增 7410 行，删除 383 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `backend/.env.example` | 16 | 0 |
| `backend/app/config.py` | 22 | 0 |
| `backend/app/core/audit.py` | 4 | 0 |
| `backend/app/main.py` | 35 | 0 |
| `backend/app/mcp/__init__.py` | 9 | 0 |
| `backend/app/mcp/client.py` | 252 | 0 |
| `backend/app/mcp/protocol.py` | 208 | 0 |
| `backend/app/mcp/registry.py` | 109 | 0 |
| `backend/app/mcp/server.py` | 422 | 0 |
| `backend/app/models/__init__.py` | 4 | 2 |
| `backend/app/models/multi_agent_run.py` | 63 | 0 |
| `backend/app/models/safety.py` | 7 | 1 |
| `backend/app/models/safety_refresh.py` | 26 | 0 |
| `backend/app/routers/agent_agent.py` | 191 | 37 |
| `backend/app/routers/agent_multi.py` | 262 | 0 |
| `backend/app/routers/logs.py` | 39 | 0 |
| `backend/app/routers/mcp.py` | 282 | 0 |
| `backend/app/routers/safety.py` | 37 | 5 |
| `backend/app/services/multi_agent.py` | 585 | 0 |
| `backend/app/services/safety_refresh.py` | 473 | 0 |
| `backend/scripts/demo_multi_agent.py` | 126 | 0 |
| `backend/scripts/mcp_stdio_server.py` | 66 | 0 |
| `backend/tests/conftest.py` | 3 | 0 |
| `backend/tests/test_mcp.py` | 209 | 0 |
| `backend/tests/test_multi_agent.py` | 258 | 0 |
| `backend/tests/test_safety_refresh.py` | 266 | 0 |
| `docs/README.md` | 53 | 16 |
| `docs/design.md` | 2 | 0 |
| `docs/迭代说明-项目三.md` | 11 | 1 |
| `docs/迭代说明-项目四.md` | 2 | 2 |
| `docs/验收记录.md` | 11 | 11 |
| `frontend/src/api/index.js` | 18 | 2 |
| `frontend/src/api/request.js` | 8 | 2 |
| `frontend/src/layouts/MainLayout.vue` | 2 | 2 |
| `frontend/src/router/index.js` | 10 | 4 |
| `frontend/src/utils/chartPalette.js` | 85 | 0 |
| `frontend/src/views/Agent.vue` | 348 | 31 |
| `frontend/src/views/AgentRuns.vue` | 0 | 150 |
| `frontend/src/views/AgentSearch.vue` | 1 | 1 |
| `frontend/src/views/Dashboard.vue` | 36 | 24 |
| `frontend/src/views/Devices.vue` | 57 | 7 |
| `frontend/src/views/Logs.vue` | 127 | 29 |
| `frontend/src/views/Mcp.vue` | 580 | 0 |
| `frontend/src/views/MultiAgent.vue` | 558 | 0 |
| `frontend/src/views/Orchestration.vue` | 215 | 3 |
| `frontend/src/views/Production.vue` | 28 | 22 |
| `frontend/src/views/Safety.vue` | 175 | 30 |
| `frontend/src/views/System.vue` | 10 | 1 |
| `mcp.json.example` | 19 | 0 |
| `提交材料/01-项目逐字稿/智矿云-项目逐字稿.md` | 401 | 0 |
| `提交材料/02-git日志/git-log-简表.md` | 28 | 0 |
| `提交材料/02-git日志/git-log.md` | 341 | 0 |
| `提交材料/03-智能体流程图/智能体流程图.md` | 283 | 0 |
| `提交材料/提交材料清单.md` | 27 | 0 |

### 2. docs(acceptance): 补入在线凭据与 Agent 端到端真实实测结果，消除待密钥占位

- **Commit**：`50bb65290c96f6411cba8eb5b40ec7dd90668562`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-09 10:35:54 +0800
- **变更**：1 个文件，新增 64 行，删除 14 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `docs/验收记录.md` | 64 | 14 |

### 3. feat(agent): 补齐项目三/四验收缺口：工具级权限、结构化失败判定、执行边界、运行记录与交付文档

- **Commit**：`ab3d0a9304b17c66bb9c5023bfcdfe42ade17299`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-09 10:26:23 +0800
- **变更**：28 个文件，新增 2369 行，删除 353 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `backend/.env.example` | 18 | 1 |
| `backend/app/config.py` | 4 | 0 |
| `backend/app/core/apispace.py` | 127 | 0 |
| `backend/app/core/audit.py` | 366 | 0 |
| `backend/app/core/observ.py` | 7 | 2 |
| `backend/app/core/tools.py` | 406 | 37 |
| `backend/app/main.py` | 25 | 1 |
| `backend/app/models/__init__.py` | 2 | 0 |
| `backend/app/models/agent_run.py` | 12 | 3 |
| `backend/app/models/operation_log.py` | 37 | 0 |
| `backend/app/routers/agent_agent.py` | 174 | 79 |
| `backend/app/routers/logs.py` | 95 | 0 |
| `backend/tests/conftest.py` | 1 | 1 |
| `backend/tests/test_agent.py` | 213 | 0 |
| `docker-compose.yml` | 22 | 13 |
| `docs/README.md` | 125 | 156 |
| `docs/design.md` | 59 | 45 |
| `docs/迭代说明-项目三.md` | 8 | 8 |
| `docs/迭代说明-项目二.md` | 39 | 0 |
| `docs/迭代说明-项目四.md` | 55 | 0 |
| `docs/验收记录.md` | 134 | 0 |
| `frontend/nginx.docker.conf` | 5 | 0 |
| `frontend/src/api/index.js` | 7 | 0 |
| `frontend/src/layouts/MainLayout.vue` | 2 | 0 |
| `frontend/src/router/index.js` | 12 | 0 |
| `frontend/src/views/Agent.vue` | 34 | 7 |
| `frontend/src/views/AgentRuns.vue` | 150 | 0 |
| `frontend/src/views/Logs.vue` | 230 | 0 |

### 4. feat(rag): 优化检索链路并改进知识库与人员定位页面

- **Commit**：`7c25c26cc94ff423275368127c56b2f832d35e46`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-07 11:24:11 +0800
- **变更**：19 个文件，新增 1124 行，删除 389 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `.gitignore` | 3 | 0 |
| `backend/app/core/embedding.py` | 14 | 2 |
| `backend/app/core/search_cache.py` | 240 | 0 |
| `backend/app/core/text_score.py` | 87 | 0 |
| `backend/app/core/vector_store.py` | 42 | 11 |
| `backend/app/main.py` | 39 | 0 |
| `backend/app/models/spec_doc.py` | 3 | 0 |
| `backend/app/routers/agent.py` | 9 | 54 |
| `backend/app/routers/agent_doc.py` | 230 | 87 |
| `backend/app/routers/agent_eval.py` | 57 | 21 |
| `backend/app/routers/agent_vector.py` | 33 | 19 |
| `backend/eval/rag_eval_set.json` | 68 | 4 |
| `docs/README.md` | 7 | 1 |
| `docs/施工规范问答助手—离线+在线双模式(RAG).md` | 15 | 5 |
| `frontend/src/api/index.js` | 6 | 0 |
| `frontend/src/api/request.js` | 3 | 1 |
| `frontend/src/views/Agent.vue` | 42 | 9 |
| `frontend/src/views/KnowledgeDocs.vue` | 75 | 10 |
| `frontend/src/views/Personnel.vue` | 151 | 165 |

### 5. 删除文件 stop.bat

- **Commit**：`30090bb12fbdf30d47a5bd0bb32ef427b6102573`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-06 12:03:19 +0000
- **变更**：1 个文件，新增 0 行，删除 27 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `stop.bat` | 0 | 27 |

### 6. 删除文件 start.bat

- **Commit**：`26eae8367069d4290bf04bd221284c4a72159c1e`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-06 12:03:12 +0000
- **变更**：1 个文件，新增 0 行，删除 104 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `start.bat` | 0 | 104 |

### 7. 删除文件 智矿云.url

- **Commit**：`1a0561fb40e7a90d4d191b432b2bc7c64bc2bbc0`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-06 12:03:04 +0000
- **变更**：1 个文件，新增 0 行，删除 3 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `智矿云.url` | 0 | 3 |

### 8. 更改

- **Commit**：`2445e162c43a8b75275bae2134ed6b07c400aa95`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-06 10:33:41 +0800
- **变更**：14 个文件，新增 2781 行，删除 0 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `backend/app/core/observ.py` | 82 | 0 |
| `backend/app/core/tools.py` | 435 | 0 |
| `backend/app/models/agent_run.py` | 25 | 0 |
| `backend/app/models/model_service.py` | 40 | 0 |
| `backend/app/routers/agent_agent.py` | 335 | 0 |
| `backend/app/routers/model_service.py` | 219 | 0 |
| `backend/scripts/refresh_chunks.py` | 77 | 0 |
| `docs/README.md` | 401 | 0 |
| `docs/施工规范问答助手—离线+在线双模式(RAG).md` | 319 | 0 |
| `docs/迭代说明-项目三.md` | 53 | 0 |
| `frontend/src/stores/agentRun.js` | 53 | 0 |
| `frontend/src/views/KnowledgeDocs.vue` | 290 | 0 |
| `frontend/src/views/ModelService.vue` | 248 | 0 |
| `frontend/src/views/Orchestration.vue` | 204 | 0 |

### 9. 更改

- **Commit**：`677259fe5919f329b7a4077817c0d6808d628c33`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-11-06 10:33:11 +0800
- **变更**：34 个文件，新增 1788 行，删除 1042 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `.gitignore` | 4 | 0 |
| `README.md` | 0 | 296 |
| `backend/.env.example` | 10 | 0 |
| `backend/Dockerfile` | 6 | 1 |
| `backend/app/config.py` | 4 | 0 |
| `backend/app/main.py` | 18 | 2 |
| `backend/app/models/__init__.py` | 4 | 0 |
| `backend/app/models/spec.py` | 4 | 0 |
| `backend/app/routers/agent.py` | 14 | 2 |
| `backend/app/routers/agent_doc.py` | 3 | 1 |
| `backend/app/routers/agent_eval.py` | 2 | 2 |
| `backend/app/routers/agent_online.py` | 92 | 25 |
| `backend/app/routers/agent_vector.py` | 1 | 1 |
| `backend/app/routers/dashboard.py` | 14 | 6 |
| `backend/app/schemas/production.py` | 1 | 3 |
| `backend/data/zhikuangyun.db` | 0 | 0 |
| `backend/requirements.txt` | 1 | 0 |
| `docker-compose.yml` | 12 | 3 |
| `frontend/Dockerfile` | 5 | 1 |
| `frontend/nginx.conf` | 0 | 16 |
| `frontend/nginx.docker.conf` | 9 | 1 |
| `frontend/src/api/index.js` | 12 | 0 |
| `frontend/src/api/request.js` | 20 | 3 |
| `frontend/src/assets/main.css` | 102 | 112 |
| `frontend/src/layouts/MainLayout.vue` | 335 | 104 |
| `frontend/src/router/index.js` | 22 | 3 |
| `frontend/src/views/Agent.vue` | 959 | 330 |
| `frontend/src/views/AgentSearch.vue` | 39 | 19 |
| `frontend/src/views/Dashboard.vue` | 53 | 69 |
| `frontend/src/views/Devices.vue` | 2 | 2 |
| `frontend/src/views/Login.vue` | 5 | 5 |
| `frontend/src/views/Personnel.vue` | 28 | 28 |
| `frontend/src/views/Production.vue` | 4 | 4 |
| `frontend/src/views/Safety.vue` | 3 | 3 |

### 10. chore: 补充忽略 Vite 临时文件规则

- **Commit**：`e26f399634451e65180a6a55e663b8408ec39867`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-10-30 19:22:37 +0800
- **变更**：1 个文件，新增 1 行，删除 0 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `.gitignore` | 1 | 0 |

### 11. chore: 忽略并移除 Vite 运行时临时文件

- **Commit**：`dfd37e4f1e0ccc92aee27b2d8c84db203d118caf`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-10-30 19:22:22 +0800
- **变更**：1 个文件，新增 0 行，删除 27 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `frontend/vite.config.js.timestamp-1793328450724-46d10b051813.mjs` | 0 | 27 |

### 12. chore: 初始化智矿云项目（煤矿施工安全智能管理系统）

- **Commit**：`04357e922d502b9809c5f6c5375173b74bcc5ae1`
- **作者**：wyf20867 <3272587919@qq.com>
- **时间**：2026-10-30 19:21:59 +0800
- **变更**：102 个文件，新增 17114 行，删除 0 行

| 文件 | 新增 | 删除 |
|---|---:|---:|
| `.gitignore` | 31 | 0 |
| `README.md` | 296 | 0 |
| `backend/.dockerignore` | 14 | 0 |
| `backend/.env.example` | 15 | 0 |
| `backend/Dockerfile` | 17 | 0 |
| `backend/app/__init__.py` | 0 | 0 |
| `backend/app/config.py` | 35 | 0 |
| `backend/app/core/__init__.py` | 0 | 0 |
| `backend/app/core/chunker.py` | 85 | 0 |
| `backend/app/core/deps.py` | 48 | 0 |
| `backend/app/core/embedding.py` | 78 | 0 |
| `backend/app/core/security.py` | 43 | 0 |
| `backend/app/core/vector_store.py` | 223 | 0 |
| `backend/app/core/zones.py` | 45 | 0 |
| `backend/app/data/__init__.py` | 1 | 0 |
| `backend/app/data/spec_seed.py` | 221 | 0 |
| `backend/app/database.py` | 30 | 0 |
| `backend/app/main.py` | 70 | 0 |
| `backend/app/models/__init__.py` | 21 | 0 |
| `backend/app/models/alert.py` | 21 | 0 |
| `backend/app/models/device.py` | 22 | 0 |
| `backend/app/models/eval_log.py` | 70 | 0 |
| `backend/app/models/mine.py` | 21 | 0 |
| `backend/app/models/operation.py` | 23 | 0 |
| `backend/app/models/personnel.py` | 20 | 0 |
| `backend/app/models/production.py` | 21 | 0 |
| `backend/app/models/safety.py` | 20 | 0 |
| `backend/app/models/spec.py` | 32 | 0 |
| `backend/app/models/spec_doc.py` | 54 | 0 |
| `backend/app/models/spec_vec.py` | 19 | 0 |
| `backend/app/models/user.py` | 21 | 0 |
| `backend/app/routers/__init__.py` | 0 | 0 |
| `backend/app/routers/agent.py` | 211 | 0 |
| `backend/app/routers/agent_doc.py` | 637 | 0 |
| `backend/app/routers/agent_eval.py` | 715 | 0 |
| `backend/app/routers/agent_online.py` | 307 | 0 |
| `backend/app/routers/agent_vector.py` | 238 | 0 |
| `backend/app/routers/auth.py` | 54 | 0 |
| `backend/app/routers/dashboard.py` | 133 | 0 |
| `backend/app/routers/devices.py` | 189 | 0 |
| `backend/app/routers/operations.py` | 166 | 0 |
| `backend/app/routers/personnel.py` | 208 | 0 |
| `backend/app/routers/production.py` | 157 | 0 |
| `backend/app/routers/safety.py` | 365 | 0 |
| `backend/app/routers/system.py` | 147 | 0 |
| `backend/app/schemas/__init__.py` | 0 | 0 |
| `backend/app/schemas/agent.py` | 7 | 0 |
| `backend/app/schemas/auth.py` | 30 | 0 |
| `backend/app/schemas/common.py` | 33 | 0 |
| `backend/app/schemas/dashboard.py` | 15 | 0 |
| `backend/app/schemas/device.py` | 48 | 0 |
| `backend/app/schemas/operation.py` | 39 | 0 |
| `backend/app/schemas/personnel.py` | 35 | 0 |
| `backend/app/schemas/production.py` | 39 | 0 |
| `backend/app/schemas/safety.py` | 73 | 0 |
| `backend/app/services/__init__.py` | 5 | 0 |
| `backend/app/services/devices.py` | 79 | 0 |
| `backend/app/services/operation.py` | 127 | 0 |
| `backend/app/services/production.py` | 44 | 0 |
| `backend/app/services/renumber.py` | 27 | 0 |
| `backend/data/zhikuangyun.db` | 0 | 0 |
| `backend/eval/rag_eval_report.md` | 41 | 0 |
| `backend/eval/rag_eval_set.json` | 146 | 0 |
| `backend/requirements.txt` | 14 | 0 |
| `backend/scripts/build_vector_index.py` | 30 | 0 |
| `backend/scripts/eval_rag.py` | 214 | 0 |
| `backend/scripts/init_db.py` | 131 | 0 |
| `backend/scripts/refresh_data.py` | 61 | 0 |
| `backend/tests/conftest.py` | 36 | 0 |
| `backend/tests/test_basic.py` | 67 | 0 |
| `docker-compose.yml` | 26 | 0 |
| `docs/design.md` | 102 | 0 |
| `frontend/Dockerfile` | 13 | 0 |
| `frontend/index.html` | 13 | 0 |
| `frontend/nginx.conf` | 16 | 0 |
| `frontend/nginx.docker.conf` | 20 | 0 |
| `frontend/package-lock.json` | 1902 | 0 |
| `frontend/package.json` | 26 | 0 |
| `frontend/src/App.vue` | 6 | 0 |
| `frontend/src/api/index.js` | 117 | 0 |
| `frontend/src/api/request.js` | 61 | 0 |
| `frontend/src/assets/main.css` | 173 | 0 |
| `frontend/src/assets/mine-hero.png` | 0 | 0 |
| `frontend/src/layouts/MainLayout.vue` | 148 | 0 |
| `frontend/src/main.js` | 23 | 0 |
| `frontend/src/router/index.js` | 98 | 0 |
| `frontend/src/stores/auth.js` | 49 | 0 |
| `frontend/src/views/Agent.vue` | 1811 | 0 |
| `frontend/src/views/AgentSearch.vue` | 1778 | 0 |
| `frontend/src/views/Dashboard.vue` | 483 | 0 |
| `frontend/src/views/Devices.vue` | 444 | 0 |
| `frontend/src/views/Login.vue` | 307 | 0 |
| `frontend/src/views/Operations.vue` | 449 | 0 |
| `frontend/src/views/Personnel.vue` | 789 | 0 |
| `frontend/src/views/Production.vue` | 408 | 0 |
| `frontend/src/views/Safety.vue` | 683 | 0 |
| `frontend/src/views/System.vue` | 501 | 0 |
| `frontend/vite.config.js` | 22 | 0 |
| `frontend/vite.config.js.timestamp-1793328450724-46d10b051813.mjs` | 27 | 0 |
| `start.bat` | 104 | 0 |
| `stop.bat` | 27 | 0 |
| `智矿云.url` | 3 | 0 |

---

### 提交规范说明


- 采用 Conventional Commits 风格的提交以 `feat / fix / docs / chore` 前缀标识；早期存在 `更改`、`删除文件 xxx` 等自动生成信息，属平台侧同步提交，未做历史重写。
- 迭代阶段：项目初始化（10-30）→ Vite 忽略规则与首次同步（10-30、11-06）→ RAG 检索链路（11-07）→ Agent 验收补齐（11-09）→ 在线凭据与端到端实测（11-09）→ **MCP 协议服务与多智能体协同研判（11-13，第 12 次提交）**。
- 第 12 次提交已将此前工作区未跟踪的全部新增内容纳入版本库（含 MCP 服务端/客户端、多智能体协同、安全数据刷新、相关测试与前端页面），并与远端 `origin/master` 同步；至此源码包、git 日志、远端仓库三者一致。

