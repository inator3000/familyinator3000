<script setup lang="ts">
import { QuickChips } from '@inator/ui-kit/v2'
import { computed, watch } from 'vue'
import { callNameFits, goesByChoices } from '../lib/people'

/** Goes by, under Given names (Misaka 12-05, topic 2080): the word of the given names the
 * person is called by («Woodrow» of «Thomas Woodrow»), which short forms then use. One chip per
 * word once there are two or more; a tap sets it, a second tap clears it, and the given names
 * edited so it is gone clear it too. */
const props = defineProps<{ given: string; disabled?: boolean }>()
const callName = defineModel<string>({ required: true })

const choices = computed(() => goesByChoices(props.given, callName.value))
const options = computed(() =>
  choices.value.map((value) => ({ label: value, value, ariaLabel: `${value}: goes by` })),
)
const chosen = computed(() => callName.value.split(/\s+/).filter(Boolean).join(' '))

function pick(value: string) {
  callName.value = value === chosen.value ? '' : value
}

// Mounted even with one given name, so typing it down to one word still clears what is gone.
watch(
  () => props.given,
  (given) => {
    if (callName.value.trim() && !callNameFits(given, callName.value)) callName.value = ''
  },
)
</script>

<template>
  <div v-if="choices.length" class="fam-goes-by">
    <span class="fam-goes-by__label">Goes by</span>
    <QuickChips
      :options="options"
      :model-value="chosen || null"
      label="Goes by"
      :hint="chosen ? '' : 'the name they are called by'"
      :disabled="disabled"
      @update:model-value="pick"
    />
  </div>
</template>

<style scoped>
.fam-goes-by {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  margin-top: 6px;
  min-width: 0;
}
.fam-goes-by__label {
  font-size: 12px;
  font-weight: 600;
  color: var(--color-text-muted);
}
</style>
