<template>
  <div class="page research-page">
    <div class="view-heading">
      <div>
        <div class="eyebrow">EVIDENCE RESEARCH</div>
        <h1>{{ t('图谱研究助手', 'Graph research assistant') }}</h1>
        <p>{{ t('组合图谱、原文证据和可审核知识，在研究上下文中寻找答案。', 'Combine the graph, source evidence and reviewable knowledge to find answers in research context.') }}</p>
      </div>
      <el-button @click="router.push(base + '/graph')">{{ t('返回知识图谱 ↗', 'Back to knowledge graph ↗') }}</el-button>
    </div>
    <div class="research-tabs">
      <button v-for="sec in sections" :key="sec.id" :class="{ active: tab === sec.id }" @click="tab = sec.id">
        {{ sec.label }}
      </button>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div v-if="tab === 'ask'" class="research-ask-grid">
      <section class="panel research-ask-main">
        <h2>{{ t('开启一次证据研究', 'Start an evidence study') }}</h2>
        <p class="subtle">{{ t('使用选中的科研节点与论文作为上下文，系统执行有界图扩展和原文检索。', 'The selected research nodes and papers form the context; the system runs bounded graph expansion and source retrieval.') }}</p>
        <div class="context-box">
          <b>{{ t('研究范围', 'Research scope') }}</b
          ><el-select
            v-model="nodeIds"
            multiple
            filterable
            collapse-tags
            :placeholder="t('选择知识节点（可选）', 'Select knowledge nodes (optional)')"
            style="width: 100%"
            ><el-option v-for="n in graph.nodes" :key="n.id" :label="n.title" :value="n.id" /></el-select
          ><el-select
            v-model="docIds"
            multiple
            filterable
            collapse-tags
            :placeholder="t('限定论文（可选）', 'Limit to papers (optional)')"
            style="width: 100%"
            ><el-option v-for="d in docs" :key="d.id" :label="d.title" :value="d.id"
          /></el-select>
        </div>
        <el-input
          type="textarea"
          :rows="5"
          v-model="question"
          :placeholder="t('这些方法有什么区别？哪些论文提供相关实验依据？', 'How do these methods differ? Which papers provide relevant experimental evidence?')"
        />
        <div class="row" style="margin: 12px 0">
          <el-button :disabled="!question.trim()" :loading="busy" @click="run(false)">{{ t('只检索', 'Retrieve only') }}</el-button
          ><el-button type="primary" :disabled="!question.trim()" :loading="busy" @click="run(true)"
            >{{ t('生成证据回答', 'Generate evidence answer') }}</el-button
          ><span class="subtle">{{ t('探索模式 · 图增强 + 离线抽取', 'Exploratory mode · graph-augmented + offline extraction') }}</span>
        </div>
        <div v-if="answer">
          <span class="type-pill">{{ answer.status === 'answered' ? t('已生成回答', 'Answer generated') : t('证据不足', 'Insufficient evidence') }}</span>
          <p v-for="(s, i) in answer.statements" :key="i" class="statement research-statement">
            {{ s.text || s.statement || s }}
          </p>
          <p v-if="answer.reason">{{ answer.reason }}</p>
          <div class="row"><el-button @click="router.push(base + '/ask')">{{ t('查看问答历史', 'View Q&A history') }}</el-button></div>
        </div>
        <div v-if="retrieval">
          <b>{{ t('检索到 {n} 个文本块', 'Retrieved {n} text chunks', { n: retrieval.results.length }) }}</b>
          <div class="research-evidence" v-for="r in retrieval.results" :key="r.id">
            <b>{{ r.document_title || r.title }}</b>
            <p>{{ r.text }}</p>
            <button class="text-action" @click="router.push(base + '/reader/' + r.document_id + '?page=' + r.page)">
              {{ t('打开原文 ↗', 'Open source ↗') }}
            </button>
          </div>
        </div>
      </section>
      <aside class="panel">
        <div class="section-head"><h2>{{ t('证据与路径', 'Evidence and paths') }}</h2></div>
        <div v-if="scope">
          <div class="overview-stat">
            <span>{{ t('图谱扩展候选', 'Graph expansion candidates') }}</span><b>{{ t('{n} 篇', '{n} papers', { n: scope.document_ids.length }) }}</b
            ><small>{{ t('{n} 条关联路径边', '{n} relation edges', { n: scope.edges.length }) }}</small>
          </div>
          <p class="subtle">{{ t('显式限定论文时以选中的文献为准。图路径仅提供检索线索。', 'When papers are explicitly limited, only selected documents are used. Graph paths only provide retrieval hints.') }}</p>
          <button
            class="link-card"
            v-for="e in scope.edges.slice(0, 10)"
            :key="e.id"
            @click="router.push(base + '/graph?focus=' + e.source_id)"
          >
            {{ e.relation }} · {{ t('查看图谱 ↗', 'View in graph ↗') }}
          </button>
        </div>
        <div v-else class="muted-box">{{ t('发起检索后显示关系扩展。', 'Relation expansion appears after a search.') }}</div>
        <div v-for="e in answer?.citations || []" :key="e.id" class="research-evidence">
          <b>{{ e.document_title }}</b
          ><small>{{ t('第 {page} 页', 'Page {page}', { page: e.page }) }} · {{ e.verified ? t('已回源核验', 'Verified against source') : t('待核验', 'Not yet verified') }}</small>
          <p>{{ e.excerpt }}</p>
          <button
            class="text-action"
            @click="
              router.push(
                base + '/reader/' + e.document_id + '?page=' + e.page + '&text=' + encodeURIComponent(e.excerpt),
              )
            "
          >
            {{ t('查看证据 ↗', 'View evidence ↗') }}
          </button>
        </div>
      </aside>
    </div>
    <div v-if="tab === 'knowledge'" class="panel">
      <div class="section-head">
        <h2>{{ t('知识抽取与审核', 'Knowledge extraction and review') }}</h2>
        <span class="type-pill">{{ status.model ? t('模型已配置', 'Model configured') : t('离线模式', 'Offline mode') }}</span>
      </div>
      <p class="subtle">{{ t('抽取建议经过原文匹配后进入审核队列。通过后创建知识节点及关系，原文仍可核验。', 'Extraction proposals enter a review queue after matching against the source. Accepting creates knowledge nodes and relations; the source remains verifiable.') }}</p>
      <div class="row">
        <el-select
          v-model="extractIds"
          multiple
          filterable
          collapse-tags
          :placeholder="t('选择待抽取论文', 'Select papers to extract')"
          style="width: min(550px, 100%)"
          ><el-option v-for="d in docs" :key="d.id" :label="d.title" :value="d.id" /></el-select
        ><el-button type="primary" :disabled="!extractIds.length || !status.model" @click="extract"
          >{{ t('生成知识建议', 'Generate knowledge proposals') }}</el-button
        ><el-button @click="refreshJobs">{{ t('刷新状态', 'Refresh status') }}</el-button>
      </div>
      <p v-if="!status.model" class="muted-box">
        {{ t('未配置模型。后端设置 LLM_BASE_URL 和 LLM_MODEL 后可开启自动抽取。人工 Wiki、图谱和离线问答仍可使用。', 'No model configured. Set LLM_BASE_URL and LLM_MODEL on the backend to enable auto-extraction. Manual Wiki, graph and offline Q&A still work.') }}
      </p>
      <h3 style="margin-top: 20px">{{ t('任务中心', 'Task center') }}</h3>
      <div v-for="j in jobs" :key="j.id" class="revision-card">
        <div class="row">
          <b>{{ t('抽取任务 #{id}', 'Extraction job #{id}', { id: j.id }) }}</b
          ><span class="type-pill">{{ j.state }}</span
          ><el-progress :percentage="j.progress" style="flex: 1" /><el-button
            v-if="['queued', 'running'].includes(j.state)"
            size="small"
            @click="cancel(j.id)"
            >{{ t('停止', 'Stop') }}</el-button
          ><el-button v-else-if="['failed', 'cancelled'].includes(j.state)" size="small" @click="retry(j.id)"
            >{{ t('重试', 'Retry') }}</el-button
          >
        </div>
        <p class="subtle">{{ j.error || j.result }}</p>
      </div>
      <div v-if="!jobs.length" class="muted-box">{{ t('尚无知识抽取任务', 'No knowledge extraction jobs yet') }}</div>
      <h3 style="margin-top: 20px">{{ t('审核建议（{n}）', 'Review proposals ({n})', { n: proposals.length }) }}</h3>
      <div v-for="p in proposals" :key="p.id" class="revision-card">
        <div class="row">
          <span class="type-pill">{{ p.payload.kind }}</span>
          <h3 style="margin: 0">{{ p.payload.title }}</h3>
          <div class="spacer" />
          <span>{{ p.state }}</span>
        </div>
        <p>{{ p.payload.condition }}</p>
        <div v-if="p.evidence" class="research-evidence">
          <b>{{ p.evidence.document_title }} · {{ t('第{page}页', 'Page {page}', { page: p.evidence.page }) }}</b>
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
            {{ t('查看原文 ↗', 'View source ↗') }}
          </button>
        </div>
        <div v-if="p.state === 'pending'" class="row">
          <el-button type="success" @click="decision(p.id, true)">{{ t('核对后接受', 'Verify and accept') }}</el-button
          ><el-button @click="decision(p.id, false)">{{ t('拒绝', 'Reject') }}</el-button>
        </div>
      </div>
    </div>
    <div v-if="tab === 'conditions'" class="panel">
      <div class="section-head">
        <h2>{{ t('条件感知主张比较', 'Condition-aware claim comparison') }}</h2>
        <span class="type-pill">{{ t('探索功能 · 需验证', 'Exploratory · needs validation') }}</span>
      </div>
      <p class="subtle">{{ t('录入从原文核对的实验条件，系统展示条件差异与可比范围。未填写的字段作为未知处理。', 'Enter experimental conditions checked against the source; the system shows differences and the comparable scope. Blank fields are treated as unknown.') }}</p>
      <div class="condition-grid">
        <div v-for="(claim, i) in claims" :key="i" class="condition-card">
          <h3>{{ t('主张 {n}', 'Claim {n}', { n: i + 1 }) }}</h3>
          <el-form label-position="top"
            ><el-form-item v-for="f in fields" :key="f.id" :label="f.label"
              ><el-input v-model="claim[f.id]" :placeholder="t('未知或原文明确值', 'Unknown or explicit value from source')" /></el-form-item
            ><el-form-item :label="t('结论方向', 'Conclusion direction')"
              ><el-select v-model="claim.polarity"
                ><el-option value="support" :label="t('支持', 'Support')" /><el-option value="refute" :label="t('反驳', 'Refute')" /><el-option
                  value="unknown"
                  :label="t('未知', 'Unknown')" /></el-select></el-form-item
          ></el-form>
        </div>
      </div>
      <el-button type="primary" @click="compareConditions">{{ t('比较条件', 'Compare conditions') }}</el-button>
      <div v-if="conditionResult" class="condition-result">
        <h3>
          {{
            conditionResult.applicability === 'comparable'
              ? t('字段一致', 'Fields match')
              : conditionResult.applicability === 'different'
                ? t('存在不同实验条件', 'Different experimental conditions')
                : t('关键信息不足', 'Insufficient key information')
          }}
        </h3>
        <el-table :data="conditionResult.conditions" size="small"
          ><el-table-column prop="field" :label="t('字段', 'Field')" /><el-table-column prop="left" :label="t('主张一', 'Claim 1')" /><el-table-column
            prop="right"
            :label="t('主张二', 'Claim 2')" /><el-table-column prop="status" :label="t('匹配状态', 'Match status')"
        /></el-table>
        <p>{{ t('关系判断：{relation}（仅对输入条件的规则比较）', 'Relation: {relation} (rule-based comparison of entered conditions only)', { relation: conditionResult.relation }) }}</p>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, errorText } from '../api'
import { t } from '../i18n'
const props = defineProps<{ project: any }>(),
  route = useRoute(),
  router = useRouter(),
  base = computed(() => '/projects/' + props.project.id)
const sections = computed(() => [
  { id: 'ask', label: t('图谱问答', 'Graph Q&A') },
  { id: 'knowledge', label: t('知识抽取与审核', 'Extraction & review') },
  { id: 'conditions', label: t('主张条件分析', 'Claim conditions') },
])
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
const fields = computed(() => [
  { id: 'task', label: t('研究任务', 'Research task') },
  { id: 'dataset', label: t('数据集', 'Dataset') },
  { id: 'split', label: t('数据划分', 'Data split') },
  { id: 'window', label: t('时间 / 观测窗口', 'Time / observation window') },
  { id: 'metric', label: t('评价指标', 'Evaluation metric') },
  { id: 'comparator', label: t('对照方法', 'Comparator') },
])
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
    ElMessage.success(t('已提交抽取任务', 'Extraction job submitted'))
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
    ElMessage.success(accept ? t('知识已发布', 'Knowledge published') : t('已拒绝候选', 'Proposal rejected'))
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
