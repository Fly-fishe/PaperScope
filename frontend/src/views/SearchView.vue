<template>
  <div class="page discovery-page">
    <div class="view-heading"><div><h1>知识检索</h1><p>从 Wiki 概念发现关联论文，再回到原文证据。</p></div><el-button @click="router.push(base+'/graph')">探索知识图谱 ↗</el-button></div>
    <section class="search-command">
      <div class="search-field"><el-icon><Search/></el-icon><input v-model="query" placeholder="输入问题，例如 How can the storage footprint of token-level vectors be shrunk?" @keydown.enter="search"/><el-button type="primary" :loading="busy" :disabled="query.trim().length<2" @click="search">检索</el-button></div>
      <div class="row search-modes"><el-select v-model="method" aria-label="检索方法" style="width:210px"><el-option v-for="m in methods" :key="m" :value="m" :label="name(m)"/></el-select><el-checkbox v-model="compareAll">基线并排对比</el-checkbox><span class="spacer"/><span class="subtle" v-if="results[0]">{{results[0].elapsed_ms}} ms · {{results[0].results.length}} 条原文证据</span></div>
    </section>
    <el-alert v-if="error" :title="error" type="error" show-icon style="margin:12px 0"/>
    <div v-if="!results.length&&!busy" class="discovery-empty"><el-icon><Search/></el-icon><h2>开始一次知识探索</h2><p>检索 Wiki 正文、关联节点及原始文献。将核验的证据提交为更新建议，审核后进入下一次检索。</p></div>
    <div v-if="results.length" class="discovery-grid" :class="{ 'baseline-only':compareAll||!wikiMode }">
      <section class="discovery-results">
        <div v-if="wikiMode" class="search-flow"><span>Wiki 命中 {{wiki.length}}</span><i>→</i><span>图谱候选 {{scope?.document_ids?.length||0}} 篇</span><i>→</i><span>原文证据 {{results[0].results.length}}</span></div>
        <section v-if="!compareAll&&results[0]?.evidence_trace" class="search-command" style="margin-bottom:12px"><div class="section-head"><h2>证据需求与检索预算</h2><span class="subtle">开发阶段 · 启发式匹配</span></div><div class="row"><el-tag effect="plain">{{results[0].evidence_trace.expanded?'已扩展图谱':'直接检索'}}</el-tag><el-tag effect="plain">预计 token {{results[0].evidence_trace.estimated_tokens}} / {{results[0].evidence_trace.token_budget}}</el-tag></div><div v-for="s in results[0].evidence_trace.requirements" :key="s.id" style="margin:8px 0"><div class="row"><span class="subtle">{{s.kind==='topic'?'主题需求':s.text}}</span><span class="spacer"/><span class="subtle">{{Math.round(100*(results[0].evidence_trace.final_coverage[s.id]||0))}}%</span></div><el-progress :percentage="Math.round(100*(results[0].evidence_trace.final_coverage[s.id]||0))" :show-text="false" :stroke-width="5"/></div></section>
        <div v-for="r in results" :key="r.method" class="search-result-list">
          <div class="section-head"><h2>{{wikiMode&&!compareAll?'论文原文与证据':name(r.method)}}</h2><span class="subtle">{{r.results.length}} 条</span></div>
          <div v-if="!r.results.length" class="empty">没有匹配的原文证据</div>
          <article v-for="hit in r.results" :key="hit.chunk_id" class="hit search-hit">
            <div class="row"><span class="paper-number">{{String(hit.rank).padStart(2,'0')}}</span><span class="source-type">论文原文</span><span class="spacer"/><span class="subtle">第 {{hit.page}} 页 · {{SECTION[hit.section]||hit.section}}</span></div>
            <button class="hit-title" @click="open(hit)">{{hit.title}}</button>
            <p class="excerpt-text">{{hit.text}}</p>
            <div class="row"><span v-if="hit.retrieval_sources?.includes('verified_anchor')" class="knowledge-chip">已核验关联证据</span><span v-else-if="hit.retrieval_sources?.includes('wiki_graph')" class="knowledge-chip">Wiki 图谱扩展</span><span class="subtle">检索分 {{hit.final_score.toFixed(3)}}</span><span v-if="hit.graph_path?.length" class="subtle">关联路径 {{hit.graph_path.length}} 跳</span><span class="spacer"/><el-button size="small" text @click="open(hit)">原文页 ↗</el-button><el-button size="small" text @click="read(hit)">阅读器 ↗</el-button><el-button v-if="canEdit" size="small" type="primary" plain @click="propose(hit)">补充 Wiki</el-button><el-button v-if="canEdit&&modelReady" size="small" text @click="extractKnowledge(hit)">AI 抽取知识</el-button></div>
          </article>
        </div>
        <el-collapse v-if="results[0]?.plan" class="query-analysis"><el-collapse-item title="检索策略与候选解释" name="plan"><div class="row"><el-tag>{{QTYPE[plan.qtype]}}</el-tag><el-tag effect="plain">α {{results[0].alpha}}</el-tag><el-tag effect="plain">候选 {{results[0].pool_size}}</el-tag></div><p v-if="wikiMode" class="subtle">{{results[0].expanded_query}}</p><ul class="subtle"><li v-for="r in plan.reasons" :key="r">{{r}}</li></ul></el-collapse-item></el-collapse>
      </section>
      <aside v-if="wikiMode&&!compareAll" class="knowledge-side">
        <div class="section-head" style="margin:0 0 10px"><h2>知识更新队列 · {{pending.length}}</h2><el-button size="small" text @click="loadProposals">刷新</el-button></div>
        <article v-for="p in pending" :key="p.id" class="wiki-hit pending-card"><b>{{p.payload.title}}</b><p>{{p.evidence?.excerpt}}</p><span class="subtle">{{p.evidence?.document_title}} · 第 {{p.evidence?.page}} 页</span><div class="row" v-if="canEdit"><el-button size="small" @click="decide(p,false)">拒绝</el-button><el-button size="small" type="primary" @click="decide(p,true)">审核并更新</el-button></div></article>
        <div v-if="!pending.length" class="muted-box">没有待审核的检索证据。补充 Wiki 后会在此出现。</div>

        <div class="section-head"><h2>Wiki 知识匹配</h2><span class="subtle">{{wiki.length}} 页</span></div>
        <article v-for="w in wiki" :key="w.id" class="wiki-hit"><div class="row"><span class="wiki-symbol">◇</span><span class="subtle">{{kind(w.kind)}} · 版本 {{w.revision}}</span></div><button @click="router.push(base+'/wiki/'+w.id)" class="wiki-hit-title">{{w.title}}</button><p>{{cleanSnippet(w.snippet)}}</p><div class="row"><el-button size="small" text @click="router.push(base+'/wiki/'+w.id)">阅读 Wiki</el-button><el-button size="small" text @click="router.push(base+'/graph?focus='+w.node_id)">关联图谱</el-button></div></article>
        <div v-if="!wiki.length" class="muted-box">当前没有匹配的 Wiki，仍可查阅论文原文并建立知识页面。</div>
      </aside>
    </div>
    <el-dialog v-model="proposalOpen" title="将原文证据补充到 Wiki" width="min(620px,94vw)"><p class="subtle">原文摘录将通过服务器核验，提交为待审核更新。审核后保存新 Wiki 修订，并建立文献关联。</p><div v-if="chosenHit" class="evidence-card"><b>{{chosenHit.title}} · 第 {{chosenHit.page}} 页</b><p>{{chosenHit.text}}</p></div><el-form label-position="top"><el-form-item label="目标 Wiki 页面"><el-select v-model="targetPage" filterable style="width:100%"><el-option v-for="p in pages" :key="p.id" :value="p.id" :label="p.title"/></el-select></el-form-item><el-form-item label="研究备注（可选）"><el-input v-model="note" type="textarea" :rows="2"/></el-form-item></el-form><template #footer><el-button @click="proposalOpen=false">取消</el-button><el-button type="primary" :disabled="!targetPage" @click="submitProposal">提交更新建议</el-button></template></el-dialog>
    <SourceViewer :target="source" @close="source=null"/>
  </div>
</template>
<script setup lang="ts">
import {computed,ref} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {Search} from '@element-plus/icons-vue'
import {ElMessage} from 'element-plus'
import SourceViewer,{type SourceTarget} from '../components/SourceViewer.vue'
import {api,errorText} from '../api'
import {METHOD,QTYPE,SECTION} from '../labels'
const props=defineProps<{project:any}>(),router=useRouter(),route=useRoute(),base=computed(()=>'/projects/'+props.project.id)
const canEdit=computed(()=>props.project.my_role!=='viewer'),baselines=['dynamic','fixed','dense','bm25'],semanticReady=ref(false),methods=computed(()=>['evidence',...(semanticReady.value?['evidence_semantic','semantic']:[]),'wiki',...baselines])
const query=ref(String(route.query.q||'')),method=ref('evidence'),compareAll=ref(false),busy=ref(false),error=ref(''),results=ref<any[]>([]),source=ref<SourceTarget|null>(null)
const wikiMode=computed(()=>['wiki','evidence','evidence_semantic'].includes(results.value[0]?.method)),wiki=computed(()=>results.value[0]?.wiki_results||[]),scope=computed(()=>results.value[0]?.graph_scope),plan=computed(()=>results.value[0]?.plan)
const modelReady=ref(false)
api.get(base.value+'/knowledge/status').then((s:any)=>{modelReady.value=!!s.model;semanticReady.value=!!s.semantic}).catch(()=>{})
async function extractKnowledge(hit:any){try{await api.post(base.value+'/knowledge/ingest',{document_ids:[hit.document_id]});ElMessage.success('已提交知识抽取任务，请在图谱研究助手审核');router.push({path:base.value+'/research',query:{tab:'knowledge'}})}catch(e){ElMessage.error(errorText(e))}}
const pending=ref<any[]>([]),pages=ref<any[]>([]),proposalOpen=ref(false),chosenHit=ref<any>(),targetPage=ref<number|null>(null),note=ref('')
const cleanSnippet=(s:string)=>s.replace(/\[\[([^\]|]+)\|([^\]]+)\]\]/g,'$2').replace(/^#+\s*/gm,'').replace(/\n+/g,' ').trim()
const name=(m:string)=>m==='evidence_semantic'?'语义证据融合（实验）':m==='semantic'?'BGE + 语义重排':m==='evidence'?'证据覆盖融合（实验）':m==='wiki'?'原 Wiki 图谱融合':METHOD[m]||m
const kind=(k:string)=>({paper:'论文',topic:'主题',method:'方法',dataset:'数据集',claim:'主张',metric:'指标',note:'笔记'} as Record<string,string>)[k]||k
async function search(){if(query.value.trim().length<2)return;busy.value=true;error.value='';try{const chosen=compareAll.value?methods.value:[method.value];results.value=await Promise.all(chosen.map(m=>api.post(base.value+'/search',{query:query.value,method:m,k:10})));if(wikiMode.value)await loadProposals()}catch(e){error.value=errorText(e)}finally{busy.value=false}}
function open(hit:any){source.value={projectId:props.project.id,documentId:hit.document_id,page:hit.page,charStart:hit.char_start,charEnd:hit.char_end,title:hit.title,fileType:hit.file_type,locationUnit:hit.location_unit}}
function read(hit:any){router.push({path:base.value+'/reader/'+hit.document_id,query:{page:hit.page,text:hit.text}})}
async function loadProposals(){try{const all=await api.get(base.value+'/knowledge/proposals');pending.value=all.filter((p:any)=>p.kind==='wiki_evidence'&&p.state==='pending')}catch(e){ElMessage.error(errorText(e))}}
async function propose(hit:any){try{pages.value=await api.get(base.value+'/wiki/pages');chosenHit.value=hit;targetPage.value=wiki.value.find((w:any)=>w.document_id!==hit.document_id)?.id||pages.value.find((p:any)=>p.document_id===hit.document_id)?.id||null;note.value='';proposalOpen.value=true}catch(e){ElMessage.error(errorText(e))}}
async function submitProposal(){const h=chosenHit.value;try{const result=await api.post(base.value+'/wiki/evidence-proposals',{page_id:targetPage.value,anchor:{document_id:h.document_id,page:h.page,char_start:h.char_start,char_end:h.char_end,excerpt:h.text},note:note.value});proposalOpen.value=false;ElMessage.success(result.duplicate?'该证据已提交或审核':'更新建议已提交');await loadProposals()}catch(e){ElMessage.error(errorText(e))}}
async function decide(p:any,accept:boolean){try{await api.post(base.value+'/knowledge/proposals/'+p.id+'/decision',{accept});ElMessage.success(accept?'Wiki 已更新，重新检索将使用新修订':'已拒绝建议');await loadProposals();if(accept)await search()}catch(e){ElMessage.error(errorText(e))}}
if(query.value.trim())search()
</script>
<style scoped>
.search-command{border:1px solid #e0e6e8;border-radius:14px;background:#fff;padding:16px;box-shadow:0 4px 22px #516d7710}.search-field{display:flex;align-items:center;gap:12px;border:1px solid #d8e5e6;padding:7px 8px 7px 14px;border-radius:10px;background:#fbfcfc}.search-field .el-icon{color:#6d8994;font-size:20px}.search-field input{width:100%;min-width:0;border:0;background:transparent;outline:none;font:inherit;font-size:14px;padding:8px 0}.search-modes{margin-top:12px}.discovery-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(290px,.48fr);gap:20px;margin-top:20px}.discovery-grid.baseline-only{grid-template-columns:1fr}.discovery-results,.knowledge-side{min-width:0}.search-flow{display:flex;align-items:center;gap:9px;flex-wrap:wrap;background:#edf6f4;color:#336e71;border-radius:10px;padding:10px 13px;font-size:12px;margin-bottom:18px}.search-flow i{font-style:normal;color:#80a9a5}.search-result-list{margin-bottom:16px}.search-hit{background:#fff;border:1px solid #e4eaec;border-radius:11px;padding:16px;margin:10px 0;box-shadow:0 2px 10px #375a6810}.paper-number{font:600 13px Inter,sans-serif;color:#60848c}.source-type{font-size:11px;color:#657b85}.hit-title,.wiki-hit-title{border:0;background:none;text-align:left;font-size:17px;color:#1c3c4e;font-weight:650;padding:8px 0;line-height:1.45;cursor:pointer}.hit-title:hover,.wiki-hit-title:hover{color:#237f81}.excerpt-text{font-size:13px;color:#526b76;line-height:1.75;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:4;overflow:hidden;margin:4px 0 12px}.knowledge-chip{background:#e7f2ef;color:#39736e;font-size:11px;padding:4px 7px;border-radius:5px}.knowledge-side{border-left:1px solid #e0e6e8;padding-left:18px}.wiki-hit{background:white;border:1px solid #e4eaec;border-radius:10px;padding:13px;margin:9px 0}.wiki-hit-title{font-size:15px;display:block}.wiki-hit p{font-size:12px;line-height:1.7;color:#667d88;overflow-wrap:anywhere;white-space:pre-line}.wiki-symbol{background:#e4e9f6;color:#7d76b5;padding:4px 8px;border-radius:7px}.pending-card{border-left:3px solid #d1ac72}.query-analysis{margin-top:16px}.discovery-empty{text-align:center;padding:80px 18px;color:#6d838d}.discovery-empty .el-icon{font-size:36px;color:#89a7a8}.discovery-empty h2{color:#42626e;font-size:21px}.discovery-empty p{font-size:13px;max-width:560px;margin:auto;line-height:1.7}@media(max-width:900px){.discovery-grid{grid-template-columns:1fr}.knowledge-side{border-left:0;padding-left:0}}
</style>
