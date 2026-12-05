<script setup lang="ts">
import { ref } from 'vue'
import { CloudDownloadOutline } from '@vicons/ionicons5'
import { Button, Card, CardContent, CardHeader, Icon } from '@inator/ui-kit/v2'
import ExportGedcomDialog from '../../components/imports/ExportGedcomDialog.vue'
import NameFormsCard from '../../components/NameFormsCard.vue'
import NameSettingsCard from '../../components/NameSettingsCard.vue'
import ResearchSettingsCard from '../../components/ResearchSettingsCard.vue'
import UpcomingSettingsCard from '../../components/UpcomingSettingsCard.vue'

// Settings → Archive (/settings/archive): the family archive's own settings,
// the cards the Settings page had under the invites, as they were. The import
// lives on People; the tree's view settings on the tree page.
const exportOpen = ref(false)
</script>

<template>
  <div class="archive-settings">
    <NameSettingsCard />
    <NameFormsCard />
    <ResearchSettingsCard />
    <UpcomingSettingsCard />
    <Card>
      <CardHeader title="Export" />
      <CardContent>
        <p class="archive-settings__text">
          Take the archive to another family tree program as a GEDCOM file.
        </p>
        <div class="archive-settings__actions">
          <Button @click="exportOpen = true">
            <template #icon
              ><Icon><component :is="CloudDownloadOutline" /></Icon></template
            >Export GEDCOM
          </Button>
        </div>
      </CardContent>
    </Card>
    <ExportGedcomDialog v-model:show="exportOpen" />
  </div>
</template>

<style scoped>
.archive-settings {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.archive-settings__text {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
.archive-settings__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}
</style>
