import {
  state, persist, ok, fail, codeFail, paginate, num, str, nowIso, fmtDateTime,
  nextSeq, prepend, currentUser, mineName, safeJson, DEMO_MONTH,
} from './core'
import { route } from './router'
import { searchCandidates, toCitation, askAnswer, vectorStatus } from './rag'
import { businessText, toolResult } from './mcp'
import { sseResponse } from './sse'

const HOT_QUESTIONS = [
  '瓦斯浓度超过多少必须撤人？',
  '井下爆破的警戒距离是多少？',
  '局部通风机三专两闭锁是什么？',
  '采掘工作面发生透水征兆时应如何处置？',
  '带式输送机必须装设哪些保护装置？',
  '目前有哪些未处理报警，应按哪条规程处置？',
  '井下人员定位显示哪些区域人员集中？',
  '暴雨预警期间露天作业需要停工吗？',
]

function paramInt(v, def, min, max) {
  const n = num(v, def)
  return Math.min(max, Math.max(min, Math.floor(n)))
}

function splitText(text, parts = 5) {
  const s = str(text)
  if (!s) return ['']
  const size = Math.ceil(s.length / parts)
  const out = []
  for (let i = 0; i < s.length; i += size) out.push(s.slice(i, i + size))
  return out
}

function pendingStat() {
  const alerts = state.t_alert || []
  const pending = alerts.filter((a) => num(a.status) === 0)
  const levels = { 1: 0, 2: 0, 3: 0 }
  for (const a of pending) levels[num(a.level, 1)]++
  return { total: pending.length, levels }
}

function latestMetric(type) {
  return (state.t_safety_metric || []).find((m) => m.metric_type === type)
}

function agentAnswer(question) {
  const p = pendingStat()
  const gas = latestMetric('瓦斯')
  const co = latestMetric('一氧化碳')
  const cands = searchCandidates(question, 3, 'hybrid', 'all')
  const cites = cands.map(toCitation)
  const top = cites[0]
  const citeLine = cites.length
    ? cites.map((c, i) => `${i + 1}. 《${c.spec}》${c.article_no}《${c.title}》（相关度 ${c.score}）`).join('\n')
    : '暂未检索到直接相关条文。'
  const answer = `## 一、研判结论\n\n`
    + `当前 ${mineName(1)} 未处理报警 **${p.total} 条**，其中严重 ${p.levels[3]} 条、一般 ${p.levels[2]} 条、提示 ${p.levels[1]} 条。`
    + `最新瓦斯监测 ${gas?.metric_value ?? '—'}%（${gas?.zone_code ?? '—'}），一氧化碳 ${co?.metric_value ?? '—'}ppm（${co?.zone_code ?? '—'}）。\n\n`
    + `针对「${question}」，建议先按规程核对阈值，再执行“停止作业 → 切断电源 → 撤出人员 → 复测确认”的处置顺序，并留存处置记录。\n\n`
    + `## 二、规程依据\n\n${citeLine}\n\n`
    + `## 三、下一步建议\n\n`
    + `1. 立即通知当班安全员核实报警区域人员与设备状态；\n`
    + `2. 对超限点位加密监测，复测未恢复正常前不得恢复作业；\n`
    + `3. 将处置过程与复测结果录入系统，形成闭环。`
  return { answer, citations: cites }
}

function buildAgentEvents(question, mode, toolSource) {
  const events = []
  const source = toolSource === 'mcp' ? 'mcp' : 'local'
  if (toolSource === 'mcp') {
    events.push({
      type: 'mcp',
      transport: 'inprocess',
      protocol_version: '2025-03-26',
      server: { name: 'zhikuangyun-mcp', version: '1.0.0' },
      session_id: 'demo-mcp-session',
      tools: ['knowledge_search', 'business_query', 'weather_query', 'safety_summary', 'weather_alarm_query', 'rainfall_nowcast_query'],
    })
  }
  if (mode === 'thinking') {
    events.push({ type: 'thinking', content: '先判断问题涉及的业务实体：报警、监测指标与人员定位。' })
    events.push({ type: 'thinking', content: '需要用真实数据校验，再检索规程条款，避免编造条号。' })
  }
  events.push({ type: 'think', content: '第 1 步：查询当前未处理报警与关键监测指标。' })
  events.push({ type: 'tool', round: 1, name: 'business_query', args: { entity: 'alerts', limit: 5 }, source })
  events.push({ type: 'tool_result', ok: true, content: `✓ 成功\n${businessText('alerts', 5).slice(0, 320)}` })
  events.push({ type: 'think', content: '第 2 步：检索与问题相关的规程条文，核对阈值与处置要求。' })
  events.push({ type: 'tool', round: 2, name: 'knowledge_search', args: { question, top_k: 3 }, source })
  const first = searchCandidates(question, 3, 'hybrid', 'all')
  events.push({
    type: 'tool_result',
    ok: true,
    content: `✓ 成功\n${first.map((c, i) => `[${i + 1}] ${c.spec}${c.article_no}（${c.score}）`).join('\n') || '未命中条文'}`,
  })
  const built = agentAnswer(question)
  for (const piece of splitText(built.answer, 6)) {
    events.push({ type: 'answer', content: piece })
  }
  events.push({
    type: 'done',
    tool_rounds: 2,
    tool_calls: 2,
    elapsed_ms: 2100 + Math.floor(Math.random() * 900),
    status: 'success',
    termination_reason: 'model_done',
    tool_source: source,
    citations: built.citations,
  })
  return events
}

function buildMultiEvents(question) {
  const p = pendingStat()
  const plan = {
    scenario: `围绕「${question}」核查报警、规程与气象条件，形成处置建议`,
    source: 'model',
    assignments: [
      {
        role: 'data_agent', name: '安全生产数据员',
        task: `查询未处理报警（当前 ${p.total} 条）、监测指标、人员定位与产量计划`,
        depends_on: [], tools: ['business_query', 'safety_summary'],
      },
      {
        role: 'policy_agent', name: '规程检索员',
        task: '依据报警类型检索规范条文，提取阈值与停工撤人依据',
        depends_on: ['data_agent'], tools: ['knowledge_search'],
      },
      {
        role: 'weather_agent', name: '外部气象员',
        task: '查询矿区实时天气、气象预警与未来 2 小时降水',
        depends_on: [], tools: ['weather_query', 'weather_alarm_query', 'rainfall_nowcast_query'],
      },
    ],
  }
  const events = [
    { type: 'stage', phase: 'start', label: '协调 Agent 正在拆解研判任务' },
    { type: 'plan', scenario: plan.scenario, source: 'model', assignments: plan.assignments },
    { type: 'stage', phase: 'work', label: '专业智能体开始并行取数' },
    { type: 'agent_start', role: 'data_agent', name: '安全生产数据员', task: plan.assignments[0].task, tools: plan.assignments[0].tools, depends_on: [] },
    { type: 'agent_start', role: 'weather_agent', name: '外部气象员', task: plan.assignments[2].task, tools: plan.assignments[2].tools, depends_on: [] },
    { type: 'agent_delta', role: 'data_agent', kind: 'reasoning', text: '先查未处理报警与最新瓦斯、一氧化碳指标，确认风险最集中的区域。' },
    { type: 'agent_tool', role: 'data_agent', name: 'business_query', args: { entity: 'alerts', limit: 5 }, ok: true, brief: `未处理报警 ${p.total} 条，严重 ${p.levels[3]} 条` },
    { type: 'agent_delta', role: 'weather_agent', kind: 'reasoning', text: '查询矿区天气与气象预警，判断是否影响井下与露天作业。' },
    { type: 'agent_tool', role: 'weather_agent', name: 'weather_query', args: { city: '大同' }, ok: true, brief: '晴间多云，无强降水' },
    { type: 'agent_start', role: 'policy_agent', name: '规程检索员', task: plan.assignments[1].task, tools: plan.assignments[1].tools, depends_on: ['data_agent'] },
  ]
  const policyCands = searchCandidates(question, 3, 'hybrid', 'all')
  events.push({ type: 'agent_tool', role: 'policy_agent', name: 'knowledge_search', args: { question, top_k: 3 }, ok: true, brief: policyCands.map((c) => `${c.article_no}(${c.score})`).join('、') || '未命中' })
  events.push({ type: 'agent_delta', role: 'policy_agent', kind: 'content', text: '已定位到瓦斯与爆破处置条款，阈值与停工撤人要求明确。' })
  const dataSummary = `未处理报警 ${p.total} 条（严重 ${p.levels[3]} / 一般 ${p.levels[2]} / 提示 ${p.levels[1]}）；最新瓦斯 ${latestMetric('瓦斯')?.metric_value ?? '—'}%，一氧化碳 ${latestMetric('一氧化碳')?.metric_value ?? '—'}ppm。`
  const policySummary = policyCands.length
    ? policyCands.map((c) => `《${c.spec}》${c.article_no}`).join('、')
    : '知识库未检索到直接相关条款'
  events.push({ type: 'agent_done', role: 'data_agent', name: '安全生产数据员', ok: true, summary: dataSummary, elapsed_ms: 640, tool_calls: 1, citations: [] })
  events.push({ type: 'agent_done', role: 'weather_agent', name: '外部气象员', ok: true, summary: '矿区晴间多云，无生效暴雨预警，未来 2 小时无明显降水。', elapsed_ms: 520, tool_calls: 1, citations: [] })
  events.push({ type: 'agent_done', role: 'policy_agent', name: '规程检索员', ok: true, summary: `命中依据：${policySummary}`, elapsed_ms: 780, tool_calls: 1, citations: policyCands.slice(0, 2).map(toCitation) })
  events.push({
    type: 'blackboard',
    entries: [
      { role: 'data_agent', name: '安全生产数据员', summary: dataSummary, ok: true, derived_from: [] },
      { role: 'policy_agent', name: '规程检索员', summary: `命中依据：${policySummary}`, ok: true, derived_from: ['data_agent'] },
      { role: 'weather_agent', name: '外部气象员', summary: '矿区晴间多云，无生效暴雨预警。', ok: true, derived_from: [] },
    ],
  })
  events.push({ type: 'stage', phase: 'review', label: '审核汇总 Agent 正在校验事实与引用' })
  const answer = `## 协同研判结论\n\n`
    + `1. **数据面**：${dataSummary}\n`
    + `2. **规程面**：${policySummary}。瓦斯达到 1.0% 必须停止电钻打眼、爆破点 20m 内严禁爆破；达到 1.5% 必须停工、撤人、断电。\n`
    + `3. **气象面**：当前无暴雨预警，井下作业仍需关注井口排水与边坡稳定。\n\n`
    + `**处置建议**：立即核实超限区域人员，按规程执行停工撤人；复测正常并经安全员确认后方可恢复作业。`
  events.push({ type: 'stage', phase: 'answer', label: '审核汇总 Agent 正在输出结论' })
  for (const piece of splitText(answer, 5)) events.push({ type: 'answer', content: piece })
  events.push({ type: 'citations', citations: policyCands.slice(0, 1).map(toCitation) })
  events.push({
    type: 'done',
    run_id: null,
    status: 'success',
    termination_reason: 'model_done',
    elapsed_ms: 3200,
    agent_count: 3,
    tool_calls: 3,
    plan_source: 'model',
    draft: false,
  })
  return { events, plan, answer, citations: policyCands.slice(0, 2).map(toCitation), dataSummary, policySummary }
}

function docView(d) {
  return {
    id: d.id,
    name: d.name,
    source_format: d.source_format,
    char_count: num(d.char_count),
    chunk_count: num(d.chunk_count),
    chunk_size: num(d.chunk_size, 300),
    chunk_overlap: num(d.chunk_overlap, 60),
    indexed: num(d.indexed),
    created_at: d.created_at ?? null,
    updated_at: d.updated_at ?? null,
  }
}

function articleView(a) {
  return {
    id: a.id,
    spec_name: a.spec_name,
    article_no: a.article_no,
    title: a.title,
    category: a.category ?? null,
    keywords: a.keywords ?? null,
    content: a.content,
    indexed: true,
  }
}

function articleCategories() {
  const map = {}
  for (const a of state.t_spec_article || []) {
    const c = a.category || '未分类'
    map[c] = (map[c] || 0) + 1
  }
  return map
}

async function readFileText(file) {
  try {
    if (file && typeof file.text === 'function' && Number(file.size || 0) < 2 * 1024 * 1024) {
      return await file.text()
    }
  } catch (e) { /* ignore */ }
  return ''
}

async function handleDocUpload(ctx, replaceId) {
  const form = ctx.body
  const file = form && typeof form.get === 'function' ? form.get('file') : null
  if (!file || !file.name) return fail(400, '请上传文件')
  const name = str(file.name)
  const size = num(file.size)
  const ext = (name.split('.').pop() || '').toLowerCase()
  const allowed = ['txt', 'md', 'markdown', 'pdf', 'docx', 'doc']
  if (!allowed.includes(ext)) return fail(400, `不支持的文件格式：.${ext}`)
  if (replaceId === null && (state.t_spec_document || []).some((d) => d.name === name)) {
    return fail(409, `该文件已于 ${(state.t_spec_document || []).find((d) => d.name === name)?.created_at || '之前'} 导入过（${name}），不允许重复导入`)
  }
  const chunkSize = paramInt(ctx.query.chunk_size, 300, 80, 1200)
  const overlap = paramInt(ctx.query.overlap, 60, 0, 200)
  let text = await readFileText(file)
  if (!text) {
    text = `【演示资料】${name}\n\n本文件为纯静态演示环境生成的占位内容，用于展示分块、向量索引与检索问答流程。\n`
      + `文件大小约 ${(size / 1024).toFixed(1)} KB。正式环境将由后端解析 PDF/Word 正文后按 ${chunkSize} 字切块。`
  }
  text = text.slice(0, 2000000)
  const step = Math.max(1, chunkSize - overlap)
  let chunksText = []
  for (let i = 0; i < text.length; i += step) {
    chunksText.push(text.slice(i, i + chunkSize))
    if (chunksText.length >= 400) break
  }
  if (!chunksText.length) chunksText = [text]
  let doc
  if (replaceId !== null) {
    doc = (state.t_spec_document || []).find((d) => num(d.id) === num(replaceId))
    if (!doc) return fail(404, '资料不存在')
    delete state.__docChunks[doc.id]
    state.t_spec_chunk = (state.t_spec_chunk || []).filter((c) => num(c.doc_id) !== num(doc.id))
    doc.name = name
    doc.source_format = ext
    doc.char_count = text.length
    doc.chunk_count = chunksText.length
    doc.chunk_size = chunkSize
    doc.chunk_overlap = overlap
    doc.indexed = chunksText.length
    doc.updated_at = nowIso()
  } else {
    doc = {
      id: nextSeq('doc'),
      name,
      source_format: ext,
      char_count: text.length,
      chunk_count: chunksText.length,
      chunk_size: chunkSize,
      chunk_overlap: overlap,
      indexed: chunksText.length,
      created_by: currentUser().id,
      created_at: nowIso(),
      updated_at: nowIso(),
      content_hash: null,
    }
    state.t_spec_document.unshift(doc)
  }
  const chunks = chunksText.map((content, i) => ({
    id: nextSeq('chunk'),
    doc_id: doc.id,
    chunk_index: i,
    content,
    char_len: content.length,
    created_at: nowIso(),
  }))
  state.t_spec_chunk = [...(state.t_spec_chunk || []), ...chunks]
  state.__docChunks[doc.id] = chunks
  persist()
  return ok({
    doc: docView(doc),
    elapsed_ms: 320 + Math.floor(Math.random() * 400),
    message: replaceId !== null ? '资料已更新并重新分块' : '资料已导入并完成分块',
  })
}

function evalRunPayload(run) {
  return {
    id: run.id,
    created_at: run.created_at,
    mode: run.mode,
    top_k: num(run.top_k, 5),
    with_answer: !!num(run.with_answer, 1),
    run_name: run.run_name,
    case_count: num(run.case_count),
    dataset: { name: run.dataset_name, version: run.dataset_version },
    summary: safeJson(run.summary, {}),
    rows: safeJson(run.rows, []),
    elapsed_ms: num(run.elapsed_ms),
    kb_snapshot: safeJson(run.kb_snapshot, {}),
    human_verdict: null,
  }
}

function flowView(f) {
  return {
    id: f.id,
    name: f.name,
    is_active: !!num(f.is_active),
    nodes: safeJson(f.nodes_json, []),
    edges: safeJson(f.edges_json, []),
    updated_at: f.updated_at ?? null,
  }
}

export const agentRoutes = [
  route('GET', '/agent/health', () => {
    const provider = (state.t_model_provider || []).find((p) => num(p.is_default)) || state.t_model_provider?.[0]
    return ok({
      status: 'ok',
      model: provider?.model || 'deepseek-chat',
      provider: provider?.name || '演示模型服务',
      vector_ready: vectorStatus().ready,
    })
  }),

  route('GET', '/agent/hot-questions', () => ok({ list: HOT_QUESTIONS })),

  route('GET', '/agent/categories', () => {
    const map = articleCategories()
    return ok({
      total: (state.t_spec_article || []).length,
      list: Object.entries(map).map(([category, count]) => ({ category, count })).sort((a, b) => b.count - a.count),
    })
  }),

  route('GET', '/agent/history', (ctx) => {
    const limit = paramInt(ctx.query.limit, 10, 1, 50)
    const list = [...(state.t_qa_log || [])]
      .sort((a, b) => num(b.id) - num(a.id))
      .slice(0, limit)
      .map((r) => ({
        id: r.id,
        question: r.question,
        answer: r.answer,
        matched: num(r.matched),
        source: r.source || 'offline',
        created_at: r.created_at ?? null,
      }))
    return ok({ list })
  }),

  route('DELETE', '/agent/history/:id', (ctx) => {
    const idx = (state.t_qa_log || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return codeFail('记录不存在', 404)
    state.t_qa_log.splice(idx, 1)
    persist()
    return ok({ id: num(ctx.params.id) })
  }),

  route('GET', '/agent/vector-status', () => ok(vectorStatus())),

  route('POST', '/agent/reindex', () => {
    for (const d of state.t_spec_document || []) d.indexed = num(d.chunk_count)
    persist()
    return ok(vectorStatus(), '语义索引已重建')
  }),

  route('GET', '/agent/documents', () => ok({
    total: (state.t_spec_document || []).length,
    list: [...(state.t_spec_document || [])]
      .sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))
      .map(docView),
  })),

  route('POST', '/agent/documents/reindex-all', () => {
    const total = (state.t_spec_document || []).reduce((s, d) => s + num(d.chunk_count), 0)
    for (const d of state.t_spec_document || []) d.indexed = num(d.chunk_count)
    persist()
    return ok({ indexed: total, documents: (state.t_spec_document || []).length })
  }),

  route('POST', '/agent/documents', (ctx) => handleDocUpload(ctx, null)),
  route('PUT', '/agent/documents/:id', (ctx) => handleDocUpload(ctx, ctx.params.id)),

  route('GET', '/agent/documents/:id/chunks', (ctx) => {
    const doc = (state.t_spec_document || []).find((d) => num(d.id) === num(ctx.params.id))
    if (!doc) return fail(404, '资料不存在')
    const chunks = [...(state.__docChunks?.[doc.id] || [])].sort((a, b) => num(a.chunk_index) - num(b.chunk_index))
    return ok({
      doc: docView(doc),
      total: chunks.length,
      list: chunks.map((c) => ({
        id: c.id,
        chunk_index: num(c.chunk_index),
        char_len: num(c.char_len, str(c.content).length),
        content: c.content,
      })),
    })
  }),

  route('DELETE', '/agent/documents/:id', (ctx) => {
    const idx = (state.t_spec_document || []).findIndex((d) => num(d.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '资料不存在')
    const [doc] = state.t_spec_document.splice(idx, 1)
    const count = (state.__docChunks?.[doc.id] || []).length
    delete state.__docChunks[doc.id]
    state.t_spec_chunk = (state.t_spec_chunk || []).filter((c) => num(c.doc_id) !== num(doc.id))
    persist()
    return ok({ message: `已删除《${doc.name}》及其 ${count} 条片段向量` })
  }),

  route('POST', '/agent/documents/:id/reindex', (ctx) => {
    const doc = (state.t_spec_document || []).find((d) => num(d.id) === num(ctx.params.id))
    if (!doc) return fail(404, '资料不存在')
    doc.indexed = num(doc.chunk_count)
    doc.updated_at = nowIso()
    persist()
    return ok({ doc_id: doc.id, indexed: doc.indexed, message: '索引已重建' })
  }),

  route('GET', '/agent/articles', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_spec_article || [])]
    if (q.keyword) {
      const k = str(q.keyword).toLowerCase()
      list = list.filter((a) => ['spec_name', 'article_no', 'title', 'category', 'keywords', 'content']
        .some((f) => str(a[f]).toLowerCase().includes(k)))
    }
    if (q.category) list = list.filter((a) => a.category === q.category)
    list.sort((a, b) => num(a.id) - num(b.id))
    const page = Math.max(1, num(q.page, 1))
    const pageSize = Math.min(200, Math.max(1, num(q.page_size, 100)))
    return ok({
      total: list.length,
      page,
      page_size: pageSize,
      indexed_total: (state.t_spec_article || []).length,
      categories: Object.keys(articleCategories()),
      list: list.slice((page - 1) * pageSize, page * pageSize).map(articleView),
    })
  }),

  route('POST', '/agent/articles', (ctx) => {
    const b = ctx.body || {}
    if (!b.content) return fail(400, '条文内容不能为空')
    const row = {
      id: nextSeq('article'),
      spec_name: b.spec_name || '《煤矿安全规程》',
      article_no: b.article_no || '待补充',
      title: b.title || '新增条文',
      category: b.category || null,
      keywords: b.keywords || null,
      content: b.content,
      created_at: nowIso(),
    }
    state.t_spec_article.push(row)
    persist()
    return ok({ id: row.id, indexed: true, message: '条文已新增' })
  }),

  route('PUT', '/agent/articles/:id', (ctx) => {
    const a = (state.t_spec_article || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!a) return fail(404, '条文不存在')
    for (const k of ['spec_name', 'article_no', 'title', 'category', 'keywords', 'content']) {
      if (ctx.body?.[k] !== undefined) a[k] = ctx.body[k]
    }
    persist()
    return ok({ id: a.id, indexed: true, message: '条文已保存' })
  }),

  route('DELETE', '/agent/articles/:id', (ctx) => {
    const idx = (state.t_spec_article || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '条文不存在')
    state.t_spec_article.splice(idx, 1)
    persist()
    return ok({ message: '条文已删除' })
  }),

  route('POST', '/agent/search', (ctx) => {
    const b = ctx.body || {}
    const question = str(b.question)
    if (!question) return fail(400, '检索问题不能为空')
    const mode = b.mode || 'hybrid'
    if (!['vector', 'keyword', 'hybrid'].includes(mode)) return fail(400, 'mode 只能是 vector / keyword / hybrid')
    const source = b.source || 'all'
    if (!['all', 'article', 'doc'].includes(source)) return fail(400, 'source 只能是 all / article / doc')
    const topK = paramInt(b.top_k, 5, 1, 20)
    const candidates = searchCandidates(question, topK, mode, source)
    return ok({
      question,
      params: {
        top_k: topK, mode, source,
        w_vec: num(b.w_vec, 0.55), w_kw: num(b.w_kw, 0.45), vec_floor: num(b.vec_floor, 0.3),
        vector_ready: vectorStatus().ready,
      },
      total: candidates.length,
      candidates,
      elapsed_ms: 120 + Math.floor(Math.random() * 120),
    })
  }),

  route('POST', '/agent/ask', (ctx) => ok(askAnswer(str(ctx.body?.question), paramInt(ctx.body?.top_k, 3, 1, 5)))),

  route('POST', '/agent/ask-hybrid', (ctx) => {
    const question = str(ctx.body?.question)
    const out = askAnswer(question, paramInt(ctx.body?.top_k, 3, 1, 5))
    return ok({
      ...out,
      recall_ids: out.citations.map((c) => c.id),
      used_vector: true,
    })
  }),

  route('POST', '/agent/ask-online', (ctx) => {
    const q = str(ctx.body?.question)
    const out = askAnswer(q, 3)
    const events = []
    if (ctx.body?.mode !== 'quick') events.push({ type: 'thinking', content: '先检索知识库，再组织回答。' })
    for (const piece of splitText(out.answer, 5)) events.push({ type: 'answer', content: piece })
    events.push({
      type: 'done', confidence: 'high', deep_think: ctx.body?.mode !== 'quick',
      thinking_elapsed: 1.2, elapsed_ms: out.elapsed_ms, citations: out.citations,
    })
    return sseResponse(events, ctx.signal, 25)
  }),

  route('GET', '/agent/sessions', (ctx) => {
    const limit = paramInt(ctx.query.limit, 30, 1, 100)
    const list = [...(state.t_agent_session || [])]
      .sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')))
      .slice(0, limit)
      .map((s) => ({
        id: s.id,
        title: s.title,
        messages: safeJson(s.messages, []),
        created_at: s.created_at ?? null,
        updated_at: s.updated_at ?? null,
      }))
    return ok({ list })
  }),

  route('PUT', '/agent/sessions/:id', (ctx) => {
    const id = num(ctx.params.id)
    const b = ctx.body || {}
    let s = (state.t_agent_session || []).find((x) => num(x.id) === id)
    if (!s) {
      s = {
        id,
        user_id: currentUser().id,
        title: b.title || '新会话',
        messages: JSON.stringify(b.messages || []),
        created_at: nowIso(),
        updated_at: nowIso(),
      }
      state.t_agent_session = [...(state.t_agent_session || []), s]
    } else {
      if (b.title !== undefined) s.title = b.title
      if (b.messages !== undefined) s.messages = JSON.stringify(b.messages)
      s.updated_at = nowIso()
    }
    persist()
    return ok({
      id: s.id,
      title: s.title,
      messages: safeJson(s.messages, []),
      created_at: s.created_at,
      updated_at: s.updated_at,
    })
  }),

  route('DELETE', '/agent/sessions/:id', (ctx) => {
    const idx = (state.t_agent_session || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '会话不存在')
    state.t_agent_session.splice(idx, 1)
    persist()
    return ok({ id: num(ctx.params.id) })
  }),

  route('GET', '/agent/agent-runs', (ctx) => {
    const limit = paramInt(ctx.query.limit, 20, 1, 100)
    const list = [...(state.t_agent_run || [])]
      .sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))
      .slice(0, limit)
      .map((r) => ({
        id: r.id,
        user_id: r.user_id,
        question: r.question,
        answer: r.answer,
        tool_trace: safeJson(r.tool_trace, []),
        tool_rounds: num(r.tool_rounds),
        tool_calls: num(r.tool_calls),
        status: r.status,
        termination_reason: r.termination_reason,
        error_message: r.error_message,
        elapsed_ms: num(r.elapsed_ms),
        created_at: r.created_at,
      }))
    return ok({ total: (state.t_agent_run || []).length, list })
  }),

  route('POST', '/agent/ask-agent', (ctx) => {
    const q = str(ctx.body?.question)
    const events = buildAgentEvents(q, ctx.body?.mode || 'quick', ctx.body?.tool_source || 'local')
    return sseResponse(events, ctx.signal, 28)
  }),

  route('POST', '/agent/multi/ask', (ctx) => {
    const q = str(ctx.body?.question)
    const { events, plan, answer, citations, dataSummary, policySummary } = buildMultiEvents(q)
    const runId = nextSeq('multiRun')
    const run = {
      id: runId,
      user_id: currentUser().id,
      question: q,
      scenario: plan.scenario,
      plan: JSON.stringify(plan),
      plan_source: 'model',
      blackboard: JSON.stringify({
        data_agent: { role: 'data_agent', name: '安全生产数据员', summary: dataSummary, ok: true, derived_from: [] },
        policy_agent: { role: 'policy_agent', name: '规程检索员', summary: `命中依据：${policySummary}`, ok: true, derived_from: ['data_agent'] },
        weather_agent: { role: 'weather_agent', name: '外部气象员', summary: '矿区晴间多云，无生效暴雨预警。', ok: true, derived_from: [] },
      }),
      final_answer: answer,
      status: 'success',
      termination_reason: 'model_done',
      error_message: null,
      agent_count: 3,
      tool_calls: 3,
      elapsed_ms: 3200,
      created_at: nowIso(),
    }
    state.t_multi_agent_run.push(run)
    const roles = [
      ['coordinator', '协调 Agent', 'plan', q, plan.scenario, 520],
      ['data_agent', '安全生产数据员', 'work', plan.assignments[0].task, dataSummary, 640],
      ['weather_agent', '外部气象员', 'work', plan.assignments[2].task, '晴间多云，无暴雨预警', 520],
      ['policy_agent', '规程检索员', 'work', plan.assignments[1].task, `命中依据：${policySummary}`, 780],
      ['reviewer', '审核汇总 Agent', 'review', '汇总事实板并输出结论', answer.slice(0, 120), 740],
    ]
    roles.forEach((r, i) => {
      state.t_multi_agent_step.push({
        id: nextSeq('multiStep'),
        run_id: runId,
        parent_step_id: null,
        seq: i,
        agent_role: r[0],
        agent_name: r[1],
        phase: r[2],
        task: r[3],
        depends_on: '',
        status: 'success',
        tool_trace: '[]',
        result_brief: r[4],
        citations: JSON.stringify(citations),
        error: null,
        elapsed_ms: r[5],
        created_at: nowIso(),
      })
    })
    persist()
    const last = events[events.length - 1]
    last.run_id = runId
    return sseResponse(events, ctx.signal, 32)
  }),

  route('GET', '/agent/multi/runs', (ctx) => {
    const limit = paramInt(ctx.query.limit, 20, 1, 100)
    const list = [...(state.t_multi_agent_run || [])]
      .sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))
      .slice(0, limit)
      .map((r) => ({
        id: r.id,
        question: r.question,
        scenario: r.scenario,
        plan: safeJson(r.plan, {}),
        plan_source: r.plan_source,
        blackboard: safeJson(r.blackboard, {}),
        final_answer: r.final_answer,
        status: r.status,
        termination_reason: r.termination_reason,
        error_message: r.error_message,
        agent_count: num(r.agent_count),
        tool_calls: num(r.tool_calls),
        elapsed_ms: num(r.elapsed_ms),
        created_at: r.created_at,
      }))
    return ok({ total: (state.t_multi_agent_run || []).length, list })
  }),

  route('GET', '/agent/multi/runs/:id', (ctx) => {
    const r = (state.t_multi_agent_run || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!r) return fail(404, '运行记录不存在')
    const steps = (state.t_multi_agent_step || [])
      .filter((s) => num(s.run_id) === num(r.id))
      .sort((a, b) => num(a.seq) - num(b.seq))
      .map((s) => ({
        id: s.id,
        parent_step_id: s.parent_step_id,
        seq: num(s.seq),
        role: s.agent_role,
        name: s.agent_name,
        phase: s.phase,
        task: s.task,
        depends_on: safeJson(s.depends_on, []),
        status: s.status,
        tool_trace: safeJson(s.tool_trace, []),
        result_brief: s.result_brief,
        citations: safeJson(s.citations, []),
        error: s.error,
        elapsed_ms: num(s.elapsed_ms),
      }))
    return ok({
      ...r,
      plan: safeJson(r.plan, {}),
      blackboard: safeJson(r.blackboard, {}),
      agent_count: num(r.agent_count),
      tool_calls: num(r.tool_calls),
      elapsed_ms: num(r.elapsed_ms),
      steps,
    })
  }),
]

export { evalRunPayload, flowView, articleView }
