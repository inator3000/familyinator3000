<script setup lang="ts">
import { InlineNotice } from '@inator3000/ui-kit/v2'

// In place of a settings page or an upload the public demo turns off; the
// server refuses their routes as well.
defineProps<{ text: string }>()
</script>

<template>
  <InlineNotice tone="info" data-testid="demo-off">{{ text }}</InlineNotice>
</template>
