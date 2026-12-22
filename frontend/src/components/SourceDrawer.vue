<script setup lang="ts">
import {
  Button,
  FormStack,
  InlineNotice,
  Modal,
  ModalFooter,
  requestFailureMessage,
  useAsyncAction,
} from '@inator3000/ui-kit/v2'
import { computed, ref, watch } from 'vue'
import { api } from '../api/client'
import type { Repository, SourceRecord } from '../api/contracts'
import { draftSnapshot } from '../lib/draft'
import { fieldPart, useEditConflict } from '../lib/editConflict'
import { placeProblems } from '../lib/places'
import {
  emptySourceDraft,
  problemAt,
  SOURCE_KINDS,
  type SourceDraft,
  sourceCreatePayload,
  sourceDraftFrom,
  sourcePatchPayload,
} from '../lib/sources'
import EditConflictNotice from './EditConflictNotice.vue'
import SourceFields from './SourceFields.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

/** Adds a source, or edits ``source`` when one is given. */
const props = withDefaults(defineProps<{ source?: SourceRecord | null }>(), { source: null })
const emit = defineEmits<{
  saved: [source: SourceRecord]
  /** The form closed after a repository was corrected or deleted: the page may name it. */
  changed: []
  /** Someone else’s newer version was loaded into the form: the page shows it too. */
  newer: [source: SourceRecord]
}>()
const show = defineModel<boolean>('show', { required: true })

const draft = ref<SourceDraft>(emptySourceDraft())
const before = ref<SourceDraft>(emptySourceDraft())
const editing = ref<SourceRecord | null>(null)
const problems = ref<Record<string, string>>({})
const failure = ref('')
const touched = ref(false)
const placePending = ref(false)
/** A place typed into the picker and not picked yet. */
const placeTyped = ref(false)

// Each opening is a new form: an answer for an earlier one must not close or fill it.
let opening = 0
// Remounts the fields per opening, so the repository list is fresh every time.
const formKey = ref(0)
let repositoriesChanged = false
let settling: Promise<void> | null = null
function repositoryEdited() {
  repositoriesChanged = true
  settling = followRepository().finally(() => {
    settling = null
  })
}
/**
 * A repository deleted from this form leaves the source too, which makes a new version of it.
 * The form goes by that one, unless something else of the source changed as well.
 */
async function followRepository() {
  const source = editing.value
  const mine = opening
  if (!source) return
  const fresh = await api.source(source.id).catch(() => null)
  if (!fresh || mine !== opening || editing.value !== source) return
  const now = sourceDraftFrom(fresh)
  const rest = (draft: SourceDraft) => draftSnapshot({ ...draft, repository: null })
  if (rest(now) !== rest(sourceDraftFrom(source))) return
  editing.value = fresh
  before.value = now
}
watch(show, (open) => {
  if (!open) {
    if (repositoriesChanged) emit('changed')
    repositoriesChanged = false
    return
  }
  formKey.value = ++opening
  editing.value = props.source
  before.value = props.source ? sourceDraftFrom(props.source) : emptySourceDraft()
  draft.value = { ...before.value }
  conflict.reset()
  problems.value = {}
  failure.value = ''
  touched.value = false
  placePending.value = false
  placeTyped.value = false
})

// Something changed and not saved: closing asks first (the kit's Modal `dirty`).
const dirty = computed(
  () =>
    placeTyped.value ||
    conflict.holds ||
    draftSnapshot(draft.value) !== draftSnapshot(before.value),
)

// -- someone else saved first ------------------------------------------------------

/** One field of the draft, as a ref of its own. */
function field<K extends keyof SourceDraft>(key: K) {
  return computed({
    get: () => draft.value[key],
    set: (value: SourceDraft[K]) => {
      draft.value = { ...draft.value, [key]: value }
    },
  })
}
/** The archives by name: the form holds the chosen one by id. */
let repositories: Repository[] = []
function repositoryName(choice: SourceDraft['repository']): string {
  if (choice.mode === 'new') return `New: ${choice.name.trim()}`
  if (choice.mode === 'none') return ''
  return repositories.find((item) => item.id === choice.id)?.name ?? 'Another repository'
}

const conflict = useEditConflict<SourceRecord>({
  load: async () => {
    const [record, list] = await Promise.all([
      api.source(editing.value!.id),
      api.repositories().catch(() => ({ items: [] })),
    ])
    repositories = list.items
    return record
  },
  typed: () => {
    const was = before.value
    return [
      ...fieldPart('title', 'Title', field('title'), was.title),
      ...fieldPart(
        'kind',
        'Kind',
        field('kind'),
        was.kind,
        (value) => SOURCE_KINDS.find((kind) => kind.value === value)?.label ?? '',
      ),
      ...fieldPart('author', 'Author', field('author'), was.author),
      ...fieldPart(
        'repository',
        'Repository',
        field('repository'),
        was.repository,
        repositoryName,
        (value) => JSON.stringify(value),
      ),
      ...fieldPart('call_number', 'Call number', field('call_number'), was.call_number),
      ...fieldPart('date', 'Date', field('date_text'), was.date_text),
      ...fieldPart(
        'place',
        'Place',
        field('place'),
        was.place,
        (value) => value?.full_name ?? '',
        (value) => value?.id ?? '',
      ),
      ...fieldPart('place_text', 'Place as written', field('place_text'), was.place_text),
      ...fieldPart('url', 'Link', field('url'), was.url),
      ...fieldPart('note', 'Note', field('note'), was.note),
    ]
  },
  fill: (record) => {
    editing.value = record
    before.value = sourceDraftFrom(record)
    draft.value = { ...before.value }
    problems.value = {}
    failure.value = ''
    touched.value = false
    emit('newer', record)
  },
})

const busy = computed(() => saving.value || placePending.value)
const title = computed(() => (editing.value ? `Edit ${editing.value.label}` : 'Add source'))

// The form's own checks, shown once Save was pressed.
const localProblems = computed(() => {
  const found: Record<string, string> = {}
  if (!touched.value) return found
  if (!draft.value.title.trim()) found.title = 'Give the source a title'
  const repository = draft.value.repository
  if (repository.mode === 'new' && !repository.name.trim())
    found['repository.name'] = 'Name the repository'
  if (repository.mode === 'existing' && !repository.id)
    found.repository_id = 'Choose a repository, or pick None'
  return found
})
const shownProblems = computed(() => ({ ...problems.value, ...localProblems.value }))

// A field's server message goes once it is edited.
watch(
  draft,
  (now, was) => {
    if (!Object.keys(problems.value).length || !was) return
    const changed = (Object.keys(now) as (keyof SourceDraft)[]).filter(
      (key) => JSON.stringify(now[key]) !== JSON.stringify(was[key]),
    )
    const paths = changed.flatMap((key) => {
      if (key === 'repository') return ['repository', 'repository_id']
      if (key === 'date_text') return ['date']
      if (key === 'place') return ['place_id']
      return [key]
    })
    problems.value = Object.fromEntries(
      Object.entries(problems.value).filter(
        ([path]) => !paths.some((key) => path === key || path.startsWith(`${key}.`)),
      ),
    )
  },
  { deep: true },
)

const FIELDS = [
  'title',
  'kind',
  'author',
  'repository',
  'repository_id',
  'call_number',
  'date',
  'place_id',
  'place_text',
  'url',
  'note',
]

const { pending: saving, run: save } = useAsyncAction(submit)

async function submit() {
  // A new place still being added is part of this save: wait for it.
  if (placePending.value) return
  const mine = opening
  touched.value = true
  failure.value = ''
  problems.value = {}
  if (Object.keys(localProblems.value).length) return
  await settling
  const source = editing.value
  try {
    let saved: SourceRecord
    if (source) {
      const changes = sourcePatchPayload(before.value, draft.value)
      if (!Object.keys(changes).length) {
        show.value = false
        return
      }
      saved = await api.updateSource(source.id, { ...changes, seen_version: source.version })
    } else {
      saved = await api.createSource(sourceCreatePayload(draft.value))
    }
    emit('saved', saved)
    if (mine === opening) show.value = false
  } catch (error) {
    if (mine !== opening || conflict.refused(error)) return
    const found = placeProblems(error)
    problems.value = found
    if (!FIELDS.some((key) => problemAt(found, key)))
      failure.value = requestFailureMessage(error, 'The source could not be saved')
  }
}
</script>

<template>
  <Modal
    v-model:show="show"
    :title="title"
    :subtitle="editing?.title"
    size="compact"
    :busy="busy"
    :dirty="dirty"
  >
    <form v-if="show" @submit.prevent="save">
      <FormStack>
        <EditConflictNotice :conflict="conflict" :disabled="saving" />
        <SourceFields
          :key="formKey"
          v-model="draft"
          :problems="shownProblems"
          :disabled="saving"
          :place-at="editing?.place ?? null"
          @pending="(value: boolean) => (placePending = value)"
          @typing="(value: boolean) => (placeTyped = value)"
          @repositories="repositoryEdited"
        />
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <Button variant="soft" :disabled="busy" @click="requestClose">Cancel</Button>
        <Button
          variant="primary"
          :loading="saving"
          :disabled="archive.active || placePending"
          @click="save"
        >
          {{ editing ? 'Save source' : 'Add source' }}
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>
