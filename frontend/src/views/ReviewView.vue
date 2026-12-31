<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>{{ t('科研综述与研究趋势', 'Literature review and research trends') }}</h2>
        <div class="subtle">{{ t('融合语义相似度与时间权重进行主题聚类，按年度占比判断主题走势，并生成带出处的可编辑综述草稿。', 'Clusters topics with semantic similarity and time weighting, tracks trends by annual share, and generates an editable, cited review draft.') }}</div>
      </div>
    </div>
    <div class="panel params">
      <div class="row">
        <span class="subtle">{{ t('年份范围', 'Year range') }}</span>
        <el-input-number v-model="params.year_from" :min="1990" :max="2100" controls-position="right" :placeholder="t('起', 'From')" style="width: 110px" />
        <span>—</span>
        <el-input-number v-model="params.year_to" :min="1990" :max="2100" controls-position="right" :placeholder="t('止', 'To')" style="width: 110px" />
        <span class="subtle">{{ t('时间权重 λ', 'Time weight λ') }}</span>
        <el-slider v-model="params.time_weight" :min="0" :max="0.9" :step="0.05" style="width: 160px" />
        <span class="mono">{{ params.time_weight.toFixed(2) }}</span>
        <span class="subtle">{{ t('主题数', 'Topics') }}</span>
        <el-select v-model="params.k" :aria-label="t('主题数', 'Topics')" clearable :placeholder="t('自动（轮廓系数）', 'Auto (silhouette)')" style="width: 190px">
          <el-option v-for="k in [2, 3, 4, 5, 6]" :key="k" :label="k" :value="k" />
        </el-select>
        <div class="spacer" />
        <el-button type="primary" :loading="busy" :disabled="!canRun" @click="run">{{ t('生成分析与综述', 'Generate analysis and review') }}</el-button>
      </div>
      <div v-if="runs.length" class="row history">
        <span class="subtle">{{ t('历史：', 'History:') }}</span>
        <el-button v-for="r in runs.slice(0, 6)" :key="r.id" size="small" text @click="openRun(r.id)">#{{ r.id }} {{ r.created_at.slice(5, 16) }}</el-button>
      </div>
    </div>
    <el-alert v-if="error" :title="error" type="error" show-icon style="margin-top: 12px" />
    <el-skeleton v-if="busy" :rows="8" animated class="panel" style="margin-top: 12px" />
    <div v-else-if="!result" class="panel empty" style="margin-top: 12px">{{ t('至少需要 3 篇已索引文献。点击“生成分析与综述”开始。', 'At least 3 indexed documents are required. Click “Generate analysis and review” to start.') }}</div>

    <template v-if="result && !busy">
      <el-alert v-for="w in result.warnings" :key="w" :title="w" type="warning" :closable="false" style="margin-top: 12px" />
      <div class="grid grid-4" style="margin-top: 12px">
        <div class="panel stat"><b>{{ result.documents }}</b><span>{{ t('纳入文献', 'Included documents') }}</span></div>
        <div class="panel stat"><b>{{ result.topics.length }}</b><span>{{ t('主题数', 'Topics') }}</span></div>
        <div class="panel stat"><b>{{ fmt(result.variants.time_weighted.silhouette) }}</b>
          <span>{{ t('轮廓系数（仅语义基线 {v}）', 'Silhouette (semantic-only baseline {v})', { v: fmt(result.variants.baseline_semantic.silhouette) }) }}</span></div>
        <div class="panel stat"><b>{{ fmt(result.variants.time_weighted.year_spread, 2) }}</b>
          <span>{{ t('主题内年份标准差（基线 {v}）', 'Within-topic year SD (baseline {v})', { v: fmt(result.variants.baseline_semantic.year_spread, 2) }) }}</span></div>
      </div>
      <div class="grid grid-2" style="margin-top: 16px">
        <div class="panel"><h3>{{ t('主题年度占比', 'Annual topic share') }}</h3><EChart :option="shareOption" /></div>
        <div class="panel"><h3>{{ t('年度文献数量', 'Documents per year') }}</h3><EChart :option="yearOption" /></div>
      </div>
      <div class="topics">
        <div v-for="topic in result.topics" :key="topic.id" class="panel topic">
          <div class="row">
            <b>{{ topic.label }}</b>
            <el-tag size="small" :type="TREND[topic.trend.status].type">{{ TREND[topic.trend.status].text }}</el-tag>
            <div class="spacer" />
            <span class="subtle">{{ t('{n} 篇 · 一致性 {c}', topic.documents.length === 1 ? '{n} paper · coherence {c}' : '{n} papers · coherence {c}', { n: topic.documents.length, c: fmt(topic.coherence, 2) }) }}</span>
          </div>
          <div class="row kw"><el-tag v-for="k in topic.keywords" :key="k" size="small" effect="plain">{{ k }}</el-tag></div>
          <div class="subtle">{{ topic.trend.reason }}</div>
          <ol class="docs">
            <li v-for="d in topic.documents" :key="d.id">
              <b v-if="topic.representatives.includes(d.id)">★ </b>{{ d.title }} <span class="subtle">({{ d.year || 'n.d.' }})</span>
            </li>
          </ol>
        </div>
      </div>
      <div v-if="result.tag_baseline.length" class="panel" style="margin-top: 16px">
        <h3>{{ t('基线：人工标签年度统计', 'Baseline: manual tags by year') }}</h3>
        <el-table :data="result.tag_baseline" size="small">
          <el-table-column prop="tag" :label="t('标签', 'Tag')" min-width="180" />
          <el-table-column v-for="y in years" :key="y" :label="String(y)" width="70">
            <template #default="{ row }">{{ row.by_year[y] || 0 }}</template>
          </el-table-column>
          <el-table-column :label="t('走势', 'Trend')" width="110">
            <template #default="{ row }"><el-tag size="small" :type="TREND[row.trend.status].type">{{ TREND[row.trend.status].text }}</el-tag></template>
          </el-table-column>
        </el-table>
      </div>
      <div class="panel draft">
        <div class="row">
          <h3>{{ t('结构化综述草稿', 'Structured review draft') }}</h3>
          <div class="spacer" />
          <el-radio-group v-model="mode" size="small">
            <el-radio-button value="preview">{{ t('预览', 'Preview') }}</el-radio-button>
            <el-radio-button value="edit">{{ t('编辑', 'Edit') }}</el-radio-button>
          </el-radio-group>
          <el-button size="small" :disabled="!canRun" @click="saveDraft">{{ t('保存', 'Save') }}</el-button>
          <el-button size="small" @click="showVersions">{{ t('版本历史', 'Version history') }}</el-button><el-button size="small" @click="exportBib">BibTeX</el-button><el-button size="small" @click="exportDraft">{{ t('导出 Markdown', 'Export Markdown') }}</el-button>
        </div>
        <div class="review-editor-grid">
          <div><div class="row" style="margin:12px 0"><span class="type-pill">{{ t('修订 {n}', 'Revision {n}', { n: result.revision || 1 }) }}</span><span class="subtle">{{ t('已引用 {n} 处原文；编辑后请核对引用。', '{n} source passages cited; verify citations after editing.', { n: result.sources?.length || 0 }) }}</span></div>
          <el-input v-if="mode === 'edit'" v-model="editableDraft" type="textarea" :autosize="{ minRows: 18 }" />
          <MarkdownView v-else :source="localizeGeneratedContent(draft)" /></div>
          <aside class="review-sources"><div class="filter-heading"><b>{{ t('综述证据库', 'Review evidence library') }}</b><span class="mini-label">{{result.sources?.length||0}}</span></div><div v-for="source in result.sources||[]" :key="source.marker" class="research-evidence"><b>[{{source.marker}}] {{source.title}}</b><p>{{source.excerpt}}</p><div class="row"><router-link class="text-action" :to="base+'/reader/'+source.document_id+'?page='+source.page+'&text='+encodeURIComponent(source.excerpt)">{{ t('第 {page} 页', 'page {page}', { page: source.page }) }} ↗</router-link><el-button v-if="canRun&&mode==='edit'" size="small" text @click="insertSource(source)">{{ t('插入引用', 'Insert citation') }}</el-button></div></div></aside>
        </div>
        <el-dialog v-model="versionsOpen" :title="t('综述版本历史', 'Review version history')" width="min(780px,95vw)"><div v-for="v in versions" :key="v.revision" class="revision-card"><div class="row"><b>{{ t('修订 {n}', 'Revision {n}', { n: v.revision }) }}</b><span class="subtle">{{v.created_at}}</span><div class="spacer"/><el-button v-if="canRun&&v.revision!==result.revision" size="small" @click="restoreVersion(v)">{{ t('恢复为新修订', 'Restore as new revision') }}</el-button></div><pre>{{ localizeGeneratedContent(v.draft) }}</pre></div></el-dialog>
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
import { i18n, t } from '../i18n'
import { localizeGeneratedContent } from '../content-i18n'

const props = defineProps<{ project: any }>()
const base = computed(() => `/projects/${props.project.id}`)
const canRun = computed(() => props.project.my_role !== 'viewer')
const params = reactive({ year_from: undefined as number | undefined, year_to: undefined as number | undefined, time_weight: 0.3, k: undefined as number | undefined })
const busy = ref(false)
const error = ref('')
const result = ref<any>(null)
const runs = ref<any[]>([])
const draft = ref('')
const editableDraft = computed({
  get: () => (i18n.locale === 'en' ? localizeGeneratedContent(draft.value) : draft.value),
  set: (value: string) => { draft.value = value },
})
const mode = ref<'preview' | 'edit'>('preview')
const versionsOpen=ref(false),versions=ref<any[]>([])
const years = computed(() => Object.keys(result.value?.corpus_by_year || {}).map(Number))

const shareOption = computed(() => ({
  tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${(v * 100).toFixed(0)}%` },
  legend: { type: 'scroll', bottom: 0 },
  grid: { left: 40, right: 16, top: 16, bottom: 48 },
  xAxis: { type: 'category', data: years.value },
  yAxis: { type: 'value', max: 1, axisLabel: { formatter: (v: number) => `${v * 100}%` } },
  series: (result.value?.topics || []).map((topic: any) => ({
    name: topic.label, type: 'line', symbolSize: 7,
    data: years.value.map((y) => topic.trend.shares[y] ?? topic.trend.shares[String(y)] ?? 0),
  })),
}))

const yearOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { type: 'scroll', bottom: 0 },
  grid: { left: 40, right: 16, top: 16, bottom: 48 },
  xAxis: { type: 'category', data: years.value },
  yAxis: { type: 'value', minInterval: 1 },
  series: (result.value?.topics || []).map((topic: any) => ({
    name: topic.label, type: 'bar', stack: 'total', data: years.value.map((y) => topic.by_year[y] ?? topic.by_year[String(y)] ?? 0),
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
    ElMessage.success(t('草稿已保存', 'Draft saved'))
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function showVersions(){try{versions.value=await api.get(base.value+'/reviews/'+result.value.id+'/revisions');versionsOpen.value=true}catch(e){ElMessage.error(errorText(e))}}
async function restoreVersion(v:any){draft.value=v.draft;await saveDraft();versionsOpen.value=false}
async function exportBib(){try{download('review-'+result.value.id+'.bib',await api.get(base.value+'/reviews/'+result.value.id+'/bibtex'),'text/plain;charset=utf-8')}catch(e){ElMessage.error(errorText(e))}}
function insertSource(s:any){draft.value+='\n\n- '+s.excerpt+' ['+s.marker+']'}
function exportDraft() { download(`review-${result.value.id}.md`, editableDraft.value) }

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
