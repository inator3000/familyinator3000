<script setup lang="ts">
import { computed } from 'vue'
import { NIcon, NTooltip } from 'naive-ui'
import { AddOutline, CreateOutline, HeartDislikeOutline, HeartOutline } from '@vicons/ionicons5'
import { SoftButton } from '@inator/ui-kit'
import type { PartnerFamily } from '../api/contracts'
import { placeFull } from '../lib/places'
import type { EventRequest } from './EventDrawer.vue'

/**
 * A partner row's marriage and divorce as quiet lines, the way the Events card writes a record
 * (an icon, the date, the place), each with a pencil that opens the family event; a "+" adds
 * the marriage when none is recorded.
 */
const props = defineProps<{ family: PartnerFamily }>()
const emit = defineEmits<{ open: [request: EventRequest] }>()

const lines = computed(() =>
  (
    [
      ['marriage', 'Married', HeartOutline, props.family.marriage],
      ['divorce', 'Divorced', HeartDislikeOutline, props.family.divorce],
    ] as const
  ).flatMap(([type, verb, icon, record]) => {
    if (!record) return []
    const date = record.date?.display ?? 'date unknown'
    const place = placeFull(record.place, record.place_text)
    return [{ type, verb, icon, date, place, eventId: record.event_id }]
  }),
)

function edit(eventId: string) {
  emit('open', { familyId: props.family.family_id, eventId })
}
</script>

<template>
  <div class="fam-family-events">
    <div v-for="line in lines" :key="line.type" class="fam-family-events__line">
      <n-icon class="fam-family-events__icon" :component="line.icon" size="13" />
      <span class="fam-family-events__text fam-ellipsis" :title="line.place || undefined">
        {{ line.verb }} {{ line.date }}<template v-if="line.place"> · {{ line.place }}</template>
      </span>
      <n-tooltip trigger="hover">
        <template #trigger>
          <SoftButton
            size="tiny"
            variant="quiet"
            icon-only
            :aria-label="`Edit the ${line.type}, ${line.date}`"
            @click="edit(line.eventId)"
          >
            <template #icon><n-icon :component="CreateOutline" /></template>
          </SoftButton>
        </template>
        Edit the {{ line.type }}
      </n-tooltip>
    </div>
    <div v-if="!family.marriage" class="fam-family-events__line">
      <n-icon class="fam-family-events__icon" :component="HeartOutline" size="13" />
      <span class="fam-family-events__text fam-family-events__text--none"
        >No marriage recorded</span
      >
      <n-tooltip trigger="hover">
        <template #trigger>
          <SoftButton
            size="tiny"
            variant="quiet"
            icon-only
            aria-label="Add marriage"
            @click="emit('open', { familyId: family.family_id, type: 'marriage' })"
          >
            <template #icon><n-icon :component="AddOutline" /></template>
          </SoftButton>
        </template>
        Add marriage
      </n-tooltip>
    </div>
  </div>
</template>

<style scoped>
/* Under the partner's name, where the row's text starts (its padding and 32 px portrait), and
   as far from the partner's last line as from the first child's name (16 / 16 px of text gap). */
.fam-family-events {
  display: flex;
  flex-direction: column;
  margin: -1px 6px -1px calc(6px + 32px + 12px);
}
.fam-family-events__line {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  font-size: 12px;
  color: var(--color-text-muted);
}
.fam-family-events__icon {
  flex: 0 0 auto;
}
.fam-family-events__text {
  flex: 0 1 auto;
  min-width: 0;
  font-variant-numeric: tabular-nums;
}
/* The pencil and the "+" line up at the row's end, as the Events card's pencils do. */
.fam-family-events__line > :last-child {
  margin-left: auto;
}
.fam-family-events__text--none {
  color: var(--color-text-dim);
}
</style>
