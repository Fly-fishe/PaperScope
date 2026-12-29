<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>文献库</h2>
        <div class="subtle">
          {{ summary.indexed }} 篇已索引 · {{ summary.pages }} 页 · {{ summary.chunks }} 个证据块
          <span v-if="summary.pending"> · {{ summary.pending }} 篇处理中</span>
        </div>
      </div>
      <div class="row">
        <el-button v-if="canEdit" @click="discoverOpen=true">DOI / 标题检索</el-button><span class="subtle">分块策略</span>
        <el-select :model-value="project.chunk_strategy" aria-label="分块策略" style="width: 170px" :disabled="project.my_role !== 'owner'"
                   @change="setStrategy">
          <el-option value="structural" label="结构感知自适应（改进）" />
          <el-option value="fixed" label="固定窗口（基线）" />
        </el-select>
      </div>
    </div>

    <div v-if="canEdit" class="panel upload">
      <el-upload drag multiple :auto-upload="false" :show-file-list="false" :on-change="queueFile"
                 accept=".pdf,.docx,.pptx,.md,.markdown,.txt,.html,.htm">
        <el-icon class="upload-icon"><UploadFilled /></el-icon>
        <div>拖拽文件到此处，或<em>点击选择</em></div>
        <div class="subtle">支持 PDF、Word、PPT、Markdown、TXT、HTML，单个文件不超过 {{ maxMb }} MB；同一项目内重复文件按 SHA-256 识别</div>
      </el-upload>
      <div v-if="pending.length" class="row pending">
        <el-tag v-for="(file, i) in pending" :key="i" closable @close="pending.splice(i, 1)">{{ file.name }}</el-tag>
        <div class="spacer" />
        <el-button type="primary" :loading="uploading" @click="upload">上传 {{ pending.length }} 个文件</el-button>
      </div>
      <el-alert v-for="r in rejected" :key="r.file" :title="`${r.file}：${r.message}`" type="warning" show-icon
                style="margin-top: 8px" />
    </div>

    <div class="panel">
      <div class="row filters">
        <el-input v-model="filters.q" placeholder="搜索标题或作者" clearable style="width: 220px" />
        <el-select v-model="filters.tag" aria-label="标签筛选" placeholder="标签" clearable style="width: 200px">
          <el-option v-for="t in allTags" :key="t" :label="t" :value="t" />
        </el-select>
        <el-select v-model="filters.year" aria-label="年份筛选" placeholder="年份" clearable style="width: 110px">
          <el-option v-for="y in allYears" :key="y" :label="y" :value="y" />
        </el-select>
        <el-checkbox v-model="favoriteOnly">仅收藏</el-checkbox><el-select v-model="filters.status" aria-label="状态筛选" placeholder="状态" clearable style="width: 110px">
          <el-option v-for="(s, key) in STATUS" :key="key" :label="s.text" :value="key" />
        </el-select>
      </div>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
      <el-table v-else v-loading="loading" :data="filtered" stripe @row-click="openDetail" empty-text="暂无文献，请先上传"
                style="width: 100%; cursor: pointer">
        <el-table-column label="标题" min-width="300">
          <template #default="{ row }">
            <div class="doc-title">{{ row.title }}</div>
            <div class="subtle">{{ row.authors || '作者未知' }}<span v-if="row.venue"> · {{ row.venue }}</span></div>
          </template>
        </el-table-column>
        <el-table-column prop="year" label="年份" width="80" />
        <el-table-column label="标签" min-width="180">
          <template #default="{ row }">
            <el-tag v-for="t in row.tags" :key="t" size="small" effect="plain" class="tag">{{ t }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="规模" width="130">
          <template #default="{ row }">
            <span class="subtle">{{ row.pages }} {{ UNIT[row.location_unit] }} · {{ row.chunks }} 块</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="115">
          <template #default="{ row }">
            <el-tooltip v-if="row.status === 'failed'" :content="row.error_message || ''">
              <el-tag type="danger" size="small">失败：{{ row.error_code }}</el-tag>
            </el-tooltip>
            <el-tag v-else :type="STATUS[row.status]?.type" size="small">{{ STATUS[row.status]?.text }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="108" fixed="right"><template #default="{row}"><button class="icon-action" :title="row.reading?.favorite?'取消收藏':'收藏'" @click.stop="toggleFavorite(row)">{{row.reading?.favorite?'★':'☆'}}</button><router-link :to="base+'/reader/'+row.id" @click.stop><el-button size="small" text>阅读</el-button></router-link></template></el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="discoverOpen" title="发现外部文献" width="min(700px,95vw)"><div class="row"><el-input v-model="discoverQuery" placeholder="输入 DOI 或论文标题" @keyup.enter="discover" style="flex:1"/><el-button type="primary" :loading="discoverBusy" @click="discover" :disabled="discoverQuery.trim().length<3">检索</el-button></div><p class="subtle">从 Crossref 查询元数据。导入为图谱与 Wiki 的外部论文节点，全文需另行上传。</p><div v-for="d in discovered" :key="d.doi" class="revision-card"><b>{{d.title}}</b><p class="subtle">{{d.authors}} · {{d.year||'未知年份'}} · {{d.venue}}</p><div class="row"><a :href="'https://doi.org/'+d.doi" target="_blank" rel="noopener noreferrer">{{d.doi}}</a><div class="spacer"/><el-button size="small" @click="addExternal(d)">加入知识库</el-button></div></div></el-dialog>
    <el-drawer v-model="drawer" :title="detail?.title" size="min(640px, 96vw)">
      <template v-if="detail">
        <el-form label-position="top" :disabled="!canEdit">
          <el-form-item label="标题"><el-input v-model="edit.title" /></el-form-item>
          <div class="grid grid-2">
            <el-form-item label="作者"><el-input v-model="edit.authors" /></el-form-item>
            <el-form-item label="年份"><el-input-number v-model="edit.year" :min="1900" :max="2100" controls-position="right" /></el-form-item>
          </div>
          <el-form-item label="发表场所"><el-input v-model="edit.venue" /></el-form-item>
          <el-form-item label="标签">
            <el-select v-model="edit.tags" aria-label="标签" multiple filterable allow-create default-first-option style="width: 100%">
              <el-option v-for="t in allTags" :key="t" :label="t" :value="t" />
            </el-select>
          </el-form-item>
          <div class="row">
            <el-button type="primary" @click="saveMeta">保存元数据</el-button>
            <el-button :disabled="['queued', 'running'].includes(detail.status)" @click="reindex">重新解析索引</el-button>
            <div class="spacer" />
            <el-popconfirm title="删除后该文献不再参与检索，已有问答保留证据快照。确认删除？" @confirm="remove">
              <template #reference><el-button type="danger" plain>删除</el-button></template>
            </el-popconfirm>
          </div>
        </el-form>
        <el-descriptions :column="2" border size="small" style="margin-top: 16px">
          <el-descriptions-item label="文件">{{ detail.file_name }}</el-descriptions-item>
          <el-descriptions-item label="大小">{{ bytes(detail.size_bytes) }}</el-descriptions-item>
          <el-descriptions-item label="解析器">{{ detail.parser || '—' }}</el-descriptions-item>
          <el-descriptions-item label="文档类型">{{ detail.doc_type === 'survey' ? '综述' : '研究论文' }}</el-descriptions-item>
          <el-descriptions-item label="元数据来源">{{ detail.metadata_source }}</el-descriptions-item>
          <el-descriptions-item label="DOI / 链接">
            <a v-if="detail.url" :href="detail.url" target="_blank" rel="noopener">{{ detail.doi || '原文链接' }}</a>
            <span v-else>{{ detail.doi || '—' }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="SHA-256" :span="2"><span class="mono">{{ detail.sha256 }}</span></el-descriptions-item>
        </el-descriptions>
        <div class="row" style="margin-top:16px"><router-link :to="base+'/reader/'+detail.id"><el-button type="primary">打开阅读器 ↗</el-button></router-link><router-link :to="base+'/graph'"><el-button>知识图谱</el-button></router-link></div><h4>索引任务</h4>
        <el-timeline>
          <el-timeline-item v-for="t in detail.tasks" :key="t.id" :timestamp="t.created_at"
                            :type="t.status === 'failed' ? 'danger' : t.status === 'completed' ? 'success' : 'warning'">
            {{ t.kind === 'index' ? '首次索引' : '重新索引' }} · {{ STATUS[t.status]?.text }}
            <span v-if="t.error_message" class="subtle">：{{ t.error_message }}</span>
            <div v-if="t.stats?.total_ms" class="subtle">
              解析 {{ t.stats.parse_ms }} ms · 共 {{ t.stats.total_ms }} ms ·
              固定窗口 {{ t.stats.fixed?.chunks }} 块（均 {{ t.stats.fixed?.avg_words }} 词）·
              结构分块 {{ t.stats.structural?.chunks }} 块（均 {{ t.stats.structural?.avg_words }} 词）
            </div>
          </el-timeline-item>
        </el-timeline>
        <h4>结构分块的章节分布</h4>
        <el-table :data="detail.sections.filter((s: any) => s.strategy === 'structural')" size="small">
          <el-table-column label="章节"><template #default="{ row }">{{ SECTION[row.section] || row.section }}</template></el-table-column>
          <el-table-column prop="chunks" label="块数" width="90" />
          <el-table-column prop="avg_words" label="平均词数" width="110" />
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

const props = defineProps<{ project: any }>()
const reloadProject = inject<() => Promise<void>>('reloadProject')!
const docs = ref<any[]>([])
const loading = ref(true)
const error = ref('')
const pending = ref<File[]>([])
const discoverOpen=ref(false),discoverQuery=ref(''),discoverBusy=ref(false),discovered=ref<any[]>([])
async function discover(){discoverBusy.value=true;try{discovered.value=await api.post(base.value+'/knowledge/discover',{query:discoverQuery.value})}catch(e){ElMessage.error(errorText(e))}finally{discoverBusy.value=false}}
async function addExternal(d:any){try{await api.post(base.value+'/knowledge/external',d);ElMessage.success('已加入 Wiki 和知识图谱（元数据）')}catch(e){ElMessage.error(errorText(e))}}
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
    if (result.accepted.length) ElMessage.success(`已接收 ${result.accepted.length} 个文件，正在解析索引`)
    pending.value = []
  } catch (e) {
    rejected.value = [{ file: pending.value.map((f) => f.name).join('、'), message: errorText(e) }]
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
    ElMessage.success('已保存')
    load(true)
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function reindex() {
  try {
    await api.post(`${base.value}/documents/${detail.value.id}/reindex`)
    ElMessage.success('已加入重新索引队列')
    drawer.value = false
    load(true)
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function remove() {
  try {
    await api.delete(`${base.value}/documents/${detail.value.id}`)
    drawer.value = false
    ElMessage.success('已删除')
    load(true)
    reloadProject()
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function setStrategy(value: string) {
  try {
    await api.patch(base.value, { chunk_strategy: value })
    await reloadProject()
    ElMessage.success(value === 'structural' ? '已切换为结构感知分块' : '已切换为固定窗口分块')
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
