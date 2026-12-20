<template>
  <el-dialog :model-value="!!target" :title="title" width="min(900px, 96vw)" top="4vh" @close="close">
    <el-tabs v-model="tab">
      <el-tab-pane label="原文页（高亮引用）" name="text">
        <el-skeleton v-if="loading" :rows="8" animated />
        <el-alert v-else-if="error" :title="error" type="error" show-icon :closable="false" />
        <template v-else-if="page">
          <div class="row nav">
            <el-button size="small" :disabled="page.page <= 1" @click="go(page.page - 1)">上一{{ unit }}</el-button>
            <span class="subtle">第 {{ page.page }} / {{ page.pages }} {{ unit }}</span>
            <el-button size="small" :disabled="page.page >= page.pages" @click="go(page.page + 1)">下一{{ unit }}</el-button>
          </div>
          <div class="page-text">{{ parts[0] }}<mark ref="markEl">{{ parts[1] }}</mark>{{ parts[2] }}</div>
        </template>
      </el-tab-pane>
      <el-tab-pane v-if="isPdf" label="原始 PDF" name="pdf">
        <el-skeleton v-if="!pdfUrl && !pdfError" :rows="8" animated />
        <el-alert v-else-if="pdfError" :title="pdfError" type="error" show-icon :closable="false" />
        <iframe v-else :src="`${pdfUrl}#page=${target?.page}`" class="pdf" title="PDF" />
      </el-tab-pane>
    </el-tabs>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { api, errorText } from '../api'
import { UNIT } from '../labels'

export interface SourceTarget {
  projectId: number; documentId: number; page: number; charStart?: number; charEnd?: number
  title: string; fileType?: string; locationUnit?: string
}

const props = defineProps<{ target: SourceTarget | null }>()
const emit = defineEmits<{ (e: 'close'): void }>()
const tab = ref('text')
const page = ref<any>(null)
const loading = ref(false)
const error = ref('')
const pdfUrl = ref('')
const pdfError = ref('')
const markEl = ref<HTMLElement>()
const shownPage = ref(0)

const isPdf = computed(() => props.target?.fileType === 'pdf')
const unit = computed(() => UNIT[props.target?.locationUnit || 'pdf_page'] || '页')
const title = computed(() => props.target ? `${props.target.title} · 第 ${shownPage.value} ${unit.value}` : '')
const parts = computed(() => {
  const text: string = page.value?.text || ''
  const t = props.target
  if (!t || t.charStart === undefined || page.value?.page !== t.page) return [text, '', '']
  return [text.slice(0, t.charStart), text.slice(t.charStart, t.charEnd), text.slice(t.charEnd)]
})

async function go(number: number) {
  if (!props.target) return
  loading.value = true
  error.value = ''
  shownPage.value = number
  try {
    page.value = await api.get(`/projects/${props.target.projectId}/documents/${props.target.documentId}/pages/${number}`)
    await nextTick()
    markEl.value?.scrollIntoView({ block: 'center' })
  } catch (e) { error.value = errorText(e) } finally { loading.value = false }
}

async function loadPdf() {
  if (!props.target || pdfUrl.value) return
  try {
    const blob = await api.blob(`/projects/${props.target.projectId}/documents/${props.target.documentId}/file`)
    pdfUrl.value = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }))
  } catch (e) { pdfError.value = errorText(e) }
}

function close() {
  if (pdfUrl.value) URL.revokeObjectURL(pdfUrl.value)
  pdfUrl.value = ''
  pdfError.value = ''
  page.value = null
  tab.value = 'text'
  emit('close')
}

watch(() => props.target, (t) => { if (t) go(t.page) })
watch(tab, (value) => { if (value === 'pdf') loadPdf() })
</script>

<style scoped>
.nav { margin-bottom: 10px; }
.page-text { max-height: 62vh; overflow: auto; line-height: 1.8; font-size: 14px; white-space: pre-wrap; background: #fafbfd;
  border: 1px solid var(--line); border-radius: 8px; padding: 14px; }
.pdf { width: 100%; height: 70vh; border: 1px solid var(--line); border-radius: 8px; }
</style>
