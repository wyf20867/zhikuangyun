<template>
  <el-container class="layout-container">
    <el-aside :width="isCollapse ? '64px' : '220px'" class="layout-aside">
      <div class="logo">
        <el-icon size="24" color="#1677ff"><Mine /></el-icon>
        <span v-show="!isCollapse" class="logo-text">智矿云</span>
      </div>
      <el-menu
        :default-active="route.path"
        :collapse="isCollapse"
        router
        background-color="#001529"
        text-color="#a6adb4"
        active-text-color="#ffffff"
        class="side-menu"
      >
        <template v-for="item in menuList" :key="item.path">
          <el-menu-item :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.title }}</template>
          </el-menu-item>
        </template>
      </el-menu>
    </el-aside>

    <el-container>
      <el-header class="layout-header">
        <div class="header-left">
          <el-icon class="collapse-btn" size="20" @click="isCollapse = !isCollapse">
            <Fold v-if="!isCollapse" />
            <Expand v-else />
          </el-icon>
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/dashboard' }">首页</el-breadcrumb-item>
            <el-breadcrumb-item>{{ currentTitle }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <el-dropdown @command="handleCommand">
            <span class="user-info">
              <el-avatar :size="30" style="background:#1677ff">
                {{ (userInfo?.real_name || userInfo?.username || 'U').charAt(0) }}
              </el-avatar>
              <span class="user-name">{{ userInfo?.real_name || userInfo?.username }}</span>
              <el-tag size="small" type="info" effect="plain">{{ roleMap[userInfo?.role] || userInfo?.role }}</el-tag>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>

      <el-main class="layout-main" :class="{ 'layout-main--full': isDashboard }">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
// 每个用户登录后左侧菜单默认收起（点击顶部按钮可展开）
const isCollapse = ref(true)

const roleMap = { admin: '管理员', safety: '安全员', dispatcher: '调度员', maintainer: '维护员' }
const userInfo = computed(() => auth.userInfo)
// 看板是深色大屏，内容区不留灰边，直接铺满
const isDashboard = computed(() => route.path === '/dashboard')

const allMenus = [
  { path: '/dashboard', title: '运营看板', icon: 'Odometer', roles: ['admin', 'safety', 'dispatcher', 'maintainer'] },
  { path: '/safety', title: '安全监测', icon: 'Warning', roles: ['admin', 'safety'] },
  { path: '/personnel', title: '人员定位', icon: 'Location', roles: ['admin', 'safety'] },
  { path: '/operations', title: '无人化作业', icon: 'Setting', roles: ['admin', 'dispatcher'] },
  { path: '/production', title: '生产调度', icon: 'DataLine', roles: ['admin', 'dispatcher'] },
  { path: '/devices', title: '设备运维', icon: 'Cpu', roles: ['admin', 'maintainer'] },
  { path: '/agent', title: '施工规范问答助手', icon: 'ChatDotRound', roles: ['admin', 'safety', 'dispatcher', 'maintainer'] },
  { path: '/agent-search', title: '检索测试', icon: 'Search', roles: ['admin'] },
  { path: '/system', title: '系统管理', icon: 'Tools', roles: ['admin'] },
]

const menuList = computed(() => allMenus.filter(m => auth.hasRole(m.roles)))
const currentTitle = computed(() => {
  const m = allMenus.find(m => m.path === route.path)
  return m?.title || ''
})

function handleCommand(cmd) {
  if (cmd === 'logout') {
    auth.logout()
    router.push('/login')
  }
}
</script>

<style scoped>
.layout-container { height: 100vh; }
.layout-aside {
  background: #001529;
  transition: width 0.3s;
  overflow-x: hidden;
}
.logo {
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #fff;
  font-size: 18px;
  font-weight: 600;
}
.logo-text { white-space: nowrap; }
.side-menu { border-right: none; }
.side-menu .el-menu-item.is-active { background: #1677ff !important; }
.layout-header {
  background: #fff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  box-shadow: 0 1px 4px rgba(0,21,41,.08);
  z-index: 10;
}
.header-left { display: flex; align-items: center; gap: 16px; }
.collapse-btn { cursor: pointer; }
.header-right .user-info {
  display: flex; align-items: center; gap: 8px; cursor: pointer;
}
.user-name { font-size: 14px; color: #303133; }
.layout-main { background: #f0f2f5; padding: 16px; overflow-y: auto; }
/* 看板大屏：去掉四周灰边，深色铺满内容区 */
.layout-main--full { padding: 0; background: #0d1b2a; }
.fade-enter-active, .fade-leave-active { transition: opacity .2s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
</style>
