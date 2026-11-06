<template>
  <div class="ms-page">
    <!-- 页头 -->
    <div class="page-head">
      <div>
        <div class="page-head-label">Model Provider Management</div>
        <div class="page-head-title">模型服务管理</div>
        <div class="page-head-sub">统一维护 DeepSeek 与通义千问的模型和 API Key，并设置智能问答使用的服务商。</div>
      </div>
      <el-button type="primary" :icon="Plus" @click="openCreate">新增模型服务</el-button>
    </div>

    <!-- 密钥安全提示 -->
    <div class="soft-alert">
      <el-icon><Lock /></el-icon>
      <span>
        <b>密钥安全</b>　API Key 加密保存于数据库，页面不会读取或展示密钥原文，也不会写入配置文件。
      </span>
    </div>

    <!-- 已配置服务卡片 -->
    <el-card shadow="never">
      <template #header>
        <div class="list-head">
          <span class="list-title">已配置服务</span>
          <span v-if="defaultModel" class="muted">默认模型：{{ defaultModel }}</span>
          <el-tag size="small" effect="plain" type="info" class="list-count">{{ list.length }} / {{ list.length }} 个服务</el-tag>
          <el-button size="small" text :icon="Refresh" :loading="loading" class="list-refresh" @click="load">刷新</el-button>
        </div>
      </template>

      <el-table :data="list" v-loading="loading" empty-text="暂未配置模型服务，点击右上角新增">
        <el-table-column label="服务商" min-width="160">
          <template #default="{ row }">
            <div class="vendor-cell">
              <span class="vendor-logo">{{ (row.name || '?').charAt(0) }}</span>
              <span class="vendor-name">{{ row.name }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="model" label="模型" min-width="150" />
        <el-table-column label="密钥状态" width="110" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.key_saved ? 'success' : 'info'" effect="light">
              {{ row.key_saved ? '密钥已保存' : '未保存' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="接口地址" min-width="260">
          <template #default="{ row }">
            <span class="base-url" :title="row.base_url">{{ row.base_url }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="280" align="right" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" :loading="testingId === row.id" @click="test(row)">测试</el-button>
            <el-button v-if="!row.is_default" link type="primary" size="small" @click="setDefault(row)">设为默认</el-button>
            <el-tag v-else size="small" type="success" effect="plain">默认</el-tag>
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link type="danger" size="small" @click="del(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 新增/编辑弹窗 -->
    <el-dialog v-model="dialogVisible" :title="editing ? '编辑模型服务' : '新增模型服务'" width="560px" :close-on-click-modal="false">
      <el-form :model="form" label-width="90px">
        <el-form-item label="服务商">
          <el-select v-model="form.vendor" style="width: 100%" @change="applyPreset">
            <el-option label="DeepSeek" value="deepseek" />
            <el-option label="通义千问（DashScope）" value="dashscope" />
            <el-option label="其他（OpenAI 兼容）" value="custom" />
          </el-select>
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="form.name" placeholder="如 DeepSeek" />
        </el-form-item>
        <el-form-item label="模型">
          <el-input v-model="form.model" placeholder="如 deepseek-chat / qwen-plus" />
        </el-form-item>
        <el-form-item label="接口地址">
          <el-input v-model="form.base_url" placeholder="https://api.deepseek.com/v1" />
        </el-form-item>
        <el-form-item label="API Key">
          <el-input
            v-model="form.api_key"
            type="password"
            show-password
            :placeholder="editing ? '留空表示不修改密钥' : 'sk-...'"
          />
        </el-form-item>
        <el-form-item label="">
          <el-checkbox v-model="form.is_default">设为问答默认服务商</el-checkbox>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Lock } from '@element-plus/icons-vue'
import {
  listProviders, createProvider, updateProvider, deleteProvider,
  setDefaultProvider, testProvider, vendorPresets,
} from '@/api'

const list = ref([])
const defaultModel = ref('')
const loading = ref(false)
const dialogVisible = ref(false)
const editing = ref(null)
const saving = ref(false)
const testingId = ref(null)
const presets = {}

const form = ref({ name: '', vendor: 'deepseek', model: '', base_url: '', api_key: '', is_default: false })

onMounted(async () => {
  load()
  try {
    const res = await vendorPresets()
    Object.assign(presets, res.data?.list || {})
  } catch (err) { /* 预置项加载失败不影响页面 */ }
})

async function load() {
  loading.value = true
  try {
    const res = await listProviders()
    list.value = res.data?.list || []
    defaultModel.value = res.data?.default_model || ''
  } finally {
    loading.value = false
  }
}

function applyPreset(v) {
  const p = presets[v]
  if (p) {
    form.value.name = p.name
    form.value.base_url = p.base_url
    form.value.model = p.model
  }
}

function openCreate() {
  editing.value = null
  form.value = { name: '', vendor: 'deepseek', model: '', base_url: '', api_key: '', is_default: false }
  applyPreset('deepseek')
  dialogVisible.value = true
}

function openEdit(row) {
  editing.value = row
  form.value = { name: row.name, vendor: row.vendor, model: row.model, base_url: row.base_url, api_key: '', is_default: row.is_default }
  dialogVisible.value = true
}

async function save() {
  if (!form.value.name || !form.value.model || !form.value.base_url) {
    ElMessage.warning('请填写名称、模型与接口地址')
    return
  }
  if (!editing.value && !form.value.api_key) {
    ElMessage.warning('请填写 API Key')
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      await updateProvider(editing.value.id, form.value)
      ElMessage.success('已保存')
    } else {
      await createProvider(form.value)
      ElMessage.success('已新增模型服务')
    }
    dialogVisible.value = false
    load()
  } finally {
    saving.value = false
  }
}

async function setDefault(row) {
  const res = await setDefaultProvider(row.id)
  ElMessage.success(res.message || '已设为默认')
  load()
}

async function test(row) {
  testingId.value = row.id
  try {
    const res = await testProvider(row.id)
    if (res.code === 0) ElMessage.success(`连接成功（${row.model}）`)
    else ElMessage.error(res.message || '连接失败')
  } finally {
    testingId.value = null
  }
}

function del(row) {
  ElMessageBox.confirm(`确认删除模型服务「${row.name}」？`, '删除确认', { type: 'warning' })
    .then(async () => {
      await deleteProvider(row.id)
      ElMessage.success('已删除')
      load()
    })
    .catch(() => {})
}
</script>

<style scoped>
.ms-page { max-width: 1200px; margin: 0 auto; }
.list-head { display: flex; align-items: center; gap: 10px; }
.list-title { font-size: 15px; font-weight: 600; }
.list-count { margin-left: auto; }
.list-refresh { margin-left: 8px; }
.vendor-cell { display: flex; align-items: center; gap: 10px; }
.vendor-logo {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: #e9f1f8;
  color: #285c88;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.vendor-name { font-weight: 600; }
.base-url {
  color: var(--zk-text-2);
  font-size: 12.5px;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: inline-block;
}
.muted { color: var(--zk-text-3); font-size: 12px; }
</style>
