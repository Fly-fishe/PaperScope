<template>
  <div ref="el" class="chart" :style="{ height }" />
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'

const props = withDefaults(defineProps<{ option: Record<string, any>; height?: string }>(), { height: '300px' })
const emit = defineEmits<{ (e: 'select', params: any): void }>()
const el = ref<HTMLDivElement>()
let chart: echarts.ECharts | null = null
let observer: ResizeObserver | null = null

const PALETTE = ['#2f5bea', '#18a0a0', '#e08a1e', '#9b59b6', '#d64545', '#5d6d7e', '#2e9e5b', '#c0569c']

function render() {
  if (!chart) return
  chart.setOption({ color: PALETTE, textStyle: { fontFamily: 'inherit' }, ...props.option }, true)
}

onMounted(() => {
  chart = echarts.init(el.value!)
  chart.on('click', (params) => emit('select', params))
  render()
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(el.value!)
})
watch(() => props.option, render, { deep: true })
onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose() })
</script>
