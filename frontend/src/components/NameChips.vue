<script setup lang="ts">
import { Button } from '@inator3000/ui-kit/v2'
import { computed } from 'vue'

/** Suggested values under a name field: one tap fills the field, nothing fills it alone. */
const props = defineProps<{
  /** The field the chips fill, for their accessible names. */
  field: string
  values: string[]
  /** Where they come from: "from father". */
  source: string
  current: string
}>()
const emit = defineEmits<{ pick: [value: string] }>()

const shown = computed(() => props.values.filter((value) => value !== props.current.trim()))
</script>

<template>
  <div v-if="shown.length" class="fam-chips">
    <Button
      variant="soft"
      v-for="value in shown"
      :key="value"
      size="small"
      :aria-label="`${field}: ${value} (${source})`"
      @click="emit('pick', value)"
      >{{
        value
      }}</Button
    >
    <span class="fam-chips__source">· {{ source }}</span>
  </div>
</template>

<style scoped>
.fam-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  margin-top: 6px;
  min-width: 0;
}
.fam-chips__source {
  font-size: 12px;
  color: var(--color-text-muted);
}
</style>
