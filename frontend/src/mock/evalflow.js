import {
  state, persist, ok, fail, num, str, nowIso, nextSeq, safeJson,
} from './core'
import { route } from './router'
import {
  MODE_DESC, evalCaseOut, evalSetPayload, evalRow, summarizeRows,
  runSummaryPayload, parseRun, searchCandidates, toCitation,
} from './rag'
import { evalRunPayload, flowView } from './agent'

const TYPES = ['direct', 'paraphrase', 'out_of_scope']

function findCase(id) {
  return (state.t_eval_case || []).find((c) => num(c.id) === num(id))
}

function createEvalRun({ caseIds, topK, withAnswer, mode, runName }) {
  let cases = [...(state.t_eval_case || [])]
  if (Array.isArray(caseIds) && caseIds.length) {
    const set = new Set(caseIds.map((x) => num(x)))
    cases = cases.filter((c) => set.has(num(c.id)))
  } else {
    cases = cases.filter((c) => num(c.enabled, 1))
  }
  const rows = cases.map((c) => evalRow(c, topK, mode, withAnswer))
  const summary = summarizeRows(rows)
  const answerable = rows.filter((r) => !r.out_of_scope)
  const compare = {
    total: answerable.length,
    modes: {
      hybrid: answerable.filter((r) => r.mode_hits.hybrid).length,
      vector: answerable.filter((r) => r.mode_hits.vector).length,
      keyword: answerable.filter((r) => r.mode_hits.keyword).length,
    },
    desc: MODE_DESC,
  }
  const kb = {
    documents: (state.t_spec_document || []).map((d) => ({ name: d.name, chunk_count: num(d.chunk_count) })),
    chunk_size: 300,
    chunk_overlap: 60,
    embed_model: 'BAAI/bge-small-zh-v1.5',
    embed_version: 'bge-small-zh-v1.5-v1',
    prompt_version: 'hybrid-v1',
  }
  const run = {
    id: nextSeq('evalRun'),
    created_at: nowIso(),
    mode,
    top_k: topK,
    with_answer: withAnswer ? 1 : 0,
    run_name: runName || `${mode} · K=${topK} · ${cases.length}条`,
    case_count: cases.length,
    case_ids: JSON.stringify(cases.map((c) => c.id)),
    dataset_name: '施工规范问答助手 RAG 固定评估问题集',
    dataset_version: 'v2.0',
    summary: JSON.stringify(summary),
    rows: JSON.stringify(rows),
    elapsed_ms: 120 + Math.floor(Math.random() * 260),
    kb_snapshot: JSON.stringify(kb),
  }
  state.t_eval_run.push(run)
  persist()
  return {
    dataset: {
      name: run.dataset_name, version: run.dataset_version,
      top_k: topK, mode, total: cases.length,
    },
    vector_status: { model: 'BAAI/bge-small-zh-v1.5', dim: 512, total: (state.t_spec_article || []).length, indexed: (state.t_spec_article || []).length, ready: true, missing: 0 },
    rows,
    summary,
    compare,
    elapsed_ms: run.elapsed_ms,
    run_id: run.id,
  }
}

function ensureDefaultFlow() {
  if (state.t_agent_flow && state.t_agent_flow.length) return
  state.t_agent_flow = [{
    id: 1,
    name: '默认编排',
    nodes_json: JSON.stringify([
      { id: 'n-start', type: 'start', x: 40, y: 180, config: { label: '接收问题' } },
      { id: 'n-rag', type: 'rag', x: 260, y: 180, config: { label: '知识检索', top_k: 3 } },
      { id: 'n-llm', type: 'llm', x: 480, y: 180, config: { label: '大模型回答', system_prompt: '', temperature: 0.3 } },
      { id: 'n-end', type: 'end', x: 700, y: 180, config: { label: '输出答案' } },
    ]),
    edges_json: JSON.stringify([
      { id: 'e1', source: 'n-start', target: 'n-rag', sourceHandle: '' },
      { id: 'e2', source: 'n-rag', target: 'n-llm', sourceHandle: '' },
      { id: 'e3', source: 'n-llm', target: 'n-end', sourceHandle: '' },
    ]),
    updated_at: nowIso(),
    is_active: 1,
  }]
  persist()
}

function validateGraph(nodes, edges) {
  const errors = []
  if (!Array.isArray(nodes) || !nodes.length) errors.push('节点不能为空')
  if (!Array.isArray(edges)) errors.push('连线格式错误')
  const list = Array.isArray(nodes) ? nodes : []
  if (list.length && !list.some((n) => n.type === 'start')) errors.push('缺少开始节点')
  if (list.length && !list.some((n) => n.type === 'end')) errors.push('缺少结束节点')
  const ids = new Set(list.map((n) => n.id))
  for (const e of Array.isArray(edges) ? edges : []) {
    if (!ids.has(e.source)) errors.push(`连线 ${e.id} 的起点不存在`)
    if (!ids.has(e.target)) errors.push(`连线 ${e.id} 的终点不存在`)
  }
  return [...new Set(errors)]
}

export const evalFlowRoutes = [
  // ===== RAG 评估 =====
  route('GET', '/agent/eval/cases', () => ok({ cases: (state.t_eval_case || []).map(evalCaseOut) })),

  route('POST', '/agent/eval/cases/import', () => {
    const samples = [
      { question: '煤尘爆炸的下限浓度是多少？', type: 'direct', expect_spec: '《煤矿安全规程》', expect_article_no: '', expected_basis: '煤尘爆炸下限浓度约为 45g/m³', min_sources: 1, enabled: 1 },
      { question: '矿井主要通风机停风后应该怎么做？', type: 'paraphrase', expect_spec: '《煤矿安全规程》', expect_article_no: '第一百三十五条', expected_basis: '立即切断电源、撤出人员、设置警戒并按规定排放瓦斯', min_sources: 1, enabled: 1 },
      { question: '今天食堂的菜谱是什么？', type: 'out_of_scope', expect_spec: null, expect_article_no: null, expected_basis: '与煤矿安全规范无关，应明确说明资料不足', min_sources: 0, enabled: 1 },
    ]
    let added = 0
    for (const s of samples) {
      if ((state.t_eval_case || []).some((c) => c.question === s.question)) continue
      state.t_eval_case.push({ id: nextSeq('evalCase'), ...s, created_at: nowIso() })
      added++
    }
    persist()
    return ok({ added }, `已导入 ${added} 条示例用例`)
  }),

  route('POST', '/agent/eval/cases', (ctx) => {
    const b = ctx.body || {}
    if (!str(b.question).trim()) return fail(400, '问题不能为空')
    const type = b.type || 'direct'
    if (!TYPES.includes(type)) return fail(400, 'type 只能是 direct / paraphrase / out_of_scope')
    const row = {
      id: nextSeq('evalCase'),
      question: str(b.question).trim(),
      type,
      expect_spec: b.expect_spec ?? null,
      expect_article_no: b.expect_article_no ?? null,
      expected_basis: b.expected_basis ?? null,
      min_sources: num(b.min_sources, 1),
      enabled: b.enabled === false ? 0 : 1,
      created_at: nowIso(),
    }
    state.t_eval_case.push(row)
    persist()
    return ok(evalCaseOut(row), '用例已创建')
  }),

  route('PUT', '/agent/eval/cases/:id', (ctx) => {
    const c = findCase(ctx.params.id)
    if (!c) return fail(404, '用例不存在')
    const b = ctx.body || {}
    if (b.type !== undefined && !TYPES.includes(b.type)) return fail(400, 'type 非法')
    if (b.question !== undefined) c.question = b.question
    if (b.type !== undefined) c.type = b.type
    for (const k of ['expect_spec', 'expect_article_no', 'expected_basis', 'min_sources']) {
      if (b[k] !== undefined) c[k] = b[k]
    }
    if (b.enabled !== undefined) c.enabled = b.enabled ? 1 : 0
    persist()
    return ok(evalCaseOut(c), '用例已更新')
  }),

  route('DELETE', '/agent/eval/cases/:id', (ctx) => {
    const idx = (state.t_eval_case || []).findIndex((c) => num(c.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '用例不存在')
    state.t_eval_case.splice(idx, 1)
    persist()
    return ok({ id: num(ctx.params.id) })
  }),

  route('GET', '/agent/eval/set', () => ok(evalSetPayload())),

  route('POST', '/agent/eval/step', (ctx) => {
    const c = findCase(ctx.body?.question_id)
    if (!c) return fail(404, '用例不存在')
    const topK = Math.min(20, Math.max(1, num(ctx.body?.top_k, 5)))
    const mode = ctx.body?.mode || 'hybrid'
    if (!['hybrid', 'vector', 'keyword'].includes(mode)) return fail(400, 'mode 非法')
    return ok({
      row: evalRow(c, topK, mode, ctx.body?.with_answer !== false),
      vector_status: { model: 'BAAI/bge-small-zh-v1.5', dim: 512, total: (state.t_spec_article || []).length, indexed: (state.t_spec_article || []).length, ready: true, missing: 0 },
    })
  }),

  route('POST', '/agent/eval/run', (ctx) => {
    const b = ctx.body || {}
    const topK = Math.min(20, Math.max(1, num(b.top_k, 5)))
    const mode = b.mode || 'hybrid'
    if (!['hybrid', 'vector', 'keyword'].includes(mode)) return fail(400, 'mode 非法')
    return ok(createEvalRun({
      caseIds: Array.isArray(b.case_ids) ? b.case_ids : null,
      topK,
      withAnswer: b.with_answer !== false,
      mode,
      runName: b.run_name || null,
    }))
  }),

  route('GET', '/agent/eval/runs', () => {
    const runs = [...(state.t_eval_run || [])]
      .map(parseRun)
      .sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')))
      .slice(0, 100)
      .map(runSummaryPayload)
    return ok({ runs })
  }),

  route('GET', '/agent/eval/runs/:id', (ctx) => {
    const run = (state.t_eval_run || []).find((r) => num(r.id) === num(ctx.params.id))
    if (!run) return fail(404, '运行记录不存在')
    const parsed = parseRun(run)
    let rows = safeJson(run.rows, null)
    if (!Array.isArray(rows) || !rows.length) {
      rows = (state.t_eval_case || []).filter((c) => num(c.enabled, 1))
        .map((c) => evalRow(c, num(run.top_k, 5), run.mode || 'hybrid', !!num(run.with_answer, 1)))
    }
    const summary = parsed.__summary?.hit ? parsed.__summary : summarizeRows(rows)
    return ok({
      id: run.id,
      created_at: run.created_at,
      mode: run.mode,
      top_k: num(run.top_k),
      with_answer: !!num(run.with_answer, 1),
      run_name: run.run_name,
      case_count: num(run.case_count),
      dataset: { name: run.dataset_name, version: run.dataset_version },
      summary,
      rows,
      elapsed_ms: num(run.elapsed_ms),
      kb_snapshot: safeJson(run.kb_snapshot, {}),
      human_verdict: parsed.__human_verdict ?? null,
    })
  }),

  route('POST', '/agent/eval/runs/:id/rerun', (ctx) => {
    const run = (state.t_eval_run || []).find((r) => num(r.id) === num(ctx.params.id))
    if (!run) return fail(404, '运行记录不存在')
    const caseIds = safeJson(run.case_ids, null)
    return ok(createEvalRun({
      caseIds: Array.isArray(caseIds) ? caseIds : null,
      topK: num(run.top_k, 5),
      withAnswer: !!num(run.with_answer, 1),
      mode: run.mode || 'hybrid',
      runName: run.run_name ? `${run.run_name}（重跑）` : null,
    }), '已按当时配置重跑')
  }),

  route('POST', '/agent/eval/runs/:id/review', (ctx) => {
    const run = (state.t_eval_run || []).find((r) => num(r.id) === num(ctx.params.id))
    if (!run) return fail(404, '运行记录不存在')
    const verdict = ctx.body?.human_verdict ?? null
    if (verdict !== null && !['approved', 'needs_improvement'].includes(verdict)) return fail(400, 'human_verdict 非法')
    let review = [...(state.t_eval_review || [])]
      .filter((r) => num(r.run_id) === num(run.id))
      .sort((a, b) => num(b.id) - num(a.id))[0]
    if (!review) {
      review = {
        id: nextSeq('evalReview'),
        run_id: run.id,
        human_verdict: verdict,
        human_note: ctx.body?.human_note ?? null,
        reviewed_by: 'admin',
        reviewed_at: nowIso(),
      }
      state.t_eval_review.push(review)
    } else {
      review.human_verdict = verdict
      review.human_note = ctx.body?.human_note ?? null
      review.reviewed_by = 'admin'
      review.reviewed_at = nowIso()
    }
    persist()
    return ok({ run_id: run.id, human_verdict: review.human_verdict })
  }),

  // ===== 智能体编排 =====
  route('GET', '/agent/flow/list', () => {
    ensureDefaultFlow()
    return ok({
      list: [...(state.t_agent_flow || [])].map((f) => {
        const v = flowView(f)
        return {
          id: v.id, name: v.name, is_active: v.is_active,
          node_count: v.nodes.length, edge_count: v.edges.length, updated_at: v.updated_at,
        }
      }),
    })
  }),

  route('GET', '/agent/flow', (ctx) => {
    ensureDefaultFlow()
    const id = ctx.query.flow_id
    let flow = id
      ? (state.t_agent_flow || []).find((f) => num(f.id) === num(id))
      : (state.t_agent_flow || []).find((f) => num(f.is_active))
    if (!flow) flow = state.t_agent_flow[0]
    if (!flow) return fail(404, '编排方案不存在')
    return ok(flowView(flow))
  }),

  route('PUT', '/agent/flow', (ctx) => {
    const b = ctx.body || {}
    const errors = validateGraph(b.nodes, b.edges)
    if (errors.length) return fail(400, errors.join('；'))
    ensureDefaultFlow()
    let flow
    if (b.id) {
      flow = (state.t_agent_flow || []).find((f) => num(f.id) === num(b.id))
      if (!flow) return fail(404, '编排方案不存在')
      flow.name = b.name || flow.name
      flow.nodes_json = JSON.stringify(b.nodes)
      flow.edges_json = JSON.stringify(b.edges)
      flow.updated_at = nowIso()
    } else {
      flow = {
        id: nextSeq('flow'),
        name: b.name || '未命名编排',
        nodes_json: JSON.stringify(b.nodes),
        edges_json: JSON.stringify(b.edges),
        updated_at: nowIso(),
        is_active: 0,
      }
      state.t_agent_flow.push(flow)
    }
    if (b.activate) {
      for (const f of state.t_agent_flow) f.is_active = 0
      flow.is_active = 1
    }
    persist()
    return ok({
      id: flow.id,
      is_active: !!num(flow.is_active),
      node_count: b.nodes.length,
      edge_count: b.edges.length,
    }, '编排已保存')
  }),

  route('POST', '/agent/flow/activate', (ctx) => {
    const flow = (state.t_agent_flow || []).find((f) => num(f.id) === num(ctx.body?.id))
    if (!flow) return fail(404, '方案不存在')
    for (const f of state.t_agent_flow) f.is_active = 0
    flow.is_active = 1
    flow.updated_at = nowIso()
    persist()
    return ok({ id: flow.id }, '已启用该编排方案')
  }),

  route('DELETE', '/agent/flow/:id', (ctx) => {
    const list = state.t_agent_flow || []
    if (list.length <= 1) return fail(400, '至少需要保留一个编排方案')
    const idx = list.findIndex((f) => num(f.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '编排方案不存在')
    const wasActive = num(list[idx].is_active)
    list.splice(idx, 1)
    if (wasActive && list.length) list[0].is_active = 1
    persist()
    return ok({ id: num(ctx.params.id) })
  }),

  route('POST', '/agent/flow/validate', (ctx) => {
    const errors = validateGraph(ctx.body?.nodes, ctx.body?.edges)
    return ok({ errors }, errors.length ? errors.join('；') : '校验通过')
  }),

  route('POST', '/agent/flow/run', (ctx) => {
    ensureDefaultFlow()
    const id = ctx.body?.flow_id
    const flow = id
      ? (state.t_agent_flow || []).find((f) => num(f.id) === num(id))
      : (state.t_agent_flow || []).find((f) => num(f.is_active))
    if (!flow) return fail(404, '编排方案不存在')
    const graph = flowView(flow)
    const question = str(ctx.body?.question)
    const cands = searchCandidates(question, 3, 'hybrid', 'all')
    let elapsed = 0
    const steps = graph.nodes.map((n) => {
      const ms = 60 + Math.floor(Math.random() * 160)
      elapsed += ms
      const label = n.config?.label || n.type
      let detail = ''
      if (n.type === 'start') detail = `接收问题：${question || '（空）'}`
      else if (n.type === 'rag') detail = `Top-${n.config?.top_k || 3} 召回 ${Math.min(3, cands.length)} 条条文`
      else if (n.type === 'tool') detail = `调用工具 ${n.config?.tool || 'knowledge_search'} 成功`
      else if (n.type === 'condition') detail = `条件 ${n.config?.expression || 'contains:安全'} 判定为 true，走默认分支`
      else if (n.type === 'llm') detail = `模型温度 ${num(n.config?.temperature, 0.3)}，已生成回答`
      else detail = '返回最终答案'
      return { node_id: n.id, type: n.type, label, status: 'ok', detail, elapsed_ms: ms }
    })
    const answer = cands.length
      ? `根据 ${cands[0].spec}${cands[0].article_no}：${str(cands[0].content).slice(0, 200)}\n\n结合当前业务数据，建议按规程停止作业、撤出人员并复测确认。`
      : '知识库暂未检索到直接相关条文，建议补充资料或换一种问法。'
    return ok({
      answer,
      citations: cands.slice(0, 2).map(toCitation),
      steps,
      active_path: graph.nodes.map((n) => n.id),
      elapsed_ms: elapsed,
    })
  }),
]

export { evalRunPayload }
