<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  Button,
  ActionMenu,
  AutoLoadMore,
  Field,
  InlineNotice,
  Loading,
  Modal,
  ModalFooter,
  Card,
  PageShell,
  CardHeader,
  SegmentedPicker,
  ToneChip,
  useStoredChoice,
  Icon,
  CardContent,
  Eyebrow,
  useAsyncAction,
  useRequestGate,
  icons,
} from '@inator3000/ui-kit/v2'
import { requestFailureMessage } from '@inator3000/ui-kit/api'
import { api } from '../../api/client'
import type { PersonSummary, PlaceMerged, PlaceRecord, PlaceSummary } from '../../api/contracts'
import DateText from '../../components/DateText.vue'
import PlaceDrawer from '../../components/PlaceDrawer.vue'
import PlacePhotos from '../../components/PlacePhotos.vue'
import PlaceSearchPick from '../../components/PlaceSearchPick.vue'
import ProofMark from '../../components/ProofMark.vue'
import RecordPageState from '../../components/RecordPageState.vue'
import SourceBadge from '../../components/SourceBadge.vue'
import { count } from '../../lib/people'
import {
  coordinatesText,
  countsText,
  jurisdictionName,
  placeWithin,
  placeLines,
  placeMergeLines,
  placePath,
  placeProblems,
  placeInUse,
  placeTypeIcon,
  placeTypeLabel,
  validText,
} from '../../lib/places'
import { eventPath } from '../../lib/events'
import { usePlaceRows } from '../../lib/placeRows'
import { PROOF_LABELS } from '../../lib/sources'
import { useIsMobile, useOneColumn } from '../../lib/viewport'
import { useRecordPage } from '../../lib/recordPage'
import { useAuthStore } from '../../stores/auth'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()
// A viewer reads: no page offers what the server would refuse.
const auth = useAuthStore()

const router = useRouter()
const isMobile = useIsMobile()

/** A long note unfolded with "More"; folded again on the next place. */
const noteOpen = ref(false)
const {
  id,
  record: place,
  loading,
  failure,
  notFound,
  load,
} = useRecordPage<PlaceRecord>({
  load: async (placeId, request) => ({ record: await api.place(placeId, request) }),
  failure: 'This place could not be loaded',
  title: (record) => record.name,
  path: placePath,
  cleared: () => {
    noteOpen.value = false
  },
})
const editing = ref(false)
const p = computed(() => place.value)

type Section = 'note' | 'events' | 'inside' | 'photos' | 'names' | 'lies' | 'lived' | 'sources'
// Like the person page: the long reading on the left, the photos and the short facts on the
// right.
const COLUMNS: Section[][] = [
  ['note', 'events', 'inside'],
  ['photos', 'names', 'lies', 'lived', 'sources'],
]
// Where the grid is one column (a phone, a tablet upright): the note, then the photos and
// short facts, then the lists. The columns give way to it (`display: contents`) rather than
// being drawn again, so the same cards stay mounted and an open photo viewer or upload
// survives a rotation.
const ONE_COLUMN: Section[] = [
  'note',
  'photos',
  'names',
  'lies',
  'events',
  'inside',
  'lived',
  'sources',
]
const oneColumn = useOneColumn()
const columnStyle = computed(() => (oneColumn.value ? { display: 'contents' } : undefined))
const sectionStyle = (section: Section) =>
  oneColumn.value ? { order: ONE_COLUMN.indexOf(section) } : undefined
const summary = computed(() => {
  const record = p.value
  if (!record) return ''
  const parts = [count(record.events, 'event', 'events'), count(record.people, 'person', 'people')]
  if (record.children) parts.push(count(record.children, 'place inside', 'places inside'))
  return parts.join(' · ')
})
// A note longer than six lines (a house's history) starts folded, so the page below stays in
// reach. Whether it is depends on the column's width, so the folded note is measured, on
// first show and whenever its width changes: a note that fits shows whole, with no More.
const noteEl = ref<HTMLElement | null>(null)
const noteClipped = ref(false)
function measureNote() {
  const el = noteEl.value
  if (!el || noteOpen.value) return
  noteClipped.value = el.scrollHeight > el.clientHeight + 1
}
let noteObserver: ResizeObserver | null = null
watch(
  noteEl,
  (el) => {
    noteObserver?.disconnect()
    noteObserver = null
    noteClipped.value = false
    if (!el) return
    measureNote()
    if (typeof ResizeObserver !== 'undefined') {
      noteObserver = new ResizeObserver(measureNote)
      noteObserver.observe(el)
    }
  },
  { flush: 'post' },
)
watch([() => p.value?.note, noteOpen], measureNote, { flush: 'post' })
onBeforeUnmount(() => noteObserver?.disconnect())
// The page brings the first rows of each list; "Show more" asks for the next ones.
const dated = reactive(
  usePlaceRows(
    () => p.value && { items: p.value.events_here, cursor: p.value.events_cursor },
    (cursor, init) => api.placeEvents(id.value, { cursor }, init),
  ),
)
const byPerson = reactive(
  usePlaceRows(
    () => p.value && { items: p.value.people_here, cursor: p.value.people_cursor },
    (cursor, init) => api.placePeople(id.value, { cursor }, init),
  ),
)
function livedRows(part: 'born' | 'married' | 'died') {
  return reactive(
    usePlaceRows<PersonSummary>(
      () => p.value && { items: p.value[`${part}_here`], cursor: p.value[`${part}_cursor`] },
      async (cursor, init) => {
        const page = await api.placePeople(id.value, { part, cursor }, init)
        return { ...page, items: page.items.map((row) => row.person) }
      },
    ),
  )
}
const LIVED = [
  { title: 'Born here', rows: livedRows('born') },
  { title: 'Married here', rows: livedRows('married') },
  { title: 'Died here', rows: livedRows('died') },
]
const lived = computed(() => LIVED.filter((group) => group.rows.items.length))
/** Nothing points at it: no events here or inside, no places inside, no sources made here. */
const unused = computed(() => {
  const record = p.value
  return !!record && !record.events && !record.children && !record.sources.length
})
/** The header's actions; on a phone they sit in "...". Delete only while nothing uses the place. */
const menu = computed(() => [
  { label: 'Edit', key: 'edit' },
  { label: 'Merge into another place', key: 'merge' },
  ...(unused.value ? [{ label: 'Delete', key: 'delete' }] : []),
])
function onMenu(key: string | number) {
  if (key === 'edit') editing.value = true
  else if (key === 'merge') askMerge()
  else if (key === 'delete') askDelete()
}

/** Events here as one list by date (each once, a marriage with both partners) or by person. */
const EVENTS_BY = [
  { value: 'date', label: 'By date' },
  { value: 'person', label: 'By person' },
]
const eventsBy = useStoredChoice('familyinator.place.events', ['date', 'person'], 'date')

function eventPlace(
  event: PlaceRecord['people_here'][number]['events'][number] | PlaceRecord['events_here'][number],
) {
  return placeLines(event.place, event.place_text)
}
function personLine(person: PersonSummary): string {
  return person.lifespan ? `${person.display_name}, ${person.lifespan}` : person.display_name
}

function saved(record: PlaceRecord) {
  place.value = record
}

// -- delete -------------------------------------------------------------------------

const confirming = ref(false)
const deleteFailure = ref('')
/** What uses it, from the server's 409 (the page was out of date). */
const inUse = ref<{ events: number; sources: number; children: number } | null>(null)

function askDelete() {
  deleteFailure.value = ''
  inUse.value = null
  confirming.value = true
}

const deleteText = computed(() => {
  const record = p.value
  if (!record) return ''
  const goes = countsText([
    [record.names.length, 'name', 'names'],
    [record.parents.length, 'jurisdiction', 'jurisdictions'],
  ])
  return `${record.name} goes with its ${goes}. Nothing uses it.`
})

const inUseText = computed(() => {
  const found = inUse.value
  if (!found) return ''
  const what = countsText([
    [found.events, 'event', 'events'],
    [found.sources, 'source', 'sources'],
    [found.children, 'place inside', 'places inside'],
  ])
  return `${p.value?.name ?? 'This place'} is in use: ${what || 'something points at it'}. Merge it into another place instead.`
})

const { pending: deleting, run: remove } = useAsyncAction(async () => {
  const record = p.value
  if (!record) return
  deleteFailure.value = ''
  try {
    await api.deletePlace(record.id)
    confirming.value = false
    void router.push('/places')
  } catch (error) {
    const found = placeInUse(error)
    if (found) {
      inUse.value = found
      await load()
    } else {
      deleteFailure.value = requestFailureMessage(error, 'The place could not be deleted')
    }
  }
})

function mergeInstead() {
  confirming.value = false
  askMerge()
}

// -- merge --------------------------------------------------------------------------

const merging = ref(false)
const target = shallowRef<PlaceSummary | null>(null)
/** The server's own run of the merge, rolled back: what the dialog says is what happens. */
const preview = shallowRef<PlaceMerged | null>(null)
const previewGate = useRequestGate({ abortable: true })
const checking = ref(false)
const mergeError = ref('')
const mergeFailure = ref('')
let mergeOpening = 0

function askMerge() {
  mergeOpening++
  dropTarget()
  merging.value = true
}
function dropTarget() {
  previewGate.invalidate()
  target.value = null
  preview.value = null
  checking.value = false
  mergeError.value = ''
  mergeFailure.value = ''
}
function showMergeFailure(error: unknown, otherwise: string) {
  const at = placeProblems(error).into
  if (at) mergeError.value = at
  else mergeFailure.value = requestFailureMessage(error, otherwise)
}
async function pickTarget(found: PlaceSummary) {
  const record = p.value
  if (!record) return
  dropTarget()
  target.value = found
  const request = previewGate.start()
  checking.value = true
  try {
    const answer = await api.previewPlaceMerge(record.id, found.id, { signal: request.signal })
    if (request.isCurrent()) preview.value = answer
  } catch (error) {
    if (request.isCurrent()) showMergeFailure(error, 'The merge could not be checked')
  } finally {
    if (request.isCurrent()) checking.value = false
  }
}
const mergeLines = computed(() =>
  p.value && target.value && preview.value
    ? placeMergeLines(p.value, target.value, preview.value)
    : null,
)

const { pending: mergePending, run: merge } = useAsyncAction(async () => {
  const record = p.value
  const into = target.value
  if (!record || !into || !preview.value) return
  const mine = mergeOpening
  mergeError.value = ''
  mergeFailure.value = ''
  try {
    const merged = await api.mergePlace(record.id, into.id)
    if (mine !== mergeOpening) return
    merging.value = false
    await router.replace(placePath(merged.id))
  } catch (error) {
    if (mine === mergeOpening) showMergeFailure(error, 'The places could not be merged')
  }
})
</script>

<template>
  <PageShell>
    <RecordPageState
      :shown="!!p"
      :loading="loading"
      :failure="failure"
      :not-found="notFound"
      gone="This place may have been merged or deleted."
      list="/places"
      list-label="All places"
      @retry="load"
    >
      <div v-if="p" class="fam-stack">
        <Card
          ><CardContent padding="even">
            <div class="place-head" :class="{ 'place-head--phone': isMobile }">
              <span class="place-head__icon" aria-hidden="true">
                <Icon :size="22"><component :is="placeTypeIcon(p.type)" /></Icon>
              </span>
              <div class="place-head__copy">
                <div class="place-head__lead">
                  <Eyebrow>Place · {{ placeTypeLabel(p.type) }}</Eyebrow>
                  <h1 class="place-head__title">{{ p.name }}</h1>
                </div>
                <!-- A phone: only the eyebrow and the title beside the icon; this runs the card's
                 full width under them. -->
                <div class="place-head__more">
                  <div v-if="placeWithin(p)" class="place-head__where">
                    {{ placeWithin(p) }}
                  </div>
                  <div v-if="coordinatesText(p.latitude, p.longitude)" class="place-head__summary">
                    {{ coordinatesText(p.latitude, p.longitude) }}
                  </div>
                  <div class="place-head__summary">{{ summary }}</div>
                </div>
              </div>
              <div v-if="auth.canWrite" class="place-head__actions">
                <ActionMenu
                  v-if="isMobile"
                  variant="quiet"
                  :options="menu"
                  aria-label="Place actions"
                  :disabled="archive.active"
                  @select="onMenu"
                />
                <template v-else>
                  <Button
                    variant="quiet"
                    icon-only
                    size="medium"
                    aria-label="Edit"
                    title="Edit"
                    :disabled="archive.active"
                    @click="editing = true"
                    ><template #icon
                      ><Icon><icons.edit /></Icon></template
                    ></Button
                  >
                  <Button
                    variant="quiet"
                    icon-only
                    size="medium"
                    aria-label="Merge into another place"
                    title="Merge into another place"
                    :disabled="archive.active"
                    @click="askMerge"
                    ><template #icon
                      ><Icon><icons.merge /></Icon></template
                    ></Button
                  >

                  <Button
                    v-if="unused"
                    variant="quiet"
                    title="Delete"
                    icon-only
                    tone="danger"
                    aria-label="Delete"
                    :disabled="archive.active"
                    @click="askDelete"
                  >
                    <template #icon
                      ><Icon><component :is="icons.delete" /></Icon></template
                    >
                  </Button>
                </template>
              </div>
            </div>
          </CardContent></Card
        >

        <!-- Two columns like the person page; one below 900 px (see COLUMNS and ONE_COLUMN). -->
        <div class="fam-grid fam-grid--wide">
          <div
            v-for="(column, index) in COLUMNS"
            :key="index"
            class="fam-stack"
            :style="columnStyle"
          >
            <template v-for="section in column" :key="section">
              <Card v-if="section === 'note' && p.note?.trim()" :style="sectionStyle(section)">
                <CardHeader title="Note" />
                <CardContent>
                  <p
                    id="place-note"
                    :ref="(el) => (noteEl = el as HTMLElement | null)"
                    class="place-note"
                    :class="{
                  'place-note--folded': !noteOpen,
                  'place-note--clipped': !noteOpen && noteClipped,
                }"
                    >{{
                      p.note
                    }}</p
                  >
                  <Button
                    v-if="noteClipped || noteOpen"
                    class="place-note__more"
                    size="small"
                    aria-controls="place-note"
                    :aria-expanded="noteOpen"
                    @click="noteOpen = !noteOpen"
                    >{{
                      noteOpen ? 'Less' : 'More'
                    }}</Button
                  >
                </CardContent></Card
              >
              <Card v-else-if="section === 'events'" :style="sectionStyle(section)">
                <CardHeader title="Events here" :aside="summary">
                  <template v-if="p.events && !isMobile" #actions>
                    <SegmentedPicker
                      v-model="eventsBy"
                      :options="EVENTS_BY"
                      aria-label="Show the events here"
                      fit="content"
                    />
                  </template>
                </CardHeader>
                <CardContent class="place-events-content">
                  <!-- A phone keeps the header's count whole: the switch takes a row of its own. -->
                  <SegmentedPicker
                    v-if="p.events && isMobile"
                    v-model="eventsBy"
                    class="place-events-by"
                    :options="EVENTS_BY"
                    aria-label="Show the events here"
                    fit="content"
                  />
                  <p v-if="!p.events" class="place-muted">
                    No events here yet.<template v-if="auth.canWrite">
                      Pick this place on an event or a source.</template
                    >
                  </p>
                  <ul v-else-if="eventsBy === 'date'" class="place-events place-events--dated">
                    <li v-for="event in dated.items" :key="event.id" class="place-event">
                      <span class="place-event__date">
                        <DateText v-if="event.date" :text="event.date.display" />
                        <template v-else>no date</template>
                      </span>
                      <ProofMark :state="event.proof" :label="PROOF_LABELS[event.proof]" />
                      <span class="place-event__body">
                        <span class="place-event__head">
                          <router-link
                            class="place-event__label fam-quiet-link"
                            :to="eventPath(event.id)"
                            >{{
                              event.label
                            }}</router-link
                          ><template v-for="(person, index) in event.people" :key="person.id"
                            ><span class="place-event__sep">{{ index ? ' & ' : ' · ' }}</span
                            ><router-link
                              class="place-event__person fam-quiet-link"
                              :to="`/people/${person.id}`"
                              >{{
                                person.display_name
                              }}</router-link
                            ></template
                          >
                        </span>
                        <span v-if="eventPlace(event)" class="fam-row-sub place-event__place">{{
                          eventPlace(event)!.main
                        }}</span>
                        <span v-if="eventPlace(event)?.now" class="fam-row-sub place-event__place"
                          >now: {{ eventPlace(event)!.now }}</span
                        >
                      </span>
                    </li>
                  </ul>
                  <template v-else>
                    <section
                      v-for="group in byPerson.items"
                      :key="group.person.id"
                      class="place-person"
                    >
                      <h2 class="place-person__name">
                        <router-link :to="`/people/${group.person.id}`">{{
                          group.person.display_name
                        }}</router-link>
                        <span class="fam-years place-person__life">{{
                          group.person.lifespan
                        }}</span>
                      </h2>
                      <ul class="place-events">
                        <li v-for="event in group.events" :key="event.id" class="place-event">
                          <span class="place-event__date">
                            <DateText v-if="event.date" :text="event.date.display" />
                            <template v-else>no date</template>
                          </span>
                          <ProofMark :state="event.proof" :label="PROOF_LABELS[event.proof]" />
                          <span class="place-event__body">
                            <router-link
                              class="place-event__label fam-quiet-link"
                              :to="eventPath(event.id)"
                              >{{
                                event.label
                              }}</router-link
                            >
                            <span v-if="eventPlace(event)" class="fam-row-sub place-event__place">{{
                              eventPlace(event)!.main
                            }}</span>
                            <span
                              v-if="eventPlace(event)?.now"
                              class="fam-row-sub place-event__place"
                              >now: {{ eventPlace(event)!.now }}</span
                            >
                          </span>
                        </li>
                      </ul>
                    </section>
                  </template>
                  <AutoLoadMore
                    manual
                    label="Show more"
                    :pager="eventsBy === 'date' ? dated : byPerson"
                    :subject="eventsBy === 'date' ? 'events here' : 'people with events here'"
                  />
                </CardContent></Card
              >
              <Card
                v-else-if="section === 'inside' && p.child_places.length"
                :style="sectionStyle(section)"
              >
                <CardHeader title="Places inside" :hint="String(p.child_places.length)" />
                <CardContent>
                  <ul class="place-dated">
                    <li
                      v-for="item in p.child_places"
                      :key="item.place.id"
                      class="place-dated__row"
                    >
                      <span class="place-dated__main">
                        <router-link class="place-link" :to="placePath(item.place.id)">{{
                          item.place.name
                        }}</router-link>
                        <span class="place-dated__lang">{{ placeTypeLabel(item.place.type) }}</span>
                      </span>
                      <span v-if="validText(item.valid)" class="place-dated__range">{{
                        validText(item.valid)
                      }}</span>
                    </li>
                  </ul>
                </CardContent></Card
              >
              <PlacePhotos
                v-else-if="section === 'photos'"
                :place="p"
                :style="sectionStyle(section)"
              />
              <Card v-else-if="section === 'names'" :style="sectionStyle(section)">
                <CardHeader title="Names over time" :hint="String(p.names.length)" />
                <CardContent>
                  <ul class="place-dated">
                    <li v-for="item in p.names" :key="item.position" class="place-dated__row">
                      <span class="place-dated__main">
                        <span class="place-dated__name">{{ item.name }}</span>
                        <span v-if="item.lang" class="place-dated__lang">{{ item.lang }}</span>
                        <ToneChip v-if="item.current && p.names.length > 1" compact tone="brand"
                          >Today</ToneChip
                        >
                      </span>
                      <span v-if="validText(item.valid)" class="place-dated__range">{{
                        validText(item.valid)
                      }}</span>
                    </li>
                  </ul>
                </CardContent></Card
              >
              <Card v-else-if="section === 'lies'" :style="sectionStyle(section)">
                <CardHeader title="Lies in" />
                <CardContent>
                  <p v-if="!p.parents.length" class="place-muted">
                    Not inside another place yet.<template v-if="auth.canWrite">
                      Edit to say which district, region or parish it lay in.</template
                    >
                  </p>
                  <template v-else>
                    <!-- In time order, each with its range: one row per jurisdiction says it all. -->
                    <ul class="place-dated">
                      <li v-for="item in p.parents" :key="item.position" class="place-dated__row">
                        <span class="place-dated__main">
                          <router-link class="place-link" :to="placePath(item.parent.id)">{{
                            jurisdictionName(item)
                          }}</router-link>
                          <ToneChip v-if="item.current && p.parents.length > 1" compact tone="brand"
                            >Today</ToneChip
                          >
                        </span>
                        <span v-if="validText(item.valid)" class="place-dated__range">{{
                          validText(item.valid)
                        }}</span>
                      </li>
                    </ul>
                  </template>
                </CardContent></Card
              >
              <Card v-else-if="section === 'lived' && lived.length" :style="sectionStyle(section)">
                <CardHeader title="Born, married, died here" />
                <CardContent>
                  <section v-for="group in lived" :key="group.title" class="place-lived">
                    <h3 class="place-lived__title">{{ group.title }}</h3>
                    <ul class="place-lived__people">
                      <li v-for="person in group.rows.items" :key="person.id">
                        <router-link
                          class="place-link"
                          :to="`/people/${person.id}`"
                          :aria-label="personLine(person)"
                          >{{
                            person.display_name
                          }}</router-link
                        >
                        <span class="fam-years place-person__life">{{ person.lifespan }}</span>
                      </li>
                    </ul>
                    <AutoLoadMore
                      manual
                      label="Show more"
                      :pager="group.rows"
                      :subject="group.title.toLowerCase()"
                    />
                  </section>
                </CardContent></Card
              >
              <Card
                v-else-if="section === 'sources' && p.sources.length"
                :style="sectionStyle(section)"
              >
                <CardHeader title="Sources made here" :hint="String(p.sources.length)" />
                <CardContent>
                  <ul class="place-sources">
                    <li v-for="source in p.sources" :key="source.id" class="place-source">
                      <SourceBadge :source="source" />
                      <router-link class="place-link" :to="`/sources/${source.id}`">{{
                        source.title
                      }}</router-link>
                    </li>
                  </ul>
                </CardContent></Card
              >
            </template>
          </div>
        </div>
      </div>
    </RecordPageState>

    <PlaceDrawer v-if="p" v-model:show="editing" :place="p" @saved="saved" @newer="saved" />

    <Modal
      :show="confirming"
      :title="p ? `Delete ${p.name}?` : 'Delete place?'"
      size="compact"
      :busy="deleting"
      @update:show="(value: boolean) => (confirming = value)"
    >
      <template v-if="inUse">
        <InlineNotice tone="warning">{{ inUseText }}</InlineNotice>
      </template>
      <p v-else class="place-confirm">{{ deleteText }}</p>
      <InlineNotice v-if="deleteFailure" tone="error">{{ deleteFailure }}</InlineNotice>
      <template #footer>
        <ModalFooter>
          <Button :disabled="deleting" @click="confirming = false">Cancel</Button>
          <Button v-if="inUse" @click="mergeInstead">
            <template #icon
              ><Icon><component :is="icons.merge" /></Icon></template
            >Merge into another place
          </Button>
          <Button
            v-else
            tone="danger"
            :loading="deleting"
            :disabled="archive.active"
            @click="remove"
          >
            <template #icon
              ><Icon><component :is="icons.delete" /></Icon></template
            >Delete
          </Button>
        </ModalFooter>
      </template>
    </Modal>

    <Modal
      :show="merging"
      :title="p ? `Merge ${p.name} into another place` : 'Merge into another place'"
      size="compact"
      :busy="mergePending"
      @update:show="(value: boolean) => (merging = value)"
    >
      <div class="place-merge">
        <Field v-if="target" group label="The place that stays" :error="mergeError">
          <div class="place-merge__picked">
            <span class="place-merge__picked-name">
              <span class="fam-row-title">{{ target.name }}</span>
              <span v-if="placeWithin(target)" class="fam-row-sub fam-ellipsis">{{
                placeWithin(target)
              }}</span>
            </span>
            <Button size="small" :disabled="mergePending" @click="dropTarget">Change</Button>
          </div>
        </Field>
        <PlaceSearchPick
          v-else-if="p"
          :key="`merge-${p.id}`"
          label="The place that stays"
          search-label="Search the place to merge into"
          :exclude="[p.id]"
          :disabled="mergePending"
          :error="mergeError"
          @pick="pickTarget"
        />
        <p v-if="!target" class="place-confirm">
          Pick the place that stays. You see everything the merge does before anything changes.
        </p>
        <Loading v-else-if="checking" label="Checking the merge…" />
        <section
          v-else-if="mergeLines"
          class="place-merge__preview"
          aria-label="What the merge does"
        >
          <Eyebrow>What the merge does</Eyebrow>
          <ul class="place-merge__moves">
            <li v-for="line in mergeLines.moves" :key="line">{{ line }}</li>
          </ul>
          <InlineNotice v-if="mergeLines.dropped.length" tone="warning">
            <div v-for="line in mergeLines.dropped" :key="line">{{ line }}</div>
          </InlineNotice>
          <InlineNotice tone="warning"
            >A merge cannot be undone. This place is deleted; links to it open the one that
            stays.</InlineNotice
          >
        </section>
        <InlineNotice v-if="mergeFailure" tone="error">{{ mergeFailure }}</InlineNotice>
      </div>
      <template #footer>
        <ModalFooter>
          <Button :disabled="mergePending" @click="merging = false">Cancel</Button>
          <Button
            variant="primary"
            :loading="mergePending"
            :disabled="archive.active || !preview"
            @click="merge"
          >
            Merge
          </Button>
        </ModalFooter>
      </template>
    </Modal>
  </PageShell>
</template>

<style scoped>
.place-events-content > :first-child {
  margin-top: 0;
}
.place-head {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}
.place-head__icon {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  color: var(--color-brand);
  background: var(--color-brand-soft);
  border-radius: 12px;
}
.place-head__copy {
  flex: 1 1 auto;
  min-width: 0;
}
.place-head__title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.place-head__where {
  margin-top: 2px;
  font-size: 13.5px;
  color: var(--color-text);
  overflow-wrap: anywhere;
}
.place-head__summary {
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
}
/* A phone: the icon, the eyebrow and the title in a row beside the actions; the rest of the
   header under them at the card's full width. */
.place-head--phone {
  display: grid;
  grid-template-areas:
    'media lead actions'
    'more more more';
  grid-template-columns: auto minmax(0, 1fr) auto;
  column-gap: 14px;
}
.place-head--phone .place-head__icon {
  grid-area: media;
}
.place-head--phone .place-head__copy {
  display: contents;
}
.place-head--phone .place-head__lead {
  grid-area: lead;
}
.place-head--phone .place-head__more {
  grid-area: more;
  margin-top: 10px;
}
.place-head--phone .place-head__more > :first-child {
  margin-top: 0;
}
.place-head--phone .place-head__actions {
  grid-area: actions;
}
.place-head__actions {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
  align-items: center;
}
.place-muted {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.place-dated {
  display: grid;
  gap: 8px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}
.place-dated__row {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  align-items: baseline;
  justify-content: space-between;
}
.place-dated__main {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: center;
  min-width: 0;
}
.place-dated__name {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.place-dated__lang {
  font-size: 12px;
  color: var(--color-text-muted);
}
.place-dated__range {
  font-size: 12.5px;
  color: var(--color-text-muted);
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.place-link {
  font-size: 13.5px;
  color: var(--color-text-strong);
  text-decoration: none;
  overflow-wrap: anywhere;
}
.place-link:hover,
.place-link:focus-visible {
  color: var(--color-brand);
  text-decoration: underline;
}
.place-person {
  padding: 12px 0;
  border-top: 1px solid var(--color-divider);
}
.place-person:first-of-type {
  margin-top: 8px;
}
.place-person:last-of-type {
  padding-bottom: 0;
}
.place-person__name {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  align-items: baseline;
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
}
.place-person__name a {
  color: var(--color-text-strong);
  text-decoration: none;
}
.place-person__name a:hover,
.place-person__name a:focus-visible {
  color: var(--color-brand);
  text-decoration: underline;
}
.place-person__life {
  font-size: 12.5px;
  font-weight: 400;
}
.place-events {
  display: grid;
  gap: 8px;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}
/* The date column of the person's Events card (PersonEvents.vue): 108 px holds the widest single
   date whole; a longer text wraps at a space, balanced, and the row grows. */
.place-event {
  display: grid;
  grid-template-columns: 108px 12px minmax(0, 1fr);
  gap: 0 8px;
  align-items: baseline;
}
.place-event__date {
  font-size: 12px;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
  text-wrap: balance;
}
.place-event__body {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.place-event__label {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--color-text-strong);
}
.place-event__place {
  overflow-wrap: anywhere;
}
.place-events--dated {
  margin-top: 12px;
}
.place-events-by {
  margin-top: 10px;
}
.place-event__head {
  overflow-wrap: anywhere;
}
.place-event__sep {
  color: var(--color-text-muted);
}
.place-event__person {
  font-size: 13.5px;
  color: var(--color-text-strong);
}
.place-lived + .place-lived {
  margin-top: 10px;
}
.place-lived__title {
  margin: 10px 0 4px;
  font-size: var(--inator-font-caption);
  font-weight: 650;
  color: var(--color-text-muted);
}
.place-lived__people,
.place-sources {
  display: grid;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.place-lived__people li {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  align-items: baseline;
}
.place-sources {
  margin-top: 10px;
}
.place-source {
  display: flex;
  gap: 8px;
  align-items: baseline;
  min-width: 0;
}
.place-note {
  margin: 8px 0 0;
  font-size: 13.5px;
  line-height: 1.55;
  white-space: pre-wrap;
  color: var(--color-text);
  overflow-wrap: anywhere;
}
/* At most six lines; a note cut there fades out and "More" unfolds the rest. A height, not
   line-clamp: its ellipsis lands alone on the blank line between two paragraphs. */
.place-note--folded {
  max-height: calc(1.55em * 6);
  overflow: hidden;
}
.place-note--clipped {
  mask-image: linear-gradient(to bottom, #000 55%, transparent);
}
.place-note__more {
  margin-top: 6px;
}
.place-confirm {
  margin: 0 0 12px;
  font-size: 13.5px;
  line-height: 1.5;
}
.place-merge {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.place-merge .place-confirm {
  margin: 0;
}
.place-merge__preview {
  display: grid;
  gap: 10px;
}
.place-merge__moves {
  margin: 0;
  padding-left: 18px;
  font-size: 13.5px;
  line-height: 1.5;
}
.place-merge__picked {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.place-merge__picked-name {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
</style>
