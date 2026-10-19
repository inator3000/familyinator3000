<script setup lang="ts">
import { NIcon } from 'naive-ui'
import { AddOutline } from '@vicons/ionicons5'
import type { PartnerFamily } from '../api/contracts'
import type { EventRequest } from './EventDrawer.vue'

/** A partner row's marriage and divorce as buttons that open the family event ("Add marriage" when none). */
const props = defineProps<{ family: PartnerFamily }>()
const emit = defineEmits<{ open: [request: EventRequest] }>()

function edit(eventId: string) {
  emit('open', { familyId: props.family.family_id, eventId })
}
</script>

<template>
  <div class="fam-family-events">
    <button
      v-if="family.marriage"
      type="button"
      class="fam-family-events__link"
      :aria-label="`Edit the marriage, ${family.marriage.date?.display ?? 'no date'}`"
      @click="edit(family.marriage.event_id)"
    >
      m. {{ family.marriage.date?.display ?? 'date unknown' }}
    </button>
    <button
      v-else
      type="button"
      class="fam-family-events__link"
      @click="emit('open', { familyId: family.family_id, type: 'marriage' })"
    >
      <n-icon :component="AddOutline" size="13" />Add marriage
    </button>
    <button
      v-if="family.divorce"
      type="button"
      class="fam-family-events__link"
      :aria-label="`Edit the divorce, ${family.divorce.date?.display ?? 'no date'}`"
      @click="edit(family.divorce.event_id)"
    >
      div. {{ family.divorce.date?.display ?? 'date unknown' }}
    </button>
  </div>
</template>

<style scoped>
.fam-family-events {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin: -4px 6px 4px calc(6px + 32px + 12px);
}
.fam-family-events__link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 0;
  font: inherit;
  font-size: 12px;
  color: var(--color-brand);
  background: transparent;
  border: 0;
  cursor: pointer;
}
.fam-family-events__link:hover,
.fam-family-events__link:focus-visible {
  text-decoration: underline;
}
</style>
