<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ActionButton,
  InlineNotice,
  ModalCard,
  ModalFooter,
  SoftButton,
  useAuthedImage,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { Box, MediaRecord, PortraitRecord } from '../api/contracts'
import {
  boxToSquare,
  fitSquare,
  initialSquare,
  resizeSquare,
  type Square,
  squareToBox,
} from '../lib/media'
import { images } from '../lib/media'
import { draftSnapshot } from '../lib/draft'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

// Cut a person's portrait from a photo: drag the square to move it, drag a
// corner to resize it, or use the keyboard (arrows move, + and - resize,
// Shift for bigger steps). The two previews show the round and the square
// result as the tree and the person's page show it.
const show = defineModel<boolean>('show', { required: true })
const props = withDefaults(
  defineProps<{
    media: MediaRecord | null
    person: { id: string; name: string } | null
    /** The person's current crop when it is of this photo: the editor starts there. */
    start?: Box | null
  }>(),
  { start: null },
)
const emit = defineEmits<{ saved: [portrait: PortraitRecord] }>()

const square = ref<Square>({ x: 0, y: 0, side: 1 })
/** The square as the editor opened: moved and not saved, closing asks first. */
const opened = ref('')
const dirty = computed(() => opened.value !== '' && draftSnapshot(square.value) !== opened.value)
const saving = ref(false)
const failure = ref('')
const stage = ref<HTMLElement | null>(null)
const src = useAuthedImage(images, () => (show.value ? props.media?.preview_url : null))
const width = computed(() => props.media?.width ?? 1)
const height = computed(() => props.media?.height ?? 1)

// After the render: the photo and its start crop arrive with the same opening.
watch(
  show,
  (open) => {
    if (!open || !props.media) return
    failure.value = ''
    // Start on where the person is on the photo when that is known.
    const region = props.media.links.find(
      (link) => link.target.kind === 'person' && link.target.id === props.person?.id,
    )?.region
    if (props.start) {
      square.value = boxToSquare(props.start, width.value, height.value)
    } else if (region) {
      const across = region.w * width.value
      const down = region.h * height.value
      const side = Math.max(across, down) * 1.15
      square.value = fitSquare(
        {
          x: region.x * width.value + across / 2 - side / 2,
          y: region.y * height.value + down / 2 - side / 2,
          side,
        },
        width.value,
        height.value,
      )
    } else {
      square.value = initialSquare(width.value, height.value)
    }
    opened.value = draftSnapshot(square.value)
  },
  { flush: 'post' },
)

// The whole photo fits: as wide as the frame, or as tall as 56 % of the screen.
const stageStyle = computed(() => ({
  aspectRatio: `${width.value} / ${height.value}`,
  width: `min(100%, calc(56vh * ${width.value / height.value}))`,
}))
const boxStyle = computed(() => ({
  left: `${(square.value.x / width.value) * 100}%`,
  top: `${(square.value.y / height.value) * 100}%`,
  width: `${(square.value.side / width.value) * 100}%`,
  height: `${(square.value.side / height.value) * 100}%`,
}))

function previewStyle(size: number) {
  const scale = size / square.value.side
  return {
    width: `${size}px`,
    height: `${size}px`,
    backgroundImage: src.value ? `url(${JSON.stringify(src.value)})` : undefined,
    backgroundSize: `${width.value * scale}px ${height.value * scale}px`,
    backgroundPosition: `${-square.value.x * scale}px ${-square.value.y * scale}px`,
  }
}

// -- pointer --------------------------------------------------------------------

type Grip = 'move' | 'nw' | 'ne' | 'sw' | 'se'
let drag: { grip: Grip; startX: number; startY: number; from: Square } | null = null

function pixelsPerScreenPixel() {
  const box = stage.value?.getBoundingClientRect()
  return box && box.width ? width.value / box.width : 1
}

function onPointerDown(event: PointerEvent, grip: Grip) {
  event.preventDefault()
  event.stopPropagation()
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  drag = { grip, startX: event.clientX, startY: event.clientY, from: { ...square.value } }
}

function onPointerMove(event: PointerEvent) {
  if (!drag) return
  const ratio = pixelsPerScreenPixel()
  const dx = (event.clientX - drag.startX) * ratio
  const dy = (event.clientY - drag.startY) * ratio
  const from = drag.from
  if (drag.grip === 'move') {
    square.value = fitSquare({ ...from, x: from.x + dx, y: from.y + dy }, width.value, height.value)
    return
  }
  // The opposite corner stays where it is; the side follows the larger pull.
  const west = drag.grip.endsWith('w')
  const north = drag.grip.startsWith('n')
  const anchorX = west ? from.x + from.side : from.x
  const anchorY = north ? from.y + from.side : from.y
  const pull = Math.max(west ? -dx : dx, north ? -dy : dy)
  const room = Math.min(
    west ? anchorX : width.value - anchorX,
    north ? anchorY : height.value - anchorY,
  )
  const side = Math.min(Math.max(from.side + pull, 24), room)
  square.value = fitSquare(
    { x: west ? anchorX - side : anchorX, y: north ? anchorY - side : anchorY, side },
    width.value,
    height.value,
  )
}

function onPointerUp() {
  drag = null
}

// -- keyboard -------------------------------------------------------------------

function onKey(event: KeyboardEvent) {
  const short = Math.min(width.value, height.value)
  const step = Math.max(1, Math.round(short * (event.shiftKey ? 0.1 : 0.01)))
  const grow = Math.max(2, Math.round(short * (event.shiftKey ? 0.12 : 0.04)))
  const moves: Record<string, [number, number]> = {
    ArrowLeft: [-step, 0],
    ArrowRight: [step, 0],
    ArrowUp: [0, -step],
    ArrowDown: [0, step],
  }
  const move = moves[event.key]
  if (move) {
    square.value = fitSquare(
      { ...square.value, x: square.value.x + move[0], y: square.value.y + move[1] },
      width.value,
      height.value,
    )
  } else if (event.key === '+' || event.key === '=') {
    square.value = resizeSquare(square.value, grow, width.value, height.value)
  } else if (event.key === '-' || event.key === '_') {
    square.value = resizeSquare(square.value, -grow, width.value, height.value)
  } else {
    return
  }
  event.preventDefault()
}

const percentLabel = computed(() => {
  const s = square.value
  return `Square of ${s.side} by ${s.side} pixels, ${Math.round((s.x / width.value) * 100)}% from the left, ${Math.round((s.y / height.value) * 100)}% from the top`
})

async function save() {
  if (!props.media || !props.person || saving.value) return
  saving.value = true
  failure.value = ''
  try {
    const portrait = await api.setPortrait(props.person.id, {
      media_id: props.media.id,
      crop: squareToBox(square.value, width.value, height.value),
    })
    emit('saved', portrait)
    show.value = false
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The portrait could not be saved')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <ModalCard
    v-model:show="show"
    title="Set as portrait"
    :subtitle="person ? `${person.name} · ${media?.title ?? ''}` : media?.title"
    size="medium"
    :busy="saving"
    :dirty="dirty"
  >
    <div class="fam-crop">
      <div class="fam-crop__frame">
        <div
          ref="stage"
          class="fam-crop__stage"
          :style="stageStyle"
          @pointermove="onPointerMove"
          @pointerup="onPointerUp"
          @pointercancel="onPointerUp"
        >
          <img v-if="src" :src="src" alt="" draggable="false" class="fam-crop__image">
          <div
            class="fam-crop__box"
            :style="boxStyle"
            tabindex="0"
            role="group"
            :aria-label="`${percentLabel}. Arrows move it, plus and minus resize it, Shift for bigger steps.`"
            @pointerdown="onPointerDown($event, 'move')"
            @pointermove="onPointerMove"
            @pointerup="onPointerUp"
            @keydown="onKey"
          >
            <span
              v-for="grip in ['nw', 'ne', 'sw', 'se'] as const"
              :key="grip"
              class="fam-crop__grip"
              :class="`fam-crop__grip--${grip}`"
              aria-hidden="true"
              @pointerdown="onPointerDown($event, grip)"
              @pointermove="onPointerMove"
              @pointerup="onPointerUp"
            />
          </div>
        </div>
      </div>
      <div class="fam-crop__previews" aria-label="Preview">
        <div class="fam-crop__preview">
          <span class="fam-crop__shot fam-crop__shot--round" :style="previewStyle(72)" />
          <span class="fam-crop__caption">Tree</span>
        </div>
        <div class="fam-crop__preview">
          <span class="fam-crop__shot" :style="previewStyle(96)" />
          <span class="fam-crop__caption">Page</span>
        </div>
      </div>
      <p class="fam-crop__hint">Drag the square or its corners. Keyboard: arrows, + and −.</p>
      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    </div>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <SoftButton :disabled="saving" @click="requestClose">Cancel</SoftButton>
        <ActionButton :loading="saving" :disabled="archive.active || !src" @click="save"
          >Save portrait</ActionButton
        >
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
.fam-crop {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-areas:
    'frame previews'
    'hint hint';
  gap: 14px;
  align-items: start;
}
.fam-crop__frame {
  grid-area: frame;
  display: flex;
  justify-content: center;
  min-width: 0;
  padding: 8px;
  border-radius: 10px;
  background: var(--color-surface-inset);
}
.fam-crop__stage {
  position: relative;
  touch-action: none;
  user-select: none;
}
.fam-crop__image {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: fill;
  pointer-events: none;
}
.fam-crop__box {
  position: absolute;
  box-shadow: 0 0 0 9999px rgba(10, 8, 6, 0.55);
  outline: 2px solid #fff;
  cursor: move;
  touch-action: none;
}
.fam-crop__box:focus-visible {
  outline: 3px solid var(--color-brand);
}
.fam-crop__grip {
  position: absolute;
  width: 18px;
  height: 18px;
  border: 2px solid #fff;
  border-radius: 4px;
  background: var(--color-brand);
}
.fam-crop__grip--nw {
  top: -9px;
  left: -9px;
  cursor: nwse-resize;
}
.fam-crop__grip--ne {
  top: -9px;
  right: -9px;
  cursor: nesw-resize;
}
.fam-crop__grip--sw {
  bottom: -9px;
  left: -9px;
  cursor: nesw-resize;
}
.fam-crop__grip--se {
  right: -9px;
  bottom: -9px;
  cursor: nwse-resize;
}
.fam-crop__previews {
  grid-area: previews;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
}
.fam-crop__preview {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}
.fam-crop__shot {
  display: block;
  border-radius: 10px;
  background-color: var(--color-surface-inset);
  background-repeat: no-repeat;
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.25);
}
.fam-crop__shot--round {
  border-radius: 50%;
}
.fam-crop__caption {
  font-size: 11.5px;
  color: var(--color-text-muted);
}
.fam-crop__hint {
  grid-area: hint;
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
@media (max-width: 560px) {
  .fam-crop {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas:
      'frame'
      'previews'
      'hint';
  }
  .fam-crop__previews {
    flex-direction: row;
    justify-content: center;
    gap: 24px;
  }
}
</style>
