<script setup lang="ts">
import { LoadFailure, type RecordSearchStatus } from '@inator3000/ui-kit/v2'

/**
 * What a search over the archive's records says under its box when there are no rows: that it
 * is still asking, that it failed (with «Try again»), or, only once the server has said so,
 * that nobody was found.
 */
defineProps<{
  status: RecordSearchStatus
  error: string | null
  /** The words for an answer without rows: «Nobody by that name yet.» */
  none: string
  /** Rows are shown: only a failure still has something to say. */
  shown?: boolean
}>()
const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <LoadFailure
    v-if="status === 'failed'"
    class="fam-search-note"
    :message="error ?? ''"
    @retry="emit('retry')"
  />
  <p v-else-if="status === 'searching' && !shown" class="fam-search-note" role="status">
    Searching…
  </p>
  <p v-else-if="status === 'none' && !shown" class="fam-search-note" role="status">{{ none }}</p>
</template>

<style scoped>
.fam-search-note {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
</style>
