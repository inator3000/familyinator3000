<script setup lang="ts">
import {
  Icon,
  InlineNotice,
  Modal,
  ModalFooter,
  Card,
  CardContent,
  CardHeader,
  Button,
  ToneChip,
  requestFailureMessage,
  TimeAgo,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { computed, ref } from 'vue'
import { isApiError } from '@inator3000/ui-kit/api'
import { api } from '../../api/client'
import type { ImportRecord, UndoCounts } from '../../api/contracts'
import {
  changedSinceText,
  isActive,
  KEPT_ON_CANCEL_TEXT,
  keptOnCancel,
  resultNumber,
  STATUS_LABELS,
  STATUS_TONES,
} from '../../lib/imports'
import { count } from '../../lib/people'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

const props = defineProps<{
  items: ImportRecord[]
  canWrite: boolean
}>()
const emit = defineEmits<{ changed: [job: ImportRecord] }>()

function skipped(job: ImportRecord): string {
  const total = resultNumber(job, 'media_skipped')
  if (!total || job.status !== 'done') return ''
  const names = (job.result as Record<string, unknown>).skipped_names
  const sample = Array.isArray(names) ? names.join(', ') + (total > names.length ? '…' : '') : ''
  return `Media limit: ${count(total, 'file', 'files')} skipped${sample ? ' — ' + sample : ''}`
}

const history = computed(() => props.items.filter((job) => job.status !== 'ready'))
const anyActive = computed(() => props.items.some(isActive))

function summary(job: ImportRecord): string {
  if (isActive(job)) return job.status === 'undoing' ? 'being undone' : 'in progress'
  if (job.status === 'undone' || (job.status === 'cancelled' && !keptOnCancel(job))) {
    const people = job.preview?.counts.people ?? 0
    return `${count(people, 'person', 'people')} in the file`
  }
  const parts = [
    count(resultNumber(job, 'people'), 'person', 'people'),
    count(resultNumber(job, 'families'), 'family', 'families'),
    count(resultNumber(job, 'sources'), 'source', 'sources'),
  ]
  const media = resultNumber(job, 'media')
  if (media) parts.push(count(media, 'photo', 'photos'))
  return parts.join(' · ')
}

// Undo is for right after an import: once anything it made was touched, the row
// says what instead of offering it.
function undoable(job: ImportRecord): boolean {
  return job.status === 'done' || (job.status === 'failed' && job.done > 0) || keptOnCancel(job)
}

// The confirmation names what goes; an answer that arrives after the
// dialog was closed or reopened for another import is dropped.
const target = ref<ImportRecord | null>(null)
const counts = ref<UndoCounts | null>(null)
const countsFailure = ref('')
const undoFailure = ref('')
let opening = 0

async function ask(job: ImportRecord) {
  const token = ++opening
  target.value = job
  counts.value = null
  countsFailure.value = ''
  undoFailure.value = ''
  try {
    const found = await api.undoCounts(job.id)
    if (token === opening) counts.value = found
  } catch (error) {
    if (token === opening)
      countsFailure.value = requestFailureMessage(error, 'Could not count what the import made')
  }
}

function close() {
  if (undoing.value) return
  opening++
  target.value = null
}

const undoText = computed(() => {
  const c = counts.value
  if (!c) return ''
  const parts = (
    [
      [c.person, 'person', 'people'],
      [c.family, 'family', 'families'],
      [c.event, 'event', 'events'],
      [c.source, 'source', 'sources'],
      [c.repository, 'repository', 'repositories'],
      [c.place, 'place', 'places'],
      [c.media, 'photo or scan', 'photos and scans'],
      [c.missing_media, 'missing-file placeholder', 'missing-file placeholders'],
    ] as const
  )
    .filter(([value]) => value > 0)
    .map(([value, one, many]) => count(value, one, many))
  return `This deletes ${parts.join(', ')} the import created.`
})
const refusal = computed(() =>
  counts.value?.available === false ? changedSinceText(counts.value.changed) : '',
)

const { pending: undoing, run: undo } = useAsyncAction(async () => {
  const job = target.value
  if (!job) return
  undoFailure.value = ''
  try {
    const queued = await api.undoImport(job.id)
    void archive.refresh()
    emit('changed', queued)
    opening++
    target.value = null
  } catch (error) {
    if (isApiError(error) && error.status === 409) {
      // Touched since the confirmation counted: the row and the dialog say what.
      const fresh = await api.importJob(job.id).catch(() => null)
      if (fresh) {
        emit('changed', fresh)
        if (counts.value && fresh.changed && changedSinceText(fresh.changed)) {
          counts.value = { ...counts.value, available: false, changed: fresh.changed }
          return
        }
      }
    }
    undoFailure.value = requestFailureMessage(error, 'Could not undo the import')
  }
})
</script>

<template>
  <Card
    ><CardHeader title="Import history" :hint="history.length ? '' : 'No imports yet'" />
    <CardContent v-if="history.length">
      <ul class="import-history">
        <li v-for="job in history" :key="job.id" class="import-history__row">
          <div class="import-history__copy">
            <div class="fam-row-title fam-ellipsis">{{ job.file_name }}</div>
            <div class="fam-row-sub">
              <TimeAgo :value="job.created_at" />
              <template v-if="job.created_by"> · {{ job.created_by }}</template>
              · {{ summary(job) }}
            </div>
            <div v-if="job.status === 'undone' && job.undone_at" class="fam-row-sub">
              Undone <TimeAgo :value="job.undone_at" />
              <template v-if="job.undone_by"> by {{ job.undone_by }}</template>
            </div>
            <div v-if="skipped(job)" class="fam-row-sub import-history__error">{{
              skipped(job)
            }}</div>
            <div v-if="job.error" class="fam-row-sub import-history__error">{{ job.error }}</div>
            <div v-if="keptOnCancel(job)" class="fam-row-sub">{{ KEPT_ON_CANCEL_TEXT }}</div>
            <div
              v-if="canWrite && undoable(job) && changedSinceText(job.changed)"
              class="fam-row-sub import-history__changed"
            >
              {{ changedSinceText(job.changed) }}
            </div>
          </div>
          <div class="import-history__side">
            <ToneChip compact :tone="STATUS_TONES[job.status]">{{
              STATUS_LABELS[job.status]
            }}</ToneChip>
            <Button
              variant="soft"
              v-if="canWrite && undoable(job) && !changedSinceText(job.changed)"
              size="small"
              :disabled="anyActive"
              @click="ask(job)"
            >
              <template #icon
                ><Icon aria-hidden="true"><component :is="icons.undo" /></Icon></template
              >Undo this import
            </Button>
          </div>
        </li>
      </ul>
    </CardContent></Card
  >

  <Modal
    :show="target !== null"
    :title="`Undo the import of ${target?.file_name ?? ''}?`"
    size="compact"
    :busy="undoing"
    @update:show="(value: boolean) => (value ? null : close())"
  >
    <p v-if="refusal" class="import-history__confirm">{{ refusal }}</p>
    <p v-else-if="counts" class="import-history__confirm">{{ undoText }}</p>
    <p v-else-if="!countsFailure" class="import-history__confirm">Counting what it created…</p>
    <InlineNotice v-if="countsFailure" tone="error">{{ countsFailure }}</InlineNotice>
    <InlineNotice v-if="undoFailure" tone="error">{{ undoFailure }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <Button variant="soft" :disabled="undoing" @click="close">Cancel</Button>
        <Button
          variant="soft"
          tone="danger"
          :loading="undoing"
          :disabled="!counts || Boolean(refusal)"
          @click="undo"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="icons.undo" /></Icon></template
          >Undo import
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.import-history {
  list-style: none;
  margin: 0;
  padding: 0;
}
.import-history__row {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 0;
  border-top: 1px solid var(--color-divider);
}
.import-history__row:first-child {
  border-top: 0;
}
.import-history__copy {
  min-width: 0;
  flex: 1 1 auto;
}
.import-history__side {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 8px;
}
.import-history__error {
  color: var(--color-danger, #ff8fa1);
}
.import-history__changed {
  margin-top: 2px;
}
.import-history__confirm {
  margin: 0 0 12px;
  line-height: 1.5;
}
@media (max-width: 599px) {
  .import-history__row {
    flex-direction: column;
    align-items: stretch;
  }
  .import-history__side {
    justify-content: flex-start;
  }
}
</style>
