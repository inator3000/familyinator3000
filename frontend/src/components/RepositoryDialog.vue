<script setup lang="ts">
import {
  Button,
  Field,
  FormStack,
  Icon,
  icons,
  InlineNotice,
  Modal,
  ModalFooter,
  requestFailureMessage,
  TextArea,
  TextInput,
  useAsyncAction,
} from '@inator3000/ui-kit/v2'
import { computed, ref, shallowRef, watch } from 'vue'
import { api } from '../api/client'
import type { Repository } from '../api/contracts'
import { draftSnapshot } from '../lib/draft'
import { fieldPart, RecordGone, useEditConflict } from '../lib/editConflict'
import { errorAt, fieldErrors } from '../lib/errors'
import { count } from '../lib/people'
import { useArchiveImportStore } from '../stores/archiveImport'
import EditConflictNotice from './EditConflictNotice.vue'

/**
 * A repository, the archive or library that keeps sources, corrected or deleted from the
 * picker it was chosen in. It is one record for all its sources, and the dialog says so.
 */
// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

const props = defineProps<{ repository: Repository }>()
const emit = defineEmits<{
  saved: [repository: Repository]
  /** Someone else’s newer version was loaded into the form. */
  newer: [repository: Repository]
  deleted: [id: string]
}>()
const show = defineModel<boolean>('show', { required: true })

const FIELDS = ['name', 'short_name', 'address', 'url', 'note'] as const
type Draft = Record<(typeof FIELDS)[number], string>
const draftOf = (from: Repository): Draft => ({
  name: from.name,
  short_name: from.short_name ?? '',
  address: from.address ?? '',
  url: from.url ?? '',
  note: from.note ?? '',
})
/** The record the form was filled from: the picker's, or a newer version loaded since. */
const base = shallowRef<Repository>(props.repository)
const before = ref<Draft>(draftOf(props.repository))
const draft = ref<Draft>(draftOf(props.repository))
const problems = ref<Record<string, string>>({})
const failure = ref('')
const confirming = ref(false)
watch(show, (open) => {
  if (!open) return
  fill(props.repository)
  conflict.reset()
  confirming.value = false
})
function fill(repository: Repository) {
  base.value = repository
  before.value = draftOf(repository)
  draft.value = { ...before.value }
  problems.value = {}
  failure.value = ''
}
const dirty = computed(
  () => conflict.holds || draftSnapshot(draft.value) !== draftSnapshot(before.value),
)

const LABELS: Draft = {
  name: 'Name',
  short_name: 'Short name',
  address: 'Address',
  url: 'Link',
  note: 'Note',
}
const conflict = useEditConflict<Repository>({
  load: async () => {
    const list = (await api.repositories()).items
    const found = list.find((item) => item.id === base.value.id)
    if (!found) throw new RecordGone()
    return found
  },
  typed: () =>
    FIELDS.flatMap((key) =>
      fieldPart(
        key,
        LABELS[key],
        computed({
          get: () => draft.value[key],
          set: (value: string) => {
            draft.value[key] = value
          },
        }),
        before.value[key],
      ),
    ),
  fill: (repository) => {
    fill(repository)
    emit('newer', repository)
  },
})
const sources = computed(() => count(props.repository.sources, 'source', 'sources'))

const { pending: saving, run: save } = useAsyncAction(async () => {
  const repository = base.value
  if (archive.active) return
  problems.value = {}
  failure.value = ''
  if (!draft.value.name.trim()) {
    problems.value = { name: 'Name the repository' }
    return
  }
  const changes = Object.fromEntries(
    FIELDS.filter((key) => draft.value[key].trim() !== before.value[key].trim()).map((key) => [
      key,
      draft.value[key].trim() || null,
    ]),
  )
  if (!Object.keys(changes).length) {
    show.value = false
    return
  }
  try {
    emit(
      'saved',
      await api.updateRepository(repository.id, { ...changes, seen_version: repository.version }),
    )
    show.value = false
  } catch (error) {
    if (conflict.refused(error)) return
    problems.value = fieldErrors(error)
    if (!FIELDS.some((key) => errorAt(problems.value, key)))
      failure.value = requestFailureMessage(error, 'The repository could not be saved')
  }
})
const { pending: deleting, run: remove } = useAsyncAction(async () => {
  const repository = props.repository
  if (archive.active) return
  failure.value = ''
  try {
    await api.deleteRepository(repository.id)
    emit('deleted', repository.id)
    confirming.value = false
    show.value = false
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The repository could not be deleted')
  }
})
const busy = computed(() => saving.value || deleting.value)
</script>

<template>
  <Modal
    v-model:show="show"
    title="Edit repository"
    :subtitle="`${sources} kept here`"
    size="compact"
    :busy="busy"
    :dirty="dirty"
  >
    <form v-if="show" @submit.prevent.stop="save">
      <FormStack>
        <EditConflictNotice :conflict="conflict" :disabled="busy" />
        <Field label="Name" :error="errorAt(problems, 'name')">
          <TextInput
            v-model="draft.name"
            :disabled="busy"
            maxlength="300"
            aria-label="Name of the repository"
          />
        </Field>
        <Field label="Short name" optional :error="errorAt(problems, 'short_name')">
          <TextInput
            v-model="draft.short_name"
            :disabled="busy"
            placeholder="DAPO"
            maxlength="50"
            aria-label="Short name of the repository"
          />
        </Field>
        <Field label="Address" optional :error="errorAt(problems, 'address')">
          <TextArea
            v-model="draft.address"
            :disabled="busy"
            :rows="2"
            maxlength="1000"
            aria-label="Address of the repository"
          />
        </Field>
        <Field label="Link" optional :error="errorAt(problems, 'url')">
          <TextInput
            v-model="draft.url"
            :disabled="busy"
            placeholder="https://"
            maxlength="2000"
            aria-label="Link of the repository"
          />
        </Field>
        <Field label="Note" optional :error="errorAt(problems, 'note')">
          <TextArea
            v-model="draft.note"
            :disabled="busy"
            :rows="3"
            aria-label="Note on the repository"
          />
        </Field>
        <InlineNotice v-if="failure && !confirming" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <template #meta>
          <Button
            tone="danger"
            variant="soft"
            :disabled="archive.active || busy"
            @click="confirming = true"
          >
            <template #icon
              ><Icon aria-hidden="true"><component :is="icons.delete" /></Icon></template
            >Delete
          </Button>
        </template>
        <Button variant="soft" :disabled="busy" @click="requestClose">Cancel</Button>
        <Button variant="primary" :loading="saving" :disabled="archive.active" @click="save"
          >Save repository</Button
        >
      </ModalFooter>
    </template>
  </Modal>
  <Modal
    v-model:show="confirming"
    :title="`Delete ${repository.name}?`"
    size="compact"
    :busy="deleting"
  >
    <p class="fam-repo-delete">
      {{
        repository.sources
          ? `Its ${sources} stay, with their call numbers, and have no repository.`
          : 'No source is kept here.'
      }}
    </p>
    <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <Button :disabled="deleting" @click="confirming = false">Cancel</Button>
        <Button tone="danger" :loading="deleting" :disabled="archive.active" @click="remove"
          >Delete repository</Button
        >
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-repo-delete {
  margin: 0 0 12px;
  font-size: 13.5px;
  line-height: 1.5;
}
</style>
