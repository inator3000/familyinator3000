<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { type SourceRef, sourceBadgeLabel } from '../lib/proof'

/**
 * The "S1" pill. With a source it opens `/sources/:id` (named after the source's title for
 * screen readers); `link: false` keeps it a plain pill inside a row that is a link itself.
 * A bare `label` is a plain pill (`dashed` for a source not saved yet); with neither it is the
 * empty "—" pill.
 */
withDefaults(
  defineProps<{ source?: SourceRef | null; link?: boolean; label?: string; dashed?: boolean }>(),
  { source: null, link: true, label: '', dashed: false },
)
</script>

<template>
  <RouterLink
    v-if="source && link"
    class="fam-source-badge fam-source-badge--link"
    :to="`/sources/${source.id}`"
    :aria-label="sourceBadgeLabel(source)"
    :title="source.title"
    @click.stop
    >{{
      source.label
    }}</RouterLink
  >
  <span v-else-if="source" class="fam-source-badge" :title="source.title">{{ source.label }}</span>
  <span v-else-if="label" class="fam-source-badge" :class="{ 'fam-source-badge--empty': dashed }">{{
    label
  }}</span>
  <span v-else class="fam-source-badge fam-source-badge--empty" role="img" aria-label="No source"
    >—</span
  >
</template>

<style scoped>
.fam-source-badge {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  min-width: 26px;
  height: 20px;
  padding: 0 5px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  color: var(--color-text);
  font-variant-numeric: tabular-nums;
  text-decoration: none;
  white-space: nowrap;
  background: var(--color-surface-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 5px;
}
.fam-source-badge--link:hover,
.fam-source-badge--link:focus-visible {
  color: var(--color-text-strong);
  border-color: var(--color-brand);
}
.fam-source-badge--link:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: 1px;
}
.fam-source-badge--empty {
  color: var(--color-text-dim);
  background: transparent;
  border-style: dashed;
}
</style>
