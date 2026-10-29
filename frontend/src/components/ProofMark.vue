<script setup lang="ts">
import { NIcon } from 'naive-ui'
import { AlertCircle, CheckmarkCircle } from '@vicons/ionicons5'
import type { MarkState } from '../lib/proof'

/**
 * The one glyph per state, the same on every screen: confirmed is a filled green dot with a
 * check, no source a hollow ring, a conflict a coral "!", living PR4's plain neutral dot.
 * Shapes differ, not only colours. `label` makes it an image with that name; without it the
 * mark is decorative (the text next to it says the same).
 */
withDefaults(defineProps<{ state: MarkState; label?: string; size?: number }>(), {
  label: '',
  size: 12,
})
</script>

<template>
  <span
    class="fam-mark"
    :class="`fam-mark--${state}`"
    :style="{ '--fam-mark-size': `${size}px` }"
    :role="label ? 'img' : undefined"
    :aria-label="label || undefined"
    :aria-hidden="label ? undefined : 'true'"
    :title="label || undefined"
  >
    <n-icon
      aria-hidden="true"
      v-if="state === 'confirmed'"
      :component="CheckmarkCircle"
      :size="size"
    />
    <n-icon
      aria-hidden="true"
      v-else-if="state === 'conflicting'"
      :component="AlertCircle"
      :size="size"
    />
  </span>
</template>

<style scoped>
.fam-mark {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: var(--fam-mark-size);
  height: var(--fam-mark-size);
  line-height: 0;
}
.fam-mark--confirmed {
  color: var(--fam-confirmed);
}
.fam-mark--conflicting {
  color: var(--fam-conflict);
}
/* The ring and the living dot sit inside the same box as the icons, a little smaller, so a
   row of marks lines up. */
.fam-mark--unconfirmed::before,
.fam-mark--living::before {
  content: '';
  display: block;
  box-sizing: border-box;
  width: calc(var(--fam-mark-size) * 0.72);
  height: calc(var(--fam-mark-size) * 0.72);
  border-radius: 999px;
}
.fam-mark--unconfirmed::before {
  border: 1.5px solid var(--fam-unsourced);
}
.fam-mark--living::before {
  width: calc(var(--fam-mark-size) * 0.62);
  height: calc(var(--fam-mark-size) * 0.62);
  background: var(--fam-living);
}
</style>
