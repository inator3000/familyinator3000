<script setup lang="ts">
// GEDCOM import in a popup, opened from People and Home. Its content mounts
// while it is open; a job keeps running on the server when it closes.
import { ref, watch } from 'vue'
import { ModalCard } from '@inator/ui-kit'
import ImportFlow from './ImportFlow.vue'

const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{ changed: [] }>()

// An upload or an attach runs in this tab: closing would drop it.
const busy = ref(false)
watch(show, (open) => {
  if (!open) busy.value = false
})
</script>

<template>
  <ModalCard v-model:show="show" title="Import GEDCOM" size="wide" :busy="busy">
    <ImportFlow @busy="(value: boolean) => (busy = value)" @changed="emit('changed')" />
  </ModalCard>
</template>
