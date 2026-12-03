<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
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
} from '@inator/ui-kit/v2'
import { api, transport } from '../../api/client'
import type { CloseFamilyNotices } from '../../api/contracts'

// Settings → Notifications: this device's Web Push and the account's devices;
// the open archive's Close family (how many, where to change it on People,
// and Remind ahead: also told that many days before a date); then the kit's
// NotificationPreferences: the channel per event, the time of the day's
// notices on the account's Preferences zone, and quiet hours. The server
// always sends Web Push (its key is made at start), so the device row is
// always there.
const props = defineProps<{ archive: string }>()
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
const CLOSE_PEOPLE = { path: '/people', query: { close: 'true' } }

const total = ref<number | null>(null)
const ahead = ref<CloseFamilyNotices['remind_ahead']>(0)
const failed = ref('')
const saving = ref(false)

onMounted(async () => {
  try {
    const [list, notices] = await Promise.all([api.closeFamily(), api.closeFamilyNotices()])
    total.value = list.total
    ahead.value = notices.remind_ahead
  } catch (error) {
    failed.value = requestFailureMessage(error, 'Could not load your close family')
  }
})

const description = computed(() =>
  total.value === 0
    ? `Nobody is in your close family in ${props.archive} yet, so nothing is sent from it.`
    : `Their birthdays and anniversaries in ${props.archive}, each on its day.`,
)

async function setAhead(value: string | number | null) {
  const days = Number(value ?? 0) as CloseFamilyNotices['remind_ahead']
  const before = ahead.value
  ahead.value = days
  saving.value = true
  try {
    ahead.value = (await api.setCloseFamilyNotices(days)).remind_ahead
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
    v-else-if="total !== null"
    title="Close family"
    :count="total"
    :description="description"
    anchor="close-family"
  >
    <SettingsRow
      :label="total === 0 ? 'Add people to your close family' : 'Your close family'"
      :description="
        total === 0
          ? 'Pick them on People, or let Suggest from Home person offer your nearest.'
          : 'Add or take people out on People.'
      "
    >
      <Button variant="soft" :to="CLOSE_PEOPLE">Open on People</Button>
    </SettingsRow>
    <SettingsRow
      label="Remind ahead"
      description="Also tell each date this many days before it, in the digest and the list."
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
  </SettingsGroup>
  <NotificationPreferences :api="transport" :labels="LABELS" />
</template>
