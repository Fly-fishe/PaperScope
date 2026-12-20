<template>
  <TopBar>
    <el-icon class="sep"><ArrowRight /></el-icon>
    <span class="project-name">{{ project?.name || '…' }}</span>
  </TopBar>
  <nav class="tabs">
    <router-link v-for="item in nav" :key="item.name" :to="{ name: item.name }" class="tab">
      <span class="module">{{ item.module }}</span>{{ item.label }}
    </router-link>
  </nav>
  <el-alert v-if="error" :title="error" type="error" show-icon style="margin: 16px" />
  <router-view v-else-if="project" v-slot="{ Component }">
    <component :is="Component" :project="project" @changed="load" />
  </router-view>
</template>

<script setup lang="ts">
import { provide, ref, watch } from 'vue'
import { ArrowRight } from '@element-plus/icons-vue'
import TopBar from '../components/TopBar.vue'
import { api, errorText } from '../api'

const props = defineProps<{ projectId: number }>()
const project = ref<any>(null)
const error = ref('')
const nav = [
  { name: 'library', label: '文献库', module: 'M1' },
  { name: 'search', label: '智能检索', module: 'M2' },
  { name: 'ask', label: '证据问答', module: 'M3' },
  { name: 'compare', label: '观点比较', module: 'M4' },
  { name: 'review', label: '综述与趋势', module: 'M5' },
  { name: 'stats', label: '项目统计', module: '' },
]

async function load() {
  error.value = ''
  try { project.value = await api.get(`/projects/${props.projectId}`) } catch (e) { error.value = errorText(e) }
}

provide('reloadProject', load)
watch(() => props.projectId, load, { immediate: true })
</script>

<style scoped>
.sep { color: var(--muted); }
.project-name { font-weight: 600; max-width: 32vw; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tabs { display: flex; gap: 4px; padding: 0 20px; background: var(--panel); border-bottom: 1px solid var(--line); overflow-x: auto; }
.tab { padding: 12px 14px; color: var(--muted); font-size: 14px; border-bottom: 2px solid transparent; white-space: nowrap; }
.tab.router-link-active { color: var(--accent); border-color: var(--accent); font-weight: 600; }
.module { font-size: 11px; margin-right: 6px; color: #9aa4b5; }
</style>
