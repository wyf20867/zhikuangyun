<template>
  <div class="page-container logs-page" :class="{ 'is-embedded': embedded }">
    <div v-if="!embedded" class="page-title">
      <el-icon><Tickets /></el-icon>
      <span>操作日志</span>
      <el-tag size="small" type="info" effect="plain">自动生成 · 只增不改</el-tag>
    </div>

    <el-alert type="info" :closable="false" show-icon class="hint">
      系统自动记录登录与全部写操作（含失败请求），保存操作人、时间、动作、对象与来源 IP；查询类 GET 请求不记录，避免噪音。
    </el-alert>

    <div class="filter-bar">
      <el-autocomplete
        v-model="query.keyword"
        :fetch-suggestions="fetchSuggestions"
        placeholder="搜索 / 选择：内容、对象、账号"
        clearable
        trigger-on-focus
        highlight-first-item
        style="width: 280px"
        @select="onSuggestSelect"
        @clear="onSearch"
        @keyup.enter="onKeywordEnter"
      >
        <template #default="{ item }">
          <div class="suggest-item">
            <span class="suggest-value">{{ item.value }}</span>
            <span class="suggest-meta">
              {{ item.type }}<template v-if="item.count"> · {{ item.count }} 条</template>
            </span>
          </div>
        </template>
      </el-autocomplete>
      <el-select v-model="query.action" placeholder="全部动作" clearable filterable style="width: 160px">
        <el-option
          v-for="a in actionOptions"
          :key="a.value"
          :label="`${a.label}（${a.count}）`"
          :value="a.value"
        />
      </el-select>
      <el-select v-model="query.result" placeholder="全部结果" clearable style="width: 120px">
        <el-option label="成功" value="success" />
        <el-option label="失败" value="fail" />
      </el-select>
      <el-date-picker
        v-model="dateRange"
        type="datetimerange"
        range-separator="至"
        start-placeholder="开始时间"
        end-placeholder="结束时间"
        value-format="YYYY-MM-DD HH:mm:ss"
        style="width: 300px"
      />
      <el-button type="primary" :icon="Search" @click="onSearch">查询</el-button>
      <el-button :icon="Refresh" @click="resetQuery">重置</el-button>
    </div>

    <!-- 所有列只用 min-width，按容器宽度自适应，避免横向滚动；次要信息下移为副行 -->
    <el-table v-loading="loading" :data="list" size="small" stripe border empty-text="暂无操作日志" style="width: 100%">
      <el-table-column type="expand">
        <template #default="{ row }">
          <div class="log-detail">
            <p><b>接口：</b>{{ row.method }} {{ row.path }}</p>
            <p><b>请求参数：</b>{{ row.detail || '无' }}</p>
            <p v-if="row.error"><b>失败原因：</b>{{ row.error }}</p>
            <p><b>模块 / 对象：</b>{{ row.module }} / {{ row.target || '—' }}</p>
            <p><b>来源 IP / 耗时：</b>{{ row.ip }} / {{ row.latency_ms }} ms</p>
            <p><b>状态码：</b>{{ row.status_code }} &nbsp; <b>链路 ID：</b>{{ row.trace_id }}</p>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="created_at" label="时间" min-width="140" />
      <el-table-column label="操作人" min-width="100">
        <template #default="{ row }">
          <div class="cell-main">{{ row.real_name || row.username || '匿名' }}</div>
          <div class="cell-sub">
            {{ row.username }}<span v-if="row.role"> · {{ roleText(row.role) }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="操作内容" min-width="180">
        <template #default="{ row }">
          <div class="cell-main" :title="row.description">{{ row.description }}</div>
          <div class="cell-sub" :title="`${row.module} · ${row.target || '—'} · ${row.ip} · ${row.latency_ms} ms`">
            {{ row.module }}<span v-if="row.target"> · {{ row.target }}</span> · {{ row.ip }} · {{ row.latency_ms }} ms
          </div>
        </template>
      </el-table-column>
      <el-table-column label="结果" min-width="72" align="center">
        <template #default="{ row }">
          <el-tag :type="row.result === 'success' ? 'success' : 'danger'" size="small" effect="plain">
            {{ row.result === 'success' ? '成功' : '失败' }}
          </el-tag>
        </template>
      </el-table-column>
    </el-table>

    <div class="pager">
      <el-pagination
        v-model:current-page="query.page"
        v-model:page-size="query.page_size"
        :total="total"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        background
        @size-change="onSearch"
        @current-change="loadLogs"
      />
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, watch, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { Search, Refresh } from '@element-plus/icons-vue'
import { operationLogs, operationLogActions, operationLogSuggest, getMe } from '@/api'

// 嵌入系统管理页的「操作日志」Tab 时，隐藏独立页面标题与外层留白
defineProps({ embedded: { type: Boolean, default: false } })

const router = useRouter()
const loading = ref(false)
const list = ref([])
const total = ref(0)
const actionOptions = ref([])
const dateRange = ref([])
// 搜索框候选池：来自后端 /logs/suggest 的真实日志值，按出现次数排序
const suggestions = ref([])

const query = reactive({
  page: 1,
  page_size: 10,
  keyword: '',
  action: '',
  result: '',
  start: '',
  end: '',
})

const roleMap = {
  admin: '管理员',
  safety: '安全员',
  dispatcher: '调度员',
  maintainer: '维护员',
}
const roleText = (role) => roleMap[role] || role

watch(dateRange, (value) => {
  query.start = value?.[0] || ''
  query.end = value?.[1] || ''
})

async function loadLogs() {
  loading.value = true
  try {
    const res = await operationLogs(query)
    list.value = res.data?.list || []
    total.value = res.data?.total || 0
  } finally {
    loading.value = false
  }
}

async function loadActions() {
  try {
    const res = await operationLogActions()
    actionOptions.value = res.data || []
  } catch {
    actionOptions.value = []
  }
}

async function loadSuggestions() {
  try {
    const res = await operationLogSuggest()
    suggestions.value = res.data || []
  } catch {
    // 候选接口不可用时退化为纯手输搜索，不影响主流程
    suggestions.value = []
  }
}

// 输入即模糊匹配（本地过滤已缓存的真实候选）；聚焦时展示高频值供直接选择
function fetchSuggestions(queryString, cb) {
  const text = (queryString || '').trim()
  const q = text.toLowerCase()
  const pool = suggestions.value
  // 聚焦未输入时按「可读性」排：先看业务语义，再看出现次数，避免满屏账号与接口路径
  const typeOrder = ['操作内容', '对象', '模块', '操作人', '账号', '接口']
  const featured = [...pool].sort(
    (a, b) => typeOrder.indexOf(a.type) - typeOrder.indexOf(b.type) || b.count - a.count,
  )
  const matched = (q
    ? pool.filter((s) => s.value.toLowerCase().includes(q))
    : featured.slice(0, 12)
  ).slice(0, 12).map((s) => ({ ...s }))
  // 允许输入候选之外的内容：提供一条「直接搜索」项，选中同样触发查询
  if (q && !pool.some((s) => s.value.toLowerCase() === q)) {
    matched.unshift({ value: text, type: '直接搜索', count: null, custom: true })
  }
  cb(matched)
}

// 选中建议后立即查询；用时间戳避免「回车选中」与 keyup.enter 重复发两次请求
let lastSuggestSelect = 0
function onSuggestSelect(item) {
  lastSuggestSelect = Date.now()
  query.keyword = item.value
  onSearch()
}
function onKeywordEnter() {
  if (Date.now() - lastSuggestSelect < 200) return
  onSearch()
}

function onSearch() {
  query.page = 1
  loadLogs()
}

function resetQuery() {
  Object.assign(query, {
    page: 1, page_size: 10, keyword: '', action: '', result: '', start: '', end: '',
  })
  dateRange.value = []
  loadLogs()
}

onMounted(async () => {
  // 前端角色存于 localStorage，可能被篡改；以服务端 /auth/me 为准做最后一道兜底
  try {
    const res = await getMe()
    if (res.data?.role !== 'admin') {
      router.replace('/dashboard')
      return
    }
  } catch {
    // 401/网络异常由请求拦截器统一处理，继续请求时后端仍会返回 403
  }
  loadLogs()
  loadActions()
  loadSuggestions()
})
</script>

<style scoped>
.logs-page {
  padding: 0;
}

.logs-page.is-embedded {
  padding: 0;
}

.page-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 20px;
  font-weight: 600;
  margin-bottom: 12px;
}

.hint {
  margin-bottom: 14px;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

.cell-main {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cell-sub {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #909399;
  font-size: 12px;
  line-height: 1.5;
}

/* 自动补全候选：左值右类型，长文本省略不撑破下拉 */
.suggest-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.suggest-value {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.suggest-meta {
  flex: none;
  color: #909399;
  font-size: 12px;
}

.log-detail {
  padding: 6px 18px;
  color: #606266;
  font-size: 13px;
}

.log-detail p {
  margin: 4px 0;
  word-break: break-all;
}


/* === 甘谷风格视觉升级（统一注入） === */
.page-title {
  position: relative; padding-left: 12px; font-size: 21px; font-weight: 700;
  color: var(--zk-navy); letter-spacing: .3px; margin-bottom: 18px;
}
.page-title::before {
  content: ''; position: absolute; left: 0; top: 50%; transform: translateY(-50%);
  width: 4px; height: 20px; border-radius: 2px; background: var(--zk-accent);
}
.page-title .el-icon { color: var(--zk-accent); }
.filter-bar {
  background: #fff; border: 1px solid var(--zk-line); border-radius: 12px;
  padding: 14px 16px; margin-bottom: 16px; box-shadow: var(--zk-shadow-1);
}
.filter-label { font-weight: 500; color: var(--zk-text-2); }
.card-header { padding-bottom: 12px; margin-bottom: 4px; border-bottom: 1px solid #f0f2f5; }
.card-header span { font-weight: 600; color: var(--zk-navy); }
.card-header .el-icon { color: var(--zk-accent); }
.pager { margin-top: 16px; }

.hint { border-radius: 10px; }

</style>
