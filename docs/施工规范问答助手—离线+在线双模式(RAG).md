# 施工规范问答助手 — 离线 + 在线双模式（含 RAG）

---

## 项目背景

“**施工规范问答助手**”提供两种问答模式，可一键切换：

- **离线模式（混合检索）**：本地规范知识库，关键词 + 向量语义融合检索（bge-small-zh-v1.5，离线 ONNX 推理），返回条文原文 + 出处（规程名 + 条号）。
- **AI 在线模式（RAG）**：接入通义千问 **Qwen3.8-Max**，**先检索本地规范条文作为上下文（RAG），再让大模型基于条文作答**，支持思考过程可见、流式输出（SSE），并在回答后给出真实的条号引用。

---

## 技术栈（与实际项目一致）

- 前端：Vue 3 + Vite + Element Plus + Element Plus Icons + Pinia + Axios
- 后端：FastAPI + SQLAlchemy + **SQLite**（`t_spec_article` / `t_qa_log` / `t_spec_article_vec`）
- 在线问答：`openai` 库的 `AsyncOpenAI`（DashScope OpenAI 兼容接口）
- 向量化：`fastembed`（ONNX 推理，**无 PyTorch**），模型 `BAAI/bge-small-zh-v1.5`（512 维）
- 后端统一前缀：`/api/v1`，故助手相关接口实际为 `/api/v1/agent/*`

---

## 架构

```
离线模式：
  用户问题 → [向量语义 + 关键词融合] 检索 t_spec_article_vec/t_spec_article
           → 模板拼装答案 + 引用条文（不走大模型）

在线模式（RAG）：
  用户问题 → ① 向量检索本地规范条文 top-5（search()）
           → ② 拼接为 RAG 上下文注入 system prompt
           → ③ AsyncOpenAI 调 Qwen3.8-Max（enable_thinking）
           → ④ SSE 流式返回 思考/回答/引用来源
```

---

## 后端接口（全部位于 `/api/v1/agent`）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/agent/ask` | 离线问答（纯关键词，兜底用） |
| POST | `/agent/ask-hybrid` | 离线问答（向量 + 关键词融合，优先调用；索引缺失时自动降级为 `/agent/ask`） |
| GET  | `/agent/hot-questions` | 常见问题 |
| GET  | `/agent/categories` | 分类统计 |
| GET  | `/agent/history` | 我的问答记录 |
| GET  | `/agent/health` | 在线模型连通性检测 |
| POST | `/agent/ask-online` | **在线 RAG 问答（SSE 流式）** |
| GET  | `/agent/vector-status` | 语义索引状态（总数 / 已索引 / 是否就绪） |
| POST | `/agent/reindex` | 重建向量索引（条文 + 上传资料片段，仅 admin） |
| POST | `/agent/documents` | 上传资料（.txt/.md/.markdown），自动分块并建向量（仅 admin） |
| GET  | `/agent/documents` | 已导入资料列表 |
| GET  | `/agent/documents/{id}/chunks` | 查看某份资料的分块内容与切分参数 |
| PUT  | `/agent/documents/{id}` | 更新资料：重新分块 + 索引同步（仅 admin） |
| DELETE | `/agent/documents/{id}` | 删除资料：连同分块与向量一起删除（仅 admin） |
| POST | `/agent/documents/{id}/reindex` | 重建该资料的向量（仅 admin） |
| POST | `/agent/documents/reindex-all` | 重建全部上传资料向量（仅 admin） |
| POST | `/agent/search` | **独立检索**：`top_k`/`mode`/`source`/权重/阈值可调，不调用生成模型 |
| POST | `/agent/articles` | 新增条文（仅 admin） |
| PUT  | `/agent/articles/{id}` | 修改条文并失效其旧向量（仅 admin） |
| DELETE | `/agent/articles/{id}` | 删除条文及其向量（仅 admin） |

> 鉴权：以上接口均依赖 `get_current_user`；标“仅 admin”的额外要求 `admin` 角色。

---

## 在线模式 RAG 实现（`agent_online.py`）

### 流程

```python
@router.post("/ask-online")
async def ask_online(body, db: Session = Depends(get_db), _=Depends(get_current_user)):
    client = _new_client(_api_key())
    started = time.perf_counter()

    # ① 检索本地规范条文作为 RAG 上下文
    context, rag_citations = _retrieve_context(body.question, db)   # 向量 top-5

    async def event_stream():
        stream = await client.chat.completions.create(
            model=QWEN_MODEL,
            messages=_build_messages(body, context),   # ② 注入上下文
            stream=True,
            extra_body={"enable_thinking": True},
        )
        async for chunk in stream:
            ...
        yield _sse({                                  # ④ 回传引用
            "type": "done",
            "confidence": "high",
            "thinking_elapsed": ...,
            "elapsed_ms": ...,
            "retrieved": len(rag_citations),
            "citations": rag_citations,
        })

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)
```

### 检索与上下文拼接（`_retrieve_context`）

- 调用 `app.core.vector_store.search(db, question, top_k=5)`（bge 语义召回）
- 拼成 `[i] 《规程名》条号（分类）《标题》\n正文` 形式
- 索引未建时返回空 → 模型凭自身知识作答（**自动降级，不报错**）
- 引用结构与离线一致：`{id, spec, article_no, category, title, content, score}`

### system prompt 中的 RAG 指令（在原有提示词末尾追加）

```
## 本次检索到的相关规范条文（RAG 上下文）
请优先依据以下条文作答，并在回答结尾用「参考：《规程名》第X条」逐条标注出处；
若条文不足以回答，请如实说明并给出通用安全建议，严禁编造不存在的条号或条文。
```

### SSE 事件格式

```
data: {"type": "thinking", "content": "让我分析一下..."}        // 多条
data: {"type": "answer",   "content": "根据《煤矿安全规程》..."}  // 多条
data: {"type": "done", "confidence": "high", "retrieved": 5,
       "citations": [{ "id":1,"spec":"《煤矿安全规程》","article_no":"第一百八十条",
                       "category":"瓦斯防治","title":"...","content":"...","score":0.681 }]}
data: {"type": "error", "message": "..."}
data: [DONE]
```

### 配置项

- `QWEN_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"`
- `QWEN_MODEL`：默认 `qwen3.8-max`，可用环境变量 `DASHSCOPE_MODEL` 覆盖
- `DASHSCOPE_API_KEY`：从系统环境变量或 `backend/.env` 读取
- 超时 120 秒；`X-Accel-Buffering: no` 保证 SSE 不被 Nginx 缓冲

---

## 资料入库、分块与索引生命周期（R-01 / R-02 / R-03 / R-08）

### 支持格式与校验（`_read_upload`）

- 明确声明支持 `.txt` / `.md` / `.markdown`
- 不支持的格式 → 400「不支持的文件格式」；空文件 → 400「文件内容为空」；
  超过 20MB → 400；编码无法识别 → 400（依次尝试 utf-8 / gbk / utf-16）
- 正文字符数上限 200 万字 → 400
- 重复导入校验：同一文件（内容 SHA-256 相同）已存在 → 409，提示首次导入时间与资料名；
  早期无哈希的历史数据按「同名 + 同字数」兜底判定

### 分块（`app/core/chunker.py`，R-02）

- 先按句末标点（。！？；）与换行切成句子，避免切断语义
- 再贪心合并到不超过 `chunk_size`，新片段开头继承上一片段末尾 `overlap` 个字符
- 单句超长时强制按长度切，避免超长片段稀释向量
- 默认 `chunk_size=300 / overlap=60`，可通过查询参数调整（80~1200 / 0~200）
- 分块内容与切分参数可通过 `GET /agent/documents/{id}/chunks` 直接查看

### 向量与来源（R-03）

- 片段存 `t_spec_chunk`，向量存 `t_spec_chunk_vec`（512 维 float32 BLOB）
- 引用统一结构含 `source_type`（`article`/`doc`）、`doc_name`、`chunk_index`，
  可追溯到具体资料与片段编号

### 索引同步（R-08）

| 操作 | 行为 |
|---|---|
| 上传资料 | 分块后**增量**建向量（`index_chunks`） |
| 更新资料 | 先删旧分块与其向量，再重新分块并建向量，失效内容不再被召回 |
| 删除资料 | 删除分块 + 向量（`delete_doc_vecs`） |
| 修改/删除条文 | 同步删除该条文的向量 |
| 全量重建 | `POST /agent/reindex` 同时重建条文与资料片段 |

---

## 独立检索接口（R-04）

`POST /agent/search` 只做检索、不调用生成模型，所有参数可调，便于对比：

```json
{
  "question": "临时用电线路要用什么电缆？",
  "top_k": 5,
  "mode": "hybrid",     // vector 纯语义 / keyword 纯关键词 / hybrid 融合
  "source": "all",      // all / article 仅条文 / doc 仅上传资料
  "w_vec": 0.55, "w_kw": 0.45,
  "vec_floor": 0.30
}
```

返回候选列表，每项含 `source_type / doc_name / article_no / chunk_index / content`
以及 `score（融合）`、`vector_score`、`keyword_score`、`matched_keywords`，
可以直接核对“检索到了什么、来自哪里、分数多少”，用于区分检索问题与生成问题。

---

## 评估问题集与跑分（R-09）

- 固定问题集：`backend/eval/rag_eval_set.json`（v2.0，21 题：6 题内置条文直接可答 + 2 题同义改写 + 2 题资料外 + 4 题上传要点摘录 + 7 题上传法规全文）
- 问题集以 JSON 为维护入口：后端启动时自动与库表同步（新增缺失题、按 JSON 校正预期依据、保留人工启停状态）
- 跑分脚本：`backend/eval_rag.py`（先启动后端，再执行 `python eval_rag.py`）
- 统计三项指标：检索命中率、有依据回答比例、资料外问题处理情况
- 同时输出 `hybrid / vector / keyword` 三种模式的参数对比
- 报告输出到 `backend/eval/rag_eval_report.md`

最近一次实测（v2.0，21 题）：可回答题 19 题检索命中率 100%（19/19），
资料外题 2 题均明确说明资料不足且未伪造引用。
全套跑分耗时 **0.41s**（优化前 15.6s），逐题命中 / 有据 / 规则结论与优化前完全一致。

---

## 向量层（`app/core/embedding.py` + `app/core/vector_store.py` + `app/core/search_cache.py`）

- 模型：`BAAI/bge-small-zh-v1.5`，512 维，约 90 MB（ONNX）
- 缓存目录：**默认 `D:\zhikuangyun\.model_cache\fastembed`**，可用环境变量 `EMBED_CACHE_DIR` 覆盖
- 向量存储：表 `t_spec_article_vec`（`article_id` / `model` / `dim` / `vec` BLOB），随主库 SQLite 存放
- 建索引：`python build_vector_index.py`（首次会下载模型到缓存目录）
- 融合打分：`0.55 × 语义余弦 + 0.45 × 归一化关键词分`；语义低于阈值 0.30 的条目不参与融合
- **语料快照（`search_cache.py`）**：条文/分块的文本、分词结果与 `(N,512)` 连续向量矩阵常驻内存，
  启动时预热；靠数据库签名（行数 / id 摘要 / 正文总字数）自动检测语料变化并重建，
  向量写入后另有显式失效。单次检索 184ms → 7.8ms，是评估从 15.6s 降到 0.41s 的主要原因。
- **一次检索多模式复用**：`run_search_multi` 只构建一次候选池，
  `vector / keyword / hybrid` 各自重算加权与排序，评估不再一题跑三遍全量检索。

---

## 前端改造（`src/views/Agent.vue` + `src/api/index.js`）

### 模式切换

- `el-radio-group`：`离线模式` / `AI 在线模式`，切换时加载对应历史（见下方记忆）
- 顶部 `el-tag`：离线「本地规范知识库 · 离线可用」（绿）/ 在线「Qwen3.8-Max · 深度推理」（橙）

### 在线模式 SSE 流式

- 用原生 `fetch` + `ReadableStream` 读 `/agent/ask-online`（不走 axios）
- 事件处理：`thinking` → 思考区；`answer` → 回答区；`done` → 写入 `confidence / thinkingElapsed / elapsed_ms / citations`；`error` → 提示
- 思考过程区：默认展开、可折叠、浅黄背景（`#fffbe6`），头部显示“思考过程 + 耗时”，流式末尾闪烁光标 `|`
- 两阶段状态：先“AI 正在深度推理…”，再“正在生成回答…”
- 红色「停止生成」按钮：`AbortController.abort()` 中止 fetch

### 引用来源

- `done.citations` 直接复用页面已有的「引用来源」卡片（任何带 `citations` 的消息都会渲染），在线回答自动展示真实条号

### 右侧面板新增

- **AI 模型卡片**（在线模式）：模型名、模式、超时、连接状态 + 「检测」按钮（调 `agentHealthCheck`）
- **语义索引状态**（离线模式知识库卡片下）：`已就绪 32/32` / `未建立` + 管理员「重建」按钮（调 `agentReindex`）；同时展示资料片段索引 `x/y`
- **资料管理（RAG）卡片**：管理员可上传 .txt/.md（自动分块建索引）；每份资料显示片段数/字数/已索引数，提供「分块」「重建」「删除」
- **分块查看弹窗**：按片段编号列出内容，并显示该资料的 `chunk_size` / `chunk_overlap`
- **检索测试（独立）卡片**：输入问题 + 拖动 K（1~10）+ 切换融合/语义/关键词，执行后列出候选的来源、片段编号与三项分数（融合/语义/关键词），用于现场对比召回效果

### 引用展示

引用卡片统一渲染：条文显示「规程名 + 条号」，上传资料显示「资料名 + 片段 #N」，均带相似度分数。

### 对话记忆（localStorage，两种模式各自保存）

- 进入页面 / 切换模式：自动恢复上次对话；仅首次进入显示欢迎语
- 「清空对话」：清除当前模式本地存储并回到欢迎语
- 单条删除：悬停消息出现删除按钮，删除提问时连带其下回复一起删除
- 每轮问答结束、停止生成、删除后写入 `localStorage`（key：`zk_agent_chat_offline` / `zk_agent_chat_online`，上限 60 条）

### 消息对象

```js
{
  role: 'user' | 'assistant',
  text: '',                  // 回答 / 提问正文
  thinking: '',              // 思考过程文本（在线）
  thinkingExpanded: true,
  thinkingElapsed: 0,
  citations: [],             // 引用来源（离线/在线通用）：{id,spec,article_no,category,title,content,score,matched_keywords?}
  confidence: null,          // high | medium | low
  elapsed_ms: undefined,
  mode: 'online' | 'offline',
  used_vector: false,        // 离线混合检索是否命中语义
  retrieved: undefined,      // 在线 RAG 实际检索到的条数
  streaming: false,
}
```

### `@/api` 追加

```js
export const agentHealthCheck = () => request.get('/agent/health')
export const agentAskHybrid  = (data) => request.post('/agent/ask-hybrid', data)
export const agentVectorStatus = () => request.get('/agent/vector-status')
export const agentReindex = () => request.post('/agent/reindex')
```

> 注意：在线问答本身不走 axios（需原生 fetch 读 SSE），其余接口用 axios。

---

## 启动 / 重建索引

```powershell
# 后端
cd d:\zhikuangyun\zhikuangyun\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010

# 首次使用在线语义检索：建向量索引（仅需一次，之后随条文变更再跑）
python build_vector_index.py

# 前端
cd d:\zhikuangyun\zhikuangyun\frontend
npm run dev
```

一键：`start.bat`（自动选中项目 `.venv` 并拉起前后端）。

---

## 注意事项 / 与现有代码的一致性

1. **离线逻辑不破坏**：`agent.py` 的 `_tokens/_score/_build_answer` 被 `agent_vector.py` 复用，新增混合检索与 RAG 均为独立新增文件/接口。
2. **前缀匹配**：实际路由前缀为 `/api/v1`，前端 `baseURL` 也是 `/api/v1`，调用路径为 `/agent/...`（非文档早期版本的 `/api/agent/...`）。
3. **模型名**：文档早期写的 `qwen-max-latest` 在本账号不存在；实际默认 `qwen3.8-max`（可用 `DASHSCOPE_MODEL` 覆盖）。
4. **SSE 用原生 fetch**：不使用 axios 处理 ReadableStream。
5. **AbortController**：在线模式必须支持“停止生成”。
6. **思考与回答分开展示**：思考区在上，回答区在下。
7. **流式光标**：文字末尾加 `|`，完成后移除。
8. **Nginx 兼容**：SSE 路径需 `proxy_buffering off`（已通过 `X-Accel-Buffering: no` 响应头兜底）。
9. **`@/api` 只追加**，不改已有函数。
10. **向量模型文件在 D 盘**：默认 `D:\zhikuangyun\.model_cache\fastembed`，不在 C 盘、不在项目目录、不进 git。

> 以上描述与实际代码（`backend/app/routers/agent_online.py`、`agent_vector.py`、`core/embedding.py`、`core/vector_store.py`、`models/spec_vec.py`、`frontend/src/views/Agent.vue`、`frontend/src/api/index.js`）完全一致，前后端已对齐。
