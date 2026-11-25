<template>
  <div class="page dashboard-screen" v-loading="loading">
    <!-- 页头：标语 + 标题 + 副标题 + 右侧时钟 -->
    <div class="dash-head">
      <div>
        <div class="eyebrow"><span class="eyebrow-line"></span>OPERATION DASHBOARD</div>
        <h1 class="dash-title">智慧矿山运营中心</h1>
        <p class="dash-sub">生产、安全、人员与设备运行态势一屏统览 · 数据每 15 秒自动刷新</p>
      </div>
      <div class="dash-clock">
        <div class="clock-date">{{ clockDate }}</div>
        <div class="clock-time"><el-icon><Clock /></el-icon><span>{{ clockOnly }}</span></div>
      </div>
    </div>

    <!-- 焦点区：矿山实景主卡 + 三张渐变指标卡 -->
    <div class="focus-grid">
      <!-- 主卡：矿山实景 -->
      <div class="hero-card">
        <div class="hero-photo" :style="{ backgroundImage: `url(${mineHero})` }"></div>
        <div class="hero-shade"></div>
        <div class="hero-content">
          <div class="hero-top">
            <span class="hero-eyebrow"><el-icon><Coin /></el-icon> 当前矿区</span>
            <span class="hero-live"><i></i>安全运行中</span>
          </div>
          <div class="hero-name" :title="overview.mine_name">{{ overview.mine_name || '--' }}</div>
          <div class="hero-days">
            <span class="hd-num">{{ overview.safe_days ?? 0 }}</span>
            <span class="hd-unit">天</span>
            <span class="hd-label">连续安全生产</span>
          </div>
          <div class="hero-stats">
            <div><b>{{ overview.underground_count ?? 0 }}</b><span>井下作业人数</span></div>
            <div><b>{{ overview.pending_alerts ?? 0 }}</b><span>待处理报警</span></div>
            <div><b>{{ deviceOnline }}</b><span>设备在线率</span></div>
          </div>
        </div>
      </div>

      <!-- 本月产量 -->
      <div class="stat-card stat-output">
        <div class="sc-top">
          <span class="sc-ico"><el-icon><DataLine /></el-icon></span>
          <span class="sc-trend">本月累计</span>
        </div>
        <div class="sc-label">本月产量</div>
        <div class="sc-value">{{ fmtNum(overview.actual_output) }}<span class="sc-unit">吨</span></div>
        <div class="sc-bar"><i :style="{ width: completionRate + '%' }"></i></div>
        <div class="sc-foot">计划 {{ fmtNum(overview.plan_output) }} 吨 · 完成 {{ completionRate }}%</div>
      </div>

      <!-- 完成率 -->
      <div class="stat-card stat-rate">
        <div class="sc-top">
          <span class="sc-ico"><el-icon><TrendCharts /></el-icon></span>
          <span class="sc-badge">{{ rateLabel }}</span>
        </div>
        <div class="sc-label">产量完成率</div>
        <div class="sc-value">{{ completionRate }}<span class="sc-unit">%</span></div>
        <div class="sc-ring" :style="{ background: ringStyle }"><i><el-icon><Check /></el-icon></i></div>
        <div class="sc-foot">实际 / 计划产量</div>
      </div>

      <!-- 未处理报警 -->
      <div class="stat-card stat-alert">
        <div class="sc-top">
          <span class="sc-ico"><el-icon><Warning /></el-icon></span>
          <span class="sc-pulse"><i></i>需跟进</span>
        </div>
        <div class="sc-label">未处理报警</div>
        <div class="sc-value">{{ overview.pending_alerts ?? 0 }}<span class="sc-unit">条</span></div>
        <div class="sc-levels">
          <span><i class="lv-info"></i>提示 {{ alertStats.info ?? 0 }}</span>
          <span><i class="lv-warn"></i>一般 {{ alertStats.warning ?? 0 }}</span>
          <span><i class="lv-danger"></i>严重 {{ alertStats.danger ?? 0 }}</span>
        </div>
      </div>
    </div>

    <!-- 图表区 -->
    <div class="grid grid-2" style="margin-top: 16px">
      <div class="card card-pad">
        <div class="section-title">近 7 天产量趋势 <small>计划 vs 实际 · 单位：吨</small></div>
        <v-chart class="chart" :option="trendOption" autoresize />
      </div>
      <div class="card card-pad">
        <div class="section-title">报警级别分布 <small>提示 / 一般 / 严重</small></div>
        <v-chart class="chart" :option="alertOption" autoresize />
      </div>
    </div>

    <!-- 报警动态 -->
    <div class="card card-pad" style="margin-top: 16px">
      <div class="section-title">最近报警动态 <small>按发生时间倒序</small></div>
      <div class="alert-table">
        <div class="at-head">
          <span>类型</span><span>级别</span><span>区域</span><span>描述</span><span>时间</span><span>状态</span>
        </div>
        <div
          v-for="a in recentAlerts.slice(0, 5)"
          :key="a.id"
          class="at-row"
          title="点击跳转到安全监测中的这条报警"
          @click="goAlert(a)"
        >
          <span class="at-type"><i class="feed-dot" :class="alertDot(a.level)"></i>{{ a.alert_type }}</span>
          <span><el-tag :type="levelTag(a.level)" size="small" effect="plain">{{ levelText(a.level) }}</el-tag></span>
          <span>{{ a.zone }}</span>
          <span class="at-msg">{{ a.message }}</span>
          <span class="at-time">{{ a.occurred_at }}</span>
          <span :class="a.status === 1 ? 'at-done' : 'at-pending'">{{ a.status === 1 ? '已处理' : '未处理' }}</span>
        </div>
        <div v-if="!recentAlerts.length" class="empty">暂无报警数据</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart, BarChart } from 'echarts/charts'
import {
  GridComponent, TooltipComponent, LegendComponent, TitleComponent, AxisPointerComponent,
} from 'echarts/components'
import { dashboardOverview } from '@/api'
import mineHero from '@/assets/mine-hero.png'
import {
  TREND_TOOLTIP, TREND_LEGEND_ITEM, TREND_AXIS_LINE, TREND_AXIS_LABEL, trendSeries,
  barGradient, GRID_SPLIT_X, GRID_SPLIT_Y,
} from '@/utils/chartPalette'

use([CanvasRenderer, LineChart, BarChart, GridComponent, TooltipComponent, LegendComponent, TitleComponent, AxisPointerComponent])

const router = useRouter()

const loading = ref(false)
const overview = ref({})
const recentAlerts = ref([])
const currentTime = ref('')

const clockDate = computed(() => currentTime.value.split(' ')[0] || '')
const clockOnly = computed(() => currentTime.value.split(' ')[1] || '')
const alertStats = computed(() => overview.value.alert_stats || { info: 0, warning: 0, danger: 0 })
const deviceOnline = computed(() => overview.value.device_online_rate ?? '96%')
const completionRate = computed(() => {
  const actual = Number(overview.value.actual_output || 0)
  const plan = Number(overview.value.plan_output || 0)
  return plan > 0 ? Math.min(100, Math.round((actual / plan) * 100)) : 0
})
const rateLabel = computed(() => {
  const r = completionRate.value
  return r >= 90 ? '达标' : r >= 70 ? '进行中' : '待提升'
})
const ringStyle = computed(() => `conic-gradient(#3a7cb5 ${completionRate.value}%, rgba(255,255,255,.18) 0)`)

function fmtNum(v) {
  const n = Number(v || 0)
  if (!isFinite(n)) return String(v ?? '--')
  if (Math.abs(n) >= 10000) return `${(n / 10000).toFixed(2)}万`
  return String(Math.round(n * 100) / 100)
}

const trendOption = computed(() => {
  const trend = overview.value.trend || { dates: [], plan: [], actual: [] }
  return {
    tooltip: TREND_TOOLTIP,
    legend: { ...TREND_LEGEND_ITEM, data: ['计划产量', '实际产量'] },
    grid: { left: 50, right: 24, top: 40, bottom: 30 },
    xAxis: { type: 'category', data: trend.dates || [], axisLine: TREND_AXIS_LINE, axisTick: { show: false }, axisLabel: { ...TREND_AXIS_LABEL, fontSize: 11 }, splitLine: GRID_SPLIT_X },
    yAxis: { type: 'value', name: '吨', nameTextStyle: { color: '#9aa1ad', padding: [0, 0, 0, -28] }, axisLine: { show: false }, axisLabel: { ...TREND_AXIS_LABEL, fontSize: 11 }, splitLine: GRID_SPLIT_Y },
    series: [trendSeries('plan', '计划产量', trend.plan || []), trendSeries('actual', '实际产量', trend.actual || [])],
  }
})

const alertOption = computed(() => {
  const stats = alertStats.value
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { textStyle: { color: '#4b5563' }, selectedMode: false, top: 2 },
    grid: { left: 44, right: 20, top: 40, bottom: 30 },
    xAxis: { type: 'category', data: ['提示', '一般', '严重'], axisLine: { lineStyle: { color: '#d3d7de' } }, axisTick: { show: false }, axisLabel: { color: '#6b7280', fontSize: 11 }, splitLine: GRID_SPLIT_X },
    yAxis: { type: 'value', axisLine: { show: false }, axisLabel: { color: '#6b7280', fontSize: 11 }, splitLine: GRID_SPLIT_Y },
    series: [{
      name: '报警数', type: 'bar', barWidth: '46%',
      // 柱顶数值标签：一眼读出数量，不依赖 Y 轴估算
      label: { show: true, position: 'top', color: '#4b5563', fontSize: 12, fontWeight: 600 },
      data: [
        { value: stats.info || 0, itemStyle: { color: barGradient('#a9c8e2', '#5b8fbd'), borderRadius: [6, 6, 0, 0] } },
        { value: stats.warning || 0, itemStyle: { color: barGradient('#f0c677', '#d18f1c'), borderRadius: [6, 6, 0, 0] } },
        { value: stats.danger || 0, itemStyle: { color: barGradient('#ef9a80', '#cf4f2f'), borderRadius: [6, 6, 0, 0] } },
      ],
    }],
  }
})

function goAlert(a) {
  router.push({ path: '/safety', query: { alert_id: a.id } })
}
function levelText(lv) { return ({ 1: '提示', 2: '一般', 3: '严重' })[lv] || '未知' }
function levelTag(lv) { return ({ 1: 'info', 2: 'warning', 3: 'danger' })[lv] || 'info' }
function alertDot(lv) { return ({ 3: 'danger', 2: 'warn', 1: 'ok' })[lv] || '' }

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

let timer = null
let dataTimer = null
function tick() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  currentTime.value = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}
onMounted(() => {
  loadData()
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
.dashboard-screen { min-height: 100%; }

/* 页头 */
.dash-head {
  display: flex; align-items: flex-end; justify-content: space-between; gap: 16px;
  margin-bottom: 18px;
}
.eyebrow {
  display: flex; align-items: center; gap: 8px;
  font-size: 11px; font-weight: 700; letter-spacing: 2px; color: var(--zk-primary);
}
.eyebrow-line { width: 18px; height: 2px; border-radius: 2px; background: var(--zk-primary); }
.dash-title { font-size: 24px; font-weight: 700; color: var(--zk-navy); margin-top: 6px; letter-spacing: -.3px; }
.dash-sub { font-size: 13px; color: var(--zk-text-2); margin-top: 6px; }
.dash-clock {
  flex: none; text-align: right; padding: 9px 15px; background: #fff;
  border: 1px solid var(--zk-line); border-radius: 10px; box-shadow: var(--zk-shadow-1);
}
.clock-date { font-size: 12px; color: var(--zk-text-3); }
.clock-time {
  display: flex; align-items: center; justify-content: flex-end; gap: 7px;
  margin-top: 2px; font-size: 17px; font-weight: 700; color: var(--zk-primary);
  font-variant-numeric: tabular-nums;
}
.clock-time .el-icon { color: #9fb8cd; font-size: 15px; }

/* 焦点区 */
.focus-grid {
  display: grid; grid-template-columns: 2fr 1fr 1fr 1fr; gap: 16px;
}
.hero-card {
  position: relative; border-radius: 16px; overflow: hidden; color: #fff;
  min-height: 234px; box-shadow: 0 8px 24px rgba(24,39,75,.18);
}
.hero-photo { position: absolute; inset: 0; background-size: cover; background-position: center; transition: transform .5s; }
.hero-card:hover .hero-photo { transform: scale(1.05); }
.hero-shade {
  position: absolute; inset: 0;
  background: linear-gradient(105deg, rgba(11,39,73,.94) 0%, rgba(18,58,104,.82) 48%, rgba(13,94,138,.5) 100%);
}
.hero-content { position: relative; z-index: 1; height: 100%; padding: 20px 22px; display: flex; flex-direction: column; }
.hero-top { display: flex; align-items: center; justify-content: space-between; }
.hero-eyebrow {
  display: inline-flex; align-items: center; gap: 6px; font-size: 12px;
  padding: 4px 10px; border-radius: 999px; background: rgba(255,255,255,.14);
  border: 1px solid rgba(255,255,255,.2); color: #dcecf7;
}
.hero-live { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: #bfe6d1; }
.hero-live i { width: 7px; height: 7px; border-radius: 50%; background: #4ade80; box-shadow: 0 0 0 3px rgba(74,222,128,.18); }
.hero-name { font-size: 21px; font-weight: 700; margin-top: 14px; letter-spacing: .5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hero-days { display: flex; align-items: baseline; gap: 6px; margin-top: 6px; }
.hd-num { font-size: 40px; font-weight: 700; line-height: 1; font-variant-numeric: tabular-nums; }
.hd-unit { font-size: 14px; color: #cfe4f5; }
.hd-label { font-size: 12px; color: #9fc3de; margin-left: 4px; }
.hero-stats {
  display: flex; gap: 26px; margin-top: auto; padding-top: 14px;
  border-top: 1px solid rgba(255,255,255,.16);
}
.hero-stats b { display: block; font-size: 18px; font-weight: 700; }
.hero-stats span { font-size: 11px; color: #9fc3de; }

/* 渐变指标卡 */
.stat-card {
  position: relative; border-radius: 16px; padding: 18px 18px 16px; color: #fff;
  overflow: hidden; min-height: 234px; box-shadow: 0 6px 18px rgba(24,39,75,.14);
  transition: transform .2s, box-shadow .2s;
}
.stat-card:hover { transform: translateY(-3px); box-shadow: 0 12px 26px rgba(24,39,75,.22); }
.stat-output { background: linear-gradient(150deg, #3a7cb5, #285c88); }
.stat-rate { background: linear-gradient(150deg, #356f9f, #224c70); }
.stat-alert { background: linear-gradient(150deg, #d9603f, #b8432c); }
.stat-card::after {
  content: ''; position: absolute; right: -28px; bottom: -34px;
  width: 110px; height: 110px; border-radius: 50%; background: rgba(255,255,255,.07);
}
.sc-top { display: flex; align-items: center; justify-content: space-between; }
.sc-ico {
  width: 38px; height: 38px; border-radius: 11px; display: inline-flex;
  align-items: center; justify-content: center; font-size: 18px;
  background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.18);
}
.sc-trend { display: inline-flex; align-items: center; gap: 2px; font-size: 11px; color: #d7f0e0; background: rgba(255,255,255,.14); padding: 3px 7px; border-radius: 999px; }
.sc-badge { font-size: 11px; color: #fff; background: rgba(255,255,255,.16); padding: 3px 9px; border-radius: 999px; }
.sc-pulse { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: #ffe4dc; }
.sc-pulse i { width: 6px; height: 6px; border-radius: 50%; background: #ffe0d6; animation: blink 1.6s infinite; }
@keyframes blink { 0%,100% { opacity: 1; } 50% { opacity: .3; } }
.sc-label { font-size: 13px; opacity: .85; margin-top: 14px; }
.sc-value { font-size: 28px; font-weight: 700; margin-top: 5px; white-space: nowrap; font-variant-numeric: tabular-nums; }
.sc-unit { font-size: 13px; margin-left: 5px; opacity: .8; font-weight: 500; }
.sc-bar { height: 5px; border-radius: 3px; background: rgba(255,255,255,.22); margin-top: 12px; overflow: hidden; }
.sc-bar i { display: block; height: 100%; border-radius: 3px; background: #fff; }
.sc-foot { font-size: 11px; opacity: .78; margin-top: 9px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.sc-levels { display: flex; gap: 10px; margin-top: 14px; font-size: 11px; opacity: .92; flex-wrap: wrap; }
.sc-levels span { display: inline-flex; align-items: center; gap: 4px; }
.sc-levels i { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
.lv-info { background: #cfe4f5; }
.lv-warn { background: #ffd88a; }
.lv-danger { background: #ffb3a3; }
.sc-ring {
  position: absolute; right: 16px; bottom: 16px; width: 52px; height: 52px;
  border-radius: 50%; display: flex; align-items: center; justify-content: center;
}
.sc-ring i { width: 40px; height: 40px; border-radius: 50%; background: rgba(34,76,112,.92); display: flex; align-items: center; justify-content: center; font-size: 16px; }

/* 图表 */
.chart { height: 330px; width: 100%; }

/* 报警动态表 */
.alert-table { margin-top: 4px; }
.at-head, .at-row {
  display: grid; grid-template-columns: 1.1fr .7fr .9fr 2.2fr 1.3fr .7fr;
  align-items: center; gap: 10px; padding: 10px 6px; font-size: 13px;
}
.at-head { color: var(--zk-text-3); font-size: 12px; border-bottom: 1px solid var(--zk-line); }
.at-row { border-bottom: 1px dashed #eef2f7; cursor: pointer; }
.at-row:last-child { border-bottom: none; }
.at-row:hover { background: #f8fbff; border-radius: 8px; }
.at-type { display: flex; align-items: center; gap: 8px; font-weight: 500; }
.at-msg { color: var(--zk-text-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.at-time { color: var(--zk-text-3); font-size: 12px; font-variant-numeric: tabular-nums; }
.at-done { color: var(--zk-success); }
.at-pending { color: var(--zk-danger); font-weight: 600; }
.empty { color: var(--zk-text-3); text-align: center; padding: 32px 0; }

@media (max-width: 1280px) {
  .focus-grid { grid-template-columns: 1fr 1fr; }
  .hero-card { grid-column: span 2; }
}
</style>
