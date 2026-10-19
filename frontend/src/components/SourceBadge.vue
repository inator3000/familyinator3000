<script setup lang="ts">
/** A source's number as the records cite it ("S1"); dashed for one not saved yet. */
defineProps<{ label: string; dashed?: boolean }>()
</script>

<template>
  <span class="fam-source-badge" :class="{ 'fam-source-badge--dashed': dashed }">{{ label }}</span>
</template>

<style scoped>
.fam-source-badge {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-width: 28px;
  height: 20px;
  padding: 0 5px;
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--color-text-strong);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 5px;
}
.fam-source-badge--dashed {
  color: var(--color-text-muted);
  background: transparent;
  border-style: dashed;
}
</style>
