<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'
import { NIcon } from 'naive-ui'
import { DocumentTextOutline } from '@vicons/ionicons5'
import { useAuthedImage } from '@inator/ui-kit'
import { images } from '../lib/media'
import PhotoBackdrop from './PhotoBackdrop.vue'

// One media item as a picture: the whole image over a blurred copy of itself
// (never cropped, so a scan's edges and a group photo's people stay in), or a
// document icon for a PDF or text. The frame's shape is the caller's: the
// image is out of the flow, so it never grows the tile. With `to` the tile is a
// link there instead (the "+3" tile that ends a strip), named by `label` alone.
const props = withDefaults(
  defineProps<{
    item: {
      title: string
      thumbnail_url: string | null
      preview_url: string | null
      content_type: string
    }
    /** Read out instead of the title ("Wedding, Lubny, 1947, photo 2 of 6"). */
    label?: string
    more?: number
    preview?: boolean
    to?: RouteLocationRaw | null
  }>(),
  { label: '', more: 0, preview: false, to: null },
)
defineEmits<{ open: [] }>()
// A large tile (a cover) shows the 1600 px preview, the rest the 480 px thumbnail.
const src = useAuthedImage(images, () =>
  props.preview ? props.item.preview_url : props.item.thumbnail_url,
)
const pdf = computed(() => props.item.content_type === 'application/pdf')
</script>

<template>
  <component
    :is="to ? RouterLink : 'button'"
    v-bind="to ? { to } : { type: 'button' }"
    class="fam-tile"
    :class="{ 'fam-tile--link': to }"
    :aria-label="to ? label : `Open ${label || item.title}`"
    @click="to || $emit('open')"
  >
    <template v-if="item.thumbnail_url">
      <template v-if="src">
        <PhotoBackdrop :src="src" />
        <img :src="src" alt="" draggable="false">
      </template>
    </template>
    <span v-else class="fam-tile__doc">
      <n-icon :size="26"><DocumentTextOutline /></n-icon>
      <span class="fam-tile__doc-kind">{{ pdf ? 'PDF' : 'Text' }}</span>
    </span>
    <span v-if="more" class="fam-tile__more">+{{ more }}</span>
  </component>
</template>

<style scoped>
.fam-tile {
  position: relative;
  display: block;
  width: 100%;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  padding: 0;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: var(--color-surface-inset);
  cursor: zoom-in;
}
.fam-tile--link {
  cursor: pointer;
  text-decoration: none;
}
.fam-tile:hover {
  border-color: var(--color-brand);
}
.fam-tile:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: 2px;
}
.fam-tile img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.fam-tile__doc {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: var(--color-text-muted);
  background: linear-gradient(160deg, #3a3024, #241d16);
}
.fam-tile__doc-kind {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
}
.fam-tile__more {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  background: color-mix(in srgb, var(--color-surface-0) 55%, transparent);
  color: var(--color-text-strong);
  font-size: 18px;
  font-weight: 700;
}
</style>
