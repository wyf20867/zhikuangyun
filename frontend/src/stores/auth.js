import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as loginApi, getMe } from '@/api'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(localStorage.getItem('zk_access_token') || '')
  const userInfo = ref(JSON.parse(localStorage.getItem('zk_user_info') || 'null'))

  const isLoggedIn = computed(() => !!token.value)
  const role = computed(() => userInfo.value?.role || '')

  async function login(loginForm) {
    const res = await loginApi(loginForm)
    token.value = res.data.access_token
    userInfo.value = {
      username: res.data.username,
      real_name: res.data.real_name,
      role: res.data.role,
    }
    localStorage.setItem('zk_access_token', token.value)
    localStorage.setItem('zk_user_info', JSON.stringify(userInfo.value))
    return res.data
  }

  async function fetchMe() {
    try {
      const res = await getMe()
      userInfo.value = res.data
      localStorage.setItem('zk_user_info', JSON.stringify(res.data))
      return res.data
    } catch {
      logout()
    }
  }

  function logout() {
    token.value = ''
    userInfo.value = null
    localStorage.removeItem('zk_access_token')
    localStorage.removeItem('zk_user_info')
  }

  function hasRole(roles) {
    if (!roles || roles.length === 0) return true
    return roles.includes(role.value)
  }

  return { token, userInfo, isLoggedIn, role, login, fetchMe, logout, hasRole }
})
