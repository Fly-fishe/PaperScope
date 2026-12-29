<template>
  <TopBar />
  <div class="page">
    <div class="page-head">
      <div>
        <h1>{{ t('实验评价', 'Evaluation') }}</h1>
        <div class="subtle">
          {{ t('所有数字来自', 'All numbers come from real runs of') }} <span class="mono">experiments/run_all.py</span> {{ t('的真实运行：固定语料（SHA-256 校验）、固定标注文件、开发集选参、测试集报告。', ': a fixed corpus (SHA-256 verified), fixed annotation files, dev-set tuning, and a test-set report.') }}
        </div>
      </div>
      <div class="row">
        <el-select v-model="runId" :aria-label="t('评测运行记录', 'Evaluation runs')" style="width: 220px" @change="load">
          <el-option value="latest" :label="t('最新一次运行', 'Latest run')" />
          <el-option v-for="r in runs" :key="r.id" :value="r.id" :label="`${r.id}`" />
        </el-select>
        <el-button v-if="session.user?.role === 'admin'" :loading="starting" @click="start">{{ t('重新运行实验', 'Re-run experiments') }}</el-button>
      </div>
    </div>
    <el-alert v-if="error" :title="error" type="info" show-icon :closable="false">
      <span class="mono">python experiments/run_all.py</span>
    </el-alert>
    <el-skeleton v-else-if="!data" :rows="10" animated />
    <template v-else>
      <div class="grid grid-4">
        <div class="panel stat"><b>{{ data.corpus.documents }}</b><span>{{ t('论文（{n} 页）', 'Papers ({n} pages)', { n: data.corpus.pages }) }}</span></div>
        <div class="panel stat"><b>{{ r.queries.dev }} / {{ r.queries.test }}</b><span>{{ t('检索问题（开发 / 测试）', 'Retrieval queries (dev / test)') }}</span></div>
        <div class="panel stat"><b>{{ (data.elapsed_ms / 1000).toFixed(1) }} s</b><span>{{ t('实验耗时（索引 {s} s）', 'Experiment time (indexing {s} s)', { s: (data.ingest_ms / 1000).toFixed(1) }) }}</span></div>
        <div class="panel stat"><b>{{ data.created_at?.replace('T', ' ') }}</b><span>{{ t('运行时间', 'Run time') }}</span></div>
      </div>

      <el-tabs v-model="tab" class="tabs">
        <el-tab-pane :label="t('M2 检索', 'M2 Retrieval')" name="retrieval">
          <div class="panel">
            <h3>{{ t('测试集：基线与改进方法（文档级相关性）', 'Test set: baselines vs improved method (document-level relevance)') }}</h3>
            <EChart :option="retrievalOption" height="340px" />
            <el-table :data="retrievalRows" size="small" style="margin-top: 12px">
              <el-table-column prop="name" :label="t('方法', 'Method')" min-width="200" />
              <el-table-column v-for="m in metricsList" :key="m" :label="m" width="96">
                <template #default="{ row }"><span :class="{ best: row.test[m] === best[m] }">{{ fmt(row.test[m]) }}</span></template>
              </el-table-column>
              <el-table-column :label="t('有效证据@10', 'Useful evidence@10')" width="110"><template #default="{ row }">{{ fmt(row.test['useful_evidence@10'], 2) }}</template></el-table-column>
              <el-table-column :label="t('重复页比例', 'Duplicate page ratio')" width="100"><template #default="{ row }">{{ pct(row.test.duplicate_ratio, 0) }}</template></el-table-column>
              <el-table-column :label="t('开发集 nDCG@10', 'Dev nDCG@10')" width="130"><template #default="{ row }">{{ row.dev ? fmt(row.dev['ndcg@10']) : '—' }}</template></el-table-column>
            </el-table>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel"><h3>{{ t('按问题类型的 nDCG@10（测试集）', 'nDCG@10 by query type (test set)') }}</h3><EChart :option="kindOption" height="300px" /></div>
            <div class="panel">
              <h3>{{ t('开发集选出的 α 基准值', 'α baseline values tuned on the dev set') }}</h3>
              <el-table :data="Object.keys(r.tuned_alpha).map((k) => ({ k, d: r.default_alpha[k], t: r.tuned_alpha[k] }))" size="small">
                <el-table-column :label="t('问题类型', 'Query type')"><template #default="{ row }">{{ QTYPE[row.k] }}</template></el-table-column>
                <el-table-column prop="d" :label="t('默认', 'Default')" />
                <el-table-column prop="t" :label="t('调参后', 'Tuned')" />
              </el-table>
              <p class="subtle">{{ r.note }}</p>
            </div>
          </div>
          <div class="panel" style="margin-top: 16px">
            <h3>{{ t('失败与差异案例（测试集，MRR < 1）', 'Failures and differences (test set, MRR < 1)') }}</h3>
            <el-table :data="r.cases" size="small">
              <el-table-column prop="query" :label="t('问题', 'Query')" min-width="300" />
              <el-table-column :label="t('标注相关', 'Gold relevant')" min-width="150"><template #default="{ row }">{{ Object.keys(row.relevant).join(t('，', ', ')) }}</template></el-table-column>
              <el-table-column :label="t('BM25 前 3', 'BM25 top 3')" min-width="170"><template #default="{ row }">{{ row.bm25_top.join(t('，', ', ')) }}{{ t('（{v}）', ' ({v})', { v: row.bm25_mrr }) }}</template></el-table-column>
              <el-table-column :label="t('动态融合前 3', 'Dynamic fusion top 3')" min-width="170"><template #default="{ row }">{{ row.dynamic_top.join(t('，', ', ')) }}{{ t('（{v}）', ' ({v})', { v: row.dynamic_mrr }) }}</template></el-table-column>
            </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="t('M1 分块', 'M1 Chunking')" name="chunking">
          <div class="panel">
            <h3>{{ t('固定窗口（基线） vs 结构感知自适应分块', 'Fixed window (baseline) vs structure-aware adaptive chunking') }}</h3>
            <el-table :data="chunkRows" size="small">
              <el-table-column prop="label" :label="t('指标', 'Metric')" min-width="200" />
              <el-table-column prop="fixed" :label="t('固定窗口', 'Fixed window')" />
              <el-table-column prop="structural" :label="t('结构感知', 'Structure-aware')" />
            </el-table>
            <p class="subtle">{{ t('检索指标使用测试集；结构分块默认排除参考文献章节。', 'Retrieval metrics use the test set; structural chunking excludes the references section by default.') }}</p>
          </div>
          <div class="panel" style="margin-top: 16px"><h3>{{ t('结构分块的章节分布', 'Section distribution of structural chunks') }}</h3><EChart :option="sectionOption" height="280px" /></div>
        </el-tab-pane>

        <el-tab-pane :label="t('M3 问答', 'M3 QA')" name="answers">
          <div class="grid grid-4">
            <div class="panel stat"><b>{{ a.answered }}/{{ a.in_domain }}</b><span>{{ t('库内问题已回答', 'In-corpus questions answered') }}</span></div>
            <div class="panel stat"><b>{{ pct(a.citation_precision) }}</b><span>{{ t('引用准确率（被引论文属于标注相关）', 'Citation precision (cited paper is gold-relevant)') }}</span></div>
            <div class="panel stat"><b>{{ pct(a.primary_source_recall) }}</b><span>{{ t('主要来源召回率', 'Primary source recall') }}</span></div>
            <div class="panel stat"><b>{{ pct(a.verified_rate) }}</b><span>{{ t('引用回源核验通过率', 'Citation verification pass rate') }}</span></div>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel">
              <h3>{{ t('证据评分 vs 引用准确率', 'Evidence score vs citation precision') }}</h3>
              <EChart :option="scatterOption" height="300px" />
              <p class="subtle">{{ t('Spearman ρ = {rho}（开发 {dev}，测试 {test}）。引用准确率多数为 1，区分度有限；评分不能当作正确概率使用。', 'Spearman ρ = {rho} (dev {dev}, test {test}). Citation precision is mostly 1, so discriminative power is limited; the score is not a calibrated probability of correctness.', { rho: fmt(a.confidence_vs_precision_spearman), dev: fmt(a.spearman_by_split?.dev), test: fmt(a.spearman_by_split?.test) }) }}</p>
              <p v-for="h in a.history || []" :key="h.version" class="subtle">{{ t('早期版本 {version}：测试集 ρ = {rho}，{finding}。', 'Earlier version {version}: test ρ = {rho}, {finding}.', { version: h.version, rho: h.test_spearman, finding: h.finding }) }}</p>
            </div>
            <div class="panel">
              <h3>{{ t('库外问题拒答', 'Out-of-corpus refusal') }}</h3>
              <div v-for="o in a.out_of_corpus" :key="o.question" class="row oc">
                <el-tag size="small" :type="o.status === 'insufficient_evidence' ? 'success' : 'danger'">
                  {{ o.status === 'insufficient_evidence' ? t('已拒答', 'Refused') : t('误答', 'Wrongly answered') }}</el-tag>{{ o.question }}
              </div>
              <p class="subtle">{{ a.note }}</p>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="t('M4 观点', 'M4 Stance')" name="stance">
          <div class="grid grid-4">
            <div class="panel stat"><b>{{ fmt(s.fine.macro_f1) }}</b><span>{{ t('五类关系 Macro-F1', '5-way stance Macro-F1') }}</span></div>
            <div class="panel stat"><b>{{ fmt(s.coarse.macro_f1) }}</b><span>{{ t('三类（支持/反驳/中立）Macro-F1', '3-way (support/refute/neutral) Macro-F1') }}</span></div>
            <div class="panel stat"><b>{{ pct(s.conflict_agreement, 0) }}</b><span>{{ t('冲突等级一致率（{n} 个主张）', 'Conflict-level agreement ({n} claims)', { n: s.conflict_levels.length }) }}</span></div>
            <div class="panel stat"><b>{{ pct(s.citation_completeness, 0) }}</b><span>{{ t('报告引用完整率', 'Report citation completeness') }}</span></div>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel"><h3>{{ t('混淆矩阵（行：标注，列：预测）', 'Confusion matrix (rows: gold, cols: predicted)') }}</h3><EChart :option="confusionOption" height="340px" /></div>
            <div class="panel">
              <h3>{{ t('逐篇判定', 'Per-pair judgments') }}</h3>
              <el-table :data="s.pairs" size="small" max-height="340">
                <el-table-column prop="claim" :label="t('主张', 'Claim')" width="56" />
                <el-table-column prop="paper" :label="t('论文', 'Paper')" width="130" />
                <el-table-column :label="t('标注', 'Gold')" width="96"><template #default="{ row }">{{ STANCE[row.gold].text }}</template></el-table-column>
                <el-table-column :label="t('预测', 'Predicted')" width="96">
                  <template #default="{ row }"><span :class="row.gold === row.predicted ? 'ok' : 'bad'">{{ STANCE[row.predicted].text }}</span></template>
                </el-table-column>
                <el-table-column prop="evidence" :label="t('证据句', 'Evidence sentence')" min-width="240" show-overflow-tooltip />
              </el-table>
            </div>
          </div>
          <p class="subtle">{{ t('标注由开发者依据论文主要结论事先给出，正式使用前需要第二位标注者复核。规则分类器是可离线运行的基线；配置大模型后可切换为模型分类。', 'Gold labels were assigned by the developer from each paper\'s main conclusions and need a second annotator to review before formal use. The rule classifier is an offline baseline; a configured LLM can be used for model-based classification.') }}</p>
        </el-tab-pane>

        <el-tab-pane :label="t('M5 主题', 'M5 Topics')" name="topics">
          <div class="panel">
            <h3>{{ t('仅语义聚类（基线） vs 语义 + 时间权重', 'Semantic-only clustering (baseline) vs semantic + time weight') }}</h3>
            <el-table :data="topicRows" size="small">
              <el-table-column prop="label" :label="t('设置', 'Setting')" min-width="220" />
              <el-table-column prop="k" :label="t('主题数', 'Topics')" width="80" />
              <el-table-column :label="t('轮廓系数', 'Silhouette')" width="100"><template #default="{ row }">{{ fmt(row.silhouette) }}</template></el-table-column>
              <el-table-column :label="t('主题一致性 NPMI', 'Topic coherence (NPMI)')" width="140"><template #default="{ row }">{{ fmt(row.coherence) }}</template></el-table-column>
              <el-table-column :label="t('主题内年份标准差', 'Within-topic year std')" width="140"><template #default="{ row }">{{ fmt(row.year_spread, 2) }}</template></el-table-column>
              <el-table-column :label="t('重复主题率', 'Duplicate topic rate')" width="100"><template #default="{ row }">{{ pct(row.duplicate_topic_rate, 0) }}</template></el-table-column>
            </el-table>
            <p class="subtle">{{ t('轮廓系数在纯语义空间计算，天然偏向仅语义基线；时间权重换来的是主题内部年份更集中（年份标准差下降）。', 'Silhouette is computed in pure semantic space and inherently favors the semantic-only baseline; time weighting trades this for more concentrated years within topics (lower year std).') }}</p>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel"><h3>{{ t('时间权重 λ 扫描', 'Time weight λ sweep') }}</h3><EChart :option="sweepOption" height="280px" /></div>
            <div class="panel">
              <h3>{{ t('趋势判断与人工判断一致率：{v}', 'Trend agreement with manual judgment: {v}', { v: pct(topics.trend_agreement, 0) }) }}</h3>
              <el-table :data="topics.trend_cases" size="small">
                <el-table-column prop="tag" :label="t('标签', 'Tag')" min-width="160" />
                <el-table-column :label="t('人工', 'Manual')" width="90"><template #default="{ row }">{{ TREND[row.expected]?.text }}</template></el-table-column>
                <el-table-column :label="t('系统', 'System')" width="90">
                  <template #default="{ row }"><span :class="row.expected === row.predicted ? 'ok' : 'bad'">{{ TREND[row.predicted]?.text }}</span></template>
                </el-table-column>
                <el-table-column :label="t('斜率', 'Slope')" width="80"><template #default="{ row }">{{ fmt(row.slope) }}</template></el-table-column>
              </el-table>
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import TopBar from '../components/TopBar.vue'
import EChart from '../components/EChart.vue'
import { api, errorText, session } from '../api'
import { t } from '../i18n'
import { METHOD, QTYPE, SECTION, STANCE, TREND, fmt, pct } from '../labels'

const data = ref<any>(null)
const runs = ref<any[]>([])
const runId = ref('latest')
const error = ref('')
const tab = ref('retrieval')
const starting = ref(false)
const metricsList = ['recall@5', 'recall@10', 'mrr', 'ndcg@10']
const r = computed(() => data.value.retrieval)
const a = computed(() => data.value.answers)
const s = computed(() => data.value.stance)
const topics = computed(() => data.value.topics)

const retrievalRows = computed(() => Object.entries(r.value.methods).map(([key, v]: [string, any]) => ({
  key, name: METHOD[key] || key, test: v.test.summary, dev: v.dev?.summary })))
const best = computed(() => Object.fromEntries(metricsList.map((m) => [m, Math.max(...retrievalRows.value.map((x) => x.test[m]))])))
const mainMethods = ['bm25', 'dense_lsa', 'fixed_fusion', 'dynamic_default', 'dynamic_tuned']

const retrievalOption = computed(() => ({
  tooltip: { trigger: 'axis' }, legend: { bottom: 0, type: 'scroll' },
  grid: { left: 44, right: 12, top: 16, bottom: 56 },
  xAxis: { type: 'category', data: metricsList },
  yAxis: { type: 'value', min: 0.8, max: 1, interval: 0.05 },
  series: mainMethods.map((m) => ({ name: METHOD[m], type: 'bar', data: metricsList.map((k) => r.value.methods[m].test.summary[k]) })),
}))

const kindOption = computed(() => {
  const kinds = Object.keys(r.value.methods.bm25.test.summary.by_kind)
  const names: Record<string, string> = {
    factual: t('事实', 'Factual'), paraphrase: t('改写', 'Paraphrase'), comparative: t('对比', 'Comparative'),
    survey: t('综述', 'Survey'), controversial: t('争议', 'Controversial'),
  }
  return {
    tooltip: { trigger: 'axis' }, legend: { bottom: 0, type: 'scroll' },
    grid: { left: 44, right: 12, top: 16, bottom: 56 },
    xAxis: { type: 'category', data: kinds.map((k) => names[k] || k) },
    yAxis: { type: 'value', min: 0.5, max: 1 },
    series: ['bm25', 'dense_lsa', 'dynamic_tuned'].map((m) => ({ name: METHOD[m], type: 'bar',
      data: kinds.map((k) => r.value.methods[m].test.summary.by_kind[k]['ndcg@10']) })),
  }
})

const chunkRows = computed(() => {
  const c = data.value.chunking.strategies
  const row = (label: string, f: (x: any) => any) => ({ label, fixed: f(c.fixed), structural: f(c.structural) })
  return [
    row(t('证据块数量', 'Evidence chunks'), (x) => x.chunks),
    row(t('平均块长度（词）', 'Avg chunk length (words)'), (x) => x.avg_words),
    row(t('短块（< 30 词）', 'Short chunks (< 30 words)'), (x) => x.short_chunks),
    row(t('索引文本量', 'Indexed text size'), (x) => `${(x.text_bytes / 1024).toFixed(0)} KB`),
    row(t('分块耗时', 'Chunking time'), (x) => `${x.chunk_ms} ms`),
    row('BM25 nDCG@10', (x) => fmt(x.bm25['ndcg@10'])), row('BM25 Recall@5', (x) => fmt(x.bm25['recall@5'])),
    row(t('动态融合 nDCG@10', 'Dynamic fusion nDCG@10'), (x) => fmt(x.dynamic['ndcg@10'])),
    row(t('动态融合 有效证据@10', 'Dynamic fusion useful evidence@10'), (x) => fmt(x.dynamic['useful_evidence@10'], 2)),
  ]
})

const sectionOption = computed(() => ({
  tooltip: { trigger: 'axis' }, grid: { left: 44, right: 12, top: 16, bottom: 28 },
  xAxis: { type: 'category', data: data.value.chunking.structural_sections.map((x: any) => SECTION[x.section] || x.section) },
  yAxis: { type: 'value' }, series: [{ type: 'bar', data: data.value.chunking.structural_sections.map((x: any) => x.chunks) }],
}))

const scatterOption = computed(() => ({
  tooltip: { formatter: (p: any) => t('{name}<br/>评分 {score} · 准确率 {precision}', '{name}<br/>Score {score} · Precision {precision}', { name: p.data[2], score: p.data[0], precision: p.data[1] }) },
  grid: { left: 44, right: 16, top: 16, bottom: 36 },
  xAxis: { type: 'value', name: t('证据评分', 'Evidence score'), min: 0.5, max: 0.9 },
  yAxis: { type: 'value', name: t('引用准确率', 'Citation precision'), min: 0, max: 1.05 },
  series: [{ type: 'scatter', symbolSize: 10,
    data: a.value.cases.filter((c: any) => c.confidence !== null && c.citation_precision !== null)
      .map((c: any) => [c.confidence, Number(c.citation_precision.toFixed(2)), c.id]) }],
}))

const confusionOption = computed(() => {
  const labels = Object.keys(s.value.fine.confusion)
  const cells: number[][] = []
  labels.forEach((g, i) => labels.forEach((p, j) => cells.push([j, i, s.value.fine.confusion[g][p]])))
  return {
    tooltip: { formatter: (p: any) => t('标注 {gold} → 预测 {pred}：{count}', 'Gold {gold} → predicted {pred}: {count}', { gold: STANCE[labels[p.data[1]]].text, pred: STANCE[labels[p.data[0]]].text, count: p.data[2] }) },
    grid: { left: 90, right: 16, top: 10, bottom: 70 },
    xAxis: { type: 'category', data: labels.map((l) => STANCE[l].text), axisLabel: { rotate: 30 } },
    yAxis: { type: 'category', data: labels.map((l) => STANCE[l].text) },
    visualMap: { min: 0, max: Math.max(...cells.map((c) => c[2]), 1), show: false, inRange: { color: ['#f4f6fa', '#2f5bea'] } },
    series: [{ type: 'heatmap', data: cells, label: { show: true } }],
  }
})

const topicRows = computed(() => [
  { label: t('自动选 k：仅语义', 'Auto k: semantic only'), ...topics.value.variants.baseline_semantic },
  { label: t('自动选 k：语义 + 时间', 'Auto k: semantic + time'), ...topics.value.variants.time_weighted },
  ...(topics.value.same_k_variants ? [
    { label: t('相同 k：仅语义', 'Fixed k: semantic only'), ...topics.value.same_k_variants.baseline_semantic },
    { label: t('相同 k：语义 + 时间', 'Fixed k: semantic + time'), ...topics.value.same_k_variants.time_weighted }] : []),
])

const sweepOption = computed(() => {
  const keys = Object.keys(topics.value.time_weight_sweep)
  return {
    tooltip: { trigger: 'axis' }, legend: { bottom: 0 }, grid: { left: 44, right: 12, top: 16, bottom: 48 },
    xAxis: { type: 'category', data: keys.map((k) => `λ=${k}`) }, yAxis: { type: 'value' },
    series: [
      ['silhouette', t('轮廓系数', 'Silhouette')],
      ['coherence', t('一致性', 'Coherence')],
      ['year_spread', t('年份标准差', 'Year std')],
    ].map(([k, name]) => ({
      name, type: 'line', data: keys.map((x) => topics.value.time_weight_sweep[x][k]) })),
  }
})

async function load() {
  error.value = ''
  data.value = null
  try { data.value = await api.get(`/evaluation/runs/${runId.value}`) } catch (e) { error.value = errorText(e) }
}

async function start() {
  starting.value = true
  try {
    await api.post('/evaluation/runs')
    ElMessage.success(t('实验已在后台运行，约 1 分钟后刷新查看', 'Experiments are running in the background. Refresh in about a minute.'))
  } catch (e) { ElMessage.error(errorText(e)) } finally { starting.value = false }
}

onMounted(async () => {
  load()
  try { runs.value = await api.get('/evaluation/runs') } catch { runs.value = [] }
})
</script>

<style scoped>
.tabs { margin-top: 16px; }
.best { font-weight: 700; color: var(--accent); }
.ok { color: var(--ok); }
.bad { color: var(--bad); font-weight: 600; }
.oc { margin-bottom: 8px; font-size: 13px; }
</style>
