import {
  state, persist, ok, fail, codeFail, paginate, num, str, dateOnly, toDate,
  fmtDateTime, nowIso, DEMO_TODAY, DEMO_MONTH, currentUser, mineName, workerName,
  allZones, dailySeries, prepend, nextSeq, safeJson, daysBetween, addDays,
} from './core'
import { route } from './router'

const ACCOUNTS = {
  admin: { password: 'admin123', role: 'admin' },
  safety: { password: 'safety123', role: 'safety' },
  dispatcher: { password: 'disp123', role: 'dispatcher' },
  maintainer: { password: 'maint123', role: 'maintainer' },
}

function userByUsername(username) {
  return (state.t_user || []).find((u) => u.username === username)
}

function tokenFor(user) {
  return `demo.${btoa(unescape(encodeURIComponent(user.username)))}.${user.role}`
}

function manualDaysSinceSevere() {
  const rows = (state.t_alert || [])
    .filter((a) => num(a.level) === 3 && !str(a.content).startsWith('[自动监测]'))
    .map((a) => a.alert_time || a.created_at)
    .filter(Boolean)
    .sort()
  if (!rows.length) return 365
  return daysBetween(rows[rows.length - 1], DEMO_TODAY)
}

function recentAlerts(n) {
  return [...(state.t_alert || [])]
    .sort((a, b) => String(b.created_at || b.alert_time || '').localeCompare(String(a.created_at || a.alert_time || '')))
    .slice(0, n)
}

function metricLatestByType(rows) {
  const map = {}
  for (const m of rows) {
    if (!map[m.metric_type]) map[m.metric_type] = m
  }
  return map
}

function metricStatus(type, value) {
  const t = Number(value)
  if (type === '瓦斯') return t >= 1.0 ? 2 : t >= 0.7 ? 1 : 0
  if (type === '一氧化碳') return t >= 24 ? 2 : t >= 16.8 ? 1 : 0
  if (type === '粉尘') return t >= 4.0 ? 2 : t >= 2.8 ? 1 : 0
  return 0
}

function dashboardOverview(query) {
  const mineId = num(query.mine_id, 1)
  const alerts = (state.t_alert || []).filter((a) => num(a.mine_id, 1) === mineId)
  const tracks = (state.t_personnel_track || []).filter((t) => !t.mine_id || num(t.mine_id) === mineId)
  const tasks = (state.t_operation_task || []).filter((t) => num(t.mine_id, 1) === mineId)
  const allPlans = (state.t_production_plan || []).filter((p) => num(p.mine_id, 1) === mineId)
  const plans = allPlans.filter((p) => str(p.plan_date).slice(0, 7) === DEMO_MONTH)
  const monthPlan = plans.reduce((s, p) => s + num(p.plan_output), 0)
  const monthActual = plans.reduce((s, p) => s + num(p.actual_output), 0)
  const trend = dailySeries(allPlans, DEMO_TODAY, 7, 'plan_output')
  const actualSeries = dailySeries(allPlans, DEMO_TODAY, 7, 'actual_output')
  const levelStat = { 1: 0, 2: 0, 3: 0 }
  for (const a of alerts) levelStat[num(a.level, 1)] = (levelStat[num(a.level, 1)] || 0) + 1
  const daily = trend.dates.map((date, i) => ({ date, plan: trend.values[i], actual: actualSeries.values[i] }))
  return {
    mine_name: mineName(mineId),
    safety_days: manualDaysSinceSevere(),
    safe_days: manualDaysSinceSevere(),
    total_workers_underground: new Set(tracks.map((t) => t.worker_id)).size,
    underground_count: new Set(tracks.map((t) => t.worker_id)).size,
    active_tasks: tasks.filter((t) => num(t.status) === 1).length,
    month_plan_output: monthPlan,
    month_actual_output: monthActual,
    plan_output: monthPlan,
    actual_output: monthActual,
    pending_alerts: alerts.filter((a) => num(a.status) === 0).length,
    alert_trend: daily,
    output_trend: { dates: trend.dates, plan: trend.values, actual: actualSeries.values },
    trend: { dates: trend.dates, plan: trend.values, actual: actualSeries.values },
    alert_stat: [
      { name: '提示', value: levelStat[1] || 0 },
      { name: '一般', value: levelStat[2] || 0 },
      { name: '严重', value: levelStat[3] || 0 },
    ],
    alert_stats: { info: levelStat[1] || 0, warning: levelStat[2] || 0, danger: levelStat[3] || 0 },
    recent_alerts: recentAlerts(8).map((a) => ({
      id: a.id,
      alert_type: a.alert_type,
      level: num(a.level, 1),
      zone: '',
      message: a.content || a.alert_type,
      occurred_at: a.alert_time || a.created_at,
      status: num(a.status),
    })),
    device_online_rate: 96,
  }
}

function safetyOverview(query) {
  const mineId = num(query.mine_id, 1)
  const zone = str(query.zone)
  const rows = (state.t_safety_metric || [])
    .filter((m) => num(m.mine_id, 1) === mineId && (!zone || m.zone_code === zone))
    .sort((a, b) => String(b.collect_time || '').localeCompare(String(a.collect_time || '')))
  const recent200 = rows.slice(0, 200)
  const latest = metricLatestByType(recent200)
  const env = {}
  const alias = { 瓦斯: 'gas', 一氧化碳: 'co', 粉尘: 'dust', 水位: 'water', 温度: 'temp', 湿度: 'humidity', 氧气: 'o2' }
  for (const [type, key] of Object.entries(alias)) {
    if (latest[type]) {
      env[key] = num(latest[type].metric_value)
      env[`${key}_status`] = metricStatus(type, latest[type].metric_value)
    }
  }
  env.temp = env.temp ?? 22.5
  env.humidity = env.humidity ?? 45.0
  env.o2 = env.o2 ?? 20.8
  env.temp_status = env.temp_status ?? 0
  env.humidity_status = env.humidity_status ?? 0
  env.o2_status = env.o2_status ?? 0

  const times = [...new Set(recent200.map((m) => str(m.collect_time).slice(11, 16)).filter(Boolean))].slice(0, 20)
  const historyMap = {}
  for (const m of recent200) {
    const t = str(m.collect_time).slice(11, 16)
    if (!t) continue
    if (!historyMap[m.metric_type]) historyMap[m.metric_type] = {}
    if (historyMap[m.metric_type][t] === undefined) historyMap[m.metric_type][t] = num(m.metric_value)
  }
  const pick = (type) => times.map((t) => historyMap[type]?.[t] ?? 0)
  const history = {
    times,
    gas: pick('瓦斯'),
    co: pick('一氧化碳'),
    dust: pick('粉尘'),
    temp: times.map(() => 22.5),
  }

  return {
    metrics: rows.slice(0, 50).map((m) => ({
      id: m.id,
      zone_code: m.zone_code,
      metric_type: m.metric_type,
      metric_value: num(m.metric_value),
      unit: m.unit || null,
      collect_time: m.collect_time,
    })),
    environment: env,
    env_history: history,
    recent_alerts: recentAlerts(10).map((a) => ({
      id: a.id,
      alert_type: a.alert_type,
      level: num(a.level, 1),
      content: a.content,
      status: num(a.status),
      zone_code: a.zone_code,
      alert_time: a.alert_time,
    })),
    updated_at: rows[0]?.collect_time || nowIso(),
  }
}

function autoAlertsForMetric(row) {
  const thresholds = { 瓦斯: ['%', 1.0], 一氧化碳: ['ppm', 24], 粉尘: ['mg/m³', 4.0] }
  const th = thresholds[row.metric_type]
  if (!th || num(row.metric_value) < th[1]) return null
  return {
    id: 0,
    mine_id: row.mine_id,
    alert_type: `${row.metric_type}超限`,
    level: 3,
    content: `[自动监测] ${row.zone_code} ${row.metric_type}=${row.metric_value}${th[0]} 超过限值 ${th[1]}`,
    status: 0,
    handler_id: null,
    zone_code: row.zone_code,
    alert_time: row.collect_time || nowIso(),
    created_at: nowIso(),
  }
}

function refreshStatus() {
  const metrics = state.t_safety_metric || []
  const alerts = state.t_alert || []
  const logs = [...(state.t_safety_refresh_log || [])].sort((a, b) =>
    String(b.executed_at || '').localeCompare(String(a.executed_at || '')),
  )
  const brief = (r) => (r ? {
    run_type: r.run_type,
    created_count: num(r.created_count),
    deleted_count: num(r.deleted_count),
    total_after: num(r.total_after),
    executed_at: r.executed_at,
  } : null)
  const lastAuto = logs.find((r) => r.run_type === 'auto') || null
  const today = fmtDateTime().slice(0, 10)
  const todays = logs.filter((r) => r.run_date === today)
  return {
    enabled: true,
    refresh_time: '00:05',
    batch_size: 40,
    max_rows: 3000,
    current_rows: metrics.length,
    auto_rows: metrics.filter((m) => m.source === 'auto').length,
    alert_batch_size: 3,
    alert_max_rows: 200,
    auto_alert_rows: alerts.filter((a) => str(a.content).startsWith('[自动监测]')).length,
    refreshed_today: todays.length > 0,
    today_batches: todays.length,
    last_refresh: brief(logs[0]),
    last_auto_refresh: brief(lastAuto),
    next_refresh_at: `${addDays(today, 1)} 00:05`,
  }
}

export const businessRoutes = [
  route('POST', '/auth/login', (ctx) => {
    const username = str(ctx.body?.username)
    const password = str(ctx.body?.password)
    const user = userByUsername(username)
    if (!user) return fail(401, '用户名或密码错误')
    if (num(user.status, 1) !== 1) return fail(403, '账号已被禁用')
    const demo = ACCOUNTS[username]
    const okPassword = demo ? demo.password === password : password === '123456'
    if (!okPassword) return fail(401, '用户名或密码错误')
    const data = {
      access_token: tokenFor(user),
      refresh_token: `refresh.${tokenFor(user)}`,
      token_type: 'bearer',
      username: user.username,
      real_name: user.real_name,
      role: user.role,
    }
    try {
      localStorage.setItem('zk_access_token', data.access_token)
      localStorage.setItem('zk_user_info', JSON.stringify({ username: user.username, real_name: user.real_name, role: user.role }))
    } catch (e) { /* ignore */ }
    return ok(data)
  }),

  route('POST', '/auth/refresh', (ctx) => {
    const token = str(ctx.body?.refresh_token)
    const username = token.split('.')[1] || ''
    let decoded = ''
    try { decoded = decodeURIComponent(escape(atob(username))) } catch (e) { decoded = '' }
    const user = userByUsername(decoded) || userByUsername('admin')
    const data = {
      access_token: tokenFor(user),
      refresh_token: `refresh.${tokenFor(user)}`,
      token_type: 'bearer',
      username: user.username,
      real_name: user.real_name,
      role: user.role,
    }
    try {
      localStorage.setItem('zk_access_token', data.access_token)
      localStorage.setItem('zk_user_info', JSON.stringify({ username: user.username, real_name: user.real_name, role: user.role }))
    } catch (e) { /* ignore */ }
    return ok(data)
  }),

  route('GET', '/auth/me', () => {
    const u = currentUser()
    return ok({
      id: u.id,
      username: u.username,
      real_name: u.real_name,
      role: u.role,
      mine_id: u.mine_id,
      phone: u.phone,
      status: num(u.status, 1),
    })
  }),

  route('GET', '/dashboard/overview', (ctx) => ok(dashboardOverview(ctx.query))),

  route('GET', '/safety/overview', (ctx) => ok(safetyOverview(ctx.query))),

  route('GET', '/safety/alerts', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_alert || [])]
    if (q.status !== undefined && q.status !== '') list = list.filter((a) => num(a.status) === num(q.status))
    if (q.mine_id) list = list.filter((a) => num(a.mine_id) === num(q.mine_id))
    if (q.zone) list = list.filter((a) => a.zone_code === q.zone)
    list.sort((a, b) => num(a.id) - num(b.id))
    return ok(paginate(list, q))
  }),

  route('PUT', '/safety/alerts/:id/handle', (ctx) => {
    const a = (state.t_alert || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!a) return ok(null, '报警不存在')
    a.status = num(ctx.body?.status, 1)
    a.handler_id = currentUser().id
    persist()
    return ok({ id: a.id, status: a.status })
  }),

  route('POST', '/safety/alerts', (ctx) => {
    const b = ctx.body || {}
    if (!b.alert_type) return fail(400, '报警类型不能为空')
    const row = {
      id: 0,
      mine_id: num(b.mine_id, 1),
      alert_type: b.alert_type,
      level: num(b.level, 1),
      content: b.content ?? null,
      status: num(b.status, 0),
      handler_id: null,
      zone_code: b.zone_code ?? null,
      alert_time: nowIso(),
      created_at: nowIso(),
    }
    prepend(state.t_alert, row)
    persist()
    return ok({ id: row.id })
  }),

  route('PUT', '/safety/alerts/:id', (ctx) => {
    const a = (state.t_alert || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!a) return fail(404, '报警不存在')
    const b = ctx.body || {}
    for (const k of ['alert_type', 'level', 'content', 'status', 'zone_code']) {
      if (b[k] !== undefined) a[k] = b[k]
    }
    persist()
    return ok({ id: a.id, status: num(a.status) })
  }),

  route('DELETE', '/safety/alerts/:id', (ctx) => {
    const idx = (state.t_alert || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '报警不存在')
    state.t_alert.splice(idx, 1)
    persist()
    return ok({ message: '报警已删除' })
  }),

  route('GET', '/safety/metrics', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_safety_metric || [])]
    if (q.mine_id) list = list.filter((m) => num(m.mine_id) === num(q.mine_id))
    if (q.zone_code) list = list.filter((m) => m.zone_code === q.zone_code)
    if (q.metric_type) list = list.filter((m) => m.metric_type === q.metric_type)
    list.sort((a, b) => num(a.id) - num(b.id))
    return ok(paginate(list.map((m) => ({
      id: m.id,
      mine_id: m.mine_id,
      zone_code: m.zone_code,
      metric_type: m.metric_type,
      metric_value: num(m.metric_value),
      unit: m.unit || null,
      source: m.source || 'auto',
      collect_time: m.collect_time,
    })), q))
  }),

  route('POST', '/safety/metrics', (ctx) => {
    const b = ctx.body || {}
    const row = {
      id: 0,
      mine_id: num(b.mine_id, 1),
      zone_code: b.zone_code || ZONE_DEFAULT,
      metric_type: b.metric_type || '瓦斯',
      metric_value: num(b.metric_value),
      unit: b.unit ?? null,
      source: 'manual',
      collect_time: b.collect_time || nowIso(),
      create_time: nowIso(),
    }
    prepend(state.t_safety_metric, row)
    const alert = autoAlertsForMetric(row)
    if (alert) prepend(state.t_alert, alert)
    persist()
    return ok({ id: row.id })
  }),

  route('POST', '/safety/report', (ctx) => {
    const b = ctx.body || {}
    const row = {
      id: 0,
      mine_id: num(b.mine_id, 1),
      zone_code: b.zone_code || ZONE_DEFAULT,
      metric_type: b.metric_type || '瓦斯',
      metric_value: num(b.metric_value),
      unit: b.unit ?? null,
      source: 'manual',
      collect_time: b.collect_time || nowIso(),
      create_time: nowIso(),
    }
    prepend(state.t_safety_metric, row)
    const alert = autoAlertsForMetric(row)
    if (alert) prepend(state.t_alert, alert)
    persist()
    return ok({ id: row.id }, '上报成功')
  }),

  route('PUT', '/safety/metrics/:id', (ctx) => {
    const m = (state.t_safety_metric || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!m) return fail(404, '指标记录不存在')
    for (const k of ['zone_code', 'metric_type', 'metric_value', 'unit', 'collect_time']) {
      if (ctx.body?.[k] !== undefined) m[k] = ctx.body[k]
    }
    persist()
    return ok({ id: m.id })
  }),

  route('DELETE', '/safety/metrics/:id', (ctx) => {
    const idx = (state.t_safety_metric || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '指标记录不存在')
    state.t_safety_metric.splice(idx, 1)
    persist()
    return ok({ message: '指标记录已删除' })
  }),

  route('GET', '/safety/refresh-status', () => ok(refreshStatus())),

  route('POST', '/safety/refresh', () => {
    const today = fmtDateTime().slice(0, 10)
    const logs = state.t_safety_refresh_log || []
    if (logs.some((r) => r.run_date === today)) {
      return ok({
        skipped: true, reason: '今日已完成刷新', created: 0, deleted: 0,
        alerts_created: 0, alerts_deleted: 0, total_after: state.t_safety_metric.length,
        run_type: 'manual', run_date: today,
      }, '今日已刷新，已跳过')
    }
    const zones = ['采区A', '采区B', '主巷道', '回风巷', '主溜井']
    const types = [
      ['瓦斯', '%', 0.2, 1.4], ['一氧化碳', 'ppm', 4, 32], ['粉尘', 'mg/m³', 0.5, 5.8],
      ['水位', 'm', 1, 8], ['温度', '°C', 18, 27], ['湿度', '%', 35, 70], ['氧气', '%', 19.5, 21],
    ]
    let created = 0
    let alertsCreated = 0
    for (let i = 0; i < 40; i++) {
      const zone = zones[i % zones.length]
      const t = types[i % types.length]
      const value = +(t[2] + Math.random() * (t[3] - t[2])).toFixed(2)
      const row = {
        id: 0, mine_id: 1, zone_code: zone, metric_type: t[0], metric_value: value,
        unit: t[1], source: 'auto', collect_time: nowIso(), create_time: nowIso(),
      }
      prepend(state.t_safety_metric, row)
      created++
      if (alertsCreated < 3) {
        const alert = autoAlertsForMetric(row)
        if (alert) {
          prepend(state.t_alert, alert)
          alertsCreated++
        }
      }
    }
    let deleted = 0
    while (state.t_safety_metric.length > 3000) {
      state.t_safety_metric.pop()
      deleted++
    }
    const log = {
      id: Math.max(0, ...logs.map((r) => num(r.id))) + 1,
      run_date: today, run_type: 'manual', created_count: created, deleted_count: deleted,
      total_after: state.t_safety_metric.length, note: null, executed_at: nowIso(),
    }
    state.t_safety_refresh_log = [...logs, log]
    persist()
    return ok({
      skipped: false, reason: null, created, deleted,
      alerts_created: alertsCreated, alerts_deleted: 0,
      total_after: state.t_safety_metric.length, run_type: 'manual', run_date: today,
    }, `已生成 ${created} 条监测指标`)
  }),

  route('GET', '/personnel/positions', (ctx) => {
    const q = ctx.query
    let tracks = [...(state.t_personnel_track || [])]
    if (q.mine_id) {
      const ids = new Set((state.t_user || []).filter((u) => num(u.mine_id) === num(q.mine_id)).map((u) => num(u.id)))
      tracks = tracks.filter((t) => ids.has(num(t.worker_id)))
    }
    if (q.zone) tracks = tracks.filter((t) => t.zone_code === q.zone)
    const latest = {}
    for (const t of tracks.sort((a, b) => String(b.track_time || '').localeCompare(String(a.track_time || '')))) {
      if (latest[t.worker_id] === undefined) latest[t.worker_id] = t
    }
    const positions = Object.values(latest)
      .sort((a, b) => num(a.worker_id) - num(b.worker_id))
      .map((t) => ({
        worker: workerName(t.worker_id),
        worker_id: num(t.worker_id),
        zone_code: t.zone_code,
        x: t.pos_x === null || t.pos_x === undefined ? null : num(t.pos_x),
        y: t.pos_y === null || t.pos_y === undefined ? null : num(t.pos_y),
        z: t.pos_z === null || t.pos_z === undefined ? null : num(t.pos_z),
        time: t.track_time,
      }))
    return ok({ zone: q.zone || '全部区域', count: positions.length, positions })
  }),

  route('GET', '/personnel/tracks', (ctx) => {
    const q = ctx.query
    let list = [...(state.t_personnel_track || [])]
    if (q.worker_id) list = list.filter((t) => num(t.worker_id) === num(q.worker_id))
    if (q.zone) list = list.filter((t) => t.zone_code === q.zone)
    list.sort((a, b) => num(a.id) - num(b.id))
    return ok(paginate(list.map((t) => ({
      id: t.id,
      worker_id: num(t.worker_id),
      worker: workerName(t.worker_id),
      zone_code: t.zone_code,
      pos_x: t.pos_x === null || t.pos_x === undefined ? null : num(t.pos_x),
      pos_y: t.pos_y === null || t.pos_y === undefined ? null : num(t.pos_y),
      pos_z: t.pos_z === null || t.pos_z === undefined ? null : num(t.pos_z),
      track_time: t.track_time,
    })), q))
  }),

  route('GET', '/personnel/checkin/today', (ctx) => {
    const today = fmtDateTime().slice(0, 10)
    let rows = (state.t_personnel_track || []).filter((t) => dateOnly(t.track_time) === today)
    if (ctx.query.mine_id) {
      const ids = new Set((state.t_user || []).filter((u) => num(u.mine_id) === num(ctx.query.mine_id)).map((u) => num(u.id)))
      rows = rows.filter((t) => ids.has(num(t.worker_id)))
    }
    return ok({ count: new Set(rows.map((t) => t.worker_id)).size, records: rows.length })
  }),

  route('GET', '/personnel/workers', () => ok({
    list: (state.t_user || []).filter((u) => u.mine_id !== null && u.mine_id !== undefined).map((u) => ({
      id: u.id,
      name: u.real_name || u.username,
    })),
  })),

  route('GET', '/personnel/zones', () => ok({ list: allZones() })),

  route('POST', '/personnel/checkin', (ctx) => {
    const b = ctx.body || {}
    if (!b.worker_id) return fail(400, '工号不能为空')
    const row = {
      id: 0,
      worker_id: num(b.worker_id),
      zone_code: b.zone_code || ZONE_DEFAULT,
      pos_x: b.pos_x === undefined || b.pos_x === null ? 0 : num(b.pos_x),
      pos_y: b.pos_y === undefined || b.pos_y === null ? 0 : num(b.pos_y),
      pos_z: b.pos_z === undefined || b.pos_z === null ? 0 : num(b.pos_z),
      track_time: nowIso(),
      create_time: nowIso(),
    }
    prepend(state.t_personnel_track, row)
    persist()
    return ok({ id: row.id, track_time: row.track_time, pos_x: row.pos_x, pos_y: row.pos_y, pos_z: row.pos_z })
  }),

  route('PUT', '/personnel/tracks/:id', (ctx) => {
    const t = (state.t_personnel_track || []).find((x) => num(x.id) === num(ctx.params.id))
    if (!t) return fail(404, '定位记录不存在')
    for (const k of ['zone_code', 'pos_x', 'pos_y', 'pos_z', 'track_time']) {
      if (ctx.body?.[k] !== undefined) t[k] = ctx.body[k]
    }
    persist()
    return ok({ id: t.id })
  }),

  route('DELETE', '/personnel/tracks/:id', (ctx) => {
    const idx = (state.t_personnel_track || []).findIndex((x) => num(x.id) === num(ctx.params.id))
    if (idx < 0) return fail(404, '定位记录不存在')
    state.t_personnel_track.splice(idx, 1)
    persist()
    return ok({ message: '定位记录已删除' })
  }),
]

const ZONE_DEFAULT = '采区A'
