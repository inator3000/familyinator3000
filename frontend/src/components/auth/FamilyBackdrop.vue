<!--
  FamilyBackdrop.vue — the sign-in and create-account backdrop: a faint field
  of a family archive (framed portraits with photo corners, oval cameos,
  letters, wedding rings) in the kit's AuthBackdrop frame, which owns the
  glow, the tilt and strength of the field, the vignette and the phone rule.
  Strokes are currentColor, the app's brand.
-->
<script setup lang="ts">
import { AuthBackdrop } from '@inator3000/ui-kit/v2'

// Line glyphs on a 64-unit square.
const glyphs = [
  // framed portrait with photo corners
  'M6 6h52v52H6z M11 19v-8h8 M45 11h8v8 M53 45v8h-8 M19 53h-8v-8 M39 27a7 7 0 1 1-14 0a7 7 0 1 1 14 0 M19 49c1-8 6-12 13-12s12 4 13 12',
  // oval cameo
  'M32 4c13 0 23 12 23 28S45 60 32 60 9 48 9 32 19 4 32 4z M38 26a6 6 0 1 1-12 0a6 6 0 1 1 12 0 M21 47c1-7 5-11 11-11s10 4 11 11',
  // letter
  'M14 6h28l10 10v42H14z M42 6v10h10 M22 28h22 M22 36h22 M22 44h14',
  // wedding rings
  'M8 36a12 12 0 1 0 24 0a12 12 0 1 0-24 0 M28 36a12 12 0 1 0 24 0a12 12 0 1 0-24 0 M24 12l4-6 4 6-4 6z',
]

// 30 cells: 6 × 5 on a computer, 4 × 8 on a phone. The order puts no glyph
// next to or straight under itself in either grid, and every kind in every
// column.
const cells = Array.from(
  { length: 30 },
  (_, cell) => glyphs[(2 * cell + Math.floor(cell / 4)) % glyphs.length],
)
</script>

<template>
  <AuthBackdrop>
    <div class="family-backdrop" data-testid="family-backdrop">
      <svg v-for="(glyph, cell) in cells" :key="cell" viewBox="0 0 64 64"><path :d="glyph" /></svg>
    </div>
  </AuthBackdrop>
</template>

<style scoped>
.family-backdrop {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  grid-template-rows: repeat(5, 1fr);
  place-items: center;
}

.family-backdrop svg {
  width: clamp(46px, 6vw, 84px);
  aspect-ratio: 1;
  overflow: visible;
  fill: none;
  stroke: currentColor;
  stroke-width: 3;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.family-backdrop path {
  vector-effect: non-scaling-stroke;
}

@media (max-width: 640px) {
  .family-backdrop {
    grid-template-columns: repeat(4, 1fr);
    grid-template-rows: repeat(8, 1fr);
  }
}
</style>
