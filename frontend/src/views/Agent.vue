<template>
  <div class="page-container agent-page">
    <div class="page-title agent-title">
      <span class="title-ico"><el-icon><ChatDotRound /></el-icon></span>
      <span class="title-text">施工规范问答助手</span>
      <el-tag size="small" :type="mode === 'online' ? 'warning' : 'success'" effect="plain">
        {{ mode === 'online' ? 'Qwen3.8-Max · 深度推理' : '本地规范知识库 · 离线可用' }}
      </el-tag>
      <el-radio-group v-model="mode" size="small" class="mode-switch" @change="onModeChange">
        <el-radio-button value="offline">离线模式</el-radio-button>
        <el-radio-button value="online">AI 在线模式</el-radio-button>
      </el-radio-group>
      <!-- 深度思考开关（仅在线模式）：关掉后跳过思维链，正文直接逐字输出 -->
      <el-tooltip
        v-if="mode === 'online'"
        placement="bottom"
        :content="
          deepThink
            ? '开启：先展示思考过程再回答，更严谨、更深入，但等待更久'
            : '关闭：跳过思考过程，回答直接输出，速度快约 2~3 倍'
        "
      >
        <el-switch
          v-model="deepThink"
          size="small"
          inline-prompt
          active-text="深度思考"
          inactive-text="快速回答"
          class="think-switch"
          @change="onDeepThinkChange"
        />
      </el-tooltip>
    </div>

    <div class="agent-body">
      <!-- 左侧：对话区 -->
      <el-card shadow="never" class="chat-card">
        <div ref="msgBox" class="msg-box" @scroll.passive="onMsgScroll">
          <div
            v-for="(m, i) in messages"
            :key="i"
            class="msg-row"
            :class="m.role === 'user' ? 'msg-user' : 'msg-bot'"
          >
            <el-avatar :size="34" :style="m.role === 'user' ? 'background:#1677ff' : 'background:#36a3f7'">
              <el-icon><component :is="m.role === 'user' ? 'User' : 'Star'" /></el-icon>
            </el-avatar>
            <div class="msg-main">
              <div class="bubble">
                <!-- 思考过程（在线模式） -->
                <div v-if="m.thinking !== undefined && m.thinking !== null" class="thinking-box">
                  <div class="thinking-head" @click="toggleThinking(m)">
                    <el-icon class="thinking-arrow">
                      <component :is="m.thinkingExpanded ? 'ArrowDown' : 'ArrowRight'" />
                    </el-icon>
                    <span class="thinking-title">思考过程</span>
                    <el-tag size="small" type="warning" effect="plain">
                      耗时 {{ (m.thinkingElapsed || 0).toFixed(1) }} s
                    </el-tag>
                    <span class="thinking-toggle">{{ m.thinkingExpanded ? '收起' : '展开' }}</span>
                  </div>
                  <div v-show="m.thinkingExpanded" class="thinking-content">
                    {{ m.thinking || '（暂无思考内容）' }}<span v-if="m.streaming && m.stage === 'thinking'" class="cursor">|</span>
                  </div>
                </div>

                <div class="bubble-text">
                  {{ m.text }}<span v-if="m.streaming && m.stage !== 'thinking'" class="cursor">|</span>
                </div>

                <!-- 引用来源：离线/在线均展示（在线引用由后端随 done 事件返回） -->
                <div v-if="m.citations && m.citations.length" class="citations">
                  <div class="citations-title">
                    <el-icon><Reading /></el-icon>
                    <span>引用来源</span>
                  </div>
                  <div class="cite-links">
                    <el-link
                      v-for="c in m.citations"
                      :key="c.id"
                      type="primary"
                      class="cite-link"
                      :underline="false"
                      @click="openCite(c)"
                    >
                      《{{ c.title || c.spec }}》{{ c.article_no }}
                    </el-link>
                  </div>
                </div>
              </div>
              <div class="msg-meta">
                <el-tag
                  v-if="m.confidence"
                  size="small"
                  :type="confTag(m.confidence)"
                  effect="plain"
                >
                  匹配度：{{ confText(m.confidence) }}
                </el-tag>
                <span v-if="m.elapsed_ms !== undefined" class="muted">{{ m.mode === 'online' ? '回答耗时' : '检索耗时' }} {{ m.elapsed_ms }} ms</span>
                <el-tag v-if="m.mode" size="small" effect="plain" :type="m.mode === 'online' ? 'warning' : 'success'">
                  {{ m.mode === 'online' ? (m.thinking === null ? 'AI 快速' : 'AI 在线') : '离线' }}
                </el-tag>
                <el-tag v-if="m.mode === 'offline'" size="small" effect="plain" :type="m.used_vector ? 'primary' : 'info'">
                  {{ m.used_vector ? '语义检索' : '关键词检索' }}
                </el-tag>
                <el-button
                  class="msg-del"
                  size="small"
                  text
                  :icon="Delete"
                  title="删除这条对话"
                  @click="deleteMessage(i)"
                />
              </div>
            </div>
          </div>

          <!-- 等待中 -->
          <div v-if="sending" class="msg-row msg-bot">
            <el-avatar :size="34" style="background:#36a3f7">
              <el-icon><Star /></el-icon>
            </el-avatar>
            <div class="msg-main">
              <div class="bubble typing">
                <span></span><span></span><span></span>
              </div>
              <div class="msg-meta muted">
                {{ sendingTip }}
              </div>
            </div>
          </div>
        </div>

        <!-- 用户上滑看历史时不再被强行拽回底部，点此回到最新 -->
        <el-button
          v-if="!autoScroll"
          class="back-bottom"
          size="small"
          round
          :icon="ArrowDown"
          @click="backToBottom"
        >
          回到最新
        </el-button>

        <!-- 输入区 -->
        <div class="input-area">
          <el-input
            v-model="input"
            type="textarea"
            :rows="2"
            resize="none"
            maxlength="500"
            placeholder="请输入施工/安全问题，例如：瓦斯超限多少必须撤人？（Enter 发送，Shift+Enter 换行）"
            @keydown.enter="onEnter"
          />
          <div class="input-actions">
            <span class="save-tip muted">对话已本地保存，刷新或重进不丢失</span>
            <el-button :icon="Delete" :disabled="sending" @click="clearChat">清空对话</el-button>
            <el-button v-if="streaming" type="danger" :icon="VideoPause" @click="stopGenerate">停止生成</el-button>
            <el-button type="primary" :icon="Promotion" :loading="sending && !streaming" @click="submit(input)">
              发送
            </el-button>
          </div>
        </div>
      </el-card>

      <!-- 右侧：辅助面板 -->
      <div class="side-panel">
        <div class="side-tools">
          <span class="side-tools-title">辅助面板</span>
          <el-button size="small" text @click="toggleAllPanels">
            {{ allOpen ? '全部收起' : '全部展开' }}
          </el-button>
        </div>
        <!-- AI 模型信息（仅在线模式） -->
        <div v-if="mode === 'online'" class="side-card">
          <div class="side-card-head" @click="panels.model = !panels.model">
            <span class="side-card-title"><el-icon class="head-ico ico-purple"><MagicStick /></el-icon> AI 模型</span>
            <el-icon class="fold-arrow" :class="{ open: panels.model }"><ArrowDown /></el-icon>
          </div>
          <div v-show="panels.model" class="side-card-body">
          <div class="model-info">
            <div class="model-row">
              <span class="model-label">模型名称</span>
              <span class="model-value">{{ modelInfo.model || 'qwen-max-latest' }}</span>
            </div>
            <div class="model-row">
              <span class="model-label">运行模式</span>
              <el-tag size="small" type="warning" effect="plain">深度推理（思维链）</el-tag>
            </div>
            <div class="model-row">
              <span class="model-label">超时时间</span>
              <span class="model-value">{{ modelInfo.timeout || 120 }} 秒</span>
            </div>
            <div class="model-row">
              <span class="model-label">连接状态</span>
              <el-tag size="small" :type="healthTag.type" effect="plain">
                {{ healthTag.text }}
              </el-tag>
              <el-button size="small" text :loading="healthLoading" @click="loadHealth">检测</el-button>
            </div>
          </div>
          </div>
        </div>

        <div class="side-card">
          <div class="side-card-head" @click="panels.kb = !panels.kb">
            <span class="side-card-title"><el-icon class="head-ico ico-blue"><Reading /></el-icon> 知识库概览</span>
            <el-icon class="fold-arrow" :class="{ open: panels.kb }"><ArrowDown /></el-icon>
          </div>
          <div v-show="panels.kb" class="side-card-body">
          <div class="kb-total">
            共收录 <b>{{ kbTotal }}</b> 条规范条文
          </div>
          <div class="vec-status">
            <span class="muted">语义索引：</span>
            <el-tag size="small" effect="plain" :type="vectorStatus.ready ? 'success' : 'info'">
              {{ vectorStatus.ready ? `已就绪 ${vectorStatus.indexed}/${vectorStatus.total}` : '未建立' }}
            </el-tag>
            <el-button
              v-if="auth.role === 'admin'"
              size="small"
              text
              :loading="reindexLoading"
              @click="doReindex"
            >
              重建
            </el-button>
          </div>
          <div class="kb-cats">
            <el-tag
              v-for="c in categories"
              :key="c.category"
              size="small"
              effect="plain"
              class="kb-cat"
              @click="submit(c.category)"
            >
              {{ c.category }} · {{ c.count }}
            </el-tag>
          </div>
          </div>
        </div>

        <!-- 资料管理（RAG）：点击打开独立知识库管理弹窗 -->
        <div class="side-card">
          <div class="side-card-head" @click="openRagDialog">
            <span class="side-card-title"><el-icon class="head-ico ico-green"><FolderOpened /></el-icon> 资料管理（RAG）</span>
            <el-tag v-if="docList.length" size="small" effect="plain" class="count-tag">{{ docList.length }}</el-tag>
            <el-icon class="fold-arrow"><ArrowRight /></el-icon>
          </div>
        </div>

        <!-- 检索测试已独立为 /agent-search 页面（左侧菜单可进） -->

        <div class="side-card">
          <div class="side-card-head" @click="panels.hot = !panels.hot">
            <span class="side-card-title"><el-icon class="head-ico ico-orange"><MagicStick /></el-icon> 常用问题</span>
            <el-icon class="fold-arrow" :class="{ open: panels.hot }"><ArrowDown /></el-icon>
          </div>
          <div v-show="panels.hot" class="side-card-body">
          <div
            v-for="q in hotQuestions"
            :key="q"
            class="hot-item"
            @click="submit(q)"
          >
            <el-icon><ArrowRight /></el-icon>
            <span>{{ q }}</span>
          </div>
          </div>
        </div>

        <div class="side-card">
          <div class="side-card-head" @click="panels.history = !panels.history">
            <span class="side-card-title"><el-icon class="head-ico ico-gray"><Clock /></el-icon> 最近提问</span>
            <el-icon class="fold-arrow" :class="{ open: panels.history }"><ArrowDown /></el-icon>
          </div>
          <div v-show="panels.history" class="side-card-body">
          <el-empty v-if="!historyList.length" description="暂无记录" :image-size="60" />
          <div
            v-for="h in historyList"
            :key="h.id"
            class="history-item"
            @click="submit(h.question)"
          >
            <div class="history-q">{{ h.question }}</div>
            <div class="history-time">{{ h.created_at }} · 命中 {{ h.matched }} 条</div>
          </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 知识库管理（独立弹窗：上传资料 → 自动分块 → 建向量索引） -->
    <el-dialog
      v-model="ragDialog"
      title="资料管理（RAG 知识库）"
      width="760px"
      :close-on-click-modal="false"
      @open="loadDocs"
    >
      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="支持 .txt / .md / .pdf / .docx / .doc 资料文件"
        description="导入后自动分块并建立向量索引，离线问答时即可引用这些资料作答。"
      />

      <div class="rag-section">
        <el-collapse v-model="artOpen" class="art-collapse">
          <el-collapse-item name="articles">
            <template #title>
              <span class="art-collapse-title">
                <span class="rag-section-title">内置规范条文（{{ articleTotal }} 条 · 只读）</span>
                <span class="art-fold-tip muted">点击展开 / 收起 · 问答自动引用</span>
              </span>
            </template>
            <div class="rag-toolbar">
              <el-input
                v-model="articleKeyword"
                size="small"
                placeholder="搜索条文号 / 标题 / 正文，回车查询"
                clearable
                class="rag-search"
                @keyup.enter="loadArticles"
                @clear="loadArticles"
              />
              <span class="muted rag-hint-inline">
                已就绪 {{ vectorStatus.indexed }}/{{ vectorStatus.total }} · 右上角统计的就是它们的向量
              </span>
            </div>
            <el-empty v-if="!articles.length" description="未匹配到条文" :image-size="50" />
            <div v-else class="art-list">
              <div v-for="a in articles" :key="a.id" class="art-item" @click="toggleArticle(a)">
                <div class="art-head">
                  <span class="art-no">{{ a.article_no }}</span>
                  <span class="art-title" :title="a.title">{{ a.title }}</span>
                  <el-tag v-if="a.category" size="small" effect="plain">{{ a.category }}</el-tag>
                  <el-tag size="small" :type="a.indexed ? 'success' : 'warning'" effect="plain">
                    {{ a.indexed ? '已索引' : '未索引' }}
                  </el-tag>
                </div>
                <div v-if="expandedArticle === a.id" class="art-content">
                  {{ a.content }}
                  <div class="art-src muted">来源：{{ a.spec_name }}{{ a.keywords ? ' · 关键词：' + a.keywords : '' }}</div>
                </div>
              </div>
            </div>
          </el-collapse-item>
        </el-collapse>
      </div>

      <div class="rag-section">
        <div class="rag-section-title">新增知识库资料</div>
        <el-upload
          v-if="auth.role === 'admin'"
          drag
          :http-request="doUpload"
          :show-file-list="false"
          accept=".txt,.md,.markdown,.pdf,.docx,.doc"
          class="rag-upload"
        >
          <el-icon class="rag-upload-icon"><UploadFilled /></el-icon>
          <div class="el-upload__text">将资料拖到此处，或<em>点击选择文件</em></div>
          <template #tip>
            <div class="el-upload__tip muted">支持 .txt / .md / .markdown / .pdf / .docx / .doc，导入后立即分块并建索引</div>
          </template>
        </el-upload>
        <div v-else class="muted rag-tip">当前角色无导入权限（需管理员）</div>
      </div>

      <div class="rag-section">
        <div class="rag-list-head">
          <span class="rag-section-title">已入库资料（{{ docList.length }}）</span>
          <el-button size="small" text :icon="Refresh" :loading="uploadLoading" @click="loadDocs">
            刷新
          </el-button>
        </div>
        <el-empty v-if="!docList.length" description="暂无资料，请先导入" :image-size="60" />
        <div v-for="d in docList" :key="d.id" class="doc-item">
          <div class="doc-name" :title="d.name">{{ d.name }}</div>
          <div class="doc-meta muted">
            {{ d.chunk_count }} 片段 · {{ d.char_count }} 字 · 已索引 {{ d.indexed }}
          </div>
          <div class="doc-ops">
            <el-button size="small" text @click="viewChunks(d)">分块</el-button>
            <el-button
              v-if="auth.role === 'admin'"
              size="small"
              text
              @click="reindexDoc(d)"
            >
              重建索引
            </el-button>
            <el-button
              v-if="auth.role === 'admin'"
              size="small"
              text
              type="danger"
              @click="delDoc(d)"
            >
              删除
            </el-button>
          </div>
        </div>
      </div>

      <template #footer>
        <el-button @click="ragDialog = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 分块查看（R-02：能查看分块内容与切分参数） -->
    <el-dialog v-model="chunkDialog" :title="`分块内容 · ${chunkDoc?.name || ''}`" width="720px">
      <div class="chunk-meta muted">
        共 {{ chunkList.length }} 个片段 · 分块长度 {{ chunkDoc?.chunk_size }} 字 · 重叠
        {{ chunkDoc?.chunk_overlap }} 字
      </div>
      <el-empty v-if="!chunkList.length" description="无分块" :image-size="60" />
      <div v-for="c in chunkList" :key="c.id" class="chunk-item">
        <div class="chunk-head">
          <el-tag size="small" effect="plain">片段 #{{ c.chunk_index + 1 }}</el-tag>
          <span class="muted">{{ c.char_len }} 字</span>
        </div>
        <div class="chunk-content">{{ c.content }}</div>
      </div>
    </el-dialog>

    <!-- 引用条文详情（点击引用链接查看） -->
    <el-dialog
      v-model="citeVisible"
      :title="citeDetail ? `《${citeDetail.title || citeDetail.spec}》${citeDetail.article_no}` : '条文详情'"
      width="640px"
    >
      <div v-if="citeDetail" class="cite-detail">
        <el-tag size="small" effect="plain" type="info">{{ citeDetail.category }}</el-tag>
        <div class="cite-detail-body">{{ citeDetail.content }}</div>
        <div v-if="citeDetail.matched_keywords && citeDetail.matched_keywords.length" class="cite-kw">
          <span class="cite-kw-label">命中关键词：</span>
          <el-tag
            v-for="k in citeDetail.matched_keywords"
            :key="k"
            size="small"
            type="info"
            effect="plain"
          >
            {{ k }}
          </el-tag>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Promotion, VideoPause } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import {
  agentAsk, agentHotQuestions, agentCategories, agentHistory, agentHealthCheck,
  agentAskHybrid, agentVectorStatus, agentReindex,
  agentDocList, agentDocUpload, agentDocChunks, agentDocDelete, agentDocReindex,
  agentArticleList,
} from '@/api'

const msgBox = ref(null)
const input = ref('')
const sending = ref(false)
const streaming = ref(false)
const messages = ref([])
const hotQuestions = ref([])
const categories = ref([])
const historyList = ref([])
const kbTotal = ref(0)

// 问答模式：offline = 本地知识库离线检索，online = 通义千问在线推理
const mode = ref('offline')
// 在线模式流式阶段：thinking = 深度推理中，answer = 生成回答中
const stage = ref('thinking')
// 深度思考开关：关闭后不展示思维链，正文直接流式输出（选择记在本地，刷新后保留）
const deepThink = ref(localStorage.getItem('zk_deep_think') !== '0')
function onDeepThinkChange(v) {
  localStorage.setItem('zk_deep_think', v ? '1' : '0')
}
const modelInfo = ref({})
const healthLoading = ref(false)
const healthStatus = ref('')
const vectorStatus = ref({})
const reindexLoading = ref(false)
const auth = useAuthStore()

// 右侧面板折叠状态：管理类默认收起，信息类默认展开
// （资料管理已改为独立弹窗，不再属于折叠面板）
const panels = reactive({ model: true, kb: true, search: false, hot: true, history: true })

const allOpen = computed(() => Object.values(panels).every(Boolean))
function toggleAllPanels() {
  const open = !allOpen.value
  Object.keys(panels).forEach((k) => {
    panels[k] = open
  })
}

// RAG 资料管理与独立检索
const docList = ref([])
const uploadLoading = ref(false)
const ragDialog = ref(false)
// 内置规范条文（只读基线知识，与上传资料分开统计）
const articles = ref([])
const articleTotal = ref(0)
const articleKeyword = ref('')
const expandedArticle = ref(null)
const artOpen = ref([]) // 默认收起，点标题展开
const chunkDialog = ref(false)
const chunkDoc = ref(null)
const chunkList = ref([])
const searchForm = ref(null) // 检索测试已独立为 /agent-search 页面

// 对话记忆：按模式分别存 localStorage，刷新/重进页面不丢失
const CHAT_STORE_KEY = 'zk_agent_chat'
const MAX_STORED = 60

function storeKeyOf(m) {
  return `${CHAT_STORE_KEY}_${m}`
}

function loadMessages(m) {
  try {
    const raw = localStorage.getItem(storeKeyOf(m))
    if (!raw) return null
    const list = JSON.parse(raw)
    if (!Array.isArray(list) || !list.length) return null
    // 恢复时清除流式状态，避免出现残留光标
    return list.map((x) => ({ ...x, streaming: false }))
  } catch (err) {
    return null
  }
}

function saveMessages() {
  try {
    const list = messages.value
      .filter((m) => !m.streaming)
      .slice(-MAX_STORED)
      .map((m) => ({
        role: m.role,
        text: m.text,
        thinking: m.thinking,
        thinkingExpanded: m.thinkingExpanded,
        thinkingElapsed: m.thinkingElapsed,
        citations: m.citations || [],
        confidence: m.confidence,
        elapsed_ms: m.elapsed_ms,
        mode: m.mode,
        used_vector: m.used_vector,
      }))
    localStorage.setItem(storeKeyOf(mode.value), JSON.stringify(list))
  } catch (err) {
    // 忽略（如隐私模式禁用 localStorage）
  }
}
let controller = null

/**
 * 在线模式打字机：把 SSE 收到的片段先入队列，再按固定节奏逐字渲染，
 * 避免服务端一次性吐出大段内容时"整块蹦出来"，观感更接近逐字生成
 */
let typeTimer = null
const typeQueue = []
const TYPE_SPEED = 16 // 帧间隔(ms)，越小越快

// field=目标字段(text/thinking)，step=每帧输出字数（思考链快一点，正文逐字）
function enqueueType(msg, field, chunk, step = 1) {
  if (!chunk) return
  typeQueue.push({ msg, field, content: chunk, step })
  if (typeTimer) return
  typeTimer = setInterval(() => {
    const head = typeQueue[0]
    if (!head) {
      clearInterval(typeTimer)
      typeTimer = null
      return
    }
    head.msg[head.field] += head.content.slice(0, head.step)
    head.content = head.content.slice(head.step)
    if (!head.content.length) typeQueue.shift()
    scrollToBottom()
  }, TYPE_SPEED)
}

// 立即停止打字机并丢弃未渲染的片段（停止生成 / 出错时用）
function stopTypeQueue() {
  if (typeTimer) {
    clearInterval(typeTimer)
    typeTimer = null
  }
  typeQueue.length = 0
}

// 等待队列播完（结束流时调用，避免文字还在跳光标就消失）
function waitTypeDone() {
  return new Promise((resolve) => {
    const check = setInterval(() => {
      if (!typeTimer && !typeQueue.length) {
        clearInterval(check)
        resolve()
      }
    }, 60)
  })
}

// 引用条文详情弹窗
const citeVisible = ref(false)
const citeDetail = ref(null)
function openCite(c) {
  citeDetail.value = c
  citeVisible.value = true
}

const sendingTip = computed(() => {
  if (mode.value !== 'online') return '正在检索规范知识库…'
  if (!deepThink.value) return '正在生成回答…'
  return stage.value === 'thinking' ? 'AI 正在深度推理…' : '正在生成回答…'
})

const healthTag = computed(() => {
  if (healthStatus.value === 'ok') return { type: 'success', text: '已连接' }
  if (healthStatus.value === 'error') return { type: 'danger', text: '不可用' }
  return { type: 'info', text: '未检测' }
})

function confText(c) {
  return ({ high: '高', medium: '中', low: '低' })[c] || '低'
}
function confTag(c) {
  return ({ high: 'success', medium: 'warning', low: 'info' })[c] || 'info'
}

function pushWelcome() {
  const offlineText =
    '您好，我是「施工规范问答助手」。\n' +
    '我可以基于本地规范知识库（煤矿安全规程、防治水细则、爆破作业规程等）为您检索相关条文，' +
    '并给出【条文原文 + 出处（规程名 + 条号）】，全程离线运行，无需联网。\n\n' +
    '试试点击右侧常用问题，或直接输入您的疑问。'
  const onlineText =
    '您好，我是「施工规范问答助手」AI 在线模式，您可以叫我小黄帽子。\n' +
    '我基于 Qwen3.8-Max 大模型运行，具备深度推理能力，会先展示思考过程，再给出回答，' +
    '并尽可能引用《煤矿安全规程》《建筑施工安全检查标准》等规范名称与条号。\n\n' +
    '复杂的安全技术问题尽管问我，我会给出"现场应该怎么做"的实操建议。'
  messages.value = [
    {
      role: 'assistant',
      text: mode.value === 'online' ? onlineText : offlineText,
      citations: [],
      confidence: null,
      mode: mode.value,
    },
  ]
}

function onModeChange() {
  if (streaming.value) stopGenerate()
  sending.value = false
  // 切换到该模式已保存的对话，没有才显示欢迎语
  const saved = loadMessages(mode.value)
  messages.value = saved || []
  if (!saved) pushWelcome()
  scrollToBottom(true)
  if (mode.value === 'online') loadHealth()
}

function deleteMessage(i) {
  const target = messages.value[i]
  messages.value.splice(i, 1)
  // 删除提问时，连同其后一条助手回复一起删除，保持问答成对
  if (target.role === 'user' && messages.value[i] && messages.value[i].role === 'assistant') {
    messages.value.splice(i, 1)
  }
  if (!messages.value.length) pushWelcome()
  saveMessages()
}

function toggleThinking(m) {
  m.thinkingExpanded = !m.thinkingExpanded
}

// 是否自动跟随底部：用户往上翻看历史时置 false，新内容不再强行把视图拽回底部
const autoScroll = ref(true)
let lastScrollAt = 0

function scrollToBottom(force = false) {
  if (!force && !autoScroll.value) return
  // 节流：打字机每 16ms 都会调用，这里限制为 ~100ms 一次，
  // 避免每秒 60 次读 scrollHeight 触发强制重排，导致滑动卡顿
  const now = Date.now()
  if (!force && now - lastScrollAt < 100) return
  lastScrollAt = now
  nextTick(() => {
    const el = msgBox.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

function onMsgScroll() {
  const el = msgBox.value
  if (!el) return
  // 距底部 60px 以内视为「贴底」，重新开启自动跟随
  const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60
  autoScroll.value = atBottom
}

function backToBottom() {
  autoScroll.value = true
  scrollToBottom(true)
}

function onEnter(e) {
  if (e.shiftKey) return
  e.preventDefault()
  submit(input.value)
}

function buildHistory() {
  return messages.value
    .filter((m) => m.text && !m.streaming)
    .slice(-20)
    .map((m) => ({ role: m.role === 'user' ? 'user' : 'assistant', content: m.text }))
}

async function submit(question) {
  const q = (question || '').trim()
  if (!q || sending.value) return
  input.value = ''
  messages.value.push({ role: 'user', text: q, citations: [], mode: mode.value })
  sending.value = true
  autoScroll.value = true
  scrollToBottom(true)

  if (mode.value === 'online') {
    await submitOnline(q)
  } else {
    await submitOffline(q)
  }

  sending.value = false
  streaming.value = false
  saveMessages()
  scrollToBottom()
}

async function submitOffline(q) {
  try {
    // 优先走语义向量 + 关键词的混合检索；接口不可用时自动回退纯关键词检索
    let res
    try {
      res = await agentAskHybrid({ question: q })
    } catch (e) {
      res = await agentAsk({ question: q })
    }
    const d = res.data || {}
    messages.value.push({
      role: 'assistant',
      text: d.answer || '暂无结果',
      citations: d.citations || [],
      confidence: d.confidence,
      elapsed_ms: d.elapsed_ms,
      mode: 'offline',
      used_vector: !!d.used_vector,
    })
    loadHistory()
  } catch (err) {
    bot.streaming = false
    bot.text = '抱歉，问答服务暂时不可用，请稍后重试。'
    ElMessage.error('问答请求失败，请稍后重试')
  }
}

async function submitOnline(q) {
  const token = localStorage.getItem('zk_access_token') || ''
  // 必须 reactive：打字机在闭包里累积文字，普通对象不触发视图更新，
  // 会导致内容攒到最后一次性弹出（正是"整段蹦出来"的根因）
  // 关闭深度思考时 thinking 置 null：不渲染思考区，正文从第一个字起就在正文区输出
  const useThink = deepThink.value
  const bot = reactive({
    role: 'assistant',
    text: '',
    thinking: useThink ? '' : null,
    thinkingExpanded: true,
    thinkingElapsed: 0,
    citations: [],
    confidence: null,
    mode: 'online',
    streaming: true,
    stage: useThink ? 'thinking' : 'answer',
    deepThink: useThink,
  })
  messages.value.push(bot)

  controller = new AbortController()
  streaming.value = true
  stage.value = useThink ? 'thinking' : 'answer'
  let gotError = false

  // 思考阶段实时计时（每 100ms 跳动），进入回答阶段后定格；快速模式无需计时
  const thinkStart = Date.now()
  const thinkTimer = useThink
    ? setInterval(() => {
        if (bot.stage === 'thinking') {
          bot.thinkingElapsed = (Date.now() - thinkStart) / 1000
        } else {
          clearInterval(thinkTimer)
        }
      }, 100)
    : null

  try {
    const res = await fetch('/api/v1/agent/ask-online', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        question: q,
        history: buildHistory(),
        mode: useThink ? 'thinking' : 'quick',
      }),
      signal: controller.signal,
    })

    if (!res.ok || !res.body) {
      throw new Error(`HTTP ${res.status}`)
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parts = buffer.split('\n\n')
      buffer = parts.pop() || ''
      for (const part of parts) {
        const line = part.trim()
        if (!line.startsWith('data:')) continue
        const payload = line.slice(5).trim()
        if (payload === '[DONE]') continue
        let evt
        try {
          evt = JSON.parse(payload)
        } catch (e) {
          continue
        }
        if (evt.type === 'thinking') {
          if (stage.value !== 'thinking') stage.value = 'thinking'
          bot.stage = 'thinking'
          // 思考链快速掠过（每帧 3 字），正文逐字输出
          enqueueType(bot, 'thinking', evt.content || '', 3)
        } else if (evt.type === 'answer') {
          stage.value = 'answer'
          bot.stage = 'answer'
          enqueueType(bot, 'text', evt.content || '')
        } else if (evt.type === 'done') {
          bot.confidence = evt.confidence || 'high'
          // 优先用本地实时计时（后端值兜底），保证思考耗时与实际观感一致
          bot.thinkingElapsed = evt.thinking_elapsed || bot.thinkingElapsed
          bot.elapsed_ms = evt.elapsed_ms
          if (evt.citations && evt.citations.length) bot.citations = evt.citations  // 在线/离线统一接收引用
          bot.retrieved = evt.retrieved
        } else if (evt.type === 'error') {
          gotError = true
          stopTypeQueue()
          ElMessage.error(evt.message || 'AI 推理失败')
          if (!bot.text) bot.text = `抱歉，${evt.message || 'AI 推理失败'}。`
        }
      }
    }
  } catch (err) {
    stopTypeQueue()
    if (err.name !== 'AbortError') {
      gotError = true
      ElMessage.error('AI 在线问答失败，请检查网络或模型配置')
      if (!bot.text) bot.text = '抱歉，AI 在线问答失败，请检查网络或模型配置。'
    } else {
      bot.text = bot.text ? `${bot.text}\n\n（已停止生成）` : '（已停止生成）'
    }
  } finally {
    // 思考计时器停止（进入回答阶段后由回调自行清除，这里兜底）
    clearInterval(thinkTimer)
    // 等打字队列播完再收尾，避免最后一截被截断
    await waitTypeDone()
    bot.streaming = false
    controller = null
    if (!gotError) loadHistory()
  }
}

function stopGenerate() {
  if (controller) {
    controller.abort()
    controller = null
  }
  // 停止在线模式的打字机渲染（已显示的文字保留，未渲染部分丢弃）
  stopTypeQueue()
  const last = messages.value[messages.value.length - 1]
  if (last && last.streaming) last.streaming = false
  streaming.value = false
  saveMessages()
}

function clearChat() {
  if (streaming.value) stopGenerate()
  try {
    localStorage.removeItem(storeKeyOf(mode.value))
  } catch (err) {
    // 忽略
  }
  pushWelcome()
  saveMessages()
}

async function loadSide() {
  try {
    const [hot, cats] = await Promise.all([agentHotQuestions(), agentCategories()])
    hotQuestions.value = hot.data?.list || []
    categories.value = cats.data?.list || []
    kbTotal.value = cats.data?.total || 0
  } catch (err) {
    // 忽略
  }
}

async function loadHealth() {
  healthLoading.value = true
  try {
    const res = await agentHealthCheck()
    modelInfo.value = res.data || {}
    healthStatus.value = res.data?.status || 'error'
  } catch (err) {
    healthStatus.value = 'error'
  } finally {
    healthLoading.value = false
  }
}

async function loadHistory() {
  try {
    const res = await agentHistory({ limit: 8 })
    historyList.value = res.data?.list || []
  } catch (err) {
    // 忽略
  }
}

async function loadVectorStatus() {
  try {
    const res = await agentVectorStatus()
    vectorStatus.value = res.data || {}
  } catch (err) {
    vectorStatus.value = {}
  }
}

async function doReindex() {
  reindexLoading.value = true
  try {
    const res = await agentReindex()
    ElMessage.success(`语义索引已重建：${res.data?.indexed || 0} 条`)
    loadVectorStatus()
  } catch (err) {
    ElMessage.error('重建索引失败，请查看后端日志')
  } finally {
    reindexLoading.value = false
  }
}

// ============ RAG 资料管理 ============

async function loadDocs() {
  try {
    const res = await agentDocList()
    docList.value = res.data?.list || []
  } catch (err) {
    docList.value = []
  }
}

// 点击「资料管理（RAG）」打开独立知识库弹窗
function openRagDialog() {
  ragDialog.value = true
  loadDocs()
  loadArticles()
  loadVectorStatus()
}

// 内置规范条文（只读）：查看系统自带的基线知识库构成
async function loadArticles() {
  try {
    const res = await agentArticleList({
      keyword: articleKeyword.value || undefined,
      page_size: 200,
    })
    articles.value = res.data?.list || []
    articleTotal.value = res.data?.total || 0
  } catch (err) {
    articles.value = []
    articleTotal.value = 0
  }
}

function toggleArticle(a) {
  expandedArticle.value = expandedArticle.value === a.id ? null : a.id
}

async function doUpload(opts) {
  const fd = new FormData()
  fd.append('file', opts.file)
  uploadLoading.value = true
  try {
    const res = await agentDocUpload(fd)
    ElMessage.success(res.data?.message || '资料已导入')
    loadDocs()
    loadVectorStatus()
  } catch (err) {
    ElMessage.error(err?.response?.data?.detail || '导入失败，请检查文件格式与大小')
  } finally {
    uploadLoading.value = false
  }
}

async function viewChunks(d) {
  try {
    const res = await agentDocChunks(d.id)
    chunkDoc.value = res.data?.doc || d
    chunkList.value = res.data?.list || []
    chunkDialog.value = true
  } catch (err) {
    ElMessage.error('获取分块失败')
  }
}

async function reindexDoc(d) {
  try {
    const res = await agentDocReindex(d.id)
    ElMessage.success(res.data?.message || '索引已重建')
    loadDocs()
    loadVectorStatus()
  } catch (err) {
    ElMessage.error('重建索引失败')
  }
}

async function delDoc(d) {
  try {
    await ElMessageBox.confirm(
      `确定删除《${d.name}》？其 ${d.chunk_count} 个分块与对应向量将一并清除，且无法恢复。`,
      '删除资料',
      { type: 'warning', confirmButtonText: '确定删除', cancelButtonText: '取消' },
    )
  } catch (err) {
    return // 用户取消
  }
  try {
    await agentDocDelete(d.id)
    ElMessage.success(`已删除《${d.name}》及其片段向量`)
    loadDocs()
    loadVectorStatus()
  } catch (err) {
    ElMessage.error(err?.response?.data?.detail || '删除失败')
  }
}

// 独立检索（R-04）已迁移至 /agent-search 页面（views/AgentSearch.vue）

onBeforeUnmount(() => {
  if (controller) controller.abort()
})

onMounted(() => {
  // 恢复上次对话；没有记录才显示欢迎语
  const saved = loadMessages(mode.value)
  messages.value = saved || []
  if (!saved) pushWelcome()
  scrollToBottom(true)
  loadSide()
  loadHistory()
  loadVectorStatus()
  loadDocs()
})
</script>

<style scoped>
.agent-page {
  padding: 16px;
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
.mode-switch {
  margin-left: auto;
}
.think-switch {
  margin-left: 10px;
  flex: 0 0 auto;
}
.agent-body {
  display: flex;
  gap: 16px;
  align-items: flex-start;
}
.chat-card {
  flex: 1;
  border-radius: 12px;
  min-width: 0;
  border: 1px solid #e5e6eb;
  position: relative; /* 供「回到最新」按钮定位 */
}
/* 资料管理 */
.doc-tip {
  font-size: 12px;
  margin-bottom: 8px;
  line-height: 1.5;
}
/* 知识库管理弹窗 */
.rag-section {
  margin-top: 16px;
}
.rag-section-title {
  font-size: 14px;
  font-weight: 600;
  color: #1d2129;
}
.rag-upload {
  margin-top: 10px;
}
.rag-upload-icon {
  font-size: 42px;
  color: #1677ff;
  margin-bottom: 6px;
}
.rag-tip {
  font-size: 12px;
  margin-top: 8px;
}
.rag-list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.rag-search {
  width: 240px;
  flex: 0 0 auto;
}
.rag-hint {
  font-size: 12px;
  line-height: 1.6;
  margin-bottom: 8px;
}
/* 条文折叠面板 */
.art-collapse {
  border-top: none;
  border-bottom: none;
  --el-collapse-header-height: 38px;
}
.art-collapse :deep(.el-collapse-item__header) {
  background: transparent;
}
.art-collapse :deep(.el-collapse-item__wrap) {
  border-bottom: none;
}
.art-collapse-title {
  display: flex;
  align-items: center;
  gap: 10px;
}
.art-fold-tip {
  font-size: 12px;
  font-weight: 400;
}
.rag-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}
.rag-hint-inline {
  font-size: 12px;
}
/* 内置条文列表 */
.art-list {
  max-height: 236px;
  overflow-y: auto;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
}
.art-item {
  padding: 7px 10px;
  border-bottom: 1px dashed var(--el-border-color-lighter, #ebeef5);
  cursor: pointer;
  transition: background 0.15s;
}
.art-item:last-child {
  border-bottom: none;
}
.art-item:hover {
  background: var(--el-fill-color-light, #f7f8fa);
}
.art-head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.art-no {
  flex: 0 0 auto;
  font-size: 12px;
  color: #1677ff;
  background: #eaf2ff;
  border-radius: 3px;
  padding: 1px 6px;
  white-space: nowrap;
}
.art-title {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 13px;
  color: #1d2129;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.art-content {
  margin-top: 6px;
  padding: 8px 10px;
  background: var(--el-fill-color-lighter, #fafafa);
  border-radius: 4px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--el-text-color-regular, #606266);
  white-space: pre-wrap;
}
.art-src {
  margin-top: 6px;
  font-size: 11px;
}
.doc-upload {
  margin-bottom: 8px;
}
.doc-item {
  padding: 8px 0;
  border-top: 1px dashed var(--el-border-color-lighter, #ebeef5);
}
.doc-name {
  font-size: 13px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.doc-meta {
  font-size: 12px;
  margin: 2px 0 4px;
}
.doc-ops {
  display: flex;
  gap: 2px;
}

/* 独立检索测试已迁移至 views/AgentSearch.vue */

/* 分块查看 */
.chunk-meta {
  font-size: 12px;
  margin-bottom: 10px;
}
.chunk-item {
  padding: 8px 0;
  border-top: 1px dashed var(--el-border-color-lighter, #ebeef5);
}
.chunk-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  margin-bottom: 4px;
}
.chunk-content {
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  background: var(--el-fill-color-lighter, #f5f7fa);
  padding: 8px;
  border-radius: 4px;
}

.side-panel {
  width: 320px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
/* 可折叠卡片 */
.side-card {
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 12px;
  overflow: hidden;
  transition: box-shadow .25s;
}
.side-card:hover {
  box-shadow: 0 4px 16px rgba(29, 33, 41, .08);
}
.side-card-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 13px 16px;
  cursor: pointer;
  user-select: none;
  background: linear-gradient(180deg, #fbfcfe, #f7f9fc);
  border-bottom: 1px solid #f0f2f7;
}
.side-card-body {
  padding: 14px 16px;
}
.side-card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 14px;
  color: #1d2129;
}
.head-ico {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 14px;
  flex-shrink: 0;
}
.ico-blue { background: linear-gradient(135deg, #409eff, #1677ff); }
.ico-green { background: linear-gradient(135deg, #34d399, #10b981); }
.ico-cyan { background: linear-gradient(135deg, #22d3ee, #0891b2); }
.ico-purple { background: linear-gradient(135deg, #a78bfa, #7c3aed); }
.ico-orange { background: linear-gradient(135deg, #fbbf24, #f59e0b); }
.ico-gray { background: linear-gradient(135deg, #94a3b8, #64748b); }
.fold-arrow {
  margin-left: auto;
  color: #86909c;
  font-size: 13px;
  transition: transform .25s;
}
.fold-arrow.open {
  transform: rotate(180deg);
}
.count-tag {
  margin-left: 2px;
}
.msg-box {
  height: calc(100vh - 320px);
  min-height: 380px;
  overflow-y: auto;
  padding: 4px 4px 8px;
  scroll-behavior: auto;
}
/* 上滑看历史时出现的「回到最新」浮标 */
.back-bottom {
  position: absolute;
  right: 20px;
  bottom: 112px;
  z-index: 6;
  background: #fff;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.14);
}
.msg-row {
  display: flex;
  gap: 10px;
  margin-bottom: 18px;
}
.msg-user {
  flex-direction: row-reverse;
}
.msg-main {
  max-width: 78%;
}
.msg-user .msg-main {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
.bubble {
  background: #f2f3f5;
  border-radius: 10px;
  padding: 12px 14px;
  color: #1d2129;
  line-height: 1.75;
  font-size: 14px;
}
.msg-user .bubble {
  background: #1677ff;
  color: #fff;
}
.bubble-text {
  white-space: pre-wrap;
  word-break: break-word;
}
/* 思考过程 */
.thinking-box {
  background: #fffbe6;
  border-left: 3px solid #ffe58f;
  border-radius: 6px;
  padding: 8px 10px;
  margin-bottom: 10px;
  color: #ad6800;
}
.thinking-head {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  user-select: none;
}
.thinking-arrow {
  font-size: 12px;
}
.thinking-title {
  color: #ad6800;
}
.thinking-toggle {
  margin-left: auto;
  font-size: 12px;
  color: #d48806;
  font-weight: 400;
}
.thinking-content {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.7;
  margin-top: 6px;
  color: #874d00;
}
/* 流式光标 */
.cursor {
  display: inline-block;
  margin-left: 2px;
  font-weight: 700;
  animation: cursor-blink 1s steps(1) infinite;
}
@keyframes cursor-blink {
  0%, 50% { opacity: 1; }
  50.01%, 100% { opacity: 0; }
}
/* 模型信息 */
.model-info {
  font-size: 13px;
  color: #4e5969;
}
.model-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed #ebeef5;
}
.model-row:last-child {
  border-bottom: none;
}
.model-label {
  width: 68px;
  flex-shrink: 0;
  color: #86909c;
}
.model-value {
  color: #1d2129;
}
.msg-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}
.muted {
  color: #86909c;
  font-size: 12px;
}
/* 引用卡片 */
.citations {
  margin-top: 12px;
  border-top: 1px dashed #dcdfe6;
  padding-top: 10px;
}
.citations-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: #1677ff;
  margin-bottom: 8px;
}
/* 引用来源：链接形式 */
.cite-links {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
}
.cite-link {
  font-size: 13px;
  line-height: 1.8;
}
.cite-link :deep(.el-link__inner) {
  border-bottom: 1px dashed transparent;
  transition: border-color .2s, color .2s;
}
.cite-link:hover :deep(.el-link__inner) {
  border-bottom-color: currentColor;
}
/* 条文详情弹窗 */
.cite-detail-body {
  margin-top: 10px;
  font-size: 13px;
  color: #4e5969;
  line-height: 1.8;
  max-height: 55vh;
  overflow-y: auto;
  white-space: pre-wrap;
}
.cite-kw {
  margin-top: 10px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}
.cite-kw-label {
  font-size: 12px;
  color: #86909c;
}
/* 输入区 */
.input-area {
  border-top: 1px solid #ebeef5;
  padding-top: 12px;
  margin-top: 8px;
}
.input-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}
.save-tip {
  margin-right: auto;
}
.msg-del {
  opacity: 0;
  transition: opacity .2s;
  padding: 0 4px;
}
.msg-row:hover .msg-del {
  opacity: 1;
}
/* 打字动画 */
.typing span {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin: 0 2px;
  background: #86909c;
  border-radius: 50%;
  animation: blink 1.2s infinite ease-in-out;
}
.typing span:nth-child(2) { animation-delay: .2s; }
.typing span:nth-child(3) { animation-delay: .4s; }
@keyframes blink {
  0%, 80%, 100% { opacity: .2; }
  40% { opacity: 1; }
}
/* 侧栏 */
.kb-total {
  font-size: 14px;
  color: #4e5969;
  margin-bottom: 10px;
}
.kb-total b {
  color: #1677ff;
  font-size: 18px;
}
.kb-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.vec-status {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.kb-cat {
  cursor: pointer;
  border-radius: 14px;
  transition: all .2s;
}
.kb-cat:hover {
  color: #1677ff;
  border-color: #91caff;
  background: #f0f7ff;
  transform: translateY(-1px);
}
.hot-item {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 8px 6px;
  font-size: 13px;
  color: #4e5969;
  border-radius: 6px;
  cursor: pointer;
  transition: all .2s;
}
.hot-item:hover {
  background: #f0f7ff;
  color: #1677ff;
}
.history-item {
  padding: 8px 6px;
  border-bottom: 1px dashed #ebeef5;
  cursor: pointer;
}
.history-item:last-child {
  border-bottom: none;
}
.history-q {
  font-size: 13px;
  color: #1d2129;
  margin-bottom: 2px;
}
.history-time {
  font-size: 12px;
  color: #86909c;
}

/* ===== 视觉美化 ===== */
/* 页头 */
.agent-title {
  align-items: center;
  padding: 10px 14px;
  margin-bottom: 14px;
  background: linear-gradient(90deg, #eff6ff 0%, #ffffff 65%);
  border: 1px solid #e5e6eb;
  border-radius: 12px;
  box-shadow: 0 2px 10px rgba(29, 33, 41, .04);
}
.agent-title .title-ico {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #409eff, #1677ff);
  color: #fff;
  font-size: 18px;
  box-shadow: 0 3px 8px rgba(22, 119, 255, .28);
}
.agent-title .title-text {
  font-size: 19px;
  font-weight: 700;
  letter-spacing: .5px;
}
.mode-switch {
  margin-left: auto;
}
/* 侧栏工具条 */
.side-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 4px;
}
.side-tools-title {
  font-size: 12px;
  font-weight: 600;
  color: #86909c;
  letter-spacing: 1px;
}
/* 卡片头悬浮反馈 */
.side-card-head {
  transition: background .2s;
}
.side-card-head:hover {
  background: linear-gradient(180deg, #f2f7ff, #eaf2ff);
}
/* 对话气泡 */
.bubble {
  border-radius: 12px;
  box-shadow: 0 1px 4px rgba(29, 33, 41, .06);
}
.msg-bot .bubble {
  background: #fff;
  border: 1px solid #eef0f3;
  border-top-left-radius: 4px;
}
.msg-user .bubble {
  background: linear-gradient(135deg, #2b8cff, #1677ff);
  border-top-right-radius: 4px;
  box-shadow: 0 3px 10px rgba(22, 119, 255, .25);
}
/* 引用链接 */
.cite-link {
  font-weight: 500;
}
/* 输入区 */
.input-area {
  border-top: 1px dashed #e5e6eb;
  padding: 14px 2px 0;
}
.input-area :deep(.el-textarea__inner) {
  border-radius: 10px;
  transition: box-shadow .2s, border-color .2s;
}
.input-area :deep(.el-textarea__inner:focus) {
  border-color: #409eff;
  box-shadow: 0 0 0 3px rgba(22, 119, 255, .12);
}
.input-actions :deep(.el-button) {
  border-radius: 8px;
}
/* 侧栏条目卡片化 */
.hot-item {
  border: 1px solid transparent;
}
.hot-item:hover {
  border-color: #bae0ff;
}
.history-item {
  border-radius: 8px;
  padding: 8px 10px;
  transition: background .2s;
}
.history-item:hover {
  background: #f5f9ff;
}
.doc-item {
  background: #fafbfc;
  border: 1px solid #eef0f3;
  border-radius: 8px;
  padding: 10px;
  margin-bottom: 8px;
  transition: all .2s;
}
.doc-item:hover {
  border-color: #bae0ff;
  background: #f8fbff;
}
.doc-name {
  font-size: 13px;
  font-weight: 600;
  color: #1d2129;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* 空状态压缩，避免侧栏被撑长 */
.side-card-body :deep(.el-empty) {
  padding: 10px 0;
}
.side-card-body :deep(.el-empty__description) {
  margin-top: 6px;
}
/* 消息区滚动条 */
.msg-box::-webkit-scrollbar {
  width: 6px;
}
.msg-box::-webkit-scrollbar-thumb {
  background: #dcdfe6;
  border-radius: 3px;
}
.msg-box::-webkit-scrollbar-thumb:hover {
  background: #c0c4cc;
}

@media (max-width: 1100px) {
  .agent-body { flex-direction: column; }
  .side-panel { width: 100%; }
  .msg-box { height: 420px; }
}
</style>
