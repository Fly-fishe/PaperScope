<template>
  <div class="page overview-page">
    <div class="overview-hero">
      <div>
        <span class="eyebrow">{{ t('你的科研工作台', 'Your research workbench') }}</span>
        <h1>{{ localizedProjectName(project) }}</h1>
        <p>{{ localizedProjectDescription(project) || t('让文献阅读、知识整理和科研推理连接在一个空间。', 'Connect literature reading, knowledge curation, and research reasoning in one space.') }}</p>
        <div class="row">
          <el-button type="primary" @click="go('graph')"
            >{{ t('探索知识图谱', 'Explore knowledge graph') }} <el-icon><ArrowRight /></el-icon></el-button
          ><el-button @click="go('wiki')">{{ t('打开 Wiki', 'Open Wiki') }}</el-button>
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
          <h2>{{ t('知识网络', 'Knowledge network') }}</h2>
          <button class="text-action" @click="go('graph')">{{ t('查看全图 ↗', 'View full graph ↗') }}</button>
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
          <div v-else class="empty graph-empty">{{ t('导入文献以构建知识网络', 'Import papers to build a knowledge network') }}</div>
        </div>
        <div class="graph-foot">{{ t('节点与连线来自当前项目的文献标签、Wiki 或已审核关系。', 'Nodes and edges come from paper tags, Wiki links, or reviewed relations in this project.') }}</div>
      </section>
      <section class="panel">
        <div class="section-head">
          <h2>{{ t('最近文献', 'Recent papers') }}</h2>
          <button class="text-action" @click="go('library')">{{ t('全部文献 ↗', 'All papers ↗') }}</button>
        </div>
        <div v-if="!docs.length" class="empty">{{ t('尚未上传文献', 'No papers uploaded yet') }}</div>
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
            ><span>{{ d.year || t('未知年份', 'Unknown year') }} · {{ d.venue || d.authors || t('文献', 'Paper') }}</span>
          </div>
          <el-icon><ArrowRight /></el-icon>
        </button>
      </section>
    </div>
    <section class="panel">
      <div class="section-head"><h2>{{ t('研究行动', 'Research actions') }}</h2></div>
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
import { localizedProjectDescription, localizedProjectName, t } from '../i18n'
import GraphCanvas from '../components/GraphCanvas.vue'
const props = defineProps<{ project: any }>(),
  router = useRouter(),
  base = computed(() => '/projects/' + props.project.id)
const docs = ref<any[]>([]),
  graph = ref<any>({ nodes: [], edges: [] }),
  status = ref<any>({}),
  error = ref('')
const stats = computed(() => [
  { label: t('项目文献', 'Papers'), value: props.project.documents, desc: t('{n} 篇已索引', '{n} indexed', { n: props.project.indexed }) },
  { label: t('知识节点', 'Knowledge nodes'), value: status.value.nodes ?? 0, desc: t('项目内真实节点', 'Verified project nodes') },
  { label: t('Wiki 页面', 'Wiki pages'), value: status.value.pages ?? 0, desc: t('可持续维护的知识', 'Knowledge you can maintain') },
  { label: t('关系连接', 'Relations'), value: status.value.edges ?? 0, desc: t('来源可查看', 'Traceable sources') },
])
const actions = computed(() => [
  { title: t('导入文献', 'Import papers'), desc: t('上传 PDF 或其他研究材料', 'Upload PDFs or other research materials'), path: 'library', icon: Collection },
  { title: t('编辑知识', 'Edit knowledge'), desc: t('笔记、链接和版本历史', 'Notes, links, and version history'), path: 'wiki', icon: Notebook },
  { title: t('证据研究', 'Evidence research'), desc: t('用图谱探索关联和原文', 'Explore relations and sources on the graph'), path: 'research', icon: Connection },
])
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
