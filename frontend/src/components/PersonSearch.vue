<script setup lang="ts">
import { computed } from 'vue'
import { Row, SearchInput, useRecordSearch } from '@inator3000/ui-kit/v2'
import { api } from '../api/client'
import type { PersonSummary } from '../api/contracts'
import Portrait from './Portrait.vue'
import RecordSearchNote from './RecordSearchNote.vue'

/**
 * Find a person of the archive by name, in any script, and pick them: the relative to link, a
 * witness, the record to merge into. It says «nobody» only when the server has said so, so a
 * slow or failed search does not send anyone off to add the same person twice.
 */
const SHOWN = 8
const props = withDefaults(
  defineProps<{
    /** The box's accessible name. */
    label: string
    placeholder?: string
    /** People who cannot be picked here: they are in already. */
    exclude?: readonly (string | null | undefined)[]
    /** The one picked, marked in the rows. */
    picked?: string | null
    disabled?: boolean
    /** The words for a name nobody has. */
    none?: string
    /** Offer the people edited last until something is typed. */
    recent?: boolean
  }>(),
  {
    placeholder: 'Search by name, any script',
    exclude: () => [],
    picked: null,
    disabled: false,
    none: 'Nobody by that name yet.',
    recent: false,
  },
)
/** What is typed; the form around keeps it, since closing would lose it. */
const query = defineModel<string>('query', { required: true })
const emit = defineEmits<{ pick: [person: PersonSummary] }>()

// As many more as may be left out, so the list is still full.
const limit = () => Math.min(SHOWN + props.exclude.length, 50)
const { status, items, error, retry } = useRecordSearch<PersonSummary>({
  query,
  search: (q, { signal }) => api.people({ q, limit: limit() }, { signal }),
  suggest: props.recent
    ? ({ signal }) => api.people({ sort: 'updated', limit: limit() }, { signal })
    : undefined,
})
const found = computed(() => items.value.filter((one) => !props.exclude.includes(one.id)))
const rows = computed(() =>
  status.value === 'failed' || status.value === 'none' ? [] : found.value.slice(0, SHOWN),
)
</script>

<template>
  <div class="fam-person-search">
    <SearchInput
      v-model="query"
      :placeholder="placeholder"
      :aria-label="label"
      :disabled="disabled"
    />
    <slot />
    <div v-if="rows.length" class="fam-person-search__results">
      <Row
        v-for="person in rows"
        :key="person.id"
        :class="{ 'fam-person-search__picked': picked === person.id }"
        :aria-label="[person.display_name, person.lifespan].filter(Boolean).join(', ')"
        :disabled="disabled"
        @activate="emit('pick', person)"
      >
        <template #leading
          ><Portrait :id="person.id" :url="person.portrait_url" :size="28" /></template
        >
        <span class="fam-row-title fam-ellipsis">{{ person.display_name }}</span>
        <span class="fam-row-sub fam-ellipsis">{{ person.lifespan }}</span>
      </Row>
    </div>
    <p v-else-if="status === 'found'" class="fam-person-search__note" role="status">
      Everyone by that name is here already.
    </p>
    <RecordSearchNote
      :status="status"
      :error="error"
      :none="none"
      :shown="!!rows.length"
      @retry="retry"
    />
  </div>
</template>

<style scoped>
.fam-person-search__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-person-search__picked {
  background: var(--color-brand-soft);
}
.fam-person-search__note {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
</style>
