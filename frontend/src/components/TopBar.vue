<template>
  <header class="topbar">
    <router-link to="/" class="brand">
      <span class="logo">PS</span>
      <span class="name">PaperScope · 科研工作台</span>
    </router-link>
    <slot />
    <div class="spacer" />
    <router-link to="/evaluation" class="link">实验评价</router-link>
    <el-dropdown v-if="session.user" trigger="click" @command="onCommand">
      <span class="user">{{ session.user.username }}<el-icon><ArrowDown /></el-icon></span>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item disabled>{{ session.user.email }}</el-dropdown-item>
          <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>
  </header>
</template>

<script setup lang="ts">
import { ArrowDown } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import { api, session, setSession } from '../api'

const router = useRouter()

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
.user { cursor: pointer; display: flex; align-items: center; gap: 4px; font-size: 14px; }
@media (max-width: 640px) { .name, .link { display: none; } .topbar { padding: 0 12px; gap: 10px; } }
</style>
