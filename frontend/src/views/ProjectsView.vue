<template>
  <TopBar />
  <div class="page">
    <div class="page-head">
      <div>
        <h1>科研项目工作台</h1>
        <div class="subtle">每个研究项目拥有独立的文献库、Wiki、知识图谱、问答及研究洞察。</div>
      </div>
      <div class="row">
        <el-button :loading="importing" @click="importDemo">导入演示项目（14 篇论文）</el-button>
        <el-button type="primary" @click="dialog = true">新建项目</el-button>
      </div>
    </div>

    <el-skeleton v-if="loading" :rows="4" animated />
    <el-alert v-else-if="error" :title="error" type="error" show-icon>
      <el-button size="small" @click="load">重试</el-button>
    </el-alert>
    <div v-else-if="!projects.length" class="panel empty">
      还没有项目。可以新建一个空项目上传自己的论文，或导入演示项目快速体验。
    </div>
    <div v-else class="cards">
      <router-link v-for="p in projects" :key="p.id" :to="`/projects/${p.id}/overview`" class="panel card">
        <div class="row">
          <b class="title">{{ p.name }}</b>
          <div class="spacer" />
          <el-tag size="small" effect="plain">{{ roleText[p.my_role] }}</el-tag>
        </div>
        <p class="subtle desc">{{ p.description || '暂无描述' }}</p>
        <div class="metrics">
          <div class="stat"><b>{{ p.documents }}</b><span>文献（{{ p.indexed }} 已索引）</span></div>
          <div class="stat"><b>{{ p.answers }}</b><span>问答</span></div>
        </div>
        <div class="subtle">最近更新 {{ (p.last_activity || '').slice(0, 16) }}</div>
      </router-link>
    </div>
  </div>

  <el-dialog v-model="dialog" title="新建项目" width="min(460px, 92vw)">
    <el-form label-position="top">
      <el-form-item label="项目名称"><el-input v-model="form.name" maxlength="80" /></el-form-item>
      <el-form-item label="描述"><el-input v-model="form.description" type="textarea" maxlength="500" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialog = false">取消</el-button>
      <el-button type="primary" :disabled="!form.name.trim()" @click="create">创建</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import TopBar from '../components/TopBar.vue'
import { api, errorText } from '../api'

const router = useRouter()
const projects = ref<any[]>([])
const loading = ref(true)
const error = ref('')
const dialog = ref(false)
const importing = ref(false)
const form = reactive({ name: '', description: '' })
const roleText: Record<string, string> = { owner: '所有者', editor: '编辑者', viewer: '只读' }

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
    ElMessage.success('演示项目已创建，正在后台解析和索引论文')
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
