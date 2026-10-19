<script setup lang="ts">
import { computed } from 'vue'
import { FormField, SegmentedPicker } from '@inator/ui-kit'
import { choiceOf, type LivingChoice, overrideOf, overrideText } from '../lib/living'

const props = defineProps<{
  /** What the records say (or will say), e.g. "Deceased — child Mykola born 1895". */
  records: string
  error?: string
}>()
/** `living_override`: null is Auto. */
const override = defineModel<boolean | null>({ required: true })

const options: { label: string; value: LivingChoice }[] = [
  { label: 'Auto', value: 'auto' },
  { label: 'Living', value: 'living' },
  { label: 'Deceased', value: 'deceased' },
]
const choice = computed({
  get: () => choiceOf(override.value),
  set: (value: LivingChoice) => {
    override.value = overrideOf(value)
  },
})
const sentence = computed(() =>
  override.value === null ? props.records : overrideText(props.records),
)
</script>

<template>
  <FormField surface group label="Living" :error="error">
    <SegmentedPicker v-model="choice" :options="options" aria-label="Living" size="small" />
    <p v-if="sentence" class="fam-living-control__why" aria-live="polite">{{ sentence }}</p>
  </FormField>
</template>

<style scoped>
.fam-living-control__why {
  margin: 0;
  font-size: var(--inator-font-caption);
  line-height: 1.4;
  color: var(--color-text-muted);
}
</style>
