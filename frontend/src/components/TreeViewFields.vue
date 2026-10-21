<script setup lang="ts">
import { computed } from 'vue'
import { NIcon, useMessage } from 'naive-ui'
import { DownloadOutline } from '@vicons/ionicons5'
import { RouterLink } from 'vue-router'
import {
  FormField,
  FormSelect,
  type FormSelectValue,
  FormStack,
  SegmentedPicker,
  SoftButton,
  ToggleField,
} from '@inator/ui-kit'
import type { TreeMode, TreeSettings } from '../api/contracts'
import type { AvatarSize, CardField, CardStyle } from '../lib/treeCards'
import { MAX_GENERATIONS, TREE_MODES, useTreeSettingsStore } from '../stores/treeSettings'

/** The tree's view settings: which relatives, how many generations, which way up, the
 * family-side colours, the minimap and the generation labels. A change applies at once and is saved as the member's default in this
 * archive. */
const props = withDefaults(
  defineProps<{
    /** Whether the member has a Home person in this archive: relations are counted from them. */
    hasHome?: boolean
  }>(),
  { hasHome: true },
)
const settings = useTreeSettingsStore()
/** "Export image" at the bottom: the page opens the export dialog (#44). */
const emit = defineEmits<{ export: [] }>()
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
const minimap = computed({
  get: () => settings.minimap,
  set: (value: boolean) => void save({ minimap: value }),
})
const generationLabels = computed({
  get: () => settings.generationLabels,
  set: (value: boolean) => void save({ generation_labels: value }),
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
/** Cards: the lines a card can add, its photo size and style. */
const CARD_TOGGLES: { field: CardField; label: string }[] = [
  { field: 'patronymic', label: 'Patronymic' },
  { field: 'age', label: 'Age' },
  { field: 'city', label: 'City' },
  { field: 'relation', label: 'Relation' },
  { field: 'distance', label: 'Distance' },
]
const cardField = (field: CardField) =>
  computed({
    get: () => settings.cardFields.includes(field),
    set: (on: boolean) => {
      const others = settings.cardFields.filter((f) => f !== field)
      void save({ card_fields: on ? [...others, field] : others })
    },
  })
const cardToggles = CARD_TOGGLES.map((toggle) => ({ ...toggle, model: cardField(toggle.field) }))
const AVATAR_OPTIONS: { value: AvatarSize; label: string }[] = [
  { value: 'small', label: 'Small' },
  { value: 'medium', label: 'Medium' },
  { value: 'large', label: 'Large' },
]
const STYLE_OPTIONS: { value: CardStyle; label: string }[] = [
  { value: 'side', label: 'Photo left' },
  { value: 'top', label: 'Photo on top' },
]
const avatarSize = computed({
  get: () => settings.avatarSize,
  set: (value: AvatarSize) => void save({ avatar_size: value }),
})
const cardStyle = computed({
  get: () => settings.cardStyle,
  set: (value: CardStyle) => void save({ card_style: value }),
})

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
    <FormField surface group label="On cards">
      <div class="fam-tree-view__toggles">
        <ToggleField
          v-for="toggle in cardToggles"
          :key="toggle.field"
          v-model="toggle.model.value"
          :label="toggle.label"
          size="small"
        />
      </div>
      <p v-if="!props.hasHome" class="fam-tree-view__why">
        Relation and distance are counted from your home person.
        <RouterLink class="fam-tree-view__link" to="/">Choose your home person</RouterLink>
      </p>
    </FormField>
    <FormField surface group label="Photo size">
      <SegmentedPicker
        v-model="avatarSize"
        :options="AVATAR_OPTIONS"
        aria-label="Photo size"
        size="small"
        fit="content"
      />
    </FormField>
    <FormField surface group label="Card style">
      <SegmentedPicker
        v-model="cardStyle"
        :options="STYLE_OPTIONS"
        aria-label="Card style"
        size="small"
        fit="content"
      />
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
    <ToggleField
      v-model="minimap"
      label="Minimap"
      description="The whole tree in a corner when it doesn’t fit the screen. Phones show it while you pan."
    />
    <ToggleField
      v-model="generationLabels"
      label="Generation labels"
      description="Parents, Grandparents, Children… at the left edge, counted from the focus."
    />
    <SoftButton class="fam-tree-view__export" @click="emit('export')">
      <template #icon><n-icon :component="DownloadOutline" /></template>
      Export image
    </SoftButton>
  </FormStack>
</template>

<style scoped>
.fam-tree-view__export {
  justify-self: start;
}
.fam-tree-view__why {
  margin: 0;
  font-size: var(--inator-font-caption);
  line-height: 1.4;
  color: var(--color-text-muted);
}
.fam-tree-view__link {
  color: var(--color-brand);
}
.fam-tree-view__toggles {
  display: grid;
  gap: 4px;
}
.fam-tree-view__limits {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
</style>
