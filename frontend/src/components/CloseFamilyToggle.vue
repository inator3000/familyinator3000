<script setup lang="ts">
// The heart on a person's page: in the member's own Close family or not. Never a bare
// "Close", which on a button reads as "close this".
import { computed, ref } from 'vue'
import { Button, Icon, requestFailureMessage, useToast } from '@inator/ui-kit/v2'
import { Heart, HeartOutline } from '@vicons/ionicons5'
import { api } from '../api/client'

const props = defineProps<{ personId: string }>()
/** Whether the person is in the Close family; null while unknown. */
const close = defineModel<boolean | null>({ required: true })
const busy = ref(false)
const toast = useToast()

const label = computed(() => (close.value ? 'In close family' : 'Add to close family'))

async function toggle() {
  if (close.value === null || busy.value) return
  busy.value = true
  const adding = !close.value
  try {
    const family = adding
      ? await api.addCloseFamily([props.personId])
      : await api.removeCloseFamily(props.personId)
    close.value = family.items.some((person) => person.id === props.personId)
  } catch (error) {
    toast.error(requestFailureMessage(error, 'Close family could not be changed'))
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Button
    variant="soft"
    icon-only
    class="fam-close-toggle"
    :class="{ 'fam-close-toggle--on': close }"
    :aria-label="label"
    :title="label"
    :aria-pressed="close === null ? undefined : close ? 'true' : 'false'"
    :disabled="close === null"
    :loading="busy"
    @click="toggle"
    ><template #icon
      ><Icon><component :is="close ? Heart : HeartOutline" /></Icon></template
    ></Button
  >
</template>

<style scoped>
.fam-close-toggle--on {
  color: var(--color-brand);
}
</style>
