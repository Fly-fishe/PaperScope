<template>
  <header class="topbar">
    <router-link to="/" class="brand">
      <span class="logo">PS</span>
      <span class="name">{{ t('PaperScope · 科研工作台', 'PaperScope · Research workbench') }}</span>
    </router-link>
    <slot />
    <div class="spacer" />
    <LocaleSwitch />
    <button v-if="isEvaluation" type="button" class="link back" @click="goBack">← <span class="back-long">{{ t('返回工作台', 'Back to workspace') }}</span><span class="back-short">{{ t('返回', 'Back') }}</span></button>
    <router-link v-else to="/evaluation" class="link">{{ t('实验评价', 'Evaluation') }}</router-link>
    <el-dropdown v-if="session.user" trigger="click" @command="onCommand">
      <span class="user">{{ session.user.username }}<el-icon><ArrowDown /></el-icon></span>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item disabled>{{ session.user.email }}</el-dropdown-item>
          <el-dropdown-item command="logout" divided>{{ t('退出登录', 'Sign out') }}</el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>
  </header>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ArrowDown } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { api, session, setSession } from '../api'
import { t } from '../i18n'
import LocaleSwitch from './LocaleSwitch.vue'

const router = useRouter()
const route = useRoute()
const isEvaluation = computed(() => route.name === 'evaluation')

function goBack() {
  if (window.history.state?.back) router.back()
  else router.push('/')
}

async function onCommand(command: string) {
  if (command !== 'logout') return
  try { await api.post('/auth/logout') } catch { /* already signed out */ }
  setSession(null, null)
  router.push('/login')
}
</script>

<style scoped>
.topbar { height: 56px; background: var(--panel); border-bottom: 1px solid var(--line); display: flex; align-items: center;
  gap: 16px; padding: 0 20px; position: sticky; top: 0; z-index: 20; }
.brand { display: flex; align-items: center; gap: 8px; color: var(--ink); font-weight: 650; }
.logo { width: 28px; height: 28px; border-radius: 7px; background: var(--accent); color: #fff; display: grid; place-items: center; font-size: 14px; }
.link { color: var(--muted); font-size: 14px; }
.link.back { border: 0; background: transparent; padding: 0; cursor: pointer; font: inherit; font-size: 14px; white-space: nowrap; }
.link.back:hover { color: var(--ink); }
.back-short { display: none; }
.user { cursor: pointer; display: flex; align-items: center; gap: 4px; font-size: 14px; }
@media (max-width: 640px) { .name, .link:not(.back) { display: none; } .topbar { padding: 0 12px; gap: 10px; } .back-long { display: none; } .back-short { display: inline; } }
</style>
