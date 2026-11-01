<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NInput } from 'naive-ui'
import {
  ActionButton,
  FormField,
  FormStack,
  InlineNotice,
  ModalFooter,
  ModalCard,
  SegmentedPicker,
  SoftButton,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { MediaKind, MediaRecord, PlaceRef } from '../api/contracts'
import { draftSnapshot } from '../lib/draft'
import { fieldErrors } from '../lib/errors'
import { KIND_LABELS } from '../lib/media'
import { placeRefOf } from '../lib/places'
import PlacePicker from './PlacePicker.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

// Title, kind, date ("Wedding, 1947"; "abt. 1953"), place and description of
// one media item.
const show = defineModel<boolean>('show', { required: true })
const props = defineProps<{ media: MediaRecord | null }>()
const emit = defineEmits<{ saved: [media: MediaRecord] }>()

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
  const media = props.media
  title.value = media.title
  kind.value = media.kind
  dateText.value = media.date?.display ?? ''
  place.value = media.place ? placeRefOf(media.place) : null
  description.value = media.description ?? ''
  failure.value = ''
  problems.value = {}
  formKey.value++
  placeTyped.value = false
  opened.value = snapshot()
})

// What the user can change, as the form opened: closing asks before throwing a
// change away (the kit's ModalCard `dirty`).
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
const dirty = computed(() => placeTyped.value || snapshot() !== opened.value)

const kindOptions = computed(() => {
  const image = props.media?.thumbnail_url !== null
  const pdf = props.media?.content_type === 'application/pdf'
  return (['photo', 'scan', 'document'] as MediaKind[])
    .filter((value) => image || value === 'document' || (pdf && value === 'scan'))
    .map((value) => ({ value, label: KIND_LABELS[value] }))
})

async function save() {
  if (!props.media || saving.value) return
  saving.value = true
  failure.value = ''
  problems.value = {}
  try {
    const saved = await api.updateMedia(props.media.id, {
      title: title.value.trim(),
      kind: kind.value,
      date: dateText.value.trim() ? { text: dateText.value.trim() } : null,
      place_id: place.value?.id ?? null,
      description: description.value.trim() || null,
    })
    emit('saved', saved)
    show.value = false
  } catch (error) {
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
  <ModalCard
    v-model:show="show"
    title="Edit"
    :subtitle="media?.title"
    size="compact"
    :busy="saving"
    :dirty="dirty"
  >
    <form @submit.prevent="save">
      <FormStack>
        <FormField label="Title" :error="at('title')">
          <n-input
            v-model:value="title"
            :disabled="saving"
            placeholder="Wedding, Lubny, 1947"
            maxlength="500"
            :input-props="{ 'aria-label': 'Title' }"
          />
        </FormField>
        <FormField v-if="kindOptions.length > 1" group label="Kind" :error="at('kind')">
          <SegmentedPicker
            v-model="kind"
            :options="kindOptions"
            aria-label="Kind"
            size="small"
            fit="content"
          />
        </FormField>
        <FormField label="Date" optional hint="1947; abt. 1953; 12 Oct 1947" :error="at('date')">
          <n-input
            v-model:value="dateText"
            :disabled="saving"
            placeholder="When it was taken or made"
            maxlength="200"
            :input-props="{ 'aria-label': 'Date' }"
          />
        </FormField>
        <PlacePicker
          :key="formKey"
          v-model="place"
          hint="where it was taken"
          :at="media?.place ?? null"
          :error="problems.place_id ?? ''"
          :disabled="saving"
          @pending="(value: boolean) => (placePending = value)"
          @typing="(value: boolean) => (placeTyped = value)"
        />
        <FormField label="Description" optional :error="at('description')">
          <n-input
            v-model:value="description"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 8 }"
            :disabled="saving"
            placeholder="Who is on it, where it was kept, what is written on the back"
            :input-props="{ 'aria-label': 'Description' }"
          />
        </FormField>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <SoftButton :disabled="saving" @click="requestClose">Cancel</SoftButton>
        <ActionButton
          :loading="saving"
          :disabled="archive.active || placePending || !title.trim()"
          @click="save"
          >Save</ActionButton
        >
      </ModalFooter>
    </template>
  </ModalCard>
</template>
