<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2>问题理解与智能检索</h2>
        <div class="subtle">对比纯全文、潜语义向量、固定权重融合与动态融合检索，查看问题类型、扩展查询和每条结果的分项得分。</div>
      </div>
    </div>
    <div class="panel">
      <div class="row">
        <el-input v-model="query" placeholder="输入问题，例如 How can the storage footprint of token-level vectors be shrunk?"
                  style="flex: 1; min-width: 260px" @keydown.enter="search" />
        <el-select v-model="method" style="width: 190px">
          <el-option v-for="m in methods" :key="m" :value="m" :label="METHOD[m]" />
        </el-select>
        <el-checkbox v-model="compareAll">四种方法并排对比</el-checkbox>
        <el-button type="primary" :loading="busy" :disabled="query.trim().length < 2" @click="search">检索</el-button>
      </div>
    </div>
    <el-alert v-if="error" :title="error" type="error" show-icon style="margin-top: 12px" />

    <template v-if="results.length">
      <div class="panel plan">
        <h3>问题分析（{{ METHOD[results[0].method] }}）</h3>
        <div class="row">
          <el-tag>{{ QTYPE[plan.qtype] }}</el-tag>
          <el-tag effect="plain">实体：{{ plan.entities.join('，') || '无' }}</el-tag>
          <el-tag effect="plain">术语密度 {{ plan.technical_density }}</el-tag>
          <el-tag effect="plain">α = {{ results[0].alpha }} · β = {{ results[0].beta }}</el-tag>
          <el-tag effect="plain">候选池 {{ results[0].pool_size }} · {{ results[0].elapsed_ms }} ms</el-tag>
        </div>
        <ul class="subtle"><li v-for="r in plan.reasons" :key="r">{{ r }}</li></ul>
        <div v-for="sq in plan.subqueries" :key="sq.text" class="subtle mono">[{{ sq.purpose }} × {{ sq.weight }}] {{ sq.text }}</div>
      </div>

      <div class="grid" :class="results.length > 1 ? 'grid-2' : ''">
        <div v-for="r in results" :key="r.method" class="panel">
          <h3>{{ METHOD[r.method] }} <span class="subtle">重复页比例 {{ pct(r.duplicate_ratio, 0) }}</span></h3>
          <div v-if="!r.results.length" class="empty">没有匹配的证据</div>
          <div v-for="hit in r.results" :key="hit.chunk_id" class="hit" @click="open(hit)">
            <div class="row">
              <b>#{{ hit.rank }}</b>
              <span class="hit-title">{{ hit.title }}</span>
              <div class="spacer" />
              <span class="subtle">p.{{ hit.page }} · {{ SECTION[hit.section] || hit.section }}</span>
            </div>
            <div class="scores">
              <span>总分 <b>{{ hit.final_score.toFixed(3) }}</b></span>
              <span>稀疏 {{ hit.sparse_score.toFixed(2) }}<small v-if="hit.sparse_rank">（#{{ hit.sparse_rank }}）</small></span>
              <span>稠密 {{ hit.dense_score.toFixed(2) }}<small v-if="hit.dense_rank">（#{{ hit.dense_rank }}，cos {{ hit.cosine.toFixed(2) }}）</small></span>
              <span>元数据 {{ hit.meta_score.toFixed(2) }}</span>
            </div>
            <div class="subtle clamp">{{ hit.text }}</div>
          </div>
        </div>
      </div>
    </template>
    <div v-else-if="!busy" class="panel empty" style="margin-top: 12px">输入问题开始检索。点击结果可查看原文页。</div>
    <SourceViewer :target="source" @close="source = null" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import SourceViewer, { type SourceTarget } from '../components/SourceViewer.vue'
import { api, errorText } from '../api'
import { METHOD, QTYPE, SECTION, pct } from '../labels'

const props = defineProps<{ project: any }>()
const methods = ['dynamic', 'fixed', 'dense', 'bm25']
const query = ref('')
const method = ref('dynamic')
const compareAll = ref(false)
const busy = ref(false)
const error = ref('')
const results = ref<any[]>([])
const source = ref<SourceTarget | null>(null)
const plan = computed(() => results.value[0]?.plan)

async function search() {
  if (query.value.trim().length < 2) return
  busy.value = true
  error.value = ''
  try {
    const chosen = compareAll.value ? methods : [method.value]
    results.value = await Promise.all(chosen.map((m) =>
      api.post(`/projects/${props.project.id}/search`, { query: query.value, method: m, k: 8 })))
  } catch (e) { error.value = errorText(e) } finally { busy.value = false }
}

function open(hit: any) {
  source.value = { projectId: props.project.id, documentId: hit.document_id, page: hit.page, charStart: hit.char_start,
                   charEnd: hit.char_end, title: hit.title, fileType: hit.file_type, locationUnit: hit.location_unit }
}
</script>

<style scoped>
.plan { margin: 12px 0; }
.plan ul { margin: 8px 0; padding-left: 18px; }
.hit { border-bottom: 1px solid var(--line); padding: 10px 0; cursor: pointer; }
.hit:hover { background: #fafbfd; }
.hit-title { font-weight: 550; font-size: 13px; }
.scores { display: flex; flex-wrap: wrap; gap: 12px; font-size: 12px; margin: 4px 0; color: var(--ink); }
.scores small { color: var(--muted); }
.clamp { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; line-height: 1.5; }
</style>
