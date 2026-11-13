<script setup lang="ts">
import { Button, Icon } from '@inator/ui-kit/v2'
import { GitNetworkOutline, OpenOutline } from '@vicons/ionicons5'
import { RouterLink } from 'vue-router'
import type { PathStep } from '../lib/treePath'

type Named = { id: string; name: string; full: string; drawn: boolean }

/** The chain of people between two, in the person panel: each name selects that person on the
 * tree, or opens the person page of someone the tree does not draw. A couple the chain turns at
 * is one step with both names. */
defineProps<{
  /** "Path from you", "Path from Ivan". */
  title: string
  /** Null while the path loads. */
  steps: (Omit<PathStep, 'partners'> & { drawn: boolean; partners?: Named[] })[] | null
  failed?: boolean
  /** The person panel's person, marked in the chain. */
  current?: string | null
  /** How many people of the chain the tree does not draw. */
  missing: number
  /** Whether refocusing on the chain's top person may draw it; false once it is the focus. */
  canRefocus: boolean
  /** A line under the chain (the desktop's shift+click). */
  hint?: string
}>()
const emit = defineEmits<{
  select: [personId: string]
  showOnTree: []
}>()
</script>

<template>
  <section class="fam-path" :aria-label="title">
    <div class="fam-path__title">{{ title }}</div>
    <p v-if="failed" class="fam-path__note">The path could not be loaded.</p>
    <p v-else-if="!steps" class="fam-path__note">Finding the path…</p>
    <ol v-else-if="steps.length" class="fam-path__chain">
      <li v-for="(step, index) in steps" :key="step.id" class="fam-path__step">
        <span v-if="index" class="fam-path__arrow" aria-hidden="true">→</span>
        <template v-for="(who, at) in [step, ...(step.partners ?? [])]" :key="who.id">
          <span v-if="at" class="fam-path__and"> &amp; </span>
          <button
            v-if="who.drawn"
            type="button"
            class="fam-path__name"
            :class="{ 'fam-path__name--current': who.id === current }"
            :aria-current="who.id === current ? 'true' : undefined"
            :title="who.full"
            @click="emit('select', who.id)"
            >{{
              who.name
            }}</button
          >
          <RouterLink
            v-else
            class="fam-path__name fam-path__name--away"
            :to="`/people/${who.id}`"
            :title="`${who.full}: not on this tree view; opens their page`"
            >{{ who.name
            }}<Icon aria-hidden="true" :size="11"><component :is="OpenOutline" /></Icon></RouterLink
          >
        </template>
        <span v-if="step.role" class="fam-path__role"> ({{ step.role }})</span>
      </li>
    </ol>
    <div v-if="steps && missing" class="fam-path__away">
      <span class="fam-path__note">{{
        canRefocus
          ? `${missing === 1 ? '1 person' : `${missing} people`} on this path ${missing === 1 ? 'is' : 'are'} not on the tree view.`
          : 'Part of the path is outside this view.'
      }}</span>
      <Button variant="soft" v-if="canRefocus" size="small" @click="emit('showOnTree')">
        <template #icon
          ><Icon aria-hidden="true"><component :is="GitNetworkOutline" /></Icon></template
        >Show on tree
      </Button>
    </div>
    <p v-if="hint" class="fam-path__hint">{{ hint }}</p>
  </section>
</template>

<style scoped>
.fam-path {
  margin-top: 10px;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--color-brand) 40%, transparent);
  border-radius: 10px;
  background: color-mix(in srgb, var(--color-brand) 7%, transparent);
}
.fam-path__title {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--color-text-muted);
}
.fam-path__chain {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 0;
  margin: 4px 0 0;
  padding: 0;
  list-style: none;
  font-size: 12.5px;
  line-height: 1.45;
}
.fam-path__step {
  display: inline;
}
.fam-path__arrow {
  margin: 0 5px;
  color: var(--color-text-dim);
}
.fam-path__name {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 0;
  font: inherit;
  font-weight: 600;
  color: var(--color-text-strong);
  background: none;
  border: 0;
  border-radius: 4px;
  cursor: pointer;
  text-decoration: none;
}
.fam-path__name:hover,
.fam-path__name:focus-visible {
  color: var(--color-brand);
}
.fam-path__name--current {
  color: var(--color-brand);
}
.fam-path__name--away {
  font-weight: 500;
  color: var(--color-text-muted);
  text-decoration: underline dotted;
  text-underline-offset: 3px;
}
.fam-path__and {
  white-space: pre;
  color: var(--color-text-muted);
}
.fam-path__role {
  white-space: pre;
  color: var(--color-text-muted);
}
.fam-path__away {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  margin-top: 6px;
}
.fam-path__note {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--color-text-dim);
}
.fam-path__hint {
  margin: 6px 0 0;
  font-size: 11.5px;
  color: var(--color-text-dim);
}
.fam-path__away .fam-path__note {
  margin: 0;
}
</style>
