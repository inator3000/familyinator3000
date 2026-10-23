<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { NInput } from 'naive-ui'
import { FormField, SegmentedPicker, ToggleField, useRequestGate } from '@inator/ui-kit'
import { isApiError } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { DateQualifier, DateRead, DateValue } from '../api/contracts'
import {
  composeDate,
  type DateDraft,
  dateKey,
  draftFromDate,
  isRanged,
  KEPT_QUALIFIERS,
  QUALIFIER_OPTIONS,
} from '../lib/dates'
import { validationMessage } from '../lib/errors'

/**
 * A genealogical date: qualifier, one or two typed parts, the calendar. Emits the
 * text the API parses (`{text}`, with a kept phrase `{text, phrase}`) or null when
 * empty; `initial` fills it from a stored date.
 */
const props = defineProps<{
  initial?: DateRead | null
  /** The save's 422 for this date. */
  error?: string
  label?: string
}>()
const value = defineModel<DateValue | null>({ required: true })

// Filled once: the parent remounts the input for another date.
const draft = ref<DateDraft>(draftFromDate(props.initial))

const qualifierOptions = computed(() => {
  const own = props.initial?.qualifier
  const kept = own ? KEPT_QUALIFIERS[own] : undefined
  return kept && own ? [...QUALIFIER_OPTIONS, { label: kept, value: own }] : QUALIFIER_OPTIONS
})
const ranged = computed(() => isRanged(draft.value.qualifier))
const joiner = computed(() => (draft.value.qualifier === 'between' ? 'and' : 'to'))
const keepsPhrase = computed(() => !!props.initial?.phrase)

const composed = computed(() => composeDate(draft.value))
const key = computed(() => dateKey(composed.value))
watch(
  composed,
  (next) => {
    if (dateKey(next) !== dateKey(value.value)) value.value = next
  },
  { immediate: true },
)

// -- preview: the newest text's answer only --------------------------------------

const preview = ref<{ key: string; display: string } | null>(null)
const previewError = ref<{ key: string; message: string } | null>(null)
const gate = useRequestGate({ abortable: true })
let timer: ReturnType<typeof setTimeout> | undefined

const missingEnd = computed(
  () => ranged.value && !!draft.value.start.trim() && !draft.value.end.trim(),
)

watch(
  key,
  (current) => {
    clearTimeout(timer)
    gate.invalidate()
    const date = composed.value
    if (!date?.text || missingEnd.value) return
    timer = setTimeout(async () => {
      const request = gate.start()
      try {
        const answer = await api.previewDate(date, { signal: request.signal })
        if (request.isCurrent()) preview.value = { key: current, display: answer.display }
      } catch (error) {
        if (!request.isCurrent()) return
        if (isApiError(error) && error.status === 422)
          previewError.value = { key: current, message: validationMessage(error) || 'Not a date' }
        // Anything else: no preview; the save still checks the date.
      }
    }, 300)
  },
  { immediate: true },
)
onBeforeUnmount(() => clearTimeout(timer))

const shownPreview = computed(() =>
  preview.value && preview.value.key === key.value ? preview.value.display : '',
)
const shownError = computed(() => {
  if (props.error) return props.error
  return previewError.value && previewError.value.key === key.value
    ? previewError.value.message
    : ''
})

function setQualifier(next: DateQualifier) {
  draft.value = { ...draft.value, qualifier: next }
}
</script>

<template>
  <div class="fam-date">
    <FormField
      surface
      group
      :label="label ?? 'Date'"
      hint="year, month or full date"
      :error="shownError"
    >
      <SegmentedPicker
        class="fam-date__qualifier"
        :model-value="draft.qualifier"
        :options="qualifierOptions"
        aria-label="Date qualifier"
        size="small"
        @update:model-value="setQualifier"
      />
      <div class="fam-date__parts" :class="{ 'fam-date__parts--ranged': ranged }">
        <n-input
          v-model:value="draft.start"
          :placeholder="ranged ? '1880' : '14 May 1921, 07.07.2012, May 1921, 1921'"
          :input-props="{ 'aria-label': ranged ? `${label ?? 'Date'}, first` : (label ?? 'Date') }"
          maxlength="90"
        />
        <template v-if="ranged">
          <span class="fam-date__joiner">{{ joiner }}</span>
          <n-input
            v-model:value="draft.end"
            placeholder="1885"
            :input-props="{ 'aria-label': `${label ?? 'Date'}, ${joiner}` }"
            maxlength="90"
          />
        </template>
      </div>
      <p v-if="missingEnd && !shownError" class="fam-date__preview">
        Add the date after “{{ joiner }}”
      </p>
      <p v-else-if="shownPreview && !shownError" class="fam-date__preview" aria-live="polite">
        Reads as <strong>{{ shownPreview }}</strong>
      </p>
    </FormField>
    <ToggleField
      v-model="draft.julian"
      label="Julian calendar (O.S.)"
      description="Metric books before 1918 use the Julian calendar"
      size="small"
    />
    <FormField surface v-if="keepsPhrase" label="Date phrase" optional hint="kept with the date">
      <n-input v-model:value="draft.phrase" maxlength="500" />
    </FormField>
  </div>
</template>

<style scoped>
.fam-date {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.fam-date__parts {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  align-items: center;
}
.fam-date__parts--ranged {
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
}
.fam-date__joiner {
  font-size: 12.5px;
  color: var(--color-text-muted);
}
/* A note on the date just typed: as close under it as an error would be. */
.fam-date__preview {
  margin: -4px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-date__preview strong {
  font-weight: 600;
  color: var(--color-text-strong);
}
/* Six qualifiers do not fit one row on a phone: two rows of three. */
@media (max-width: 520px) {
  .fam-date__qualifier {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
