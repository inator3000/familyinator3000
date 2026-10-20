<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NIcon } from 'naive-ui'
import { DownloadOutline } from '@vicons/ionicons5'
import {
  ActionButton,
  FormField,
  FormStack,
  InlineNotice,
  ModalCard,
  ModalFooter,
  SegmentedPicker,
  SoftButton,
  ToggleField,
  requestFailureMessage,
  useAsyncAction,
} from '@inator/ui-kit'
import { downloadBlob } from '@inator/ui-kit/runtime'
import { api, type GedcomVersion } from '../../api/client'

const props = defineProps<{ show: boolean }>()
const emit = defineEmits<{ 'update:show': [value: boolean] }>()

const version = ref<GedcomVersion>('7.0')
const withMedia = ref(false)
const failure = ref('')
// A download that comes back after the dialog closed (and maybe opened
// again) is not saved.
let opening = 0

const versionOptions = [
  { label: 'GEDCOM 7.0', value: '7.0' },
  { label: '5.5.1 for older programs', value: '5.5.1' },
]

const fileNote = computed(() => {
  if (!withMedia.value) return 'One .ged file (UTF-8), without the photos and scans.'
  return version.value === '7.0'
    ? 'A GEDZIP (.gdz): the GEDCOM 7 file with the photos and scans.'
    : 'A ZIP with the .ged file and a media folder, the way older programs pack it.'
})

watch(
  () => props.show,
  (show) => {
    opening += 1
    if (show) failure.value = ''
  },
)

const { pending: downloading, run: download } = useAsyncAction(async () => {
  const mine = opening
  failure.value = ''
  try {
    const file = await api.exportGedcom({ version: version.value, withMedia: withMedia.value })
    if (mine !== opening) return
    downloadBlob(file.blob, file.name)
    emit('update:show', false)
  } catch (error) {
    if (mine === opening) failure.value = requestFailureMessage(error, 'The export failed')
  }
})
</script>

<template>
  <ModalCard
    :show="show"
    title="Export GEDCOM"
    size="compact"
    :busy="downloading"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <FormStack>
      <FormField surface group label="Version">
        <SegmentedPicker
          v-model="version"
          :options="versionOptions"
          aria-label="GEDCOM version"
          size="small"
          :disabled="downloading"
        />
      </FormField>
      <ToggleField
        v-model="withMedia"
        label="Include photos and scans"
        :description="fileNote"
        size="small"
        :disabled="downloading"
      />
    </FormStack>
    <p class="export-note">
      Everything in the archive: people, names, families, events with their places as named at the
      time, sources and citations, and what imported files said that the archive keeps as written.
    </p>
    <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <SoftButton :disabled="downloading" @click="emit('update:show', false)">Cancel</SoftButton>
        <ActionButton :loading="downloading" @click="download">
          <template #icon><n-icon :component="DownloadOutline" /></template>Download
        </ActionButton>
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
.export-note {
  margin: 12px 0 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
</style>
