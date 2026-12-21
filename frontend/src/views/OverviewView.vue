<template>
  <div class="page overview-page">
    <div class="overview-hero">
      <div>
        <span class="eyebrow">你的科研工作台</span>
        <h1>{{ project.name }}</h1>
        <p>{{ project.description || '让文献阅读、知识整理和科研推理连接在一个空间。' }}</p>
        <div class="row">
          <el-button type="primary" @click="go('graph')"
            >探索知识图谱 <el-icon><ArrowRight /></el-icon></el-button
          ><el-button @click="go('wiki')">打开 Wiki</el-button>
        </div>
      </div>
      <div class="hero-network">
        <div class="orb orb1"></div>
        <div class="orb orb2"></div>
        <div class="orb orb3"></div>
        <div class="hero-symbol">
          <el-icon><Share /></el-icon>
        </div>
        <span>KNOWLEDGE NETWORK</span>
      </div>
    </div>
    <div class="overview-stats">
      <div v-for="s in stats" :key="s.label" class="overview-stat">
        <span>{{ s.label }}</span
        ><b>{{ s.value }}</b
        ><small>{{ s.desc }}</small>
      </div>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div class="overview-grid">
      <section class="panel">
        <div class="section-head">
          <h2>知识网络</h2>
          <button class="text-action" @click="go('graph')">查看全图 ↗</button>
        </div>
        <div class="mini-graph">
          <GraphCanvas
            v-if="graph.nodes.length"
            :nodes="graph.nodes"
            :edges="graph.edges"
            mini
            @node="openNode"
            @focus="openNode"
          />
          <div v-else class="empty graph-empty">导入文献以构建知识网络</div>
        </div>
        <div class="graph-foot">节点与连线来自当前项目的文献标签、Wiki 或已审核关系。</div>
      </section>
      <section class="panel">
        <div class="section-head">
          <h2>最近文献</h2>
          <button class="text-action" @click="go('library')">全部文献 ↗</button>
        </div>
        <div v-if="!docs.length" class="empty">尚未上传文献</div>
        <button
          v-for="d in docs.slice(0, 6)"
          :key="d.id"
          class="recent-row"
          @click="router.push(base + '/reader/' + d.id)"
        >
          <div class="file-icon">
            <el-icon><Document /></el-icon>
          </div>
          <div>
            <b>{{ d.title }}</b
            ><span>{{ d.year || '未知年份' }} · {{ d.venue || d.authors || '文献' }}</span>
          </div>
          <el-icon><ArrowRight /></el-icon>
        </button>
      </section>
    </div>
    <section class="panel">
      <div class="section-head"><h2>研究行动</h2></div>
      <div class="action-cards">
        <button v-for="a in actions" :key="a.path" @click="go(a.path)">
          <el-icon><component :is="a.icon" /></el-icon>
          <div>
            <b>{{ a.title }}</b>
            <p>{{ a.desc }}</p>
          </div>
          <span>↗</span>
        </button>
      </div>
    </section>
  </div>
</template>
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Share, ArrowRight, Document, Notebook, Collection, Connection } from '@element-plus/icons-vue'
import { api, errorText } from '../api'
import GraphCanvas from '../components/GraphCanvas.vue'
const props = defineProps<{ project: any }>(),
  router = useRouter(),
  base = computed(() => '/projects/' + props.project.id)
const docs = ref<any[]>([]),
  graph = ref<any>({ nodes: [], edges: [] }),
  status = ref<any>({}),
  error = ref('')
const stats = computed(() => [
  { label: '项目文献', value: props.project.documents, desc: props.project.indexed + ' 篇已索引' },
  { label: '知识节点', value: status.value.nodes ?? 0, desc: '项目内真实节点' },
  { label: 'Wiki 页面', value: status.value.pages ?? 0, desc: '可持续维护的知识' },
  { label: '关系连接', value: status.value.edges ?? 0, desc: '来源可查看' },
])
const actions = [
  { title: '导入文献', desc: '上传 PDF 或其他研究材料', path: 'library', icon: Collection },
  { title: '编辑知识', desc: '笔记、链接和版本历史', path: 'wiki', icon: Notebook },
  { title: '证据研究', desc: '用图谱探索关联和原文', path: 'research', icon: Connection },
]
function go(path: string) {
  router.push(base.value + '/' + path)
}
function openNode(id: number) {
  router.push(base.value + '/graph?focus=' + id)
}
onMounted(async () => {
  try {
    ;[docs.value, graph.value, status.value] = await Promise.all([
      api.get(base.value + '/documents'),
      api.get(base.value + '/graph?limit=100'),
      api.get(base.value + '/knowledge/status'),
    ])
  } catch (e) {
    error.value = errorText(e)
  }
})
</script>
