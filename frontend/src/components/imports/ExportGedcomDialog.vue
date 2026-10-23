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
import { locationsLeft, zipComment } from '../../lib/exportSummary'

const props = defineProps<{ show: boolean }>()
const emit = defineEmits<{ 'update:show': [value: boolean] }>()

const version = ref<GedcomVersion>('7.0')
const withMedia = ref(false)
const keepLocations = ref(false)
const failure = ref('')
// Saved, but some photos still say where they were taken: the dialog stays to say so.
const left = ref(0)
// A download that comes back after the dialog closed (and maybe opened
// again) is not saved.
let opening = 0

const versionOptions = [
  { label: 'GEDCOM 7.0', value: '7.0' },
  { label: '5.5.1 for older programs', value: '5.5.1' },
]

const leftNote = computed(() => {
  const one = left.value === 1
  return (
    `Saved. ${left.value} ${one ? 'photo still says where it was' : 'photos still say where they were'} ` +
    `taken: ${one ? 'its file' : 'their files'} could not be changed safely. The ZIP's comment ` +
    `names ${one ? 'it' : 'them'}.`
  )
})

// A switch's note that changes with it says which state it describes (Misaka 19338).
const locationNote = computed(() =>
  keepLocations.value
    ? 'On: photos in the ZIP keep where they were taken (GPS).'
    : "Off: photos in the ZIP don't say where they were taken (GPS).",
)

const fileNote = computed(() => {
  if (!withMedia.value) return 'Off: one .ged file (UTF-8), without the photos and scans.'
  return version.value === '7.0'
    ? 'On: a GEDZIP (.gdz), the GEDCOM 7 file with the photos and scans.'
    : 'On: a ZIP with the .ged file and a media folder, the way older programs pack it.'
})

watch(
  () => props.show,
  (show) => {
    opening += 1
    if (show) {
      failure.value = ''
      left.value = 0
    }
  },
)

const { pending: downloading, run: download } = useAsyncAction(async () => {
  const mine = opening
  failure.value = ''
  left.value = 0
  const stripping = withMedia.value && !keepLocations.value
  try {
    const file = await api.exportGedcom({
      version: version.value,
      withMedia: withMedia.value,
      keepLocations: keepLocations.value,
    })
    const unchanged = stripping ? locationsLeft(await zipComment(file.blob)) : 0
    if (mine !== opening) return
    downloadBlob(file.blob, file.name)
    if (unchanged) left.value = unchanged
    else emit('update:show', false)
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
      <ToggleField
        v-if="withMedia"
        v-model="keepLocations"
        label="Keep photo locations"
        :description="locationNote"
        size="small"
        :disabled="downloading"
      />
    </FormStack>
    <p class="export-note">
      Everything in the archive: people, names, families, events with their places as named at the
      time, sources and citations, and what imported files said that the archive keeps as written.
    </p>
    <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    <InlineNotice v-else-if="left" tone="warning">{{ leftNote }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <SoftButton :disabled="downloading" @click="emit('update:show', false)">
          {{ left ? 'Close' : 'Cancel' }}
        </SoftButton>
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
