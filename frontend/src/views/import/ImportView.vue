<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { NIcon, NProgress } from 'naive-ui'
import {
  CloudDownloadOutline,
  CloudUploadOutline,
  GitNetworkOutline,
  ImagesOutline,
} from '@vicons/ionicons5'
import {
  ActionButton,
  FileDropzone,
  InlineNotice,
  LoadingState,
  MetricCard,
  MetricGrid,
  PageCard,
  PageHeader,
  PageShell,
  SectionHeader,
  SoftButton,
  useAsyncAction,
  usePolling,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type { ImportRecord } from '../../api/contracts'
import ExportGedcomDialog from '../../components/imports/ExportGedcomDialog.vue'
import ImportHistory from '../../components/imports/ImportHistory.vue'
import ImportReview from '../../components/imports/ImportReview.vue'
import {
  attachMissing,
  firstPersonId,
  GEDCOM_ACCEPT,
  importFailureMessage,
  isActive,
  resultNumber,
  uploadGedcom,
} from '../../lib/imports'
import type { UploadFailure } from '../../lib/media'
import { count } from '../../lib/people'
import { useAuthStore } from '../../stores/auth'

const POLL_MS = 1000

const auth = useAuthStore()
const exportOpen = ref(false)
const jobs = ref<ImportRecord[]>([])
const loading = ref(true)
const loadFailure = ref('')
// The import this screen follows: the one being reviewed, run or just finished.
const currentId = ref<string | null>(null)
const missingTotal = ref(0)

const current = computed(() => jobs.value.find((job) => job.id === currentId.value) ?? null)
const anyActive = computed(() => jobs.value.some(isActive))

function adopt(job: ImportRecord) {
  const index = jobs.value.findIndex((item) => item.id === job.id)
  if (index >= 0) jobs.value.splice(index, 1, job)
  else jobs.value.unshift(job)
}

async function load() {
  loadFailure.value = ''
  try {
    const [list, missing] = await Promise.all([api.imports(), api.missingMedia()])
    jobs.value = list.items
    missingTotal.value = missing.total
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
  if (!jobs.value.some(isActive)) missingTotal.value = (await api.missingMedia()).total
}
// Each second while a job runs (an idle tick sends nothing); a missed poll
// is retried on the next tick, a hidden tab does not poll.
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
    adopt(await api.startImport(job.id))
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

// -- missing media ----------------------------------------------------------------------

const missingPicked = ref<File[]>([])
const missingNote = ref('')
const missingFailure = ref('')
const missingProgress = ref<number | null>(null)

const { pending: attaching, run: attach } = useAsyncAction(async (files: File[]) => {
  missingNote.value = ''
  missingFailure.value = ''
  let attached = 0
  const unmatched: string[] = []
  const refused: string[] = []
  try {
    for (const [index, file] of files.entries()) {
      missingProgress.value = index / files.length
      const answer = await attachMissing(file, (fraction) => {
        missingProgress.value = (index + fraction) / files.length
      })
      attached += answer.attached
      unmatched.push(...answer.unmatched)
      refused.push(...answer.refused)
    }
  } catch (error) {
    missingFailure.value = importFailureMessage(error as UploadFailure)
  } finally {
    missingProgress.value = null
    missingPicked.value = []
  }
  const parts = [`${count(attached, 'file', 'files')} attached`]
  if (unmatched.length) parts.push(`no missing file is called ${unmatched.slice(0, 3).join(', ')}`)
  if (refused.length) parts.push(`${count(refused.length, 'file', 'files')} could not be read`)
  missingNote.value = `${parts.join('; ')}.`
  missingTotal.value = (await api.missingMedia()).total
})
watch(missingPicked, (files) => {
  if (files.length && !attaching.value) void attach([...files])
})
</script>

<template>
  <PageShell :padding-bottom="96">
    <PageHeader
      title="Import GEDCOM"
      :subtitle="
        current?.status === 'ready'
          ? 'Parsed and ready to review. Nothing is written until you import.'
          : 'Bring in a family tree from another program: a .ged file, or a ZIP with its photos.'
      "
    >
      <template #actions>
        <SoftButton size="small" @click="exportOpen = true">
          <template #icon><n-icon :component="CloudDownloadOutline" /></template>Export GEDCOM
        </SoftButton>
      </template>
    </PageHeader>
    <ExportGedcomDialog v-model:show="exportOpen" />

    <LoadingState v-if="loading" label="Loading…" />
    <InlineNotice v-else-if="loadFailure" tone="error">
      {{ loadFailure }}
      <template #action><SoftButton size="tiny" @click="load">Retry</SoftButton></template>
    </InlineNotice>

    <template v-else>
      <InlineNotice v-if="actionFailure" tone="error">{{ actionFailure }}</InlineNotice>

      <!-- Review -->
      <ImportReview
        v-if="current?.status === 'ready' && current.preview"
        :job="current"
        :busy="busy"
        @encoding="reread"
        @replace="replace"
      >
        <template v-if="auth.canWrite" #action>
          <ActionButton block :loading="starting" :disabled="busy || anyActive" @click="start">
            {{ peopleLabel }}
          </ActionButton>
        </template>
      </ImportReview>

      <!-- Progress -->
      <PageCard v-else-if="current && isActive(current)">
        <SectionHeader
          size="sm"
          :title="current.status === 'undoing' ? 'Undoing the import' : 'Importing'"
          :hint="current.file_name"
        />
        <n-progress
          type="line"
          :percentage="percent"
          :show-indicator="false"
          :height="10"
          :border-radius="5"
          class="import-progress"
          :aria-label="`Imported ${percent}%`"
        />
        <div class="import-progress__line">
          <span>
            {{
              current.cancel_requested
                ? 'Stopping and removing what was written…'
                : `${percent}% · ${current.done.toLocaleString('en')} of ${current.total.toLocaleString('en')} records`
            }}
          </span>
          <SoftButton
            v-if="current.status !== 'undoing' && auth.canWrite"
            size="small"
            tone="danger"
            :loading="cancelling"
            :disabled="current.cancel_requested"
            @click="cancel"
          >
            Cancel
          </SoftButton>
        </div>
        <p class="import-progress__hint">
          It runs on the server: you can leave this page and come back.
        </p>
      </PageCard>

      <!-- Result -->
      <PageCard v-else-if="current && current.status === 'done'">
        <SectionHeader size="sm" title="Imported" :hint="current.file_name" />
        <MetricGrid :columns="4" :mobile-columns="2">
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
          <ActionButton v-if="firstPerson" :to="{ path: '/tree', query: { focus: firstPerson } }">
            <template #icon><n-icon :component="GitNetworkOutline" /></template>
            Open the tree
          </ActionButton>
          <SoftButton @click="startOver">Import another file</SoftButton>
        </div>
      </PageCard>

      <!-- Upload -->
      <PageCard v-else-if="auth.canWrite">
        <InlineNotice v-if="current?.status === 'failed'" tone="error">
          The import of {{ current.file_name }} stopped: {{ current.error }}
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
          <n-progress
            type="line"
            :percentage="Math.round(progress * 100)"
            :show-indicator="false"
            :height="6"
            :aria-label="`Uploaded ${Math.round(progress * 100)}%`"
          />
          <div class="import-upload__line">
            <span class="fam-row-sub">
              {{ progress < 1 ? `Uploading… ${Math.round(progress * 100)}%` : 'Reading the file…' }}
            </span>
            <SoftButton v-if="progress < 1" size="tiny" @click="cancelUpload"> Cancel </SoftButton>
          </div>
        </div>
        <InlineNotice v-if="uploadFailure" tone="error">{{ uploadFailure }}</InlineNotice>
      </PageCard>

      <!-- Missing media -->
      <PageCard
        v-if="missingTotal && auth.canWrite && !(current && (isActive(current) || current.status === 'ready'))"
      >
        <SectionHeader
          size="sm"
          :title="count(missingTotal, 'media file is missing', 'media files are missing')"
          hint="Imported records point to them by path"
        />
        <p class="import-missing__text">
          Upload the files, or a ZIP of the program's photo folder: each is matched by its name (a
          ZIP by the path the GEDCOM file wrote) and appears where the file showed it.
        </p>
        <FileDropzone
          v-model="missingPicked"
          multiple
          accept="image/*,.pdf,.txt,.zip,.gdz"
          title="Drop the missing photos or a ZIP"
          active-title="Drop to attach"
        > </FileDropzone>
        <div v-if="missingProgress !== null" class="import-upload">
          <n-progress
            type="line"
            :percentage="Math.round(missingProgress * 100)"
            :show-indicator="false"
            :height="6"
            :aria-label="`Attached ${Math.round(missingProgress * 100)}%`"
          />
        </div>
        <InlineNotice v-if="missingNote" tone="info">
          <template #icon><n-icon :component="ImagesOutline" /></template>{{ missingNote }}
        </InlineNotice>
        <InlineNotice v-if="missingFailure" tone="error">{{ missingFailure }}</InlineNotice>
      </PageCard>

      <ImportHistory :items="jobs" :can-write="auth.canWrite" @changed="adopt" />
      <p v-if="!auth.canWrite" class="fam-row-sub">
        <n-icon :component="CloudUploadOutline" />
        Only owners and editors import.
      </p>
    </template>
  </PageShell>
</template>

<style scoped>
.import-progress {
  margin-top: 12px;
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
.import-missing__text {
  margin: 4px 0 12px;
  font-size: 13px;
  line-height: 1.45;
  color: var(--color-text-muted);
}
</style>
