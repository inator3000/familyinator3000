<script setup lang="ts">
import { Icon, Field, Row, SearchInput, useRecordSearch } from '@inator3000/ui-kit/v2'
import { computed } from 'vue'
import { api } from '../api/client'
import type { PlaceSummary } from '../api/contracts'
import { placeWithin, placeTypeIcon, placeTypeLabel } from '../lib/places'
import RecordSearchNote from './RecordSearchNote.vue'

/**
 * Search the archive's places (any name of any era, any script) and pick one. The first
 * places by name show until something is typed; ``exclude`` keeps ids out (the place
 * itself).
 */
const props = withDefaults(
  defineProps<{
    label: string
    /** The search input's accessible name. */
    searchLabel?: string
    exclude?: string[]
    disabled?: boolean
    error?: string
    hint?: string
  }>(),
  { searchLabel: 'Search places', exclude: () => [], disabled: false, error: '', hint: '' },
)
const emit = defineEmits<{ pick: [place: PlaceSummary] }>()

// More than shown by what is left out, so excluding the place itself still leaves a full list.
const limit = () => 8 + props.exclude.length
const {
  query,
  status,
  items,
  error: searchError,
  retry,
} = useRecordSearch<PlaceSummary>({
  search: (q, { signal }) => api.places({ q, limit: limit() }, { signal }),
  suggest: ({ signal }) => api.places({ limit: limit() }, { signal }),
})
const results = computed(() =>
  status.value === 'failed' || status.value === 'none'
    ? []
    : items.value.filter((item) => !props.exclude.includes(item.id)),
)

function sub(place: PlaceSummary): string {
  const also = place.other_names.length ? `also ${place.other_names.join(', ')}` : ''
  return [placeWithin(place), also].filter(Boolean).join(' · ')
}
</script>

<template>
  <Field group :label="label" :hint="hint" :error="error">
    <SearchInput
      v-model="query"
      placeholder="Any name, any era: Poltava, Полтава"
      :aria-label="searchLabel"
      :disabled="disabled"
    />
    <div v-if="results.length" class="fam-place-pick__results">
      <Row
        v-for="item in results.slice(0, 8)"
        :key="item.id"
        :disabled="disabled"
        :aria-label="`${item.full_name}, ${placeTypeLabel(item.type)}`"
        @activate="emit('pick', item)"
      >
        <template #leading>
          <Icon class="fam-place-pick__icon" :size="16" aria-hidden="true"
            ><component :is="placeTypeIcon(item.type)" /></Icon
          >
        </template>
        <span class="fam-row-title">{{ item.name }}</span>
        <span v-if="sub(item)" class="fam-row-sub fam-ellipsis">{{ sub(item) }}</span>
      </Row>
    </div>
    <RecordSearchNote
      :status="status"
      :error="searchError"
      none="No place matches."
      :shown="!!results.length"
      @retry="retry"
    />
  </Field>
</template>

<style scoped>
.fam-place-pick__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-place-pick__icon {
  color: var(--color-brand);
}
</style>
