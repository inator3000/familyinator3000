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
import type { SourceRecord } from '../api/contracts'
import { draftSnapshot } from '../lib/draft'
import { placeProblems } from '../lib/places'
import {
  emptySourceDraft,
  problemAt,
  type SourceDraft,
  sourceCreatePayload,
  sourceDraftFrom,
  sourcePatchPayload,
} from '../lib/sources'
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
function repositoryEdited() {
  repositoriesChanged = true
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
  problems.value = {}
  failure.value = ''
  touched.value = false
  placePending.value = false
  placeTyped.value = false
})

// Something changed and not saved: closing asks first (the kit's Modal `dirty`).
const dirty = computed(
  () => placeTyped.value || draftSnapshot(draft.value) !== draftSnapshot(before.value),
)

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
  const source = editing.value
  try {
    let saved: SourceRecord
    if (source) {
      const changes = sourcePatchPayload(before.value, draft.value)
      if (!Object.keys(changes).length) {
        show.value = false
        return
      }
      saved = await api.updateSource(source.id, changes)
    } else {
      saved = await api.createSource(sourceCreatePayload(draft.value))
    }
    emit('saved', saved)
    if (mine === opening) show.value = false
  } catch (error) {
    if (mine !== opening) return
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
