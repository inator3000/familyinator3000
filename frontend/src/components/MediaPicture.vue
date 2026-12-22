<script setup lang="ts">
import { Icon, icons, useAuthedImage } from '@inator3000/ui-kit/v2'
import { images } from '../lib/media'

// A small square picture of a media item beside its text, or a document icon;
// it opens nothing (a tile that does is MediaTile).
const props = defineProps<{ item: { thumbnail_url: string | null } }>()
const src = useAuthedImage(images, () => props.item.thumbnail_url)
</script>

<template>
  <span class="fam-picture">
    <img v-if="src" :src="src" alt="">
    <Icon v-else aria-hidden="true" :size="22"
      ><component :is="item.thumbnail_url ? icons.photos : icons.document" /></Icon
    >
  </span>
</template>

<style scoped>
.fam-picture {
  display: grid;
  place-items: center;
  overflow: hidden;
  border-radius: 8px;
  background: var(--color-surface-inset);
  color: var(--color-text-dim);
}
.fam-picture img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
</style>
