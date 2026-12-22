<script setup lang="ts">
import { computed } from 'vue'
import {
  Button,
  CardContent,
  CardRows,
  Row,
  SearchInput,
  useRecordSearch,
} from '@inator3000/ui-kit/v2'
import { api } from '../api/client'
import type { PersonSummary } from '../api/contracts'
import Portrait from './Portrait.vue'
import RecordSearchNote from './RecordSearchNote.vue'

/**
 * «Who here is you?»: the living people of the archive, found by name. The last edited of them
 * show until something is typed. Nobody who has died is offered.
 */
defineProps<{
  /** The person being set, or null. */
  choosing: string | null
}>()
const emit = defineEmits<{ choose: [person: PersonSummary] }>()

const { query, status, items, error, retry } = useRecordSearch<PersonSummary>({
  search: (q, { signal }) => api.people({ q, living: true, limit: 8 }, { signal }),
  suggest: ({ signal }) => api.people({ living: true, sort: 'updated', limit: 5 }, { signal }),
})
// The rows of a name typed before are not the answer to this one.
const rows = computed(() =>
  status.value === 'none' || status.value === 'failed' ? [] : items.value,
)
</script>

<template>
  <CardContent>
    <SearchInput
      v-model="query"
      placeholder="Search by name, any script"
      aria-label="Search for yourself"
    />
    <RecordSearchNote
      :status="status"
      :error="error"
      none="Nobody living by that name."
      :shown="!!rows.length"
      @retry="retry"
    />
  </CardContent>
  <CardRows v-if="rows.length">
    <Row v-for="person in rows" :key="person.id" :interactive="false">
      <template #leading
        ><Portrait :id="person.id" :url="person.portrait_url" :size="30" /></template
      >
      <span class="fam-row-title fam-ellipsis">{{ person.display_name }}</span>
      <span class="fam-row-sub fam-ellipsis fam-years">{{ person.lifespan }}</span>
      <template #trailing>
        <Button
          size="small"
          :loading="choosing === person.id"
          :disabled="choosing !== null && choosing !== person.id"
          @click="emit('choose', person)"
          >This is me</Button
        >
      </template>
    </Row>
  </CardRows>
</template>
