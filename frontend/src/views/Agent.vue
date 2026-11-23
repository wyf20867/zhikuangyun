<template>
  <div class="page-container agent-page">
    <div class="agent-body">
      <!-- 左侧：对话区 -->
      <el-card shadow="never" class="chat-card">
        <div ref="msgBox" class="msg-box" @scroll.passive="onMsgScroll">
          <!-- 首屏欢迎页：无会话时居中展示，点示例问题直接提问 -->
          <div v-if="!messages.length" class="welcome">
            <div class="welcome-mark"><el-icon :size="22"><MagicStick /></el-icon></div>
            <div class="welcome-title">你好，我是智矿云智能助手</div>
            <div class="welcome-sub">结合规范条文与实时数据作答，每条结论可追溯到原始依据</div>
            <div class="example-label">试着这样问</div>
            <div class="example-row">
              <span v-for="q in hotQuestions.slice(0, 5)" :key="q" class="chip" @click="submit(q)">{{ q }}</span>
            </div>
          </div>
          <!-- 会话标题：当前会话第一句提问 -->
          <div v-if="sessionTitle" class="session-head">
            <div class="session-title">{{ sessionTitle }}</div>
            <div class="session-saved muted">已保存到会话历史</div>
          </div>
          <div
            v-for="(m, i) in messages"
            :key="i"
            class="msg-row"
            :class="m.role === 'user' ? 'msg-user' : 'msg-bot'"
          >
            <el-avatar :size="34" class="msg-avatar" :class="m.role === 'user' ? 'avatar-user' : 'avatar-bot'">
              <template v-if="m.role === 'user'">你</template>
              <el-icon v-else><Star /></el-icon>
            </el-avatar>
            <div class="msg-main">
              <div v-if="m.role !== 'user'" class="bot-name">智矿云助手</div>
              <div class="bubble">
                <!-- 工具调用步骤（智能体模式）：默认折叠成一行汇总，点开才逐条看 -->
                <div v-if="m.tools && m.tools.length" class="tool-steps">
                  <div class="tool-summary" @click="toggleToolSteps(m)">
                    <span class="tool-summary-label">
                      <el-icon class="tool-ico"><SetUp /></el-icon>
                      调用了 {{ m.tools.length }} 个工具
                    </span>
                    <span class="tool-summary-names muted">{{ toolSummaryText(m.tools) }}</span>
                    <span class="tool-summary-toggle">{{ m.toolsOpen ? '收起' : '展开明细' }}</span>
                  </div>
                  <div v-show="m.toolsOpen" class="tool-detail-list">
                    <div v-for="(t, idx) in m.tools" :key="idx" class="tool-step">
                      <span class="tool-tag">
                        <el-icon class="tool-ico"><SetUp /></el-icon>
                        {{ toolName(t.name) }}
                      </span>
                      <span v-if="t.source === 'mcp'" class="mcp-mini-tag">MCP</span>
                      <span class="tool-args muted">{{ toolArgsText(t) }}</span>
                    </div>
                  </div>
                </div>

                <!-- 执行过程：从发问到正文出现之前始终有内容，避免等待期只剩一个空白气泡。
                     无论「思考模式」是否开启都会显示；开启时额外附上模型最新推理。 -->
                <div
                  v-if="m.role !== 'user' && m.mode === 'agent' && m.progress && m.progress.length && m.streaming"
                  class="run-progress"
                >
                  <div class="run-progress-head">
                    <span v-if="m.stage === 'thinking'" class="run-pulse"></span>
                    <span class="run-progress-hint">{{ m.progressHint || '正在处理…' }}</span>
                    <span v-if="m.tools && m.tools.length" class="run-progress-count">
                      已调用 {{ m.tools.length }} 次
                    </span>
                  </div>
                  <div class="run-progress-list">
                    <div
                      v-for="(p, pi) in m.progress"
                      :key="pi"
                      class="run-progress-line"
                      :class="'rp-' + p.state"
                    >
                      <span class="rp-mark">{{ progressMark(p.state) }}</span>
                      <span class="rp-text">{{ p.text }}</span>
                    </div>
                  </div>
                  <div
                    v-if="m.stage === 'thinking' && (m.reasoning || m.thinking)"
                    class="run-progress-latest"
                  >
                    <span class="rp-latest-label">模型正在想</span>{{ latestThinking(m.reasoning || m.thinking) }}
                  </div>
                </div>

                <!-- 兜底：离线/在线等非智能体链路等待时也不留空白 -->
                <div
                  v-if="m.role !== 'user' && m.streaming && !m.text && !(m.progress && m.progress.length)"
                  class="run-waiting"
                >
                  <span class="run-pulse"></span>{{ waitHint(m) }}
                </div>

                <!-- 思考过程（在线模式） -->
                <div v-if="m.thinking !== undefined && m.thinking !== null" class="thinking-box">
                  <div class="thinking-head" @click="toggleThinking(m)">
                    <el-icon class="thinking-arrow">
                      <component :is="m.thinkingExpanded ? 'ArrowDown' : 'ArrowRight'" />
                    </el-icon>
                    <span class="thinking-title">{{ m.mode === 'agent' ? '推理轨迹' : '思考过程' }}</span>
                    <span class="thinking-cost">耗时 {{ (m.thinkingElapsed || 0).toFixed(1) }} s</span>
                    <span class="thinking-toggle">{{ m.thinkingExpanded ? '收起' : '展开' }}</span>
                  </div>
                  <div v-show="m.thinkingExpanded" class="thinking-content">
                    {{ m.thinking || '（暂无思考内容）' }}<span v-if="m.streaming && m.stage === 'thinking'" class="cursor">|</span>
                  </div>
                </div>

                <!-- A-05/A-06 边界事件：达到轮数上限、超时、停止重试等，用户可见 -->
                <div
                  v-if="m.notice"
                  class="run-notice"
                  style="margin:6px 0;padding:6px 10px;border-radius:6px;background:#FAEEDA;color:#854F0B;font-size:12px;line-height:1.5"
                >
                  提示：{{ m.notice }}
                </div>

                <!-- 思考阶段正文为空时不渲染这个空气泡，改由上方执行过程区占位 -->
                <div v-if="m.text || (m.streaming && m.stage === 'answer')" class="bubble-text">
                  {{ toPlainText(m.text) }}<span v-if="m.streaming && m.stage !== 'thinking'" class="cursor">|</span>
                </div>

                <!-- 引用来源：默认折叠，点标题展开（在线引用由后端随 done 事件返回） -->
                <div v-if="m.citations && m.citations.length" class="citations">
                  <div class="citations-head" @click="toggleCitations(m)">
                    <el-icon class="citations-arrow">
                      <component :is="m.citeOpen ? 'ArrowDown' : 'ArrowRight'" />
                    </el-icon>
                    <el-icon><Reading /></el-icon>
                    <span>引用来源</span>
                    <span class="cite-count">{{ m.citations.length }} 条</span>
                    <span class="cite-toggle">{{ m.citeOpen ? '收起' : '展开' }}</span>
                  </div>
                  <div v-show="m.citeOpen" class="cite-links">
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
                <!-- 匹配度只属于 RAG 检索链路；智能体是工具调用，不展示检索匹配度 -->
                <el-tag
                  v-if="m.confidence && m.mode !== 'agent'"
                  size="small"
                  type="info"
                  effect="plain"
                >
                  匹配度：{{ confText(m.confidence) }}
                </el-tag>
                <span v-if="m.elapsed_ms !== undefined" class="muted elapsed-text">{{ m.streaming && !m.costFinal ? '已用时' : (m.mode === 'offline' ? '检索耗时' : '回答耗时') }} {{ formatMs(m.elapsed_ms) }}</span>
                <el-tag v-if="m.mode === 'agent' && m.tool_calls" size="small" effect="plain" type="info">
                  工具调用 {{ m.tool_calls }} 次 · {{ m.tool_rounds }} 轮
                </el-tag>
                <!-- 统一链路：模型不可用时自动降级，标注为「本地检索兜底」而非另一个引擎 -->
                <el-tag v-if="m.mode === 'offline' && m.used_vector !== undefined" size="small" effect="plain" type="info">
                  本地检索兜底 · {{ m.used_vector ? '语义检索' : '关键词检索' }}
                </el-tag>
                <el-tag v-if="m.mode === 'online'" size="small" effect="plain" type="info">
                  历史会话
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

          <!-- 等待中：仅在尚未出现流式回答气泡时显示（避免与流式气泡重复） -->
          <div v-if="sending && !hasStreamingBot" class="msg-row msg-bot">
            <el-avatar :size="34" class="msg-avatar avatar-bot">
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

        <!-- 输入区：圆角容器 -->
        <div class="composer">
          <el-input
            v-model="input"
            type="textarea"
            :rows="3"
            resize="none"
            maxlength="500"
            class="composer-input"
            placeholder="向你的知识库提问…（Enter 发送，Shift+Enter 换行）"
            @keydown.enter="onEnter"
          />
          <div class="composer-foot">
            <el-tooltip
              placement="top"
              :content="
                deepThink
                  ? '思考模式：逐步展示模型决定调哪个工具、传了什么参数、工具返回了什么'
                  : '快速回答：只展示最终回答与工具步骤，不输出思考内容'
              "
            >
              <el-switch
                v-model="deepThink"
                size="small"
                inline-prompt
                active-text="思考模式"
                inactive-text="快速回答"
                class="think-switch"
                @change="onDeepThinkChange"
              />
            </el-tooltip>
            <el-tooltip placement="top" content="本地工具层：进程内直接调用；MCP 工具源：经 initialize → tools/list → tools/call 调用同一批工具">
              <el-select v-model="toolSource" size="small" class="source-select" :disabled="streaming">
                <el-option label="本地工具层" value="local" />
                <el-option label="MCP 工具源" value="mcp" />
              </el-select>
            </el-tooltip>
            <div class="composer-btns">
              <el-button v-if="streaming" size="small" type="danger" plain :icon="VideoPause" @click="stopGenerate">
                停止生成
              </el-button>
              <button class="send-btn" :disabled="sending && !streaming" title="发送" @click="submit(input)">
                <el-icon :size="18"><Promotion /></el-icon>
              </button>
            </div>
          </div>
        </div>
        <div class="composer-below">
          <span class="muted">回答的内容请结合原始资料核对。</span>
          <el-button text :icon="Plus" class="newchat-link" @click="newChat">新对话</el-button>
        </div>
      </el-card>

      <!-- 右侧：会话历史 + 知识库概览 -->
      <div class="side-panel">
        <!-- 会话历史（主卡） -->
        <el-card shadow="never" class="hist-card">
          <template #header>
            <div class="hist-head">
              <span class="hist-title"><el-icon><Clock /></el-icon> 会话历史</span>
            </div>
            <div class="hist-sub muted">随时回顾，接着上次继续聊</div>
            <el-button class="new-chat-btn" type="primary" plain :icon="Plus" @click="newChat">新建对话</el-button>
          </template>
          <!-- 固定 5 条高度：不足时留白，超出时列表内部滚动，卡片高度恒定 -->
          <div class="hist-list">
            <template v-if="!currentSessions.length">
              <el-empty description="暂无会话，提问后会自动保存" :image-size="56" />
            </template>
            <template v-else>
              <div
                v-for="s in currentSessions"
                :key="s.id"
                class="hist-item"
                :class="{ current: s.id === sessionId }"
                @click="openSession(s)"
              >
                <el-icon class="hist-ico"><ChatDotRound /></el-icon>
                <div class="hist-meta">
                  <div class="history-q">{{ s.title }}</div>
                  <div class="history-time muted">{{ s.time }} · {{ s.count }} 轮对话</div>
                </div>
                <el-icon class="hist-del" title="删除整段会话" @click.stop="delSession(s)"><Delete /></el-icon>
              </div>
            </template>
          </div>
        </el-card>

        <!-- 知识库概览 -->
        <el-card shadow="never" class="kb-card">
          <template #header>
            <div class="hist-head">
              <span class="hist-title">知识库概览</span>
              <el-link type="primary" :underline="false" @click="goDocs">管理 →</el-link>
            </div>
          </template>
          <div class="kb-doc-row">
            <span class="kb-doc-ico"><el-icon :size="18"><Document /></el-icon></span>
            <div class="kb-doc-meta">
              <div class="kb-doc-num">共收录 {{ kbTotal }} 条规范条文</div>
              <div class="kb-doc-sub muted">另有 {{ docList.length }} 份上传资料 · 回答基于内置规范与已上传资料</div>
            </div>
          </div>
        </el-card>

        <div class="side-foot muted">* 会话仅对当前账号可见</div>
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
        title="支持 .txt / .md / .markdown / .pdf / .docx / .doc 资料文件"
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
          multiple
          :http-request="doUpload"
          :before-upload="beforeDocUpload"
          :show-file-list="false"
          accept=".txt,.md,.markdown,.pdf,.docx,.doc"
          class="rag-upload"
        >
          <el-icon class="rag-upload-icon"><UploadFilled /></el-icon>
          <div class="el-upload__text">将资料拖到此处，或<em>点击选择文件</em></div>
          <template #tip>
            <div class="el-upload__tip muted">支持多选批量导入，单文件不超过 20MB；同一文件重复上传会被拦截；导入后自动分块并建立向量索引</div>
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
        <div v-for="d in visibleDocs" :key="d.id" class="doc-item">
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
        <div v-if="docList.length > DOC_PREVIEW_COUNT" class="doc-fold">
          <el-button size="small" text type="primary" @click="docExpanded = !docExpanded">
            {{ docExpanded ? '收起' : `展开全部（${docList.length}）` }}
            <el-icon><component :is="docExpanded ? 'ArrowUp' : 'ArrowDown'" /></el-icon>
          </el-button>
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
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Promotion, VideoPause, Plus, ChatDotRound, Document, Clock } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { beginRun, endRun, liveRun, sending, streaming, runMessages, runMode } from '@/stores/agentRun'
import {
  agentAsk, agentHotQuestions, agentCategories, agentHealthCheck,
  agentAskHybrid, agentVectorStatus, agentReindex,
  agentDocList, agentDocUpload, agentDocChunks, agentDocDelete, agentDocReindex,
  agentArticleList,
  agentSessions, agentSessionUpsert, agentSessionDelete,
} from '@/api'

const msgBox = ref(null)
const input = ref('')
// sending / streaming 由 stores/agentRun 全局持有：切页面后旧实例的收尾也能同步给新实例
const messages = ref([])
const hotQuestions = ref([])
const categories = ref([])
const kbTotal = ref(0)

// RAG 与 Agent 已整合为一条链路：不再提供「智能问答 / AI 智能体」二选一。
// 统一入口固定走 /agent/ask-agent，由模型自主决定调用知识检索（RAG）、业务查询等工具；
// 模型服务不可用时自动降级为本地混合检索，用户无需切换引擎、会话历史也不再分桶。
const mode = ref('agent')
const aiAvailable = ref(false)
// 在线模式流式阶段：thinking = 深度推理中，answer = 生成回答中
const stage = ref('thinking')
// 深度思考开关：默认关闭，正文直接流式输出，避免推理轨迹占满屏幕；
// 需要展示思维链时手动打开（选择记在本地，刷新后保留）
const deepThink = ref(localStorage.getItem('zk_deep_think') === '1')
// 工具来源：默认 local（项目三 A-01~A-08 原链路）；mcp 走标准协议握手
const toolSource = ref('local')
function onDeepThinkChange(v) {
  localStorage.setItem('zk_deep_think', v ? '1' : '0')
}
const modelInfo = ref({})
const healthLoading = ref(false)
const healthStatus = ref('')
const vectorStatus = ref({})
const reindexLoading = ref(false)
const auth = useAuthStore()
const router = useRouter()

// 右侧面板折叠状态：默认只展开模型选择与最近提问，其余收起
// （资料管理已改为独立弹窗，不再属于折叠面板）
const panels = reactive({ model: true, kb: false, search: false, hot: false, history: true })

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
// 已入库资料默认只展示前 3 条，可展开全部
const DOC_PREVIEW_COUNT = 3
const docExpanded = ref(false)
const visibleDocs = computed(() =>
  docExpanded.value ? docList.value : docList.value.slice(0, DOC_PREVIEW_COUNT)
)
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

// 对话记忆：按「账号 + 引擎桶」隔离存 localStorage，刷新/重进页面不丢失。
// 以前只用 zk_agent_* 全站共用，切换账号会看到别人的会话历史和画布。
const CHAT_STORE_KEY = 'zk_agent_chat'
const MAX_STORED = 60

function userScope() {
  try {
    const info = JSON.parse(localStorage.getItem('zk_user_info') || 'null')
    return String(info?.username || info?.real_name || 'anonymous')
  } catch (err) {
    return 'anonymous'
  }
}
const SCOPE = userScope() // 与本次组件挂载绑定，保证内存数据和存储键属于同一账号
function scopedKey(base) {
  return `${base}__u_${SCOPE}`
}
// 一次性迁移：把旧的（无账号后缀）数据归给首次打开页面的账号，避免升级后历史凭空消失；
// 之后登录的其他账号是干净的空历史，全局标记保证不会把同一份旧数据复制给每个人。
function migrateLegacyKeys() {
  try {
    if (SCOPE === 'anonymous' || localStorage.getItem('zk_agent_scope_v2')) return
    const pairs = [
      ['zk_agent_sessions', scopedKey('zk_agent_sessions')],
      ['zk_agent_current_session', scopedKey('zk_agent_current_session')],
      ...['rag', 'agent', 'online', 'offline'].map((b) => [
        `${CHAT_STORE_KEY}_${b}`,
        scopedKey(`${CHAT_STORE_KEY}_${b}`),
      ]),
    ]
    for (const [oldKey, newKey] of pairs) {
      const val = localStorage.getItem(oldKey)
      if (val && !localStorage.getItem(newKey)) localStorage.setItem(newKey, val)
    }
    localStorage.setItem('zk_agent_scope_v2', '1')
  } catch (err) {
    // 忽略（如隐私模式禁用 localStorage）
  }
}

// 统一链路后只有一个会话桶：RAG 问答与 Agent 问答的历史不再分离。
// 旧版本的 rag / agent / online / offline 分桶会在首次加载时合并到 unified，避免历史"丢失/重现"。
const UNIFIED_BUCKET = 'unified'
function bucketOf(_m) {
  return UNIFIED_BUCKET
}

function storeKeyOf(m) {
  return scopedKey(`${CHAT_STORE_KEY}_${m}`)
}

function migrateUnified() {
  try {
    if (localStorage.getItem('zk_agent_unified_v1')) return
    // 画布：优先保留 agent 桶，其次 rag 桶，最后旧 online/offline 桶
    const canvasKey = storeKeyOf(UNIFIED_BUCKET)
    if (!localStorage.getItem(canvasKey)) {
      const old = ['agent', 'rag', 'online', 'offline']
        .map((b) => localStorage.getItem(storeKeyOf(b)))
        .find(Boolean)
      if (old) localStorage.setItem(canvasKey, old)
    }
    // 会话列表：合并四个旧桶，按 id 去重，新的在前
    const sk = scopedKey('zk_agent_sessions')
    let obj = {}
    try { obj = JSON.parse(localStorage.getItem(sk) || '{}') || {} } catch (e) { obj = {} }
    const merged = []
    const seen = new Set()
    // weather_query 联调时留下的「今天天气怎么样」演示会话不是真实业务提问，
    // 合并时不再带进统一链路的历史列表（仅影响列表展示，原始旧桶数据不删除）。
    const isWeatherDemo = (s) => /天气/.test(String(s?.title || ''))
    for (const b of ['agent', 'rag', 'online', 'offline']) {
      for (const s of (Array.isArray(obj[b]) ? obj[b] : [])) {
        if (!s || s.id == null || seen.has(s.id) || isWeatherDemo(s)) continue
        seen.add(s.id)
        merged.push(s)
      }
    }
    merged.sort((a, b) => (b.id || 0) - (a.id || 0))
    obj[UNIFIED_BUCKET] = merged.slice(0, 30)
    localStorage.setItem(sk, JSON.stringify(obj))
    // 当前会话 id 也并到统一桶
    const ck = scopedKey('zk_agent_current_session')
    let cur = {}
    try { cur = JSON.parse(localStorage.getItem(ck) || '{}') || {} } catch (e) { cur = {} }
    const id = cur.agent ?? cur.rag ?? cur.online ?? cur.offline ?? null
    cur[UNIFIED_BUCKET] = id
    localStorage.setItem(ck, JSON.stringify(cur))
    localStorage.setItem('zk_agent_unified_v1', '1')
  } catch (err) {
    // 忽略（如隐私模式禁用 localStorage）
  }
}

function loadMessages(_m) {
  try {
    const raw = localStorage.getItem(storeKeyOf(UNIFIED_BUCKET))
    if (!raw) return null
    const list = JSON.parse(raw)
    if (!Array.isArray(list) || !list.length) return null
    // 恢复时清除流式状态，避免出现残留光标；引用来源一律回到默认折叠
    return list.map((x) => ({ ...x, streaming: false, citeOpen: false }))
  } catch (err) {
    return null
  }
}

function saveMessages(forceSource, forceMode) {
  // 后台流式未完成时也保存已生成的部分（不序列化 streaming 字段，恢复后不会残留光标），
  // 这样切页面、甚至刷新，都不会把正在生成的回答弄丢。
  // forceSource/forceMode：提问发起时的画布与引擎，防止中途切换引擎后写错桶。
  const source = forceSource || runMessages(messages.value) || []
  try {
    const list = source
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
        tool_calls: m.tool_calls,
        tool_rounds: m.tool_rounds,
        tools: m.tools || [],
      }))
    localStorage.setItem(storeKeyOf(bucketOf(forceMode || runMode(mode.value))), JSON.stringify(list))
  } catch (err) {
    // 忽略（如隐私模式禁用 localStorage）
  }
  upsertSession(forceSource, forceMode)
}

// 会话历史：一次对话（提问 → 新建对话前）= 一条记录。
// 改为服务端读写（t_agent_session，按用户隔离）：换浏览器 / 清缓存 / 换设备都不丢失。
// localStorage 仅作首屏兜底缓存；首屏从服务端加载后覆盖，并把旧本地会话一次性迁移上去。
const SESSIONS_KEY = scopedKey('zk_agent_sessions')
const SESSION_CUR_KEY = scopedKey('zk_agent_current_session')
const SESSION_MIGRATED_KEY = scopedKey('zk_agent_sessions_server_migrated')
migrateLegacyKeys() // 先把旧版无账号后缀的数据归到当前账号
migrateUnified() // 再把 rag/agent/online/offline 分桶合并为统一桶
const MAX_SESSIONS = 30
const sessionId = ref(null) // 当前画布所属会话 id（用于列表高亮）
const sessions = ref(loadSessions()) // 先用本地缓存渲染，随后 loadServerSessions() 以服务端覆盖

// 把统一桶（含旧分桶兜底）的会话整理成服务端需要的结构
function collectLocalSessions() {
  const out = []
  const seen = new Set()
  const obj = sessions.value || {}
  const buckets = [UNIFIED_BUCKET, 'agent', 'rag', 'online', 'offline']
  for (const b of buckets) {
    for (const s of (Array.isArray(obj[b]) ? obj[b] : [])) {
      if (!s || s.id == null || seen.has(s.id)) continue
      seen.add(s.id)
      out.push(s)
    }
  }
  return out.sort((a, b) => (b.id || 0) - (a.id || 0))
}

// 首屏：拉取服务端会话；用服务端数据覆盖本地；首次使用时把本地旧会话迁上去
async function loadServerSessions() {
  try {
    const res = await agentSessions(MAX_SESSIONS)
    const list = (res?.data?.list || []).map((s) => ({
      id: s.id,
      title: s.title,
      time: s.updated_at || s.created_at,
      messages: s.messages || [],
    }))
    if (list.length) {
      sessions.value = { [UNIFIED_BUCKET]: list }
      persistSessions()
    } else if (!localStorage.getItem(SESSION_MIGRATED_KEY)) {
      // 服务端为空且本地有旧会话 → 一次性迁移（逐条 upsert）
      const locals = collectLocalSessions()
      for (const s of locals.slice(0, MAX_SESSIONS)) {
        try {
          await agentSessionUpsert(s.id, { title: s.title || '新会话', messages: s.messages || [] })
        } catch (err) { /* 单条失败不影响其余 */ }
      }
      localStorage.setItem(SESSION_MIGRATED_KEY, '1')
    }
  } catch (err) {
    // 服务端不可用时静默降级为本地缓存，不阻塞问答
  }
}

// 当前会话 id 必须跨刷新保留。以前只放在内存里，刷新后变 null，
// 再提问就新建一条历史，于是出现两条「你有什么用」。
// 一个会话里可以有很多轮问答，只有点「新建对话」才换 id。
function loadCurrentIds() {
  try {
    const obj = JSON.parse(localStorage.getItem(SESSION_CUR_KEY) || '{}')
    return obj && typeof obj === 'object' ? obj : {}
  } catch (err) {
    return {}
  }
}
const currentIds = loadCurrentIds()
function persistCurrentIds() {
  try {
    localStorage.setItem(SESSION_CUR_KEY, JSON.stringify(currentIds))
  } catch (err) {
    // 忽略
  }
}
function currentIdOf(m) {
  return currentIds[bucketOf(m)] ?? null
}
function setCurrentId(m, id) {
  if (id == null) delete currentIds[bucketOf(m)]
  else currentIds[bucketOf(m)] = id
  persistCurrentIds()
}
// 会话被删掉后，别再挂着一个失效 id
function validSessionId(m, id) {
  if (id == null) return null
  return (sessions.value[bucketOf(m)] || []).some((s) => s.id === id) ? id : null
}

function loadSessions() {
  try {
    const obj = JSON.parse(localStorage.getItem(SESSIONS_KEY) || '{}')
    return obj && typeof obj === 'object' ? obj : {}
  } catch (err) {
    return {}
  }
}

function persistSessions() {
  try {
    localStorage.setItem(SESSIONS_KEY, JSON.stringify(sessions.value))
  } catch (err) {
    // 忽略
  }
}

function fmtNow() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

// 当前引擎桶的会话列表（新的在前），附轮数统计
const currentSessions = computed(() =>
  (sessions.value[bucketOf(mode.value)] || []).map((s) => ({
    ...s,
    count: s.messages.filter((m) => m.role === 'user').length,
  }))
)

// 每次保存画布时同步所属会话：同一会话只保留一条记录（标题=第一句提问，内容=整段对话）
// 会话写服务端：流式生成时 saveMessages 会高频触发，用防抖合并成一次 upsert
let serverSyncTimer = null
const serverSyncQueue = new Map()
function scheduleServerSync(entry) {
  serverSyncQueue.set(entry.id, entry)
  if (serverSyncTimer) return
  serverSyncTimer = setTimeout(async () => {
    serverSyncTimer = null
    const items = [...serverSyncQueue.values()]
    serverSyncQueue.clear()
    for (const e of items) {
      try {
        await agentSessionUpsert(e.id, { title: e.title, messages: e.messages || [] })
      } catch (err) { /* 静默：下次保存会重试，不打断问答 */ }
    }
  }, 600)
}

function upsertSession(forceSource, forceMode) {
  const m0 = forceMode || runMode(mode.value)
  const bk = bucketOf(m0)
  const list = (forceSource || runMessages(messages.value) || []).slice(-MAX_STORED)
  const firstUser = list.find((m) => m.role === 'user')
  if (!firstUser) return // 画布上只有欢迎语，还不算一次会话
  // 会话 id 以「该引擎桶的当前会话」为准：刷新、切页面回来都追加到同一条记录，
  // 一个会话里自然累积多轮问答；只有「新建对话」/「删除会话」才换 id。
  // 直接用持久化的「当前会话」；删会话/新建对话时已清空，这里不再按列表校验，
  // 否则首次提问（记录还没落库）会被判为失效而生成第二个 id。
  let sid = currentIdOf(m0)
  if (sid == null) sid = Date.now()
  setCurrentId(m0, sid)
  if (!forceMode) sessionId.value = sid
  const bucket = sessions.value[bk] || (sessions.value[bk] = [])
  const entry = {
    id: sid,
    title: firstUser.text.slice(0, 40),
    time: fmtNow(),
    messages: list.slice(-MAX_STORED),
  }
  const idx = bucket.findIndex((s) => s.id === sid)
  if (idx >= 0) bucket.splice(idx, 1)
  bucket.unshift(entry) // 继续聊过的会话提到列表最前
  if (bucket.length > MAX_SESSIONS) bucket.length = MAX_SESSIONS
  persistSessions()
  scheduleServerSync(entry) // 同步到服务端（防抖）
}

// 打开会话：整段对话恢复到画布，接着聊
function openSession(s) {
  if (streaming.value) {
    ElMessage.warning('正在生成回答，请先停止或等待完成')
    return
  }
  sessionId.value = s.id
  setCurrentId(mode.value, s.id)
  messages.value = s.messages.map((m) => ({ ...m, streaming: false }))
  saveMessages() // 画布缓存也切到这个会话，刷新后不会串回别的对话
  scrollToBottom()
}

// 删除整段会话
function delSession(s) {
  if (streaming.value) {
    ElMessage.warning('正在生成回答，请先停止或等待完成')
    return
  }
  const bk = bucketOf(mode.value)
  sessions.value[bk] = (sessions.value[bk] || []).filter((x) => x.id !== s.id)
  persistSessions()
  agentSessionDelete(s.id).catch(() => {}) // 同步删除服务端会话
  // 删的若是当前打开的会话，连画布一起清空；否则下次提问会把已删内容带进新会话
  if (sessionId.value === s.id || currentIdOf(mode.value) === s.id) {
    sessionId.value = null
    setCurrentId(mode.value, null)
    clearChat()
  }
}
let controller = null

/**
 * 在线模式打字机：把 SSE 收到的片段先入队列，再按固定节奏逐字渲染，
 * 避免服务端一次性吐出大段内容时"整块蹦出来"，观感更接近逐字生成
 */
let typeTimer = null
const typeQueue = []
let pendingChars = 0 // 队列里还没渲染的字数，用于自适应提速
const TYPE_SPEED = 16 // 帧间隔(ms)，越小越快

// field=目标字段(text/thinking)，step=每帧输出字数（思考链快一点，正文逐字）
function enqueueType(msg, field, chunk, step = 1) {
  if (!chunk) return
  // 目标字段初始为 null（关闭深度思考）时先初始化，避免 null += 字符串
  if (msg[field] === null || msg[field] === undefined) msg[field] = ''
  pendingChars += chunk.length
  typeQueue.push({ msg, field, content: chunk, step })
  if (typeTimer) return
  typeTimer = setInterval(() => {
    const head = typeQueue[0]
    if (!head) {
      clearInterval(typeTimer)
      typeTimer = null
      return
    }
    // 后端逐 token 实时推送时积压很小 → 保持原速跟随生成；
    // 整段答案一次性到齐时积压大 → 平滑提速，避免结束后还要慢吞吞补播几十秒。
    const boost = Math.min(12, Math.max(1, Math.ceil(pendingChars / 240)))
    const size = head.step * boost
    const take = head.content.slice(0, size)
    head.msg[head.field] += take
    head.content = head.content.slice(size)
    pendingChars -= take.length
    if (!head.content.length) typeQueue.shift()
    scrollToBottom()
  }, TYPE_SPEED)
}

// 思考/推理轨迹也进同一条打字机队列：后端逐 token 推来的思维链匀速渲染，
// 不再出现「等几十秒 → 一整段突然弹出」。队列与正文共用，顺序天然一致。
function enqueueThinking(msg, chunk, step = 5) {
  if (!chunk) return
  if (msg.thinking === null || msg.thinking === undefined) msg.thinking = ''
  enqueueType(msg, 'thinking', chunk, step)
}

// 立即停止打字机并丢弃未渲染的片段（停止生成 / 出错时用）
function stopTypeQueue() {
  if (typeTimer) {
    clearInterval(typeTimer)
    typeTimer = null
  }
  typeQueue.length = 0
  pendingChars = 0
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
  if (mode.value === 'agent') return stage.value === 'thinking' ? '智能体正在调用工具…' : '正在生成回答…'
  if (mode.value !== 'online') return '正在检索规范知识库…'
  if (!deepThink.value) return '正在生成回答…'
  return stage.value === 'thinking' ? 'AI 正在深度推理…' : '正在生成回答…'
})

// 是否已有流式回答气泡在画布上（有则不再显示底部打字点占位）
const hasStreamingBot = computed(() =>
  messages.value.some((m) => m.role !== 'user' && m.streaming)
)

// 会话标题：画布上第一句用户提问（展示在对话区顶部）
const sessionTitle = computed(() => {
  const u = messages.value.find((m) => m.role === 'user')
  return u ? u.text : ''
})

const healthTag = computed(() => {
  if (healthStatus.value === 'ok') return { type: 'success', text: '已连接' }
  if (healthStatus.value === 'error') return { type: 'danger', text: '不可用' }
  return { type: 'info', text: '未检测' }
})

// 模型回答常带 Markdown 标记（**加粗**、### 标题、表格竖线…），气泡里原样显示不好看。
// 只做显示层清洗：messages 里的原始文本仍用于多轮上下文、会话保存，不受影响。
const plainTextCache = new Map()
function toPlainText(text) {
  if (!text) return ''
  const raw = String(text)
  if (plainTextCache.has(raw)) return plainTextCache.get(raw)
  let s = raw
  s = s.replace(/^\s*```[^\n]*$/gm, '')                    // 代码块围栏行
  s = s.replace(/^\s{0,3}#{1,6}\s*/gm, '')                 // 标题
  s = s.replace(/^\s{0,3}>\s?/gm, '')                      // 引用
  s = s.replace(/^\s{0,3}([-*_])(\s*\1){2,}\s*$/gm, '')    // 分隔线
  s = s.replace(/^\s*\|[\s:|-]+\|\s*$/gm, '')              // 表格分隔行
  s = s.replace(/^[ \t]*\|[ \t]*/gm, '').replace(/[ \t]*\|[ \t]*$/gm, '')  // 表格行首/行尾竖线
  s = s.replace(/\|/g, '  ')                               // 表格列分隔
  s = s.replace(/^(\s*)[-*+]\s+/gm, '$1· ')                // 无序列表
  s = s.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')           // 图片
  s = s.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')            // 链接
  s = s.replace(/\*\*\*([^*]+?)\*\*\*/g, '$1')
  s = s.replace(/\*\*([^*]+?)\*\*/g, '$1')
  s = s.replace(/__([^_]+?)__/g, '$1')
  s = s.replace(/`([^`\n]+)`/g, '$1')                      // 行内代码
  // 流式逐 token 时标记常还没闭合，兜底删掉落单的 ** / __ / `，避免中途闪出符号
  s = s.replace(/\*\*/g, '').replace(/__/g, '').replace(/`/g, '')
  s = s.replace(/\n{3,}/g, '\n\n')                         // 压缩连续空行
  plainTextCache.set(raw, s)
  if (plainTextCache.size > 120) plainTextCache.delete(plainTextCache.keys().next().value)
  return s
}

function confText(c) {
  return ({ high: '高', medium: '中', low: '低' })[c] || '低'
}
// 后端返回毫秒，界面统一按秒展示（12993 ms → 13.0 s）
function formatMs(ms) {
  const n = Number(ms)
  if (!Number.isFinite(n)) return '—'
  return `${(n / 1000).toFixed(1)} s`
}

function pushWelcome() {
  // 首屏改为居中欢迎页（模板里的 .welcome），不再往消息列表塞长欢迎语。
  // 保持 messages 为空，欢迎页由 v-if="!messages.length" 显示。
  messages.value = []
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

// 工具明细默认折叠：一行汇总即可，点开才逐条看，避免十几个工具卡片把回答挤下去
function toggleToolSteps(m) {
  m.toolsOpen = !m.toolsOpen
}
function toolSummaryText(tools) {
  return (tools || []).map((t) => toolName(t.name)).join('、')
}

// 引用来源默认折叠：只在当前会话内存里记住展开状态，不写 localStorage，
// 刷新或切页面回来后仍是折叠，避免长列表把回答挤到屏幕外。
function toggleCitations(m) {
  m.citeOpen = !m.citeOpen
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

// 会话历史列表 currentSessions 定义见存储层（upsertSession 附近）

// 新建对话：清空当前画布并重放欢迎语（旧会话保留在历史里，下次提问开启新会话）
function newChat() {
  if (streaming.value) {
    ElMessage.warning('正在生成回答，请先停止或等待完成')
    return
  }
  clearChat()
  sessionId.value = null
  setCurrentId(mode.value, null) // 下一次提问才开启新会话
}

// 跳转知识库文档列表页
function goDocs() {
  router.push('/agent-docs')
}

async function submit(question) {
  const q = (question || '').trim()
  if (!q || sending.value) return
  // 记住发起时的画布与引擎：中途切桶，最终结果仍写回原桶
  const runArr = messages.value
  const runMode0 = mode.value
  // 刷新后 sessionId 会丢，这里从持久化的「当前会话」接回来：
  // 本次提问仍追加到同一条历史，而不是又新建一条
  if (sessionId.value == null) {
    sessionId.value = validSessionId(runMode0, currentIdOf(runMode0)) || Date.now()
  }
  setCurrentId(runMode0, sessionId.value)
  input.value = ''
  messages.value.push({ role: 'user', text: q, citations: [], mode: mode.value })
  sending.value = true
  autoScroll.value = true
  scrollToBottom(true)

  // 统一链路：固定走 Agent（RAG 知识检索是它自主调用的工具之一）。
  // 模型服务不可用时由 submitAgent 内部自动降级为本地混合检索，无需手选引擎。
  await submitAgent(q)

  sending.value = false
  streaming.value = false
  saveMessages(runArr, runMode0)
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
      citeOpen: false,
      confidence: d.confidence,
      elapsed_ms: d.elapsed_ms,
      mode: 'offline',
      used_vector: !!d.used_vector,
    })
  } catch (err) {
    // 降级兜底失败时也要给出可见气泡（此处没有 bot 变量，原实现会抛 ReferenceError）
    messages.value.push({
      role: 'assistant',
      text: '抱歉，本地检索服务暂时不可用，请稍后重试。',
      citations: [],
      mode: 'offline',
      used_vector: false,
    })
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
    thinkingExpanded: false,
    thinkingElapsed: 0,
    citations: [],
    citeOpen: false,
    confidence: null,
    mode: 'online',
    streaming: true,
    stage: useThink ? 'thinking' : 'answer',
    deepThink: useThink,
  })
  messages.value.push(bot)

  controller = new AbortController()
  beginRun({ controller, arr: messages.value, bot, mode: mode.value, sessionId: sessionId.value })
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
    endRun()
  }
}

// ---------- 等待阶段的「执行过程」展示 ----------
// 第一轮 LLM 返回前后端不会推任何 SSE 事件，这段时间最容易只剩一个空白气泡。
// 因此气泡一创建就带一行状态，之后每个事件都把过程往前推一步。
function progressMark(state) {
  if (state === 'running') return '⋯'
  if (state === 'done') return '✓'
  if (state === 'fail') return '✗'
  return '!'
}

function latestThinking(text) {
  const lines = String(text || '').split('\n').map((s) => s.trim()).filter(Boolean)
  const last = lines[lines.length - 1] || ''
  return last.length > 180 ? `${last.slice(0, 180)}…` : last
}

function waitHint(m) {
  if (m.mode === 'offline' || m.used_vector !== undefined) return '正在检索本地知识库并组织回答…'
  if (m.mode === 'online') return '正在生成回答…'
  return '正在处理你的问题…'
}

function markProgressDone(bot) {
  const last = bot.progress?.[bot.progress.length - 1]
  if (last && last.state === 'running') last.state = 'done'
}

function pushProgress(bot, text, state = 'done') {
  if (!bot.progress) return
  markProgressDone(bot)
  bot.progress.push({ text, state })
  // 复杂任务可能调很多次工具，只保留最近 12 行防止气泡被撑爆
  if (bot.progress.length > 12) bot.progress.splice(0, bot.progress.length - 12)
}

// 智能体工具名称（六个工具全部有中文名，避免界面出现原始英文工具名）
function toolName(name) {
  const names = {
    knowledge_search: '知识库检索',
    business_query: '业务数据查询',
    safety_summary: '安全态势综述',
    weather_query: '天气查询',
    weather_alarm_query: '气象灾害预警',
    rainfall_nowcast_query: '短时降水预报',
  }
  return names[name] || name || '工具调用'
}

// 智能体工具调用的参数摘要（展示在工具标签后，参数已由后端脱敏）
function toolArgsText(t) {
  const a = t.args || {}
  if (t.name === 'knowledge_search') return a.question ? `“${a.question}”` : ''
  const parts = []
  if (a.entity) parts.push(String(a.entity))
  if (a.city) parts.push(String(a.city))
  if (a.lonlat) parts.push(`经纬度:${a.lonlat}`)
  if (a.zone) parts.push(`区域:${a.zone}`)
  if (a.mine_id) parts.push(`矿区:${a.mine_id}`)
  if (a.limit) parts.push(`条数:${a.limit}`)
  return parts.join(' · ')
}

async function submitAgent(q) {
  const token = localStorage.getItem('zk_access_token') || ''
  const bot = reactive({
    role: 'assistant',
    text: '',
    // 思考模式开启时先建空串，保证「推理轨迹」框一定出现；关闭时置 null 不渲染
    thinking: deepThink.value ? '' : null,
    thinkingExpanded: false,
    thinkingElapsed: 0,
    startedAt: Date.now(),
    tools: [], // 工具调用步骤：[{round, name, args}]
    toolsOpen: false, // 工具明细默认折叠
    // 等待期的实时执行过程：[{text, state}]；state = running / done / fail / warn
    progress: [{ text: '接收问题，等待模型决定是否需要调用工具', state: 'running' }],
    progressHint: '正在理解问题并选择工具…',
    // 模型自带的思维链（reasoning_content）：两种模式都收集，用于等待期展示「在想什么」
    reasoning: '',
    citations: [],
    citeOpen: false,
    confidence: null,
    mode: 'agent',
    streaming: true,
    stage: 'thinking',
    deepThink: deepThink.value,
    elapsed_ms: 0, // 生成与逐字输出期间实时计时，全部渲染完后定格为端到端耗时
    costFinal: false, // 打字机播完置 true：文案切回「回答耗时」且不再计时
  })
  messages.value.push(bot)

  // 实时耗时：每 100ms 刷新，从发问一直计到正文最后一个字渲染完毕。
  // 打字机是队列逐字播放，SSE 的 done 只代表后端生成完毕、文字还没播完，
  // 所以不能在 done 时停表，否则会变成「先计时、后输出」。
  // 只有 finally 里 waitTypeDone() 播完队列后才清除定时器并定格。
  const t0 = bot.startedAt
  const costTimer = setInterval(() => {
    if (!bot.streaming) return
    const elapsed = Date.now() - t0
    bot.elapsed_ms = elapsed
    // 思考阶段的「耗时 X.X s」也跟着实时走，进入正文输出后自然定格
    if (bot.stage === 'thinking') bot.thinkingElapsed = elapsed / 1000
  }, 100)

  controller = new AbortController()
  beginRun({ controller, arr: messages.value, bot, mode: mode.value, sessionId: sessionId.value })
  stage.value = 'thinking'
  let gotError = false
  let needFallback = false // 模型服务不可用：自动降级本地混合检索（RAG 兜底）

  try {
    const res = await fetch('/api/v1/agent/ask-agent', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        question: q,
        history: buildHistory(),
        mode: deepThink.value ? 'thinking' : 'quick',
        tool_source: toolSource.value,
        mcp_transport: 'inprocess',
      }),
      signal: controller.signal,
    })

    if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)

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
        // 推理轨迹耗时实时跳动（每个 SSE 事件刷新一次）
        if (deepThink.value && bot.startedAt) {
          bot.thinkingElapsed = (Date.now() - bot.startedAt) / 1000
        }
        if (evt.type === 'mcp') {
          // MCP 握手完成：把协议版本、传输与发现的工具数写进执行过程
          pushProgress(
            bot,
            `MCP 握手完成 · ${evt.protocol_version} · ${evt.transport} · tools/list 发现 ${(evt.tools || []).length} 个工具`,
            'done',
          )
          bot.progressHint = `工具经 MCP（${evt.transport}）调用…`
        } else if (evt.type === 'tool') {
          // 模型发起了工具调用：展示步骤，并把执行过程往前推一步
          const args = evt.args || {}
          bot.tools.push({ round: evt.round, name: evt.name, args, source: evt.source })
          const detail = toolArgsText({ name: evt.name, args })
          pushProgress(
            bot,
            `第 ${evt.round} 轮 · 调用「${toolName(evt.name)}」${detail ? ` · ${detail}` : ''}`,
            'running',
          )
          bot.progressHint = `正在执行「${toolName(evt.name)}」…`
        } else if (evt.type === 'think' || evt.type === 'tool_result') {
          // 思考模式：决策说明 / 工具返回摘要同样匀速渲染，避免整段蹦出
          if (deepThink.value) enqueueThinking(bot, evt.content || '')
          if (evt.type === 'tool_result') {
            const last = bot.progress[bot.progress.length - 1]
            if (last) {
              last.state = evt.ok ? 'done' : 'fail'
              const brief = String(evt.content || '').trim().replace(/\s+/g, ' ').slice(0, 56)
              if (brief) last.text += ` · ${brief}`
            }
            bot.progressHint = evt.ok
              ? '工具已返回结果，正在判断是否需要继续调用…'
              : '该工具未成功，正在按失败信息处理…'
          } else {
            const brief = String(evt.content || '').trim().split('\n')[0].slice(0, 60)
            if (brief) bot.progressHint = brief
          }
        } else if (evt.type === 'thinking') {
          // 模型自带的思维链（若服务商返回 reasoning_content）：
          // 两种模式都收集，等待期直接展示；思考模式额外写入完整推理轨迹框。
          const piece = evt.content || ''
          bot.reasoning = (bot.reasoning || '') + piece
          stage.value = 'thinking'
          if (deepThink.value) {
            bot.stage = 'thinking'
            enqueueThinking(bot, piece)
          }
          // 等待期摘要跟随最新一句推理实时滚动，而不是等整段结束才更新
          const latest = String(bot.reasoning).trim().replace(/\s+/g, ' ').slice(-48)
          bot.progressHint = latest ? `模型正在想：${latest}…` : '模型正在逐步推理…'
        } else if (evt.type === 'answer') {
          if (bot.stage !== 'answer') {
            markProgressDone(bot)
            bot.progressHint = '依据已就绪，正在生成回答…'
          }
          stage.value = 'answer'
          bot.stage = 'answer'
          enqueueType(bot, 'text', evt.content || '')
        } else if (evt.type === 'notice') {
          // A-05/A-06：达到轮数上限、连续失败停止重试等边界必须明确告知用户
          const msg = evt.message || '执行受限'
          bot.notice = msg
          ElMessage.warning(msg)
          pushProgress(bot, `[系统提示] ${msg}`, 'warn')
          bot.progressHint = '执行受限，正在收口回答…'
          if (deepThink.value) enqueueThinking(bot, `\n[系统提示] ${msg}\n`)
        } else if (evt.type === 'done') {
          // 智能体是工具调用，不产生 RAG 的"匹配度"，只记工具轮次与引用。
          // 耗时不在这里定格：打字机还在逐字输出，计时须与流式输出同步继续。
          markProgressDone(bot)
          bot.tool_rounds = evt.tool_rounds
          bot.tool_calls = evt.tool_calls
          bot.run_status = evt.status
          bot.termination_reason = evt.termination_reason
          if (evt.citations && evt.citations.length) bot.citations = evt.citations
        } else if (evt.type === 'error') {
          gotError = true
          stopTypeQueue()
          const emsg = evt.message || 'AI 智能体推理失败'
          // 未配置模型服务商时，不把报错抛给用户：改为本地 RAG 检索兜底
          if (emsg.includes('未配置模型服务商') || emsg.includes('模型服务商')) {
            needFallback = true
          } else {
            ElMessage.error(emsg)
            pushProgress(bot, `执行中断：${emsg}`, 'fail')
            bot.progressHint = '执行中断'
            if (!bot.text) bot.text = `抱歉，${emsg}。`
          }
        }
      }
    }
  } catch (err) {
    stopTypeQueue()
    if (err.name !== 'AbortError') {
      gotError = true
      ElMessage.error('AI 智能体问答失败，请检查网络或模型配置')
      pushProgress(bot, '请求失败，问答中断', 'fail')
      bot.progressHint = '执行中断'
      if (!bot.text) bot.text = '抱歉，AI 智能体问答失败，请检查网络或模型配置。'
    } else {
      pushProgress(bot, '已手动停止生成', 'warn')
      bot.progressHint = '已停止'
      bot.text = bot.text ? `${bot.text}\n\n（已停止生成）` : '（已停止生成）'
    }
  } finally {
    // 先等打字机把队列里的文字全部渲染完，这期间计时器仍在跑（边输出边计时）；
    // 最后一个字出现后才停表，并把文案切为「回答耗时」。
    await waitTypeDone()
    bot.elapsed_ms = Date.now() - t0
    clearInterval(costTimer)
    bot.costFinal = true
    bot.streaming = false
    controller = null
    endRun()
  }

  // 降级：移除这条未完成的 Agent 气泡，改用本地混合检索（RAG）作答，
  // 仍是同一条链路、同一段会话，不新增引擎概念。
  if (needFallback) {
    const idx = messages.value.indexOf(bot)
    if (idx >= 0) messages.value.splice(idx, 1)
    await submitOffline(q)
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
  endRun() // 用户主动停止：解除后台运行登记
  saveMessages()
}

function clearChat() {
  if (streaming.value) stopGenerate()
  try {
    localStorage.removeItem(storeKeyOf(bucketOf(mode.value)))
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
    // 统一链路：模型可用走 Agent 工具调用，不可用自动降级本地混合检索
    aiAvailable.value = healthStatus.value === 'ok'
  } catch (err) {
    healthStatus.value = 'error'
    aiAvailable.value = false
  } finally {
    healthLoading.value = false
  }
}

// 逐条问答历史已改为"按会话分组"（localStorage，见 upsertSession）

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

// 上传前校验：体积超过 20MB 直接提示并取消上传（与后端 MAX_FILE_BYTES 保持一致）
const MAX_FILE_MB = 20
function beforeDocUpload(file) {
  if (file.size > MAX_FILE_MB * 1024 * 1024) {
    ElMessage.error(`文件超过 ${MAX_FILE_MB}MB 上限（当前 ${(file.size / 1024 / 1024).toFixed(1)}MB），请拆分或精简后上传`)
    return false
  }
  return true
}

// 批量上传队列：多选的文件逐个串行处理，避免多个大文件并发解析/向量化把服务压垮
const uploadQueue = []
async function doUpload(opts) {
  uploadQueue.push(opts.file)
  if (uploadLoading.value) return // 队列已在消费，交给当前循环处理
  uploadLoading.value = true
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
        // 409：后端判定为重复导入（同一文件已存在）
        const detail = err?.response?.data?.detail || err?.message || '未知错误'
        if (err?.response?.status === 409) dupList.push(detail)
        else failList.push(`${f.name}：${detail}`)
      }
    }
  } finally {
    uploadLoading.value = false
  }

  if (okList.length) {
    ElMessage.success(`已导入 ${okList.length} 个文件：${okList.join('、')}`)
    loadDocs()
    loadVectorStatus()
  }
  if (dupList.length) ElMessage.warning(dupList.length === 1 ? dupList[0] : `${dupList.length} 个文件重复已跳过：${dupList.join('；')}`)
  if (failList.length) ElMessage.error(failList.length === 1 ? failList[0] : `${failList.length} 个文件导入失败：${failList.join('；')}`)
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
  // 不 abort：切到别的页面时 SSE 继续在后台跑，回答不会变成「（已停止生成）」。
  // 只把当前进度落盘，防止页面刷新导致已生成内容丢失。
  if (liveRun.active) saveMessages()
})

onMounted(() => {
  if (liveRun.active) {
    // 后台仍在生成：把原画布直接接回来，继续看逐字输出
    mode.value = liveRun.mode || 'agent'
    sessionId.value = liveRun.sessionId ?? validSessionId(mode.value, currentIdOf(mode.value))
    if (sessionId.value != null) setCurrentId(liveRun.mode, sessionId.value)
    messages.value = liveRun.arr
    controller = liveRun.controller
    stage.value = liveRun.bot?.stage || 'answer'
    scrollToBottom(true)
    ElMessage.info('回答仍在后台生成，已为你接回')
  } else {
    // 统一链路：恢复上次对话；没有记录才显示欢迎语
    const saved = loadMessages(mode.value)
    messages.value = saved || []
    if (!saved) pushWelcome()
    // 关键：刷新后把「当前会话」也接回来，继续聊时不会再多出一条历史
    sessionId.value = validSessionId(mode.value, currentIdOf(mode.value))
    scrollToBottom(true)
  }
  loadServerSessions() // 从服务端加载会话历史（覆盖本地缓存 + 迁移旧数据）
  loadSide()
  loadDocs() // 预载资料列表：输入区提示、知识库概览、资料管理弹窗都要用
  loadVectorStatus()
  loadHealth() // 探测模型可用性，决定是否需要降级本地检索
})
</script>

<style scoped>
.agent-page {
  padding: 0;
}
/* 快速回答 / 思考模式开关：放在输入区底栏左侧 */
.source-select { width: 132px; flex: none; }
.mcp-mini-tag {
  font-size: 10px; line-height: 18px; padding: 0 6px; border-radius: 4px;
  background: #eef4ff; color: #4f7cff; border: 1px solid #d9e6ff; flex: none;
}
.think-switch {
  flex: 0 0 auto;
  margin-right: 10px;
}
.agent-body {
  display: flex;
  gap: 16px;
  align-items: stretch; /* 右栏与聊天卡等高：会话历史弹性填满，知识库概览贴底 */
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
  color: #6b7280;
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
  background: var(--el-fill-color-light, #f7f8f9);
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
  color: #6b7280;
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
.doc-fold {
  display: flex;
  justify-content: center;
  margin-top: 4px;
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
  /* 与左侧聊天卡等高（页面顶部 76 + 内边距 16 + 底部留白 11 = 103）。
     高度确定后会话列表才会真正「超出内部滚动」，不会被条数撑破整页。 */
  height: calc(100vh - 103px);
  min-height: 430px;
}
/* 会话历史主卡：占满右栏剩余高度，知识库概览与底部说明始终贴在下方 */
.hist-card {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.hist-card :deep(.el-card__header) {
  padding: 12px 16px 10px;
  flex: 0 0 auto;
}
.hist-card :deep(.el-card__body) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.hist-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.hist-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 15px;
  font-weight: 600;
  color: var(--zk-text, #1f2430);
}
.hist-sub { font-size: 12px; margin-top: 4px; }
/* 列表至少 5 条高（每条 53px），视口富余时自动长高填满右栏；
   条目超出可视高度时列表内部滚动，知识库概览不会被挤走。 */
.hist-list {
  flex: 1;
  min-height: 265px;
  overflow-y: auto;
  overscroll-behavior: contain;
  display: flex;
  flex-direction: column;
}
.hist-list :deep(.el-empty) {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 0;
}
.hist-list::-webkit-scrollbar { width: 6px; }
.hist-list::-webkit-scrollbar-thumb {
  background: #d8dce3;
  border-radius: 3px;
}
.hist-list::-webkit-scrollbar-thumb:hover { background: #b8bfc9; }
/* 屏幕较矮时至少保留 4 条，保证「知识库概览」仍在视野内 */
@media (max-height: 760px) {
  .hist-list { min-height: 212px; }
}
.hist-item {
  display: flex;
  flex: 0 0 auto;
  align-items: flex-start;
  gap: 8px;
  min-height: 53px;
  padding: 9px 8px;
  border-radius: 8px;
  cursor: pointer;
  transition: background .15s;
}
.hist-item:hover { background: #f5f5f7; }
.hist-item.current { background: #e9f1f8; box-shadow: inset 0 0 0 1px #c9dcec; }
.hist-item.current .history-q { color: #1d2129; font-weight: 600; }
.hist-ico { color: #b0b4bb; margin-top: 2px; flex: none; }
.hist-meta { flex: 1; min-width: 0; }
.hist-item .history-q {
  font-size: 13px;
  color: var(--zk-text, #1f2430);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hist-item:hover .history-q { color: #285c88; }
.history-time { font-size: 11px; margin-top: 2px; }
.hist-del {
  color: #c4c9d4;
  margin-top: 2px;
  opacity: 0;
  transition: opacity .15s;
  flex: none;
}
.hist-item:hover .hist-del { opacity: 1; }
.hist-del:hover { color: #ef4444; }
/* 知识库概览卡与底部说明固定高度，剩余空间全给会话历史 */
.kb-card, .side-foot { flex: 0 0 auto; }
.kb-card :deep(.el-card__header) { padding: 12px 16px; }
.kb-doc-row {
  display: flex;
  align-items: center;
  gap: 12px;
  background: #fafafa;
  border: 1px solid #ebedf0;
  border-radius: 10px;
  padding: 12px 14px;
}
.kb-doc-ico {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: #e9f1f8;
  color: #285c88;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
}
.kb-doc-num { font-size: 15px; font-weight: 700; color: #1d2129; }
.kb-doc-sub { font-size: 12px; }
/* 右栏底部说明 */
.side-foot {
  font-size: 11.5px;
  padding: 0 4px;
}
.new-chat-btn {
  width: 100%;
  margin-top: 10px;
  border-radius: 10px;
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
  border-bottom: 1px solid #f0f0f2;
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
.hist-mode-tag {
  margin-left: 2px;
  transform: scale(0.92);
  transform-origin: left center;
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
.ico-blue { background: linear-gradient(135deg, #2f6b9d, #285c88); }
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
/* 首屏欢迎页 */
.welcome {
  height: 100%; box-sizing: border-box;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  padding: 24px; text-align: center;
}
.welcome-mark {
  width: 52px; height: 52px; border-radius: 16px;
  display: grid; place-items: center; color: #fff;
  background: linear-gradient(140deg, #4a83b0 0%, #2f6b9d 55%, #27587f 100%);
  box-shadow: 0 12px 26px -14px rgba(47, 107, 157, .75), inset 0 1px 0 rgba(255, 255, 255, .25);
  margin-bottom: 18px;
}
.welcome-title { font-size: 21px; font-weight: 650; color: #1f2430; margin-bottom: 9px; letter-spacing: .2px; }
.welcome-sub { font-size: 13px; color: #6b7280; margin-bottom: 28px; max-width: 520px; line-height: 1.7; }
.example-label { font-size: 11.5px; color: #9aa7b8; letter-spacing: 1.2px; margin-bottom: 12px; }
.example-row { display: flex; flex-wrap: wrap; gap: 10px; justify-content: center; max-width: 700px; }
.example-row .chip {
  padding: 7px 14px; font-size: 12.5px; color: #334155;
  background: #fff; border: 1px solid #d7e6f4; border-radius: 18px; cursor: pointer;
  transition: background .15s, border-color .15s, color .15s;
}
.example-row .chip:hover { background: #f0f7ff; border-color: #4f7cff; color: #285c88; }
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
  background: #f2f3f5;
  color: #1d2129;
  border: 1px solid #e8eaed;
}
.bubble-text {
  white-space: pre-wrap;
  word-break: break-word;
}
/* 工具调用步骤（智能体模式） */
.tool-steps {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 8px;
}
.tool-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 10px;
  background: #eef4fa;
  border-left: 3px solid #9dc0de;
  border-radius: 4px;
  cursor: pointer;
  user-select: none;
}
.tool-summary-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
  color: #27587f;
  font-size: 12px;
  font-weight: 600;
}
.tool-summary-names {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tool-summary-toggle {
  flex-shrink: 0;
  font-size: 12px;
  color: #5b87ae;
}
.tool-detail-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.tool-step {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 8px;
  background: #eef4fa;
  border-left: 3px solid #9dc0de;
  border-radius: 4px;
}
.tool-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
  padding: 1px 8px;
  border: 1px solid #c9dcec;
  border-radius: 4px;
  background: #fff;
  color: #27587f;
  font-size: 12px;
  line-height: 20px;
}
.tool-ico {
  font-size: 12px;
}
.tool-args {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 思考过程 */
.thinking-box {
  background: #eef4fa;
  border-left: 3px solid #9dc0de;
  border-radius: 6px;
  padding: 8px 10px;
  margin-bottom: 10px;
  color: #27587f;
}
.thinking-cost {
  padding: 1px 8px;
  border: 1px solid #c9dcec;
  border-radius: 4px;
  background: #fff;
  color: #5b87ae;
  font-size: 12px;
  font-weight: 400;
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
  color: #27587f;
}
.thinking-toggle {
  margin-left: auto;
  font-size: 12px;
  color: #5b87ae;
  font-weight: 400;
}
.thinking-content {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.7;
  margin-top: 6px;
  color: #3c5871;
}
/* 等待期执行过程：气泡一创建就可见，随 SSE 事件逐行推进，避免只剩空白胶囊 */
.run-progress {
  background: #f7fafd;
  border: 1px solid #e2edf7;
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 10px;
  font-size: 13px;
}
.run-progress-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  color: #27587f;
}
.run-progress-hint {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.run-progress-count {
  flex: none;
  font-size: 12px;
  font-weight: 400;
  color: #7c98b3;
}
.run-pulse {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #2f7de1;
  animation: rp-pulse 1.4s ease-out infinite;
}
@keyframes rp-pulse {
  0%   { box-shadow: 0 0 0 0 rgba(47, 125, 225, .38); opacity: 1; }
  70%  { box-shadow: 0 0 0 7px rgba(47, 125, 225, 0); opacity: .75; }
  100% { box-shadow: 0 0 0 0 rgba(47, 125, 225, 0); opacity: 1; }
}
.run-progress-list {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  max-height: 170px;
  overflow-y: auto;
}
.run-progress-line {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  color: #4b5563;
  line-height: 1.6;
}
.rp-mark {
  flex: none;
  width: 16px;
  text-align: center;
  font-weight: 700;
  color: #2f7de1;
}
.rp-text { flex: 1; min-width: 0; word-break: break-word; }
.rp-running .rp-text { color: #27587f; }
.rp-done .rp-mark { color: #22a06b; }
.rp-fail .rp-mark, .rp-warn .rp-mark { color: #d97706; }
.rp-fail .rp-text, .rp-warn .rp-text { color: #854f0b; }
.run-progress-latest {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed #dce9f5;
  color: #3c5871;
  font-size: 12px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}
.rp-latest-label {
  display: inline-block;
  margin-right: 6px;
  padding: 0 6px;
  border-radius: 4px;
  background: #e6f0fa;
  color: #27587f;
  font-size: 11px;
}
.run-waiting {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #5b87ae;
  font-size: 13px;
  line-height: 1.7;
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
/* 引用卡片：默认折叠，点标题展开 */
.citations {
  margin-top: 12px;
  border-top: 1px dashed #dcdfe6;
  padding-top: 8px;
}
.citations-head {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 2px 0;
  font-size: 13px;
  font-weight: 600;
  color: #6b7280;
  cursor: pointer;
  user-select: none;
  transition: color .2s;
}
.citations-head:hover { color: #27587f; }
.citations-arrow { font-size: 12px; }
.cite-count {
  font-size: 12px;
  font-weight: 400;
  color: #86909c;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  padding: 0 7px;
  line-height: 18px;
}
.cite-toggle {
  margin-left: auto;
  font-size: 12px;
  font-weight: 400;
  color: #5b87ae;
}
/* 引用来源：链接形式 */
.cite-links {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 8px;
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
/* 实时计时的秒数用等宽数字，跳动时不左右抖动 */
.elapsed-text, .thinking-cost {
  font-variant-numeric: tabular-nums;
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
  color: #6b7280;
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
  color: #6b7280;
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
  color: #6b7280;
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
  background: #f2f3f5;
  border-top-right-radius: 4px;
  box-shadow: none;
}
.msg-avatar.avatar-user {
  background: linear-gradient(135deg, #2f6b9d, #285c88);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  flex: none;
}
.msg-avatar.avatar-bot {
  background: #e9f1f8;
  color: #285c88;
  border: 1px solid #c9dcec;
  flex: none;
}
/* 引用链接 */
.cite-link {
  font-weight: 500;
}
/* 输入区：圆角容器风格 */
.composer {
  border: 1px solid #e5e6eb;
  border-radius: 14px;
  padding: 10px 12px 8px;
  background: #fff;
  transition: border-color .2s, box-shadow .2s;
}
.composer:focus-within {
  border-color: #b9bdc4;
  box-shadow: 0 0 0 3px rgba(107, 114, 128, .10);
}
.composer :deep(.el-textarea__inner) {
  border: none;
  box-shadow: none;
  padding: 4px 2px;
  font-size: 14px;
}
.composer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 6px;
}
.composer-btns {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}
.send-btn {
  width: 38px;
  height: 38px;
  border: none;
  border-radius: 50%;
  background: #e9f1f8;
  color: #285c88;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background .15s, color .15s;
}
.send-btn:hover:not(:disabled) { background: #2f6b9d; color: #fff; }
.send-btn:disabled { opacity: .5; cursor: not-allowed; }
.composer-below {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 4px 0;
  font-size: 12px;
}
.newchat-link { color: #4e5969; }
/* 会话标题 + 资料 chips */
.session-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 4px 2px 10px;
  border-bottom: 1px dashed #e5e6eb;
  margin-bottom: 12px;
}
.session-title {
  font-size: 17px;
  font-weight: 700;
  color: #1d2129;
  line-height: 1.4;
}
.session-saved { font-size: 12px; white-space: nowrap; margin-top: 4px; }
/* 助手名称标签 */
.bot-name {
  font-size: 12px;
  color: #86909c;
  margin: 0 0 4px 2px;
}
/* 侧栏条目卡片化 */
.hot-item {
  border: 1px solid transparent;
}
.hot-item:hover {
  border-color: #e2e4e8;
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
  background: #fafafa;
  border: 1px solid #eef0f3;
  border-radius: 8px;
  padding: 10px;
  margin-bottom: 8px;
  transition: all .2s;
}
.doc-item:hover {
  border-color: #e2e4e8;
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
  .side-panel { width: 100%; height: auto; min-height: 0; }
  .hist-card { flex: 0 0 auto; }
  .hist-list { flex: 0 0 auto; height: 265px; min-height: 0; }
  .msg-box { height: 420px; }
}
</style>
