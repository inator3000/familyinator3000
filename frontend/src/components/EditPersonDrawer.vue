<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { NIcon, NInput } from 'naive-ui'
import {
  AddOutline,
  ArrowDownOutline,
  ArrowUpOutline,
  ChevronDownOutline,
  ChevronForwardOutline,
  TrashOutline,
} from '@vicons/ionicons5'
import {
  ActionButton,
  FormField,
  FormSelect,
  FormStack,
  InlineNotice,
  ModalFooter,
  ModalCard,
  SectionHeader,
  SegmentedPicker,
  SoftButton,
  useAsyncAction,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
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
import LivingControl from './LivingControl.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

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
  'patronymic',
  'surname',
  'prefix',
  'suffix',
  'nickname',
  'note',
] as const
type TextField = (typeof TEXT_FIELDS)[number]
const MORE_FIELDS: readonly TextField[] = ['prefix', 'suffix', 'nickname', 'note']

interface Row extends Record<TextField, string> {
  key: number
  id: string | null
  type: NameType
  more: boolean
  /** The name's citations as recorded (none for a new row) and as edited. */
  recorded: Name['citations']
  citations: CitationDraft[]
  sources: boolean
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
    patronymic: text(name?.patronymic),
    surname: text(name?.surname),
    prefix: text(name?.prefix),
    suffix: text(name?.suffix),
    nickname: text(name?.nickname),
    note: text(name?.note),
    more: false,
    recorded: name?.citations ?? [],
    citations: citationDrafts(name?.citations),
    sources: false,
  }
  // A row with any of the extra parts shows them: nothing recorded stays out of sight.
  row.more = MORE_FIELDS.some((field) => row[field].trim())
  return row
}

function reset() {
  const person = props.person
  rows.value = person?.names.length ? person.names.map(rowOf) : [rowOf(null)]
  const first = rows.value[0]!
  for (const field of ['patronymic', 'surname'] as const) {
    const value = props.prefill?.[field]
    if (value && !first[field].trim()) first[field] = value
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

// What the user can change, as the form opened (a research suggestion included):
// closing asks before throwing a change away (the kit's ModalCard `dirty`).
function snapshot() {
  return draftSnapshot([
    rows.value.map((row) => [nameIn(row), row.citations]),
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
  return rows.value.map((row) => {
    const item = nameIn(row)
    if (sourcesChanged(row)) item.citations = citationItems(row.citations)
    return item
  })
}

function sameNames(): boolean {
  const before = (props.person?.names ?? []).map((name) => nameIn(rowOf(name)))
  return (
    JSON.stringify(before) === JSON.stringify(rows.value.map(nameIn)) &&
    !rows.value.some(sourcesChanged)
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

async function move(index: number, by: -1 | 1) {
  const list = rows.value
  const row = list[index]
  const target = index + by
  if (!row || target < 0 || target >= list.length) return
  list.splice(index, 1)
  list.splice(target, 0, row)
  await nextTick()
  // Focus stays with the moved name; at an end the other arrow takes it.
  const atEnd = target === 0 || target === list.length - 1
  const direction = atEnd ? (by < 0 ? 'down' : 'up') : by < 0 ? 'up' : 'down'
  document.querySelector<HTMLElement>(`[data-move="${row.key}-${direction}"]`)?.focus()
}

function remove(index: number) {
  if (rows.value.length > 1) rows.value.splice(index, 1)
}

function rowLabel(index: number): string {
  return index === 0 ? 'Display name' : `Name ${index + 1}`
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
  const unready = rows.value.filter((row) => Object.keys(draftProblems(row.citations)).length)
  for (const row of unready) row.sources = true
  if (rows.value.some((row) => missingName(row)) || unready.length) return

  const patch: PersonPatch = {}
  const sent = rows.value.map((row) => row.key)
  const sentCitations = new Map(
    rows.value.map((row) => [row.key, row.citations.map((draft) => draft.key)]),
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
      if (row && MORE_FIELDS.includes(field as TextField)) row.more = true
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
  <ModalCard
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
        <section
          v-for="(row, index) in rows"
          :key="row.key"
          class="fam-edit__name"
          :aria-label="rowLabel(index)"
        >
          <div class="fam-edit__name-head">
            <span class="fam-edit__name-title">{{ rowLabel(index) }}</span>
            <span class="fam-edit__tools">
              <SoftButton
                size="tiny"
                variant="quiet"
                icon-only
                :aria-label="`Move name ${index + 1} up`"
                :data-move="`${row.key}-up`"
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
                :data-move="`${row.key}-down`"
                :disabled="index === rows.length - 1 || saving"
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
                :disabled="rows.length === 1 || saving"
                @click="remove(index)"
              >
                <template #icon><n-icon aria-hidden="true" :component="TrashOutline" /></template>
              </SoftButton>
            </span>
          </div>
          <FormField label="Type" :error="fieldError(row, 'type')">
            <FormSelect v-model:value="row.type" :options="TYPE_OPTIONS" aria-label="Name type" />
          </FormField>
          <div class="fam-edit__grid">
            <FormField label="Given name" :error="fieldError(row, 'given')">
              <n-input v-model:value="row.given" placeholder="e.g. Hanna" maxlength="200" />
            </FormField>
            <FormField label="Patronymic" optional :error="fieldError(row, 'patronymic')">
              <n-input v-model:value="row.patronymic" placeholder="e.g. Ivanivna" maxlength="200" />
            </FormField>
          </div>
          <FormField
            label="Surname"
            optional
            hint="Leave empty when unknown"
            :error="fieldError(row, 'surname')"
          >
            <n-input v-model:value="row.surname" placeholder="e.g. Shevchuk" maxlength="200" />
          </FormField>
          <SoftButton
            size="tiny"
            variant="quiet"
            class="fam-edit__more"
            :aria-expanded="row.more"
            :aria-controls="`fam-edit-more-${row.key}`"
            @click="row.more = !row.more"
          >
            <template #icon
              ><n-icon
                aria-hidden="true"
                :component="row.more ? ChevronDownOutline : ChevronForwardOutline"
              /></template
            >
            {{ row.more ? 'Less' : 'More' }}: prefix, suffix, nickname, note
          </SoftButton>
          <div v-if="row.more" :id="`fam-edit-more-${row.key}`" class="fam-edit__extra">
            <div class="fam-edit__grid">
              <FormField label="Prefix" optional :error="fieldError(row, 'prefix')">
                <n-input v-model:value="row.prefix" placeholder="e.g. Rev." maxlength="100" />
              </FormField>
              <FormField label="Suffix" optional :error="fieldError(row, 'suffix')">
                <n-input v-model:value="row.suffix" placeholder="e.g. Jr." maxlength="100" />
              </FormField>
            </div>
            <FormField label="Nickname" optional :error="fieldError(row, 'nickname')">
              <n-input v-model:value="row.nickname" placeholder="e.g. Hanusia" maxlength="200" />
            </FormField>
            <FormField label="Note" optional :error="fieldError(row, 'note')">
              <n-input
                v-model:value="row.note"
                type="textarea"
                :autosize="{ minRows: 2, maxRows: 6 }"
                placeholder="Where this name comes from"
              />
            </FormField>
          </div>
          <SoftButton
            size="tiny"
            variant="quiet"
            class="fam-edit__more"
            :aria-expanded="row.sources"
            :aria-controls="`fam-edit-sources-${row.key}`"
            @click="row.sources = !row.sources"
          >
            <template #icon
              ><n-icon
                aria-hidden="true"
                :component="row.sources ? ChevronDownOutline : ChevronForwardOutline"
              /></template
            >
            Sources for this name{{ row.citations.length ? ` · ${row.citations.length}` : '' }}
          </SoftButton>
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
        </section>
        <InlineNotice v-if="errors.names" tone="error">{{ errors.names }}</InlineNotice>
        <SoftButton size="small" class="fam-edit__add" :disabled="saving" @click="addName">
          <template #icon><n-icon aria-hidden="true" :component="AddOutline" /></template>Add name
        </SoftButton>

        <FormField group label="Sex" :error="errors.sex">
          <SegmentedPicker
            v-model="sex"
            :options="SEX_OPTIONS"
            aria-label="Sex"
            size="small"
            fit="content"
          />
        </FormField>
        <LivingControl v-model="override" :records="records" :error="errors.living_override" />
        <FormField label="Biography" optional :error="errors.biography">
          <n-input
            v-model:value="biography"
            type="textarea"
            :autosize="{ minRows: 4, maxRows: 14 }"
            placeholder="What the family remembers: work, moves, stories"
          />
        </FormField>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <SoftButton :disabled="saving" @click="requestClose">Cancel</SoftButton>
        <ActionButton :loading="saving" :disabled="archive.active" @click="save">Save</ActionButton>
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
.fam-edit__section {
  margin-bottom: -4px;
}
.fam-edit__name {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background: var(--color-surface-inset);
  border: 1px solid var(--color-border);
  border-radius: 10px;
}
.fam-edit__name-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: -4px -6px -4px 0;
}
.fam-edit__name-title {
  font-size: var(--inator-font-caption);
  font-weight: 650;
  color: var(--color-text-strong);
}
.fam-edit__tools {
  display: inline-flex;
  gap: 2px;
}
.fam-edit__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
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
