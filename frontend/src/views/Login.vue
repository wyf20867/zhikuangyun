<template>
  <div class="login-wrapper">
    <!-- 左侧品牌区（矿山实景背景） -->
    <div class="login-left">
      <div class="login-bg" :style="{ backgroundImage: `url(${mineHero})` }"></div>
      <div class="login-mask"></div>
      <div class="login-left-inner">
        <div class="brand">
          <el-icon size="48" color="#fff"><Mine /></el-icon>
          <h1 class="brand-title">智矿云</h1>
          <p class="brand-sub">智慧矿山一体化管控平台</p>
        </div>
        <ul class="feature-list">
          <li><el-icon><Warning /></el-icon> 全方位安全监测与告警</li>
          <li><el-icon><Location /></el-icon> 井下人员实时定位</li>
          <li><el-icon><Setting /></el-icon> 无人化作业智能调度</li>
          <li><el-icon><DataLine /></el-icon> 生产数据可视化分析</li>
        </ul>
      </div>
    </div>

    <!-- 右侧登录表单 -->
    <div class="login-right">
      <el-card class="login-card" shadow="always">
        <h2 class="login-title">欢迎登录</h2>
        <p class="login-tip">请输入您的账号信息</p>
        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          size="large"
          @keyup.enter="onSubmit"
        >
          <el-form-item prop="username">
            <el-input
              v-model="form.username"
              placeholder="请输入用户名"
              :prefix-icon="User"
              clearable
            />
          </el-form-item>
          <el-form-item prop="password">
            <el-input
              v-model="form.password"
              type="password"
              placeholder="请输入密码"
              :prefix-icon="Lock"
              show-password
              clearable
            />
          </el-form-item>
          <el-form-item>
            <el-button
              type="primary"
              class="submit-btn"
              :loading="loading"
              @click="onSubmit"
            >
              登 录
            </el-button>
          </el-form-item>
        </el-form>

        <!-- 测试账号提示 -->
        <div class="test-accounts">
          <div class="test-title">
            <el-icon><InfoFilled /></el-icon>
            <span>测试账号（点击可快速填充）</span>
          </div>
          <div class="account-list">
            <el-tag
              v-for="acc in testAccounts"
              :key="acc.username"
              class="account-tag"
              :type="acc.tag"
              effect="plain"
              @click="fillAccount(acc)"
            >
              {{ acc.label }}
            </el-tag>
          </div>
        </div>
      </el-card>
      <p class="copyright">© 2026 智矿云 ZhiKuangYun</p>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock } from '@element-plus/icons-vue'
import mineHero from '@/assets/mine-hero.png'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const formRef = ref(null)
const loading = ref(false)
const form = reactive({
  username: '',
  password: '',
})

const rules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

// 测试账号
const testAccounts = [
  { username: 'admin', password: 'admin123', label: '管理员 admin/admin123', tag: 'danger' },
  { username: 'safety', password: 'safety123', label: '安全员 safety/safety123', tag: 'warning' },
  { username: 'dispatcher', password: 'disp123', label: '调度员 dispatcher/disp123', tag: 'success' },
  { username: 'maintainer', password: 'maint123', label: '维护员 maintainer/maint123', tag: 'info' },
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
.login-wrapper {
  display: flex;
  height: 100vh;
  width: 100%;
  background: linear-gradient(135deg, #f7f9fc 0%, #eef2f7 100%);
}

/* 左侧品牌区：矿山实景背景 + 渐变遮罩 */
.login-left {
  flex: 1.2;
  color: #fff;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 60px 80px;
  position: relative;
  overflow: hidden;
}
.login-bg {
  position: absolute;
  inset: 0;
  background-size: cover;
  background-position: center;
  transform: scale(1.02);
}
.login-mask {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    160deg,
    rgba(13, 27, 42, .88) 0%,
    rgba(20, 60, 100, .72) 45%,
    rgba(22, 119, 255, .45) 100%
  );
}
.login-left-inner {
  position: relative;
  z-index: 1;
}
.brand {
  margin-bottom: 48px;
}
.brand-title {
  font-size: 42px;
  font-weight: 700;
  margin-top: 16px;
  letter-spacing: 4px;
}
.brand-sub {
  font-size: 16px;
  opacity: 0.85;
  margin-top: 8px;
}
.feature-list {
  list-style: none;
  padding: 0;
}
.feature-list li {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 15px;
  opacity: 0.92;
  margin-bottom: 14px;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.08);
  backdrop-filter: blur(6px);
  border: 1px solid rgba(255, 255, 255, 0.14);
  transition: background 0.2s, transform 0.2s;
  max-width: 340px;
}
.feature-list li:hover {
  background: rgba(255, 255, 255, 0.16);
  transform: translateX(4px);
}

/* 右侧登录表单 */
.login-right {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px;
}
.login-card {
  width: 100%;
  max-width: 420px;
  border-radius: 16px;
  padding: 12px 8px;
  border: 1px solid #eef0f3;
  box-shadow: 0 12px 32px rgba(29, 33, 41, 0.1);
}
.login-title {
  font-size: 26px;
  font-weight: 700;
  text-align: center;
  background: linear-gradient(135deg, #1677ff, #36cfc9);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}
.login-tip {
  text-align: center;
  color: #86909c;
  font-size: 13px;
  margin: 8px 0 24px;
}
.submit-btn {
  width: 100%;
  font-size: 16px;
  letter-spacing: 4px;
  border: none;
  background: linear-gradient(135deg, #2b8cff, #1677ff);
  box-shadow: 0 6px 16px rgba(22, 119, 255, 0.3);
  transition: transform 0.15s, box-shadow 0.2s;
}
.submit-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 10px 22px rgba(22, 119, 255, 0.38);
}

/* 测试账号 */
.test-accounts {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px dashed #e5e6eb;
}
.test-title {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #86909c;
  font-size: 13px;
  margin-bottom: 12px;
}
.account-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.account-tag {
  cursor: pointer;
  transition: transform 0.15s;
}
.account-tag:hover {
  transform: translateY(-2px);
}

.copyright {
  margin-top: 24px;
  color: #86909c;
  font-size: 12px;
}

/* 响应式：小屏隐藏左侧 */
@media (max-width: 900px) {
  .login-left { display: none; }
  .login-right { flex: 1; }
}
</style>
