<template>
  <div class="page reader-page">
    <div class="view-heading">
      <div>
        <div class="reader-breadcrumb"><button @click="router.push(base+'/library')">{{ t('文献库', 'Library') }}</button> <span>›</span> {{ t('论文阅读', 'Paper reader') }}</div>
        <h1>{{ data?.document.title || t('文献阅读器', 'Paper reader') }}</h1>
        <p v-if="data">{{data.document.authors || t('作者未知', 'Unknown author')}}<span v-if="data.document.venue"> · {{data.document.venue}}</span><span v-if="data.document.year"> · {{data.document.year}}</span></p>
      </div>
      <div class="row">
        <el-button @click="router.push(base + '/library')">{{ t('文献库', 'Library') }}</el-button
        ><el-button v-if="data?.wiki_id" type="primary" @click="router.push(base + '/wiki/' + data.wiki_id)"
          >{{ t('打开论文 Wiki ↗', 'Open paper Wiki ↗') }}</el-button
        >
      </div>
    </div>
    <div v-if="error" class="notice">{{ error }}</div>
    <div class="reader-workbench" v-if="data">
      <aside class="reader-nav">
        <div class="filter-heading">
          <b>{{ t('页面', 'Pages') }}</b
          ><button
            class="icon-action"
            @click="favorite = !favorite; saveProgress()"
            :title="favorite ? t('取消收藏', 'Remove from favorites') : t('收藏文献', 'Add to favorites')"
          >
            {{ favorite ? '★' : '☆' }}
          </button>
        </div>
        <div class="page-list">
          <button v-for="n in data.document.pages" :key="n" :class="{ active: n === pageNo }" @click="go(n)">
            <div v-if="thumbs[n]" class="page-thumbnail"><img :src="thumbs[n]" :alt="t('第 {n} 页预览', 'Page {n} preview', { n })"/></div><span>{{ n }} <i v-if="n===pageNo">●</i></span>
          </button>
        </div>
      </aside>
      <section class="reader-content"><div class="reader-meta"><span>{{ t('文献阅读', 'Reading') }}</span><span>{{ t('{value}% 已浏览', '{value}% read', { value: Math.round(pageNo / Math.max(1,data.document.pages)*100) }) }}</span></div>
        <div class="reader-controls">
          <button :disabled="pageNo <= 1" @click="go(pageNo - 1)">←</button
          ><el-input-number
            v-model="pageNo"
            :min="1"
            :max="Math.max(1, data.document.pages)"
            :controls="false"
            size="small"
            @change="go(pageNo)"
          /><span>/ {{ data.document.pages }}</span
          ><button :disabled="pageNo >= data.document.pages" @click="go(pageNo + 1)">→</button>
          <div class="spacer" />
          <div class="segmented">
            <button :class="{ active: mode === 'text' }" @click="mode = 'text'">{{ t('原文文本', 'Source text') }}</button
            ><button v-if="data.document.file_type === 'pdf'" :class="{ active: mode === 'pdf' }" @click="mode = 'pdf'">
              PDF
            </button>
          </div>
          <button
            v-if="mode === 'pdf'"
            @click="scale = Math.max(0.65, scale - 0.2); renderPdf()"
          >
            −</button
          ><button
            v-if="mode === 'pdf'"
            @click="scale = Math.min(2.2, scale + 0.2); renderPdf()"
          >
            ＋
          </button>
        </div>
        <div v-show="mode === 'pdf'" class="pdf-surface" ref="pdfSurface">
          <div v-if="pdfLoading" class="empty">{{ t('正在渲染 PDF…', 'Rendering PDF…') }}</div>
          <div v-if="pdfError" class="notice">{{ pdfError }}</div>
          <canvas ref="pdfCanvas"></canvas><div class="pdf-caption" v-if="!pdfLoading">{{ t('原始 PDF · 第 {page} / {pages} 页', 'Original PDF · page {page} / {pages}', { page: pageNo, pages: data.document.pages }) }}</div>
        </div>
        <div v-if="mode === 'text'" class="text-paper">
          <div class="paper-page-label"><span>{{ t('原文文本 · 第 {page} 页', 'Source text · page {page}', { page: pageNo }) }}</span><span>{{ t('可选择文本并创建证据笔记', 'Select text to create an evidence note') }}</span></div>
          <div class="reader-text" ref="textHost" @mouseup="selectText">
            <template v-if="highlight"
              ><span>{{ parts[0] }}</span
              ><mark>{{ parts[1] }}</mark
              ><span>{{ parts[2] }}</span></template
            ><template v-else>{{ text }}</template>
          </div>
          <div class="selection-bar" v-if="selection">
            <span>{{ t('已选取 {n} 字符', '{n} characters selected', { n: selection.excerpt.length }) }}</span
            ><el-button
              size="small"
              @click="body = ''; focusNote()"
              >{{ t('添加带证据笔记', 'Add evidence note') }}</el-button
            ><el-button size="small" @click="askSelection">{{ t('研究问答', 'Ask research') }}</el-button
            ><el-button size="small" text @click="selection = null">{{ t('取消', 'Cancel') }}</el-button>
          </div>
        </div>
      </section>
      <aside class="reader-notes">
        <div class="filter-heading">
          <b>{{ t('研究笔记', 'Research notes') }}</b><span class="mini-label">{{ data.notes.length }}</span>
        </div>
        <div v-if="selection" class="selected-excerpt">
          <b>{{ t('原文选区 · 第 {page} 页', 'Selected passage · page {page}', { page: selection.page }) }}</b>
          <p>{{ selection.excerpt }}</p>
        </div>
        <div class="reader-note-heading">{{ t('记录你的研究洞察', 'Capture your research insights') }}</div><el-input ref="noteInput" v-model="body" type="textarea" :rows="5" :placeholder="t('记录方法、实验或研究想法…', 'Record methods, experiments, or research ideas…')" />
        <div class="row" style="margin: 10px 0">
          <el-select v-model="noteColor" size="small" style="width: 110px"
            ><el-option value="amber" :label="t('关键证据', 'Key evidence')" /><el-option value="blue" :label="t('方法', 'Method')" /><el-option
              value="green"
              :label="t('实验结果', 'Results')" /><el-option value="purple" :label="t('研究想法', 'Research idea')"
          /></el-select>
          <div class="spacer" />
          <el-button type="primary" size="small" :disabled="!body.trim()" @click="saveNote">{{ t('保存笔记', 'Save note') }}</el-button>
        </div>
        <div v-for="n in data.notes" :key="n.id" class="reader-note" :class="'note-' + n.color">
          <div class="row">
            <small>{{ n.created_at }}</small>
            <div class="spacer" />
            <button class="icon-action" :title="t('编辑笔记', 'Edit note')" @click="editNote(n)">✎</button
            ><button class="icon-action" :title="t('删除笔记', 'Delete note')" @click="remove(n.id)">×</button>
          </div>
          <p>{{ n.body }}</p>
          <button v-if="data.wiki_id && project.my_role !== 'viewer'" class="text-action" @click="noteToWiki(n)">
            {{ t('添加到 Wiki', 'Add to Wiki') }}</button
          ><button v-if="n.evidence" class="note-source" @click="jump(n.evidence)">
            {{ t('第 {page} 页', 'Page {page}', { page: n.evidence.page }) }} · {{ n.evidence.excerpt.slice(0, 100) }} ↗
          </button>
        </div>
        <div v-if="!data.notes.length" class="muted-box">{{ t('选择原文段落并添加笔记，或记录你的想法。', 'Select a passage to add an evidence note, or jot down your own ideas.') }}</div>
      </aside>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errorText } from '../api'
import { t } from '../i18n'
import { getDocument, GlobalWorkerOptions, type PDFDocumentProxy } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
GlobalWorkerOptions.workerSrc = workerUrl
const props = defineProps<{ project: any }>(),
  route = useRoute(),
  router = useRouter(),
  base = computed(() => '/projects/' + props.project.id),
  docId = computed(() => Number(route.params.documentId))
const data = ref<any>(),
  pageNo = ref(1),
  favorite = ref(false),
  text = ref(''),
  highlight = ref(''),
  mode = ref('text'),
  error = ref(''),
  body = ref(''),
  noteColor = ref('amber'),
  selection = ref<any>(null),
  textHost = ref<HTMLElement>(),
  noteInput = ref<any>(),
  pdfCanvas = ref<HTMLCanvasElement>(),
  pdfSurface=ref<HTMLElement>(),thumbs=ref<Record<number,string>>({}),
  pdfLoading = ref(false),
  pdfError = ref(''),
  scale = ref(1.15)
let pdf: PDFDocumentProxy | null = null,
  renderTask: any = null,
  loadGeneration = 0
const parts = computed(() => {
  const i = text.value.indexOf(highlight.value)
  return i >= 0
    ? [text.value.slice(0, i), highlight.value, text.value.slice(i + highlight.value.length)]
    : [text.value, '', '']
})
async function load() {
  const generation = ++loadGeneration
  try {
    error.value = ''
    if (renderTask) renderTask.cancel()
    await pdf?.destroy()
    pdf = null
    thumbs.value = {}
    mode.value = 'text'
    const d = await api.get(base.value + '/reader/' + docId.value)
    if (generation !== loadGeneration) return
    data.value = d
    favorite.value = !!d.state.favorite
    highlight.value = String(route.query.text || '')
    await go(Number(route.query.page) || d.state.page || 1, true)
    if(d.document.file_type==='pdf'&&!highlight.value){mode.value='pdf'}
  } catch (e) {
    error.value = errorText(e)
  }
}
async function go(n: number, keep = false) {
  if (!data.value || n < 1 || n > Math.max(1, data.value.document.pages)) return
  pageNo.value = n
  selection.value = null
  if (!keep) highlight.value = ''
  try {
    const page = await api.get(base.value + '/documents/' + docId.value + '/pages/' + n)
    text.value = page.text
    await saveProgress()
    if (mode.value === 'pdf') await renderPdf()
  } catch (e) {
    error.value = errorText(e)
  }
}
async function saveProgress() {
  try {
    await api.put(base.value + '/reader/' + docId.value + '/progress', { page: pageNo.value, favorite: favorite.value })
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function renderPdf() {
  if (!data.value || data.value.document.file_type !== 'pdf') return
  pdfLoading.value = true
  pdfError.value = ''
  try {
    if (!pdf) {
      const file = await api.blob(base.value + '/documents/' + docId.value + '/file')
      pdf = await getDocument({ data: new Uint8Array(await file.arrayBuffer()) }).promise
    }
    if (renderTask) {
      renderTask.cancel()
      try {
        await renderTask.promise
      } catch {}
    }
    const p = await pdf.getPage(pageNo.value)
    const raw=p.getViewport({scale:1})
    const available=Math.max(265,(pdfSurface.value?.clientWidth||700)-56)
    const displayScale=Math.min(available/raw.width,1.35)*scale.value/1.15
    const ratio=Math.min(2,window.devicePixelRatio||1)
    const viewport = p.getViewport({ scale: displayScale*ratio })
    await nextTick()
    const c = pdfCanvas.value
    if (!c) return
    c.width = Math.round(viewport.width)
    c.height = Math.round(viewport.height)
    c.style.width=Math.round(viewport.width/ratio)+'px'
    c.style.height=Math.round(viewport.height/ratio)+'px'
    renderTask = p.render({ canvas: c, canvasContext: c.getContext('2d')!, viewport })
    await renderTask.promise
    renderThumbnails()
  } catch (e: any) {
    if (e.name !== 'RenderingCancelledException') pdfError.value = errorText(e)
  } finally {
    pdfLoading.value = false
  }
}
let thumbnailsRunning=false
async function renderThumbnails(){
  if(!pdf||thumbnailsRunning)return
  const document=pdf
  thumbnailsRunning=true
  try{
    const first=Math.max(1,pageNo.value-4),last=Math.min(document.numPages,pageNo.value+8)
    for(let i=first;i<=last;i++){
      if(pdf!==document)break
      if(thumbs.value[i])continue
      const p=await document.getPage(i),v=p.getViewport({scale:.15}),c=window.document.createElement('canvas')
      c.width=Math.round(v.width);c.height=Math.round(v.height)
      await p.render({canvas:c,canvasContext:c.getContext('2d')!,viewport:v}).promise
      if(pdf===document)thumbs.value={...thumbs.value,[i]:c.toDataURL('image/png')}
    }
  }catch{} finally{thumbnailsRunning=false}
}
function selectText() {
  const sel = window.getSelection()
  if (
    !sel ||
    sel.rangeCount === 0 ||
    !textHost.value ||
    !textHost.value.contains(sel.anchorNode) ||
    !textHost.value.contains(sel.focusNode)
  )
    return
  const excerpt = sel.toString()
  if (!excerpt.trim()) return
  const range = sel.getRangeAt(0),
    prefix = document.createRange()
  prefix.selectNodeContents(textHost.value)
  prefix.setEnd(range.startContainer, range.startOffset)
  const start = Array.from(prefix.toString()).length
  const end = start + Array.from(excerpt).length
  if (Array.from(text.value).slice(start, end).join('') !== excerpt) {
    ElMessage.warning(t('选区未能精确映射到原文', 'The selection could not be mapped precisely to the source text.'))
    return
  }
  selection.value = { document_id: docId.value, page: pageNo.value, char_start: start, char_end: end, excerpt }
}
function focusNote() {
  noteInput.value?.focus()
}
async function saveNote() {
  try {
    await api.post(base.value + '/reader/' + docId.value + '/notes', {
      body: body.value,
      color: noteColor.value,
      anchor: selection.value || undefined,
    })
    body.value = ''
    selection.value = null
    data.value = await api.get(base.value + '/reader/' + docId.value)
    ElMessage.success(t('笔记已保存', 'Note saved'))
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function editNote(n: any) {
  try {
    const result = await ElMessageBox.prompt(
      t('编辑研究笔记', 'Edit research note'),
      t('修改笔记', 'Edit note'),
      {
        inputValue: n.body,
        inputType: 'textarea',
        inputPlaceholder: t('输入笔记内容', 'Write your note…'),
        confirmButtonText: t('保存', 'Save'),
        cancelButtonText: t('取消', 'Cancel'),
      },
    )
    if (!result.value.trim()) return
    await api.patch(base.value + '/reader/' + docId.value + '/notes/' + n.id, { body: result.value, color: n.color })
    data.value = await api.get(base.value + '/reader/' + docId.value)
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(errorText(e))
  }
}
async function noteToWiki(n: any) {
  try {
    const w = await api.get(base.value + '/wiki/pages/' + data.value.wiki_id)
    const block =
      '\n\n## ' + t('研究笔记', 'Research notes') + '\n\n' +
      n.body +
      (n.evidence
        ? '\n\n> ' + n.evidence.excerpt + '\n\n' + t('原文第 {page} 页', 'Source page {page}', { page: n.evidence.page })
        : '')
    await api.patch(base.value + '/wiki/pages/' + w.id, {
      title: w.title,
      markdown: w.markdown + block,
      base_revision: w.revision,
    })
    ElMessage.success(t('研究笔记已添加到 Wiki', 'Research note added to Wiki'))
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
async function remove(id: number) {
  try {
    await ElMessageBox.confirm(t('删除此笔记？', 'Delete this note?'), t('删除确认', 'Delete note'), {
      confirmButtonText: t('删除', 'Delete'),
      cancelButtonText: t('取消', 'Cancel'),
    })
    await api.delete(base.value + '/reader/' + docId.value + '/notes/' + id)
    data.value = await api.get(base.value + '/reader/' + docId.value)
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(errorText(e))
  }
}
function jump(a: any) {
  mode.value = 'text'
  highlight.value = a.excerpt
  go(a.page, true)
}
function askSelection() {
  router.push(
    base.value +
      '/research?docs=' +
      docId.value +
      '&question=' +
      encodeURIComponent('Explain this passage: ' + selection.value.excerpt),
  )
}
watch(mode, (v) => {
  if (v === 'pdf') renderPdf()
})
watch(docId, load)
onMounted(load)
onBeforeUnmount(() => {
  renderTask?.cancel()
  pdf?.destroy()
})
</script>
