<script setup lang="ts">
import type { NameSettings } from '../api/contracts'
import { useNameSettingsStore } from '../stores/nameSettings'
import SwitchSettingsCard from './SwitchSettingsCard.vue'

/** Settings → Names (Misaka 12-05, topic 2080): «Patronymics», for the whole archive. Off suits
 * an archive of Western names: the forms stop asking for a patronymic and tree cards drop its
 * line; the names themselves and the display name stay as they are. */
const names = useNameSettingsStore()

const SWITCHES: { key: keyof NameSettings; label: string; on: string; off: string }[] = [
  {
    key: 'patronymics',
    label: 'Patronymics',
    on: 'Add and Edit ask for a patronymic, the name from the father, and tree cards can show it.',
    off: 'Add and Edit leave the Patronymic out (a name that has one keeps it) and put Suffix by the surname; tree cards show no patronymic. Names and full names stay the same.',
  },
]
</script>

<template>
  <SwitchSettingsCard
    title="Names"
    intro="How the forms ask for names, the same for everyone in this archive."
    what="name options"
    unit="options"
    :switches="SWITCHES"
    :read="(signal) => names.read(signal)"
    :write="(key, on) => names.write(key, on)"
  />
</template>
