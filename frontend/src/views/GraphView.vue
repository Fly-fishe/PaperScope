<template>
  <div class="page graph-page">
    <div class="view-heading">
      <div>

        <h1>{{ t('知识图谱', 'Knowledge graph') }}</h1>
        <p>{{ t('探索论文、方法、研究主题之间的关联，追踪知识来源。', 'Explore connections among papers, methods, and topics, and trace where knowledge comes from.') }}</p>
      </div>
      <div class="row">
        <el-button :loading="loading" @click="load()">{{ t('刷新', 'Refresh') }}</el-button
        ><el-button v-if="canEdit" @click="newNode = true"
          ><el-icon><Plus /></el-icon> {{ t('新建知识', 'New knowledge') }}</el-button
        ><el-button type="primary" v-if="canEdit" @click="linkOpen = true"
          ><el-icon><Connection /></el-icon> {{ t('建立关联', 'Add relation') }}</el-button
        >
      </div>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div ref="workbench" class="graph-workbench light-graph" :class="{'filters-open':filterOpen}">
      <aside v-if="filterOpen" class="graph-filter">
        <div class="filter-heading">
          <b>{{ t('图谱探索', 'Graph explorer') }}</b><button class="icon-action" @click="reset" :title="t('重置筛选', 'Reset filters')">↺</button>
        </div>
        <el-input v-model="query" :placeholder="t('搜索节点', 'Search nodes')" clearable size="small" />
        <div class="graph-count">
          <b>{{ filteredNodes.length }}</b> {{ t('节点', 'nodes') }} <span>·</span> <b>{{ filteredEdges.length }}</b> {{ t('关系', 'relations') }}
        </div>
        <div class="filter-label">{{ t('视图', 'View') }}</div>
        <div class="segmented">
          <button :class="{ active: mode === 'all' }" @click="full">{{ t('全局', 'Global') }}</button
          ><button :class="{ active: mode === 'local' }" @click="local">{{ t('局部', 'Local') }}</button>
        </div>
        <div class="filter-label">{{ t('知识类型', 'Knowledge types') }}</div>
        <button v-for="k in kinds" :key="k.id" class="legend-check" @click="toggleKind(k.id)">
          <span class="legend-dot" :style="{ background: k.color }"></span><span>{{ k.label }}</span
          ><span class="legend-num">{{ all.nodes.filter((n: any) => n.kind === k.id).length }}</span
          ><span class="legend-toggle" :class="{ checked: visibleKinds.includes(k.id) }">{{
            visibleKinds.includes(k.id) ? '✓' : ''
          }}</span>
        </button>
        <div class="filter-label">{{ t('关系来源', 'Relation sources') }}</div>
        <el-checkbox-group v-model="origins"
          ><el-checkbox v-for="o in originOpts" :key="o.id" :value="o.id">{{ o.label }}</el-checkbox></el-checkbox-group
        >
        <div class="filter-label">{{ t('筛选关系', 'Filter relations') }}</div>
        <div class="subtle" style="font-size: 10px; margin-bottom: 6px">
          {{ t('同节点对的 Wiki 连线合并显示，可按关系筛选展开。', 'Wiki links between the same node pair are merged; filter by relation to expand.') }}
        </div>
        <el-select
          v-model="relationFilter"
          multiple
          collapse-tags
          clearable
          :placeholder="t('全部关系', 'All relations')"
          size="small"
          style="width: 100%"
          ><el-option v-for="t in relationTypes" :key="t" :label="relationLabel(t)" :value="t"
        /></el-select>
        <div class="filter-label">{{ t('保存的视图', 'Saved views') }}</div>
        <div class="saved-views">
          <button v-for="v in views" :key="v.id" @click="restore(v)">{{ v.title }}</button
          ><button class="text-action" @click="saveOpen = true">＋ {{ t('保存当前视图', 'Save current view') }}</button>
        </div>
      </aside>
      <div class="graph-center">
        <div class="graph-toolbar">
          <div class="dark-status"><button class="filter-toggle" @click="filterOpen=!filterOpen">☷ {{ t('筛选', 'Filters') }}</button>
            <span class="online-dot"></span>{{ mode === 'local' ? t('局部知识网络', 'Local knowledge network') : t('项目知识网络', 'Project knowledge network') }}
          </div>
          <div class="graph-mode-switch"><button :class="{active:mode==='all'}" @click="full">{{ t('全局图谱', 'Full graph') }}</button><button :class="{active:mode==='local'}" @click="local">{{ t('局部图谱', 'Local graph') }}</button></div><el-input v-model="query" clearable :placeholder="t('搜索节点', 'Search nodes')" size="small" style="width:150px"/><div v-if="mode === 'local'" class="dark-controls">
            <button
              @click="hops = Math.max(1, hops - 1); load()"
              :title="t('减少跳数', 'Fewer hops')"
            >
              −</button
            ><span>{{ t('{n} 跳', hops === 1 ? '{n} hop' : '{n} hops', { n: hops }) }}</span
            ><button
              @click="hops = Math.min(3, hops + 1); load()"
              :title="t('扩大跳数', 'More hops')"
            >
              +
            </button>
          </div>
          <div class="dark-controls">
            <button @click="allLabels = !allLabels" :title="t('切换论文标签', 'Toggle paper labels')">
              {{ allLabels ? t('简洁标签', 'Compact labels') : t('全部标签', 'All labels') }}</button
            ><button
              @click="layout = layout === 'cose' ? 'circle' : layout === 'circle' ? 'grid' : 'cose'"
              :title="t('切换布局', 'Switch layout')"
            >
              {{ layout === 'cose' ? t('力导向', 'Force') : layout === 'circle' ? t('环形', 'Circle') : t('网格', 'Grid') }}</button
            ><button @click="canvas?.runLayout()" :title="t('重新布局', 'Re-layout')">⟳</button
            ><button @click="exportImage" :title="t('导出 PNG', 'Export PNG')">↓</button><button @click="toggleFullscreen" :title="t('全屏图谱', 'Fullscreen graph')">⛶</button>
          </div>
        </div>
        <div class="graph-stage">
          <GraphCanvas
            ref="canvas"
            :nodes="filteredNodes"
            :edges="filteredEdges"
            :selected="selected"
            :layout="layout"
            :all-labels="allLabels"
            @node="pickNode"
            @edge="pickEdge"
            @focus="focus"
            @open-wiki="showWiki"
          />
          <div v-if="loading" class="graph-overlay">{{ t('正在加载知识网络…', 'Loading knowledge network…') }}</div>
          <div v-else-if="!filteredNodes.length" class="graph-overlay">
            {{ t('当前没有匹配节点', 'No matching nodes') }}<br /><small>{{ t('导入文献或调整筛选条件', 'Import papers or adjust the filters') }}</small>
          </div>
          <div class="graph-hint"><span>{{ t('颜色区分可视分组 · 大节点为主题/方法', 'Color shows visible groups · larger nodes are topics/methods') }}</span><span class="graph-gesture">{{ t('双击聚焦 · Ctrl 多选', 'Double-click to focus · Ctrl to multi-select') }}</span></div>
          <div class="zoom-controls">
            <button :title="t('放大', 'Zoom in')" @click="canvas?.zoom(1.2)">＋</button
            ><button :title="t('缩小', 'Zoom out')" @click="canvas?.zoom(0.8)">−</button
            ><button :title="t('适应画布', 'Fit to canvas')" @click="canvas?.fit()">⛶</button>
          </div>
        </div>
        <div class="graph-selection">
          <span
            >{{ t('{n} 个节点已选中', selected.length === 1 ? '{n} node selected' : '{n} nodes selected', { n: selected.length }) }}<span v-if="paperIds.length"> · {{ t('{n} 篇论文', paperIds.length === 1 ? '{n} paper' : '{n} papers', { n: paperIds.length }) }}</span></span
          >
          <div class="spacer" />
          <button
            @click="selected = []; active = null; activeEdge = null"
          >
            {{ t('清空', 'Clear') }}</button
          ><button :disabled="selected.length < 2" @click="findPath">{{ t('查找路径', 'Find path') }}</button
          ><button :disabled="!paperIds.length" @click="router.push(base + '/insights?docs=' + paperIds.join(','))">
            {{ t('对照矩阵', 'Comparison matrix') }}</button
          ><button :disabled="!selected.length" class="selected-cta" @click="ask">{{ t('发起研究问答 ↗', 'Ask research ↗') }}</button>
        </div>
      </div>
      <aside class="graph-inspector">
        <div class="filter-heading">
          <b>{{ activeEdge ? t('关系来源', 'Relation source') : t('知识详情', 'Knowledge details') }}</b><button class="icon-action" :title="t('清除选择', 'Clear selection')" @click="active=null; activeEdge=null; selected=[]">×</button>
        </div>
        <template v-if="activeEdge"
          ><span class="type-pill">{{ relationLabel(activeEdge.relation) }}</span>
          <h3>{{ activeEdge.source.title }}</h3>
          <div class="relation-arrow">↓ {{ relationLabel(activeEdge.relation) }}</div>
          <h3>{{ activeEdge.target.title }}</h3>
          <div class="detail-facts">
            <div>
              {{ t('来源', 'Source') }} <b>{{ originLabel(activeEdge.origin) }}</b>
            </div>
            <div>
              {{ t('状态', 'Status') }} <b>{{ activeEdge.status === 'accepted' ? t('已发布', 'Published') : activeEdge.status }}</b>
            </div>
          </div>
          <p class="detail-body">{{ localizeGeneratedContent(activeEdge.note) || t('用户建立的知识关联。', 'User-created knowledge relation.') }}</p>
          <div v-if="activeEdge.evidence" class="evidence-card">
            <b>{{ t('原文证据 · 第 {page} 页', 'Source evidence · page {page}', { page: activeEdge.evidence.page }) }}</b>
            <p>{{ activeEdge.evidence.excerpt }}</p>
            <button class="text-action" @click="openSource(activeEdge.evidence)">{{ t('查看原文 ↗', 'View source ↗') }}</button>
          </div>
          <div v-else class="muted-box">{{ t('该关系的依据为{origin}，没有关联原文摘录。', 'This relation is based on {origin} and has no linked source excerpt.', { origin: originLabel(activeEdge.origin) }) }}</div>
          <el-button
            v-if="canEdit && !['metadata', 'wiki', 'reference'].includes(activeEdge.origin)"
            type="danger"
            plain
            size="small"
            @click="removeRelation"
            >{{ t('归档关系', 'Archive relation') }}</el-button
          ></template
        >
        <template v-else-if="active"><div class="knowledge-inspector-tabs"><button :class="{active:inspectorTab==='wiki'}" @click="inspectorTab='wiki'">Wiki</button><button :class="{active:inspectorTab==='links'}" @click="inspectorTab='links'">{{ t('关联', 'Relations') }}</button><button :class="{active:inspectorTab==='proof'}" @click="inspectorTab='proof'">{{ t('原文证据', 'Source evidence') }}</button></div><span class="type-pill">{{ kindLabel(active.kind) }}</span>
          <h2>{{ active.title }}</h2>
          <div v-if="active.properties?.status === 'metadata_only'" class="muted-box">
            {{ t('外部文献 · 暂无全文', 'External paper · No full text') }} <a :href="active.properties.url" target="_blank" rel="noopener noreferrer">DOI ↗</a>
          </div>
          <p class="detail-body">{{ localizeGeneratedContent(active.description) || t('暂无知识描述，可前往 Wiki 持续整理。', 'No description yet. Open the Wiki to keep organizing it.') }}</p>
          <div v-if="active.properties?.year" class="detail-facts">
            <div>
              {{ t('年份', 'Year') }} <b>{{ active.properties.year }}</b>
            </div>
            <div>
              {{ t('出处', 'Venue') }} <b>{{ active.properties.venue || t('未知', 'Unknown') }}</b>
            </div>
          </div>
          <div class="inspector-actions">
            <button class="primary-action" @click="router.push(base + '/wiki/' + active.wiki_id)">{{ t('打开 Wiki ↗', 'Open Wiki ↗') }}</button
            ><button v-if="active.document_id" @click="router.push(base + '/reader/' + active.document_id)">
              {{ t('阅读论文', 'Read paper') }}</button
            ><button @click="focus(active.id)">{{ t('聚焦邻居', 'Focus neighbors') }}</button><button @click="router.push({path:base+'/search',query:{q:active.title}})">{{ t('检索相关论文', 'Search related papers') }}</button
            ><button @click="pinNode(active.id)">{{ pinned.includes(active.id) ? t('取消固定', 'Unpin') : t('固定节点', 'Pin node') }}</button
            ><button
              v-if="canEdit"
              @click="relationForm.source_id = active.id; linkOpen = true"
            >
              {{ t('添加关联', 'Add relation') }}
            </button>
          </div>
          <div v-if="inspectorTab==='wiki'" class="graph-wiki-preview">
            <div v-if="wikiLoading" class="muted-box">{{ t('正在读取知识页…', 'Loading knowledge page…') }}</div>
            <template v-else-if="wikiPreview"><div class="wiki-preview-caption">{{ t('Wiki 修订 {rev} · {n} 条反向链接', 'Wiki revision {rev} · {n} backlinks', { rev: wikiPreview.revision, n: wikiPreview.backlinks?.length || 0 }) }}</div><div class="markdown graph-wiki-markdown" v-html="wikiHtml" @click="wikiClick"></div><button class="text-action" @click="router.push(base+'/wiki/'+wikiPreview.id)">{{ t('在 Wiki 工作区编辑 ↗', 'Edit in Wiki workspace ↗') }}</button></template>
            <div v-else class="muted-box">{{ t('该节点暂时没有可用 Wiki 页面。', 'No Wiki page is available for this node yet.') }}</div>
          </div>
          <div v-if="inspectorTab==='proof'" class="graph-proof-list"><div v-if="!proofEdges.length" class="muted-box">{{ t('当前节点没有已关联原文的关系。可点击论文进入阅读器。', 'This node has no relations with linked source text. Click a paper to open the reader.') }}</div><button v-for="e in proofEdges" :key="e.id" class="neighbor-row" @click="pickEdge(e.id)"><span class="legend-dot" :style="{background:color(otherNode(e)?.kind)}"/><span><b>{{otherNode(e)?.title}}</b><small>{{relationLabel(e.relation)}} · {{ t('查看原文依据', 'View source evidence') }}</small></span><span>›</span></button></div>
          <div v-if="inspectorTab==='links'||inspectorTab==='wiki'" class="filter-label">{{ t('关联对象 · {n}', 'Related items · {n}', { n: neighbors.length }) }}</div>
          <button
            v-for="e in (inspectorTab==='links'?neighbors.slice(0,30):inspectorTab==='wiki'?neighbors.slice(0,5):[])"
            :key="e.id"
            class="neighbor-row"
            @click="pickNode(e.source_id === active.id ? e.target_id : e.source_id, false)"
          >
            <span class="legend-dot" :style="{ background: color(otherNode(e)?.kind) }" /><span
              ><b>{{ otherNode(e)?.title || t('关联节点', 'Related node') }}</b
              ><small>{{ relationLabel(e.relation) }}</small></span
            ><span>›</span>
          </button>
        </template>
        <div v-else class="inspector-empty">
          <el-icon><Share /></el-icon>
          <h3>{{ t('探索知识连接', 'Explore connections') }}</h3>
          <p>{{ t('选择一个节点查看 Wiki、相邻关系与证据。双击节点可进入局部图谱。', 'Select a node to inspect its Wiki, relations, and evidence. Double-click a node to explore its local graph.') }}</p>
        </div>
        <div v-if="pathResult" class="path-result">
          <b>{{ t('关联路径', 'Relation path') }}</b>
          <p v-if="!pathResult.found">{{ t('当前图谱范围内未找到路径。', 'No path found in the current graph.') }}</p>
          <button v-for="e in pathResult.edges" :key="e.id" class="neighbor-row" @click="pickEdge(e.id)">
            {{ relationLabel(e.relation) }} · {{ t('查看关系', 'View relation') }}
          </button>
        </div>
      </aside>
    </div>
    <el-dialog v-model="newNode" :title="t('创建 Wiki 知识节点', 'Create Wiki knowledge node')" width="min(470px,95vw)"
      ><el-form label-position="top"
        ><el-form-item :label="t('名称', 'Name')"><el-input v-model="nodeForm.title" /></el-form-item
        ><el-form-item :label="t('类型', 'Type')"
          ><el-select v-model="nodeForm.kind"
            ><el-option
              v-for="k in kinds.filter((k) => k.id !== 'paper')"
              :key="k.id"
              :label="k.label"
              :value="k.id" /></el-select></el-form-item
        ><el-form-item :label="t('简介', 'Description')"
          ><el-input type="textarea" v-model="nodeForm.description" :rows="3" /></el-form-item></el-form
      ><template #footer
        ><el-button @click="newNode = false">{{ t('取消', 'Cancel') }}</el-button
        ><el-button type="primary" :disabled="!nodeForm.title.trim()" @click="create">{{ t('创建', 'Create') }}</el-button></template
      ></el-dialog
    >
    <el-dialog v-model="linkOpen" :title="t('建立知识关联', 'Create knowledge relation')" width="min(540px,95vw)"
      ><el-form label-position="top"
        ><el-form-item :label="t('来源节点', 'Source node')"
          ><el-select v-model="relationForm.source_id" filterable style="width: 100%"
            ><el-option v-for="n in all.nodes" :key="n.id" :label="n.title" :value="n.id" /></el-select></el-form-item
        ><el-form-item :label="t('目标节点', 'Target node')"
          ><el-select v-model="relationForm.target_id" filterable style="width: 100%"
            ><el-option v-for="n in all.nodes" :key="n.id" :label="n.title" :value="n.id" /></el-select></el-form-item
        ><el-form-item :label="t('关系类型', 'Relation type')"
          ><el-select v-model="relationForm.relation"
            ><el-option
              v-for="t in manualTypes"
              :key="t"
              :label="relationLabel(t)"
              :value="t" /></el-select></el-form-item
        ><el-form-item :label="t('关联说明', 'Relation note')"><el-input v-model="relationForm.note" type="textarea" /></el-form-item
        ><el-form-item :label="t('原文证据（科研关系必填）', 'Source evidence (required for research relations)')"
          ><el-select v-model="evidenceDoc" clearable filterable :placeholder="t('选择论文', 'Select paper')" style="width: 100%"
            ><el-option
              v-for="n in all.nodes.filter((n: any) => n.document_id)"
              :key="n.id"
              :label="n.title"
              :value="n.document_id"
          /></el-select>
          <div class="row" v-if="evidenceDoc" style="margin-top: 8px">
            <el-input-number v-model="evidencePage" :min="1" size="small" /><el-input
              v-model="evidenceText"
              :placeholder="t('粘贴原文中的连续文本', 'Paste a continuous passage from the source')"
            /></div></el-form-item></el-form
      ><template #footer
        ><el-button @click="linkOpen = false">{{ t('取消', 'Cancel') }}</el-button
        ><el-button
          type="primary"
          :disabled="!relationForm.source_id || !relationForm.target_id"
          @click="createRelation"
          >{{ t('保存关系', 'Save relation') }}</el-button
        ></template
      ></el-dialog
    >
    <el-dialog v-model="saveOpen" :title="t('保存图谱视图', 'Save graph view')" width="400px"
      ><el-input v-model="viewName" :placeholder="t('视图名称', 'View name')" /><template #footer
        ><el-button type="primary" @click="saveView" :disabled="!viewName.trim()">{{ t('保存', 'Save') }}</el-button></template
      ></el-dialog
    >
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Plus, Connection, Share } from '@element-plus/icons-vue'
import { api, errorText } from '../api'
import { t } from '../i18n'
import GraphCanvas from '../components/GraphCanvas.vue'
import {marked} from 'marked'
import {localizeGeneratedContent} from '../content-i18n'
import DOMPurify from 'dompurify'
const props = defineProps<{ project: any }>(),
  router = useRouter(),
  route = useRoute(),
  base = computed(() => '/projects/' + props.project.id)
const canEdit = computed(() => props.project.my_role !== 'viewer')
const kinds = computed(() => [
  { id: 'paper', label: t('论文', 'Paper'), color: '#6da7ff' },
  { id: 'topic', label: t('主题', 'Topic'), color: '#40d9b2' },
  { id: 'method', label: t('方法', 'Method'), color: '#c3a0ff' },
  { id: 'dataset', label: t('数据集', 'Dataset'), color: '#50c9db' },
  { id: 'claim', label: t('科学主张', 'Claim'), color: '#ffb65d' },
  { id: 'metric', label: t('指标', 'Metric'), color: '#e2c77e' },
  { id: 'note', label: t('笔记', 'Note'), color: '#f2a0bc' },
])
const originOpts = computed(() => [
  { id: 'metadata', label: t('文献元数据', 'Paper metadata') },
  { id: 'reference', label: t('参考文献匹配', 'Reference match') },
  { id: 'wiki', label: t('Wiki 链接', 'Wiki link') },
  { id: 'user', label: t('人工关联', 'Manual relation') },
  { id: 'reviewed_model', label: t('已审核抽取', 'Reviewed extraction') },
])
const labels: Record<string, string> = {
  get CITES() { return t('引用', 'Cites') },
  get USES_METHOD() { return t('使用方法', 'Uses method') },
  get USES_DATASET() { return t('使用数据集', 'Uses dataset') },
  get EXTENDS() { return t('扩展方法', 'Extends method') },
  get ADDRESSES() { return t('研究主题', 'Addresses topic') },
  get ASSERTS() { return t('提出主张', 'Asserts claim') },
  get SUPPORTS() { return t('支持', 'Supports') },
  get REFUTES() { return t('反驳', 'Refutes') },
  get COMPARED_WITH() { return t('对比', 'Compares with') },
  get MENTIONS() { return t('提及', 'Mentions') },
  get HAS_LIMITATION() { return t('存在局限', 'Has limitation') },
  get RELATED_TO() { return t('相关', 'Related to') },
  get WIKI_LINK() { return t('Wiki 链接', 'Wiki link') },
}
const manualTypes = Object.keys(labels).filter((key) => key !== 'WIKI_LINK')
const all = ref<any>({ nodes: [], edges: [] }),
  active = ref<any>(null),
  activeEdge = ref<any>(null),
  selected = ref<number[]>([]),
  query = ref(''),
  mode = ref('all'),
  seed = ref<number | null>(null),
  hops = ref(1),
  layout = ref('cose'),
  canvas = ref<any>(),
  error = ref(''),
  loading = ref(false),
  pathResult = ref<any>(),
  views = ref<any[]>([])
const workbench=ref<HTMLElement>()
async function toggleFullscreen(){try{if(document.fullscreenElement)await document.exitFullscreen();else await workbench.value?.requestFullscreen()}catch(e){ElMessage.error(errorText(e))}}
const filterOpen=ref(false),inspectorTab=ref('wiki'),wikiPreview=ref<any>(null),wikiLoading=ref(false)
const allLabels = ref(true),
  pinned = ref<number[]>([])
const visibleKinds = ref(kinds.value.map((k) => k.id)),
  origins = ref(originOpts.value.map((o) => o.id)),
  relationFilter = ref<string[]>([])
const filteredNodes = computed(() =>
  all.value.nodes.filter(
    (n: any) =>
      visibleKinds.value.includes(n.kind) &&
      (!query.value || n.title.toLowerCase().includes(query.value.toLowerCase())),
  ),
)
const filteredEdges = computed(() => {
  const ids = new Set(filteredNodes.value.map((n: any) => n.id))
  const edges = all.value.edges.filter(
    (e: any) =>
      ids.has(e.source_id) &&
      ids.has(e.target_id) &&
      origins.value.includes(e.origin) &&
      (!relationFilter.value.length || relationFilter.value.includes(e.relation)),
  )
  const pair = (e: any) => [e.source_id, e.target_id].sort((a, b) => a - b).join(':')
  const factual = new Set(edges.filter((e: any) => e.origin !== 'wiki').map(pair))
  const seenWiki = new Set<string>()
  return edges.filter((e: any) => {
    if (e.origin !== 'wiki') return true
    const k = pair(e)
    if (factual.has(k) || seenWiki.has(k)) return false
    seenWiki.add(k)
    return true
  })
})
const relationTypes = computed(() => [...new Set<string>(all.value.edges.map((e: any) => e.relation))])
const paperIds = computed(() =>
  all.value.nodes.filter((n: any) => selected.value.includes(n.id) && n.document_id).map((n: any) => n.document_id),
)
const neighbors = computed(() =>
  all.value.edges.filter(
    (e: any) => active.value && (e.source_id === active.value.id || e.target_id === active.value.id),
  ),
)
const newNode = ref(false),
  linkOpen = ref(false),
  saveOpen = ref(false),
  viewName = ref(''),
  nodeForm = reactive({ title: '', kind: 'topic', description: '' }),
  relationForm = reactive({ source_id: 0, target_id: 0, relation: 'RELATED_TO', note: '' }),
  evidenceDoc = ref<number | null>(null),
  evidencePage = ref(1),
  evidenceText = ref('')
const proofEdges=computed(()=>neighbors.value.filter((e:any)=>e.anchor_id))
const wikiHtml=computed(()=>{const w=wikiPreview.value;if(!w)return '';const md=localizeGeneratedContent(w.markdown).replace(/^# [^\n]+\n?/,'').replace(/\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]/g,(_m:string,l:string,a:string)=>{const target=w.links.find((x:any)=>x.label===l.trim());return target?.target_page_id?'['+(a||l).replace(/[\[\]]/g,'')+']('+base.value+'/wiki/'+target.target_page_id+')':'**'+(a||l)+'**'});return DOMPurify.sanitize(marked.parse(md) as string)})
let wikiGeneration=0
watch(()=>active.value?.wiki_id,async id=>{const generation=++wikiGeneration;wikiPreview.value=null;wikiLoading.value=!!id;if(!id)return;try{const w=await api.get(base.value+'/wiki/pages/'+id);if(generation===wikiGeneration)wikiPreview.value=w}catch(e){if(generation===wikiGeneration)ElMessage.error(errorText(e))}finally{if(generation===wikiGeneration)wikiLoading.value=false}})
function showWiki(id:number){pickNode(id,false);inspectorTab.value='wiki'}
function wikiClick(e:MouseEvent){const a=(e.target as HTMLElement).closest('a');if(!a)return;const href=a.getAttribute('href')||'';if(href.startsWith(base.value+'/wiki/')){e.preventDefault();const id=Number(href.split('/').pop());const n=all.value.nodes.find((n:any)=>n.wiki_id===id);if(n){showWiki(n.id);canvas.value?.center(n.id)}else router.push(href)}else if(href.startsWith(base.value+'/reader/')){e.preventDefault();router.push(href)}else if(/^https?:/.test(href)){a.target='_blank';a.rel='noopener noreferrer'}}
function kindLabel(k: string) {
  return kinds.value.find((x) => x.id === k)?.label || k
}
function color(k: string) {
  return kinds.value.find((x) => x.id === k)?.color || '#9caabc'
}
function relationLabel(key: string) {
  return labels[key] || key
}
function originLabel(key: string) {
  return originOpts.value.find((x) => x.id === key)?.label || key
}
function otherNode(e: any) {
  return all.value.nodes.find((n: any) => n.id === (e.source_id === active.value?.id ? e.target_id : e.source_id))
}
async function load() {
  loading.value = true
  error.value = ''
  try {
    all.value = await api.get(
      base.value +
        '/graph?limit=500' +
        (mode.value === 'local' && seed.value ? '&seed=' + seed.value + '&hops=' + hops.value : ''),
    )
    views.value = await api.get(base.value + '/graph/views')
    if (active.value) active.value = all.value.nodes.find((n: any) => n.id === active.value.id) || active.value
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}
function toggleKind(k: string) {
  visibleKinds.value = visibleKinds.value.includes(k)
    ? visibleKinds.value.filter((x) => x !== k)
    : [...visibleKinds.value, k]
}
function reset() {
  query.value = ''
  visibleKinds.value = kinds.value.map((k) => k.id)
  origins.value = originOpts.value.map((o) => o.id)
  relationFilter.value = []
  full()
}
function pickNode(id: number, add: boolean) {
  activeEdge.value = null
  active.value = all.value.nodes.find((n: any) => n.id === id) || null
  selected.value = add ? [...new Set([...selected.value, id])] : [id]
}
async function pickEdge(id: number) {
  try {
    activeEdge.value = await api.get(base.value + '/graph/edges/' + id)
    active.value = null
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
function focus(id: number) {
  seed.value = id
  mode.value = 'local'
  query.value = ''
  pickNode(id, false)
  load()
}
function full() {
  mode.value = 'all'
  seed.value = null
  return load()
}
function local() {
  if (active.value) focus(active.value.id)
  else if (selected.value[0]) focus(selected.value[0])
  else ElMessage.info(t('请先选择中心节点', 'Select a center node first'))
}
function pinNode(id: number) {
  const fixed = canvas.value?.pin(id)
  pinned.value = fixed ? [...new Set([...pinned.value, id])] : pinned.value.filter((i) => i !== id)
}
function ask() {
  router.push(base.value + '/research?nodes=' + selected.value.join(',') + '&docs=' + paperIds.value.join(','))
}
async function findPath() {
  try {
    pathResult.value = await api.post(base.value + '/graph/paths', {
      source: selected.value[0],
      target: selected.value[1],
      hops: 4,
    })
    if (pathResult.value.found) selected.value = pathResult.value.node_ids
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function create() {
  try {
    const w = await api.post(base.value + '/wiki/pages', nodeForm)
    newNode.value = false
    nodeForm.title = ''
    nodeForm.description = ''
    await full()
    pickNode(w.node_id, false)
    canvas.value?.center(w.node_id)
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function createRelation() {
  try {
    let anchor: any = undefined
    if (evidenceDoc.value && evidenceText.value.trim()) {
      const page = await api.get(base.value + '/documents/' + evidenceDoc.value + '/pages/' + evidencePage.value)
      const index = page.text.indexOf(evidenceText.value)
      if (index < 0) throw Error(t('未在该页找到精确摘录', 'Exact excerpt not found on that page'))
      anchor = {
        document_id: evidenceDoc.value,
        page: evidencePage.value,
        char_start: Array.from(page.text.slice(0, index)).length,
        char_end: Array.from(page.text.slice(0, index) + evidenceText.value).length,
        excerpt: evidenceText.value,
      }
    }
    const e = await api.post(base.value + '/graph/edges', { ...relationForm, anchor })
    linkOpen.value = false
    await load()
    pickEdge(e.id)
    ElMessage.success(t('已建立关联', 'Relation created'))
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function removeRelation() {
  try {
    await api.delete(base.value + '/graph/edges/' + activeEdge.value.id)
    activeEdge.value = null
    await load()
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
function openSource(e: any) {
  router.push(base.value + '/reader/' + e.document_id + '?page=' + e.page + '&text=' + encodeURIComponent(e.excerpt))
}
async function saveView() {
  try {
    await api.post(base.value + '/graph/views', {
      title: viewName.value,
      config: {
        mode: mode.value,
        seed: seed.value,
        hops: hops.value,
        layout: layout.value,
        kinds: visibleKinds.value,
        origins: origins.value,
        relations: relationFilter.value,
        selected: selected.value,
        canvas: canvas.value?.snapshot(),
      },
    })
    saveOpen.value = false
    views.value = await api.get(base.value + '/graph/views')
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function restore(v: any) {
  const c = v.config
  mode.value = c.mode || 'all'
  seed.value = c.seed
  hops.value = c.hops || 1
  layout.value = c.layout || 'cose'
  visibleKinds.value = c.kinds || kinds.value.map((x) => x.id)
  origins.value = c.origins || originOpts.value.map((x) => x.id)
  relationFilter.value = c.relations || []
  selected.value = c.selected || []
  await load()
  await nextTick()
  canvas.value?.restoreSnapshot(c.canvas)
  pinned.value = Object.entries<any>(c.canvas?.positions || {})
    .filter(([, p]) => p.locked)
    .map(([id]) => Number(id))
}
function exportImage() {
  const data = canvas.value?.exportImage()
  if (data) {
    const a = document.createElement('a')
    a.href = data
    a.download = 'PaperScope-graph.png'
    a.click()
  }
}
onMounted(async () => {
  if (route.query.focus) {
    seed.value = Number(route.query.focus)
    mode.value = 'local'
    await load()
    pickNode(seed.value, false)
  } else {
    let stored = null
    try {
      stored = JSON.parse(localStorage.getItem('ps.graph.light.' + props.project.id) || 'null')
    } catch {}
    if (stored) await restore({ config: stored })
    else {await load();const topics=all.value.nodes.filter((n:any)=>n.kind==='topic').sort((a:any,b:any)=>all.value.edges.filter((e:any)=>e.source_id===b.id||e.target_id===b.id).length-all.value.edges.filter((e:any)=>e.source_id===a.id||e.target_id===a.id).length);if(topics[0])showWiki(topics[0].id)}
  }
})
onBeforeUnmount(() => {
  localStorage.setItem(
    'ps.graph.light.' + props.project.id,
    JSON.stringify({
      mode: mode.value,
      seed: seed.value,
      hops: hops.value,
      layout: layout.value,
      kinds: visibleKinds.value,
      origins: origins.value,
      relations: relationFilter.value,
      selected: selected.value,
      canvas: canvas.value?.snapshot(),
    }),
  )
})
</script>
