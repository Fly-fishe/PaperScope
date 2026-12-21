<template>
  <div class="login">
    <div class="intro">
      <div class="login-brand"><span>PS</span> PaperScope <small>2.0</small></div><h1>让科研知识<br/>从文献中生长。</h1>
      <p>从论文阅读到知识探索，在一个研究空间内管理文献、构建 Wiki、关联证据和分析研究方向。</p>
      <ul>
        <li>交互式知识图谱与 Wiki 双向链接</li>
        <li>沉浸式阅读与可追溯原文证据</li>
        <li>多篇论文比较与图增强检索</li>
      </ul>
    </div>
    <div class="panel card">
      <el-tabs v-model="tab">
        <el-tab-pane label="登录" name="login" />
        <el-tab-pane label="注册" name="register" />
      </el-tabs>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item v-if="tab === 'register'" label="用户名">
          <el-input v-model="form.username" autocomplete="username" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="form.email" autocomplete="email" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password
                    :autocomplete="tab === 'login' ? 'current-password' : 'new-password'" />
        </el-form-item>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" style="margin-bottom: 12px" />
        <el-button type="primary" native-type="submit" :loading="busy" style="width: 100%">
          {{ tab === 'login' ? '登录' : '注册并登录' }}
        </el-button>
      </el-form>
      <el-divider v-if="demo">或</el-divider>
      <el-button v-if="demo" style="width: 100%" :loading="busy" @click="demoLogin">使用演示账号登录</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorText, setSession } from '../api'

const router = useRouter()
const route = useRoute()
const tab = ref<'login' | 'register'>('login')
const form = reactive({ username: '', email: '', password: '' })
const busy = ref(false)
const error = ref('')
const demo = ref<{ email: string; password: string } | null>(null)

onMounted(async () => {
  try {
    const found = await api.get('/auth/demo')
    demo.value = found.email ? found : null
  } catch { demo.value = null }
})

async function finish(path: string, body: Record<string, string>) {
  busy.value = true
  error.value = ''
  try {
    const result = await api.post(path, body)
    setSession(result.token, result.user)
    router.replace((route.query.next as string) || '/')
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}

function submit() {
  if (tab.value === 'login') finish('/auth/login', { email: form.email, password: form.password })
  else finish('/auth/register', { ...form })
}

function demoLogin() {
  if (demo.value) finish('/auth/login', demo.value)
}
</script>

<style scoped>
.login { min-height: 100vh; display: grid; grid-template-columns: 1.2fr 1fr; gap: 48px; align-items: center;
  padding: 48px max(24px, 8vw); background: radial-gradient(ellipse at 5% 15%, #d9edec 0%, #edf5f5 33%, #f7fafb 80%); }
.login-brand{display:flex;gap:10px;align-items:center;font-size:22px;font-weight:750;color:#20596d;margin-bottom:35px}.login-brand span{background:#236a80;color:#fff;border-radius:11px;padding:10px;font-size:17px}.login-brand small{font-size:12px;letter-spacing:1px;color:#6d999d}.intro h1 { font-size: 50px;letter-spacing:-1.5px;color:#173f50; line-height: 1.3; margin: 0 0 16px; }
.intro p { color: var(--muted); font-size: 16px; line-height: 1.7; max-width: 560px; }
.intro ul { padding-left: 18px; color: var(--ink); line-height: 2; }
.card { max-width: 400px; width: 100%; justify-self: center; padding: 24px; box-shadow: 0 10px 30px rgba(30, 50, 120, .08); }
@media (max-width: 860px) {
  .login { grid-template-columns: 1fr; padding: 24px 16px; gap: 20px; }
  .intro h1 { font-size: 22px; }
  .intro ul { display: none; }
}
</style>
