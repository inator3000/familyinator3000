<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  Button,
  InlineNotice,
  NotificationPreferences,
  PushDeviceList,
  PushNotificationsRow,
  Select,
  SettingsGroup,
  SettingsHeadParts,
  SettingsRow,
  requestFailureMessage,
  usePushNotifications,
  useToast,
} from '@inator3000/ui-kit/v2'
import { api, transport } from '../../api/client'
import type { CloseFamilyNotices } from '../../api/contracts'

// Settings → Notifications: this device's Web Push and the account's devices;
// the Close family of every archive the account is in: Remind ahead (the
// account's, for all of them: also told that many days before a date), then
// each archive with how many people are in your own Close family there and a
// link to it on People in that archive (the app's `?workspace=` links); then
// the kit's NotificationPreferences: the channel per event, the time of the
// day's notices on the account's Preferences zone, and quiet hours. The server
// always sends Web Push (its key is made at start), so the device row is
// always there.
const push = usePushNotifications({ api: transport, basePath: '/push', devices: true })
const toast = useToast()

const LABELS = {
  dailyDescription:
    'Birthdays and anniversaries of your close family, and the digest, come at this time.',
}
const AHEAD = [
  { label: 'Off', value: 0 },
  { label: '1 day before', value: 1 },
  { label: '3 days before', value: 3 },
  { label: '7 days before', value: 7 },
] as const

const archives = ref<CloseFamilyNotices['archives'] | null>(null)
const ahead = ref<CloseFamilyNotices['remind_ahead']>(0)
const failed = ref('')
const saving = ref(false)

onMounted(async () => {
  try {
    const notices = await api.closeFamilyNotices()
    archives.value = notices.archives
    ahead.value = notices.remind_ahead
  } catch (error) {
    failed.value = requestFailureMessage(error, 'Could not load your close family')
  }
})

function closePeople(workspace: string) {
  return { path: '/people', query: { close: 'true', workspace } }
}

function size(total: number): string {
  if (total === 0) return 'Nobody yet — nothing is sent from it.'
  return `${total} ${total === 1 ? 'person' : 'people'} in your close family.`
}

async function setAhead(value: string | number | null) {
  const days = Number(value ?? 0) as CloseFamilyNotices['remind_ahead']
  const before = ahead.value
  ahead.value = days
  saving.value = true
  try {
    const saved = await api.setCloseFamilyNotices(days)
    ahead.value = saved.remind_ahead
    archives.value = saved.archives
  } catch (error) {
    ahead.value = before
    toast.error(requestFailureMessage(error, 'Remind ahead was not saved'))
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <SettingsHeadParts title="Notifications">
    <template #description>What you are told about, where, and when.</template>
  </SettingsHeadParts>
  <SettingsGroup title="This device">
    <PushNotificationsRow :push="push" />
  </SettingsGroup>
  <PushDeviceList :push="push" />
  <InlineNotice v-if="failed" tone="warning">{{ failed }}</InlineNotice>
  <SettingsGroup
    v-else-if="archives !== null"
    title="Close family"
    description="Birthdays and anniversaries of your close family in every archive you are in, each on its day. Add or take people out on People."
    anchor="close-family"
  >
    <SettingsRow
      label="Remind ahead"
      description="Also tell each date this many days before it, in every archive: in the digest and the list."
      control-id="close-family-remind-ahead"
    >
      <Select
        id="close-family-remind-ahead"
        :model-value="ahead"
        :options="[...AHEAD]"
        :disabled="saving"
        @update:model-value="setAhead"
      />
    </SettingsRow>
    <SettingsRow
      v-for="archive in archives"
      :key="archive.workspace_id"
      :label="archive.name"
      :description="size(archive.total)"
    >
      <Button variant="soft" :to="closePeople(archive.workspace_id)">Open on People</Button>
    </SettingsRow>
  </SettingsGroup>
  <NotificationPreferences :api="transport" :labels="LABELS" />
</template>
