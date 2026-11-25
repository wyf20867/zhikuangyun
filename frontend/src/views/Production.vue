<template>
  <div class="page-container production-page">
    <div class="page-title">
      <el-icon><DataLine /></el-icon>
      <span>生产调度</span>
    </div>

    <!-- 顶部筛选 -->
    <div class="filter-bar">
      <span class="filter-label">矿山：</span>
      <el-select v-model="query.mine_id" placeholder="选择矿山" filterable style="width: 160px">
        <el-option label="一号矿" :value="1" />
      </el-select>
      <span class="filter-label">区间：</span>
      <el-select v-model="trendDays" filterable style="width: 140px" @change="loadTrend">
        <el-option label="近 7 天" :value="7" />
        <el-option label="近 14 天" :value="14" />
        <el-option label="近 30 天" :value="30" />
      </el-select>
      <el-button type="primary" :icon="Search" @click="onSearch">查询</el-button>
      <el-button :icon="Refresh" @click="resetQuery">重置</el-button>
      <el-button type="success" :icon="Plus" @click="openForm()">新建计划</el-button>
    </div>

    <!-- 产量趋势图 -->
    <el-card shadow="never" class="trend-card">
      <template #header>
        <div class="card-header">
          <span><el-icon><TrendCharts /></el-icon> 产量趋势（计划 vs 实际）</span>
          <el-tag type="info" size="small">
            累计计划 {{ trendSummary.planTotal }} / 实际 {{ trendSummary.actualTotal }} 吨
          </el-tag>
        </div>
      </template>
      <v-chart class="trend-chart" :option="trendOption" autoresize />
    </el-card>

    <!-- 计划列表 -->
    <el-card shadow="never" class="list-card">
      <template #header>
        <div class="card-header">
          <span><el-icon><List /></el-icon> 产量计划列表</span>
          <el-tag type="info" size="small">共 {{ total }} 条</el-tag>
        </div>
      </template>
      <el-table
        v-loading="loading"
        :data="planList"
        stripe
        border
        empty-text="暂无计划数据"
      >
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="plan_date" label="计划日期" width="115" />
        <el-table-column prop="shift" label="班次" width="95">
          <template #default="{ row }">
            {{ shiftText(row?.shift || row?.shift) }}
          </template>
        </el-table-column>
        <el-table-column prop="plan_output" label="计划产量(吨)" width="115" />
        <el-table-column prop="actual_output" label="实际产量(吨)" width="115" />
        <el-table-column label="完成率" min-width="150">
          <template #default="{ row }">
            <el-progress
              :percentage="completionRate(row)"
              :color="completionColor(row)"
              :stroke-width="14"
              :text-inside="true"
            />
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="planStatusTag(row.status)" size="small">
              {{ planStatusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openForm(row)">编辑</el-button>
            <el-button type="danger" link @click="onDelete(row)">删除</el-button>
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
          @current-change="loadOutputs"
        />
      </div>
    </el-card>

    <!-- 新建/编辑计划对话框 -->
    <el-dialog
      v-model="createVisible"
      :title="form.id ? '编辑产量计划' : '新建产量计划'"
      width="460px"
      :close-on-click-modal="false"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="110px">
        <el-form-item label="矿山" prop="mine_id">
          <el-select v-model="form.mine_id" placeholder="选择矿山" filterable style="width: 100%">
            <el-option label="一号矿" :value="1" />
          </el-select>
        </el-form-item>
        <el-form-item label="计划日期" prop="plan_date">
          <el-date-picker
            v-model="form.plan_date"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择日期"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="班次" prop="shift">
          <el-select v-model="form.shift" placeholder="选择班次" filterable style="width: 100%">
            <el-option label="早班" value="morning" />
            <el-option label="中班" value="evening" />
            <el-option label="夜班" value="night" />
          </el-select>
        </el-form-item>
        <el-form-item label="计划产量(吨)" prop="plan_output">
          <el-input-number
            v-model="form.plan_output"
            :min="0"
            :step="100"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="实际产量与状态由系统自动推进"
          description="完成率自创建日起每天 +10%，实际产量 = 计划产量 × 完成率；达到 100% 自动「已完成」，0% 为「待执行」，其余「进行中」。"
        />
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitCreate">提交</el-button>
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
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, AxisPointerComponent } from 'echarts/components'
import { listOutputs, createPlan, productionTrend, updatePlan, deletePlan } from '@/api'
import {
  TREND_TOOLTIP,
  TREND_LEGEND_ITEM,
  TREND_AXIS_LINE,
  TREND_AXIS_LABEL,
  trendSeries,
  GRID_SPLIT_X, GRID_SPLIT_Y,
} from '@/utils/chartPalette'

use([CanvasRenderer, LineChart, GridComponent, TooltipComponent, LegendComponent, AxisPointerComponent])

const loading = ref(false)
const submitting = ref(false)
const total = ref(0)
const planList = ref([])
const trend = ref({ dates: [], plan: [], actual: [] })
const trendDays = ref(7)

const query = reactive({
  mine_id: 1,
  page: 1,
  page_size: 10,
})

function shiftText(s) {
  return ({ morning: '早班', evening: '中班', night: '夜班' })[s] || s || '--'
}
function planStatusText(s) {
  return ({ 0: '待执行', 1: '进行中', 2: '已完成' })[s] ?? '--'
}
function planStatusTag(s) {
  return ({ 0: 'info', 1: 'warning', 2: 'success' })[s] || 'info'
}

function completionRate(row) {
  const p = Number(row.plan_output) || 0
  const a = Number(row.actual_output) || 0
  if (p <= 0) return 0
  return Math.min(Math.round((a / p) * 100), 100)
}
function completionColor(row) {
  const r = completionRate(row)
  if (r >= 90) return '#67c23a'
  if (r >= 75) return '#e6a23c'
  return '#f56c6c'
}

// 趋势图
const trendOption = computed(() => ({
  tooltip: TREND_TOOLTIP,
  legend: { ...TREND_LEGEND_ITEM, data: ['计划产量', '实际产量'] },
  grid: { left: 50, right: 30, top: 40, bottom: 30 },
  xAxis: {
    type: 'category',
    data: trend.value.dates || [],
    axisLine: TREND_AXIS_LINE,
    axisLabel: TREND_AXIS_LABEL,
    splitLine: GRID_SPLIT_X,
  },
  yAxis: {
    type: 'value',
    name: '吨',
    nameTextStyle: { color: '#9aa1ad', padding: [0, 0, 0, -28] },
    axisLine: TREND_AXIS_LINE,
    axisLabel: TREND_AXIS_LABEL,
    splitLine: GRID_SPLIT_Y,
  },
  series: [
    trendSeries('plan', '计划产量', trend.value.plan || []),
    trendSeries('actual', '实际产量', trend.value.actual || []),
  ],
}))

const trendSummary = computed(() => {
  const sum = (arr) => (arr || []).reduce((a, b) => a + Number(b || 0), 0)
  return {
    planTotal: sum(trend.value.plan),
    actualTotal: sum(trend.value.actual),
  }
})

async function loadTrend() {
  try {
    const res = await productionTrend({ mine_id: query.mine_id, days: trendDays.value })
    trend.value = res.data || { dates: [], plan: [], actual: [] }
  } catch (err) {
    ElMessage.error('产量趋势加载失败')
  }
}

async function loadOutputs() {
  loading.value = true
  try {
    const res = await listOutputs({
      mine_id: query.mine_id,
      page: query.page,
      page_size: query.page_size,
    })
    planList.value = res.data?.list || []
    total.value = res.data?.total || 0
  } catch (err) {
    ElMessage.error('计划列表加载失败')
  } finally {
    loading.value = false
  }
}

function onSearch() {
  query.page = 1
  Promise.all([loadTrend(), loadOutputs()])
}

function resetQuery() {
  query.mine_id = 1
  trendDays.value = 7
  query.page = 1
  Promise.all([loadTrend(), loadOutputs()])
}

// 新建 / 编辑计划（实际产量与状态由后端进度引擎维护，不可手调）
const createVisible = ref(false)
const formRef = ref(null)
const form = reactive({
  id: null,
  mine_id: 1,
  plan_date: '',
  plan_output: 0,
  shift: '',
})
const rules = {
  mine_id: [{ required: true, message: '请选择矿山', trigger: 'change' }],
  plan_date: [{ required: true, message: '请选择计划日期', trigger: 'change' }],
  shift: [{ required: true, message: '请选择班次', trigger: 'change' }],
  plan_output: [{ required: true, message: '请输入计划产量', trigger: 'blur' }],
}

function openForm(row) {
  if (row) {
    Object.assign(form, {
      id: row.id, mine_id: row.mine_id || 1, plan_date: row.plan_date,
      plan_output: Number(row.plan_output) || 0,
      shift: row.shift || '',
    })
  } else {
    Object.assign(form, {
      id: null, mine_id: query.mine_id || 1, plan_date: '',
      plan_output: 0, shift: '',
    })
  }
  createVisible.value = true
}

async function submitCreate() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  submitting.value = true
  try {
    if (form.id) {
      await updatePlan(form.id, {
        mine_id: form.mine_id, plan_date: form.plan_date,
        plan_output: form.plan_output,
        shift: form.shift,
      })
      ElMessage.success('计划已更新')
    } else {
      await createPlan({ ...form })
      ElMessage.success('计划创建成功')
      query.page = 1
    }
    createVisible.value = false
    await Promise.all([loadTrend(), loadOutputs()])
  } catch (err) {
    // 拦截器已提示
  } finally {
    submitting.value = false
  }
}

// 删除计划
async function onDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除 ${row.plan_date} 的产量计划？`, '删除确认', { type: 'warning' })
  } catch (err) {
    return
  }
  try {
    await deletePlan(row.id)
    ElMessage.success('计划已删除')
    await Promise.all([loadTrend(), loadOutputs()])
  } catch (err) {
    // 拦截器已提示
  }
}

onMounted(() => {
  Promise.all([loadTrend(), loadOutputs()])
})
</script>

<style scoped>
.production-page {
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
.trend-card,
.list-card {
  margin-bottom: 16px;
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
.trend-chart {
  height: 320px;
  width: 100%;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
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

.list-card .el-table, .trend-card .el-table { border-radius: 10px; }

</style>
