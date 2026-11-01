<script setup lang="ts">
import { h, watch } from 'vue'
import { NIcon, NInput } from 'naive-ui'
import { FormField, FormSelect, FormStack } from '@inator/ui-kit'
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

const kindOptions = SOURCE_KINDS.map((kind) => ({
  value: kind.value,
  label: () =>
    h('span', { style: 'display: inline-flex; align-items: center; gap: 8px' }, [
      h(NIcon, { component: kind.icon, size: 16, 'aria-hidden': 'true' }),
      kind.label,
    ]),
  // What the select's filter and screen readers read.
  text: kind.label,
}))

const at = (key: string) => problemAt(props.problems, key)
</script>

<template>
  <FormStack>
    <FormField surface label="Title" :error="at('title')">
      <n-input
        :value="modelValue.title"
        :disabled="disabled"
        placeholder="Metric book, Transfiguration Church"
        maxlength="500"
        :input-props="{ 'aria-label': 'Source title' }"
        @update:value="(value: string) => set('title', value)"
      />
    </FormField>
    <FormField surface label="Kind" :error="at('kind')">
      <FormSelect
        :value="modelValue.kind"
        :options="kindOptions"
        :disabled="disabled"
        aria-label="Source kind"
        @update:value="(value) => set('kind', (value ?? 'other') as SourceKind)"
      />
    </FormField>
    <FormField surface v-if="!compact" label="Author" optional :error="at('author')">
      <n-input
        :value="modelValue.author"
        :disabled="disabled"
        placeholder="Who made or wrote it"
        maxlength="300"
        :input-props="{ 'aria-label': 'Author' }"
        @update:value="(value: string) => set('author', value)"
      />
    </FormField>
    <RepositoryPicker
      :model-value="modelValue.repository"
      :problems="problems"
      :disabled="disabled"
      @update:model-value="(value: RepositoryChoice) => set('repository', value)"
    />
    <FormField surface label="Call number" optional :error="at('call_number')">
      <n-input
        :value="modelValue.call_number"
        :disabled="disabled"
        placeholder="f. 1011, op. 1, spr. 2133"
        maxlength="200"
        :input-props="{ 'aria-label': 'Call number' }"
        @update:value="(value: string) => set('call_number', value)"
      />
    </FormField>
    <template v-if="!compact">
      <FormField surface label="Date" optional hint="1921, spring 1947" :error="at('date')">
        <n-input
          :value="modelValue.date_text"
          :disabled="disabled"
          placeholder="When it was made"
          maxlength="200"
          :input-props="{ 'aria-label': 'Source date' }"
          @update:value="(value: string) => set('date_text', value)"
        />
      </FormField>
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
      <FormField
        surface
        label="As written in the source"
        optional
        hint="the place in its own words"
        :error="at('place_text')"
      >
        <n-input
          :value="modelValue.place_text"
          :disabled="disabled"
          placeholder="m. Poltava"
          maxlength="500"
          :input-props="{ 'aria-label': 'Source place as written' }"
          @update:value="(value: string) => set('place_text', value)"
        />
      </FormField>
      <FormField surface label="Link" optional :error="at('url')">
        <n-input
          :value="modelValue.url"
          :disabled="disabled"
          placeholder="https://…"
          maxlength="2000"
          :input-props="{ 'aria-label': 'Link', type: 'url', inputmode: 'url' }"
          @update:value="(value: string) => set('url', value)"
        />
      </FormField>
      <FormField surface label="Note" optional :error="at('note')">
        <n-input
          :value="modelValue.note"
          :disabled="disabled"
          type="textarea"
          placeholder="What the record is, its condition, how to find it"
          :autosize="{ minRows: 2, maxRows: 8 }"
          maxlength="20000"
          :input-props="{ 'aria-label': 'Source note' }"
          @update:value="(value: string) => set('note', value)"
        />
      </FormField>
    </template>
  </FormStack>
</template>
