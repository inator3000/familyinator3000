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
import type { SuggestionGroup } from '../api/contracts'
import { SUGGESTION_SWITCHES } from '../lib/research'
import { useAuthStore } from '../stores/auth'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

/** Settings → Research suggestions: which research checks the archive makes, the same for
 * every member (Misaka 19471). An off group leaves the person pages, the tree's research mode
 * and the Dashboard's to-do at once; owners and editors switch them, viewers read them. */

const auth = useAuthStore()
const off = ref<SuggestionGroup[] | null>(null)
const loading = ref(false)
const loadFailure = ref('')
const failure = ref('')
const saving = ref<SuggestionGroup | null>(null)

async function load() {
  loading.value = true
  loadFailure.value = ''
  try {
    off.value = (await api.researchSettings()).off
  } catch (error) {
    loadFailure.value = requestFailureMessage(error, 'Research suggestions could not be loaded')
  } finally {
    loading.value = false
  }
}

async function toggle(group: SuggestionGroup, on: boolean) {
  if (!auth.canWrite || archive.active || saving.value) return
  saving.value = group
  failure.value = ''
  try {
    off.value = (await api.updateResearchSettings({ group, on })).off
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
    <SectionHeader title="Research suggestions" />
    <p class="fam-research-settings__intro">
      The checks behind the person pages' research list, the tree's research mode and the
      Dashboard's Research to-do. A check that is off suggests nothing to anyone in this archive.
    </p>
    <p v-if="!auth.canWrite" class="fam-research-settings__intro">
      Only owners and editors can change them.
    </p>
    <InlineNotice v-if="loadFailure" tone="error" class="fam-research-settings__notice">
      {{ loadFailure }}
      <template #action>
        <SoftButton size="tiny" :disabled="loading" @click="load">Retry</SoftButton>
      </template>
    </InlineNotice>
    <LoadingState v-else-if="!off" label="Loading research suggestions…" />
    <template v-else>
      <InlineNotice v-if="failure" tone="error" class="fam-research-settings__notice">
        {{ failure }}
      </InlineNotice>
      <FormStack class="fam-research-settings__list">
        <ToggleField
          v-for="item in SUGGESTION_SWITCHES"
          :key="item.group"
          :model-value="!off.includes(item.group)"
          :label="item.label"
          :on-description="item.on"
          :off-description="item.off"
          :disabled="!auth.canWrite || archive.active || saving !== null"
          @update:model-value="toggle(item.group, $event)"
        />
      </FormStack>
    </template>
  </PageCard>
</template>

<style scoped>
.fam-research-settings__intro {
  margin: 4px 0 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
.fam-research-settings__notice {
  margin-top: 12px;
}
.fam-research-settings__list {
  margin-top: 14px;
}
</style>
