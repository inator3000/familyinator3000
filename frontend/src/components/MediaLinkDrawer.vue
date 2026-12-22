<script setup lang="ts">
import {
  InlineNotice,
  Row,
  Modal,
  SearchInput,
  SegmentedPicker,
  useRecordSearch,
  requestFailureMessage,
} from '@inator3000/ui-kit/v2'
import { computed, ref, watch } from 'vue'
import { api } from '../api/client'
import type { MediaRecord, SourceRef } from '../api/contracts'
import Portrait from './Portrait.vue'
import RecordSearchNote from './RecordSearchNote.vue'
import SourceBadge from './SourceBadge.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

// "Link to…": show a media item with a person or a source. Events link from
// the event form, where the event is at hand.
const show = defineModel<boolean>('show', { required: true })
const props = defineProps<{ media: MediaRecord | null }>()
const emit = defineEmits<{ linked: [media: MediaRecord] }>()

type Kind = 'person' | 'source'
interface Found {
  id: string
  title: string
  sub: string
  portrait_url?: string | null
  source?: SourceRef
}

const kind = ref<Kind>('person')
const busy = ref(false)
const failure = ref('')
const options = [
  { value: 'person', label: 'Person' },
  { value: 'source', label: 'Source' },
]

const linked = computed(
  () =>
    new Set(
      (props.media?.links ?? [])
        .filter((link) => link.target.kind === kind.value)
        .map((link) => link.target.id),
    ),
)

async function ask(q: string | undefined, signal: AbortSignal): Promise<Found[]> {
  if (kind.value === 'person') {
    const page = await api.people({ q, limit: 12 }, { signal })
    return page.items.map((person) => ({
      id: person.id,
      title: person.display_name,
      sub: person.lifespan ?? '',
      portrait_url: person.portrait_url,
    }))
  }
  const page = await api.sources({ q, limit: 12 }, { signal })
  return page.items.map((source) => ({
    id: source.id,
    title: source.title,
    sub: source.date?.display ?? '',
    source,
  }))
}
const { query, status, items, error, retry } = useRecordSearch<Found>({
  active: show,
  restartOn: kind,
  search: (q, { signal }) => ask(q, signal),
  suggest: ({ signal }) => ask(undefined, signal),
})
const found = computed(() =>
  status.value === 'failed' || status.value === 'none' ? [] : items.value,
)
watch(show, (open) => {
  if (open) failure.value = ''
})

// The search is all this form holds: a link is made by picking, and a pick closes it.
const dirty = computed(() => !!query.value.trim())

async function pick(item: Found) {
  if (!props.media || busy.value || linked.value.has(item.id)) return
  busy.value = true
  failure.value = ''
  try {
    const media = await api.linkMedia(
      props.media.id,
      kind.value === 'person' ? { person_id: item.id } : { source_id: item.id },
    )
    emit('linked', media)
    show.value = false
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The link could not be added')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Modal
    v-model:show="show"
    title="Link to…"
    :subtitle="media?.title"
    size="narrow"
    :busy="busy"
    :dirty="dirty"
  >
    <div class="fam-link">
      <SegmentedPicker v-model="kind" :options="options" aria-label="Link to" size="small" />
      <SearchInput
        v-model="query"
        :placeholder="kind === 'person' ? 'Search people, any script' : 'Search sources'"
        :aria-label="kind === 'person' ? 'Search people' : 'Search sources'"
      />
      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      <div class="fam-rows">
        <Row
          v-for="item in found"
          :key="item.id"
          :disabled="archive.active || linked.has(item.id) || busy"
          @activate="pick(item)"
        >
          <template #leading>
            <Portrait v-if="kind === 'person'" :id="item.id" :url="item.portrait_url" :size="28" />
            <SourceBadge v-else-if="item.source" :source="item.source" :link="false" />
          </template>
          <div class="fam-row-title fam-ellipsis">{{ item.title }}</div>
          <div class="fam-row-sub">
            {{ linked.has(item.id) ? 'Already linked' : item.sub }}
          </div>
        </Row>
        <RecordSearchNote
          :status="status"
          :error="error"
          none="Nothing found."
          :shown="!!found.length"
          @retry="retry"
        />
      </div>
    </div>
  </Modal>
</template>

<style scoped>
.fam-link {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
</style>
