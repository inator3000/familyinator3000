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
import { photosLeftOut, zipComment, type LeftOut } from '../../lib/exportSummary'

const props = defineProps<{ show: boolean }>()
const emit = defineEmits<{ 'update:show': [value: boolean] }>()

const version = ref<GedcomVersion>('7.0')
const withMedia = ref(false)
const keepLocations = ref(false)
const failure = ref('')
// Saved, but some photos stayed out of the ZIP: the dialog stays to name them.
const left = ref<LeftOut | null>(null)
// A download that comes back after the dialog closed (and maybe opened
// again) is not saved.
let opening = 0

const versionOptions = [
  { label: 'GEDCOM 7.0', value: '7.0' },
  { label: '5.5.1 for older programs', value: '5.5.1' },
]

const leftNote = computed(() => {
  const count = left.value?.count ?? 0
  const one = count === 1
  return (
    `Saved without ${count} ${one ? 'photo' : 'photos'}: ${one ? 'its' : 'their'} location could ` +
    `not be removed safely. "Keep photo locations" includes ${one ? 'it' : 'them'}.`
  )
})
// The first few; the ZIP's comment names the rest, unless the list was too long even for it.
const SHOWN_NAMES = 10
const leftNames = computed(() =>
  (left.value?.names ?? []).filter((name) => name !== '…').slice(0, SHOWN_NAMES),
)
const leftMore = computed(() => {
  const more = (left.value?.count ?? 0) - leftNames.value.length
  if (more <= 0) return ''
  const named = left.value?.names.includes('…') ? '' : ", named in the ZIP's comment"
  return `and ${more} more${named}`
})

// The switches' notes change with them; ToggleField says which state each describes («On:» / «Off:»).
const withMediaNote = computed(() =>
  version.value === '7.0'
    ? 'a GEDZIP (.gdz), the GEDCOM 7 file with the photos and scans.'
    : 'a ZIP with the .ged file and a media folder, the way older programs pack it.',
)

watch(
  () => props.show,
  (show) => {
    opening += 1
    if (show) {
      failure.value = ''
      left.value = null
    }
  },
)

const { pending: downloading, run: download } = useAsyncAction(async () => {
  const mine = opening
  failure.value = ''
  left.value = null
  const stripping = withMedia.value && !keepLocations.value
  try {
    const file = await api.exportGedcom({
      version: version.value,
      withMedia: withMedia.value,
      keepLocations: keepLocations.value,
    })
    const leftOut = stripping ? photosLeftOut(await zipComment(file.blob)) : null
    if (mine !== opening) return
    downloadBlob(file.blob, file.name)
    if (leftOut) left.value = leftOut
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
        :on-description="withMediaNote"
        off-description="one .ged file (UTF-8), without the photos and scans."
        size="small"
        :disabled="downloading"
      />
      <ToggleField
        v-if="withMedia"
        v-model="keepLocations"
        label="Keep photo locations"
        on-description="photos in the ZIP keep where they were taken (GPS)."
        off-description="photos in the ZIP don't say where they were taken (GPS)."
        size="small"
        :disabled="downloading"
      />
    </FormStack>
    <p class="export-note">
      Everything in the archive: people, names, families, events with their places as named at the
      time, sources and citations, and what imported files said that the archive keeps as written.
    </p>
    <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    <InlineNotice v-else-if="left" tone="warning">
      {{ leftNote }}
      <ul class="export-left">
        <li v-for="name in leftNames" :key="name">{{ name }}</li>
        <li v-if="leftMore">{{ leftMore }}</li>
      </ul>
    </InlineNotice>
    <template #footer>
      <ModalFooter>
        <SoftButton :disabled="downloading" @click="emit('update:show', false)">
          {{ left ? 'Close' : 'Cancel' }}
        </SoftButton>
        <ActionButton :loading="downloading" @click="download">
          <template #icon><n-icon aria-hidden="true" :component="DownloadOutline" /></template
          >Download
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
.export-left {
  margin: 4px 0 0;
  padding-left: 18px;
  overflow-wrap: anywhere;
}
</style>
