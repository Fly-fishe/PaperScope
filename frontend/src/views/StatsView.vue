<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>项目统计</h2>
        <div class="subtle">本项目的真实使用数据。算法对比实验见顶部“实验评价”。</div>
      </div>
      <el-button @click="load">刷新</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" show-icon />
    <template v-else-if="stats">
      <div class="grid grid-4">
        <div class="panel stat"><b>{{ stats.documents.n }}</b><span>已索引文献（{{ stats.documents.pages }} 页）</span></div>
        <div class="panel stat"><b>{{ stats.answers }}</b><span>问答次数</span></div>
        <div class="panel stat"><b>{{ stats.avg_response_ms ?? '—' }}<small v-if="stats.avg_response_ms"> ms</small></b><span>平均响应时间</span></div>
        <div class="panel stat"><b>{{ stats.citations ? pct(stats.verified_citations / stats.citations, 0) : '—' }}</b>
          <span>引用核验通过率（{{ stats.verified_citations }}/{{ stats.citations }}）</span></div>
      </div>
      <div class="grid grid-2" style="margin-top: 16px">
        <div class="panel">
          <h3>回答状态</h3>
          <EChart :option="statusOption" height="260px" />
        </div>
        <div class="panel">
          <h3>证据评分分布</h3>
          <div v-if="!stats.confidence_values.length" class="empty">暂无已回答的问题</div>
          <EChart v-else :option="confidenceOption" height="260px" />
        </div>
      </div>
      <div class="grid grid-3" style="margin-top: 16px">
        <div class="panel stat"><b>{{ stats.feedback.count }}</b><span>用户反馈条数</span></div>
        <div class="panel stat"><b>{{ pct(stats.feedback.useful_rate, 0) }}</b><span>答案可用率（评分 ≥ 4）</span></div>
        <div class="panel stat"><b>{{ stats.comparisons }} / {{ stats.reviews }}</b><span>观点比较 / 综述生成次数</span></div>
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

const props = defineProps<{ project: any }>()
const stats = ref<any>(null)
const error = ref('')

const statusOption = computed(() => {
  const names: Record<string, string> = { answered: '已回答', insufficient_evidence: '证据不足', model_unavailable: '模型不可用' }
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
