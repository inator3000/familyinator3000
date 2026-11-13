<script setup lang="ts">
import { Progress } from '@inator/ui-kit/v2'
import { Icon } from '@inator/ui-kit/v2'
// The media files imports pointed to but never got: each file as the GEDCOM
// wrote it and what it is shown with. Upload them to attach, or forget one
// or all of them.
import { computed, onMounted, ref, watch } from 'vue'
import { ImagesOutline, TrashOutline } from '@vicons/ionicons5'
import {
  FileDropzone,
  InlineNotice,
  Modal,
  ModalFooter,
  Card,
  CardContent,
  CardHeader,
  Button,
} from '@inator/ui-kit/v2'
import { useAsyncAction } from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/v2'
import { api } from '../../api/client'
import type { MissingMediaItem, MissingMediaList } from '../../api/contracts'
import { attachMissing, importFailureMessage } from '../../lib/imports'
import type { UploadFailure } from '../../lib/media'
import { count } from '../../lib/people'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

// Native button titles do not leave a floating tooltip over a touch target.

const props = defineProps<{
  // Bumped by the import when a job ends: read the list again.
  version: number
}>()
const emit = defineEmits<{ attaching: [value: boolean] }>()

type Target = MissingMediaItem['targets'][number]

const REASONS: Record<string, string> = {
  too_large: 'too large to import',
  unreadable: 'could not be read',
  unsupported: 'not a supported file type',
}

const list = ref<MissingMediaList | null>(null)
const loadFailure = ref('')

async function load() {
  try {
    list.value = await api.missingMedia()
    loadFailure.value = ''
  } catch (error) {
    loadFailure.value = requestFailureMessage(error, 'Could not load the missing files')
  }
}
onMounted(load)
watch(() => props.version, load)

const total = computed(() => list.value?.total ?? 0)
const items = computed(() => list.value?.items ?? [])
const more = computed(() => total.value - items.value.length)

function fileName(path: string): string {
  return path.replace(/\\/g, '/').split('/').pop() || path
}

function targetTo(target: Target): string | null {
  if (target.kind === 'source') return `/sources/${target.id}`
  return target.person_id ? `/people/${target.person_id}` : null
}

function targetText(target: Target): string {
  return target.detail ? `${target.label} (${target.detail})` : target.label
}

// -- delete ---------------------------------------------------------------------------

// The confirmation names what goes: one file (`item`) or all of them (`all`).
const asked = ref<{ item: MissingMediaItem | null } | null>(null)
const deleteFailure = ref('')

function ask(item: MissingMediaItem | null) {
  deleteFailure.value = ''
  asked.value = { item }
}
function close() {
  if (!deleting.value) asked.value = null
}

const confirmTitle = computed(() => {
  const item = asked.value?.item
  if (item) return `Delete the missing file ${fileName(item.path)}?`
  return `Delete ${count(total.value, 'missing file', 'missing files')}?`
})
const confirmText = computed(() => {
  const item = asked.value?.item
  const stay = 'The people, events and sources stay; a file uploaded later is not attached to them.'
  if (!item) {
    const links = list.value?.link_total ?? 0
    return `This forgets ${count(total.value, 'missing file', 'missing files')} and their ${count(links, 'link', 'links')} to people, events and sources. ${stay}`
  }
  const shown = item.targets.slice(0, 3).map(targetText)
  if (item.targets.length > 3) shown.push(count(item.targets.length - 3, 'more', 'more'))
  return shown.length
    ? `This forgets ${item.path}, shown with ${shown.join(', ')}. ${stay}`
    : `This forgets ${item.path}. ${stay}`
})

const { pending: deleting, run: remove } = useAsyncAction(async () => {
  const target = asked.value
  if (!target) return
  deleteFailure.value = ''
  try {
    if (target.item) await api.deleteMissingMedia(target.item.id)
    else await api.deleteAllMissingMedia()
    asked.value = null
  } catch (error) {
    deleteFailure.value = requestFailureMessage(error, 'Could not delete the missing files')
    return
  }
  await load()
})

// -- upload to attach -------------------------------------------------------------------

const picked = ref<File[]>([])
const note = ref('')
const failure = ref('')
const progress = ref<number | null>(null)

const { pending: attaching, run: attach } = useAsyncAction(async (files: File[]) => {
  note.value = ''
  failure.value = ''
  let attached = 0
  const unmatched: string[] = []
  const refused: string[] = []
  try {
    for (const [index, file] of files.entries()) {
      progress.value = index / files.length
      const answer = await attachMissing(file, (fraction) => {
        progress.value = (index + fraction) / files.length
      })
      attached += answer.attached
      unmatched.push(...answer.unmatched)
      refused.push(...answer.refused)
    }
  } catch (error) {
    failure.value = importFailureMessage(error as UploadFailure)
  } finally {
    progress.value = null
    picked.value = []
  }
  const parts = [`${count(attached, 'file', 'files')} attached`]
  if (unmatched.length) parts.push(`no missing file is called ${unmatched.slice(0, 3).join(', ')}`)
  if (refused.length) parts.push(`${count(refused.length, 'file', 'files')} could not be read`)
  note.value = `${parts.join('; ')}.`
  await load()
})
watch(picked, (files) => {
  if (files.length && !attaching.value) void attach([...files])
})
watch(attaching, (value) => emit('attaching', value))
</script>

<template>
  <InlineNotice v-if="loadFailure" tone="error">
    {{ loadFailure }}
    <template #actions><Button variant="soft" size="small" @click="load">Retry</Button></template>
  </InlineNotice>
  <Card v-if="total || note"
    ><CardHeader
      :title="
        total
          ? count(total, 'media file is missing', 'media files are missing')
          : 'No media files are missing'
      "
    >
      <template v-if="total" #actions>
        <Button
          variant="soft"
          size="small"
          tone="danger"
          :disabled="archive.active || deleting"
          @click="ask(null)"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="TrashOutline" /></Icon></template
          >Delete all
        </Button>
      </template>
    </CardHeader><CardContent padding="even">
      <ul v-if="items.length" class="missing-list" aria-label="Missing media files">
        <li v-for="item in items" :key="item.id" class="missing-list__row">
          <div class="missing-list__copy">
            <div class="missing-list__path">{{ item.path }}</div>
            <div class="fam-row-sub">
              <template v-if="REASONS[item.reason]">{{ REASONS[item.reason] }} · </template>
              <template v-if="item.targets.length">
                Shown with
                <template
                  v-for="(target, index) in item.targets"
                  :key="`${target.kind}:${target.id}`"
                >
                  <template v-if="index">, </template>
                  <RouterLink
                    v-if="targetTo(target)"
                    :to="targetTo(target)!"
                    class="missing-list__link"
                  >
                    {{ targetText(target) }}
                  </RouterLink>
                  <span v-else>{{ targetText(target) }}</span>
                </template>
              </template>
              <template v-else>Shown with nothing that still exists</template>
            </div>
          </div>

          <Button
            variant="soft"
            icon-only
            size="small"
            tone="danger"
            :aria-label="`Delete ${fileName(item.path)}`"
            title="Delete"
            :disabled="archive.active || deleting"
            @click="ask(item)"
          >
            <template #icon
              ><Icon aria-hidden="true"><component :is="TrashOutline" /></Icon></template
            >
          </Button>
        </li>
      </ul>
      <p v-if="more > 0" class="fam-row-sub missing-list__more">
        and {{ count(more, 'more file', 'more files') }}
      </p>

      <template v-if="total">
        <p class="missing-text">
          Imported records point to these files by path. Upload them, or a ZIP of the program's
          photo folder: each is matched by its name (a ZIP by the path the GEDCOM file wrote) and
          appears where the file showed it.
        </p>
        <FileDropzone
          v-model="picked"
          multiple
          accept="image/*,.pdf,.txt,.zip,.gdz"
          title="Drop the missing photos or a ZIP"
          active-title="Drop to attach"
        />
      </template>
      <div v-if="progress !== null" class="missing-upload">
        <Progress
          :value="Math.round(progress * 100)"
          :aria-label="`Attached ${Math.round(progress * 100)}%`"
        />
      </div>
      <InlineNotice v-if="note" tone="info">
        <template #icon
          ><Icon aria-hidden="true"><component :is="ImagesOutline" /></Icon></template
        >{{ note }}
      </InlineNotice>
      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    </CardContent></Card
  >

  <Modal
    :show="asked !== null"
    :title="confirmTitle"
    size="compact"
    :busy="deleting"
    @update:show="(value: boolean) => (value ? null : close())"
  >
    <p class="missing-confirm">{{ confirmText }}</p>
    <InlineNotice v-if="deleteFailure" tone="error">{{ deleteFailure }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <Button variant="soft" :disabled="deleting" @click="close">Cancel</Button>
        <Button
          variant="soft"
          tone="danger"
          :loading="deleting"
          :disabled="archive.active"
          @click="remove"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="TrashOutline" /></Icon></template
          >
          {{ asked?.item ? 'Delete file' : 'Delete all' }}
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.missing-list {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
}
.missing-list__row {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 0;
  border-top: 1px solid var(--color-divider);
}
.missing-list__row:first-child {
  border-top: 0;
}
.missing-list__copy {
  min-width: 0;
  flex: 1 1 auto;
}
.missing-list__path {
  font-family: 'JetBrains Mono', ui-monospace, Menlo, monospace;
  font-size: 13px;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.missing-list__link {
  color: var(--color-brand);
  text-decoration: none;
}
.missing-list__link:hover,
.missing-list__link:focus-visible {
  text-decoration: underline;
}
.missing-list__more {
  margin: 6px 0 0;
}
.missing-text {
  margin: 12px 0;
  font-size: 13px;
  line-height: 1.45;
  color: var(--color-text-muted);
}
.missing-upload {
  margin-top: 12px;
}
.missing-confirm {
  margin: 0 0 12px;
  line-height: 1.5;
}
</style>
