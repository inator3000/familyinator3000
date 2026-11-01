<script setup lang="ts">
import { api } from '../api/client'
import type { UpcomingSettings } from '../api/contracts'
import SwitchSettingsCard from './SwitchSettingsCard.vue'

/** Settings → Upcoming dates: what the Dashboard's Upcoming card and the Timeline's Upcoming
 * order count, the same for every member (Misaka 19816: «would be N» at any age «+ мб
 * налаштування»; month-only and approximate dates «через налаштування»). */

const SWITCHES: { key: keyof UpcomingSettings; label: string; on: string; off: string }[] = [
  {
    key: 'dead_ages',
    label: 'Ages of the dead',
    on: 'a dead person’s birthday says how old they would be: «Stepan would be 100».',
    off: 'a dead person’s birthday shows without an age: «Stepan’s birthday».',
  },
  {
    key: 'inexact_dates',
    label: 'Approximate and month-only dates',
    on: 'an approximate day counts like an exact one and says abt., est. or calc.; a date with a month but no day shows at the end, under «This month, day unknown». A year alone never counts.',
    off: 'only exact days count.',
  },
]
</script>

<template>
  <SwitchSettingsCard
    title="Upcoming dates"
    intro="What the Dashboard's Upcoming card and the Timeline's Upcoming list count, the same for everyone in this archive."
    what="upcoming dates"
    unit="options"
    :switches="SWITCHES"
    :read="(signal) => api.upcomingSettings({ signal })"
    :write="(key, on) => api.updateUpcomingSettings({ [key]: on })"
  />
</template>
