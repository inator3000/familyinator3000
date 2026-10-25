<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { Tree } from '../api/contracts'
import { layoutTree, MINI_DESKTOP_LAYOUT, MINI_LAYOUT, type TreeLayout } from '../lib/treeLayout'
import { wireBox } from '../lib/treeLines'
import TreeDrawing from './TreeDrawing.vue'

// A family diagram on its card (the person page, the Dashboard): the whole drawing (TreeDrawing)
// with plain cards, readable, swiping sideways where the card is too narrow.
const props = withDefaults(
  defineProps<{
    tree: Tree
    /** Phone sizes. */
    compact?: boolean
    selected?: string | null
    /** Descendants above, ancestors below (the user's tree setting). */
    newerOnTop?: boolean
    /** A stripe on each card in its family side's colour (the user's tree setting). */
    sides?: boolean
  }>(),
  { compact: false, selected: null, newerOnTop: false, sides: false },
)

const emit = defineEmits<{
  select: [personId: string]
  refocus: [personId: string]
  addParents: [request: { childId: string; sex: 'male' | 'female' | null }]
  expand: [request: { personId: string; direction: 'up' | 'down'; extend: boolean }]
}>()

const layout = computed<TreeLayout>(() =>
  layoutTree(props.tree, props.compact ? MINI_LAYOUT : MINI_DESKTOP_LAYOUT, {
    newerOnTop: props.newerOnTop,
  }),
)
const box = computed(() => wireBox(layout.value))

const host = ref<HTMLElement | null>(null)
const size = ref({ w: 0, h: 0 })
let observer: ResizeObserver | null = null
onMounted(() => {
  if (!host.value) return
  size.value = { w: host.value.clientWidth, h: host.value.clientHeight }
  observer = new ResizeObserver(([entry]) => {
    if (entry) size.value = { w: entry.contentRect.width, h: entry.contentRect.height }
  })
  observer.observe(host.value)
})
onBeforeUnmount(() => observer?.disconnect())

/** A card's name is never smaller than this on screen (Misaka 19673). */
const MINI_NAME_PX = 11
/** The fade at an edge with more of the diagram behind it, and the room a focused card keeps. */
const MINI_FADE = 24
/** The cards' given name as drawn (the phone's is smaller), 0 until measured. */
const namePx = ref(0)
function measureName() {
  if (!host.value) return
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
  if (!size.value.w) return 1
  const floor = namePx.value ? MINI_NAME_PX / namePx.value : 1
  return Math.max(floor, Math.min(1, size.value.w / box.value.w))
})
const miniWidth = computed(() => box.value.w * miniScale.value)
const scrolls = computed(() => !!size.value.w && miniWidth.value > size.value.w + 0.5)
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
  if (host.value) scrollX.value = host.value.scrollLeft
}
/** It opens on the page's person: their card in the middle, as far as the edges let it. */
function centreMini() {
  if (!scrolls.value) {
    scrollMini(0)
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

const transform = computed(() => {
  const s = miniScale.value
  const left = scrolls.value ? 0 : (size.value.w - box.value.w * s) / 2
  return `translate(${left - box.value.x * s}px, ${-box.value.y * s}px) scale(${s})`
})
const hostStyle = computed(() => ({ height: `${Math.ceil(box.value.h * miniScale.value)}px` }))

// -- pointer: a mouse drags the diagram sideways (touch, trackpads and shift+wheel scroll it
// natively) -------------------------------------------------------------------------------

let drag: { id: number; x: number; left: number; moved: boolean } | null = null
const dragging = ref(false)
let suppressClick = false

function onPointerDown(event: PointerEvent) {
  suppressClick = false
  if (event.pointerType !== 'mouse' || event.button !== 0 || !scrolls.value || !host.value) return
  drag = { id: event.pointerId, x: event.clientX, left: host.value.scrollLeft, moved: false }
}

function onPointerMove(event: PointerEvent) {
  if (!drag || event.pointerId !== drag.id) return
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
}

function onPointerUp(event: PointerEvent) {
  if (!drag || event.pointerId !== drag.id) return
  // A drag's closing click opens nothing; a click without one opens the card.
  if (drag.moved) suppressClick = true
  drag = null
  dragging.value = false
}

function onClickCapture(event: MouseEvent) {
  if (suppressClick) {
    event.stopPropagation()
    event.preventDefault()
  }
  suppressClick = false
}
</script>

<template>
  <div
    ref="host"
    class="fam-tree fam-tree--mini"
    :class="{
      'fam-tree--compact': compact,
      'fam-tree--tiny': compact,
      'fam-tree--scrolls': scrolls,
      'fam-tree--dragging': dragging,
      'fam-tree--fade-start': fadeStart,
      'fam-tree--fade-end': fadeEnd,
    }"
    :style="hostStyle"
    @scroll="onScroll"
    @focusin="onFocusIn"
    @dragstart.prevent
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="onPointerUp"
    @pointercancel="onPointerUp"
    @click.capture="onClickCapture"
  >
    <!-- The diagram's drawn width: what the card scrolls over. -->
    <div
      v-if="scrolls"
      class="fam-tree__extent"
      :style="{ width: `${Math.ceil(miniWidth)}px` }"
      aria-hidden="true"
    />
    <TreeDrawing
      :tree="tree"
      :layout="layout"
      mode="mini"
      :compact="compact"
      :selected="selected"
      :sides="sides"
      :transform="transform"
      @select="(id) => emit('select', id)"
      @refocus="(id) => emit('refocus', id)"
      @add-parents="(request) => emit('addParents', request)"
      @expand="(request) => emit('expand', request)"
      @open-ref="(id) => emit('select', id)"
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
</style>
