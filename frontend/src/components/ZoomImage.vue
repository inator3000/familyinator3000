<script setup lang="ts">
import { computed, ref } from 'vue'
import { NIcon } from 'naive-ui'
import { AddOutline, RemoveOutline, ScanOutline } from '@vicons/ionicons5'

// An image that fits its frame and zooms (wheel, pinch, double-click, the
// buttons, + / - / 0) and pans (drag, arrow keys) once zoomed: for reading a
// scan's handwriting. The zoom never leaves the image off its frame.
defineProps<{ src: string; alt: string }>()
const emit = defineEmits<{ zoomed: [scale: number] }>()

const MAX = 6
const frame = ref<HTMLElement | null>(null)
const scale = ref(1)
const x = ref(0)
const y = ref(0)

// A sharper copy of the same picture (``src`` changing) keeps the view; the
// parent keys this component by item, so another picture starts fitted.
function bounded() {
  const box = frame.value?.getBoundingClientRect()
  if (!box) return
  // At scale s the picture overhangs the frame by (s - 1) / 2 of it on each side.
  const limitX = ((scale.value - 1) * box.width) / 2
  const limitY = ((scale.value - 1) * box.height) / 2
  x.value = Math.min(Math.max(x.value, -limitX), limitX)
  y.value = Math.min(Math.max(y.value, -limitY), limitY)
}

/** Zoom to ``next`` keeping the frame point (px from its centre) still. */
function zoomTo(next: number, aroundX = 0, aroundY = 0) {
  const clamped = Math.min(Math.max(next, 1), MAX)
  const ratio = clamped / scale.value
  x.value = aroundX - (aroundX - x.value) * ratio
  y.value = aroundY - (aroundY - y.value) * ratio
  scale.value = clamped
  if (clamped === 1) {
    x.value = 0
    y.value = 0
  }
  bounded()
  emit('zoomed', clamped)
}

function centreOffset(event: { clientX: number; clientY: number }) {
  const box = frame.value!.getBoundingClientRect()
  return [
    event.clientX - box.left - box.width / 2,
    event.clientY - box.top - box.height / 2,
  ] as const
}

function onWheel(event: WheelEvent) {
  event.preventDefault()
  const [ax, ay] = centreOffset(event)
  zoomTo(scale.value * Math.exp(-event.deltaY * 0.0025), ax, ay)
}

function onDoubleClick(event: MouseEvent) {
  const [ax, ay] = centreOffset(event)
  zoomTo(scale.value > 1.01 ? 1 : 2.5, ax, ay)
}

// Pointers: one drags, two pinch.
const pointers = new Map<number, { x: number; y: number }>()
let pinch: { distance: number; scale: number } | null = null
const dragging = ref(false)

function onPointerDown(event: PointerEvent) {
  frame.value?.setPointerCapture(event.pointerId)
  pointers.set(event.pointerId, { x: event.clientX, y: event.clientY })
  if (pointers.size === 2) {
    const [a, b] = [...pointers.values()]
    pinch = { distance: Math.hypot(a!.x - b!.x, a!.y - b!.y), scale: scale.value }
  }
  dragging.value = scale.value > 1
}

function onPointerMove(event: PointerEvent) {
  const last = pointers.get(event.pointerId)
  if (!last) return
  const point = { x: event.clientX, y: event.clientY }
  pointers.set(event.pointerId, point)
  if (pointers.size === 2 && pinch) {
    const [a, b] = [...pointers.values()]
    const distance = Math.hypot(a!.x - b!.x, a!.y - b!.y)
    const [ax, ay] = centreOffset({ clientX: (a!.x + b!.x) / 2, clientY: (a!.y + b!.y) / 2 })
    zoomTo((pinch.scale * distance) / Math.max(pinch.distance, 1), ax, ay)
    return
  }
  if (scale.value > 1) {
    x.value += point.x - last.x
    y.value += point.y - last.y
    bounded()
  }
}

function onPointerUp(event: PointerEvent) {
  pointers.delete(event.pointerId)
  if (pointers.size < 2) pinch = null
  if (!pointers.size) dragging.value = false
}

function onKey(event: KeyboardEvent) {
  const step = 40
  const keys: Record<string, () => void> = {
    '+': () => zoomTo(scale.value * 1.4),
    '=': () => zoomTo(scale.value * 1.4),
    '-': () => zoomTo(scale.value / 1.4),
    '0': () => zoomTo(1),
  }
  if (scale.value > 1) {
    keys.ArrowLeft = () => (x.value += step)
    keys.ArrowRight = () => (x.value -= step)
    keys.ArrowUp = () => (y.value += step)
    keys.ArrowDown = () => (y.value -= step)
  }
  const action = keys[event.key]
  if (!action) return
  event.preventDefault()
  event.stopPropagation()
  action()
  bounded()
}

const style = computed(() => ({
  transform: `translate(${x.value}px, ${y.value}px) scale(${scale.value})`,
}))
const percent = computed(() => `${Math.round(scale.value * 100)}%`)
</script>

<template>
  <div class="fam-zoom">
    <div
      ref="frame"
      class="fam-zoom__frame"
      :class="{ 'fam-zoom__frame--zoomed': scale > 1, 'fam-zoom__frame--dragging': dragging }"
      tabindex="0"
      role="img"
      :aria-label="`${alt}. Zoom ${percent}: plus and minus zoom, arrows move, 0 fits.`"
      @wheel="onWheel"
      @dblclick="onDoubleClick"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
      @keydown="onKey"
    >
      <img :src="src" alt="" draggable="false" class="fam-zoom__image" :style="style">
    </div>
    <div class="fam-zoom__controls">
      <button
        type="button"
        aria-label="Zoom out"
        :disabled="scale <= 1"
        @click="zoomTo(scale / 1.4)"
      >
        <n-icon :size="16"><RemoveOutline /></n-icon>
      </button>
      <span class="fam-zoom__percent">{{ percent }}</span>
      <button
        type="button"
        aria-label="Zoom in"
        :disabled="scale >= 6"
        @click="zoomTo(scale * 1.4)"
      >
        <n-icon :size="16"><AddOutline /></n-icon>
      </button>
      <button type="button" aria-label="Fit" :disabled="scale <= 1" @click="zoomTo(1)">
        <n-icon :size="16"><ScanOutline /></n-icon>
      </button>
    </div>
  </div>
</template>

<style scoped>
.fam-zoom {
  position: relative;
  width: 100%;
  height: 100%;
}
.fam-zoom__frame {
  position: absolute;
  inset: 0;
  overflow: hidden;
  touch-action: none;
  cursor: zoom-in;
  border-radius: 10px;
}
.fam-zoom__frame:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: -2px;
}
.fam-zoom__frame--zoomed {
  cursor: grab;
}
.fam-zoom__frame--dragging {
  cursor: grabbing;
}
.fam-zoom__image {
  width: 100%;
  height: 100%;
  object-fit: contain;
  transform-origin: center;
  user-select: none;
  will-change: transform;
}
.fam-zoom__controls {
  position: absolute;
  right: 10px;
  bottom: 10px;
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: color-mix(in srgb, var(--color-surface-1) 88%, transparent);
}
.fam-zoom__controls button {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border: 0;
  border-radius: 8px;
  background: none;
  color: var(--color-text);
  cursor: pointer;
}
.fam-zoom__controls button:hover:not(:disabled) {
  background: var(--color-surface-inset);
}
.fam-zoom__controls button:disabled {
  opacity: 0.4;
  cursor: default;
}
.fam-zoom__percent {
  min-width: 42px;
  text-align: center;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--color-text-muted);
}
</style>
