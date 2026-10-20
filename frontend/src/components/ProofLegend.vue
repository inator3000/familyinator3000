<script setup lang="ts">
import { LEGEND } from '../lib/proof'
import ProofMark from './ProofMark.vue'

/** What the marks mean: confirmed, no source, conflict, living — one line, wrapping on phones.
 * With `lines`, the tree's dotted lines too: families joined by marriage, adoption, step or
 * foster links, not by blood. */
withDefaults(defineProps<{ compact?: boolean; lines?: boolean }>(), {
  compact: false,
  lines: false,
})
</script>

<template>
  <ul class="fam-legend" :class="{ 'fam-legend--compact': compact }" aria-label="Legend">
    <li v-for="item in LEGEND" :key="item.state" class="fam-legend__item">
      <ProofMark :state="item.state" :size="compact ? 11 : 12" />{{ item.label }}
    </li>
    <li v-if="lines" class="fam-legend__item">
      <svg class="fam-legend__line" width="20" height="6" viewBox="0 0 20 6" aria-hidden="true">
        <path d="M2 3H18" stroke-dasharray="0 4" stroke-linecap="round" />
      </svg>
      Non-blood
    </li>
  </ul>
</template>

<style scoped>
.fam-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin: 0;
  padding: 0;
  font-size: 12px;
  color: var(--color-text-muted);
  list-style: none;
}
.fam-legend__item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
.fam-legend__line {
  fill: none;
  stroke: color-mix(in srgb, var(--color-brand) 65%, transparent);
  stroke-width: 2;
}
.fam-legend--compact {
  gap: 4px 10px;
  font-size: 11px;
}
.fam-legend--compact .fam-legend__item {
  gap: 5px;
}
</style>
