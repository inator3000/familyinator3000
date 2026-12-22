<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Button,
  AutoLoadMore,
  EmptyState,
  Field,
  FilterToolbar,
  firstQueryValue,
  Row,
  Loading,
  Card,
  PageHeader,
  PageShell,
  PageAction,
  SelectChip,
  useCursorPager,
  Icon,
  Select,
  CardContent,
  CardRows,
  LoadFailure,
  icons,
} from '@inator3000/ui-kit/v2'
import { requestFailureMessage } from '@inator3000/ui-kit/api'
import { api } from '../../api/client'
import type {
  PlaceCoordinates,
  PlaceRecord,
  PlaceSort,
  PlaceSummary,
  PlaceType,
} from '../../api/contracts'
import PlaceDrawer from '../../components/PlaceDrawer.vue'
import { count } from '../../lib/people'
import {
  PLACE_TYPES,
  placeWithin,
  placePath,
  placeTypeIcon,
  placeTypeLabel,
} from '../../lib/places'
import { useAuthStore } from '../../stores/auth'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()
// A viewer reads: no page offers what the server would refuse.
const auth = useAuthStore()

const route = useRoute()
const router = useRouter()

const SORTS: readonly string[] = ['name', 'people']
const TYPES: readonly string[] = PLACE_TYPES.map((type) => type.value)
const COORDINATES: readonly string[] = ['with', 'without']
const pick = <T extends string>(
  value: string | null | undefined,
  allowed: readonly string[],
  fallback: T,
): T => (value && allowed.includes(value) ? (value as T) : fallback)

// Search, filter and sort live in the address, so back / forward and links keep them.
const fromAddress = () => ({
  q: firstQueryValue(route.query.q) ?? '',
  type: pick<'' | PlaceType>(firstQueryValue(route.query.type), TYPES, ''),
  // The Map's «N places have no coordinates» links here with `coordinates=without`.
  coordinates: pick<'' | PlaceCoordinates>(
    firstQueryValue(route.query.coordinates),
    COORDINATES,
    '',
  ),
  sort: pick<PlaceSort>(firstQueryValue(route.query.sort), SORTS, 'name'),
})
const initial = fromAddress()
const query = ref(initial.q)
const type = ref(initial.type)
const coordinates = ref(initial.coordinates)
const sort = ref(initial.sort)
const filtersOpen = ref(false)
const adding = ref(false)

const typeOptions = [
  { value: '', label: 'Any type' },
  ...PLACE_TYPES.map((item) => ({ value: item.value, label: item.label })),
]
const coordinateOptions = [
  { value: '', label: 'With or without' },
  { value: 'without', label: 'Without coordinates' },
  { value: 'with', label: 'With coordinates' },
]
const sortOptions: { value: PlaceSort; label: string }[] = [
  { value: 'name', label: 'Name' },
  { value: 'people', label: 'Most people' },
]

const activeFilters = computed(() => (type.value ? 1 : 0) + (coordinates.value ? 1 : 0))
const filtered = computed(() => !!query.value.trim() || activeFilters.value > 0)

const pager = useCursorPager<PlaceSummary>({
  fetchPage: (cursor, { signal }) =>
    api.places(
      {
        q: query.value.trim() || undefined,
        type: type.value || undefined,
        coordinates: coordinates.value || undefined,
        sort: sort.value,
        limit: 50,
        cursor: cursor ?? undefined,
      },
      { signal },
    ),
  errorMessage: (error, phase) =>
    requestFailureMessage(
      error,
      phase === 'reset' ? 'Places could not be loaded' : 'More places could not be loaded',
    ),
})
const { items, loading, loadError, total } = pager
/** No place in the archive: the empty page has the one «Add place», the header none. */
const empty = computed(
  () => !items.value.length && !loading.value && !loadError.value && !filtered.value,
)

function reload() {
  void router.replace({
    query: {
      q: query.value.trim() || undefined,
      type: type.value || undefined,
      coordinates: coordinates.value || undefined,
      sort: sort.value === 'name' ? undefined : sort.value,
    },
  })
  void pager.reset()
}

let searchTimer: ReturnType<typeof setTimeout> | undefined
// Gone with the page: a search still waiting would write its words into the next page's address.
onBeforeUnmount(() => clearTimeout(searchTimer))
watch(query, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(reload, 250)
})
watch([type, coordinates, sort], reload)
// The address can change under the page (the menu, back / forward): follow it. Values
// equal to the current ones change nothing, so this view's own replace does not loop.
watch(
  () => route.query,
  () => {
    const next = fromAddress()
    if (next.q.trim() !== query.value.trim()) query.value = next.q
    type.value = next.type
    coordinates.value = next.coordinates
    sort.value = next.sort
  },
)

const subtitle = computed(() => {
  if (total.value === null || total.value === undefined) return ''
  return filtered.value
    ? count(total.value, 'match', 'matches')
    : count(total.value, 'place', 'places')
})

/** Its other names over time: "also Sorochintsy, Сорочинці". */
function alsoText(place: PlaceSummary): string {
  return place.other_names.length ? `also ${place.other_names.join(', ')}` : ''
}

function rowLabel(place: PlaceSummary): string {
  return [
    place.full_name,
    placeTypeLabel(place.type),
    alsoText(place),
    count(place.people, 'person', 'people'),
  ]
    .filter(Boolean)
    .join(', ')
}

function resetFilters() {
  type.value = ''
  coordinates.value = ''
}

function added(place: PlaceRecord) {
  void router.push(placePath(place.id))
}

onMounted(() => void pager.reset())
</script>

<template>
  <PageShell :padding-bottom="96">
    <PageHeader title="Places" :description="subtitle">
      <template #actions>
        <PageAction
          v-if="auth.canWrite && !empty"
          label="Add place"
          :disabled="archive.active"
          @click="adding = true"
        >
          <template #icon
            ><Icon><icons.add /></Icon></template
          >
        </PageAction>
      </template>
    </PageHeader>

    <div class="fam-stack">
      <Card
        ><CardContent padding="even">
          <FilterToolbar
            v-model:search="query"
            v-model:show-filters="filtersOpen"
            search-placeholder="Any name, any era…"
            search-aria-label="Search places"
            :active-count="activeFilters"
            @reset="resetFilters"
          >
            <Field label="Type">
              <Select v-model="type" :options="typeOptions" />
            </Field>
            <Field label="Coordinates">
              <Select v-model="coordinates" :options="coordinateOptions" />
            </Field>
            <template #trailing>
              <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort places" />
            </template>
          </FilterToolbar></CardContent
        >
      </Card>

      <LoadFailure
        v-if="loadError"
        :message="loadError"
        :retrying="loading"
        @retry="pager.reset()"
      />
      <Loading v-if="loading && !items.length" label="Loading places…" />
      <Card v-else-if="!items.length && !loadError">
        <EmptyState
          v-if="filtered"
          title="No places match"
          description="Try another spelling, an older name or another script, or clear the filters."
          compact
        />
        <EmptyState
          v-else
          title="No places yet"
          :description="
            auth.canWrite
              ? 'Villages, towns, parishes, cemeteries: add the places your family lived in, with the names they had then.'
              : 'No place has been added to this archive.'
          "
        >
          <template v-if="auth.canWrite" #actions
            ><Button variant="primary" :disabled="archive.active" @click="adding = true"
              >Add place</Button
            ></template
          >
        </EmptyState>
      </Card>
      <Card v-else
        ><CardRows>
          <Row
            v-for="place in items"
            :key="place.id"
            :aria-label="rowLabel(place)"
            :to="placePath(place.id)"
          >
            <template #leading>
              <span
                class="fam-places__icon"
                role="img"
                :aria-label="placeTypeLabel(place.type)"
                :title="placeTypeLabel(place.type)"
              >
                <Icon :size="18"><component :is="placeTypeIcon(place.type)" /></Icon>
              </span>
            </template>
            <span class="fam-places__name">{{ place.name }}</span>
            <span v-if="placeWithin(place)" class="fam-row-sub fam-ellipsis">{{
              placeWithin(place)
            }}</span>
            <span v-if="alsoText(place)" class="fam-row-sub fam-ellipsis">{{
              alsoText(place)
            }}</span>
            <template #trailing>
              <span class="fam-places__count">{{ count(place.people, 'person', 'people') }}</span>
            </template>
          </Row></CardRows
        >
      </Card>
      <AutoLoadMore :pager="pager" />
    </div>

    <PlaceDrawer v-model:show="adding" @saved="added" />
  </PageShell>
</template>

<style scoped>
.fam-places__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  color: var(--color-brand);
  background: var(--color-brand-soft);
  border-radius: 10px;
}
.fam-places__name {
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.35;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.fam-places__count {
  font-size: 12px;
  color: var(--color-text-muted);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
</style>
