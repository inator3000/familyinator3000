<script setup lang="ts">
import { Button, Card, EmptyState, LoadFailure, Loading } from '@inator3000/ui-kit/v2'

/**
 * A record's page around the record (`useRecordPage`): loading, not in the archive, could not
 * be loaded; the record itself is the default slot. A record that is shown stays when reading
 * it again fails, with the failure and «Try again» above it.
 */
defineProps<{
  /** The record is there to show. */
  shown: boolean
  loading: boolean
  failure: string
  notFound: boolean
  /** Why it may be missing: «This person may have been deleted.» */
  gone: string
  /** The list to go on from. */
  list: string
  listLabel: string
}>()
const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <Card v-if="notFound">
    <EmptyState title="Not in the archive" :description="gone">
      <template #actions><Button variant="primary" :to="list">{{ listLabel }}</Button></template>
    </EmptyState>
  </Card>
  <template v-else>
    <LoadFailure v-if="failure" :message="failure" :retrying="loading" @retry="emit('retry')" />
    <Loading v-else-if="!shown" label="Loading…" />
    <slot v-if="shown" />
  </template>
</template>
