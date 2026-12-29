<template>
  <div class="login">
    <LocaleSwitch class="login-locale" />
    <div class="intro">
      <div class="login-brand"><span>PS</span> PaperScope <small>2.0</small></div><h1>{{ t('让科研知识', 'Let research knowledge') }}<br/>{{ t('从文献中生长。', 'grow from literature.') }}</h1>
      <p>{{ t('从论文阅读到知识探索，在一个研究空间内管理文献、构建 Wiki、关联证据和分析研究方向。', 'From paper reading to knowledge discovery, manage literature, build a Wiki, link evidence, and analyze research directions in one workspace.') }}</p>
      <ul>
        <li>{{ t('交互式知识图谱与 Wiki 双向链接', 'Interactive knowledge graph with Wiki backlinks') }}</li>
        <li>{{ t('沉浸式阅读与可追溯原文证据', 'Immersive reading with traceable source evidence') }}</li>
        <li>{{ t('多篇论文比较与图增强检索', 'Multi-paper comparison and graph-enhanced retrieval') }}</li>
      </ul>
    </div>
    <div class="panel card">
      <el-tabs v-model="tab">
        <el-tab-pane :label="t('登录', 'Sign in')" name="login" />
        <el-tab-pane :label="t('注册', 'Sign up')" name="register" />
      </el-tabs>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item v-if="tab === 'register'" :label="t('用户名', 'Username')">
          <el-input v-model="form.username" autocomplete="username" />
        </el-form-item>
        <el-form-item :label="t('邮箱', 'Email')">
          <el-input v-model="form.email" autocomplete="email" />
        </el-form-item>
        <el-form-item :label="t('密码', 'Password')">
          <el-input v-model="form.password" type="password" show-password
                    :autocomplete="tab === 'login' ? 'current-password' : 'new-password'" />
        </el-form-item>
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" style="margin-bottom: 12px" />
        <el-button type="primary" native-type="submit" :loading="busy" style="width: 100%">
          {{ tab === 'login' ? t('登录', 'Sign in') : t('注册并登录', 'Sign up and sign in') }}
        </el-button>
      </el-form>
      <el-divider v-if="demo">{{ t('或', 'or') }}</el-divider>
      <el-button v-if="demo" style="width: 100%" :loading="busy" @click="demoLogin">{{ t('使用演示账号登录', 'Sign in with demo account') }}</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorText, setSession } from '../api'
import { t } from '../i18n'
import LocaleSwitch from '../components/LocaleSwitch.vue'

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
.login { position: relative; min-height: 100vh; display: grid; grid-template-columns: 1.2fr 1fr; gap: 48px; align-items: center;
  padding: 48px max(24px, 8vw); background: radial-gradient(ellipse at 5% 15%, #d9edec 0%, #edf5f5 33%, #f7fafb 80%); }
.login-locale { position: absolute; top: 18px; right: 22px; z-index: 5; }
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
