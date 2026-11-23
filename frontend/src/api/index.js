import request from './request'

// ========== 认证 ==========
export const login = (data) => request.post('/auth/login', data)
export const refreshToken = (data) => request.post('/auth/refresh', data)
export const getMe = () => request.get('/auth/me')

// ========== 安全监测 ==========
export const safetyReport = (data) => request.post('/safety/report', data)
export const safetyOverview = (params) => request.get('/safety/overview', { params })
export const safetyAlerts = (params) => request.get('/safety/alerts', { params })
export const handleAlert = (id, data) => request.put(`/safety/alerts/${id}/handle`, data)
export const createAlert = (data) => request.post('/safety/alerts', data)
export const updateAlert = (id, data) => request.put(`/safety/alerts/${id}`, data)
export const deleteAlert = (id) => request.delete(`/safety/alerts/${id}`)
export const listMetrics = (params) => request.get('/safety/metrics', { params })
export const createMetric = (data) => request.post('/safety/metrics', data)
export const updateMetric = (id, data) => request.put(`/safety/metrics/${id}`, data)
export const deleteMetric = (id) => request.delete(`/safety/metrics/${id}`)
// 每日自动刷新状态 / 刷新数据。
// 不带 force = 幂等刷新（当天已有批次就跳过，不新增记录）；force=true 显式生成一批，仅 admin。
export const safetyRefreshStatus = () => request.get('/safety/refresh-status', { silent: true })
export const safetyRefreshNow = (force = false) =>
  request.post('/safety/refresh', null, { params: force ? { force: true } : {} })

// ========== 人员定位 ==========
export const personnelCheckin = (data) => request.post('/personnel/checkin', data)
export const personnelPositions = (params) => request.get('/personnel/positions', { params })
export const personnelCheckinToday = (params) => request.get('/personnel/checkin/today', { params })
export const personnelZones = () => request.get('/personnel/zones')
export const personnelWorkers = () => request.get('/personnel/workers')
export const personnelTracks = (params) => request.get('/personnel/tracks', { params })
export const updateTrack = (id, data) => request.put(`/personnel/tracks/${id}`, data)
export const deleteTrack = (id) => request.delete(`/personnel/tracks/${id}`)

// ========== 无人化作业 ==========
export const createTask = (data) => request.post('/operations/tasks', data)
export const listTasks = (params) => request.get('/operations/tasks', { params })
export const updateTaskStatus = (id, data) => request.put(`/operations/tasks/${id}/status`, data)
export const updateTask = (id, data) => request.put(`/operations/tasks/${id}`, data)
export const deleteTask = (id) => request.delete(`/operations/tasks/${id}`)

// ========== 生产调度 ==========
export const createPlan = (data) => request.post('/production/plans', data)
export const listOutputs = (params) => request.get('/production/outputs', { params })
export const productionTrend = (params) => request.get('/production/trend', { params })
export const updatePlan = (id, data) => request.put(`/production/plans/${id}`, data)
export const deletePlan = (id) => request.delete(`/production/plans/${id}`)

// ========== 设备运维 ==========
export const reportDeviceMetrics = (data) => request.post('/devices/metrics', data)
export const deviceHealth = (id) => request.get(`/devices/${id}/health`)
export const listDevices = (params) => request.get('/devices', { params })
export const deviceTypes = () => request.get('/devices/types')
export const createDevice = (data) => request.post('/devices', data)
export const updateDevice = (id, data) => request.put(`/devices/${id}`, data)
export const deleteDevice = (id) => request.delete(`/devices/${id}`)

// ========== 运营看板 ==========
export const dashboardOverview = (params) => request.get('/dashboard/overview', { params })

// ========== 施工规范问答助手 ==========
export const agentAsk = (data) => request.post('/agent/ask', data)
export const agentHotQuestions = () => request.get('/agent/hot-questions')
export const agentCategories = () => request.get('/agent/categories')
export const agentHistory = (params) => request.get('/agent/history', { params })

// 在线模式健康检测
export function agentHealthCheck() {
  return request.get('/agent/health')
}

// 语义向量检索（离线混合模式）
export const agentAskHybrid = (data) => request.post('/agent/ask-hybrid', data)
export const agentVectorStatus = () => request.get('/agent/vector-status')
export const agentReindex = () => request.post('/agent/reindex')

// RAG 资料入库（上传 / 分块 / 索引同步）与独立检索
export const agentDocList = () => request.get('/agent/documents')
// timeout 放宽到 5 分钟：大文件解析 + 分块 + 向量化耗时远超默认 15 秒
// silent=true：多文件上传时由页面统一汇总成功/重复/失败，避免连续弹多条红字
export const agentDocUpload = (formData, params) =>
  request.post('/agent/documents', formData, {
    params,
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
    silent: true,
  })
export const agentDocUpdate = (id, formData, params) =>
  request.put(`/agent/documents/${id}`, formData, {
    params,
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
    silent: true,
  })
export const agentDocChunks = (id) => request.get(`/agent/documents/${id}/chunks`)
export const agentDocDelete = (id) => request.delete(`/agent/documents/${id}`)
export const agentDocReindex = (id) => request.post(`/agent/documents/${id}/reindex`)
export const agentSearch = (data) => request.post('/agent/search', data)

// RAG 固定评估问题集一键跑分（R-09）：step 供前端逐题跑分、实时展示进度
export const agentEvalSet = () => request.get('/agent/eval/set')
export const agentEvalRun = (data) => request.post('/agent/eval/run', data)
export const agentEvalStep = (data) => request.post('/agent/eval/step', data)
// 评估用例管理（增删改/启停/导入示例）
export const agentEvalCases = () => request.get('/agent/eval/cases')
export const agentEvalCaseCreate = (data) => request.post('/agent/eval/cases', data)
export const agentEvalCaseUpdate = (id, data) => request.put(`/agent/eval/cases/${id}`, data)
export const agentEvalCaseDelete = (id) => request.delete(`/agent/eval/cases/${id}`)
export const agentEvalCaseImport = () => request.post('/agent/eval/cases/import')
// 1.7.3/1.7.4/1.7.5 运行历史 / 重跑 / 双轨人工评价 / 运行详情（对比视图）
export const deleteAgentHistory = (id) => request.delete(`/agent/history/${id}`)
// 会话历史（服务端读写，按用户隔离；换浏览器/清缓存不丢失）
export const agentSessions = (limit = 30) => request.get('/agent/sessions', { params: { limit } })
export const agentSessionUpsert = (id, data) => request.put(`/agent/sessions/${id}`, data)
export const agentSessionDelete = (id) => request.delete(`/agent/sessions/${id}`)
export const agentEvalRuns = () => request.get('/agent/eval/runs')
export const agentEvalRunDetail = (id) => request.get(`/agent/eval/runs/${id}`)
export const agentEvalRerun = (id) => request.post(`/agent/eval/runs/${id}/rerun`)
export const agentEvalReview = (id, data) => request.post(`/agent/eval/runs/${id}/review`, data)

// 内置规范条文（只读，32 条基线知识）
export const agentArticleList = (params) => request.get('/agent/articles', { params })

// 多智能体协同研判（扩展能力）：SSE 主接口走 fetch，这里只提供运行记录查询
export const multiAgentRuns = (params) => request.get('/agent/multi/runs', { params })
export const multiAgentRunDetail = (id) => request.get(`/agent/multi/runs/${id}`)

// ========== 模型服务管理 ==========
export const listProviders = () => request.get('/model-service/providers')
export const createProvider = (data) => request.post('/model-service/providers', data)
export const updateProvider = (id, data) => request.put(`/model-service/providers/${id}`, data)
export const deleteProvider = (id) => request.delete(`/model-service/providers/${id}`)
export const setDefaultProvider = (id) => request.post(`/model-service/providers/${id}/default`)
export const testProvider = (id) => request.post(`/model-service/providers/${id}/test`)
export const vendorPresets = () => request.get('/model-service/vendors')
export const getAgentSettings = () => request.get('/model-service/settings')
export const updateAgentSettings = (data) => request.put('/model-service/settings', data)

// ========== 智能体可视化编排（拖拽画布） ==========
export const getAgentFlow = (flowId) => request.get('/agent/flow', { params: flowId ? { flow_id: flowId } : {} })
export const listAgentFlows = () => request.get('/agent/flow/list')
export const saveAgentFlow = (data) => request.put('/agent/flow', data)
export const activateAgentFlow = (id) => request.post('/agent/flow/activate', { id })
export const deleteAgentFlow = (id) => request.delete(`/agent/flow/${id}`)
export const checkAgentFlow = (data) => request.post('/agent/flow/validate', data)
export const runAgentFlow = (data, config) => request.post('/agent/flow/run', data, config)

// ========== MCP 协议服务 ==========
export const mcpStatus = () => request.get('/mcp/status')
export const mcpMeta = () => request.get('/mcp/meta')
export const mcpInvoke = (data) => request.post('/mcp/invoke', data)
export const mcpReadResource = (uri) => request.post('/mcp/resources/read', { uri })
export const mcpGetPrompt = (data) => request.post('/mcp/prompts/get', data)
export const mcpTrace = (params) => request.get('/mcp/trace', { params })

// ========== 系统管理 ==========
export const listMines = (params) => request.get('/system/mines', { params })
export const createMine = (data) => request.post('/system/mines', data)
export const updateMine = (id, data) => request.put(`/system/mines/${id}`, data)
export const deleteMine = (id) => request.delete(`/system/mines/${id}`)
export const listUsers = (params) => request.get('/system/users', { params })
export const createUser = (data) => request.post('/system/users', data)
export const updateUser = (id, data) => request.put(`/system/users/${id}`, data)
export const deleteUser = (id) => request.delete(`/system/users/${id}`)

// ========== 操作日志（自动生成，只增不改） ==========
export const operationLogs = (params) => request.get('/logs', { params })
export const operationLogActions = () => request.get('/logs/actions')
// 候选值是锦上添花：接口不存在/失败时静默降级为纯手输搜索，不要弹一个没头没尾的错误提示
export const operationLogSuggest = () => request.get('/logs/suggest', { silent: true })
