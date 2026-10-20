<script setup lang="ts">
import { computed } from 'vue'
import { useMessage } from 'naive-ui'
import {
  FormField,
  FormSelect,
  type FormSelectValue,
  FormStack,
  SegmentedPicker,
  ToggleField,
} from '@inator/ui-kit'
import type { TreeMode, TreeSettings } from '../api/contracts'
import { MAX_GENERATIONS, TREE_MODES, useTreeSettingsStore } from '../stores/treeSettings'

/** The tree's view settings: which relatives, how many generations, which way up and the
 * family-side colours. A change applies at once and is saved as the member's default in this
 * archive. */
const settings = useTreeSettingsStore()
const message = useMessage()

const options = TREE_MODES.map(({ value, label }) => ({ value, label }))
const explanation = computed(
  () => TREE_MODES.find((mode) => mode.value === settings.mode)?.description ?? '',
)

async function save(patch: Partial<TreeSettings>) {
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

/** "All" (no limit) first, then 0 to 8 generations. */
const ALL = 'all'
const generationOptions = [
  { value: ALL, label: 'All' },
  ...Array.from({ length: MAX_GENERATIONS + 1 }, (_, n) => ({ value: n, label: String(n) })),
]
const limit = (key: 'ancestors' | 'descendants') =>
  computed({
    get: (): FormSelectValue => settings[key] ?? ALL,
    set: (value: FormSelectValue) => {
      const patch: Partial<TreeSettings> = {}
      patch[key] = typeof value === 'number' ? value : null
      void save(patch)
    },
  })
const ancestors = limit('ancestors')
const descendants = limit('descendants')
/** In the order the generations are drawn. */
const limits = computed(() => {
  const up = { key: 'ancestors', label: 'Ancestors', model: ancestors }
  const down = { key: 'descendants', label: 'Descendants', model: descendants }
  return settings.newerOnTop ? [down, up] : [up, down]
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
    <FormField surface group label="Generations">
      <div class="fam-tree-view__limits">
        <FormField v-for="item in limits" :key="item.key" :label="item.label">
          <FormSelect
            v-model:value="item.model.value"
            :options="generationOptions"
            :aria-label="`Generations of ${item.label.toLowerCase()}`"
          />
        </FormField>
      </div>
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
.fam-tree-view__limits {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
</style>
