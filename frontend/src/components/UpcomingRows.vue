<script setup lang="ts">
import { CardRows, DateGroupHeader } from '@inator3000/ui-kit/v2'
// Upcoming dates as rows: who, the original date and settlement, and when it comes round;
// grouped (the Timeline's Upcoming), one group per day under its title instead.
import { computed } from 'vue'
import type { Upcoming } from '../api/contracts'
import { dayTitle } from '../lib/upcoming'
import UpcomingRow from './UpcomingRow.vue'

/** `today` (the server's) names the year of a group in another one. */
const props = defineProps<{ items: readonly Upcoming[]; grouped?: boolean; today?: string }>()

const rowKey = (item: Upcoming) => `${item.event_id}:${item.people[0]?.id}`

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
</script>

<template>
  <template v-if="grouped">
    <template v-for="group in groups" :key="group.key">
      <DateGroupHeader :title="group.title">
        <template v-if="group.meta" #meta>{{ group.meta }}</template>
      </DateGroupHeader>
      <CardRows>
        <UpcomingRow v-for="item in group.items" :key="rowKey(item)" :item="item" />
      </CardRows>
    </template>
  </template>
  <CardRows v-else>
    <UpcomingRow v-for="item in items" :key="rowKey(item)" :item="item" when />
  </CardRows>
</template>
