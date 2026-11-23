<template>
  <div class="orch-page">
    <!-- 页头 -->
    <div class="page-head">
      <div>
        <div class="page-head-label">RAG + Agent Workflow</div>
        <div class="page-head-title">智能体编排</div>
        <div class="page-head-sub">两种编排方式：表单配置控制在线问答链路；拖拽画布可自定义执行图并试运行。</div>
      </div>
      <div class="page-head-actions">
        <el-radio-group v-model="viewMode" size="small">
          <el-radio-button value="canvas">画布编排</el-radio-button>
          <el-radio-button value="form">表单配置</el-radio-button>
        </el-radio-group>
        <el-button :icon="Grid" @click="archVisible = true">七大架构</el-button>
        <el-button v-if="viewMode === 'form'" type="primary" :icon="Checked" :loading="saving" @click="save">保存编排</el-button>
      </div>
    </div>

    <FlowDesigner v-if="viewMode === 'canvas'" />

    <div v-else class="orch-grid">
      <!-- 左：执行流程图 -->
      <el-card shadow="never" class="flow-card">
        <template #header>
          <div class="flow-head">
            <span class="flow-title"><span class="flow-dot"></span> RAG + Agent 执行图</span>
            <span class="muted">单次调用 · 混合检索 · 可选工具扩展</span>
          </div>
        </template>

        <div class="flow-steps">
          <div class="flow-step">
            <div class="step-ico ico-blue"><el-icon :size="20"><ChatDotRound /></el-icon></div>
            <div class="step-meta">
              <div class="step-label">STEP 01</div>
              <div class="step-name">接收问题</div>
              <div class="step-desc">接收用户提问与上下文，组装对话历史</div>
            </div>
            <el-tag size="small" type="success" effect="plain">✓ 必需节点</el-tag>
          </div>

          <div class="flow-arrow">↓</div>

          <div class="flow-step" :class="{ 'step-off': !form.retrieval_enabled }">
            <div class="step-ico ico-green"><el-icon :size="20"><Search /></el-icon></div>
            <div class="step-meta">
              <div class="step-label">STEP 02</div>
              <div class="step-name">知识检索（RAG）</div>
              <div class="step-desc">从规范条文与上传资料中召回 Top-{{ form.top_k }} 相关片段</div>
            </div>
            <el-switch v-model="form.retrieval_enabled" active-text="开启" />
          </div>

          <div class="flow-arrow">↓</div>

          <div class="flow-step">
            <div class="step-ico ico-orange"><el-icon :size="20"><MagicStick /></el-icon></div>
            <div class="step-meta">
              <div class="step-label">STEP 03</div>
              <div class="step-name">组建回答</div>
              <div class="step-desc">结合检索结果生成答案，标注条文出处</div>
            </div>
            <el-tag size="small" type="success" effect="plain">✓ 必需节点</el-tag>
          </div>
        </div>

        <div class="flow-note">
          <el-icon><InfoFilled /></el-icon>
          当前链路：接收问题 → {{ form.retrieval_enabled ? `知识检索（Top-${form.top_k}）→ ` : '' }}大模型组回答{{ form.retrieval_enabled ? '，引用可回溯原文' : '（检索已关闭，模型凭自身知识作答）' }}。
          智能体模式下模型还可在回答前自主调用知识检索与业务查询工具。
        </div>
      </el-card>

      <!-- 右：流程配置 -->
      <el-card shadow="never" class="conf-card">
        <template #header>
          <div class="flow-head">
            <span class="flow-title">流程配置</span>
            <el-icon class="muted"><Setting /></el-icon>
          </div>
        </template>

        <div class="conf-form">
          <div class="conf-label">智能体名称</div>
          <el-input v-model="form.agent_name" maxlength="50" placeholder="智矿云学习助手" />

          <div class="conf-label">系统提示词</div>
          <el-input
            v-model="form.system_prompt"
            type="textarea"
            :rows="8"
            maxlength="4000"
            show-word-limit
            placeholder="留空使用内置提示词；自定义后智能体模式仍会强制附加工具调用契约"
          />
          <div class="conf-tip">定义角色、回答风格与引用规则</div>

          <div class="conf-label">模型温度 <span class="conf-val">{{ form.temperature.toFixed(2) }}</span></div>
          <el-slider v-model="form.temperature" :min="0" :max="1" :step="0.05" />
          <div class="conf-tip"><span>严谨稳定</span><span>发散灵活</span></div>

          <div class="conf-label">知识检索召回条数（K）</div>
          <el-slider v-model="form.top_k" :min="1" :max="10" :step="1" show-stops />
          <div class="conf-tip">检索片段越多上下文越全，耗时略增</div>
        </div>
      </el-card>
    </div>

    <!-- 七大智能体架构：选型对照（点击页头按钮弹窗显示，不参与执行） -->
    <el-dialog v-model="archVisible" title="七大智能体架构 · 选型对照" width="1080px" class="arch-dialog" append-to-body>
      <div class="arch-summary">
        <div class="arch-stat stat-done"><b>3</b><span>已落地</span></div>
        <div class="arch-stat stat-part"><b>3</b><span>部分借鉴</span></div>
        <div class="arch-stat stat-none"><b>1</b><span>未采用</span></div>
        <div class="arch-summary-text">
          本项目主链路采用 <strong>ReAct</strong>（模型自主选工具 + 多步回灌），扩展能力采用
          <strong>Orchestrator + Workers</strong> 与 <strong>Blackboard</strong>；
          图工作流仅借鉴「拖拽建图 + 拓扑执行」，不堆叠循环、审批等重型语义。
        </div>
      </div>

      <div class="arch-grid">
        <div
          v-for="a in ARCHITECTURES"
          :key="a.key"
          class="arch-item"
          :class="[`state-${a.state}`, { 'is-active': activeArch === a.key }]"
          @click="activeArch = a.key"
        >
          <div class="arch-item-top">
            <span class="arch-no">{{ a.no }}</span>
            <span class="arch-state" :class="`tag-${a.state}`">{{ a.stateText }}</span>
          </div>
          <div class="arch-name">{{ a.name }}</div>
          <div class="arch-en">{{ a.en }}</div>
          <div class="arch-flow">{{ a.flow }}</div>
          <div class="arch-desc">{{ a.desc }}</div>
          <div class="arch-use">适用：{{ a.use }}</div>
        </div>
      </div>

      <div v-if="activeDetail" class="arch-detail">
        <div class="arch-detail-title">
          <span class="arch-detail-no">{{ activeDetail.no }}</span>
          {{ activeDetail.name }} · 本项目对应关系
        </div>
        <div class="arch-detail-row"><span class="arch-detail-label">落地情况</span><span>{{ activeDetail.project }}</span></div>
        <div class="arch-detail-row"><span class="arch-detail-label">代码证据</span><code>{{ activeDetail.evidence }}</code></div>
        <div class="arch-detail-row"><span class="arch-detail-label">选型理由</span><span>{{ activeDetail.why }}</span></div>
      </div>

      <div class="arch-note">
        <el-icon><InfoFilled /></el-icon>
        <span>
          说明：「画布编排」是可拖拽、可连线、可保存并<strong>真实执行</strong>的 DAG 编辑器；「表单配置」继续控制在线问答与智能体问答的全局参数。
          真正由模型自主决定调用顺序的是「智能体问答」页（ReAct），多角色协同在「多智能体协同研判」页。
          本页图引擎只覆盖顺序与分支，不含循环/检查点/人工审批，故图工作流架构仍记为部分借鉴。
        </span>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { ChatDotRound, Search, MagicStick, Setting, InfoFilled, Checked, Grid } from '@element-plus/icons-vue'
import { getAgentSettings, updateAgentSettings } from '@/api'
import FlowDesigner from '@/components/FlowDesigner.vue'

const viewMode = ref('canvas')

// 七大经典智能体架构（按复杂度递增）。仅用于选型讲解与答辩对照，不参与执行。
// state: done=本项目已落地 / part=部分借鉴 / none=未采用
const ARCHITECTURES = [
  {
    key: 'single', no: '01', en: 'Single Agent', name: '单智能体',
    flow: '用户 → LLM + 工具 → 回答',
    desc: '一个模型、一条上下文、少量工具，循环处理输入，不做任务拆分与角色交接。',
    use: '任务边界清晰、工具少、无需交接',
    state: 'none', stateText: '未单独采用',
    project: '固定顺序的问答归在在线 RAG 链路里，不包装成 Agent；项目直接从 ReAct 起步。',
    evidence: 'routers/agent_online.py（固定 RAG 问答链路）',
    why: '单智能体体现不出 A-02「模型自主选工具」和 A-03「有依赖的多步调用」，覆盖评分项不足。',
  },
  {
    key: 'react', no: '02', en: 'ReAct（Reason + Act）', name: '推理 - 行动循环',
    flow: 'Thought → Action → Observation → Thought → …',
    desc: '模型边推理边调工具，工具真实结果回灌同一条 messages 链，再决定下一步。',
    use: '查什么、查几步无法预先写死的开放性任务',
    state: 'done', stateText: '已落地 · 主链路',
    project: '6 个只读工具 + tool_choice="auto" + role=tool 回灌，最多 5 轮 / 180s，SSE 实时推工具决策。',
    evidence: 'routers/agent_agent.py、core/tools.py',
    why: '最贴合 A-01~A-06：调用顺序由模型输出决定，代码只负责执行、参数校验、熔断与落库。',
  },
  {
    key: 'plan', no: '03', en: 'Plan & Execute', name: '规划 - 执行分离',
    flow: 'Planner 出计划 → Executor 逐步执行 → 回写修订',
    desc: '先由规划器拆出完整步骤清单，执行器按清单执行，必要时把新信息回灌修订计划。',
    use: '步骤可预先枚举、需要显式计划与进度跟踪的复杂任务',
    state: 'part', stateText: '部分借鉴',
    project: '多智能体的协调 Agent 由模型产出 JSON 派发计划（任务 + depends_on 依赖），但子 Agent 各自仍可自主调工具，不是无脑 Executor。',
    evidence: 'services/multi_agent.py：COORDINATOR_PROMPT / parse_plan / default_plan',
    why: '完全预生成计划会削弱「根据真实工具结果动态调整」的能力，与 A-03 冲突，故只借鉴计划环节。',
  },
  {
    key: 'orch', no: '04', en: 'Orchestrator + Workers', name: '协调者 - 专业工人',
    flow: '协调 Agent → [数据员 ∥ 气象员] → 规程员 → 审核员',
    desc: '一个协调者拆任务，多个专业子 Agent 各有独立 system prompt、messages 链与专属工具，最后汇总。',
    use: '一个任务跨多类数据源、需要不同知识与权限边界',
    state: 'done', stateText: '已落地 · 扩展',
    project: '5 个角色：协调 / 安全生产数据员 / 外部气象员 / 规程检索员 / 审核汇总；两批执行、并行子 Agent、父子运行记录。',
    evidence: 'services/multi_agent.py、models/multi_agent_run.py、/multi-agent',
    why: '解决上下文与责任边界：规程、业务库、外部气象的提示词和容错要求差异大，塞进一个 prompt 会互相干扰。',
  },
  {
    key: 'router', no: '05', en: 'Router + Skills', name: '路由 - 技能',
    flow: '输入 → Router 分类 → Skill A / B / C → 输出',
    desc: '先用分类步骤判断任务类型，再分发给专门提示词或技能模块，共享同一个 Agent 上下文。',
    use: '任务类别界限清晰、可共享上下文的问答分流',
    state: 'part', stateText: '部分借鉴',
    project: '没有独立的路由模型；由 tool_choice="auto" 在 6 个工具 schema 里动态选择，效果等价于「按任务选能力」。',
    evidence: 'core/tools.py：TOOL_SCHEMAS；agent_agent.py：tool_choice="auto"',
    why: '再加一层分类模型会多一次调用耗时，硬编码分类规则反而违背「模型自主决策」。',
  },
  {
    key: 'blackboard', no: '06', en: 'Blackboard', name: '共享黑板',
    flow: 'Agent A / B / C ⇄ 共享事实板 ⇄ 控制器按依赖调度',
    desc: '多个 Agent 不直接互发消息，而是读写同一份共享状态，由控制器按依赖激活下一步。',
    use: '多角色基于彼此中间结果协作、需要依赖顺序的复杂研判',
    state: 'done', stateText: '已落地 · 扩展',
    project: 'blackboard 共享事实板 + depends_on：规程员读取数据员查到的真实报警后改写检索词，审核员读全部事实做失败与引用裁决。',
    evidence: 'services/multi_agent.py：blackboard / depends_on；t_multi_agent_step.parent_step_id',
    why: '这是本项目「Agent 间消息传递」的具体实现，也是 A-03 多步依赖在多角色场景下的延伸。',
  },
  {
    key: 'graph', no: '07', en: 'Graph / Workflow Engine', name: '图工作流引擎',
    flow: 'Start → 节点 A → 条件分支 → [B ∥ C] → 检查点 → End',
    desc: '用节点与边建模执行，支持条件分支、并行、循环、重试、检查点与人工审批门。',
    use: '需要回滚、审计、人工介入的企业级或强合规流程',
    state: 'part', stateText: '部分借鉴 · 可视化编排',
    project: '本页「画布编排」可拖拽 6 类节点、连线成 DAG，按拓扑序真实执行并回显逐步轨迹，支持 true/false 条件分支；但没有循环、检查点与人工审批门。',
    evidence: 'components/FlowDesigner.vue、routers/agent_flow.py（validate_graph / run_flow）',
    why: '满足可视化拖拽编排诉求且保持轻量：只实现顺序/分支与步骤回放，不引入完整状态机与运维平台。',
  },
]

const form = reactive({
  agent_name: '智矿云学习助手',
  system_prompt: '',
  temperature: 0.3,
  retrieval_enabled: true,
  top_k: 3,
})
const saving = ref(false)
const activeArch = ref('react')
const activeDetail = computed(() => ARCHITECTURES.find((a) => a.key === activeArch.value) || null)
const archVisible = ref(false)

onMounted(async () => {
  try {
    const res = await getAgentSettings()
    const d = res.data || {}
    form.agent_name = d.agent_name || '智矿云学习助手'
    form.system_prompt = d.system_prompt || ''
    form.temperature = Number(d.temperature ?? 0.3)
    form.retrieval_enabled = d.retrieval_enabled !== false
    form.top_k = Number(d.top_k ?? 3)
  } catch (err) { /* 使用默认配置 */ }
})

async function save() {
  saving.value = true
  try {
    const res = await updateAgentSettings({ ...form })
    ElMessage.success(res.message || '编排配置已保存，对在线问答与智能体即时生效')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.orch-page { max-width: 1200px; margin: 0 auto; }
.orch-grid {
  display: grid;
  grid-template-columns: 1.5fr 1fr;
  gap: 16px;
  align-items: start;
}
@media (max-width: 960px) { .orch-grid { grid-template-columns: 1fr; } }

.flow-head { display: flex; align-items: center; gap: 10px; }
.flow-title { font-size: 15px; font-weight: 600; display: inline-flex; align-items: center; gap: 8px; }
.flow-dot { width: 8px; height: 8px; border-radius: 50%; background: #22c55e; }

.flow-steps { display: flex; flex-direction: column; padding: 6px 4px; }
.flow-step {
  display: flex;
  align-items: center;
  gap: 14px;
  border: 1px solid var(--zk-border);
  border-radius: 10px;
  padding: 14px 16px;
  background: #fff;
  transition: opacity .2s;
}
.flow-step.step-off { opacity: .5; }
.flow-arrow { text-align: center; color: #c4c9d4; padding: 2px 0; }
.step-ico {
  width: 42px;
  height: 42px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.ico-blue { background: #eef4ff; color: #4f7cff; }
.ico-green { background: #e8f8ef; color: #16a34a; }
.ico-orange { background: #fff4e6; color: #f59e0b; }
.step-meta { flex: 1; min-width: 0; }
.step-label { font-size: 10.5px; letter-spacing: 1px; color: var(--zk-text-3); }
.step-name { font-size: 14.5px; font-weight: 600; margin: 2px 0; }
.step-desc { font-size: 12px; color: var(--zk-text-2); }
.flow-note {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  margin-top: 14px;
  padding: 10px 12px;
  background: #fafafa;
  border: 1px dashed var(--zk-border);
  border-radius: 8px;
  font-size: 12px;
  color: var(--zk-text-2);
  line-height: 1.7;
}

.conf-form { display: flex; flex-direction: column; }
.conf-label { font-size: 13px; font-weight: 600; margin: 14px 0 8px; }
.conf-label:first-child { margin-top: 0; }
.conf-val { color: #285c88; float: right; }
.conf-tip { display: flex; justify-content: space-between; font-size: 11.5px; color: var(--zk-text-3); margin-top: 4px; }
.muted { color: var(--zk-text-3); font-size: 12px; }

/* ===== 七大智能体架构 · 选型对照 ===== */
.page-head-actions { display: flex; align-items: center; gap: 8px; }
.arch-dialog :deep(.el-dialog__body) { max-height: 70vh; overflow-y: auto; padding-top: 8px; }
.arch-dot { width: 8px; height: 8px; border-radius: 50%; background: #7c3aed; }
.arch-summary {
  display: flex; align-items: center; gap: 16px; flex-wrap: wrap;
  padding: 2px 0 16px; border-bottom: 1px dashed var(--zk-border);
}
.arch-stat {
  display: flex; flex-direction: column; align-items: center; min-width: 68px;
  padding: 8px 12px; border-radius: 8px;
}
.arch-stat b { font-size: 22px; line-height: 1.15; }
.arch-stat span { font-size: 11.5px; margin-top: 2px; }
.stat-done { background: #e8f8ef; color: #16a34a; }
.stat-part { background: #eef4ff; color: #4f7cff; }
.stat-none { background: #f4f4f5; color: #909399; }
.arch-summary-text { flex: 1; min-width: 280px; font-size: 12.5px; line-height: 1.8; color: var(--zk-text-2); }
.arch-summary-text strong { color: #303133; }
.arch-grid {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
  gap: 12px; margin-top: 16px;
}
.arch-item {
  display: flex; flex-direction: column; cursor: pointer;
  border: 1px solid var(--zk-border); border-left-width: 3px; border-radius: 10px;
  padding: 14px; background: #fff; transition: box-shadow .18s, transform .18s;
}
.arch-item:hover { box-shadow: 0 4px 14px rgba(0, 0, 0, .07); transform: translateY(-1px); }
.arch-item.is-active { border-color: #4f7cff; box-shadow: 0 0 0 2px rgba(79, 124, 255, .12); }
.arch-item.state-done { border-left-color: #16a34a; }
.arch-item.state-part { border-left-color: #4f7cff; }
.arch-item.state-none { border-left-color: #c4c9d4; }
.arch-item-top { display: flex; align-items: center; justify-content: space-between; }
.arch-no { font-size: 12px; color: var(--zk-text-3); letter-spacing: 1px; }
.arch-state { font-size: 11px; padding: 2px 8px; border-radius: 10px; white-space: nowrap; }
.tag-done { background: #e8f8ef; color: #16a34a; }
.tag-part { background: #eef4ff; color: #4f7cff; }
.tag-none { background: #f4f4f5; color: #909399; }
.arch-name { font-size: 15px; font-weight: 600; margin-top: 10px; }
.arch-en { font-size: 11.5px; color: var(--zk-text-3); margin-top: 2px; }
.arch-flow {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11.5px; line-height: 1.6; background: #f7f8fa; color: #285c88;
  border-radius: 6px; padding: 8px 10px; margin: 10px 0; word-break: break-all;
}
.arch-desc { font-size: 12px; color: var(--zk-text-2); line-height: 1.7; flex: 1; }
.arch-use { font-size: 11.5px; color: var(--zk-text-3); margin-top: 8px; line-height: 1.6; }
.arch-detail {
  margin-top: 16px; padding: 14px 16px;
  border: 1px solid #d9e6ff; background: #f8faff; border-radius: 10px;
}
.arch-detail-title { display: flex; align-items: center; gap: 8px; font-size: 14px; font-weight: 600; margin-bottom: 8px; }
.arch-detail-no { font-size: 11px; color: #4f7cff; background: #eef4ff; padding: 1px 7px; border-radius: 8px; }
.arch-detail-row { display: flex; gap: 10px; font-size: 12.5px; line-height: 1.85; margin-top: 4px; }
.arch-detail-label { flex: none; width: 64px; color: var(--zk-text-3); }
.arch-detail-row code {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 11.5px; background: #eef4ff; color: #285c88;
  padding: 1px 6px; border-radius: 4px; word-break: break-all;
}
.arch-note {
  display: flex; gap: 8px; align-items: flex-start; margin-top: 14px;
  padding: 10px 12px; background: #fafafa; border: 1px dashed var(--zk-border);
  border-radius: 8px; font-size: 12px; color: var(--zk-text-2); line-height: 1.8;
}
@media (max-width: 960px) { .arch-summary-text { min-width: 100%; } }
</style>
