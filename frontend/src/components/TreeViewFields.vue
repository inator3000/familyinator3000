<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import {
  Field,
  Select,
  useToast,
  FormStack,
  SegmentedPicker,
  ToggleField,
} from '@inator3000/ui-kit/v2'
import type { TreeMode, TreeSettings } from '../api/contracts'
import type { AvatarSize, CardField, CardStyle } from '../lib/treeCards'
import type { RelationLanguage } from '../lib/treePath'
import { MAX_GENERATIONS, TREE_MODES, useTreeSettingsStore } from '../stores/treeSettings'
import { useNameSettingsStore } from '../stores/nameSettings'

/** The tree's view settings: which relatives, how many generations, which way up, the
 * family-side colours, the minimap and the generation labels. A change applies at once and is saved as the member's default in this
 * archive. */
const props = withDefaults(
  defineProps<{
    /** Whether the member has a Home person in this archive; without one the hint offers to choose. */
    hasHome?: boolean
  }>(),
  { hasHome: true },
)
const settings = useTreeSettingsStore()
const nameSettings = useNameSettingsStore()
void nameSettings.ensure()
const message = useToast()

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
    get: (): string | number | null => settings[key] ?? ALL,
    set: (value: string | number | null) => {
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
const allCardToggles = CARD_TOGGLES.map((toggle) => ({
  ...toggle,
  model: cardField(toggle.field),
}))
// Settings → Names' «Patronymics» off: no patronymic line to switch on.
const cardToggles = computed(() =>
  allCardToggles.filter((toggle) => toggle.field !== 'patronymic' || nameSettings.patronymics),
)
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
/** The relation names only; each option is labelled in its own language. */
const LANGUAGE_OPTIONS: { value: RelationLanguage; label: string }[] = [
  { value: 'en', label: 'English' },
  { value: 'uk', label: 'Українська' },
]
const relationLanguage = computed({
  get: () => settings.relationLanguage,
  set: (value: RelationLanguage) => void save({ relation_language: value }),
})

/** In the order the generations are drawn. */
const limits = computed(() => {
  const up = { key: 'ancestors', label: 'Ancestors', model: ancestors }
  const down = { key: 'descendants', label: 'Descendants', model: descendants }
  return settings.newerOnTop ? [down, up] : [up, down]
})
</script>

<template>
  <!-- Three groups, as cheatinator's radar preferences: Relatives and Canvas on the left,
   Cards on the right once the window is wide enough; one column in that order on a phone. -->
  <div class="fam-tree-view">
    <div class="fam-tree-view__groups">
      <div class="fam-tree-view__group fam-tree-view__group--relatives fam-group-frame">
        <Field group label="Relatives">
          <p class="fam-tree-view__group-why">Who is on the tree and how many generations.</p>
          <FormStack>
            <Field group label="Which relatives">
              <SegmentedPicker
                v-model="mode"
                :options="options"
                aria-label="Which relatives"
                size="small"
                fit="content"
              />
              <p class="fam-tree-view__why" aria-live="polite">{{ explanation }}</p>
            </Field>
            <Field group label="Generations">
              <div class="fam-tree-view__limits">
                <Field v-for="item in limits" :key="item.key" :label="item.label">
                  <Select
                    v-model="item.model.value"
                    :options="generationOptions"
                    :aria-label="`Generations of ${item.label.toLowerCase()}`"
                  />
                </Field>
              </div>
            </Field>
            <ToggleField
              v-model="newerOnTop"
              label="Newer generations on top"
              on-description="children above, ancestors below."
              off-description="ancestors above, children below."
            />
          </FormStack>
        </Field>
      </div>
      <div class="fam-tree-view__group fam-tree-view__group--cards fam-group-frame">
        <Field group label="Cards">
          <p class="fam-tree-view__group-why">What each card shows.</p>
          <FormStack>
            <Field group label="On cards">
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
                Relation and distance are counted from the person in the centre.
                <RouterLink class="fam-tree-view__link" to="/">Choose your home person</RouterLink>
              </p>
            </Field>
            <Field group label="Relation names">
              <SegmentedPicker
                v-model="relationLanguage"
                :options="LANGUAGE_OPTIONS"
                aria-label="Relation names"
                size="small"
                fit="content"
              />
              <p class="fam-tree-view__why">
                On cards, in the panel and on the path. The rest of the app stays in English.
              </p>
            </Field>
            <Field group label="Photo size">
              <SegmentedPicker
                v-model="avatarSize"
                :options="AVATAR_OPTIONS"
                aria-label="Photo size"
                size="small"
                fit="content"
              />
            </Field>
            <Field group label="Card style">
              <SegmentedPicker
                v-model="cardStyle"
                :options="STYLE_OPTIONS"
                aria-label="Card style"
                size="small"
                fit="content"
              />
            </Field>
            <ToggleField
              v-model="familySides"
              label="Colour by family side"
              description="A stripe on each card: father’s side, mother’s side, and the partner’s."
            />
          </FormStack>
        </Field>
      </div>
      <div class="fam-tree-view__group fam-tree-view__group--canvas fam-group-frame">
        <Field group label="Canvas">
          <p class="fam-tree-view__group-why">Helpers drawn over the tree.</p>
          <FormStack>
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
          </FormStack>
        </Field>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* Two columns once the View window is 600 px or wider (its body less 2 × 18 px padding). */
.fam-tree-view {
  container-type: inline-size;
}
.fam-tree-view__groups {
  display: grid;
  gap: 14px;
  align-items: start;
}
@container (min-width: 564px) {
  .fam-tree-view__groups {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-areas:
      'relatives cards'
      'canvas cards';
  }
  .fam-tree-view__group--relatives {
    grid-area: relatives;
  }
  .fam-tree-view__group--cards {
    grid-area: cards;
  }
  .fam-tree-view__group--canvas {
    grid-area: canvas;
  }
}
/* A group is a light sub-card on the window's glass: its Field's legend is the title. */
.fam-tree-view__group {
  min-width: 0;
  padding: 12px 12px 14px;
}
.fam-tree-view__group > :deep(.ik-field--group > .ik-field__label) {
  padding-bottom: var(--ik-field-gap);
  color: var(--color-text-strong);
  font-size: var(--inator-font-body);
  font-weight: 750;
}
.fam-tree-view__group-why {
  margin: 0 0 4px;
  font-size: var(--inator-font-caption);
  line-height: 1.4;
  color: var(--color-text-muted);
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
