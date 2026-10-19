<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import type { PlaceAt } from '../api/contracts'
import { placeLines, placePath } from '../lib/places'

/**
 * A record's place: its name as of the record's date, linked to the place's page, and
 * today's name muted under it when that differs ("now: …"); else the record's own wording.
 */
const props = defineProps<{ place: PlaceAt | null | undefined; text?: string | null }>()

const lines = computed(() => placeLines(props.place, props.text))
</script>

<template>
  <span v-if="lines" class="fam-place-lines">
    <RouterLink v-if="place" class="fam-place-lines__main" :to="placePath(place.id)">{{
      lines.main
    }}</RouterLink>
    <span v-else class="fam-place-lines__main">{{ lines.main }}</span>
    <span v-if="lines.now" class="fam-place-lines__now">now: {{ lines.now }}</span>
  </span>
</template>

<style scoped>
.fam-place-lines {
  display: inline-flex;
  flex-direction: column;
  min-width: 0;
  overflow-wrap: anywhere;
}
.fam-place-lines__main {
  color: inherit;
  text-decoration: none;
}
a.fam-place-lines__main:hover,
a.fam-place-lines__main:focus-visible {
  color: var(--color-brand);
  text-decoration: underline;
}
.fam-place-lines__now {
  color: var(--color-text-dim);
}
</style>
