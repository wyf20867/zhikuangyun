<template>
  <div class="fd" :class="{ 'is-fullscreen': fullscreen }">
    <!-- 工具栏 -->
    <div class="fd-toolbar">
      <div class="fd-toolbar-left">
        <span class="fd-title"><span class="fd-title-dot"></span>可视化编排画布</span>
        <span class="fd-plan-label">方案</span>
        <el-select :model-value="currentId" size="small" class="fd-plan-select" placeholder="选择方案" @change="switchPlan">
          <el-option v-for="p in plans" :key="p.id" :label="p.name + (p.is_active ? ' ✓' : '')" :value="p.id" />
        </el-select>
        <el-button size="small" :icon="Plus" @click="saveAs">另存为</el-button>
        <el-button size="small" :icon="Delete" :disabled="plans.length <= 1" @click="removePlan">删除</el-button>
        <el-tag size="small" type="info" effect="plain">{{ nodes.length }} 节点 · {{ edges.length }} 连线</el-tag>
        <span v-if="updatedAt" class="fd-updated">上次保存 {{ updatedAt }}</span>
      </div>
      <div class="fd-toolbar-right">
        <el-button v-if="fullscreen" size="small" :icon="Aim" @click="fullscreen = false">退出全屏</el-button>
        <el-button v-else size="small" :icon="FullScreen" @click="fullscreen = true">全屏编辑</el-button>
        <el-button size="small" :icon="Refresh" @click="resetDefault">重置默认</el-button>
        <el-button size="small" :icon="CircleCheck" @click="showValidation">校验链路</el-button>
        <el-button size="small" type="primary" :icon="Check" :loading="saving" @click="save">保存编排</el-button>
        <el-button size="small" type="success" :icon="VideoPlay" @click="openRun">试运行</el-button>
      </div>
    </div>

    <div v-if="errors.length" class="fd-errors">
      <el-icon><InfoFilled /></el-icon>
      <div>
        <b>链路校验未通过（{{ errors.length }} 项），保存与试运行已暂停：</b>
        <span v-for="(err, i) in errors" :key="i">{{ err }}{{ i < errors.length - 1 ? '；' : '' }}</span>
      </div>
    </div>
    <div v-else-if="validatedOk" class="fd-valid">✓ 链路校验通过，可以保存或试运行</div>

    <div class="fd-body">
      <!-- 左：节点面板 -->
      <aside class="fd-palette">
        <div class="fd-side-title">节点库</div>
        <div class="fd-side-tip">拖到画布上添加节点</div>
        <div
          v-for="item in NODE_TYPES"
          :key="item.type"
          class="fd-palette-item"
          draggable="true"
          @dragstart="onPaletteDragStart($event, item)"
        >
          <span class="fd-palette-ico" :style="{ background: item.bg, color: item.color }">
            <el-icon :size="16"><component :is="item.icon" /></el-icon>
          </span>
          <span class="fd-palette-meta">
            <b>{{ item.label }}</b>
            <small>{{ item.desc }}</small>
          </span>
          <el-icon class="fd-palette-plus"><Plus /></el-icon>
        </div>
        <div class="fd-palette-help">
          <p>1. 从右侧圆点拖到另一节点的左侧圆点即可连线</p>
          <p>2. 点击节点编辑参数，Delete 键删除选中项</p>
          <p>3. 条件节点有 true / false 两个出口</p>
        </div>
      </aside>

      <!-- 中：画布 -->
      <section class="fd-canvas-wrap">
        <div
          ref="canvasRef"
          class="fd-canvas"
          @dragover.prevent
          @drop.prevent="onDrop"
          @click.self="clearSelection"
        >
          <svg class="fd-edge-layer" width="1600" height="900">
            <g v-for="e in edges" :key="e.id" class="fd-edge" :class="{ 'is-selected': selectedEdgeId === e.id }">
              <path :d="edgePath(e)" class="fd-edge-line" :stroke="edgeColor(e)" marker-end="url(#fd-arrow)" />
              <path :d="edgePath(e)" class="fd-edge-hit" @click.stop="selectEdge(e)" />
              <text v-if="e.sourceHandle" :x="edgeLabelPos(e).x" :y="edgeLabelPos(e).y" class="fd-edge-label">
                {{ e.sourceHandle === 'true' ? '是' : '否' }}
              </text>
            </g>
            <path v-if="connecting" :d="tempPath" class="fd-edge-temp" />
            <defs>
              <marker id="fd-arrow" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
                <path d="M0,0 L0,6 L8,3 z" fill="#94a3b8" />
              </marker>
            </defs>
          </svg>

          <div
            v-for="node in nodes"
            :key="node.id"
            class="fd-node"
            :class="{ 'is-selected': selectedId === node.id }"
            :style="{ left: node.x + 'px', top: node.y + 'px', borderLeftColor: nodeMeta(node.type).color }"
            @pointerdown.stop="onNodeDown($event, node)"
            @click.stop="selectNode(node)"
          >
            <div class="fd-node-head">
              <span class="fd-node-ico" :style="{ background: nodeMeta(node.type).bg, color: nodeMeta(node.type).color }">
                <el-icon :size="14"><component :is="nodeMeta(node.type).icon" /></el-icon>
              </span>
              <span class="fd-node-label">{{ node.config.label || nodeMeta(node.type).label }}</span>
              <el-button link class="fd-node-del" @click.stop="removeNode(node)">
                <el-icon :size="13"><Delete /></el-icon>
              </el-button>
            </div>
            <div class="fd-node-sum">{{ nodeSummary(node) }}</div>

            <span
              v-if="node.type !== 'start'"
              class="fd-port fd-port-in"
              :data-in-port="node.id"
              title="输入"
            ></span>

            <template v-if="node.type === 'condition'">
              <span class="fd-port fd-port-out fd-port-true" @pointerdown.stop="startConnect($event, node, 'true')" title="成立分支"></span>
              <span class="fd-port fd-port-out fd-port-false" @pointerdown.stop="startConnect($event, node, 'false')" title="不成立分支"></span>
            </template>
            <span
              v-else-if="node.type !== 'end'"
              class="fd-port fd-port-out"
              @pointerdown.stop="startConnect($event, node, '')"
              title="拖到下一个节点的左侧圆点"
            ></span>
          </div>
        </div>
      </section>

      <!-- 右：属性面板 -->
      <aside class="fd-inspector">
        <div class="fd-side-title">节点配置</div>
        <template v-if="selectedNode">
          <div class="fd-insp-head">
            <span class="fd-insp-tag" :style="{ color: nodeMeta(selectedNode.type).color, background: nodeMeta(selectedNode.type).bg }">
              {{ nodeMeta(selectedNode.type).label }}
            </span>
            <code>{{ selectedNode.id }}</code>
          </div>

          <div class="fd-field">
            <label>节点名称</label>
            <el-input v-model="selectedNode.config.label" size="small" maxlength="24" />
          </div>

          <template v-if="selectedNode.type === 'rag'">
            <div class="fd-field">
              <label>召回条数 K</label>
              <el-slider v-model="selectedNode.config.top_k" :min="1" :max="10" :step="1" show-stops />
            </div>
            <div class="fd-hint">检索内置条文与已上传资料，拼接为大模型上下文。</div>
          </template>

          <template v-else-if="selectedNode.type === 'tool'">
            <div class="fd-field">
              <label>调用工具</label>
              <el-select v-model="selectedNode.config.tool" size="small" class="fd-full">
                <el-option v-for="t in TOOLS" :key="t.value" :label="t.label" :value="t.value" />
              </el-select>
            </div>
            <div class="fd-field" v-if="selectedNode.config.tool === 'business_query'">
              <label>业务对象</label>
              <el-select v-model="toolEntity" size="small" class="fd-full">
                <el-option v-for="v in ['alerts', 'metrics', 'production', 'personnel']" :key="v" :label="v" :value="v" />
              </el-select>
            </div>
            <div class="fd-field" v-if="String(selectedNode.config.tool).includes('weather') || selectedNode.config.tool === 'rainfall_nowcast_query'">
              <label>城市</label>
              <el-input v-model="toolCity" size="small" placeholder="太原" />
            </div>
            <div class="fd-field">
              <label>高级参数（JSON，可留空用默认值）</label>
              <el-input v-model="argsText" type="textarea" :rows="5" size="small" class="fd-code" @input="syncArgs" />
              <span v-if="argsError" class="fd-err-text">{{ argsError }}</span>
            </div>
          </template>

          <template v-else-if="selectedNode.type === 'condition'">
            <div class="fd-field">
              <label>判定表达式</label>
              <el-input v-model="selectedNode.config.expression" size="small" placeholder="contains:瓦斯,安全" />
            </div>
            <div class="fd-hint">
              <code>contains:关键词1,关键词2</code> 任一命中走「是」；<code>length&gt;10</code> 按问题长度；<code>always</code> 恒为是。
            </div>
          </template>

          <template v-else-if="selectedNode.type === 'llm'">
            <div class="fd-field">
              <label>系统提示词（留空沿用表单配置）</label>
              <el-input v-model="selectedNode.config.system_prompt" type="textarea" :rows="6" size="small" maxlength="4000" />
            </div>
            <div class="fd-field">
              <label>温度 {{ Number(selectedNode.config.temperature ?? 0.3).toFixed(2) }}</label>
              <el-slider v-model="selectedNode.config.temperature" :min="0" :max="1" :step="0.05" />
            </div>
          </template>

          <template v-else>
            <div class="fd-hint">{{ selectedNode.type === 'start' ? '入口节点：把用户问题送入链路。' : '终点节点：输出链路上最后一个大模型的回答。' }}</div>
          </template>

          <el-button link type="danger" size="small" class="fd-insp-del" :icon="Delete" @click="removeNode(selectedNode)">删除节点</el-button>
        </template>

        <template v-else-if="selectedEdge">
          <div class="fd-insp-head"><span class="fd-insp-tag">连线</span></div>
          <div class="fd-field">
            <label>起点 → 终点</label>
            <div class="fd-edge-info">
              {{ edgeNodeLabel(selectedEdge.source) }} → {{ edgeNodeLabel(selectedEdge.target) }}
            </div>
          </div>
          <div class="fd-field" v-if="selectedEdge.sourceHandle">
            <label>分支</label>
            <el-tag :type="selectedEdge.sourceHandle === 'true' ? 'success' : 'warning'" effect="plain">
              {{ selectedEdge.sourceHandle === 'true' ? '是 (true)' : '否 (false)' }}
            </el-tag>
          </div>
          <el-button link type="danger" size="small" :icon="Delete" @click="removeEdge(selectedEdge)">删除连线</el-button>
        </template>

        <div v-else class="fd-empty">
          <el-icon :size="26"><Aim /></el-icon>
          <p>点击节点或连线以编辑</p>
        </div>
      </aside>
    </div>

    <!-- 试运行 -->
    <el-dialog v-model="runVisible" title="编排链路试运行" width="760px" top="6vh">
      <div class="fd-run-head">
        <el-input v-model="runQuestion" type="textarea" :rows="2" maxlength="500" placeholder="输入一个问题，按当前画布链路真实执行" />
        <el-button type="primary" :loading="running" :icon="VideoPlay" @click="doRun">执行</el-button>
      </div>
      <div v-if="runResult" class="fd-run-body">
        <div class="fd-run-section-title">执行轨迹</div>
        <div class="fd-steps">
          <div v-for="(s, i) in runResult.steps" :key="i" class="fd-step" :class="'is-' + s.status">
            <span class="fd-step-no">{{ i + 1 }}</span>
            <div class="fd-step-main">
              <div class="fd-step-top">
                <b>{{ s.label }}</b>
                <el-tag size="small" effect="plain" :type="s.status === 'ok' ? 'success' : 'danger'">
                  {{ s.status === 'ok' ? '成功' : '失败' }}
                </el-tag>
                <span class="fd-step-ms">{{ s.elapsed_ms }} ms</span>
              </div>
              <div class="fd-step-detail">{{ s.detail }}</div>
            </div>
          </div>
        </div>
        <div class="fd-run-section-title">最终回答</div>
        <div class="fd-answer">{{ runResult.answer }}</div>
        <div v-if="runResult.citations && runResult.citations.length" class="fd-cites">
          参考：
          <span v-for="(c, i) in runResult.citations" :key="i">《{{ c.spec }}》{{ c.article_no }}{{ i < runResult.citations.length - 1 ? '、' : '' }}</span>
        </div>
      </div>
      <template #footer>
        <span class="fd-run-foot">试运行按保存后的链路执行；首次使用请先点击「保存编排」。</span>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ChatDotRound, Search, Setting, MagicStick, Promotion, Share, Aim,
  Plus, Delete, Refresh, VideoPlay, CircleCheck, Check, InfoFilled, Tools, FullScreen,
} from '@element-plus/icons-vue'
import {
  getAgentFlow, listAgentFlows, saveAgentFlow, activateAgentFlow, deleteAgentFlow, runAgentFlow,
} from '@/api'

const NODE_W = 180
const NODE_H = 86
const CANVAS_W = 1600
const CANVAS_H = 900

const NODE_TYPES = [
  { type: 'start', label: '接收问题', icon: ChatDotRound, color: '#4f7cff', bg: '#eef4ff', desc: '流程入口' },
  { type: 'rag', label: '知识检索', icon: Search, color: '#16a34a', bg: '#e8f8ef', desc: '召回规范条文' },
  { type: 'tool', label: '工具调用', icon: Tools, color: '#0891b2', bg: '#e0f7fa', desc: '业务/气象真实工具' },
  { type: 'condition', label: '条件分支', icon: Share, color: '#d97706', bg: '#fff4e6', desc: '按关键词分流' },
  { type: 'llm', label: '大模型回答', icon: MagicStick, color: '#7c3aed', bg: '#f5f0ff', desc: '生成答案' },
  { type: 'end', label: '输出答案', icon: Promotion, color: '#dc2626', bg: '#feeece', desc: '流程终点' },
]
const TOOLS = [
  { value: 'knowledge_search', label: '知识检索（本地库）' },
  { value: 'business_query', label: '业务数据库查询' },
  { value: 'safety_summary', label: '安全态势汇总' },
  { value: 'weather_query', label: '实时天气' },
  { value: 'weather_alarm_query', label: '气象灾害预警' },
  { value: 'rainfall_nowcast_query', label: '分钟级降水预报' },
]
const NODE_DEFAULTS = {
  start: { label: '接收问题' },
  rag: { label: '知识检索', top_k: 3 },
  tool: { label: '工具调用', tool: 'knowledge_search', args: {} },
  condition: { label: '条件分支', expression: 'contains:瓦斯,安全' },
  llm: { label: '大模型回答', system_prompt: '', temperature: 0.3 },
  end: { label: '输出答案' },
}

function defaultGraph() {
  return {
    name: '默认编排',
    nodes: [
      { id: 'n-start', type: 'start', x: 40, y: 180, config: { ...NODE_DEFAULTS.start } },
      { id: 'n-rag', type: 'rag', x: 260, y: 180, config: { ...NODE_DEFAULTS.rag } },
      { id: 'n-llm', type: 'llm', x: 480, y: 180, config: { ...NODE_DEFAULTS.llm } },
      { id: 'n-end', type: 'end', x: 700, y: 180, config: { ...NODE_DEFAULTS.end } },
    ],
    edges: [
      { id: 'e1', source: 'n-start', target: 'n-rag', sourceHandle: '' },
      { id: 'e2', source: 'n-rag', target: 'n-llm', sourceHandle: '' },
      { id: 'e3', source: 'n-llm', target: 'n-end', sourceHandle: '' },
    ],
  }
}

const canvasRef = ref(null)
const graphName = ref('默认编排')
const nodes = ref([])
const edges = ref([])
const updatedAt = ref('')
const selectedId = ref(null)
const selectedEdgeId = ref(null)
const errors = ref([])
const validatedOk = ref(false)
const saving = ref(false)
const connecting = ref(null)
const argsText = ref('')
const argsError = ref('')
const plans = ref([])
const currentId = ref(null)
const currentActiveId = ref(null)
const fullscreen = ref(false)

const selectedNode = computed(() => nodes.value.find((n) => n.id === selectedId.value) || null)
const selectedEdge = computed(() => edges.value.find((e) => e.id === selectedEdgeId.value) || null)
const tempPath = computed(() => {
  if (!connecting.value) return ''
  const { x1, y1, x2, y2 } = connecting.value
  return `M ${x1} ${y1} C ${x1 + 60} ${y1}, ${x2 - 60} ${y2}, ${x2} ${y2}`
})

const toolEntity = computed({
  get: () => (selectedNode.value?.config?.args?.entity) || 'alerts',
  set: (v) => setArg('entity', v),
})
const toolCity = computed({
  get: () => (selectedNode.value?.config?.args?.city) || '',
  set: (v) => setArg('city', v),
})

function nodeMeta(type) {
  return NODE_TYPES.find((t) => t.type === type) || { label: type, icon: Setting, color: '#64748b', bg: '#f1f5f9' }
}
function edgeNodeLabel(id) {
  const n = nodes.value.find((x) => x.id === id)
  if (!n) return id || '?'
  return n.config?.label || nodeMeta(n.type).label
}
function nodeSummary(n) {
  const c = n.config || {}
  if (n.type === 'rag') return `Top-${c.top_k || 3} 条文召回`
  if (n.type === 'tool') return c.tool || 'knowledge_search'
  if (n.type === 'condition') return c.expression || 'always'
  if (n.type === 'llm') return `温度 ${Number(c.temperature ?? 0.3).toFixed(2)}`
  return n.type === 'start' ? '流程入口' : '返回最终答案'
}
function applyGraph(g) {
  graphName.value = g.name || '默认编排'
  nodes.value = (g.nodes || []).map((n) => {
    let args = n.config?.args
    if (typeof args === 'string') {
      try { args = args.trim() ? JSON.parse(args) : {} } catch { args = {} }
    }
    return { ...n, config: { ...(n.config || {}), args } }
  })
  edges.value = (g.edges || []).map((e) => ({ ...e }))
  selectedId.value = null
  selectedEdgeId.value = null
  errors.value = []
}
function setArg(key, value) {
  const n = selectedNode.value
  if (!n) return
  if (!n.config.args || typeof n.config.args !== 'object') n.config.args = {}
  n.config.args[key] = value
  argsText.value = JSON.stringify(n.config.args, null, 2)
}
function syncArgs() {
  const n = selectedNode.value
  if (!n) return
  try {
    const parsed = argsText.value.trim() ? JSON.parse(argsText.value) : {}
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('必须是 JSON 对象')
    n.config.args = parsed
    argsError.value = ''
  } catch (e) {
    argsError.value = '参数不是合法 JSON：' + e.message
  }
}

// ---- 画布交互：拖入 / 移动节点 ----
function onPaletteDragStart(ev, item) {
  ev.dataTransfer.setData('text/plain', item.type)
  ev.dataTransfer.effectAllowed = 'copy'
}
function onDrop(ev) {
  const type = ev.dataTransfer.getData('text/plain')
  if (!NODE_DEFAULTS[type] || !canvasRef.value) return
  const rect = canvasRef.value.getBoundingClientRect()
  const id = `${type}-${Date.now().toString(36)}`
  nodes.value.push({
    id,
    type,
    x: Math.max(0, Math.min(CANVAS_W - NODE_W, ev.clientX - rect.left - NODE_W / 2)),
    y: Math.max(0, Math.min(CANVAS_H - NODE_H, ev.clientY - rect.top - NODE_H / 2)),
    config: { ...NODE_DEFAULTS[type], ...(type === 'tool' ? { args: {} } : {}) },
  })
  selectNode(nodes.value[nodes.value.length - 1])
}
let nodeDrag = null
function onNodeDown(ev, node) {
  if (!canvasRef.value) return
  const rect = canvasRef.value.getBoundingClientRect()
  nodeDrag = {
    id: node.id,
    dx: ev.clientX - rect.left - node.x,
    dy: ev.clientY - rect.top - node.y,
  }
  window.addEventListener('pointermove', onNodeMove)
  window.addEventListener('pointerup', onNodeUp, { once: true })
}
function onNodeMove(ev) {
  if (!nodeDrag || !canvasRef.value) return
  const rect = canvasRef.value.getBoundingClientRect()
  const n = nodes.value.find((x) => x.id === nodeDrag.id)
  if (!n) return
  n.x = Math.max(0, Math.min(CANVAS_W - NODE_W, ev.clientX - rect.left - nodeDrag.dx))
  n.y = Math.max(0, Math.min(CANVAS_H - NODE_H, ev.clientY - rect.top - nodeDrag.dy))
}
function onNodeUp() {
  nodeDrag = null
  window.removeEventListener('pointermove', onNodeMove)
}

// ---- 画布交互：连线 ----
function portPos(node, handle = '', isInput = false) {
  if (isInput) return { x: node.x, y: node.y + NODE_H / 2 }
  if (handle === 'true') return { x: node.x + NODE_W, y: node.y + 30 }
  if (handle === 'false') return { x: node.x + NODE_W, y: node.y + 58 }
  return { x: node.x + NODE_W, y: node.y + NODE_H / 2 }
}
function curve(x1, y1, x2, y2) {
  return `M ${x1} ${y1} C ${x1 + 70} ${y1}, ${x2 - 70} ${y2}, ${x2} ${y2}`
}
function edgePath(e) {
  const s = nodes.value.find((n) => n.id === e.source)
  const t = nodes.value.find((n) => n.id === e.target)
  if (!s || !t) return ''
  const p1 = portPos(s, e.sourceHandle)
  const p2 = portPos(t, '', true)
  return curve(p1.x, p1.y, p2.x, p2.y)
}
function edgeColor(e) {
  if (selectedEdgeId.value === e.id) return '#4f7cff'
  if (e.sourceHandle === 'true') return '#16a34a'
  if (e.sourceHandle === 'false') return '#d97706'
  return '#94a3b8'
}
function edgeLabelPos(e) {
  const s = nodes.value.find((n) => n.id === e.source)
  if (!s) return { x: 0, y: 0 }
  const p = portPos(s, e.sourceHandle)
  return { x: p.x + 26, y: p.y - 6 }
}
function startConnect(ev, node, handle) {
  if (!canvasRef.value) return
  const rect = canvasRef.value.getBoundingClientRect()
  const p = portPos(node, handle)
  connecting.value = {
    source: node.id, handle,
    x1: p.x, y1: p.y,
    x2: ev.clientX - rect.left, y2: ev.clientY - rect.top,
  }
  window.addEventListener('pointermove', onConnectMove)
  window.addEventListener('pointerup', onConnectUp, { once: true })
}
function onConnectMove(ev) {
  if (!connecting.value || !canvasRef.value) return
  const rect = canvasRef.value.getBoundingClientRect()
  connecting.value.x2 = ev.clientX - rect.left
  connecting.value.y2 = ev.clientY - rect.top
}
function onConnectUp(ev) {
  window.removeEventListener('pointermove', onConnectMove)
  const c = connecting.value
  connecting.value = null
  if (!c) return
  const el = document.elementFromPoint(ev.clientX, ev.clientY)
  const target = el?.closest?.('[data-in-port]')?.getAttribute('data-in-port')
  if (!target || target === c.source) return
  const duplicate = edges.value.some((e) => e.source === c.source && e.target === target && (e.sourceHandle || '') === c.handle)
  if (duplicate) {
    ElMessage.warning('这条连线已存在')
    return
  }
  edges.value.push({
    id: `e-${Date.now().toString(36)}`,
    source: c.source, target, sourceHandle: c.handle || '',
  })
}

// ---- 选择 / 删除 ----
function selectNode(n) {
  selectedId.value = n.id
  selectedEdgeId.value = null
  argsError.value = ''
  argsText.value = n.config.args ? JSON.stringify(n.config.args, null, 2) : ''
}
function selectEdge(e) {
  selectedEdgeId.value = e.id
  selectedId.value = null
}
function clearSelection() {
  selectedId.value = null
  selectedEdgeId.value = null
}
function removeNode(node) {
  nodes.value = nodes.value.filter((n) => n.id !== node.id)
  edges.value = edges.value.filter((e) => e.source !== node.id && e.target !== node.id)
  if (selectedId.value === node.id) selectedId.value = null
}
function removeEdge(edge) {
  edges.value = edges.value.filter((e) => e.id !== edge.id)
  if (selectedEdgeId.value === edge.id) selectedEdgeId.value = null
}
function onKeydown(ev) {
  if (ev.key === 'Escape' && fullscreen.value) {
    fullscreen.value = false
    return
  }
  const tag = (ev.target?.tagName || '').toLowerCase()
  if (['input', 'textarea', 'select'].includes(tag)) return
  if ((ev.key === 'Delete' || ev.key === 'Backspace') && selectedNode.value) {
    ev.preventDefault()
    removeNode(selectedNode.value)
  } else if ((ev.key === 'Delete' || ev.key === 'Backspace') && selectedEdge.value) {
    ev.preventDefault()
    removeEdge(selectedEdge.value)
  }
}

// ---- 校验 ----
function localErrors() {
  const errs = []
  const starts = nodes.value.filter((n) => n.type === 'start')
  if (starts.length !== 1) errs.push(`需要且仅能有一个「开始」节点（当前 ${starts.length} 个）`)
  if (!nodes.value.some((n) => n.type === 'end')) errs.push('至少需要一个「结束」节点')
  // 用 Map 而非普通对象：节点 id 若命中 Object.prototype 属性名（如 constructor /
  // toString / __proto__），普通对象的 `outs[id] ||= []` 会取到原型上的函数，
  // 随后 .push 抛 "is not a function"，导致整个校验与保存/试运行时静默失败。
  const outs = new Map()
  const ins = new Map()
  edges.value.forEach((e) => {
    if (!outs.has(e.source)) outs.set(e.source, [])
    outs.get(e.source).push(e)
    if (!ins.has(e.target)) ins.set(e.target, [])
    ins.get(e.target).push(e)
  })
  nodes.value.forEach((n) => {
    const label = n.config.label || nodeMeta(n.type).label
    const os = outs.get(n.id) || []
    if (n.type !== 'end' && !os.length) errs.push(`「${label}」没有连出下一步`)
    if (n.type === 'end' && os.length) errs.push(`「${label}」不能有出边`)
    if (n.type === 'start' && (ins.get(n.id) || []).length) errs.push(`「${label}」不能有入边`)
    if (n.type === 'condition' && !['true', 'false'].every((h) => os.some((e) => e.sourceHandle === h))) {
      errs.push(`「${label}」需要同时连出 true / false 两条分支`)
    }
  })
  // DFS 判环（同样用 Map 避免原型键冲突）
  const color = new Map()
  let cyclic = false
  function dfs(id) {
    color.set(id, 1)
    ;(outs.get(id) || []).forEach((e) => {
      if (color.get(e.target) === 1) cyclic = true
      else if (!color.get(e.target)) dfs(e.target)
    })
    color.set(id, 2)
  }
  nodes.value.forEach((n) => { if (!color.get(n.id)) dfs(n.id) })
  if (cyclic) errs.push('编排图存在环，无法按拓扑序执行')
  return errs
}
// 兜底：校验本身异常时也返回一条可见错误，避免按钮"点了没反应"
function safeErrors() {
  try {
    return localErrors()
  } catch (e) {
    return [`校验过程异常：${e.message || e}（请检查连线数据）`]
  }
}
function showValidation() {
  errors.value = safeErrors()
  validatedOk.value = errors.value.length === 0
  ElMessage[errors.value.length ? 'warning' : 'success'](
    errors.value.length ? `发现 ${errors.value.length} 处问题` : '链路结构校验通过'
  )
}

function formatLocalTime(value) {
  if (!value) return ''
  const d = new Date(value.replace(' ', 'T') + 'Z') // 后端存的是 UTC，补 Z 按 UTC 解析
  if (Number.isNaN(d.getTime())) return String(value)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
function applyGraphResult(g) {
  applyGraph(g)
  updatedAt.value = formatLocalTime(g.updated_at)
  currentId.value = g.id ?? null
  graphName.value = g.name || graphName.value
  errors.value = []
  validatedOk.value = false
}

// 编辑任何节点/连线后清除旧的校验结果，避免"提示过期"
watch([nodes, edges], () => {
  errors.value = []
  validatedOk.value = false
}, { deep: true })

// ---- 方案管理 ----
async function loadPlans() {
  try {
    const res = await listAgentFlows()
    plans.value = res.data?.list || []
    const act = plans.value.find((p) => p.is_active)
    currentActiveId.value = act?.id ?? null
  } catch { plans.value = [] }
}

async function load(flowId) {
  try {
    const res = await getAgentFlow(flowId)
    applyGraphResult(res.data || {})
  } catch {
    applyGraph(defaultGraph())
  }
}

async function switchPlan(id) {
  if (!id || id === currentId.value) return
  try {
    await activateAgentFlow(id)
    ElMessage.success('已切换方案')
    await Promise.all([load(id), loadPlans()])
  } catch (e) {
    ElMessage.error('切换失败：' + (e.response?.data?.detail || e.message))
  }
}

async function saveAs() {
  try {
    const { value } = await ElMessageBox.prompt('给新方案起个名字，便于以后切换', '另存为新方案', {
      confirmButtonText: '创建', cancelButtonText: '取消',
      inputValue: `${graphName.value} · 副本`, inputPattern: /\S+/, inputErrorMessage: '名称不能为空',
    })
    errors.value = safeErrors()
    if (errors.value.length) {
      ElMessage.warning(`链路有 ${errors.value.length} 处问题，请先修正`)
      return
    }
    saving.value = true
    const res = await saveAgentFlow({
      name: value, activate: true,
      nodes: nodes.value.map((n) => ({ ...n, config: n.config || {} })),
      edges: edges.value.map((e) => ({ ...e })),
    })
    ElMessage.success(res.message || '新方案已创建并启用')
    await Promise.all([load(res.data.id), loadPlans()])
  } catch (e) {
    if (e !== 'cancel' && e?.message !== 'cancel') ElMessage.error('另存失败：' + (e.response?.data?.detail || e.message))
  } finally {
    saving.value = false
  }
}

async function removePlan() {
  const p = plans.value.find((x) => x.id === currentId.value)
  if (!p) return
  try {
    await ElMessageBox.confirm(`确定删除方案「${p.name}」？此操作不可恢复。`, '删除方案', {
      confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning',
    })
    await deleteAgentFlow(p.id)
    ElMessage.success('方案已删除')
    await loadPlans()
    await load()
  } catch (e) {
    if (e !== 'cancel' && e?.message !== 'cancel') ElMessage.error('删除失败：' + (e.response?.data?.detail || e.message))
  }
}

// ---- 保存 / 试运行 ----
async function save() {
  const errs = safeErrors()
  errors.value = errs
  validatedOk.value = errs.length === 0
  if (errs.length) {
    ElMessage.warning(`链路有 ${errs.length} 处问题，已停止保存：${errs[0]}`)
    return
  }
  saving.value = true
  try {
    const res = await saveAgentFlow({
      id: currentId.value || undefined,
      name: graphName.value || '默认编排',
      nodes: nodes.value.map((n) => ({ ...n, config: n.config || {} })),
      edges: edges.value.map((e) => ({ ...e })),
    })
    ElMessage.success(res.message || '编排图已保存')
    await Promise.all([load(res.data.id), loadPlans()])
  } catch (e) {
    ElMessage.error('保存失败：' + (e.response?.data?.detail || e.message))
  } finally {
    saving.value = false
  }
}
function resetDefault() {
  applyGraph(defaultGraph())
  ElMessage.info('已载入默认链路，点击「保存编排」后生效')
}

const runVisible = ref(false)
const runQuestion = ref('瓦斯浓度超标时应该怎么处置？')
const running = ref(false)
const runResult = ref(null)
function openRun() {
  const errs = safeErrors()
  errors.value = errs
  validatedOk.value = errs.length === 0
  if (errs.length) {
    ElMessage.warning(`链路有 ${errs.length} 处问题，已停止试运行：${errs[0]}`)
    return
  }
  runResult.value = null
  runVisible.value = true
}
async function doRun() {
  running.value = true
  try {
    // 试运行要跑 RAG + 大模型推理，远超全局 15s 超时，单独放宽到 150s（后端上限 120s）
    const res = await runAgentFlow(
      { question: runQuestion.value, flow_id: currentId.value || undefined },
      { timeout: 150000 }
    )
    if (res.code !== 0) throw new Error(res.message || '执行失败')
    runResult.value = res.data
  } catch (e) {
    ElMessage.error('试运行失败：' + (e.response?.data?.detail || e.message))
  } finally {
    running.value = false
  }
}

watch(selectedId, (id) => {
  if (!id) return
  const n = nodes.value.find((x) => x.id === id)
  argsText.value = n?.config?.args ? JSON.stringify(n.config.args, null, 2) : ''
  argsError.value = ''
})
onMounted(() => {
  loadPlans()
  load()
  window.addEventListener('keydown', onKeydown)
})
onBeforeUnmount(() => {
  window.removeEventListener('pointermove', onNodeMove)
  window.removeEventListener('pointermove', onConnectMove)
  window.removeEventListener('keydown', onKeydown)
})
</script>

<style scoped>
.fd { background: #fff; border: 1px solid var(--zk-border); border-radius: 12px; overflow: hidden; }
.fd-toolbar {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  padding: 12px 16px; border-bottom: 1px solid var(--zk-border); background: #fcfcfd;
}
.fd-toolbar-left, .fd-toolbar-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.fd-title { font-size: 15px; font-weight: 600; display: inline-flex; align-items: center; gap: 8px; }
.fd-title-dot { width: 8px; height: 8px; border-radius: 50%; background: #4f7cff; }
.fd-name { width: 170px; }
.fd-plan-label { font-size: 12px; color: var(--zk-text-2); }
.fd-plan-select { width: 150px; }
.fd-updated { font-size: 11.5px; color: var(--zk-text-3); }
.fd-errors {
  display: flex; gap: 8px; align-items: flex-start; margin: 12px 16px 0; padding: 10px 12px;
  background: #fff7ed; border: 1px solid #fed7aa; border-radius: 8px;
  font-size: 12px; color: #9a3412; line-height: 1.7;
}
.fd-valid {
  margin: 12px 16px 0; padding: 8px 12px; font-size: 12px; color: #15803d;
  background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px;
}
/* 画布高度跟随视口，保证横向/纵向滚动条都落在可视区域内 */
.fd { --fd-h: clamp(420px, calc(100vh - 260px), 900px); }
/* 全屏编辑：铺满整个视口，画布占满剩余高度，施展得开 */
.fd.is-fullscreen {
  --fd-h: calc(100vh - 64px);
  position: fixed; inset: 0; z-index: 2000; margin: 0;
  border-radius: 0; border: none; background: #fff;
}
.fd.is-fullscreen .fd-toolbar { padding: 12px 20px; }
.fd-body { display: grid; grid-template-columns: 218px minmax(0, 1fr) 250px; height: var(--fd-h); }
.fd-palette, .fd-inspector {
  padding: 14px 12px; background: #fafbfc; border-right: 1px solid var(--zk-border);
  height: var(--fd-h); overflow-y: auto;
}
.fd-inspector { border-right: none; border-left: 1px solid var(--zk-border); }
.fd-side-title { font-size: 13px; font-weight: 600; margin-bottom: 2px; }
.fd-side-tip { font-size: 11.5px; color: var(--zk-text-3); margin-bottom: 12px; }
.fd-palette-item {
  display: flex; align-items: center; gap: 9px; padding: 9px 8px; margin-bottom: 8px;
  border: 1px solid var(--zk-border); border-radius: 8px; background: #fff; cursor: grab;
  transition: box-shadow .15s, transform .15s;
}
.fd-palette-item:hover { box-shadow: 0 3px 12px rgba(0, 0, 0, .07); transform: translateY(-1px); }
.fd-palette-item:active { cursor: grabbing; }
.fd-palette-ico, .fd-node-ico {
  width: 28px; height: 28px; border-radius: 7px; flex: none;
  display: inline-flex; align-items: center; justify-content: center;
}
.fd-palette-meta { min-width: 0; flex: 1; display: flex; flex-direction: column; }
.fd-palette-meta b { font-size: 12.5px; font-weight: 600; }
.fd-palette-meta small { font-size: 10.5px; color: var(--zk-text-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.fd-palette-plus { color: #c4c9d4; font-size: 12px; }
.fd-palette-help { margin-top: 16px; padding-top: 12px; border-top: 1px dashed var(--zk-border); }
.fd-palette-help p { font-size: 11px; color: var(--zk-text-3); line-height: 1.7; margin: 0 0 4px; }

.fd-canvas-wrap { overflow: auto; height: var(--fd-h); background: #f8fafc; }
.fd-canvas {
  position: relative; width: 1600px; height: 900px;
  background-image: radial-gradient(#dbe2ea 1px, transparent 1px);
  background-size: 18px 18px;
}
.fd-edge-layer { position: absolute; inset: 0; overflow: visible; }
.fd-edge-line { fill: none; stroke-width: 2; }
.fd-edge-hit { fill: none; stroke: transparent; stroke-width: 14; cursor: pointer; }
.fd-edge.is-selected .fd-edge-line { stroke-width: 3; }
.fd-edge-label { font-size: 11px; fill: #64748b; }
.fd-edge-temp { fill: none; stroke: #4f7cff; stroke-width: 2; stroke-dasharray: 5 4; }
.fd-node {
  position: absolute; width: 180px; height: 86px; box-sizing: border-box;
  background: #fff; border: 1px solid var(--zk-border); border-left: 3px solid #4f7cff;
  border-radius: 9px; padding: 10px 11px; cursor: move; user-select: none;
  box-shadow: 0 2px 7px rgba(15, 23, 42, .06);
}
.fd-node:hover { box-shadow: 0 5px 16px rgba(15, 23, 42, .12); }
.fd-node.is-selected { outline: 2px solid rgba(79, 124, 255, .35); }
.fd-node-head { display: flex; align-items: center; gap: 7px; }
.fd-node-ico { width: 24px; height: 24px; border-radius: 6px; }
.fd-node-label { font-size: 12.5px; font-weight: 600; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.fd-node-del { color: #c4c9d4; padding: 2px; margin: 0; height: auto; }
.fd-node-del:hover { color: #ef4444; }
.fd-node-sum {
  margin-top: 8px; font-size: 11px; color: var(--zk-text-2); background: #f7f8fa;
  border-radius: 5px; padding: 5px 7px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
}
.fd-port {
  position: absolute; width: 12px; height: 12px; border-radius: 50%;
  background: #fff; border: 2px solid #94a3b8; z-index: 2;
}
/* 扩大命中区域，连线更容易吸附 */
.fd-port::after { content: ''; position: absolute; inset: -9px; border-radius: 50%; }
.fd-port-in { left: -7px; top: 37px; }
.fd-port-out { right: -7px; top: 37px; cursor: crosshair; border-color: #4f7cff; }
.fd-port-out:hover { transform: scale(1.35); }
.fd-port-true { top: 24px; border-color: #16a34a; }
.fd-port-false { top: 52px; border-color: #d97706; }

.fd-insp-head { display: flex; align-items: center; justify-content: space-between; margin: 10px 0 14px; }
.fd-insp-tag { font-size: 11px; padding: 3px 8px; border-radius: 9px; font-weight: 600; }
.fd-insp-head code { font-size: 10.5px; color: var(--zk-text-3); }
.fd-field { margin-bottom: 14px; }
.fd-field label { display: block; font-size: 11.5px; color: var(--zk-text-2); margin-bottom: 6px; font-weight: 600; }
.fd-full { width: 100%; }
.fd-code :deep(textarea) { font-family: ui-monospace, Consolas, monospace; font-size: 11px; }
.fd-hint { font-size: 11px; color: var(--zk-text-3); line-height: 1.75; background: #f7f8fa; padding: 8px 9px; border-radius: 6px; }
.fd-hint code { color: #285c88; }
.fd-err-text { display: block; font-size: 10.5px; color: #dc2626; margin-top: 4px; }
.fd-insp-del { margin-top: 8px; }
.fd-empty { color: var(--zk-text-3); text-align: center; padding: 60px 0; }
.fd-empty p { font-size: 11.5px; margin-top: 8px; }
.fd-edge-info { font-size: 12px; padding: 7px 9px; background: #f7f8fa; border-radius: 6px; }

.fd-run-head { display: flex; gap: 10px; align-items: flex-start; }
.fd-run-head .el-button { flex: none; }
.fd-run-body { margin-top: 14px; }
.fd-run-section-title { font-size: 12.5px; font-weight: 600; margin: 12px 0 8px; }
.fd-steps { max-height: 210px; overflow-y: auto; border: 1px solid var(--zk-border); border-radius: 8px; }
.fd-step { display: flex; gap: 10px; padding: 9px 12px; border-bottom: 1px solid #f1f5f9; }
.fd-step:last-child { border-bottom: none; }
.fd-step.is-error { background: #fef2f2; }
.fd-step-no {
  width: 20px; height: 20px; flex: none; border-radius: 50%; background: #eef4ff; color: #4f7cff;
  font-size: 11px; display: inline-flex; align-items: center; justify-content: center;
}
.fd-step.is-error .fd-step-no { background: #fee2e2; color: #dc2626; }
.fd-step-main { flex: 1; min-width: 0; }
.fd-step-top { display: flex; align-items: center; gap: 8px; font-size: 12.5px; }
.fd-step-ms { margin-left: auto; font-size: 11px; color: var(--zk-text-3); }
.fd-step-detail { font-size: 11.5px; color: var(--zk-text-2); margin-top: 4px; line-height: 1.6; word-break: break-all; }
.fd-answer {
  white-space: pre-wrap; font-size: 13px; line-height: 1.8; padding: 12px 14px;
  background: #f8fafc; border: 1px solid var(--zk-border); border-radius: 8px; max-height: 240px; overflow-y: auto;
}
.fd-cites { font-size: 11.5px; color: var(--zk-text-2); margin-top: 8px; }
.fd-run-foot { font-size: 11.5px; color: var(--zk-text-3); }

@media (max-width: 1180px) {
  .fd-body { grid-template-columns: 190px minmax(0, 1fr); height: auto; }
  .fd-palette, .fd-canvas-wrap { height: var(--fd-h); }
  .fd-inspector { grid-column: 1 / -1; border-left: none; border-top: 1px solid var(--zk-border); height: auto; max-height: 360px; }
}
</style>
