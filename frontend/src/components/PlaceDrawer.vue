<script setup lang="ts">
import { computed, h, nextTick, ref, watch } from 'vue'
import { NIcon, NInput } from 'naive-ui'
import { AddOutline, ArrowDownOutline, ArrowUpOutline, TrashOutline } from '@vicons/ionicons5'
import {
  ActionButton,
  FormField,
  FormSelect,
  FormStack,
  InlineNotice,
  ModalFooter,
  ModalCard,
  SectionHeader,
  SoftButton,
  useAsyncAction,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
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
import {
  PLACE_TYPES,
  placeWithin,
  placeProblems,
  type ValidDraft,
  validDraft,
  validText,
  validValue,
} from '../lib/places'
import PlaceSearchPick from './PlaceSearchPick.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

/** Adds a place, or edits ``place`` when one is given: type, names over time, the places
 * it lay in over time, coordinates and a note. */
const props = withDefaults(defineProps<{ place?: PlaceRecord | null }>(), { place: null })
const emit = defineEmits<{ saved: [place: PlaceRecord] }>()
const show = defineModel<boolean>('show', { required: true })

interface Ranged {
  key: number
  valid: ValidDraft
  /** The inputs as loaded and the range as recorded: untouched, it is sent as it was. */
  loaded: ValidDraft
  recorded: DateRead | null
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
const note = ref('')
const touched = ref(false)
const failure = ref('')
/** Server messages by stable path (`names.k3.valid`), each shown while its part is unchanged. */
const server = ref<Record<string, { message: string; was: string }>>({})
let nextKey = 0

function ranged(recorded: DateRead | null): Ranged {
  const loaded = validDraft(recorded)
  return { key: nextKey++, valid: { ...loaded }, loaded, recorded }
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
  const place = props.place
  editing.value = place
  type.value = place?.type ?? 'settlement'
  const byPosition = <T extends { position: number }>(list: T[]) =>
    [...list].sort((a, b) => a.position - b.position)
  names.value = place?.names.length ? byPosition(place.names).map(nameRow) : [nameRow()]
  parents.value = place ? byPosition(place.parents).map(parentRow) : []
  latitude.value = coordinate(place?.latitude ?? null)
  longitude.value = coordinate(place?.longitude ?? null)
  note.value = place?.note ?? ''
  touched.value = false
  failure.value = ''
  server.value = {}
  opened.value = snapshot()
})

// What the user can change, as the form opened: closing asks before throwing a change
// away (the kit's ModalCard `dirty`).
function snapshot() {
  return draftSnapshot([
    type.value,
    names.value.map((row) => [row.name, row.lang, row.valid]),
    parents.value.map((row) => [row.parent?.id ?? null, row.valid]),
    latitude.value,
    longitude.value,
    note.value,
  ])
}
const opened = ref('')
const dirty = computed(() => snapshot() !== opened.value)

const title = computed(() => (editing.value ? 'Edit place' : 'Add place'))
const typeOptions = PLACE_TYPES.map((item) => ({
  value: item.value,
  label: () =>
    h('span', { style: 'display: inline-flex; align-items: center; gap: 8px' }, [
      h(NIcon, { component: item.icon, size: 16, 'aria-hidden': 'true' }),
      item.label,
    ]),
  text: item.label,
}))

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
  for (const row of names.value)
    if (!row.name.trim()) found[`names.k${row.key}.name`] = 'Give the name'
  for (const row of parents.value)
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

async function move(index: number, by: -1 | 1) {
  const list = names.value
  const row = list[index]
  const target = index + by
  if (!row || target < 0 || target >= list.length) return
  list.splice(index, 1)
  list.splice(target, 0, row)
  await nextTick()
  // Focus stays with the moved name; at an end the other arrow takes it.
  const atEnd = target === 0 || target === list.length - 1
  const direction = atEnd ? (by < 0 ? 'down' : 'up') : by < 0 ? 'up' : 'down'
  document.querySelector<HTMLElement>(`[data-place-move="${row.key}-${direction}"]`)?.focus()
}
function removeName(index: number) {
  if (names.value.length > 1) names.value.splice(index, 1)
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
  const nowNames = names.value.map(nameItem)
  if (JSON.stringify(nowNames) !== JSON.stringify(before.names)) patch.names = nowNames
  const nowParents = parents.value.map(parentItem)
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
  const sentNames = names.value.map((row) => row.key)
  const sentParents = parents.value.map((row) => row.key)
  try {
    let saved: PlaceRecord
    if (place) {
      const patch = changes(place)
      if (!Object.keys(patch).length) {
        show.value = false
        return
      }
      saved = await api.updatePlace(place.id, patch)
    } else {
      saved = await api.createPlace({
        type: type.value,
        names: names.value.map(nameItem),
        parents: parents.value.map(parentItem),
        latitude: number(latitude.value),
        longitude: number(longitude.value),
        note: clean(note.value),
      })
    }
    emit('saved', saved)
    if (mine === opening) show.value = false
  } catch (error) {
    if (mine !== opening) return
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
  <ModalCard
    v-model:show="show"
    :title="title"
    :subtitle="editing?.name"
    size="compact"
    :busy="saving"
    :dirty="dirty"
  >
    <form @submit.prevent="save">
      <FormStack>
        <FormField label="Type" :error="at('type')">
          <FormSelect v-model:value="type" :options="typeOptions" aria-label="Place type" />
        </FormField>

        <SectionHeader
          title="Names"
          hint="Of two names in use on one day, the first wins"
          size="sm"
          class="fam-place-edit__section"
        />
        <section
          v-for="(row, index) in names"
          :key="row.key"
          class="fam-place-edit__row"
          :aria-label="`Name ${index + 1}`"
        >
          <div class="fam-place-edit__head">
            <span class="fam-place-edit__title">Name {{ index + 1 }}</span>
            <span class="fam-place-edit__tools">
              <SoftButton
                size="tiny"
                variant="quiet"
                icon-only
                :aria-label="`Move name ${index + 1} up`"
                :data-place-move="`${row.key}-up`"
                :disabled="index === 0 || saving"
                @click="move(index, -1)"
              >
                <template #icon><n-icon aria-hidden="true" :component="ArrowUpOutline" /></template>
              </SoftButton>
              <SoftButton
                size="tiny"
                variant="quiet"
                icon-only
                :aria-label="`Move name ${index + 1} down`"
                :data-place-move="`${row.key}-down`"
                :disabled="index === names.length - 1 || saving"
                @click="move(index, 1)"
              >
                <template #icon
                  ><n-icon aria-hidden="true" :component="ArrowDownOutline" /></template
                >
              </SoftButton>
              <SoftButton
                size="tiny"
                variant="quiet"
                icon-only
                :aria-label="`Remove name ${index + 1}`"
                :disabled="names.length === 1 || saving"
                @click="removeName(index)"
              >
                <template #icon><n-icon aria-hidden="true" :component="TrashOutline" /></template>
              </SoftButton>
            </span>
          </div>
          <div class="fam-place-edit__name">
            <FormField label="Name" :error="nameAt(row, 'name')">
              <n-input
                v-model:value="row.name"
                placeholder="Velyki Sorochyntsi"
                maxlength="500"
                :input-props="{ 'aria-label': `Name ${index + 1}` }"
              />
            </FormField>
            <FormField label="Language" optional :error="nameAt(row, 'lang')">
              <n-input
                v-model:value="row.lang"
                placeholder="uk"
                maxlength="16"
                :input-props="{ 'aria-label': `Name ${index + 1} language` }"
              />
            </FormField>
          </div>
          <FormField
            group
            label="In use"
            :hint="recordedAs(row) || 'A year or a date; both empty: always'"
            :error="nameAt(row, 'valid')"
          >
            <div class="fam-place-edit__range">
              <n-input
                v-model:value="row.valid.from"
                placeholder="from, e.g. 1919"
                maxlength="90"
                :input-props="{ 'aria-label': `Name ${index + 1} in use from` }"
              />
              <n-input
                v-model:value="row.valid.to"
                placeholder="until, e.g. 1925"
                maxlength="90"
                :input-props="{ 'aria-label': `Name ${index + 1} in use until` }"
              />
            </div>
          </FormField>
          <InlineNotice v-if="rowAt('names', row)" tone="error">{{
            rowAt('names', row)
          }}</InlineNotice>
        </section>
        <InlineNotice v-if="listAt('names')" tone="error">{{ listAt('names') }}</InlineNotice>
        <SoftButton size="small" class="fam-place-edit__add" :disabled="saving" @click="addName">
          <template #icon><n-icon aria-hidden="true" :component="AddOutline" /></template>Add name
        </SoftButton>

        <SectionHeader
          title="Lies in"
          hint="Its district, region or parish over time"
          size="sm"
          class="fam-place-edit__section"
        />
        <section
          v-for="(row, index) in parents"
          :key="row.key"
          class="fam-place-edit__row"
          :aria-label="`Jurisdiction ${index + 1}`"
        >
          <div class="fam-place-edit__head">
            <span class="fam-place-edit__title">Jurisdiction {{ index + 1 }}</span>
            <span class="fam-place-edit__tools">
              <SoftButton
                size="tiny"
                variant="quiet"
                icon-only
                :aria-label="`Remove jurisdiction ${index + 1}`"
                :disabled="saving"
                @click="parents.splice(index, 1)"
              >
                <template #icon><n-icon aria-hidden="true" :component="TrashOutline" /></template>
              </SoftButton>
            </span>
          </div>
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
          <FormField v-else group label="Lay in" :error="parentAt(row, 'parent_id')">
            <div class="fam-place-edit__picked">
              <span class="fam-place-edit__picked-name">
                <span class="fam-row-title">{{ row.parent.name }}</span>
                <span v-if="placeWithin(row.parent)" class="fam-row-sub fam-ellipsis">{{
                  placeWithin(row.parent)
                }}</span>
              </span>
              <SoftButton size="tiny" :disabled="saving" @click="row.picking = true"
                >Change<span class="sr-only"> jurisdiction {{ index + 1 }}</span></SoftButton
              >
            </div>
          </FormField>
          <FormField
            group
            label="When"
            :hint="recordedAs(row) || 'A year or a date; both empty: always'"
            :error="parentAt(row, 'valid')"
          >
            <div class="fam-place-edit__range">
              <n-input
                v-model:value="row.valid.from"
                placeholder="from, e.g. 1923"
                maxlength="90"
                :input-props="{ 'aria-label': `Jurisdiction ${index + 1} from` }"
              />
              <n-input
                v-model:value="row.valid.to"
                placeholder="until, e.g. 1937"
                maxlength="90"
                :input-props="{ 'aria-label': `Jurisdiction ${index + 1} until` }"
              />
            </div>
          </FormField>
          <InlineNotice v-if="rowAt('parents', row)" tone="error">{{
            rowAt('parents', row)
          }}</InlineNotice>
        </section>
        <InlineNotice v-if="listAt('parents')" tone="error">{{ listAt('parents') }}</InlineNotice>
        <SoftButton size="small" class="fam-place-edit__add" :disabled="saving" @click="addParent">
          <template #icon><n-icon aria-hidden="true" :component="AddOutline" /></template>Add
          jurisdiction
        </SoftButton>

        <div class="fam-place-edit__coords">
          <FormField label="Latitude" optional hint="Both or neither" :error="at('latitude')">
            <n-input
              v-model:value="latitude"
              placeholder="49.98"
              maxlength="20"
              :input-props="{ 'aria-label': 'Latitude', inputmode: 'decimal' }"
            />
          </FormField>
          <FormField label="Longitude" optional :error="at('longitude')">
            <n-input
              v-model:value="longitude"
              placeholder="33.62"
              maxlength="20"
              :input-props="{ 'aria-label': 'Longitude', inputmode: 'decimal' }"
            />
          </FormField>
        </div>
        <FormField label="Note" optional :error="at('note')">
          <n-input
            v-model:value="note"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 8 }"
            maxlength="20000"
            placeholder="What is known about the place, where its records are"
            :input-props="{ 'aria-label': 'Place note' }"
          />
        </FormField>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <SoftButton :disabled="saving" @click="requestClose">Cancel</SoftButton>
        <ActionButton :loading="saving" :disabled="archive.active" @click="save">
          {{ editing ? 'Save place' : 'Add place' }}
        </ActionButton>
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
.fam-place-edit__section {
  margin-bottom: -4px;
}
.fam-place-edit__row {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background: var(--color-surface-inset);
  border: 1px solid var(--color-border);
  border-radius: 10px;
}
.fam-place-edit__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: -4px -6px -4px 0;
}
.fam-place-edit__title {
  font-size: var(--inator-font-caption);
  font-weight: 650;
  color: var(--color-text-strong);
}
.fam-place-edit__tools {
  display: inline-flex;
  gap: 2px;
}
.fam-place-edit__name {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 96px;
  gap: 12px;
}
.fam-place-edit__range,
.fam-place-edit__coords {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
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
