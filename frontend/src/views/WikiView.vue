<template>
  <div class="page wiki-page">
    <div class="view-heading">
      <div>
        <div class="eyebrow">CONNECTED KNOWLEDGE</div>
        <h1>{{ t('Wiki 知识库', 'Wiki Knowledge Base') }}</h1>
        <p>{{ t('将阅读、研究笔记和论文关系沉淀为可持续更新的知识。', 'Turn reading notes, research notes and paper relations into living knowledge.') }}</p>
      </div>
      <div class="row">
        <el-button @click="lint">{{ t('检查链接', 'Check links') }}</el-button
        ><el-button @click="exportVault"
          ><el-icon><Download /></el-icon> {{ t('Obsidian 导出', 'Export to Obsidian') }}</el-button
        ><el-button v-if="canEdit" type="primary" @click="createOpen = true"
          ><el-icon><Plus /></el-icon> {{ t('新建页面', 'New page') }}</el-button
        >
      </div>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div class="wiki-workbench">
      <aside class="wiki-tree">
        <div class="filter-heading">
          <b>{{ t('知识目录', 'Knowledge index') }}</b><span class="mini-label">{{ pages.length }}</span>
        </div>
        <el-input v-model="query" :placeholder="t('搜索知识页面', 'Search Wiki pages')" size="small" clearable />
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
        <div v-if="!pages.length" class="empty">{{ t('暂无知识页，导入文献或新建页面。', 'No Wiki pages yet. Import papers or create a page.') }}</div>
      </aside>
      <section class="wiki-main">
        <template v-if="page"
          ><div class="wiki-topbar">
            <span class="type-pill">{{ kindLabel(page.kind) }}</span
            ><span class="subtle">{{ t('修订 {n}', 'Revision {n}', { n: page.revision }) }}</span>
            <div class="spacer" />
            <button :class="{ active: !editing }" @click="editing = false">{{ t('阅读', 'Read') }}</button
            ><button v-if="canEdit" :class="{ active: editing }" @click="editing = true">{{ t('编辑', 'Edit') }}</button
            ><button @click="history">{{ t('历史', 'History') }}</button
            ><el-button v-if="editing" type="primary" size="small" :loading="saving" @click="save">{{ t('保存', 'Save') }}</el-button>
          </div>
          <div v-if="editing" class="wiki-editor">
            <el-input v-model="draftTitle" :placeholder="t('页面标题', 'Page title')" size="large" />
            <div class="wiki-tools">
              <span>{{ t('插入 Wiki 链接', 'Insert Wiki link') }}</span
              ><el-select
                v-model="linkId"
                filterable
                clearable
                :placeholder="t('选择目标页面', 'Choose a target page')"
                size="small"
                style="width: 230px"
                ><el-option
                  v-for="p in pages.filter((p) => p.id !== page.id)"
                  :key="p.id"
                  :label="p.title"
                  :value="p.id" /></el-select
              ><el-button size="small" :disabled="!linkId" @click="insertLink">{{ t('插入 [[链接]]', 'Insert [[link]]') }}</el-button
              ><span class="subtle">{{ dirty ? t('存在未保存修改', 'Unsaved changes') : t('已保存', 'Saved') }}</span>
            </div>
            <textarea
              ref="editor"
              class="markdown-editor"
              v-model="draft"
              :placeholder="t('Markdown 内容，支持 [[页面名称]]', 'Markdown content; supports [[Page name]]')"
            ></textarea>
            <div class="subtle">{{ t('支持 Markdown、内部链接及代码块。通过 Ctrl+S 保存。', 'Supports Markdown, internal links and code blocks. Press Ctrl+S to save.') }}</div>
          </div>
          <article v-else class="wiki-document">
            <div class="wiki-kicker">
              <el-icon><Notebook /></el-icon> {{ kindLabel(page.kind) }} · {{ page.updated_at }}
            </div>
            <h1>{{ page.title }}</h1>
            <div class="wiki-meta">
              <span>{{ t('版本 {n}', 'Version {n}', { n: page.revision }) }}</span
              ><span>{{ t('{n} 条反向链接', '{n} backlinks', { n: page.backlinks.length }) }}</span
              ><button
                v-if="page.document_id"
                class="text-action"
                @click="router.push(base + '/reader/' + page.document_id)"
              >
                {{ t('阅读原论文 ↗', 'Read source paper ↗') }}
              </button>
            </div>
            <el-alert v-if="page?.evidence_dependencies?.some((d:any)=>d.status==='stale')" :title="t('本页面包含已失效的原文证据。检索已排除对应证据，请复核原文或修订 Wiki。', 'This page contains stale source evidence. Retrieval has excluded it; verify the source or revise the Wiki.')" type="warning" :closable="false" show-icon style="margin-bottom:12px"/>
            <div class="markdown wiki-markdown" v-html="html" @click="handleLink"></div>
            <div class="wiki-source">
              <b>{{ t('知识联动', 'Knowledge connections') }}</b>
              <p>{{ t('链接到本页的论文和概念可以在图谱中继续探索。', 'Papers and concepts linked to this page can be explored further in the graph.') }}</p>
              <el-button @click="router.push(base + '/graph?focus=' + page.node_id)">{{ t('在知识图谱中查看 ↗', 'View in knowledge graph ↗') }}</el-button><el-button @click="router.push({path:base+'/search',query:{q:page.title}})">{{ t('检索相关论文 ↗', 'Search related papers ↗') }}</el-button>
            </div>
          </article>
        </template>
        <div v-else class="empty wiki-empty">
          <el-icon><Notebook /></el-icon>
          <h2>{{ t('选择知识页面开始阅读', 'Select a Wiki page to start reading') }}</h2>
          <p>{{ t('每篇已导入论文都有基础 Wiki 页。', 'Every imported paper has a base Wiki page.') }}</p>
        </div>
      </section>
      <aside class="wiki-inspector">
        <div class="filter-heading">
          <b>{{ t('局部知识网络', 'Local knowledge network') }}</b
          ><button v-if="page" class="text-action" @click="router.push(base + '/graph?focus=' + page.node_id)">
            {{ t('全图 ↗', 'Full graph ↗') }}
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
          <div v-else class="empty graph-empty">{{ t('暂无关联网络', 'No connected network yet') }}</div>
        </div>
        <div class="filter-label">
          {{ t('反向链接', 'Backlinks') }} <span>{{ page?.backlinks.length || 0 }}</span>
        </div>
        <button v-for="b in page?.backlinks || []" :key="b.id" class="link-card" @click="open(b.id)">
          <el-icon><Connection /></el-icon><span>{{ b.title }}</span
          ><b>↗</b>
        </button>
        <div v-if="page && !page.backlinks.length" class="muted-box">{{ t('尚无其他页面关联此页。', 'No other pages link to this page yet.') }}</div>
        <div class="filter-label">
          {{ t('出站链接', 'Outgoing links') }} <span>{{ page?.links.length || 0 }}</span>
        </div>
        <button
          v-for="l in page?.links || []"
          :key="l.label"
          class="link-card"
          @click="l.target_page_id ? open(l.target_page_id) : undefined"
          :disabled="!l.target_page_id"
        >
          <el-icon><Document /></el-icon><span>{{ l.title || l.label }}</span
          ><small>{{ l.target_page_id ? '↗' : t('未解析', 'Unresolved') }}</small>
        </button>
        <div class="filter-label">{{ t('相关对象', 'Related objects') }}</div>
        <button v-for="n in related" :key="n.id" class="link-card" @click="open(n.wiki_id)">
          <span class="legend-dot" :style="{ background: color(n.kind) }" /><span>{{ n.title }}</span
          ><b>↗</b>
        </button>
      </aside>
    </div>
    <el-dialog v-model="createOpen" :title="t('新建知识页面', 'New knowledge page')" width="min(480px,95vw)"
      ><el-form label-position="top"
        ><el-form-item :label="t('名称', 'Name')"><el-input v-model="form.title" /></el-form-item
        ><el-form-item :label="t('页面类型', 'Page type')"
          ><el-select v-model="form.kind"
            ><el-option
              v-for="k in kinds.filter((x) => x.id !== 'paper')"
              :key="k.id"
              :value="k.id"
              :label="k.label" /></el-select></el-form-item
        ><el-form-item :label="t('初始内容', 'Initial content')"
          ><el-input v-model="form.description" type="textarea" :rows="4" /></el-form-item></el-form
      ><template #footer
        ><el-button @click="createOpen = false">{{ t('取消', 'Cancel') }}</el-button
        ><el-button type="primary" @click="create" :disabled="!form.title.trim()">{{ t('创建页面', 'Create page') }}</el-button></template
      ></el-dialog
    >
    <el-dialog v-model="lintOpen" :title="t('Wiki 一致性检查', 'Wiki consistency check')" width="min(680px,95vw)"
      ><h3>{{ t('未解析链接', 'Unresolved links') }}</h3>
      <div v-if="!lintResult.unresolved_links?.length" class="muted-box">{{ t('没有未解析链接。', 'No unresolved links.') }}</div>
      <button
        v-for="l in lintResult.unresolved_links"
        :key="l.page_id + '-' + l.label"
        class="link-card"
        @click="lintOpen = false; open(l.page_id)"
      >
        {{ l.title }} → {{ l.label }}
      </button>
      <h3>{{ t('孤立页面', 'Orphan pages') }}</h3>
      <p class="subtle">{{ t('没有连接的页面可能属于独立知识或待整理内容。', 'Pages without links may hold standalone knowledge or content still to organize.') }}</p>
      <button
        v-for="l in lintResult.isolated_pages"
        :key="l.page_id"
        class="link-card"
        @click="lintOpen = false; open(l.page_id)"
      >
        {{ l.title }}
      </button></el-dialog
    ><el-dialog v-model="historyOpen" :title="t('Wiki 版本历史', 'Wiki version history')" width="min(760px,95vw)"
      ><div class="history-list">
        <div v-for="v in revisions" :key="v.revision" class="revision-card">
          <div class="row">
            <b>{{ t('修订 {n}', 'Revision {n}', { n: v.revision }) }}</b
            ><small>{{ v.created_at }} · {{ v.reason }}</small>
            <div class="spacer" />
            <el-button v-if="canEdit && v.revision !== page?.revision" size="small" @click="restore(v)"
              >{{ t('恢复为新修订', 'Restore as new revision') }}</el-button
            >
          </div>
          <pre>{{ localizeGeneratedContent(v.markdown) }}</pre>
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
import { localizeGeneratedContent } from '../content-i18n'
import { t } from '../i18n'
import GraphCanvas from '../components/GraphCanvas.vue'
const props = defineProps<{ project: any }>(),
  router = useRouter(),
  route = useRoute(),
  base = computed(() => '/projects/' + props.project.id),
  canEdit = computed(() => props.project.my_role !== 'viewer')
const kinds = computed(() => [
  { id: 'paper', label: t('论文', 'Paper'), color: '#6da7ff' },
  { id: 'topic', label: t('研究主题', 'Research topic'), color: '#40d9b2' },
  { id: 'method', label: t('方法', 'Method'), color: '#c3a0ff' },
  { id: 'dataset', label: t('数据集', 'Dataset'), color: '#50c9db' },
  { id: 'claim', label: t('科学主张', 'Claim'), color: '#ffb65d' },
  { id: 'metric', label: t('指标', 'Metric'), color: '#e2c77e' },
  { id: 'note', label: t('研究笔记', 'Research note'), color: '#f2a0bc' },
])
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
  kinds.value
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
  let md = localizeGeneratedContent(page.value.markdown).replace(/^# [^\n]+\n?/, '')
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
  return kinds.value.find((x) => x.id === k)?.label || k
}
function color(k: string) {
  return kinds.value.find((x) => x.id === k)?.color || '#9caabc'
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
      await ElMessageBox.confirm(t('此页面有未保存修改，继续切换？', 'This page has unsaved changes. Switch anyway?'), t('未保存内容', 'Unsaved changes'), { confirmButtonText: t('继续切换', 'Switch'), cancelButtonText: t('取消', 'Cancel') })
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
    ElMessage.success(t('Wiki 已保存', 'Wiki saved'))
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
    ElMessage.success(t('已恢复为新修订', 'Restored as a new revision'))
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
