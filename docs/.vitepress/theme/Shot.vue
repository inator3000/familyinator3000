<script setup lang="ts">
import { computed } from 'vue'
import { withBase } from 'vitepress'
import { FAMILIES, type Family } from './examples'

// A docs screenshot in each example family: both images are in the page, and CSS shows
// the one the Examples switch chose. `only` keeps a shot of a feature one family has on
// that family whatever the switch says, with `note` under it. `common`: one image for both
// (no family in it). A desktop shot gets the thin frame (`shot`).
// Files: /screenshots/<family>/<name>.webp, or /screenshots/<name>.webp.
const props = defineProps<{
  name: string
  alt?: string
  roosevelt?: string
  kosach?: string
  only?: Family
  note?: string
  common?: boolean
}>()

const phone = computed(() => props.name.startsWith('phone-'))
const size = computed(() => (phone.value ? { width: 412, height: 915 } : { width: 1280, height: 800 }))
const images = computed(() => {
  if (props.common) return [{ key: 'common', src: `/screenshots/${props.name}.webp`, alt: props.alt ?? '' }]
  const families = props.only ? FAMILIES.filter((one) => one.id === props.only) : FAMILIES
  return families.map((one) => ({
    key: props.only ? 'common' : one.id,
    src: `/screenshots/${one.id}/${props.name}.webp`,
    alt: props[one.id] ?? props.alt ?? '',
  }))
})
</script>

<template>
  <span class="fam-shot">
    <img
      v-for="image in images"
      :key="image.key"
      :class="['fam-shot__img', `fam-shot__img--${image.key}`, { shot: !phone }]"
      :src="withBase(image.src)"
      :alt="image.alt"
      :width="size.width"
      :height="size.height"
      loading="lazy"
      decoding="async"
    />
    <span v-if="note" class="fam-shot__note">{{ note }}</span>
  </span>
</template>
