<template>
  <div class="page-container safety-page">
    <div class="page-title">
      <el-icon><Warning /></el-icon>
      <span>安全监测</span>
    </div>

    <!-- 顶部筛选 -->
    <div class="filter-bar">
      <span class="filter-label">矿山：</span>
      <el-select v-model="query.mine_id" placeholder="选择矿山" style="width: 160px">
        <el-option label="一号矿" :value="1" />
      </el-select>
      <span class="filter-label">区域：</span>
      <el-select
        v-model="query.zone"
        placeholder="全部区域"
        clearable
        filterable
        allow-create
        default-first-option
        style="width: 200px"
      >
        <el-option v-for="z in zoneOptions" :key="z" :label="z" :value="z" />
      </el-select>
      <el-button type="primary" :icon="Search" @click="loadAll">查询</el-button>
      <el-button :icon="Refresh" @click="resetQuery">重置</el-button>
    </div>

    <!-- 环境指标实时卡 + 图 -->
    <el-card shadow="never" class="overview-card">
      <template #header>
        <div class="card-header">
          <span><el-icon><DataLine /></el-icon> 环境指标实时监测</span>
          <el-tag type="success" size="small">
            更新于 {{ overview.updated_at || '--' }}
          </el-tag>
        </div>
      </template>
      <div class="env-grid">
        <div class="env-item" v-for="env in envList" :key="env.key">
          <div class="env-name">{{ env.name }}</div>
          <div class="env-value" :style="{ color: env.color }">
            {{ env.value }}<span class="env-unit">{{ env.unit }}</span>
          </div>
          <div class="env-status">
            <el-tag size="small" :type="env.tag" effect="plain">{{ env.statusText }}</el-tag>
          </div>
        </div>
      </div>
      <v-chart class="env-chart" :option="envChartOption" autoresize />
    </el-card>

    <!-- 报警列表 -->
    <el-card shadow="never" class="alert-card">
      <template #header>
        <div class="card-header">
          <span><el-icon><Bell /></el-icon> 报警列表</span>
          <el-radio-group v-model="query.status" size="small" @change="onSearch">
            <el-radio-button label="">全部</el-radio-button>
            <el-radio-button label="0">未处理</el-radio-button>
            <el-radio-button label="1">已处理</el-radio-button>
          </el-radio-group>
        </div>
      </template>
      <el-table
        v-loading="loading"
        :data="alertList"
        :row-class-name="alertRowClass"
        stripe
        border
        empty-text="暂无报警数据"
      >
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="alert_type" label="类型" width="120" />
        <el-table-column prop="zone_code" label="区域" width="100">
          <template #default="{ row }">{{ row.zone_code || '--' }}</template>
        </el-table-column>
        <el-table-column prop="level" label="级别" width="100">
          <template #default="{ row }">
            <el-tag :type="levelTag(row.level)" size="small">
              {{ levelText(row.level) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="content" label="描述" show-overflow-tooltip />
        <el-table-column prop="alert_time" label="发生时间" width="180" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'" size="small">
              {{ row.status === 1 ? '已处理' : '未处理' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="210" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.status === 0"
              type="primary"
              size="small"
              @click="onHandle(row)"
            >
              处置
            </el-button>
            <el-button type="primary" size="small" plain @click="openAlertEdit(row)">编辑</el-button>
            <el-button
              v-if="auth.role === 'admin'"
              type="danger"
              size="small"
              plain
              @click="onAlertDelete(row)"
            >
              删除
            </el-button>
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
          @current-change="loadAlerts"
        />
      </div>
    </el-card>

    <!-- 监测数据管理 -->
    <el-card shadow="never" class="alert-card">
      <template #header>
        <div class="card-header">
          <span><el-icon><DataLine /></el-icon> 监测数据管理</span>
          <div class="header-ops">
            <el-tag type="info" size="small">共 {{ mTotal }} 条</el-tag>
            <el-tag v-if="refreshStatus.enabled" type="success" size="small" effect="plain">
              每日 {{ refreshStatus.refresh_time }} 自动刷新
            </el-tag>
            <el-tag v-else type="info" size="small" effect="plain">自动刷新已关闭</el-tag>
            <el-button
              size="small"
              :icon="Refresh"
              :loading="refreshing"
              @click="onRefreshNow"
            >刷新数据</el-button>
            <el-button
              v-if="auth.role === 'admin'"
              size="small"
              plain
              :icon="RefreshRight"
              :loading="generating"
              @click="onGenerateBatch"
            >生成一批（+{{ refreshStatus.batch_size }}）</el-button>
          </div>
        </div>
      </template>
      <div class="refresh-bar">
        <el-icon><Timer /></el-icon>
        <span>
          每天 {{ refreshStatus.refresh_time }} 自动生成 {{ refreshStatus.batch_size }} 条，其中
          {{ refreshStatus.alert_batch_size }} 条为超限数据并同步生成未处理报警；
          「刷新数据」只重载列表并补跑当日缺失批次，不会重复新增；
          全库上限 {{ refreshStatus.max_rows }} 条、自动报警上限 {{ refreshStatus.alert_max_rows }} 条，超出自动删除时间最旧的记录。
        </span>
        <span class="refresh-meta">
          当前 {{ refreshStatus.current_rows || 0 }} / {{ refreshStatus.max_rows }} 条 ·
          自动生成 {{ refreshStatus.auto_rows || 0 }} 条 ·
          自动报警 {{ refreshStatus.auto_alert_rows || 0 }} 条 ·
          今日已生成 {{ refreshStatus.today_batches || 0 }} 批 ·
          上次{{ refreshStatus.last_refresh?.run_type === 'auto' ? '自动' : '手动' }} {{ refreshStatus.last_refresh?.executed_at || '暂无' }} ·
          下次自动 {{ refreshStatus.next_refresh_at || '未开启' }}
        </span>
      </div>
      <el-table v-loading="mLoading" :data="metricList" stripe border empty-text="暂无监测数据">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="zone_code" label="区域" min-width="110" />
        <el-table-column prop="metric_type" label="指标" min-width="110" />
        <el-table-column prop="metric_value" label="数值" min-width="110" />
        <el-table-column prop="unit" label="单位" min-width="90" />
        <el-table-column label="来源" width="90">
          <template #default="{ row }">
            <el-tag :type="row.source === 'auto' ? 'success' : 'info'" size="small" effect="plain">
              {{ row.source === 'auto' ? '自动' : '手动' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="collect_time" label="采集时间" min-width="180" />
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openMetricForm(row)">编辑</el-button>
            <el-button
              v-if="auth.role === 'admin'"
              type="danger"
              link
              @click="onMetricDelete(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pager">
        <el-pagination
          v-model:current-page="mQuery.page"
          v-model:page-size="mQuery.page_size"
          :total="mTotal"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @size-change="loadMetrics"
          @current-change="loadMetrics"
        />
      </div>
    </el-card>

    <!-- 编辑监测记录 -->
    <el-dialog v-model="metricVisible" title="编辑监测记录" width="440px">
      <el-form ref="metricFormRef" :model="metricForm" :rules="metricRules" label-width="90px">
        <el-form-item label="区域" prop="zone_code">
          <el-select
            v-model="metricForm.zone_code"
            placeholder="选择或输入区域"
            clearable
            filterable
            allow-create
            default-first-option
            style="width: 100%"
          >
            <el-option v-for="z in zoneOptions" :key="z" :label="z" :value="z" />
          </el-select>
        </el-form-item>
        <el-form-item label="指标类型" prop="metric_type">
          <el-select v-model="metricForm.metric_type" style="width: 100%" @change="onMetricTypeChange">
            <el-option v-for="t in metricTypes" :key="t.value" :label="t.label" :value="t.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="数值" prop="metric_value">
          <el-input-number v-model="metricForm.metric_value" :min="0" :step="0.1" style="width: 100%" />
        </el-form-item>
        <el-form-item label="单位">
          <el-input v-model="metricForm.unit" placeholder="如 %" style="width: 100%" />
        </el-form-item>
        <el-form-item label="采集时间">
          <el-date-picker
            v-model="metricForm.collect_time"
            type="datetime"
            value-format="YYYY-MM-DD HH:mm:ss"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="metricVisible = false">取消</el-button>
        <el-button type="primary" :loading="mSubmitting" @click="submitMetric">保存</el-button>
      </template>
    </el-dialog>

    <!-- 编辑报警 -->
    <el-dialog v-model="alertEditVisible" title="编辑报警" width="440px">
      <el-form :model="alertForm" label-width="90px">
        <el-form-item label="报警类型">
          <el-input v-model="alertForm.alert_type" />
        </el-form-item>
        <el-form-item label="区域">
          <el-select
            v-model="alertForm.zone_code"
            placeholder="选择或输入区域"
            clearable
            filterable
            allow-create
            default-first-option
            style="width: 100%"
          >
            <el-option v-for="z in zoneOptions" :key="z" :label="z" :value="z" />
          </el-select>
        </el-form-item>
        <el-form-item label="级别">
          <el-radio-group v-model="alertForm.level">
            <el-radio-button :value="1">提示</el-radio-button>
            <el-radio-button :value="2">一般</el-radio-button>
            <el-radio-button :value="3">严重</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="alertForm.status">
            <el-radio-button :value="0">未处理</el-radio-button>
            <el-radio-button :value="1">已处理</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="alertForm.content" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="alertEditVisible = false">取消</el-button>
        <el-button type="primary" :loading="aSubmitting" @click="submitAlertEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Refresh, RefreshRight, Timer } from '@element-plus/icons-vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import {
  safetyOverview, safetyAlerts, handleAlert,
  listMetrics, updateMetric, deleteMetric,
  updateAlert, deleteAlert, personnelZones,
  safetyRefreshStatus, safetyRefreshNow,
} from '@/api'
import { useAuthStore } from '@/stores/auth'
import { GRID_SPLIT_X, GRID_SPLIT_Y } from '@/utils/chartPalette'

const auth = useAuthStore()

// 区域字典（与人员定位页同源，可下拉选也可手输新区域）
const zoneOptions = ref([])
async function loadZones() {
  try {
    const res = await personnelZones()
    zoneOptions.value = res.data?.list || []
  } catch {
    zoneOptions.value = []
  }
}

use([CanvasRenderer, LineChart, GridComponent, TooltipComponent, LegendComponent])

const route = useRoute()

const loading = ref(false)
const total = ref(0)
const alertList = ref([])
const overview = ref({})

const query = reactive({
  mine_id: 1,
  zone: '',
  status: '',
  page: 1,
  page_size: 10,
})

// 从看板「最近报警动态」点进来时，高亮并定位到对应报警
const highlightAlertId = ref(null)
function alertRowClass({ row }) {
  return row.id === highlightAlertId.value ? 'row-highlight' : ''
}

// 环境指标实时卡
const envList = computed(() => {
  const env = overview.value.environment || {}
  return [
    { key: 'gas', name: '瓦斯浓度', value: fmt(env.gas), unit: '%LEL', status: env.gas_status, statusText: statusText(env.gas_status) },
    { key: 'co', name: '一氧化碳', value: fmt(env.co), unit: 'ppm', status: env.co_status, statusText: statusText(env.co_status) },
    { key: 'dust', name: '粉尘浓度', value: fmt(env.dust), unit: 'mg/m³', status: env.dust_status, statusText: statusText(env.dust_status) },
    { key: 'temp', name: '温度', value: fmt(env.temp), unit: '°C', status: env.temp_status, statusText: statusText(env.temp_status) },
    { key: 'humidity', name: '湿度', value: fmt(env.humidity), unit: '%', status: env.humidity_status, statusText: statusText(env.humidity_status) },
    { key: 'o2', name: '氧气浓度', value: fmt(env.o2), unit: '%', status: env.o2_status, statusText: statusText(env.o2_status) },
  ].map((it) => ({
    ...it,
    color: statusColor(it.status),
    tag: statusTag(it.status),
  }))
})

function fmt(v) {
  return v === undefined || v === null ? '--' : v
}
function statusText(s) {
  return ({ 0: '正常', 1: '预警', 2: '超标' })[s] || '--'
}
function statusColor(s) {
  return ({ 0: '#67c23a', 1: '#e6a23c', 2: '#f56c6c' })[s] || '#909399'
}
function statusTag(s) {
  return ({ 0: 'success', 1: 'warning', 2: 'danger' })[s] || 'info'
}

function levelText(lv) {
  return ({ 1: '提示', 2: '一般', 3: '严重' })[lv] || '未知'
}
function levelTag(lv) {
  return ({ 1: 'info', 2: 'warning', 3: 'danger' })[lv] || 'info'
}

// 环境曲线
const envChartOption = computed(() => {
  const series = overview.value.env_history || {}
  const times = series.times || []
  // 每条曲线带数据点、白描边与浅渐变面积；rgba 由主色推导，保证连线与面积同色系
  const buildSeries = (key, name, color, rgb) => ({
    name,
    type: 'line',
    smooth: true,
    symbol: 'circle',
    symbolSize: 7,
    showSymbol: true,
    data: series[key] || [],
    lineStyle: { color, width: 2.5 },
    itemStyle: { color, borderColor: '#fff', borderWidth: 2 },
    areaStyle: {
      color: {
        type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
        colorStops: [
          { offset: 0, color: `rgba(${rgb},.20)` },
          { offset: 1, color: `rgba(${rgb},.01)` },
        ],
      },
    },
  })
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'line', lineStyle: { color: '#b9c2d0', type: 'dashed' } } },
    legend: { top: 0, data: ['瓦斯', '一氧化碳', '粉尘', '温度'], textStyle: { color: '#4b5563' } },
    grid: { left: 50, right: 30, top: 40, bottom: 30 },
    xAxis: { type: 'category', boundaryGap: false, data: times, axisLine: { lineStyle: { color: '#d3d7de' } }, axisTick: { show: false }, axisLabel: { color: '#6b7280', fontSize: 11 }, splitLine: GRID_SPLIT_X },
    yAxis: { type: 'value', axisLine: { show: false }, axisLabel: { color: '#6b7280', fontSize: 11 }, splitLine: GRID_SPLIT_Y },
    series: [
      buildSeries('gas', '瓦斯', '#6b7280', '107,114,128'),
      buildSeries('co', '一氧化碳', '#e15b5b', '225,91,91'),
      buildSeries('dust', '粉尘', '#e6a23c', '230,162,60'),
      buildSeries('temp', '温度', '#7fa8c9', '127,168,201'),
    ],
  }
})

async function loadOverview() {
  try {
    const res = await safetyOverview({ mine_id: query.mine_id, zone: query.zone })
    overview.value = res.data || {}
  } catch (err) {
    ElMessage.error('安全概览加载失败')
  }
}

async function loadAlerts() {
  loading.value = true
  try {
    const res = await safetyAlerts({
      mine_id: query.mine_id,
      zone: query.zone,
      status: query.status,
      page: query.page,
      page_size: query.page_size,
    })
    alertList.value = res.data?.list || []
    total.value = res.data?.total || 0
  } catch (err) {
    ElMessage.error('报警列表加载失败')
  } finally {
    loading.value = false
  }
}

function onSearch() {
  query.page = 1
  loadAlerts()
}

function resetQuery() {
  query.zone = ''
  query.status = ''
  query.page = 1
  loadAll()
}

async function loadAll() {
  await Promise.all([loadOverview(), loadAlerts(), loadMetrics()])
}

// 处置
async function onHandle(row) {
  try {
    await ElMessageBox.confirm(
      `确认处置该报警 [${levelText(row.level)}] ${row.content || ''}?`,
      '报警处置确认',
      { type: 'warning', confirmButtonText: '确认处置', cancelButtonText: '取消' },
    )
    await handleAlert(row.id, { status: 1 })
    ElMessage.success('处置成功')
    await loadAlerts()
  } catch (err) {
    // 取消或失败
  }
}

// ============ 报警编辑 / 删除 ============
const alertEditVisible = ref(false)
const aSubmitting = ref(false)
const alertForm = reactive({ id: null, alert_type: '', level: 1, status: 0, content: '', zone_code: '' })

function openAlertEdit(row) {
  Object.assign(alertForm, {
    id: row.id, alert_type: row.alert_type, level: row.level,
    status: row.status, content: row.content || '', zone_code: row.zone_code || '',
  })
  alertEditVisible.value = true
}

async function submitAlertEdit() {
  aSubmitting.value = true
  try {
    await updateAlert(alertForm.id, {
      alert_type: alertForm.alert_type, level: alertForm.level,
      status: alertForm.status, content: alertForm.content,
      zone_code: alertForm.zone_code || null,
    })
    ElMessage.success('报警已更新')
    alertEditVisible.value = false
    await loadAlerts()
  } catch (err) {
    // 拦截器已提示
  } finally {
    aSubmitting.value = false
  }
}

async function onAlertDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除该报警（${row.alert_type}）？`, '删除确认', { type: 'warning' })
  } catch (err) {
    return
  }
  try {
    await deleteAlert(row.id)
    ElMessage.success('报警已删除')
    await loadAlerts()
  } catch (err) {
    // 拦截器已提示
  }
}

// ============ 每日自动刷新状态 ============
// 后端每天定点生成一批监测数据，并把全库记录裁到 3000 条以内。
// 页面每 60 秒静默查一次状态；若上次刷新时间或记录数变了，再静默重载数据。
const POLL_MS = 60 * 1000
const refreshStatus = ref({
  enabled: true, refresh_time: '00:05', batch_size: 40, max_rows: 3000,
  alert_batch_size: 3, alert_max_rows: 200, auto_alert_rows: 0,
  current_rows: 0, auto_rows: 0, refreshed_today: false, today_batches: 0,
  last_refresh: null, last_auto_refresh: null, next_refresh_at: null,
})
const refreshing = ref(false)
const generating = ref(false)
let pollTimer = null
let lastFingerprint = ''

async function loadRefreshStatus() {
  try {
    const res = await safetyRefreshStatus()
    if (!res?.data) return false
    const s = res.data
    const fingerprint = `${s.last_refresh?.executed_at || ''}|${s.current_rows}|${s.max_rows}|${s.refresh_time}`
    const changed = !!lastFingerprint && fingerprint !== lastFingerprint
    lastFingerprint = fingerprint
    refreshStatus.value = s
    return changed
  } catch {
    // 状态接口失败时静默降级，不影响原有页面功能
    return false
  }
}

// 「刷新数据」= 幂等的当日补跑 + 重新拉取，重复点击不会往库里加数据。
async function onRefreshNow() {
  refreshing.value = true
  try {
    const d = (await safetyRefreshNow(false))?.data || {}
    const alertTip = d.alerts_created ? `，新增 ${d.alerts_created} 条超限报警` : ''
    if (d.skipped) {
      ElMessage.info((d.reason || '今日已刷新过，未新增记录；列表已重新加载') + alertTip)
    } else {
      ElMessage.success(`已补跑当日批次：新增 ${d.created ?? 0} 条，清理 ${d.deleted ?? 0} 条${alertTip}`)
    }
    await Promise.all([loadAll(), loadRefreshStatus()])
  } catch (err) {
    // 拦截器已提示
  } finally {
    refreshing.value = false
  }
}

// 「生成一批」= 显式造演示数据，仅 admin，点击前必须二次确认。
async function onGenerateBatch() {
  const n = refreshStatus.value.batch_size || 40
  const a = refreshStatus.value.alert_batch_size || 0
  const cur = refreshStatus.value.current_rows || 0
  const cap = refreshStatus.value.max_rows || 3000
  try {
    await ElMessageBox.confirm(
      `将立即新增 ${n} 条模拟采集记录（其中 ${a} 条为超限数据，同步生成 ${a} 条未处理报警；当前 ${cur} / ${cap} 条）。`
      + '此操作仅用于演示每日刷新与容量上限清理；普通的「刷新数据」不会新增记录。',
      '生成一批演示数据',
      { confirmButtonText: `确认生成 ${n} 条`, cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  generating.value = true
  try {
    const d = (await safetyRefreshNow(true))?.data || {}
    ElMessage.success(
      `已生成 ${d.created ?? 0} 条，新增报警 ${d.alerts_created ?? 0} 条，清理 ${d.deleted ?? 0} 条，当前 ${d.total_after ?? 0} 条`,
    )
    await Promise.all([loadAll(), loadRefreshStatus()])
  } catch (err) {
    // 拦截器已提示
  } finally {
    generating.value = false
  }
}

async function pollRefresh() {
  if (document.hidden) return
  const changed = await loadRefreshStatus()
  if (changed) await loadAll()
}

// ============ 监测数据管理 ============
const metricList = ref([])
const mTotal = ref(0)
const mLoading = ref(false)
const mQuery = reactive({ page: 1, page_size: 10 })

const metricTypes = [
  { label: '瓦斯', value: '瓦斯', unit: '%' },
  { label: '一氧化碳', value: '一氧化碳', unit: 'ppm' },
  { label: '粉尘', value: '粉尘', unit: 'mg/m³' },
  { label: '温度', value: '温度', unit: '°C' },
  { label: '湿度', value: '湿度', unit: '%' },
  { label: '水位', value: '水位', unit: 'm' },
]

const metricVisible = ref(false)
const mSubmitting = ref(false)
const metricFormRef = ref(null)
const metricForm = reactive({
  id: null, zone_code: '', metric_type: '', metric_value: 0,
  unit: '', collect_time: '',
})
const metricRules = {
  zone_code: [{ required: true, message: '请选择或输入区域', trigger: 'change' }],
  metric_type: [{ required: true, message: '请选择指标类型', trigger: 'change' }],
  metric_value: [{ required: true, message: '请输入数值', trigger: 'blur' }],
}

function onMetricTypeChange(v) {
  const t = metricTypes.find((x) => x.value === v)
  if (t) metricForm.unit = t.unit
}

async function loadMetrics() {
  mLoading.value = true
  try {
    const res = await listMetrics({
      mine_id: query.mine_id, zone_code: query.zone || undefined,
      page: mQuery.page, page_size: mQuery.page_size,
    })
    metricList.value = res.data?.list || []
    mTotal.value = res.data?.total || 0
  } catch (err) {
    metricList.value = []
  } finally {
    mLoading.value = false
  }
}

function openMetricForm(row) {
  if (!row) return
  Object.assign(metricForm, {
    id: row.id, zone_code: row.zone_code, metric_type: row.metric_type,
    metric_value: Number(row.metric_value) || 0, unit: row.unit || '',
    collect_time: row.collect_time || '',
  })
  metricVisible.value = true
}

async function submitMetric() {
  try {
    await metricFormRef.value?.validate()
  } catch {
    return
  }
  mSubmitting.value = true
  try {
    await updateMetric(metricForm.id, {
      zone_code: metricForm.zone_code,
      metric_type: metricForm.metric_type,
      metric_value: metricForm.metric_value,
      unit: metricForm.unit || null,
      collect_time: metricForm.collect_time || null,
    })
    ElMessage.success('监测记录已更新')
    metricVisible.value = false
    mQuery.page = 1
    await Promise.all([loadMetrics(), loadOverview()])
  } catch (err) {
    // 拦截器已提示
  } finally {
    mSubmitting.value = false
  }
}

async function onMetricDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除该条监测记录（${row.zone_code} ${row.metric_type}）？`, '删除确认', { type: 'warning' })
  } catch (err) {
    return
  }
  try {
    await deleteMetric(row.id)
    ElMessage.success('监测记录已删除')
    await Promise.all([loadMetrics(), loadOverview()])
  } catch (err) {
    // 拦截器已提示
  }
}

onMounted(async () => {
  loadZones()
  const alertId = Number(route.query.alert_id || 0)
  if (alertId) {
    highlightAlertId.value = alertId
    query.status = ''
    query.zone = ''
    // 报警 ID 按发生时间倒序连续编号（最新=1），直接算出所在页
    query.page = Math.max(1, Math.ceil(alertId / (query.page_size || 10)))
  }
  await loadAll()
  if (alertId) {
    await nextTick()
    document.querySelector('.row-highlight')?.scrollIntoView({ block: 'center' })
  }
  loadRefreshStatus()
  pollTimer = setInterval(pollRefresh, POLL_MS)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<style scoped>
.safety-page {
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
.overview-card,
.alert-card {
  margin-bottom: 16px;
}
:deep(.el-table__row.row-highlight > td.el-table__cell) {
  background: #e8f3ff !important;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.card-header span {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}
.header-ops {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
/* 每日自动刷新说明条 */
.refresh-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  margin-bottom: 12px;
  padding: 8px 12px;
  border: 1px solid #d9e8f8;
  border-radius: 6px;
  background: #f2f7fd;
  color: #33526e;
  font-size: 12px;
  line-height: 1.6;
}
.refresh-bar .el-icon {
  color: #2f7de1;
}
.refresh-meta {
  margin-left: auto;
  color: #6b7c8f;
}
.env-grid {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}
.env-item {
  background: #f7f8f9;
  border-radius: 8px;
  padding: 12px;
  text-align: center;
}
.env-name {
  color: #86909c;
  font-size: 13px;
}
.env-value {
  font-size: 22px;
  font-weight: 700;
  margin: 6px 0;
}
.env-unit {
  font-size: 12px;
  margin-left: 4px;
  color: #86909c;
}
.env-status {
  margin-top: 4px;
}
.env-chart {
  height: 320px;
  width: 100%;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
.muted {
  color: #c9cdd4;
}

@media (max-width: 1100px) {
  .env-grid { grid-template-columns: repeat(3, 1fr); }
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

.env-item {
  background: linear-gradient(180deg,#fff,#fbfdff); border: 1px solid var(--zk-line);
  border-radius: 12px; padding: 14px 10px; box-shadow: var(--zk-shadow-1);
  transition: transform .2s, box-shadow .2s;
}
.env-item:hover { transform: translateY(-2px); box-shadow: var(--zk-shadow-2); }
.env-value { color: var(--zk-navy); font-size: 23px; font-variant-numeric: tabular-nums; }
.refresh-bar { border-color: #cfe0f0; background: #f0f7fd; border-radius: 10px; }

</style>
