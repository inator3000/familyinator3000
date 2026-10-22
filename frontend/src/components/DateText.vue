<script setup lang="ts">
import { computed } from 'vue'
import { dateRuns } from '../lib/dates'

/**
 * A date text as the server wrote it, each date kept on one line: where its column is narrow it
 * wraps only between dates ("bet. 3 May 1910" / "and 4 Jun 1912"), never inside one.
 */
const props = defineProps<{ text: string }>()
const runs = computed(() => dateRuns(props.text))
</script>

<template>
  <span
    ><template v-for="(run, index) in runs" :key="index"
      ><span v-if="run.date" class="fam-date-text__date">{{ run.text }}</span
      ><template v-else>{{ run.text }}</template></template
    ></span
  >
</template>

<style scoped>
.fam-date-text__date {
  white-space: nowrap;
}
</style>
