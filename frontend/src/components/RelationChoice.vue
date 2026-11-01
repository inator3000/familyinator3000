<script setup lang="ts">
// Two claims on how a child belongs to a parent, from two families of one couple joined
// into one or from a duplicate child's two links in one family: the member picks the one
// to keep (Misaka 20484, 20820). The import's review screen and the merge preview both ask
// with this.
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
  /** Which family, where one child and parent are asked about in more than one. */
  aside?: string | null
  /** The claim kept unless another is picked (the first family's, or the survivor's), then the others'. */
  claims: readonly ChildRelation[]
  disabled?: boolean
}>()
const relation = defineModel<ChildRelation>({ required: true })

const inFamily = computed(() => (props.aside ? ` ${props.aside}` : ''))
const options = computed(() =>
  props.claims.map((value) => ({ value, label: RELATION_WORDS[value] })),
)
</script>

<template>
  <FormField group :label="`${child}, child of ${parent}${inFamily}`">
    <SegmentedPicker
      v-model="relation"
      :options="options"
      :aria-label="`How ${child} is ${parent}'s child${inFamily}`"
      :disabled="disabled"
      fit="content"
      size="small"
    />
  </FormField>
</template>
