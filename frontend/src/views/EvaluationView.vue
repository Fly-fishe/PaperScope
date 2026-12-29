<template>
  <TopBar />
  <div class="page">
    <div class="page-head">
      <div>
        <h1>实验评价</h1>
        <div class="subtle">
          所有数字来自 <span class="mono">experiments/run_all.py</span> 的真实运行：固定语料（SHA-256 校验）、固定标注文件、开发集选参、测试集报告。
        </div>
      </div>
      <div class="row">
        <el-select v-model="runId" aria-label="评测运行记录" style="width: 220px" @change="load">
          <el-option value="latest" label="最新一次运行" />
          <el-option v-for="r in runs" :key="r.id" :value="r.id" :label="`${r.id}`" />
        </el-select>
        <el-button v-if="session.user?.role === 'admin'" :loading="starting" @click="start">重新运行实验</el-button>
      </div>
    </div>
    <el-alert v-if="error" :title="error" type="info" show-icon :closable="false">
      <span class="mono">python experiments/run_all.py</span>
    </el-alert>
    <el-skeleton v-else-if="!data" :rows="10" animated />
    <template v-else>
      <div class="grid grid-4">
        <div class="panel stat"><b>{{ data.corpus.documents }}</b><span>论文（{{ data.corpus.pages }} 页）</span></div>
        <div class="panel stat"><b>{{ r.queries.dev }} / {{ r.queries.test }}</b><span>检索问题（开发 / 测试）</span></div>
        <div class="panel stat"><b>{{ (data.elapsed_ms / 1000).toFixed(1) }} s</b><span>实验耗时（索引 {{ (data.ingest_ms / 1000).toFixed(1) }} s）</span></div>
        <div class="panel stat"><b>{{ data.created_at?.replace('T', ' ') }}</b><span>运行时间</span></div>
      </div>

      <el-tabs v-model="tab" class="tabs">
        <el-tab-pane label="M2 检索" name="retrieval">
          <div class="panel">
            <h3>测试集：基线与改进方法（文档级相关性）</h3>
            <EChart :option="retrievalOption" height="340px" />
            <el-table :data="retrievalRows" size="small" style="margin-top: 12px">
              <el-table-column prop="name" label="方法" min-width="200" />
              <el-table-column v-for="m in metricsList" :key="m" :label="m" width="96">
                <template #default="{ row }"><span :class="{ best: row.test[m] === best[m] }">{{ fmt(row.test[m]) }}</span></template>
              </el-table-column>
              <el-table-column label="有效证据@10" width="110"><template #default="{ row }">{{ fmt(row.test['useful_evidence@10'], 2) }}</template></el-table-column>
              <el-table-column label="重复页比例" width="100"><template #default="{ row }">{{ pct(row.test.duplicate_ratio, 0) }}</template></el-table-column>
              <el-table-column label="开发集 nDCG@10" width="130"><template #default="{ row }">{{ row.dev ? fmt(row.dev['ndcg@10']) : '—' }}</template></el-table-column>
            </el-table>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel"><h3>按问题类型的 nDCG@10（测试集）</h3><EChart :option="kindOption" height="300px" /></div>
            <div class="panel">
              <h3>开发集选出的 α 基准值</h3>
              <el-table :data="Object.keys(r.tuned_alpha).map((k) => ({ k, d: r.default_alpha[k], t: r.tuned_alpha[k] }))" size="small">
                <el-table-column label="问题类型"><template #default="{ row }">{{ QTYPE[row.k] }}</template></el-table-column>
                <el-table-column prop="d" label="默认" />
                <el-table-column prop="t" label="调参后" />
              </el-table>
              <p class="subtle">{{ r.note }}</p>
            </div>
          </div>
          <div class="panel" style="margin-top: 16px">
            <h3>失败与差异案例（测试集，MRR &lt; 1）</h3>
            <el-table :data="r.cases" size="small">
              <el-table-column prop="query" label="问题" min-width="300" />
              <el-table-column label="标注相关" min-width="150"><template #default="{ row }">{{ Object.keys(row.relevant).join('，') }}</template></el-table-column>
              <el-table-column label="BM25 前 3" min-width="170"><template #default="{ row }">{{ row.bm25_top.join('，') }}（{{ row.bm25_mrr }}）</template></el-table-column>
              <el-table-column label="动态融合前 3" min-width="170"><template #default="{ row }">{{ row.dynamic_top.join('，') }}（{{ row.dynamic_mrr }}）</template></el-table-column>
            </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane label="M1 分块" name="chunking">
          <div class="panel">
            <h3>固定窗口（基线） vs 结构感知自适应分块</h3>
            <el-table :data="chunkRows" size="small">
              <el-table-column prop="label" label="指标" min-width="200" />
              <el-table-column prop="fixed" label="固定窗口" />
              <el-table-column prop="structural" label="结构感知" />
            </el-table>
            <p class="subtle">检索指标使用测试集；结构分块默认排除参考文献章节。</p>
          </div>
          <div class="panel" style="margin-top: 16px"><h3>结构分块的章节分布</h3><EChart :option="sectionOption" height="280px" /></div>
        </el-tab-pane>

        <el-tab-pane label="M3 问答" name="answers">
          <div class="grid grid-4">
            <div class="panel stat"><b>{{ a.answered }}/{{ a.in_domain }}</b><span>库内问题已回答</span></div>
            <div class="panel stat"><b>{{ pct(a.citation_precision) }}</b><span>引用准确率（被引论文属于标注相关）</span></div>
            <div class="panel stat"><b>{{ pct(a.primary_source_recall) }}</b><span>主要来源召回率</span></div>
            <div class="panel stat"><b>{{ pct(a.verified_rate) }}</b><span>引用回源核验通过率</span></div>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel">
              <h3>证据评分 vs 引用准确率</h3>
              <EChart :option="scatterOption" height="300px" />
              <p class="subtle">Spearman ρ = {{ fmt(a.confidence_vs_precision_spearman) }}（开发 {{ fmt(a.spearman_by_split?.dev) }}，测试 {{ fmt(a.spearman_by_split?.test) }}）。
                引用准确率多数为 1，区分度有限；评分不能当作正确概率使用。</p>
              <p v-for="h in a.history || []" :key="h.version" class="subtle">早期版本 {{ h.version }}：测试集 ρ = {{ h.test_spearman }}，{{ h.finding }}。</p>
            </div>
            <div class="panel">
              <h3>库外问题拒答</h3>
              <div v-for="o in a.out_of_corpus" :key="o.question" class="row oc">
                <el-tag size="small" :type="o.status === 'insufficient_evidence' ? 'success' : 'danger'">
                  {{ o.status === 'insufficient_evidence' ? '已拒答' : '误答' }}</el-tag>{{ o.question }}
              </div>
              <p class="subtle">{{ a.note }}</p>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane label="M4 观点" name="stance">
          <div class="grid grid-4">
            <div class="panel stat"><b>{{ fmt(s.fine.macro_f1) }}</b><span>五类关系 Macro-F1</span></div>
            <div class="panel stat"><b>{{ fmt(s.coarse.macro_f1) }}</b><span>三类（支持/反驳/中立）Macro-F1</span></div>
            <div class="panel stat"><b>{{ pct(s.conflict_agreement, 0) }}</b><span>冲突等级一致率（{{ s.conflict_levels.length }} 个主张）</span></div>
            <div class="panel stat"><b>{{ pct(s.citation_completeness, 0) }}</b><span>报告引用完整率</span></div>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel"><h3>混淆矩阵（行：标注，列：预测）</h3><EChart :option="confusionOption" height="340px" /></div>
            <div class="panel">
              <h3>逐篇判定</h3>
              <el-table :data="s.pairs" size="small" max-height="340">
                <el-table-column prop="claim" label="主张" width="56" />
                <el-table-column prop="paper" label="论文" width="130" />
                <el-table-column label="标注" width="96"><template #default="{ row }">{{ STANCE[row.gold].text }}</template></el-table-column>
                <el-table-column label="预测" width="96">
                  <template #default="{ row }"><span :class="row.gold === row.predicted ? 'ok' : 'bad'">{{ STANCE[row.predicted].text }}</span></template>
                </el-table-column>
                <el-table-column prop="evidence" label="证据句" min-width="240" show-overflow-tooltip />
              </el-table>
            </div>
          </div>
          <p class="subtle">标注由开发者依据论文主要结论事先给出，正式使用前需要第二位标注者复核。规则分类器是可离线运行的基线；配置大模型后可切换为模型分类。</p>
        </el-tab-pane>

        <el-tab-pane label="M5 主题" name="topics">
          <div class="panel">
            <h3>仅语义聚类（基线） vs 语义 + 时间权重</h3>
            <el-table :data="topicRows" size="small">
              <el-table-column prop="label" label="设置" min-width="220" />
              <el-table-column prop="k" label="主题数" width="80" />
              <el-table-column label="轮廓系数" width="100"><template #default="{ row }">{{ fmt(row.silhouette) }}</template></el-table-column>
              <el-table-column label="主题一致性 NPMI" width="140"><template #default="{ row }">{{ fmt(row.coherence) }}</template></el-table-column>
              <el-table-column label="主题内年份标准差" width="140"><template #default="{ row }">{{ fmt(row.year_spread, 2) }}</template></el-table-column>
              <el-table-column label="重复主题率" width="100"><template #default="{ row }">{{ pct(row.duplicate_topic_rate, 0) }}</template></el-table-column>
            </el-table>
            <p class="subtle">轮廓系数在纯语义空间计算，天然偏向仅语义基线；时间权重换来的是主题内部年份更集中（年份标准差下降）。</p>
          </div>
          <div class="grid grid-2" style="margin-top: 16px">
            <div class="panel"><h3>时间权重 λ 扫描</h3><EChart :option="sweepOption" height="280px" /></div>
            <div class="panel">
              <h3>趋势判断与人工判断一致率：{{ pct(t.trend_agreement, 0) }}</h3>
              <el-table :data="t.trend_cases" size="small">
                <el-table-column prop="tag" label="标签" min-width="160" />
                <el-table-column label="人工" width="90"><template #default="{ row }">{{ TREND[row.expected]?.text }}</template></el-table-column>
                <el-table-column label="系统" width="90">
                  <template #default="{ row }"><span :class="row.expected === row.predicted ? 'ok' : 'bad'">{{ TREND[row.predicted]?.text }}</span></template>
                </el-table-column>
                <el-table-column label="斜率" width="80"><template #default="{ row }">{{ fmt(row.slope) }}</template></el-table-column>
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
const t = computed(() => data.value.topics)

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
  const names: Record<string, string> = { factual: '事实', paraphrase: '改写', comparative: '对比', survey: '综述', controversial: '争议' }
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
    row('证据块数量', (x) => x.chunks), row('平均块长度（词）', (x) => x.avg_words), row('短块（< 30 词）', (x) => x.short_chunks),
    row('索引文本量', (x) => `${(x.text_bytes / 1024).toFixed(0)} KB`), row('分块耗时', (x) => `${x.chunk_ms} ms`),
    row('BM25 nDCG@10', (x) => fmt(x.bm25['ndcg@10'])), row('BM25 Recall@5', (x) => fmt(x.bm25['recall@5'])),
    row('动态融合 nDCG@10', (x) => fmt(x.dynamic['ndcg@10'])), row('动态融合 有效证据@10', (x) => fmt(x.dynamic['useful_evidence@10'], 2)),
  ]
})

const sectionOption = computed(() => ({
  tooltip: { trigger: 'axis' }, grid: { left: 44, right: 12, top: 16, bottom: 28 },
  xAxis: { type: 'category', data: data.value.chunking.structural_sections.map((x: any) => SECTION[x.section] || x.section) },
  yAxis: { type: 'value' }, series: [{ type: 'bar', data: data.value.chunking.structural_sections.map((x: any) => x.chunks) }],
}))

const scatterOption = computed(() => ({
  tooltip: { formatter: (p: any) => `${p.data[2]}<br/>评分 ${p.data[0]} · 准确率 ${p.data[1]}` },
  grid: { left: 44, right: 16, top: 16, bottom: 36 },
  xAxis: { type: 'value', name: '证据评分', min: 0.5, max: 0.9 }, yAxis: { type: 'value', name: '引用准确率', min: 0, max: 1.05 },
  series: [{ type: 'scatter', symbolSize: 10,
    data: a.value.cases.filter((c: any) => c.confidence !== null && c.citation_precision !== null)
      .map((c: any) => [c.confidence, Number(c.citation_precision.toFixed(2)), c.id]) }],
}))

const confusionOption = computed(() => {
  const labels = Object.keys(s.value.fine.confusion)
  const cells: number[][] = []
  labels.forEach((g, i) => labels.forEach((p, j) => cells.push([j, i, s.value.fine.confusion[g][p]])))
  return {
    tooltip: { formatter: (p: any) => `标注 ${STANCE[labels[p.data[1]]].text} → 预测 ${STANCE[labels[p.data[0]]].text}：${p.data[2]}` },
    grid: { left: 90, right: 16, top: 10, bottom: 70 },
    xAxis: { type: 'category', data: labels.map((l) => STANCE[l].text), axisLabel: { rotate: 30 } },
    yAxis: { type: 'category', data: labels.map((l) => STANCE[l].text) },
    visualMap: { min: 0, max: Math.max(...cells.map((c) => c[2]), 1), show: false, inRange: { color: ['#f4f6fa', '#2f5bea'] } },
    series: [{ type: 'heatmap', data: cells, label: { show: true } }],
  }
})

const topicRows = computed(() => [
  { label: '自动选 k：仅语义', ...t.value.variants.baseline_semantic },
  { label: '自动选 k：语义 + 时间', ...t.value.variants.time_weighted },
  ...(t.value.same_k_variants ? [
    { label: `相同 k：仅语义`, ...t.value.same_k_variants.baseline_semantic },
    { label: `相同 k：语义 + 时间`, ...t.value.same_k_variants.time_weighted }] : []),
])

const sweepOption = computed(() => {
  const keys = Object.keys(t.value.time_weight_sweep)
  return {
    tooltip: { trigger: 'axis' }, legend: { bottom: 0 }, grid: { left: 44, right: 12, top: 16, bottom: 48 },
    xAxis: { type: 'category', data: keys.map((k) => `λ=${k}`) }, yAxis: { type: 'value' },
    series: [['silhouette', '轮廓系数'], ['coherence', '一致性'], ['year_spread', '年份标准差']].map(([k, name]) => ({
      name, type: 'line', data: keys.map((x) => t.value.time_weight_sweep[x][k]) })),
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
    ElMessage.success('实验已在后台运行，约 1 分钟后刷新查看')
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
