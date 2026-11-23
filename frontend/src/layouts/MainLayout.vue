<template>
  <div class="app-shell" :class="{ 'is-collapsed': sidebarCollapsed }">
    <!-- 左侧：浅色分组导航栏（布局照抄甘谷云路） -->
    <aside class="app-sidebar">
      <div class="brand" @click="router.push('/dashboard')">
        <span class="brand-logo"><el-icon :size="20"><Coin /></el-icon></span>
        <span class="brand-name">智矿云</span>
      </div>

      <nav class="side-nav">
        <template v-for="group in visibleMenus" :key="group.title">
          <div
            v-if="!group.standalone && group.collapsible"
            class="nav-group-title"
            @click="toggleGroup(group.title)"
          >
            <span>{{ group.title }}</span>
            <el-icon class="group-arrow" :class="{ open: groupOpen[group.title] }"><ArrowDown /></el-icon>
          </div>
          <div v-else-if="!group.standalone" class="nav-group-plain">{{ group.title }}</div>
          <template v-if="!group.collapsible || groupOpen[group.title]">
            <div
              v-for="item in group.items"
              :key="item.path"
              class="nav-item"
              :class="{ active: route.path === item.path, 'nav-item-standalone': group.standalone }"
              @click="go(item)"
            >
              <el-icon class="nav-ico"><component :is="item.icon" /></el-icon>
              <span class="nav-label">{{ item.title }}</span>
              <span v-if="item.badge" class="nav-badge">{{ item.badge }}</span>
            </div>
          </template>
        </template>
      </nav>

      <div class="side-user">
        <div class="side-avatar">{{ (userInfo?.real_name || userInfo?.username || 'U').charAt(0) }}</div>
        <div class="side-user-meta">
          <div class="side-user-name">{{ userInfo?.real_name || userInfo?.username || '未登录' }}</div>
          <div class="side-user-role">{{ roleMap[userInfo?.role] || userInfo?.role || '—' }}</div>
        </div>
        <el-icon class="side-logout" title="退出登录" @click="handleLogout"><SwitchButton /></el-icon>
      </div>
    </aside>

    <!-- 右侧：顶栏 + 内容区 -->
    <div class="app-body">
      <header class="app-topbar">
        <div class="crumbs">
          <button
            class="sidebar-toggle"
            type="button"
            :title="sidebarCollapsed ? '展开左侧导航' : '收起左侧导航'"
            :aria-label="sidebarCollapsed ? '展开左侧导航' : '收起左侧导航'"
            :aria-expanded="!sidebarCollapsed"
            @click="toggleSidebar"
          >
            <el-icon :size="17"><component :is="sidebarCollapsed ? Expand : Fold" /></el-icon>
          </button>
          <span class="crumb-root">智矿云</span>
          <span class="crumb-sep">/</span>
          <span class="crumb-cur">{{ currentTitle }}</span>
        </div>
        <div class="top-right">
          <span class="sys-status"><span class="sys-dot"></span>系统运行中</span>
          <span class="top-role">{{ roleMap[userInfo?.role] || userInfo?.role || '' }}</span>
          <el-icon v-if="sidebarCollapsed" class="top-logout" title="退出登录" @click="handleLogout"><SwitchButton /></el-icon>
        </div>
      </header>

      <main class="app-content">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </main>
    </div>
  </div>
</template>

<script setup>
import { reactive, computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Coin, ArrowDown, SwitchButton, Fold, Expand } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { agentDocList, agentArticleList } from '@/api'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

const roleMap = { admin: '管理员', safety: '安全员', dispatcher: '调度员', maintainer: '维护员' }
const userInfo = computed(() => auth.userInfo)
const currentTitle = computed(() => route.meta?.title || '')

// 分组收缩状态：默认全部展开，点击分组标题切换
const groupOpen = reactive({})
function toggleGroup(title) {
  groupOpen[title] = !groupOpen[title]
}

// 整条侧栏折叠：状态存 localStorage，刷新后保持；切换后触发 resize 让图表/表格按新宽度重绘
const SIDEBAR_KEY = 'zk_sidebar_collapsed'
const savedSidebar = localStorage.getItem(SIDEBAR_KEY)
// 用户手动设置过就沿用；否则窄屏（<1100px）默认折叠，给内容区让出宽度
const sidebarCollapsed = ref(savedSidebar === null ? window.innerWidth < 1100 : savedSidebar === '1')
function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  localStorage.setItem(SIDEBAR_KEY, sidebarCollapsed.value ? '1' : '0')
  // 侧栏宽度有 .22s 过渡动画，过渡期间内容区宽度持续变化。
  // 在动画起点/中途/终点各通知一次，最终宽度下再兜底重算，避免表格固定列/图表按旧宽度定位而重叠。
  ;[0, 60, 140, 230, 300, 360].forEach((ms) => {
    setTimeout(() => window.dispatchEvent(new Event('resize')), ms)
  })
}

// 知识库徽标：已入库资料数 + 内置规程数（与文档列表页口径一致；加载失败静默隐藏）
const docCount = ref(0)
onMounted(async () => {
  try {
    const [docsRes, artRes] = await Promise.all([
      agentDocList(),
      agentArticleList({ page_size: 200 }),
    ])
    const groups = new Set((artRes.data?.list || []).map((a) => a.spec_name || '内置规程'))
    docCount.value =
      (docsRes.data?.total ?? (docsRes.data?.list || []).length) + groups.size
  } catch (err) {
    docCount.value = 0
  }
})

const allMenus = [
  {
    title: '工作台',
    items: [
      { path: '/dashboard', title: '首页', icon: 'Odometer', roles: ['admin', 'safety', 'dispatcher', 'maintainer'] },
    ],
  },
  // 「智能问答」是 RAG + Agent 统一链路的主入口，与「智能体平台」平级、独立成一级菜单
  {
    title: '__standalone_agent__',
    standalone: true,
    items: [
      { path: '/agent', title: '智能问答', icon: 'ChatDotRound', roles: ['admin', 'safety', 'dispatcher', 'maintainer'] },
    ],
  },
  {
    title: '智能体平台',
    collapsible: true,
    items: [
      { path: '/multi-agent', title: '多智能体协同研判', icon: 'Connection', roles: ['admin', 'safety', 'dispatcher', 'maintainer'] },
      { path: '/agent-eval', title: '问答评估', icon: 'DataAnalysis', roles: ['admin'] },
      { path: '/models', title: '模型服务管理', icon: 'Cpu', roles: ['admin'] },
      { path: '/orchestration', title: '智能体编排', icon: 'Share', roles: ['admin'] },
      { path: '/mcp', title: 'MCP 协议服务', icon: 'Link', roles: ['admin'] },
    ],
  },
  {
    title: '知识库管理',
    collapsible: true,
    badgeKey: 'docs',
    items: [
      { path: '/agent-docs', title: '文档列表', icon: 'Document', roles: ['admin', 'safety', 'dispatcher', 'maintainer'], badge: true },
    ],
  },
  {
    title: '安全生产',
    items: [
      { path: '/safety', title: '安全监测', icon: 'Warning', roles: ['admin', 'safety'] },
      { path: '/personnel', title: '人员定位', icon: 'Aim', roles: ['admin', 'safety'] },
      { path: '/production', title: '生产调度', icon: 'DataLine', roles: ['admin', 'dispatcher'] },
      { path: '/operations', title: '无人化作业', icon: 'Opportunity', roles: ['admin', 'dispatcher'] },
      { path: '/devices', title: '设备运维', icon: 'Setting', roles: ['admin', 'maintainer'] },
    ],
  },
  {
    title: '系统管理',
    items: [
      { path: '/system', title: '用户与矿区', icon: 'User', roles: ['admin'] },
    ],
  },
]

const visibleMenus = computed(() =>
  allMenus
    .map((g) => {
      if (groupOpen[g.title] === undefined) groupOpen[g.title] = true
      return {
        ...g,
        items: g.items
          .filter((m) => auth.hasRole(m.roles))
          .map((m) => (m.badge && docCount.value ? { ...m, badge: docCount.value } : m)),
      }
    })
    .filter((g) => g.items.length)
)

function go(item) {
  if (route.path !== item.path) router.push(item.path)
}

function handleLogout() {
  auth.logout()
  router.push('/login')
}
</script>

<style scoped>
.app-shell {
  display: flex;
  height: 100vh;
  background: #f2f3f5;
}
/* ---------- 侧边栏 ---------- */
.app-sidebar {
  width: 224px;
  flex: none;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-right: 1px solid #ebedf0;
  overflow: hidden;
  transition: width .22s ease, opacity .18s ease, border-color .22s ease;
}
/* 整条侧栏折叠：宽度归零，内容区自动占满；内部元素用固定宽度避免挤压换行 */
.app-shell.is-collapsed .app-sidebar {
  width: 0;
  opacity: 0;
  border-right: 0;
  pointer-events: none;
}
.app-sidebar > * { flex: none; width: 224px; }
.side-nav { flex: 1 1 auto; min-height: 0; }
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 18px 20px 14px;
  cursor: pointer;
}
.brand-logo {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: linear-gradient(135deg, #2f6b9d, #285c88);
  color: #fff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.brand-name {
  font-size: 18px;
  font-weight: 700;
  color: #1f2430;
  letter-spacing: 0.5px;
}
.side-nav {
  overflow-y: auto;
  padding: 4px 12px 12px;
}
.nav-group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13.5px;
  font-weight: 600;
  color: #6b7280;
  padding: 9px 12px;
  margin: 10px 0 4px;
  border: 1px solid #ebedf0;
  border-radius: 8px;
  background: #fafafa;
  cursor: pointer;
  user-select: none;
  transition: background .15s, border-color .15s, color .15s;
}
.nav-group-title:first-child { margin-top: 4px; }
.nav-group-plain {
  font-size: 11px;
  color: #9aa1ad;
  padding: 14px 10px 6px;
  letter-spacing: 0.5px;
}
.nav-group-title:hover {
  color: #4b5563;
  border-color: #c9dcec;
  background: #f7f7f9;
}
.group-arrow {
  font-size: 14px;
  color: #b7bdc9;
  transition: transform .2s;
}
.nav-group-title:hover .group-arrow { color: #285c88; }
.group-arrow.open { transform: rotate(0deg); }
.group-arrow:not(.open) { transform: rotate(-90deg); }
.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  margin: 2px 0;
  border-radius: 8px;
  font-size: 13.5px;
  color: #4b5563;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.nav-item:hover { background: #f5f5f7; color: #1f2430; }
.nav-item.active {
  background: #e9f1f8;
  color: #27587f;
  font-weight: 600;
}
.nav-item-standalone {
  margin: 10px 0 8px;
  padding: 10px 12px;
  font-size: 13.5px;
  font-weight: 600;
  color: #27587f;
  background: #fafbfd;
  border: 1px solid #d7e6f4;
}
.nav-item-standalone:hover {
  background: #f0f7ff;
  border-color: #b9d5ef;
  color: #1d567f;
}
.nav-item-standalone.active {
  background: #e9f1f8;
  border-color: #b9d5ef;
  color: #27587f;
}
.nav-ico { font-size: 16px; }
.nav-badge {
  margin-left: auto;
  min-width: 20px;
  height: 18px;
  padding: 0 6px;
  border-radius: 9px;
  background: #d3e3f0;
  color: #27587f;
  font-size: 11px;
  line-height: 18px;
  text-align: center;
}
.side-user {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  border-top: 1px solid #f0f0f2;
}
.side-avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: linear-gradient(135deg, #2f6b9d, #285c88);
  color: #fff;
  font-size: 14px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.side-user-meta { flex: 1; min-width: 0; }
.side-user-name { font-size: 13px; font-weight: 600; color: #1f2430; }
.side-user-role { font-size: 11px; color: #9aa1ad; }
.side-logout { color: #9aa1ad; cursor: pointer; }
.side-logout:hover { color: #ef4444; }

/* ---------- 顶栏 + 内容 ---------- */
.app-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.app-topbar {
  height: 56px;
  flex: none;
  background: #fff;
  border-bottom: 1px solid #ebedf0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
}
.crumbs { display: flex; align-items: center; gap: 8px; font-size: 13px; }
.sidebar-toggle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  margin-right: 4px;
  padding: 0;
  border: 1px solid #e8edf3;
  border-radius: 8px;
  background: #fff;
  color: #6b7280;
  cursor: pointer;
  flex: none;
  transition: background .15s, color .15s, border-color .15s;
}
.sidebar-toggle:hover { background: #eef5fc; color: #285c88; border-color: #c9dcec; }
.sidebar-toggle:focus-visible { outline: 2px solid #2f6b9d; outline-offset: 2px; }
.crumb-root { color: #9aa1ad; }
.crumb-sep { color: #d3d7de; }
.crumb-cur { color: #1f2430; font-weight: 600; }
.top-right { display: flex; align-items: center; gap: 16px; font-size: 12.5px; }
.sys-status { display: inline-flex; align-items: center; gap: 6px; color: #16a34a; }
.sys-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #22c55e;
  box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.15);
}
.top-role { color: #285c88; font-weight: 600; }
.top-logout { font-size: 16px; color: #9aa1ad; cursor: pointer; }
.top-logout:hover { color: #ef4444; }
.app-content {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 12px 16px;
}

/* 侧边栏滚动条收窄 */
.side-nav { scrollbar-width: thin; scrollbar-color: #d6dae2 transparent; }
.side-nav::-webkit-scrollbar { width: 4px; }
.side-nav::-webkit-scrollbar-thumb { background: #d6dae2; border-radius: 3px; }
.side-nav::-webkit-scrollbar-track { background: transparent; }

.fade-enter-active, .fade-leave-active { transition: opacity .18s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
</style>
