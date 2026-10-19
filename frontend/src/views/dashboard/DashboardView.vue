<script setup lang="ts">
import { EmptyState, PageHeader, PageShell } from '@inator/ui-kit'
</script>

<template>
  <PageShell>
    <PageHeader title="Home" />
    <EmptyState
      title="No people yet"
      description="People you add to the family tree will show up here."
    />
  </PageShell>
</template>
