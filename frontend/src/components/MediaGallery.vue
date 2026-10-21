<script setup lang="ts">
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import type { MediaRef } from '../api/contracts'
import { mediaCaption } from '../lib/media'
import MediaTile from './MediaTile.vue'

// Photos and scans as mockup A's tiles: the first, whole, over a blurred copy
// of itself, the next ones as squares in rows of four under it (six on a wide
// page when all show). With `strip` at most `size` squares show; when there are
// more photos, the last square is a "+N" tile (N photos not shown) over a dimmed
// photo, leading to `more`, or without one opening the viewer at that photo.
/** What a tile and its caption show: a linked item (MediaRef) or a gallery one (MediaSummary). */
type Shown = Pick<
  MediaRef,
  'id' | 'title' | 'thumbnail_url' | 'preview_url' | 'content_type' | 'date'
>

const props = withDefaults(
  defineProps<{
    media: Shown[]
    /** At most `size` squares under the cover, the last one "+N" to `more` when
     *  they do not all fit; all of them without it. */
    strip?: { size: number; more?: RouteLocationRaw | null } | null
  }>(),
  { strip: null },
)
defineEmits<{ open: [index: number] }>()

const cover = computed(() => props.media[0] ?? null)
const rest = computed(() => props.media.slice(1))
const overflows = computed(() => props.strip !== null && rest.value.length > props.strip.size)
const squares = computed(() =>
  overflows.value ? rest.value.slice(0, props.strip!.size - 1) : rest.value,
)
const moreTile = computed(() => (overflows.value ? rest.value[squares.value.length]! : null))
const hidden = computed(() => rest.value.length - squares.value.length)

function label(item: Shown, index: number) {
  return `${item.title}, ${index + 1} of ${props.media.length}`
}
</script>

<template>
  <div v-if="cover" class="fam-gallery">
    <figure class="fam-gallery__cover">
      <div class="fam-gallery__cover-frame">
        <MediaTile :item="cover" :label="label(cover, 0)" preview @open="$emit('open', 0)" />
      </div>
      <figcaption class="fam-gallery__caption">
        <span class="fam-ellipsis fam-gallery__title">{{ cover.title }}</span>
        <span v-if="mediaCaption(cover)" class="fam-gallery__date">{{ mediaCaption(cover) }}</span>
      </figcaption>
    </figure>
    <div
      v-if="squares.length"
      class="fam-gallery__strip"
      :class="{ 'fam-gallery__strip--all': strip === null }"
    >
      <div v-for="(item, index) in squares" :key="item.id" class="fam-gallery__cell">
        <MediaTile :item="item" :label="label(item, index + 1)" @open="$emit('open', index + 1)" />
      </div>
      <div v-if="moreTile && strip" class="fam-gallery__cell">
        <MediaTile
          :item="moreTile"
          :more="hidden"
          :label="
            strip.more
              ? `+${hidden} more: all ${media.length} photos`
              : `+${hidden} more: ${label(moreTile, squares.length + 1)}`
          "
          :to="strip.more ?? null"
          @open="$emit('open', squares.length + 1)"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.fam-gallery {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
}
.fam-gallery__cover {
  margin: 0;
}
.fam-gallery__cover-frame {
  aspect-ratio: 4 / 3;
  /* A wide page keeps the cover to a screenful; the picture stays whole inside. */
  max-height: 520px;
  width: 100%;
}
.fam-gallery__caption {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  margin-top: 6px;
  font-size: 12.5px;
}
.fam-gallery__title {
  flex: 1;
  color: var(--color-text-strong);
}
.fam-gallery__date {
  flex: 0 0 auto;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
}
/* Equal squares in rows of four, whatever the photos' shapes. */
.fam-gallery__strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}
/* Everything shown (an event's page): more squares to a row where the page is wide. */
@media (min-width: 900px) {
  .fam-gallery__strip--all {
    grid-template-columns: repeat(6, minmax(0, 1fr));
  }
}
.fam-gallery__cell {
  aspect-ratio: 1;
  min-width: 0;
}
</style>
