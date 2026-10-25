<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { NIcon } from 'naive-ui'
import { AddOutline, AlertCircle, ArrowDownOutline, ArrowUpOutline } from '@vicons/ionicons5'
import type { SuggestionKind, Tree, TreePerson } from '../api/contracts'
import { localDay } from '../lib/dates'
import { count, givenName, nodeSurname, nodeYears, surnameUnknown } from '../lib/people'
import { suggestionText, suggestionWords } from '../lib/research'
import {
  type CardField,
  type CardLine,
  type CardLook,
  cardAge,
  cardKin,
  cardLayoutOptions,
  cardMetrics,
} from '../lib/treeCards'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  MINI_DESKTOP_LAYOUT,
  layoutTree,
  MINI_LAYOUT,
  type PlacedNode,
  type TreeLayout,
} from '../lib/treeLayout'
import { emphasisSegments, segmentPath, type TreeEmphasis } from '../lib/treeEmphasis'
import { wirePaths } from '../lib/treeLines'
import {
  generationLabel,
  generationRows,
  minimapScale,
  placeLabels,
  type Rect,
  treeOverflows,
} from '../lib/treeOverlays'
import { type FamilySide, familySides } from '../lib/treeSides'
import Portrait from './Portrait.vue'
import ProofMark from './ProofMark.vue'
import TreeGenerationLabels from './TreeGenerationLabels.vue'
import TreeMinimap from './TreeMinimap.vue'

const props = withDefaults(
  defineProps<{
    tree: Tree
    /** canvas: the pan / zoom tree page; mini: a family diagram scaled to its card. */
    mode?: 'canvas' | 'mini'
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
    /** The corner the legend takes at the bottom left, from the canvas's edges. */
    coverBottomLeft?: { w: number; h: number }
    /** Descendants above, ancestors below (the user's tree setting). */
    newerOnTop?: boolean
    /** A stripe on each card in its family side's colour (the user's tree setting). */
    sides?: boolean
    /** The tree page's cards (the user's tree settings): lines, photo size, style. Null keeps
     * the plain card; the mini diagram always does. */
    cards?: CardLook | null
    /** Canvas only: the minimap and the generation labels (the user's tree settings). */
    minimap?: boolean
    generationLabels?: boolean
    /** The member's Home person: their own row is labelled "You". */
    homeId?: string | null
    /** Lit people (every other card dims) and the links drawn over the wires between them,
     * e.g. the path between two people. The tree page only. */
    emphasis?: TreeEmphasis | null
    /** Research mode: the kinds of each drawn person's research suggestions (one per
     * suggestion); a card with any shows how many. */
    suggestions?: ReadonlyMap<string, readonly SuggestionKind[]> | null
  }>(),
  {
    mode: 'canvas',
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

const look = computed(() => (props.mode === 'canvas' ? props.cards : null))
/** 2 when a card's lifespan, shortened, still does not fit on one row (measured in the page):
 * then every card takes a second row for the years, broken after the dash, before any is cut. */
const yearsLines = ref<1 | 2>(1)
/** The cards whose years are cut even on two rows: the full lifespan goes into their tooltip. */
const cutYears = ref(new Set<string>())
const metrics = computed(() =>
  look.value ? cardMetrics(look.value, props.compact, yearsLines.value) : null,
)
const options = computed(() => {
  if (props.mode === 'mini') return props.compact ? MINI_LAYOUT : MINI_DESKTOP_LAYOUT
  const base = props.compact ? COMPACT_LAYOUT : DESKTOP_LAYOUT
  return look.value ? cardLayoutOptions(base, look.value, props.compact, yearsLines.value) : base
})
const tiny = computed(() => props.mode === 'mini' && props.compact)
const onTop = computed(() => look.value?.style === 'top')
const shows = (field: CardField) => !!look.value?.fields.includes(field)
const today = localDay()
/** The patronymic's own line, when the given name is its own too. */
function patronymic(p: TreePerson): string {
  return shows('patronymic') && p.given ? (p.patronymic ?? '') : ''
}
/** "1911–1985 (74)", "b. 1972 (54)", "c.1890–<1933 (~43)": the years, with the age when it is on
 * and known; on two rows they may break only after the dash and before the age. */
function years(p: TreePerson): string {
  const age = shows('age') ? cardAge(p, today) : ''
  let text = nodeYears(p.lifespan)
  if (yearsLines.value === 2) text = text.replaceAll(' ', '\u00a0').replace('–', '–\u200b')
  return age ? `${text} (${age})` : text
}
/** The lifespan as the server writes it, for a card whose years are cut. */
function fullYears(p: TreePerson): string | undefined {
  if (!cutYears.value.has(p.id)) return undefined
  const age = shows('age') ? cardAge(p, today) : ''
  return age ? `${p.lifespan} (${age})` : p.lifespan
}

function city(p: TreePerson): string {
  return shows('city') ? (p.city?.name ?? '') : ''
}
const showsKin = computed(() => shows('relation') || shows('distance'))
/** "great-uncle · 1/8": the relation to the Home person and the distance, as switched on. */
function kin(p: TreePerson): string {
  return look.value ? cardKin(p, look.value.fields) : ''
}
/** The member's Home person carries a "You" chip on the tree page, whoever is the focus. */
const isHome = (node: PlacedNode) =>
  props.mode === 'canvas' && !!node.personId && node.personId === props.tree.home_id
const layout = computed<TreeLayout>(() =>
  layoutTree(props.tree, options.value, { newerOnTop: props.newerOnTop }),
)
const people = computed(() => new Map(props.tree.people.map((person) => [person.id, person])))
const sideMap = computed(() => (props.sides ? familySides(props.tree).sides : null))
/** The card's stripe: one colour per side, split along the edge for several. */
function stripe(node: PlacedNode): { background: string } | null {
  const sides = node.personId ? sideMap.value?.get(node.personId) : undefined
  if (!sides?.length) return null
  const colour = (side: FamilySide) => `var(--fam-side-${side})`
  if (sides.length === 1) return { background: colour(sides[0]!) }
  const step = 100 / sides.length
  const stops = sides.map((side, i) => `${colour(side)} ${i * step}% ${(i + 1) * step}%`)
  return { background: `linear-gradient(${stops.join(', ')})` }
}
function sidesLabel(node: PlacedNode): string {
  const sides = node.personId ? sideMap.value?.get(node.personId) : undefined
  return sides?.length ? sides.map((side) => SIDE_WORDS[side]).join(' and ') : ''
}
const SIDE_WORDS: Record<FamilySide, string> = {
  paternal: 'father’s side',
  maternal: 'mother’s side',
  'partner-paternal': 'partner’s father’s side',
  'partner-maternal': 'partner’s mother’s side',
}
const moreUp = computed(
  () => new Map(props.tree.more_up.map((entry) => [entry.person_id, entry.hidden])),
)
const person = (id: string | null): TreePerson | undefined =>
  id ? people.value.get(id) : undefined

// -- connectors ---------------------------------------------------------------

const emphasis = computed(() => (props.mode === 'canvas' ? props.emphasis : null))
/** Dimmed under an emphasis: everyone outside its lit set. */
const dim = (personId: string | null) => !!emphasis.value && !emphasis.value.lit.has(personId ?? '')
const dimGhost = (personId: string | null) =>
  !!emphasis.value && !emphasis.value.ghosts?.has(personId ?? '')
/** Research mode's suggestions of a card's person (none outside it). */
const suggestionsOf = (personId: string | null): readonly SuggestionKind[] =>
  (props.mode === 'canvas' && personId && props.suggestions?.get(personId)) || []
/** How many parents the person's birth family lacks (the words for "add parents"). */
const missingOf = computed(
  () => new Map(props.tree.missing_parents.map((entry) => [entry.person_id, entry.missing])),
)
/** The badge's hover: the card's suggestions in short words, one a line. */
function suggestionTitle(personId: string | null): string {
  const list = suggestionsOf(personId)
  const words = suggestionWords(list, missingOf.value.get(personId ?? '') ?? 2)
  return [
    `${count(list.length, 'research suggestion', 'research suggestions')}:`,
    ...words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)),
  ].join('\n')
}
const litWires = computed(() =>
  emphasis.value?.links ? segmentPath(emphasisSegments(layout.value, emphasis.value.links)) : '',
)

// Lines that only cross hop over each other; junctions stay plain.
const wires = computed(() =>
  wirePaths(layout.value, layout.value.options.jump, layout.value.options.bridge),
)
const PAD = 2
const box = computed(() => {
  const b = layout.value.bounds
  return {
    x: b.minX - PAD,
    y: b.minY - PAD,
    w: b.maxX - b.minX + PAD * 2,
    h: b.maxY - b.minY + PAD * 2,
  }
})

// -- viewport -------------------------------------------------------------------

const host = ref<HTMLElement | null>(null)

/** One row while every lifespan fits on it, else two; whatever is still cut gets its tooltip.
 * The one-row question is asked of the years laid out unwrapped (`fam-tree--measure-years`), so
 * the count changes only when the tree, the cards, the width or the font make it change. */
function fitYears() {
  if (props.mode !== 'canvas' || !host.value) return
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
 * the bottom card, the generation labels' strip and the desktop minimap. */
function area() {
  const left = labelStrip.value
  const top = props.coverTop
  const right = Math.max(left + 80, size.value.w - props.coverRight)
  const bottom = Math.max(top + 80, size.value.h - Math.max(props.coverBottom, minimapStrip.value))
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
    if (props.mode !== 'canvas' || !size.value.w) return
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
    if (first && props.mode === 'canvas') {
      previous = layout.value
      previousFocus = props.tree.focus_id
      initialView()
    }
  })
  observer.observe(host.value)
  if (props.mode === 'canvas' && size.value.w) {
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

/** The mini diagram: a mouse drags it sideways (touch, trackpads and shift+wheel scroll it
 * natively). */
let drag: { id: number; x: number; left: number; moved: boolean } | null = null
const dragging = ref(false)

function onPointerDown(event: PointerEvent) {
  if (props.mode === 'mini') {
    suppressClick = false
    if (event.pointerType !== 'mouse' || event.button !== 0 || !scrolls.value || !host.value) return
    drag = { id: event.pointerId, x: event.clientX, left: host.value.scrollLeft, moved: false }
    return
  }
  if (event.button > 0) return
  pointers.set(event.pointerId, localPoint(event))
  startGesture()
}

function onPointerMove(event: PointerEvent) {
  if (drag && event.pointerId === drag.id) {
    // The release went elsewhere (outside the card, a Mac Ctrl+click's menu): the drag is over.
    if (!(event.buttons & 1)) {
      drag = null
      dragging.value = false
      return
    }
    const dx = event.clientX - drag.x
    if (!drag.moved && Math.abs(dx) < 5) return
    if (!drag.moved) host.value?.setPointerCapture(event.pointerId)
    drag.moved = true
    dragging.value = true
    scrollMini(drag.left - dx)
    return
  }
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
  if (drag && event.pointerId === drag.id) {
    // A drag's closing click opens nothing; a click without one opens the card.
    if (drag.moved) suppressClick = true
    drag = null
    dragging.value = false
    return
  }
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

/** A card's click: a shift+click asks for the path to this person instead (from the selected
 * one, or, with nothing selected, from where the page says). */
function onCard(event: MouseEvent | KeyboardEvent, personId: string) {
  // On a Mac, Ctrl+click is the context menu: it is left alone.
  const newTab = /Mac|iPhone|iPad|iPod/.test(navigator.platform) ? event.metaKey : event.ctrlKey
  if (event instanceof MouseEvent && newTab) {
    event.preventDefault()
    openTab(personId)
    return
  }
  if (props.mode === 'canvas' && event.shiftKey && props.selected !== personId) {
    event.preventDefault()
    emit('pathTo', personId)
    return
  }
  if (event instanceof MouseEvent) emit('select', personId)
}
/** A middle click on a card opens their profile in a new tab, as on a link. */
function onCardAux(event: MouseEvent, personId: string) {
  if (event.button !== 1) return
  event.preventDefault()
  openTab(personId)
}
/** Cmd+click (Mac) / Ctrl+click or a middle click on a card, on the tree, the Dashboard and the
 * person page alike: their profile in a new tab. */
function openTab(personId: string) {
  window.open(`/people/${personId}`, '_blank', 'noopener')
}
/** A click that lands on the canvas itself, not on a card or a control. */
function onBlank(event: MouseEvent) {
  // A drag's closing click is stopped in the capture phase, which does not cover the canvas's
  // own listeners: it is marked as handled.
  if (props.mode !== 'canvas' || event.defaultPrevented) return
  const target = event.target as HTMLElement | null
  if (target?.closest('button, a, [role="button"]')) return
  emit('blank')
}

function onWheel(event: WheelEvent) {
  if (props.mode !== 'canvas') return
  event.preventDefault()
  const point = localPoint(event)
  const delta = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY
  zoomAt(Math.exp(-delta * 0.0015), point.x, point.y)
}

// -- overlays: generation labels (#42) and the minimap (#41) ---------------------

const canvasMode = computed(() => props.mode === 'canvas')
/** The labels' strip at the left edge: fitting and centring leave it free. */
const labelStrip = computed(() =>
  canvasMode.value && props.generationLabels ? (props.compact ? 26 : 112) : 0,
)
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
/** Phone: the minimap's bottom, from the canvas's bottom edge. */
const compactMinimapBottom = computed(() =>
  props.coverSheet > 0 ? props.coverSheet + SHEET_GAP : Math.max(8, props.coverBottom - 16),
)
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
  canvasMode.value && props.minimap && !props.compact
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
  if (!canvasMode.value || !props.minimap || !size.value.w || !layout.value.nodes.length)
    return false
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

// -- mini: the whole diagram, readable, swiping sideways where the card is too narrow ------

/** A card's name is never smaller than this on screen (Misaka 19673). */
const MINI_NAME_PX = 11
/** The fade at an edge with more of the diagram behind it, and the room a focused card keeps. */
const MINI_FADE = 24
/** The cards' given name as drawn (the phone's is smaller), 0 until measured. */
const namePx = ref(0)
function measureName() {
  if (props.mode !== 'mini' || !host.value) return
  const name = host.value.querySelector<HTMLElement>('.fam-node__given')
  const px = name ? Number.parseFloat(getComputedStyle(name).fontSize) : Number.NaN
  namePx.value = Number.isFinite(px) && px > 0 ? px : 0
}
watch([() => props.compact, () => layout.value.nodes.length], () => measureName(), {
  flush: 'post',
})
onMounted(measureName)

/** The card's width when it fits at readable names (centred, as before), else the readable
 * scale itself, and the diagram swipes sideways. */
const miniScale = computed(() => {
  if (props.mode !== 'mini' || !size.value.w) return 1
  const floor = namePx.value ? MINI_NAME_PX / namePx.value : 1
  return Math.max(floor, Math.min(1, size.value.w / box.value.w))
})
const miniWidth = computed(() => box.value.w * miniScale.value)
const scrolls = computed(
  () => props.mode === 'mini' && !!size.value.w && miniWidth.value > size.value.w + 0.5,
)
/** How far the diagram is scrolled, as the card last said. */
const scrollX = ref(0)
const fadeStart = computed(() => scrolls.value && scrollX.value > 1)
const fadeEnd = computed(() => scrolls.value && scrollX.value + size.value.w < miniWidth.value - 1)
function scrollMini(left: number) {
  if (!host.value) return
  const max = Math.max(0, miniWidth.value - size.value.w)
  host.value.scrollLeft = Math.min(max, Math.max(0, left))
  scrollX.value = host.value.scrollLeft
}
function onScroll() {
  if (props.mode === 'mini' && host.value) scrollX.value = host.value.scrollLeft
}
/** It opens on the page's person: their card in the middle, as far as the edges let it. */
function centreMini() {
  if (!scrolls.value) {
    if (props.mode === 'mini') scrollMini(0)
    return
  }
  const node = layout.value.personNode.get(props.selected ?? props.tree.focus_id ?? '')
  const s = miniScale.value
  scrollMini(node ? (node.x + node.w / 2 - box.value.x) * s - size.value.w / 2 : 0)
}
watch([layout, miniScale, () => props.selected], centreMini, { flush: 'post' })
/** A card the keyboard reaches comes out from under the fade. */
function onFocusIn(event: FocusEvent) {
  if (!scrolls.value || !host.value) return
  const item = (event.target as HTMLElement | null)?.closest<HTMLElement>(
    '.fam-tree__layer > [style]',
  )
  const x = Number.parseFloat(item?.style.left ?? '')
  if (!Number.isFinite(x)) return
  const s = miniScale.value
  const from = (x - box.value.x) * s
  const to = from + (Number.parseFloat(item!.style.width) || 0) * s
  const left = host.value.scrollLeft
  const room = MINI_FADE + 8
  if (from < left + room) scrollMini(from - room)
  else if (to > left + size.value.w - room) scrollMini(to - size.value.w + room)
}

const layerStyle = computed(() => {
  if (props.mode === 'mini') {
    const s = miniScale.value
    const left = scrolls.value ? 0 : (size.value.w - box.value.w * s) / 2
    return {
      transform: `translate(${left - box.value.x * s}px, ${-box.value.y * s}px) scale(${s})`,
    }
  }
  const { x, y, k } = view.value
  return { transform: `translate(${x}px, ${y}px) scale(${k})` }
})
const hostStyle = computed(() => {
  if (props.mode === 'mini') return { height: `${Math.ceil(box.value.h * miniScale.value)}px` }
  const { x, y, k } = view.value
  return { backgroundSize: `${24 * k}px ${24 * k}px`, backgroundPosition: `${x}px ${y}px` }
})

const zoomPercent = computed(() => Math.round(view.value.k * 100))

// -- nodes --------------------------------------------------------------------

/** A badge's anchor: the node's right corner on the side its hidden relatives are drawn. */
function edgeOf(node: PlacedNode, side: 'top' | 'bottom') {
  return {
    left: `${node.x + node.w - 6}px`,
    top: `${side === 'top' ? node.y : node.y + node.h}px`,
  }
}
function place(node: PlacedNode) {
  return { left: `${node.x}px`, top: `${node.y}px`, width: `${node.w}px`, height: `${node.h}px` }
}
function nodeLabel(node: PlacedNode) {
  const p = person(node.personId)
  if (!p) return ''
  const marks = [
    isHome(node) ? 'you' : '',
    p.living ? 'living' : '',
    p.sourced === false ? 'no source' : '',
    sidesLabel(node),
    researchLabel(node),
  ]
  const age = shows('age') ? cardAge(p, today) : ''
  const lines = [
    `${p.display_name}, ${p.lifespan}`,
    age ? `age ${age.replace('~', 'about ')}` : '',
    city(p),
    kin(p),
  ]
  return [...lines, ...marks].filter(Boolean).join(', ')
}
/** "3 research suggestions: find sources (2), add birth". */
function researchLabel(node: PlacedNode): string {
  return suggestionText(suggestionsOf(node.personId), missingOf.value.get(node.personId ?? '') ?? 2)
}
/** Marks at the node's corner: no source (hollow ring), conflict, living. */
function glyphCount(node: PlacedNode): number {
  const p = person(node.personId)
  if (!p) return 0
  return Number(p.sourced === false) + Number(p.conflict) + Number(p.living)
}
/** Room at the end of the bottom lines for the marks in the corner (photo left only: on top
 * they sit in the upper corner). */
function glyphRoom(node: PlacedNode, line: CardLine): string {
  const marks = glyphCount(node)
  const beside = metrics.value ? metrics.value.besideMarks.includes(line) : line === 'years'
  return marks && beside ? `fam-node__years--glyphs-${marks}` : ''
}
function ghostLines(node: PlacedNode): { label: string; sex: 'male' | 'female' | null }[] {
  if (node.missing === 1) {
    if (node.slot === 'father') return [{ label: 'Add father', sex: 'male' }]
    if (node.slot === 'mother') return [{ label: 'Add mother', sex: 'female' }]
    return [{ label: 'Add parent', sex: null }]
  }
  if (props.compact) return [{ label: 'Parents', sex: null }]
  return [
    { label: 'Add father', sex: 'male' },
    { label: 'Add mother', sex: 'female' },
  ]
}
/** Where the person's own node is, seen from a reference to them. */
function refHint(node: PlacedNode) {
  const real = node.personId ? layout.value.personNode.get(node.personId) : undefined
  if (!real) return 'elsewhere'
  if (real.y < node.y) return 'see above'
  if (real.y > node.y) return 'see below'
  return real.x < node.x ? 'see left' : 'see right'
}
function selectRef(node: PlacedNode) {
  if (!node.personId) return
  emit('select', node.personId)
  if (props.mode === 'canvas') centreOn(node.personId)
}
// The family cards are previews: hidden ancestors are the tree's business.
/** Research mode: a drawn person with a parent missing whom the layout has no ghost slot over
 * (a sibling's or a descendant's partner, a cousin of a lone parent) gets a small "add" pill
 * on the card's edge towards the parents instead. */
const addPills = computed(() => {
  if (props.mode !== 'canvas' || !props.suggestions) return []
  const ghosted = new Set(
    layout.value.nodes.filter((node) => node.kind === 'ghost').map((node) => node.personId),
  )
  const families = new Map(props.tree.families.map((family) => [family.id, family]))
  const pills: { node: PlacedNode; label: string; sex: 'male' | 'female' | null }[] = []
  for (const gap of props.tree.missing_parents) {
    const node = layout.value.personNode.get(gap.person_id)
    if (!node || ghosted.has(gap.person_id)) continue
    const family = gap.family_id ? families.get(gap.family_id) : undefined
    const known = person(family?.partner1_id ?? family?.partner2_id ?? null)?.sex
    if (gap.missing >= 2) {
      pills.push({ node, label: props.compact ? 'Parents' : 'Add parents', sex: null })
    } else if (known === 'male') pills.push({ node, label: 'Add mother', sex: 'female' })
    else if (known === 'female') pills.push({ node, label: 'Add father', sex: 'male' })
    // The known parent is not drawn (or of unknown sex): one parent, either.
    else pills.push({ node, label: 'Add parent', sex: null })
  }
  return pills
})
function pillPlace(node: PlacedNode) {
  return {
    left: `${node.x + node.w / 2}px`,
    top: `${layout.value.newerOnTop ? node.y + node.h : node.y}px`,
  }
}
const badges = computed(() =>
  props.mode === 'mini'
    ? []
    : layout.value.nodes
        .filter(
          (node) => node.kind === 'person' && node.personId && moreUp.value.has(node.personId),
        )
        .map((node) => ({ node, hidden: moreUp.value.get(node.personId!)! })),
)
const moreDown = computed(
  () => new Map(props.tree.more_down.map((entry) => [entry.person_id, entry.hidden])),
)
// Hidden descendants where a pill has no room (an ancestor's sibling): a badge on the node.
const downBadges = computed(() =>
  props.mode === 'mini'
    ? []
    : [...layout.value.downMarked].map((id) => ({
        node: layout.value.personNode.get(id)!,
        hidden: moreDown.value.get(id) ?? 0,
      })),
)

// Growing the window only helps on the focus's own lines at its edge; anywhere else
// the relatives come into view by refocusing on that person. A window of all generations
// (null) has no edge.
function expandDown(node: PlacedNode) {
  const owner = node.personId ? layout.value.personNode.get(node.personId) : undefined
  const edge = props.tree.down
  const extend = edge !== null && !!owner && owner.line === 'down' && owner.row === edge
  emit('expand', { personId: node.personId!, direction: 'down', extend })
}
function expandUp(node: PlacedNode) {
  const onLine = node.line === 'up' || (node.row === 0 && node.line === 'down')
  const edge = props.tree.up
  emit('expand', {
    personId: node.personId!,
    direction: 'up',
    extend: edge !== null && onLine && node.row === -edge,
  })
}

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
    class="fam-tree"
    :class="[
      `fam-tree--${mode}`,
      {
        'fam-tree--compact': compact,
        'fam-tree--tiny': tiny,
        'fam-tree--scrolls': scrolls,
        'fam-tree--dragging': dragging,
        'fam-tree--fade-start': fadeStart,
        'fam-tree--fade-end': fadeEnd,
      },
    ]"
    :style="hostStyle"
    @scroll="onScroll"
    @focusin="onFocusIn"
    @dragstart="mode === 'mini' && $event.preventDefault()"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="onPointerUp"
    @pointercancel="onPointerUp"
    @click.capture="onClickCapture"
    @click="onBlank"
    @wheel="onWheel"
  >
    <!-- The mini diagram's drawn width: what the card scrolls over. -->
    <div
      v-if="scrolls"
      class="fam-tree__extent"
      :style="{ width: `${Math.ceil(miniWidth)}px` }"
      aria-hidden="true"
    />
    <div
      class="fam-tree__layer"
      :class="{
        'fam-tree__layer--animate': animating,
        'fam-tree__layer--emphasis': emphasis,
        'fam-tree__layer--emphasis-links': litWires,
      }"
      :style="layerStyle"
    >
      <svg
        class="fam-tree__wires"
        :style="{ left: `${box.x}px`, top: `${box.y}px`, width: `${box.w}px`, height: `${box.h}px` }"
        :viewBox="`${box.x} ${box.y} ${box.w} ${box.h}`"
        aria-hidden="true"
      >
        <path :d="wires.solid" />
        <path :d="wires.dashed" stroke-dasharray="4 3" />
        <!-- Not a blood line of the focus (in-laws' families, step and adoptive links). -->
        <path
          class="fam-tree__wire--quiet"
          :d="wires.quiet"
          stroke-dasharray="0 4"
          stroke-linecap="round"
        />
        <!-- Dash and dot: an ended marriage or a child drawn elsewhere, not by blood. -->
        <path
          class="fam-tree__wire--quiet"
          :d="wires.quietDashed"
          stroke-dasharray="2 4 0 4"
          stroke-linecap="round"
        />
      </svg>
      <!-- The emphasised links (a path between two people), over the dimmed wires. -->
      <svg
        v-if="litWires"
        class="fam-tree__wires fam-tree__wires--lit"
        :style="{ left: `${box.x}px`, top: `${box.y}px`, width: `${box.w}px`, height: `${box.h}px` }"
        :viewBox="`${box.x} ${box.y} ${box.w} ${box.h}`"
        aria-hidden="true"
      >
        <path :d="litWires" stroke-linecap="round" stroke-linejoin="round" />
      </svg>

      <span
        v-for="label in layout.labels"
        :key="`m-${label.familyId}`"
        class="fam-tree__marriage fam-couple-years"
        :class="{
          'fam-couple-years--ended': label.ended,
          'fam-couple-years--small': compact,
          'fam-tree__marriage--above': label.above,
        }"
        :style="{ left: `${label.x}px`, top: `${label.y}px` }"
        >{{
          label.text
        }}</span
      >

      <template v-for="node in layout.nodes" :key="node.key">
        <button
          v-if="node.kind === 'person'"
          type="button"
          class="fam-node"
          :class="{
            'fam-node--focus': node.personId === tree.focus_id,
            'fam-node--selected': node.personId === selected,
            'fam-node--pulse': node.personId === pulsing,
            'fam-node--living': person(node.personId)?.living,
            'fam-node--top': onTop,
            'fam-node--dim': dim(node.personId),
          }"
          :style="place(node)"
          :aria-label="nodeLabel(node)"
          :title="suggestionsOf(node.personId).length ? suggestionTitle(node.personId) : undefined"
          :aria-pressed="node.personId === selected"
          :data-person="node.personId"
          @click="onCard($event, node.personId!)"
          @mousedown.middle.prevent
          @auxclick="onCardAux($event, node.personId!)"
          @keydown.enter.shift="onCard($event, node.personId!)"
          @dblclick="emit('refocus', node.personId!)"
        >
          <span v-if="stripe(node)" class="fam-node__side" aria-hidden="true"
            ><span class="fam-node__stripe" :style="stripe(node)!" /></span
          >
          <span v-if="isHome(node)" class="fam-node__you" aria-hidden="true">You</span>
          <span
            v-if="suggestionsOf(node.personId).length"
            class="fam-node__gaps"
            :class="{
              'fam-node__gaps--top': layout.newerOnTop,
              'fam-node__gaps--after-you': layout.newerOnTop && isHome(node),
            }"
            :title="suggestionTitle(node.personId)"
            aria-hidden="true"
            >{{
              suggestionsOf(node.personId).length
            }}</span
          >
          <Portrait
            :id="node.personId!"
            :url="person(node.personId)?.portrait_url"
            :size="tiny ? 16 : (metrics?.portrait ?? (compact ? 24 : 28))"
          />
          <span
            class="fam-node__text"
            :style="metrics ? { height: `${metrics.text}px` } : undefined"
          >
            <span class="fam-node__given">{{ givenName(person(node.personId)!) }}</span>
            <span v-if="patronymic(person(node.personId)!)" class="fam-node__patronymic">{{
              patronymic(person(node.personId)!)
            }}</span>
            <span
              class="fam-node__surname"
              :class="{ 'fam-node__surname--unknown': surnameUnknown(person(node.personId)!) }"
              >{{
                nodeSurname(person(node.personId)!)
              }}</span
            >
            <!-- Kept empty for the Home person and anyone unrelated: the years stay in place. -->
            <span
              v-if="showsKin"
              class="fam-node__kin"
              :class="glyphRoom(node, 'kin')"
              :title="kin(person(node.personId)!) || undefined"
              >{{
                kin(person(node.personId)!)
              }}</span
            >
            <span
              class="fam-node__years"
              :class="[glyphRoom(node, 'years'), { 'fam-node__years--wrap': yearsLines === 2 }]"
              :data-person="node.personId"
              :title="fullYears(person(node.personId)!)"
              >{{
                years(person(node.personId)!)
              }}</span
            >
            <span
              v-if="city(person(node.personId)!)"
              class="fam-node__city"
              :class="glyphRoom(node, 'city')"
              :title="city(person(node.personId)!)"
              >{{
                city(person(node.personId)!)
              }}</span
            >
          </span>
          <!-- One row, so the ring, the "!" and the living dot never overlap. -->
          <span v-if="glyphCount(node)" class="fam-node__glyphs" aria-hidden="true">
            <ProofMark
              v-if="person(node.personId)?.sourced === false"
              state="unconfirmed"
              :size="tiny ? 10 : 11"
            />
            <n-icon
              v-if="person(node.personId)?.conflict"
              class="fam-glyph--conflict"
              :component="AlertCircle"
            />
            <span v-if="person(node.personId)?.living" class="fam-living-dot fam-glyph--living" />
          </span>
        </button>

        <button
          v-else-if="node.kind === 'ref'"
          type="button"
          class="fam-node fam-node--ref"
          :class="{ 'fam-node--dim': dim(node.personId) }"
          :style="place(node)"
          :aria-label="`${person(node.personId)?.display_name}: shown elsewhere in the tree`"
          @click="selectRef(node)"
        >
          <span class="fam-node__ref-mark" aria-hidden="true">↗</span>
          <span class="fam-node__text">
            <span class="fam-node__given">{{ givenName(person(node.personId)!) }}</span>
            <span class="fam-node__years">{{ refHint(node) }}</span>
          </span>
        </button>

        <div
          v-else-if="node.kind === 'ghost'"
          class="fam-node fam-node--ghost"
          :class="{ 'fam-node--dim': dimGhost(node.personId) }"
          :style="place(node)"
        >
          <button
            v-for="line in ghostLines(node)"
            :key="line.label"
            type="button"
            class="fam-node__add"
            :aria-label="`${line.label === 'Parents' ? 'Add parents' : line.label} of ${person(node.personId)?.display_name}`"
            @click="emit('addParents', { childId: node.personId!, sex: line.sex })"
          >
            <n-icon :component="AddOutline" />{{ line.label }}
          </button>
        </div>

        <button
          v-else-if="node.kind === 'pill'"
          type="button"
          class="fam-pill"
          :class="{ 'fam-node--dim': emphasis }"
          :style="place(node)"
          :aria-label="`Show ${node.hidden} more descendants of ${person(node.personId)?.display_name}`"
          @click="expandDown(node)"
        >
          +{{ node.hidden }}
        </button>
      </template>

      <button
        v-for="badge in badges"
        :key="`up-${badge.node.key}`"
        type="button"
        class="fam-badge"
        :style="edgeOf(badge.node, layout.newerOnTop ? 'bottom' : 'top')"
        :aria-label="`Show ${badge.hidden} more ancestors of ${person(badge.node.personId)?.display_name}`"
        @click="expandUp(badge.node)"
      >
        <n-icon :component="layout.newerOnTop ? ArrowDownOutline : ArrowUpOutline" />
        {{ badge.hidden }}
      </button>
      <button
        v-for="badge in downBadges"
        :key="`down-${badge.node.key}`"
        type="button"
        class="fam-badge fam-badge--down"
        :style="edgeOf(badge.node, layout.newerOnTop ? 'top' : 'bottom')"
        :aria-label="`Show ${badge.hidden} more descendants of ${person(badge.node.personId)?.display_name}`"
        @click="expandDown(badge.node)"
      >
        <n-icon :component="layout.newerOnTop ? ArrowUpOutline : ArrowDownOutline" />
        {{ badge.hidden }}
      </button>
      <button
        v-for="pill in addPills"
        :key="`add-${pill.node.key}`"
        type="button"
        class="fam-add-pill"
        :class="{ 'fam-node--dim': dimGhost(pill.node.personId) }"
        :style="pillPlace(pill.node)"
        :aria-label="`${pill.label === 'Parents' ? 'Add parents' : pill.label} of ${person(pill.node.personId)?.display_name}`"
        @click="emit('addParents', { childId: pill.node.personId!, sex: pill.sex })"
      >
        <n-icon :component="AddOutline" />{{ pill.label }}
      </button>
    </div>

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
/* The mini diagram wider than its card: a sideways swipe with no scrollbar; a vertical swipe
   still scrolls the page. */
.fam-tree--scrolls {
  overflow-x: auto;
  overflow-y: hidden;
  overscroll-behavior-x: contain;
  scrollbar-width: none;
  cursor: grab;
}
.fam-tree--scrolls::-webkit-scrollbar {
  display: none;
}
.fam-tree--dragging {
  cursor: grabbing;
}
.fam-tree__extent {
  position: absolute;
  left: 0;
  top: 0;
  height: 1px;
  pointer-events: none;
}
/* A soft fade where more of the diagram is hidden; none at an edge it has reached. */
.fam-tree--fade-start {
  mask-image: linear-gradient(to right, transparent, #000 24px);
}
.fam-tree--fade-end {
  mask-image: linear-gradient(to left, transparent, #000 24px);
}
.fam-tree--fade-start.fam-tree--fade-end {
  mask-image: linear-gradient(
    to right,
    transparent,
    #000 24px,
    #000 calc(100% - 24px),
    transparent
  );
}
.fam-tree__layer {
  position: absolute;
  left: 0;
  top: 0;
  width: 0;
  height: 0;
  transform-origin: 0 0;
}
.fam-tree__layer--animate {
  transition: transform 0.24s ease-out;
}
.fam-tree__wires {
  position: absolute;
  overflow: visible;
  pointer-events: none;
  fill: none;
  stroke: var(--fam-wire);
  stroke-width: 1.5;
}
/* Non-blood lines: the same neutral wire, told apart by their dots alone (no accent hue). */
.fam-tree__wire--quiet {
  stroke-width: 2;
}
/* An emphasis: every card outside it, and the other wires, fade to about a third. */
.fam-node--dim,
.fam-tree__layer--emphasis .fam-badge,
.fam-tree__layer--emphasis .fam-tree__marriage,
.fam-tree__layer--emphasis-links .fam-tree__wires:not(.fam-tree__wires--lit) {
  opacity: 0.35;
}
.fam-node--dim {
  box-shadow: none;
}
.fam-tree__wires--lit {
  stroke: var(--color-brand);
  stroke-width: 3.5;
}

.fam-node {
  position: absolute;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0 8px 0 9px;
  font: inherit;
  text-align: left;
  color: var(--color-text-strong);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 9px;
  box-shadow: 0 1px 0 rgba(0, 0, 0, 0.35);
  cursor: pointer;
}
.fam-node:hover {
  border-color: color-mix(in srgb, var(--color-text-strong) 32%, transparent);
}
.fam-node:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: 2px;
}
/* The family side: a thin stripe on the card's left edge, inside its border. */
.fam-node__side {
  position: absolute;
  inset: 0;
  overflow: hidden;
  border-radius: 8px;
  pointer-events: none;
}
.fam-node__stripe {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 4px;
}
.fam-tree--compact .fam-node__stripe,
.fam-tree--tiny .fam-node__stripe {
  width: 3px;
}
.fam-node--living {
  background: color-mix(in srgb, var(--fam-living) 3%, var(--color-surface-2));
}
.fam-node--focus {
  border-color: color-mix(in srgb, var(--color-brand) 55%, transparent);
  background: color-mix(in srgb, var(--color-brand) 9%, var(--color-surface-2));
}
.fam-node--selected {
  border-color: var(--color-brand);
  box-shadow:
    0 0 0 3px color-mix(in srgb, var(--color-brand) 32%, transparent),
    0 6px 18px rgba(0, 0, 0, 0.5);
}
.fam-node--pulse {
  animation: fam-node-pulse 0.75s ease-out 2;
}
@keyframes fam-node-pulse {
  from {
    box-shadow:
      0 0 0 3px color-mix(in srgb, var(--color-brand) 32%, transparent),
      0 0 0 3px color-mix(in srgb, var(--color-brand) 70%, transparent),
      0 6px 18px rgba(0, 0, 0, 0.5);
  }
  to {
    box-shadow:
      0 0 0 3px color-mix(in srgb, var(--color-brand) 32%, transparent),
      0 0 0 16px color-mix(in srgb, var(--color-brand) 0%, transparent),
      0 6px 18px rgba(0, 0, 0, 0.5);
  }
}
@media (prefers-reduced-motion: reduce) {
  .fam-node--pulse {
    animation: none;
  }
}
.fam-node__text {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
  line-height: 1.22;
}
.fam-node__given,
.fam-node__surname,
.fam-node__years {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-node__given {
  font-size: 12.5px;
  font-weight: 600;
}
/* The surname in the name's colour and weight 500 on every card (the tree, the person page's
   mini-diagram, the dashboard); the "unknown" placeholder stays muted and regular, so it does not
   read as a real surname. lib/treeExport draws both the same way. */
.fam-node__surname {
  font-size: 11.5px;
  font-weight: 500;
}
.fam-node__surname--unknown {
  color: var(--color-text-muted);
  font-weight: 400;
}
.fam-node__years {
  margin-top: 1px;
  font-size: 10px;
  color: var(--color-text-dim);
  font-variant-numeric: tabular-nums;
}
.fam-node__years--glyphs-1 {
  padding-right: 16px;
}
.fam-node__years--glyphs-2 {
  padding-right: 28px;
}
.fam-node__years--glyphs-3 {
  padding-right: 40px;
}
.fam-node__glyphs {
  position: absolute;
  right: 6px;
  bottom: 6px;
  display: flex;
  gap: 3px;
  font-size: 12px;
}
.fam-glyph--conflict {
  color: var(--fam-conflict);
}
.fam-glyph--living {
  align-self: center;
  width: 7px;
  height: 7px;
}

/* The tree page's cards: line heights the layout's card height counts on (lib/treeCards). */
.fam-tree--canvas .fam-node__text {
  line-height: 15px;
}
.fam-tree--canvas .fam-node__patronymic,
.fam-tree--canvas .fam-node__surname {
  line-height: 14px;
}
.fam-tree--canvas .fam-node__years {
  line-height: 12px;
}
/* Two rows, broken only after the dash or before the age (cardMetrics counts the second); a
   third would be cut with an ellipsis, and the card's tooltip then has the lifespan. */
.fam-tree--canvas .fam-node__years--wrap {
  display: -webkit-box;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}
/* For a moment while fitYears measures: the years on one row, as they would be without the
   second. */
.fam-tree--measure-years .fam-node__years--wrap {
  display: block;
  white-space: nowrap;
}
/* The name's gap before the facts (NAME_GAP). */
.fam-tree--canvas .fam-node__surname {
  margin-bottom: 4px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__surname {
  margin-bottom: 3px;
}
.fam-tree--canvas .fam-node__city,
.fam-tree--canvas .fam-node__kin {
  line-height: 13px;
}
.fam-tree--canvas .fam-node__kin {
  min-height: 13px;
}
.fam-node__patronymic,
.fam-node__city,
.fam-node__kin {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-node__patronymic {
  font-size: 11.5px;
  font-weight: 500;
}
.fam-node__city,
.fam-node__kin {
  font-size: 10px;
  color: var(--color-text-muted);
}
/* Photo on top: the portrait centred over centred lines; the marks move to the top corner. */
.fam-node--top {
  flex-direction: column;
  justify-content: flex-start;
  gap: 5px;
  padding: 9px 8px;
  text-align: center;
}
.fam-node--top .fam-node__text {
  flex: 0 0 auto;
  align-items: center;
  width: 100%;
}
.fam-node--top .fam-node__text > span {
  max-width: 100%;
}
/* Over the phone's corner rule too. */
.fam-node.fam-node--top .fam-node__glyphs {
  top: 6px;
  bottom: auto;
}
.fam-tree--compact .fam-node.fam-node--top .fam-node__glyphs {
  top: 5px;
}
/* "You": the member's Home person, on the card's top edge left of the wires. */
.fam-node__you {
  position: absolute;
  left: 10px;
  top: 0;
  transform: translateY(-58%);
  padding: 0 6px;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 15px;
  letter-spacing: 0.02em;
  color: var(--color-brand-fg);
  background: var(--color-brand);
  border-radius: 999px;
  pointer-events: none;
}
/* Research mode's gap count: on the children's edge at the left (the parents' edge takes the
   "add parents" pill), clear of the marks' corner and of the wires, past the "You" chip when
   they share the top edge; in the accent colour (the "You" chip is the brand's). */
.fam-node__gaps {
  position: absolute;
  left: 10px;
  bottom: 0;
  transform: translateY(58%);
  min-width: 15px;
  box-sizing: border-box;
  padding: 0 5px;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 15px;
  text-align: center;
  font-variant-numeric: tabular-nums;
  color: var(--color-brand-fg);
  background: var(--color-accent);
  border-radius: 999px;
  /* No pointer-events: none here: its hover lists the suggestions (so does the card's, where
     no line has a hover of its own). */
}
.fam-node__gaps--top {
  top: 0;
  bottom: auto;
  transform: translateY(-58%);
}
.fam-node__gaps--after-you {
  left: 46px;
}

.fam-node--ref {
  gap: 6px;
  border-style: dashed;
  background: transparent;
  color: var(--color-text-muted);
}
.fam-node__ref-mark {
  font-size: 15px;
  color: var(--color-brand);
}

.fam-node--ghost {
  flex-direction: column;
  align-items: stretch;
  justify-content: center;
  gap: 2px;
  padding: 4px 6px;
  background: transparent;
  border: 1px dashed var(--color-border-strong);
  box-shadow: none;
  cursor: default;
}
.fam-node__add {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 22px;
  padding: 0 4px;
  border: 0;
  border-radius: 6px;
  font: inherit;
  font-size: 11.5px;
  color: var(--color-text-muted);
  background: transparent;
  cursor: pointer;
  white-space: nowrap;
}
.fam-node__add:hover,
.fam-node__add:focus-visible {
  color: var(--color-text-strong);
  background: var(--color-brand-soft);
}
/* Research mode's stand-in for a ghost slot: a dashed pill across the card's edge. */
.fam-add-pill {
  position: absolute;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 18px;
  padding: 0 7px 0 5px;
  transform: translate(-50%, -50%);
  font: inherit;
  font-size: 10.5px;
  color: var(--color-text-muted);
  white-space: nowrap;
  background: var(--color-surface-1);
  border: 1px dashed var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-add-pill:hover,
.fam-add-pill:focus-visible {
  color: var(--color-text-strong);
  border-color: var(--color-brand);
}

.fam-pill {
  position: absolute;
  box-sizing: border-box;
  margin: 0;
  padding: 0;
  font: inherit;
  font-size: 11px;
  font-weight: 600;
  color: var(--color-text-muted);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-pill:hover {
  color: var(--color-text-strong);
  border-color: color-mix(in srgb, var(--color-text-strong) 32%, transparent);
}
.fam-badge {
  position: absolute;
  display: inline-flex;
  align-items: center;
  gap: 1px;
  height: 18px;
  padding: 0 6px 0 4px;
  transform: translate(-100%, -50%);
  font: inherit;
  font-size: 10px;
  font-weight: 600;
  color: var(--color-text-muted);
  background: var(--color-surface-1);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-badge--down {
  transform: translate(-100%, -50%);
}
/* A finger-sized hit area (WCAG 2.5.8: 24 px) around the small "+N" pills and badges, without
   changing how they are drawn. */
.fam-pill::before,
.fam-add-pill::before,
.fam-badge::before {
  position: absolute;
  inset: -4px -2px;
  content: '';
}
.fam-badge:hover {
  color: var(--color-text-strong);
  border-color: var(--color-brand);
}

.fam-tree__marriage {
  position: absolute;
  transform: translateX(-50%);
  white-space: nowrap;
  pointer-events: none;
}
.fam-tree__marriage--above {
  transform: translate(-50%, -100%);
}

.fam-tree--compact .fam-node {
  gap: 6px;
  padding: 0 6px 0 7px;
  border-radius: 8px;
}
.fam-tree--compact .fam-node__given {
  font-size: 11.5px;
}
.fam-tree--compact .fam-node__surname {
  font-size: 10.5px;
}
.fam-tree--compact .fam-node__years {
  font-size: 9.5px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__text {
  line-height: 14px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__patronymic,
.fam-tree--canvas.fam-tree--compact .fam-node__surname {
  line-height: 13px;
}
.fam-tree--compact .fam-node__patronymic {
  font-size: 10.5px;
}
.fam-tree--compact .fam-node__city,
.fam-tree--compact .fam-node__kin {
  font-size: 9.5px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__city,
.fam-tree--canvas.fam-tree--compact .fam-node__kin {
  line-height: 12px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__kin {
  min-height: 12px;
}
.fam-tree--compact .fam-node--top {
  gap: 4px;
  padding: 7px 6px;
}
.fam-tree--compact .fam-node__you {
  left: 8px;
  font-size: 9px;
  line-height: 14px;
  padding: 0 5px;
}
.fam-tree--compact .fam-node__years--glyphs-1 {
  padding-right: 14px;
}
.fam-tree--compact .fam-node__years--glyphs-2 {
  padding-right: 25px;
}
.fam-tree--compact .fam-node__years--glyphs-3 {
  padding-right: 36px;
}
.fam-tree--compact .fam-node__glyphs {
  right: 5px;
  bottom: 5px;
  font-size: 11px;
}
.fam-tree--tiny .fam-node {
  gap: 5px;
  padding: 0 5px 0 6px;
  border-radius: 7px;
}
.fam-tree--tiny .fam-node__given {
  font-size: 10.5px;
}
.fam-tree--tiny .fam-node__surname {
  font-size: 9.5px;
}
.fam-tree--tiny .fam-node__years {
  font-size: 9px;
}
.fam-tree--tiny .fam-node__years--glyphs-1 {
  padding-right: 12px;
}
.fam-tree--tiny .fam-node__years--glyphs-2 {
  padding-right: 22px;
}
.fam-tree--tiny .fam-node__years--glyphs-3 {
  padding-right: 32px;
}
.fam-tree--tiny .fam-node__glyphs {
  right: 4px;
  bottom: 4px;
  font-size: 10px;
}
.fam-tree--tiny .fam-node__add {
  font-size: 10px;
  min-height: 18px;
}
.fam-tree--tiny .fam-tree__marriage {
  font-size: 9px;
  line-height: 12px;
  padding: 0 5px;
}
</style>
