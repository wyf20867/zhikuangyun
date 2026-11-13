<template>
  <div class="dashboard-screen" v-loading="loading">
    <!-- 顶部标题栏 -->
    <div class="screen-header">
      <div class="header-left">
        <el-icon size="28" color="#2f6b9d"><Mine /></el-icon>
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
  AxisPointerComponent,
} from 'echarts/components'
import { dashboardOverview } from '@/api'
import mineHero from '@/assets/mine-hero.png'
import {
  TREND_TOOLTIP,
  TREND_LEGEND_ITEM,
  TREND_AXIS_LINE,
  TREND_AXIS_LABEL,
  TREND_SPLIT_LINE,
  trendSeries,
} from '@/utils/chartPalette'

use([
  CanvasRenderer,
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  TitleComponent,
  AxisPointerComponent,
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
    bg: 'linear-gradient(135deg,#2f6f52,#2f6b9d)',
    img: true,
  },
  {
    label: '安全天数',
    value: overview.value.safe_days ?? '--',
    unit: ' 天',
    icon: 'Calendar',
    bg: 'linear-gradient(135deg,#285c88,#6191b8)',
  },
  {
    label: '井下人数',
    value: overview.value.underground_count ?? '--',
    unit: ' 人',
    icon: 'User',
    bg: 'linear-gradient(135deg,#6191b8,#a3d4bc)',
  },
  {
    label: '本月产量',
    value: fmtNum(overview.value.actual_output),
    unit: ' 吨',
    sub: `计划 ${fmtNum(overview.value.plan_output)} 吨`,
    icon: 'DataLine',
    bg: 'linear-gradient(135deg,#2f6b9d,#6191b8)',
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
    tooltip: TREND_TOOLTIP,
    legend: { ...TREND_LEGEND_ITEM, data: ['计划产量', '实际产量'] },
    grid: { left: 50, right: 24, top: 40, bottom: 30 },
    xAxis: {
      type: 'category',
      data: trend.dates || [],
      axisLine: TREND_AXIS_LINE,
      axisLabel: TREND_AXIS_LABEL,
    },
    yAxis: {
      type: 'value',
      name: '吨',
      nameTextStyle: { color: '#9aa1ad', padding: [0, 0, 0, -28] },
      axisLine: TREND_AXIS_LINE,
      axisLabel: TREND_AXIS_LABEL,
      splitLine: TREND_SPLIT_LINE,
    },
    series: [
      trendSeries('plan', '计划产量', trend.plan || []),
      trendSeries('actual', '实际产量', trend.actual || []),
    ],
  }
})

// 柱状图：报警级别
const alertOption = computed(() => {
  const stats = overview.value.alert_stats || { info: 0, warning: 0, danger: 0 }
  return {
    tooltip: { trigger: 'axis' },
    legend: { textStyle: { color: '#4b5563' }, selectedMode: false },
    grid: { left: 50, right: 24, top: 40, bottom: 30 },
    xAxis: {
      type: 'category',
      data: ['提示', '一般', '严重'],
      axisLine: { lineStyle: { color: '#d3d7de' } },
      axisLabel: { color: '#6b7280' },
    },
    yAxis: {
      type: 'value',
      axisLine: { lineStyle: { color: '#d3d7de' } },
      axisLabel: { color: '#6b7280' },
      splitLine: { lineStyle: { color: 'rgba(31,36,48,.06)' } },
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

const headerStyle = { background: '#fafafa', color: '#1f2430', border: 'none' }
function rowClass() {
  return ''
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
  padding: 4px;
  min-height: 100%;
}

/* 顶部标题：白色卡片 */
.screen-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 20px;
  background: #fff;
  border: 1px solid var(--zk-border, #ebedf0);
  border-radius: 12px;
  margin-bottom: 16px;
  color: #1f2430;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.header-title {
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 1px;
  background: linear-gradient(135deg, #1f4a6e, #2f6b9d);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #6b7280;
}

/* 指标卡 */
.metric-row {
  display: grid;
  /* minmax(0,1fr)：禁止子项被长内容撑破等宽列，避免卡片凸出 */
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}
.metric-card {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 18px 20px;
  border-radius: 12px;
  color: #fff;
  box-shadow: 0 2px 8px rgba(31, 36, 48, 0.08);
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
    rgba(75, 85, 99, .88) 0%,
    rgba(75, 85, 99, .55) 55%,
    rgba(75, 85, 99, .22) 100%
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
  background: rgba(255, 255, 255, 0.18);
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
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

/* 图表区：白色卡片 */
.chart-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 16px;
}
.chart-card {
  background: #fff;
  border: 1px solid var(--zk-border, #ebedf0);
  border-radius: 12px;
  padding: 16px;
}
.chart-title {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #1f2430;
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 8px;
}
/* 标题加一条蓝→橙渐变竖线，图标加同色系浅底衬，与趋势图配色呼应 */
.chart-title::before {
  content: '';
  width: 3px;
  height: 15px;
  border-radius: 2px;
  flex: none;
  background: linear-gradient(180deg, #2f7de1, #e6a23c);
}
.chart-title .el-icon {
  color: #2f7de1;
  padding: 4px;
  border-radius: 6px;
  box-sizing: content-box;
  background: linear-gradient(135deg, rgba(47,125,225,.12), rgba(230,162,60,.12));
}
.chart {
  height: 320px;
  width: 100%;
}
.recent-alert .chart {
  height: auto;
}

/* 响应式：大屏自适应 */
@media (max-width: 1280px) {
  .metric-row { grid-template-columns: repeat(2, 1fr); }
  .chart-row { grid-template-columns: 1fr; }
}
</style>
