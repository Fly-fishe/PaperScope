<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>{{ t('文献库', 'Library') }}</h2>
        <div class="subtle">
          {{ t('{n} 篇已索引 · {pages} 页 · {chunks} 个证据块', '{n} indexed · {pages} pages · {chunks} evidence chunks', { n: summary.indexed, pages: summary.pages, chunks: summary.chunks }) }}
          <span v-if="summary.pending"> · {{ t('{n} 篇处理中', '{n} processing', { n: summary.pending }) }}</span>
        </div>
      </div>
      <div class="row">
        <el-button v-if="canEdit" @click="discoverOpen=true">{{ t('DOI / 标题检索', 'Search by DOI / title') }}</el-button><span class="subtle">{{ t('分块策略', 'Chunking strategy') }}</span>
        <el-select :model-value="project.chunk_strategy" :aria-label="t('分块策略', 'Chunking strategy')" style="width: 170px" :disabled="project.my_role !== 'owner'"
                   @change="setStrategy">
          <el-option value="structural" :label="t('结构感知自适应（改进）', 'Structure-aware (improved)')" />
          <el-option value="fixed" :label="t('固定窗口（基线）', 'Fixed window (baseline)')" />
        </el-select>
      </div>
    </div>

    <div v-if="canEdit" class="panel upload">
      <el-upload drag multiple :auto-upload="false" :show-file-list="false" :on-change="queueFile"
                 accept=".pdf,.docx,.pptx,.md,.markdown,.txt,.html,.htm">
        <el-icon class="upload-icon"><UploadFilled /></el-icon>
        <div>{{ t('拖拽文件到此处，或', 'Drag files here, or ') }}<em>{{ t('点击选择', 'click to select') }}</em></div>
        <div class="subtle">{{ t('支持 PDF、Word、PPT、Markdown、TXT、HTML，单个文件不超过 {max} MB；同一项目内重复文件按 SHA-256 识别', 'Supports PDF, Word, PPT, Markdown, TXT and HTML, up to {max} MB per file. Duplicate files in a project are detected by SHA-256.', { max: maxMb }) }}</div>
      </el-upload>
      <div v-if="pending.length" class="row pending">
        <el-tag v-for="(file, i) in pending" :key="i" closable @close="pending.splice(i, 1)">{{ file.name }}</el-tag>
        <div class="spacer" />
        <el-button type="primary" :loading="uploading" @click="upload">{{ pending.length === 1 ? t('上传 {n} 个文件', 'Upload {n} file', { n: pending.length }) : t('上传 {n} 个文件', 'Upload {n} files', { n: pending.length }) }}</el-button>
      </div>
      <el-alert v-for="r in rejected" :key="r.file" :title="r.file + t('：', ': ') + r.message" type="warning" show-icon
                style="margin-top: 8px" />
    </div>

    <div class="panel">
      <div class="row filters">
        <el-input v-model="filters.q" :placeholder="t('搜索标题或作者', 'Search title or author')" clearable style="width: 220px" />
        <el-select v-model="filters.tag" :aria-label="t('标签筛选', 'Filter by tag')" :placeholder="t('标签', 'Tag')" clearable style="width: 200px">
          <el-option v-for="tag in allTags" :key="tag" :label="tag" :value="tag" />
        </el-select>
        <el-select v-model="filters.year" :aria-label="t('年份筛选', 'Filter by year')" :placeholder="t('年份', 'Year')" clearable style="width: 110px">
          <el-option v-for="y in allYears" :key="y" :label="y" :value="y" />
        </el-select>
        <el-checkbox v-model="favoriteOnly">{{ t('仅收藏', 'Favorites only') }}</el-checkbox><el-select v-model="filters.status" :aria-label="t('状态筛选', 'Filter by status')" :placeholder="t('状态', 'Status')" clearable style="width: 110px">
          <el-option v-for="(s, key) in STATUS" :key="key" :label="s.text" :value="key" />
        </el-select>
      </div>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
      <el-table v-else v-loading="loading" :data="filtered" stripe @row-click="openDetail" :empty-text="t('暂无文献，请先上传', 'No documents yet. Upload one to get started.')"
                style="width: 100%; cursor: pointer">
        <el-table-column :label="t('标题', 'Title')" min-width="300">
          <template #default="{ row }">
            <div class="doc-title">{{ row.title }}</div>
            <div class="subtle">{{ row.authors || t('作者未知', 'Unknown authors') }}<span v-if="row.venue"> · {{ row.venue }}</span></div>
          </template>
        </el-table-column>
        <el-table-column prop="year" :label="t('年份', 'Year')" width="80" />
        <el-table-column :label="t('标签', 'Tags')" min-width="180">
          <template #default="{ row }">
            <el-tag v-for="tag in row.tags" :key="tag" size="small" effect="plain" class="tag">{{ tag }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('规模', 'Size')" width="130">
          <template #default="{ row }">
            <span class="subtle">{{ t('{pages} {unit} · {chunks} 块', '{pages} {unit} · {chunks} chunks', { pages: row.pages, unit: UNIT[row.location_unit], chunks: row.chunks }) }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('状态', 'Status')" width="115">
          <template #default="{ row }">
            <el-tooltip v-if="row.status === 'failed'" :content="row.error_message || ''">
              <el-tag type="danger" size="small">{{ t('失败：{code}', 'Failed: {code}', { code: row.error_code }) }}</el-tag>
            </el-tooltip>
            <el-tag v-else :type="STATUS[row.status]?.type" size="small">{{ STATUS[row.status]?.text }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('操作', 'Actions')" width="108" fixed="right"><template #default="{row}"><button class="icon-action" :title="row.reading?.favorite?t('取消收藏','Remove from favorites'):t('收藏','Add to favorites')" @click.stop="toggleFavorite(row)">{{row.reading?.favorite?'★':'☆'}}</button><router-link :to="base+'/reader/'+row.id" @click.stop><el-button size="small" text>{{ t('阅读', 'Read') }}</el-button></router-link></template></el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="discoverOpen" :title="t('发现外部文献', 'Discover external papers')" width="min(700px,95vw)"><div class="row"><el-input v-model="discoverQuery" :placeholder="t('输入 DOI 或论文标题', 'Enter a DOI or paper title')" @keyup.enter="discover" style="flex:1"/><el-button type="primary" :loading="discoverBusy" @click="discover" :disabled="discoverQuery.trim().length<3">{{ t('检索', 'Search') }}</el-button></div><p class="subtle">{{ t('从 Crossref 查询元数据。导入为图谱与 Wiki 的外部论文节点，全文需另行上传。', 'Look up metadata from Crossref. Imported papers become external graph and Wiki nodes; upload the full text separately.') }}</p><div v-for="d in discovered" :key="d.doi" class="revision-card"><b>{{d.title}}</b><p class="subtle">{{d.authors}} · {{d.year||t('未知年份', 'Unknown year')}} · {{d.venue}}</p><div class="row"><a :href="'https://doi.org/'+d.doi" target="_blank" rel="noopener noreferrer">{{d.doi}}</a><div class="spacer"/><el-button size="small" @click="addExternal(d)">{{ t('加入知识库', 'Add to knowledge base') }}</el-button></div></div></el-dialog>
    <el-drawer v-model="drawer" :title="detail?.title" size="min(640px, 96vw)">
      <template v-if="detail">
        <el-form label-position="top" :disabled="!canEdit">
          <el-form-item :label="t('标题', 'Title')"><el-input v-model="edit.title" /></el-form-item>
          <div class="grid grid-2">
            <el-form-item :label="t('作者', 'Authors')"><el-input v-model="edit.authors" /></el-form-item>
            <el-form-item :label="t('年份', 'Year')"><el-input-number v-model="edit.year" :min="1900" :max="2100" controls-position="right" /></el-form-item>
          </div>
          <el-form-item :label="t('发表场所', 'Venue')"><el-input v-model="edit.venue" /></el-form-item>
          <el-form-item :label="t('标签', 'Tags')">
            <el-select v-model="edit.tags" :aria-label="t('标签', 'Tags')" multiple filterable allow-create default-first-option style="width: 100%">
              <el-option v-for="tag in allTags" :key="tag" :label="tag" :value="tag" />
            </el-select>
          </el-form-item>
          <div class="row">
            <el-button type="primary" @click="saveMeta">{{ t('保存元数据', 'Save metadata') }}</el-button>
            <el-button :disabled="['queued', 'running'].includes(detail.status)" @click="reindex">{{ t('重新解析索引', 'Re-index') }}</el-button>
            <div class="spacer" />
            <el-popconfirm :title="t('删除后该文献不再参与检索，已有问答保留证据快照。确认删除？', 'Deleting this document removes it from search; existing Q&A keeps its evidence snapshots. Delete anyway?')" @confirm="remove">
              <template #reference><el-button type="danger" plain>{{ t('删除', 'Delete') }}</el-button></template>
            </el-popconfirm>
          </div>
        </el-form>
        <el-descriptions :column="2" border size="small" style="margin-top: 16px">
          <el-descriptions-item :label="t('文件', 'File')">{{ detail.file_name }}</el-descriptions-item>
          <el-descriptions-item :label="t('大小', 'Size')">{{ bytes(detail.size_bytes) }}</el-descriptions-item>
          <el-descriptions-item :label="t('解析器', 'Parser')">{{ detail.parser || '—' }}</el-descriptions-item>
          <el-descriptions-item :label="t('文档类型', 'Document type')">{{ detail.doc_type === 'survey' ? t('综述', 'Survey') : t('研究论文', 'Research paper') }}</el-descriptions-item>
          <el-descriptions-item :label="t('元数据来源', 'Metadata source')">{{ detail.metadata_source }}</el-descriptions-item>
          <el-descriptions-item :label="t('DOI / 链接', 'DOI / Link')">
            <a v-if="detail.url" :href="detail.url" target="_blank" rel="noopener">{{ detail.doi || t('原文链接', 'Source link') }}</a>
            <span v-else>{{ detail.doi || '—' }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="SHA-256" :span="2"><span class="mono">{{ detail.sha256 }}</span></el-descriptions-item>
        </el-descriptions>
        <div class="row" style="margin-top:16px"><router-link :to="base+'/reader/'+detail.id"><el-button type="primary">{{ t('打开阅读器 ↗', 'Open reader ↗') }}</el-button></router-link><router-link :to="base+'/graph'"><el-button>{{ t('知识图谱', 'Knowledge graph') }}</el-button></router-link></div><h4>{{ t('索引任务', 'Indexing jobs') }}</h4>
        <el-timeline>
          <el-timeline-item v-for="task in detail.tasks" :key="task.id" :timestamp="task.created_at"
                            :type="task.status === 'failed' ? 'danger' : task.status === 'completed' ? 'success' : 'warning'">
            {{ task.kind === 'index' ? t('首次索引', 'Initial index') : t('重新索引', 'Re-index') }} · {{ STATUS[task.status]?.text }}
            <span v-if="task.error_message" class="subtle">{{ t('：', ': ') }}{{ task.error_message }}</span>
            <div v-if="task.stats?.total_ms" class="subtle">
              {{ t('解析 {parse} ms · 共 {total} ms · 固定窗口 {fixed} 块（均 {fixedAvg} 词）· 结构分块 {structural} 块（均 {structuralAvg} 词）', 'Parse {parse} ms · Total {total} ms · Fixed window {fixed} chunks (avg {fixedAvg} words) · Structural {structural} chunks (avg {structuralAvg} words)', {
                parse: task.stats.parse_ms,
                total: task.stats.total_ms,
                fixed: task.stats.fixed?.chunks,
                fixedAvg: task.stats.fixed?.avg_words,
                structural: task.stats.structural?.chunks,
                structuralAvg: task.stats.structural?.avg_words,
              }) }}
            </div>
          </el-timeline-item>
        </el-timeline>
        <h4>{{ t('结构分块的章节分布', 'Section distribution of structural chunks') }}</h4>
        <el-table :data="detail.sections.filter((s: any) => s.strategy === 'structural')" size="small">
          <el-table-column :label="t('章节', 'Section')"><template #default="{ row }">{{ SECTION[row.section] || row.section }}</template></el-table-column>
          <el-table-column prop="chunks" :label="t('块数', 'Chunks')" width="90" />
          <el-table-column prop="avg_words" :label="t('平均词数', 'Avg words')" width="110" />
        </el-table>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, inject, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, type UploadFile } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import { api, errorText } from '../api'
import { SECTION, STATUS, UNIT, bytes } from '../labels'
import { t } from '../i18n'

const props = defineProps<{ project: any }>()
const reloadProject = inject<() => Promise<void>>('reloadProject')!
const docs = ref<any[]>([])
const loading = ref(true)
const error = ref('')
const pending = ref<File[]>([])
const discoverOpen=ref(false),discoverQuery=ref(''),discoverBusy=ref(false),discovered=ref<any[]>([])
async function discover(){discoverBusy.value=true;try{discovered.value=await api.post(base.value+'/knowledge/discover',{query:discoverQuery.value})}catch(e){ElMessage.error(errorText(e))}finally{discoverBusy.value=false}}
async function addExternal(d:any){try{await api.post(base.value+'/knowledge/external',d);ElMessage.success(t('已加入 Wiki 和知识图谱（元数据）', 'Added to Wiki and knowledge graph (metadata)'))}catch(e){ElMessage.error(errorText(e))}}
const uploading = ref(false)
const rejected = ref<any[]>([])
const filters = reactive({ q: '', tag: '', year: null as number | null, status: '' })
const drawer = ref(false)
const detail = ref<any>(null)
const edit = reactive({ title: '', authors: '', year: null as number | null, venue: '', tags: [] as string[] })
const maxMb = ref(25)
let timer: number | undefined

const base = computed(() => `/projects/${props.project.id}`)
const canEdit = computed(() => props.project.my_role !== 'viewer')
const allTags = computed(() => [...new Set(docs.value.flatMap((d) => d.tags))].sort())
const allYears = computed(() => [...new Set(docs.value.map((d) => d.year).filter(Boolean))].sort())
const summary = computed(() => ({
  indexed: docs.value.filter((d) => d.status === 'indexed').length,
  pending: docs.value.filter((d) => ['queued', 'running'].includes(d.status)).length,
  pages: docs.value.reduce((n, d) => n + (d.pages || 0), 0),
  chunks: docs.value.reduce((n, d) => n + (d.chunks || 0), 0),
}))
const favoriteOnly=ref(false)
async function toggleFavorite(d:any){try{d.reading=await api.put(base.value+'/reader/'+d.id+'/progress',{page:d.reading?.page||1,favorite:!d.reading?.favorite})}catch(e){ElMessage.error(errorText(e))}}
const filtered = computed(() => docs.value.filter((d) =>
  (!favoriteOnly.value||d.reading?.favorite) &&
  (!filters.q || `${d.title} ${d.authors}`.toLowerCase().includes(filters.q.toLowerCase()))
  && (!filters.tag || d.tags.includes(filters.tag)) && (!filters.year || d.year === filters.year)
  && (!filters.status || d.status === filters.status)))

async function load(quiet = false) {
  if (!quiet) loading.value = true
  try {
    docs.value = await api.get(`${base.value}/documents`)
    error.value = ''
  } catch (e) { error.value = errorText(e) } finally { loading.value = false }
  clearTimeout(timer)
  if (summary.value.pending) timer = window.setTimeout(() => load(true), 2000)
}

function queueFile(file: UploadFile) {
  if (file.raw) pending.value.push(file.raw)
}

async function upload() {
  uploading.value = true
  rejected.value = []
  const form = new FormData()
  pending.value.forEach((file) => form.append('files', file))
  try {
    const result = await api.upload(`${base.value}/documents`, form)
    rejected.value = result.rejected
    if (result.accepted.length) ElMessage.success(result.accepted.length === 1 ? t('已接收 {n} 个文件，正在解析索引', 'Received {n} file, indexing now', { n: result.accepted.length }) : t('已接收 {n} 个文件，正在解析索引', 'Received {n} files, indexing now', { n: result.accepted.length }))
    pending.value = []
  } catch (e) {
    rejected.value = [{ file: pending.value.map((f) => f.name).join(t('、', ', ')), message: errorText(e) }]
    pending.value = []
  } finally {
    uploading.value = false
    load(true)
    reloadProject()
  }
}

async function openDetail(row: any) {
  try {
    detail.value = await api.get(`${base.value}/documents/${row.id}`)
    Object.assign(edit, { title: detail.value.title, authors: detail.value.authors, year: detail.value.year,
                          venue: detail.value.venue, tags: [...detail.value.tags] })
    drawer.value = true
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function saveMeta() {
  try {
    detail.value = await api.patch(`${base.value}/documents/${detail.value.id}`, { ...edit, year: edit.year || undefined })
    ElMessage.success(t('已保存', 'Saved'))
    load(true)
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function reindex() {
  try {
    await api.post(`${base.value}/documents/${detail.value.id}/reindex`)
    ElMessage.success(t('已加入重新索引队列', 'Added to reindex queue'))
    drawer.value = false
    load(true)
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function remove() {
  try {
    await api.delete(`${base.value}/documents/${detail.value.id}`)
    drawer.value = false
    ElMessage.success(t('已删除', 'Deleted'))
    load(true)
    reloadProject()
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function setStrategy(value: string) {
  try {
    await api.patch(base.value, { chunk_strategy: value })
    await reloadProject()
    ElMessage.success(value === 'structural' ? t('已切换为结构感知分块', 'Switched to structure-aware chunking') : t('已切换为固定窗口分块', 'Switched to fixed-window chunking'))
    load(true)
  } catch (e) { ElMessage.error(errorText(e)) }
}

onMounted(async () => {
  load()
  try { maxMb.value = (await api.get('/system')).max_upload_mb } catch { /* keep default */ }
})
onBeforeUnmount(() => clearTimeout(timer))
</script>

<style scoped>
.upload { margin-bottom: 16px; }
.upload-icon { font-size: 40px; color: var(--accent); }
.pending { margin-top: 12px; }
.filters { margin-bottom: 12px; }
.doc-title { font-weight: 550; line-height: 1.4; }
.tag { margin: 2px 4px 2px 0; }
h4 { margin: 20px 0 8px; font-size: 14px; }
</style>
