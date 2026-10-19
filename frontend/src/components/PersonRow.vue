<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { NIcon } from 'naive-ui'
import { AlertCircle, ChevronForwardOutline, LockClosed } from '@vicons/ionicons5'
import { InteractiveRow, ToneChip } from '@inator/ui-kit'
import type { PersonSummary } from '../api/contracts'
import Portrait from './Portrait.vue'

const props = withDefaults(
  defineProps<{
    person: PersonSummary
    last?: boolean
    /** A second line instead of the lifespan with the birth place. */
    meta?: string
    /** Show the trailing chevron and chips. */
    chips?: boolean
  }>(),
  { last: false, meta: '', chips: true },
)
const router = useRouter()

const otherScript = computed(
  () =>
    props.person.other_names.find((name) => name.type === 'birth' && name.script !== 'latin')
      ?.display ?? '',
)
const line = computed(() => {
  if (props.meta) return props.meta
  const place = props.person.birth?.place_text
  return place ? `${props.person.lifespan} · ${place}` : props.person.lifespan
})
const label = computed(() => `${props.person.display_name}, ${props.person.lifespan}`)
</script>

<template>
  <InteractiveRow :last="last" :aria-label="label" @activate="router.push(`/person/${person.id}`)">
    <template #leading><Portrait :id="person.id" :size="34" /></template>
    <span class="fam-person-row__name">
      <span class="fam-person-row__display">{{ person.display_name }}</span>
      <span v-if="otherScript" class="fam-person-row__other">{{ otherScript }}</span>
    </span>
    <span class="fam-row-sub fam-ellipsis fam-years">{{ line }}</span>
    <template v-if="chips" #trailing>
      <span class="fam-person-row__trail">
        <!-- Phones keep the glyphs; the words come back from the tablet up. -->
        <ToneChip
          v-if="person.conflict"
          class="fam-person-row__chip"
          compact
          color="var(--fam-conflict)"
        >
          <template #leading><n-icon :component="AlertCircle" /></template>conflict
        </ToneChip>
        <ToneChip
          v-if="person.living"
          class="fam-person-row__chip"
          compact
          color="var(--fam-living)"
        >
          <template #leading><n-icon :component="LockClosed" /></template>living
        </ToneChip>
        <n-icon
          v-if="person.conflict"
          class="fam-person-row__glyph fam-person-row__glyph--conflict"
          :component="AlertCircle"
          aria-label="Conflicting records"
        />
        <n-icon
          v-if="person.living"
          class="fam-person-row__glyph fam-person-row__glyph--living"
          :component="LockClosed"
          aria-label="Living"
        />
        <n-icon :size="16" class="fam-person-row__chevron" :component="ChevronForwardOutline" />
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
.fam-person-row__display {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  font-weight: 500;
  color: var(--color-text-strong);
  white-space: nowrap;
  text-overflow: ellipsis;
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
.fam-person-row__glyph--living {
  color: var(--fam-living);
}
@media (max-width: 767px) {
  .fam-person-row__other,
  .fam-person-row__chip {
    display: none;
  }
  .fam-person-row__glyph {
    display: inline-flex;
  }
}
</style>
