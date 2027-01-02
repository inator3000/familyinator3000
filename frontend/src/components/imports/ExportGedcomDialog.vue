<script setup lang="ts">
// The archive as a GEDCOM file, with or without its photos. An export «without
// locations» leaves out the photos whose location cannot be removed: they are
// looked for first, and the dialog names them before anything is downloaded.
import { computed, ref, watch } from 'vue'
import {
  Button,
  Field,
  FormStack,
  InlineNotice,
  Modal,
  ModalFooter,
  Progress,
  SegmentedPicker,
  ToggleField,
  requestFailureMessage,
  Icon,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { downloadBlob } from '@inator3000/ui-kit/runtime'
import { api, type GedcomVersion } from '../../api/client'
import type { LeftOutPhoto } from '../../api/contracts'
import { count } from '../../lib/people'
import MediaPicture from '../MediaPicture.vue'

const props = defineProps<{ show: boolean }>()
const emit = defineEmits<{ 'update:show': [value: boolean] }>()

const version = ref<GedcomVersion>('7.0')
const withMedia = ref(false)
const keepLocations = ref(false)
const failure = ref('')
// The photos that would stay out of the ZIP: the dialog asks before it goes on.
const left = ref<LeftOutPhoto[]>([])
// How much of the archive's photos is checked; null while none are.
const checked = ref<{ done: number; total: number } | null>(null)
let cancel: AbortController | null = null
// A download that comes back after the dialog closed (and maybe opened
// again) is not saved.
let opening = 0

const versionOptions = [
  { label: 'GEDCOM 7.0', value: '7.0' },
  { label: '5.5.1 for older programs', value: '5.5.1' },
]

const REASONS: Record<LeftOutPhoto['reason'], string> = {
  unavailable: 'The original file is unavailable. Restore it before exporting a complete copy.',
  fixed: 'The location is in a part of the file that cannot be changed safely',
  unreadable: 'The data about the photo is damaged, so a location in it cannot be ruled out',
}
// The first ones; the ZIP's comment lists more.
const checking = computed(() =>
  keepLocations.value ? 'Checking files' : 'Checking photos for locations',
)
const SHOWN = 50
const hasUnavailable = computed(() => left.value.some((file) => file.reason === 'unavailable'))
const hasLocationIssue = computed(() => left.value.some((file) => file.reason !== 'unavailable'))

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
    cancel?.abort()
    if (show) {
      failure.value = ''
      left.value = []
    }
  },
)

/** Every file an export leaves out, asked for page by page. */
async function findLeftOut(signal: AbortSignal): Promise<LeftOutPhoto[]> {
  const found: LeftOutPhoto[] = []
  let after: string | null = null
  let done = 0
  try {
    do {
      const page = await api.photosLeftOut(after, keepLocations.value, { signal })
      found.push(...page.photos)
      done += page.checked
      after = page.next
      checked.value = { done, total: page.total }
    } while (after)
  } finally {
    checked.value = null
  }
  return found
}

const { pending: downloading, run: download } = useAsyncAction(async (without = false) => {
  const mine = opening
  failure.value = ''
  try {
    if (withMedia.value && !without) {
      const check = new AbortController()
      cancel = check
      const found = await findLeftOut(check.signal).catch((error: unknown) => {
        if (check.signal.aborted) return null
        throw error
      })
      if (!found || mine !== opening) return
      left.value = found
      if (found.length) return
    }
    const file = await api.exportGedcom({
      version: version.value,
      withMedia: withMedia.value,
      keepLocations: keepLocations.value,
    })
    if (mine !== opening) return
    downloadBlob(file.blob, file.name)
    emit('update:show', false)
  } catch (error) {
    if (mine === opening) failure.value = requestFailureMessage(error, 'The export failed')
  }
})

function close() {
  if (checked.value) cancel?.abort()
  else emit('update:show', false)
}
</script>

<template>
  <Modal
    :show="show"
    :title="
      left.length
        ? `${count(left.length, hasUnavailable ? 'file stays' : 'photo stays', hasUnavailable ? 'files stay' : 'photos stay')} out of this export`
        : 'Export GEDCOM'
    "
    size="compact"
    :busy="downloading"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <template v-if="left.length">
      <p v-if="hasUnavailable" class="export-lead">
        Unavailable originals stay out even when you keep photo locations.
      </p>
      <p v-if="hasLocationIssue" class="export-lead">
        To include photos whose location cannot be removed, go back and turn on «Keep photo
        locations».
      </p>
      <ul class="export-left" :aria-label="hasUnavailable ? 'Files left out' : 'Photos left out'">
        <li v-for="photo in left.slice(0, SHOWN)" :key="photo.id">
          <MediaPicture class="export-left__picture" :item="photo" />
          <div class="export-left__copy">
            <div class="export-left__title">{{ photo.title }}</div>
            <div class="fam-row-sub">{{ REASONS[photo.reason] }}</div>
          </div>
        </li>
      </ul>
      <p v-if="left.length > SHOWN" class="fam-row-sub">
        and {{ left.length - SHOWN }} more; see the ZIP's comment for details
      </p>
    </template>
    <template v-else>
      <FormStack>
        <Field surface group label="Version">
          <SegmentedPicker
            v-model="version"
            :options="versionOptions"
            aria-label="GEDCOM version"
            size="small"
            :disabled="downloading"
          />
        </Field>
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
      <div v-if="checked" class="export-check">
        <Progress
          :value="checked.total ? Math.round((checked.done / checked.total) * 100) : 0"
          aria-label="Files checked"
        />
        <span class="fam-row-sub">{{ checking }}: {{ checked.done }} of {{ checked.total }}</span>
      </div>
    </template>
    <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <Button v-if="left.length" variant="soft" :disabled="downloading" @click="left = []"
          >Back</Button
        >
        <Button v-else :disabled="downloading && !checked" @click="close">Cancel</Button>
        <Button variant="primary" :loading="downloading" @click="download(left.length > 0)">
          <template #icon
            ><Icon><component :is="icons.download" /></Icon></template
          >{{ left.length ? 'Download without' : 'Download' }}
          {{ left.length ? (left.length === 1 ? 'it' : 'them') : '' }}
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.export-note {
  margin: 12px 0 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
.export-lead {
  margin: 0 0 8px;
  line-height: 1.5;
}
.export-check {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 12px;
}
.export-left {
  list-style: none;
  margin: 0;
  padding: 0;
}
.export-left li {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 0;
  border-top: 1px solid var(--color-divider);
}
.export-left li:first-child {
  border-top: 0;
}
.export-left__picture {
  flex: none;
  width: 56px;
  height: 56px;
}
.export-left__copy {
  min-width: 0;
}
.export-left__title {
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
</style>
