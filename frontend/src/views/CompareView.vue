<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>{{ t('多论文观点比较与冲突分析', 'Multi-paper stance comparison and conflict analysis') }}</h2>
        <div class="subtle">{{ t('输入一个研究主张，系统在每篇论文中检索最相关的观点句，判断其与主张的关系，并按证据强度给出争议等级。', 'Enter a research claim. The system retrieves the most relevant stance sentence from each paper, classifies its relation to the claim, and assigns a conflict level based on evidence strength.') }}</div>
      </div>
    </div>
    <div class="layout">
      <div class="panel form">
        <h3>{{ t('研究主张', 'Research claim') }}</h3>
        <el-input v-model="claim" type="textarea" :rows="3" :placeholder="t('例如 Dense retrievers outperform BM25 for passage retrieval.', 'e.g. Dense retrievers outperform BM25 for passage retrieval.')" />
        <div class="row" style="margin-top: 8px">
          <el-button v-for="s in samples" :key="s" size="small" round @click="claim = s">{{ s.slice(0, 36) }}…</el-button>
        </div>
        <h3>{{ t('选择论文（至少 2 篇）', 'Select papers (at least 2)') }}</h3>
        <el-select v-model="selected" :aria-label="t('选择要比较的论文', 'Select papers to compare')" multiple filterable style="width: 100%" :placeholder="t('选择要比较的论文', 'Select papers to compare')">
          <el-option v-for="d in documents" :key="d.id" :label="t('{title}（{year}）', '{title} ({year})', { title: d.title, year: d.year || 'n.d.' })" :value="d.id" />
        </el-select>
        <div class="row" style="margin-top: 12px">
          <el-select v-model="engine" :aria-label="t('比较引擎', 'Comparison engine')" style="width: 180px">
            <el-option value="rules" :label="t('规则分类器（离线）', 'Rule-based (offline)')" />
            <el-option value="llm" :label="t('大模型分类', 'LLM classification')" :disabled="!llm" />
          </el-select>
          <div class="spacer" />
          <el-button type="primary" :loading="busy" :disabled="claim.trim().length < 5 || selected.length < 2 || !canRun" @click="run">{{ t('开始比较', 'Start comparison') }}</el-button>
        </div>
        <h3>{{ t('历史比较', 'Comparison history') }}</h3>
        <div v-if="!history.length" class="subtle">{{ t('暂无', 'None yet') }}</div>
        <div v-for="h in history" :key="h.id" class="history" @click="openRun(h.id)">
          <el-tag size="small" :type="CONFLICT[h.level]?.type">{{ CONFLICT[h.level]?.text || h.label }}</el-tag>
          <span class="clamp">{{ h.claim }}</span>
        </div>
      </div>

      <div class="result">
        <el-alert v-if="error" :title="error" type="error" show-icon />
        <div v-if="!result && !busy" class="panel empty">{{ t('选择论文并输入主张后开始比较。', 'Select papers and enter a claim to start a comparison.') }}</div>
        <el-skeleton v-if="busy" :rows="6" animated class="panel" />
        <template v-if="result && !busy">
          <div class="panel">
            <div class="row">
              <el-tag size="large" :type="CONFLICT[result.conflict.level].type" effect="dark">{{ CONFLICT[result.conflict.level].text }}</el-tag>
              <b>{{ result.claim }}</b>
              <div class="spacer" />
              <el-button size="small" @click="exportReport">{{ t('导出报告', 'Export report') }}</el-button>
            </div>
            <div class="basis subtle">
              {{ t('支持方权重 {v}', 'Support weight {v}', { v: result.conflict.basis.support_weight }) }} · {{ t('反驳方权重 {v}', 'Oppose weight {v}', { v: result.conflict.basis.oppose_weight }) }}
              <span v-if="result.conflict.basis.balance_ratio !== undefined"> · {{ t('平衡比 {v}', 'Balance ratio {v}', { v: result.conflict.basis.balance_ratio }) }}</span>
              · {{ t('有效论文 {a}/{b}', 'Informative papers {a}/{b}', { a: result.conflict.basis.informative_papers, b: result.conflict.basis.papers }) }}
              · {{ t('引用核验 {v}', 'Citation verification {v}', { v: pct(result.citation_completeness, 0) }) }}
              <div>{{ result.conflict.basis.rule }}</div>
            </div>
            <el-alert v-for="w in result.warnings" :key="w" :title="w" type="warning" :closable="false" />
          </div>
          <div class="grid grid-2">
            <div class="panel"><h3>{{ t('结论分布', 'Stance distribution') }}</h3><EChart :option="distributionOption" height="240px" /></div>
            <div class="panel"><h3>{{ t('论文关系', 'Paper relations') }}</h3><EChart :option="graphOption" height="240px" /></div>
          </div>
          <div class="panel">
            <h3>{{ t('观点对照表', 'Stance comparison table') }}</h3>
            <div v-for="(p, i) in result.papers" :key="p.document_id" class="paper">
              <div class="row">
                <el-tag :color="STANCE[p.label].color" effect="dark" style="border: none">{{ STANCE[p.label].text }}</el-tag>
                <b>{{ p.title }}</b><span class="subtle">{{ t('（{year}）', ' ({year})', { year: p.year || 'n.d.' }) }}</span>
                <div class="spacer" />
                <span class="subtle">{{ t('相关度 {relevance} · 来源质量 {quality} · 强度 {strength}', 'Relevance {relevance} · Source quality {quality} · Strength {strength}', { relevance: p.relevance, quality: p.quality, strength: p.strength }) }}</span>
              </div>
              <div v-if="p.evidence" class="excerpt" @click="open(p)">
                [{{ i + 1 }}] {{ p.claim_text }}
                <span class="subtle"> — p.{{ p.evidence.page }}{{ t('，{status}，点击查看原文', ', {status}, click to view source', { status: p.evidence.verified ? t('已核验', 'verified') : t('未核验', 'unverified') }) }}</span>
              </div>
              <div class="row subtle detail">
                <span>{{ t('判定依据：{v}', 'Rationale: {v}', { v: p.reason }) }}</span>
                <span v-if="p.conditions.length">{{ t('条件：{v}', 'Conditions: {v}', { v: p.conditions.join(t('；', '; ')) }) }}</span>
                <span v-if="p.metrics.length">{{ t('指标：{v}', 'Metrics: {v}', { v: p.metrics.join(t('，', ', ')) }) }}</span>
                <span v-if="p.objects.length">{{ t('对象：{v}', 'Objects: {v}', { v: p.objects.join(t('，', ', ')) }) }}</span>
              </div>
              <div v-if="p.cues.length" class="row"><el-tag v-for="c in p.cues" :key="c" size="small" effect="plain">{{ c }}</el-tag></div>
            </div>
          </div>
        </template>
      </div>
    </div>
    <SourceViewer :target="source" @close="source = null" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import EChart from '../components/EChart.vue'
import SourceViewer, { type SourceTarget } from '../components/SourceViewer.vue'
import { api, download, errorText } from '../api'
import { t } from '../i18n'
import { CONFLICT, STANCE, pct } from '../labels'

const props = defineProps<{ project: any }>()
const base = computed(() => `/projects/${props.project.id}`)
const canRun = computed(() => props.project.my_role !== 'viewer')
const documents = ref<any[]>([])
const history = ref<any[]>([])
const claim = ref('')
const selected = ref<number[]>([])
const engine = ref('rules')
const llm = ref(false)
const busy = ref(false)
const error = ref('')
const result = ref<any>(null)
const source = ref<SourceTarget | null>(null)
const samples = [
  'Dense retrievers outperform BM25 for passage retrieval.',
  'Providing more retrieved documents to a language model always improves its performance.',
  'Large language models can improve retrieval without relevance labels.',
]

const distributionOption = computed(() => {
  const entries = Object.entries(result.value?.distribution || {}).filter(([, n]) => (n as number) > 0)
  return {
    tooltip: { trigger: 'item' },
    series: [{ type: 'pie', radius: ['40%', '70%'], label: { formatter: '{b}: {c}' },
               data: entries.map(([k, n]) => ({ name: STANCE[k].text, value: n, itemStyle: { color: STANCE[k].color } })) }],
  }
})

const graphOption = computed(() => {
  const papers = result.value?.papers || []
  const colors: Record<string, string> = { consistent: '#1f9d55', conflict: '#d64545', conditional_conflict: '#e08a1e', neutral: '#c4cad6', condition_unknown:'#8b9aa6', condition_different:'#7d78d3', unrelated: '#e3e7ef' }
  const names: Record<string, string> = {
    consistent: t('一致', 'Consistent'), conflict: t('冲突', 'Conflict'),
    conditional_conflict: t('条件性冲突', 'Conditional conflict'), neutral: t('中立', 'Neutral'),
    condition_unknown: t('条件未知', 'Unknown condition'), condition_different: t('条件不同', 'Different conditions'),
    unrelated: t('无关', 'Unrelated'),
  }
  return {
    tooltip: { formatter: (p: any) => p.dataType === 'edge' ? names[p.data.relation] : p.data.fullName },
    series: [{
      type: 'graph', layout: 'circular', roam: false, symbolSize: 34, label: { show: true, fontSize: 10, formatter: (p: any) => p.data.short },
      data: papers.map((p: any) => ({ id: String(p.document_id), short: shortTitle(p.title), fullName: p.title,
                                      itemStyle: { color: STANCE[p.label].color } })),
      links: (result.value?.pairs || []).filter((l: any) => l.relation !== 'unrelated').map((l: any) => ({
        source: String(l.a), target: String(l.b), relation: l.relation,
        lineStyle: { color: colors[l.relation], width: l.relation.includes('conflict') ? 3 : 1.5, type: l.relation === 'neutral' ? 'dashed' : 'solid' } })),
    }],
  }
})

function shortTitle(title: string) {
  const head = title.split(/[:：]/)[0]
  return head.length <= 18 ? head : head.split(/\s+/).slice(0, 2).join(' ')
}

async function load() {
  try {
    const [docs, runs, system] = await Promise.all([api.get(`${base.value}/documents?status=indexed`), api.get(`${base.value}/comparisons`), api.get('/system')])
    documents.value = docs
    history.value = runs
    llm.value = system.engines.llm
  } catch (e) { error.value = errorText(e) }
}

async function run() {
  busy.value = true
  error.value = ''
  try {
    result.value = await api.post(`${base.value}/comparisons`, { claim: claim.value, document_ids: selected.value, engine: engine.value })
    history.value = await api.get(`${base.value}/comparisons`)
  } catch (e) { error.value = errorText(e) } finally { busy.value = false }
}

async function openRun(id: number) {
  try {
    result.value = await api.get(`${base.value}/comparisons/${id}`)
    claim.value = result.value.claim
    selected.value = result.value.papers.map((p: any) => p.document_id)
  } catch (e) { ElMessage.error(errorText(e)) }
}

function open(p: any) {
  const ev = p.evidence
  source.value = { projectId: props.project.id, documentId: p.document_id, page: ev.page, charStart: ev.char_start, charEnd: ev.char_end,
                   title: p.title, fileType: ev.file_type, locationUnit: ev.location_unit }
}

function exportReport() { download(`comparison-${result.value.id}.md`, result.value.report) }

onMounted(load)
</script>

<style scoped>
.layout { display: grid; grid-template-columns: 340px minmax(0, 1fr); gap: 16px; align-items: start; }
.form h3 { margin-top: 16px; }
.result { display: flex; flex-direction: column; gap: 16px; }
.basis { margin: 10px 0; line-height: 1.7; }
.paper { border-bottom: 1px solid var(--line); padding: 12px 0; display: flex; flex-direction: column; gap: 8px; }
.paper .excerpt { cursor: pointer; }
.detail { gap: 16px; }
.history { display: flex; gap: 8px; align-items: center; padding: 6px; border-radius: 6px; cursor: pointer; font-size: 13px; }
.history:hover { background: var(--accent-soft); }
.clamp { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 960px) { .layout { grid-template-columns: minmax(0, 1fr); } }
</style>
