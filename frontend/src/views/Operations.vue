<template>
  <div class="page-container operations-page">
    <div class="page-title">
      <el-icon><Setting /></el-icon>
      <span>无人化作业</span>
    </div>

    <!-- 顶部筛选 -->
    <div class="filter-bar">
      <span class="filter-label">任务类型：</span>
      <el-select v-model="query.task_type" placeholder="全部类型" clearable filterable style="width: 160px">
        <el-option
          v-for="t in taskTypes"
          :key="t.value"
          :label="t.label"
          :value="t.value"
        />
      </el-select>
      <span class="filter-label">状态：</span>
      <el-select v-model="query.status" placeholder="全部状态" clearable filterable style="width: 140px">
        <el-option
          v-for="s in statusList"
          :key="s.value"
          :label="s.label"
          :value="s.value"
        />
      </el-select>
      <el-button type="primary" :icon="Search" @click="onSearch">查询</el-button>
      <el-button :icon="Refresh" @click="resetQuery">重置</el-button>
      <el-button type="success" :icon="Plus" @click="openForm()">新建任务</el-button>
    </div>

    <!-- 任务列表 -->
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span><el-icon><List /></el-icon> 任务列表</span>
          <el-tag type="info" size="small">共 {{ total }} 条</el-tag>
        </div>
      </template>
      <el-table
        v-loading="loading"
        :data="taskList"
        stripe
        border
        empty-text="暂无任务数据"
      >
        <el-table-column prop="task_no" label="任务编号" width="110" />
        <el-table-column prop="task_type" label="类型" width="100">
          <template #default="{ row }">
            {{ taskTypeText(row.task_type) }}
          </template>
        </el-table-column>
        <el-table-column prop="equipment_no" label="设备" width="95" />
        <el-table-column prop="route" label="路线" min-width="110" show-overflow-tooltip />
        <el-table-column prop="shift" label="班次" width="80">
          <template #default="{ row }">
            {{ shiftText(row.shift) }}
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="80">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status)" size="small">
              {{ statusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" min-width="140">
          <template #default="{ row }">
            {{ (row.created_at || '').slice(5, 16) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="230" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.status === 0"
              type="warning"
              size="small"
              @click="changeStatus(row, 1)"
            >
              开始执行
            </el-button>
            <el-button
              v-if="row.status === 1"
              type="success"
              size="small"
              @click="changeStatus(row, 2)"
            >
              完成任务
            </el-button>
            <el-button
              v-if="row.status === 0 || row.status === 1"
              type="danger"
              size="small"
              plain
              @click="changeStatus(row, 3)"
            >
              取消
            </el-button>
            <el-button
              v-if="row.status === 0 || row.status === 1"
              type="primary"
              size="small"
              plain
              @click="openForm(row)"
            >
              编辑
            </el-button>
            <el-button type="danger" size="small" plain @click="onDelete(row)">删除</el-button>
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
          @current-change="loadTasks"
        />
      </div>
    </el-card>

    <!-- 新建/编辑任务对话框 -->
    <el-dialog
      v-model="createVisible"
      :title="form.id ? '编辑任务' : '新建任务'"
      width="500px"
      :close-on-click-modal="false"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="任务类型" prop="task_type">
          <el-select v-model="form.task_type" placeholder="选择任务类型" filterable style="width: 100%">
            <el-option
              v-for="t in taskTypes"
              :key="t.value"
              :label="`${t.label}（${t.prefix}）`"
              :value="t.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="设备编号" prop="equipment_no">
          <el-input
            v-model="form.equipment_no"
            :placeholder="typeSpec(form.task_type) ? `留空自动生成，或填 ${typeSpec(form.task_type).prefix}001` : '留空自动生成'"
            clearable
          />
          <div v-if="typeSpec(form.task_type)" class="form-tip">
            {{ typeSpec(form.task_type).label }}：留空自动生成下一个编号（{{ typeSpec(form.task_type).prefix }} + 最大序号+1）
          </div>
        </el-form-item>
        <el-form-item label="路线" prop="route">
          <!-- 预设路线下拉（与作业类型联动，自动填入），也可手动输入自定义路线 -->
          <el-select
            v-model="form.route"
            filterable
            allow-create
            default-first-option
            :placeholder="typeSpec(form.task_type) ? '自动填入预设路线，可更换' : '先选择任务类型'"
            style="width: 100%"
          >
            <el-option
              v-for="r in typeSpec(form.task_type)?.routes || []"
              :key="r"
              :label="r"
              :value="r"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="班次" prop="shift">
          <el-select v-model="form.shift" placeholder="选择班次" filterable style="width: 100%">
            <el-option label="早班 (08:00-16:00)" value="morning" />
            <el-option label="中班 (16:00-24:00)" value="evening" />
            <el-option label="夜班 (00:00-08:00)" value="night" />
          </el-select>
        </el-form-item>
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="任务创建满 2 天自动完成"
          description="新建任务为「待执行」，创建时间满 2 天后系统自动置为「已完成」并回填结束时间；已取消的任务不参与自动结算。"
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
import { ref, reactive, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import { listTasks, createTask, updateTaskStatus, updateTask, deleteTask } from '@/api'

const loading = ref(false)
const submitting = ref(false)
const total = ref(0)
const taskList = ref([])

// 作业类型 ↔ 设备编号前缀 ↔ 预设路线（与后端 services/operation.py 保持一致）
const taskTypes = [
  {
    label: '运输作业', value: 'transport', prefix: 'YSZY-',
    routes: ['采区A→主溜井→主巷道', '采区B→主溜井→主巷道', '主巷道→主井底'],
  },
  {
    label: '掘进作业', value: 'excavate', prefix: 'JJYZ-',
    routes: ['主巷道→采区A掘进面', '主巷道→采区B掘进面', '回风巷→掘进工作面'],
  },
  {
    label: '巡检作业', value: 'inspect', prefix: 'XJZY-',
    routes: ['主巷道→回风巷→主溜井', '主井底→运输巷道→回采工作面', '采区A→采区B→回风巷'],
  },
  {
    label: '支护作业', value: 'support', prefix: 'ZHZY-',
    routes: ['采区A→回采工作面支护段', '采区B→掘进工作面支护段', '主巷道→支护材料配送点'],
  },
]
const typeSpec = (value) => taskTypes.find((t) => t.value === value) || null
const statusList = [
  { label: '待执行', value: 0 },
  { label: '执行中', value: 1 },
  { label: '已完成', value: 2 },
  { label: '已取消', value: 3 },
]

const query = reactive({
  task_type: '',
  status: '',
  page: 1,
  page_size: 10,
})

function taskTypeText(t) {
  return taskTypes.find((x) => x.value === t)?.label || t || '--'
}

function shiftText(s) {
  return ({ morning: '早班', evening: '中班', night: '夜班' })[s] || s || '--'
}
function statusText(s) {
  return ({ 0: '待执行', 1: '执行中', 2: '已完成', 3: '已取消' })[s] ?? '--'
}
function statusTag(s) {
  return ({ 0: 'info', 1: 'warning', 2: 'success', 3: 'danger' })[s] || 'info'
}

async function loadTasks() {
  loading.value = true
  try {
    const res = await listTasks({
      page: query.page,
      page_size: query.page_size,
      status: query.status,
      task_type: query.task_type,
    })
    taskList.value = res.data?.list || []
    total.value = res.data?.total || 0
  } catch (err) {
    ElMessage.error('任务列表加载失败')
  } finally {
    loading.value = false
  }
}

function onSearch() {
  query.page = 1
  loadTasks()
}

function resetQuery() {
  query.task_type = ''
  query.status = ''
  query.page = 1
  loadTasks()
}

// 状态流转
async function changeStatus(row, next) {
  const action = statusText(next)
  try {
    await ElMessageBox.confirm(
      `确认将任务 [${row.task_no}] 状态变更为「${action}」?`,
      '状态变更确认',
      { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' },
    )
    await updateTaskStatus(row.id, { status: next })
    ElMessage.success(`已${action}`)
    await loadTasks()
  } catch (err) {
    // 取消或失败
  }
}

// 删除任务
async function onDelete(row) {
  try {
    await ElMessageBox.confirm(`确认删除任务 [${row.task_no}]？删除后不可恢复。`, '删除确认', { type: 'warning' })
  } catch (err) {
    return
  }
  try {
    await deleteTask(row.id)
    ElMessage.success('任务已删除')
    await loadTasks()
  } catch (err) {
    // 拦截器已提示
  }
}

// 新建 / 编辑任务
const createVisible = ref(false)
const formRef = ref(null)
const form = reactive({
  id: null,
  mine_id: 1,
  task_type: '',
  equipment_no: '',
  route: '',
  shift: '',
})
// 切换作业类型时自动补编号前缀 + 预设路线（编号/路线均可再改）
watch(
  () => form.task_type,
  (type) => {
    const spec = typeSpec(type)
    if (!spec) return
    const cur = form.equipment_no || ''
    const isOtherPrefix = taskTypes.some((t) => t.prefix !== spec.prefix && cur.startsWith(t.prefix))
    if (!cur || isOtherPrefix) form.equipment_no = spec.prefix
    const routeKnown = (spec.routes || []).includes(form.route)
    if (!form.route || !routeKnown) form.route = spec.routes[0]
  },
)

const rules = {
  task_type: [{ required: true, message: '请选择任务类型', trigger: 'change' }],
  equipment_no: [
    {
      // 留空由系统按类型自动生成递增编号（最新任务编号最大），填写则校验前缀
      validator: (_r, value, cb) => {
        const spec = typeSpec(form.task_type)
        if (!spec) return cb(new Error('请先选择任务类型'))
        if (value && !value.startsWith(spec.prefix)) {
          return cb(new Error(`编号错误：${spec.label}的设备编号必须以 ${spec.prefix} 开头，例如 ${spec.prefix}001`))
        }
        cb()
      },
      trigger: 'blur',
    },
  ],
  route: [{ required: true, message: '请输入路线', trigger: 'blur' }],
  shift: [{ required: true, message: '请选择班次', trigger: 'change' }],
}

function openForm(row) {
  if (row) {
    Object.assign(form, {
      id: row.id, mine_id: row.mine_id || 1, task_type: row.task_type,
      equipment_no: row.equipment_no || '', route: row.route || '', shift: row.shift || '',
    })
  } else {
    Object.assign(form, { id: null, mine_id: 1, task_type: '', equipment_no: '', route: '', shift: '' })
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
      await updateTask(form.id, {
        mine_id: form.mine_id, task_type: form.task_type,
        equipment_no: form.equipment_no, route: form.route, shift: form.shift,
      })
      ElMessage.success('任务已更新')
    } else {
      await createTask({ ...form })
      ElMessage.success('任务创建成功')
      query.page = 1
    }
    createVisible.value = false
    await loadTasks()
  } catch (err) {
    // 拦截器已提示
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  loadTasks()
})
</script>

<style scoped>
.operations-page {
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

</style>
