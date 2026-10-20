<script setup lang="ts">
import { computed } from 'vue'

// Fills the room a whole (uncropped) photo leaves in its frame with a
// blurred, darkened copy of itself. The frame clips it and the photo sits on
// top, so it needs a positioned parent with overflow hidden.
const props = defineProps<{ src: string }>()
const style = computed(() => ({ backgroundImage: `url(${JSON.stringify(props.src)})` }))
</script>

<template>
  <span class="photo-backdrop" :style="style" aria-hidden="true" />
</template>

<style scoped>
.photo-backdrop {
  position: absolute;
  /* The blur fades towards transparent at the edges; overshoot hides that. */
  inset: -48px;
  background-position: center;
  background-size: cover;
  filter: blur(24px) brightness(0.5);
  pointer-events: none;
}
</style>
