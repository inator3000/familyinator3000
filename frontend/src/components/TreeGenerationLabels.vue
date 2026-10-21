<script setup lang="ts">
import type { PlacedLabel } from '../lib/treeOverlays'

/**
 * Generation labels at the canvas's left edge (#42): small glass labels on the desktop, a
 * narrow strip of vertical text on a phone. Each sits on its row's centre; they stay at the
 * left edge while the tree pans sideways. They take no input, so a drag over them pans.
 */
const props = defineProps<{
  labels: PlacedLabel[]
  compact: boolean
  /** The free band on screen (under the toolbar, over the bottom card). */
  top: number
  bottom: number
}>()

/** A phone label's longest run along the edge: inside its row's room and the free band. */
function length(label: PlacedLabel): number {
  const room = Math.min(label.room - 8, 2 * (label.y - props.top), 2 * (props.bottom - label.y))
  return Math.max(24, Math.min(150, room))
}
</script>

<template>
  <div
    class="fam-gens"
    :class="{ 'fam-gens--compact': compact }"
    role="list"
    aria-label="Generations"
  >
    <span
      v-for="label in labels"
      :key="label.generation"
      role="listitem"
      class="fam-gens__label inator-glass"
      :class="{ 'fam-gens__label--focus': label.generation === 0 }"
      :style="{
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
  left: 12px;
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
}
.fam-gens__label--focus {
  color: var(--color-brand);
}
/* Phone: a narrow strip of vertical text read bottom to top, so cards keep their width. */
.fam-gens--compact .fam-gens__label {
  left: 4px;
  padding: 7px 3px;
  transform: translateY(-50%) rotate(180deg);
  writing-mode: vertical-rl;
  /* At most two lines, the second after a hyphen; a word with no room left ends in "…". */
  max-width: 30px;
  font-size: 10px;
  line-height: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  border-radius: 7px;
}
</style>
