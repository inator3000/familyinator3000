<script setup lang="ts">
// GEDCOM import in a popup, opened from People. Its content mounts
// while it is open; a job keeps running on the server when it closes.
import { Modal } from '@inator3000/ui-kit/v2'
import { ref, watch } from 'vue'
import { isDemo } from '../../lib/demo'
import DemoOff from '../demo/DemoOff.vue'
import ImportFlow from './ImportFlow.vue'

const DEMO_IMPORT_OFF =
  'GEDCOM import is off in the demo: it takes a file. Settings → Archive still exports one.'
const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{ changed: []; duplicates: [] }>()

// An upload or an attach runs in this tab: closing would drop it.
const busy = ref(false)
// The import the popup follows, kept while it is closed.
const current = ref<string | null>(null)
// Whether a job ran when the popup last looked: one that ended meanwhile is news.
const running = ref(false)
watch(show, (open) => {
  if (!open) busy.value = false
})
</script>

<template>
  <Modal v-model:show="show" title="Import GEDCOM" size="wide" :busy="busy">
    <!-- A public demo takes no files (the server refuses them too); export still works. -->
    <DemoOff v-if="isDemo" :text="DEMO_IMPORT_OFF" />
    <ImportFlow
      v-else
      v-model:current="current"
      v-model:running="running"
      @busy="(value: boolean) => (busy = value)"
      @changed="emit('changed')"
      @duplicates="emit('duplicates')"
    />
  </Modal>
</template>
