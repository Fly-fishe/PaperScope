<template>
  <div class="page wiki-page">
    <div class="view-heading">
      <div>
        <div class="eyebrow">CONNECTED KNOWLEDGE</div>
        <h1>Wiki 知识库</h1>
        <p>将阅读、研究笔记和论文关系沉淀为可持续更新的知识。</p>
      </div>
      <div class="row">
        <el-button @click="lint">检查链接</el-button
        ><el-button @click="exportVault"
          ><el-icon><Download /></el-icon> Obsidian 导出</el-button
        ><el-button v-if="canEdit" type="primary" @click="createOpen = true"
          ><el-icon><Plus /></el-icon> 新建页面</el-button
        >
      </div>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div class="wiki-workbench">
      <aside class="wiki-tree">
        <div class="filter-heading">
          <b>知识目录</b><span class="mini-label">{{ pages.length }}</span>
        </div>
        <el-input v-model="query" placeholder="搜索知识页面" size="small" clearable />
        <div v-for="group in groups" :key="group.id" class="wiki-group">
          <button class="wiki-group-title" @click="toggle(group.id)">
            <span>{{ closed.includes(group.id) ? '▸' : '▾' }}</span
            ><span class="legend-dot" :style="{ background: group.color }" />{{ group.label }}
            <small>{{ group.list.length }}</small></button
          ><template v-if="!closed.includes(group.id)"
            ><button
              v-for="w in group.list"
              :key="w.id"
              class="wiki-link-row"
              :class="{ active: page?.id === w.id }"
              @click="open(w.id)"
            >
              <el-icon><Document /></el-icon><span>{{ w.title }}</span>
            </button></template
          >
        </div>
        <div v-if="!pages.length" class="empty">暂无知识页，导入文献或新建页面。</div>
      </aside>
      <section class="wiki-main">
        <template v-if="page"
          ><div class="wiki-topbar">
            <span class="type-pill">{{ kindLabel(page.kind) }}</span
            ><span class="subtle">修订 {{ page.revision }}</span>
            <div class="spacer" />
            <button :class="{ active: !editing }" @click="editing = false">阅读</button
            ><button v-if="canEdit" :class="{ active: editing }" @click="editing = true">编辑</button
            ><button @click="history">历史</button
            ><el-button v-if="editing" type="primary" size="small" :loading="saving" @click="save">保存</el-button>
          </div>
          <div v-if="editing" class="wiki-editor">
            <el-input v-model="draftTitle" placeholder="页面标题" size="large" />
            <div class="wiki-tools">
              <span>插入 Wiki 链接</span
              ><el-select
                v-model="linkId"
                filterable
                clearable
                placeholder="选择目标页面"
                size="small"
                style="width: 230px"
                ><el-option
                  v-for="p in pages.filter((p) => p.id !== page.id)"
                  :key="p.id"
                  :label="p.title"
                  :value="p.id" /></el-select
              ><el-button size="small" :disabled="!linkId" @click="insertLink">插入 [[链接]]</el-button
              ><span class="subtle">{{ dirty ? '存在未保存修改' : '已保存' }}</span>
            </div>
            <textarea
              ref="editor"
              class="markdown-editor"
              v-model="draft"
              placeholder="Markdown 内容，支持 [[页面名称]]"
            ></textarea>
            <div class="subtle">支持 Markdown、内部链接及代码块。通过 Ctrl+S 保存。</div>
          </div>
          <article v-else class="wiki-document">
            <div class="wiki-kicker">
              <el-icon><Notebook /></el-icon> {{ kindLabel(page.kind) }} · {{ page.updated_at }}
            </div>
            <h1>{{ page.title }}</h1>
            <div class="wiki-meta">
              <span>版本 {{ page.revision }}</span
              ><span>{{ page.backlinks.length }} 条反向链接</span
              ><button
                v-if="page.document_id"
                class="text-action"
                @click="router.push(base + '/reader/' + page.document_id)"
              >
                阅读原论文 ↗
              </button>
            </div>
            <el-alert v-if="page?.evidence_dependencies?.some((d:any)=>d.status==='stale')" title="本页面包含已失效的原文证据。检索已排除对应证据，请复核原文或修订 Wiki。" type="warning" :closable="false" show-icon style="margin-bottom:12px"/>
            <div class="markdown wiki-markdown" v-html="html" @click="handleLink"></div>
            <div class="wiki-source">
              <b>知识联动</b>
              <p>链接到本页的论文和概念可以在图谱中继续探索。</p>
              <el-button @click="router.push(base + '/graph?focus=' + page.node_id)">在知识图谱中查看 ↗</el-button><el-button @click="router.push({path:base+'/search',query:{q:page.title}})">检索相关论文 ↗</el-button>
            </div>
          </article>
        </template>
        <div v-else class="empty wiki-empty">
          <el-icon><Notebook /></el-icon>
          <h2>选择知识页面开始阅读</h2>
          <p>每篇已导入论文都有基础 Wiki 页。</p>
        </div>
      </section>
      <aside class="wiki-inspector">
        <div class="filter-heading">
          <b>局部知识网络</b
          ><button v-if="page" class="text-action" @click="router.push(base + '/graph?focus=' + page.node_id)">
            全图 ↗
          </button>
        </div>
        <div class="wiki-mini">
          <GraphCanvas
            v-if="localGraph.nodes.length"
            :nodes="localGraph.nodes"
            :edges="localGraph.edges"
            :selected="page ? [page.node_id] : []"
            mini
            @node="openNode"
            @focus="openNode"
          />
          <div v-else class="empty graph-empty">暂无关联网络</div>
        </div>
        <div class="filter-label">
          反向链接 <span>{{ page?.backlinks.length || 0 }}</span>
        </div>
        <button v-for="b in page?.backlinks || []" :key="b.id" class="link-card" @click="open(b.id)">
          <el-icon><Connection /></el-icon><span>{{ b.title }}</span
          ><b>↗</b>
        </button>
        <div v-if="page && !page.backlinks.length" class="muted-box">尚无其他页面关联此页。</div>
        <div class="filter-label">
          出站链接 <span>{{ page?.links.length || 0 }}</span>
        </div>
        <button
          v-for="l in page?.links || []"
          :key="l.label"
          class="link-card"
          @click="l.target_page_id ? open(l.target_page_id) : undefined"
          :disabled="!l.target_page_id"
        >
          <el-icon><Document /></el-icon><span>{{ l.title || l.label }}</span
          ><small>{{ l.target_page_id ? '↗' : '未解析' }}</small>
        </button>
        <div class="filter-label">相关对象</div>
        <button v-for="n in related" :key="n.id" class="link-card" @click="open(n.wiki_id)">
          <span class="legend-dot" :style="{ background: color(n.kind) }" /><span>{{ n.title }}</span
          ><b>↗</b>
        </button>
      </aside>
    </div>
    <el-dialog v-model="createOpen" title="新建知识页面" width="min(480px,95vw)"
      ><el-form label-position="top"
        ><el-form-item label="名称"><el-input v-model="form.title" /></el-form-item
        ><el-form-item label="页面类型"
          ><el-select v-model="form.kind"
            ><el-option
              v-for="k in kinds.filter((x) => x.id !== 'paper')"
              :key="k.id"
              :value="k.id"
              :label="k.label" /></el-select></el-form-item
        ><el-form-item label="初始内容"
          ><el-input v-model="form.description" type="textarea" :rows="4" /></el-form-item></el-form
      ><template #footer
        ><el-button @click="createOpen = false">取消</el-button
        ><el-button type="primary" @click="create" :disabled="!form.title.trim()">创建页面</el-button></template
      ></el-dialog
    >
    <el-dialog v-model="lintOpen" title="Wiki 一致性检查" width="min(680px,95vw)"
      ><h3>未解析链接</h3>
      <div v-if="!lintResult.unresolved_links?.length" class="muted-box">没有未解析链接。</div>
      <button
        v-for="l in lintResult.unresolved_links"
        :key="l.page_id + '-' + l.label"
        class="link-card"
        @click="lintOpen = false; open(l.page_id)"
      >
        {{ l.title }} → {{ l.label }}
      </button>
      <h3>孤立页面</h3>
      <p class="subtle">没有连接的页面可能属于独立知识或待整理内容。</p>
      <button
        v-for="l in lintResult.isolated_pages"
        :key="l.page_id"
        class="link-card"
        @click="lintOpen = false; open(l.page_id)"
      >
        {{ l.title }}
      </button></el-dialog
    ><el-dialog v-model="historyOpen" title="Wiki 版本历史" width="min(760px,95vw)"
      ><div class="history-list">
        <div v-for="v in revisions" :key="v.revision" class="revision-card">
          <div class="row">
            <b>修订 {{ v.revision }}</b
            ><small>{{ v.created_at }} · {{ v.reason }}</small>
            <div class="spacer" />
            <el-button v-if="canEdit && v.revision !== page?.revision" size="small" @click="restore(v)"
              >恢复为新修订</el-button
            >
          </div>
          <pre>{{ v.markdown }}</pre>
        </div>
      </div></el-dialog
    >
  </div>
</template>
<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Document, Download, Plus, Notebook, Connection } from '@element-plus/icons-vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { api, errorText, download } from '../api'
import GraphCanvas from '../components/GraphCanvas.vue'
const props = defineProps<{ project: any }>(),
  router = useRouter(),
  route = useRoute(),
  base = computed(() => '/projects/' + props.project.id),
  canEdit = computed(() => props.project.my_role !== 'viewer')
const kinds = [
  { id: 'paper', label: '论文', color: '#6da7ff' },
  { id: 'topic', label: '研究主题', color: '#40d9b2' },
  { id: 'method', label: '方法', color: '#c3a0ff' },
  { id: 'dataset', label: '数据集', color: '#50c9db' },
  { id: 'claim', label: '科学主张', color: '#ffb65d' },
  { id: 'metric', label: '指标', color: '#e2c77e' },
  { id: 'note', label: '研究笔记', color: '#f2a0bc' },
]
const pages = ref<any[]>([]),
  page = ref<any>(null),
  localGraph = ref<any>({ nodes: [], edges: [] }),
  query = ref(''),
  closed = ref<string[]>([]),
  editing = ref(false),
  draft = ref(''),
  draftTitle = ref(''),
  editor = ref<HTMLTextAreaElement>(),
  linkId = ref<number | null>(null),
  saving = ref(false),
  error = ref(''),
  createOpen = ref(false),
  historyOpen = ref(false),
  revisions = ref<any[]>([]),
  form = reactive({ title: '', kind: 'topic', description: '' })
const lintOpen = ref(false),
  lintResult = ref<any>({})
async function lint() {
  try {
    lintResult.value = await api.get(base.value + '/wiki/lint')
    lintOpen.value = true
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
const groups = computed(() =>
  kinds
    .map((k) => ({
      ...k,
      list: pages.value.filter((p) => p.kind === k.id && p.title.toLowerCase().includes(query.value.toLowerCase())),
    }))
    .filter((g) => g.list.length),
)
const related = computed(() => localGraph.value.nodes.filter((n: any) => n.id !== page.value?.node_id).slice(0, 15))
const dirty = computed(
  () => editing.value && (draft.value !== page.value?.markdown || draftTitle.value !== page.value?.title),
)
const html = computed(() => {
  if (!page.value) return ''
  let md = page.value.markdown.replace(/^# [^\n]+\n?/, '')
  md = md.replace(/\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]/g, (_m: string, label: string, alias: string) => {
    const l = page.value.links.find((x: any) => x.label === label.trim())
    const caption = (alias || label).replace(/[\[\]]/g, '')
    return l?.target_page_id
      ? '[' + caption + '](' + base.value + '/wiki/' + l.target_page_id + ')'
      : '**' + caption + '**'
  })
  return DOMPurify.sanitize(marked.parse(md) as string)
})
function kindLabel(k: string) {
  return kinds.find((x) => x.id === k)?.label || k
}
function color(k: string) {
  return kinds.find((x) => x.id === k)?.color || '#9caabc'
}
function toggle(k: string) {
  closed.value = closed.value.includes(k) ? closed.value.filter((x) => x !== k) : [...closed.value, k]
}
async function refresh() {
  pages.value = await api.get(base.value + '/wiki/pages')
}
async function load(id: number) {
  error.value = ''
  try {
    const data = await api.get(base.value + '/wiki/pages/' + id)
    page.value = data
    draft.value = data.markdown
    draftTitle.value = data.title
    editing.value = false
    localGraph.value = await api.get(base.value + '/graph?seed=' + data.node_id + '&hops=1&limit=70')
  } catch (e) {
    error.value = errorText(e)
  }
}
async function open(id: number) {
  if (!id) return
  if (dirty.value) {
    try {
      await ElMessageBox.confirm('此页面有未保存修改，继续切换？', '未保存内容')
    } catch {
      return
    }
  }
  if (Number(route.params.pageId) === id) await load(id)
  else await router.push(base.value + '/wiki/' + id)
}
function openNode(id: number) {
  const n = localGraph.value.nodes.find((n: any) => n.id === id)
  if (n?.wiki_id) open(n.wiki_id)
}
function handleLink(e: MouseEvent) {
  const a = (e.target as HTMLElement).closest('a')
  if (a) {
    const href = a.getAttribute('href') || ''
    if (href.startsWith(base.value + '/wiki/')) {
      e.preventDefault()
      open(Number(href.split('/').pop()))
    } else if (/^https?:/.test(href)) {
      a.setAttribute('target', '_blank')
      a.setAttribute('rel', 'noopener noreferrer')
    }
  }
}
function insertLink() {
  const target = pages.value.find((p) => p.id === linkId.value)
  if (!target) return
  const text = '[[' + target.id + '|' + target.title + ']]'
  const pos = editor.value?.selectionStart ?? draft.value.length
  draft.value = draft.value.slice(0, pos) + text + draft.value.slice(pos)
  linkId.value = null
  editor.value?.focus()
}
async function save() {
  if (!page.value || !draftTitle.value.trim()) return
  saving.value = true
  try {
    page.value = await api.patch(base.value + '/wiki/pages/' + page.value.id, {
      title: draftTitle.value,
      markdown: draft.value,
      base_revision: page.value.revision,
    })
    draft.value = page.value.markdown
    draftTitle.value = page.value.title
    await refresh()
    localGraph.value = await api.get(base.value + '/graph?seed=' + page.value.node_id + '&limit=70')
    ElMessage.success('Wiki 已保存')
  } catch (e) {
    ElMessage.error(errorText(e))
  } finally {
    saving.value = false
  }
}
async function create() {
  try {
    const w = await api.post(base.value + '/wiki/pages', form)
    createOpen.value = false
    form.title = ''
    form.description = ''
    await refresh()
    await open(w.id)
    await load(w.id)
    editing.value = true
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function history() {
  try {
    revisions.value = await api.get(base.value + '/wiki/pages/' + page.value.id + '/revisions')
    historyOpen.value = true
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function restore(v: any) {
  try {
    page.value = await api.patch(base.value + '/wiki/pages/' + page.value.id, {
      title: v.title,
      markdown: v.markdown,
      base_revision: page.value.revision,
    })
    draft.value = page.value.markdown
    draftTitle.value = page.value.title
    historyOpen.value = false
    await refresh()
    await load(page.value.id)
    ElMessage.success('已恢复为新修订')
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function exportVault() {
  try {
    download('PaperScope-Vault.zip', await api.blob(base.value + '/wiki/export'), 'application/zip')
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
function shortcut(e: KeyboardEvent) {
  if (editing.value && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
    e.preventDefault()
    save()
  }
}
onMounted(async () => {
  window.addEventListener('keydown', shortcut)
  try {
    await refresh()
    if (route.params.pageId) await load(Number(route.params.pageId))
    else if (pages.value.length) router.replace(base.value + '/wiki/' + pages.value[0].id)
  } catch (e) {
    error.value = errorText(e)
  }
})
watch(
  () => route.params.pageId,
  (id) => {
    if (id) load(Number(id))
  },
)
onBeforeUnmount(() => window.removeEventListener('keydown', shortcut))
</script>
