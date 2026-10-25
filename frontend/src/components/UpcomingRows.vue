<script setup lang="ts">
// Upcoming dates as rows: who, the original date and settlement, and when it comes round.
import { NIcon } from 'naive-ui'
import { CalendarOutline, FlowerOutline, GiftOutline, HeartOutline } from '@vicons/ionicons5'
import { InteractiveRow, ToneChip } from '@inator/ui-kit'
import type { Upcoming } from '../api/contracts'
import { placeSettlement } from '../lib/places'
import { upcomingText, whenText } from '../lib/upcoming'

defineProps<{ items: Upcoming[] }>()

const ICONS = {
  birthday: GiftOutline,
  birth: CalendarOutline,
  anniversary: HeartOutline,
  death: FlowerOutline,
}
function sub(item: Upcoming): string {
  return [item.date, placeSettlement(item.place, item.place_text)].filter(Boolean).join(' · ')
}
</script>

<template>
  <div class="fam-rows">
    <InteractiveRow
      v-for="(item, index) in items"
      :key="item.event_id"
      :last="index === items.length - 1"
      :to="`/people/${item.people[0]!.id}`"
    >
      <template #leading>
        <span class="upcoming-icon" :class="`is-${item.kind}`">
          <n-icon :component="ICONS[item.kind]" size="16" />
        </span>
      </template>
      <span class="fam-row-title">{{ upcomingText(item) }}</span>
      <span class="fam-row-sub fam-ellipsis">{{ sub(item) }}</span>
      <template #trailing>
        <ToneChip v-if="item.in_days === 0" tone="brand" compact>Today</ToneChip>
        <span v-else class="upcoming-when">{{ whenText(item) }}</span>
      </template>
    </InteractiveRow>
  </div>
</template>

<style scoped>
.upcoming-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: var(--color-brand);
  background: var(--color-brand-soft);
  border-radius: 50%;
}
/* The dead's dates: quieter than the living's. */
.upcoming-icon.is-death,
.upcoming-icon.is-birth {
  color: var(--color-text-muted);
  background: var(--color-surface-inset);
}
.upcoming-when {
  color: var(--color-text-muted);
  font-size: 12.5px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
</style>
