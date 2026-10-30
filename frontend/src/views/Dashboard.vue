<template>
  <div class="dashboard-screen" v-loading="loading">
    <!-- 顶部标题栏 -->
    <div class="screen-header">
      <div class="header-left">
        <el-icon size="28" color="#1677ff"><Mine /></el-icon>
        <span class="header-title">智矿云 · 智慧矿山运营大屏</span>
      </div>
      <div class="header-right">
        <el-icon><Clock /></el-icon>
        <span>{{ currentTime }}</span>
      </div>
    </div>

    <!-- 5 个指标卡 -->
    <div class="metric-row">
      <div
        class="metric-card"
        v-for="m in metrics"
        :key="m.label"
        :class="{ 'metric-mine': m.img }"
        :style="m.img ? {} : { background: m.bg }"
      >
        <template v-if="m.img">
          <div class="metric-photo" :style="{ backgroundImage: `url(${mineHero})` }"></div>
          <div class="metric-shade"></div>
          <div class="metric-body">
            <div class="metric-label">{{ m.label }}</div>
            <div class="metric-value" :title="m.value">{{ m.value }}</div>
          </div>
        </template>
        <template v-else>
          <div class="metric-icon">
            <el-icon size="32"><component :is="m.icon" /></el-icon>
          </div>
          <div class="metric-body">
            <div class="metric-label">{{ m.label }}</div>
            <div class="metric-value" :title="`${m.value}${m.unit || ''}`">
              {{ m.value }}<span class="metric-unit" v-if="m.unit">{{ m.unit }}</span>
            </div>
            <div class="metric-sub" v-if="m.sub">{{ m.sub }}</div>
          </div>
        </template>
      </div>
    </div>

    <!-- 图表区域 -->
    <div class="chart-row">
      <div class="chart-card">
        <div class="chart-title">
          <el-icon><DataLine /></el-icon>
          <span>近 7 天产量趋势（计划 vs 实际）</span>
        </div>
        <v-chart class="chart" :option="trendOption" autoresize />
      </div>
      <div class="chart-card">
        <div class="chart-title">
          <el-icon><Warning /></el-icon>
          <span>报警级别统计</span>
        </div>
        <v-chart class="chart" :option="alertOption" autoresize />
      </div>
    </div>

    <!-- 最近报警列表 -->
    <div class="chart-card recent-alert">
      <div class="chart-title">
        <el-icon><Bell /></el-icon>
        <span>最近报警事件</span>
      </div>
      <el-table
        :data="recentAlerts"
        size="small"
        :header-cell-style="headerStyle"
        :row-class-name="rowClass"
        empty-text="暂无报警数据"
      >
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="alert_type" label="类型" />
        <el-table-column prop="level" label="级别" width="100">
          <template #default="{ row }">
            <el-tag :type="levelTag(row.level)" size="small">{{ levelText(row.level) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="zone" label="区域" />
        <el-table-column prop="message" label="描述" show-overflow-tooltip />
        <el-table-column prop="occurred_at" label="时间" width="180" />
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 1 ? 'success' : 'danger'" size="small">
              {{ row.status === 1 ? '已处理' : '未处理' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart, BarChart } from 'echarts/charts'
import {
  GridComponent,
  TooltipComponent,
  LegendComponent,
  TitleComponent,
} from 'echarts/components'
import { dashboardOverview } from '@/api'
import mineHero from '@/assets/mine-hero.png'

use([
  CanvasRenderer,
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  TitleComponent,
])

const loading = ref(false)
const overview = ref({})
const recentAlerts = ref([])
const currentTime = ref('')

// 大数字缩写成「万吨」/「万」，避免长数值把卡片撑破
function fmtNum(v) {
  const n = Number(v || 0)
  if (!isFinite(n)) return String(v ?? '--')
  if (Math.abs(n) >= 10000) return `${(n / 10000).toFixed(2)}万`
  return String(Math.round(n * 100) / 100)
}

// 指标卡
const metrics = computed(() => [
  {
    label: '矿山名称',
    value: overview.value.mine_name || '--',
    icon: 'Mine',
    bg: 'linear-gradient(135deg,#0d1b2a,#1b4f8a)',
    img: true,
  },
  {
    label: '安全天数',
    value: overview.value.safe_days ?? '--',
    unit: ' 天',
    icon: 'Calendar',
    bg: 'linear-gradient(135deg,#1b4f8a,#1677ff)',
  },
  {
    label: '井下人数',
    value: overview.value.underground_count ?? '--',
    unit: ' 人',
    icon: 'User',
    bg: 'linear-gradient(135deg,#1677ff,#36cfc9)',
  },
  {
    label: '本月产量',
    value: fmtNum(overview.value.actual_output),
    unit: ' 吨',
    sub: `计划 ${fmtNum(overview.value.plan_output)} 吨`,
    icon: 'DataLine',
    bg: 'linear-gradient(135deg,#722ed1,#1677ff)',
  },
  {
    label: '未处理报警',
    value: overview.value.pending_alerts ?? '--',
    unit: ' 条',
    icon: 'Warning',
    bg: 'linear-gradient(135deg,#d4380d,#fa541c)',
  },
])

// 折线图：产量趋势
const trendOption = computed(() => {
  const trend = overview.value.trend || { dates: [], plan: [], actual: [] }
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['计划产量', '实际产量'], textStyle: { color: '#cfd8dc' } },
    grid: { left: 50, right: 24, top: 40, bottom: 30 },
    xAxis: {
      type: 'category',
      data: trend.dates || [],
      axisLine: { lineStyle: { color: '#546e7a' } },
      axisLabel: { color: '#cfd8dc' },
    },
    yAxis: {
      type: 'value',
      name: '吨',
      axisLine: { lineStyle: { color: '#546e7a' } },
      axisLabel: { color: '#cfd8dc' },
      splitLine: { lineStyle: { color: 'rgba(255,255,255,.08)' } },
    },
    series: [
      {
        name: '计划产量',
        type: 'line',
        smooth: true,
        data: trend.plan || [],
        itemStyle: { color: '#36cfc9' },
        areaStyle: { color: 'rgba(54,207,201,.15)' },
      },
      {
        name: '实际产量',
        type: 'line',
        smooth: true,
        data: trend.actual || [],
        itemStyle: { color: '#1677ff' },
        areaStyle: { color: 'rgba(22,119,255,.2)' },
      },
    ],
  }
})

// 柱状图：报警级别
const alertOption = computed(() => {
  const stats = overview.value.alert_stats || { info: 0, warning: 0, danger: 0 }
  return {
    tooltip: { trigger: 'axis' },
    legend: { textStyle: { color: '#cfd8dc' }, selectedMode: false },
    grid: { left: 50, right: 24, top: 40, bottom: 30 },
    xAxis: {
      type: 'category',
      data: ['提示', '一般', '严重'],
      axisLine: { lineStyle: { color: '#546e7a' } },
      axisLabel: { color: '#cfd8dc' },
    },
    yAxis: {
      type: 'value',
      axisLine: { lineStyle: { color: '#546e7a' } },
      axisLabel: { color: '#cfd8dc' },
      splitLine: { lineStyle: { color: 'rgba(255,255,255,.08)' } },
    },
    series: [
      {
        name: '报警数',
        type: 'bar',
        data: [
          { value: stats.info || 0, itemStyle: { color: '#909399' } },
          { value: stats.warning || 0, itemStyle: { color: '#e6a23c' } },
          { value: stats.danger || 0, itemStyle: { color: '#f56c6c' } },
        ],
        barWidth: '40%',
      },
    ],
  }
})

const headerStyle = { background: '#1b263b', color: '#cfd8dc', border: 'none' }
function rowClass() {
  return 'dark-row'
}

function levelText(lv) {
  return ({ 1: '提示', 2: '一般', 3: '严重' })[lv] || '未知'
}
function levelTag(lv) {
  return ({ 1: 'info', 2: 'warning', 3: 'danger' })[lv] || 'info'
}

// 加载数据
async function loadData() {
  loading.value = true
  try {
    const res = await dashboardOverview({ mine_id: 1 })
    overview.value = res.data || {}
    recentAlerts.value = res.data?.recent_alerts || []
  } catch (err) {
    ElMessage.error('看板数据加载失败')
  } finally {
    loading.value = false
  }
}

// 时钟
let timer = null
let dataTimer = null
function tick() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  currentTime.value = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

onMounted(() => {
  loadData()
  // 每 15 秒自动刷新看板数据（井下人数、报警、产量等随业务实时更新）
  dataTimer = setInterval(loadData, 15000)
  tick()
  timer = setInterval(tick, 1000)
})
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
  if (dataTimer) clearInterval(dataTimer)
})
</script>

<style scoped>
.dashboard-screen {
  padding: 16px;
  min-height: calc(100vh - 60px);
}

/* 顶部标题 */
.screen-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 20px;
  background: linear-gradient(135deg, #0d1b2a 0%, #1b263b 100%);
  border-radius: 8px;
  margin-bottom: 16px;
  color: #e0e6ed;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.header-title {
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 2px;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: #b0bec5;
}

/* 指标卡 */
.metric-row {
  display: grid;
  /* minmax(0,1fr)：禁止子项被长内容撑破等宽列，避免卡片凸出 */
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}
.metric-card {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 18px 20px;
  border-radius: 10px;
  color: #fff;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.25);
  min-width: 0;
  overflow: hidden;
}
/* 矿山图片卡片 */
.metric-mine {
  position: relative;
  overflow: hidden;
}
.metric-photo {
  position: absolute;
  inset: 0;
  background-size: cover;
  background-position: center;
  transition: transform .35s;
}
.metric-mine:hover .metric-photo {
  transform: scale(1.06);
}
.metric-shade {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    90deg,
    rgba(13, 27, 42, .92) 0%,
    rgba(13, 27, 42, .60) 55%,
    rgba(13, 27, 42, .28) 100%
  );
}
.metric-mine .metric-body {
  position: relative;
  z-index: 1;
}
.metric-icon {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.12);
  display: flex;
  align-items: center;
  justify-content: center;
}
.metric-label {
  font-size: 13px;
  opacity: 0.85;
}
.metric-body {
  min-width: 0;
  overflow: hidden;
}
.metric-value {
  font-size: 22px;
  font-weight: 700;
  margin-top: 4px;
  /* 超长数值单行截断，不撑破卡片（完整值悬浮可见） */
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.metric-unit {
  font-size: 12px;
  margin-left: 4px;
  opacity: 0.8;
}
.metric-sub {
  font-size: 11px;
  opacity: 0.72;
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 图表区 */
.chart-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 16px;
}
.chart-card {
  background: linear-gradient(135deg, #0d1b2a 0%, #1b263b 100%);
  border-radius: 8px;
  padding: 16px;
}
.chart-title {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #e0e6ed;
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 8px;
}
.chart {
  height: 320px;
  width: 100%;
}
.recent-alert .chart {
  height: auto;
}

/* 表格暗色样式 */
.dashboard-screen :deep(.dark-row) {
  background: transparent !important;
  color: #cfd8dc;
}
.dashboard-screen :deep(.dark-row:hover > td) {
  background: rgba(22, 119, 255, 0.15) !important;
}
.dashboard-screen :deep(.el-table) {
  background: transparent;
  color: #cfd8dc;
}
.dashboard-screen :deep(.el-table th.el-table__cell),
.dashboard-screen :deep(.el-table td.el-table__cell) {
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
  background: transparent;
}
.dashboard-screen :deep(.el-table--enable-row-hover .el-table__body tr:hover > td.el-table__cell) {
  background: rgba(22, 119, 255, 0.12) !important;
}
.dashboard-screen :deep(.el-table__inner-wrapper::before) {
  background-color: rgba(255, 255, 255, 0.1);
}

/* 响应式：大屏自适应 */
@media (max-width: 1280px) {
  .metric-row { grid-template-columns: repeat(2, 1fr); }
  .chart-row { grid-template-columns: 1fr; }
}
</style>
