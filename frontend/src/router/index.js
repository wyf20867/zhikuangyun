import { createRouter, createWebHistory, createWebHashHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { public: true },
  },
  {
    path: '/',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/Dashboard.vue'),
        meta: { title: '首页', icon: 'Odometer' },
      },
      {
        path: 'safety',
        name: 'Safety',
        component: () => import('@/views/Safety.vue'),
        meta: { title: '安全监测', icon: 'Warning', roles: ['admin', 'safety'] },
      },
      {
        path: 'personnel',
        name: 'Personnel',
        component: () => import('@/views/Personnel.vue'),
        meta: { title: '人员定位', icon: 'Location', roles: ['admin', 'safety'] },
      },
      {
        path: 'operations',
        name: 'Operations',
        component: () => import('@/views/Operations.vue'),
        meta: { title: '无人化作业', icon: 'Setting', roles: ['admin', 'dispatcher'] },
      },
      {
        path: 'production',
        name: 'Production',
        component: () => import('@/views/Production.vue'),
        meta: { title: '生产调度', icon: 'DataLine', roles: ['admin', 'dispatcher'] },
      },
      {
        path: 'devices',
        name: 'Devices',
        component: () => import('@/views/Devices.vue'),
        meta: { title: '设备运维', icon: 'Cpu', roles: ['admin', 'maintainer'] },
      },
      {
        path: 'agent',
        name: 'Agent',
        component: () => import('@/views/Agent.vue'),
        meta: { title: '智能问答', icon: 'ChatDotRound' },
      },
      {
        path: 'multi-agent',
        name: 'MultiAgent',
        component: () => import('@/views/MultiAgent.vue'),
        meta: { title: '多智能体协同研判', icon: 'Connection' },
      },
      {
        path: 'agent-eval',
        alias: 'agent-search',
        name: 'AgentSearch',
        component: () => import('@/views/AgentSearch.vue'),
        meta: { title: '问答评估', icon: 'DataAnalysis', roles: ['admin'] },
      },
      {
        path: 'agent-docs',
        name: 'KnowledgeDocs',
        component: () => import('@/views/KnowledgeDocs.vue'),
        meta: { title: '文档列表', icon: 'Document' },
      },
      {
        path: 'models',
        name: 'ModelService',
        component: () => import('@/views/ModelService.vue'),
        meta: { title: '模型服务管理', icon: 'Cpu', roles: ['admin'] },
      },
      {
        path: 'orchestration',
        name: 'Orchestration',
        component: () => import('@/views/Orchestration.vue'),
        meta: { title: '智能体编排', icon: 'Share', roles: ['admin'] },
      },
      {
        path: 'mcp',
        name: 'Mcp',
        component: () => import('@/views/Mcp.vue'),
        meta: { title: 'MCP 协议服务', icon: 'Link', roles: ['admin'] },
      },
      {
        path: 'system',
        name: 'System',
        component: () => import('@/views/System.vue'),
        meta: { title: '系统管理', icon: 'Tools', roles: ['admin'] },
      },
      {
        path: 'logs',
        name: 'Logs',
        component: () => import('@/views/Logs.vue'),
        meta: { title: '操作日志', icon: 'Tickets', roles: ['admin'] },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const history = import.meta.env.VITE_DEMO === '1' ? createWebHashHistory() : createWebHistory()

const router = createRouter({
  history,
  routes,
})

// 路由守卫：鉴权 + 角色控制
router.beforeEach((to, from, next) => {
  const auth = useAuthStore()
  if (to.meta.public) {
    next()
    return
  }
  if (!auth.isLoggedIn) {
    next('/login')
    return
  }
  if (to.meta.roles && !to.meta.roles.includes(auth.role)) {
    next('/dashboard')
    return
  }
  next()
})

export default router
