<script setup lang="ts">
import { type ComponentPublicInstance, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { type Box, labelOverCard, type PlacedLabel, type View } from '../lib/treeOverlays'

/**
 * Generation labels at the canvas's left edge (#42): small glass labels on the desktop, a
 * narrow strip of vertical text on a phone. Each sits on its row's centre; they stay at the
 * left edge while the tree pans sideways. They take no input, so a drag over them pans. A
 * label over a card yields to it (fades), so a zoom or a pan never hides a card's name.
 */
const props = defineProps<{
  labels: PlacedLabel[]
  compact: boolean
  /** The free band on screen (under the toolbar, over the bottom card). */
  top: number
  bottom: number
  /** The cards (layout units) and the view that draws them, for the labels to yield to. */
  cards?: readonly Box[]
  view?: View
}>()

/** A label's left edge on screen. */
const edge = () => (props.compact ? 4 : 12)
// Each label's box, measured by the browser after it lays the label out (its text, its lines
// and a phone label's cap change it, a pan does not): a frame reads no layout.
const sizes = shallowRef(new Map<number, { w: number; h: number }>())
const observed = new Map<Element, number>()
let sizer: ResizeObserver | null = null
function measure(entries: ResizeObserverEntry[]) {
  const next = new Map(sizes.value)
  for (const { target } of entries) {
    const generation = observed.get(target)
    if (generation === undefined) continue
    if (!target.isConnected) {
      observed.delete(target)
      sizer?.unobserve(target)
      continue
    }
    const box = target as HTMLElement
    next.set(generation, { w: box.offsetWidth, h: box.offsetHeight })
  }
  sizes.value = next
}
function track(generation: number, element: Element | ComponentPublicInstance | null) {
  if (!(element instanceof HTMLElement) || observed.get(element) === generation) return
  if (typeof ResizeObserver === 'undefined') return
  sizer ??= new ResizeObserver(measure)
  observed.set(element, generation)
  sizer.observe(element)
}
onBeforeUnmount(() => sizer?.disconnect())
/** Whether the label lies over a card. Until it is measured it counts at its largest. */
function yields(label: PlacedLabel): boolean {
  if (!props.cards?.length || !props.view) return false
  const measured = sizes.value.get(label.generation)
  const size = measured?.w
    ? measured
    : props.compact
      ? { w: 18, h: length(label) }
      : { w: 92, h: 32 }
  const left = edge()
  const rect = {
    left,
    right: left + size.w,
    top: label.y - size.h / 2,
    bottom: label.y + size.h / 2,
  }
  return labelOverCard(rect, props.cards, props.view)
}

/** A phone label's longest run along the edge: inside its row's room and the free band. */
function length(label: PlacedLabel): number {
  const room = Math.min(label.room - 8, 2 * (label.y - props.top), 2 * (props.bottom - label.y))
  return Math.max(24, Math.min(150, room))
}

// Phone labels are measured in their own font: 600 10px, with 7 px of padding and the glass's
// 1 px border at each end.
const root = ref<HTMLElement | null>(null)
const fontsLoaded = ref(0)
const widths = new Map<string, number>()
let context: CanvasRenderingContext2D | null | undefined
onMounted(() =>
  document.fonts?.ready.then(() => {
    widths.clear()
    fontsLoaded.value++
  }),
)
/** The text's width in a phone label, or null where nothing can measure it. */
function textWidth(text: string): number | null {
  void fontsLoaded.value
  if (context === undefined) context = document.createElement('canvas').getContext?.('2d') ?? null
  if (!context) return null
  let width = widths.get(text)
  if (width === undefined) {
    // The page's font until the strip is in the page.
    context.font = `600 10px ${getComputedStyle(root.value ?? document.body).fontFamily}`
    width = context.measureText(text).width
    widths.set(text, width)
  }
  return width
}
/** A phone label too long for one line takes a second one after a hyphen (or a space), but
 * only when the rest fits on it; otherwise it keeps one line that ends in "…". */
function twoLines(label: PlacedLabel): boolean {
  const room = length(label) - 16
  const fits = (text: string) => (textWidth(text) ?? Infinity) <= room
  if (textWidth(label.text) === null || fits(label.text)) return false
  // The first line takes as much as fits, as the browser breaks it.
  let first = 0
  for (const match of label.text.matchAll(/[- ]/g)) {
    const at = match.index + 1
    if (fits(label.text.slice(0, at).trimEnd())) first = at
  }
  return first > 0 && fits(label.text.slice(first))
}
</script>

<template>
  <div
    ref="root"
    class="fam-gens"
    :class="{ 'fam-gens--compact': compact }"
    role="list"
    aria-label="Generations"
  >
    <span
      v-for="label in labels"
      :key="label.generation"
      :ref="(element) => track(label.generation, element)"
      role="listitem"
      class="fam-gens__label inator-glass"
      :class="{
        'fam-gens__label--focus': label.generation === 0,
        'fam-gens__label--two-lines': compact && twoLines(label),
        'fam-gens__label--yield': yields(label),
      }"
      :style="{
        left: `${edge()}px`,
        top: `${label.y}px`,
        ...(compact ? { maxHeight: `${length(label)}px` } : {}),
      }"
      :title="label.text"
      >{{
        label.text
      }}</span
    >
  </div>
</template>

<style scoped>
.fam-gens {
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
}
.fam-gens__label {
  position: absolute;
  box-sizing: border-box;
  max-width: 92px;
  padding: 3px 8px;
  transform: translateY(-50%);
  font-size: 11px;
  font-weight: 600;
  line-height: 13px;
  color: var(--color-text-muted);
  border-radius: 8px;
  /* Long names wrap after a hyphen ("Great-great-" / "grandchildren"), never inside a word. */
  overflow-wrap: normal;
  transition: opacity 0.15s ease-out;
}
/* Over a card: the label all but goes, so the card's name reads through it. */
.fam-gens__label--yield {
  opacity: 0.12;
}
/* The focus row reads the person's given name: a word too wide for the label ends in "…". */
.fam-gens__label--focus {
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--color-brand);
}
/* Phone: a narrow strip of vertical text read bottom to top, so cards keep their width. */
.fam-gens--compact .fam-gens__label {
  padding: 7px 3px;
  transform: translateY(-50%) rotate(180deg);
  writing-mode: vertical-rl;
  font-size: 10px;
  line-height: 12px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  border-radius: 7px;
}
.fam-gens--compact .fam-gens__label--two-lines {
  max-width: 30px;
  white-space: normal;
}
</style>
