<script setup lang="ts">
import { computed, h, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Button,
  Icon,
  Select,
  CardContent,
  CardRows,
  requestFailureMessage,
  ActionMenu,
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
import { useIsMobile } from '../../lib/viewport'
import { api } from '../../api/client'
import type { PersonListItem, PersonSummary, ResearchList, Sex } from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import CloseSuggestDialog from '../../components/CloseSuggestDialog.vue'
import ImportDialog from '../../components/imports/ImportDialog.vue'
import PersonRow from '../../components/PersonRow.vue'
import { count } from '../../lib/people'
import { useAuthStore } from '../../stores/auth'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const isPhone = useIsMobile()
const archive = useArchiveImportStore()
// A viewer reads: no page offers what the server would refuse.
const auth = useAuthStore()

const route = useRoute()
const router = useRouter()

type Sort = 'kin' | 'name' | 'birth' | 'updated'
const SUGGEST_HINT =
  'Suggestions come from your Home person: open your own page and choose ⋯ → Set as home person.'
/** What the Dashboard's to-do rows count, as lists of people. */
const RESEARCH: { value: ResearchList; label: string }[] = [
  { value: 'duplicates', label: 'Possible duplicates' },
  { value: 'birth', label: 'No birth date' },
  { value: 'death', label: 'Deceased, no death recorded' },
  { value: 'photo', label: 'No photo, or no recent one' },
  { value: 'names', label: 'Patronymic or surname missing' },
  { value: 'sex', label: 'Sex unknown' },
]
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
  // One of the Dashboard's to-do rows (?research=duplicates).
  research: pick<'' | ResearchList>(
    firstQueryValue(route.query.research),
    RESEARCH.map((one) => one.value),
    '',
  ),
  // The member's own Close family (the Home card and the Timeline's Upcoming link here
  // with ?close=true).
  close: firstQueryValue(route.query.close) === 'true',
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
const research = ref(initial.research)
const close = ref(initial.close)
const suggesting = ref(false)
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
const researchOptions = [{ value: '', label: 'Everyone' }, ...RESEARCH]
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
    [
      living.value,
      sex.value,
      conflicts.value,
      missingParents.value,
      unsourced.value,
      research.value,
    ].filter(Boolean).length,
)
const filtered = computed(() => !!query.value.trim() || activeFilters.value > 0 || close.value)
// The Close family filter alone and nobody in it: the list itself is empty.
const closeEmpty = computed(() => close.value && !query.value.trim() && !activeFilters.value)

function resetFilters() {
  living.value = ''
  sex.value = ''
  conflicts.value = ''
  missingParents.value = ''
  unsourced.value = ''
  research.value = ''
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
        research: research.value || undefined,
        close: close.value ? true : undefined,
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
/** Nobody in the archive: the empty page has the one «Add person», the header none. */
const empty = computed(
  () => !items.value.length && !loading.value && !loadError.value && !filtered.value,
)

function reload() {
  void router.replace({
    query: {
      q: query.value.trim() || undefined,
      living: living.value || undefined,
      sex: sex.value || undefined,
      conflicts: conflicts.value || undefined,
      missing_parents: missingParents.value || undefined,
      unsourced: unsourced.value || undefined,
      research: research.value || undefined,
      close: close.value ? 'true' : undefined,
      sort: sort.value === defaultSort.value ? undefined : sort.value,
    },
  })
  void pager.reset()
}

// The first page waits for the Home person, which decides the default sort.
let started = false
let searchTimer: ReturnType<typeof setTimeout> | undefined
// Gone with the page: a search still waiting would write its words into the next page's address.
onBeforeUnmount(() => clearTimeout(searchTimer))
watch(query, () => {
  clearTimeout(searchTimer)
  if (started) searchTimer = setTimeout(reload, 250)
})
watch([living, sex, conflicts, missingParents, unsourced, research, close, sort], () => {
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
    research.value = next.research
    close.value = next.close
    sort.value = next.sort
  },
)

const subtitle = computed(() => {
  if (total.value === null || total.value === undefined) return ''
  return filtered.value
    ? count(total.value, 'match', 'matches')
    : count(total.value, 'person', 'people')
})

// With people in the Close family, the same suggestion is an action of the filtered page.
const showSuggestAction = computed(() => close.value && items.value.length > 0)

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
const headerMenu = computed(() => [
  ...(showSuggestAction.value
    ? [
        {
          key: 'suggest',
          label: 'Suggest from Home person',
          disabled: !hasHome.value,
          reason: hasHome.value ? undefined : SUGGEST_HINT,
          icon: () => h(Icon, { 'aria-hidden': 'true' }, () => h(icons.hearted)),
        },
      ]
    : []),
  ...(auth.canWrite
    ? [
        {
          key: 'import',
          label: 'Import GEDCOM',
          icon: () => h(Icon, { 'aria-hidden': 'true' }, () => h(icons.upload)),
        },
      ]
    : []),
])
/** From a finished import: its possible duplicates, in this list. */
function showDuplicates() {
  importing.value = false
  query.value = ''
  resetFilters()
  close.value = false
  research.value = 'duplicates'
}
function onHeaderMenu(key: string | number) {
  if (key === 'import') importing.value = true
  else if (key === 'suggest') suggesting.value = true
}
watch(
  () => route.query.import,
  (value) => {
    if (value === undefined) return
    importing.value = auth.canWrite
    const { import: _opened, ...rest } = route.query
    void router.replace({ query: rest })
  },
  { immediate: true },
)
</script>

<template>
  <PageShell>
    <PageHeader title="People" :description="subtitle">
      <template #actions>
        <ActionMenu
          v-if="isPhone && headerMenu.length"
          :options="headerMenu"
          aria-label="More people actions"
          @select="onHeaderMenu"
        />
        <Button
          v-if="!isPhone && showSuggestAction"
          variant="soft"
          :disabled="!hasHome"
          :title="hasHome ? undefined : SUGGEST_HINT"
          @click="suggesting = true"
          ><template #icon
            ><Icon><icons.hearted /></Icon></template
          >Suggest from Home person</Button
        >
        <Button
          v-if="!isPhone && auth.canWrite"
          variant="quiet"
          icon-only
          aria-label="Import GEDCOM"
          title="Import GEDCOM"
          @click="importing = true"
          ><template #icon
            ><Icon><icons.upload /></Icon></template
          ></Button
        >
        <PageAction
          v-if="auth.canWrite && !empty"
          label="Add person"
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
        ><CardContent padding="compact">
          <FilterToolbar
            v-model:search="query"
            v-model:show-filters="filtersOpen"
            search-placeholder="Search names in any script…"
            search-aria-label="Search people"
            :active-count="activeFilters"
            @reset="resetFilters"
          >
            <FilterField label="Living">
              <Select v-model="living" :options="livingOptions" />
            </FilterField>
            <FilterField label="Sex">
              <Select v-model="sex" :options="sexOptions" />
            </FilterField>
            <FilterField label="Conflicting records">
              <Select v-model="conflicts" :options="yesNo" />
            </FilterField>
            <FilterField label="Missing a parent">
              <Select v-model="missingParents" :options="yesNo" />
            </FilterField>
            <FilterField label="Without a source">
              <Select v-model="unsourced" :options="yesNo" />
            </FilterField>
            <FilterField label="Research to-do">
              <Select v-model="research" :options="researchOptions" />
            </FilterField>
            <template #trailing>
              <Button
                variant="soft"
                size="toolbar"
                class="fam-close-filter"
                :class="{ 'fam-close-filter--on': close }"
                :icon-only="isPhone"
                aria-label="Close family"
                title="Only your close family"
                :aria-pressed="close ? 'true' : 'false'"
                @click="close = !close"
                ><template #icon
                  ><Icon><component :is="close ? icons.hearted : icons.heart" /></Icon></template
                ><template v-if="!isPhone">Close family</template></Button
              >
              <SelectChip v-model="sort" :options="sortOptions" aria-label="Sort people" />
            </template>
          </FilterToolbar>
        </CardContent></Card
      >

      <LoadFailure
        v-if="loadError"
        :message="loadError"
        :retrying="loading || restarting"
        @retry="start"
      />
      <Loading v-if="hasHome === null || (loading && !items.length)" label="Loading people…" />
      <Card v-else-if="!items.length && !loadError">
        <EmptyState
          v-if="closeEmpty"
          title="No close family yet"
          description="Add the people whose dates you want to keep in view: a heart on their page, or a few at once from your Home person's family."
        >
          <template #actions
            ><Button variant="primary" :disabled="!hasHome" @click="suggesting = true"
              ><template #icon
                ><Icon><icons.hearted /></Icon></template
              >Suggest from Home person</Button
            ></template
          >
          <p v-if="!hasHome" class="fam-close-hint">
            {{ SUGGEST_HINT }}
            <RouterLink class="ik-quiet-link" :to="{ path: '/people' }"
              >Find yourself in People</RouterLink
            >
          </p>
        </EmptyState>
        <EmptyState
          v-else-if="filtered"
          title="Nobody matches"
          description="Try another spelling or script, or clear a filter."
          compact
        />
        <EmptyState
          v-else
          title="No people yet"
          :description="
            auth.canWrite
              ? 'Start with yourself or the oldest relative you know.'
              : 'Nobody has been added to this archive.'
          "
        >
          <template v-if="auth.canWrite" #actions
            ><Button variant="primary" :disabled="archive.active" @click="adding = true"
              >Add person</Button
            ></template
          >
        </EmptyState>
      </Card>
      <Card v-else>
        <CardRows>
          <PersonRow v-for="person in items" :key="person.id" :person="person" />
        </CardRows>
      </Card>
      <AutoLoadMore :pager="pager" />
    </div>

    <AddPersonDrawer v-model:show="adding" :target="target" @saved="added" />
    <ImportDialog v-model:show="importing" @changed="pager.reset()" @duplicates="showDuplicates" />
    <CloseSuggestDialog v-model:show="suggesting" @added="pager.reset()" />
  </PageShell>
</template>

<style scoped>
.fam-close-filter--on {
  color: var(--color-brand);
}
.fam-close-hint {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--color-text-dim);
}
</style>
