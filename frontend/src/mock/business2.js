import {
  state, persist, ok, fail, paginate, num, str, dateOnly, fmtDateTime, nowIso,
  DEMO_TODAY, prepend, renumberPlans, nextSeq, currentUser, safeJson,
  DEVICE_TYPES, TASK_TYPES, TASK_ROUTES, TASK_SHIFTS, statusOfScore,
} from './core'
import { route } from './router'

const ACTION_LABELS = {
  login: '登录', logout: '退出', create: '新增', update: '修改', delete: '删除',
  handle: '处理报警', refresh: '数据刷新', upload: '上传资料', ask: '智能问答',
  eval_run: '评估跑分', default: '设为默认', test: '测试连接',
}

function taskPrefix(type) {
  return TASK_TYPES[type] || ''
}

function nextTaskNo() {
  const day = DEMO_TODAY.replace(/-/g, '')
  const rows = (state.t_operation_task || []).filter((t) => str(t.task_no).startsWith(`OP${day}`))
  const max = rows.reduce((m, t) => Math.max(m, num(str(t.task_no).slice(-4))), 0)
  return `OP${day}${String(max + 1).padStart(4, '0')}`
}

function nextEquipmentNo(type) {
  const prefix = taskPrefix(type)
  const rows = (state.t_operation_task || []).filter((t) => str(t.equipment_no).startsWith(prefix))
  const max = rows.reduce((m, t) => Math.max(m, num(str(t.equipment_no).slice(prefix.length))), 0)
  return `${prefix}${String(max + 1).padStart(3, '0')}`
}

function outputView(p) {
  return {
    id: p.id,
    mine_id: p.mine_id,
    plan_date: p.plan_date,
    plan_output: num(p.plan_output),
    actual_output: num(p.actual_output),
    shift: p.shift ?? null,
    status: num(p.status),
  }
}

function deviceHealthDetail(d) {
  const metricsByType = {
    采掘设备: [
      ['截割电机温度', '℃', 58, 6, 72],
      ['液压系统油压', 'MPa', 24, 2, 30],
      ['截割振动烈度', 'mm/s', 3.2, 0.8, 5],
    ],
    运输设备: [
      ['主电机温度', '℃', 55, 8, 75],
      ['皮带运行速度', 'm/s', 3.8, 0.3, 4.5],
      ['轴承温升', 'K', 22, 6, 40],
    ],
    通风设备: [
      ['输出风量', 'm³/min', 2600, 200, 3200],
      ['电机温度', '℃', 52, 7, 72],
      ['出口风压', 'kPa', 2.4, 0.4, 3.2],
    ],
    排水设备: [
      ['排水流量', 'm³/h', 420, 40, 560],
      ['电机温度', '℃', 54, 7, 74],
      ['出口压力', 'MPa', 1.6, 0.2, 2.4],
    ],
    供电设备: [
      ['输出电压', 'V', 690, 12, 760],
      ['负载率', '%', 62, 10, 90],
      ['绕组温度', '℃', 61, 6, 80],
    ],
  }
  const defs = metricsByType[d.device_type] || metricsByType['采掘设备']
  const health = num(d.health_score)
  const metrics = defs.map((m, i) => {
    const seedNum = num(String(d.id || 1).replace(/\D/g, ''), 1) + i * 7 + num(health).toFixed(0)
    const wave = ((seedNum * 13) % 17) / 17
    const value = +(m[2] + (wave - 0.45) * m[3] * 1.6).toFixed(2)
    let status = 0
    if (health <= 40 || value >= m[4]) status = 2
    else if (health < 70 || value >= m[2] + m[3]) status = 1
    return { name: m[0], unit: m[1], value, status }
  })
  const statusText = health >= 70 ? '正常' : health <= 40 ? '停机' : '告警'
  const advice = health >= 90
    ? '设备运行状态良好，按计划开展日常巡检即可。'
    : health >= 70
      ? '设备整体正常，建议关注温度与振动趋势，提前安排保养。'
      : health > 40
        ? '设备健康度偏低，建议 24 小时内安排检修并加密监测频次。'
        : '设备已停机，请立即隔离并安排专项检修，恢复前禁止启动。'
  return {
    id: d.id,
    device_code: d.device_code,
    device_name: d.device_name,
    health_score: health,
    status: num(d.status, statusOfScore(health)),
    status_text: statusText,
    advice,
    metrics,
  }
}

function logView(r) {
  return {
    id: r.id,
    created_at: r.created_at,
    user_id: r.user_id,
    username: r.username,
    real_name: r.real_name,
    role: r.role,
    ip: r.ip,
    action: r.action,
    action_label: ACTION_LABELS[r.action] || r.action,
    description: r.description,
    module: r.module,
    target: r.target,
    detail: r.detail,
    method: r.method,
    path: r.path,
    status_code: num(r.status_code, 200),
    result: r.result || 'success',
    error: r.error,
    latency_ms: num(r.latency_ms),
    trace_id: r.trace_id,
  }
}

export const business2Routes = [
  // ===== 无人化作业 =====
  route('GET', '/operations/tasks', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_operation_task || [])]
    if (q.status !== undefined && q.status !== '') list = list.filter((t) => num(t.status) === num(q.status))
    if (q.mine_id) list = list.filter((t) => num(t.mine_id) === num(q.mine_id))
    if (q.task_type) list = list.filter((t) => t.task_type === q.task_type)
    list.sort((a, b) => {
      const at = String(a.created_at || '')
      const bt = String(b.created_at || '')
      return bt.localeCompare(at) || num(b.id) - num(a.id)
    })
    return ok(paginate(list.map((t) => ({
      id: t.id,
      task_no: t.task_no,
      mine_id: t.mine_id,
      task_type: t.task_type,
      equipment_no: t.equipment_no ?? null,
      route: t.route ?? null,
      shift: t.shift ?? null,
      status: num(t.status),
      operator_id: t.operator_id ?? null,
      start_time: t.start_time ?? null,
      end_time: t.end_time ?? null,
      created_at: t.created_at ?? null,
    })), q))
  }),

  route('POST', '/operations/tasks', (ctx) => {
    const b = ctx.body || {}
    const type = str(b.task_type)
    const prefix = taskPrefix(type)
    if (!prefix) return fail(400, `未知的作业类型：${type}`)
    let equipmentNo = str(b.equipment_no).trim()
    if (!equipmentNo) equipmentNo = nextEquipmentNo(type)
    else if (!equipmentNo.startsWith(prefix) || equipmentNo === prefix) {
      return fail(400, `设备编号错误：${type} 作业编号必须以 ${prefix} 开头`)
    }
    const routes = TASK_ROUTES[type]
    const count = (state.t_operation_task || []).filter((t) => t.task_type === type).length
    const routeText = str(b.route).trim() || routes[count % routes.length]
    const row = {
      id: nextSeq('task'),
      task_no: nextTaskNo(),
      mine_id: num(b.mine_id, 1),
      task_type: type,
      equipment_no: equipmentNo,
      route: routeText,
      shift: b.shift || TASK_SHIFTS[count % TASK_SHIFTS.length],
      status: 0,
      operator_id: b.operator_id ?? null,
      start_time: null,
      end_time: null,
      created_at: nowIso(),
    }
    state.t_operation_task.push(row)
    persist()
    return ok({
      task_no: row.task_no,
      vehicle_no: row.equipment_no,
      status: row.status,
      route: row.route,
      start_time: null,
    }, '任务创建成功')
  }),

  route('PUT', '/operations/tasks/:id/status', (ctx) => {
    const t = (state.t_operation_task || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!t) return fail(404, '任务不存在')
    const status = num(ctx.body?.status, 0)
    t.status = status
    if (status === 1 && !t.start_time) t.start_time = fmtDateTime()
    if (status === 2) t.end_time = fmtDateTime()
    persist()
    return ok({ id: t.id, status: t.status })
  }),

  route('PUT', '/operations/tasks/:id', (ctx) => {
    const t = (state.t_operation_task || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!t) return fail(404, '任务不存在')
    const b = ctx.body || {}
    if (b.task_type !== undefined && !taskPrefix(b.task_type)) return fail(400, '未知的作业类型')
    if (b.equipment_no !== undefined) {
      const prefix = taskPrefix(b.task_type || t.task_type)
      if (str(b.equipment_no) && !str(b.equipment_no).startsWith(prefix)) {
        return fail(400, `设备编号错误：必须以 ${prefix} 开头`)
      }
    }
    for (const k of ['mine_id', 'task_type', 'equipment_no', 'route', 'shift']) {
      if (b[k] !== undefined) t[k] = b[k]
    }
    persist()
    return ok({ id: t.id, task_no: t.task_no, status: num(t.status) })
  }),

  route('DELETE', '/operations/tasks/:id', (ctx) => {
    const idx = (state.t_operation_task || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '任务不存在')
    const [removed] = state.t_operation_task.splice(idx, 1)
    persist()
    return ok({ message: `已删除任务 ${removed.task_no}` })
  }),

  // ===== 生产调度 =====
  route('GET', '/production/outputs', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_production_plan || [])]
    if (q.mine_id) list = list.filter((p) => num(p.mine_id) === num(q.mine_id))
    if (q.start_date) list = list.filter((p) => str(p.plan_date) >= q.start_date)
    if (q.end_date) list = list.filter((p) => str(p.plan_date) <= q.end_date)
    list.sort((a, b) => num(a.id) - num(b.id))
    return ok(paginate(list.map(outputView), q))
  }),

  route('GET', '/production/trend', (ctx) => {
    const days = Math.min(90, Math.max(1, num(ctx.query.days, 7)))
    const mineId = ctx.query.mine_id ? num(ctx.query.mine_id) : null
    const rows = (state.t_production_plan || []).filter((p) => !mineId || num(p.mine_id) === mineId)
    const map = {}
    for (const p of rows) {
      if (!map[p.plan_date]) map[p.plan_date] = { plan: 0, actual: 0 }
      map[p.plan_date].plan += num(p.plan_output)
      map[p.plan_date].actual += num(p.actual_output)
    }
    return ok(dailySeriesFromMap(map, DEMO_TODAY, days))
  }),

  route('POST', '/production/plans', (ctx) => {
    const b = ctx.body || {}
    if (!b.plan_date) return fail(400, '计划日期不能为空')
    const mineId = num(b.mine_id, 1)
    const duplicated = (state.t_production_plan || []).some(
      (p) => num(p.mine_id, 1) === mineId && str(p.plan_date) === str(b.plan_date)
    )
    if (duplicated) return fail(400, `${b.plan_date} 已有产量计划，一天只能有一班`)
    const row = {
      id: 0,
      mine_id: mineId,
      plan_date: b.plan_date,
      plan_output: num(b.plan_output),
      actual_output: 0,
      shift: b.shift ?? null,
      status: 0,
      created_at: nowIso(),
      last_settle_date: null,
    }
    const list = state.t_production_plan || []
    list.push(row)
    renumberPlans(list)
    persist()
    return ok({ id: row.id, plan_date: row.plan_date }, '产量计划已创建')
  }),

  route('PUT', '/production/plans/:id', (ctx) => {
    const p = (state.t_production_plan || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!p) return fail(404, '产量计划不存在')
    const mineId = ctx.body?.mine_id !== undefined ? num(ctx.body.mine_id, 1) : num(p.mine_id, 1)
    const planDate = ctx.body?.plan_date !== undefined ? str(ctx.body.plan_date) : str(p.plan_date)
    if (!planDate) return fail(400, '计划日期不能为空')
    const duplicated = (state.t_production_plan || []).some(
      (x) => num(x.id) !== num(p.id) && num(x.mine_id, 1) === mineId && str(x.plan_date) === planDate
    )
    if (duplicated) return fail(400, `${planDate} 已有产量计划，一天只能有一班`)
    for (const k of ['mine_id', 'plan_date', 'plan_output', 'shift']) {
      if (ctx.body?.[k] !== undefined) p[k] = ctx.body[k]
    }
    p.status = num(p.actual_output) >= num(p.plan_output) && num(p.plan_output) > 0 ? 2 : num(p.actual_output) > 0 ? 1 : 0
    renumberPlans(state.t_production_plan)
    persist()
    return ok({ id: p.id, plan_date: p.plan_date })
  }),

  route('DELETE', '/production/plans/:id', (ctx) => {
    const idx = (state.t_production_plan || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '产量计划不存在')
    const [removed] = state.t_production_plan.splice(idx, 1)
    renumberPlans(state.t_production_plan)
    persist()
    return ok({ message: `已删除 ${removed.plan_date} 的产量计划` })
  }),

  // ===== 设备运维 =====
  route('GET', '/devices/types', () => ok({ list: DEVICE_TYPES })),

  route('GET', '/devices', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_device || [])]
    if (q.mine_id) list = list.filter((d) => num(d.mine_id) === num(q.mine_id))
    if (q.device_type) list = list.filter((d) => d.device_type === q.device_type)
    if (q.status !== undefined && q.status !== '') list = list.filter((d) => num(d.status) === num(q.status))
    list.sort((a, b) => num(a.id) - num(b.id))
    return ok(paginate(list.map((d) => ({
      id: d.id,
      mine_id: d.mine_id,
      device_code: d.device_code,
      device_name: d.device_name,
      device_type: d.device_type,
      health_score: d.health_score === null || d.health_score === undefined ? null : +num(d.health_score).toFixed(2),
      status: num(d.status),
      install_date: d.install_date ?? null,
    })), q))
  }),

  route('GET', '/devices/:id/health', (ctx) => {
    const d = (state.t_device || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!d) return fail(404, '设备不存在')
    return ok(deviceHealthDetail(d))
  }),

  route('POST', '/devices', (ctx) => {
    const b = ctx.body || {}
    if (!DEVICE_TYPES.includes(b.device_type)) return fail(400, '设备类型非法')
    if ((state.t_device || []).some((d) => d.device_code === b.device_code)) return fail(400, '设备编码已存在')
    const row = {
      id: 0,
      mine_id: num(b.mine_id, 1),
      device_code: str(b.device_code),
      device_name: str(b.device_name),
      device_type: b.device_type,
      health_score: 100,
      status: 0,
      install_date: b.install_date || null,
      created_at: nowIso(),
      health_date: DEMO_TODAY,
    }
    prepend(state.t_device, row)
    persist()
    return ok({ id: row.id, device_code: row.device_code }, '设备已添加')
  }),

  route('PUT', '/devices/:id', (ctx) => {
    const d = (state.t_device || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!d) return fail(404, '设备不存在')
    if (ctx.body?.device_type !== undefined && !DEVICE_TYPES.includes(ctx.body.device_type)) return fail(400, '设备类型非法')
    if (ctx.body?.device_code && (state.t_device || []).some((x) => x.device_code === ctx.body.device_code && num(x.id) !== num(d.id))) {
      return fail(400, '设备编码已存在')
    }
    for (const k of ['mine_id', 'device_code', 'device_name', 'device_type', 'install_date']) {
      if (ctx.body?.[k] !== undefined) d[k] = ctx.body[k]
    }
    persist()
    return ok({ id: d.id, device_code: d.device_code })
  }),

  route('DELETE', '/devices/:id', (ctx) => {
    const idx = (state.t_device || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '设备不存在')
    const [removed] = state.t_device.splice(idx, 1)
    persist()
    return ok({ message: `已删除设备 ${removed.device_name}` })
  }),

  route('POST', '/devices/metrics', (ctx) => {
    const d = (state.t_device || []).find((x) => num(x.id) === num(ctx.body?.device_id))
    if (!d) return fail(404, '设备不存在')
    if (num(d.status) === 2) {
      d.health_score = 100
      d.status = 0
    } else {
      d.health_score = Math.max(0, +(num(d.health_score) - (8 + Math.random() * 2)).toFixed(2))
      d.status = statusOfScore(num(d.health_score))
    }
    d.health_date = DEMO_TODAY
    persist()
    return ok({ id: d.id, health_score: d.health_score, status: num(d.status) })
  }),

  // ===== 系统管理 =====
  route('GET', '/system/mines', (ctx) => ok(paginate((state.t_mine || []).map((m) => ({
    id: m.id,
    mine_code: m.mine_code,
    mine_name: m.mine_name,
    mine_type: m.mine_type,
    annual_output: m.annual_output === null || m.annual_output === undefined ? null : num(m.annual_output),
    location: m.location ?? null,
    license_no: m.license_no ?? null,
    status: num(m.status),
  })), ctx.query))),

  route('POST', '/system/mines', (ctx) => {
    const b = ctx.body || {}
    if (!b.mine_code || !b.mine_name || !b.mine_type) return fail(400, '矿山编码、名称、类型不能为空')
    const row = {
      id: nextSeq('mine'),
      mine_code: b.mine_code,
      mine_name: b.mine_name,
      mine_type: b.mine_type,
      annual_output: b.annual_output ?? null,
      location: b.location ?? null,
      license_no: b.license_no ?? null,
      status: num(b.status, 0),
      created_at: nowIso(),
    }
    state.t_mine.push(row)
    persist()
    return ok({ id: row.id }, '矿山已创建')
  }),

  route('PUT', '/system/mines/:id', (ctx) => {
    const m = (state.t_mine || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!m) return fail(404, '矿山不存在')
    for (const k of ['mine_name', 'mine_type', 'annual_output', 'location', 'license_no', 'status']) {
      if (ctx.body?.[k] !== undefined) m[k] = ctx.body[k]
    }
    persist()
    return ok({ id: m.id })
  }),

  route('DELETE', '/system/mines/:id', (ctx) => {
    const idx = (state.t_mine || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '矿山不存在')
    state.t_mine.splice(idx, 1)
    persist()
    return ok({ id: num(ctx.params.id) })
  }),

  route('GET', '/system/users', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_user || [])]
    if (q.role) list = list.filter((u) => u.role === q.role)
    list.sort((a, b) => num(a.id) - num(b.id))
    return ok(paginate(list.map((u) => ({
      id: u.id,
      username: u.username,
      real_name: u.real_name ?? null,
      role: u.role,
      mine_id: u.mine_id ?? null,
      phone: u.phone ?? null,
      status: num(u.status, 1),
      created_at: u.created_at ?? null,
    })), q))
  }),

  route('POST', '/system/users', (ctx) => {
    const b = ctx.body || {}
    if (!b.username) return fail(400, '用户名不能为空')
    if ((state.t_user || []).some((u) => u.username === b.username)) return fail(400, '用户名已存在')
    const row = {
      id: nextSeq('user'),
      username: b.username,
      real_name: b.real_name ?? null,
      role: b.role || 'safety',
      mine_id: b.mine_id ?? 1,
      phone: b.phone ?? null,
      status: num(b.status, 1),
      created_at: nowIso(),
    }
    state.t_user.push(row)
    persist()
    return ok({ id: row.id }, '用户已创建')
  }),

  route('PUT', '/system/users/:id', (ctx) => {
    const u = (state.t_user || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!u) return fail(404, '用户不存在')
    for (const k of ['real_name', 'role', 'mine_id', 'phone', 'status']) {
      if (ctx.body?.[k] !== undefined) u[k] = ctx.body[k]
    }
    persist()
    return ok({ id: u.id })
  }),

  route('DELETE', '/system/users/:id', (ctx) => {
    const idx = (state.t_user || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '用户不存在')
    state.t_user.splice(idx, 1)
    persist()
    return ok({ id: num(ctx.params.id) })
  }),

  // ===== 操作日志 =====
  route('GET', '/logs/actions', () => {
    const map = {}
    for (const r of state.t_operation_log || []) {
      const k = r.action || 'unknown'
      map[k] = (map[k] || 0) + 1
    }
    return ok(Object.entries(map)
      .sort((a, b) => b[1] - a[1])
      .map(([value, count]) => ({ value, label: ACTION_LABELS[value] || value, count })))
  }),

  route('GET', '/logs/suggest', () => {
    const buckets = {}
    const add = (type, value) => {
      const v = str(value).trim()
      if (!v || v.length > 80) return
      const key = `${type}|${v}`
      if (!buckets[key]) buckets[key] = { value: v, type, count: 0 }
      buckets[key].count++
    }
    for (const r of state.t_operation_log || []) {
      add('操作内容', r.description)
      add('对象', r.target)
      add('账号', r.username)
      add('操作人', r.real_name)
      add('模块', r.module)
      add('接口', r.path)
    }
    return ok(Object.values(buckets).sort((a, b) => b.count - a.count).slice(0, 200))
  }),

  route('GET', '/logs', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_operation_log || [])]
    if (q.keyword) {
      const k = str(q.keyword).toLowerCase()
      list = list.filter((r) => ['description', 'target', 'username', 'real_name', 'module', 'path', 'detail']
        .some((f) => str(r[f]).toLowerCase().includes(k)))
    }
    if (q.action) list = list.filter((r) => r.action === q.action)
    if (q.result) list = list.filter((r) => r.result === q.result)
    if (q.start) list = list.filter((r) => dateOnly(r.created_at) >= dateOnly(q.start))
    if (q.end) list = list.filter((r) => dateOnly(r.created_at) <= dateOnly(q.end))
    const page = Math.max(1, num(q.page, 1))
    const pageSize = Math.min(200, Math.max(1, num(q.page_size, 20)))
    list.sort((a, b) => num(b.id) - num(a.id))
    return ok({
      total: list.length,
      page,
      page_size: pageSize,
      list: list.slice((page - 1) * pageSize, page * pageSize).map(logView),
    })
  }),
]

function dailySeriesFromMap(map, endDate, days) {
  const dates = []
  const plan = []
  const actual = []
  for (let i = days - 1; i >= 0; i--) {
    const d = shiftDate(endDate, -i)
    dates.push(d)
    plan.push(num(map[d]?.plan))
    actual.push(num(map[d]?.actual))
  }
  return { dates, plan, actual }
}

function shiftDate(dateStr, n) {
  const d = new Date(`${dateStr}T00:00:00`)
  d.setDate(d.getDate() + n)
  const p = (x) => String(x).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}
