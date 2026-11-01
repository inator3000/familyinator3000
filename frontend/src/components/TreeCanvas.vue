<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { SuggestionKind, Tree, TreePerson } from '../api/contracts'
import { givenName } from '../lib/people'
import { type CardLook, cardLayoutOptions, cardMetrics } from '../lib/treeCards'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  type PlacedNode,
  type TreeLayout,
} from '../lib/treeLayout'
import type { TreeEmphasis } from '../lib/treeEmphasis'
import {
  generationLabel,
  generationRows,
  minimapScale,
  placeLabels,
  type Rect,
  treeOverflows,
} from '../lib/treeOverlays'
import TreeDrawing from './TreeDrawing.vue'
import TreeGenerationLabels from './TreeGenerationLabels.vue'
import TreeMinimap from './TreeMinimap.vue'

// The tree page's canvas: the drawing (TreeDrawing) panned and zoomed by drag, pinch and wheel,
// with the generation labels and the minimap over it. The family cards' diagram is MiniDiagram.
const props = withDefaults(
  defineProps<{
    tree: Tree
    /** Phone sizes. */
    compact?: boolean
    selected?: string | null
    /** Canvas parts covered by the docked panel, the bottom card and the toolbar. */
    coverRight?: number
    coverBottom?: number
    coverTop?: number
    /** Phone: how far the person sheet's top edge sits above the canvas's bottom edge, 0
     * without one. The minimap keeps clear of it. */
    coverSheet?: number
    /** The corner the legend or its button takes at the bottom left, from the canvas's edges. */
    coverBottomLeft?: { w: number; h: number }
    /** Descendants above, ancestors below (the user's tree setting). */
    newerOnTop?: boolean
    /** A stripe on each card in its family side's colour (the user's tree setting). */
    sides?: boolean
    /** The tree page's cards (the user's tree settings): lines, photo size, style. Null keeps
     * the plain card. */
    cards?: CardLook | null
    /** The minimap and the generation labels (the user's tree settings). */
    minimap?: boolean
    generationLabels?: boolean
    /** The member's Home person: their own row is labelled "You". */
    homeId?: string | null
    /** Lit people (every other card dims) and the links drawn over the wires between them,
     * e.g. the path between two people. */
    emphasis?: TreeEmphasis | null
    /** Research mode: the kinds of each drawn person's research suggestions (one per
     * suggestion); a card with any shows how many. */
    suggestions?: ReadonlyMap<string, readonly SuggestionKind[]> | null
  }>(),
  {
    compact: false,
    selected: null,
    coverRight: 0,
    coverBottom: 0,
    coverTop: 0,
    coverSheet: 0,
    coverBottomLeft: () => ({ w: 0, h: 0 }),
    newerOnTop: false,
    sides: false,
    cards: null,
    minimap: false,
    generationLabels: false,
    homeId: null,
    emphasis: null,
    suggestions: null,
  },
)

const emit = defineEmits<{
  select: [personId: string]
  refocus: [personId: string]
  addParents: [request: { childId: string; sex: 'male' | 'female' | null }]
  expand: [request: { personId: string; direction: 'up' | 'down'; extend: boolean }]
  /** Shift+click (or Shift+Enter) on a card: the path from the selected person to this one. */
  pathTo: [personId: string]
  /** A click on the empty canvas, not after a drag. */
  blank: []
}>()

/** 2 when a card's lifespan, shortened, still does not fit on one row (measured in the page):
 * then every card takes a second row for the years, broken after the dash, before any is cut. */
const yearsLines = ref<1 | 2>(1)
/** The cards whose years are cut even on two rows: the full lifespan goes into their tooltip. */
const cutYears = ref(new Set<string>())
const metrics = computed(() =>
  props.cards ? cardMetrics(props.cards, props.compact, yearsLines.value) : null,
)
const options = computed(() => {
  const base = props.compact ? COMPACT_LAYOUT : DESKTOP_LAYOUT
  return props.cards ? cardLayoutOptions(base, props.cards, props.compact, yearsLines.value) : base
})
const layout = computed<TreeLayout>(() =>
  layoutTree(props.tree, options.value, { newerOnTop: props.newerOnTop }),
)
const people = computed(() => new Map(props.tree.people.map((person) => [person.id, person])))
const person = (id: string | null): TreePerson | undefined =>
  id ? people.value.get(id) : undefined

// -- viewport -------------------------------------------------------------------

const host = ref<HTMLElement | null>(null)

/** One row while every lifespan fits on it, else two; whatever is still cut gets its tooltip.
 * The one-row question is asked of the years laid out unwrapped (`fam-tree--measure-years`), so
 * the count changes only when the tree, the cards, the width or the font make it change. */
function fitYears() {
  if (!host.value) return
  const spans = [...host.value.querySelectorAll<HTMLElement>('.fam-node__years[data-person]')]
  host.value.classList.add('fam-tree--measure-years')
  const wide = spans.some((span) => span.scrollWidth > span.clientWidth + 0.5)
  host.value.classList.remove('fam-tree--measure-years')
  const lines = wide ? 2 : 1
  if (lines !== yearsLines.value) {
    yearsLines.value = lines
    return
  }
  const cut = spans
    .filter(
      (span) =>
        span.scrollWidth > span.clientWidth + 0.5 || span.scrollHeight > span.clientHeight + 0.5,
    )
    .map((span) => span.dataset.person!)
  const same = cut.length === cutYears.value.size && cut.every((id) => cutYears.value.has(id))
  if (!same) cutYears.value = new Set(cut)
}
const refit = () => void nextTick(fitYears)
watch([layout, () => props.suggestions], refit, { flush: 'post' })
// Inter arrives after the first paint: the widths are measured again in it.
onMounted(() => {
  refit()
  document.fonts?.addEventListener?.('loadingdone', refit)
})
onBeforeUnmount(() => document.fonts?.removeEventListener?.('loadingdone', refit))
const size = ref({ w: 0, h: 0 })
const view = ref({ x: 0, y: 0, k: 1 })
const animating = ref(false)
let animationTimer: ReturnType<typeof setTimeout> | undefined
let observer: ResizeObserver | null = null
const MIN_ZOOM = 0.05
const MAX_ZOOM = 2

const clampZoom = (k: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, k))

/** The part of the canvas that fitting and centring use: clear of the toolbar, the panel,
 * the bottom card, the generation labels' strip, the desktop minimap and the legend's corner. */
function area() {
  const left = labelStrip.value
  const top = props.coverTop
  const right = Math.max(left + 80, size.value.w - props.coverRight)
  const covered = Math.max(props.coverBottom, minimapStrip.value, props.coverBottomLeft.h)
  const bottom = Math.max(top + 80, size.value.h - covered)
  return { left, top, right, bottom, w: right - left, h: bottom - top }
}

function setView(next: { x: number; y: number; k: number }, animate = false) {
  if (animate) {
    animating.value = true
    clearTimeout(animationTimer)
    animationTimer = setTimeout(() => (animating.value = false), 260)
  }
  view.value = next
}

function fit(animate = true) {
  const b = layout.value.bounds
  const a = area()
  const margin = props.compact ? 16 : 40
  const k = clampZoom(
    Math.min((a.w - margin * 2) / (b.maxX - b.minX), (a.h - margin * 2) / (b.maxY - b.minY), 1.25),
  )
  setView(
    {
      k,
      x: a.left + a.w / 2 - ((b.minX + b.maxX) / 2) * k,
      y: a.top + a.h / 2 - ((b.minY + b.maxY) / 2) * k,
    },
    animate,
  )
}

function centreOn(personId: string | null | undefined, animate = true, k = view.value.k) {
  const node = personId ? layout.value.personNode.get(personId) : undefined
  if (!node) return
  const a = area()
  setView(
    {
      k,
      x: a.left + a.w / 2 - (node.x + node.w / 2) * k,
      y: a.top + a.h / 2 - (node.y + node.h / 2) * k,
    },
    animate,
  )
}

/** Bring these people's cards into the visible part of the canvas: a pan when they fit at
 * this zoom, else zoomed out until they do. Nothing moves when they are all in view. */
function frame(personIds: readonly string[]) {
  const nodes = personIds
    .map((id) => layout.value.personNode.get(id))
    .filter((node): node is PlacedNode => !!node)
  if (!nodes.length) return
  const a = area()
  const margin = props.compact ? 16 : 32
  const { x, y, k } = view.value
  const minX = Math.min(...nodes.map((n) => n.x))
  const minY = Math.min(...nodes.map((n) => n.y))
  const maxX = Math.max(...nodes.map((n) => n.x + n.w))
  const maxY = Math.max(...nodes.map((n) => n.y + n.h))
  const inside =
    x + minX * k >= a.left + margin &&
    x + maxX * k <= a.right - margin &&
    y + minY * k >= a.top + margin &&
    y + maxY * k <= a.bottom - margin
  if (inside) return
  const next = clampZoom(
    Math.min(k, (a.w - margin * 2) / (maxX - minX), (a.h - margin * 2) / (maxY - minY)),
  )
  setView(
    {
      k: next,
      x: a.left + a.w / 2 - ((minX + maxX) / 2) * next,
      y: a.top + a.h / 2 - ((minY + maxY) / 2) * next,
    },
    true,
  )
}

/** Pan just enough to bring a person fully into the visible part of the canvas. */
function reveal(personId: string) {
  const node = layout.value.personNode.get(personId)
  if (!node) return
  const { x, y, k } = view.value
  const a = area()
  const margin = 24
  const left = x + node.x * k
  const top = y + node.y * k
  const right = left + node.w * k
  const bottom = top + node.h * k
  let dx = 0
  let dy = 0
  if (left < a.left + margin) dx = a.left + margin - left
  else if (right > a.right - margin) dx = a.right - margin - right
  if (top < a.top + margin) dy = a.top + margin - top
  else if (bottom > a.bottom - margin) dy = a.bottom - margin - bottom
  if (dx || dy) setView({ k, x: x + dx, y: y + dy }, true)
}

function zoomAt(factor: number, screenX: number, screenY: number, animate = false) {
  const { x, y, k } = view.value
  const next = clampZoom(k * factor)
  const wx = (screenX - x) / k
  const wy = (screenY - y) / k
  setView({ k: next, x: screenX - wx * next, y: screenY - wy * next }, animate)
}

function zoomBy(factor: number) {
  const a = area()
  zoomAt(factor, a.left + a.w / 2, a.top + a.h / 2, true)
}

/** The whole window when it still reads, else the focus at a readable zoom. */
function initialView() {
  const b = layout.value.bounds
  const a = area()
  const margin = props.compact ? 32 : 80
  const fits = Math.min((a.w - margin) / (b.maxX - b.minX), (a.h - margin) / (b.maxY - b.minY))
  if (fits >= (props.compact ? 0.8 : 0.65)) fit(false)
  else centreOn(props.tree.focus_id, false, props.compact ? 1 : 0.85)
  firstView = { ...view.value }
}
/** The view `initialView` chose, while nobody has moved it: when the cards then take the
 * years' second row (measured once they are drawn), the first view is chosen again for the
 * taller cards instead of keeping a card in place. */
let firstView: { x: number; y: number; k: number } | null = null
let laidYears = yearsLines.value
const untouched = () =>
  !!firstView &&
  Math.abs(view.value.x - firstView.x) < 0.5 &&
  Math.abs(view.value.y - firstView.y) < 0.5 &&
  Math.abs(view.value.k - firstView.k) < 1e-4

/** The card selected while the next window loads (a save): it stays put on screen. */
let anchorHint: string | null = null
function keepInPlace(personId: string | null) {
  anchorHint = personId
}

// A new window keeps a card where it was on screen (zoom and pan stay sensible). A new focus
// keeps the focus there, and comes into view if it would be off-screen. The same focus reloaded
// (a save, a setting) keeps the card being worked on: the selected one, else the focus, and
// the view never jumps to the focus because it is off-screen.
let previous: TreeLayout | null = null
let previousFocus: string | null = null
watch(
  layout,
  (next) => {
    if (!size.value.w) return
    const focus = props.tree.focus_id
    const refocused = focus !== previousFocus
    const prior = previous
    const hint = anchorHint
    anchorHint = null
    previous = next
    previousFocus = focus
    const rowsFlipped = laidYears !== yearsLines.value
    laidYears = yearsLines.value
    if (rowsFlipped && !refocused && untouched()) {
      initialView()
      return
    }
    const anchor = (refocused ? [focus] : [hint, props.selected, focus]).find(
      (id) => !!id && !!prior?.personNode.has(id) && next.personNode.has(id),
    )
    const before = anchor ? prior?.personNode.get(anchor) : undefined
    const after = anchor ? next.personNode.get(anchor) : undefined
    if (!before || !after) {
      initialView()
      return
    }
    const { x, y, k } = view.value
    setView({ k, x: x + (before.x - after.x) * k, y: y + (before.y - after.y) * k })
    if (!refocused) return
    const a = area()
    const sx = view.value.x + (after.x + after.w / 2) * k
    const sy = view.value.y + (after.y + after.h / 2) * k
    if (sx < a.left || sx > a.right || sy < a.top || sy > a.bottom) centreOn(focus, true)
  },
  { flush: 'post' },
)

onMounted(() => {
  if (!host.value) return
  size.value = { w: host.value.clientWidth, h: host.value.clientHeight }
  observer = new ResizeObserver(([entry]) => {
    if (!entry) return
    const first = !size.value.w
    size.value = { w: entry.contentRect.width, h: entry.contentRect.height }
    if (first) {
      previous = layout.value
      previousFocus = props.tree.focus_id
      initialView()
    }
  })
  observer.observe(host.value)
  if (size.value.w) {
    previous = layout.value
    previousFocus = props.tree.focus_id
    initialView()
  }
})
onBeforeUnmount(() => {
  observer?.disconnect()
  clearTimeout(animationTimer)
})

// -- pointer: drag to pan, pinch and wheel to zoom ----------------------------

const pointers = new Map<number, { x: number; y: number }>()
let gesture: {
  start: { x: number; y: number; k: number }
  points: { x: number; y: number }[]
  moved: boolean
} | null = null
let suppressClick = false

function localPoint(event: PointerEvent | WheelEvent) {
  const rect = host.value!.getBoundingClientRect()
  return { x: event.clientX - rect.left, y: event.clientY - rect.top }
}

function startGesture() {
  gesture = {
    start: { ...view.value },
    points: [...pointers.values()].map((p) => ({ ...p })),
    moved: false,
  }
}

function onPointerDown(event: PointerEvent) {
  if (event.button > 0) return
  pointers.set(event.pointerId, localPoint(event))
  startGesture()
}

function onPointerMove(event: PointerEvent) {
  if (!gesture || !pointers.has(event.pointerId)) return
  pointers.set(event.pointerId, localPoint(event))
  const now = [...pointers.values()]
  const { start, points } = gesture
  if (now.length === 1 && points.length === 1) {
    const dx = now[0]!.x - points[0]!.x
    const dy = now[0]!.y - points[0]!.y
    if (!gesture.moved && Math.hypot(dx, dy) < 5) return
    if (!gesture.moved) host.value?.setPointerCapture(event.pointerId)
    gesture.moved = true
    wake()
    setView({ k: start.k, x: start.x + dx, y: start.y + dy })
  } else if (now.length >= 2 && points.length >= 2) {
    gesture.moved = true
    wake()
    const [a0, b0] = points as [{ x: number; y: number }, { x: number; y: number }]
    const [a1, b1] = now as [{ x: number; y: number }, { x: number; y: number }]
    const d0 = Math.hypot(b0.x - a0.x, b0.y - a0.y) || 1
    const d1 = Math.hypot(b1.x - a1.x, b1.y - a1.y)
    const m0 = { x: (a0.x + b0.x) / 2, y: (a0.y + b0.y) / 2 }
    const m1 = { x: (a1.x + b1.x) / 2, y: (a1.y + b1.y) / 2 }
    const k = clampZoom(start.k * (d1 / d0))
    const wx = (m0.x - start.x) / start.k
    const wy = (m0.y - start.y) / start.k
    setView({ k, x: m1.x - wx * k, y: m1.y - wy * k })
  }
}

function onPointerUp(event: PointerEvent) {
  if (!pointers.has(event.pointerId)) return
  pointers.delete(event.pointerId)
  if (gesture?.moved) suppressClick = true
  if (pointers.size) startGesture()
  else {
    // The last finger up ends the gesture, whether or not it moved (a pinch's release).
    if (awake.value) sleepSoon()
    gesture = null
  }
}

function onClickCapture(event: MouseEvent) {
  if (suppressClick) {
    event.stopPropagation()
    event.preventDefault()
  }
  suppressClick = false
}

/** A card standing for someone drawn elsewhere: they are selected, and the canvas centres on
 * their own card. */
function openRef(personId: string) {
  emit('select', personId)
  centreOn(personId)
}

/** A click that lands on the canvas itself, not on a card or a control. */
function onBlank(event: MouseEvent) {
  // A drag's closing click is stopped in the capture phase, which does not cover the canvas's
  // own listeners: it is marked as handled.
  if (event.defaultPrevented) return
  const target = event.target as HTMLElement | null
  if (target?.closest('button, a, [role="button"]')) return
  emit('blank')
}

function onWheel(event: WheelEvent) {
  event.preventDefault()
  const point = localPoint(event)
  const delta = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY
  zoomAt(Math.exp(-delta * 0.0015), point.x, point.y)
}

// -- overlays: generation labels (#42) and the minimap (#41) ---------------------

/** The labels' strip at the left edge: fitting and centring leave it free. */
const labelStrip = computed(() => (props.generationLabels ? (props.compact ? 26 : 112) : 0))
/** The labels' lowest point: over the bottom card, and over the legend in the same corner. */
const labelsBottom = computed(
  () => size.value.h - Math.max(props.coverBottom, props.coverBottomLeft.h + 4),
)
const rows = computed(() => generationRows(layout.value, (id) => people.value.get(id)?.generation))
const labels = computed(() => {
  if (!labelStrip.value || !size.value.w) return []
  const focus = person(props.tree.focus_id)
  const named = {
    given: focus ? givenName(focus) : '',
    isHome: !!props.homeId && props.homeId === props.tree.focus_id,
  }
  return placeLabels(rows.value, view.value, {
    top: props.coverTop,
    bottom: labelsBottom.value,
    extent: props.compact ? 40 : 32,
    minGap: props.compact ? 56 : 40,
    label: (generation) => generationLabel(generation, named),
  })
})

/** What the labels yield to: every card with text (people, their repeats, the "add" ghosts). */
const cardBoxes = computed(() =>
  labelStrip.value
    ? layout.value.nodes
        .filter((node) => node.kind === 'person' || node.kind === 'ref' || node.kind === 'ghost')
        .map(({ x, y, w, h }) => ({ x, y, w, h }))
    : [],
)

const minimapMap = computed(() =>
  minimapScale(layout.value.bounds, props.compact ? 128 : 200, props.compact ? 80 : 120),
)
const MINIMAP_EDGE = 12
/** Phone: the minimap's bottom edge stays this far above the person sheet. */
const SHEET_GAP = 8
/** Phone: the minimap's bottom, from the canvas's bottom edge; above the legend where the
 * two do not fit side by side. */
const compactMinimapBottom = computed(() => {
  const legend = props.coverBottomLeft
  const left = size.value.w - 10 - (minimapMap.value.w + 14)
  if (legend.w && left < legend.w + 8) return legend.h + SHEET_GAP
  return props.coverSheet > 0 ? props.coverSheet + SHEET_GAP : Math.max(8, props.coverBottom - 16)
})
/** The desktop minimap's bottom edge: in the corner, or above the legend where the canvas is
 * too narrow for both side by side. */
const minimapBottom = computed(() => {
  const right = Math.max(MINIMAP_EDGE, props.coverRight)
  const left = size.value.w - right - (minimapMap.value.w + 14)
  const legend = props.coverBottomLeft
  return legend.w && left < legend.w + MINIMAP_EDGE ? legend.h + 8 : MINIMAP_EDGE
})
/** The desktop minimap's band along the bottom: fitting leaves it free, so the cards under
 * the minimap are never ones a fit put there. */
const minimapStrip = computed(() =>
  props.minimap && !props.compact
    ? minimapBottom.value + Math.ceil(minimapMap.value.h) + 14 + 8
    : 0,
)
/** What the minimap's frame stands for: the canvas left of the docked panel. */
const visible = computed<Rect>(() => ({
  left: 0,
  top: 0,
  right: Math.max(1, size.value.w - props.coverRight),
  bottom: Math.max(1, size.value.h),
}))
/** Only when the tree does not fit the canvas at this zoom. */
const showMinimap = computed(() => {
  if (!props.minimap || !size.value.w || !layout.value.nodes.length) return false
  // Phone: not over the toolbar when the sheet leaves it no room (the sheet opened up).
  const height = minimapMap.value.h + 8
  if (props.compact && compactMinimapBottom.value + height > size.value.h - props.coverTop)
    return false
  return treeOverflows(layout.value.bounds, view.value.k, area())
})
const minimapStyle = computed(() =>
  props.compact
    ? { right: '10px', bottom: `${compactMinimapBottom.value}px` }
    : {
        right: `${Math.max(MINIMAP_EDGE, props.coverRight)}px`,
        bottom: `${minimapBottom.value}px`,
      },
)
/** Phone: the minimap shows while a pan or pinch goes on and about a second after. */
const awake = ref(false)
let sleepTimer: ReturnType<typeof setTimeout> | undefined
function wake() {
  clearTimeout(sleepTimer)
  awake.value = true
}
function sleepSoon() {
  clearTimeout(sleepTimer)
  sleepTimer = setTimeout(() => (awake.value = false), 1000)
}
onBeforeUnmount(() => clearTimeout(sleepTimer))

const transform = computed(() => {
  const { x, y, k } = view.value
  return `translate(${x}px, ${y}px) scale(${k})`
})
const hostStyle = computed(() => {
  const { x, y, k } = view.value
  return { backgroundSize: `${24 * k}px ${24 * k}px`, backgroundPosition: `${x}px ${y}px` }
})

const zoomPercent = computed(() => Math.round(view.value.k * 100))

/** Move the keyboard to a person's card (after the panel that had it closes). */
function focusCard(personId: string) {
  const cards = host.value?.querySelectorAll<HTMLElement>('button.fam-node[data-person]') ?? []
  ;[...cards].find((card) => card.dataset.person === personId)?.focus({ preventScroll: true })
}

/** The search's find: the card pulses for a moment, so the eye finds it. */
const pulsing = ref<string | null>(null)
let pulseTimer: ReturnType<typeof setTimeout> | undefined
function pulse(personId: string) {
  clearTimeout(pulseTimer)
  pulsing.value = null
  // A frame without the class restarts the animation on the same card.
  requestAnimationFrame(() => {
    pulsing.value = personId
    pulseTimer = setTimeout(() => (pulsing.value = null), 1600)
  })
}
onBeforeUnmount(() => clearTimeout(pulseTimer))

defineExpose({ fit, centreOn, reveal, frame, zoomBy, zoomPercent, focusCard, keepInPlace, pulse })
</script>

<template>
  <div
    ref="host"
    class="fam-tree fam-tree--canvas"
    :class="{ 'fam-tree--compact': compact }"
    :style="hostStyle"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="onPointerUp"
    @pointercancel="onPointerUp"
    @click.capture="onClickCapture"
    @click="onBlank"
    @wheel="onWheel"
  >
    <TreeDrawing
      :tree="tree"
      :layout="layout"
      mode="canvas"
      :compact="compact"
      :selected="selected"
      :sides="sides"
      :look="cards"
      :metrics="metrics"
      :years-lines="yearsLines"
      :cut-years="cutYears"
      :emphasis="emphasis"
      :suggestions="suggestions"
      :pulsing="pulsing"
      :transform="transform"
      :animate="animating"
      @select="(id) => emit('select', id)"
      @refocus="(id) => emit('refocus', id)"
      @add-parents="(request) => emit('addParents', request)"
      @expand="(request) => emit('expand', request)"
      @path-to="(id) => emit('pathTo', id)"
      @open-ref="openRef"
    />

    <TreeGenerationLabels
      v-if="labels.length"
      :labels="labels"
      :compact="compact"
      :top="coverTop"
      :bottom="labelsBottom"
      :cards="cardBoxes"
      :view="view"
    />
    <TreeMinimap
      v-if="showMinimap"
      :style="minimapStyle"
      :layout="layout"
      :map="minimapMap"
      :focus-id="tree.focus_id"
      :view="view"
      :visible="visible"
      :compact="compact"
      :awake="awake"
      @pan="setView"
    />
  </div>
</template>

<style scoped>
.fam-tree {
  --fam-wire: var(--color-border-strong);
  position: relative;
  overflow: hidden;
  width: 100%;
  user-select: none;
}
.fam-tree--canvas {
  height: 100%;
  touch-action: none;
  cursor: grab;
  background-color: var(--color-surface-0);
  background-image: radial-gradient(
    circle at 1px 1px,
    color-mix(in srgb, var(--color-text-strong) 6%, transparent) 1px,
    transparent 1.5px
  );
}
.fam-tree--canvas:active {
  cursor: grabbing;
}
</style>
