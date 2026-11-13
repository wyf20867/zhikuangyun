<template>
  <div class="page-container ma-page">
    <div class="page-title">
      <el-icon><Connection /></el-icon>
      <span>多智能体协同研判</span>
      <el-tag size="small" type="success" effect="plain">扩展能力 · 多 Agent</el-tag>
    </div>

    <el-alert type="info" :closable="false" show-icon class="ma-hint">
      <template #title>用在哪 · 怎么用</template>
      用于「安全报警处置 / 露天作业能否开工 / 交接班风险提示」这类要同时查业务库、规程库和外部气象的研判。
      协调 Agent 拆任务派发 → 数据员与气象员并行执行 → 规程员读共享事实板里数据员的真实报警再定检索词
      → 审核员校验失败项与引用后汇总出结论。工具全部只读，权限沿用当前账号；模型不可用或计划解析失败会明确标注，不伪造结果。
    </el-alert>

    <div class="reasoning-switch">
      <el-switch v-model="showReasoning" size="small" />
      <span>查看模型内部推理原文</span>
      <span class="muted">运行中自动实时显示，结束后收起；原文是模型草稿，可能含英文或断句，不是结论，也不是报错</span>
    </div>

    <div class="ma-grid">
      <div class="ma-main">
        <el-card shadow="never" class="ask-card">
          <div class="ask-label">研判问题</div>
          <el-input
            v-model="question"
            type="textarea"
            :rows="2"
            maxlength="500"
            show-word-limit
            placeholder="例如：当前瓦斯报警该怎么处置？暴雨预警下要不要撤人？"
            :disabled="running"
          />
          <div class="ask-actions">
            <el-button type="primary" :loading="running" @click="start">
              {{ running ? '协同研判中…' : '开始协同研判' }}
            </el-button>
            <el-button v-if="running" @click="stop">中止</el-button>
            <span v-if="running" class="muted">已运行 {{ elapsedText }}</span>
            <span v-else-if="doneInfo" class="muted">上次耗时 {{ (doneInfo.elapsed_ms / 1000).toFixed(1) }} s</span>
          </div>
          <div class="samples">
            <span class="muted">快捷示例：</span>
            <el-tag
              v-for="s in samples"
              :key="s"
              class="sample-tag"
              effect="plain"
              @click="question = s"
            >{{ s }}</el-tag>
          </div>
        </el-card>

        <el-card shadow="never" class="stage-card">
          <div class="stage-bar">
            <div
              v-for="(s, i) in stages"
              :key="s.key"
              class="stage-item"
              :class="{ active: stageIndex >= i, current: stageIndex === i && running }"
            >
              <span class="stage-dot">{{ i + 1 }}</span>
              <span>{{ s.label }}</span>
              <el-icon v-if="i < stages.length - 1" class="stage-arrow"><ArrowRight /></el-icon>
            </div>
          </div>
          <div class="stage-hint">{{ stageHint }}</div>
          <div v-if="planInfo" class="plan-line">
            <el-tag :type="planInfo.source === 'model' ? 'success' : 'warning'" size="small" effect="plain">
              派发来源：{{ planInfo.source === 'model' ? '协调 Agent 模型决策' : '内置规则降级（非模型决策）' }}
            </el-tag>
            <span class="muted">场景：{{ planInfo.scenario }} · 派出 {{ planInfo.assignments.length }} 个专业智能体</span>
          </div>
        </el-card>

        <div class="agent-grid">
          <div
            v-for="a in agents"
            :key="a.role"
            class="agent-card"
            :class="['state-' + a.state, { 'not-assigned': !a.assigned && stageIndex > 0 }]"
          >
            <div class="agent-head">
              <span class="agent-name">{{ a.name }}</span>
              <el-tag size="small" :type="agentTagType(a.state)" effect="plain">{{ a.stateText || agentStateText(a.state) }}</el-tag>
            </div>
            <div class="agent-duty">{{ a.duty }}</div>
            <div v-if="a.task" class="agent-task"><b>任务：</b>{{ a.task }}</div>
            <div v-if="a.depends_on && a.depends_on.length" class="agent-dep">
              <el-icon><Connection /></el-icon>
              输入依赖：{{ a.depends_on.join('、') }} 的共享事实
            </div>
            <div v-if="a.tools && a.tools.length" class="agent-tools">
              <span v-for="t in a.tools" :key="t" class="tool-chip">{{ toolName(t) }}</span>
            </div>
            <div v-if="a.calls.length" class="agent-calls">
              <div v-for="(c, i) in a.calls" :key="i" class="call-row">
                <span :class="c.ok ? 'ok' : 'fail'">{{ c.ok ? '✓' : '✗' }}</span>
                {{ toolName(c.name) }}
                <span class="muted">{{ c.args ? JSON.stringify(c.args) : '' }}</span>
              </div>
            </div>
            <div v-if="a.live && (a.state === 'running' || showReasoning)" class="agent-live" :class="{ 'is-live': a.state === 'running' }">
              <span class="live-label">{{ a.state === 'running' ? '实时推理（原文）' : '推理原文' }}</span>
              <span class="live-text">{{ liveTail(a.live) }}</span><span v-if="a.state === 'running'" class="live-cursor">|</span>
            </div>
            <div v-if="a.summary" class="agent-summary">{{ a.summary }}</div>
            <div v-if="a.elapsed" class="agent-cost">{{ a.elapsed }} ms</div>
          </div>
        </div>

        <el-card v-if="board.length" shadow="never" class="board-card">
          <template #header>
            <div class="card-head">
              <span>共享事实板 · Agent 间消息</span>
              <span class="muted">后一批 Agent 读前一批的真实产出</span>
            </div>
          </template>
          <div v-for="e in board" :key="e.role" class="board-row">
            <div class="board-head">
              <el-tag size="small" :type="e.ok ? 'success' : 'danger'" effect="plain">{{ e.name }}</el-tag>
              <span v-if="e.derived_from && e.derived_from.length" class="dep-tag">
                输入依赖：{{ e.derived_from.join('、') }} 的真实产出
              </span>
            </div>
            <div class="board-text">{{ e.summary }}</div>
          </div>
          <div class="board-note">
            依赖链：数据员（真实报警）→ 规程员（据此改写检索词）→ 审核员（汇总三方并裁决）。
            这是多 Agent 与「单 Agent 多工具」的区别：不同角色各有独立提示词与上下文，通过事实板传递消息，
            而不是在同一条 messages 链里换工具。
          </div>
        </el-card>

        <el-alert v-for="(n, i) in notices" :key="'n' + i" type="warning" :closable="false" show-icon :title="n" class="notice" />
        <el-alert v-if="errorMsg" type="error" :closable="false" show-icon :title="errorMsg" class="notice" />

        <el-card v-if="answer" shadow="never" class="answer-card">
          <template #header>
            <div class="card-head">
              <span>{{ draftWarning ? '审核汇总 Agent · 未完成草稿' : '审核汇总 Agent · 最终研判' }}</span>
              <span v-if="doneInfo" class="muted">
                运行 #{{ doneInfo.run_id }} · {{ doneInfo.agent_count }} 个角色 · {{ doneInfo.tool_calls }} 次工具调用
              </span>
            </div>
          </template>
          <el-alert
            v-if="draftWarning"
            type="warning"
            :closable="false"
            show-icon
            class="draft-warn"
            title="本次协同超时或中断，审核汇总 Agent 未完成；以下文字只是中断前已生成的草稿，不是经审核的最终结论，请勿据此决策"
          />
          <div class="answer-text">{{ answer }}</div>
          <div v-if="citations.length" class="cites">
            <b>真实引用：</b>
            <span v-for="(c, i) in citations" :key="i">《{{ c.spec }}》{{ c.article_no }}&nbsp;</span>
          </div>
          <div v-if="doneInfo" class="done-tags">
            <el-tag size="small" :type="doneInfo.status === 'success' ? 'success' : 'warning'" effect="plain">
              {{ doneInfo.status }}
            </el-tag>
            <el-tag size="small" type="info" effect="plain">{{ doneInfo.termination_reason }}</el-tag>
          </div>
        </el-card>
      </div>

      <div class="ma-side">
        <el-card shadow="never" class="how-card">
          <template #header>现场演示三步</template>
          <ol class="howto">
            <li>点一个快捷示例，或自己输入一个跨「业务数据 + 规程 + 气象」的问题。</li>
            <li>看阶段条：协调 Agent 给出派发计划，第一批两个角色并行，规程员带依赖在第二批执行。</li>
            <li>点开右下角运行记录，展开父子运行链，核对每个角色的工具、参数、结论与耗时。</li>
          </ol>
          <div class="how-note">
            与「智能问答」页的单 Agent 模式并存：那边是 A-01~A-08 的验收主链路，这边是扩展能力，
            两者共用同一套工具与权限，不互相影响。
          </div>
        </el-card>

        <el-card shadow="never" class="runs-card">
          <template #header>
            <div class="card-head">
              <span>协同运行记录</span>
              <el-button link :icon="Refresh" @click="loadRuns">刷新</el-button>
            </div>
          </template>
          <div v-for="r in runs" :key="r.id" class="run-row" @click="openRun(r.id)">
            <div class="run-q">#{{ r.id }} {{ r.question }}</div>
            <div class="run-meta">
              <el-tag size="small" :type="r.status === 'success' ? 'success' : 'warning'" effect="plain">{{ r.status }}</el-tag>
              <span>{{ r.agent_count }} 角色 · {{ r.tool_calls }} 工具 · {{ (r.elapsed_ms / 1000).toFixed(1) }} s</span>
            </div>
          </div>
          <el-empty v-if="!runs.length" description="暂无协同记录" :image-size="60" />
        </el-card>
      </div>
    </div>

    <el-dialog v-model="detailVisible" title="父子运行链详情" width="820px">
      <div v-if="detail" class="detail-head">
        <p><b>问题：</b>{{ detail.question }}</p>
        <p><b>派发来源：</b>{{ detail.plan_source === 'model' ? '协调 Agent 模型决策' : '内置规则降级' }}
          · <b>状态：</b>{{ detail.status }} · <b>终止原因：</b>{{ detail.termination_reason }}</p>
      </div>
      <el-table :data="detail ? detail.steps : []" size="small" border>
        <el-table-column prop="seq" label="序" width="50" />
        <el-table-column prop="name" label="智能体" width="140" />
        <el-table-column prop="phase" label="阶段" width="80" />
        <el-table-column label="依赖" width="100">
          <template #default="{ row }">{{ row.depends_on && row.depends_on.length ? row.depends_on.join('、') : '—' }}</template>
        </el-table-column>
        <el-table-column label="工具" width="150">
          <template #default="{ row }">
            {{ row.tool_trace && row.tool_trace.length ? row.tool_trace.map((t) => t.name).join('、') : '—' }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'success' ? 'success' : 'danger'" effect="plain">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="result_brief" label="结论 / 失败原因" min-width="220" show-overflow-tooltip />
        <el-table-column label="父步骤" width="80">
          <template #default="{ row }">{{ row.parent_step_id || '—' }}</template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import { Connection, ArrowRight, Refresh } from '@element-plus/icons-vue'
import { multiAgentRuns, multiAgentRunDetail } from '@/api'

const samples = [
  '当前有未处理的瓦斯报警，按规程该怎么处置？暴雨预警下要不要撤人？',
  '今天露天作业能不能开工？结合气象预警、监测数据和规程给结论',
  '综合当前安全态势与未来 2 小时降水，给出今天的作业风险提示',
]
const toolNames = {
  knowledge_search: '知识检索', business_query: '业务查询', safety_summary: '安全态势',
  weather_query: '实时天气', weather_alarm_query: '气象预警', rainfall_nowcast_query: '分钟降水',
}
const toolName = (n) => toolNames[n] || n

const ROLE_META = [
  { role: 'coordinator', name: '协调 Agent', duty: '拆解问题、决定派发角色与依赖关系', tools: [] },
  { role: 'data_agent', name: '安全生产数据员', duty: '平台业务库 / 安全态势', tools: ['business_query', 'safety_summary'] },
  { role: 'weather_agent', name: '外部气象员', duty: '实时天气 / 官方预警 / 短时降水', tools: ['weather_query', 'weather_alarm_query', 'rainfall_nowcast_query'] },
  { role: 'policy_agent', name: '规程检索员', duty: '本地规程知识库（带依赖）', tools: ['knowledge_search'] },
  { role: 'reviewer', name: '审核汇总 Agent', duty: '校验失败项与引用，生成最终研判', tools: [] },
]
const freshAgents = () => ROLE_META.map((m) => ({
  ...m, state: 'pending', stateText: '', assigned: false, task: '', depends_on: [],
  calls: [], summary: '', elapsed: 0, live: '',
}))

// 实时输出区只保留末尾若干字，避免长推理把卡片撑爆；显示的是模型原文，不加工
const liveTail = (s) => {
  const t = String(s || '').replace(/\s+/g, ' ').trim()
  return t.length > 180 ? `…${t.slice(-180)}` : t
}

const stages = [
  { key: 'plan', label: '协调派发' },
  { key: 'work', label: '并行执行' },
  { key: 'review', label: '汇总裁决' },
  { key: 'answer', label: '输出结论' },
]

const question = ref(samples[0])
const running = ref(false)
const agents = ref(freshAgents())
const planInfo = ref(null)
const board = ref([])
const answer = ref('')
const citations = ref([])
const notices = ref([])
const errorMsg = ref('')
const doneInfo = ref(null)
const stageHint = ref('输入问题后点击「开始协同研判」，这里会实时显示当前阶段')
const stageKey = ref('idle')
const runs = ref([])
const detailVisible = ref(false)
const detail = ref(null)
const now = ref(Date.now())
// 模型内部推理原文默认只在运行时显示；结束后自动收起，避免英文草稿残留在结论卡片上
const showReasoning = ref(false)
// 超时/异常/中止时，已流式输出的答复只是半成品
const draftWarning = ref(false)

let controller = null
let timer = null
let startedAt = 0

const stageIndex = computed(() => {
  if (stageKey.value === 'done') return 4
  const map = { idle: -1, start: 0, plan: 0, work: 1, review: 2, answer: 3 }
  return map[stageKey.value] ?? -1
})
const elapsedText = computed(() => `${((now.value - startedAt) / 1000).toFixed(1)} s`)

const agentStateText = (s) => ({ pending: '待命', running: '执行中', success: '完成', failed: '失败 / 信息不足' }[s] || s)
const agentTagType = (s) => ({ pending: 'info', running: 'primary', success: 'success', failed: 'danger' }[s] || 'info')

function updateAgent(role, patch) {
  const a = agents.value.find((x) => x.role === role)
  if (a) Object.assign(a, patch)
}

function reset() {
  agents.value = freshAgents()
  planInfo.value = null
  board.value = []
  answer.value = ''
  citations.value = []
  notices.value = []
  errorMsg.value = ''
  doneInfo.value = null
  draftWarning.value = false
  stageKey.value = 'start'
  stageHint.value = '已启动：协调 Agent 正在拆解任务'
  updateAgent('coordinator', { assigned: true, state: 'running', task: '拆解问题并决定派发角色与依赖' })
  updateAgent('reviewer', { assigned: true })
}

function handleEvent(evt) {
  switch (evt.type) {
    case 'stage':
      stageKey.value = evt.phase === 'start' ? 'start' : evt.phase
      stageHint.value = evt.label
      if (evt.phase === 'review') updateAgent('reviewer', { state: 'running', task: '汇总事实板、校验失败项与引用' })
      break
    case 'plan':
      planInfo.value = { scenario: evt.scenario, source: evt.source, assignments: evt.assignments || [] }
      updateAgent('coordinator', { state: 'success', summary: `派出 ${evt.assignments.length} 个专业智能体：${evt.assignments.map((a) => a.name).join('、')}` })
      evt.assignments.forEach((a) => updateAgent(a.role, {
        assigned: true, task: a.task, depends_on: a.depends_on || [], tools: a.tools || [],
      }))
      break
    case 'agent_start':
      updateAgent(evt.role, { state: 'running', assigned: true, task: evt.task, tools: evt.tools || [] })
      break
    case 'agent_tool': {
      const a = agents.value.find((x) => x.role === evt.role)
      if (a) a.calls.push({ name: evt.name, args: evt.args, ok: evt.ok, brief: evt.brief })
      break
    }
    case 'agent_delta': {
      // 每个角色的思维链逐 token 到达：边生成边显示，等待期不再一片空白
      const a = agents.value.find((x) => x.role === evt.role)
      if (a) {
        a.live = ((a.live || '') + (evt.text || '')).slice(-600)
        if (a.state === 'pending') a.state = 'running'
      }
      const who = ROLE_META.find((m) => m.role === evt.role)?.name || '智能体'
      stageHint.value = `${who} 正在${evt.kind === 'reasoning' ? '推理' : '输出'}…`
      break
    }
    case 'agent_done':
      updateAgent(evt.role, {
        state: evt.ok ? 'success' : 'failed', summary: evt.summary, elapsed: evt.elapsed_ms,
      })
      break
    case 'blackboard':
      board.value = evt.entries || []
      break
    case 'answer':
      answer.value += evt.content || ''
      break
    case 'citations':
      citations.value = evt.citations || []
      break
    case 'notice':
      notices.value.push(evt.message)
      break
    case 'error':
      errorMsg.value = evt.message
      if (answer.value) draftWarning.value = true
      break
    case 'done': {
      doneInfo.value = evt
      stageKey.value = 'done'
      stageHint.value = `协同结束：${evt.status} / ${evt.termination_reason}，共 ${evt.tool_calls} 次真实工具调用`
      // partial 只是某个子角色信息不足，审核员本身已完成，不能把成功说成失败
      const hardFail = ['timeout', 'exception', 'client_abort'].includes(evt.termination_reason)
      if (hardFail) {
        const label = { timeout: '超时未完成', exception: '执行失败', client_abort: '已中止' }[evt.termination_reason] || '未产出结论'
        updateAgent('reviewer', { state: 'failed', stateText: label })
      }
      // timeout / exception / client_abort 时页面上已流出的文字只是中断前的草稿
      if ((hardFail || evt.draft) && answer.value) draftWarning.value = true
      loadRuns()
      break
    }
    default:
      break
  }
}

async function start() {
  const q = question.value.trim()
  if (!q) {
    ElMessage.warning('请输入研判问题')
    return
  }
  reset()
  running.value = true
  startedAt = Date.now()
  now.value = startedAt
  timer = setInterval(() => { now.value = Date.now() }, 200)
  controller = new AbortController()
  try {
    const token = localStorage.getItem('zk_access_token') || ''
    const res = await fetch('/api/v1/agent/multi/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ question: q }),
      signal: controller.signal,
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
        try {
          handleEvent(JSON.parse(payload))
        } catch (e) {
          // 单个坏帧不影响整体流程
        }
      }
    }
  } catch (e) {
    if (e.name !== 'AbortError') {
      errorMsg.value = `请求失败：${e.message}`
      ElMessage.error(errorMsg.value)
    }
  } finally {
    running.value = false
    clearInterval(timer)
  }
}

function stop() {
  if (controller) controller.abort()
  stageHint.value = '已中止本次协同研判（仍会留下运行记录）'
}

async function loadRuns() {
  try {
    const res = await multiAgentRuns({ limit: 10 })
    runs.value = res.data?.list || []
  } catch (e) {
    // 记录列表是辅助展示，失败不打断主流程
  }
}

async function openRun(id) {
  try {
    const res = await multiAgentRunDetail(id)
    detail.value = res.data
    detailVisible.value = true
  } catch (e) {
    ElMessage.error('运行详情加载失败')
  }
}

onMounted(loadRuns)
onBeforeUnmount(() => {
  clearInterval(timer)
  if (controller) controller.abort()
})
</script>

<style scoped>
.ma-page { padding: 16px; }
.page-title { display: flex; align-items: center; gap: 8px; font-size: 18px; font-weight: 500; margin-bottom: 12px; }
.page-title .el-icon { color: #185fa5; }
.ma-hint { margin-bottom: 14px; line-height: 1.7; }
.reasoning-switch { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: -4px 0 12px; font-size: 12px; color: #606266; }
.draft-warn { margin-bottom: 10px; }
.ma-grid { display: grid; grid-template-columns: minmax(0, 1fr) 310px; gap: 14px; align-items: start; }
.ma-main, .ma-side { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.ask-label { font-size: 13px; font-weight: 500; margin-bottom: 8px; }
.ask-actions { display: flex; align-items: center; gap: 10px; margin-top: 10px; }
.samples { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 12px; }
.sample-tag { cursor: pointer; }
.muted { color: #909399; font-size: 12px; }
.stage-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 4px; }
.stage-item { display: flex; align-items: center; gap: 6px; font-size: 13px; color: #909399; }
.stage-item.active { color: #185fa5; }
.stage-item.current { font-weight: 500; }
.stage-dot { width: 22px; height: 22px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; background: #e9ebee; color: #909399; font-size: 12px; }
.stage-item.active .stage-dot { background: #185fa5; color: #fff; }
.stage-arrow { margin: 0 6px; color: #c0c4cc; }
.stage-hint { margin: 10px 0 4px; font-size: 12px; color: #606266; }
.plan-line { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 6px; }
.agent-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 10px; }
.agent-card { background: #fff; border: 1px solid #e4e7ed; border-left: 3px solid #c0c4cc; border-radius: 8px; padding: 12px; min-height: 132px; }
.agent-card.state-running { border-left-color: #185fa5; background: #f5f9ff; }
.agent-card.state-success { border-left-color: #1d9e75; }
.agent-card.state-failed { border-left-color: #e24b4a; }
.agent-card.not-assigned { opacity: .55; }
.agent-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.agent-name { font-size: 13px; font-weight: 500; }
.agent-duty { font-size: 12px; color: #909399; margin-top: 4px; }
.agent-task { font-size: 12px; margin-top: 8px; line-height: 1.5; }
.agent-dep { display: flex; align-items: center; gap: 4px; font-size: 12px; color: #993c1d; margin-top: 6px; }
.agent-tools { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 8px; }
.tool-chip { font-size: 11px; background: #eef4fb; color: #185fa5; border-radius: 4px; padding: 2px 6px; }
.agent-calls { margin-top: 8px; font-size: 12px; }
.call-row { line-height: 1.6; word-break: break-all; }
.call-row .ok { color: #1d9e75; }
.call-row .fail { color: #e24b4a; }
.agent-live { margin-top: 8px; padding: 6px 8px; border-radius: 6px; background: #f7f8fa; border-left: 2px solid #c0c4cc; font-size: 11px; line-height: 1.6; color: #606266; word-break: break-all; }
.agent-live.is-live { border-left-color: #185fa5; background: #eef4fb; }
.live-label { color: #185fa5; font-weight: 600; margin-right: 6px; }
.live-cursor { color: #185fa5; animation: ma-blink 1s steps(1) infinite; }
@keyframes ma-blink { 50% { opacity: 0; } }
.agent-summary { margin-top: 8px; padding-top: 8px; border-top: 1px dashed #e4e7ed; font-size: 12px; line-height: 1.6; color: #303133; }
.agent-cost { font-size: 11px; color: #909399; margin-top: 6px; }
.card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 13px; font-weight: 500; }
.board-row { padding: 8px 0; border-bottom: 1px dashed #e4e7ed; }
.board-head { display: flex; align-items: center; gap: 8px; }
.dep-tag { font-size: 12px; color: #993c1d; }
.board-text { font-size: 12px; line-height: 1.7; margin-top: 6px; white-space: pre-wrap; }
.board-note { font-size: 12px; color: #606266; line-height: 1.7; margin-top: 10px; background: #f7f8fa; border-radius: 6px; padding: 10px; }
.answer-text { font-size: 13px; line-height: 1.9; white-space: pre-wrap; }
.cites { margin-top: 12px; font-size: 12px; color: #185fa5; }
.done-tags { display: flex; gap: 6px; margin-top: 12px; }
.notice { margin-bottom: 8px; }
.howto { padding-left: 18px; margin: 0; font-size: 12px; line-height: 1.9; color: #606266; }
.how-note { margin-top: 10px; padding: 10px; background: #f7f8fa; border-radius: 6px; font-size: 12px; line-height: 1.7; color: #606266; }
.run-row { padding: 8px 4px; border-bottom: 1px solid #f0f2f5; cursor: pointer; }
.run-row:hover { background: #f7f9fc; }
.run-q { font-size: 12px; line-height: 1.5; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.run-meta { display: flex; align-items: center; gap: 8px; margin-top: 6px; font-size: 11px; color: #909399; }
.detail-head { font-size: 12px; line-height: 1.7; margin-bottom: 10px; }
@media (max-width: 1100px) {
  .ma-grid { grid-template-columns: 1fr; }
}
</style>
