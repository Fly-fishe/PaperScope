<template>
  <div class="network-shell">
    <div v-for="g in clusterTints" :key="g.id" class="cluster-tint" :style="{left:g.x+'px',top:g.y+'px',width:g.w+'px',height:g.h+'px',background:g.color}"></div>
    <div ref="host" class="graph-canvas" role="application" :aria-label="t('可交互知识图谱', 'Interactive knowledge graph')"></div>
    <div v-if="!mini && selected.length===1 && activeNode && popup" class="node-popover" :style="{left:popup.x+'px',top:popup.y+'px'}">
      <span class="node-popover-type"><i :style="{background:colors[activeNode.kind]}"/>{{kindName(activeNode.kind)}}</span><strong>{{activeNode.title}}</strong><div class="row"><button @click.stop="emit('open-wiki',activeNode.id)">{{ t('查看 Wiki', 'View Wiki') }}</button><button @click.stop="emit('focus',activeNode.id)">{{ t('聚焦节点', 'Focus node') }}</button></div>
    </div>
    <div v-if="!mini && overview.nodes.length" class="network-minimap" :title="t('全景导航', 'Overview map')">
      <svg viewBox="0 0 150 90" :aria-label="t('图谱全景缩略图', 'Graph overview thumbnail')" @click="minimapClick">
        <line v-for="e in overview.edges" :key="e.id" :x1="e.x1" :y1="e.y1" :x2="e.x2" :y2="e.y2" stroke="#b8c8d2" stroke-width=".6"/>
        <circle v-for="n in overview.nodes" :key="n.id" :cx="n.x" :cy="n.y" :r="n.r" :fill="n.color"/>
        <rect v-if="overview.viewport" :x="overview.viewport.x" :y="overview.viewport.y" :width="overview.viewport.w" :height="overview.viewport.h" fill="#648cb00e" stroke="#6e95b0" stroke-width="1" rx="2"/>
      </svg><span>{{ t('全景导航', 'Overview map') }}</span>
    </div>
  </div>
</template>
<script setup lang="ts">
import {computed,onBeforeUnmount,onMounted,ref,watch} from 'vue'
import cytoscape,{type Core,type ElementDefinition} from 'cytoscape'
import {t} from '../i18n'
const props=withDefaults(defineProps<{nodes:any[],edges:any[],selected?:number[],mini?:boolean,layout?:string,allLabels?:boolean}>(),{selected:()=>[],mini:false,layout:'cose',allLabels:true})
const emit=defineEmits<{(e:'node',id:number,add:boolean):void;(e:'edge',id:number):void;(e:'focus',id:number):void;(e:'open-wiki',id:number):void}>()
const host=ref<HTMLDivElement>(),popup=ref<{x:number,y:number}|null>(null),overview=ref<any>({nodes:[],edges:[],viewport:null}),clusterTints=ref<any[]>([])
const activeNode=computed(()=>props.nodes.find(n=>n.id===props.selected[0]))
const colors:Record<string,string>={paper:'#79aee3',topic:'#b7a0d9',method:'#66b9a5',dataset:'#70b6cf',claim:'#e6b282',metric:'#c6ba79',note:'#d79fc0'}
const strokes:Record<string,string>={paper:'#4d83b8',topic:'#8c72bf',method:'#459b86',dataset:'#4d98b8',claim:'#c78c55',metric:'#a79754',note:'#b67c9e'}
const kindName=(k:string)=>({paper:t('论文','Paper'),topic:t('研究主题','Research topic'),method:t('方法','Method'),dataset:t('数据集','Dataset'),claim:t('科学主张','Scientific claim'),metric:t('指标','Metric'),note:t('笔记','Note')} as Record<string,string>)[k]||k
let cy:Core|undefined,observer:ResizeObserver|undefined,lastTap={id:'',time:0}
let displayGroups:{id:number,members:number[],color:string}[]=[]
const palettes=[{fill:'#b9d8f1',stroke:'#6c9ace',tint:'#baddf446'},{fill:'#d9c6ee',stroke:'#a28acc',tint:'#daccf042'},{fill:'#c5e5d4',stroke:'#77af94',tint:'#b8e2cb3d'},{fill:'#f4dcbb',stroke:'#d2a36b',tint:'#f2d9b43d'}]
let overviewTransform={x:0,y:0,scale:1,offsetX:0,offsetY:0}
const degree=()=>{const d:Record<number,number>={};props.edges.forEach(e=>{d[e.source_id]=(d[e.source_id]||0)+1;d[e.target_id]=(d[e.target_id]||0)+1});return d}
function label(n:any){const title=n.title.replace(/\s+/g,' ');if(n.kind==='paper'&&title.includes(':')){const first=title.split(':')[0];if(first.length<30)return first}return title.length>29?title.slice(0,26)+'…':title}
function elements():ElementDefinition[]{const d=degree();const ns=new Map(props.nodes.map(n=>[n.id,n]));return [...props.nodes.map(n=>{const hub=n.kind==='topic'||n.kind==='method';return {data:{id:'n'+n.id,label:label(n),fill:colors[n.kind]||'#a7b8c5',stroke:strokes[n.kind]||'#829aa9',size:hub?Math.min(80,42+Math.sqrt(d[n.id]||0)*9):Math.min(39,26+Math.sqrt(d[n.id]||0)*3),fullTitle:n.title,kind:n.kind,nodeId:n.id}}}),...props.edges.map(e=>({data:{id:'e'+e.id,source:'n'+e.source_id,target:'n'+e.target_id,label:e.relation,edgeId:e.id,color:e.relation==='REFUTES'?'#c87885':e.relation==='SUPPORTS'?'#5ca98e':e.origin==='wiki'?'#aa9bc8':strokes[ns.get(e.target_id)?.kind]||'#96afbf',origin:e.origin}}))]}
function paint(){if(!cy)return;cy.nodes().removeClass('chosen show-label');cy.edges().removeClass('connected');props.selected.forEach(id=>{const n=cy!.getElementById('n'+id);n.addClass('chosen');n.connectedEdges().addClass('connected')});cy.nodes().toggleClass('show-label',props.allLabels||props.mini||cy.zoom()>0.9);updateOverlay()}
function clusteredLayout(){
  if(!cy)return
  const ns=props.nodes,d=degree(),byId=new Map(ns.map(n=>[n.id,n])),adj=new Map<number,number[]>()
  props.edges.forEach(e=>{adj.set(e.source_id,[...(adj.get(e.source_id)||[]),e.target_id]);adj.set(e.target_id,[...(adj.get(e.target_id)||[]),e.source_id])})
  const hubCandidates=ns.filter(n=>n.kind==='topic'||n.kind==='method').sort((a,b)=>(d[b.id]||0)-(d[a.id]||0)||a.id-b.id)
  const count=ns.length<=9?1:Math.min(4,Math.max(2,Math.round(ns.length/9)))
  const hubs=(hubCandidates.length?hubCandidates:[...ns].sort((a,b)=>(d[b.id]||0)-(d[a.id]||0))).slice(0,count)
  const groups=hubs.map(h=>({hub:h,nodes:[] as any[]}))
  ns.filter(n=>!hubs.some(h=>h.id===n.id)).sort((a,b)=>Number(b.kind==='paper')-Number(a.kind==='paper') || (d[b.id]||0)-(d[a.id]||0)).forEach(n=>{
    const near=adj.get(n.id)||[]
    const scores=groups.map(g=>near.includes(g.hub.id)?10:near.reduce((sum,id)=>sum+((adj.get(id)||[]).includes(g.hub.id)?1:0),0))
    const best=Math.max(...scores)
    const candidates=groups.filter((_,i)=>scores[i]===best);const g=[...candidates].sort((a,b)=>a.nodes.length-b.nodes.length)[0]
    if(g)g.nodes.push(n)
  })
  const centers=groups.length===3?[{x:275,y:210},{x:850,y:200},{x:560,y:730}]:[{x:280,y:220},{x:850,y:220},{x:280,y:730},{x:850,y:730}]
  displayGroups=groups.map((g,i)=>({id:g.hub.id,members:[g.hub.id,...g.nodes.map(n=>n.id)],color:palettes[i%4].tint}))
  const xy:Record<string,{x:number,y:number}>={}
  groups.forEach((g,i)=>{
    const c=groups.length===1?{x:480,y:350}:groups.length===2?{x:280+i*510,y:350}:centers[i]
    xy['n'+g.hub.id]=c
    const palette=palettes[i%4];for(const n of [g.hub,...g.nodes]){const item=cy!.getElementById('n'+n.id);item.data({fill:palette.fill,stroke:palette.stroke,size:n.id===g.hub.id?Math.min(88,55+Math.sqrt(d[n.id]||0)*9):n.kind==='topic'?44:31})}
    const children=g.nodes.sort((a,b)=>(d[b.id]||0)-(d[a.id]||0)||a.id-b.id)
    const radius=Math.max(155,Math.min(230,children.length*33))
    children.forEach((n,j)=>{const angle=2*Math.PI*j/Math.max(1,children.length)+i*.55-.7;const r=radius+(j%2)*20;xy['n'+n.id]={x:c.x+Math.cos(angle)*r,y:c.y+Math.sin(angle)*r*.8}})
  })
  // The preset is a deterministic display grouping using existing adjacency, not a scientific clustering result.
  cy.layout({name:'preset',positions:xy,fit:true,padding:props.mini?18:42,animate:false} as any).run()
  updateOverlay()
}
function runLayout(){if(!cy||!cy.nodes().length)return;displayGroups=[];clusterTints.value=[];if(props.layout==='cose'&&props.nodes.length<=120)clusteredLayout();else cy.layout({name:props.layout==='circle'?'circle':props.layout==='grid'?'grid':'cose',animate:false,fit:true,padding:props.mini?20:45,nodeRepulsion:22000,idealEdgeLength:130,gravity:.12} as any).run();updateOverlay()}
function refresh(){if(!cy)return;const previous=new Map(cy.nodes().toArray().map(n=>[n.id(),{p:n.position(),locked:n.locked()}]));cy.batch(()=>{cy!.elements().remove();cy!.add(elements());cy!.nodes().forEach(n=>{const p=previous.get(n.id());if(p){n.position(p.p);if(p.locked)n.lock()}})});if(previous.size!==cy.nodes().length||cy.nodes().toArray().some(n=>!previous.has(n.id())))runLayout();paint()}
function updateOverlay(){if(!cy||!host.value)return;const active=activeNode.value&&cy.getElementById('n'+activeNode.value.id);if(active&&active.length&&!props.mini){const p=active.renderedPosition();popup.value={x:Math.min(Math.max(8,p.x+active.renderedWidth()/2+13),Math.max(8,host.value.clientWidth-240)),y:Math.min(Math.max(8,p.y-55),Math.max(8,host.value.clientHeight-125))}}else popup.value=null
if(!props.mini&&displayGroups.length>1){clusterTints.value=displayGroups.map(g=>{const pts=g.members.map(id=>cy!.getElementById('n'+id)).filter(n=>n.length).map(n=>n.renderedPosition());if(!pts.length)return null;const minX=Math.min(...pts.map(p=>p.x))-35,maxX=Math.max(...pts.map(p=>p.x))+35,minY=Math.min(...pts.map(p=>p.y))-35,maxY=Math.max(...pts.map(p=>p.y))+35;return {id:g.id,x:minX,y:minY,w:maxX-minX,h:maxY-minY,color:g.color}}).filter(Boolean)}else clusterTints.value=[];if(props.mini||!cy.nodes().length)return;const bb=cy.elements().boundingBox({includeLabels:false});const sc=Math.min(140/Math.max(1,bb.w),80/Math.max(1,bb.h));const ox=(150-bb.w*sc)/2,oy=(90-bb.h*sc)/2;overviewTransform={x:bb.x1,y:bb.y1,scale:sc,offsetX:ox,offsetY:oy};const map=(p:any)=>({x:(p.x-bb.x1)*sc+ox,y:(p.y-bb.y1)*sc+oy});const ex=cy.extent(),a=map({x:ex.x1,y:ex.y1}),b=map({x:ex.x2,y:ex.y2});overview.value={nodes:cy.nodes().toArray().map(n=>({...map(n.position()),id:n.id(),color:n.data('stroke'),r:n.data('kind')==='topic'?2.6:1.5})),edges:cy.edges().toArray().map(e=>{const x=map(e.source().position()),y=map(e.target().position());return {id:e.id(),x1:x.x,y1:x.y,x2:y.x,y2:y.y}}),viewport:{x:Math.max(0,a.x),y:Math.max(0,a.y),w:Math.max(0,Math.min(150,b.x)-Math.max(0,a.x)),h:Math.max(0,Math.min(90,b.y)-Math.max(0,a.y))}}}
function minimapClick(e:MouseEvent){if(!cy)return;const rect=(e.currentTarget as SVGElement).getBoundingClientRect();const t=overviewTransform;const x=((e.clientX-rect.left)*150/rect.width-t.offsetX)/t.scale+t.x,y=((e.clientY-rect.top)*90/rect.height-t.offsetY)/t.scale+t.y;cy.pan({x:cy.width()/2-x*cy.zoom(),y:cy.height()/2-y*cy.zoom()})}
function zoom(delta:number){if(cy)cy.zoom({level:Math.max(.15,Math.min(3,cy.zoom()*delta)),renderedPosition:{x:cy.width()/2,y:cy.height()/2}})}
function fit(){cy?.fit(undefined,props.mini?18:40)}
function center(id:number){const n=cy?.getElementById('n'+id);if(n?.length)cy?.animate({center:{eles:n},zoom:Math.max(.85,cy.zoom())},{duration:200})}
function snapshot(){return cy?{version:4,positions:Object.fromEntries(cy.nodes().toArray().map(n=>[n.data('nodeId'),{...n.position(),locked:n.locked()}])),zoom:cy.zoom(),pan:cy.pan()}:null}
function restoreSnapshot(s:any){if(!cy||s?.version!==4)return;cy.batch(()=>{for(const [id,p] of Object.entries<any>(s.positions||{})){const n=cy!.getElementById('n'+id);if(n.length){n.unlock();n.position({x:p.x,y:p.y});if(p.locked)n.lock()}}});if(s.zoom)cy.zoom(s.zoom);if(s.pan)cy.pan(s.pan);updateOverlay()}
function pin(id:number){const n=cy?.getElementById('n'+id);if(n?.length){if(n.locked())n.unlock();else n.lock();return n.locked()}return false}
function exportImage(){return cy?.png({bg:'#fcfaf8',full:true,scale:2})}
onMounted(()=>{if(!host.value)return;cy=cytoscape({container:host.value,elements:elements(),layout:{name:'preset'},minZoom:.14,maxZoom:3,selectionType:'additive',boxSelectionEnabled:true,style:[
{selector:'node',style:{'background-color':'data(fill)','width':'data(size)','height':'data(size)','label':'data(label)','color':'#263e50','font-family':'Inter, Microsoft YaHei, sans-serif','font-size':props.mini?13:15,'text-valign':'bottom','text-margin-y':6,'text-outline-width':2.5,'text-outline-color':'#fcfaf8','text-wrap':'wrap','text-max-width':'125px','min-zoomed-font-size':7,'border-width':1.8,'border-color':'data(stroke)','border-opacity':.8} as any},
{selector:'node[kind = "topic"], node[kind = "method"]',style:{'text-valign':'center','text-margin-y':0,'font-weight':'bold','font-size':14,'text-max-width':'78px','text-outline-width':0,'background-opacity':.84,'border-width':2.5} as any},
{selector:'node[kind = "paper"]',style:{'font-size':14,'text-opacity':0} as any},
{selector:'node[kind = "dataset"]',style:{shape:'round-rectangle'} as any},
{selector:'edge',style:{'line-color':'data(color)','opacity':.42,'width':1.6,'curve-style':'unbundled-bezier','control-point-distances':28,'control-point-weights':.5,'target-arrow-shape':'triangle','target-arrow-color':'data(color)','arrow-scale':.62} as any},
{selector:'edge[origin = "reference"]',style:{'opacity':.19,'width':1.1} as any},{selector:'edge[origin = "wiki"]',style:{'line-style':'dashed','opacity':.37} as any},
{selector:'.chosen, node:selected',style:{'border-width':4,'border-color':'#397fe4','border-opacity':1,'font-weight':'bold','color':'#183b69','text-opacity':1,'overlay-color':'#93bdf8','overlay-opacity':.18,'overlay-padding':8} as any},
{selector:'node.show-label, node.hovered',style:{'text-opacity':1} as any},{selector:'edge.connected, edge.neighbor',style:{'line-color':'#3888dd','target-arrow-color':'#3888dd','opacity':.95,'width':3} as any},{selector:'.dim',style:{opacity:.24} as any}
]});runLayout();paint();cy.on('tap','node',ev=>{const nid=Number(ev.target.data('nodeId')),now=Date.now();if(lastTap.id===ev.target.id()&&now-lastTap.time<410){emit('focus',nid);lastTap={id:'',time:0}}else{emit('node',nid,!!(ev.originalEvent?.ctrlKey||ev.originalEvent?.shiftKey||ev.originalEvent?.metaKey));lastTap={id:ev.target.id(),time:now}}});cy.on('tap','edge',ev=>emit('edge',Number(ev.target.data('edgeId'))));cy.on('mouseover','node',ev=>{cy?.elements().addClass('dim');ev.target.closedNeighborhood().removeClass('dim').addClass('neighbor');ev.target.addClass('hovered');if(host.value)host.value.title=ev.target.data('fullTitle')});cy.on('mouseout','node',()=>{cy?.elements().removeClass('dim neighbor hovered');if(host.value)host.value.title=''});cy.on('zoom',paint);cy.on('pan dragfree layoutstop',updateOverlay);cy.on('boxselect','node',ev=>emit('node',Number(ev.target.data('nodeId')),true));observer=new ResizeObserver(()=>{cy?.resize();updateOverlay()});observer.observe(host.value)})
watch(()=>[props.nodes,props.edges],refresh);watch(()=>props.selected,paint,{deep:true});watch(()=>props.layout,runLayout);watch(()=>props.allLabels,paint)
onBeforeUnmount(()=>{observer?.disconnect();cy?.destroy()})
defineExpose({zoom,fit,center,runLayout,exportImage,snapshot,restoreSnapshot,pin})
</script>
<style scoped>
.network-shell{height:100%;width:100%;position:relative;min-height:180px;background:radial-gradient(#d7dfe4 0.65px,transparent .65px) 0 0/19px 19px,#fcfaf8}
.graph-canvas{height:100%;width:100%;min-height:180px;outline:none;touch-action:none;position:relative;z-index:1}.cluster-tint{position:absolute;pointer-events:none;border-radius:48%;filter:blur(9px);z-index:0}.network-shell{overflow:hidden}.network-minimap{z-index:3}
.node-popover{position:absolute;z-index:3;width:225px;border:1px solid #dbe3e8;background:#fff;border-radius:9px;padding:11px 12px;box-shadow:0 8px 22px #2c50652b;pointer-events:auto}
.node-popover-type{font-size:10px;color:#6f8291;display:flex;gap:5px;align-items:center}.node-popover-type i{width:8px;height:8px;border-radius:50%}.node-popover strong{font-size:13px;line-height:1.4;color:#253e52;display:block;margin:7px 0 10px;overflow-wrap:anywhere}.node-popover button{border:1px solid #d7e2e9;background:#f4f8fb;border-radius:5px;padding:5px 8px;font-size:11px;color:#39758b;cursor:pointer}.node-popover button:first-child{background:#3b7f8a;color:#fff;border-color:#3b7f8a}
.network-minimap{position:absolute;bottom:57px;right:14px;width:155px;padding:4px;border:1px solid #e1e5e8;background:#ffffffef;border-radius:8px;box-shadow:0 3px 12px #3b5e6310}.network-minimap svg{width:100%;height:auto;cursor:crosshair;display:block}.network-minimap span{display:block;text-align:center;font-size:9px;color:#8795a0}
@media(max-width:650px){.network-minimap{width:102px;right:5px}.node-popover{width:190px}}
</style>
