<template>
  <div class="page-container system-page">
    <div class="page-title">
      <el-icon><Tools /></el-icon>
      <span>系统管理</span>
    </div>

    <el-tabs v-model="activeTab" type="border-card">
      <!-- 用户管理 -->
      <el-tab-pane name="users">
        <template #label>
          <span class="tab-label"><el-icon><User /></el-icon> 用户管理</span>
        </template>

        <div class="filter-bar">
          <span class="filter-label">角色：</span>
          <el-select v-model="userQuery.role" placeholder="全部角色" clearable filterable style="width: 160px">
            <el-option
              v-for="r in roleOptions"
              :key="r.value"
              :label="r.label"
              :value="r.value"
            />
          </el-select>
          <el-button type="primary" :icon="Search" @click="onSearchUsers">查询</el-button>
          <el-button :icon="Refresh" @click="resetUserQuery">重置</el-button>
          <el-button type="success" :icon="Plus" @click="openUserCreate">新增用户</el-button>
        </div>

        <el-table v-loading="userLoading" :data="userList" stripe border empty-text="暂无用户数据">
          <el-table-column prop="id" label="工号" width="70" />
          <el-table-column prop="username" label="用户名" min-width="140" />
          <el-table-column prop="real_name" label="姓名" min-width="120" />
          <el-table-column prop="role" label="角色" min-width="110">
            <template #default="{ row }">
              <el-tag :type="roleTag(row.role)" size="small">{{ roleText(row.role) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="phone" label="手机号" min-width="140" />
          <el-table-column prop="created_at" label="创建时间" min-width="180" />
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button type="primary" link @click="openUserEdit(row)">
                <el-icon><Edit /></el-icon> 编辑
              </el-button>
              <el-button type="danger" link @click="onDeleteUser(row)">
                <el-icon><Delete /></el-icon> 删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <div class="pager">
          <el-pagination
            v-model:current-page="userQuery.page"
            v-model:page-size="userQuery.page_size"
            :total="userTotal"
            :page-sizes="[10, 20, 50]"
            layout="total, sizes, prev, pager, next, jumper"
            background
            @size-change="onSearchUsers"
            @current-change="loadUsers"
          />
        </div>
      </el-tab-pane>

      <!-- 矿山管理 -->
      <el-tab-pane name="mines">
        <template #label>
          <span class="tab-label"><el-icon><Coin /></el-icon> 矿山管理</span>
        </template>

        <div class="filter-bar">
          <el-button type="primary" :icon="Search" @click="onSearchMines">查询</el-button>
          <el-button :icon="Refresh" @click="resetMineQuery">重置</el-button>
          <el-button type="success" :icon="Plus" @click="openMineCreate">新增矿山</el-button>
        </div>

        <el-table v-loading="mineLoading" :data="mineList" stripe border empty-text="暂无矿山数据">
          <el-table-column label="ID" width="70" align="center">
            <template #default="{ $index }">{{ (mineQuery.page - 1) * mineQuery.page_size + $index + 1 }}</template>
          </el-table-column>
          <el-table-column prop="mine_code" label="矿山编码" width="120" />
          <el-table-column prop="mine_name" label="矿山名称" width="180" />
          <el-table-column prop="mine_type" label="类型" width="120">
            <template #default="{ row }">
              {{ mineTypeText(row.mine_type) }}
            </template>
          </el-table-column>
          <el-table-column prop="location" label="位置" show-overflow-tooltip />
          <el-table-column prop="annual_output" label="年产能(吨)" width="140" />
          <el-table-column prop="status" label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="row.status === 0 ? 'success' : 'info'" size="small">
                {{ ({ 0: '生产', 1: '停产', 2: '技改' })[row.status] || '未知' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button type="primary" link @click="openMineEdit(row)">
                <el-icon><Edit /></el-icon> 编辑
              </el-button>
              <el-button type="danger" link @click="onDeleteMine(row)">
                <el-icon><Delete /></el-icon> 删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <div class="pager">
          <el-pagination
            v-model:current-page="mineQuery.page"
            v-model:page-size="mineQuery.page_size"
            :total="mineTotal"
            :page-sizes="[10, 20, 50]"
            layout="total, sizes, prev, pager, next, jumper"
            background
            @size-change="onSearchMines"
            @current-change="loadMines"
          />
        </div>
      </el-tab-pane>

      <!-- 操作日志：原侧边栏独立入口已并入系统管理，排在「矿山管理」之后 -->
      <el-tab-pane name="logs" lazy>
        <template #label>
          <span class="tab-label"><el-icon><Tickets /></el-icon> 操作日志</span>
        </template>
        <Logs embedded />
      </el-tab-pane>
    </el-tabs>

    <!-- 用户弹窗 -->
    <el-dialog
      v-model="userDialogVisible"
      :title="userIsEdit ? '编辑用户' : '新增用户'"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form ref="userFormRef" :model="userForm" :rules="userRules" label-width="100px">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="userForm.username" :disabled="userIsEdit" placeholder="登录用户名" />
        </el-form-item>
        <el-form-item v-if="!userIsEdit" label="密码" prop="password">
          <el-input v-model="userForm.password" type="password" show-password placeholder="登录密码" />
        </el-form-item>
        <el-form-item label="姓名" prop="real_name">
          <el-input v-model="userForm.real_name" placeholder="真实姓名" />
        </el-form-item>
        <el-form-item label="角色" prop="role">
          <el-select v-model="userForm.role" placeholder="选择角色" filterable style="width: 100%">
            <el-option
              v-for="r in roleOptions"
              :key="r.value"
              :label="r.label"
              :value="r.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="手机号" prop="phone">
          <el-input v-model="userForm.phone" placeholder="手机号" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="userDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="userSubmitting" @click="submitUser">确认</el-button>
      </template>
    </el-dialog>

    <!-- 矿山弹窗 -->
    <el-dialog
      v-model="mineDialogVisible"
      :title="mineIsEdit ? '编辑矿山' : '新增矿山'"
      width="480px"
      :close-on-click-modal="false"
    >
      <el-form ref="mineFormRef" :model="mineForm" :rules="mineRules" label-width="100px">
        <el-form-item label="矿山编码" prop="mine_code">
          <el-input v-model="mineForm.mine_code" :disabled="mineIsEdit" placeholder="如 MK-002" />
        </el-form-item>
        <el-form-item label="矿山名称" prop="mine_name">
          <el-input v-model="mineForm.mine_name" placeholder="矿山名称" />
        </el-form-item>
        <el-form-item label="矿山类型" prop="mine_type">
          <el-select v-model="mineForm.mine_type" placeholder="选择类型" filterable style="width: 100%">
            <el-option label="煤矿" value="coal" />
            <el-option label="金属矿" value="metal" />
            <el-option label="非金属矿" value="nonmetal" />
          </el-select>
        </el-form-item>
        <el-form-item label="年产能(吨)" prop="annual_output">
          <el-input-number v-model="mineForm.annual_output" :min="0" :step="10000" controls-position="right" style="width: 100%" />
        </el-form-item>
        <el-form-item label="位置" prop="location">
          <el-input v-model="mineForm.location" placeholder="矿山所在地" />
        </el-form-item>
        <el-form-item label="采矿许可证" prop="license_no">
          <el-input v-model="mineForm.license_no" placeholder="许可证编号" />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="mineForm.status">
            <el-radio-button :value="0">生产</el-radio-button>
            <el-radio-button :value="1">停产</el-radio-button>
            <el-radio-button :value="2">技改</el-radio-button>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="mineDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="mineSubmitting" @click="submitMine">确认</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Refresh, Plus, Edit, Delete, Tickets, Coin } from '@element-plus/icons-vue'
import {
  listUsers, createUser, updateUser, deleteUser,
  listMines, createMine, updateMine, deleteMine,
} from '@/api'
import Logs from '@/views/Logs.vue'

const activeTab = ref('users')

// 角色选项
const roleOptions = [
  { label: '管理员', value: 'admin' },
  { label: '安全员', value: 'safety' },
  { label: '调度员', value: 'dispatcher' },
  { label: '维护员', value: 'maintainer' },
]
function roleText(r) {
  return roleOptions.find((x) => x.value === r)?.label || r || '--'
}
function roleTag(r) {
  return ({ admin: 'danger', safety: 'warning', dispatcher: 'success', maintainer: 'info' })[r] || 'info'
}
function mineTypeText(t) {
  return ({ coal: '煤矿', metal: '金属矿', nonmetal: '非金属矿' })[t] || t || '--'
}

// ============ 用户管理 ============
const userLoading = ref(false)
const userSubmitting = ref(false)
const userTotal = ref(0)
const userList = ref([])
const userQuery = reactive({ role: '', page: 1, page_size: 10 })

async function loadUsers() {
  userLoading.value = true
  try {
    const res = await listUsers({
      role: userQuery.role,
      page: userQuery.page,
      page_size: userQuery.page_size,
    })
    userList.value = res.data?.list || []
    userTotal.value = res.data?.total || 0
  } catch (err) {
    ElMessage.error('用户列表加载失败')
  } finally {
    userLoading.value = false
  }
}
function onSearchUsers() {
  userQuery.page = 1
  loadUsers()
}
function resetUserQuery() {
  userQuery.role = ''
  userQuery.page = 1
  loadUsers()
}

// 用户弹窗
const userDialogVisible = ref(false)
const userIsEdit = ref(false)
const userFormRef = ref(null)
const userForm = reactive({
  id: null,
  username: '',
  password: '',
  real_name: '',
  role: '',
  phone: '',
})
const userRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
  real_name: [{ required: true, message: '请输入姓名', trigger: 'blur' }],
  role: [{ required: true, message: '请选择角色', trigger: 'change' }],
  phone: [{ pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' }],
}

function openUserCreate() {
  Object.assign(userForm, { id: null, username: '', password: '', real_name: '', role: '', phone: '' })
  userIsEdit.value = false
  userDialogVisible.value = true
}
function openUserEdit(row) {
  Object.assign(userForm, {
    id: row.id, username: row.username, password: '',
    real_name: row.real_name || '', role: row.role || '', phone: row.phone || '',
  })
  userIsEdit.value = true
  userDialogVisible.value = true
}
async function submitUser() {
  if (!userFormRef.value) return
  try {
    await userFormRef.value.validate()
  } catch {
    return
  }
  userSubmitting.value = true
  try {
    const payload = { ...userForm }
    if (userIsEdit.value) {
      delete payload.password
      delete payload.username
      await updateUser(userForm.id, payload)
      ElMessage.success('更新成功')
    } else {
      await createUser(payload)
      ElMessage.success('创建成功')
    }
    userDialogVisible.value = false
    await loadUsers()
  } catch (err) {
    // 拦截器已提示
  } finally {
    userSubmitting.value = false
  }
}

async function onDeleteUser(row) {
  try {
    await ElMessageBox.confirm(
      `确认删除用户「${row.real_name || row.username}」? 该操作不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
    await deleteUser(row.id)
    ElMessage.success('删除成功')
    if (userList.value.length === 1 && userQuery.page > 1) {
      userQuery.page -= 1
    }
    await loadUsers()
  } catch (err) {
    // 取消或失败
  }
}

// ============ 矿山管理 ============
const mineLoading = ref(false)
const mineSubmitting = ref(false)
const mineTotal = ref(0)
const mineList = ref([])
const mineQuery = reactive({ page: 1, page_size: 10 })

async function loadMines() {
  mineLoading.value = true
  try {
    const res = await listMines({
      page: mineQuery.page,
      page_size: mineQuery.page_size,
    })
    mineList.value = res.data?.list || []
    mineTotal.value = res.data?.total || 0
  } catch (err) {
    ElMessage.error('矿山列表加载失败')
  } finally {
    mineLoading.value = false
  }
}
function onSearchMines() {
  mineQuery.page = 1
  loadMines()
}
function resetMineQuery() {
  mineQuery.page = 1
  loadMines()
}

// 矿山弹窗
const mineDialogVisible = ref(false)
const mineIsEdit = ref(false)
const mineFormRef = ref(null)
const mineForm = reactive({
  id: null,
  mine_code: '',
  mine_name: '',
  mine_type: '',
  annual_output: 0,
  location: '',
  license_no: '',
  status: 0,
})
const mineRules = {
  mine_code: [{ required: true, message: '请输入矿山编码', trigger: 'blur' }],
  mine_name: [{ required: true, message: '请输入矿山名称', trigger: 'blur' }],
  mine_type: [{ required: true, message: '请选择矿山类型', trigger: 'change' }],
  location: [{ required: true, message: '请输入位置', trigger: 'blur' }],
}

function openMineCreate() {
  Object.assign(mineForm, {
    id: null, mine_code: '', mine_name: '', mine_type: '',
    annual_output: 0, location: '', license_no: '', status: 0,
  })
  mineIsEdit.value = false
  mineDialogVisible.value = true
}
function openMineEdit(row) {
  Object.assign(mineForm, {
    id: row.id, mine_code: row.mine_code || '', mine_name: row.mine_name || '',
    mine_type: row.mine_type || '', annual_output: Number(row.annual_output) || 0,
    location: row.location || '', license_no: row.license_no || '',
    status: row.status ?? 0,
  })
  mineIsEdit.value = true
  mineDialogVisible.value = true
}
async function submitMine() {
  if (!mineFormRef.value) return
  try {
    await mineFormRef.value.validate()
  } catch {
    return
  }
  mineSubmitting.value = true
  try {
    if (mineIsEdit.value) {
      await updateMine(mineForm.id, { ...mineForm })
      ElMessage.success('更新成功')
    } else {
      const { id, ...payload } = mineForm
      await createMine(payload)
      ElMessage.success('创建成功')
    }
    mineDialogVisible.value = false
    await loadMines()
  } catch (err) {
    // 拦截器已提示
  } finally {
    mineSubmitting.value = false
  }
}

async function onDeleteMine(row) {
  try {
    await ElMessageBox.confirm(
      `确认删除矿山「${row.mine_name || row.name}」? 该操作不可恢复。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
    await deleteMine(row.id)
    ElMessage.success('删除成功')
    if (mineList.value.length === 1 && mineQuery.page > 1) {
      mineQuery.page -= 1
    }
    await loadMines()
  } catch (err) {
    // 取消或失败
  }
}

onMounted(() => {
  loadUsers()
  loadMines()
})
</script>

<style scoped>
.system-page {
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
.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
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
