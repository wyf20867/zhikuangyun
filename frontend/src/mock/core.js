import seed from './seed.json'

export const API_PREFIX = '/api/v1'
export const STATE_KEY = 'zk_demo_state_v1'
export const STATE_VERSION = 3

const clone = (v) => JSON.parse(JSON.stringify(v))
const pad = (n) => String(n).padStart(2, '0')

export function fmtDateTime(d = new Date()) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

export function fmtMinute(d = new Date()) {
  return fmtDateTime(d).slice(0, 16)
}

export function dateOnly(v) {
  if (!v) return ''
  return String(v).replace('T', ' ').slice(0, 10)
}

export function toDate(v) {
  if (!v) return null
  if (v instanceof Date) return v
  // 去掉微秒，仅保留毫秒，兼容 "YYYY-MM-DD HH:mm:ss.ffffff"
  const s = String(v).replace('T', ' ').replace(/(\.\d{3})\d+$/, '$1').trim()
  const d = new Date(s.replace(' ', 'T'))
  return Number.isNaN(d.getTime()) ? null : d
}

export function daysBetween(from, to) {
  const a = toDate(from)
  const b = toDate(to) || new Date()
  if (!a) return 0
  return Math.max(0, Math.floor((b.getTime() - a.getTime()) / 86400000))
}

export function addDays(dateStr, n) {
  const d = toDate(dateStr) || new Date()
  d.setDate(d.getDate() + n)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function num(v, def = 0) {
  const n = Number(v)
  return Number.isFinite(n) ? n : def
}

export function str(v) {
  return v === null || v === undefined ? '' : String(v)
}

export function paginate(list, query = {}) {
  const page = Math.max(1, num(query.page, 1) || 1)
  const pageSize = Math.min(1000, Math.max(1, num(query.page_size, 20) || 20))
  const start = (page - 1) * pageSize
  return { total: list.length, page, page_size: pageSize, list: list.slice(start, start + pageSize) }
}

export function clips(obj, keys) {
  const out = {}
  for (const k of keys) {
    if (obj[k] !== undefined) out[k] = obj[k]
  }
  return out
}

export function nowIso() {
  return fmtDateTime(new Date())
}

// 演示日期：始终以浏览器当天为准，保证看板「近 7 天」和月度累计都是最新数据
export const DEMO_TODAY = fmtDateTime().slice(0, 10)
export const DEMO_MONTH = DEMO_TODAY.slice(0, 7)

// 生成近 60 天、每天一班的产量计划（一天只允许一班，三班不能同时存在）
function demoPlans() {
  const shifts = ['morning', 'evening', 'night']
  const rows = []
  for (let i = 0; i < 60; i++) {
    const date = addDays(DEMO_TODAY, -i)
    const seedNum = Number(date.replace(/-/g, ''))
    const plan = 2450 + ((seedNum * 3) % 700) - 350
    const rate = 0.88 + ((seedNum % 19) / 100)
    const actual = Math.round(plan * rate * 10) / 10
    rows.push({
      id: i + 1,
      mine_id: 1,
      plan_date: date,
      plan_output: plan,
      actual_output: actual,
      shift: shifts[i % shifts.length],
      status: actual >= plan ? 2 : 1,
      created_at: `${date} 08:00:00`,
      last_settle_date: date,
    })
  }
  return rows
}

// 产量计划重排：按日期倒序（同日按原 ID 升序）重新编号 1→N，最新一条 ID=1
export function renumberPlans(list) {
  const sorted = [...list].sort((a, b) => {
    const byDate = String(b.plan_date || '').localeCompare(String(a.plan_date || ''))
    return byDate !== 0 ? byDate : num(a.id) - num(b.id)
  })
  sorted.forEach((row, i) => { row.id = i + 1 })
  list.length = 0
  list.push(...sorted)
  return list
}

export const ALERT_LEVELS = { 1: '提示', 2: '一般', 3: '严重' }
export const ZONE_DICT = ['主巷道', '主溜井', '采区A', '采区B', '回风巷']
export const DEVICE_TYPES = ['采掘设备', '运输设备', '通风设备', '排水设备', '供电设备']
export const TASK_TYPES = { transport: 'YSZY-', excavate: 'JJYZ-', inspect: 'XJZY-', support: 'ZHZY-' }
export const TASK_ROUTES = {
  transport: ['采区A→主溜井→主巷道', '采区B→主溜井→主巷道', '主巷道→主井底'],
  excavate: ['主巷道→采区A掘进面', '主巷道→采区B掘进面', '回风巷→掘进工作面'],
  inspect: ['主巷道→回风巷→主溜井', '主井底→运输巷道→回采工作面', '采区A→采区B→回风巷'],
  support: ['采区A→回采工作面支护段', '采区B→掘进工作面支护段', '主巷道→支护材料配送点'],
}
export const TASK_SHIFTS = ['morning', 'evening', 'night']

function defaultState() {
  const s = clone(seed)
  const recent = Date.now()
  s.t_production_plan = demoPlans()
  // 人员定位时间对齐到当前时间，页面“近 30 分钟在线”统计才有数据
  ;(s.t_personnel_track || []).forEach((t, i) => {
    const d = new Date(recent - (i + 1) * 6 * 60000)
    t.track_time = fmtDateTime(d)
  })
  s.__docChunks = {}
  for (const c of s.t_spec_chunk || []) {
    if (!s.__docChunks[c.doc_id]) s.__docChunks[c.doc_id] = []
    s.__docChunks[c.doc_id].push(c)
  }
  s.__mcpTrace = []
  s.__mcpSessions = []
  s.__seq = {
    track: Math.max(0, ...(s.t_personnel_track || []).map((x) => num(x.id))) + 1,
    task: Math.max(0, ...(s.t_operation_task || []).map((x) => num(x.id))) + 1,
    plan: Math.max(0, ...(s.t_production_plan || []).map((x) => num(x.id))) + 1,
    device: Math.max(0, ...(s.t_device || []).map((x) => num(x.id))) + 1,
    alert: Math.max(0, ...(s.t_alert || []).map((x) => num(x.id))) + 1,
    metric: Math.max(0, ...(s.t_safety_metric || []).map((x) => num(x.id))) + 1,
    article: Math.max(0, ...(s.t_spec_article || []).map((x) => num(x.id))) + 1,
    doc: Math.max(0, ...(s.t_spec_document || []).map((x) => num(x.id))) + 1,
    chunk: Math.max(0, ...(s.t_spec_chunk || []).map((x) => num(x.id))) + 1,
    user: Math.max(0, ...(s.t_user || []).map((x) => num(x.id))) + 1,
    mine: Math.max(0, ...(s.t_mine || []).map((x) => num(x.id))) + 1,
    evalCase: Math.max(0, ...(s.t_eval_case || []).map((x) => num(x.id))) + 1,
    evalRun: Math.max(0, ...(s.t_eval_run || []).map((x) => num(x.id))) + 1,
    evalReview: Math.max(0, ...(s.t_eval_review || []).map((x) => num(x.id))) + 1,
    qa: Math.max(0, ...(s.t_qa_log || []).map((x) => num(x.id))) + 1,
    log: Math.max(0, ...(s.t_operation_log || []).map((x) => num(x.id))) + 1,
    multiRun: Math.max(0, ...(s.t_multi_agent_run || []).map((x) => num(x.id))) + 1,
    multiStep: Math.max(0, ...(s.t_multi_agent_step || []).map((x) => num(x.id))) + 1,
    flow: Math.max(0, ...(s.t_agent_flow || []).map((x) => num(x.id))) + 1,
    session: Date.now(),
  }
  return s
}

function loadState() {
  try {
    const raw = JSON.parse(localStorage.getItem(STATE_KEY) || 'null')
    if (raw && raw.version === STATE_VERSION && raw.data && raw.data.t_user) {
      return raw.data
    }
  } catch (e) {
    // 版本不匹配或损坏，重置
  }
  const fresh = defaultState()
  try {
    localStorage.setItem(STATE_KEY, JSON.stringify({ version: STATE_VERSION, data: fresh }))
  } catch (e) {
    // 超出 localStorage 配额时仍保留内存态
  }
  return fresh
}

export const state = loadState()

export function persist() {
  try {
    localStorage.setItem(STATE_KEY, JSON.stringify({ version: STATE_VERSION, data: state }))
  } catch (e) {
    // 忽略配额错误
  }
}

export function nextSeq(key) {
  state.__seq[key] = num(state.__seq[key], 1)
  return state.__seq[key]++
}

// 重编号表：新增记录 id=1，其余整体 +1（保持“id=1 最新”）
export function prepend(list, row) {
  for (const item of list) item.id = num(item.id) + 1
  row.id = 1
  list.unshift(row)
  return row
}

export const ok = (data, message = 'ok') => ({ status: 200, body: { code: 0, message, data } })
export const okNull = (message = 'ok') => ({ status: 200, body: { code: 0, message, data: null } })
export const fail = (status, detail) => ({ status, body: { detail } })
export const codeFail = (message, code = 1) => ({ status: 200, body: { code, message, data: null } })

export function currentUser() {
  let info = null
  try {
    info = JSON.parse(localStorage.getItem('zk_user_info') || 'null')
  } catch (e) {
    info = null
  }
  const username = info?.username
  const user = (state.t_user || []).find((u) => u.username === username)
  if (user) return user
  return (state.t_user || []).find((u) => u.role === 'admin') || state.t_user?.[0] || { id: 1, username: 'admin', real_name: '系统管理员', role: 'admin', mine_id: 1, status: 1 }
}

export function mineName(id) {
  const m = (state.t_mine || []).find((x) => num(x.id) === num(id, 1))
  return m?.mine_name || state.t_mine?.[0]?.mine_name || '示范煤矿一号矿'
}

export function workerName(id) {
  const u = (state.t_user || []).find((x) => num(x.id) === num(id))
  return u?.real_name || u?.username || `人员#${id}`
}

export function allZones() {
  const set = new Set()
  for (const t of state.t_personnel_track || []) set.add(t.zone_code)
  for (const m of state.t_safety_metric || []) set.add(m.zone_code)
  return [...set].filter(Boolean).sort()
}

export function currentMonthRange() {
  return { month: DEMO_MONTH }
}

export function dailySeries(rows, endDate, days, field) {
  const map = {}
  for (const r of rows) {
    const k = r.plan_date
    map[k] = num(map[k]) + num(r[field])
  }
  const dates = []
  const vals = []
  for (let i = days - 1; i >= 0; i--) {
    const d = addDays(endDate, -i)
    dates.push(d)
    vals.push(num(map[d]))
  }
  return { dates, values: vals }
}

export function statusOfScore(score) {
  if (score >= 70) return 0
  if (score <= 40) return 2
  return 1
}

export function safeJson(v, def) {
  if (v === null || v === undefined || v === '') return def
  if (typeof v === 'object') return v
  try {
    return JSON.parse(v)
  } catch (e) {
    return def
  }
}
