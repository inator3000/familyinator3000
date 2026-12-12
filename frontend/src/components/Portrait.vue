<script setup lang="ts">
import { useAuthedImage } from '@inator3000/ui-kit/v2'
import { computed } from 'vue'
import { images } from '../lib/media'

// A person's portrait (their square, fetched with the API's credentials) or,
// without one and while it loads, one neutral silhouette in a warm tone per person.
const props = withDefaults(
  defineProps<{
    id: string
    url?: string | null
    size?: number
    shape?: 'circle' | 'rounded'
  }>(),
  { url: null, size: 32, shape: 'circle' },
)

const TONES = [
  ['#6b5238', '#3b2c1e'],
  ['#7a5a3c', '#45321f'],
  ['#5c4a3a', '#2f261c'],
  ['#846244', '#4a3521'],
  ['#6f5a46', '#3a2e22'],
  ['#8a6a4a', '#4e3a26'],
  ['#5a4634', '#30261b'],
  ['#75593b', '#3d2d1c'],
] as const

const src = useAuthedImage(images, () => props.url)
const tone = computed(() => {
  let hash = 0
  for (const char of props.id) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  return TONES[hash % TONES.length]!
})
const style = computed(() => ({
  width: `${props.size}px`,
  height: `${props.size}px`,
  background: `linear-gradient(135deg, ${tone.value[0]}, ${tone.value[1]})`,
}))
</script>

<template>
  <span class="fam-portrait" :class="`fam-portrait--${shape}`" :style="style" aria-hidden="true">
    <img v-if="src" :src="src" alt="" draggable="false" class="fam-portrait__img">
    <svg v-else viewBox="0 0 40 40" width="100%" height="100%">
      <circle cx="20" cy="15.5" r="6.5" fill="rgba(255, 232, 200, 0.3)" />
      <path d="M8 40v-6c0-5.5 5.4-9.5 12-9.5s12 4 12 9.5v6z" fill="rgba(255, 232, 200, 0.3)" />
    </svg>
  </span>
</template>

<style scoped>
.fam-portrait {
  display: inline-block;
  flex: 0 0 auto;
  overflow: hidden;
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.25);
}
.fam-portrait svg,
.fam-portrait__img {
  display: block;
  width: 100%;
  height: 100%;
}
.fam-portrait__img {
  object-fit: cover;
}
.fam-portrait--circle {
  border-radius: 50%;
}
.fam-portrait--rounded {
  border-radius: 8px;
}
</style>
