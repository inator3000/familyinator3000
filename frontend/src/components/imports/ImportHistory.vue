<script setup lang="ts">
import { computed, ref } from 'vue'
import { NIcon } from 'naive-ui'
import { ArrowUndoOutline } from '@vicons/ionicons5'
import {
  InlineNotice,
  ModalCard,
  ModalFooter,
  PageCard,
  SectionHeader,
  SoftButton,
  TimeAgo,
  ToneChip,
  useAsyncAction,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type { ImportRecord, UndoCounts } from '../../api/contracts'
import { isActive, resultNumber, STATUS_LABELS, STATUS_TONES } from '../../lib/imports'
import { count } from '../../lib/people'

const props = defineProps<{
  items: ImportRecord[]
  canWrite: boolean
}>()
const emit = defineEmits<{ changed: [job: ImportRecord] }>()

const history = computed(() => props.items.filter((job) => job.status !== 'ready'))
const anyActive = computed(() => props.items.some(isActive))

function summary(job: ImportRecord): string {
  if (isActive(job)) return job.status === 'undoing' ? 'being undone' : 'in progress'
  if (job.status === 'undone' || job.status === 'cancelled') {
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
  // A person of the file someone's own record was merged into stays (a person merge).
  const merged = c.merged
    ? ` ${count(c.merged, 'person', 'people')} of the file you merged your own records into ${c.merged === 1 ? 'stays' : 'stay'}, without the names, events and sources the file gave them.`
    : ''
  const names = c.name
    ? ` It also removes ${count(c.name, 'name', 'names')} the file brought to people who stay.`
    : ''
  return `This deletes ${parts.join(', ')} the import created, with any changes made to them since. Sources and places your own records use stay.${merged}${names}`
})

const { pending: undoing, run: undo } = useAsyncAction(async () => {
  const job = target.value
  if (!job) return
  undoFailure.value = ''
  try {
    const queued = await api.undoImport(job.id)
    emit('changed', queued)
    opening++
    target.value = null
  } catch (error) {
    undoFailure.value = requestFailureMessage(error, 'Could not undo the import')
  }
})
</script>

<template>
  <PageCard>
    <SectionHeader
      size="sm"
      title="Import history"
      :hint="history.length ? '' : 'No imports yet'"
    />
    <ul v-if="history.length" class="import-history">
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
          <div v-if="job.error" class="fam-row-sub import-history__error">{{ job.error }}</div>
        </div>
        <div class="import-history__side">
          <ToneChip compact :tone="STATUS_TONES[job.status]">{{
            STATUS_LABELS[job.status]
          }}</ToneChip>
          <SoftButton
            v-if="canWrite && (job.status === 'done' || (job.status === 'failed' && job.done > 0))"
            size="small"
            :disabled="anyActive"
            @click="ask(job)"
          >
            <template #icon><n-icon :component="ArrowUndoOutline" /></template>Undo this import
          </SoftButton>
        </div>
      </li>
    </ul>
  </PageCard>

  <ModalCard
    :show="target !== null"
    :title="`Undo the import of ${target?.file_name ?? ''}?`"
    size="compact"
    :busy="undoing"
    @update:show="(value: boolean) => (value ? null : close())"
  >
    <p v-if="counts" class="import-history__confirm">{{ undoText }}</p>
    <p v-else-if="!countsFailure" class="import-history__confirm">Counting what it created…</p>
    <InlineNotice v-if="countsFailure" tone="error">{{ countsFailure }}</InlineNotice>
    <InlineNotice v-if="undoFailure" tone="error">{{ undoFailure }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <SoftButton :disabled="undoing" @click="close">Cancel</SoftButton>
        <SoftButton tone="danger" :loading="undoing" :disabled="!counts" @click="undo">
          <template #icon><n-icon :component="ArrowUndoOutline" /></template>Undo import
        </SoftButton>
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
.import-history {
  list-style: none;
  margin: 8px 0 0;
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
