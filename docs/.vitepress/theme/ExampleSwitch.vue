<script setup lang="ts">
import { onMounted } from 'vue'
import { FAMILIES, choose, family, follow } from './examples'

// The Examples switch above a page's first screenshot: which family every screenshot of
// the site shows. Two toggle buttons; the pressed one is the family on screen.
onMounted(follow)
</script>

<template>
  <div class="fam-examples" role="group" aria-label="Examples in the screenshots">
    <span class="fam-examples__label" aria-hidden="true">Examples:</span>
    <button
      v-for="one in FAMILIES"
      :key="one.id"
      type="button"
      class="fam-examples__choice"
      :data-family="one.id"
      :aria-pressed="family === one.id"
      @click="choose(one.id)"
    >
      {{ one.name }} <span class="fam-examples__language">({{ one.language }})</span>
    </button>
  </div>
</template>
