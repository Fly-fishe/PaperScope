<template><div class="graph-canvas" ref="host" role="application" aria-label="可交互知识图谱"></div></template>
<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape'
const props = withDefaults(
  defineProps<{
    nodes: any[]
    edges: any[]
    selected?: number[]
    mini?: boolean
    layout?: string
    allLabels?: boolean
  }>(),
  { selected: () => [], mini: false, layout: 'cose', allLabels: false },
)
const emit = defineEmits<{
  (e: 'node', id: number, add: boolean): void
  (e: 'edge', id: number): void
  (e: 'focus', id: number): void
}>()
const host = ref<HTMLDivElement>(),
  colors: Record<string, string> = {
    paper: '#6da7ff',
    topic: '#40d9b2',
    method: '#c3a0ff',
    dataset: '#50c9db',
    claim: '#ffb65d',
    metric: '#e2c77e',
    note: '#f2a0bc',
  }
let cy: Core | undefined,
  observer: ResizeObserver | undefined,
  lastTap = { id: '', time: 0 }
function elements(): ElementDefinition[] {
  const degree: Record<number, number> = {}
  props.edges.forEach((e) => {
    degree[e.source_id] = (degree[e.source_id] || 0) + 1
    degree[e.target_id] = (degree[e.target_id] || 0) + 1
  })
  return [
    ...props.nodes.map((n) => ({
      data: {
        id: 'n' + n.id,
        label:
          n.title.length > (n.kind === 'paper' ? 30 : 29)
            ? n.title.slice(0, n.kind === 'paper' ? 27 : 27) + '…'
            : n.title,
        color: colors[n.kind] || '#a4b3c2',
        size: Math.min(26, 9 + Math.sqrt(degree[n.id] || 0) * 3.2),
        fullTitle: n.title,
        kind: n.kind,
        nodeId: n.id,
      },
    })),
    ...props.edges.map((e) => ({
      data: {
        id: 'e' + e.id,
        source: 'n' + e.source_id,
        target: 'n' + e.target_id,
        label: e.relation,
        edgeId: e.id,
        color:
          e.relation === 'REFUTES'
            ? '#f87883'
            : e.relation === 'SUPPORTS'
              ? '#43d4a6'
              : e.origin === 'wiki'
                ? '#ae91f5'
                : '#65788e',
      },
    })),
  ]
}
function paint() {
  if (!cy) return
  cy.nodes().removeClass('chosen')
  props.selected.forEach((id) => cy?.getElementById('n' + id).addClass('chosen'))
  cy.nodes().toggleClass('show-label', props.allLabels || props.mini || cy.zoom() > 1.1)
}
function runLayout() {
  if (!cy || cy.nodes().length === 0) return
  const name = props.layout === 'circle' ? 'circle' : props.layout === 'grid' ? 'grid' : 'cose'
  cy.layout({
    name,
    animate: false,
    fit: true,
    padding: props.mini ? 22 : 55,
    nodeRepulsion: 45000,
    idealEdgeLength: 165,
    edgeElasticity: 100,
    componentSpacing: 130,
    nodeOverlap: 26,
    gravity: 0.065,
    randomize: true,
  } as any).run()
}
function refresh() {
  if (!cy) return
  const positions = new Map(cy.nodes().map((n) => [n.id(), n.position()]))
  cy.batch(() => {
    cy!.elements().remove()
    cy!.add(elements())
    cy!.nodes().forEach((n) => {
      const p = positions.get(n.id())
      if (p) n.position(p)
    })
  })
  if (
    positions.size === 0 ||
    cy
      .nodes()
      .toArray()
      .some((n) => !positions.has(n.id()))
  )
    runLayout()
  paint()
}
function zoom(delta: number) {
  if (cy)
    cy.zoom({
      level: Math.max(0.15, Math.min(3, cy.zoom() * delta)),
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 },
    })
}
function fit() {
  cy?.fit(undefined, props.mini ? 20 : 55)
}
function center(id: number) {
  const node = cy?.getElementById('n' + id)
  if (node?.length) cy?.animate({ center: { eles: node }, zoom: Math.max(0.85, cy.zoom()) }, { duration: 200 })
}
function snapshot() {
  return cy
    ? {
        positions: Object.fromEntries(
          cy
            .nodes()
            .toArray()
            .map((n) => [n.data('nodeId'), { ...n.position(), locked: n.locked() }]),
        ),
        zoom: cy.zoom(),
        pan: cy.pan(),
      }
    : null
}
function restoreSnapshot(state: any) {
  if (!cy || !state) return
  cy.batch(() => {
    for (const [id, p] of Object.entries<any>(state.positions || {})) {
      const n = cy!.getElementById('n' + id)
      if (n.length) {
        n.unlock()
        n.position({ x: p.x, y: p.y })
        if (p.locked) n.lock()
      }
    }
  })
  if (state.zoom) cy.zoom(state.zoom)
  if (state.pan) cy.pan(state.pan)
}
function pin(id: number) {
  const n = cy?.getElementById('n' + id)
  if (n?.length) {
    if (n.locked()) n.unlock()
    else n.lock()
    return n.locked()
  }
  return false
}
function exportImage() {
  return cy?.png({ bg: '#101927', full: true, scale: 2 })
}
onMounted(() => {
  if (!host.value) return
  cy = cytoscape({
    container: host.value,
    elements: elements(),
    layout: { name: 'preset' },
    minZoom: 0.14,
    maxZoom: 3,
    selectionType: 'additive',
    boxSelectionEnabled: true,
    style: [
      {
        selector: 'node',
        style: {
          'background-color': 'data(color)',
          width: 'data(size)',
          height: 'data(size)',
          label: 'data(label)',
          color: '#e0ebf8',
          'font-family': 'Inter, Microsoft YaHei, sans-serif',
          'font-size': props.mini ? 10 : 11,
          'text-valign': 'bottom',
          'text-margin-y': 5,
          'text-outline-width': 2,
          'text-outline-color': '#101927',
          'text-wrap': 'wrap',
          'text-max-width': '110px',
          'min-zoomed-font-size': 8,
          'border-width': 1.5,
          'border-color': '#d2e8ff',
          'border-opacity': 0.18,
        } as any,
      },
      { selector: 'node[kind = "paper"]', style: { 'font-size': 10, 'text-opacity': 0 } as any },
      { selector: 'node[kind = "topic"]', style: { shape: 'diamond', 'font-weight': 'bold', 'font-size': 12 } as any },
      { selector: 'node[kind = "method"]', style: { shape: 'hexagon' } as any },
      { selector: 'node[kind = "dataset"]', style: { shape: 'round-rectangle' } as any },
      {
        selector: 'edge',
        style: {
          'line-color': 'data(color)',
          opacity: 0.36,
          width: 1,
          'curve-style': 'bezier',
          'target-arrow-shape': 'triangle',
          'target-arrow-color': 'data(color)',
          'arrow-scale': 0.6,
        } as any,
      },
      {
        selector: '.chosen, node:selected',
        style: {
          'border-width': 3.5,
          'border-color': '#ffffff',
          'border-opacity': 1,
          'font-weight': 'bold',
          color: '#ffffff',
          'text-opacity': 1,
        } as any,
      },
      { selector: 'node.show-label, node.hovered', style: { 'text-opacity': 1 } as any },
      { selector: '.neighbor', style: { opacity: 1, width: 1.8 } as any },
      { selector: '.dim', style: { opacity: 0.17 } as any },
    ],
  })
  runLayout()
  paint()
  cy.on('tap', 'node', (ev) => {
    const nid = Number(ev.target.data('nodeId'))
    const now = Date.now()
    if (lastTap.id === ev.target.id() && now - lastTap.time < 410) {
      emit('focus', nid)
      lastTap = { id: '', time: 0 }
    } else {
      emit('node', nid, !!(ev.originalEvent?.ctrlKey || ev.originalEvent?.shiftKey || ev.originalEvent?.metaKey))
      lastTap = { id: ev.target.id(), time: now }
    }
  })
  cy.on('tap', 'edge', (ev) => emit('edge', Number(ev.target.data('edgeId'))))
  cy.on('mouseover', 'node', (ev) => {
    cy?.elements().addClass('dim')
    ev.target.closedNeighborhood().removeClass('dim').addClass('neighbor')
    ev.target.addClass('hovered')
    if (host.value) host.value.title = ev.target.data('fullTitle')
  })
  cy.on('mouseout', 'node', () => {
    cy?.elements().removeClass('dim neighbor hovered')
    if (host.value) host.value.title = ''
  })
  cy.on('zoom', paint)
  cy.on('boxselect', 'node', (ev) => emit('node', Number(ev.target.data('nodeId')), true))
  observer = new ResizeObserver(() => cy?.resize())
  observer.observe(host.value)
})
watch(() => [props.nodes, props.edges], refresh)
watch(() => props.selected, paint, { deep: true })
watch(() => props.layout, runLayout)
watch(() => props.allLabels, paint)
onBeforeUnmount(() => {
  observer?.disconnect()
  cy?.destroy()
})
defineExpose({ zoom, fit, center, runLayout, exportImage, snapshot, restoreSnapshot, pin })
</script>
<style scoped>
.graph-canvas {
  height: 100%;
  width: 100%;
  min-height: 180px;
  outline: none;
  touch-action: none;
}
</style>
