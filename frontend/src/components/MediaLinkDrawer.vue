<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  InlineNotice,
  InteractiveRow,
  ModalCard,
  SearchInput,
  SegmentedPicker,
  useRequestGate,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { MediaRecord, SourceRef } from '../api/contracts'
import Portrait from './Portrait.vue'
import SourceBadge from './SourceBadge.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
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
const query = ref('')
const found = ref<Found[]>([])
const busy = ref(false)
const failure = ref('')
const gate = useRequestGate({ abortable: true })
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

async function search() {
  const request = gate.start()
  const text = query.value.trim() || undefined
  try {
    if (kind.value === 'person') {
      const page = await api.people({ q: text, limit: 12 }, { signal: request.signal })
      if (!request.isCurrent()) return
      found.value = page.items.map((person) => ({
        id: person.id,
        title: person.display_name,
        sub: person.lifespan ?? '',
        portrait_url: person.portrait_url,
      }))
    } else {
      const page = await api.sources({ q: text, limit: 12 }, { signal: request.signal })
      if (!request.isCurrent()) return
      found.value = page.items.map((source) => ({
        id: source.id,
        title: source.title,
        sub: source.date?.display ?? '',
        source,
      }))
    }
  } catch {
    if (request.isCurrent()) found.value = []
  }
}

let timer: ReturnType<typeof setTimeout> | undefined
watch(query, () => {
  clearTimeout(timer)
  gate.invalidate()
  timer = setTimeout(() => void search(), 200)
})
watch(kind, () => {
  found.value = []
  void search()
})
watch(show, (open) => {
  if (!open) return
  query.value = ''
  failure.value = ''
  void search()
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
  <ModalCard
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
        <InteractiveRow
          v-for="(item, index) in found"
          :key="item.id"
          :last="index === found.length - 1"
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
        </InteractiveRow>
        <p v-if="!found.length" class="fam-link__none">Nothing found.</p>
      </div>
    </div>
  </ModalCard>
</template>

<style scoped>
.fam-link {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.fam-link__none {
  margin: 8px 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
</style>
