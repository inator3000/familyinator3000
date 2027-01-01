<script setup lang="ts">
import {
  Icon,
  useDiscardGuard,
  useToast,
  FileDropzone,
  Field,
  ModalFooter,
  Modal,
  SegmentedPicker,
  Button,
  icons,
} from '@inator3000/ui-kit/v2'
import { computed, ref, watch } from 'vue'
import type { MediaKind, MediaRecord } from '../api/contracts'
import {
  ACCEPT,
  formatBytes,
  KIND_LABELS,
  stillAtDestination,
  uploadDestination,
  UploadDestinationChanged,
  type UploadFailure,
  type UploadTarget,
  uploadFailureMessage,
  uploadFile,
} from '../lib/media'
import { DEMO_UPLOADS_OFF, isDemo } from '../lib/demo'
import DemoOff from './demo/DemoOff.vue'

// Upload photos and scans, one request per file so each has its own progress
// bar and its own answer: a refused file says why and the rest go on.
const show = defineModel<boolean>('show', { required: true })
const props = withDefaults(
  defineProps<{
    /** Every file is linked to it as it is stored. */
    target?: UploadTarget | null
    /** Every file was taken or made at this place (the place page's "+"). */
    placeId?: string | null
    /** "Photos of Mykola Kovalenko" */
    subtitle?: string
    kind?: MediaKind
    kinds?: MediaKind[]
  }>(),
  {
    target: null,
    placeId: null,
    subtitle: '',
    kind: 'photo',
    kinds: () => ['photo', 'scan', 'document'],
  },
)
const emit = defineEmits<{ uploaded: [media: MediaRecord] }>()

interface Row {
  key: number
  file: File
  kind: MediaKind
  /** Fixed when the file is picked: a batch outlives a change of the page it started on. */
  destination: ReturnType<typeof uploadDestination>
  target: UploadTarget | undefined
  placeId: string | null
  state: 'waiting' | 'sending' | 'done' | 'failed'
  progress: number
  message: string
}

const kind = ref<MediaKind>(props.kind)
const toast = useToast()
const rows = ref<Row[]>([])
let next = 0
let running = false
const controller = { current: null as AbortController | null }

watch(show, (open) => {
  if (open) {
    kind.value = props.kind
    if (!rows.value.some((row) => row.state === 'sending' || row.state === 'waiting')) {
      rows.value = []
    }
  }
})

const kindOptions = computed(() =>
  props.kinds.map((value) => ({ value, label: KIND_LABELS[value] })),
)
const sending = computed(() => rows.value.some((row) => row.state === 'sending'))
const pending = computed(() => rows.value.filter((row) => row.state === 'waiting').length)
const doneCount = computed(() => rows.value.filter((row) => row.state === 'done').length)

// Closing loses nothing: a picked file is stored at once and the batch goes on behind
// the form. Only leaving the page stops it, and while the page or form holding this one
// is open that asks the browser.
useDiscardGuard({ dirty: () => sending.value || pending.value > 0 })

function enqueue(files: File[]) {
  if (!files.length) return
  const destination = uploadDestination()
  for (const file of files) {
    rows.value.push({
      key: next++,
      destination,
      file,
      kind: kind.value,
      target: props.target ? { ...props.target } : undefined,
      placeId: props.placeId,
      state: 'waiting',
      progress: 0,
      message: '',
    })
  }
  void run()
}

async function run() {
  if (running) return
  running = true
  try {
    for (;;) {
      const row = rows.value.find((item) => item.state === 'waiting')
      if (!row) break
      row.state = 'sending'
      controller.current = new AbortController()
      try {
        const media = await uploadFile(
          row.file,
          { kind: row.kind, target: row.target, placeId: row.placeId },
          (fraction) => (row.progress = fraction),
          controller.current.signal,
          row.destination,
        )
        row.state = 'done'
        row.progress = 1
        if (stillAtDestination(row.destination)) emit('uploaded', media)
      } catch (error) {
        row.state = 'failed'
        if (error instanceof UploadDestinationChanged) {
          toast.warning(error.message)
          row.message = error.message
          stopWaiting(row.destination)
        } else {
          row.message =
            error instanceof DOMException ? 'Stopped' : uploadFailureMessage(error as UploadFailure)
        }
      }
    }
  } finally {
    running = false
    controller.current = null
  }
}

function stopWaiting(batch?: Row['destination']) {
  for (const row of rows.value) {
    if (row.state === 'waiting' && (!batch || row.destination === batch)) {
      row.state = 'failed'
      row.message = 'Stopped'
    }
  }
}

function stop() {
  stopWaiting()
  controller.current?.abort()
}

function percent(row: Row) {
  return `${Math.round(row.progress * 100)}%`
}
</script>

<template>
  <Modal v-model:show="show" title="Upload" :subtitle="subtitle" size="compact">
    <div class="fam-upload">
      <!-- A public demo takes no files (the server refuses them too). -->
      <DemoOff v-if="isDemo" :text="DEMO_UPLOADS_OFF" />
      <Field v-else-if="kindOptions.length > 1" group label="These files are">
        <SegmentedPicker
          v-model="kind"
          :options="kindOptions"
          aria-label="Kind of the files"
          size="small"
          fit="content"
        />
      </Field>
      <FileDropzone
        v-if="!isDemo"
        :model-value="[]"
        @update:model-value="enqueue"
        :accept="ACCEPT[kind]"
        multiple
        title="Choose files or drop them here"
        active-title="Drop to upload"
        :hint="
          kind === 'photo'
            ? 'JPEG, PNG, WebP or AVIF, up to 25 MB each'
            : 'JPEG, PNG, WebP, AVIF or PDF, up to 25 MB each'
        "
      />
      <ul v-if="rows.length" class="fam-upload__rows" aria-label="Uploads">
        <li
          v-for="row in rows"
          :key="row.key"
          class="fam-upload__row"
          :class="`fam-upload__row--${row.state}`"
        >
          <div class="fam-upload__line">
            <span class="fam-upload__name fam-ellipsis">{{ row.file.name }}</span>
            <span class="fam-upload__size">{{ formatBytes(row.file.size) }}</span>
            <Icon v-if="row.state === 'done'" :size="16" class="fam-upload__ok" label="Stored"
              ><icons.success /></Icon
            >
            <Icon
              v-else-if="row.state === 'failed'"
              :size="16"
              class="fam-upload__bad"
              label="Refused"
              ><icons.alert /></Icon
            >
            <span v-else class="fam-upload__percent">{{
              row.state === 'waiting' ? 'waiting' : percent(row)
            }}</span>
          </div>
          <div
            v-if="row.state === 'sending' || row.state === 'waiting'"
            class="fam-upload__bar"
            role="progressbar"
            :aria-valuenow="Math.round(row.progress * 100)"
            aria-valuemin="0"
            aria-valuemax="100"
            :aria-label="`Uploading ${row.file.name}`"
          >
            <span :style="{ width: percent(row) }" />
          </div>
          <p v-if="row.state === 'failed'" class="fam-upload__message">{{ row.message }}</p>
        </li>
      </ul>
    </div>
    <template #footer>
      <ModalFooter>
        <span class="fam-upload__summary">
          <template v-if="sending || pending">{{ pending + 1 }} to go</template>
          <template v-else-if="doneCount">{{ doneCount }} stored</template>
        </span>
        <Button variant="soft" v-if="sending || pending" @click="stop">Stop</Button>
        <Button variant="soft" v-else @click="show = false">Done</Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-upload {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.fam-upload__rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
.fam-upload__row {
  padding: 10px 12px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: var(--color-surface-2);
}
.fam-upload__row--failed {
  border-color: color-mix(in srgb, var(--color-danger, #ff8fa1) 55%, var(--color-border));
}
.fam-upload__line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 13px;
}
.fam-upload__name {
  flex: 1;
  color: var(--color-text-strong);
}
.fam-upload__size,
.fam-upload__percent {
  flex: 0 0 auto;
  color: var(--color-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.fam-upload__ok {
  color: var(--color-success, #5be7a9);
}
.fam-upload__bad {
  color: var(--color-danger, #ff8fa1);
}
.fam-upload__bar {
  height: 4px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--color-surface-inset);
}
.fam-upload__bar span {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--color-brand);
  transition: width 0.2s ease;
}
.fam-upload__message {
  margin: 6px 0 0;
  font-size: 12.5px;
  line-height: 1.35;
  color: var(--color-danger, #ff8fa1);
}
.fam-upload__summary {
  margin-right: auto;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
</style>
