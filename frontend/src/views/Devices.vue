<template>
  <div class="page-container devices-page">
    <div class="page-title">
      <el-icon><Cpu /></el-icon>
      <span>设备运维</span>
    </div>

    <!-- 顶部筛选 -->
    <div class="filter-bar">
      <span class="filter-label">矿山：</span>
      <el-select v-model="query.mine_id" placeholder="选择矿山" filterable style="width: 160px">
        <el-option label="一号矿" :value="1" />
      </el-select>
      <span class="filter-label">设备类型：</span>
      <el-select v-model="query.device_type" placeholder="全部类型" clearable filterable style="width: 160px">
        <el-option
          v-for="t in deviceTypeFilter"
          :key="t.value"
          :label="t.label"
          :value="t.value"
        />
      </el-select>
      <span class="filter-label">状态：</span>
      <el-select v-model="query.status" placeholder="全部状态" clearable filterable style="width: 140px">
        <el-option label="正常" :value="0" />
        <el-option label="告警" :value="1" />
        <el-option label="停机" :value="2" />
      </el-select>
      <el-button type="primary" :icon="Search" @click="onSearch">查询</el-button>
      <el-button :icon="Refresh" @click="resetQuery">重置</el-button>
    </div>

    <!-- 设备台账 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span><el-icon><List /></el-icon> 设备台账</span>
          <div class="header-ops">
            <el-tag type="info" size="small">共 {{ total }} 台</el-tag>
            <el-button v-if="auth.role === 'admin'" type="primary" size="small" :icon="Plus" @click="openForm()">
              新增设备
            </el-button>
          </div>
        </div>
      </template>
      <el-table
        v-loading="loading"
        :data="deviceList"
        stripe
        border
        empty-text="暂无设备数据"
      >
        <el-table-column prop="device_code" label="设备编码" width="110" />
        <el-table-column prop="device_name" label="名称" min-width="130" />
        <el-table-column prop="device_type" label="类型" width="105">
          <template #default="{ row }">
            {{ typeText(row.device_type) }}
          </template>
        </el-table-column>
        <el-table-column label="健康度" min-width="150">
          <template #default="{ row }">
            <el-progress
              :percentage="Number(row.health_score ?? 0)"
              :color="healthColor(row.health_score)"
              :stroke-width="14"
              :text-inside="true"
            />
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">
              {{ statusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="install_date" label="投运日期" width="140" />
        <el-table-column label="操作" width="205" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openHealth(row)">
              <el-icon><View /></el-icon> 健康详情
            </el-button>
            <el-button v-if="auth.role === 'admin'" type="primary" link @click="openForm(row)">编辑</el-button>
            <el-button v-if="auth.role === 'admin'" type="danger" link @click="onDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pager">
        <el-pagination
          v-model:current-page="query.page"
          v-model:page-size="query.page_size"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @size-change="onSearch"
          @current-change="loadDevices"
        />
      </div>
    </el-card>

    <!-- 健康详情对话框 -->
    <el-dialog
      v-model="healthVisible"
      title="设备健康详情"
      width="520px"
    >
      <div v-loading="healthLoading">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="设备编码">
            {{ healthDetail.device_code || currentDevice?.device_code || '--' }}
          </el-descriptions-item>
          <el-descriptions-item label="设备名称">
            {{ healthDetail.device_name || currentDevice?.device_name || '--' }}
          </el-descriptions-item>
          <el-descriptions-item label="运行状态">
            <el-tag size="small" :type="statusTag(healthDetail.status)">
              {{ healthDetail.status_text || statusText(healthDetail.status) }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="综合评分">
            <el-progress
              :percentage="Number(healthDetail.health_score ?? 0)"
              :color="healthColor(healthDetail.health_score)"
              :stroke-width="14"
              :text-inside="true"
              style="max-width: 260px"
            />
          </el-descriptions-item>
          <el-descriptions-item label="关键指标">
            <div v-if="healthDetail.metrics && healthDetail.metrics.length">
              <div v-for="m in healthDetail.metrics" :key="m.key" class="metric-line">
                <span class="metric-key">{{ m.name }}：</span>
                <span class="metric-val">{{ m.value }} {{ m.unit }}</span>
                <el-tag size="small" :type="metricTag(m.status)" effect="plain">
                  {{ metricText(m.status) }}
                </el-tag>
              </div>
            </div>
            <span v-else>—</span>
          </el-descriptions-item>
          <el-descriptions-item label="维保建议">
            <div class="advice">{{ healthDetail.advice || '暂无维保建议' }}</div>
          </el-descriptions-item>
        </el-descriptions>
      </div>
      <template #footer>
        <el-button type="primary" @click="healthVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 新增/编辑设备对话框 -->
    <el-dialog v-model="formVisible" :title="form.id ? '编辑设备' : '新增设备'" width="480px">
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="90px">
        <el-form-item label="所属矿山" prop="mine_id">
          <el-select v-model="form.mine_id" filterable style="width: 100%">
            <el-option label="一号矿" :value="1" />
          </el-select>
        </el-form-item>
        <el-form-item label="设备类型" prop="device_type">
          <el-select
            v-model="form.device_type"
            placeholder="选择设备类型"
            filterable
            style="width: 100%"
            @change="onTypeChange"
          >
            <el-option v-for="t in typeOptions" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="设备编码" prop="device_code">
          <el-input v-model="form.device_code" placeholder="选择类型后自动生成，可修改" clearable />
        </el-form-item>
        <el-form-item label="设备名称" prop="device_name">
          <el-input v-model="form.device_name" placeholder="选择类型后自动生成，可修改" clearable />
        </el-form-item>
        <el-form-item label="投运日期">
          <el-date-picker v-model="form.install_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" />
        </el-form-item>
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="健康度与状态由系统自动维护"
          description="健康度每天随机下降 8.00%~10.00%；≤40% 自动「停机」，停机一天后恢复 100% 继续下降；≥70% 为「正常」，其余为「告警」。"
        />
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import { listDevices, deviceHealth, deviceTypes, createDevice, updateDevice, deleteDevice } from '@/api'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const loading = ref(false)
const healthLoading = ref(false)
const total = ref(0)
const deviceList = ref([])

// 设备类型：取台账中实际存在的类型（与表格展示、筛选完全一致）
const typeOptions = ref([])
const deviceTypeFilter = ref([])

async function loadTypes() {
  try {
    const res = await deviceTypes()
    const list = res.data?.list || []
    typeOptions.value = list
    deviceTypeFilter.value = list.map((t) => ({ label: t, value: t }))
  } catch (err) {
    typeOptions.value = []
    deviceTypeFilter.value = []
  }
}

const query = reactive({
  mine_id: 1,
  device_type: '',
  status: '',
  page: 1,
  page_size: 10,
})

function typeText(t) {
  return t || '--'
}
function statusText(s) {
  return ({ 0: '正常', 1: '告警', 2: '停机' })[s] ?? '--'
}
function statusTag(s) {
  return ({ 0: 'success', 1: 'warning', 2: 'danger' })[s] || 'info'
}
function healthColor(score) {
  // 与状态阈值一致：≥70 正常(绿)，40-70 告警(黄)，≤40 停机(红)
  const v = Number(score || 0)
  if (v >= 70) return '#67c23a'
  if (v > 40) return '#e6a23c'
  return '#f56c6c'
}
function metricText(s) {
  return ({ 0: '正常', 1: '预警', 2: '异常' })[s] || '--'
}
function metricTag(s) {
  return ({ 0: 'success', 1: 'warning', 2: 'danger' })[s] || 'info'
}

async function loadDevices() {
  loading.value = true
  try {
    const res = await listDevices({
      mine_id: query.mine_id,
      device_type: query.device_type,
      status: query.status,
      page: query.page,
      page_size: query.page_size,
    })
    deviceList.value = res.data?.list || []
    total.value = res.data?.total || 0
  } catch (err) {
    ElMessage.error('设备列表加载失败')
  } finally {
    loading.value = false
  }
}

function onSearch() {
  query.page = 1
  loadDevices()
}

function resetQuery() {
  query.device_type = ''
  query.status = ''
  query.page = 1
  loadDevices()
}

// 健康详情
const healthVisible = ref(false)
const currentDevice = ref(null)
const healthDetail = ref({})

async function openHealth(row) {
  currentDevice.value = row
  healthVisible.value = true
  healthLoading.value = true
  healthDetail.value = {}
  try {
    const res = await deviceHealth(row.id)
    healthDetail.value = res.data || {}
  } catch (err) {
    ElMessage.error('健康详情加载失败')
  } finally {
    healthLoading.value = false
  }
}

// ============ 新增 / 编辑 / 删除 ============
// 健康度与状态由后端引擎维护，不进入表单
const formVisible = ref(false)
const submitting = ref(false)
const formRef = ref(null)
const form = reactive({
  id: null, mine_id: 1, device_code: '', device_name: '',
  device_type: '', install_date: '',
})
const formRules = {
  device_code: [{ required: true, message: '请输入设备编码', trigger: 'blur' }],
  device_name: [{ required: true, message: '请输入设备名称', trigger: 'blur' }],
  device_type: [{ required: true, message: '请选择设备类型', trigger: 'change' }],
}

// 选完设备类型后自动带出编码与名称；仅在「新增」且字段未被手动改动时覆盖
const CODE_PREFIX = {
  采掘设备: 'CJ', 运输设备: 'YS', 通风设备: 'TF', 排水设备: 'PS', 供电设备: 'GD',
}
const existingCodes = ref([])
const autoCode = ref('')
const autoName = ref('')

async function loadExistingCodes() {
  try {
    const res = await listDevices({ page: 1, page_size: 1000 })
    existingCodes.value = (res.data?.list || []).map((d) => d.device_code || '')
  } catch {
    existingCodes.value = []
  }
}

function onTypeChange(type) {
  if (form.id || !type) return
  const prefix = CODE_PREFIX[type] || 'DV'
  const pattern = new RegExp(`^${prefix}-(\\d+)$`)
  const used = new Set(
    existingCodes.value
      .map((code) => pattern.exec(code))
      .filter((m) => m)
      .map((m) => Number(m[1])),
  )
  let seq = 1
  while (used.has(seq)) seq += 1
  const code = `${prefix}-${String(seq).padStart(2, '0')}`
  const name = `${type}${String(seq).padStart(2, '0')}`
  if (!form.device_code || form.device_code === autoCode.value) {
    form.device_code = code
    autoCode.value = code
  }
  if (!form.device_name || form.device_name === autoName.value) {
    form.device_name = name
    autoName.value = name
  }
}

function openForm(row) {
  autoCode.value = ''
  autoName.value = ''
  if (row) {
    Object.assign(form, {
      id: row.id, mine_id: row.mine_id, device_code: row.device_code,
      device_name: row.device_name, device_type: row.device_type,
      install_date: row.install_date || '',
    })
  } else {
    Object.assign(form, {
      id: null, mine_id: 1, device_code: '', device_name: '',
      device_type: '', install_date: '',
    })
    loadExistingCodes()
  }
  formVisible.value = true
}

async function submitForm() {
  await formRef.value?.validate().catch(() => Promise.reject())
  submitting.value = true
  try {
    const payload = { ...form }
    delete payload.id
    if (!payload.install_date) delete payload.install_date
    if (form.id) {
      await updateDevice(form.id, payload)
      ElMessage.success('设备已更新')
    } else {
      await createDevice(payload)
      ElMessage.success('设备已新增')
    }
    formVisible.value = false
    await Promise.all([loadDevices(), loadTypes()])
  } catch (err) {
    // 拦截器已提示
  } finally {
    submitting.value = false
  }
}

async function onDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除设备「${row.device_name}」？`, '删除确认', { type: 'warning' })
  } catch (err) {
    return
  }
  try {
    await deleteDevice(row.id)
    ElMessage.success('设备已删除')
    await Promise.all([loadDevices(), loadTypes()])
  } catch (err) {
    // 拦截器已提示
  }
}

onMounted(() => {
  loadDevices()
  loadTypes()
})
</script>

<style scoped>
.devices-page {
  padding: 0;
}
.page-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 20px;
  font-weight: 600;
  margin-bottom: 16px;
  color: #1d2129;
}
.filter-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.filter-label {
  font-size: 14px;
  color: #4e5969;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.header-ops {
  display: flex;
  align-items: center;
  gap: 10px;
}
.card-header span {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
.metric-line {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 13px;
}
.metric-key {
  color: #4e5969;
  min-width: 80px;
}
.metric-val {
  color: #1d2129;
  font-weight: 600;
}
.advice {
  color: #1d2129;
  line-height: 1.6;
  padding: 8px 12px;
  background: #f7f8f9;
  border-radius: 6px;
  border-left: 3px solid #6b7280;
}


/* === 视觉升级统一样式（统一注入） === */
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

.metric-val { color: var(--zk-navy); font-variant-numeric: tabular-nums; }

</style>
