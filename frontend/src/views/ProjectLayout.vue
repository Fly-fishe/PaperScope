<template>
  <div class="research-shell">
    <header class="research-header">
      <router-link class="brand" to="/"
        ><span class="brand-mark"
          ><el-icon><Reading /></el-icon></span
        ><b>PaperScope</b><small>RESEARCH</small></router-link
      >
      <span class="header-divider"></span><span class="project-label">{{ localizedProjectName(project) || t('科研工作区', 'Research workspace') }}</span>
      <button class="command-trigger" @click="openSearch">
        <el-icon><Search /></el-icon> {{ t('搜索文献、知识、命令', 'Search papers, knowledge, commands') }} <kbd>Ctrl K</kbd>
      </button>
      <div class="spacer"></div>
      <LocaleSwitch />
      <router-link class="header-link" to="/evaluation"
        ><el-icon><DataAnalysis /></el-icon> {{ t('实验评价', 'Evaluation') }}</router-link
      >
      <el-dropdown
        ><button class="account">
          <span>{{ session.user?.username?.slice(0, 1).toUpperCase() || 'U' }}</span
          >{{ session.user?.username }} <el-icon><ArrowDown /></el-icon></button
        ><template #dropdown
          ><el-dropdown-menu><el-dropdown-item @click="logout">{{ t('退出登录', 'Sign out') }}</el-dropdown-item></el-dropdown-menu></template
        ></el-dropdown
      >
    </header>
    <div class="research-body">
      <aside class="research-sidebar" :class="{ collapsed }">
        <div class="sidebar-top">
          <span v-if="!collapsed">{{ t('研究工作区', 'Research workspace') }}</span
          ><button
            class="icon-action"
            :aria-label="collapsed ? t('展开导航', 'Expand navigation') : t('收起导航', 'Collapse navigation')"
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
          <div><b>{{ t('本地研究空间', 'Local research space') }}</b><small>{{ t('证据 · 知识 · 探索', 'Evidence · Knowledge · Exploration') }}</small></div>
        </div>
      </aside>
      <main class="work-main">
        <div class="work-tabs" :aria-label="t('工作标签', 'Workspace tabs')">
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
    <el-dialog v-model="searchOpen" :title="t('搜索研究工作区', 'Search research workspace')" width="min(680px,94vw)" @opened="focusSearch">
      <el-input
        ref="searchInput"
        v-model="query"
        :placeholder="t('输入论文标题或 Wiki 名称', 'Enter a paper title or Wiki page name')"
        clearable
        @keyup.enter="firstResult"
      />
      <div class="command-list">
        <button v-for="x in results" :key="x.path" @click="navigate(x.path)">
          <el-icon><component :is="x.icon" /></el-icon><span>{{ x.title }}</span
          ><small>{{ x.kind }}</small>
        </button>
        <div v-if="!results.length" class="empty">{{ t('没有匹配的对象', 'No matching items') }}</div>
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
import { i18n, localizedProjectName, t } from '../i18n'
import LocaleSwitch from '../components/LocaleSwitch.vue'
const props = defineProps<{ projectId: number }>()
const route = useRoute(),
  router = useRouter()
const project = ref<any>(null),
  error = ref(''),
  collapsed = ref(localStorage.getItem('ps.sidebar') === '1')
const groups = computed(() => [
  {
    label: t('工作空间', 'Workspace'),
    items: [
      { name: 'overview', label: t('研究概览', 'Research overview'), icon: House },
      { name: 'library', label: t('文献库', 'Library'), icon: Collection },
      { name: 'wiki', label: t('Wiki 知识库', 'Wiki knowledge base'), icon: Notebook },
      { name: 'graph', label: t('知识图谱', 'Knowledge graph'), icon: Share },
    ],
  },
  {
    label: t('科研分析', 'Research analysis'),
    items: [
      { name: 'ask', label: t('证据问答', 'Evidence Q&A'), icon: ChatDotRound },
      { name: 'research', label: t('图谱研究助手', 'Graph research assistant'), icon: Connection },
      { name: 'search', label: t('智能检索', 'Smart search'), icon: Search },
      { name: 'compare', label: t('观点比较', 'Claim comparison'), icon: Histogram },
      { name: 'insights', label: t('研究洞察', 'Research insights'), icon: TrendCharts },
      { name: 'review', label: t('综述与趋势', 'Review & trends'), icon: TrendCharts },
      { name: 'stats', label: t('项目统计', 'Project statistics'), icon: DataAnalysis },
    ],
  },
])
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
function labelForRoute(name: unknown) {
  return (
    groups.value.flatMap((g) => g.items).find((x) => x.name === name)?.label ||
    (name === 'reader' ? t('阅读器', 'Reader') : t('研究工作区', 'Research workspace'))
  )
}
function labelForPath(path: string) {
  return labelForRoute(router.resolve(path).name)
}
function refreshTabLabels() {
  tabs.value = tabs.value.map((tab) => ({ ...tab, label: labelForPath(tab.path) }))
}
function updateTabs() {
  const label = labelForRoute(route.name)
  if (!tabs.value.some((tab) => tab.path === route.fullPath)) {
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
    ...groups.value.flatMap((g) =>
      g.items.map((x) => ({
        title: x.label,
        path: p + '/' + (x.name === 'research' ? 'research' : x.name),
        icon: x.icon,
        kind: t('导航', 'Navigation'),
      })),
    ),
    ...docs.value.map((d) => ({ title: d.title, path: p + '/reader/' + d.id, icon: Reading, kind: t('论文', 'Paper') })),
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
watch(() => i18n.locale, refreshTabLabels)
watch(tabs, () => localStorage.setItem(storageKey.value, JSON.stringify(tabs.value)), { deep: true })
watch(collapsed, (v) => localStorage.setItem('ps.sidebar', v ? '1' : '0'))
onMounted(() => window.addEventListener('keydown', shortcut))
onBeforeUnmount(() => window.removeEventListener('keydown', shortcut))
</script>
