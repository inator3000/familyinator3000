<script setup lang="ts">
import { TextInput, TextArea, Field, Select, FormStack } from '@inator3000/ui-kit/v2'
import { watch } from 'vue'
import type { PlaceAt, PlaceRef } from '../api/contracts'
import PlacePicker from './PlacePicker.vue'
import RepositoryPicker from './RepositoryPicker.vue'
import {
  problemAt,
  type RepositoryChoice,
  SOURCE_KINDS,
  type SourceDraft,
  type SourceKind,
} from '../lib/sources'

/**
 * A source's fields, for the source sheet and for a new source made inside a citation.
 * ``compact`` keeps what identifies a record (title, kind, repository, call number).
 */
const props = withDefaults(
  defineProps<{
    modelValue: SourceDraft
    compact?: boolean
    /** Messages keyed by the path below the source: `title`, `repository.name`, `date`, … */
    problems?: Record<string, string>
    disabled?: boolean
    /** The saved source's place as of its date (the picker's "then: …"). */
    placeAt?: PlaceAt | null
  }>(),
  { compact: false, problems: () => ({}), disabled: false, placeAt: null },
)
const emit = defineEmits<{
  'update:modelValue': [value: SourceDraft]
  /** A new place is being added in the place picker. */
  pending: [pending: boolean]
  /** A place is typed into the place picker and not picked yet. */
  typing: [typing: boolean]
  /** A repository was corrected or deleted from its picker. */
  repositories: []
}>()

// Two fields can change before the parent's value comes back (autofill, paste): build on
// the last value sent, not on the prop.
let latest = props.modelValue
watch(
  () => props.modelValue,
  (value) => (latest = value),
)
function set<Key extends keyof SourceDraft>(key: Key, value: SourceDraft[Key]) {
  latest = { ...latest, [key]: value }
  emit('update:modelValue', latest)
}

const kindOptions = SOURCE_KINDS.map((item) => ({ value: item.value, label: item.label }))

const at = (key: string) => problemAt(props.problems, key)
</script>

<template>
  <FormStack>
    <Field label="Title" :error="at('title')">
      <TextInput
        :model-value="modelValue.title"
        :disabled="disabled"
        placeholder="Metric book, Transfiguration Church"
        maxlength="500"
        aria-label="Source title"
        @update:model-value="(value: string) => set('title', value)"
      />
    </Field>
    <Field label="Kind" :error="at('kind')">
      <Select
        :model-value="modelValue.kind"
        :options="kindOptions"
        :disabled="disabled"
        aria-label="Source kind"
        @update:model-value="(value) => set('kind', (value ?? 'other') as SourceKind)"
      />
    </Field>
    <Field v-if="!compact" label="Author" optional :error="at('author')">
      <TextInput
        :model-value="modelValue.author"
        :disabled="disabled"
        placeholder="Who made or wrote it"
        maxlength="300"
        aria-label="Author"
        @update:model-value="(value: string) => set('author', value)"
      />
    </Field>
    <RepositoryPicker
      :model-value="modelValue.repository"
      :problems="problems"
      :disabled="disabled"
      @update:model-value="(value: RepositoryChoice) => set('repository', value)"
      @changed="emit('repositories')"
    />
    <Field label="Call number" optional :error="at('call_number')">
      <TextInput
        :model-value="modelValue.call_number"
        :disabled="disabled"
        placeholder="f. 1011, op. 1, spr. 2133"
        maxlength="200"
        aria-label="Call number"
        @update:model-value="(value: string) => set('call_number', value)"
      />
    </Field>
    <template v-if="!compact">
      <Field label="Date" optional hint="1921, spring 1947" :error="at('date')">
        <TextInput
          :model-value="modelValue.date_text"
          :disabled="disabled"
          placeholder="When it was made"
          maxlength="200"
          aria-label="Source date"
          @update:model-value="(value: string) => set('date_text', value)"
        />
      </Field>
      <PlacePicker
        :model-value="modelValue.place"
        hint="where it was made"
        :at="placeAt"
        :error="problems.place_id ?? ''"
        :disabled="disabled"
        @update:model-value="(value: PlaceRef | null) => set('place', value)"
        @pending="(value: boolean) => emit('pending', value)"
        @typing="(value: boolean) => emit('typing', value)"
      />
      <Field
        label="As written in the source"
        optional
        hint="the place in its own words"
        :error="at('place_text')"
      >
        <TextInput
          :model-value="modelValue.place_text"
          :disabled="disabled"
          placeholder="m. Poltava"
          maxlength="500"
          aria-label="Source place as written"
          @update:model-value="(value: string) => set('place_text', value)"
        />
      </Field>
      <Field label="Link" optional :error="at('url')">
        <TextInput
          :model-value="modelValue.url"
          :disabled="disabled"
          placeholder="https://…"
          maxlength="2000"
          aria-label="Link"
          type="url"
          inputmode="url"
          @update:model-value="(value: string) => set('url', value)"
        />
      </Field>
      <Field label="Note" optional :error="at('note')">
        <TextArea
          :model-value="modelValue.note"
          :disabled="disabled"
          placeholder="What the record is, its condition, how to find it"
          :min-rows="2"
          :max-rows="8"
          maxlength="20000"
          aria-label="Source note"
          @update:model-value="(value: string) => set('note', value)"
        />
      </Field>
    </template>
  </FormStack>
</template>
