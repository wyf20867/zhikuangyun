<template>
  <div class="page-container personnel-page">
    <div class="page-title">
      <el-icon><Location /></el-icon>
      <span>人员定位</span>
    </div>

    <!-- 顶部筛选 + 操作 -->
    <div class="filter-bar">
      <span class="filter-label">区域：</span>
      <el-select v-model="query.zone" placeholder="全部区域" clearable filterable style="width: 200px">
        <el-option
          v-for="z in zones"
          :key="z.value"
          :label="z.label"
          :value="z.value"
        />
      </el-select>
      <el-button type="primary" :icon="Search" @click="loadPositions">查询</el-button>
      <el-button :icon="Refresh" @click="resetQuery">重置</el-button>
      <el-button type="success" :icon="Plus" @click="openCheckin">入井登记</el-button>
    </div>

    <!-- 统计卡 -->
    <div class="stat-row">
      <div class="stat-card" v-for="s in stats" :key="s.label">
        <el-icon size="22" :color="s.color"><component :is="s.icon" /></el-icon>
        <div class="stat-body">
          <div class="stat-label">{{ s.label }}</div>
          <div class="stat-value">{{ s.value }}</div>
        </div>
      </div>
    </div>

    <div class="content-row">
      <!-- 井下平面解剖图 -->
      <el-card shadow="never" class="chart-card">
        <template #header>
          <div class="card-header">
            <span><el-icon><MapLocation /></el-icon> 井下人员实时位置</span>
            <el-tag size="small" type="info" effect="plain">定位数据由井下定位卡实时传回</el-tag>
          </div>
        </template>
        <div class="map-wrap">
          <!-- 平面解剖图层：与坐标系 1:1 对应（viewBox 即 400x300 米） -->
          <svg class="mine-map" viewBox="0 0 400 300" aria-hidden="true">
            <defs>
              <pattern id="grid" width="25" height="25" patternUnits="userSpaceOnUse">
                <path d="M25 0 L0 0 0 25" fill="none" stroke="#e9eef5" stroke-width=".5" />
              </pattern>
              <pattern id="gridMajor" width="100" height="100" patternUnits="userSpaceOnUse">
                <path d="M100 0 L0 0 0 100" fill="none" stroke="#dbe4ef" stroke-width=".9" />
              </pattern>
              <pattern id="coalHatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <rect width="8" height="8" fill="#f4f7fb" />
                <line x1="0" y1="0" x2="0" y2="8" stroke="#e2e9f2" stroke-width=".8" />
              </pattern>
              <pattern id="sleeper" width="24" height="14" patternUnits="userSpaceOnUse">
                <line x1="0" y1="0" x2="0" y2="14" stroke="#c8d2df" stroke-width=".8" />
              </pattern>
              <pattern id="support" width="14" height="10" patternUnits="userSpaceOnUse">
                <line x1="1" y1="2" x2="1" y2="8" stroke="#a9b7c8" stroke-width="1" />
              </pattern>
              <marker id="flow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
                <path d="M0 0 L6 3 L0 6 Z" fill="#8aa4ae" />
              </marker>
            </defs>

            <!-- 图纸底：坐标网格 + 图框 + 刻度 -->
            <rect x="0" y="0" width="400" height="300" fill="#f8fafc" />
            <rect x="0" y="0" width="400" height="300" fill="url(#grid)" />
            <rect x="0" y="0" width="400" height="300" fill="url(#gridMajor)" />
            <rect x="3" y="3" width="394" height="294" fill="none" stroke="#c9d6e5" stroke-width="1" />
            <g fill="#98a7b8" font-size="6" font-family="Arial, sans-serif">
              <text x="7" y="13">0</text>
              <text x="100" y="13" text-anchor="middle">100</text>
              <text x="200" y="13" text-anchor="middle">200</text>
              <text x="300" y="13" text-anchor="middle">300</text>
              <text x="393" y="13" text-anchor="end">400 m</text>
              <text x="6" y="103">100</text>
              <text x="6" y="203">200</text>
            </g>

            <!-- 主巷道（运输大巷）：双帮轮廓 + 双轨 + 枕木 + 中线 -->
            <g>
              <rect x="20" y="20" width="360" height="50" fill="#eef3f8" stroke="#93a4b8" stroke-width="1.1" />
              <rect x="30" y="36" width="340" height="14" fill="url(#sleeper)" />
              <line x1="30" y1="38" x2="370" y2="38" stroke="#a9b8c9" stroke-width=".8" />
              <line x1="30" y1="48" x2="370" y2="48" stroke="#a9b8c9" stroke-width=".8" />
              <line x1="22" y1="45" x2="378" y2="45" stroke="#c3cedb" stroke-width=".7" stroke-dasharray="6 5" />
              <rect x="176" y="52" width="48" height="16" fill="#e4ebf3" stroke="#9fb0c3" stroke-width=".8" />
              <text x="200" y="63" text-anchor="middle" fill="#6b7a8d" font-size="6.5">井底车场</text>
              <g fill="#f0d78d" stroke="#c3b57a" stroke-width=".5">
                <circle cx="60" cy="28" r="1.5" /><circle cx="140" cy="28" r="1.5" />
                <circle cx="260" cy="28" r="1.5" /><circle cx="340" cy="28" r="1.5" />
              </g>
              <text x="28" y="32" fill="#5f7186" font-size="8" font-weight="600">主巷道 · 运输大巷</text>
            </g>

            <!-- 联络巷 -->
            <g fill="#e9eff6" stroke="#a8b7c8" stroke-width=".9">
              <rect x="158" y="82" width="22" height="12" />
              <rect x="220" y="82" width="22" height="12" />
            </g>

            <!-- 主溜井（中央提升枢纽） -->
            <g>
              <rect x="180" y="70" width="40" height="45" fill="#e5ecf4" stroke="#8ea0b4" stroke-width="1" />
              <circle cx="200" cy="90" r="10.5" fill="#f8fafc" stroke="#7e91a7" stroke-width="1" />
              <circle cx="200" cy="90" r="4" fill="none" stroke="#a9b8ca" stroke-width=".8" />
              <line x1="200" y1="79" x2="200" y2="101" stroke="#8ea0b4" stroke-width=".8" />
              <line x1="189" y1="90" x2="211" y2="90" stroke="#8ea0b4" stroke-width=".8" />
              <g stroke="#9aabc0" stroke-width=".8" fill="none">
                <path d="M190 76 L200 66 L210 76" />
                <path d="M193 76 L207 76" />
              </g>
              <text x="200" y="111" text-anchor="middle" fill="#5f7186" font-size="7">主溜井</text>
            </g>

            <!-- 采区 A（西翼工作面）：煤层边界 + 工作面线 + 液压支架 -->
            <g>
              <rect x="40" y="115" width="120" height="140" fill="url(#coalHatch)" stroke="#aebdd0" stroke-width="1" stroke-dasharray="5 3" />
              <g stroke="#9fb0c3" stroke-width=".8">
                <line x1="52" y1="145" x2="148" y2="145" />
                <line x1="52" y1="180" x2="148" y2="180" />
                <line x1="52" y1="215" x2="148" y2="215" />
              </g>
              <g fill="url(#support)">
                <rect x="52" y="150" width="96" height="10" />
                <rect x="52" y="185" width="96" height="10" />
                <rect x="52" y="220" width="96" height="10" />
              </g>
              <line x1="100" y1="238" x2="100" y2="248" stroke="#8fa1b6" stroke-width=".8" marker-end="url(#flow)" />
              <text x="100" y="130" text-anchor="middle" fill="#5f7186" font-size="9" font-weight="600">采区 A · 西翼工作面</text>
              <text x="100" y="140" text-anchor="middle" fill="#9aa8b9" font-size="6.5">-420 m 水平</text>
            </g>

            <!-- 采区 B（东翼工作面） -->
            <g>
              <rect x="240" y="115" width="120" height="140" fill="url(#coalHatch)" stroke="#aebdd0" stroke-width="1" stroke-dasharray="5 3" />
              <g stroke="#9fb0c3" stroke-width=".8">
                <line x1="252" y1="145" x2="348" y2="145" />
                <line x1="252" y1="180" x2="348" y2="180" />
                <line x1="252" y1="215" x2="348" y2="215" />
              </g>
              <g fill="url(#support)">
                <rect x="252" y="150" width="96" height="10" />
                <rect x="252" y="185" width="96" height="10" />
                <rect x="252" y="220" width="96" height="10" />
              </g>
              <line x1="300" y1="238" x2="300" y2="248" stroke="#8fa1b6" stroke-width=".8" marker-end="url(#flow)" />
              <text x="300" y="130" text-anchor="middle" fill="#5f7186" font-size="9" font-weight="600">采区 B · 东翼工作面</text>
              <text x="300" y="140" text-anchor="middle" fill="#9aa8b9" font-size="6.5">-430 m 水平</text>
            </g>

            <!-- 回风巷 -->
            <g>
              <rect x="20" y="255" width="360" height="35" fill="#eef5f6" stroke="#8fa9b3" stroke-width="1.1" />
              <line x1="22" y1="272" x2="378" y2="272" stroke="#bcd0d5" stroke-width=".7" stroke-dasharray="6 5" />
              <g stroke="#7fa3ae" stroke-width=".8" marker-end="url(#flow)" opacity=".8">
                <line x1="60" y1="280" x2="76" y2="280" />
                <line x1="130" y1="280" x2="146" y2="280" />
                <line x1="200" y1="280" x2="216" y2="280" />
                <line x1="270" y1="280" x2="286" y2="280" />
                <line x1="330" y1="280" x2="346" y2="280" />
              </g>
              <text x="200" y="267" text-anchor="middle" fill="#5c7f88" font-size="9" font-weight="600">回风巷</text>
            </g>

            <!-- 测量控制点 -->
            <g fill="#8b9aad" font-size="6" font-family="Arial, sans-serif">
              <g stroke="#9fb0c3" stroke-width=".7">
                <path d="M28 88 h6 M31 85 v6" /><path d="M366 88 h6 M369 85 v6" />
                <path d="M28 238 h6 M31 235 v6" /><path d="M366 238 h6 M369 235 v6" />
              </g>
              <text x="37" y="90">M01</text><text x="355" y="90" text-anchor="end">M02</text>
              <text x="37" y="240">M03</text><text x="355" y="240" text-anchor="end">M04</text>
            </g>

            <!-- 指北针 -->
            <g transform="translate(378, 108)">
              <polygon points="0,-7 3.5,4 0,1.5 -3.5,4" fill="#6b7a8d" />
              <text x="0" y="13" text-anchor="middle" font-size="8" fill="#6b7a8d" font-weight="700">N</text>
            </g>

            <!-- 比例尺 / 图名 -->
            <g transform="translate(20, 292)">
              <line x1="0" y1="0" x2="100" y2="0" stroke="#6b7a8d" stroke-width="1" />
              <line x1="0" y1="-3" x2="0" y2="3" stroke="#6b7a8d" stroke-width="1" />
              <line x1="50" y1="-2" x2="50" y2="2" stroke="#6b7a8d" stroke-width=".8" />
              <line x1="100" y1="-3" x2="100" y2="3" stroke="#6b7a8d" stroke-width="1" />
              <rect x="0" y="0" width="50" height="2.5" fill="#6b7a8d" opacity=".7" />
              <text x="0" y="-5" font-size="6.5" fill="#7b899b">0</text>
              <text x="100" y="-5" text-anchor="end" font-size="6.5" fill="#7b899b">100 m</text>
            </g>
            <text x="380" y="292" text-anchor="end" font-size="7" fill="#8b9aad">采掘工程平面图 · 1:1000 · 标高 -460~-380 m</text>
          </svg>
          <v-chart class="scatter-chart" :option="scatterOption" autoresize />
        </div>
        <div class="map-legend">
          <span><i class="dot" style="background:#3b6ea8"></i>主巷道</span>
          <span><i class="dot" style="background:#6f6aa8"></i>主溜井</span>
          <span><i class="dot" style="background:#7b8794"></i>采区A</span>
          <span><i class="dot" style="background:#2f8f8f"></i>采区B</span>
          <span><i class="dot" style="background:#c07f3f"></i>回风巷</span>
          <span class="legend-note">坐标单位：米（X 0-400 · Y 0-300 · Z -460~-380）</span>
        </div>
      </el-card>

      <!-- 人员列表 -->
      <el-card shadow="never" class="list-card">
        <template #header>
          <div class="card-header">
            <span><el-icon><User /></el-icon> 人员列表</span>
            <el-input
              v-model="keyword"
              size="small"
              placeholder="搜索姓名/工号"
              clearable
              style="width: 180px"
            />
          </div>
        </template>
        <el-table
          v-loading="loading"
          :data="filteredList"
          class="pos-table"
          stripe
          border
          height="420"
          empty-text="暂无人员位置数据"
        >
          <el-table-column prop="worker_id" label="工号" width="50" align="center" />
          <el-table-column prop="worker" label="姓名" min-width="62" />
          <el-table-column prop="zone_code" label="区域" min-width="76" />
          <!-- 坐标：三位一体单行显示，数值统一保留 1 位小数压缩宽度 -->
          <el-table-column prop="coord" label="坐标 (X, Y, Z)" min-width="150">
            <template #default="{ row }">
              ({{ coordX(row) }}, {{ coordY(row) }}, {{ coordZ(row) }})
            </template>
          </el-table-column>
          <el-table-column prop="time" label="时间" min-width="88">
            <template #default="{ row }">
              {{ (row.time || '').slice(5, 16) }}
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </div>

    <!-- 定位记录管理 -->
    <el-card shadow="never" class="records-card">
      <template #header>
        <div class="card-header">
          <span><el-icon><List /></el-icon> 定位记录管理</span>
          <el-tag type="info" size="small">共 {{ trackTotal }} 条</el-tag>
        </div>
      </template>
      <el-table v-loading="trackLoading" :data="trackList" stripe border empty-text="暂无定位记录">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="worker" label="人员" width="110" />
        <el-table-column prop="zone_code" label="区域" width="110" />
        <el-table-column label="坐标 (X, Y, Z)" min-width="220">
          <template #default="{ row }">
            ({{ row.pos_x ?? '--' }}, {{ row.pos_y ?? '--' }}, {{ row.pos_z ?? '--' }})
          </template>
        </el-table-column>
        <el-table-column prop="track_time" label="定位时间" min-width="180" />
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openTrackEdit(row)">编辑</el-button>
            <el-button
              v-if="auth.role === 'admin'"
              type="danger"
              link
              @click="onTrackDelete(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pager">
        <el-pagination
          v-model:current-page="trackQuery.page"
          v-model:page-size="trackQuery.page_size"
          :total="trackTotal"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @size-change="loadTracks"
          @current-change="loadTracks"
        />
      </div>
    </el-card>

    <!-- 入井登记对话框 -->
    <el-dialog
      v-model="checkinVisible"
      title="入井登记"
      width="440px"
      :close-on-click-modal="false"
    >
      <el-form ref="checkinRef" :model="checkinForm" :rules="checkinRules" label-width="100px">
        <el-form-item label="工号" prop="worker_id">
          <el-select
            v-model="checkinForm.worker_id"
            placeholder="选择工号（可输入搜索）"
            filterable
            style="width: 100%"
          >
            <el-option
              v-for="u in workerOptions"
              :key="u.id"
              :label="`${u.id} - ${u.real_name || u.username}`"
              :value="u.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="区域编码" prop="zone_code">
          <el-select v-model="checkinForm.zone_code" placeholder="选择或输入区域" filterable allow-create default-first-option style="width: 100%">
            <el-option
              v-for="z in zones"
              :key="z.value"
              :label="z.label"
              :value="z.value"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="checkinVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitCheckin">提交</el-button>
      </template>
    </el-dialog>

    <!-- 编辑定位记录对话框 -->
    <el-dialog v-model="trackVisible" title="编辑定位记录" width="440px">
      <el-form ref="trackFormRef" :model="trackForm" :rules="trackRules" label-width="90px">
        <el-form-item label="区域" prop="zone_code">
          <el-select v-model="trackForm.zone_code" style="width: 100%" filterable allow-create>
            <el-option v-for="z in zoneOptions" :key="z" :label="z" :value="z" />
          </el-select>
        </el-form-item>
        <el-form-item label="X 坐标">
          <el-input-number v-model="trackForm.pos_x" :step="1" style="width: 100%" />
        </el-form-item>
        <el-form-item label="Y 坐标">
          <el-input-number v-model="trackForm.pos_y" :step="1" style="width: 100%" />
        </el-form-item>
        <el-form-item label="Z 坐标">
          <el-input-number v-model="trackForm.pos_z" :step="10" style="width: 100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="trackVisible = false">取消</el-button>
        <el-button type="primary" :loading="trackSubmitting" @click="submitTrackEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { ScatterChart, EffectScatterChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, VisualMapComponent } from 'echarts/components'
import {
  personnelPositions, personnelCheckin,
  personnelZones, personnelWorkers, personnelTracks, updateTrack, deleteTrack,
} from '@/api'
import { useAuthStore } from '@/stores/auth'

use([CanvasRenderer, ScatterChart, EffectScatterChart, GridComponent, TooltipComponent, LegendComponent, VisualMapComponent])

const auth = useAuthStore()
const loading = ref(false)
const submitting = ref(false)
const positionList = ref([])
const keyword = ref('')

// 区域字典：取定位记录中实际存在的区域，避免下拉与数据对不上
const zones = ref([])
const zoneOptions = ref([])

async function loadZones() {
  try {
    const res = await personnelZones()
    const list = res.data?.list || []
    zoneOptions.value = list
    zones.value = list.map((z) => ({ label: z, value: z }))
  } catch (err) {
    zones.value = []
    zoneOptions.value = []
  }
}

const query = reactive({ zone: '' })

// 统计卡
// 坐标统一保留 1 位小数：压缩单元格宽度，保证 X/Y/Z 在同一行内完整显示
const fmtCoord = (v) => (v === null || v === undefined || v === '' ? '--' : Number(v).toFixed(1))
const coordX = (row) => fmtCoord(row.x)
const coordY = (row) => fmtCoord(row.y)
const coordZ = (row) => fmtCoord(row.z)

const stats = computed(() => {
  const total = positionList.value.length
  // 后端返回字段为 zone_code / time，取值需与接口保持一致
  const zoneCount = new Set(positionList.value.map((p) => p.zone_code)).size
  const recent = positionList.value.filter((p) => {
    if (!p.time) return false
    const t = new Date(p.time).getTime()
    return Date.now() - t < 30 * 60 * 1000
  }).length
  return [
    { label: '井下总人数', value: total, icon: 'User', color: '#6b7280' },
    { label: '活跃区域', value: zoneCount, icon: 'Location', color: '#67c23a' },
    { label: '近 30 分钟活动', value: recent, icon: 'Timer', color: '#e6a23c' },
  ]
})

// 过滤后列表
const filteredList = computed(() => {
  if (!keyword.value) return positionList.value
  const kw = keyword.value.toLowerCase()
  return positionList.value.filter((p) =>
    (p.worker && p.worker.toLowerCase().includes(kw)) ||
    String(p.worker_id || '').toLowerCase().includes(kw),
  )
})

// 井下平面图散点层（坐标隐藏，用 SVG 平面图做底；坐标范围见后端 zones.py 规范）
const ZONE_COLORS = {
  主巷道: '#3b6ea8',
  主溜井: '#6f6aa8',
  采区A: '#7b8794',
  采区B: '#2f8f8f',
  回风巷: '#c07f3f',
}

const scatterOption = computed(() => {
  const data = positionList.value.map((p) => ({
    value: [p.x, p.y],
    name: p.worker || p.worker_id,
    zone: p.zone_code,
    z: p.z,
    itemStyle: {
      color: ZONE_COLORS[p.zone_code] || '#6b7280',
      borderColor: '#fff',
      borderWidth: 2,
      shadowBlur: 8,
      shadowColor: 'rgba(31,52,79,.35)',
    },
  }))
  return {
    tooltip: {
      trigger: 'item',
      backgroundColor: 'rgba(255,255,255,.97)',
      borderColor: '#cfe0f5',
      padding: [10, 14],
      textStyle: { color: '#1d2129' },
      formatter: (params) => {
        const d = params.data
        return (
          `<b style="font-size:13px">${d.name}</b><br/>` +
          `区域：${d.zone}<br/>` +
          `坐标：(X ${d.value[0]}, Y ${d.value[1]}, Z ${d.z ?? '--'})<br/>` +
          `<span style="color:#86909c;font-size:12px">定位数据由井下定位卡实时传回</span>`
        )
      },
    },
    // 坐标系与 SVG 平面图完全一致：0-400 / 0-300 全幅映射，因此人员点精确落在对应巷道/采区内
    // SVG 屏幕坐标 Y 向下，ECharts 默认 Y 向上，需 inverse 对齐，否则点位呈上下镜像
    grid: { left: 0, right: 0, top: 0, bottom: 0 },
    xAxis: { type: 'value', min: 0, max: 400, show: false },
    yAxis: { type: 'value', min: 0, max: 300, show: false, inverse: true },
    series: [
      {
        name: '人员位置',
        type: 'effectScatter',
        symbolSize: 11,
        rippleEffect: { scale: 1.8, brushType: 'stroke', period: 4 },
        data,
        emphasis: { scale: 1.25 },
      },
    ],
  }
})

async function loadPositions() {
  loading.value = true
  try {
    const res = await personnelPositions({ zone: query.zone })
    positionList.value = res.data?.positions || []
  } catch (err) {
    ElMessage.error('人员位置加载失败')
  } finally {
    loading.value = false
  }
}

function resetQuery() {
  query.zone = ''
  loadPositions()
}

// 入井登记
const checkinVisible = ref(false)
const checkinRef = ref(null)
const checkinForm = reactive({ worker_id: null, zone_code: '' })
const checkinRules = {
  worker_id: [{ required: true, message: '请选择工号', trigger: 'change' }],
  zone_code: [{ required: true, message: '请选择区域', trigger: 'change' }],
}

// 可选工号（label 展示「工号 - 姓名」）
const workerOptions = ref([])
async function loadWorkers() {
  try {
    const res = await personnelWorkers()
    workerOptions.value = res.data?.list || []
  } catch {
    workerOptions.value = []
  }
}

function openCheckin() {
  checkinForm.worker_id = null
  checkinForm.zone_code = ''
  if (!workerOptions.value.length) loadWorkers()
  checkinVisible.value = true
}

async function submitCheckin() {
  if (!checkinRef.value) return
  try {
    await checkinRef.value.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    await personnelCheckin({ ...checkinForm })
    ElMessage.success('入井登记成功')
    checkinVisible.value = false
    await loadPositions()
  } catch (err) {
    // 拦截器已提示
  } finally {
    submitting.value = false
  }
}

// ============ 定位记录管理（查/改/删） ============
const trackList = ref([])
const trackTotal = ref(0)
const trackLoading = ref(false)
const trackQuery = reactive({ page: 1, page_size: 10 })

async function loadTracks() {
  trackLoading.value = true
  try {
    const res = await personnelTracks({
      zone: query.zone || undefined,
      page: trackQuery.page,
      page_size: trackQuery.page_size,
    })
    trackList.value = res.data?.list || []
    trackTotal.value = res.data?.total || 0
  } catch (err) {
    trackList.value = []
  } finally {
    trackLoading.value = false
  }
}

const trackVisible = ref(false)
const trackSubmitting = ref(false)
const trackFormRef = ref(null)
const trackForm = reactive({ id: null, zone_code: '', pos_x: 0, pos_y: 0, pos_z: 0 })
const trackRules = {
  zone_code: [{ required: true, message: '请选择区域', trigger: 'change' }],
}

function openTrackEdit(row) {
  Object.assign(trackForm, {
    id: row.id, zone_code: row.zone_code,
    pos_x: row.pos_x ?? 0, pos_y: row.pos_y ?? 0, pos_z: row.pos_z ?? 0,
  })
  trackVisible.value = true
}

async function submitTrackEdit() {
  try {
    await trackFormRef.value?.validate()
  } catch {
    return
  }
  trackSubmitting.value = true
  try {
    await updateTrack(trackForm.id, {
      zone_code: trackForm.zone_code,
      pos_x: trackForm.pos_x, pos_y: trackForm.pos_y, pos_z: trackForm.pos_z,
    })
    ElMessage.success('定位记录已更新')
    trackVisible.value = false
    await Promise.all([loadTracks(), loadPositions(), loadZones()])
  } catch (err) {
    // 拦截器已提示
  } finally {
    trackSubmitting.value = false
  }
}

async function onTrackDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除「${row.worker}」在 ${row.zone_code} 的这条定位记录？`, '删除确认', { type: 'warning' })
  } catch (err) {
    return
  }
  try {
    await deleteTrack(row.id)
    ElMessage.success('定位记录已删除')
    await Promise.all([loadTracks(), loadPositions(), loadZones()])
  } catch (err) {
    // 拦截器已提示
  }
}

onMounted(() => {
  loadPositions()
  loadZones()
  loadTracks()
})
</script>

<style scoped>
.personnel-page {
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
.stat-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  margin-bottom: 16px;
}
.stat-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 20px;
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
}
.stat-label {
  color: #86909c;
  font-size: 13px;
}
.stat-value {
  font-size: 24px;
  font-weight: 700;
  color: #1d2129;
  margin-top: 2px;
}
.content-row {
  display: grid;
  /* 表格单行排版后只需约 430px，其余空间尽量给平面图 */
  grid-template-columns: 1.4fr 1fr;
  gap: 16px;
}
/* 人员列表：所有单元格强制单行，坐标 X/Y/Z 不再换行 */
.pos-table :deep(.el-table__cell) {
  white-space: nowrap;
}
.pos-table :deep(.cell) {
  white-space: nowrap;
  padding-left: 8px;
  padding-right: 8px;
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
.records-card {
  margin-top: 16px;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
/* 井下平面图容器：保持 4:3 与 viewBox 一致，SVG 与定位点 1:1 对齐 */
.map-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 4 / 3;
  border-radius: 10px;
  overflow: hidden;
  background: #f8fafc;
  border: 1px solid #dbe4ef;
  box-shadow: inset 0 1px 6px rgba(29, 33, 41, .06);
}
.mine-map {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
}
.scatter-chart {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
/* 图例说明行 */
.map-legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 10px;
  font-size: 12px;
  color: #4e5969;
}
.map-legend .dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 4px;
  vertical-align: middle;
}
.map-legend .legend-note {
  margin-left: auto;
  color: #86909c;
}
@media (max-width: 1100px) {
  .content-row { grid-template-columns: 1fr; }
  .stat-row { grid-template-columns: 1fr; }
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

.stat-card {
  background: linear-gradient(180deg,#fff,#fbfdff); border: 1px solid var(--zk-line);
  border-radius: 12px; padding: 16px 18px; box-shadow: var(--zk-shadow-1);
  transition: transform .2s, box-shadow .2s;
}
.stat-card:hover { transform: translateY(-2px); box-shadow: var(--zk-shadow-2); }
.stat-value { color: var(--zk-navy); font-size: 26px; font-weight: 700; font-variant-numeric: tabular-nums; }
.stat-label { color: var(--zk-text-2); }

</style>
