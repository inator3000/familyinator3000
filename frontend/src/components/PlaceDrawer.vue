<script setup lang="ts">
import {
  TextInput,
  TextArea,
  Icon,
  Button,
  CardAction,
  Field,
  FormSection,
  Select,
  FormStack,
  InlineNotice,
  ModalFooter,
  Modal,
  SectionHeader,
  requestFailureMessage,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { computed, nextTick, type Ref, ref, useId, watch } from 'vue'
import { api } from '../api/client'
import type {
  DateRead,
  PlaceChanges,
  PlaceInput,
  PlaceRecord,
  PlaceRef,
  PlaceType,
} from '../api/contracts'
import { draftSnapshot } from '../lib/draft'
import { fieldPart, orderPart, type TypedPart, useEditConflict } from '../lib/editConflict'
import {
  PLACE_TYPES,
  placeWithin,
  placeProblems,
  type ValidDraft,
  validDraft,
  validText,
  validValue,
} from '../lib/places'
import EditConflictNotice from './EditConflictNotice.vue'
import PlaceSearchPick from './PlaceSearchPick.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

/** Adds a place, or edits ``place`` when one is given: type, names over time, the places
 * it lay in over time, coordinates and a note. */
const props = withDefaults(defineProps<{ place?: PlaceRecord | null }>(), { place: null })
const emit = defineEmits<{
  saved: [place: PlaceRecord]
  /** Someone else’s newer version was loaded into the form: the page shows it too. */
  newer: [place: PlaceRecord]
}>()
const show = defineModel<boolean>('show', { required: true })

interface Ranged {
  key: number
  valid: ValidDraft
  /** The inputs as loaded and the range as recorded: untouched, it is sent as it was. */
  loaded: ValidDraft
  recorded: DateRead | null
  /** Taken off with its ×: folded with an Undo, and Save leaves it out. */
  removed: boolean
  /** What it said as recorded; null for a new row. */
  origin: string | null
}
interface NameRow extends Ranged {
  name: string
  lang: string
}
interface ParentRow extends Ranged {
  parent: PlaceRef | null
  picking: boolean
}

type NameItem = PlaceInput['names'][number]
type ParentItem = NonNullable<PlaceInput['parents']>[number]

const editing = ref<PlaceRecord | null>(null)
const type = ref<PlaceType>('settlement')
const names = ref<NameRow[]>([])
const parents = ref<ParentRow[]>([])
const latitude = ref('')
const longitude = ref('')
/** «Both or neither» under the coordinate pair, describing both inputs. */
const coordsHelpId = useId()
const note = ref('')
const touched = ref(false)
const failure = ref('')
/** Server messages by stable path (`names.k3.valid`), each shown while its part is unchanged. */
const server = ref<Record<string, { message: string; was: string }>>({})
let nextKey = 0
/** The recorded names in the order they came. */
const order = { names: [] as string[] }

function ranged(recorded: DateRead | null): Ranged {
  const loaded = validDraft(recorded)
  return { key: nextKey++, valid: { ...loaded }, loaded, recorded, removed: false, origin: null }
}
function nameRow(name?: PlaceRecord['names'][number]): NameRow {
  return { ...ranged(name?.valid ?? null), name: name?.name ?? '', lang: name?.lang ?? '' }
}
function parentRow(parent?: PlaceRecord['parents'][number]): ParentRow {
  return { ...ranged(parent?.valid ?? null), parent: parent?.parent ?? null, picking: !parent }
}
const coordinate = (value: number | null) => (value === null ? '' : String(value))

// Each opening is a new form: an answer for an earlier one must not close or fill it.
let opening = 0
// Remounts the place searches per opening.
const formKey = ref(0)
watch(show, (open) => {
  if (!open) return
  formKey.value = ++opening
  fill(props.place)
  conflict.reset()
})

function fill(place: PlaceRecord | null) {
  editing.value = place
  type.value = place?.type ?? 'settlement'
  const byPosition = <T extends { position: number }>(list: T[]) =>
    [...list].sort((a, b) => a.position - b.position)
  names.value = place?.names.length ? byPosition(place.names).map(nameRow) : [nameRow()]
  parents.value = place ? byPosition(place.parents).map(parentRow) : []
  if (place) {
    for (const row of names.value) row.origin = nameSays(row)
    for (const row of parents.value) row.origin = parentSays(row)
  }
  order.names = names.value.flatMap((row) => row.origin ?? [])
  latitude.value = coordinate(place?.latitude ?? null)
  longitude.value = coordinate(place?.longitude ?? null)
  note.value = place?.note ?? ''
  touched.value = false
  failure.value = ''
  server.value = {}
  opened.value = snapshot()
}

/** The rows Save sends: every one but those taken off. */
const keptNames = computed(() => names.value.filter((row) => !row.removed))
const keptParents = computed(() => parents.value.filter((row) => !row.removed))

// What the user can change, as the form opened: closing asks before throwing a change
// away (the kit's Modal `dirty`).
function snapshot() {
  return draftSnapshot([
    type.value,
    keptNames.value.map((row) => [row.name, row.lang, row.valid]),
    keptParents.value.map((row) => [row.parent?.id ?? null, row.valid]),
    latitude.value,
    longitude.value,
    note.value,
  ])
}
const opened = ref('')
const dirty = computed(() => conflict.holds || snapshot() !== opened.value)

const title = computed(() => (editing.value ? 'Edit place' : 'Add place'))
const typeOptions = PLACE_TYPES.map((item) => ({ value: item.value, label: item.label }))

// -- what goes to the server ----------------------------------------------------

const clean = (text: string) => text.trim() || null

function nameItem(row: NameRow): NameItem {
  const item: NameItem = { name: row.name.trim(), lang: clean(row.lang) }
  const valid = validValue(row.recorded, row.loaded, row.valid)
  if (valid) item.valid = valid
  return item
}
function parentItem(row: ParentRow): ParentItem {
  const item: ParentItem = { parent_id: row.parent?.id ?? '' }
  const valid = validValue(row.recorded, row.loaded, row.valid)
  if (valid) item.valid = valid
  return item
}

/** "49,98" reads as 49.98; empty is null; anything else NaN. */
function number(text: string): number | null {
  const value = text.trim().replace(',', '.')
  return value ? Number(value) : null
}

// -- the form's own checks, shown once Save was pressed --------------------------

const local = computed(() => {
  const found: Record<string, string> = {}
  if (!touched.value) return found
  for (const row of keptNames.value)
    if (!row.name.trim()) found[`names.k${row.key}.name`] = 'Give the name'
  for (const row of keptParents.value)
    if (!row.parent) found[`parents.k${row.key}.parent_id`] = 'Choose the place it lay in'
  const lat = number(latitude.value)
  const lon = number(longitude.value)
  if (lat !== null && Number.isNaN(lat)) found.latitude = 'A number like 49.98'
  if (lon !== null && Number.isNaN(lon)) found.longitude = 'A number like 33.62'
  if (lat === null && lon !== null) found.latitude = 'Give both latitude and longitude, or neither'
  if (lon === null && lat !== null) found.longitude = 'Give both latitude and longitude, or neither'
  return found
})

/** What a stable path's part holds now; a server message goes once it changes. */
function partNow(path: string): string {
  const match = /^(names|parents)\.k(\d+)/.exec(path)
  if (match) {
    const list: Ranged[] = match[1] === 'names' ? names.value : parents.value
    const row = list.find((item) => item.key === Number(match[2]))
    return row ? JSON.stringify(row) : ''
  }
  const field = path.split('.')[0]
  if (field === 'latitude' || field === 'longitude')
    return JSON.stringify([latitude.value, longitude.value])
  if (field === 'type') return type.value
  if (field === 'note') return note.value
  return ''
}

/** The first message at a path or below it (`names.k3.valid` covers `names.k3.valid.text`). */
function at(path: string): string {
  if (local.value[path]) return local.value[path]!
  const key = Object.keys(server.value).find((item) => item === path || item.startsWith(`${path}.`))
  if (!key) return ''
  const entry = server.value[key]!
  return entry.was === partNow(key) ? entry.message : ''
}
const nameAt = (row: NameRow, field: string) => at(`names.k${row.key}.${field}`)
const parentAt = (row: ParentRow, field: string) => at(`parents.k${row.key}.${field}`)
/** A message on a row as a whole (`names[1]`), not on one of its fields. */
const rowAt = (list: 'names' | 'parents', row: Ranged) => {
  const entry = server.value[`${list}.k${row.key}`]
  return entry && entry.was === partNow(`${list}.k${row.key}`) ? entry.message : ''
}
/** A message on a whole list (`names`: at least one). */
const listAt = (list: 'names' | 'parents') => server.value[list]?.message ?? ''
const SHOWN = ['name', 'lang', 'valid', 'parent_id']

/** A recorded range the two inputs cannot say exactly, while it is untouched. */
function recordedAs(row: Ranged): string {
  const recorded = row.recorded
  if (!recorded || row.valid.from !== row.loaded.from || row.valid.to !== row.loaded.to) return ''
  const plain = ['from', 'to', 'from_to'].includes(recorded.qualifier) && !recorded.phrase
  return plain ? '' : `Recorded as ${validText(recorded)}`
}

// -- the lists --------------------------------------------------------------------

/** Moves a name past the next kept one: a folded name is no stop on the way. */
async function move(row: NameRow, by: -1 | 1) {
  const order = keptNames.value
  const at = order.indexOf(row)
  const other = order[at + by]
  if (at < 0 || !other) return
  const list = names.value
  list.splice(list.indexOf(row), 1)
  list.splice(list.indexOf(other) + (by > 0 ? 1 : 0), 0, row)
  await nextTick()
  // Focus stays with the moved name; at an end the other arrow takes it.
  const target = at + by
  const atEnd = target === 0 || target === order.length - 1
  const direction = atEnd ? (by < 0 ? 'down' : 'up') : by < 0 ? 'up' : 'down'
  document.querySelector<HTMLElement>(`[data-place-move="${row.key}-${direction}"]`)?.focus()
}
/** A kept name's place among the names Save sends, from 1: the first wins. */
function namePlace(row: NameRow): number {
  return keptNames.value.indexOf(row) + 1
}
/** A kept name goes by its place; a folded one by what it says. */
function nameLabel(row: NameRow): string {
  return row.removed ? row.name.trim() || 'An empty name' : `Name ${namePlace(row)}`
}

/** Folds a row (its section says Save removes it); the last name left stays. */
function removeName(row: NameRow) {
  if (!saving.value && keptNames.value.length > 1) row.removed = true
}
function removeParent(row: ParentRow) {
  if (!saving.value) row.removed = true
}
function undo(row: Ranged) {
  if (!saving.value) row.removed = false
}
function addName() {
  names.value.push(nameRow())
}
function addParent() {
  parents.value.push(parentRow())
}
function pickParent(row: ParentRow, place: PlaceRef) {
  row.parent = { id: place.id, type: place.type, name: place.name, full_name: place.full_name }
  row.picking = false
}

// -- someone else saved first ------------------------------------------------------

/** What a row said when the form was filled: rows have no ids, so this finds it again. */
const nameSays = (row: NameRow) => JSON.stringify(nameItem(row))
const parentSays = (row: ParentRow) => JSON.stringify(parentItem(row))
const during = (row: Ranged) =>
  row.valid.from === row.loaded.from && row.valid.to === row.loaded.to
    ? validText(row.recorded)
    : [row.valid.from && `from ${row.valid.from}`, row.valid.to && `until ${row.valid.to}`]
        .filter(Boolean)
        .join(' ')
const nameWords = (row: NameRow) =>
  [row.name.trim(), row.lang.trim(), during(row)].filter(Boolean).join(' · ')
const parentWords = (row: ParentRow) =>
  [row.parent?.full_name, during(row)].filter(Boolean).join(' · ')

/** What the user did to a list of rows: added, changed or taken off. */
function rowParts<R extends Ranged>(
  list: Ref<R[]>,
  label: string,
  says: (row: R) => string,
  words: (row: R) => string,
): TypedPart[] {
  const find = (what: string | null) => list.value.find((other) => says(other) === what)
  return list.value.flatMap((row): TypedPart[] => {
    const typed = { ...row, valid: { ...row.valid } }
    const origin = row.origin
    if (row.removed) {
      if (!origin) return []
      return [
        {
          key: `${label}-${origin}`,
          label: `${label}: ${words(row)}`,
          text: '',
          note: 'Removed',
          same: () => find(origin)?.removed ?? true,
          restore: () => {
            const found = find(origin)!
            found.removed = true
            return () => {
              found.removed = false
            }
          },
        },
      ]
    }
    if (says(row) === origin || !words(typed)) return []
    return [
      {
        key: `${label}-${origin ?? row.key}`,
        label: origin ? label : `New ${label.toLowerCase()}`,
        text: words(typed),
        same: () => Boolean(find(says(typed))),
        restore: () => {
          // In place of the row it was, or beside the others when that one is gone.
          const newer = find(origin)
          const added = { ...typed, key: nextKey++, origin: newer ? origin : null }
          if (newer) list.value.splice(list.value.indexOf(newer), 1, added)
          else list.value.push(added)
          return () => {
            const at = list.value.findIndex((other) => other.key === added.key)
            if (at >= 0) list.value.splice(at, 1, ...(newer ? [newer] : []))
          }
        },
      },
    ]
  })
}

const conflict = useEditConflict<PlaceRecord>({
  load: () => api.place(editing.value!.id),
  typed: () => {
    const was = editing.value!
    const coordinates = computed({
      get: () => ({ lat: latitude.value, lon: longitude.value }),
      set: (pair) => {
        latitude.value = pair.lat
        longitude.value = pair.lon
      },
    })
    return [
      ...fieldPart(
        'type',
        'Type',
        type,
        was.type,
        (value) => typeOptions.find((option) => option.value === value)?.label ?? '',
      ),
      ...rowParts(names, 'Name', nameSays, nameWords),
      ...orderPart('Order of the names', names, order.names, (row) => row.origin, nameWords),
      ...rowParts(parents, 'Lay in', parentSays, parentWords),
      ...fieldPart(
        'coordinates',
        'Coordinates',
        coordinates,
        { lat: coordinate(was.latitude), lon: coordinate(was.longitude) },
        (pair) => [pair.lat.trim(), pair.lon.trim()].filter(Boolean).join(', '),
        (pair) => JSON.stringify([number(pair.lat), number(pair.lon)]),
      ),
      ...fieldPart('note', 'Note', note, was.note ?? ''),
    ]
  },
  fill: (record) => {
    fill(record)
    emit('newer', record)
  },
})

// -- save -------------------------------------------------------------------------

const { pending: saving, run: save } = useAsyncAction(submit)

function changes(place: PlaceRecord): PlaceChanges {
  const before = {
    type: place.type,
    names: [...place.names]
      .sort((a, b) => a.position - b.position)
      .map(nameRow)
      .map(nameItem),
    parents: [...place.parents]
      .sort((a, b) => a.position - b.position)
      .map(parentRow)
      .map(parentItem),
  }
  const patch: PlaceChanges = {}
  if (type.value !== before.type) patch.type = type.value
  const nowNames = keptNames.value.map(nameItem)
  if (JSON.stringify(nowNames) !== JSON.stringify(before.names)) patch.names = nowNames
  const nowParents = keptParents.value.map(parentItem)
  if (JSON.stringify(nowParents) !== JSON.stringify(before.parents)) patch.parents = nowParents
  const lat = number(latitude.value)
  const lon = number(longitude.value)
  // Both or neither: the server takes the pair together.
  if (lat !== place.latitude || lon !== place.longitude) {
    patch.latitude = lat
    patch.longitude = lon
  }
  if (clean(note.value) !== (place.note ?? null)) patch.note = clean(note.value)
  return patch
}

async function submit() {
  const mine = opening
  touched.value = true
  failure.value = ''
  server.value = {}
  if (Object.keys(local.value).length) return
  const place = editing.value
  const sentNames = keptNames.value.map((row) => row.key)
  const sentParents = keptParents.value.map((row) => row.key)
  try {
    let saved: PlaceRecord
    if (place) {
      const patch = changes(place)
      if (!Object.keys(patch).length) {
        show.value = false
        return
      }
      saved = await api.updatePlace(place.id, { ...patch, seen_version: place.version })
    } else {
      saved = await api.createPlace({
        type: type.value,
        names: keptNames.value.map(nameItem),
        parents: keptParents.value.map(parentItem),
        latitude: number(latitude.value),
        longitude: number(longitude.value),
        note: clean(note.value),
      })
    }
    emit('saved', saved)
    if (mine === opening) show.value = false
  } catch (error) {
    if (mine !== opening || conflict.refused(error)) return
    const found: Record<string, { message: string; was: string }> = {}
    let placed = false
    for (const [path, message] of Object.entries(placeProblems(error))) {
      // `names.1.valid` → the row that was second when sent, wherever it is now.
      const stable = path.replace(/^(names|parents)\.(\d+)/, (whole, list: string, index) => {
        const key = (list === 'names' ? sentNames : sentParents)[Number(index)]
        return key === undefined ? whole : `${list}.k${key}`
      })
      found[stable] = { message, was: partNow(stable) }
      const field = /^(?:names|parents)\.k\d+(?:\.(\w+))?/.exec(stable)
      if (
        field
          ? !field[1] || SHOWN.includes(field[1])
          : /^(names|parents|latitude|longitude|type|note)$/.test(stable.split('.')[0]!)
      )
        placed = true
    }
    server.value = found
    if (!placed) failure.value = requestFailureMessage(error, 'The place could not be saved')
  }
}
</script>

<template>
  <Modal
    v-model:show="show"
    :title="title"
    :subtitle="editing?.name"
    size="compact"
    :busy="saving"
    :dirty="dirty"
  >
    <form @submit.prevent="save">
      <FormStack>
        <EditConflictNotice :conflict="conflict" :disabled="saving" />
        <Field label="Type" :error="at('type')">
          <Select v-model="type" :options="typeOptions" aria-label="Place type" />
        </Field>

        <SectionHeader
          title="Names"
          hint="Of two names in use on one day, the first wins"
          size="sm"
          class="fam-place-edit__section"
        />
        <FormSection
          v-for="row in names"
          :key="row.key"
          :title="nameLabel(row)"
          :aria-label="nameLabel(row)"
          :removed="row.removed"
          :fixed="!row.removed && keptNames.length === 1"
          :remove-label="`Remove name ${namePlace(row)}`"
          @remove="removeName(row)"
          @undo="undo(row)"
        >
          <template #actions>
            <CardAction
              :label="`Move name ${namePlace(row)} up`"
              :data-place-move="`${row.key}-up`"
              :disabled="namePlace(row) === 1 || saving"
              @click="move(row, -1)"
            >
              <Icon aria-hidden="true"><component :is="icons.up" /></Icon>
            </CardAction>
            <CardAction
              :label="`Move name ${namePlace(row)} down`"
              :data-place-move="`${row.key}-down`"
              :disabled="namePlace(row) === keptNames.length || saving"
              @click="move(row, 1)"
            >
              <Icon aria-hidden="true"><component :is="icons.down" /></Icon>
            </CardAction>
          </template>
          <div class="fam-place-edit__row">
            <div class="fam-place-edit__name">
              <Field label="Name" :error="nameAt(row, 'name')">
                <TextInput
                  v-model="row.name"
                  placeholder="Velyki Sorochyntsi"
                  maxlength="500"
                  :aria-label="`Name ${namePlace(row)}`"
                />
              </Field>
              <Field label="Language" optional :error="nameAt(row, 'lang')">
                <TextInput
                  v-model="row.lang"
                  placeholder="uk"
                  maxlength="16"
                  :aria-label="`Name ${namePlace(row)} language`"
                />
              </Field>
            </div>
            <Field
              group
              label="In use"
              :hint="recordedAs(row) || 'A year or a date; both empty: always'"
              :error="nameAt(row, 'valid')"
            >
              <div class="fam-place-edit__range">
                <TextInput
                  v-model="row.valid.from"
                  placeholder="from, e.g. 1919"
                  maxlength="90"
                  :aria-label="`Name ${namePlace(row)} in use from`"
                />
                <TextInput
                  v-model="row.valid.to"
                  placeholder="until, e.g. 1925"
                  maxlength="90"
                  :aria-label="`Name ${namePlace(row)} in use until`"
                />
              </div>
            </Field>
            <InlineNotice v-if="rowAt('names', row)" tone="error">{{
              rowAt('names', row)
            }}</InlineNotice>
          </div>
        </FormSection>
        <InlineNotice v-if="listAt('names')" tone="error">{{ listAt('names') }}</InlineNotice>
        <Button
          variant="soft"
          size="small"
          class="fam-place-edit__add"
          :disabled="saving"
          @click="addName"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="icons.add" /></Icon></template
          >Add name
        </Button>

        <SectionHeader
          title="Lies in"
          hint="Its district, region or parish over time"
          size="sm"
          class="fam-place-edit__section"
        />
        <FormSection
          v-for="(row, index) in parents"
          :key="row.key"
          :title="`Jurisdiction ${index + 1}`"
          :aria-label="`Jurisdiction ${index + 1}`"
          :removed="row.removed"
          :cleared="row.parent?.name ?? ''"
          :remove-label="`Remove jurisdiction ${index + 1}`"
          @remove="removeParent(row)"
          @undo="undo(row)"
        >
          <div class="fam-place-edit__row">
            <PlaceSearchPick
              v-if="row.picking || !row.parent"
              :key="`${formKey}-${row.key}`"
              label="Lay in"
              :search-label="`Jurisdiction ${index + 1}: search places`"
              :exclude="editing ? [editing.id] : []"
              :disabled="saving"
              :error="parentAt(row, 'parent_id')"
              @pick="(place) => pickParent(row, place)"
            />
            <Field v-else group label="Lay in" :error="parentAt(row, 'parent_id')">
              <div class="fam-place-edit__picked">
                <span class="fam-place-edit__picked-name">
                  <span class="fam-row-title">{{ row.parent.name }}</span>
                  <span v-if="placeWithin(row.parent)" class="fam-row-sub fam-ellipsis">{{
                    placeWithin(row.parent)
                  }}</span>
                </span>
                <Button variant="soft" size="small" :disabled="saving" @click="row.picking = true"
                  >Change<span class="sr-only"> jurisdiction {{ index + 1 }}</span></Button
                >
              </div>
            </Field>
            <Field
              group
              label="When"
              :hint="recordedAs(row) || 'A year or a date; both empty: always'"
              :error="parentAt(row, 'valid')"
            >
              <div class="fam-place-edit__range">
                <TextInput
                  v-model="row.valid.from"
                  placeholder="from, e.g. 1923"
                  maxlength="90"
                  :aria-label="`Jurisdiction ${index + 1} from`"
                />
                <TextInput
                  v-model="row.valid.to"
                  placeholder="until, e.g. 1937"
                  maxlength="90"
                  :aria-label="`Jurisdiction ${index + 1} until`"
                />
              </div>
            </Field>
            <InlineNotice v-if="rowAt('parents', row)" tone="error">{{
              rowAt('parents', row)
            }}</InlineNotice>
          </div>
        </FormSection>
        <InlineNotice v-if="listAt('parents')" tone="error">{{ listAt('parents') }}</InlineNotice>
        <Button
          variant="soft"
          size="small"
          class="fam-place-edit__add"
          :disabled="saving"
          @click="addParent"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="icons.add" /></Icon></template
          >Add jurisdiction
        </Button>

        <div class="fam-place-edit__coords">
          <Field label="Latitude" optional :error="at('latitude')">
            <TextInput
              v-model="latitude"
              placeholder="49.98"
              maxlength="20"
              :aria-label="'Latitude'"
              :aria-describedby="coordsHelpId"
              inputmode="decimal"
            />
          </Field>
          <Field label="Longitude" optional :error="at('longitude')">
            <TextInput
              v-model="longitude"
              placeholder="33.62"
              maxlength="20"
              :aria-label="'Longitude'"
              :aria-describedby="coordsHelpId"
              inputmode="decimal"
            />
          </Field>
          <span :id="coordsHelpId" class="fam-place-edit__help">Both or neither</span>
        </div>
        <Field label="Note" optional :error="at('note')">
          <TextArea
            v-model="note"
            :min-rows="2"
            :max-rows="8"
            maxlength="20000"
            placeholder="What is known about the place, where its records are"
            aria-label="Place note"
          />
        </Field>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <Button variant="soft" :disabled="saving" @click="requestClose">Cancel</Button>
        <Button variant="primary" :loading="saving" :disabled="archive.active" @click="save">
          {{ editing ? 'Save place' : 'Add place' }}
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-place-edit__section {
  margin-bottom: -4px;
}
.fam-place-edit__row {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
/* Wide enough for «Language optional» and the kit's «16 / 16» counter on one caption line,
   so both inputs share a top; a phone stacks the pair and keeps Name full width. */
.fam-place-edit__name {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 11.5rem;
  align-items: start;
  gap: 12px;
}
@media (max-width: 480px) {
  .fam-place-edit__name {
    grid-template-columns: minmax(0, 1fr);
  }
}
.fam-place-edit__range,
.fam-place-edit__coords {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  align-items: start;
  gap: 12px;
}
/* What goes in the pair, under both inputs rather than in one label. */
.fam-place-edit__help {
  grid-column: 1 / -1;
  margin-top: -6px;
  color: var(--color-text-muted);
  font-size: 11px;
  line-height: 1.4;
}
.fam-place-edit__picked {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.fam-place-edit__picked-name {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.fam-place-edit__add {
  align-self: flex-start;
}
</style>
