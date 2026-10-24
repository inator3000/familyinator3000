<script setup lang="ts">
import { computed } from 'vue'
import { GAP_KINDS, type GapKind } from '../lib/research'

/** Research mode's legend: how many drawn people have each group of research suggestions,
 * each count a filter. A chip lights only the people with that group; tapping it again goes
 * back to all of them. A group nobody drawn has is left out (the one in force stays). */
const props = defineProps<{
  counts: Record<GapKind, number>
  /** The chip in force; null: every gap. */
  active: GapKind | null
  compact?: boolean
}>()
const emit = defineEmits<{ pick: [kind: GapKind | null] }>()
const shown = computed(() =>
  GAP_KINDS.filter((item) => props.counts[item.kind] > 0 || props.active === item.kind),
)

function toggle(kind: GapKind) {
  emit('pick', props.active === kind ? null : kind)
}
</script>

<template>
  <div class="fam-research" :class="{ 'fam-research--compact': compact }">
    <div class="fam-research__title">Research suggestions</div>
    <div class="fam-research__chips" role="group" aria-label="Show only people with">
      <button
        v-for="item in shown"
        :key="item.kind"
        type="button"
        class="fam-research__chip"
        :aria-pressed="active === item.kind"
        @click="toggle(item.kind)"
      >
        <span>{{ item.label }}</span>
        <span class="fam-research__count">{{ counts[item.kind] }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.fam-research {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-width: 300px;
}
.fam-research__title {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--color-text-muted);
}
.fam-research__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.fam-research__chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 0 4px 0 10px;
  font: inherit;
  font-size: 12px;
  color: var(--color-text-strong);
  background: color-mix(in srgb, var(--color-surface-2) 70%, transparent);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-research__chip:hover {
  border-color: var(--color-brand);
}
.fam-research__chip[aria-pressed='true'] {
  color: var(--color-brand-fg);
  background: var(--color-accent);
  border-color: var(--color-accent);
}
.fam-research__count {
  min-width: 20px;
  padding: 0 6px;
  font-size: 11px;
  font-weight: 700;
  line-height: 20px;
  text-align: center;
  font-variant-numeric: tabular-nums;
  background: color-mix(in srgb, var(--color-text-strong) 10%, transparent);
  border-radius: 999px;
}
.fam-research--compact .fam-research__chip {
  min-height: 32px;
}
</style>
