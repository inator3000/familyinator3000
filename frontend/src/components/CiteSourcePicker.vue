<script setup lang="ts">
import {
  Icon,
  Field,
  Row,
  SearchInput,
  Button,
  useRecordSearch,
  icons,
} from '@inator3000/ui-kit/v2'
import { computed } from 'vue'
import { api } from '../api/client'
import type { SourceSummary } from '../api/contracts'
import { type CitedSource, sourceWhere } from '../lib/citations'
import { emptySourceDraft } from '../lib/sources'
import RecordSearchNote from './RecordSearchNote.vue'
import SourceBadge from './SourceBadge.vue'

/**
 * "Cite a source": the sources cited last until something is typed, then the archive's
 * search (title, author, call number, archive); or a new source made with the citation.
 */
defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{ pick: [source: CitedSource]; cancel: [] }>()

const { query, status, items, error, retry } = useRecordSearch<SourceSummary>({
  search: (q, { signal }) => api.sources({ q, limit: 8 }, { signal }),
  suggest: ({ signal }) => api.sources({ sort: 'recently_cited', limit: 5 }, { signal }),
})
const results = computed(() =>
  status.value === 'failed' || status.value === 'none' ? [] : items.value,
)

function pick(source: SourceSummary) {
  emit('pick', { mode: 'existing', ref: source })
}
function create() {
  emit('pick', { mode: 'new', draft: { ...emptySourceDraft(), title: query.value.trim() } })
}
</script>

<template>
  <Field group label="Cite a source" class="fam-cite-pick">
    <SearchInput
      v-model="query"
      placeholder="Title, author, call number, archive"
      aria-label="Search sources"
      :disabled="disabled"
    />
    <p v-if="!query.trim() && results.length" class="fam-cite-pick__muted">Cited lately</p>
    <div v-if="results.length" class="fam-cite-pick__results">
      <Row v-for="item in results" :key="item.id" :disabled="disabled" @activate="pick(item)">
        <template #leading><SourceBadge :label="item.label" /></template>
        <span class="fam-row-title fam-cite-pick__title">{{ item.title }}</span>
        <span v-if="sourceWhere(item)" class="fam-row-sub fam-ellipsis">{{
          sourceWhere(item)
        }}</span>
      </Row>
    </div>
    <RecordSearchNote
      :status="status"
      :error="error"
      none="No source matches; add it as a new one."
      :shown="!!results.length"
      @retry="retry"
    />
    <div class="fam-cite-pick__actions">
      <Button variant="soft" size="small" :disabled="disabled" @click="create">
        <template #icon
          ><Icon aria-hidden="true"><component :is="icons.add" /></Icon></template
        >New source
      </Button>
      <Button size="small" variant="quiet" :disabled="disabled" @click="emit('cancel')"
        >Cancel</Button
      >
    </div>
  </Field>
</template>

<style scoped>
.fam-cite-pick__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-cite-pick__title {
  display: -webkit-box;
  overflow: hidden;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}
.fam-cite-pick__muted {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-cite-pick__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
</style>
