<script setup lang="ts">
import { computed } from 'vue'
import { demo } from '../../lib/demo'

// Where the demo's data comes from, under which terms, each with its link
// (GET /demo `credits`; backend/scripts/demo/NOTICE). `compact` (the line
// above the account) names each source only, its part in the link's title;
// the sign-in page has the whole sentence. Nothing while there are none.
defineProps<{ compact?: boolean }>()
const credits = computed(() => demo.value?.credits ?? [])
</script>

<template>
  <span v-if="credits.length && compact" class="demo-credits" data-testid="demo-credits">
    Credits:
    <template v-for="(credit, index) in credits" :key="credit.url">
      <template v-if="index"> · </template
      ><a
        class="ik-quiet-link"
        :href="credit.url"
        :title="credit.what"
        target="_blank"
        rel="noopener noreferrer"
        >{{
          credit.label
        }}</a
      >
    </template>
  </span>
  <span v-else-if="credits.length" class="demo-credits" data-testid="demo-credits">
    <template v-for="(credit, index) in credits" :key="credit.url">
      <template v-if="index">; </template>{{ credit.what }}:
      <a class="ik-quiet-link" :href="credit.url" target="_blank" rel="noopener noreferrer">{{
        credit.label
      }}</a>
    </template
    >.
  </span>
</template>
