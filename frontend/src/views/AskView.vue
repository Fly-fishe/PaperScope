<template>
  <div class="ask">
    <!-- Left: history and scope -->
    <aside class="col left panel">
      <el-button type="primary" plain style="width: 100%" @click="newConversation">新对话</el-button>
      <h3>文献范围</h3>
      <el-select v-model="scope" aria-label="文献范围" multiple collapse-tags collapse-tags-tooltip placeholder="全部已索引文献" clearable style="width: 100%">
        <el-option v-for="d in documents" :key="d.id" :label="d.title" :value="d.id" />
      </el-select>
      <h3>回答引擎</h3>
      <el-select v-model="engine" aria-label="回答引擎" style="width: 100%">
        <el-option value="extractive" label="抽取式（离线，无需模型）" />
        <el-option value="llm" :label="`大模型${system?.engines.llm ? '（' + system.llm_model + '）' : '（未配置）'}`" :disabled="!system?.engines.llm" />
        <el-option value="paperqa" :label="`PaperQA2${system?.engines.paperqa ? '' : '（未配置）'}`" :disabled="!system?.engines.paperqa" />
      </el-select>
      <h3>检索方法</h3>
      <el-select v-model="retrievalMethod" aria-label="检索方法" style="width:100%"><el-option value="evidence" label="证据覆盖融合（实验）"/><el-option v-if="semanticReady" value="evidence_semantic" label="BGE 语义证据融合"/><el-option value="dynamic" label="原始动态检索"/><el-option value="wiki" label="原 Wiki 图谱融合"/></el-select>
      <h3>历史会话</h3>
      <div v-if="!conversations.length" class="subtle">暂无历史</div>
      <div v-for="c in conversations" :key="c.id" class="history" :class="{ active: c.id === conversationId }" @click="openConversation(c.id)">
        <div class="history-title">
          <el-icon v-if="c.has_favorite" color="#e0a100"><StarFilled /></el-icon>{{ c.title }}
        </div>
        <div class="row subtle">
          {{ c.answers }} 个回答 · {{ c.updated_at.slice(5, 16) }}
          <div class="spacer" />
          <el-popconfirm title="删除该会话及其证据快照？" @confirm="removeConversation(c.id)">
            <template #reference><el-icon class="del" @click.stop><Delete /></el-icon></template>
          </el-popconfirm>
        </div>
      </div>
    </aside>

    <!-- Center: questions and cited answers -->
    <section class="col center">
      <div ref="thread" class="thread">
        <div v-if="!turns.length" class="panel welcome">
          <h2>向文献库提问</h2>
          <p class="subtle">回答中的每个编号都对应一段可核验的原文。点击编号，右栏会定位到对应论文、页码和原文片段。</p>
          <div class="row">
            <el-button v-for="q in examples" :key="q" size="small" round @click="question = q">{{ q }}</el-button>
          </div>
        </div>
        <div v-for="(turn, i) in turns" :key="i" class="turn">
          <div class="question">{{ turn.question }}</div>
          <div v-if="turn.pending" class="panel answer"><el-skeleton :rows="3" animated /><div class="subtle">正在分析问题、检索证据并核验引用…</div></div>
          <div v-else-if="turn.error" class="panel answer">
            <el-alert :title="turn.error" type="error" show-icon :closable="false" />
            <el-button size="small" style="margin-top: 8px" @click="retry(i)">重试</el-button>
          </div>
          <div v-else class="panel answer" :class="{ selected: turn.answer === current }" @click="select(turn.answer)">
            <template v-if="turn.answer.status === 'answered'">
              <p v-for="(s, si) in turn.answer.statements" :key="si" class="statement">
                {{ s.text }}
                <a v-for="m in s.markers" :key="m" class="marker" :class="{ on: turn.answer === current && activeMarker === m }"
                   @click.stop="focusCitation(turn.answer, m)">[{{ m }}]</a>
                <el-tag v-if="!s.verified" size="small" type="danger">引用未通过核验</el-tag>
              </p>
            </template>
            <el-alert v-else-if="turn.answer.status === 'insufficient_evidence'" type="info" show-icon :closable="false"
                      title="证据不足，系统没有生成回答" :description="turn.answer.reason" />
            <el-alert v-else type="warning" show-icon :closable="false" title="模型不可用" :description="turn.answer.warnings.join('；')" />
            <el-alert v-for="w in (turn.answer.status === 'answered' ? turn.answer.warnings : [])" :key="w" :title="w" type="warning"
                      :closable="false" class="warn" />
            <div class="row meta">
              <el-tag size="small" effect="plain">{{ QTYPE[turn.answer.plan?.qtype] }}问题</el-tag>
              <el-tag size="small" effect="plain">{{ generatorText[turn.answer.generator] || turn.answer.generator }}</el-tag>
              <el-tag v-if="turn.answer.confidence" size="small" :type="levelType[turn.answer.confidence.level]">
                证据评分 {{ turn.answer.confidence.total.toFixed(2) }}
              </el-tag>
              <span class="subtle">{{ turn.answer.elapsed_ms }} ms</span>
              <div class="spacer" />
              <el-tooltip content="收藏"><el-button text circle @click.stop="toggleFavorite(turn.answer)">
                <el-icon :color="turn.answer.favorite ? '#e0a100' : undefined"><component :is="turn.answer.favorite ? StarFilled : Star" /></el-icon>
              </el-button></el-tooltip>
              <el-tooltip content="复制回答"><el-button text circle @click.stop="copy(turn.answer)"><el-icon><CopyDocument /></el-icon></el-button></el-tooltip>
              <el-tooltip content="导出 Markdown"><el-button text circle @click.stop="exportAnswer(turn.answer)"><el-icon><Download /></el-icon></el-button></el-tooltip>
            </div>
            <div class="row feedback" @click.stop>
              <span class="subtle">这个回答有用吗？</span>
              <el-rate :model-value="turn.answer.feedback?.rating || 0" @change="(v: number) => rate(turn.answer, v)" />
            </div>
          </div>
        </div>
      </div>
      <div class="composer panel">
        <el-input v-model="question" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" maxlength="500"
                  placeholder="例如：Does adding more retrieved documents always improve language model performance?"
                  @keydown.enter.exact.prevent="ask" />
        <div class="row">
          <span class="subtle">Enter 发送，Shift+Enter 换行 · 论文为英文时用英文提问效果更好</span>
          <div class="spacer" />
          <el-button type="primary" :loading="busy" :disabled="question.trim().length < 2 || !canAsk" @click="ask">提问</el-button>
        </div>
        <div v-if="!canAsk" class="subtle">只读成员不能提问。</div>
      </div>
    </section>

    <!-- Right: evidence, pages and scoring -->
    <aside class="col right panel">
      <div v-if="!current" class="empty">提问后，这里显示引用证据、原文页码和证据评分。</div>
      <el-tabs v-else v-model="rightTab">
        <el-tab-pane :label="`引用 (${current.citations.length})`" name="citations">
          <div v-if="!current.citations.length" class="empty">没有引用</div>
          <div v-for="(c, ci) in current.citations" :key="c.id" :ref="(el) => setCard(ci + 1, el)" class="evidence"
               :class="{ active: activeMarker === ci + 1 }" @click="activeMarker = ci + 1">
            <div class="row">
              <b class="marker">[{{ ci + 1 }}]</b>
              <span class="ev-title">{{ c.document_title }}</span>
            </div>
            <div class="row subtle">
              {{ c.year || 'n.d.' }} · 第 {{ c.page }} {{ UNIT[c.location_unit] }} · {{ SECTION[c.section] || c.section }}
              · 相关度 {{ c.relevance.toFixed(2) }}
              <el-tag size="small" :type="c.verified ? 'success' : 'danger'">{{ c.verified ? '已核验' : '未核验' }}</el-tag>
            </div>
            <div class="excerpt">{{ c.excerpt }}</div>
            <div class="row">
              <el-button size="small" text type="primary" @click.stop="openSource(c)">查看原文页</el-button>
              <el-tooltip :content="checksText(c)"><span class="subtle">核验明细</span></el-tooltip>
            </div>
          </div>
        </el-tab-pane>
        <el-tab-pane label="证据评分" name="confidence">
          <ConfidenceCard v-if="current.confidence" :data="current.confidence" />
          <div v-else class="empty">没有可评分的证据</div>
        </el-tab-pane>
        <el-tab-pane label="检索过程" name="plan">
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="问题类型">{{ QTYPE[current.plan.qtype] }}</el-descriptions-item>
            <el-descriptions-item label="识别实体">{{ current.plan.entities.join('，') || '—' }}</el-descriptions-item>
            <el-descriptions-item label="稠密权重 α">{{ current.config.alpha }}（β = {{ current.config.beta }}）</el-descriptions-item>
            <el-descriptions-item label="分块策略">{{ current.config.strategy }}</el-descriptions-item>
          </el-descriptions>
          <h4>子查询</h4>
          <div v-for="sq in current.plan.subqueries" :key="sq.text" class="subquery">
            <el-tag size="small">{{ sq.purpose }} · {{ sq.weight }}</el-tag> <span class="mono">{{ sq.text }}</span>
          </div>
          <h4>决策依据</h4>
          <ul class="subtle"><li v-for="r in current.plan.reasons" :key="r">{{ r }}</li></ul>
          <h4>候选证据块（{{ current.candidates.length }}）</h4>
          <div v-for="c in current.candidates" :key="c.id" class="candidate" @click="openSource(c)">
            <div class="row"><b>#{{ c.rank }}</b> {{ c.document_title }} · p.{{ c.page }}<div class="spacer" />
              <span class="mono">{{ c.scores.final_score }}</span></div>
            <div class="subtle clamp">{{ c.excerpt }}</div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </aside>
    <SourceViewer :target="source" @close="source = null" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { CopyDocument, Delete, Download, Star, StarFilled } from '@element-plus/icons-vue'
import ConfidenceCard from '../components/ConfidenceCard.vue'
import SourceViewer, { type SourceTarget } from '../components/SourceViewer.vue'
import { api, download, errorText } from '../api'
import { QTYPE, SECTION, UNIT } from '../labels'

const props = defineProps<{ project: any }>()
const base = computed(() => `/projects/${props.project.id}`)
const canAsk = computed(() => props.project.my_role !== 'viewer')
const documents = ref<any[]>([])
const conversations = ref<any[]>([])
const conversationId = ref<number | null>(null)
const turns = ref<any[]>([])
const question = ref('')
const busy = ref(false)
const scope = ref<number[]>([])
const engine = ref('extractive')
const retrievalMethod = ref('evidence'), semanticReady=ref(false)
const system = ref<any>(null)
const current = ref<any>(null)
const activeMarker = ref<number | null>(null)
const rightTab = ref('citations')
const source = ref<SourceTarget | null>(null)
const thread = ref<HTMLElement>()
const cards = new Map<number, HTMLElement>()
const examples = [
  'Does adding more retrieved documents always improve language model performance?',
  'How does FLARE decide when to retrieve during generation?',
  'Compare HyDE and Query2doc for using LLMs in retrieval',
]
const generatorText: Record<string, string> = { extractive: '抽取式', extractive_fallback: '模型不可用，已回退抽取式', llm: '大模型生成', paperqa: 'PaperQA2' }
const levelType: Record<string, 'success' | 'warning' | 'danger'> = { high: 'success', medium: 'warning', low: 'danger' }

function setCard(marker: number, el: any) { if (el) cards.set(marker, el as HTMLElement) }

async function loadSide() {
  try {
    const [docs, convs] = await Promise.all([api.get(`${base.value}/documents?status=indexed`), api.get(`${base.value}/conversations`)])
    documents.value = docs
    conversations.value = convs
  } catch (e) { ElMessage.error(errorText(e)) }
}

function select(answer: any) {
  if (current.value !== answer) { current.value = answer; activeMarker.value = null }
}

async function focusCitation(answer: any, marker: number) {
  select(answer)
  rightTab.value = 'citations'
  activeMarker.value = marker
  await nextTick()
  cards.get(marker)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

async function ask() {
  const text = question.value.trim()
  if (text.length < 2 || busy.value) return
  question.value = ''
  const turn = ref<any>({ question: text, pending: true })
  turns.value.push(turn.value)
  await run(turns.value.length - 1)
}

async function run(index: number) {
  const turn = turns.value[index]
  busy.value = true
  turn.pending = true
  turn.error = ''
  await nextTick()
  thread.value?.scrollTo({ top: thread.value.scrollHeight, behavior: 'smooth' })
  try {
    const answer = await api.post(`${base.value}/answers`, {
      question: turn.question, engine: engine.value, retrieval_method: retrievalMethod.value, conversation_id: conversationId.value,
      document_ids: scope.value.length ? scope.value : null,
    })
    turn.answer = { ...answer, favorite: false, feedback: null }
    conversationId.value = answer.conversation_id
    select(turn.answer)
    if (answer.citations.length) focusCitation(turn.answer, 1)
    loadSide()
  } catch (e) {
    turn.error = errorText(e)
  } finally {
    turn.pending = false
    busy.value = false
  }
}

function retry(index: number) { run(index) }

function newConversation() {
  conversationId.value = null
  turns.value = []
  current.value = null
}

async function openConversation(id: number) {
  try {
    const conv = await api.get(`${base.value}/conversations/${id}`)
    conversationId.value = id
    const list: any[] = []
    for (const m of conv.messages) {
      if (m.role === 'user') list.push({ question: m.content })
      else if (list.length) list[list.length - 1].answer = m.answer
    }
    turns.value = list.filter((t) => t.answer)
    current.value = turns.value.length ? turns.value[turns.value.length - 1].answer : null
    activeMarker.value = null
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function removeConversation(id: number) {
  try {
    await api.delete(`${base.value}/conversations/${id}`)
    if (conversationId.value === id) newConversation()
    loadSide()
  } catch (e) { ElMessage.error(errorText(e)) }
}

function openSource(c: any) {
  source.value = { projectId: props.project.id, documentId: c.document_id, page: c.page, charStart: c.char_start, charEnd: c.char_end,
                   title: c.document_title, fileType: c.file_type, locationUnit: c.location_unit }
}

function checksText(c: any) {
  const checks = c.verification?.checks || {}
  const names: Record<string, string> = { document_available: '源文件存在', checksum: 'SHA-256 一致', location: '页码有效', excerpt_at_offset: '原文偏移处找到摘录' }
  return Object.entries(checks).map(([k, v]) => `${names[k] || k}：${v ? '通过' : '未通过'}`).join('；')
}

async function toggleFavorite(answer: any) {
  try {
    const result = await api.post(`${base.value}/answers/${answer.message_id}/favorite?value=${!answer.favorite}`)
    answer.favorite = result.favorite
    loadSide()
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function rate(answer: any, rating: number) {
  try {
    await api.post(`${base.value}/answers/${answer.message_id}/feedback`, { rating })
    answer.feedback = { rating }
    ElMessage.success('感谢反馈')
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function copy(answer: any) {
  const refs = answer.citations.map((c: any, i: number) => `[${i + 1}] ${c.document_title}, p.${c.page}`).join('\n')
  try {
    await navigator.clipboard.writeText(`${answer.answer}\n\n${refs}`)
    ElMessage.success('已复制')
  } catch { ElMessage.warning('浏览器不允许访问剪贴板') }
}

async function exportAnswer(answer: any) {
  try { download(`answer-${answer.message_id}.md`, await api.get(`${base.value}/answers/${answer.message_id}/export`)) }
  catch (e) { ElMessage.error(errorText(e)) }
}

onMounted(async () => {
  loadSide()
  try { const s=await api.get(base.value+'/knowledge/status'); semanticReady.value=!!s.semantic } catch {}
  try { system.value = await api.get('/system'); if (system.value?.engines.llm) engine.value = 'llm' } catch { system.value = null }
})
</script>

<style scoped>
.ask { display: grid; grid-template-columns: 250px minmax(0, 1fr) 400px; gap: 12px; padding: 12px; height: calc(100vh - 102px); }
.col { min-height: 0; overflow: auto; }
.left h3 { margin: 18px 0 8px; font-size: 13px; color: var(--muted); }
.history { padding: 8px; border-radius: 8px; cursor: pointer; margin-bottom: 4px; }
.history:hover, .history.active { background: var(--accent-soft); }
.history-title { font-size: 13px; line-height: 1.4; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.del { cursor: pointer; }
.center { display: flex; flex-direction: column; gap: 12px; overflow: hidden; }
.thread { flex: 1; overflow: auto; display: flex; flex-direction: column; gap: 16px; padding-right: 4px; }
.welcome h2 { font-size: 17px; margin: 0 0 8px; }
.welcome p { line-height: 1.7; }
.welcome .el-button { white-space: normal; height: auto; padding: 6px 12px; text-align: left; max-width: 100%; margin-left: 0; }
.question { align-self: flex-end; background: var(--accent); color: #fff; padding: 10px 14px; border-radius: 14px 14px 4px 14px; max-width: 85%; line-height: 1.5; }
.turn { display: flex; flex-direction: column; gap: 8px; }
.answer { cursor: pointer; }
.answer.selected { border-color: var(--accent); }
.statement { line-height: 1.75; margin: 0 0 10px; }
.marker { color: var(--accent); font-weight: 600; cursor: pointer; padding: 0 2px; border-radius: 3px; }
.marker.on { background: var(--accent); color: #fff; }
.meta { margin-top: 8px; }
.warn { margin-top: 6px; }
.feedback { margin-top: 4px; }
.composer { display: flex; flex-direction: column; gap: 8px; }
.right :deep(.el-tabs__header) { position: sticky; top: -16px; background: var(--panel); z-index: 2; padding-top: 4px; }
.evidence { border: 1px solid var(--line); border-radius: 8px; padding: 10px; margin-bottom: 10px; cursor: pointer; display: flex; flex-direction: column; gap: 6px; }
.evidence.active { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
.ev-title { font-weight: 600; font-size: 13px; }
.subquery { margin-bottom: 6px; line-height: 1.6; }
.candidate { border-bottom: 1px solid var(--line); padding: 6px 0; cursor: pointer; font-size: 13px; }
.clamp { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
h4 { margin: 14px 0 6px; font-size: 13px; }
@media (max-width: 1200px) { .ask { grid-template-columns: 220px minmax(0, 1fr) 340px; } }
@media (max-width: 960px) {
  .ask { grid-template-columns: minmax(0, 1fr); height: auto; }
  .left { order: 2; } .center { order: 1; min-height: 70vh; } .right { order: 3; max-height: none; }
}
</style>
