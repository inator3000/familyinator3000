<script setup lang="ts">
import { computed } from 'vue'
import { NIcon } from 'naive-ui'
import { AlertCircle, ChevronForwardOutline } from '@vicons/ionicons5'
import { InteractiveRow, ToneChip } from '@inator/ui-kit'
import type { PersonListItem } from '../api/contracts'
import { bornAs, otherScriptNames } from '../lib/people'
import { PROOF_LABELS } from '../lib/sources'
import Portrait from './Portrait.vue'
import ProofMark from './ProofMark.vue'

const props = withDefaults(
  defineProps<{
    person: PersonListItem
    last?: boolean
    /** A second line instead of the lifespan with the city. */
    meta?: string
    /** Show the trailing chevron and chips. */
    chips?: boolean
  }>(),
  { last: false, meta: '', chips: true },
)

// Quiet after the name, the birth name in another script (from tablets up); then
// "née Bondar" on a line of its own when the shown surname is not the birth one, so the
// surname before it is never the part that gets cut.
const born = computed(() => bornAs(props.person))
const otherScript = computed(() => otherScriptNames(props.person)[0]?.display ?? '')
const line = computed(() => {
  if (props.meta) return props.meta
  // The tree card's city: where they lived, else where they were born.
  const place = props.person.city?.name
  return place ? `${props.person.lifespan} · ${place}` : props.person.lifespan
})
const label = computed(() =>
  [
    `${props.person.display_name}, ${props.person.lifespan}`,
    props.person.sourced === false ? PROOF_LABELS.unconfirmed.toLowerCase() : '',
  ]
    .filter(Boolean)
    .join(', '),
)
</script>

<template>
  <InteractiveRow :last="last" :aria-label="label" :to="`/people/${person.id}`">
    <template #leading><Portrait :id="person.id" :url="person.portrait_url" :size="34" /></template>
    <span class="fam-person-row__name">
      <span class="fam-person-row__display">{{ person.display_name }}</span>
      <span v-if="otherScript" class="fam-person-row__other fam-person-row__script">{{
        otherScript
      }}</span>
    </span>
    <span v-if="born" class="fam-person-row__born">{{ born }}</span>
    <span class="fam-row-sub fam-ellipsis fam-years" :title="line">{{ line }}</span>
    <template v-if="chips" #trailing>
      <span class="fam-person-row__trail">
        <!-- Phones keep the glyphs; the words come back from the tablet up. -->
        <ToneChip
          v-if="person.conflict"
          class="fam-person-row__chip"
          compact
          color="var(--fam-conflict)"
        >
          <template #leading><n-icon aria-hidden="true" :component="AlertCircle" /></template
          >conflict
        </ToneChip>
        <ToneChip
          v-if="person.living"
          class="fam-person-row__chip"
          compact
          dot
          color="var(--fam-living)"
          >Living</ToneChip
        >
        <n-icon
          v-if="person.conflict"
          class="fam-person-row__glyph fam-person-row__glyph--conflict"
          :component="AlertCircle"
          aria-label="Conflicting records"
        />
        <span
          v-if="person.living"
          class="fam-person-row__glyph fam-living-dot"
          role="img"
          aria-label="Living"
        />
        <!-- No source: the hollow ring at every width, as on the tree. -->
        <ProofMark
          v-if="person.sourced === false"
          state="unconfirmed"
          :label="PROOF_LABELS.unconfirmed"
        />
        <n-icon
          aria-hidden="true"
          :size="16"
          class="fam-person-row__chevron"
          :component="ChevronForwardOutline"
        />
      </span>
    </template>
  </InteractiveRow>
</template>

<style scoped>
.fam-person-row__name {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  font-size: 13.5px;
  line-height: 1.3;
}
/* The name wraps by words where the row is narrow: every part of it stays readable. */
.fam-person-row__display {
  flex: 0 1 auto;
  min-width: 0;
  font-weight: 500;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.fam-person-row__other {
  flex: 0 4 auto;
  min-width: 5em;
  overflow: hidden;
  font-size: 12.5px;
  color: var(--color-text-dim);
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-person-row__born {
  display: block;
  overflow: hidden;
  font-size: 12.5px;
  line-height: 1.3;
  color: var(--color-text-dim);
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-person-row__trail {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.fam-person-row__chevron {
  color: var(--color-text-dim);
}
.fam-person-row__glyph {
  display: none;
  font-size: 14px;
}
.fam-person-row__glyph--conflict {
  color: var(--fam-conflict);
}
@media (max-width: 767px) {
  .fam-person-row__script,
  .fam-person-row__chip {
    display: none;
  }
  .fam-person-row__glyph {
    display: inline-flex;
  }
  .fam-person-row__glyph.fam-living-dot {
    display: inline-block;
  }
}
</style>
