<script setup lang="ts">
import { LEGEND } from '../lib/proof'
import { marriageText } from '../lib/treeLayout'
import type { FamilySide } from '../lib/treeSides'
import ProofMark from './ProofMark.vue'

/** What the marks mean: confirmed, no source, conflict, living — one line, wrapping on phones.
 * With `lines`, the tree's lines too (koseki style): a couple's lines with their year labels,
 * then on a row of their own a birth child's single drop, an adopted or foster child's double
 * drop, and the dotted lines of families joined by marriage, not by blood. With `sides`, the
 * family sides' stripes shown on the tree. `smallLabels`: the tree is the phone's, whose
 * couple labels are smaller, and so are the samples. */
withDefaults(
  defineProps<{
    compact?: boolean
    lines?: boolean
    sides?: { side: FamilySide; label: string }[]
    smallLabels?: boolean
  }>(),
  {
    compact: false,
    lines: false,
    sides: () => [],
    smallLabels: false,
  },
)

/** The samples are the labels themselves, written by the tree's own rule: a marriage, and a
 * couple that ended. */
const marriedSample = marriageText({ marriage: '1980', divorce: null })
const divorcedSample = marriageText({ marriage: '1980', divorce: '1985' })
</script>

<template>
  <div class="fam-legend-groups" :class="{ 'fam-legend-groups--compact': compact }">
    <ul class="fam-legend" :class="{ 'fam-legend--compact': compact }" aria-label="Legend">
      <li v-for="item in LEGEND" :key="item.state" class="fam-legend__item">
        <ProofMark :state="item.state" :size="compact ? 11 : 12" />{{ item.label }}
      </li>
    </ul>
    <ul
      v-if="sides.length"
      class="fam-legend"
      :class="{ 'fam-legend--compact': compact }"
      aria-label="Family sides"
    >
      <li v-for="item in sides" :key="item.side" class="fam-legend__item">
        <span
          class="fam-legend__side"
          :style="{ background: `var(--fam-side-${item.side})` }"
          aria-hidden="true"
        />{{ item.label }}
      </li>
    </ul>
    <ul
      v-if="lines"
      class="fam-legend"
      :class="{ 'fam-legend--compact': compact }"
      aria-label="Couple lines"
    >
      <li class="fam-legend__item">
        <svg class="fam-legend__line" width="20" height="10" viewBox="0 0 20 10" aria-hidden="true">
          <path d="M2 1.5H18M2 8.5H18" />
        </svg>
        Marriage
      </li>
      <!-- A divorce, annulment or separation: the couple's own line dashed, and its year label
           reads "married ÷ divorced" (a dashed line down to a child is that child drawn under
           another family). -->
      <li class="fam-legend__item">
        <svg class="fam-legend__line" width="20" height="8" viewBox="0 0 20 8" aria-hidden="true">
          <path d="M2 4H18" stroke-dasharray="4 3" />
        </svg>
        Couple divorced / ended
      </li>
      <li class="fam-legend__item fam-legend__item--wide">
        <span
          class="fam-couple-years"
          :class="{ 'fam-couple-years--small': smallLabels }"
          aria-hidden="true"
          >{{
            marriedSample
          }}</span
        >
        Married 1980
      </li>
      <li class="fam-legend__item fam-legend__item--wide">
        <span
          class="fam-couple-years fam-couple-years--ended"
          :class="{ 'fam-couple-years--small': smallLabels }"
          aria-hidden="true"
          >{{
            divorcedSample
          }}</span
        >
        Married 1980, divorced 1985
      </li>
    </ul>
    <ul
      v-if="lines"
      class="fam-legend"
      :class="{ 'fam-legend--compact': compact }"
      aria-label="Child lines"
    >
      <li class="fam-legend__item">
        <svg class="fam-legend__line" width="10" height="12" viewBox="0 0 10 12" aria-hidden="true">
          <path d="M5 1V11" />
        </svg>
        Birth child
      </li>
      <li class="fam-legend__item">
        <svg class="fam-legend__line" width="10" height="12" viewBox="0 0 10 12" aria-hidden="true">
          <path d="M1.5 1H8.5M1.5 1V11M8.5 1V11" />
        </svg>
        Adopted / foster
      </li>
      <li class="fam-legend__item">
        <svg
          class="fam-legend__line fam-legend__line--quiet"
          width="20"
          height="6"
          viewBox="0 0 20 6"
          aria-hidden="true"
        >
          <path d="M2 3H18" stroke-dasharray="0 4" stroke-linecap="round" />
        </svg>
        Non-blood
      </li>
    </ul>
  </div>
</template>

<style scoped>
.fam-legend-groups {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.fam-legend-groups--compact {
  gap: 4px;
}
.fam-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin: 0;
  padding: 0;
  font-size: 12px;
  color: var(--color-text-muted);
  list-style: none;
}
.fam-legend__item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}
/* A long item takes a whole row where the legend is a two-column grid (the phone's card). */
.fam-legend__item--wide {
  grid-column: 1 / -1;
}
/* The line's shape, a little brighter than the canvas wires so it reads at legend size. */
.fam-legend__line {
  fill: none;
  stroke: color-mix(in srgb, var(--color-text-strong) 45%, transparent);
  stroke-width: 1.5;
}
/* Non-blood: the neutral wire colour, told apart by its dots alone (no accent hue). */
.fam-legend__line--quiet {
  stroke: var(--color-border-strong);
  stroke-width: 2;
}
/* The card stripe, as it stands on a card's edge. */
.fam-legend__side {
  width: 4px;
  height: 12px;
  border-radius: 2px;
}
.fam-legend--compact {
  gap: 4px 10px;
  font-size: 11px;
}
.fam-legend--compact .fam-legend__item {
  gap: 5px;
}
</style>
