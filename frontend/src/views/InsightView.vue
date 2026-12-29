<template>
  <div class="page insight-page">
    <div class="view-heading">
      <div>
        <div class="eyebrow">RESEARCH INTELLIGENCE</div>
        <h1>{{ t('研究洞察', 'Research insights') }}</h1>
        <p>{{ t('探索当前文献库的主题覆盖、发表时间与可核验的跨论文证据。', 'Explore topic coverage, publication timeline and verifiable cross-paper evidence in this library.') }}</p>
      </div>
      <el-button @click="router.push(base + '/review')">{{ t('打开综述工作台 ↗', 'Open review workbench ↗') }}</el-button>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div class="overview-stats">
      <div class="overview-stat">
        <span>{{ t('项目文献', 'Project documents') }}</span><b>{{ docs.length }}</b
        ><small>{{ t('实际导入资料', 'Imported materials') }}</small>
      </div>
      <div class="overview-stat">
        <span>{{ t('研究主题', 'Research topics') }}</span><b>{{ insight.topics.length }}</b
        ><small>{{ t('来自文献标签', 'From paper tags') }}</small>
      </div>
      <div class="overview-stat">
        <span>{{ t('有年份记录', 'With publication year') }}</span><b>{{ knownYears }}</b
        ><small>{{ t('已知出版年份', 'Known publication years') }}</small>
      </div>
      <div class="overview-stat">
        <span>{{ t('当前选中', 'Selected') }}</span><b>{{ selected.length }}</b
        ><small>{{ t('用于证据比较', 'For evidence comparison') }}</small>
      </div>
    </div>
    <div class="overview-grid">
      <section class="panel">
        <div class="section-head"><h2>{{ t('发表时间分布', 'Publication timeline') }}</h2></div>
        <div class="timeline-chart">
          <div v-for="y in insight.yearly" :key="y.year ?? 'unknown'" class="timeline-col">
            <b>{{ y.count }}</b
            ><button
              class="timeline-bar"
              :style="{ height: (y.count / maxCount) * 155 + 6 + 'px' }"
              :title="t('{year} 年 {n} 篇', '{year} · {n} papers', { year: y.year || t('未知', 'Unknown'), n: y.count })"
              @click="yearFilter = y.year"
            ></button
            ><span>{{ y.year || t('未知', 'Unknown') }}</span>
          </div>
        </div>
        <p class="subtle">{{ t('数量仅表示当前库中的年度文献分布。', 'Counts show only the yearly document distribution within this library.') }}</p>
      </section>
      <section class="panel">
        <div class="section-head">
          <h2>{{ t('研究主题地图', 'Research topic map') }}</h2>
          <button class="text-action" @click="router.push(base + '/graph')">{{ t('知识图谱 ↗', 'Knowledge graph ↗') }}</button>
        </div>
        <button
          v-for="t in insight.topics.slice(0, 10)"
          :key="t.id"
          class="topic-bar-row"
          @click="router.push(base + '/graph?focus=' + t.id)"
        >
          <span>{{ t.title }}</span>
          <div><i :style="{ width: (t.documents / maxTopic) * 100 + '%' }"></i></div>
          <b>{{ t.documents }}</b>
        </button>
        <div v-if="!insight.topics.length" class="empty">{{ t('暂无主题标签', 'No topic tags yet') }}</div>
      </section>
    </div>
    <section class="panel" style="margin-bottom: 15px">
      <div class="section-head"><h2>{{ t('主题 × 年度覆盖矩阵', 'Topic × year coverage matrix') }}</h2></div>
      <div class="coverage-wrap">
        <table class="coverage-table">
          <thead>
            <tr>
              <th>{{ t('研究主题', 'Research topic') }}</th>
              <th v-for="y in years" :key="y">{{ y }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in insight.topics" :key="t.id">
              <td>
                <button class="text-action" @click="router.push(base + '/graph?focus=' + t.id)">{{ t.title }}</button>
              </td>
              <td v-for="y in years" :key="y">
                <span
                  class="heatcell"
                  :style="{
                    background: cell(t.id, y)
                      ? 'rgba(43,142,151,' + Math.min(0.85, 0.12 + cell(t.id, y) * 0.19) + ')'
                      : '#f2f5f6',
                  }"
                  >{{ cell(t.id, y) || '·' }}</span
                >
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="subtle">{{ t('空白单元格表示当前库未记录该组合，不能据此确定领域中存在研究空白。', 'A blank cell means this library has no record for that combination; it does not prove a research gap exists.') }}</p>
    </section>
    <section class="panel">
      <div class="section-head">
        <h2>{{ t('多文献证据矩阵', 'Multi-paper evidence matrix') }}</h2>
        <span v-if="yearFilter" class="type-pill"
          >{{ t('{year} 年', 'Year {year}', { year: yearFilter }) }} <button class="icon-action" @click="yearFilter = null">×</button></span
        >
      </div>
      <p class="subtle">{{ t('选择文献，对照其结构化原文摘录。缺失信息单独展示。', 'Select papers to compare their structured source excerpts. Missing information is shown separately.') }}</p>
      <div class="row">
        <el-select
          v-model="selected"
          multiple
          filterable
          collapse-tags
          :placeholder="t('选择待比较论文', 'Select papers to compare')"
          style="width: min(600px, 100%)"
          ><el-option v-for="d in availableDocs" :key="d.id" :label="d.title" :value="d.id" /></el-select
        ><el-button type="primary" :disabled="!selected.length" :loading="loading" @click="matrix">{{ t('生成矩阵', 'Generate matrix') }}</el-button
        ><el-button v-if="result" @click="exportMatrix">{{ t('导出 Markdown', 'Export Markdown') }}</el-button>
      </div>
      <div v-if="result" class="coverage-wrap">
        <table class="matrix-table">
          <thead>
            <tr>
              <th>{{ t('维度', 'Dimension') }}</th>
              <th v-for="p in result.papers" :key="p.id">
                <button class="text-action" @click="router.push(base + '/reader/' + p.id)">{{ p.title }} ↗</button>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(label, k) in result.dimensions" :key="k">
              <th>{{ dimLabel(label) }}</th>
              <td v-for="p in result.papers" :key="p.id">
                <template v-if="p.cells[k]"
                  ><p>{{ p.cells[k].excerpt.slice(0, 450) }}</p>
                  <button class="text-action" @click="source(p.cells[k])">
                    {{ t('原文第 {page} 页 ↗', 'Source p.{page} ↗', { page: p.cells[k].page }) }}
                  </button></template
                ><span v-else class="subtle">{{ t('未发现对应章节', 'No matching section found') }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="result" class="muted-box">
        {{ t('原文摘录作为比较依据，需人工核对任务、划分、指标和实验条件。可前往图谱研究助手进行条件比较。', 'Comparisons rely on source excerpts; verify tasks, splits, metrics and experimental conditions manually. Use the Graph Research Assistant for condition-aware comparison.') }}
      </div>
    </section>
  </div>
</template>
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, download, errorText } from '../api'
import { t } from '../i18n'
const props = defineProps<{ project: any }>(),
  router = useRouter(),
  route = useRoute(),
  base = computed(() => '/projects/' + props.project.id)
const insight = ref<any>({ topics: [], yearly: [], coverage: [] }),
  docs = ref<any[]>([]),
  selected = ref<number[]>(
    String(route.query.docs || '')
      .split(',')
      .filter(Boolean)
      .map(Number),
  ),
  yearFilter = ref<number | null>(null),
  result = ref<any>(),
  loading = ref(false),
  error = ref('')
const DIMENSION_EN: Record<string, string> = {
  '研究概述': 'Overview',
  '方法': 'Method',
  '实验与结果': 'Results',
  '局限': 'Limitations',
  '结论': 'Conclusion',
}
function dimLabel(label: string) {
  return t(label, DIMENSION_EN[label] ?? label)
}
const maxCount = computed(() => Math.max(1, ...insight.value.yearly.map((y: any) => y.count))),
  maxTopic = computed(() => Math.max(1, ...insight.value.topics.map((t: any) => t.documents))),
  years = computed(() => insight.value.yearly.map((y: any) => y.year).filter(Boolean)),
  knownYears = computed(() =>
    insight.value.yearly.filter((y: any) => y.year).reduce((n: number, y: any) => n + y.count, 0),
  ),
  availableDocs = computed(() =>
    docs.value.filter((d) => !yearFilter.value || d.year === yearFilter.value || selected.value.includes(d.id)),
  )
function cell(id: number, y: number) {
  return insight.value.coverage.find((x: any) => x.id === id && x.year === y)?.count || 0
}
async function matrix() {
  loading.value = true
  try {
    result.value = await api.post(base.value + '/knowledge/matrix', { document_ids: selected.value })
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}
function source(c: any) {
  router.push(base.value + '/reader/' + c.document_id + '?page=' + c.page + '&text=' + encodeURIComponent(c.excerpt))
}
function exportMatrix() {
  const rows = [
    t('# 多文献证据矩阵', '# Multi-paper Evidence Matrix'),
    '',
    '| ' + t('维度', 'Dimension') + ' | ' + result.value.papers.map((p: any) => p.title.replaceAll('|', ' ')).join(' | ') + ' |',
    '| --- | ' + result.value.papers.map(() => '---').join(' | ') + ' |',
  ]
  for (const [k, label] of Object.entries(result.value.dimensions))
    rows.push(
      '| ' +
        dimLabel(String(label)) +
        ' | ' +
        result.value.papers
          .map((p: any) =>
            p.cells[k] ? p.cells[k].excerpt.replace(/[|\n]/g, ' ') + ' (p. ' + p.cells[k].page + ')' : t('未知', 'Unknown'),
          )
          .join(' | ') +
        ' |',
    )
  download(`PaperScope-${t('证据矩阵', 'evidence-matrix')}.md`, rows.join('\n'))
}
onMounted(async () => {
  try {
    ;[insight.value, docs.value] = await Promise.all([
      api.get(base.value + '/knowledge/insights'),
      api.get(base.value + '/documents?status=indexed'),
    ])
    if (selected.value.length) await matrix()
  } catch (e) {
    error.value = errorText(e)
  }
})
</script>
<style scoped>
.timeline-chart {
  height: 215px;
  display: flex;
  gap: 12px;
  align-items: flex-end;
  justify-content: space-around;
  padding: 12px 5px;
}
.timeline-col {
  display: flex;
  align-items: center;
  flex-direction: column;
  gap: 8px;
  flex: 1;
  min-width: 0;
}
.timeline-col b {
  font-size: 13px;
  color: #205c70;
}
.timeline-col span {
  font-size: 11px;
  color: #78909a;
}
.timeline-bar {
  width: min(40px, 85%);
  border: 0;
  border-radius: 5px 5px 0 0;
  background: linear-gradient(#3ca4ae, #206379);
}
.timeline-bar:hover {
  background: #57bdc1;
}
.topic-bar-row {
  width: 100%;
  border: 0;
  background: transparent;
  display: flex;
  align-items: center;
  gap: 10px;
  text-align: left;
  color: var(--ink);
  font-size: 12px;
  padding: 9px 0;
}
.topic-bar-row span {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.topic-bar-row > div {
  width: 30%;
  height: 7px;
  border-radius: 6px;
  background: #e9f1f3;
}
.topic-bar-row i {
  display: block;
  height: 7px;
  border-radius: 6px;
  background: #54abae;
}
.topic-bar-row b {
  font-size: 12px;
  color: #34717c;
}
.coverage-wrap {
  overflow: auto;
  margin: 16px 0;
}
.coverage-table,
.matrix-table {
  border-collapse: collapse;
  width: 100%;
  font-size: 12px;
}
.coverage-table th,
.coverage-table td,
.matrix-table th,
.matrix-table td {
  padding: 9px;
  border: 1px solid var(--line);
  vertical-align: top;
  text-align: left;
}
.coverage-table th,
.matrix-table th {
  background: #f0f5f6;
  color: #406777;
}
.heatcell {
  display: block;
  text-align: center;
  min-width: 45px;
  padding: 7px;
  border-radius: 4px;
  color: #244d5b;
}
.matrix-table td {
  min-width: 210px;
  max-width: 360px;
}
.matrix-table p {
  line-height: 1.6;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.matrix-table th:first-child {
  min-width: 90px;
}
</style>
