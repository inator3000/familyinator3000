<script setup lang="ts">
import { Button } from '@inator3000/ui-kit/v2'

defineProps<{
  /** One list of the page (`usePlaceRows`, made reactive). */
  rows: { hasMore: boolean; loading: boolean; failure: string | null; more: () => void }
  /** What a screen reader hears after "Show more": which list. */
  of: string
}>()
</script>

<template>
  <div v-if="rows.hasMore" class="place-more">
    <p v-if="rows.failure" class="place-more__failure" role="alert">{{ rows.failure }}</p>
    <Button
      variant="soft"
      size="small"
      :loading="rows.loading"
      :aria-label="`${rows.failure ? 'Try again' : 'Show more'}: ${of}`"
      @click="rows.more()"
      >{{
        rows.failure ? 'Try again' : 'Show more'
      }}</Button
    >
  </div>
</template>

<style scoped>
.place-more {
  margin-top: 12px;
}
.place-more__failure {
  margin: 0 0 8px;
  color: var(--color-danger, #ff8fa1);
}
</style>
