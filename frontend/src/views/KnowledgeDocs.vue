<template>
  <div class="docs-page" v-loading="loading">
    <!-- 页头 -->
    <div class="page-head">
      <div>
        <div class="page-head-label">知识库管理</div>
        <div class="page-head-title">文档列表</div>
        <div class="page-head-sub">查看已导入资料及其检索分块，管理你的知识库内容。</div>
      </div>
      <el-button v-if="canWrite" type="primary" :icon="Upload" @click="importDialog = true">导入文档</el-button>
    </div>

    <!-- 知识库内容卡片：固定高度，表格内部滚动 -->
    <el-card shadow="never" class="doc-card">
      <template #header>
        <div class="list-head">
          <span class="list-title">知识库内容</span>
          <div class="source-switch">
            <button type="button" class="source-tab" :class="{ active: source === 'files' }" @click="source = 'files'">
              已上传资料 <b>{{ stats.files ?? uploadedDocs.length }}</b>
            </button>
            <button type="button" class="source-tab" :class="{ active: source === 'builtin' }" @click="source = 'builtin'">
              内置规程 <b>{{ stats.docs ?? builtinDocs.length }}</b>
            </button>
          </div>
          <el-tag size="small" effect="plain" type="info">{{ stats.clauses ?? 0 }} 条内置条文</el-tag>
          <el-button size="small" text :icon="Refresh" :loading="loading" class="list-refresh" @click="loadAll">刷新</el-button>
        </div>
      </template>

      <el-alert
        v-if="!canWrite"
        title="当前角色仅可查看与预览；导入 / 重建索引 / 删除仅管理员可操作。"
        type="info"
        :closable="false"
        style="margin-bottom: 12px"
      />

      <!-- 已上传资料 -->
      <div v-if="source === 'files'" class="table-wrap">
        <el-table :data="pagedFiles" size="default" height="100%" row-key="id" stripe
          empty-text="暂无已入库文档，点击右上角「导入文档」开始">
          <el-table-column label="文档" min-width="280">
            <template #default="{ row }">
              <div class="doc-cell">
                <span class="doc-ico" :class="docFormatClass(row)"><el-icon><Document /></el-icon></span>
                <div class="doc-meta">
                  <div class="doc-name" :title="row.name">{{ row.name }}</div>
                  <div class="muted doc-type">{{ (row.source_format || '').toLowerCase() }}</div>
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="chunk_count" label="文本片段" width="100" align="center" />
          <el-table-column label="处理状态" width="130" align="center">
            <template #default="{ row }">
              <el-tag v-if="statusOf(row).type === 'success'" size="small" type="success" effect="light">可用于问答</el-tag>
              <el-tag v-else-if="statusOf(row).type === 'warning'" size="small" type="warning" effect="light">
                索引中 {{ row.indexed }}/{{ row.chunk_count }}
              </el-tag>
              <el-tag v-else size="small" type="info" effect="light">待索引</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="原文字数" width="110" align="center">
            <template #default="{ row }">{{ formatChars(row.char_count) }}</template>
          </el-table-column>
          <el-table-column label="添加时间" width="164">
            <template #default="{ row }"><span class="time-cell">{{ formatTime(row.created_at) }}</span></template>
          </el-table-column>
          <el-table-column label="操作" width="220" align="right" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="openPreview(row)">预览</el-button>
              <el-button v-if="canWrite" link type="primary" size="small" :loading="reindexing === row.id" @click="reindex(row)">
                重建索引
              </el-button>
              <el-button v-if="canWrite" link type="danger" size="small" @click="remove(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <div v-if="source === 'files'" class="pager">
        <el-pagination
          v-model:current-page="filePage"
          :page-size="filePageSize"
          :total="uploadedDocs.length"
          layout="total, prev, pager, next"
          small
        />
      </div>

      <!-- 内置规程：按规程名聚合，展开可见其下全部条文（只读） -->
      <div v-else class="table-wrap">
        <el-table ref="builtinTableRef" :data="builtinDocs" size="default" height="100%" row-key="name" stripe
          empty-text="暂无内置规程条文">
          <el-table-column type="expand" width="44">
            <template #default="{ row }">
              <div class="clause-list">
                <div v-for="clause in row.clauses" :key="clause.id" class="clause-row">
                  <span class="clause-no">{{ clause.article_no }}</span>
                  <span class="clause-title">{{ clause.title }}</span>
                  <span class="clause-body">{{ clause.content }}</span>
                  <el-tag v-if="clause.indexed" size="small" effect="plain" type="success" class="clause-vec">已建向量</el-tag>
                  <el-tag v-else size="small" effect="plain" type="info" class="clause-vec">待索引</el-tag>
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="内置规程" min-width="280">
            <template #default="{ row }">
              <div class="doc-cell">
                <span class="doc-ico fmt-builtin"><el-icon><Reading /></el-icon></span>
                <div class="doc-meta">
                  <div class="doc-name" :title="row.name">{{ row.name }}</div>
                  <div class="muted doc-type">内置条文库 · 系统基线</div>
                </div>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="条文数" width="100" align="center">
            <template #default="{ row }"><span class="count-cell">{{ row.clauses.length }}</span></template>
          </el-table-column>
          <el-table-column label="适用类别" min-width="200">
            <template #default="{ row }">
              <el-tag v-for="type in row.categories" :key="type" size="small" effect="plain" class="type-tag">
                {{ type }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="向量状态" width="120" align="center">
            <template #default="{ row }">
              <span class="count-cell">{{ row.indexed }}/{{ row.clauses.length }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="110" align="right" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" size="small" @click="toggleBuiltin(row)">展开条文</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <div v-if="source === 'builtin'" class="builtin-tip muted">
        共 {{ builtinDocs.length }} 部内置规程 / {{ stats.clauses ?? 0 }} 条条文。内置条文随代码分发、由初始化脚本写入，不占用上传配额，仅管理员可导入新资料。
      </div>
    </el-card>

    <!-- 导入文档：独立弹窗（批量拖拽，单文件 ≤ 20MB） -->
    <el-dialog v-model="importDialog" title="导入文档" width="640px" :close-on-click-modal="false" @closed="resetImport">
      <div
        class="drop-zone"
        :class="{ dragging }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
        @click="fileInput?.click()"
      >
        <el-icon :size="34" class="drop-ico"><UploadFilled /></el-icon>
        <div class="drop-title">将文件拖拽到此处，或 <em>点击选择文件</em></div>
        <div class="muted drop-tip">
          支持 {{ supportedTypes.join(' / ') }}，可批量添加；单文件不超过 {{ maxMb }}MB
        </div>
        <input
          ref="fileInput"
          type="file"
          multiple
          :accept="supportedTypes.join(',')"
          style="display: none"
          @change="(e) => addFiles(Array.from(e.target.files || []))"
        />
      </div>

      <!-- 待上传文件列表 -->
      <div v-if="uploadQueue.length" class="upload-list">
        <div v-for="(item, i) in uploadQueue" :key="item.key" class="upload-item">
          <div class="upload-row">
            <el-icon class="upload-ico"><Document /></el-icon>
            <span class="upload-name" :title="item.name">{{ item.name }}</span>
            <span class="upload-size muted">{{ formatSize(item.size) }}</span>
            <el-tag v-if="item.status === 'pending'" size="small" effect="plain" type="info">待上传</el-tag>
            <el-tag v-else-if="item.status === 'uploading'" size="small" effect="plain">上传中…</el-tag>
            <el-tag v-else-if="item.status === 'done'" size="small" type="success" effect="light">{{ item.chunks }} 分块</el-tag>
            <el-tag v-else-if="item.status === 'error'" size="small" type="danger" effect="light" :title="item.message">失败</el-tag>
            <el-icon v-if="item.status === 'pending'" class="upload-remove" @click="removeQueueItem(i)"><Close /></el-icon>
          </div>
          <div v-if="item.status === 'error'" class="upload-error">{{ item.message }}</div>
        </div>

        <div class="upload-footer">
          <span class="muted">{{ queueSummary }}</span>
          <span class="upload-btns">
            <el-button size="small" :disabled="importing" @click="uploadQueue = []">清空</el-button>
            <el-button type="primary" size="small" :loading="importing" :disabled="!pendingCount" @click="startImport">
              {{ importing ? '导入中…' : `开始导入（${pendingCount}）` }}
            </el-button>
          </span>
        </div>
      </div>

      <div class="muted import-note">
        同一文件重复上传会被拦截；导入完成后文档自动分块并建立索引，即可用于智能问答。
      </div>
    </el-dialog>

    <!-- 分块预览抽屉 -->
    <el-drawer v-model="previewDrawer" size="640px" :title="previewFile?.name || '分块详情'">
      <div v-if="previewFile" class="chunk-meta">
        <div><label>文档名称</label><b class="mono">{{ previewFile.name }}</b></div>
        <div><label>分块数</label><b>{{ previewData.total }}</b></div>
        <div><label>字符数</label><b>{{ previewFile.char_count }}</b></div>
        <div><label>向量维度</label><b>512</b></div>
      </div>
      <div v-for="chunk in previewData.list" :key="chunk.id" class="chunk">
        <div class="chunk-head">
          <span class="mono">#{{ chunk.chunk_index }}</span>
          <span class="muted">字符 {{ chunk.char_len }}</span>
        </div>
        <div class="chunk-content">{{ chunk.content }}</div>
      </div>
      <el-empty v-if="!previewData.list.length" description="该资料没有分块" />
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Document, Reading, Refresh, Upload, UploadFilled, Close } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import {
  agentDocList, agentDocUpload, agentDocDelete, agentDocChunks, agentDocReindex,
  agentArticleList,
} from '@/api'

const auth = useAuthStore()
const canWrite = computed(() => auth.role === 'admin')

const loading = ref(false)
// 上传资料与内置条文分属两张表：分开渲染，避免"统计有 20、列表只看得到 4"的错觉
const source = ref('files')
const uploadedDocs = ref([])
const stats = ref({})
const builtinClauses = ref([])
const builtinTableRef = ref(null)

// 内置条文按规程名聚合成"部"，展开后仍是逐条原文
const builtinDocs = computed(() => {
  const grouped = new Map()
  for (const clause of builtinClauses.value) {
    const key = clause.spec_name || '内置规程'
    let doc = grouped.get(key)
    if (!doc) {
      doc = { name: key, clauses: [], categories: [], indexed: 0 }
      grouped.set(key, doc)
    }
    doc.clauses.push(clause)
    if (clause.indexed) doc.indexed += 1
    const cat = (clause.category || '').trim()
    if (cat && !doc.categories.includes(cat)) doc.categories.push(cat)
  }
  return [...grouped.values()].sort((a, b) => b.clauses.length - a.clauses.length || a.name.localeCompare(b.name))
})

function toggleBuiltin(row) {
  builtinTableRef.value?.toggleRowExpansion(row)
}

const filePage = ref(1)
const filePageSize = 10
const pagedFiles = computed(() => uploadedDocs.value.slice((filePage.value - 1) * filePageSize, filePage.value * filePageSize))

const maxMb = ref(20)
const supportedTypes = ref(['.txt', '.md', '.markdown', '.pdf', '.docx', '.doc'])

function formatSize(bytes) {
  if (!bytes) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

function formatChars(n) {
  if (n == null) return '—'
  return n >= 10000 ? `${(n / 10000).toFixed(1)} 万` : String(n)
}

// 按文件类型返回图标语义色 class，让不同格式在列表里一眼可辨
function docFormatClass(row) {
  const ext = String(row.source_format || row.name || '').toLowerCase()
  if (ext.includes('pdf')) return 'fmt-pdf'
  if (ext.includes('doc')) return 'fmt-doc'
  if (ext.includes('txt') || ext.includes('md')) return 'fmt-txt'
  return 'fmt-other'
}

function formatTime(value) {
  if (!value) return '—'
  const text = String(value).replace('T', ' ')
  return text.length > 19 ? text.slice(0, 19) : text
}

function statusOf(row) {
  if (!row.indexed) return { type: 'info', text: '待索引' }
  if (row.indexed >= row.chunk_count) return { type: 'success', text: '可用于问答' }
  return { type: 'warning', text: `索引中 ${row.indexed}/${row.chunk_count}` }
}

async function loadFiles() {
  const res = await agentDocList()
  uploadedDocs.value = res.data?.list || []
  stats.value.files = uploadedDocs.value.length
}

async function loadBuiltin() {
  try {
    const res = await agentArticleList({ page_size: 200 })
    builtinClauses.value = res.data?.list || []
    stats.value.clauses = res.data?.total ?? builtinClauses.value.length
  } catch {
    builtinClauses.value = []
    stats.value.clauses = 0
  }
  stats.value.docs = builtinDocs.value.length
}

async function loadAll() {
  loading.value = true
  try {
    await Promise.all([loadFiles(), loadBuiltin()])
  } finally {
    loading.value = false
  }
}

// ---------- 导入文档 ----------
const importDialog = ref(false)
const dragging = ref(false)
const fileInput = ref(null)
const uploadQueue = ref([])
const importing = ref(false)
let queueSeq = 0

const pendingCount = computed(() => uploadQueue.value.filter((i) => i.status === 'pending').length)
const queueSummary = computed(() => {
  const total = uploadQueue.value.length
  const done = uploadQueue.value.filter((i) => i.status === 'done').length
  const failed = uploadQueue.value.filter((i) => i.status === 'error').length
  return `共 ${total} 个文件 · 成功 ${done}${failed ? ` · 失败 ${failed}` : ''}`
})

function resetImport() {
  uploadQueue.value = []
  importing.value = false
  dragging.value = false
  if (fileInput.value) fileInput.value.value = ''
}

function addFiles(list) {
  for (const file of list) {
    const ext = `.${(file.name.split('.').pop() || '').toLowerCase()}`
    if (!supportedTypes.value.includes(ext)) {
      ElMessage.warning(`不支持的文件类型：${file.name}（仅支持 ${supportedTypes.value.join(' / ')}）`)
      continue
    }
    if (file.size > maxMb.value * 1024 * 1024) {
      ElMessage.warning(`「${file.name}」超过 ${maxMb.value}MB 限制，已跳过`)
      continue
    }
    if (uploadQueue.value.some((i) => i.name === file.name && i.size === file.size)) {
      ElMessage.warning(`「${file.name}」已在待导入列表中，已跳过`)
      continue
    }
    uploadQueue.value.push({
      key: `f${++queueSeq}`,
      name: file.name,
      size: file.size,
      raw: file,
      status: 'pending',
      chunks: 0,
      message: '',
    })
  }
}

function onDrop(e) {
  dragging.value = false
  addFiles(Array.from(e.dataTransfer?.files || []))
}

function removeQueueItem(index) {
  uploadQueue.value.splice(index, 1)
}

async function startImport() {
  importing.value = true
  try {
    for (const item of uploadQueue.value) {
      if (item.status !== 'pending') continue
      item.status = 'uploading'
      try {
        const form = new FormData()
        form.append('file', item.raw)
        const res = await agentDocUpload(form)
        item.status = 'done'
        item.chunks = res.data?.doc?.chunk_count ?? 0
      } catch (err) {
        item.status = 'error'
        item.message = err?.response?.data?.detail || err?.message || '上传失败'
      }
    }
    const ok = uploadQueue.value.filter((i) => i.status === 'done').length
    const failed = uploadQueue.value.filter((i) => i.status === 'error').length
    if (ok) {
      ElMessage.success(`导入完成：成功 ${ok} 个${failed ? `，失败 ${failed} 个` : ''}`)
      source.value = 'files'
      await loadAll()
    }
  } finally {
    importing.value = false
  }
}

// ---------- 预览 / 重建 / 删除 ----------
const previewDrawer = ref(false)
const previewFile = ref(null)
const previewData = ref({ total: 0, list: [] })
const reindexing = ref(null)

async function openPreview(row) {
  previewFile.value = row
  previewDrawer.value = true
  try {
    const res = await agentDocChunks(row.id)
    previewData.value = { total: res.data?.total || 0, list: res.data?.list || [] }
  } catch {
    previewData.value = { total: 0, list: [] }
  }
}

async function reindex(row) {
  reindexing.value = row.id
  try {
    const res = await agentDocReindex(row.id)
    ElMessage.success(res.data?.message || '已重建索引')
    await loadAll()
  } finally {
    reindexing.value = null
  }
}

async function remove(row) {
  await ElMessageBox.confirm(`确认删除《${row.name}》？其分块与向量将一并清除。`, '删除确认', { type: 'warning' })
  await agentDocDelete(row.id)
  ElMessage.success('已删除')
  await loadAll()
}

onMounted(loadAll)
</script>

<style scoped>
.page-head-label { padding-left: 13px; }
.page-head-title { position: relative; padding-left: 13px; }
.page-head-title::before {
  content: "";
  position: absolute;
  left: 0;
  top: 5px;
  bottom: 5px;
  width: 3px;
  border-radius: 3px;
  background: linear-gradient(180deg, #2f6b9d, #1d4e74);
}

.docs-page {
  max-width: 1200px;
  margin: 0 auto;
  height: calc(100vh - 108px);
  min-height: 460px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.page-head { flex: none; }
.doc-card { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.doc-card :deep(.el-card__body) { flex: 1; min-height: 0; display: flex; flex-direction: column; }
.table-wrap { flex: 1; min-height: 0; position: relative; }
.table-wrap::after {
  content: "";
  position: absolute;
  left: 0;
  right: 8px;
  bottom: 0;
  height: 18px;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0), rgba(255, 255, 255, 0.9));
  pointer-events: none;
  z-index: 3;
}
.table-wrap :deep(.el-table) { height: 100%; }
.table-wrap :deep(.el-scrollbar__bar.is-vertical) { width: 7px; }
.table-wrap :deep(.el-table__body-wrapper) { overscroll-behavior: contain; }
.list-head { display: flex; align-items: center; gap: 10px; }
.time-cell {
  font-size: 12.5px;
  color: var(--zk-text-2);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.list-title { font-size: 15px; font-weight: 600; }
.list-refresh { margin-left: auto; }

.doc-cell { display: flex; align-items: center; gap: 10px; }
.doc-ico {
  width: 36px;
  height: 36px;
  border-radius: 9px;
  background: #e9f1f8;
  color: #27587f;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  font-size: 17px;
  box-shadow: inset 0 0 0 1px rgba(47, 107, 157, .08);
}
/* 文件类型语义色：不同格式用不同色块，列表一眼可辨 */
.doc-ico.fmt-pdf { background: #fdeeed; color: #c0392b; box-shadow: inset 0 0 0 1px rgba(192, 57, 43, .1); }
.doc-ico.fmt-doc { background: #e9f1f8; color: #2f6b9d; box-shadow: inset 0 0 0 1px rgba(47, 107, 157, .12); }
.doc-ico.fmt-txt { background: #eef7f1; color: #12805a; box-shadow: inset 0 0 0 1px rgba(18, 128, 90, .1); }
.doc-ico.fmt-other { background: #f1f4f8; color: #64748b; }
.doc-ico.fmt-builtin { background: #e8f6f3; color: #0f766e; box-shadow: inset 0 0 0 1px rgba(15, 118, 110, .12); }
.doc-meta { min-width: 0; }
.doc-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--zk-text);
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.doc-type { font-size: 11.5px; }

.pager { flex: none; display: flex; justify-content: flex-end; padding-top: 12px; }

/* 导入弹窗 */
.drop-zone {
  border: 1.5px dashed #27587f;
  border-radius: 12px;
  background: #f4f9ff;
  padding: 32px 20px;
  text-align: center;
  cursor: pointer;
  transition: border-color 0.2s, background 0.2s;
}
.drop-zone:hover, .drop-zone.dragging { border-color: var(--zk-primary); background: #eaf4ff; }
.drop-ico { color: #7fa6c6; }
.drop-title { font-size: 14px; color: var(--zk-text); margin-top: 8px; }
.drop-title em { font-style: normal; color: var(--zk-primary); }
.drop-tip { font-size: 12px; margin-top: 6px; }

.upload-list { margin-top: 14px; border: 1px solid var(--zk-border); border-radius: 10px; padding: 6px 12px; max-height: 300px; overflow-y: auto; }
.upload-item { padding: 8px 0; border-bottom: 1px solid #f3f4f6; }
.upload-item:last-of-type { border-bottom: none; }
.upload-row { display: flex; align-items: center; gap: 8px; }
.upload-ico { color: #7fa6c6; }
.upload-name { flex: 1; min-width: 0; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.upload-size { font-size: 11.5px; flex: none; }
.upload-remove { color: #b7bdc9; cursor: pointer; }
.upload-remove:hover { color: #ef4444; }
.upload-error { font-size: 11.5px; color: #c0392b; margin-top: 4px; padding-left: 24px; }
.upload-footer { display: flex; align-items: center; justify-content: space-between; padding: 10px 0 6px; font-size: 12px; }
.upload-btns { display: flex; gap: 8px; }
.import-note { margin-top: 12px; font-size: 12px; line-height: 1.6; }

/* 预览抽屉 */
.chunk-meta {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  background: #f8fafc;
  border: 1px solid var(--zk-border);
  border-radius: 10px;
  padding: 12px 14px;
  margin-bottom: 14px;
}
.chunk-meta label { display: block; font-size: 11px; color: var(--zk-text-3); margin-bottom: 4px; }
.chunk-meta b { font-size: 13px; color: var(--zk-text); }
.chunk { border: 1px solid var(--zk-border); border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; }
.chunk-head { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 8px; font-size: 12px; }
.chunk-content { font-size: 13px; line-height: 1.75; color: #334155; white-space: pre-wrap; }

/* 资料来源切换 */
.source-switch {
  display: inline-flex;
  padding: 3px;
  gap: 2px;
  border: 1px solid var(--zk-border);
  border-radius: 9px;
  background: #f7f9fc;
}
.source-tab {
  border: 0;
  background: transparent;
  padding: 5px 12px;
  border-radius: 7px;
  font-size: 12.5px;
  color: #64748b;
  cursor: pointer;
  transition: background-color .18s, color .18s, box-shadow .18s;
}
.source-tab b { margin-left: 3px; font-weight: 600; color: inherit; }
.source-tab:hover { color: #27587f; }
.source-tab.active {
  background: #fff;
  color: #27587f;
  font-weight: 600;
  box-shadow: 0 1px 3px rgba(15, 40, 70, .1);
}
.count-cell { font-weight: 600; color: #27587f; font-variant-numeric: tabular-nums; }
.type-tag { margin: 2px 4px 2px 0; }
.mono { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }

/* 内置条文展开区 */
.clause-list {
  padding: 4px 40px 12px;
  background: #fafcff;
  max-height: 320px;
  overflow-y: auto;
}
.clause-row {
  display: grid;
  grid-template-columns: 78px minmax(140px, 210px) 1fr 78px;
  gap: 12px;
  align-items: start;
  padding: 9px 0;
  border-bottom: 1px solid #eef2f7;
  font-size: 12.5px;
}
.clause-row:last-child { border-bottom: 0; }
.clause-no { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; color: #27587f; }
.clause-title { font-weight: 600; color: #334155; }
.clause-body { color: #526175; line-height: 1.7; }
.clause-vec { justify-self: end; }
.builtin-tip { flex: none; font-size: 11.5px; padding-top: 10px; }
.muted { color: var(--zk-text-3); font-size: 12px; }
</style>
