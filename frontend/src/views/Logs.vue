<template>
  <div class="page-container logs-page">
    <div class="page-title">
      <el-icon><Tickets /></el-icon>
      <span>操作日志</span>
      <el-tag size="small" type="info" effect="plain">自动生成 · 只增不改</el-tag>
    </div>

    <el-alert type="info" :closable="false" show-icon class="hint">
      系统自动记录登录与全部写操作（含失败请求），保存操作人、时间、动作、对象与来源 IP；查询类 GET 请求不记录，避免噪音。
    </el-alert>

    <div class="filter-bar">
      <el-input
        v-model="query.keyword"
        placeholder="搜索操作内容 / 对象 / 账号"
        clearable
        style="width: 240px"
        @keyup.enter="onSearch"
      />
      <el-select v-model="query.action" placeholder="全部动作" clearable filterable style="width: 170px">
        <el-option
          v-for="a in actionOptions"
          :key="a.value"
          :label="`${a.label}（${a.count}）`"
          :value="a.value"
        />
      </el-select>
      <el-select v-model="query.result" placeholder="全部结果" clearable style="width: 130px">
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
        style="width: 340px"
      />
      <el-button type="primary" :icon="Search" @click="onSearch">查询</el-button>
      <el-button :icon="Refresh" @click="resetQuery">重置</el-button>
    </div>

    <el-table v-loading="loading" :data="list" stripe border empty-text="暂无操作日志">
      <el-table-column type="expand">
        <template #default="{ row }">
          <div class="log-detail">
            <p><b>接口：</b>{{ row.method }} {{ row.path }}</p>
            <p><b>请求参数：</b>{{ row.detail || '无' }}</p>
            <p v-if="row.error"><b>失败原因：</b>{{ row.error }}</p>
            <p><b>状态码：</b>{{ row.status_code }} &nbsp; <b>链路 ID：</b>{{ row.trace_id }}</p>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="created_at" label="时间" width="170" />
      <el-table-column label="操作人" min-width="150">
        <template #default="{ row }">
          <div>{{ row.real_name || row.username || '匿名' }}</div>
          <div class="sub">
            {{ row.username }}<span v-if="row.role"> · {{ roleText(row.role) }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="description" label="操作内容" min-width="230" show-overflow-tooltip />
      <el-table-column prop="module" label="模块" width="120" />
      <el-table-column prop="target" label="对象" width="130" show-overflow-tooltip />
      <el-table-column label="结果" width="90" align="center">
        <template #default="{ row }">
          <el-tag :type="row.result === 'success' ? 'success' : 'danger'" size="small" effect="plain">
            {{ row.result === 'success' ? '成功' : '失败' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="ip" label="来源 IP" width="140" />
      <el-table-column label="耗时" width="90" align="right">
        <template #default="{ row }">{{ row.latency_ms }} ms</template>
      </el-table-column>
    </el-table>

    <div class="pager">
      <el-pagination
        v-model:current-page="query.page"
        v-model:page-size="query.page_size"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next, jumper"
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
import { operationLogs, operationLogActions, getMe } from '@/api'

const router = useRouter()
const loading = ref(false)
const list = ref([])
const total = ref(0)
const actionOptions = ref([])
const dateRange = ref([])

const query = reactive({
  page: 1,
  page_size: 20,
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

function onSearch() {
  query.page = 1
  loadLogs()
}

function resetQuery() {
  Object.assign(query, {
    page: 1, page_size: 20, keyword: '', action: '', result: '', start: '', end: '',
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
})
</script>

<style scoped>
.logs-page {
  padding: 4px;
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

.sub {
  color: #909399;
  font-size: 12px;
  line-height: 1.5;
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
</style>
