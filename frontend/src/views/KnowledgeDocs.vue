<template>
  <div class="docs-page">
    <!-- 页头 -->
    <div class="page-head">
      <div>
        <div class="page-head-label">知识库管理</div>
        <div class="page-head-title">文档列表</div>
        <div class="page-head-sub">查看已导入资料及其检索分块，管理你的知识库内容。</div>
      </div>
      <el-button v-if="auth.role === 'admin'" type="primary" :icon="Upload" @click="uploadVisible = true">
        导入文档
      </el-button>
    </div>

    <!-- 已入库文档卡片 -->
    <el-card shadow="never" class="docs-card">
      <template #header>
        <div class="list-head">
          <span class="list-title">已入库文档</span>
          <el-tag size="small" effect="plain" type="info">
            {{ uploadCount }} 份上传 · {{ builtinCount }} 部内置规程
          </el-tag>
          <el-button size="small" text :icon="Refresh" :loading="loading" class="list-refresh" @click="loadDocs">
            刷新
          </el-button>
        </div>
      </template>

      <el-table
        :data="docList"
        v-loading="loading"
        height="100%"
        class="docs-table"
        empty-text="暂无资料，点击右上角「导入文档」上传"
      >
        <el-table-column label="文档" min-width="240">
          <template #default="{ row }">
            <div class="doc-cell">
              <el-icon class="doc-file-ico"><Document /></el-icon>
              <div>
                <div class="doc-name" :title="row.name">
                  {{ row.name }}
                  <el-tag v-if="row.builtin" size="small" effect="plain" type="primary" class="builtin-tag">内置</el-tag>
                </div>
                <div class="doc-fmt">{{ row.source_format }}</div>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="文本片段" width="100" align="center">
          <template #default="{ row }">{{ row.chunk_count }}</template>
        </el-table-column>
        <el-table-column label="处理状态" width="130" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="statusOf(row).type" effect="light">{{ statusOf(row).text }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="原文字数" width="110" align="center">
          <template #default="{ row }">{{ row.char_count }}</template>
        </el-table-column>
        <el-table-column label="添加时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="200" align="right" fixed="right">
          <template #default="{ row }">
            <el-button v-if="!row.builtin" link type="primary" size="small" @click="preview(row)">预览</el-button>
            <el-button v-if="row.builtin" link type="primary" size="small" @click="viewArticles(row)">查看条文</el-button>
            <el-button v-if="!row.builtin && auth.role === 'admin'" link type="primary" size="small" @click="reindex(row)">
              重建索引
            </el-button>
            <el-button v-if="!row.builtin && auth.role === 'admin'" link type="danger" size="small" @click="del(row)">删除</el-button>
            <span v-if="row.builtin" class="muted builtin-tip">系统基线 · 只读</span>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 导入文档弹窗 -->
    <el-dialog v-model="uploadVisible" title="导入文档" width="520px" :close-on-click-modal="false">
      <div class="soft-alert">
        <el-icon><InfoFilled /></el-icon>
        支持 .txt / .md / .markdown / .pdf / .docx / .doc，可多选批量导入，单文件不超过 20MB；同一文件重复上传会被拦截。
      </div>
      <el-upload
        v-if="auth.role === 'admin'"
        drag
        multiple
        :http-request="doUpload"
        :before-upload="beforeDocUpload"
        :show-file-list="false"
        accept=".txt,.md,.markdown,.pdf,.docx,.doc"
      >
        <el-icon class="up-ico"><UploadFilled /></el-icon>
        <div class="el-upload__text">将文件拖到此处，或<em>点击选择文件</em></div>
      </el-upload>
      <div v-else class="muted">当前角色无导入权限（需管理员）</div>
    </el-dialog>

    <!-- 分块预览抽屉 -->
    <el-drawer v-model="previewVisible" :title="`分块预览 · ${previewDoc?.name || ''}`" size="46%">
      <div v-loading="previewLoading">
        <div v-for="(c, i) in previewChunks" :key="c.id" class="chunk-item">
          <div class="chunk-head">
            <el-tag size="small" effect="plain">片段 {{ i + 1 }}</el-tag>
            <span class="muted">{{ c.char_len }} 字</span>
          </div>
          <div class="chunk-content">{{ c.content }}</div>
        </div>
        <el-empty v-if="!previewLoading && !previewChunks.length" description="该资料没有分块" />
      </div>
    </el-drawer>

    <!-- 内置规程条文抽屉（只读） -->
    <el-drawer v-model="articleVisible" :title="`内置条文 · ${articleDoc?.name || ''}`" size="46%">
      <div class="soft-alert">
        <el-icon><InfoFilled /></el-icon>
        系统初始化写入的基线知识库，问答与检索会自动使用；此处仅可查看，不可删除或重建索引。
      </div>
      <div v-for="a in articleRows" :key="a.id" class="chunk-item">
        <div class="chunk-head">
          <el-tag size="small" effect="plain">{{ a.article_no }}</el-tag>
          <span class="article-title">{{ a.title }}</span>
          <span class="muted">{{ a.category }}</span>
          <el-tag v-if="a.indexed" size="small" effect="plain" type="success">已建向量</el-tag>
        </div>
        <div class="chunk-content">{{ a.content }}</div>
      </div>
      <el-empty v-if="!articleRows.length" description="该规程暂无条文" />
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Upload, Refresh, Document, UploadFilled, InfoFilled } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import {
  agentDocList, agentDocUpload, agentDocDelete, agentDocChunks, agentDocReindex,
  agentArticleList,
} from '@/api'

const auth = useAuthStore()
const docList = ref([])
const loading = ref(false)
const uploadVisible = ref(false)
const previewVisible = ref(false)
const previewLoading = ref(false)
const previewDoc = ref(null)
const previewChunks = ref([])
const articleVisible = ref(false)
const articleDoc = ref(null)

const uploadCount = computed(() => docList.value.filter((d) => !d.builtin).length)
const builtinCount = computed(() => docList.value.filter((d) => d.builtin).length)
const articleRows = computed(() => articleDoc.value?.articles || [])

onMounted(loadDocs)

async function loadDocs() {
  loading.value = true
  try {
    // 上传资料来自 /agent/documents；内置基线条文来自 /agent/articles，
    // 按规程名分组后作为只读条目一起展示，让文档列表能覆盖问答真正用到的全部知识。
    const [docsRes, artRes] = await Promise.all([
      agentDocList(),
      agentArticleList({ page_size: 200 }),
    ])
    const uploaded = docsRes.data?.list || []
    const groups = new Map()
    for (const a of artRes.data?.list || []) {
      const key = a.spec_name || '内置规程'
      if (!groups.has(key)) groups.set(key, [])
      groups.get(key).push(a)
    }
    const builtin = [...groups.entries()].map(([name, items], i) => ({
      id: `builtin-${i}`,
      name,
      source_format: '内置条文库 · 系统基线',
      char_count: items.reduce((sum, a) => sum + (a.content?.length || 0), 0),
      chunk_count: items.length,
      indexed: items.filter((a) => a.indexed).length,
      created_at: null,
      builtin: true,
      articles: items,
    }))
    docList.value = [...uploaded, ...builtin]
  } catch (err) {
    docList.value = []
  } finally {
    loading.value = false
  }
}

function viewArticles(row) {
  articleDoc.value = row
  articleVisible.value = true
}

function statusOf(row) {
  if (!row.indexed) return { type: 'info', text: '待索引' }
  if (row.indexed >= row.chunk_count) return { type: 'success', text: '可用于问答' }
  return { type: 'warning', text: `索引中 ${row.indexed}/${row.chunk_count}` }
}

function fmtTime(t) {
  if (!t) return '—'
  const d = new Date(t)
  if (Number.isNaN(d.getTime())) return t
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日 ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

// 上传前校验：体积超过 20MB 直接提示并取消上传（与后端 MAX_FILE_BYTES 保持一致）
const MAX_FILE_MB = 20
function beforeDocUpload(file) {
  if (file.size > MAX_FILE_MB * 1024 * 1024) {
    ElMessage.error(`文件超过 ${MAX_FILE_MB}MB 上限（当前 ${(file.size / 1024 / 1024).toFixed(1)}MB），请拆分或精简后上传`)
    return false
  }
  return true
}

// 批量上传队列：多选文件逐个串行处理，避免并发解析/向量化把服务压垮
const uploadQueue = []
const uploading = ref(false)
async function doUpload(opt) {
  uploadQueue.push(opt.file)
  if (uploading.value) return
  uploading.value = true
  const okList = []
  const dupList = []
  const failList = []
  try {
    while (uploadQueue.length) {
      const f = uploadQueue.shift()
      const fd = new FormData()
      fd.append('file', f)
      try {
        await agentDocUpload(fd)
        okList.push(f.name)
      } catch (err) {
        const detail = err?.response?.data?.detail || err?.message || '未知错误'
        if (err?.response?.status === 409) dupList.push(detail)
        else failList.push(`${f.name}：${detail}`)
      }
    }
  } finally {
    uploading.value = false
  }

  if (okList.length) {
    ElMessage.success(`已导入 ${okList.length} 个文件：${okList.join('、')}`)
    uploadVisible.value = false
    loadDocs()
  }
  if (dupList.length) ElMessage.warning(dupList.length === 1 ? dupList[0] : `${dupList.length} 个文件重复已跳过：${dupList.join('；')}`)
  if (failList.length) ElMessage.error(failList.length === 1 ? failList[0] : `${failList.length} 个文件导入失败：${failList.join('；')}`)
}

async function preview(row) {
  previewDoc.value = row
  previewVisible.value = true
  previewLoading.value = true
  try {
    const res = await agentDocChunks(row.id)
    previewChunks.value = res.data?.list || []
  } catch (err) {
    previewChunks.value = []
  } finally {
    previewLoading.value = false
  }
}

async function reindex(row) {
  try {
    const res = await agentDocReindex(row.id)
    ElMessage.success(res.data?.message || '已重建索引')
    loadDocs()
  } catch (err) {
    // 统一错误提示
  }
}

function del(row) {
  ElMessageBox.confirm(`确认删除《${row.name}》？其分块与向量将一并清除。`, '删除确认', { type: 'warning' })
    .then(async () => {
      await agentDocDelete(row.id)
      ElMessage.success('已删除')
      loadDocs()
    })
    .catch(() => {})
}
</script>

<style scoped>
/* 页面整体锁定在视口高度内：页头与卡片头固定，表格在卡片内部滚动，不再把整页无限撑高 */
.docs-page {
  height: calc(100vh - 96px); /* 视口 - 顶栏 56px - 内容区上下 padding 40px */
  display: flex;
  flex-direction: column;
  max-width: 1200px;
  margin: 0 auto;
}
.docs-page .page-head { flex: none; }
.docs-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.docs-card :deep(.el-card__body) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.docs-table { flex: 1; min-height: 0; }
.list-head { display: flex; align-items: center; gap: 10px; }
.list-title { font-size: 15px; font-weight: 600; }
.list-refresh { margin-left: auto; }
.doc-cell { display: flex; align-items: center; gap: 10px; }
.doc-file-ico {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  background: #e9f1f8;
  color: #285c88;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.doc-name { font-weight: 600; font-size: 13px; color: var(--zk-text); max-width: 320px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.doc-fmt { font-size: 11px; color: var(--zk-text-3); }
.builtin-tag { margin-left: 6px; vertical-align: middle; font-weight: 400; }
.builtin-tip { font-size: 11px; margin-left: 6px; }
.article-title { font-weight: 600; color: var(--zk-text); }
.up-ico { font-size: 40px; color: #c2c5cb; margin-bottom: 8px; }
.chunk-item { margin-bottom: 14px; }
.chunk-head { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
.chunk-content {
  background: #fafafa;
  border: 1px solid var(--zk-border);
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 13px;
  line-height: 1.7;
  color: #374151;
  white-space: pre-wrap;
}
.muted { color: var(--zk-text-3); font-size: 12px; }
</style>
