<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { NotificationBell, useNotificationInbox } from '@inator3000/ui-kit/v2'
import { transport } from '../api/client'
import { useAuthStore } from '../stores/auth'

// The shell's bell (AppScaffold's actions, signed in only): the account's
// notifications across its archives. A row of another archive than the one
// open names it after its body; its link opens in that archive
// (`?workspace=`, router.ts). The panel's gear opens Settings → Notifications.
const router = useRouter()
const auth = useAuthStore()
const inbox = useNotificationInbox({
  api: transport,
  navigate: (path) => void router.push(path),
})
const workspaces = computed(() =>
  Object.fromEntries((auth.user?.workspaces ?? []).map((one) => [String(one.id), one.name])),
)
// Every event is a Close family date (app/application/notices/events.py).
const eventIcons = {
  'dates.birthday': 'gift',
  'dates.wedding_anniversary': 'favourite',
  'dates.death_anniversary': 'date',
  dates: 'people',
} as const
const labels = { emptyHint: 'Birthdays and anniversaries of your close family show up here.' }
</script>

<template>
  <NotificationBell
    :inbox="inbox"
    :workspaces="workspaces"
    :current-workspace="auth.activeWorkspaceId ? String(auth.activeWorkspaceId) : null"
    :event-icons="eventIcons"
    :labels="labels"
    @settings="router.push('/settings/notifications')"
  />
</template>
