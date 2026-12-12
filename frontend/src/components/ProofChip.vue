<script setup lang="ts">
import { ToneChip } from '@inator3000/ui-kit/v2'
import { computed } from 'vue'
import { PROOF_LABELS, type ProofState } from '../lib/sources'
import ProofMark from './ProofMark.vue'

/** A proof state as a chip: the state's mark, its colour and the legend's word (or `label`). */
const props = withDefaults(
  defineProps<{ state: ProofState; label?: string; compact?: boolean }>(),
  {
    label: '',
    compact: true,
  },
)
const COLOR: Record<ProofState, string> = {
  confirmed: 'var(--fam-confirmed)',
  unconfirmed: 'var(--fam-unsourced)',
  conflicting: 'var(--fam-conflict)',
}
const text = computed(() => props.label || PROOF_LABELS[props.state])
</script>

<template>
  <ToneChip
    :compact="compact"
    :color="COLOR[state]"
    class="fam-proof"
    :class="`fam-proof--${state}`"
  >
    <template #leading><ProofMark :state="state" :size="compact ? 11 : 13" /></template>
    {{ text }}
  </ToneChip>
</template>
