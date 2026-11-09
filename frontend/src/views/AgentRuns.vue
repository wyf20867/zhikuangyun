<template>
  <div class="page-container runs-page">
    <div class="page-title">
      <el-icon><Tickets /></el-icon>
      <span>智能体运行记录</span>
      <el-tag size="small" type="info" effect="plain">A-07 运行可观察性</el-tag>
    </div>

    <el-alert type="info" :closable="false" show-icon class="hint">
      每次智能体问答都会留痕：工具名、脱敏参数、执行状态、结果摘要、耗时与终止原因。
      普通用户仅能查看本人记录，管理员可查看全部；失败、超时、达到轮数上限都不会被标成成功。
    </el-alert>

    <div class="filter-bar">
      <el-select v-model="query.status" placeholder="全部状态" clearable style="width: 170px" @change="applyFilter">
        <el-option label="成功完成" value="success" />
        <el-option label="达到轮数上限" value="max_rounds" />
        <el-option label="执行超时" value="timeout" />
        <el-option label="执行失败" value="failed" />
      </el-select>
      <el-select v-model="query.limit" style="width: 140px" @change="loadRuns">
        <el-option label="最近 20 条" :value="20" />
        <el-option label="最近 50 条" :value="50" />
        <el-option label="最近 100 条" :value="100" />
      </el-select>
      <el-button type="primary" :icon="Refresh" @click="loadRuns">刷新</el-button>
      <span class="muted">本地状态筛选 · 共 {{ total }} 条记录</span>
    </div>

    <el-table v-loading="loading" :data="shown" stripe border empty-text="暂无运行记录">
      <el-table-column type="expand">
        <template #default="{ row }">
          <div class="run-detail">
            <p><b>用户问题：</b>{{ row.question }}</p>
            <p v-if="row.answer"><b>最终回答：</b>{{ row.answer }}</p>
            <p v-if="row.error_message"><b>失败原因：</b>{{ row.error_message }}</p>
            <p><b>终止原因：</b>{{ reasonText(row.termination_reason) }}</p>
            <template v-if="row.tool_trace && row.tool_trace.length">
              <b>工具调用链（参数已脱敏）</b>
              <el-table :data="row.tool_trace" size="small" border class="trace-table">
                <el-table-column prop="round" label="轮次" width="70" />
                <el-table-column prop="name" label="工具" width="180" />
                <el-table-column label="参数" min-width="180">
                  <template #default="{ row: t }">{{ JSON.stringify(t.args || {}) }}</template>
                </el-table-column>
                <el-table-column label="状态" width="80" align="center">
                  <template #default="{ row: t }">
                    <el-tag :type="t.ok ? 'success' : 'danger'" size="small" effect="plain">
                      {{ t.ok ? '成功' : '失败' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="耗时" width="90" align="right">
                  <template #default="{ row: t }">{{ t.cost_ms ?? '-' }} ms</template>
                </el-table-column>
                <el-table-column label="结果摘要 / 错误" min-width="240" show-overflow-tooltip>
                  <template #default="{ row: t }">{{ t.ok ? t.result_brief : (t.error || t.result_brief) }}</template>
                </el-table-column>
              </el-table>
            </template>
            <p v-else class="muted">本次未调用工具（模型判断信息已足够）。</p>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="created_at" label="时间" width="170" />
      <el-table-column prop="question" label="问题" min-width="220" show-overflow-tooltip />
      <el-table-column label="状态" width="120" align="center">
        <template #default="{ row }">
          <el-tag :type="statusMeta(row.status).type" size="small" effect="plain">
            {{ statusMeta(row.status).label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="终止原因" width="140">
        <template #default="{ row }">{{ reasonText(row.termination_reason) }}</template>
      </el-table-column>
      <el-table-column label="工具调用" width="130" align="center">
        <template #default="{ row }">{{ row.tool_calls ?? 0 }} 次 / {{ row.tool_rounds ?? 0 }} 轮</template>
      </el-table-column>
      <el-table-column label="耗时" width="100" align="right">
        <template #default="{ row }">{{ row.elapsed_ms ?? 0 }} ms</template>
      </el-table-column>
    </el-table>

    <div class="pager">
      <span class="muted">显示 {{ shown.length }} / {{ total }} 条（按时间倒序）</span>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { agentRuns } from '@/api'

const loading = ref(false)
const rows = ref([])
const total = ref(0)
const query = reactive({ status: '', limit: 20 })

const STATUS = {
  success: { label: '成功完成', type: 'success' },
  max_rounds: { label: '达到轮数上限', type: 'warning' },
  timeout: { label: '执行超时', type: 'danger' },
  failed: { label: '执行失败', type: 'danger' },
}
const REASON = {
  model_done: '模型判断信息已足够',
  max_rounds: '达到最大工具轮数',
  timeout: '总执行时间超限',
  exception: '执行异常终止',
  client_abort: '用户中止生成',
}

function statusMeta(status) {
  return STATUS[status] || { label: status || '未知', type: 'info' }
}
function reasonText(reason) {
  return REASON[reason] || reason || '未知'
}

const shown = computed(() =>
  query.status ? rows.value.filter((r) => r.status === query.status) : rows.value,
)
function applyFilter() {
  // 状态筛选在前端完成；后端只提供按用户隔离的最近 N 条
}

async function loadRuns() {
  loading.value = true
  try {
    const res = await agentRuns({ limit: query.limit })
    rows.value = res.data?.list || []
    total.value = res.data?.total ?? rows.value.length
  } finally {
    loading.value = false
  }
}

onMounted(loadRuns)
</script>

<style scoped>
.hint { margin-bottom: 14px; }
.filter-bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
.pager { display: flex; justify-content: flex-end; margin-top: 12px; }
.run-detail { padding: 8px 16px 14px; line-height: 1.7; }
.run-detail p { margin: 4px 0; }
.trace-table { margin-top: 8px; }
</style>
