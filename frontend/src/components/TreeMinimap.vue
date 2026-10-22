<script setup lang="ts">
import { computed } from 'vue'
import type { TreeLayout } from '../lib/treeLayout'
import {
  blocksPath,
  drawnFrame,
  type MinimapScale,
  type Rect,
  type View,
  viewCentredOn,
  viewFrame,
} from '../lib/treeOverlays'

/**
 * The whole drawn tree as small blocks, the focus in the brand colour, and the visible part
 * of the canvas as a frame (#41). On the desktop a click jumps there and the frame drags; on
 * a phone it only shows while a pan or pinch is going on and takes no input.
 */
const props = defineProps<{
  layout: TreeLayout
  map: MinimapScale
  focusId: string | null
  view: View
  /** The part of the canvas the frame stands for, in screen pixels. */
  visible: Rect
  /** Phone: no input, shown only while `awake`. */
  compact: boolean
  awake: boolean
}>()

const emit = defineEmits<{ pan: [view: View, animate: boolean] }>()

// The blocks depend on the layout alone: during a pan only the frame below changes.
const blocks = computed(() =>
  blocksPath(
    props.layout.nodes.filter((node) => node.kind === 'person' && node.personId !== props.focusId),
    props.map,
  ),
)
const focusBlock = computed(() => {
  const node = props.focusId ? props.layout.personNode.get(props.focusId) : undefined
  return node ? blocksPath([node], props.map) : ''
})
const frame = computed(() => viewFrame(props.view, props.visible, props.map))
/** The frame's stroke width: the drawn frame sits inside the map by half of it. */
const FRAME_STROKE = 1.25
const drawn = computed(() => drawnFrame(frame.value, props.map, FRAME_STROKE))

const svg = (event: PointerEvent) => {
  const rect = (event.currentTarget as SVGElement).getBoundingClientRect()
  return { x: event.clientX - rect.left, y: event.clientY - rect.top }
}

/** Where the pointer holds the frame, from its top-left corner, while dragging. */
let grip: { id: number; dx: number; dy: number } | null = null

function onPointerDown(event: PointerEvent) {
  // The canvas under the map must not start a pan of its own.
  event.stopPropagation()
  if (props.compact || event.button > 0) return
  const point = svg(event)
  const f = frame.value
  const hits = (r: { x: number; y: number; w: number; h: number } | null) =>
    !!r && point.x >= r.x && point.x <= r.x + r.w && point.y >= r.y && point.y <= r.y + r.h
  // The drawn frame counts too: a 2 px sliver at the edge may lie just outside the whole one.
  // The grip is measured from the whole frame either way.
  if (hits(f) || hits(drawn.value))
    grip = { id: event.pointerId, dx: point.x - f.x, dy: point.y - f.y }
  else {
    // A click elsewhere jumps there; holding on drags the frame from its centre.
    emit('pan', viewCentredOn(point.x, point.y, props.view, props.visible, props.map), true)
    grip = { id: event.pointerId, dx: f.w / 2, dy: f.h / 2 }
  }
  ;(event.currentTarget as Element).setPointerCapture?.(event.pointerId)
}

function onPointerMove(event: PointerEvent) {
  if (!grip || event.pointerId !== grip.id) return
  const point = svg(event)
  const f = frame.value
  const cx = point.x - grip.dx + f.w / 2
  const cy = point.y - grip.dy + f.h / 2
  emit('pan', viewCentredOn(cx, cy, props.view, props.visible, props.map), false)
}

function onPointerUp(event: PointerEvent) {
  if (grip?.id === event.pointerId) grip = null
}
</script>

<template>
  <div
    class="fam-minimap inator-glass"
    :class="{ 'fam-minimap--compact': compact, 'fam-minimap--awake': !compact || awake }"
    :role="compact ? undefined : 'group'"
    :aria-label="compact ? undefined : 'Minimap: click or drag the frame to move around the tree'"
    :aria-hidden="compact ? 'true' : undefined"
    @pointerdown.stop
    @click.stop
    @dblclick.stop
    @wheel.stop.prevent
  >
    <svg
      class="fam-minimap__map"
      :width="map.w"
      :height="map.h"
      :viewBox="`0 0 ${map.w} ${map.h}`"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
    >
      <path class="fam-minimap__blocks" :d="blocks" />
      <path class="fam-minimap__focus" :d="focusBlock" />
      <rect
        v-if="drawn"
        class="fam-minimap__frame"
        :x="drawn.x"
        :y="drawn.y"
        :width="drawn.w"
        :height="drawn.h"
        :stroke-width="FRAME_STROKE"
        rx="2"
      />
    </svg>
  </div>
</template>

<style scoped>
.fam-minimap {
  position: absolute;
  z-index: 1;
  padding: 6px;
  /* The tree's glass panels share the person panel's radius. */
  border-radius: var(--inator-page-card-radius);
  line-height: 0;
  cursor: default;
}
.fam-minimap__map {
  display: block;
  overflow: hidden;
  cursor: pointer;
  touch-action: none;
}
.fam-minimap__blocks {
  fill: color-mix(in srgb, var(--color-text-strong) 34%, transparent);
}
.fam-minimap__focus {
  fill: var(--color-brand);
}
/* A lit window over the blocks: a brand tint inside, a soft edge. */
.fam-minimap__frame {
  fill: color-mix(in srgb, var(--color-brand) 24%, transparent);
  stroke: color-mix(in srgb, var(--color-text-strong) 60%, transparent);
  vector-effect: non-scaling-stroke;
  cursor: grab;
}
/* Phone: orientation only, while a pan or pinch goes on; it fades out about a second after. */
.fam-minimap--compact {
  padding: 4px;
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.2s ease-out;
}
.fam-minimap--compact.fam-minimap--awake {
  opacity: 1;
}
@media (prefers-reduced-motion: reduce) {
  .fam-minimap--compact {
    transition: none;
  }
}
</style>
