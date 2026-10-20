<script setup lang="ts">
import { computed } from 'vue'
import { useMessage } from 'naive-ui'
import { FormField, FormStack, SegmentedPicker, ToggleField } from '@inator/ui-kit'
import type { TreeMode } from '../api/contracts'
import { TREE_MODES, useTreeSettingsStore } from '../stores/treeSettings'

/** The tree's view settings: which relatives, which way up and the family-side colours. A change applies at once and
 * is saved as the member's default in this archive. */
const settings = useTreeSettingsStore()
const message = useMessage()

const options = TREE_MODES.map(({ value, label }) => ({ value, label }))
const explanation = computed(
  () => TREE_MODES.find((mode) => mode.value === settings.mode)?.description ?? '',
)

async function save(patch: { mode?: TreeMode; newer_on_top?: boolean; family_sides?: boolean }) {
  if (!(await settings.update(patch))) message.error('Couldn’t save the tree view. Try again.')
}

const mode = computed({
  get: () => settings.mode,
  set: (value: TreeMode) => void save({ mode: value }),
})
const newerOnTop = computed({
  get: () => settings.newerOnTop,
  set: (value: boolean) => void save({ newer_on_top: value }),
})
const familySides = computed({
  get: () => settings.familySides,
  set: (value: boolean) => void save({ family_sides: value }),
})
</script>

<template>
  <FormStack>
    <FormField surface group label="Which relatives">
      <SegmentedPicker
        v-model="mode"
        :options="options"
        aria-label="Which relatives"
        size="small"
        fit="content"
      />
      <p class="fam-tree-view__why" aria-live="polite">{{ explanation }}</p>
    </FormField>
    <ToggleField
      v-model="newerOnTop"
      label="Newer generations on top"
      description="Children above, ancestors below. Off: ancestors on top."
    />
    <ToggleField
      v-model="familySides"
      label="Colour by family side"
      description="A stripe on each card: father’s side, mother’s side, and the partner’s."
    />
  </FormStack>
</template>

<style scoped>
.fam-tree-view__why {
  margin: 0;
  font-size: var(--inator-font-caption);
  line-height: 1.4;
  color: var(--color-text-muted);
}
</style>
