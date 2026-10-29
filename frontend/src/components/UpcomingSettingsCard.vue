<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  FormStack,
  InlineNotice,
  LoadingState,
  PageCard,
  SectionHeader,
  SoftButton,
  ToggleField,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { UpcomingSettings } from '../api/contracts'
import { useAuthStore } from '../stores/auth'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

/** Settings → Upcoming dates: what the Dashboard's Upcoming card and the Timeline's Upcoming
 * order count, the same for every member (Misaka 19816: «would be N» at any age «+ мб
 * налаштування»; month-only and approximate dates «через налаштування»). Owners and editors
 * switch them, viewers read them. */

type Switch = keyof UpcomingSettings
const SWITCHES: { key: Switch; label: string; on: string; off: string }[] = [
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

const auth = useAuthStore()
const settings = ref<UpcomingSettings | null>(null)
const loading = ref(false)
const loadFailure = ref('')
const failure = ref('')
const saving = ref<Switch | null>(null)

async function load() {
  loading.value = true
  loadFailure.value = ''
  try {
    settings.value = await api.upcomingSettings()
  } catch (error) {
    loadFailure.value = requestFailureMessage(error, 'Upcoming dates could not be loaded')
  } finally {
    loading.value = false
  }
}

async function toggle(key: Switch, on: boolean) {
  if (!auth.canWrite || archive.active || saving.value) return
  saving.value = key
  failure.value = ''
  try {
    settings.value = await api.updateUpcomingSettings({ [key]: on })
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The switch could not be saved')
  } finally {
    saving.value = null
  }
}

onMounted(load)
</script>

<template>
  <PageCard>
    <SectionHeader title="Upcoming dates" />
    <p class="fam-upcoming-settings__intro">
      What the Dashboard's Upcoming card and the Timeline's Upcoming list count, the same for
      everyone in this archive.
    </p>
    <p v-if="!auth.canWrite" class="fam-upcoming-settings__intro">
      Only owners and editors can change them.
    </p>
    <InlineNotice v-if="loadFailure" tone="error" class="fam-upcoming-settings__notice">
      {{ loadFailure }}
      <template #action>
        <SoftButton size="tiny" :disabled="loading" @click="load">Retry</SoftButton>
      </template>
    </InlineNotice>
    <LoadingState v-else-if="!settings" label="Loading upcoming dates…" />
    <template v-else>
      <InlineNotice v-if="failure" tone="error" class="fam-upcoming-settings__notice">
        {{ failure }}
      </InlineNotice>
      <FormStack class="fam-upcoming-settings__list">
        <ToggleField
          v-for="item in SWITCHES"
          :key="item.key"
          :model-value="settings[item.key]"
          :label="item.label"
          :on-description="item.on"
          :off-description="item.off"
          :disabled="!auth.canWrite || archive.active || saving !== null"
          @update:model-value="toggle(item.key, $event)"
        />
      </FormStack>
    </template>
  </PageCard>
</template>

<style scoped>
.fam-upcoming-settings__intro {
  margin: 4px 0 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
.fam-upcoming-settings__notice {
  margin-top: 12px;
}
.fam-upcoming-settings__list {
  margin-top: 14px;
}
</style>
