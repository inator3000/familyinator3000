<script setup lang="ts">
// Two families of one couple, joined into one, say different things about how a child
// belongs to one of the couple: the member picks the claim to keep (Misaka 20484). The
// import's review screen and the merge preview both ask with this.
import { computed } from 'vue'
import { FormField, SegmentedPicker } from '@inator/ui-kit'
import type { ChildRelation } from '../api/contracts'

const RELATION_WORDS: Record<ChildRelation, string> = {
  birth: 'Birth',
  adopted: 'Adopted',
  foster: 'Foster',
  unknown: 'Unknown',
}

const props = defineProps<{
  child: string
  parent: string
  /** The claim kept unless another is picked (the first family's), then the other's. */
  claims: readonly ChildRelation[]
  disabled?: boolean
}>()
const relation = defineModel<ChildRelation>({ required: true })

const options = computed(() =>
  props.claims.map((value) => ({ value, label: RELATION_WORDS[value] })),
)
</script>

<template>
  <FormField group :label="`${child}, child of ${parent}`">
    <SegmentedPicker
      v-model="relation"
      :options="options"
      :aria-label="`How ${child} is ${parent}'s child`"
      :disabled="disabled"
      fit="content"
      size="small"
    />
  </FormField>
</template>
