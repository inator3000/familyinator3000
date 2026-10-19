<script setup lang="ts">
import { LEGEND } from '../lib/proof'
import ProofMark from './ProofMark.vue'

/** What the marks mean: confirmed, no source, conflict, living — one line, wrapping on phones. */
withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })
</script>

<template>
  <ul class="fam-legend" :class="{ 'fam-legend--compact': compact }" aria-label="Legend">
    <li v-for="item in LEGEND" :key="item.state" class="fam-legend__item">
      <ProofMark :state="item.state" :size="compact ? 11 : 12" />{{ item.label }}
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
.fam-legend--compact {
  gap: 4px 10px;
  font-size: 11px;
}
.fam-legend--compact .fam-legend__item {
  gap: 5px;
}
</style>
