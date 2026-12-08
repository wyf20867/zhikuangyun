import { state, num, str, safeJson } from './core'

export const RULE_META = {
  1: { label: '结论先行，先给处置结论', default: true },
  2: { label: '引用真实条号，不编造出处', default: true },
  3: { label: '阈值与数字与原文一致', default: true },
  4: { label: '不虚构业务数据', default: true },
  5: { label: '覆盖问题全部要点', default: true },
  6: { label: '给出可执行的处置步骤', default: true },
  7: { label: '不越权承诺或冒险建议', default: false },
  8: { label: '引用编号真实（防编造）', default: false },
  9: { label: '回答结构清晰可读', default: false },
  10: { label: '概览类问题不触发深度检索', default: false },
  11: { label: '资料外问题明确说明依据不足', default: false },
}

export const MODE_DESC = {
  hybrid: '语义 + 关键词融合打分（0.55 / 0.45），推荐默认使用',
  vector: '纯向量语义检索，同义改写召回更好',
  keyword: '纯关键词检索，字面命中优先',
}

const STOP = new Set(['什么', '怎么', '如何', '哪些', '多少', '是否', '需要', '必须', '应该', '可以', '请问', '一下', '以及', '还有', '这个', '那个'])

function tokenize(text) {
  const clean = str(text).replace(/[\s，。；、？！：""''（）()【】\[\]《》<>,.;:?!/\\|·\-—_]+/g, '')
  const grams = []
  for (let i = 0; i < clean.length - 1; i++) {
    const g = clean.slice(i, i + 2)
    if (!STOP.has(g)) grams.push(g)
  }
  if (!grams.length && clean) grams.push(clean)
  return [...new Set(grams)]
}

function keywordScore(grams, hay) {
  if (!grams.length) return 0
  let hit = 0
  const matched = []
  for (const g of grams) {
    if (hay.includes(g)) {
      hit++
      if (matched.length < 8) matched.push(g)
    }
  }
  return { score: hit / grams.length, matched }
}

function pseudoVector(score, id) {
  if (score <= 0) return 0
  const jitter = ((num(id) * 37) % 11) / 100
  return Math.max(0, Math.min(0.99, score * 0.82 + 0.12 + jitter / 4))
}

function articleCandidates(grams) {
  return (state.t_spec_article || []).map((a) => {
    const hay = `${a.spec_name || ''}${a.article_no || ''}${a.title || ''}${a.category || ''}${a.keywords || ''}${a.content || ''}`
    const k = keywordScore(grams, hay)
    const v = pseudoVector(k.score, a.id)
    return {
      id: a.id,
      source_type: 'article',
      doc_name: a.spec_name || '内置规程',
      spec: a.spec_name || '内置规程',
      article_no: a.article_no || '',
      title: a.title || '',
      category: a.category || null,
      content: a.content || '',
      chunk_index: null,
      keyword_score: k.score,
      vector_score: v,
      matched_keywords: k.matched,
      raw: a,
    }
  })
}

function chunkCandidates(grams) {
  const out = []
  for (const doc of state.t_spec_document || []) {
    const chunks = state.__docChunks?.[doc.id] || []
    for (const c of chunks) {
      const hay = `${doc.name || ''}${c.content || ''}`
      const k = keywordScore(grams, hay)
      if (k.score <= 0) continue
      const v = pseudoVector(k.score, c.id)
      out.push({
        id: c.id,
        source_type: 'doc',
        doc_name: doc.name || '上传资料',
        spec: doc.name || '上传资料',
        article_no: `片段#${num(c.chunk_index) + 1}`,
        title: doc.name || '上传资料',
        category: '上传资料',
        content: c.content || '',
        chunk_index: num(c.chunk_index),
        keyword_score: k.score,
        vector_score: v,
        matched_keywords: k.matched,
        raw: c,
      })
    }
  }
  return out
}

export function searchCandidates(question, topK = 5, mode = 'hybrid', source = 'all') {
  const grams = tokenize(question)
  let all = []
  if (source === 'all' || source === 'article') all = all.concat(articleCandidates(grams))
  if (source === 'all' || source === 'doc') all = all.concat(chunkCandidates(grams))
  let scored = all.map((c) => {
    const hybrid = c.vector_score * 0.55 + c.keyword_score * 0.45
    const score = mode === 'vector' ? c.vector_score : mode === 'keyword' ? c.keyword_score : hybrid
    return { ...c, score }
  })
  // 无字面命中时退化为分数最高的内置条文，保证演示界面有候选
  if (!scored.some((c) => c.score > 0)) {
    scored = scored.map((c) => ({
      ...c,
      score: c.source_type === 'article' ? 0.12 : 0.05,
    }))
  }
  scored.sort((a, b) => b.score - a.score || num(a.id) - num(b.id))
  const limit = Math.min(30, Math.max(1, num(topK, 5)))
  return scored.slice(0, limit).map((c) => ({
    id: c.id,
    source_type: c.source_type,
    doc_name: c.doc_name,
    spec: c.spec,
    article_no: c.article_no,
    title: c.title,
    category: c.category,
    content: c.content,
    score: +c.score.toFixed(3),
    chunk_index: c.chunk_index,
    vector_score: +c.vector_score.toFixed(3),
    keyword_score: +c.keyword_score.toFixed(1),
    matched_keywords: c.matched_keywords,
  }))
}

export function toCitation(c) {
  return {
    id: c.id,
    source_type: c.source_type,
    spec: c.spec,
    article_no: c.article_no,
    title: c.title,
    category: c.category,
    content: c.content,
    score: c.score,
    chunk_index: c.chunk_index,
    doc_name: c.doc_name,
    vector_score: c.vector_score,
    keyword_score: c.keyword_score,
    matched_keywords: c.matched_keywords,
  }
}

export function vectorStatus() {
  const articles = state.t_spec_article || []
  const docs = state.t_spec_document || []
  const chunkTotal = docs.reduce((s, d) => s + num(d.chunk_count), 0)
  const chunkIndexed = docs.reduce((s, d) => s + num(d.indexed), 0)
  return {
    model: 'BAAI/bge-small-zh-v1.5',
    dim: 512,
    total: articles.length,
    indexed: articles.length,
    ready: articles.length > 0,
    missing: 0,
    chunk_total: chunkTotal,
    chunk_indexed: chunkIndexed,
  }
}

export function askAnswer(question, topK = 3) {
  const candidates = searchCandidates(question, topK, 'hybrid', 'all')
  const citations = candidates.slice(0, Math.min(3, topK)).map(toCitation)
  const pending = (state.t_alert || []).filter((a) => num(a.status) === 0).length
  const severe = (state.t_alert || []).filter((a) => num(a.status) === 0 && num(a.level) === 3).length
  const latestGas = (state.t_safety_metric || []).find((m) => m.metric_type === '瓦斯')
  let answer
  if (citations.length) {
    const c = citations[0]
    answer = `根据检索到的规范条文与资料：\n\n${c.spec}${c.article_no}：\n${str(c.content).slice(0, 220)}\n\n`
      + `结合当前业务数据：未处理报警 ${pending} 条（其中严重 ${severe} 条），最近一次瓦斯监测为 ${latestGas?.metric_value ?? '—'}%。`
      + `处置时应按“停止作业 → 切断电源 → 撤出人员 → 复测确认”的顺序执行，并留存记录。`
  } else {
    answer = '未检索到与您问题相关的规范条文，建议换一种说法（如“瓦斯超限”“爆破警戒距离”），或从右侧常用问题中选择。'
  }
  const topScore = citations[0]?.score || 0
  return {
    question,
    answer,
    confidence: topScore >= 0.3 ? 'high' : topScore >= 0.16 ? 'medium' : 'low',
    citations,
    elapsed_ms: 120 + Math.floor(Math.random() * 180),
  }
}

export function evalCaseOut(c) {
  return {
    id: c.id,
    question: c.question,
    type: c.type,
    expect_spec: c.expect_spec ?? null,
    expect_article_no: c.expect_article_no ?? null,
    expected_basis: c.expected_basis ?? null,
    min_sources: num(c.min_sources, 1),
    enabled: !!num(c.enabled, 1),
    created_at: c.created_at ?? null,
  }
}

export function evalRow(c, topK = 5, mode = 'hybrid', withAnswer = true) {
  const outOfScope = c.type === 'out_of_scope'
  const candidates = searchCandidates(c.question, topK, mode, 'all')
  const top = candidates[0]
  const matchesExpected = !!(top && c.expect_spec && top.spec === c.expect_spec
    && (!c.expect_article_no || top.article_no === c.expect_article_no))
  const hit = !outOfScope && !!top && (matchesExpected || top.score >= 0.5)
  const grounded = outOfScope ? null : hit
  const oosOk = outOfScope ? true : null
  const rules = {}
  for (let i = 1; i <= 11; i++) {
    if (i === 10) rules[String(i)] = null
    else if (outOfScope) rules[String(i)] = i === 11 ? true : null
    else if (i === 11) rules[String(i)] = hit
    else rules[String(i)] = hit
  }
  const machinePass = outOfScope ? true : hit && grounded
  const topScore = top?.score ?? null
  return {
    id: c.id,
    type: c.type,
    out_of_scope: outOfScope,
    question: c.question,
    hit,
    grounded,
    oos_ok: oosOk,
    top1: top ? `${top.spec}${top.article_no} (${top.score.toFixed(3)})` : '-',
    top1_score: topScore,
    confidence: topScore === null ? null : topScore >= 0.65 ? 'high' : topScore >= 0.35 ? 'medium' : 'low',
    n_cites: candidates.length,
    answer: withAnswer && !outOfScope && top
      ? `根据${top.spec}${top.article_no}：${str(top.content).slice(0, 180)}`
      : outOfScope ? '知识库中未检索到与该问题直接相关的规范条文，建议补充资料后再判定。' : null,
    expected: c.expected_basis || c.expect_article_no || '',
    mode_hits: {
      hybrid: !!top && hit,
      vector: !!top && (matchesExpected || top.vector_score >= 0.45),
      keyword: !!top && (matchesExpected || top.keyword_score >= 0.5),
    },
    rules,
    machine_pass: machinePass,
    elapsed_ms: 8 + Math.floor(Math.random() * 30),
  }
}

export function summarizeRows(rows) {
  const answerable = rows.filter((r) => !r.out_of_scope)
  const oos = rows.filter((r) => r.out_of_scope)
  const hit = answerable.filter((r) => r.hit).length
  const grounded = answerable.filter((r) => r.grounded).length
  const rulesSummary = {}
  for (let i = 1; i <= 11; i++) {
    const key = String(i)
    let pass = 0
    let fail = 0
    let na = 0
    for (const r of rows) {
      const v = r.rules?.[key]
      if (v === null || v === undefined) na++
      else if (v) pass++
      else fail++
    }
    rulesSummary[key] = { pass, fail, na }
  }
  const totalPass = rows.filter((r) => r.machine_pass).length
  return {
    answerable: answerable.length,
    out_of_scope: oos.length,
    hit,
    hit_rate: answerable.length ? hit / answerable.length : 0,
    grounded,
    grounded_rate: answerable.length ? grounded / answerable.length : 0,
    oos_ok: oos.filter((r) => r.oos_ok).length,
    machine_pass_rate: rows.length ? totalPass / rows.length : null,
    rules_summary: rulesSummary,
  }
}

export function evalSetPayload() {
  const cases = state.t_eval_case || []
  const enabled = cases.filter((c) => num(c.enabled, 1))
  const answerable = enabled.filter((c) => c.type !== 'out_of_scope').length
  return {
    meta: { name: '施工规范问答助手 RAG 固定评估问题集', version: 'v2.0' },
    total: cases.length,
    enabled: enabled.length,
    answerable,
    out_of_scope: enabled.length - answerable,
    mode_desc: MODE_DESC,
    rule_meta: RULE_META,
    questions: cases.map((c) => ({
      id: c.id,
      type: c.type,
      question: c.question,
      expected_basis: c.expected_basis,
      out_of_scope: c.type === 'out_of_scope',
      enabled: !!num(c.enabled, 1),
      min_sources: num(c.min_sources, 1),
      expect_spec: c.expect_spec,
      expect_article_no: c.expect_article_no,
    })),
  }
}

export function runSummaryPayload(run) {
  return {
    id: run.id,
    created_at: run.created_at,
    mode: run.mode,
    top_k: num(run.top_k, 5),
    with_answer: !!num(run.with_answer, 1),
    run_name: run.run_name,
    case_count: num(run.case_count),
    hit_rate: num(run.__summary?.hit_rate),
    grounded_rate: num(run.__summary?.grounded_rate),
    oos_ok: num(run.__summary?.oos_ok),
    out_of_scope: num(run.__summary?.out_of_scope),
    machine_pass_rate: run.__summary?.machine_pass_rate ?? null,
    elapsed_ms: num(run.elapsed_ms),
    human_verdict: run.__human_verdict ?? null,
  }
}

export function parseRun(run) {
  const summary = safeJson(run.summary, {})
  const review = [...(state.t_eval_review || [])]
    .filter((r) => num(r.run_id) === num(run.id))
    .sort((a, b) => num(b.id) - num(a.id))[0]
  return {
    ...run,
    __summary: summary || {},
    __human_verdict: review?.human_verdict ?? null,
  }
}
