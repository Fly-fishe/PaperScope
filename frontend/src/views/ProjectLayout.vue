<template>
  <div class="research-shell">
    <header class="research-header">
      <router-link class="brand" to="/"
        ><span class="brand-mark"
          ><el-icon><Reading /></el-icon></span
        ><b>PaperScope</b><small>RESEARCH</small></router-link
      >
      <span class="header-divider"></span><span class="project-label">{{ project?.name || '科研工作区' }}</span>
      <button class="command-trigger" @click="openSearch">
        <el-icon><Search /></el-icon> 搜索文献、知识、命令 <kbd>Ctrl K</kbd>
      </button>
      <div class="spacer"></div>
      <router-link class="header-link" to="/evaluation"
        ><el-icon><DataAnalysis /></el-icon> 实验评价</router-link
      >
      <el-dropdown
        ><button class="account">
          <span>{{ session.user?.username?.slice(0, 1).toUpperCase() || 'U' }}</span
          >{{ session.user?.username }} <el-icon><ArrowDown /></el-icon></button
        ><template #dropdown
          ><el-dropdown-menu><el-dropdown-item @click="logout">退出登录</el-dropdown-item></el-dropdown-menu></template
        ></el-dropdown
      >
    </header>
    <div class="research-body">
      <aside class="research-sidebar" :class="{ collapsed }">
        <div class="sidebar-top">
          <span v-if="!collapsed">研究工作区</span
          ><button
            class="icon-action"
            :aria-label="collapsed ? '展开导航' : '收起导航'"
            @click="collapsed = !collapsed"
          >
            <el-icon><Fold v-if="!collapsed" /><Expand v-else /></el-icon>
          </button>
        </div>
        <div v-for="group in groups" :key="group.label" class="nav-group">
          <div v-if="!collapsed" class="nav-caption">{{ group.label }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.name"
            class="research-nav tab"
            :title="item.label"
            :to="{ name: item.name, params: { projectId } }"
          >
            <el-icon><component :is="item.icon" /></el-icon><span v-if="!collapsed">{{ item.label }}</span>
          </router-link>
        </div>
        <div class="sidebar-bottom" v-if="!collapsed">
          <div class="online-dot"></div>
          <div><b>本地研究空间</b><small>证据 · 知识 · 探索</small></div>
        </div>
      </aside>
      <main class="work-main">
        <div class="work-tabs" aria-label="工作标签">
          <button
            v-for="tab in tabs"
            :key="tab.path"
            :class="{ active: route.fullPath === tab.path }"
            @click="router.push(tab.path)"
          >
            <span>{{ tab.label }}</span
            ><span v-if="tabs.length > 1" class="tab-close" @click.stop="closeTab(tab.path)">×</span>
          </button>
        </div>
        <el-alert v-if="error" :title="error" type="error" show-icon style="margin: 16px" />
        <router-view v-else-if="project" v-slot="{ Component }"
          ><component :is="Component" :project="project" @changed="load"
        /></router-view>
      </main>
    </div>
    <el-dialog v-model="searchOpen" title="搜索研究工作区" width="min(680px,94vw)" @opened="focusSearch">
      <el-input
        ref="searchInput"
        v-model="query"
        placeholder="输入论文标题或 Wiki 名称"
        clearable
        @keyup.enter="firstResult"
      />
      <div class="command-list">
        <button v-for="x in results" :key="x.path" @click="navigate(x.path)">
          <el-icon><component :is="x.icon" /></el-icon><span>{{ x.title }}</span
          ><small>{{ x.kind }}</small>
        </button>
        <div v-if="!results.length" class="empty">没有匹配的对象</div>
      </div>
    </el-dialog>
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, provide, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Reading,
  Search,
  DataAnalysis,
  ArrowDown,
  Fold,
  Expand,
  House,
  Collection,
  Share,
  Notebook,
  ChatDotRound,
  Connection,
  Histogram,
  TrendCharts,
} from '@element-plus/icons-vue'
import { api, errorText, session, setSession } from '../api'
const props = defineProps<{ projectId: number }>()
const route = useRoute(),
  router = useRouter()
const project = ref<any>(null),
  error = ref(''),
  collapsed = ref(localStorage.getItem('ps.sidebar') === '1')
const groups = [
  {
    label: '工作空间',
    items: [
      { name: 'overview', label: '研究概览', icon: House },
      { name: 'library', label: '文献库', icon: Collection },
      { name: 'wiki', label: 'Wiki 知识库', icon: Notebook },
      { name: 'graph', label: '知识图谱', icon: Share },
    ],
  },
  {
    label: '科研分析',
    items: [
      { name: 'ask', label: '证据问答', icon: ChatDotRound },
      { name: 'research', label: '图谱研究助手', icon: Connection },
      { name: 'search', label: '智能检索', icon: Search },
      { name: 'compare', label: '观点比较', icon: Histogram },
      { name: 'insights', label: '研究洞察', icon: TrendCharts },
      { name: 'review', label: '综述与趋势', icon: TrendCharts },
      { name: 'stats', label: '项目统计', icon: DataAnalysis },
    ],
  },
]
const searchOpen = ref(false),
  query = ref(''),
  searchInput = ref<any>(),
  docs = ref<any[]>([]),
  pages = ref<any[]>([])
const tabs = ref<{ path: string; label: string }[]>([])
const storageKey = computed(() => 'ps.tabs.' + props.projectId)
function loadTabs() {
  try {
    tabs.value = JSON.parse(localStorage.getItem(storageKey.value) || '[]')
  } catch {
    tabs.value = []
  }
}
function updateTabs() {
  const label =
    groups.flatMap((g) => g.items).find((x) => x.name === route.name)?.label ||
    (route.name === 'reader' ? '阅读器' : '研究工作区')
  if (!tabs.value.some((t) => t.path === route.fullPath)) {
    tabs.value.push({ path: route.fullPath, label })
    if (tabs.value.length > 9) tabs.value.shift()
  }
}
function closeTab(path: string) {
  tabs.value = tabs.value.filter((t) => t.path !== path)
  if (route.fullPath === path)
    router.push(tabs.value[tabs.value.length - 1]?.path || '/projects/' + props.projectId + '/overview')
}
async function load() {
  error.value = ''
  try {
    project.value = await api.get('/projects/' + props.projectId)
  } catch (e) {
    error.value = errorText(e)
  }
}
async function openSearch() {
  query.value = ''
  searchOpen.value = true
  try {
    ;[docs.value, pages.value] = await Promise.all([
      api.get('/projects/' + props.projectId + '/documents'),
      api.get('/projects/' + props.projectId + '/wiki/pages'),
    ])
  } catch (e) {
    error.value = errorText(e)
  }
}
const results = computed(() => {
  const p = '/projects/' + props.projectId
  const rows = [
    ...groups.flatMap((g) =>
      g.items.map((x) => ({
        title: x.label,
        path: p + '/' + (x.name === 'research' ? 'research' : x.name),
        icon: x.icon,
        kind: '导航',
      })),
    ),
    ...docs.value.map((d) => ({ title: d.title, path: p + '/reader/' + d.id, icon: Reading, kind: '论文' })),
    ...pages.value.map((w) => ({ title: w.title, path: p + '/wiki/' + w.id, icon: Notebook, kind: 'Wiki' })),
  ]
  return rows.filter((x) => x.title.toLowerCase().includes(query.value.toLowerCase())).slice(0, 12)
})
function navigate(path: string) {
  searchOpen.value = false
  router.push(path)
}
function firstResult() {
  if (results.value[0]) navigate(results.value[0].path)
}
function focusSearch() {
  searchInput.value?.focus()
}
function shortcut(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    openSearch()
  }
}
async function logout() {
  try {
    await api.post('/auth/logout')
  } finally {
    setSession(null, null)
    router.push('/login')
  }
}
provide('reloadProject', load)
watch(
  () => props.projectId,
  () => {
    loadTabs()
    load()
    updateTabs()
  },
  { immediate: true },
)
watch(() => route.fullPath, updateTabs)
watch(tabs, () => localStorage.setItem(storageKey.value, JSON.stringify(tabs.value)), { deep: true })
watch(collapsed, (v) => localStorage.setItem('ps.sidebar', v ? '1' : '0'))
onMounted(() => window.addEventListener('keydown', shortcut))
onBeforeUnmount(() => window.removeEventListener('keydown', shortcut))
</script>
