import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'

const service = axios.create({
  baseURL: '/api/v1',
  timeout: 15000,
})

// 请求拦截：注入 JWT + 过滤空参数（避免后端 422）
service.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('zk_access_token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    // 过滤空字符串 / null / undefined 的查询参数
    if (config.params) {
      Object.keys(config.params).forEach((key) => {
        const v = config.params[key]
        if (v === '' || v === null || v === undefined) {
          delete config.params[key]
        }
      })
    }
    return config
  },
  (error) => Promise.reject(error),
)

// 响应拦截：统一处理 code / 401 / 错误提示
let isRedirecting = false
service.interceptors.response.use(
  (response) => {
    const res = response.data
    if (res.code !== undefined && res.code !== 0) {
      ElMessage.error(res.message || '请求失败')
      return Promise.reject(new Error(res.message || 'Error'))
    }
    return res
  },
  (error) => {
    const status = error.response?.status
    if (status === 401) {
      if (!isRedirecting) {
        isRedirecting = true
        ElMessage.warning('登录已失效，请重新登录')
        localStorage.removeItem('zk_access_token')
        localStorage.removeItem('zk_user_info')
        router.push('/login')
        setTimeout(() => { isRedirecting = false }, 1000)
      }
    } else {
      const msg = error.response?.data?.detail || error.response?.data?.message || error.message
      ElMessage.error(msg || '网络异常')
    }
    return Promise.reject(error)
  },
)

export default service
