<script setup lang="ts">
import {
  TextInput,
  TextArea,
  Button,
  Field,
  FormStack,
  InlineNotice,
  ModalFooter,
  Modal,
  SegmentedPicker,
  requestFailureMessage,
} from '@inator3000/ui-kit/v2'
import { computed, ref, shallowRef, watch } from 'vue'
import { api } from '../api/client'
import type { MediaChanges, MediaKind, MediaRecord, PlaceRef } from '../api/contracts'
import { draftSnapshot } from '../lib/draft'
import { fieldPart, placePart, useEditConflict } from '../lib/editConflict'
import { fieldErrors } from '../lib/errors'
import { KIND_LABELS } from '../lib/media'
import { placeRefOf } from '../lib/places'
import EditConflictNotice from './EditConflictNotice.vue'
import PlacePicker from './PlacePicker.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

// Title, kind, date ("Wedding, 1947"; "abt. 1953"), place and description of
// one media item.
const show = defineModel<boolean>('show', { required: true })
const props = defineProps<{ media: MediaRecord | null }>()
const emit = defineEmits<{
  saved: [media: MediaRecord]
  /** Someone else’s newer version was loaded into the form: the page shows it too. */
  newer: [media: MediaRecord]
}>()

/** The record the form was filled from: the viewer's, or a newer version loaded since. */
const base = shallowRef<MediaRecord | null>(null)
const title = ref('')
const kind = ref<MediaKind>('photo')
const dateText = ref('')
const place = ref<PlaceRef | null>(null)
const description = ref('')
const saving = ref(false)
const placePending = ref(false)
/** A place typed into the picker and not picked yet. */
const placeTyped = ref(false)
/** Remounts the place picker per opening, so its typed text never outlives the form. */
const formKey = ref(0)
const failure = ref('')
const problems = ref<Record<string, string>>({})

watch(show, (open) => {
  if (!open || !props.media) return
  fill(props.media)
  conflict.reset()
  formKey.value++
  placeTyped.value = false
})

function fill(media: MediaRecord) {
  base.value = media
  title.value = media.title
  kind.value = media.kind
  dateText.value = media.date?.display ?? ''
  place.value = media.place ? placeRefOf(media.place) : null
  description.value = media.description ?? ''
  failure.value = ''
  problems.value = {}
  opened.value = snapshot()
}

// What the user can change, as the form opened: closing asks before throwing a
// change away (the kit's Modal `dirty`).
function snapshot() {
  return draftSnapshot([
    title.value,
    kind.value,
    dateText.value,
    place.value?.id ?? null,
    description.value,
  ])
}
const opened = ref('')
const dirty = computed(() => placeTyped.value || conflict.holds || snapshot() !== opened.value)

const conflict = useEditConflict<MediaRecord>({
  load: () => api.mediaItem(base.value!.id),
  typed: () => {
    const was = base.value!
    return [
      ...fieldPart('title', 'Title', title, was.title),
      ...fieldPart('kind', 'Kind', kind, was.kind, (value) => KIND_LABELS[value]),
      ...fieldPart('date', 'Date', dateText, was.date?.display ?? ''),
      ...placePart(place, was.place),
      ...fieldPart('description', 'Description', description, was.description ?? ''),
    ]
  },
  fill: (record) => {
    fill(record)
    emit('newer', record)
  },
})

const kindOptions = computed(() => {
  const image = props.media?.thumbnail_url !== null
  const pdf = props.media?.content_type === 'application/pdf'
  return (['photo', 'scan', 'document'] as MediaKind[])
    .filter((value) => image || value === 'document' || (pdf && value === 'scan'))
    .map((value) => ({ value, label: KIND_LABELS[value] }))
})

async function save() {
  const before = base.value
  if (!before || saving.value) return
  saving.value = true
  failure.value = ''
  problems.value = {}
  try {
    // Only what changed. The date's text here is the short one, without a phrase: sending it
    // back would rewrite a date nobody touched.
    const patch: MediaChanges = {}
    if (title.value.trim() !== before.title) patch.title = title.value.trim()
    if (kind.value !== before.kind) patch.kind = kind.value
    const date = dateText.value.trim()
    if (date !== (before.date?.display ?? '')) patch.date = date ? { text: date } : null
    const placeId = place.value?.id ?? null
    if (placeId !== (before.place?.id ?? null)) patch.place_id = placeId
    const text = description.value.trim() || null
    if (text !== (before.description ?? null)) patch.description = text
    if (!Object.keys(patch).length) {
      show.value = false
      return
    }
    const saved = await api.updateMedia(before.id, { ...patch, seen_version: before.version })
    emit('saved', saved)
    show.value = false
  } catch (error) {
    if (conflict.refused(error)) return
    problems.value = fieldErrors(error)
    if (!Object.keys(problems.value).length) {
      failure.value = requestFailureMessage(error, 'The changes could not be saved')
    }
  } finally {
    saving.value = false
  }
}

const at = (key: string) =>
  Object.entries(problems.value).find(([path]) => path.split('.')[0] === key)?.[1] ?? ''
</script>

<template>
  <Modal
    v-model:show="show"
    title="Edit"
    :subtitle="media?.title"
    size="compact"
    :busy="saving"
    :dirty="dirty"
  >
    <form @submit.prevent="save">
      <FormStack>
        <EditConflictNotice :conflict="conflict" :disabled="saving" />
        <Field label="Title" :error="at('title')">
          <TextInput
            v-model="title"
            :disabled="saving"
            placeholder="Wedding, Lubny, 1947"
            maxlength="500"
            aria-label="Title"
          />
        </Field>
        <Field v-if="kindOptions.length > 1" group label="Kind" :error="at('kind')">
          <SegmentedPicker
            v-model="kind"
            :options="kindOptions"
            aria-label="Kind"
            size="small"
            fit="content"
          />
        </Field>
        <Field label="Date" optional hint="1947; abt. 1953; 12 Oct 1947" :error="at('date')">
          <TextInput
            v-model="dateText"
            :disabled="saving"
            placeholder="When it was taken or made"
            maxlength="200"
            aria-label="Date"
          />
        </Field>
        <PlacePicker
          :key="formKey"
          v-model="place"
          hint="where it was taken"
          :at="base?.place ?? null"
          :error="problems.place_id ?? ''"
          :disabled="saving"
          @pending="(value: boolean) => (placePending = value)"
          @typing="(value: boolean) => (placeTyped = value)"
        />
        <Field label="Description" optional :error="at('description')">
          <TextArea
            v-model="description"
            :min-rows="3"
            :max-rows="8"
            :disabled="saving"
            placeholder="Who is on it, where it was kept, what is written on the back"
            aria-label="Description"
          />
        </Field>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <Button variant="soft" :disabled="saving" @click="requestClose">Cancel</Button>
        <Button
          variant="primary"
          :loading="saving"
          :disabled="archive.active || placePending || !title.trim()"
          @click="save"
          >Save</Button
        >
      </ModalFooter>
    </template>
  </Modal>
</template>
