<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>{{ t('项目统计', 'Project statistics') }}</h2>
        <div class="subtle">{{ t('本项目的真实使用数据。算法对比实验见顶部“实验评价”。', 'Real usage data for this project. See “Evaluation” in the top bar for algorithm comparisons.') }}</div>
      </div>
      <el-button @click="load">{{ t('刷新', 'Refresh') }}</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" show-icon />
    <template v-else-if="stats">
      <div class="grid grid-4">
        <div class="panel stat"><b>{{ stats.documents.n }}</b><span>{{ t('已索引文献（{n} 页）', 'Indexed documents ({n} pages)', { n: stats.documents.pages }) }}</span></div>
        <div class="panel stat"><b>{{ stats.answers }}</b><span>{{ t('问答次数', 'Questions answered') }}</span></div>
        <div class="panel stat"><b>{{ stats.avg_response_ms ?? '—' }}<small v-if="stats.avg_response_ms"> ms</small></b><span>{{ t('平均响应时间', 'Average response time') }}</span></div>
        <div class="panel stat"><b>{{ stats.citations ? pct(stats.verified_citations / stats.citations, 0) : '—' }}</b>
          <span>{{ t('引用核验通过率（{verified}/{total}）', 'Citation verification pass rate ({verified}/{total})', { verified: stats.verified_citations, total: stats.citations }) }}</span></div>
      </div>
      <div class="grid grid-2" style="margin-top: 16px">
        <div class="panel">
          <h3>{{ t('回答状态', 'Answer status') }}</h3>
          <EChart :option="statusOption" height="260px" />
        </div>
        <div class="panel">
          <h3>{{ t('证据评分分布', 'Confidence score distribution') }}</h3>
          <div v-if="!stats.confidence_values.length" class="empty">{{ t('暂无已回答的问题', 'No answered questions yet') }}</div>
          <EChart v-else :option="confidenceOption" height="260px" />
        </div>
      </div>
      <div class="grid grid-3" style="margin-top: 16px">
        <div class="panel stat"><b>{{ stats.feedback.count }}</b><span>{{ t('用户反馈条数', 'Feedback responses') }}</span></div>
        <div class="panel stat"><b>{{ pct(stats.feedback.useful_rate, 0) }}</b><span>{{ t('答案可用率（评分 ≥ 4）', 'Helpful answer rate (rating ≥ 4)') }}</span></div>
        <div class="panel stat"><b>{{ stats.comparisons }} / {{ stats.reviews }}</b><span>{{ t('观点比较 / 综述生成次数', 'Comparisons / reviews generated') }}</span></div>
      </div>
    </template>
    <el-skeleton v-else :rows="6" animated />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import EChart from '../components/EChart.vue'
import { api, errorText } from '../api'
import { pct } from '../labels'
import { t } from '../i18n'

const props = defineProps<{ project: any }>()
const stats = ref<any>(null)
const error = ref('')

const statusOption = computed(() => {
  const names: Record<string, string> = {
    answered: t('已回答', 'Answered'),
    insufficient_evidence: t('证据不足', 'Insufficient evidence'),
    model_unavailable: t('模型不可用', 'Model unavailable'),
  }
  const colors: Record<string, string> = { answered: '#1f9d55', insufficient_evidence: '#8a94a6', model_unavailable: '#e08a1e' }
  return {
    tooltip: { trigger: 'item' },
    series: [{ type: 'pie', radius: ['45%', '70%'], data: Object.entries(stats.value?.status_counts || {})
      .map(([k, v]) => ({ name: names[k], value: v, itemStyle: { color: colors[k] } })) }],
  }
})

const confidenceOption = computed(() => {
  const bins = Array.from({ length: 10 }, (_, i) => i / 10)
  const counts = bins.map((b) => stats.value.confidence_values.filter((v: number) => v >= b && v < b + 0.1).length)
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 36, right: 12, top: 16, bottom: 28 },
    xAxis: { type: 'category', data: bins.map((b) => `${b.toFixed(1)}–${(b + 0.1).toFixed(1)}`) },
    yAxis: { type: 'value', minInterval: 1 },
    series: [{ type: 'bar', data: counts, barWidth: '60%' }],
  }
})

async function load() {
  error.value = ''
  try { stats.value = await api.get(`/projects/${props.project.id}/stats`) } catch (e) { error.value = errorText(e) }
}

onMounted(load)
</script>
