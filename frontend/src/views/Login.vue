<template>
  <div class="login-wrapper">
    <!-- 左侧科技感品牌区 -->
    <div class="login-left">
      <div class="login-grid"></div>
      <div class="login-glow"></div>
      <div class="login-left-inner">
        <div class="brand">
          <span class="brand-emblem"><el-icon size="26" color="#fff"><Coin /></el-icon></span>
          <div>
            <h1 class="brand-title">智矿云</h1>
            <p class="brand-sub">智慧矿山一体化管控平台</p>
          </div>
        </div>

        <div class="hero-stat">
          <div><b>30</b><span>接入设备</span></div>
          <div><b>24/7</b><span>实时监测</span></div>
          <div><b>4</b><span>业务系统</span></div>
        </div>

        <ul class="feature-list">
          <li><span class="feat-ico"><el-icon><Warning /></el-icon></span><div><b>全方位安全监测与告警</b><small>环境、瓦斯、粉尘多源感知</small></div></li>
          <li><span class="feat-ico"><el-icon><Location /></el-icon></span><div><b>井下人员实时定位</b><small>人员轨迹与区域分布一屏掌握</small></div></li>
          <li><span class="feat-ico"><el-icon><Setting /></el-icon></span><div><b>无人化作业智能调度</b><small>任务编排与设备协同作业</small></div></li>
          <li><span class="feat-ico"><el-icon><DataLine /></el-icon></span><div><b>生产数据可视化分析</b><small>产量趋势与闭环指标实时复算</small></div></li>
        </ul>
      </div>
      <div class="login-left-foot">ZhiKuang Yun · Smart Mining Operations Platform</div>
    </div>

    <!-- 右侧登录表单 -->
    <div class="login-right">
      <div class="login-panel">
        <div class="login-head">
          <div class="page-head-label">Welcome Back</div>
          <h2 class="login-title">欢迎登录</h2>
          <p class="login-tip">请输入账号信息，进入运营管理平台</p>
        </div>

        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large" @keyup.enter="onSubmit">
          <el-form-item label="用户名" prop="username">
            <el-input v-model="form.username" placeholder="请输入用户名" :prefix-icon="User" clearable />
          </el-form-item>
          <el-form-item label="密码" prop="password">
            <el-input v-model="form.password" type="password" placeholder="请输入密码" :prefix-icon="Lock" show-password clearable />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" class="submit-btn" :loading="loading" @click="onSubmit">登 录</el-button>
          </el-form-item>
        </el-form>

        <!-- 演示账号：四宫格卡片 -->
        <div class="demo-block">
          <div class="demo-head">
            <span><el-icon><InfoFilled /></el-icon> 演示账号 · 点击快速填充</span>
            <button type="button" class="demo-toggle" @click="testOpen = !testOpen">{{ testOpen ? '收起' : '展开' }}</button>
          </div>
          <div v-if="testOpen" class="demo-grid">
            <button v-for="acc in testAccounts" :key="acc.username" type="button" class="demo-card" :class="'d-' + acc.tag" @click="fillAccount(acc)">
              <span class="demo-role">{{ acc.role }}</span>
              <span class="demo-account">{{ acc.username }} / {{ acc.password }}</span>
            </button>
          </div>
        </div>
      </div>
      <p class="copyright">© 2026 智矿云 ZhiKuangYun</p>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const formRef = ref(null)
const loading = ref(false)
const testOpen = ref(false)
const form = reactive({ username: '', password: '' })

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

const testAccounts = [
  { username: 'admin', password: 'admin123', role: '管理员', tag: 'primary' },
  { username: 'safety', password: 'safety123', role: '安全员', tag: 'warning' },
  { username: 'dispatcher', password: 'disp123', role: '调度员', tag: 'success' },
  { username: 'maintainer', password: 'maint123', role: '维护员', tag: 'info' },
]

function fillAccount(acc) {
  form.username = acc.username
  form.password = acc.password
}

async function onSubmit() {
  if (!formRef.value) return
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  loading.value = true
  try {
    await auth.login({ username: form.username, password: form.password })
    ElMessage.success('登录成功')
    router.push('/dashboard')
  } catch (err) {
    // 拦截器已统一提示
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-wrapper { display: flex; height: 100vh; width: 100%; background: #f4f6f9; }

/* 左侧科技感品牌区 */
.login-left {
  flex: 1.1; color: #fff; position: relative; overflow: hidden;
  display: flex; flex-direction: column; justify-content: center;
  padding: 56px 76px;
  background: linear-gradient(150deg, #0b2749 0%, #123a68 52%, #0d5e8a 100%);
}
.login-grid {
  position: absolute; inset: 0; opacity: .5;
  background-image:
    linear-gradient(rgba(120, 180, 230, .10) 1px, transparent 1px),
    linear-gradient(90deg, rgba(120, 180, 230, .10) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: linear-gradient(180deg, #000, transparent 92%);
}
.login-glow {
  position: absolute; width: 620px; height: 620px; right: -180px; top: -200px;
  background: radial-gradient(circle, rgba(34,211,238,.28), transparent 62%);
}
.login-left-inner { position: relative; z-index: 1; max-width: 460px; }
.brand { display: flex; align-items: center; gap: 14px; margin-bottom: 34px; }
.brand-emblem {
  width: 54px; height: 54px; border-radius: 14px; flex: none;
  background: linear-gradient(135deg, #3a7cb5, #245781);
  border: 1px solid rgba(255,255,255,.28);
  box-shadow: 0 6px 18px rgba(0,0,0,.28), inset 0 1px 0 rgba(255,255,255,.2);
  display: inline-flex; align-items: center; justify-content: center;
}
.brand-title { font-size: 42px; font-weight: 700; letter-spacing: 4px; line-height: 1; margin: 0; }
.brand-sub { font-size: 14px; opacity: .78; letter-spacing: 1px; margin: 9px 0 0; }
.hero-stat { display: flex; gap: 40px; margin-bottom: 34px; }
.hero-stat b { font-size: 30px; display: block; font-weight: 700; }
.hero-stat span { font-size: 12px; color: #9fc3de; }
.feature-list { list-style: none; padding: 0; }
.feature-list li {
  display: flex; align-items: center; gap: 13px; margin-bottom: 12px;
  padding: 12px 14px; border-radius: 12px;
  background: rgba(255,255,255,.07); border: 1px solid rgba(255,255,255,.12);
  transition: background .2s, transform .2s;
}
.feature-list li:hover { background: rgba(255,255,255,.13); transform: translateX(4px); }
.feat-ico {
  width: 36px; height: 36px; border-radius: 10px; flex: none;
  background: rgba(85,182,217,.18); color: #8fd4ef;
  display: inline-flex; align-items: center; justify-content: center; font-size: 17px;
}
.feature-list b { display: block; font-size: 14px; font-weight: 600; }
.feature-list small { display: block; font-size: 11.5px; color: #9fc3de; margin-top: 3px; }
.login-left-foot {
  position: absolute; left: 76px; bottom: 26px; z-index: 1;
  font-size: 11px; letter-spacing: 1px; color: rgba(180,214,238,.55);
}

/* 右侧表单 */
.login-right {
  flex: 1; display: flex; flex-direction: column;
  align-items: center; justify-content: center; padding: 32px 24px;
}
.login-panel { width: 100%; max-width: 400px; }
.login-head { margin-bottom: 26px; }
.login-title { font-size: 27px; font-weight: 700; color: var(--zk-navy); margin: 2px 0 8px; }
.login-tip { color: var(--zk-text-2); font-size: 13px; }
.submit-btn {
  width: 100%; height: 44px; font-size: 15px; letter-spacing: 6px; border: none;
  border-radius: 9px; background: linear-gradient(135deg, #1677ff, #0958d9);
  box-shadow: 0 6px 16px rgba(22,119,255,.28);
  transition: transform .15s, box-shadow .2s;
}
.submit-btn:hover { transform: translateY(-1px); box-shadow: 0 10px 22px rgba(22,119,255,.36); }
.demo-block {
  margin-top: 18px; padding: 14px 16px;
  border: 1px solid var(--zk-line); border-radius: 12px; background: #fbfcfe;
}
.demo-head {
  display: flex; align-items: center; justify-content: space-between;
  font-size: 12.5px; color: var(--zk-text-2);
}
.demo-head span { display: inline-flex; align-items: center; gap: 6px; }
.demo-toggle { border: none; background: transparent; color: var(--zk-accent); font-size: 12.5px; cursor: pointer; }
.demo-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
.demo-card {
  text-align: left; padding: 9px 11px; border-radius: 9px; cursor: pointer;
  border: 1px solid var(--zk-line); background: #fff; transition: border-color .15s, transform .15s;
}
.demo-card:hover { transform: translateY(-2px); border-color: var(--zk-accent); }
.demo-role { display: block; font-size: 13px; font-weight: 600; color: var(--zk-navy); }
.demo-account { display: block; font-size: 11px; color: var(--zk-text-3); margin-top: 2px; font-family: Consolas, monospace; }
.demo-card.d-primary .demo-role { color: var(--zk-accent); }
.demo-card.d-warning .demo-role { color: var(--zk-warning); }
.demo-card.d-success .demo-role { color: var(--zk-success); }
.demo-card.d-info .demo-role { color: var(--zk-info); }
.copyright { margin-top: 22px; color: #a8afba; font-size: 12px; }

@media (max-width: 900px) {
  .login-left { display: none; }
  .login-right { flex: 1; }
}
</style>
