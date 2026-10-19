<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { NIcon } from 'naive-ui'
import { AlertCircle, ChevronForwardOutline, LockClosed } from '@vicons/ionicons5'
import { InteractiveRow } from '@inator/ui-kit'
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
        <span
          v-if="person.conflict"
          class="fam-chip fam-chip--conflict"
          title="Conflicting records"
        >
          <n-icon :component="AlertCircle" />conflict
        </span>
        <span v-if="person.living" class="fam-chip fam-chip--living"
          ><n-icon :component="LockClosed" />living</span
        >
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
  flex: 0 10000 auto;
  min-width: 0;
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
@media (max-width: 767px) {
  .fam-person-row__trail .fam-chip {
    padding: 0 5px;
    font-size: 0;
    gap: 0;
  }
  .fam-person-row__trail .fam-chip :deep(.n-icon) {
    font-size: 12px;
  }
}
</style>
