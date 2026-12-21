<template>
  <div class="page research-page">
    <div class="view-heading">
      <div>
        <div class="eyebrow">EVIDENCE RESEARCH</div>
        <h1>图谱研究助手</h1>
        <p>组合图谱、原文证据和可审核知识，在研究上下文中寻找答案。</p>
      </div>
      <el-button @click="router.push(base + '/graph')">返回知识图谱 ↗</el-button>
    </div>
    <div class="research-tabs">
      <button v-for="t in sections" :key="t.id" :class="{ active: tab === t.id }" @click="tab = t.id">
        {{ t.label }}
      </button>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div v-if="tab === 'ask'" class="research-ask-grid">
      <section class="panel research-ask-main">
        <h2>开启一次证据研究</h2>
        <p class="subtle">使用选中的科研节点与论文作为上下文，系统执行有界图扩展和原文检索。</p>
        <div class="context-box">
          <b>研究范围</b
          ><el-select
            v-model="nodeIds"
            multiple
            filterable
            collapse-tags
            placeholder="选择知识节点（可选）"
            style="width: 100%"
            ><el-option v-for="n in graph.nodes" :key="n.id" :label="n.title" :value="n.id" /></el-select
          ><el-select
            v-model="docIds"
            multiple
            filterable
            collapse-tags
            placeholder="限定论文（可选）"
            style="width: 100%"
            ><el-option v-for="d in docs" :key="d.id" :label="d.title" :value="d.id"
          /></el-select>
        </div>
        <el-input
          type="textarea"
          :rows="5"
          v-model="question"
          placeholder="这些方法有什么区别？哪些论文提供相关实验依据？"
        />
        <div class="row" style="margin: 12px 0">
          <el-button :disabled="!question.trim()" :loading="busy" @click="run(false)">只检索</el-button
          ><el-button type="primary" :disabled="!question.trim()" :loading="busy" @click="run(true)"
            >生成证据回答</el-button
          ><span class="subtle">探索模式 · 图增强 + 离线抽取</span>
        </div>
        <div v-if="answer">
          <span class="type-pill">{{ answer.status === 'answered' ? '已生成回答' : '证据不足' }}</span>
          <p v-for="(s, i) in answer.statements" :key="i" class="statement research-statement">
            {{ s.text || s.statement || s }}
          </p>
          <p v-if="answer.reason">{{ answer.reason }}</p>
          <div class="row"><el-button @click="router.push(base + '/ask')">查看问答历史</el-button></div>
        </div>
        <div v-if="retrieval">
          <b>检索到 {{ retrieval.results.length }} 个文本块</b>
          <div class="research-evidence" v-for="r in retrieval.results" :key="r.id">
            <b>{{ r.document_title || r.title }}</b>
            <p>{{ r.text }}</p>
            <button class="text-action" @click="router.push(base + '/reader/' + r.document_id + '?page=' + r.page)">
              打开原文 ↗
            </button>
          </div>
        </div>
      </section>
      <aside class="panel">
        <div class="section-head"><h2>证据与路径</h2></div>
        <div v-if="scope">
          <div class="overview-stat">
            <span>图谱扩展候选</span><b>{{ scope.document_ids.length }} 篇</b
            ><small>{{ scope.edges.length }} 条关联路径边</small>
          </div>
          <p class="subtle">显式限定论文时以选中的文献为准。图路径仅提供检索线索。</p>
          <button
            class="link-card"
            v-for="e in scope.edges.slice(0, 10)"
            :key="e.id"
            @click="router.push(base + '/graph?focus=' + e.source_id)"
          >
            {{ e.relation }} · 查看图谱 ↗
          </button>
        </div>
        <div v-else class="muted-box">发起检索后显示关系扩展。</div>
        <div v-for="e in answer?.citations || []" :key="e.id" class="research-evidence">
          <b>{{ e.document_title }}</b
          ><small>第 {{ e.page }} 页 · {{ e.verified ? '已回源核验' : '待核验' }}</small>
          <p>{{ e.excerpt }}</p>
          <button
            class="text-action"
            @click="
              router.push(
                base + '/reader/' + e.document_id + '?page=' + e.page + '&text=' + encodeURIComponent(e.excerpt),
              )
            "
          >
            查看证据 ↗
          </button>
        </div>
      </aside>
    </div>
    <div v-if="tab === 'knowledge'" class="panel">
      <div class="section-head">
        <h2>知识抽取与审核</h2>
        <span class="type-pill">{{ status.model ? '模型已配置' : '离线模式' }}</span>
      </div>
      <p class="subtle">抽取建议经过原文匹配后进入审核队列。通过后创建知识节点及关系，原文仍可核验。</p>
      <div class="row">
        <el-select
          v-model="extractIds"
          multiple
          filterable
          collapse-tags
          placeholder="选择待抽取论文"
          style="width: min(550px, 100%)"
          ><el-option v-for="d in docs" :key="d.id" :label="d.title" :value="d.id" /></el-select
        ><el-button type="primary" :disabled="!extractIds.length || !status.model" @click="extract"
          >生成知识建议</el-button
        ><el-button @click="refreshJobs">刷新状态</el-button>
      </div>
      <p v-if="!status.model" class="muted-box">
        未配置模型。后端设置 LLM_BASE_URL 和 LLM_MODEL 后可开启自动抽取。人工 Wiki、图谱和离线问答仍可使用。
      </p>
      <h3 style="margin-top: 20px">任务中心</h3>
      <div v-for="j in jobs" :key="j.id" class="revision-card">
        <div class="row">
          <b>抽取任务 #{{ j.id }}</b
          ><span class="type-pill">{{ j.state }}</span
          ><el-progress :percentage="j.progress" style="flex: 1" /><el-button
            v-if="['queued', 'running'].includes(j.state)"
            size="small"
            @click="cancel(j.id)"
            >停止</el-button
          ><el-button v-else-if="['failed', 'cancelled'].includes(j.state)" size="small" @click="retry(j.id)"
            >重试</el-button
          >
        </div>
        <p class="subtle">{{ j.error || j.result }}</p>
      </div>
      <div v-if="!jobs.length" class="muted-box">尚无知识抽取任务</div>
      <h3 style="margin-top: 20px">审核建议（{{ proposals.length }}）</h3>
      <div v-for="p in proposals" :key="p.id" class="revision-card">
        <div class="row">
          <span class="type-pill">{{ p.payload.kind }}</span>
          <h3 style="margin: 0">{{ p.payload.title }}</h3>
          <div class="spacer" />
          <span>{{ p.state }}</span>
        </div>
        <p>{{ p.payload.condition }}</p>
        <div v-if="p.evidence" class="research-evidence">
          <b>{{ p.evidence.document_title }} · 第{{ p.evidence.page }}页</b>
          <p>{{ p.evidence.excerpt }}</p>
          <button
            class="text-action"
            @click="
              router.push(
                base +
                  '/reader/' +
                  p.evidence.document_id +
                  '?page=' +
                  p.evidence.page +
                  '&text=' +
                  encodeURIComponent(p.evidence.excerpt),
              )
            "
          >
            查看原文 ↗
          </button>
        </div>
        <div v-if="p.state === 'pending'" class="row">
          <el-button type="success" @click="decision(p.id, true)">核对后接受</el-button
          ><el-button @click="decision(p.id, false)">拒绝</el-button>
        </div>
      </div>
    </div>
    <div v-if="tab === 'conditions'" class="panel">
      <div class="section-head">
        <h2>条件感知主张比较</h2>
        <span class="type-pill">探索功能 · 需验证</span>
      </div>
      <p class="subtle">录入从原文核对的实验条件，系统展示条件差异与可比范围。未填写的字段作为未知处理。</p>
      <div class="condition-grid">
        <div v-for="(claim, i) in claims" :key="i" class="condition-card">
          <h3>主张 {{ i + 1 }}</h3>
          <el-form label-position="top"
            ><el-form-item v-for="f in fields" :key="f.id" :label="f.label"
              ><el-input v-model="claim[f.id]" placeholder="未知或原文明确值" /></el-form-item
            ><el-form-item label="结论方向"
              ><el-select v-model="claim.polarity"
                ><el-option value="support" label="支持" /><el-option value="refute" label="反驳" /><el-option
                  value="unknown"
                  label="未知" /></el-select></el-form-item
          ></el-form>
        </div>
      </div>
      <el-button type="primary" @click="compareConditions">比较条件</el-button>
      <div v-if="conditionResult" class="condition-result">
        <h3>
          {{
            conditionResult.applicability === 'comparable'
              ? '字段一致'
              : conditionResult.applicability === 'different'
                ? '存在不同实验条件'
                : '关键信息不足'
          }}
        </h3>
        <el-table :data="conditionResult.conditions" size="small"
          ><el-table-column prop="field" label="字段" /><el-table-column prop="left" label="主张一" /><el-table-column
            prop="right"
            label="主张二" /><el-table-column prop="status" label="匹配状态"
        /></el-table>
        <p>关系判断：{{ conditionResult.relation }}（仅对输入条件的规则比较）</p>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api'
const props = defineProps<{ project: any }>(),
  route = useRoute(),
  router = useRouter(),
  base = computed(() => '/projects/' + props.project.id)
const sections = [
  { id: 'ask', label: '图谱问答' },
  { id: 'knowledge', label: '知识抽取与审核' },
  { id: 'conditions', label: '主张条件分析' },
]
const tab = ref(route.query.tab === 'knowledge' ? 'knowledge' : 'ask'),
  docs = ref<any[]>([]),
  graph = ref<any>({ nodes: [], edges: [] }),
  question = ref(String(route.query.question || '')),
  nodeIds = ref<number[]>(
    String(route.query.nodes || '')
      .split(',')
      .filter(Boolean)
      .map(Number),
  ),
  docIds = ref<number[]>(
    String(route.query.docs || '')
      .split(',')
      .filter(Boolean)
      .map(Number),
  ),
  extractIds = ref<number[]>([]),
  status = ref<any>({}),
  jobs = ref<any[]>([]),
  proposals = ref<any[]>([]),
  scope = ref<any>(),
  answer = ref<any>(),
  retrieval = ref<any>(),
  error = ref(''),
  busy = ref(false),
  conditionResult = ref<any>()
const fields = [
  { id: 'task', label: '研究任务' },
  { id: 'dataset', label: '数据集' },
  { id: 'split', label: '数据划分' },
  { id: 'window', label: '时间 / 观测窗口' },
  { id: 'metric', label: '评价指标' },
  { id: 'comparator', label: '对照方法' },
]
const claims = ref<Record<string, string>[]>([
  { task: '', dataset: '', split: '', window: '', metric: '', comparator: '', polarity: 'unknown' },
  { task: '', dataset: '', split: '', window: '', metric: '', comparator: '', polarity: 'unknown' },
])
let timer: number | undefined
async function run(generate: boolean) {
  error.value = ''
  busy.value = true
  answer.value = null
  retrieval.value = null
  try {
    const result = await api.post(base.value + '/graph/' + (generate ? 'answer' : 'search'), {
      question: question.value,
      node_ids: nodeIds.value,
      document_ids: docIds.value,
    })
    scope.value = result.scope || result.graph_scope
    if (generate) answer.value = result
    else retrieval.value = result.retrieval
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
async function refreshJobs() {
  try {
    ;[jobs.value, proposals.value, status.value] = await Promise.all([
      api.get(base.value + '/knowledge/jobs'),
      api.get(base.value + '/knowledge/proposals'),
      api.get(base.value + '/knowledge/status'),
    ])
  } catch (e) {
    error.value = errorText(e)
  }
}
async function extract() {
  try {
    await api.post(base.value + '/knowledge/ingest', { document_ids: extractIds.value })
    await refreshJobs()
    ElMessage.success('已提交抽取任务')
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function retry(id: number) {
  try {
    await api.post(base.value + '/knowledge/jobs/' + id + '/retry')
    await refreshJobs()
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function cancel(id: number) {
  await api.post(base.value + '/knowledge/jobs/' + id + '/cancel')
  await refreshJobs()
}
async function decision(id: number, accept: boolean) {
  try {
    await api.post(base.value + '/knowledge/proposals/' + id + '/decision', { accept })
    await refreshJobs()
    ElMessage.success(accept ? '知识已发布' : '已拒绝候选')
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function compareConditions() {
  try {
    conditionResult.value = await api.post(base.value + '/claims/compare', {
      left: claims.value[0],
      right: claims.value[1],
    })
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
onMounted(async () => {
  try {
    ;[docs.value, graph.value] = await Promise.all([
      api.get(base.value + '/documents?status=indexed'),
      api.get(base.value + '/graph?limit=500'),
    ])
    await refreshJobs()
    timer = window.setInterval(() => {
      if (tab.value === 'knowledge') refreshJobs()
    }, 3000)
  } catch (e) {
    error.value = errorText(e)
  }
})
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>
