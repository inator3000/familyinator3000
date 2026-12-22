<script setup lang="ts">
// The import popup's content: pick a file, review it, run it, see the result;
// the history and the missing media files below. It mounts when the popup
// opens. The job runs on the server, so closing the popup only stops
// following it, and opening it again finds the running job.
import {
  Progress,
  Icon,
  Button,
  FileDropzone,
  InlineNotice,
  Loading,
  MetricCard,
  MetricGrid,
  Card,
  CardContent,
  CardHeader,
  usePolling,
  requestFailureMessage,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../../api/client'
import type { ChildRelation, ImportRecord } from '../../api/contracts'
import {
  firstPersonId,
  GEDCOM_ACCEPT,
  importFailureMessage,
  isActive,
  keptOnCancel,
  resultNumber,
  startInput,
  uploadGedcom,
} from '../../lib/imports'
import type { UploadFailure } from '../../lib/media'
import { count } from '../../lib/people'
import { useAuthStore } from '../../stores/auth'
import ImportHistory from './ImportHistory.vue'
import ImportReview from './ImportReview.vue'
import MissingMedia from './MissingMedia.vue'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

const POLL_MS = 1000

const emit = defineEmits<{
  // An upload or an attach is under way in this tab: the popup stays open.
  busy: [value: boolean]
  // An import or an undo ended: the archive changed under the page.
  changed: []
  // Show the archive's possible duplicates in the list under the popup.
  duplicates: []
}>()

const auth = useAuthStore()
const jobs = ref<ImportRecord[]>([])
const loading = ref(true)
const loadFailure = ref('')
// The import this screen follows: the one being reviewed, run or just finished.
// The popup keeps it while closed, so a run that ended meanwhile shows its result.
const currentId = defineModel<string | null>('current', { default: null })
// Whether a job ran when the popup last looked, also kept while it is closed: a
// run that ended meanwhile changed the archive under the page.
const sawRunning = defineModel<boolean>('running', { default: false })
// Bumped when a job ends, so the missing files are read again.
const missingVersion = ref(0)
// The review's answers where the file's families disagree; a new file starts afresh.
const relationChoices = ref<Record<string, ChildRelation>>({})
watch(currentId, () => (relationChoices.value = {}))
const attaching = ref(false)

const current = computed(() => jobs.value.find((job) => job.id === currentId.value) ?? null)
// How many people of the archive have a possible duplicate now, asked once an import that found
// some is done: those already compared, or the check turned off in Settings, leave no list to open.
const duplicates = ref(0)
watch(
  () =>
    current.value?.status === 'done' && current.value.preview?.duplicates.count
      ? current.value.id
      : null,
  async (id) => {
    duplicates.value = 0
    if (!id) return
    try {
      const page = await api.people({ research: 'duplicates', limit: 1 })
      if (id === current.value?.id) duplicates.value = page.total ?? 0
    } catch {
      // The Dashboard counts them too; the result of the import stands without the button.
    }
  },
  { immediate: true },
)
const anyActive = computed(() => jobs.value.some(isActive))
watch(anyActive, (value) => (sawRunning.value = value))

function adopt(job: ImportRecord) {
  const index = jobs.value.findIndex((item) => item.id === job.id)
  if (index >= 0) jobs.value.splice(index, 1, job)
  else jobs.value.unshift(job)
}

async function load() {
  loadFailure.value = ''
  try {
    const list = await api.imports()
    const ranBefore = sawRunning.value
    jobs.value = list.items
    const runsNow = list.items.some(isActive)
    if (ranBefore && !runsNow) emit('changed')
    // The news is told once: the next opening starts from what this one read.
    sawRunning.value = runsNow
    if (currentId.value === null) {
      const open = list.items.find((job) => job.status === 'ready' || isActive(job))
      currentId.value = open?.id ?? null
    }
  } catch (error) {
    loadFailure.value = requestFailureMessage(error, 'Could not load the imports')
  } finally {
    loading.value = false
  }
}

// -- polling while a job runs ------------------------------------------------------

async function poll() {
  const running = jobs.value.filter(isActive)
  if (!running.length) return
  for (const job of running) adopt(await api.importJob(job.id))
  if (!jobs.value.some(isActive)) {
    missingVersion.value++
    emit('changed')
  }
}
// Each second while a job runs (an idle tick sends nothing); a missed poll
// is retried on the next tick, a hidden tab and a closed popup do not poll.
usePolling(poll, { intervalMs: POLL_MS, immediate: false })
onMounted(load)

// -- upload --------------------------------------------------------------------------

const picked = ref<File[]>([])
const progress = ref<number | null>(null)
const uploadFailure = ref('')
let controller: AbortController | null = null

const { pending: uploading, run: send } = useAsyncAction(async (file: File) => {
  uploadFailure.value = ''
  progress.value = 0
  controller = new AbortController()
  try {
    const job = await uploadGedcom(
      file,
      (fraction) => (progress.value = fraction),
      controller.signal,
    )
    // Earlier previews that were never imported are discarded by the server.
    jobs.value = jobs.value.filter((item) => item.status !== 'ready')
    adopt(job)
    currentId.value = job.id
  } catch (error) {
    if ((error as Error)?.name !== 'AbortError') {
      uploadFailure.value = importFailureMessage(error as UploadFailure)
    }
  } finally {
    progress.value = null
    picked.value = []
    controller = null
  }
})
watch(picked, (files) => {
  if (files.length && !uploading.value) void send(files[0]!)
})
function cancelUpload() {
  controller?.abort()
}
onBeforeUnmount(() => controller?.abort())

// -- review actions ---------------------------------------------------------------------

const actionFailure = ref('')

const { pending: rereading, run: reread } = useAsyncAction(async (encoding: string | null) => {
  const job = current.value
  if (!job) return
  actionFailure.value = ''
  try {
    adopt(await api.importEncoding(job.id, { encoding: encoding as never }))
  } catch (error) {
    actionFailure.value = requestFailureMessage(error, 'Could not read the file again')
  }
})

const { pending: discarding, run: replace } = useAsyncAction(async () => {
  const job = current.value
  if (!job) return
  actionFailure.value = ''
  try {
    await api.discardImport(job.id)
    jobs.value = jobs.value.filter((item) => item.id !== job.id)
    currentId.value = null
  } catch (error) {
    actionFailure.value = requestFailureMessage(error, 'Could not discard the upload')
  }
})

const { pending: starting, run: start } = useAsyncAction(async () => {
  const job = current.value
  if (!job) return
  actionFailure.value = ''
  try {
    adopt(await api.startImport(job.id, startInput(job.preview, relationChoices.value)))
    // The archive is read-only from now on: every page says so at once.
    void archive.refresh()
  } catch (error) {
    actionFailure.value = requestFailureMessage(error, 'Could not start the import')
  }
})

const { pending: cancelling, run: cancel } = useAsyncAction(async () => {
  const job = current.value
  if (!job) return
  actionFailure.value = ''
  try {
    adopt(await api.cancelImport(job.id))
  } catch (error) {
    actionFailure.value = requestFailureMessage(error, 'Could not cancel the import')
  }
})

const busy = computed(() => rereading.value || discarding.value || starting.value)
const peopleLabel = computed(() => {
  const people = current.value?.preview?.counts.people ?? 0
  return `Import ${count(people, 'person', 'people')}`
})

const percent = computed(() => {
  const job = current.value
  if (!job || !job.total) return 0
  return Math.min(100, Math.round((job.done / job.total) * 100))
})
const firstPerson = computed(() => (current.value ? firstPersonId(current.value) : null))

function startOver() {
  currentId.value = null
  actionFailure.value = ''
}

watch(
  () => uploading.value || attaching.value,
  (value) => emit('busy', value),
)
</script>

<template>
  <div class="fam-stack import-flow">
    <p class="import-flow__intro">
      {{
        current?.status === 'ready'
          ? 'Parsed and ready to review. Nothing is written until you import.'
          : 'Bring in a family tree from another program: a .ged file, or a ZIP with its photos.'
      }}
    </p>

    <Loading v-if="loading" label="Loading…" />
    <InlineNotice v-else-if="loadFailure" tone="error">
      {{ loadFailure }}
      <template #actions><Button variant="soft" size="small" @click="load">Retry</Button></template>
    </InlineNotice>

    <template v-else>
      <InlineNotice v-if="actionFailure" tone="error">{{ actionFailure }}</InlineNotice>

      <!-- Review -->
      <ImportReview
        v-if="current?.status === 'ready' && current.preview"
        :job="current"
        :busy="busy"
        :relations="relationChoices"
        @encoding="reread"
        @replace="replace"
        @relation="(key, value) => (relationChoices = { ...relationChoices, [key]: value })"
      >
        <template v-if="auth.canWrite" #action>
          <Button
            variant="primary"
            style="width: 100%"
            :loading="starting"
            :disabled="busy || anyActive"
            @click="start"
          >
            {{ peopleLabel }}
          </Button>
        </template>
      </ImportReview>

      <!-- Progress -->
      <Card v-else-if="current && isActive(current)"
        ><CardHeader
          :title="current.status === 'undoing' ? 'Undoing the import' : 'Importing'"
          :hint="current.file_name"
        /><CardContent>
          <Progress :value="percent" class="import-progress" :aria-label="`Imported ${percent}%`" />
          <div class="import-progress__line">
            <span>
              {{
                current.cancel_requested
                  ? 'Stopping and removing what was written…'
                  : `${percent}% · ${current.done.toLocaleString('en')} of ${current.total.toLocaleString('en')} records`
              }}
            </span>
            <Button
              variant="soft"
              v-if="current.status !== 'undoing' && auth.canWrite"
              size="small"
              tone="danger"
              :loading="cancelling"
              :disabled="current.cancel_requested"
              @click="cancel"
            >
              Cancel
            </Button>
          </div>
          <p class="import-progress__hint">
            It runs on the server: you can close this and come back.
          </p>
        </CardContent></Card
      >

      <!-- Result -->
      <Card v-else-if="current && current.status === 'done'"
        ><CardHeader title="Imported" :hint="current.file_name" />
        <CardContent>
          <MetricGrid :columns="4">
            <MetricCard label="People" :value="resultNumber(current, 'people')" tone="brand" />
            <MetricCard label="Families" :value="resultNumber(current, 'families')" />
            <MetricCard label="Events" :value="resultNumber(current, 'events')" />
            <MetricCard label="Sources" :value="resultNumber(current, 'sources')" />
          </MetricGrid>
          <p class="import-result__line">
            {{ count(resultNumber(current, 'places_created'), 'new place', 'new places') }}
            ·
            {{ count(resultNumber(current, 'media'), 'photo or scan', 'photos and scans') }}
            ·
            {{ count(resultNumber(current, 'missing_media'), 'missing file', 'missing files') }}
          </p>
          <p v-if="firstPerson && current.preview?.first_person" class="import-result__line">
            It opens on {{ current.preview.first_person }}, the first person in the file.
          </p>
          <div class="import-result__actions">
            <Button
              variant="primary"
              v-if="firstPerson"
              :to="{ path: '/tree', query: { focus: firstPerson } }"
            >
              <template #icon
                ><Icon aria-hidden="true"><component :is="icons.tree" /></Icon></template
              >
              Open the tree
            </Button>
            <Button v-if="duplicates" variant="soft" @click="emit('duplicates')">
              <template #icon
                ><Icon aria-hidden="true"><component :is="icons.copy" /></Icon></template
              >
              See {{ count(duplicates, 'possible duplicate', 'possible duplicates') }}
            </Button>
            <Button variant="soft" @click="startOver">Import another file</Button>
          </div>
        </CardContent></Card
      >

      <!-- Upload -->
      <Card v-else-if="auth.canWrite"
        ><CardContent padding="even">
          <InlineNotice v-if="current?.status === 'failed'" tone="error">
            The import of {{ current.file_name }} stopped: {{ current.error }}
          </InlineNotice>
          <InlineNotice v-else-if="current && keptOnCancel(current)" tone="warning">
            The import of {{ current.file_name }} was cancelled part-way; what it had imported
            stays, because some of it was edited meanwhile. See Import history.
          </InlineNotice>
          <InlineNotice v-else-if="current?.status === 'cancelled'" tone="info">
            The import of {{ current.file_name }} was cancelled; nothing of it stays.
          </InlineNotice>
          <InlineNotice v-if="anyActive" tone="info">
            An import or an undo is running. You can upload the next file when it ends.
          </InlineNotice>
          <FileDropzone
            v-else-if="!uploading"
            v-model="picked"
            :accept="GEDCOM_ACCEPT"
            title="Drop a GEDCOM file or a ZIP here, or click to choose"
            active-title="Drop to read it"
            hint=".ged (GEDCOM 5.5.1 or 7.0) · .zip / .gdz with the photos · read first, imported only when you say so"
          />
          <div v-if="progress !== null" class="import-upload">
            <Progress
              :value="Math.round(progress * 100)"
              :aria-label="`Uploaded ${Math.round(progress * 100)}%`"
            />
            <div class="import-upload__line">
              <span class="fam-row-sub">
                {{
                  progress < 1 ? `Uploading… ${Math.round(progress * 100)}%` : 'Reading the file…'
                }}
              </span>
              <Button variant="soft" v-if="progress < 1" size="small" @click="cancelUpload">
                Cancel
              </Button>
            </div>
          </div>
          <InlineNotice v-if="uploadFailure" tone="error">{{ uploadFailure }}</InlineNotice>
        </CardContent></Card
      >

      <!-- Missing media -->
      <MissingMedia
        v-if="auth.canWrite && !(current && (isActive(current) || current.status === 'ready'))"
        :version="missingVersion"
        @attaching="(value: boolean) => (attaching = value)"
      />

      <ImportHistory :items="jobs" :can-write="auth.canWrite" @changed="adopt" />
      <p v-if="!auth.canWrite" class="fam-row-sub">
        <Icon aria-hidden="true"><component :is="icons.upload" /></Icon>
        Only owners and editors import.
      </p>
    </template>
  </div>
</template>

<style scoped>
.import-flow__intro {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--color-text-muted);
}
.import-progress {
  margin-top: 0;
}
.import-progress__line {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-top: 10px;
  font-size: 13px;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
}
.import-progress__hint {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--color-text-dim);
}
.import-result__line {
  margin: 12px 0 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.import-result__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 16px;
}
.import-upload {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 12px;
}
.import-upload__line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
</style>
