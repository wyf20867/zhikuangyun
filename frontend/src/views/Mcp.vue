<template>
  <div class="page-container mcp-page">
    <div class="page-head">
      <div>
        <div class="page-head-label">模型上下文协议</div>
        <div class="page-head-title">MCP 协议服务</div>
        <div class="page-head-sub">
          同一批 6 个只读工具，通过标准协议被任意 MCP 客户端发现、调用与复用；下方每一条都可现场验证。
        </div>
      </div>
      <div class="page-head-actions">
        <el-button :icon="Refresh" :loading="refreshing" @click="loadAll(true)">刷新</el-button>
        <el-button type="primary" :icon="Connection" :loading="invoking" @click="runInvoke">
          完整握手演示
        </el-button>
      </div>
    </div>

    <!-- 能力概览 -->
    <el-card shadow="never" class="status-card">
      <template #header>
        <div class="card-head">
          <span class="card-title">服务端能力</span>
          <span class="muted">{{ status.server?.name }} v{{ status.server?.version }} · 协议 {{ status.protocol_version }}</span>
        </div>
      </template>
      <div class="stat-row">
        <div class="stat-box"><b>{{ status.tools ?? 0 }}</b><span>工具</span></div>
        <div class="stat-box"><b>{{ status.resources ?? 0 }}</b><span>资源</span></div>
        <div class="stat-box"><b>{{ status.resource_templates ?? 0 }}</b><span>资源模板</span></div>
        <div class="stat-box"><b>{{ status.prompts ?? 0 }}</b><span>提示词</span></div>
        <div class="stat-box"><b>{{ sessions.length }}</b><span>活跃会话</span></div>
      </div>
      <div class="cap-row">
        <el-tag v-for="c in capabilityNames" :key="c" size="small" effect="plain" :title="c">
          {{ capZh(c) }}
        </el-tag>
        <el-tag v-for="t in status.transports || []" :key="t" size="small" type="success" effect="plain" :title="t">
          传输 {{ transportZh(t) }}
        </el-tag>
        <span class="muted endpoint">端点 <code>POST {{ status.endpoint }}</code> · stdio 入口 <code>{{ status.stdio_entry }}</code></span>
      </div>
    </el-card>

    <el-card shadow="never" class="main-card">
      <el-tabs v-model="activeTab">
        <!-- ============ 工具 ============ -->
        <el-tab-pane label="工具" name="tools">
          <div class="pane-intro">
            <code>tools/list</code> 运行时发现的 6 个工具，schema 由 <code>TOOL_SCHEMAS</code> 转换；
            点左侧工具会按 <code>inputSchema</code> 自动填入最小合法参数（只含必填项），也可点「填入示例」恢复，
            再执行 <code>tools/call</code>，右侧显示完整 JSON-RPC 握手帧。
          </div>
          <div class="tool-layout">
            <div class="tool-list">
              <div v-for="t in meta.tools" :key="t.name" class="tool-item" :class="{ active: invokeTool === t.name }"
                   @click="selectTool(t)">
                <div class="tool-name">{{ t.name }}</div>
                <div class="tool-desc">{{ t.description }}</div>
                <el-tag size="small" effect="plain" type="info">只读</el-tag>
              </div>
            </div>
            <div class="tool-play">
              <div class="conf-label args-label">
                <span>调用参数（JSON）</span>
                <el-button link type="primary" size="small" @click="fillToolArgs">填入示例</el-button>
              </div>
              <el-input v-model="invokeArgs" type="textarea" :rows="4" spellcheck="false" />
              <div class="conf-label">传输方式</div>
              <el-select v-model="invokeTransport" size="small" class="transport-select">
                <el-option label="进程内（inprocess）" value="inprocess" />
                <el-option label="流式 HTTP（http）" value="http" />
                <el-option label="独立进程（stdio）" value="stdio" />
              </el-select>
              <div class="conf-tip">http 走真实 POST /api/v1/mcp；stdio 真的拉起独立 Server 进程</div>
              <el-button type="primary" :icon="Promotion" :loading="invoking" @click="runInvoke">
                调用 {{ invokeTool }}
              </el-button>

              <div v-if="invokeResult" class="result-box" :class="{ 'is-error': invokeResult.result?.isError }">
                <div class="result-head">
                  <el-tag size="small" :type="invokeResult.result?.isError ? 'danger' : 'success'" effect="dark">
                    {{ invokeResult.result?.isError ? '调用失败' : '调用成功' }}
                  </el-tag>
                  <span class="muted">{{ transportZh(invokeResult.transport) }} · {{ invokeResult.elapsed_ms }} 毫秒 · 发现 {{ invokeResult.discovered_tools?.length }} 个工具</span>
                </div>
                <pre class="pre-box">{{ invokeResult.result?.content?.[0]?.text }}</pre>
                <el-collapse>
                  <el-collapse-item title="查看完整 JSON-RPC 握手帧">
                    <div v-for="(f, i) in invokeResult.handshake?.frames || []" :key="i" class="frame-row">
                      <span class="frame-dir" :class="'dir-' + f.direction" :title="f.direction">{{ dirZh(f.direction) }}</span>
                      <code :title="f.method">{{ methodZh(f.method) }}</code>
                      <span class="muted">{{ brief(f.message) }}</span>
                    </div>
                  </el-collapse-item>
                </el-collapse>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <!-- ============ 资源 ============ -->
        <el-tab-pane label="资源" name="resources">
          <div class="pane-intro">
            <code>resources/list</code> 暴露只读的结构与统计（不含口令等敏感字段）；
            <code>resources/templates/list</code> 支持按 URI 模板取具体内容。
          </div>
          <div class="two-col">
            <div>
              <div class="conf-label">静态资源</div>
              <div v-for="r in meta.resources" :key="r.uri" class="res-item" @click="readRes(r.uri)">
                <div><strong>{{ r.name }}</strong> <code>{{ r.uri }}</code></div>
                <div class="muted">{{ r.description }}</div>
              </div>
              <div class="conf-label">资源模板</div>
              <div v-for="t in meta.templates" :key="t.uriTemplate" class="res-item">
                <div><strong>{{ t.name }}</strong> <code>{{ t.uriTemplate }}</code></div>
                <div class="muted">{{ t.description }}</div>
                <el-input :model-value="templateValue(t.uriTemplate)"
                          @update:model-value="(v) => setTemplateValue(t.uriTemplate, v)"
                          size="small" :placeholder="`填入具体 URI，如 ${templateExample(t.uriTemplate)}`"
                          @keyup.enter="readRes(templateValue(t.uriTemplate))" />
              </div>
            </div>
            <div>
              <div class="conf-label">resources/read 返回</div>
              <pre class="pre-box tall">{{ resourceText || '点击左侧资源读取…' }}</pre>
            </div>
          </div>
        </el-tab-pane>

        <!-- ============ 提示词 ============ -->
        <el-tab-pane label="提示词" name="prompts">
          <div class="pane-intro">
            <code>prompts/get</code> 把矿山场景的研判套路做成可复用提示词模板，任意 MCP 客户端都能直接取用；
            点上方模板会自动铺好示例参数，改完再点「获取」即可。
          </div>
          <div class="two-col">
            <div>
              <div v-for="p in meta.prompts" :key="p.name" class="res-item" :class="{ active: promptName === p.name }"
                   @click="selectPrompt(p)">
                <div><strong>{{ p.name }}</strong> · {{ p.description }}</div>
                <div class="muted">参数：{{ (p.arguments || []).map(a => a.name + (a.required ? '*' : '')).join(', ') }}</div>
              </div>
              <div class="conf-label args-label">
                <span>参数（JSON，带 * 为必填）</span>
                <el-button link type="primary" size="small" @click="resetPromptArgs">恢复示例</el-button>
              </div>
              <el-input v-model="promptArgs" type="textarea" :rows="6" spellcheck="false" />
              <el-button type="primary" :icon="Promotion" :loading="promptLoading" @click="runPrompt">
                获取 {{ promptName }}
              </el-button>
            </div>
            <div>
              <div class="conf-label">prompts/get 返回的消息</div>
              <pre class="pre-box tall">{{ promptText || '点击「获取」查看生成的提示词…' }}</pre>
            </div>
          </div>
        </el-tab-pane>

        <!-- ============ Agent 经 MCP 问答 ============ -->
        <el-tab-pane label="智能体经 MCP 问答" name="agent">
          <div class="pane-intro">
            这是 MCP 真正被用起来的地方：智能体主循环把工具源切到 MCP，
            工具 schema 来自 <code>tools/list</code>，每次执行走 <code>tools/call</code>；
            主循环、停止条件、SSE 与 <code>t_agent_run</code> 落库全部复用原链路。
          </div>
          <el-input v-model="question" maxlength="200" placeholder="输入一个需要查业务数据的问题">
            <template #append>
              <el-button type="primary" class="agent-start-btn" :icon="Promotion" :loading="agentRunning" @click="runAgent">开始</el-button>
            </template>
          </el-input>
          <div class="agent-log">
            <div v-for="(l, i) in agentLog" :key="i" class="agent-line" :class="'kind-' + l.kind">
              <span class="agent-kind">{{ kindZh(l.kind) }}</span> {{ l.text }}
            </div>
            <div v-if="!agentLog.length" class="muted">尚未运行。也可直接在「智能问答」页把工具来源切为「MCP 工具源」。</div>
          </div>
          <div v-if="agentAnswer" class="conf-label">最终回答</div>
          <pre v-if="agentAnswer" class="pre-box tall">{{ agentAnswer }}</pre>
        </el-tab-pane>

        <!-- ============ 协议追踪 ============ -->
        <el-tab-pane label="协议追踪" name="trace">
          <div class="pane-intro">
            服务端真实记录每一帧 JSON-RPC 报文（init / 通知 / tools/call…），
            <code>GET /mcp/trace</code> 可查；用于现场证明「不是贴了个 MCP 名字」。
          </div>
          <div class="trace-head">
            <el-button size="small" :icon="Refresh" @click="loadTrace">刷新帧</el-button>
            <span class="muted">共 {{ trace.length }} 帧 · {{ sessions.length }} 个会话</span>
          </div>
          <div class="trace-list">
            <div v-for="(f, i) in trace.slice().reverse()" :key="i" class="trace-item">
              <span class="frame-dir" :class="'dir-' + f.direction" :title="f.direction">{{ dirZh(f.direction) }}</span>
              <code class="trace-method" :title="f.method">{{ methodZh(f.method) }}</code>
              <el-tag size="small" effect="plain" :title="f.transport">{{ transportZh(f.transport) }}</el-tag>
              <span class="muted">{{ formatTs(f.ts) }}</span>
              <div class="trace-payload">{{ f.payload }}</div>
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-card shadow="never" class="foot-card">
      <template #header><span class="card-title">外部客户端怎么接</span></template>
      <div class="foot-grid">
        <div>
          <div class="conf-label">stdio（Claude Desktop / 其他 MCP 客户端）</div>
          <pre class="pre-box">D:/zhikuangyun/.venv/Scripts/python.exe D:/zhikuangyun/backend/scripts/mcp_stdio_server.py</pre>
          <div class="muted">完整配置见仓库根目录 <code>mcp.json.example</code>；stdout 只输出 JSON-RPC，日志走 stderr。</div>
        </div>
        <div>
          <div class="conf-label">流式 HTTP</div>
          <pre class="pre-box">POST {{ status.endpoint }}
Authorization: Bearer &lt;access_token&gt;
Mcp-Session-Id: &lt;initialize 返回&gt;
Accept: application/json, text/event-stream</pre>
          <div class="muted">支持单条 / 批量请求、通知 202、SSE 响应、GET 通知通道与 DELETE 结束会话。</div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Connection, Promotion } from '@element-plus/icons-vue'
import { mcpStatus, mcpMeta, mcpInvoke, mcpReadResource, mcpGetPrompt, mcpTrace } from '@/api'

const activeTab = ref('tools')
const status = ref({})
const meta = ref({ tools: [], resources: [], templates: [], prompts: [] })
const trace = ref([])
const sessions = ref([])

const invoking = ref(false)
const invokeTool = ref('safety_summary')
const invokeArgs = ref('{}')
const invokeTransport = ref('inprocess')
const invokeResult = ref(null)

const resourceText = ref('')
// 每个资源模板各自独立一个输入值：过去共用一个 ref，导致改一个框两个都跟着变
const templateValues = reactive({})
function templateExample(uriTemplate) {
  return String(uriTemplate || '').replace('{doc_id}', '1').replace('{tool_name}', 'knowledge_search')
}
function templateValue(uriTemplate) {
  if (templateValues[uriTemplate] === undefined) {
    templateValues[uriTemplate] = templateExample(uriTemplate)
  }
  return templateValues[uriTemplate]
}
function setTemplateValue(uriTemplate, val) {
  templateValues[uriTemplate] = val
}

const promptName = ref('safety-disposal')
const promptArgs = ref('{}')
const promptText = ref('')
const promptLoading = ref(false)
let promptArgsReady = false
let invokeArgsReady = false

// 切换模板时按 prompts/list 声明的参数名铺好示例值，用户只改内容、不用记字段名
const PROMPT_ARG_EXAMPLES = {
  alarm_type: '瓦斯超限',
  mine: '一号矿井',
  date: () => todayStr(),
  question: '当前安全态势如何？有哪些未处理报警？',
  answer: '依据《煤矿安全规程》第 136 条，瓦斯超限时应立即停止作业、切断电源并撤出人员。',
}
function todayStr() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
function buildPromptArgs(p) {
  const args = {}
  for (const a of p?.arguments || []) {
    const sample = PROMPT_ARG_EXAMPLES[a.name]
    args[a.name] = typeof sample === 'function' ? sample() : (sample ?? '')
  }
  return JSON.stringify(args, null, 2)
}
function currentPrompt() {
  return (meta.value.prompts || []).find(p => p.name === promptName.value)
}
function selectPrompt(p) {
  promptName.value = p.name
  promptArgs.value = buildPromptArgs(p)
  promptText.value = ''
}
function resetPromptArgs() {
  const p = currentPrompt()
  if (!p) return
  promptArgs.value = buildPromptArgs(p)
  ElMessage.success(`已恢复 ${p.name} 的示例参数`)
}

// 工具 Tab：按 tools/list 的 inputSchema 只填 required 字段，生成最小合法参数
const TOOL_ARG_EXAMPLES = {
  question: '当前安全态势如何？有哪些未处理报警？',
  entity: 'alerts',
  city: '太原',
  lonlat: '112.5,37.8',
  mine_id: 1,
  mine: '一号矿井',
  zone: '采煤工作面',
  top_k: 3,
  limit: 5,
}
function sampleToolArg(name, spec) {
  if (spec?.enum?.length) return spec.enum[0]
  if (TOOL_ARG_EXAMPLES[name] !== undefined) return TOOL_ARG_EXAMPLES[name]
  switch (spec?.type) {
    case 'integer':
    case 'number': return 1
    case 'boolean': return true
    case 'array': return []
    case 'object': return {}
    default: return ''
  }
}
function buildToolArgs(name) {
  const t = (meta.value.tools || []).find(x => x.name === name)
  const schema = t?.inputSchema || {}
  const props = schema.properties || {}
  const args = {}
  for (const key of schema.required || []) args[key] = sampleToolArg(key, props[key])
  return JSON.stringify(args, null, 2)
}
function selectTool(t) {
  invokeTool.value = t.name
  invokeArgs.value = buildToolArgs(t.name)
  invokeResult.value = null
}
function fillToolArgs() {
  invokeArgs.value = buildToolArgs(invokeTool.value)
  ElMessage.success(`已填入 ${invokeTool.value} 的最小合法参数`)
}

const question = ref('当前安全态势如何？请查询业务库。')
const agentLog = ref([])
const agentAnswer = ref('')
const agentRunning = ref(false)

const capabilityNames = computed(() => Object.keys(status.value.capabilities || {}))
// 展示中文化：英文原值保留在 title / 括号里，便于对照协议术语
const CAP_ZH = { tools: '工具', resources: '资源', prompts: '提示词', logging: '日志', completion: '补全' }
const TRANSPORT_ZH = { inprocess: '进程内', http: '流式HTTP', 'streamable-http': '流式HTTP', stdio: '标准IO' }
const DIR_ZH = { request: '请求', response: '响应', notice: '通知', notification: '通知' }
const METHOD_ZH = {
  initialize: '初始化握手', 'notifications/initialized': '初始化完成通知',
  'tools/list': '工具列表', 'tools/call': '调用工具',
  'resources/list': '资源列表', 'resources/templates/list': '资源模板列表', 'resources/read': '读取资源',
  'prompts/list': '提示词列表', 'prompts/get': '获取提示词',
  ping: '连通探测', 'notifications/cancelled': '取消通知',
}
const capZh = (c) => CAP_ZH[c] || c
const transportZh = (t) => TRANSPORT_ZH[t] || t
const dirZh = (d) => DIR_ZH[d] || d
const methodZh = (m) => METHOD_ZH[m] || m
const KIND_ZH = { mcp: 'MCP', 'tools/call': '工具调用', done: '完成', error: '错误' }
const kindZh = (k) => KIND_ZH[k] || k
const refreshing = ref(false)

function brief(message) {
  try {
    return JSON.stringify(message).slice(0, 110) + '…'
  } catch {
    return String(message).slice(0, 110)
  }
}

function parseJson(text, fallback = {}) {
  try {
    const v = JSON.parse(text || '{}')
    if (v && typeof v === 'object' && !Array.isArray(v)) return v
    throw new Error('必须是 JSON 对象')
  } catch (e) {
    ElMessage.error(`参数不是合法 JSON 对象：${e.message}`)
    return fallback
  }
}

async function loadTrace() {
  try {
    const res = await mcpTrace({ limit: 60 })
    trace.value = res.data?.frames || []
    sessions.value = res.data?.sessions || []
  } catch { /* 静默降级 */ }
}

async function loadAll(showTip = false) {
  refreshing.value = true
  try {
    const [s, m] = await Promise.all([mcpStatus(), mcpMeta()])
    status.value = s.data || {}
    meta.value = m.data || meta.value
    // 首屏按 prompts/list 与 tools/list 各铺一次示例参数；之后点「刷新」不覆盖用户手改的内容
    if (!promptArgsReady && (meta.value.prompts || []).length) {
      const p = currentPrompt() || meta.value.prompts[0]
      promptName.value = p.name
      promptArgs.value = buildPromptArgs(p)
      promptArgsReady = true
    }
    if (!invokeArgsReady && (meta.value.tools || []).length) {
      invokeArgs.value = buildToolArgs(invokeTool.value)
      invokeArgsReady = true
    }
    sessions.value = status.value.sessions || []
  } catch { /* 错误提示由拦截器统一处理 */ }
  await loadTrace()
  refreshing.value = false
  if (showTip) {
    ElMessage.success(`已刷新：${status.value.tools ?? 0} 个工具 · ${trace.value.length} 帧追踪 · ${sessions.value.length} 个会话`)
  }
}

async function runInvoke() {
  const args = parseJson(invokeArgs.value, null)
  if (!args) return
  invoking.value = true
  try {
    const res = await mcpInvoke({ tool: invokeTool.value, arguments: args, transport: invokeTransport.value })
    invokeResult.value = res.data
    ElMessage.success(`MCP 握手 + tools/call 完成（${res.data?.elapsed_ms} ms）`)
    loadTrace()
  } finally {
    invoking.value = false
  }
}

async function readRes(uri) {
  if (!uri) return
  try {
    const res = await mcpReadResource(uri)
    resourceText.value = res.data?.result?.contents?.[0]?.text || '（无内容）'
    loadTrace()
  } catch { /* 错误提示由拦截器统一处理 */ }
}

async function runPrompt() {
  const args = parseJson(promptArgs.value, null)
  if (!args) return
  promptLoading.value = true
  try {
    const res = await mcpGetPrompt({ name: promptName.value, arguments: args })
    promptText.value = res.data?.result?.messages?.[0]?.content?.text || '（无内容）'
    loadTrace()
  } finally {
    promptLoading.value = false
  }
}

async function runAgent() {
  if (!question.value.trim() || agentRunning.value) return
  agentRunning.value = true
  agentLog.value = []
  agentAnswer.value = ''
  const token = localStorage.getItem('zk_access_token')
  try {
    const res = await fetch('/api/v1/agent/ask-agent', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        question: question.value.trim(),
        mode: 'quick',
        tool_source: 'mcp',
        mcp_transport: 'inprocess',
      }),
    })
    if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)
    const reader = res.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() || ''
      for (const part of parts) {
        const line = part.trim()
        if (!line.startsWith('data:')) continue
        const payload = line.slice(5).trim()
        if (payload === '[DONE]') continue
        let evt
        try { evt = JSON.parse(payload) } catch { continue }
        if (evt.type === 'mcp') {
          agentLog.value.push({ kind: 'mcp', text: `握手完成：协议 ${evt.protocol_version} / ${transportZh(evt.transport)} / 工具列表发现 ${evt.tools?.length} 个工具（会话 ${evt.session_id}）` })
        } else if (evt.type === 'tool') {
          agentLog.value.push({ kind: 'tools/call', text: `第 ${evt.round} 轮调用 ${evt.name}（来源 ${evt.source}）` })
        } else if (evt.type === 'answer') {
          agentAnswer.value += evt.content || ''
        } else if (evt.type === 'done') {
          agentLog.value.push({ kind: 'done', text: `状态 ${evt.status} / 结束原因 ${evt.termination_reason} · ${evt.tool_calls} 次工具调用 · 工具来源 ${evt.tool_source}` })
        } else if (evt.type === 'error') {
          agentLog.value.push({ kind: 'error', text: evt.message })
        }
      }
    }
  } catch (e) {
    agentLog.value.push({ kind: 'error', text: String(e) })
  } finally {
    agentRunning.value = false
  }
}

function formatTs(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString('zh-CN')
}

onMounted(loadAll)
</script>

<style scoped>
.mcp-page { max-width: 1280px; margin: 0 auto; }
.page-head-actions { display: flex; gap: 8px; align-items: center; }
.card-head { display: flex; align-items: center; justify-content: space-between; }
.card-title { font-size: 15px; font-weight: 600; }
.status-card, .main-card, .foot-card { margin-bottom: 14px; }
.stat-row { display: flex; gap: 12px; flex-wrap: wrap; }
.stat-box {
  min-width: 116px; padding: 10px 14px; border-radius: 10px;
  background: #f6f8fc; border: 1px solid var(--zk-border);
  display: flex; flex-direction: column; gap: 2px;
}
.stat-box b { font-size: 22px; color: #285c88; }
.stat-box span { font-size: 11.5px; color: var(--zk-text-3); }
.cap-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
.endpoint { margin-left: auto; font-size: 11.5px; }
code { font-family: ui-monospace, Consolas, monospace; font-size: 11.5px; background: #f2f5f9; padding: 1px 5px; border-radius: 4px; color: #285c88; }
.pane-intro { font-size: 12.5px; line-height: 1.8; color: var(--zk-text-2); margin-bottom: 14px; }
.tool-layout { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
@media (max-width: 1000px) { .tool-layout, .two-col { grid-template-columns: 1fr; } }
.tool-list { max-height: 520px; overflow: auto; padding-right: 4px; }
.tool-item, .res-item {
  border: 1px solid var(--zk-border); border-radius: 8px; padding: 10px 12px;
  margin-bottom: 10px; cursor: pointer; background: #fff; transition: border-color .15s;
}
.tool-item:hover, .res-item:hover { border-color: #85b7eb; }
.tool-item.active, .res-item.active { border-color: #4f7cff; background: #f8faff; }
.tool-name { font-size: 13px; font-weight: 600; color: #285c88; }
.tool-desc { font-size: 11.5px; color: var(--zk-text-2); line-height: 1.6; margin: 4px 0 6px; }
.conf-label { font-size: 13px; font-weight: 600; margin: 12px 0 6px; }
.args-label { display: flex; align-items: center; justify-content: space-between; }
.conf-tip { font-size: 11.5px; color: var(--zk-text-3); margin: 6px 0 10px; }
.transport-select { width: 100%; margin-bottom: 4px; }
.result-box { margin-top: 14px; border: 1px solid #d9e6ff; background: #f8faff; border-radius: 8px; padding: 12px; }
.result-box.is-error { border-color: #f0c2c2; background: #fff8f8; }
.result-head { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; }
.pre-box {
  font-family: ui-monospace, Consolas, monospace; font-size: 11.5px; line-height: 1.65;
  background: #f7f8fa; border: 1px solid var(--zk-border); border-radius: 6px;
  padding: 10px; white-space: pre-wrap; word-break: break-all; margin: 0;
  max-height: 260px; overflow: auto; color: #303133;
}
.pre-box.tall { max-height: 420px; }
.frame-row { display: flex; gap: 8px; align-items: center; font-size: 11.5px; padding: 3px 0; }
.frame-dir { font-size: 10px; padding: 1px 6px; border-radius: 8px; flex: none; }
.dir-request { background: #eef4ff; color: #4f7cff; }
.dir-response { background: #e8f8ef; color: #16a34a; }
.dir-notification, .dir-notice { background: #faeeda; color: #854f0b; }
/* append 插槽默认给按钮套灰底，这里显式覆盖为高对比主色，让「开始」足够醒目 */
:deep(.el-input-group__append) { padding: 0; }
:deep(.el-input-group__append .el-button.agent-start-btn) {
  align-self: stretch;
  min-width: 96px;
  margin: 0;
  border: 0;
  border-radius: 0 4px 4px 0;
  background: linear-gradient(135deg, #2f6fd0, #4f7cff) !important;
  color: #fff !important;
  font-weight: 600;
  letter-spacing: .5px;
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .18), 0 2px 8px rgba(47, 111, 208, .28);
}
:deep(.el-input-group__append .el-button.agent-start-btn:hover),
:deep(.el-input-group__append .el-button.agent-start-btn:focus) {
  background: linear-gradient(135deg, #245a8f, #3f6ce8) !important;
  color: #fff !important;
}
:deep(.el-input-group__append .el-button.agent-start-btn.is-loading) { opacity: .85; }
.agent-log {
  margin-top: 14px; border: 1px solid var(--zk-border); border-radius: 8px;
  padding: 10px 12px; max-height: 260px; overflow: auto; background: #fafbfd;
}
.agent-line { font-size: 12px; line-height: 1.9; }
.agent-kind { display: inline-block; min-width: 84px; font-size: 10.5px; color: #4f7cff; }
.kind-error .agent-kind { color: #c0392b; }
.kind-done .agent-kind { color: #16a34a; }
.trace-head { display: flex; align-items: center; gap: 12px; margin-bottom: 10px; }
.trace-list { max-height: 460px; overflow: auto; }
.trace-item { border-bottom: 1px dashed var(--zk-border); padding: 8px 4px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.trace-method { min-width: 170px; }
.trace-payload {
  flex-basis: 100%; font-family: ui-monospace, Consolas, monospace; font-size: 11px;
  color: var(--zk-text-2); background: #f7f8fa; border-radius: 4px; padding: 6px 8px;
  word-break: break-all; white-space: pre-wrap; max-height: 90px; overflow: auto;
}
.foot-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
@media (max-width: 1000px) { .foot-grid { grid-template-columns: 1fr; } }
.muted { color: var(--zk-text-3); font-size: 12px; }
</style>
