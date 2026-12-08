import { state, persist, ok, fail, num, str, safeJson, mineName, DEMO_MONTH } from './core'
import { route } from './router'
import { searchCandidates, vectorStatus } from './rag'

const VERSIONS = ['2025-03-26', '2024-11-05']

const TOOLS = [
  {
    name: 'knowledge_search',
    description: '检索内置煤矿安全规程条文与已上传资料片段，返回带条号的真实依据。',
    inputSchema: {
      type: 'object',
      properties: {
        question: { type: 'string', description: '检索问题' },
        top_k: { type: 'integer', description: '返回条数', default: 3 },
      },
      required: ['question'],
    },
  },
  {
    name: 'business_query',
    description: '查询矿山实时业务数据：报警、监测指标、作业任务、产量计划、人员定位。',
    inputSchema: {
      type: 'object',
      properties: {
        entity: { type: 'string', enum: ['alerts', 'metrics', 'tasks', 'outputs', 'personnel'], description: '数据实体' },
        limit: { type: 'integer', description: '返回条数', default: 5 },
      },
      required: ['entity'],
    },
  },
  {
    name: 'weather_query',
    description: '查询指定城市或经纬度的实时天气。',
    inputSchema: {
      type: 'object',
      properties: {
        city: { type: 'string', description: '城市名，如 太原' },
        lonlat: { type: 'string', description: '经度,纬度' },
      },
    },
  },
  {
    name: 'safety_summary',
    description: '汇总当前安全态势：未处理报警分级、关键监测指标、产量完成率。',
    inputSchema: { type: 'object', properties: {} },
  },
  {
    name: 'weather_alarm_query',
    description: '查询生效中的气象灾害预警信号。',
    inputSchema: {
      type: 'object',
      properties: { city: { type: 'string', description: '城市名' } },
    },
  },
  {
    name: 'rainfall_nowcast_query',
    description: '查询未来 2 小时分钟级降水预报。',
    inputSchema: {
      type: 'object',
      properties: { lonlat: { type: 'string', description: '经度,纬度' } },
    },
  },
]

const RESOURCES = [
  { uri: 'zk://schema/tables', name: '数据库表结构', description: '演示库 24 张业务表及字段说明', mimeType: 'application/json' },
  { uri: 'zk://knowledge/stats', name: '知识库统计', description: '条文、资料、分块与向量索引统计', mimeType: 'application/json' },
  { uri: 'zk://agent/latest-run', name: '最近一次智能体运行', description: '最近一次 Agent 工具调用轨迹与回答', mimeType: 'application/json' },
  { uri: 'zk://safety/overview', name: '安全态势快照', description: '当前报警分级与关键环境指标', mimeType: 'application/json' },
  { uri: 'zk://agent/settings', name: '智能体配置', description: '名称、系统提示词、温度与检索参数', mimeType: 'application/json' },
  { uri: 'zk://mcp/capabilities', name: 'MCP 能力清单', description: '协议版本、工具/资源/提示词数量', mimeType: 'application/json' },
]

const TEMPLATES = [
  { uriTemplate: 'zk://docs/{doc_id}', name: '资料详情', description: '按资料 ID 读取元数据与分块统计', mimeType: 'application/json' },
  { uriTemplate: 'zk://tools/{tool_name}', name: '工具说明', description: '按工具名读取 inputSchema', mimeType: 'application/json' },
]

const PROMPTS = [
  {
    name: 'safety-disposal',
    description: '生成报警处置建议提示词',
    arguments: [
      { name: 'alarm_type', description: '报警类型，如 瓦斯超限', required: true },
      { name: 'mine', description: '矿山名称', required: false },
    ],
  },
  {
    name: 'shift-handover',
    description: '生成班次交接摘要提示词',
    arguments: [{ name: 'date', description: '交班日期 YYYY-MM-DD', required: false }],
  },
  {
    name: 'citation-audit',
    description: '核对回答中的条文引用是否真实',
    arguments: [{ name: 'answer', description: '待核对的回答', required: true }],
  },
  {
    name: 'tool-plan',
    description: '为问题生成工具调用计划',
    arguments: [{ name: 'question', description: '用户问题', required: true }],
  },
]

const SERVER = {
  name: 'zhikuangyun-mcp',
  version: '1.0.0',
  title: '智矿云 MCP 服务',
}

function handshake(transport = 'inprocess') {
  return {
    transport,
    session_id: 'demo-mcp-session',
    protocol_version: '2025-03-26',
    server: SERVER,
    capabilities: { tools: {}, resources: {}, prompts: {}, logging: {} },
    frames: [
      { direction: 'request', method: 'initialize', message: { jsonrpc: '2.0', id: 1, method: 'initialize' } },
      { direction: 'response', method: 'initialize', message: { jsonrpc: '2.0', id: 1, result: { serverInfo: SERVER, protocolVersion: '2025-03-26' } } },
      { direction: 'notification', method: 'notifications/initialized', message: { jsonrpc: '2.0', method: 'notifications/initialized' } },
    ],
  }
}

function addTrace(direction, method, payload, transport = 'inprocess') {
  state.__mcpTrace = state.__mcpTrace || []
  state.__mcpTrace.push({
    direction,
    method,
    transport,
    payload: str(typeof payload === 'string' ? payload : JSON.stringify(payload)).slice(0, 2000),
    ts: Math.floor(Date.now() / 1000),
    session_id: 'demo-mcp-session',
  })
  if (state.__mcpTrace.length > 200) state.__mcpTrace = state.__mcpTrace.slice(-200)
}

function safetySummaryText() {
  const alerts = state.t_alert || []
  const pending = alerts.filter((a) => num(a.status) === 0)
  const byLevel = { 1: 0, 2: 0, 3: 0 }
  for (const a of pending) byLevel[num(a.level, 1)]++
  const metrics = state.t_safety_metric || []
  const latestGas = metrics.find((m) => m.metric_type === '瓦斯')
  const plans = (state.t_production_plan || []).filter((p) => str(p.plan_date).slice(0, 7) === DEMO_MONTH)
  const plan = plans.reduce((s, p) => s + num(p.plan_output), 0)
  const actual = plans.reduce((s, p) => s + num(p.actual_output), 0)
  return `未处理报警 ${pending.length} 条：严重 ${byLevel[3]} / 一般 ${byLevel[2]} / 提示 ${byLevel[1]}；`
    + `最新瓦斯 ${latestGas?.metric_value ?? '—'}%（${latestGas?.zone_code ?? '—'}）；`
    + `本月产量计划 ${plan} 吨、实际 ${actual} 吨，完成率 ${plan ? Math.round((actual / plan) * 100) : 0}%。`
}

export function businessText(entity, limit = 5) {
  const n = Math.min(20, Math.max(1, num(limit, 5)))
  if (entity === 'alerts') {
    const rows = [...(state.t_alert || [])].sort((a, b) => num(a.id) - num(b.id)).slice(0, n)
    return rows.map((a) => `#${a.id} [${a.zone_code}] ${a.alert_type} ${a.content || ''}（level=${a.level}，status=${a.status}）`).join('\n')
  }
  if (entity === 'metrics') {
    return [...(state.t_safety_metric || [])].slice(0, n)
      .map((m) => `#${m.id} [${m.zone_code}] ${m.metric_type}=${m.metric_value}${m.unit} @${m.collect_time}`).join('\n')
  }
  if (entity === 'tasks') {
    return [...(state.t_operation_task || [])]
      .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))).slice(0, n)
      .map((t) => `${t.task_no} ${t.task_type} ${t.route || ''} status=${t.status}`).join('\n')
  }
  if (entity === 'outputs') {
    return [...(state.t_production_plan || [])].slice(0, n)
      .map((p) => `${p.plan_date} 计划 ${p.plan_output} / 实际 ${p.actual_output}`).join('\n')
  }
  if (entity === 'personnel') {
    return [...(state.t_personnel_track || [])].slice(0, n)
      .map((t) => `人员#${t.worker_id} [${t.zone_code}] (${t.pos_x},${t.pos_y},${t.pos_z}) @${t.track_time}`).join('\n')
  }
  return '未知实体，可选：alerts / metrics / tasks / outputs / personnel'
}

export function toolResult(name, args = {}) {
  if (name === 'knowledge_search') {
    const cands = searchCandidates(args.question || '瓦斯超限处置', args.top_k || 3, 'hybrid', 'all')
    return cands.map((c, i) => `[${i + 1}] ${c.spec}${c.article_no}（${c.score}）\n${str(c.content).slice(0, 220)}`).join('\n\n')
  }
  if (name === 'business_query') return businessText(args.entity, args.limit)
  if (name === 'safety_summary') return safetySummaryText()
  if (name === 'weather_query') {
    return `${args.city || args.lonlat || '太原'}：晴间多云，气温 6~15℃，西北风 2 级，湿度 42%，能见度 18km。`
  }
  if (name === 'weather_alarm_query') {
    return `${args.city || '太原'} 当前无生效中的暴雨、山洪、地质灾害气象风险预警。`
  }
  if (name === 'rainfall_nowcast_query') {
    return `${args.lonlat || '112.55,37.87'} 未来 2 小时降水概率 10%，0~0.2mm/h，无强对流。`
  }
  return `工具 ${name} 无内置演示数据。`
}

function resourceText(uri) {
  if (uri === 'zk://schema/tables') {
    return JSON.stringify({
      tables: Object.keys(state).filter((k) => k.startsWith('t_')).map((t) => ({ table: t, rows: Array.isArray(state[t]) ? state[t].length : 0 })),
    }, null, 2)
  }
  if (uri === 'zk://knowledge/stats') {
    return JSON.stringify({
      articles: (state.t_spec_article || []).length,
      documents: (state.t_spec_document || []).length,
      chunks: (state.t_spec_chunk || []).length,
      vector: vectorStatus(),
    }, null, 2)
  }
  if (uri === 'zk://agent/latest-run') {
    const run = [...(state.t_agent_run || [])].sort((a, b) => num(b.id) - num(a.id))[0]
    return JSON.stringify(run ? {
      id: run.id, question: run.question, status: run.status,
      tool_rounds: num(run.tool_rounds), elapsed_ms: num(run.elapsed_ms),
    } : null, null, 2)
  }
  if (uri === 'zk://safety/overview') {
    return JSON.stringify({
      mine: mineName(1),
      pending_alerts: (state.t_alert || []).filter((a) => num(a.status) === 0).length,
      summary: safetySummaryText(),
    }, null, 2)
  }
  if (uri === 'zk://agent/settings') {
    return JSON.stringify((state.t_agent_setting || [])[0] || {}, null, 2)
  }
  if (uri === 'zk://mcp/capabilities') {
    return JSON.stringify({ server: SERVER, versions: VERSIONS, tools: TOOLS.length, resources: RESOURCES.length, prompts: PROMPTS.length }, null, 2)
  }
  const docMatch = /^zk:\/\/docs\/(\d+)$/.exec(uri)
  if (docMatch) {
    const doc = (state.t_spec_document || []).find((d) => num(d.id) === num(docMatch[1]))
    return doc ? JSON.stringify(doc, null, 2) : '资料不存在'
  }
  const toolMatch = /^zk:\/\/tools\/([A-Za-z_]+)$/.exec(uri)
  if (toolMatch) {
    const t = TOOLS.find((x) => x.name === toolMatch[1])
    return t ? JSON.stringify(t, null, 2) : '工具不存在'
  }
  return `未识别的资源 URI：${uri}`
}

function promptResult(name, args = {}) {
  const bank = {
    'safety-disposal': `你是矿山安全处置研判助手。当前报警类型：${args.alarm_type || '瓦斯超限'}；矿山：${args.mine || mineName(1)}。\n请先调用 business_query / safety_summary 核实真实报警与监测指标，再用 knowledge_search 检索对应规程条款，给出撤人、停工、通风或复检建议，并标注真实引用出处。严禁编造条号。`,
    'shift-handover': `请汇总 ${args.date || new Date().toISOString().slice(0, 10)} 的班次交接信息：本班报警处置、设备运行、产量完成、遗留问题与下一班注意事项，按要点输出。`,
    'citation-audit': `请核对下面回答中的条文引用是否真实存在于知识库，逐条标注“真实/不存在”，并给出正确条号：\n${args.answer || ''}`,
    'tool-plan': `问题：${args.question || ''}\n请用 JSON 输出需要调用的工具及参数计划，最多 3 步，工具仅限 knowledge_search / business_query / safety_summary / weather_query。`,
  }
  return {
    description: `演示提示词 ${name}`,
    messages: [{ role: 'user', content: { type: 'text', text: bank[name] || `提示词 ${name} 暂无模板内容` } }],
  }
}

export const mcpRoutes = [
  route('GET', '/mcp/status', () => {
    const session = {
      session_id: 'demo-mcp-session',
      protocol_version: '2025-03-26',
      client: { name: 'trae-demo-client', version: '1.0.0' },
      initialized: true,
      log_level: 'info',
      subscriptions: [],
      frames: (state.__mcpTrace || []).length,
      created_at: new Date().toISOString(),
    }
    return ok({
      server: SERVER,
      protocol_version: '2025-03-26',
      supported_versions: VERSIONS,
      capabilities: { tools: {}, resources: {}, prompts: {}, logging: {} },
      instructions: '通过 MCP 协议访问智矿云业务数据与规范知识库。',
      methods: ['initialize', 'tools/list', 'tools/call', 'resources/list', 'resources/read', 'prompts/list', 'prompts/get'],
      transports: ['inprocess', 'http', 'stdio'],
      current_transport: 'inprocess',
      tools: TOOLS.length,
      resources: RESOURCES.length,
      resource_templates: TEMPLATES.length,
      prompts: PROMPTS.length,
      sessions: [session],
      trace_frames: (state.__mcpTrace || []).length,
      endpoint: '/api/v1/mcp',
      stdio_entry: 'backend/scripts/mcp_stdio_server.py',
    })
  }),

  route('GET', '/mcp/meta', () => ok({
    tools: TOOLS,
    resources: RESOURCES,
    templates: TEMPLATES,
    prompts: PROMPTS,
    capabilities: { tools: {}, resources: {}, prompts: {}, logging: {} },
    server: SERVER,
    versions: VERSIONS,
  })),

  route('GET', '/mcp/tools', () => ok({ tools: TOOLS, handshake: handshake() })),
  route('GET', '/mcp/resources', () => ok({ resources: RESOURCES, templates: TEMPLATES, handshake: handshake() })),
  route('GET', '/mcp/prompts', () => ok({ prompts: PROMPTS, handshake: handshake() })),

  route('POST', '/mcp/invoke', (ctx) => {
    const name = str(ctx.body?.tool)
    const tool = TOOLS.find((t) => t.name === name)
    if (!tool) return fail(400, `未知工具：${name}`)
    const transport = ctx.body?.transport || 'inprocess'
    const text = toolResult(name, ctx.body?.arguments || {})
    addTrace('request', 'tools/call', { name, arguments: ctx.body?.arguments || {} }, transport)
    addTrace('response', 'tools/call', { content: [{ type: 'text', text }] }, transport)
    persist()
    return ok({
      transport,
      elapsed_ms: 36 + Math.floor(Math.random() * 60),
      initialized: true,
      discovered_tools: TOOLS.map((t) => t.name),
      result: { content: [{ type: 'text', text }], isError: false },
      handshake: handshake(transport),
    })
  }),

  route('POST', '/mcp/resources/read', (ctx) => {
    const uri = str(ctx.body?.uri)
    const text = resourceText(uri)
    addTrace('request', 'resources/read', { uri })
    addTrace('response', 'resources/read', { uri })
    persist()
    return ok({
      uri,
      result: { contents: [{ uri, mimeType: 'application/json', text }] },
      handshake: handshake(),
    })
  }),

  route('POST', '/mcp/prompts/get', (ctx) => {
    const name = str(ctx.body?.name)
    if (!PROMPTS.some((p) => p.name === name)) return fail(400, `未知提示词：${name}`)
    addTrace('request', 'prompts/get', { name })
    addTrace('response', 'prompts/get', { name })
    persist()
    return ok({
      name,
      result: promptResult(name, ctx.body?.arguments || {}),
      handshake: handshake(),
    })
  }),

  route('GET', '/mcp/trace', (ctx) => {
    const limit = Math.min(200, Math.max(1, num(ctx.query.limit, 60)))
    let frames = [...(state.__mcpTrace || [])]
    if (ctx.query.session_id) frames = frames.filter((f) => f.session_id === ctx.query.session_id)
    return ok({
      frames: frames.slice(-limit),
      sessions: [{
        session_id: 'demo-mcp-session',
        protocol_version: '2025-03-26',
        client: { name: 'trae-demo-client', version: '1.0.0' },
        initialized: true,
        log_level: 'info',
        subscriptions: [],
        frames: (state.__mcpTrace || []).length,
        created_at: new Date().toISOString(),
      }],
    })
  }),

  route('POST', '/mcp', (ctx) => {
    const body = ctx.body
    const handle = (msg) => {
      if (!msg || msg.id === undefined) return null
      const method = str(msg.method)
      if (method === 'initialize') {
        return { jsonrpc: '2.0', id: msg.id, result: { protocolVersion: '2025-03-26', capabilities: { tools: {}, resources: {}, prompts: {} }, serverInfo: SERVER } }
      }
      if (method === 'tools/list') return { jsonrpc: '2.0', id: msg.id, result: { tools: TOOLS } }
      if (method === 'resources/list') return { jsonrpc: '2.0', id: msg.id, result: { resources: RESOURCES } }
      if (method === 'resources/templates/list') return { jsonrpc: '2.0', id: msg.id, result: { resourceTemplates: TEMPLATES } }
      if (method === 'prompts/list') return { jsonrpc: '2.0', id: msg.id, result: { prompts: PROMPTS } }
      if (method === 'tools/call') {
        const name = msg.params?.name
        const tool = TOOLS.find((t) => t.name === name)
        if (!tool) return { jsonrpc: '2.0', id: msg.id, error: { code: -32602, message: `未知工具：${name}` } }
        return { jsonrpc: '2.0', id: msg.id, result: { content: [{ type: 'text', text: toolResult(name, msg.params?.arguments || {}) }] } }
      }
      if (method === 'ping') return { jsonrpc: '2.0', id: msg.id, result: {} }
      return { jsonrpc: '2.0', id: msg.id, error: { code: -32601, message: `Method not found: ${method}` } }
    }
    if (Array.isArray(body)) {
      return ok(body.map(handle).filter(Boolean))
    }
    const result = handle(body)
    if (!result) return { status: 202, body: null }
    return ok(result)
  }),

  route('GET', '/mcp', () => ({ status: 204, body: null })),
  route('DELETE', '/mcp', () => ok({ closed: true, session_id: 'demo-mcp-session' })),
]
