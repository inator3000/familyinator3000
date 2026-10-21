<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { useRouter } from 'vue-router'
import { NIcon } from 'naive-ui'
import {
  AlertCircleOutline,
  CalendarOutline,
  ChevronForwardOutline,
  CloudUploadOutline,
  GitNetworkOutline,
  HeartOutline,
  PeopleOutline,
} from '@vicons/ionicons5'
import {
  ActionButton,
  DashboardHeader,
  EmptyState,
  Eyebrow,
  InlineNotice,
  InteractiveRow,
  LoadingState,
  MetricCard,
  MetricGrid,
  PageCard,
  PageShell,
  ResponsivePageAction,
  SearchInput,
  SectionHeader,
  SoftButton,
  TimeAgo,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type { Dashboard, PersonSummary, Tree } from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import ImportDialog from '../../components/imports/ImportDialog.vue'
import Portrait from '../../components/Portrait.vue'
import ProofMark from '../../components/ProofMark.vue'
import TreeCanvas from '../../components/TreeCanvas.vue'
import { dayAndMonth, localDay } from '../../lib/dates'
import { count, givenName, lifeLine, shortName } from '../../lib/people'
import { placeShort } from '../../lib/places'
import { FAMILY_SCOPE_WINDOW, familyScope } from '../../lib/treeScope'
import { useTreeSettingsStore } from '../../stores/treeSettings'
import { useIsMobile } from '../../lib/viewport'
import { useAuthStore } from '../../stores/auth'

const router = useRouter()
// The family diagram is drawn the way up the member's tree is.
const treeSettings = useTreeSettingsStore()
const auth = useAuthStore()
const isMobile = useIsMobile()

const board = shallowRef<Dashboard | null>(null)
const tree = shallowRef<Tree | null>(null)
const loading = ref(true)
const failure = ref('')
const query = ref('')
const adding = ref(false)
const importing = ref(false)
const target: AddTarget = { anchor: null, relation: null }
const choosing = ref<string | null>(null)
// The browser's date when the board was asked for; the server answers for it.
let loadedDay = ''

async function load() {
  loading.value = true
  failure.value = ''
  loadedDay = localDay()
  try {
    const [answer] = await Promise.all([api.dashboard(), treeSettings.ensure()])
    board.value = answer
    tree.value = answer.home
      ? familyScope(await api.tree({ focus: answer.home.person.id, ...FAMILY_SCOPE_WINDOW }))
      : null
  } catch (error) {
    failure.value = requestFailureMessage(error, 'Home could not be loaded')
  } finally {
    loading.value = false
  }
}
onMounted(load)

// A page left open past midnight asks again when it is looked at.
function onVisible() {
  if (document.visibilityState === 'visible' && localDay() !== loadedDay) void load()
}
onMounted(() => document.addEventListener('visibilitychange', onVisible))
onBeforeUnmount(() => document.removeEventListener('visibilitychange', onVisible))

const empty = computed(() => board.value?.totals.people === 0)
const home = computed(() => board.value?.home ?? null)
const totals = computed(() => board.value?.totals)
const span = computed(() => {
  const t = totals.value
  if (!t?.first_birth_year) return '—'
  return t.first_birth_year === t.last_birth_year
    ? String(t.first_birth_year)
    : `${t.first_birth_year}–${t.last_birth_year}`
})
const years = computed(() => {
  const t = totals.value
  return t?.first_birth_year && t.last_birth_year ? t.last_birth_year - t.first_birth_year : '—'
})
const COVERAGE = ['Parents', 'Grandparents', 'Great-grand.', '2× great', '3× great']
const coverage = computed(() =>
  (board.value?.coverage ?? []).map((item) => ({
    ...item,
    label: COVERAGE[item.generation - 1] ?? `${item.generation - 2}× great`,
  })),
)
const counts = computed(() => {
  const h = home.value
  if (!h) return ''
  return [
    count(h.parents, 'parent', 'parents'),
    count(h.partners, 'partner', 'partners'),
    count(h.children, 'child', 'children'),
  ].join(' · ')
})
// The day the server matched On this day to, so the header and the list agree.
const today = computed(() => (board.value ? dayAndMonth(board.value.today) : ''))

function dayText(item: Dashboard['on_this_day'][number]): string {
  const [first, second] = item.people
  if (!first) return ''
  if (item.kind === 'anniversary') {
    return second
      ? `${givenName(first)} and ${givenName(second)} married ${item.years} years ago`
      : `${givenName(first)} married ${item.years} years ago`
  }
  if (item.kind === 'birthday') return `${shortName(first)} turns ${item.years} today`
  return `${shortName(first)} was born ${item.years} years ago`
}

interface ResearchItem {
  key: 'parents' | 'conflicts' | 'unsourced' | 'birth'
  count: number
  /** The bold part: "3 people", "12 facts". */
  lead: string
  text: string
  to: { path: string; query: Record<string, string> } | null
}
const research = computed(() => {
  const r = board.value?.research
  if (!r) return []
  const people = (n: number) => count(n, 'person', 'people')
  const items: ResearchItem[] = [
    {
      key: 'parents',
      count: r.missing_parents,
      lead: people(r.missing_parents),
      text: 'missing a parent',
      to: { path: '/people', query: { missing_parents: 'true' } },
    },
    {
      key: 'conflicts',
      count: r.with_conflicts,
      lead: people(r.with_conflicts),
      text: 'with conflicting records',
      to: { path: '/people', query: { conflicts: 'true' } },
    },
    {
      key: 'unsourced',
      count: r.unsourced_facts,
      lead: count(r.unsourced_facts, 'fact', 'facts'),
      text: `without a source · in ${people(r.unsourced_people)}`,
      to: { path: '/people', query: { unsourced: 'true' } },
    },
    {
      key: 'birth',
      count: r.without_birth_date,
      lead: people(r.without_birth_date),
      text: 'without a birth date',
      to: null,
    },
  ]
  return items
})

function search() {
  const q = query.value.trim()
  void router.push({ path: '/people', query: q ? { q } : {} })
}

async function chooseHome(person: PersonSummary) {
  choosing.value = person.id
  try {
    await api.setHomePerson(person.id)
    await load()
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The home person could not be set')
  } finally {
    choosing.value = null
  }
}

function saved(person: PersonSummary) {
  void router.push(`/person/${person.id}`)
}
</script>

<template>
  <PageShell :padding-bottom="96">
    <DashboardHeader :username="auth.user?.username ?? ''">
      <template #actions>
        <SoftButton
          v-if="!empty && auth.canWrite"
          :icon-only="isMobile"
          aria-label="Import GEDCOM"
          @click="importing = true"
        >
          <template #icon><n-icon :component="CloudUploadOutline" /></template>
          <template v-if="!isMobile">Import GEDCOM</template>
        </SoftButton>
        <ResponsivePageAction
          v-if="!empty"
          label="Add person"
          :floating-hidden="adding"
          @click="adding = true"
        />
      </template>
    </DashboardHeader>

    <LoadingState v-if="loading && !board" label="Loading…" />
    <InlineNotice v-else-if="failure && !board" tone="error">{{ failure }}</InlineNotice>
    <PageCard v-else-if="empty">
      <EmptyState
        title="No people yet"
        description="Start with yourself or the oldest relative you know; the tree grows from there."
      >
        <template #actions>
          <ActionButton @click="adding = true">Add person</ActionButton>
          <SoftButton @click="importing = true">Import GEDCOM</SoftButton>
        </template>
      </EmptyState>
    </PageCard>

    <template v-else-if="board && totals">
      <form class="home-search" role="search" @submit.prevent="search">
        <SearchInput
          v-model="query"
          size="large"
          placeholder="Search people in any script…"
          aria-label="Search people"
        />
      </form>
      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>

      <div class="fam-grid fam-grid--main">
        <div class="fam-stack">
          <PageCard v-if="home">
            <div class="home-person">
              <Portrait
                :id="home.person.id"
                :url="home.person.portrait_url"
                :size="56"
                shape="rounded"
              />
              <div class="home-person__copy">
                <Eyebrow>Home person · you</Eyebrow>
                <RouterLink
                  class="home-person__name fam-ellipsis"
                  :to="`/person/${home.person.id}`"
                >
                  {{ home.person.display_name }}
                </RouterLink>
                <div class="fam-row-sub home-person__life">{{ lifeLine(home.person) }}</div>
              </div>
              <SoftButton
                size="small"
                class="home-person__open"
                :to="{ path: '/tree', query: { focus: home.person.id } }"
                :icon-only="isMobile"
                aria-label="Open tree"
              >
                <template #icon><n-icon :component="GitNetworkOutline" /></template>
                <template v-if="!isMobile">Open tree</template>
              </SoftButton>
            </div>
            <div v-if="tree" class="home-tree">
              <TreeCanvas
                :tree="tree"
                mode="mini"
                :compact="isMobile"
                :selected="home.person.id"
                :newer-on-top="treeSettings.newerOnTop"
                :sides="treeSettings.familySides"
                @select="(id) => router.push(`/person/${id}`)"
                @refocus="(id) => router.push(`/person/${id}`)"
                @add-parents="router.push(`/person/${home.person.id}`)"
                @expand="(r) => router.push({ path: '/tree', query: { focus: r.personId } })"
              />
            </div>
            <div class="home-counts">{{ counts }}</div>
            <div
              v-if="coverage.length"
              class="coverage"
              aria-label="Known ancestors per generation"
            >
              <div v-for="item in coverage" :key="item.generation" class="coverage__item">
                <span class="coverage__bar"
                  ><i :style="{ width: `${(item.known / item.of) * 100}%` }" /></span
                >
                <span class="coverage__label fam-ellipsis">{{ item.label }}</span>
                <b class="coverage__count">{{ item.known }}/{{ item.of }}</b>
              </div>
            </div>
          </PageCard>
          <PageCard v-else>
            <SectionHeader title="Choose your home person" size="sm" />
            <p class="home-note"
              >The tree opens on them and Home counts your ancestors. Who here is you?</p
            >
            <div class="fam-rows home-rows">
              <InteractiveRow
                v-for="(item, index) in board.recent"
                :key="item.person.id"
                :last="index === board.recent.length - 1"
                :interactive="false"
              >
                <template #leading
                  ><Portrait
                    :id="item.person.id"
                    :url="item.person.portrait_url"
                    :size="30"
                  /></template
                >
                <span class="fam-row-title fam-ellipsis">{{ item.person.display_name }}</span>
                <span class="fam-row-sub fam-ellipsis fam-years">{{ item.person.lifespan }}</span>
                <template #trailing>
                  <SoftButton
                    size="tiny"
                    :loading="choosing === item.person.id"
                    @click="chooseHome(item.person)"
                  >
                    This is me
                  </SoftButton>
                </template>
              </InteractiveRow>
            </div>
          </PageCard>

          <PageCard>
            <SectionHeader
              title="Archive"
              :hint="`${totals.generations} generations · ${span}`"
              size="sm"
            />
            <MetricGrid :columns="3" :mobile-columns="2" class="home-totals">
              <MetricCard label="People" :value="totals.people" />
              <MetricCard label="Families" :value="totals.families" />
              <MetricCard label="Events" :value="totals.events" />
              <MetricCard label="Living" :value="totals.living" />
              <MetricCard label="Sources" :value="totals.sources" />
              <MetricCard label="Years" :value="years">
                <template #meta>births {{ span }}</template>
              </MetricCard>
            </MetricGrid>
          </PageCard>
        </div>

        <div class="fam-stack">
          <PageCard>
            <SectionHeader title="On this day" :hint="today" size="sm" />
            <p v-if="!board.on_this_day.length" class="home-note"
              >Nobody was born or married on this day.</p
            >
            <div v-else class="fam-rows home-rows">
              <InteractiveRow
                v-for="(item, index) in board.on_this_day"
                :key="item.event_id"
                :last="index === board.on_this_day.length - 1"
                @activate="router.push(`/person/${item.people[0]!.id}`)"
              >
                <template #leading>
                  <span class="home-day-icon">
                    <n-icon
                      :component="item.kind === 'anniversary' ? HeartOutline : CalendarOutline"
                      size="16"
                    />
                  </span>
                </template>
                <span class="fam-row-title">{{ dayText(item) }}</span>
                <span class="fam-row-sub fam-ellipsis">
                  {{ item.date
                  }}<template v-if="placeShort(item.place, item.place_text)">
                    · {{ placeShort(item.place, item.place_text) }}</template
                  >
                </span>
              </InteractiveRow>
            </div>
          </PageCard>

          <PageCard>
            <SectionHeader title="Research to-do" size="sm" />
            <div class="fam-rows home-rows">
              <template v-for="(item, index) in research" :key="item.key">
                <InteractiveRow
                  v-if="item.to && item.count"
                  :last="index === research.length - 1"
                  @activate="router.push(item.to)"
                >
                  <template #leading>
                    <span v-if="item.key === 'unsourced'" class="home-mark"
                      ><ProofMark state="unconfirmed" :size="16" /></span
                    >
                    <n-icon
                      v-else
                      :component="item.key === 'conflicts' ? AlertCircleOutline : PeopleOutline"
                      size="18"
                      :class="item.key === 'conflicts' ? 'home-conflict' : 'home-dim'"
                    />
                  </template>
                  <span class="fam-row-title"><b>{{ item.lead }}</b> {{ item.text }}</span>
                  <template #trailing
                    ><n-icon
                      class="home-dim"
                      :component="ChevronForwardOutline"
                      size="16"
                    /></template
                  >
                </InteractiveRow>
                <InteractiveRow v-else :last="index === research.length - 1" :interactive="false">
                  <template #leading>
                    <span v-if="item.key === 'unsourced'" class="home-mark"
                      ><ProofMark state="unconfirmed" :size="16" /></span
                    >
                    <n-icon
                      v-else
                      :component="item.key === 'conflicts' ? AlertCircleOutline : item.key === 'birth' ? CalendarOutline : PeopleOutline"
                      size="18"
                      class="home-dim"
                    />
                  </template>
                  <span class="fam-row-title"><b>{{ item.lead }}</b> {{ item.text }}</span>
                </InteractiveRow>
              </template>
            </div>
          </PageCard>
          <PageCard>
            <SectionHeader title="Recently edited" size="sm" />
            <div class="fam-rows home-rows">
              <InteractiveRow
                v-for="(item, index) in board.recent"
                :key="item.person.id"
                :last="index === board.recent.length - 1"
                @activate="router.push(`/person/${item.person.id}`)"
              >
                <template #leading
                  ><Portrait
                    :id="item.person.id"
                    :url="item.person.portrait_url"
                    :size="30"
                  /></template
                >
                <span class="fam-row-title fam-ellipsis">{{ item.person.display_name }}</span>
                <span class="fam-row-sub fam-ellipsis fam-years">{{ item.person.lifespan }}</span>
                <template #trailing
                  ><TimeAgo class="home-when" :value="item.updated_at" /></template
                >
              </InteractiveRow>
            </div>
          </PageCard>
        </div>
      </div>
    </template>

    <AddPersonDrawer v-model:show="adding" :target="target" @saved="saved" />
    <ImportDialog v-model:show="importing" @changed="load" />
  </PageShell>
</template>

<style scoped>
.home-search {
  margin-bottom: var(--inator-page-section-gap, 16px);
}
.home-person {
  display: flex;
  align-items: center;
  gap: 14px;
}
.home-person__copy {
  flex: 1 1 auto;
  min-width: 0;
}
.home-person__name {
  margin-top: 2px;
  font-size: 16px;
  font-weight: 600;
  color: var(--color-text-strong);
  text-decoration: none;
}
.home-person__name:hover {
  color: var(--color-brand);
}
/* The places in full wrap rather than cut, and never squeeze the button. */
.home-person__life {
  overflow-wrap: anywhere;
}
.home-person__open {
  flex: none;
}
.home-tree {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--color-divider);
}
.home-counts {
  margin-top: 10px;
  font-size: 12px;
  color: var(--color-text-dim);
}
.coverage {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.coverage__bar {
  display: block;
  height: 4px;
  overflow: hidden;
  background: var(--color-surface-2);
  border-radius: 2px;
}
.coverage__bar i {
  display: block;
  height: 100%;
  background: var(--color-brand);
  border-radius: 2px;
}
.coverage__item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-areas: 'bar bar' 'label count';
  gap: 5px 4px;
  min-width: 0;
}
.coverage__bar {
  grid-area: bar;
}
.coverage__label {
  grid-area: label;
  font-size: 11px;
  color: var(--color-text-muted);
}
.coverage__count {
  grid-area: count;
  font-size: 11px;
  font-weight: 600;
  color: var(--color-text-strong);
  font-variant-numeric: tabular-nums;
}
.home-note {
  margin: 10px 0 4px;
  font-size: 13px;
  color: var(--color-text-muted);
}
.home-rows {
  margin: 6px -6px 0;
}
.home-mark {
  display: inline-flex;
  width: 18px;
  justify-content: center;
}
.home-totals {
  margin-top: 12px;
}
.home-when {
  font-size: 12px;
  color: var(--color-text-dim);
  white-space: nowrap;
}
.home-day-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: var(--color-brand);
  background: var(--color-brand-soft);
  border-radius: 50%;
}
.home-conflict {
  color: var(--fam-conflict);
}
.home-dim {
  color: var(--color-text-dim);
}
@media (max-width: 767px) {
  .coverage {
    grid-template-columns: minmax(0, 1fr);
    gap: 8px;
  }
  .coverage__item {
    grid-template-columns: 112px minmax(0, 1fr) 44px;
    grid-template-areas: 'label bar count';
    align-items: center;
    gap: 10px;
  }
  .coverage__count {
    text-align: right;
  }
}
</style>
