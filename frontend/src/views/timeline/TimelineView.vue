<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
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
import { isNotFoundFailure, requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type { EventType, PersonSummary, TimelinePeople, TimelineScope } from '../../api/contracts'
import Portrait from '../../components/Portrait.vue'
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

/** Person, scope, types and place live in the address: back / forward and links keep them. */
interface Filters {
  person: string | null
  scope: TimelineScope
  types: EventType[]
  place: string | null
}
const filters = computed<Filters>(() => {
  const scope = firstQueryValue(route.query.scope)
  return {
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
const place = computed({
  get: () => filters.value.place,
  set: (value: string | null) => go({ place: value }),
})
const activeFilters = computed(() => filters.value.types.length + (filters.value.place ? 1 : 0))
const filtersOpen = ref(false)

// The chart: the lifespans of the people in scope. The newest filter's answer wins.
const chart = ref<TimelinePeople | null>(null)
const chartLoading = ref(false)
const chartError = ref('')
const missingPerson = ref(false)
const chartGate = useRequestGate()

async function loadChart() {
  const { person, scope: wanted } = filters.value
  const request = chartGate.start()
  chartLoading.value = true
  chartError.value = ''
  missingPerson.value = false
  try {
    const answer = await api.timelinePeople({ person_id: person ?? undefined, scope: wanted })
    if (!request.isCurrent()) return
    chart.value = answer
  } catch (error) {
    if (!request.isCurrent()) return
    chart.value = null
    if (isNotFoundFailure(error) && person) missingPerson.value = true
    else chartError.value = requestFailureMessage(error, 'The lifespans could not be loaded')
  } finally {
    if (request.isCurrent()) chartLoading.value = false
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

watch(
  () => `${filters.value.person}|${filters.value.scope}`,
  () => void loadChart(),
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
    void pager.reset()
  },
  { immediate: true },
)

// The other direction is the same rows: they stay until the new first page replaces them.
watch(order, () => void pager.reset())

const focus = computed<PersonSummary | null>(() => chart.value?.focus ?? null)
const noPeople = computed(() => !!chart.value && !chart.value.focus && !chart.value.people.length)
/** Only the focus came back for a scope that asks for relatives. */
const nobodyInScope = computed(
  () =>
    !!chart.value &&
    filters.value.scope !== 'self' &&
    !chart.value.people.some((lifespan) => lifespan.person.id !== chart.value?.focus?.id),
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
</script>

<template>
  <PageShell :padding-bottom="96">
    <PageHeader title="Timeline" :subtitle="subtitle">
      <template #mobile-actions>
        <SelectChip v-model="scope" :options="SCOPES" aria-label="Whose relatives" />
      </template>
    </PageHeader>

    <div class="fam-stack">
      <PageCard compact>
        <FilterToolbar
          v-model:search="personQuery"
          v-model:show-filters="filtersOpen"
          search-placeholder="Whose timeline?"
          search-aria-label="Search people for the timeline"
          :search-input-props="{ enterkeyhint: 'search', autocomplete: 'off' }"
          :active-count="activeFilters"
          @reset="resetFilters"
        >
          <FilterField label="Event types">
            <n-select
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
            <TimelinePlaceFilter v-model="place" />
          </FilterField>
          <template #trailing>
            <SelectChip v-model="scope" :options="SCOPES" aria-label="Whose relatives" />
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
        <PageCard>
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
            <LifespanChart v-else-if="chart" :people="chart.people" :focus="focus" />
          </div>
        </PageCard>

        <PageCard>
          <SectionHeader title="Events" :hint="eventsHint" size="sm">
            <template v-if="!isMobile" #actions>
              <SegmentedPicker
                v-model="order"
                :options="ORDERS"
                aria-label="Order of the events"
                size="small"
                fit="content"
              />
            </template>
          </SectionHeader>
          <!-- A phone keeps the header's count whole: the switch takes a row of its own. -->
          <SegmentedPicker
            v-if="isMobile"
            v-model="order"
            class="tl-order"
            :options="ORDERS"
            aria-label="Order of the events"
            size="small"
            fit="content"
          />
          <div class="tl-card-body">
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
        <AutoLoadMore :pager="pager" />
      </template>
    </div>
  </PageShell>
</template>

<style scoped>
.tl-card-body {
  margin-top: 12px;
}
.tl-order {
  margin-top: 10px;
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
