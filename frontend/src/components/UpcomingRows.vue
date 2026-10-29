<script setup lang="ts">
// Upcoming dates as rows: who, the original date and settlement, and when it comes round;
// grouped (the Timeline's Upcoming), one group per day under its title instead.
import { computed } from 'vue'
import { NIcon } from 'naive-ui'
import { CalendarOutline, FlowerOutline, GiftOutline, HeartOutline } from '@vicons/ionicons5'
import { DateGroupHeader, InteractiveRow, ToneChip } from '@inator/ui-kit'
import type { Upcoming } from '../api/contracts'
import { placeSettlement } from '../lib/places'
import { dayTitle, upcomingText, whenText } from '../lib/upcoming'

/** `today` (the server's) names the year of a group in another one. */
const props = defineProps<{ items: readonly Upcoming[]; grouped?: boolean; today?: string }>()

const ICONS = {
  birthday: GiftOutline,
  birth: CalendarOutline,
  anniversary: HeartOutline,
  death: FlowerOutline,
}
const groups = computed(() => {
  // A month without a day is a group of its own, after the days (Approximate and
  // month-only dates on).
  const found: { key: string; title: string; meta: string; items: Upcoming[] }[] = []
  for (const item of props.items) {
    const key = `${item.month_only ? 'month' : 'day'}-${item.on}`
    const last = found[found.length - 1]
    if (last?.key === key) last.items.push(item)
    else
      found.push({
        key,
        title: dayTitle(item, props.today ?? item.on),
        meta: !item.month_only && item.in_days > 1 ? `in ${item.in_days} days` : '',
        items: [item],
      })
  }
  return found
})
function sub(item: Upcoming): string {
  return [item.date, placeSettlement(item.place, item.place_text)].filter(Boolean).join(' · ')
}
</script>

<template>
  <div v-if="grouped" class="upcoming-groups">
    <section v-for="group in groups" :key="group.key">
      <DateGroupHeader :title="group.title">
        <template v-if="group.meta" #meta>{{ group.meta }}</template>
      </DateGroupHeader>
      <div class="fam-rows">
        <InteractiveRow
          v-for="(item, index) in group.items"
          :key="item.event_id"
          :last="index === group.items.length - 1"
          :to="`/people/${item.people[0]!.id}`"
        >
          <template #leading>
            <span class="upcoming-icon" :class="`is-${item.kind}`">
              <n-icon aria-hidden="true" :component="ICONS[item.kind]" size="16" />
            </span>
          </template>
          <span class="fam-row-title">{{ upcomingText(item) }}</span>
          <span class="fam-row-sub fam-ellipsis">{{ sub(item) }}</span>
        </InteractiveRow>
      </div>
    </section>
  </div>
  <div v-else class="fam-rows">
    <InteractiveRow
      v-for="(item, index) in items"
      :key="item.event_id"
      :last="index === items.length - 1"
      :to="`/people/${item.people[0]!.id}`"
    >
      <template #leading>
        <span class="upcoming-icon" :class="`is-${item.kind}`">
          <n-icon aria-hidden="true" :component="ICONS[item.kind]" size="16" />
        </span>
      </template>
      <span class="fam-row-title">{{ upcomingText(item) }}</span>
      <span class="fam-row-sub fam-ellipsis">{{ sub(item) }}</span>
      <template #trailing>
        <ToneChip v-if="item.in_days === 0 && !item.month_only" tone="brand" compact
          >Today</ToneChip
        >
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
