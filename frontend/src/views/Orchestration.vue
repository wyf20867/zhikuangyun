<template>
  <div class="orch-page">
    <!-- 页头 -->
    <div class="page-head">
      <div>
        <div class="page-head-label">RAG + Agent Workflow</div>
        <div class="page-head-title">智能体编排</div>
        <div class="page-head-sub">控制问答流程节点与执行链：知识检索节点可开关，提示词与温度实时生效。</div>
      </div>
      <el-button type="primary" :icon="Checked" :loading="saving" @click="save">保存编排</el-button>
    </div>

    <div class="orch-grid">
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
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { ChatDotRound, Search, MagicStick, Setting, InfoFilled, Checked } from '@element-plus/icons-vue'
import { getAgentSettings, updateAgentSettings } from '@/api'

const form = reactive({
  agent_name: '智矿云学习助手',
  system_prompt: '',
  temperature: 0.3,
  retrieval_enabled: true,
  top_k: 3,
})
const saving = ref(false)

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
</style>
