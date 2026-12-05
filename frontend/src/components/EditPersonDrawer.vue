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
  SegmentedPicker,
  requestFailureMessage,
  useAsyncAction,
} from '@inator/ui-kit/v2'
import { computed, nextTick, ref, watch } from 'vue'
import {
  AddOutline,
  ArrowDownOutline,
  ArrowUpOutline,
  ChevronDownOutline,
  ChevronForwardOutline,
} from '@vicons/ionicons5'
import { api } from '../api/client'
import type { Name, NameType, Person, PersonPatch, Sex } from '../api/contracts'
import {
  type CitationDraft,
  type CitationProblems,
  citationDrafts,
  citationItems,
  citationProblems,
  citationsChanged,
  draftProblems,
  mergeProblems,
  pathProblems,
} from '../lib/citations'
import { draftSnapshot } from '../lib/draft'
import { fieldErrors } from '../lib/errors'
import { livingText } from '../lib/living'
import { SEX_OPTIONS } from '../lib/people'
import CitationsEditor from './CitationsEditor.vue'
import GoesByChips from './GoesByChips.vue'
import LivingControl from './LivingControl.vue'
import { useArchiveImportStore } from '../stores/archiveImport'
import { useNameSettingsStore } from '../stores/nameSettings'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()
// Settings → Names: with «Patronymics» off a name asks for no patronymic, and its Suffix sits
// by the surname instead of under More.
const nameSettings = useNameSettingsStore()
void nameSettings.ensure()

const props = defineProps<{
  person: Person | null
  /** A research suggestion's value for the shown name's empty field; saved only with Save. */
  prefill?: { patronymic?: string | null; surname?: string | null } | null
}>()
const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{ saved: [person: Person] }>()

type NameItem = NonNullable<PersonPatch['names']>[number]
const TEXT_FIELDS = [
  'given',
  'call_name',
  'patronymic',
  'surname',
  'prefix',
  'suffix',
  'nickname',
  'note',
] as const
type TextField = (typeof TEXT_FIELDS)[number]
/** The parts under a row's More: the Suffix only while patronymics are on. */
function moreFields(): readonly TextField[] {
  return nameSettings.patronymics
    ? ['prefix', 'suffix', 'nickname', 'note']
    : ['prefix', 'nickname', 'note']
}

interface Row extends Record<TextField, string> {
  key: number
  id: string | null
  type: NameType
  more: boolean
  /** The name had a patronymic when the form opened: its field stays with «Patronymics» off. */
  hadPatronymic: boolean
  /** The name's citations as recorded (none for a new row) and as edited. */
  recorded: Name['citations']
  citations: CitationDraft[]
  sources: boolean
  /** Taken off with its ×: folded with an Undo, and Save leaves it out. */
  removed: boolean
}

const TYPE_OPTIONS: { label: string; value: NameType }[] = [
  { label: 'Birth', value: 'birth' },
  { label: 'Married', value: 'married' },
  { label: 'Also known as', value: 'also_known_as' },
  { label: 'Religious', value: 'religious' },
  { label: 'Other', value: 'other' },
]

const rows = ref<Row[]>([])
const sex = ref<Sex>('unknown')
const override = ref<boolean | null>(null)
const biography = ref('')
const touched = ref(false)
const failure = ref('')
/** Server messages by row key and field; `''` is the row itself. */
const rowErrors = ref<Record<number, Record<string, string>>>({})
const errors = ref<Record<string, string>>({})
/** The server's messages on each name's citations, by row key. */
const citeErrors = ref<Record<number, CitationProblems>>({})
let nextKey = 0

function rowOf(name: Name | null): Row {
  const text = (value: string | null | undefined) => value ?? ''
  const row: Row = {
    key: nextKey++,
    id: name?.id ?? null,
    type: name?.type ?? 'birth',
    given: text(name?.given),
    call_name: text(name?.call_name),
    patronymic: text(name?.patronymic),
    surname: text(name?.surname),
    prefix: text(name?.prefix),
    suffix: text(name?.suffix),
    nickname: text(name?.nickname),
    note: text(name?.note),
    more: false,
    hadPatronymic: Boolean(name?.patronymic?.trim()),
    recorded: name?.citations ?? [],
    citations: citationDrafts(name?.citations),
    sources: false,
    removed: false,
  }
  // A row with any of the extra parts shows them: nothing recorded stays out of sight.
  row.more = moreFields().some((field) => row[field].trim())
  return row
}

function reset() {
  const person = props.person
  rows.value = person?.names.length ? person.names.map(rowOf) : [rowOf(null)]
  const first = rows.value[0]!
  for (const field of ['patronymic', 'surname'] as const) {
    const value = props.prefill?.[field]
    if (value && !first[field].trim()) {
      first[field] = value
      if (field === 'patronymic') first.hadPatronymic = true
    }
  }
  sex.value = person?.sex ?? 'unknown'
  override.value = person?.living_override ?? null
  biography.value = person?.biography ?? ''
  touched.value = false
  failure.value = ''
  rowErrors.value = {}
  errors.value = {}
  citeErrors.value = {}
  opened.value = snapshot()
}

/** The names Save sends: every row but the ones taken off. */
const kept = computed(() => rows.value.filter((row) => !row.removed))

// What the user can change, as the form opened (a research suggestion included):
// closing asks before throwing a change away (the kit's Modal `dirty`).
function snapshot() {
  return draftSnapshot([
    kept.value.map((row) => [nameIn(row), row.citations]),
    sex.value,
    override.value,
    biography.value,
  ])
}
const opened = ref('')
const dirty = computed(() => snapshot() !== opened.value)

// Each opening is a new form: an answer for an earlier one must not close or fill it.
let opening = 0
watch(show, (open) => {
  if (!open) return
  opening++
  reset()
})

const records = computed(() => livingText(props.person?.living_derived))

function clean(value: string): string | null {
  return value.trim() || null
}

function nameIn(row: Row): NameItem {
  const item: NameItem = { type: row.type }
  for (const field of TEXT_FIELDS) item[field] = clean(row[field])
  if (row.id) item.id = row.id
  return item
}

/** A row's citations go with it only when its list changed (a new row: when it has any). */
function sourcesChanged(row: Row): boolean {
  return citationsChanged(row.recorded, row.citations)
}

function namesItems(): NameItem[] {
  return kept.value.map((row) => {
    const item = nameIn(row)
    if (sourcesChanged(row)) item.citations = citationItems(row.citations)
    return item
  })
}

function sameNames(): boolean {
  const before = (props.person?.names ?? []).map((name) => nameIn(rowOf(name)))
  return (
    JSON.stringify(before) === JSON.stringify(kept.value.map(nameIn)) &&
    !kept.value.some(sourcesChanged)
  )
}

function rowCiteProblems(row: Row): CitationProblems {
  const server = citeErrors.value[row.key] ?? {}
  return touched.value ? mergeProblems(draftProblems(row.citations), server) : server
}

function missingName(row: Row): string {
  return touched.value && !row.given.trim() && !row.surname.trim()
    ? 'A given name or a surname'
    : ''
}

/** The Patronymic field: always with «Patronymics» on, else only on a name that had one. */
function showsPatronymic(row: Row): boolean {
  return nameSettings.patronymics || row.hadPatronymic
}

function fieldError(row: Row, field: string): string {
  if (field === 'given' && missingName(row)) return missingName(row)
  return rowErrors.value[row.key]?.[field] ?? ''
}

// -- the list -------------------------------------------------------------------

function addName() {
  const row = rowOf(null)
  // A second name is most often the married one.
  row.type = rows.value.length ? 'married' : 'birth'
  rows.value.push(row)
}

/** Moves a name past the next kept one: a folded name is no stop on the way. */
async function move(row: Row, by: -1 | 1) {
  const order = kept.value
  const at = order.indexOf(row)
  const other = order[at + by]
  if (at < 0 || !other) return
  const list = rows.value
  list.splice(list.indexOf(row), 1)
  list.splice(list.indexOf(other) + (by > 0 ? 1 : 0), 0, row)
  await nextTick()
  // Focus stays with the moved name; at an end the other arrow takes it.
  const target = at + by
  const atEnd = target === 0 || target === order.length - 1
  const direction = atEnd ? (by < 0 ? 'down' : 'up') : by < 0 ? 'up' : 'down'
  document.querySelector<HTMLElement>(`[data-move="${row.key}-${direction}"]`)?.focus()
}

/** Folds a name (its section says Save removes it); the last name left stays. */
function remove(row: Row) {
  if (saving.value || row.removed || kept.value.length < 2) return
  row.removed = true
}
function undo(row: Row) {
  if (!saving.value) row.removed = false
}
/** What a folded name says: its given names, patronymic and surname. */
function removedName(row: Row): string {
  return [row.given, row.patronymic, row.surname]
    .map((part) => part.trim())
    .filter(Boolean)
    .join(' ')
}

/** A kept name's place among the names Save sends, from 1. */
function place(row: Row): number {
  return kept.value.indexOf(row) + 1
}
/** The first kept name is the display name; a folded one goes by what it says. */
function rowLabel(row: Row): string {
  if (row.removed) return removedName(row) || 'An empty name'
  return place(row) === 1 ? 'Display name' : `Name ${place(row)}`
}

// -- save -----------------------------------------------------------------------

const { pending: saving, run: save } = useAsyncAction(submit)

async function submit() {
  const person = props.person
  if (!person) return
  const mine = opening
  touched.value = true
  failure.value = ''
  errors.value = {}
  rowErrors.value = {}
  citeErrors.value = {}
  const unready = kept.value.filter((row) => Object.keys(draftProblems(row.citations)).length)
  for (const row of unready) row.sources = true
  if (kept.value.some((row) => missingName(row)) || unready.length) return

  const patch: PersonPatch = {}
  const sent = kept.value.map((row) => row.key)
  const sentCitations = new Map(
    kept.value.map((row) => [row.key, row.citations.map((draft) => draft.key)]),
  )
  if (!sameNames()) patch.names = namesItems()
  if (sex.value !== person.sex) patch.sex = sex.value
  if (override.value !== person.living_override) patch.living_override = override.value
  if (clean(biography.value) !== (person.biography ?? null))
    patch.biography = clean(biography.value)
  if (!Object.keys(patch).length) {
    show.value = false
    return
  }
  try {
    const saved = await api.updatePerson(person.id, patch)
    emit('saved', saved)
    if (mine === opening) show.value = false
  } catch (error) {
    if (mine !== opening) return
    const everything = pathProblems(error)
    const found = fieldErrors(error)
    const cited: Record<number, CitationProblems> = {}
    sent.forEach((key, index) => {
      const own = citationProblems(everything, `names.${index}.citations`, sentCitations.get(key)!)
      if (Object.keys(own).length) cited[key] = own
    })
    citeErrors.value = cited
    for (const row of rows.value) if (cited[row.key]) row.sources = true
    const placed: Record<number, Record<string, string>> = {}
    const rest: Record<string, string> = {}
    for (const [path, message] of Object.entries(found)) {
      if (/^names\.\d+\.citations\.\d+/.test(path)) continue
      const match = /^names\.(\d+)(?:\.(\w+))?/.exec(path)
      const key = match ? sent[Number(match[1])] : undefined
      if (key === undefined) {
        rest[path] = message
        continue
      }
      // The list as a whole (`names[1].citations`) reads on the row, like its `id`.
      const field = match![2] && !['id', 'citations'].includes(match![2]) ? match![2] : ''
      placed[key] = { ...placed[key], [field]: message }
      const row = rows.value.find((item) => item.key === key)
      if (row && moreFields().includes(field as TextField)) row.more = true
    }
    rowErrors.value = placed
    errors.value = rest
    const shown = ['names', 'sex', 'living_override', 'biography']
    const unplaced = Object.keys(rest).some((path) => !shown.includes(path.split('.')[0]!))
    if (unplaced || (!Object.keys(found).length && !Object.keys(cited).length))
      failure.value = requestFailureMessage(error, 'The changes could not be saved')
  }
}
</script>

<template>
  <Modal
    v-model:show="show"
    title="Edit person"
    :subtitle="person?.display_name ?? ''"
    size="compact"
    :busy="saving"
    :dirty="dirty"
  >
    <form class="fam-edit" @submit.prevent="save">
      <FormStack>
        <SectionHeader
          title="Names"
          hint="The first is the display name"
          size="sm"
          class="fam-edit__section"
        />
        <FormSection
          v-for="row in rows"
          :key="row.key"
          :title="rowLabel(row)"
          :aria-label="rowLabel(row)"
          :removed="row.removed"
          :fixed="!row.removed && kept.length === 1"
          :remove-label="`Remove name ${place(row)}`"
          @remove="remove(row)"
          @undo="undo(row)"
        >
          <template #actions>
            <CardAction
              :label="`Move name ${place(row)} up`"
              :data-move="`${row.key}-up`"
              :disabled="place(row) === 1 || saving"
              @click="move(row, -1)"
            >
              <Icon aria-hidden="true"><component :is="ArrowUpOutline" /></Icon>
            </CardAction>
            <CardAction
              :label="`Move name ${place(row)} down`"
              :data-move="`${row.key}-down`"
              :disabled="place(row) === kept.length || saving"
              @click="move(row, 1)"
            >
              <Icon aria-hidden="true"><component :is="ArrowDownOutline" /></Icon>
            </CardAction>
          </template>
          <div class="fam-edit__name">
            <Field label="Type" :error="fieldError(row, 'type')">
              <Select v-model="row.type" :options="TYPE_OPTIONS" aria-label="Name type" />
            </Field>
            <div :class="{ 'fam-edit__grid': showsPatronymic(row) }">
              <div>
                <Field
                  label="Given names"
                  :error="fieldError(row, 'given') || fieldError(row, 'call_name')"
                >
                  <TextInput
                    v-model="row.given"
                    placeholder="e.g. Hanna"
                    maxlength="200"
                    :aria-describedby="`fam-edit-given-help-${row.key}`"
                  />
                  <span :id="`fam-edit-given-help-${row.key}`" class="fam-edit__help"
                    >First and middle</span
                  >
                </Field>
                <GoesByChips v-model="row.call_name" :given="row.given" :disabled="saving" />
              </div>
              <Field
                v-if="showsPatronymic(row)"
                label="Patronymic"
                optional
                :error="fieldError(row, 'patronymic')"
              >
                <TextInput
                  v-model="row.patronymic"
                  placeholder="e.g. Ivanivna"
                  maxlength="200"
                  :aria-describedby="`fam-edit-patronymic-help-${row.key}`"
                />
                <span :id="`fam-edit-patronymic-help-${row.key}`" class="fam-edit__help"
                  >From the father’s name; a middle name goes in Given names</span
                >
              </Field>
            </div>
            <div :class="{ 'fam-edit__grid': !nameSettings.patronymics }">
              <Field label="Surname" optional :error="fieldError(row, 'surname')">
                <TextInput
                  v-model="row.surname"
                  placeholder="e.g. Shevchuk"
                  maxlength="200"
                  :aria-describedby="`fam-edit-surname-help-${row.key}`"
                />
                <span :id="`fam-edit-surname-help-${row.key}`" class="fam-edit__help"
                  >Leave empty when unknown</span
                >
              </Field>
              <Field
                v-if="!nameSettings.patronymics"
                label="Suffix"
                optional
                :error="fieldError(row, 'suffix')"
              >
                <TextInput v-model="row.suffix" placeholder="e.g. Jr." maxlength="100" />
              </Field>
            </div>
            <Button
              size="small"
              variant="quiet"
              class="fam-edit__more"
              :aria-expanded="row.more"
              :aria-controls="`fam-edit-more-${row.key}`"
              @click="row.more = !row.more"
            >
              <template #icon
                ><Icon aria-hidden="true"
                  ><component :is="row.more ? ChevronDownOutline : ChevronForwardOutline" /></Icon
                ></template
              >
              {{ row.more ? 'Less' : 'More' }}:
              {{
                nameSettings.patronymics ? 'prefix, suffix, nickname, note' : 'prefix, nickname, note'
              }}
            </Button>
            <div v-if="row.more" :id="`fam-edit-more-${row.key}`" class="fam-edit__extra">
              <div :class="{ 'fam-edit__grid': nameSettings.patronymics }">
                <Field label="Prefix" optional :error="fieldError(row, 'prefix')">
                  <TextInput v-model="row.prefix" placeholder="e.g. Rev." maxlength="100" />
                </Field>
                <Field
                  v-if="nameSettings.patronymics"
                  label="Suffix"
                  optional
                  :error="fieldError(row, 'suffix')"
                >
                  <TextInput v-model="row.suffix" placeholder="e.g. Jr." maxlength="100" />
                </Field>
              </div>
              <Field label="Nickname" optional :error="fieldError(row, 'nickname')">
                <TextInput v-model="row.nickname" placeholder="e.g. Hanusia" maxlength="200" />
              </Field>
              <Field label="Note" optional :error="fieldError(row, 'note')">
                <TextArea
                  v-model="row.note"
                  :min-rows="2"
                  :max-rows="6"
                  placeholder="Where this name comes from"
                />
              </Field>
            </div>
            <Button
              size="small"
              variant="quiet"
              class="fam-edit__more"
              :aria-expanded="row.sources"
              :aria-controls="`fam-edit-sources-${row.key}`"
              @click="row.sources = !row.sources"
            >
              <template #icon
                ><Icon aria-hidden="true"
                  ><component
                    :is="row.sources ? ChevronDownOutline : ChevronForwardOutline"
                  /></Icon
                ></template
              >
              Sources for this name{{ row.citations.length ? ` · ${row.citations.length}` : '' }}
            </Button>
            <div v-if="row.sources" :id="`fam-edit-sources-${row.key}`">
              <CitationsEditor
                v-model="row.citations"
                :problems="rowCiteProblems(row)"
                :disabled="saving"
                add-label="Cite a source for this name"
              />
            </div>
            <InlineNotice v-if="rowErrors[row.key]?.['']" tone="error">{{
              rowErrors[row.key]?.['']
            }}</InlineNotice>
          </div>
        </FormSection>
        <InlineNotice v-if="errors.names" tone="error">{{ errors.names }}</InlineNotice>
        <Button
          variant="soft"
          size="small"
          class="fam-edit__add"
          :disabled="saving"
          @click="addName"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="AddOutline" /></Icon></template
          >Add name
        </Button>

        <Field group label="Sex" :error="errors.sex">
          <SegmentedPicker
            v-model="sex"
            :options="SEX_OPTIONS"
            aria-label="Sex"
            size="small"
            fit="content"
          />
        </Field>
        <LivingControl v-model="override" :records="records" :error="errors.living_override" />
        <Field label="Biography" optional :error="errors.biography">
          <TextArea
            v-model="biography"
            :min-rows="4"
            :max-rows="14"
            placeholder="What the family remembers: work, moves, stories"
          />
        </Field>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <Button variant="soft" :disabled="saving" @click="requestClose">Cancel</Button>
        <Button variant="primary" :loading="saving" :disabled="archive.active" @click="save"
          >Save</Button
        >
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-edit__section {
  margin-bottom: -4px;
}
.fam-edit__name {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
/* Paired name fields (Given names | Patronymic, Surname | Suffix) keep their labels to one line
   and their what-goes-here under the input, so both inputs start at the same height. */
.fam-edit__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  align-items: start;
  gap: 12px;
}
.fam-edit__help {
  color: var(--color-text-muted);
  font-size: 11px;
  font-weight: 400;
  line-height: 1.4;
}
.fam-edit__more,
.fam-edit__add {
  align-self: flex-start;
}
.fam-edit__extra {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
</style>
