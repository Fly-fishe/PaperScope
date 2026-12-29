<template>
  <TopBar />
  <div class="page">
    <div class="page-head">
      <div>
        <h1>{{ t('科研项目工作台', 'Research projects') }}</h1>
        <div class="subtle">{{ t('每个研究项目拥有独立的文献库、Wiki、知识图谱、问答及研究洞察。', 'Each research project has its own library, Wiki, knowledge graph, Q&A, and research insights.') }}</div>
      </div>
      <div class="row">
        <el-button :loading="importing" @click="importDemo">{{ t('导入演示项目（14 篇论文）', 'Import demo project (14 papers)') }}</el-button>
        <el-button type="primary" @click="dialog = true">{{ t('新建项目', 'New project') }}</el-button>
      </div>
    </div>

    <el-skeleton v-if="loading" :rows="4" animated />
    <el-alert v-else-if="error" :title="error" type="error" show-icon>
      <el-button size="small" @click="load">{{ t('重试', 'Retry') }}</el-button>
    </el-alert>
    <div v-else-if="!projects.length" class="panel empty">
      {{ t('还没有项目。可以新建一个空项目上传自己的论文，或导入演示项目快速体验。', 'No projects yet. Create an empty project to upload your own papers, or import the demo project to explore quickly.') }}
    </div>
    <div v-else class="cards">
      <router-link v-for="p in projects" :key="p.id" :to="`/projects/${p.id}/overview`" class="panel card">
        <div class="row">
          <b class="title">{{ localizedProjectName(p) }}</b>
          <div class="spacer" />
          <el-tag size="small" effect="plain">{{ roleText[p.my_role] }}</el-tag>
        </div>
        <p class="subtle desc">{{ localizedProjectDescription(p) || t('暂无描述', 'No description') }}</p>
        <div class="metrics">
          <div class="stat"><b>{{ p.documents }}</b><span>{{ t('文献（{indexed} 已索引）', 'Papers ({indexed} indexed)', { indexed: p.indexed }) }}</span></div>
          <div class="stat"><b>{{ p.answers }}</b><span>{{ t('问答', 'Q&A') }}</span></div>
        </div>
        <div class="subtle">{{ t('最近更新', 'Last updated') }} {{ (p.last_activity || '').slice(0, 16) }}</div>
      </router-link>
    </div>
  </div>

  <el-dialog v-model="dialog" :title="t('新建项目', 'New project')" width="min(460px, 92vw)">
    <el-form label-position="top">
      <el-form-item :label="t('项目名称', 'Project name')"><el-input v-model="form.name" maxlength="80" /></el-form-item>
      <el-form-item :label="t('描述', 'Description')"><el-input v-model="form.description" type="textarea" maxlength="500" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialog = false">{{ t('取消', 'Cancel') }}</el-button>
      <el-button type="primary" :disabled="!form.name.trim()" @click="create">{{ t('创建', 'Create') }}</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import TopBar from '../components/TopBar.vue'
import { api, errorText } from '../api'
import { localizedProjectDescription, localizedProjectName, t } from '../i18n'

const router = useRouter()
const projects = ref<any[]>([])
const loading = ref(true)
const error = ref('')
const dialog = ref(false)
const importing = ref(false)
const form = reactive({ name: '', description: '' })
const roleText: Record<string, string> = {
  get owner() { return t('所有者', 'Owner') },
  get editor() { return t('编辑者', 'Editor') },
  get viewer() { return t('只读', 'Viewer') },
}

async function load() {
  loading.value = true
  error.value = ''
  try { projects.value = await api.get('/projects') } catch (e) { error.value = errorText(e) } finally { loading.value = false }
}

async function create() {
  try {
    const project = await api.post('/projects', form)
    dialog.value = false
    router.push(`/projects/${project.id}/overview`)
  } catch (e) { ElMessage.error(errorText(e)) }
}

async function importDemo() {
  importing.value = true
  try {
    const project = await api.post('/projects/demo')
    ElMessage.success(t('演示项目已创建，正在后台解析和索引论文', 'Demo project created. Papers are being parsed and indexed in the background.'))
    router.push(`/projects/${project.id}/overview`)
  } catch (e) { ElMessage.error(errorText(e)) } finally { importing.value = false }
}

onMounted(load)
</script>

<style scoped>
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }
.card { color: var(--ink); display: flex; flex-direction: column; gap: 10px; transition: box-shadow .15s, border-color .15s; }
.card:hover { border-color: var(--accent); box-shadow: 0 6px 18px rgba(47, 91, 234, .1); }
.title { font-size: 16px; }
.desc { margin: 0; min-height: 38px; }
.metrics { display: flex; gap: 32px; }
</style>
