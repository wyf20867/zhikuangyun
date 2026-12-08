import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'

import axios from 'axios'

import App from './App.vue'
import router from './router'
import './assets/main.css'
import apiService from './api/request'
import { installMockApi } from './mock'

// 纯静态演示开关：VITE_DEMO=1 时在浏览器内拦截 /api/v1，不依赖后端
if (import.meta.env.VITE_DEMO === '1') {
  axios.defaults.adapter = 'fetch'
  // api/request 中的 axios 实例在模块加载时已快照默认配置，这里同步覆盖
  apiService.defaults.adapter = 'fetch'
  installMockApi()
}

const app = createApp(App)

// 注册 Element Plus 图标
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn })

app.mount('#app')
