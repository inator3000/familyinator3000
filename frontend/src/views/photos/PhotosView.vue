<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Button,
  Icon,
  Select,
  ComboBox,
  CardContent,
  requestFailureMessage,
  AutoLoadMore,
  EmptyState,
  FilterField,
  FilterToolbar,
  firstQueryValue,
  Loading,
  Card,
  PageHeader,
  PageShell,
  PageAction,
  SelectChip,
  useCursorPager,
  LoadFailure,
  icons,
} from '@inator3000/ui-kit/v2'
import { api } from '../../api/client'
import type { MediaKind, MediaRecord, MediaSort, MediaSummary } from '../../api/contracts'
import MediaTile from '../../components/MediaTile.vue'
import MediaViewer from '../../components/MediaViewer.vue'
import UploadDrawer from '../../components/UploadDrawer.vue'
import { count } from '../../lib/people'
import { decadeRange, KIND_LABELS, mediaCaption } from '../../lib/media'
import { useAuthStore } from '../../stores/auth'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

const route = useRoute()
const auth = useAuthStore()
const router = useRouter()

const KINDS: readonly string[] = ['photo', 'scan', 'document']
const SORTS: readonly string[] = ['date', 'recent']
const DECADES = Array.from({ length: 21 }, (_, index) => 1820 + index * 10)
const pick = <T extends string>(
  value: string | null | undefined,
  allowed: readonly string[],
  fallback: T,
): T => (value && allowed.includes(value) ? (value as T) : fallback)
const uuid = (value: string | null | undefined) =>
  value && /^[0-9a-f-]{36}$/i.test(value) ? value : ''

// Search, filters and sort live in the address, so back / forward and links
// (a person's "All in Photos") keep them.
const fromAddress = () => {
  const decade = Number(firstQueryValue(route.query.decade))
  return {
    q: firstQueryValue(route.query.q) ?? '',
    kind: pick<'' | MediaKind>(firstQueryValue(route.query.kind), KINDS, ''),
    person: uuid(firstQueryValue(route.query.person)),
    place: uuid(firstQueryValue(route.query.place)),
    decade: DECADES.includes(decade) ? decade : null,
    unlinked: firstQueryValue(route.query.unlinked) === '1',
    sort: pick<MediaSort>(firstQueryValue(route.query.sort), SORTS, 'date'),
  }
}
const initial = fromAddress()
const query = ref(initial.q)
const kind = ref(initial.kind)
const person = ref(initial.person)
const place = ref(initial.place)
const decade = ref<number | null>(initial.decade)
const unlinked = ref(initial.unlinked)
const sort = ref(initial.sort)
const filtersOpen = ref(false)
const uploading = ref(false)
const open = ref<number | null>(null)

const kindOptions = [
  { value: '', label: 'Photos, scans and documents' },
  ...(['photo', 'scan', 'document'] as MediaKind[]).map((value) => ({
    value,
    label: `${KIND_LABELS[value]}s`,
  })),
]
const sortOptions: { value: MediaSort; label: string }[] = [
  { value: 'date', label: 'By date' },
  { value: 'recent', label: 'Recently added' },
]
const decadeOptions = [
  { value: '', label: 'Any time' },
  ...DECADES.map((value) => ({ value: String(value), label: `${value}s` })),
]
const linkedOptions = [
  { value: '', label: 'Linked or not' },
  { value: 'unlinked', label: 'Not linked to anyone' },
]
// n-select takes string values: the decade and the links filter as text.
const decadeText = computed({
  get: () => (decade.value === null ? '' : String(decade.value)),
  set: (value: string) => (decade.value = value ? Number(value) : null),
})
const linkedText = computed({
  get: () => (unlinked.value ? 'unlinked' : ''),
  set: (value: string) => (unlinked.value = value === 'unlinked'),
})

// The person and place pickers search as they are typed into; the chosen one
// keeps its label when the address brings only its id.
const personOptions = ref<{ value: string; label: string }[]>([])
const placeOptions = ref<{ value: string; label: string }[]>([])
async function searchPeople(text: string) {
  try {
    const page = await api.people({ q: text.trim() || undefined, limit: 12 })
    personOptions.value = keep(
      personOptions.value,
      person.value,
      page.items.map((item) => ({
        value: item.id,
        label: item.display_name,
      })),
    )
  } catch {
    // The picker keeps its options.
  }
}
async function searchPlaces(text: string) {
  try {
    const page = await api.places({ q: text.trim() || undefined, limit: 12 })
    placeOptions.value = keep(
      placeOptions.value,
      place.value,
      page.items.map((item) => ({
        value: item.id,
        label: item.name,
      })),
    )
  } catch {
    // The picker keeps its options.
  }
}
function keep(
  old: { value: string; label: string }[],
  chosen: string,
  found: { value: string; label: string }[],
) {
  const current = old.find((option) => option.value === chosen)
  return current && !found.some((option) => option.value === chosen) ? [current, ...found] : found
}
async function labelChosen() {
  if (person.value && !personOptions.value.some((o) => o.value === person.value)) {
    try {
      const found = await api.person(person.value)
      personOptions.value = [{ value: found.id, label: found.display_name }, ...personOptions.value]
    } catch {
      person.value = ''
    }
  }
  if (place.value && !placeOptions.value.some((o) => o.value === place.value)) {
    try {
      const found = await api.place(place.value)
      placeOptions.value = [{ value: found.id, label: found.name }, ...placeOptions.value]
    } catch {
      place.value = ''
    }
  }
}

const activeFilters = computed(
  () =>
    [kind.value, person.value, place.value, decade.value !== null, unlinked.value].filter(Boolean)
      .length,
)
const filtered = computed(() => !!query.value.trim() || activeFilters.value > 0)

const pager = useCursorPager<MediaSummary>({
  fetchPage: (cursor, { signal }) =>
    api.media(
      {
        q: query.value.trim() || undefined,
        kind: kind.value || undefined,
        person_id: person.value || undefined,
        place_id: place.value || undefined,
        ...(decade.value !== null ? decadeRange(decade.value) : {}),
        unlinked: unlinked.value || undefined,
        sort: sort.value,
        limit: 48,
        cursor: cursor ?? undefined,
      },
      { signal },
    ),
  errorMessage: (error, phase) =>
    requestFailureMessage(
      error,
      phase === 'reset' ? 'Photos could not be loaded' : 'More photos could not be loaded',
    ),
})
const { loading, loadError, total } = pager
// What the viewer changed or deleted since the page loaded, over the pager's rows.
const edits = ref(new Map<string, MediaSummary>())
const removed = ref(new Set<string>())
const items = computed(() =>
  pager.items.value
    .filter((item) => !removed.value.has(item.id))
    .map((item) => edits.value.get(item.id) ?? item),
)
/** No photo in the archive: the empty page has the one «Upload», the header none. */
const empty = computed(
  () => !items.value.length && !loading.value && !loadError.value && !filtered.value,
)
const ids = computed(() => items.value.map((item) => item.id))
/** A fresh first page: the server's answer replaces every local change. */
async function refresh() {
  const result = await pager.reset()
  if (result.status === 'applied') {
    edits.value = new Map()
    removed.value = new Set()
  }
}

function reload() {
  void router.replace({
    query: {
      q: query.value.trim() || undefined,
      kind: kind.value || undefined,
      person: person.value || undefined,
      place: place.value || undefined,
      decade: decade.value ?? undefined,
      unlinked: unlinked.value ? '1' : undefined,
      sort: sort.value === 'date' ? undefined : sort.value,
    },
  })
  void refresh()
}

let searchTimer: ReturnType<typeof setTimeout> | undefined
// Gone with the page: a search still waiting would write its words into the next page's address.
onBeforeUnmount(() => clearTimeout(searchTimer))
watch(query, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(reload, 250)
})
watch([kind, person, place, decade, unlinked, sort], reload)
watch(
  () => route.query,
  () => {
    const next = fromAddress()
    if (next.q.trim() !== query.value.trim()) query.value = next.q
    kind.value = next.kind
    person.value = next.person
    place.value = next.place
    decade.value = next.decade
    unlinked.value = next.unlinked
    sort.value = next.sort
    void labelChosen()
  },
)

function resetFilters() {
  kind.value = ''
  person.value = ''
  place.value = ''
  decade.value = null
  unlinked.value = false
}

const subtitle = computed(() => {
  if (total.value === null || total.value === undefined) return ''
  const shown = total.value - deletedSinceTotal.value
  return filtered.value
    ? count(shown, 'match', 'matches')
    : count(shown, 'photo or scan', 'photos and scans')
})

function changed(record: MediaRecord) {
  edits.value = new Map(edits.value).set(record.id, record)
}
// Deletes since the server last said how many there are: every page carries
// the total, so a page that arrives after a delete already counts it.
const deletedSinceTotal = ref(0)
watch(pager.total, () => {
  deletedSinceTotal.value = 0
})
function deleted(id: string) {
  removed.value = new Set(removed.value).add(id)
  deletedSinceTotal.value += 1
}
let uploadedAny = false
// A file that lands while the drawer is open refreshes once it closes; one
// that lands after (the queue goes on) refreshes at once.
function onUploaded() {
  if (uploading.value) uploadedAny = true
  else void refresh()
}
function uploadClosed(value: boolean) {
  uploading.value = value
  if (!value && uploadedAny) {
    uploadedAny = false
    void refresh()
  }
}

onMounted(() => {
  void refresh()
  void labelChosen()
  void searchPeople('')
  void searchPlaces('')
})
</script>

<template>
  <PageShell>
    <PageHeader title="Photos" :description="subtitle">
      <template v-if="auth.canWrite && !empty" #actions>
        <PageAction label="Upload" :disabled="archive.active" @click="uploading = true">
          <template #icon
            ><Icon aria-hidden="true"><icons.upload /></Icon></template
          >
        </PageAction>
      </template>
    </PageHeader>

    <div class="fam-stack">
      <Card
        ><CardContent padding="compact">
          <FilterToolbar
            v-model:search="query"
            v-model:show-filters="filtersOpen"
            search-placeholder="Search titles and descriptions…"
            search-aria-label="Search photos"
            :active-count="activeFilters"
            @reset="resetFilters"
          >
            <FilterField label="Kind">
              <Select v-model="kind" :options="kindOptions" />
            </FilterField>
            <FilterField label="Person">
              <ComboBox
                :model-value="person || null"
                @update:model-value="value => person = typeof value === 'string' ? value : ''"
                :options="personOptions"
                :filterable="false"
                clearable
                placeholder="Anyone"
                @search="searchPeople"
              />
            </FilterField>
            <FilterField label="Place">
              <ComboBox
                :model-value="place || null"
                @update:model-value="value => place = typeof value === 'string' ? value : ''"
                :options="placeOptions"
                :filterable="false"
                clearable
                placeholder="Anywhere"
                @search="searchPlaces"
              />
            </FilterField>
            <FilterField label="Decade">
              <Select v-model="decadeText" :options="decadeOptions" />
            </FilterField>
            <FilterField label="Links">
              <Select v-model="linkedText" :options="linkedOptions" />
            </FilterField>
            <template #trailing>
              <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort photos" />
            </template>
          </FilterToolbar>
        </CardContent></Card
      >

      <LoadFailure v-if="loadError" :message="loadError" :retrying="loading" @retry="refresh" />
      <Loading v-if="loading && !items.length" label="Loading photos…" />
      <Card v-else-if="!items.length && !loadError">
        <EmptyState
          v-if="filtered"
          title="Nothing matches"
          description="Try another word, or clear a filter."
          compact
        />
        <EmptyState
          v-else
          title="No photos yet"
          :description="
            auth.canWrite
              ? 'Wedding photos, portraits, metric book pages, certificates: upload them and link them to the people they show.'
              : 'No photo has been added to this archive.'
          "
        >
          <template v-if="auth.canWrite" #actions
            ><Button variant="primary" :disabled="archive.active" @click="uploading = true"
              >Upload</Button
            ></template
          >
        </EmptyState>
      </Card>
      <ul v-else class="fam-gallery" aria-label="Photos and scans">
        <li v-for="(item, index) in items" :key="item.id" class="fam-gallery__item">
          <div class="fam-gallery__frame">
            <MediaTile :item="item" @open="open = index" />
          </div>
          <span class="fam-gallery__title fam-ellipsis" :title="item.title">{{ item.title }}</span>
          <span class="fam-gallery__date">{{ mediaCaption(item) || ' ' }}</span>
        </li>
      </ul>
      <AutoLoadMore :pager="pager" />
    </div>

    <MediaViewer
      v-model:index="open"
      :ids="ids"
      :media="items"
      @changed="changed"
      @deleted="deleted"
    />
    <UploadDrawer
      :show="uploading"
      :target="person ? { person_id: person } : null"
      @update:show="uploadClosed"
      @uploaded="onUploaded"
    />
  </PageShell>
</template>

<style scoped>
/* Equal tiles in even rows: the picture is a square of the column and the two
   lines under it always take their room, empty or not. */
.fam-gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
  gap: 18px 14px;
  margin: 0;
  padding: 0;
  list-style: none;
}
@media (max-width: 520px) {
  .fam-gallery {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px 10px;
  }
}
.fam-gallery__item {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.fam-gallery__frame {
  aspect-ratio: 1;
}
.fam-gallery__title {
  margin-top: 7px;
  font-size: 13px;
  font-weight: 500;
  line-height: 18px;
  color: var(--color-text-strong);
}
.fam-gallery__date {
  font-size: 12px;
  line-height: 16px;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
}
</style>
