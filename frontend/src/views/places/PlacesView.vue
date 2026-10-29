<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NIcon, NSelect } from 'naive-ui'
import { AddOutline } from '@vicons/ionicons5'
import {
  ActionButton,
  AutoLoadMore,
  EmptyState,
  FilterField,
  FilterToolbar,
  firstQueryValue,
  LoadFailure,
  InteractiveRow,
  LoadingState,
  PageCard,
  PageHeader,
  PageShell,
  ResponsivePageAction,
  SelectChip,
  useCursorPager,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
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
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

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
    <PageHeader title="Places" :subtitle="subtitle">
      <template #mobile-actions>
        <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort places" />
      </template>
      <template #actions>
        <ResponsivePageAction
          label="Add place"
          :floating-hidden="adding"
          :disabled="archive.active"
          @click="adding = true"
        >
          <template #icon
            ><n-icon aria-hidden="true"><AddOutline /></n-icon></template
          >
        </ResponsivePageAction>
      </template>
    </PageHeader>

    <div class="fam-stack">
      <PageCard compact>
        <FilterToolbar
          v-model:search="query"
          v-model:show-filters="filtersOpen"
          search-placeholder="Any name, any era…"
          search-aria-label="Search places"
          :search-input-props="{ enterkeyhint: 'search', autocomplete: 'off' }"
          :active-count="activeFilters"
          @reset="resetFilters"
        >
          <FilterField label="Type">
            <n-select v-model:value="type" :options="typeOptions" />
          </FilterField>
          <FilterField label="Coordinates">
            <n-select v-model:value="coordinates" :options="coordinateOptions" />
          </FilterField>
          <template #trailing>
            <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort places" />
          </template>
        </FilterToolbar>
      </PageCard>

      <LoadFailure
        v-if="loadError"
        :message="loadError"
        :retrying="loading"
        @retry="pager.reset()"
      />
      <LoadingState v-if="loading && !items.length" label="Loading places…" />
      <PageCard v-else-if="!items.length && !loadError">
        <EmptyState
          v-if="filtered"
          title="No places match"
          description="Try another spelling, an older name or another script, or clear the filters."
          size="compact"
        />
        <EmptyState
          v-else
          title="No places yet"
          description="Villages, towns, parishes, cemeteries: add the places your family lived in, with the names they had then."
        >
          <template #actions
            ><ActionButton :disabled="archive.active" @click="adding = true"
              >Add place</ActionButton
            ></template
          >
        </EmptyState>
      </PageCard>
      <PageCard v-else flush>
        <InteractiveRow
          v-for="(place, index) in items"
          :key="place.id"
          :last="index === items.length - 1"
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
              <n-icon aria-hidden="true" :component="placeTypeIcon(place.type)" size="18" />
            </span>
          </template>
          <span class="fam-places__name">{{ place.name }}</span>
          <span v-if="placeWithin(place)" class="fam-row-sub fam-ellipsis">{{
            placeWithin(place)
          }}</span>
          <span v-if="alsoText(place)" class="fam-row-sub fam-ellipsis">{{ alsoText(place) }}</span>
          <template #trailing>
            <span class="fam-places__count">{{ count(place.people, 'person', 'people') }}</span>
          </template>
        </InteractiveRow>
      </PageCard>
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
