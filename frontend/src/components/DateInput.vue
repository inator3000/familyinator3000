<script setup lang="ts">
import { TextInput, Field, SegmentedPicker, ToggleField } from '@inator3000/ui-kit/v2'
import { computed, ref, watch } from 'vue'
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
import { useTypedDate } from '../lib/typedDate'

/**
 * A genealogical date: qualifier, one or two typed parts, the calendar. Emits the
 * text the API parses (`{text}`, with a kept phrase `{text, phrase}`) or null when
 * empty; `initial` fills it from a stored date.
 */
const props = defineProps<{
  initial?: DateRead | null
  /** What was typed into an earlier input, put back: it wins over `initial`. */
  typed?: DateDraft | null
  /** The save's 422 for this date. */
  error?: string
  label?: string
}>()
const value = defineModel<DateValue | null>({ required: true })

// Filled once: the parent remounts the input for another date.
const draft = ref<DateDraft>(props.typed ? { ...props.typed } : draftFromDate(props.initial))
defineExpose({ draft })

const qualifierOptions = computed(() => {
  const own = props.initial?.qualifier
  const kept = own ? KEPT_QUALIFIERS[own] : undefined
  return kept && own ? [...QUALIFIER_OPTIONS, { label: kept, value: own }] : QUALIFIER_OPTIONS
})
const ranged = computed(() => isRanged(draft.value.qualifier))
const joiner = computed(() => (draft.value.qualifier === 'between' ? 'and' : 'to'))
const keepsPhrase = computed(() => !!props.initial?.phrase)

const composed = computed(() => composeDate(draft.value))
watch(
  composed,
  (next) => {
    if (dateKey(next) !== dateKey(value.value)) value.value = next
  },
  { immediate: true },
)

// -- what the server reads it as ------------------------------------------------

const missingEnd = computed(
  () => ranged.value && !!draft.value.start.trim() && !draft.value.end.trim(),
)
const { reading, error: readingError } = useTypedDate(
  computed(() => (missingEnd.value ? null : composed.value)),
)
const shownPreview = computed(() => reading.value?.display ?? '')
const shownError = computed(() => props.error || readingError.value)

function setQualifier(next: DateQualifier) {
  draft.value = { ...draft.value, qualifier: next }
}
</script>

<template>
  <div class="fam-date">
    <Field group :label="label ?? 'Date'" hint="year, month or full date" :error="shownError">
      <!-- Six qualifiers do not fit a phone's row: two rows of three there (the kit's phoneColumns). -->
      <SegmentedPicker
        :model-value="draft.qualifier"
        :options="qualifierOptions"
        aria-label="Date qualifier"
        size="small"
        :phone-columns="3"
        @update:model-value="setQualifier"
      />
      <div class="fam-date__parts" :class="{ 'fam-date__parts--ranged': ranged }">
        <TextInput
          v-model="draft.start"
          :placeholder="ranged ? '1880' : '14 May 1921, 07.07.2012, c. 1921, 1921'"
          :aria-label="ranged ? `${label ?? 'Date'}, first` : (label ?? 'Date')"
          maxlength="90"
        />
        <template v-if="ranged">
          <span class="fam-date__joiner">{{ joiner }}</span>
          <TextInput
            v-model="draft.end"
            placeholder="1885"
            :aria-label="`${label ?? 'Date'}, ${joiner}`"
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
    </Field>
    <ToggleField
      v-model="draft.julian"
      label="Julian calendar (O.S.)"
      description="Metric books before 1918 use the Julian calendar"
    />
    <Field v-if="keepsPhrase" label="Date phrase" optional hint="kept with the date">
      <TextInput v-model="draft.phrase" maxlength="500" />
    </Field>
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
</style>
