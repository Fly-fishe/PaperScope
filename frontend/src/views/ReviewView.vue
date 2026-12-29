<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>科研综述与研究趋势</h2>
        <div class="subtle">融合语义相似度与时间权重进行主题聚类，按年度占比判断主题走势，并生成带出处的可编辑综述草稿。</div>
      </div>
    </div>
    <div class="panel params">
      <div class="row">
        <span class="subtle">年份范围</span>
        <el-input-number v-model="params.year_from" :min="1990" :max="2100" controls-position="right" placeholder="起" style="width: 110px" />
        <span>—</span>
        <el-input-number v-model="params.year_to" :min="1990" :max="2100" controls-position="right" placeholder="止" style="width: 110px" />
        <span class="subtle">时间权重 λ</span>
        <el-slider v-model="params.time_weight" :min="0" :max="0.9" :step="0.05" style="width: 160px" />
        <span class="mono">{{ params.time_weight.toFixed(2) }}</span>
        <span class="subtle">主题数</span>
        <el-select v-model="params.k" aria-label="主题数" clearable placeholder="自动（轮廓系数）" style="width: 150px">
          <el-option v-for="k in [2, 3, 4, 5, 6]" :key="k" :label="k" :value="k" />
        </el-select>
        <div class="spacer" />
        <el-button type="primary" :loading="busy" :disabled="!canRun" @click="run">生成分析与综述</el-button>
      </div>
      <div v-if="runs.length" class="row history">
        <span class="subtle">历史：</span>
        <el-button v-for="r in runs.slice(0, 6)" :key="r.id" size="small" text @click="openRun(r.id)">#{{ r.id }} {{ r.created_at.slice(5, 16) }}</el-button>
      </div>
    </div>
    <el-alert v-if="error" :title="error" type="error" show-icon style="margin-top: 12px" />
    <el-skeleton v-if="busy" :rows="8" animated class="panel" style="margin-top: 12px" />
    <div v-else-if="!result" class="panel empty" style="margin-top: 12px">至少需要 3 篇已索引文献。点击“生成分析与综述”开始。</div>

    <template v-if="result && !busy">
      <el-alert v-for="w in result.warnings" :key="w" :title="w" type="warning" :closable="false" style="margin-top: 12px" />
      <div class="grid grid-4" style="margin-top: 12px">
        <div class="panel stat"><b>{{ result.documents }}</b><span>纳入文献</span></div>
        <div class="panel stat"><b>{{ result.topics.length }}</b><span>主题数</span></div>
        <div class="panel stat"><b>{{ fmt(result.variants.time_weighted.silhouette) }}</b>
          <span>轮廓系数（仅语义基线 {{ fmt(result.variants.baseline_semantic.silhouette) }}）</span></div>
        <div class="panel stat"><b>{{ fmt(result.variants.time_weighted.year_spread, 2) }}</b>
          <span>主题内年份标准差（基线 {{ fmt(result.variants.baseline_semantic.year_spread, 2) }}）</span></div>
      </div>
      <div class="grid grid-2" style="margin-top: 16px">
        <div class="panel"><h3>主题年度占比</h3><EChart :option="shareOption" /></div>
        <div class="panel"><h3>年度文献数量</h3><EChart :option="yearOption" /></div>
      </div>
      <div class="topics">
        <div v-for="t in result.topics" :key="t.id" class="panel topic">
          <div class="row">
            <b>{{ t.label }}</b>
            <el-tag size="small" :type="TREND[t.trend.status].type">{{ TREND[t.trend.status].text }}</el-tag>
            <div class="spacer" />
            <span class="subtle">{{ t.documents.length }} 篇 · 一致性 {{ fmt(t.coherence, 2) }}</span>
          </div>
          <div class="row kw"><el-tag v-for="k in t.keywords" :key="k" size="small" effect="plain">{{ k }}</el-tag></div>
          <div class="subtle">{{ t.trend.reason }}</div>
          <ol class="docs">
            <li v-for="d in t.documents" :key="d.id">
              <b v-if="t.representatives.includes(d.id)">★ </b>{{ d.title }} <span class="subtle">({{ d.year || 'n.d.' }})</span>
            </li>
          </ol>
        </div>
      </div>
      <div v-if="result.tag_baseline.length" class="panel" style="margin-top: 16px">
        <h3>基线：人工标签年度统计</h3>
        <el-table :data="result.tag_baseline" size="small">
          <el-table-column prop="tag" label="标签" min-width="180" />
          <el-table-column v-for="y in years" :key="y" :label="String(y)" width="70">
            <template #default="{ row }">{{ row.by_year[y] || 0 }}</template>
          </el-table-column>
          <el-table-column label="走势" width="110">
            <template #default="{ row }"><el-tag size="small" :type="TREND[row.trend.status].type">{{ TREND[row.trend.status].text }}</el-tag></template>
          </el-table-column>
        </el-table>
      </div>
      <div class="panel draft">
        <div class="row">
          <h3>结构化综述草稿</h3>
          <div class="spacer" />
          <el-radio-group v-model="mode" size="small">
            <el-radio-button value="preview">预览</el-radio-button>
            <el-radio-button value="edit">编辑</el-radio-button>
          </el-radio-group>
          <el-button size="small" :disabled="!canRun" @click="saveDraft">保存</el-button>
          <el-button size="small" @click="showVersions">版本历史</el-button><el-button size="small" @click="exportBib">BibTeX</el-button><el-button size="small" @click="exportDraft">导出 Markdown</el-button>
        </div>
        <div class="review-editor-grid">
          <div><div class="row" style="margin:12px 0"><span class="type-pill">修订 {{result.revision || 1}}</span><span class="subtle">已引用 {{result.sources?.length || 0}} 处原文；编辑后请核对引用。</span></div>
          <el-input v-if="mode === 'edit'" v-model="draft" type="textarea" :autosize="{ minRows: 18 }" />
          <MarkdownView v-else :source="draft" /></div>
          <aside class="review-sources"><div class="filter-heading"><b>综述证据库</b><span class="mini-label">{{result.sources?.length||0}}</span></div><div v-for="source in result.sources||[]" :key="source.marker" class="research-evidence"><b>[{{source.marker}}] {{source.title}}</b><p>{{source.excerpt}}</p><div class="row"><router-link class="text-action" :to="base+'/reader/'+source.document_id+'?page='+source.page+'&text='+encodeURIComponent(source.excerpt)">第 {{source.page}} 页 ↗</router-link><el-button v-if="canRun&&mode==='edit'" size="small" text @click="insertSource(source)">插入引用</el-button></div></div></aside>
        </div>
        <el-dialog v-model="versionsOpen" title="综述版本历史" width="min(780px,95vw)"><div v-for="v in versions" :key="v.revision" class="revision-card"><div class="row"><b>修订 {{v.revision}}</b><span class="subtle">{{v.created_at}}</span><div class="spacer"/><el-button v-if="canRun&&v.revision!==result.revision" size="small" @click="restoreVersion(v)">恢复为新修订</el-button></div><pre>{{v.draft}}</pre></div></el-dialog>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import EChart from '../components/EChart.vue'
import MarkdownView from '../components/MarkdownView.vue'
import { api, download, errorText } from '../api'
import { TREND, fmt } from '../labels'

const props = defineProps<{ project: any }>()
const base = computed(() => `/projects/${props.project.id}`)
const canRun = computed(() => props.project.my_role !== 'viewer')
const params = reactive({ year_from: undefined as number | undefined, year_to: undefined as number | undefined, time_weight: 0.3, k: undefined as number | undefined })
const busy = ref(false)
const error = ref('')
const result = ref<any>(null)
const runs = ref<any[]>([])
const draft = ref('')
const mode = ref<'preview' | 'edit'>('preview')
const versionsOpen=ref(false),versions=ref<any[]>([])
const years = computed(() => Object.keys(result.value?.corpus_by_year || {}).map(Number))

const shareOption = computed(() => ({
  tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${(v * 100).toFixed(0)}%` },
  legend: { type: 'scroll', bottom: 0 },
  grid: { left: 40, right: 16, top: 16, bottom: 48 },
  xAxis: { type: 'category', data: years.value },
  yAxis: { type: 'value', max: 1, axisLabel: { formatter: (v: number) => `${v * 100}%` } },
  series: (result.value?.topics || []).map((t: any) => ({
    name: t.label, type: 'line', symbolSize: 7,
    data: years.value.map((y) => t.trend.shares[y] ?? t.trend.shares[String(y)] ?? 0),
  })),
}))

const yearOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { type: 'scroll', bottom: 0 },
  grid: { left: 40, right: 16, top: 16, bottom: 48 },
  xAxis: { type: 'category', data: years.value },
  yAxis: { type: 'value', minInterval: 1 },
  series: (result.value?.topics || []).map((t: any) => ({
    name: t.label, type: 'bar', stack: 'total', data: years.value.map((y) => t.by_year[y] ?? t.by_year[String(y)] ?? 0),
  })),
}))

async function run() {
  busy.value = true
  error.value = ''
  try {
    result.value = await api.post(`${base.value}/reviews`, params)
    draft.value = result.value.draft
    runs.value = await api.get(`${base.value}/reviews`)
  } catch (e) { error.value = errorText(e) } finally { busy.value = false }
}

async function openRun(id: number) {
  try {
    result.value = await api.get(`${base.value}/reviews/${id}`)
    draft.value = result.value.draft
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function saveDraft() {
  try {
    const saved=await api.put(`${base.value}/reviews/${result.value.id}/draft`, { draft: draft.value,base_revision:result.value.revision })
    result.value.revision=saved.revision
    ElMessage.success('草稿已保存')
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function showVersions(){try{versions.value=await api.get(base.value+'/reviews/'+result.value.id+'/revisions');versionsOpen.value=true}catch(e){ElMessage.error(errorText(e))}}
async function restoreVersion(v:any){draft.value=v.draft;await saveDraft();versionsOpen.value=false}
async function exportBib(){try{download('review-'+result.value.id+'.bib',await api.get(base.value+'/reviews/'+result.value.id+'/bibtex'),'text/plain;charset=utf-8')}catch(e){ElMessage.error(errorText(e))}}
function insertSource(s:any){draft.value+='\n\n- '+s.excerpt+' ['+s.marker+']'}
function exportDraft() { download(`review-${result.value.id}.md`, draft.value) }

onMounted(async () => {
  try {
    runs.value = await api.get(`${base.value}/reviews`)
    if (runs.value.length) await openRun(runs.value[0].id)
  } catch (e) { error.value = errorText(e) }
})
</script>

<style scoped>
.params .history { margin-top: 8px; }
.topics { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 16px; margin-top: 16px; }
.topic { display: flex; flex-direction: column; gap: 8px; }
.kw { gap: 4px; }
.docs { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.7; }
.draft { margin-top: 16px; }
.draft h3 { margin: 0; }
.review-editor-grid{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:20px}
.review-editor-grid>*{min-width:0}
.review-editor-grid :deep(.markdown){overflow-wrap:anywhere}
.review-sources{border-left:1px solid var(--line);padding:12px;max-height:850px;overflow:auto;min-width:0}
@media(max-width:1000px){.review-editor-grid{grid-template-columns:minmax(0,1fr)}.review-sources{border-left:0;border-top:1px solid var(--line);max-height:450px}}
</style>
