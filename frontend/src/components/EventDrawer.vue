<script setup lang="ts">
import {
  TextInput,
  TextArea,
  Icon,
  Button,
  Field,
  Select,
  type SelectOption,
  FormStack,
  InlineNotice,
  Modal,
  ModalFooter,
  SectionHeader,
  SegmentedPicker,
  requestFailureMessage,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { computed, type Ref, ref, shallowRef, watch } from 'vue'
import { api } from '../api/client'
import type {
  DateRead,
  DateValue,
  EventChanges,
  EventRecord,
  EventType,
  ParticipantInput,
  ParticipantRole,
  Person,
  PersonEvent,
  PersonSummary,
  PlaceAt,
  PlaceRef,
} from '../api/contracts'
import {
  type CitationDraft,
  type CitationProblems,
  citationChangesText,
  citationDrafts,
  citationItems,
  citationProblems,
  citationsAgain,
  citationsChanged,
  draftProblems,
  mergeProblems,
  pathProblems,
} from '../lib/citations'
import { composeDate, type DateDraft, dateKey, draftFromDate, draftWords } from '../lib/dates'
import { draftSnapshot } from '../lib/draft'
import {
  fieldPart,
  placePart,
  RecordGone,
  type TypedPart,
  useEditConflict,
} from '../lib/editConflict'
import { errorAt } from '../lib/errors'
import {
  FAMILY_TYPES,
  isFamilyChoice,
  OTHER_ROLES,
  PERSON_TYPES,
  roleLabel,
  type TypeChoice,
} from '../lib/events'
import { familyDates, shortName } from '../lib/people'
import { placeProblems, placeRefOf } from '../lib/places'
import CitationsEditor from './CitationsEditor.vue'
import EditConflictNotice from './EditConflictNotice.vue'
import MediaStrip from './MediaStrip.vue'
import type { MediaTileItem } from '../lib/media'
import DateInput from './DateInput.vue'
import PlacePicker from './PlacePicker.vue'
import PersonSearch from './PersonSearch.vue'
import Portrait from './Portrait.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

/**
 * What to open: nothing for a blank "Add event"; `type` prefills the type ("Add birth");
 * `familyId` makes it one of that family's events ("Add marriage" on a partner row);
 * `eventId` edits that event of the person's timeline.
 */
export interface EventRequest {
  type?: EventType
  familyId?: string
  eventId?: string
}

const props = defineProps<{ person: Person }>()
const emit = defineEmits<{
  saved: [event: EventRecord]
  /** The form closed after somebody else’s newer version was loaded: the page is out of date. */
  newer: []
  deleted: [eventId: string]
}>()

interface Someone {
  id: string
  name: string
  portrait_url?: string | null
}
interface Other extends Someone {
  role: ParticipantRole
}

const show = ref(false)
const editing = ref<PersonEvent | null>(null)
const choice = ref<TypeChoice | null>(null)
const customType = ref('')
const date = ref<DateValue | null>(null)
const dateInitial = ref<DateRead | null>(null)
const place = ref<PlaceRef | null>(null)
/** The saved event's place as of its date (the picker's "then: …"). */
const placeAt = ref<PlaceAt | null>(null)
const placeText = ref('')
const placePending = ref(false)
/** A place typed into the picker and not picked yet. */
const placeTyped = ref(false)
const description = ref('')
const note = ref('')
const principals = ref<Someone[]>([])
const familyId = ref('')
const others = ref<Other[]>([])
const citations = ref<CitationDraft[]>([])
const citeProblems = ref<CitationProblems>({})
const picking = ref<'principal' | 'other' | null>(null)
const pickRole = ref<ParticipantRole>('witness')
const query = ref('')
const errors = ref<Record<string, string>>({})
const failure = ref('')
const touched = ref(false)
const confirming = ref(false)
const deleteFailure = ref('')

const self = computed<Someone>(() => ({
  id: props.person.id,
  name: props.person.display_name,
  portrait_url: props.person.portrait_url,
}))
const families = computed(() => props.person.relatives.families)
const forFamily = computed(() => isFamilyChoice(choice.value))
const isCustom = computed(() => choice.value === 'custom' || choice.value === 'family_custom')
const typeLabel = computed(() => {
  if (isCustom.value) return customType.value.trim() || 'Custom event'
  return [...PERSON_TYPES, ...FAMILY_TYPES].find((t) => t.value === choice.value)?.label ?? 'Event'
})
const typeOptions = computed(() => {
  const options: SelectOption[] = [...PERSON_TYPES, { label: 'Custom event', value: 'custom' }].map(
    (item) => ({ ...item, group: 'Person' }),
  )
  if (families.value.length || forFamily.value)
    options.push(
      ...[...FAMILY_TYPES, { label: 'Custom family event', value: 'family_custom' }].map(
        (item) => ({ ...item, group: 'Family' }),
      ),
    )
  return options
})
const familyOptions = computed(() => {
  const options = families.value.map((family) => ({
    value: family.family_id,
    label: family.partner ? `With ${shortName(family.partner)}` : 'Without a partner',
    hint: familyDates(family),
  }))
  // An event of a family the page no longer lists keeps its family.
  const own = editing.value?.family
  if (own && !options.some((option) => option.value === own.id))
    options.push({ value: own.id, label: own.partner_name ?? 'This family', hint: '' })
  return options
})

const familyLine = computed(() => {
  const partner = families.value[0]?.partner
  return partner
    ? `${props.person.display_name} and ${partner.display_name}`
    : `${props.person.display_name}, without a partner`
})

const typeError = computed(() =>
  touched.value && !choice.value ? 'Choose the event type' : errorAt(errors.value, 'type'),
)
const customError = computed(() =>
  touched.value && isCustom.value && !customType.value.trim()
    ? 'Name the event'
    : errorAt(errors.value, 'custom_type'),
)
const peopleError = computed(() => {
  if (touched.value && !forFamily.value && !principals.value.length)
    return 'Add the person the event is about'
  if (touched.value && forFamily.value && !familyId.value) return 'Choose the family'
  return errorAt(errors.value, 'participants')
})

/** What the form checks (a new source's title) over what the server said. */
const shownCiteProblems = computed(() =>
  touched.value
    ? mergeProblems(draftProblems(citations.value), citeProblems.value)
    : citeProblems.value,
)

const title = computed(() =>
  editing.value ? `Edit ${typeLabel.value.toLowerCase()}` : 'Add event',
)

// -- opening ------------------------------------------------------------------

// Each opening is a new form: an answer for an earlier one must not close or fill it.
let opening = 0
// Remounts the date input per opening, so its typed text never outlives the form.
const formKey = ref(0)
// The date input is filled once: another date in the open form is another input.
const dateInput = ref<InstanceType<typeof DateInput> | null>(null)
const dateRound = ref(0)
const dateTyped = ref<DateDraft | null>(null)
/** What this form saved, until the page it sits on has loaded it: reopened, it goes by it. */
const savedHere = new Map<string, { record: EventRecord; over: Set<string> }>()
function rememberSaved(record: EventRecord, over: string) {
  const known = savedHere.get(record.id)?.over ?? new Set<string>()
  savedHere.set(record.id, { record, over: known.add(over) })
}

function reset() {
  editing.value = null
  choice.value = null
  customType.value = ''
  date.value = null
  dateInitial.value = null
  dateTyped.value = null
  place.value = null
  placeAt.value = null
  placeText.value = ''
  placePending.value = false
  placeTyped.value = false
  description.value = ''
  note.value = ''
  principals.value = [self.value]
  familyId.value = families.value[0]?.family_id ?? ''
  others.value = []
  citations.value = []
  citeProblems.value = {}
  picking.value = null
  pickRole.value = 'witness'
  query.value = ''
  errors.value = {}
  failure.value = ''
  touched.value = false
  confirming.value = false
  deleteFailure.value = ''
}

const eventMedia = ref<MediaTileItem[]>([])

/** The strip after an upload, a delete or an unlink in its viewer. */
async function refreshMedia() {
  const event = editing.value
  if (!event) return
  try {
    const page = await api.media({ event_id: event.id, limit: 200 })
    if (editing.value?.id === event.id) eventMedia.value = page.items
  } catch {
    // The strip keeps what it showed; the person page reloads with the form.
  }
}

function fill(event: PersonEvent) {
  editing.value = event
  eventMedia.value = event.media
  const familyPrincipal = event.participants.find((x) => x.role === 'principal' && x.family_id)
  choice.value = event.type === 'custom' && familyPrincipal ? 'family_custom' : event.type
  customType.value = event.custom_type ?? ''
  dateInitial.value = event.date
  date.value = composeDate(draftFromDate(event.date))
  placeAt.value = event.place
  place.value = event.place ? placeRefOf(event.place) : null
  placeText.value = event.place_text ?? ''
  description.value = event.description ?? ''
  note.value = event.note ?? ''
  const people = event.participants.filter((x) => x.role === 'principal' && x.person_id)
  if (people.length || !familyPrincipal)
    principals.value = people.map((x) => ({
      id: x.person_id!,
      name: x.display_name,
      portrait_url: x.portrait_url,
    }))
  if (familyPrincipal) familyId.value = familyPrincipal.family_id!
  others.value = event.participants
    .filter((x) => x.role !== 'principal' && x.person_id)
    .map((x) => ({
      id: x.person_id!,
      name: x.display_name,
      portrait_url: x.portrait_url,
      role: x.role,
    }))
  citations.value = citationDrafts(event.citations)
}

/** Opens the form: blank, prefilled with a type and / or family, or on an existing event. */
function open(request: EventRequest = {}) {
  formKey.value = ++opening
  reset()
  if (request.eventId) {
    const event = props.person.events.find((item) => item.id === request.eventId)
    const own = savedHere.get(request.eventId)
    // Only while the page still shows a version this form went past; any other is newer.
    if (event) fill(own?.over.has(event.version) ? { ...event, ...own.record } : event)
    else failure.value = 'This event is no longer in the archive; reload the page.'
  } else {
    if (request.familyId) familyId.value = request.familyId
    if (request.type) choice.value = request.type
    else if (request.familyId) choice.value = 'marriage'
  }
  conflict.reset()
  markOpened()
  show.value = true
}

// What the user can change, as the form opened: closing asks before throwing a change
// away (the kit's Modal `dirty`). Photos are stored as they are added.
function snapshot() {
  return draftSnapshot([
    choice.value,
    customType.value,
    dateKey(date.value),
    place.value?.id ?? null,
    placeText.value,
    description.value,
    note.value,
    principals.value.map((person) => person.id),
    familyId.value,
    others.value.map((person) => [person.id, person.role]),
    citations.value,
    query.value,
  ])
}
const opened = ref('')
/** The fields as the form was filled: what differs from them is the user's. */
const filled = shallowRef(fields())
function fields() {
  return {
    choice: choice.value,
    customType: customType.value,
    date: date.value,
    placeText: placeText.value,
    description: description.value,
    note: note.value,
    principals: principals.value,
    familyId: familyId.value,
    others: others.value,
    participants: JSON.stringify(participants()),
  }
}
function markOpened() {
  opened.value = snapshot()
  filled.value = fields()
}
const dirty = computed(() => placeTyped.value || conflict.holds || snapshot() !== opened.value)
/** Open, for a page's Esc handling (the tree's path waits for the sheet). */
const isOpen = computed(() => show.value)
defineExpose({ open, isOpen })

// -- people search ---------------------------------------------------------------

const taken = computed(() => [...principals.value, ...others.value].map((someone) => someone.id))

function stopPicking() {
  picking.value = null
  query.value = ''
}

function startPicking(kind: 'principal' | 'other') {
  picking.value = kind
  query.value = ''
}

function pick(item: PersonSummary) {
  const someone = { id: item.id, name: item.display_name, portrait_url: item.portrait_url }
  if (picking.value === 'principal') principals.value = [...principals.value, someone]
  else others.value = [...others.value, { ...someone, role: pickRole.value }]
  picking.value = null
  query.value = ''
  clearErrors('participants')
}
function dropPrincipal(id: string) {
  principals.value = principals.value.filter((someone) => someone.id !== id)
}
function dropOther(id: string) {
  others.value = others.value.filter((someone) => someone.id !== id)
}

function clearErrors(part: string) {
  errors.value = Object.fromEntries(
    Object.entries(errors.value).filter(([path]) => !path.split('.').includes(part)),
  )
}
watch(date, () => clearErrors('date'))
watch(place, () => clearErrors('place_id'))

// -- save ----------------------------------------------------------------------

function participants(): ParticipantInput[] {
  const lead: ParticipantInput[] = forFamily.value
    ? [{ family_id: familyId.value, role: 'principal' }]
    : principals.value.map((someone) => ({ person_id: someone.id, role: 'principal' }))
  return [...lead, ...others.value.map((other) => ({ person_id: other.id, role: other.role }))]
}

const { pending: saving, run: save } = useAsyncAction(submit)

async function submit() {
  // A new place still being added is part of this save: wait for it.
  if (placePending.value) return
  const mine = opening
  touched.value = true
  failure.value = ''
  errors.value = {}
  citeProblems.value = {}
  if (
    typeError.value ||
    customError.value ||
    peopleError.value ||
    !choice.value ||
    Object.keys(draftProblems(citations.value)).length
  )
    return
  const type: EventType = choice.value === 'family_custom' ? 'custom' : choice.value
  const now = {
    type,
    custom_type: isCustom.value ? customType.value.trim() : null,
    place_text: placeText.value.trim() || null,
    description: description.value.trim() || null,
    note: note.value.trim() || null,
  }
  const sentCitations = citations.value.map((draft) => draft.key)
  try {
    let saved: EventRecord
    if (editing.value) {
      const before = editing.value
      // Only what changed: omitted keeps what the event has, null clears it.
      const patch: EventChanges = Object.fromEntries(
        Object.entries(now).filter(
          ([key, value]) => value !== (before[key as keyof typeof now] ?? null),
        ),
      )
      if (dateKey(date.value) !== dateKey(composeDate(draftFromDate(before.date))))
        patch.date = date.value
      const placeId = place.value?.id ?? null
      if (placeId !== (before.place?.id ?? null)) patch.place_id = placeId
      // The two lists go whole.
      if (JSON.stringify(participants()) !== filled.value.participants)
        patch.participants = participants()
      if (citationsChanged(before.citations, citations.value))
        patch.citations = citationItems(citations.value)
      if (!Object.keys(patch).length) {
        show.value = false
        return
      }
      saved = await api.updateEvent(before.id, { ...patch, seen_version: before.version })
      rememberSaved(saved, before.version)
      pageIsOld = false
    } else {
      saved = await api.createEvent({
        ...now,
        participants: participants(),
        date: date.value,
        place_id: place.value?.id ?? null,
        citations: citationItems(citations.value),
      })
    }
    emit('saved', saved)
    if (mine === opening) show.value = false
  } catch (error) {
    if (mine !== opening || conflict.refused(error)) return
    const found = placeProblems(error)
    errors.value = found
    citeProblems.value = citationProblems(pathProblems(error), 'citations', sentCitations)
    const placed = [
      'type',
      'custom_type',
      'date',
      'participants',
      'place_id',
      'place_text',
      'description',
      'note',
    ]
      .map((part) => errorAt(found, part))
      .some(Boolean)
    const cited = Object.keys(citeProblems.value).length > 0
    if (!placed && !cited)
      failure.value = requestFailureMessage(error, 'The event could not be saved')
  }
}

// -- someone else saved first ------------------------------------------------------

/** The people the user added to a list and took off it, by person and role. */
function peoplePart<T extends Someone>(
  key: string,
  label: string,
  list: Ref<T[]>,
  was: readonly T[],
  words: (someone: T) => string,
): TypedPart[] {
  const has = (people: readonly T[], one: T) =>
    people.some((other) => other.id === one.id && words(other) === words(one))
  const added = list.value.filter((one) => !has(was, one))
  const gone = was.filter((one) => !has(list.value, one))
  if (!added.length && !gone.length) return []
  return [
    {
      key,
      label,
      text: [
        ...added.map((one) => `Added: ${words(one)}`),
        ...gone.map((one) => `Removed: ${words(one)}`),
      ].join('\n'),
      same: () =>
        added.every((one) => has(list.value, one)) && !gone.some((one) => has(list.value, one)),
      restore: () => {
        const newer = list.value
        const ids = new Set([...added, ...gone].map((one) => one.id))
        list.value = [...newer.filter((one) => !ids.has(one.id)), ...added]
        return () => {
          list.value = newer
        }
      },
    },
  ]
}

function datePart(): TypedPart[] {
  const typed = { ...dateInput.value!.draft }
  const value = date.value
  if (dateKey(value) === dateKey(filled.value.date)) return []
  const put = (draft: DateDraft | null, next: DateValue | null) => {
    dateTyped.value = draft
    date.value = next
    dateRound.value++
  }
  return [
    {
      key: 'date',
      label: 'Date',
      text: draftWords(typed),
      same: () => dateKey(date.value) === dateKey(value),
      restore: () => {
        const newer = { ...dateInput.value!.draft }
        const was = date.value
        put(typed, value)
        return () => put(newer, was)
      },
    },
  ]
}
function citationsPart(): TypedPart[] {
  const before = editing.value!.citations
  const typed = citations.value
  if (!citationsChanged(before, typed)) return []
  return [
    {
      key: 'citations',
      label: 'Sources',
      text: citationChangesText(before, typed),
      same: () => false,
      restore: () => {
        const newer = citations.value
        citations.value = citationsAgain(before, typed, newer)
        return () => {
          citations.value = newer
        }
      },
    },
  ]
}

/** A newer version was loaded and the page around still shows the older one. */
let pageIsOld = false
watch(show, (open) => {
  if (open || !pageIsOld) return
  pageIsOld = false
  emit('newer')
})

const conflict = useEditConflict<PersonEvent>({
  load: async () => {
    const person = await api.person(props.person.id)
    const event = person.events.find((item) => item.id === editing.value!.id)
    if (!event) throw new RecordGone()
    return event
  },
  typed: () => {
    const was = filled.value
    const familyLabel = (id: string) =>
      familyOptions.value.find((option) => option.value === id)?.label ?? 'Another family'
    return [
      ...fieldPart('type', 'Event type', choice, was.choice, (value) =>
        String(typeOptions.value.find((option) => option.value === value)?.label ?? ''),
      ),
      ...fieldPart('custom_type', 'Event name', customType, was.customType),
      ...datePart(),
      ...placePart(place, editing.value!.place),
      ...fieldPart('place_text', 'As written in the record', placeText, was.placeText),
      ...fieldPart('description', 'Description', description, was.description),
      ...(forFamily.value
        ? fieldPart('family', 'Family', familyId, was.familyId, familyLabel, (id) => id)
        : peoplePart('principals', 'People', principals, was.principals, (one) => one.name)),
      ...peoplePart(
        'others',
        'Others',
        others,
        was.others,
        (one) => `${one.name} (${roleLabel(one.role).toLowerCase()})`,
      ),
      ...fieldPart('note', 'Note', note, was.note),
      ...citationsPart(),
    ]
  },
  fill: (event) => {
    rememberSaved(event, editing.value!.version)
    // A search under way stays: it is no part of the record.
    const search = { picking: picking.value, role: pickRole.value, query: query.value }
    const typing = placeTyped.value
    reset()
    fill(event)
    picking.value = search.picking
    pickRole.value = search.role
    query.value = search.query
    placeTyped.value = typing
    dateRound.value++
    markOpened()
    pageIsOld = true
  },
})

// -- delete --------------------------------------------------------------------

const deleteTitle = computed(() => {
  const when = editing.value?.date?.display
  return `Delete ${typeLabel.value.toLowerCase()}${when ? `, ${when}` : ''}?`
})
const deleteText = computed(() => {
  const event = editing.value
  if (!event) return ''
  const names = event.participants.map((x) => x.display_name)
  const who = names.length ? `It goes from the records of ${names.join(', ')}.` : ''
  return `${who} Its place, description and note go with it.`.trim()
})
const { pending: deleting, run: remove } = useAsyncAction(async () => {
  const event = editing.value
  if (!event) return
  const mine = opening
  deleteFailure.value = ''
  try {
    await api.deleteEvent(event.id)
    emit('deleted', event.id)
    if (mine !== opening) return
    confirming.value = false
    show.value = false
  } catch (error) {
    if (mine === opening)
      deleteFailure.value = requestFailureMessage(error, 'The event could not be deleted')
  }
})

const busy = computed(() => saving.value || deleting.value || placePending.value)
</script>

<template>
  <Modal
    v-model:show="show"
    :title="title"
    :subtitle="person.display_name"
    size="compact"
    :busy="busy"
    :dirty="dirty"
  >
    <form class="fam-event" @submit.prevent="save">
      <FormStack>
        <EditConflictNotice :conflict="conflict" :disabled="saving || deleting" />
        <Field label="Event type" :error="typeError">
          <Select
            :model-value="choice"
            :options="typeOptions"
            placeholder="Choose a type"
            aria-label="Event type"
            @update:model-value="(value) => (choice = value as TypeChoice)"
          />
        </Field>
        <Field v-if="isCustom" label="Event name" :error="customError">
          <TextInput v-model="customType" placeholder="e.g. Name day" maxlength="100" />
        </Field>

        <DateInput
          :key="`${formKey}-${dateRound}`"
          ref="dateInput"
          v-model="date"
          :typed="dateTyped"
          :initial="dateInitial"
          :error="errorAt(errors, 'date')"
        />

        <PlacePicker
          :key="formKey"
          v-model="place"
          :at="placeAt"
          :error="errors.place_id ?? ''"
          :disabled="saving || deleting"
          @pending="(value: boolean) => (placePending = value)"
          @typing="(value: boolean) => (placeTyped = value)"
        />
        <Field
          label="As written in the record"
          optional
          hint="the place in the record's own words"
          :error="errorAt(errors, 'place_text')"
        >
          <TextInput
            v-model="placeText"
            placeholder="s. Sorochintsy, Myrgorod uyezd"
            maxlength="500"
            aria-label="Place as written in the record"
          />
        </Field>
        <Field label="Description" optional :error="errorAt(errors, 'description')">
          <TextInput v-model="description" placeholder="Fitter, Red Army, …" maxlength="500" />
        </Field>

        <Field v-if="forFamily" group label="Family" :error="peopleError">
          <SegmentedPicker
            v-if="familyOptions.length > 1"
            v-model="familyId"
            :options="familyOptions"
            aria-label="Which family"
            size="small"
            fit="content"
          />
          <p v-else-if="familyOptions.length" class="fam-event__muted">{{ familyLine }}</p>
          <p v-else class="fam-event__muted"
            >Add a partner first: family events belong to a family.</p
          >
        </Field>
        <Field v-else group label="People" hint="who the event is about" :error="peopleError">
          <div class="fam-chip-row">
            <span v-for="someone in principals" :key="someone.id" class="fam-event__chip">
              <Portrait :id="someone.id" :url="someone.portrait_url" :size="20" />
              <span class="fam-ellipsis">{{ someone.name }}</span>
              <button
                v-if="someone.id !== person.id"
                type="button"
                class="fam-event__drop"
                :aria-label="`Remove ${someone.name}`"
                @click="dropPrincipal(someone.id)"
              >
                <Icon aria-hidden="true" :size="14"><component :is="icons.close" /></Icon>
              </button>
            </span>
            <button
              v-if="picking !== 'principal'"
              type="button"
              class="fam-event__add"
              @click="startPicking('principal')"
            >
              <Icon aria-hidden="true" :size="14"><component :is="icons.add" /></Icon>Add principal
            </button>
          </div>
        </Field>

        <Field group label="Others" optional hint="witnesses, godparents, officiant, informant">
          <div class="fam-chip-row">
            <span v-for="other in others" :key="other.id" class="fam-event__chip">
              <Portrait :id="other.id" :url="other.portrait_url" :size="20" />
              <span class="fam-ellipsis">
                <span class="fam-event__role">{{ roleLabel(other.role) }}</span> {{ other.name }}
              </span>
              <button
                type="button"
                class="fam-event__drop"
                :aria-label="`Remove ${other.name}`"
                @click="dropOther(other.id)"
              >
                <Icon aria-hidden="true" :size="14"><component :is="icons.close" /></Icon>
              </button>
            </span>
            <button
              v-if="picking !== 'other'"
              type="button"
              class="fam-event__add"
              @click="startPicking('other')"
            >
              <Icon aria-hidden="true" :size="14"><component :is="icons.add" /></Icon>Add person
            </button>
          </div>
        </Field>

        <Field
          v-if="picking"
          group
          :label="picking === 'principal' ? 'Add principal' : 'Add a witness or another role'"
        >
          <SegmentedPicker
            v-if="picking === 'other'"
            v-model="pickRole"
            :options="OTHER_ROLES"
            aria-label="Role"
            size="small"
            fit="content"
          />
          <PersonSearch v-model:query="query" label="Search people" :exclude="taken" @pick="pick" />
          <div>
            <Button variant="soft" size="small" @click="stopPicking">Done</Button>
          </div>
        </Field>

        <SectionHeader
          title="Sources"
          hint="Records that show this event"
          size="sm"
          class="fam-event__section"
        />
        <CitationsEditor v-model="citations" :problems="shownCiteProblems" :disabled="busy" />

        <template v-if="editing">
          <SectionHeader
            title="Photos & scans"
            hint="certificates, photos"
            size="sm"
            class="fam-event__section"
          />
          <MediaStrip
            :media="eventMedia"
            :target="{ event_id: editing.id }"
            :of="editing.label"
            kind="scan"
            add-label="Add photos or scans"
            @changed="refreshMedia"
          />
        </template>

        <Field label="Note" optional :error="errorAt(errors, 'note')">
          <TextArea
            v-model="note"
            placeholder="What the record or the family says"
            :min-rows="2"
            :max-rows="8"
            maxlength="20000"
          />
        </Field>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <template v-if="editing" #meta>
          <Button
            variant="soft"
            tone="danger"
            :disabled="archive.active || busy"
            @click="confirming = true"
          >
            <template #icon
              ><Icon aria-hidden="true"><component :is="icons.delete" /></Icon></template
            >Delete
          </Button>
        </template>
        <Button variant="soft" :disabled="busy" @click="requestClose">Cancel</Button>
        <Button
          variant="primary"
          :loading="saving"
          :disabled="archive.active || deleting || placePending"
          @click="save"
          >Save event</Button
        >
      </ModalFooter>
    </template>
  </Modal>
  <Modal
    :show="confirming"
    :title="deleteTitle"
    size="compact"
    :busy="deleting"
    @update:show="(value: boolean) => (confirming = value)"
  >
    <p class="fam-event__confirm">{{ deleteText }}</p>
    <InlineNotice v-if="deleteFailure" tone="error">{{ deleteFailure }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <Button variant="soft" :disabled="deleting" @click="confirming = false">Cancel</Button>
        <Button
          variant="soft"
          tone="danger"
          :loading="deleting"
          :disabled="archive.active"
          @click="remove"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="icons.delete" /></Icon></template
          >Delete
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-event__chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  height: 30px;
  padding: 0 6px 0 4px;
  font-size: 13px;
  color: var(--color-text-strong);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
}
.fam-event__role {
  color: var(--color-text-muted);
}
.fam-event__drop {
  display: inline-flex;
  padding: 2px;
  color: var(--color-text-muted);
  background: transparent;
  border: 0;
  border-radius: 50%;
  cursor: pointer;
}
.fam-event__drop:hover,
.fam-event__drop:focus-visible {
  color: var(--color-text-strong);
  background: var(--color-brand-soft);
}
.fam-event__add {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 30px;
  padding: 0 12px;
  font: inherit;
  font-size: 12.5px;
  color: var(--color-text-muted);
  background: transparent;
  border: 1px dashed var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-event__add:hover,
.fam-event__add:focus-visible {
  color: var(--color-text-strong);
  border-color: var(--color-brand);
  background: var(--color-brand-soft);
}
.fam-event__muted {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-event__section {
  margin-bottom: -4px;
}
.fam-event__confirm {
  margin: 0 0 12px;
  font-size: 13.5px;
  line-height: 1.5;
}
</style>
