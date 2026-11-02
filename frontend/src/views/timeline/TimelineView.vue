<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { type LocationQuery, useRoute, useRouter } from 'vue-router'
import { NSelect } from 'naive-ui'
import {
  ActionButton,
  AutoLoadMore,
  EmptyState,
  Eyebrow,
  FilterField,
  FilterToolbar,
  firstQueryValue,
  LoadFailure,
  InteractiveRow,
  LoadingState,
  PageCard,
  PageHeader,
  PageShell,
  SectionHeader,
  SegmentedPicker,
  SelectChip,
  useCursorPager,
  useRequestGate,
  useStoredChoice,
} from '@inator/ui-kit'
import { apiErrorCode, isNotFoundFailure, requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type {
  EventType,
  Lifespan,
  PersonSummary,
  TimelinePeople,
  TimelineScope,
  Upcoming,
  UpcomingPage,
  UpcomingQuery,
} from '../../api/contracts'
import Portrait from '../../components/Portrait.vue'
import UpcomingRows from '../../components/UpcomingRows.vue'
import LifespanChart from '../../components/timeline/LifespanChart.vue'
import TimelineEvents from '../../components/timeline/TimelineEvents.vue'
import TimelinePlaceFilter from '../../components/timeline/TimelinePlaceFilter.vue'
import { count, shortName } from '../../lib/people'
import {
  DEFAULT_ORDER,
  DEFAULT_SCOPE,
  ORDER_KEY,
  ORDERS,
  SCOPES,
  scopeText,
  TIMELINE_TYPES,
  type TimelineEvent,
} from '../../lib/timeline'
import {
  everyKindOff,
  TIMELINE_RANGE_VALUES,
  TIMELINE_RANGES,
  UPCOMING_TYPES,
  upcomingNouns,
  upcomingTypesText,
} from '../../lib/upcoming'
import { useIsMobile } from '../../lib/viewport'

const route = useRoute()
const router = useRouter()
const isMobile = useIsMobile()

const SCOPE_VALUES: readonly string[] = SCOPES.map((scope) => scope.value)
const TYPE_VALUES: readonly string[] = TIMELINE_TYPES.map((type) => type.value)

function queryList(value: LocationQuery[string] | undefined): string[] {
  const list = Array.isArray(value) ? value : value ? [value] : []
  return list.filter((item): item is string => !!item)
}

/** Person, scope, types, place and the Upcoming range live in the address: back / forward
 *  and links keep them. */
interface Filters {
  person: string | null
  scope: TimelineScope
  types: EventType[]
  place: string | null
  /** Days ahead while the list shows Upcoming dates (the third order), else null. */
  upcoming: string | null
}
const filters = computed<Filters>(() => {
  const scope = firstQueryValue(route.query.scope)
  const upcoming = firstQueryValue(route.query.upcoming)
  return {
    upcoming: upcoming && TIMELINE_RANGE_VALUES.includes(upcoming) ? upcoming : null,
    person: firstQueryValue(route.query.person) || null,
    scope: scope && SCOPE_VALUES.includes(scope) ? (scope as TimelineScope) : DEFAULT_SCOPE,
    types: [...new Set(queryList(route.query.type))].filter((type): type is EventType =>
      TYPE_VALUES.includes(type),
    ),
    place: firstQueryValue(route.query.place) || null,
  }
})

function go(patch: Partial<Filters>) {
  const next = { ...filters.value, ...patch }
  void router.replace({
    query: {
      person: next.person ?? undefined,
      scope: next.scope === DEFAULT_SCOPE ? undefined : next.scope,
      type: next.types.length ? next.types : undefined,
      place: next.place ?? undefined,
      upcoming: next.upcoming ?? undefined,
    },
  })
}

const scope = computed({
  get: () => filters.value.scope,
  set: (value: TimelineScope) => go({ scope: value }),
})
const types = computed({
  get: () => filters.value.types,
  set: (value: EventType[]) => go({ types: value }),
})
// Upcoming lists everyone's dates that come round: births, weddings and deaths, less those
// the archive's switches leave out (the last answer says which). Of the filters only the
// types narrow it; the others wait for Newest / Oldest.
const upcoming = shallowRef<UpcomingPage | null>(null)
// What the switches leave out, kept past a failed page: forgetting it would ask for an off
// type again, and the answer would ask without it again, round and round.
const upcomingOff = shallowRef<UpcomingPage['off_types']>([])
const upcomingTypeOptions = computed(() =>
  TIMELINE_TYPES.filter(
    (type) =>
      (UPCOMING_TYPES as readonly string[]).includes(type.value) &&
      !(upcomingOff.value as readonly string[]).includes(type.value),
  ),
)
const upcomingTypes = computed({
  get: () =>
    filters.value.types.filter((type) => upcomingTypeOptions.value.some((o) => o.value === type)),
  set: (value: EventType[]) => go({ types: value }),
})
const upcomingTypesPlaceholder = computed(() => upcomingTypesText(upcomingOff.value))
const allKindsOff = computed(() => !!upcoming.value && everyKindOff(upcoming.value))
const place = computed({
  get: () => filters.value.place,
  set: (value: string | null) => go({ place: value }),
})
const activeFilters = computed(() =>
  filters.value.upcoming
    ? upcomingTypes.value.length
    : filters.value.types.length + (filters.value.place ? 1 : 0),
)
const filtersOpen = ref(false)

// The chart: the lifespans of the people in scope, a page at a time (Everyone of a big
// archive is thousands of rows); every page also says what the chart draws of the whole
// scope (``chart``). The newest filter's answer wins.
const LIFESPAN_PAGE = 100
type LifespanPage = TimelinePeople & { items: Lifespan[] }
const chart = shallowRef<LifespanPage | null>(null)
// A new chart (another person or scope) mounts afresh: it brings the focus into view.
const chartKey = ref(0)
const missingPerson = ref(false)
const lifespans = useCursorPager<Lifespan, LifespanPage>({
  fetchPage: async (cursor, { signal }) => {
    const { person, scope: wanted } = filters.value
    const page = await api.timelinePeople(
      {
        person_id: person ?? undefined,
        scope: wanted,
        limit: LIFESPAN_PAGE,
        cursor: cursor ?? undefined,
      },
      { signal },
    )
    return { ...page, items: page.people }
  },
  errorMessage: (error, phase) =>
    requestFailureMessage(
      error,
      phase === 'reset'
        ? 'The lifespans could not be loaded'
        : 'More lifespans could not be loaded',
    ),
})
const { items: lifespanItems, loading: chartLoading, loadError: chartError } = lifespans

async function loadChart() {
  const person = filters.value.person
  missingPerson.value = false
  const result = await lifespans.reset()
  if (result.status === 'applied') {
    chart.value = result.page
    chartKey.value += 1
  } else if (result.status === 'failed') {
    chart.value = null
    if (isNotFoundFailure(result.error) && person) missingPerson.value = true
  }
}

// The list: the events of the same person and scope, narrowed by type and place, newest or
// oldest first (remembered on this device; undated events stay last either way).
const order = useStoredChoice(
  ORDER_KEY,
  ORDERS.map((item) => item.value),
  DEFAULT_ORDER,
)
const pager = useCursorPager<TimelineEvent>({
  fetchPage: (cursor, { signal }) => {
    const { person, scope: wanted, types: kinds, place: where } = filters.value
    return api.timeline(
      {
        person_id: person ?? undefined,
        scope: wanted,
        types: kinds.length ? kinds : undefined,
        place_id: where ?? undefined,
        order: order.value,
        limit: 50,
        cursor: cursor ?? undefined,
      },
      { signal },
    )
  },
  errorMessage: (error, phase) =>
    requestFailureMessage(
      error,
      phase === 'reset' ? 'Events could not be loaded' : 'More events could not be loaded',
    ),
})
const { items: events, loading: eventsLoading, loadError: eventsError, total } = pager

// Upcoming lists everyone's dates without the chart: it is neither asked for nor drawn.
watch(
  () => `${filters.value.person}|${filters.value.scope}|${!!filters.value.upcoming}`,
  () => {
    if (filters.value.upcoming) {
      lifespans.clear()
      chart.value = null
      missingPerson.value = false
    } else void loadChart()
  },
  { immediate: true },
)
// Another person or scope is another timeline: its events never show under the old one's,
// even when they fail to load. Types and place only narrow it, so those keep the rows.
watch(
  () => JSON.stringify(filters.value),
  (now, before) => {
    const scope = (value: string) => {
      const { person, scope } = JSON.parse(value) as { person?: unknown; scope?: unknown }
      return JSON.stringify([person, scope])
    }
    if (before !== undefined && scope(before) !== scope(now)) pager.clear()
    if (!filters.value.upcoming) void pager.reset()
  },
  { immediate: true },
)

// The other direction is the same rows: they stay until the new first page replaces them.
watch(order, () => {
  if (!filters.value.upcoming) void pager.reset()
})

// The list's order: newest or oldest first (kept on this device), or Upcoming dates, which
// live in the address only, so the menu's Timeline still opens on the events.
const LIST_ORDERS = [...ORDERS, { value: 'upcoming', label: 'Upcoming' }]
const listOrder = computed({
  get: () => (filters.value.upcoming ? 'upcoming' : order.value),
  set: (value: string) => {
    if (value === 'upcoming') {
      go({ upcoming: '14', scope: 'everyone', person: null, place: null })
      return
    }
    order.value = value as typeof order.value
    if (filters.value.upcoming) go({ upcoming: null })
  },
})
const upcomingDays = computed({
  get: () => filters.value.upcoming ?? '14',
  set: (value: string) => go({ upcoming: value }),
})
const showRange = computed(
  () => !!filters.value.upcoming && !everyKindOff({ off_types: upcomingOff.value }),
)
// Upcoming dates a page at a time, as the events (a year of a big archive is thousands);
// the server narrows them to the types chosen. ``upcoming`` is the last first page: its
// day and range.
// The day of the list last restarted: a list refused twice on the same day of its own is
// not midnight, and shows as a failure instead of restarting for ever.
let upcomingRestartedFrom: string | null = null
const upcomingPager = useCursorPager<Upcoming, UpcomingPage>({
  fetchPage: async (cursor, { signal }) => {
    const kinds = upcomingTypes.value
    try {
      return await api.upcoming(
        {
          days: Number(filters.value.upcoming),
          types: kinds.length ? (kinds as UpcomingQuery['types']) : undefined,
          limit: 50,
          cursor: cursor ?? undefined,
        },
        { signal },
      )
    } catch (error) {
      // The order counts from the viewer's today, so a cursor from before their midnight
      // is refused: the list restarts from the new day's first page.
      const day = upcoming.value?.today ?? null
      if (
        cursor &&
        apiErrorCode(error) === 'cursor_query_mismatch' &&
        day !== upcomingRestartedFrom
      ) {
        upcomingRestartedFrom = day
        void loadUpcoming()
      }
      throw error
    }
  },
  errorMessage: (error, phase) =>
    requestFailureMessage(
      error,
      phase === 'reset' ? 'Upcoming dates could not be loaded' : 'More dates could not be loaded',
    ),
})
const {
  items: upcomingItems,
  loading: upcomingLoading,
  loadError: upcomingError,
  total: upcomingTotal,
} = upcomingPager
async function loadUpcoming() {
  const result = await upcomingPager.reset()
  if (result.status === 'applied') {
    upcoming.value = result.page
    upcomingOff.value = result.page.off_types
  } else if (result.status === 'failed') upcoming.value = null
}
watch(
  () => (filters.value.upcoming ? `${filters.value.upcoming}|${upcomingTypes.value}` : null),
  (key) => {
    if (key) void loadUpcoming()
  },
  { immediate: true },
)
const upcomingHint = computed(() =>
  upcoming.value && upcomingTotal.value !== null && !allKindsOff.value
    ? count(upcomingTotal.value, 'date', 'dates')
    : '',
)

const focus = computed<PersonSummary | null>(() => chart.value?.focus ?? null)
const noPeople = computed(() => !!chart.value && !chart.value.focus && !chart.value.total)
/** Only the focus is in a scope that asks for relatives. */
const nobodyInScope = computed(
  () =>
    !!chart.value &&
    filters.value.scope !== 'self' &&
    chart.value.total <= (chart.value.focus ? 1 : 0),
)
const focusName = computed(() => (focus.value ? shortName(focus.value) : ''))
const subtitle = computed(() =>
  focus.value ? scopeText(filters.value.scope, focusName.value) : '',
)
const scopeEmpty = computed(() => {
  const name = focusName.value
  if (filters.value.scope === 'ancestors')
    return { title: 'No ancestors recorded', text: `Add ${name}'s parents on their page.` }
  if (filters.value.scope === 'descendants')
    return { title: 'No descendants recorded', text: `Add ${name}'s children on their page.` }
  return { title: 'Nobody else yet', text: `Add ${name}'s relatives on their page.` }
})
const eventsHint = computed(() =>
  total.value === null || total.value === undefined ? '' : count(total.value, 'event', 'events'),
)

// Whose timeline: a search over people, picked from the rows under the toolbar.
const personQuery = ref('')
const matches = ref<PersonSummary[]>([])
const searched = ref(false)
const personSearch = useRequestGate()
let searchTimer: ReturnType<typeof setTimeout> | undefined

async function findPeople(text: string) {
  const request = personSearch.start()
  try {
    const page = await api.people({ q: text, limit: 6 })
    if (!request.isCurrent()) return
    matches.value = page.items
    searched.value = true
  } catch {
    if (request.isCurrent()) matches.value = []
  }
}
watch(personQuery, (value) => {
  clearTimeout(searchTimer)
  const text = value.trim()
  if (!text) {
    personSearch.invalidate()
    matches.value = []
    searched.value = false
    return
  }
  searchTimer = setTimeout(() => void findPeople(text), 200)
})
onBeforeUnmount(() => clearTimeout(searchTimer))

function pickPerson(person: PersonSummary) {
  personQuery.value = ''
  go({ person: person.id })
}
function resetFilters() {
  go({ types: [], place: null })
}
/** What the person search says while Upcoming has no use for it. */
const OFF_IN_UPCOMING =
  'Upcoming lists everyone: the person, Whose relatives and Place apply to Newest / Oldest.'
</script>

<template>
  <PageShell :padding-bottom="96">
    <PageHeader title="Timeline" :subtitle="subtitle">
      <template #mobile-actions>
        <SelectChip
          v-model="scope"
          :options="SCOPES"
          :disabled="!!filters.upcoming"
          aria-label="Whose relatives"
        />
      </template>
    </PageHeader>

    <div class="fam-stack">
      <PageCard compact>
        <FilterToolbar
          v-model:search="personQuery"
          v-model:show-filters="filtersOpen"
          :search-placeholder="filters.upcoming ? 'Everyone’s dates' : 'Whose timeline?'"
          :search-disabled="!!filters.upcoming"
          search-aria-label="Search people for the timeline"
          :search-input-props="{ enterkeyhint: 'search', autocomplete: 'off' }"
          :active-count="activeFilters"
          @reset="resetFilters"
        >
          <FilterField label="Event types">
            <p v-if="filters.upcoming && everyKindOff({ off_types: upcomingOff })" class="tl-off"
              >All are off in Settings.</p
            >
            <n-select
              v-else-if="filters.upcoming"
              v-model:value="upcomingTypes"
              :options="upcomingTypeOptions"
              multiple
              clearable
              max-tag-count="responsive"
              :placeholder="upcomingTypesPlaceholder"
              :input-props="{ 'aria-label': 'Event types' }"
            />
            <n-select
              v-else
              v-model:value="types"
              :options="TIMELINE_TYPES"
              multiple
              clearable
              max-tag-count="responsive"
              placeholder="Any type"
              :input-props="{ 'aria-label': 'Event types' }"
            />
          </FilterField>
          <FilterField label="Place">
            <p v-if="filters.upcoming" class="tl-off">{{ OFF_IN_UPCOMING }}</p>
            <TimelinePlaceFilter v-else v-model="place" />
          </FilterField>
          <template #trailing>
            <SelectChip
              v-model="scope"
              :options="SCOPES"
              :disabled="!!filters.upcoming"
              aria-label="Whose relatives"
            />
          </template>
        </FilterToolbar>
        <div v-if="personQuery.trim()" class="tl-pick">
          <Eyebrow class="tl-pick__heading">{{
            searched && !matches.length ? 'Nobody by that name' : 'Show the timeline of'
          }}</Eyebrow>
          <InteractiveRow
            v-for="(person, index) in matches"
            :key="person.id"
            :last="index === matches.length - 1"
            :aria-label="`Show the timeline of ${person.display_name}`"
            @activate="pickPerson(person)"
          >
            <template #leading
              ><Portrait :id="person.id" :url="person.portrait_url" :size="26" /></template
            >
            <span class="fam-row-title fam-ellipsis">{{ person.display_name }}</span>
            <span class="fam-row-sub fam-ellipsis">{{ person.lifespan }}</span>
          </InteractiveRow>
        </div>
      </PageCard>

      <PageCard v-if="noPeople">
        <EmptyState
          title="No people yet"
          description="Add the first person on the tree; their lives and their family's events line up here."
        >
          <template #actions><ActionButton to="/tree">Open the tree</ActionButton></template>
        </EmptyState>
      </PageCard>
      <PageCard v-else-if="missingPerson">
        <EmptyState
          title="This person is not in the archive"
          description="They may have been deleted. The timeline can show your home person instead."
        >
          <template #actions
            ><ActionButton @click="go({ person: null })"
              >Show the home person</ActionButton
            ></template
          >
        </EmptyState>
      </PageCard>
      <template v-else>
        <PageCard v-if="!filters.upcoming">
          <SectionHeader title="Lifespans" :hint="focusName" size="sm" />
          <div class="tl-card-body">
            <LoadFailure
              v-if="chartError"
              :message="chartError"
              :retrying="chartLoading"
              @retry="loadChart"
            />
            <LoadingState v-else-if="chartLoading && !chart" label="Loading lifespans…" />
            <EmptyState
              v-else-if="nobodyInScope && focus"
              :title="scopeEmpty.title"
              :description="scopeEmpty.text"
              size="compact"
            >
              <template #actions
                ><ActionButton :to="`/people/${focus.id}`"
                  >Open {{ focusName }}</ActionButton
                ></template
              >
            </EmptyState>
            <LifespanChart
              v-else-if="chart"
              :key="chartKey"
              :people="lifespanItems"
              :focus="focus"
              :bounds="chart"
              :generations="chart.generations"
            >
              <template #more><AutoLoadMore :pager="lifespans" /></template>
            </LifespanChart>
          </div>
        </PageCard>

        <PageCard>
          <SectionHeader
            class="tl-list-head"
            :title="filters.upcoming ? 'Upcoming' : 'Events'"
            :hint="filters.upcoming ? upcomingHint : eventsHint"
            size="sm"
          >
            <template v-if="!isMobile" #actions>
              <SelectChip
                v-if="showRange"
                v-model="upcomingDays"
                :options="TIMELINE_RANGES"
                aria-label="How far ahead"
              />
              <SegmentedPicker
                v-model="listOrder"
                :options="LIST_ORDERS"
                aria-label="Order of the events"
                size="small"
                fit="content"
              />
            </template>
          </SectionHeader>
          <!-- A phone keeps the header's count whole: the switch takes a row of its own and fills
               it, the range at its right end, or under it, still on the right, when they do not fit. -->
          <div v-if="isMobile" class="tl-order">
            <SegmentedPicker
              v-model="listOrder"
              :options="LIST_ORDERS"
              aria-label="Order of the events"
              size="small"
              fit="content"
            />
            <div v-if="showRange" class="tl-order__range">
              <SelectChip
                v-model="upcomingDays"
                :options="TIMELINE_RANGES"
                aria-label="How far ahead"
              />
            </div>
          </div>
          <div v-if="filters.upcoming" class="tl-card-body">
            <LoadFailure
              v-if="upcomingError"
              :message="upcomingError"
              :retrying="upcomingLoading"
              @retry="loadUpcoming"
            />
            <LoadingState
              v-else-if="!upcoming || (upcomingLoading && !upcomingItems.length)"
              label="Loading dates…"
            />
            <EmptyState
              v-else-if="allKindsOff"
              title="Upcoming dates are off"
              description="Birthdays, wedding and death anniversaries are all off for this archive, in Settings → Upcoming dates."
              size="compact"
            >
              <template #actions
                ><ActionButton to="/settings">Open Settings</ActionButton></template
              >
            </EmptyState>
            <EmptyState
              v-else-if="!upcomingItems.length"
              :title="activeFilters ? 'No dates match' : 'Nothing comes round'"
              :description="`No ${activeFilters ? 'such ' : ''}${upcomingNouns(upcoming)} in the next ${upcoming.days} days.`"
              size="compact"
            >
              <template v-if="activeFilters" #actions
                ><ActionButton @click="resetFilters">Clear the filters</ActionButton></template
              >
            </EmptyState>
            <UpcomingRows
              v-else
              class="tl-upcoming"
              :items="upcomingItems"
              :today="upcoming.today"
              grouped
            />
          </div>
          <div v-else class="tl-card-body">
            <LoadFailure
              v-if="eventsError"
              :message="eventsError"
              :retrying="eventsLoading"
              @retry="pager.reset()"
            />
            <LoadingState v-if="eventsLoading && !events.length" label="Loading events…" />
            <EmptyState
              v-else-if="!events.length && !eventsError"
              :title="activeFilters ? 'No events match' : 'No events yet'"
              :description="
                activeFilters
                  ? 'Try other types or another place, or clear the filters.'
                  : 'Births, marriages, moves and deaths of the people in scope show here.'
              "
              size="compact"
            >
              <template v-if="activeFilters" #actions
                ><ActionButton @click="resetFilters">Clear the filters</ActionButton></template
              >
            </EmptyState>
            <TimelineEvents v-else-if="events.length" :events="events" />
          </div>
        </PageCard>
        <AutoLoadMore :pager="filters.upcoming ? upcomingPager : pager" />
      </template>
    </div>
  </PageShell>
</template>

<style scoped>
.tl-card-body {
  margin-top: 12px;
}
.tl-list-head {
  /* A narrow computer: title and count stay whole, the actions take a line of their own. */
  flex-wrap: wrap;
}
.tl-order {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}
/* The switch fills its row in every order: beside the range it takes the room left of it, and
   the range wraps under it (still on the right) where the two do not fit. `width: auto` (not
   the kit's 100%) is what lets them share the row: the switch grows from its labels' width. */
.tl-order :deep(.inator-segmented-picker) {
  flex: 1 1 auto;
  width: auto;
}
.tl-order__range {
  margin-left: auto;
}
.tl-upcoming {
  margin-top: 8px;
}
.tl-off {
  margin: 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.tl-pick {
  margin-top: 10px;
  padding-top: 6px;
  border-top: 1px solid var(--color-divider);
}
.tl-pick__heading {
  margin: 4px 4px 2px;
}
</style>
