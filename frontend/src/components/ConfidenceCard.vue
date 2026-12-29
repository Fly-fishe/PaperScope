<template>
  <div class="conf">
    <div class="row head">
      <div class="score" :class="data.level">{{ (data.total * 100).toFixed(0) }}</div>
      <div>
        <b>{{ t('证据评分：{level}', 'Evidence score: {level}', { level: levelText[data.level] }) }}</b>
        <div class="subtle">{{ t('加权求和，未经校准，不代表答案正确的概率', 'Weighted sum, uncalibrated; not a probability that the answer is correct') }}</div>
      </div>
    </div>
    <div v-for="(value, key) in data.components" :key="key" class="component">
      <div class="row">
        <span>{{ COMPONENT[key] }}</span>
        <span class="subtle">{{ t('权重 {value}', 'Weight {value}', { value: data.weights[key] }) }}</span>
        <div class="spacer" />
        <b class="mono">{{ Number(value).toFixed(2) }}</b>
      </div>
      <el-progress :percentage="Math.round(Number(value) * 100)" :show-text="false" :stroke-width="6" />
    </div>
    <ul class="notes subtle">
      <li v-for="n in data.notes" :key="n">{{ n }}</li>
    </ul>
  </div>
</template>

<script setup lang="ts">
import { COMPONENT } from '../labels'
import { t } from '../i18n'

defineProps<{ data: any }>()
const levelText: Record<string, string> = {
  get high() { return t('高', 'High') },
  get medium() { return t('中', 'Medium') },
  get low() { return t('低', 'Low') },
}
</script>

<style scoped>
.head { gap: 12px; margin-bottom: 12px; }
.score { width: 54px; height: 54px; border-radius: 50%; display: grid; place-items: center; font-size: 20px; font-weight: 700; color: #fff; }
.score.high { background: var(--ok); }
.score.medium { background: var(--warn); }
.score.low { background: var(--bad); }
.component { margin-bottom: 10px; font-size: 13px; }
.notes { padding-left: 16px; margin: 8px 0 0; }
</style>
