<script setup lang="ts">
import { computed, h, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NIcon, NSelect } from 'naive-ui'
import { AddOutline, CloudUploadOutline } from '@vicons/ionicons5'
import {
  ActionButton,
  ActionMenu,
  AutoLoadMore,
  CardAction,
  EmptyState,
  FilterField,
  FilterToolbar,
  firstQueryValue,
  LoadFailure,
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
import type { PersonListItem, PersonSummary, Sex } from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import ImportDialog from '../../components/imports/ImportDialog.vue'
import PersonRow from '../../components/PersonRow.vue'
import { count } from '../../lib/people'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

const route = useRoute()
const router = useRouter()

type Sort = 'kin' | 'name' | 'birth' | 'updated'
const SEXES: readonly string[] = ['male', 'female', 'other', 'unknown']
const pick = <T extends string>(
  value: string | null | undefined,
  allowed: readonly string[],
  fallback: T,
): T => (value && allowed.includes(value) ? (value as T) : fallback)

// Closest to you needs a Home person; null until the page knows whether there is one.
const hasHome = ref<boolean | null>(null)
const defaultSort = computed<Sort>(() => (hasHome.value ? 'kin' : 'name'))

// Filters live in the address, so the dashboard's research links and back / forward work.
const fromAddress = () => ({
  q: firstQueryValue(route.query.q) ?? '',
  living: pick<'' | 'true' | 'false'>(firstQueryValue(route.query.living), ['true', 'false'], ''),
  sex: pick<'' | Sex>(firstQueryValue(route.query.sex), SEXES, ''),
  conflicts: (firstQueryValue(route.query.conflicts) === 'true' ? 'true' : '') as '' | 'true',
  missingParents: (firstQueryValue(route.query.missing_parents) === 'true' ? 'true' : '') as
    | ''
    | 'true',
  unsourced: (firstQueryValue(route.query.unsourced) === 'true' ? 'true' : '') as '' | 'true',
  sort: pick<Sort>(
    firstQueryValue(route.query.sort),
    hasHome.value ? ['kin', 'name', 'birth', 'updated'] : ['name', 'birth', 'updated'],
    defaultSort.value,
  ),
})
const initial = fromAddress()
const query = ref(initial.q)
const living = ref(initial.living)
const sex = ref(initial.sex)
const conflicts = ref(initial.conflicts)
const missingParents = ref(initial.missingParents)
const unsourced = ref(initial.unsourced)
const sort = ref(initial.sort)
const filtersOpen = ref(false)
const adding = ref(false)
const target: AddTarget = { anchor: null, relation: null }

const livingOptions = [
  { value: '', label: 'Anyone' },
  { value: 'true', label: 'Living' },
  { value: 'false', label: 'Deceased' },
]
const sexOptions = [
  { value: '', label: 'Any' },
  { value: 'male', label: 'Male' },
  { value: 'female', label: 'Female' },
  { value: 'other', label: 'Other' },
  { value: 'unknown', label: 'Unknown' },
]
const yesNo = [
  { value: '', label: 'Everyone' },
  { value: 'true', label: 'Only those' },
]
const sortOptions = computed<{ value: Sort; label: string }[]>(() => [
  ...(hasHome.value ? [{ value: 'kin' as const, label: 'Closest to you' }] : []),
  { value: 'name', label: 'Name' },
  { value: 'birth', label: 'Birth' },
  { value: 'updated', label: 'Recently updated' },
])

const activeFilters = computed(
  () =>
    [living.value, sex.value, conflicts.value, missingParents.value, unsourced.value].filter(
      Boolean,
    ).length,
)
const filtered = computed(() => !!query.value.trim() || activeFilters.value > 0)

function resetFilters() {
  living.value = ''
  sex.value = ''
  conflicts.value = ''
  missingParents.value = ''
  unsourced.value = ''
}

const pager = useCursorPager<PersonListItem>({
  fetchPage: (cursor, { signal }) =>
    api.people(
      {
        q: query.value.trim() || undefined,
        living: living.value ? living.value === 'true' : undefined,
        sex: sex.value || undefined,
        conflicts: conflicts.value ? true : undefined,
        missing_parents: missingParents.value ? true : undefined,
        unsourced: unsourced.value ? true : undefined,
        sort: sort.value,
        limit: 50,
        cursor: cursor ?? undefined,
      },
      { signal },
    ),
  errorMessage: (error, phase) =>
    requestFailureMessage(
      error,
      phase === 'reset' ? 'People could not be loaded' : 'More people could not be loaded',
    ),
})
const { items, loading, loadError, total } = pager

function reload() {
  void router.replace({
    query: {
      q: query.value.trim() || undefined,
      living: living.value || undefined,
      sex: sex.value || undefined,
      conflicts: conflicts.value || undefined,
      missing_parents: missingParents.value || undefined,
      unsourced: unsourced.value || undefined,
      sort: sort.value === defaultSort.value ? undefined : sort.value,
    },
  })
  void pager.reset()
}

// The first page waits for the Home person, which decides the default sort.
let started = false
let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(query, () => {
  clearTimeout(searchTimer)
  if (started) searchTimer = setTimeout(reload, 250)
})
watch([living, sex, conflicts, missingParents, unsourced, sort], () => {
  if (started) reload()
})
// The address can change under the page (the menu, back / forward): follow it. Values
// equal to the current ones change nothing, so this view's own replace does not loop.
watch(
  () => route.query,
  () => {
    const next = fromAddress()
    if (next.q.trim() !== query.value.trim()) query.value = next.q
    living.value = next.living
    sex.value = next.sex
    conflicts.value = next.conflicts
    missingParents.value = next.missingParents
    unsourced.value = next.unsourced
    sort.value = next.sort
  },
)

const subtitle = computed(() => {
  if (total.value === null || total.value === undefined) return ''
  return filtered.value
    ? count(total.value, 'match', 'matches')
    : count(total.value, 'person', 'people')
})

function added(person: PersonSummary) {
  void router.push(`/people/${person.id}`)
}

// Whether the Home person was answered: a failed answer counts as none for now and is asked
// again by «Try again», since it decides the default sort and whether "Closest to you" is one.
let homeAnswered = false
const restarting = ref(false)
/** The first load, and «Try again»: the Home person while it is unknown, then the first page. */
async function start() {
  if (restarting.value) return
  restarting.value = true
  started = false
  if (!homeAnswered) {
    hasHome.value = await api.homePerson().then(
      (home) => {
        homeAnswered = true
        return !!home.person
      },
      () => false,
    )
  }
  sort.value = fromAddress().sort
  await nextTick()
  started = true
  restarting.value = false
  void pager.reset()
}
onMounted(start)

// The import opens here, in a popup; /import and the dashboard's empty archive come as ?import=1.
const importing = ref(false)
const headerMenu = [
  {
    key: 'import',
    label: 'Import GEDCOM',
    icon: () => h(NIcon, { 'aria-hidden': 'true' }, () => h(CloudUploadOutline)),
  },
]
watch(
  () => route.query.import,
  (value) => {
    if (value === undefined) return
    importing.value = true
    const { import: _opened, ...rest } = route.query
    void router.replace({ query: rest })
  },
  { immediate: true },
)
</script>

<template>
  <PageShell :padding-bottom="96">
    <PageHeader title="People" :subtitle="subtitle">
      <template #mobile-actions>
        <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort people" />
        <ActionMenu
          :options="headerMenu"
          aria-label="More people actions"
          @select="(key) => key === 'import' && (importing = true)"
        />
      </template>
      <template #actions>
        <CardAction
          page
          label="Import GEDCOM"
          :icon="CloudUploadOutline"
          @click="importing = true"
        />
        <ResponsivePageAction
          label="Add person"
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
          search-placeholder="Search names in any script…"
          search-aria-label="Search people"
          :search-input-props="{ enterkeyhint: 'search', autocomplete: 'off' }"
          :active-count="activeFilters"
          @reset="resetFilters"
        >
          <FilterField label="Living">
            <n-select v-model:value="living" :options="livingOptions" />
          </FilterField>
          <FilterField label="Sex">
            <n-select v-model:value="sex" :options="sexOptions" />
          </FilterField>
          <FilterField label="Conflicting records">
            <n-select v-model:value="conflicts" :options="yesNo" />
          </FilterField>
          <FilterField label="Missing a parent">
            <n-select v-model:value="missingParents" :options="yesNo" />
          </FilterField>
          <FilterField label="Without a source">
            <n-select v-model:value="unsourced" :options="yesNo" />
          </FilterField>
          <template #trailing>
            <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort people" />
          </template>
        </FilterToolbar>
      </PageCard>

      <LoadFailure
        v-if="loadError"
        :message="loadError"
        :retrying="loading || restarting"
        @retry="start"
      />
      <LoadingState v-if="hasHome === null || (loading && !items.length)" label="Loading people…" />
      <PageCard v-else-if="!items.length && !loadError">
        <EmptyState
          v-if="filtered"
          title="Nobody matches"
          description="Try another spelling or script, or clear a filter."
          size="compact"
        />
        <EmptyState
          v-else
          title="No people yet"
          description="Start with yourself or the oldest relative you know."
        >
          <template #actions
            ><ActionButton :disabled="archive.active" @click="adding = true"
              >Add person</ActionButton
            ></template
          >
        </EmptyState>
      </PageCard>
      <PageCard v-else flush>
        <PersonRow
          v-for="(person, index) in items"
          :key="person.id"
          :person="person"
          :last="index === items.length - 1"
        />
      </PageCard>
      <AutoLoadMore :pager="pager" />
    </div>

    <AddPersonDrawer v-model:show="adding" :target="target" @saved="added" />
    <ImportDialog v-model:show="importing" @changed="pager.reset()" />
  </PageShell>
</template>
