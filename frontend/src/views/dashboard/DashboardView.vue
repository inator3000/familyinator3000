<script setup lang="ts">
import { type Component, computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  AddOutline,
  AlertCircleOutline,
  CalendarOutline,
  ImageOutline,
  ChevronForwardOutline,
  CopyOutline,
  CreateOutline,
  HelpOutline,
  PeopleOutline,
} from '@vicons/ionicons5'
import { Eyebrow, LoadFailure, TimeAgo } from '@inator/ui-kit'
import {
  Button,
  Icon,
  DashboardHeader,
  EmptyState,
  InlineNotice,
  Row,
  Loading,
  MetricCard,
  MetricGrid,
  Card,
  CardContent,
  CardRows,
  CardHeader,
  PageShell,
  PageAction,
  SelectChip,
  useRequestGate,
  useStoredChoice,
  requestFailureMessage,
} from '@inator/ui-kit/v2'
import { api } from '../../api/client'
import type { Dashboard, PersonSummary, UpcomingPage } from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import Portrait from '../../components/Portrait.vue'
import ProofMark from '../../components/ProofMark.vue'
import FamilyDiagram from '../../components/FamilyDiagram.vue'
import UpcomingRows from '../../components/UpcomingRows.vue'
import { localDay } from '../../lib/dates'
import { count, lifeLine } from '../../lib/people'
import {
  CARD_RANGE_KEY,
  CARD_RANGES,
  CARD_WHO_KEY,
  UPCOMING_WHO,
  CARD_ROWS,
  DEFAULT_CARD_RANGE,
  everyKindOff,
  upcomingNouns,
} from '../../lib/upcoming'
import { useFamilyDiagram } from '../../lib/familyDiagram'
import { useTreeSettingsStore } from '../../stores/treeSettings'
import { useAuthStore } from '../../stores/auth'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

const router = useRouter()
// The family diagram is drawn the way up the member's tree is.
const treeSettings = useTreeSettingsStore()
const auth = useAuthStore()

const board = shallowRef<Dashboard | null>(null)
/** The home person's family diagram, as on the person page. */
const {
  tree,
  failure: familyFailure,
  retrying: familyRetrying,
  retry: retryFamily,
  fetch: fetchFamily,
  use: showFamily,
} = useFamilyDiagram()
const loading = ref(true)
const failure = ref('')
const adding = ref(false)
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
    void loadUpcoming()
    showFamily(answer.home ? await fetchFamily(answer.home.person.id) : null)
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The dashboard could not be loaded')
  } finally {
    loading.value = false
  }
}
onMounted(load)

// Upcoming dates in the range kept on this device (Misaka 19771: it replaces On this day).
const upcomingDays = useStoredChoice(
  CARD_RANGE_KEY,
  CARD_RANGES.map((range) => range.value),
  DEFAULT_CARD_RANGE,
)
// Everyone's dates or only the member's Close family, kept on this device too.
const upcomingWho = useStoredChoice(
  CARD_WHO_KEY,
  UPCOMING_WHO.map((who) => who.value),
  'all',
)
const upcoming = shallowRef<UpcomingPage | null>(null)
const upcomingFailure = ref('')
// The card waits for the first answer, which may say every kind is off; after it, it stays.
const upcomingAnswered = ref(false)
const upcomingGate = useRequestGate()
async function loadUpcoming() {
  const request = upcomingGate.start()
  upcomingFailure.value = ''
  try {
    const answer = await api.upcoming({
      days: Number(upcomingDays.value),
      limit: CARD_ROWS,
      close: upcomingWho.value === 'close' ? true : undefined,
    })
    if (!request.isCurrent()) return
    upcoming.value = answer
    upcomingAnswered.value = true
  } catch (error) {
    if (!request.isCurrent()) return
    upcoming.value = null
    upcomingAnswered.value = true
    upcomingFailure.value = requestFailureMessage(error, 'Upcoming dates could not be loaded')
  }
}
watch([upcomingDays, upcomingWho], () => void loadUpcoming())
// «See all» opens the Timeline's Upcoming order on the same range (Misaka 19816: «T»).
const seeAllUpcoming = computed(() => ({
  path: '/timeline',
  query: {
    scope: 'everyone',
    upcoming: upcomingDays.value,
    close: upcomingWho.value === 'close' ? 'true' : undefined,
  },
}))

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
interface ResearchItem {
  key:
    | 'parents'
    | 'conflicts'
    | 'duplicates'
    | 'unsourced'
    | 'birth'
    | 'death'
    | 'photo'
    | 'names'
    | 'sex'
  count: number
  /** The bold part: "3 people", "12 facts". */
  lead: string
  text: string
  to: { path: string; query: Record<string, string> } | null
}
/** The rows without a list to open, by what they count. */
const ICONS: Partial<Record<ResearchItem['key'], Component>> = {
  conflicts: AlertCircleOutline,
  duplicates: CopyOutline,
  birth: CalendarOutline,
  death: CalendarOutline,
  photo: ImageOutline,
  names: CreateOutline,
  sex: HelpOutline,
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
      key: 'duplicates',
      count: r.possible_duplicates,
      lead: people(r.possible_duplicates),
      text: 'with a possible duplicate',
      to: null,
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
    {
      key: 'death',
      count: r.without_death,
      lead: people(r.without_death),
      text: 'deceased, with no death recorded',
      to: null,
    },
    {
      // The tree's research mode lists them (its Photo filter).
      key: 'photo',
      count: r.photo,
      lead: people(r.photo),
      text: 'without a photo or a recent one',
      to: null,
    },
    {
      key: 'names',
      count: r.names_to_add,
      lead: people(r.names_to_add),
      text: 'with a patronymic or a surname to add',
      to: null,
    },
    {
      key: 'sex',
      count: r.sex_unknown,
      lead: people(r.sex_unknown),
      text: 'whose sex is unknown',
      to: null,
    },
  ]
  // A check with nothing to do is left out; with none left, so is the card.
  return items.filter((item) => item.count > 0)
})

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
  void router.push(`/people/${person.id}`)
}
</script>

<template>
  <PageShell>
    <DashboardHeader :username="auth.user?.username ?? ''">
      <template #actions>
        <PageAction
          v-if="!empty && !adding"
          label="Add person"
          :disabled="archive.active"
          @click="adding = true"
        >
          <template #icon
            ><Icon aria-hidden="true"><AddOutline /></Icon></template
          >
        </PageAction>
      </template>
    </DashboardHeader>

    <Loading v-if="loading && !board" label="Loading…" />
    <LoadFailure
      v-else-if="failure && !board"
      :message="failure"
      :retrying="loading"
      @retry="load"
    />
    <Card v-else-if="empty"
      ><CardContent padding="even">
        <EmptyState
          title="No people yet"
          description="Start with yourself or the oldest relative you know; the tree grows from there."
        >
          <p class="home-note">
            Have a GEDCOM file?
            <RouterLink :to="{ path: '/people', query: { import: '1' } }"
              >Import it on People</RouterLink
            >.
          </p>
          <template #actions>
            <Button variant="primary" :disabled="archive.active" @click="adding = true"
              >Add person</Button
            >
          </template>
        </EmptyState>
      </CardContent></Card
    >

    <template v-else-if="board && totals">
      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>

      <div class="fam-grid fam-grid--main">
        <div class="fam-stack">
          <Card v-if="home"
            ><CardContent padding="even">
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
                    :to="`/people/${home.person.id}`"
                  >
                    {{ home.person.display_name }}
                  </RouterLink>
                  <div class="fam-row-sub home-person__life">{{ lifeLine(home.person) }}</div>
                </div>
              </div>
              <div v-if="tree || familyFailure" class="home-tree">
                <FamilyDiagram
                  :tree="tree"
                  :person-id="home.person.id"
                  :failure="familyFailure"
                  :retrying="familyRetrying"
                  @retry="retryFamily"
                  @add-parents="router.push(`/people/${home.person.id}`)"
                >
                  <template #line>
                    <div class="home-counts">{{ counts }}</div>
                  </template>
                </FamilyDiagram>
              </div>
              <div v-else class="home-counts">{{ counts }}</div>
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
            </CardContent></Card
          >
          <Card v-else
            ><CardHeader title="Choose your home person" />
            <CardContent>
              <p class="home-note"
                >The tree opens on them and the dashboard counts your ancestors. Who here is you?</p
              >
            </CardContent>
            <CardRows>
              <Row v-for="item in board.recent" :key="item.person.id" :interactive="false">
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
                  <Button
                    size="small"
                    :loading="choosing === item.person.id"
                    @click="chooseHome(item.person)"
                  >
                    This is me
                  </Button>
                </template>
              </Row>
            </CardRows></Card
          >

          <Card
            ><CardHeader
              title="Archive"
              :hint="`${count(totals.generations, 'generation', 'generations')} · ${span}`"
            /><CardContent>
              <MetricGrid :columns="3" :mobile-columns="2">
                <MetricCard label="People" :value="totals.people" />
                <MetricCard label="Families" :value="totals.families" />
                <MetricCard label="Events" :value="totals.events" />
                <MetricCard label="Living" :value="totals.living" />
                <MetricCard label="Sources" :value="totals.sources" />
                <!-- The span itself is the header's hint (Misaka 19138). -->
                <MetricCard label="Years" :value="years" />
              </MetricGrid>
            </CardContent></Card
          >
        </div>

        <div class="fam-stack">
          <!-- Waits for its answer: with every kind off in Settings there is no card at all. -->
          <Card v-if="upcomingAnswered && !(upcoming && everyKindOff(upcoming))"
            ><CardHeader title="Upcoming">
              <template #actions>
                <SelectChip
                  v-model="upcomingWho"
                  :options="UPCOMING_WHO"
                  aria-label="Whose dates"
                />
                <SelectChip
                  v-model="upcomingDays"
                  :options="CARD_RANGES"
                  aria-label="How far ahead"
                />
              </template>
            </CardHeader><CardContent
              v-if="upcomingFailure || (upcoming && !upcoming.items.length)"
            >
              <LoadFailure
                v-if="upcomingFailure"
                :message="upcomingFailure"
                @retry="loadUpcoming"
              />
              <p v-else-if="upcoming && !upcoming.items.length" class="home-note"
                >No {{ upcomingNouns(upcoming) }}
                {{ upcomingWho === 'close' ? 'in your close family ' : '' }}in the next
                {{ upcoming.days }}
                days.
                <template v-if="upcomingWho === 'close'">
                  <RouterLink
                    class="fam-quiet-link"
                    :to="{ path: '/people', query: { close: 'true' } }"
                    >Your close family</RouterLink
                  ></template
                ></p
              >
            </CardContent>
            <UpcomingRows v-else-if="upcoming" :items="upcoming.items" />
            <CardContent v-if="upcoming && upcoming.total > CARD_ROWS">
              <div class="home-see-all">
                <Button size="small" variant="quiet" :to="seeAllUpcoming">
                  See all {{ upcoming.total }}
                </Button>
              </div>
            </CardContent></Card
          >

          <Card v-if="research.length"
            ><CardHeader title="Research to-do" />
            <CardRows>
              <template v-for="item in research" :key="item.key">
                <Row v-if="item.to" :to="item.to">
                  <template #leading>
                    <span v-if="item.key === 'unsourced'" class="home-mark"
                      ><ProofMark state="unconfirmed" :size="16" /></span
                    >
                    <Icon
                      aria-hidden="true"
                      v-else
                      :size="18"
                      :class="item.key === 'conflicts' ? 'home-conflict' : 'home-dim'"
                      ><component
                        :is="item.key === 'conflicts' ? AlertCircleOutline : PeopleOutline"
                      /></Icon
                    >
                  </template>
                  <span class="fam-row-title"><b>{{ item.lead }}</b> {{ item.text }}</span>
                  <template #trailing
                    ><Icon aria-hidden="true" class="home-dim" :size="16"
                      ><component :is="ChevronForwardOutline" /></Icon
                    ></template
                  >
                </Row>
                <Row v-else :interactive="false">
                  <template #leading>
                    <span v-if="item.key === 'unsourced'" class="home-mark"
                      ><ProofMark state="unconfirmed" :size="16" /></span
                    >
                    <Icon aria-hidden="true" v-else :size="18" class="home-dim"
                      ><component :is="ICONS[item.key] ?? PeopleOutline" /></Icon
                    >
                  </template>
                  <span class="fam-row-title"><b>{{ item.lead }}</b> {{ item.text }}</span>
                </Row>
              </template>
            </CardRows></Card
          >
          <Card
            ><CardHeader title="Recently edited" />
            <CardRows>
              <Row
                v-for="item in board.recent"
                :key="item.person.id"
                :to="`/people/${item.person.id}`"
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
              </Row>
            </CardRows></Card
          >
        </div>
      </div>
    </template>

    <AddPersonDrawer v-model:show="adding" :target="target" @saved="saved" />
  </PageShell>
</template>

<style scoped>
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
/* The places in full wrap rather than cut. */
.home-person__life {
  overflow-wrap: anywhere;
}
.home-tree {
  --fam-diagram-line-gap: 10px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--color-divider);
}
.home-counts {
  margin-top: 10px;
  font-size: 12px;
  color: var(--color-text-dim);
}
.home-tree .home-counts {
  margin-top: 0;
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
  margin: 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.home-mark {
  display: inline-flex;
  width: 18px;
  justify-content: center;
}
.home-when {
  font-size: 12px;
  color: var(--color-text-dim);
  white-space: nowrap;
}
.home-see-all {
  display: flex;
  justify-content: flex-end;
  margin-top: 6px;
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
