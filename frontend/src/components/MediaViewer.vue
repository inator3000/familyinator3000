<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { NIcon } from 'naive-ui'
import {
  CloseOutline,
  CreateOutline,
  DownloadOutline,
  LinkOutline,
  PersonCircleOutline,
  PersonRemoveOutline,
  TrashOutline,
} from '@vicons/ionicons5'
import {
  InlineNotice,
  PhotoViewer,
  type PhotoViewerAction,
  type PhotoViewerItem,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { downloadBlob } from '@inator/ui-kit/runtime'
import { api } from '../api/client'
import type { MediaLink, MediaRecord } from '../api/contracts'
import { eventPath } from '../lib/events'
import { deleteConsequences, images, KIND_LABELS, type MediaTileItem } from '../lib/media'
import { useAuthStore } from '../stores/auth'
import MediaEditDrawer from './MediaEditDrawer.vue'
import MediaLinkDrawer from './MediaLinkDrawer.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

// One media item at a time out of ``ids`` (the gallery's or a card's order),
// in the kit's full-screen PhotoViewer: the picture (zoom and pan; the
// original once zoomed in), its title, date, place, description and what it
// is linked to, and what can be done with it. ``media`` is what the caller
// already holds of the same items (thumbnails and previews): the filmstrip
// and the neighbours' previews come from it, without a record request each.
const index = defineModel<number | null>('index', { required: true })
const props = withDefaults(
  defineProps<{
    ids: string[]
    /** The caller's tiles of the same items, for the filmstrip. */
    media?: readonly MediaTileItem[] | null
    /** On a person's page: offer "Set as portrait" for them. */
    portraitFor?: { id: string; name: string } | null
  }>(),
  { media: null, portraitFor: null },
)
const emit = defineEmits<{
  changed: [media: MediaRecord]
  deleted: [id: string]
  portrait: [media: MediaRecord]
}>()

// A viewer of the workspace reads; owners and editors change.
const auth = useAuthStore()
const busy = ref(false)
const failure = ref('')
const editing = ref(false)
const linking = ref(false)

// The records, loaded per item and kept while the viewer is open: the one on
// screen, its neighbours (loaded ahead) and those seen before.
const records = shallowRef(new Map<string, MediaRecord>())
const failures = shallowRef(new Map<string, string>())
const pending = new Map<string, Promise<void>>()
let generation = 0

function remember(media: MediaRecord) {
  records.value = new Map(records.value).set(media.id, media)
}

function load(id: string | undefined): Promise<void> {
  if (!id || records.value.has(id)) return Promise.resolve()
  const known = pending.get(id)
  if (known) return known
  const mine = generation
  const loading = api
    .mediaItem(id)
    .then((media) => {
      if (mine !== generation) return
      remember(media)
      if (failures.value.has(id)) {
        const rest = new Map(failures.value)
        rest.delete(id)
        failures.value = rest
      }
    })
    .catch((error: unknown) => {
      if (mine !== generation) return
      failures.value = new Map(failures.value).set(
        id,
        requestFailureMessage(error, 'This could not be loaded'),
      )
    })
    .finally(() => {
      if (pending.get(id) === loading) pending.delete(id)
    })
  pending.set(id, loading)
  return loading
}

// What the viewer shows: the requested item once its record has loaded.
// Until then the one on screen stays, picture and details together, so a
// step never blanks the info. Opening shows the caller's tile at once.
const shownAt = ref<number | null>(null)
let ticket = 0
const tiles = computed(() => new Map((props.media ?? []).map((tile) => [tile.id, tile])))

watch(
  () => [index.value, props.ids] as const,
  async ([at, ids]) => {
    const mine = ++ticket
    if (at === null) {
      shownAt.value = null
      generation++
      pending.clear()
      records.value = new Map()
      failures.value = new Map()
      failure.value = ''
      return
    }
    const id = ids[at]
    // The item left the list under the open viewer (unlinked from this
    // event, say): close for real, so it never comes back on its own.
    if (!id) {
      index.value = null
      return
    }
    if (shownAt.value === null && tiles.value.get(id)) shownAt.value = at
    await load(id)
    if (mine !== ticket) return
    shownAt.value = at
    if (ids.length > 1) {
      void load(ids[(at + 1) % ids.length])
      void load(ids[(at - 1 + ids.length) % ids.length])
    }
  },
  { immediate: true },
)

function onViewerIndex(next: number | null) {
  index.value = next
}

const placeholderOf = (contentType: string | undefined) =>
  contentType === 'application/pdf' ? 'PDF' : 'Text document'

function toItem(id: string): PhotoViewerItem {
  const media = records.value.get(id)
  const tile = tiles.value.get(id)
  if (!media) {
    return {
      id,
      previewUrl: tile?.preview_url ?? null,
      thumbnailUrl: tile?.thumbnail_url ?? null,
      title: tile?.title ?? null,
      placeholder: tile ? placeholderOf(tile.content_type) : null,
    }
  }
  const place = media.place
  const now = place && place.name_now && place.name_now !== place.name_then ? place.name_now : ''
  const line = [KIND_LABELS[media.kind], media.date?.display, place?.name].filter(Boolean)
  return {
    id,
    previewUrl: media.preview_url,
    thumbnailUrl: media.thumbnail_url,
    // Up to 25 MB: the viewer asks for it only once zoomed in.
    originalUrl: media.preview_url ? media.file_url : null,
    title: media.title,
    meta: [line.join(' · '), now ? `now ${now}` : ''].filter(Boolean),
    description: media.description,
    placeholder: placeholderOf(media.content_type),
  }
}
const items = computed(() => props.ids.map(toItem))

const recordOf = (item: PhotoViewerItem) => records.value.get(String(item.id)) ?? null
const record = computed(() => {
  const at = shownAt.value
  const id = at === null ? undefined : props.ids[at]
  return (id && records.value.get(id)) || null
})

const isPortrait = computed(
  () => !!props.portraitFor && !!record.value?.portraits.includes(props.portraitFor.id),
)
const canPortrait = computed(
  () =>
    !!props.portraitFor &&
    !!record.value?.preview_url &&
    record.value.links.some(
      (link) => link.target.kind === 'person' && link.target.id === props.portraitFor?.id,
    ),
)

const actions = computed<PhotoViewerAction[]>(() => {
  const media = record.value
  const write = auth.canWrite
  const locked = archive.active
  return [
    { key: 'edit', label: 'Edit', icon: CreateOutline, hidden: !write, disabled: !media || locked },
    {
      key: 'link',
      label: 'Link to…',
      icon: LinkOutline,
      hidden: !write,
      disabled: !media || locked,
    },
    {
      key: 'portrait',
      label: isPortrait.value ? 'Change portrait' : 'Set as portrait',
      icon: PersonCircleOutline,
      hidden: !write || !canPortrait.value,
      disabled: locked,
    },
    {
      key: 'remove-portrait',
      label: 'Remove portrait',
      icon: PersonRemoveOutline,
      hidden: !write || !isPortrait.value,
      disabled: locked,
    },
    { key: 'download', label: 'Download', icon: DownloadOutline, disabled: !media },
    {
      key: 'delete',
      label: 'Delete',
      icon: TrashOutline,
      tone: 'danger',
      hidden: !write,
      disabled: !media || locked,
      confirm: media
        ? {
            title: `Delete “${media.title}”?`,
            text: deleteConsequences(media),
            confirmLabel: 'Delete for good',
          }
        : null,
    },
  ]
})

function onAction(key: string, item: PhotoViewerItem) {
  const media = recordOf(item)
  if (!media) return
  if (key === 'edit') editing.value = true
  else if (key === 'link') linking.value = true
  else if (key === 'portrait') emit('portrait', media)
  else if (key === 'remove-portrait') void removePortrait(media)
  else if (key === 'download') void download(media)
  else if (key === 'delete') void remove(media)
}

function chipTo(link: MediaLink): string | null {
  if (link.target.kind === 'person') return `/people/${link.target.id}`
  if (link.target.kind === 'source') return `/sources/${link.target.id}`
  if (link.target.kind === 'event') return eventPath(link.target.id)
  return null
}

function updated(media: MediaRecord) {
  remember(media)
  emit('changed', media)
}

async function unlink(media: MediaRecord, link: MediaLink) {
  if (busy.value) return
  busy.value = true
  failure.value = ''
  try {
    updated(await api.unlinkMedia(media.id, link.id))
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The link could not be removed')
  } finally {
    busy.value = false
  }
}

async function remove(media: MediaRecord) {
  if (busy.value) return
  busy.value = true
  failure.value = ''
  try {
    await api.deleteMedia(media.id)
    index.value = null
    emit('deleted', media.id)
  } catch (error) {
    failure.value = requestFailureMessage(error, 'This could not be deleted')
  } finally {
    busy.value = false
  }
}

async function download(media: MediaRecord) {
  failure.value = ''
  try {
    downloadBlob(await images.blob(media.file_url), media.file_name)
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The file could not be downloaded')
  }
}

async function removePortrait(media: MediaRecord) {
  if (!props.portraitFor || busy.value) return
  busy.value = true
  failure.value = ''
  try {
    await api.deletePortrait(props.portraitFor.id)
    updated(await api.mediaItem(media.id))
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The portrait could not be removed')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <PhotoViewer
    :index="shownAt"
    :items="items"
    :images="images"
    :actions="actions"
    :busy="busy"
    :action-error="failure"
    label="Photos and scans"
    info-key="familyinator.media.info"
    @update:index="onViewerIndex"
    @action="onAction"
  >
    <template #info="{ item }">
      <InlineNotice v-if="failures.get(String(item.id))" tone="error">{{
        failures.get(String(item.id))
      }}</InlineNotice>
      <div v-if="recordOf(item)" class="fam-viewer__links" aria-label="Linked to">
        <span v-if="!recordOf(item)!.links.length" class="fam-viewer__unlinked"
          >Not linked yet</span
        >
        <span v-for="link in recordOf(item)!.links" :key="link.id" class="fam-viewer__chip">
          <RouterLink
            v-if="chipTo(link)"
            :to="chipTo(link)!"
            class="fam-viewer__chip-text fam-ellipsis"
            @click="index = null"
            >{{
              link.target.label
            }}</RouterLink
          >
          <span v-else class="fam-viewer__chip-text fam-ellipsis" :title="link.target.detail ?? ''"
            >{{ link.target.label
            }}<template v-if="link.target.detail"> · {{ link.target.detail }}</template></span
          >
          <button
            v-if="auth.canWrite"
            type="button"
            class="fam-viewer__chip-x"
            :aria-label="`Unlink ${link.target.label}`"
            :disabled="archive.active || busy"
            @click="unlink(recordOf(item)!, link)"
          >
            <n-icon aria-hidden="true" :size="12"><CloseOutline /></n-icon>
          </button>
        </span>
      </div>
    </template>
  </PhotoViewer>
  <MediaEditDrawer v-model:show="editing" :media="record" @saved="updated" />
  <MediaLinkDrawer v-model:show="linking" :media="record" @linked="updated" />
</template>

<style scoped>
.fam-viewer__links {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}
.fam-viewer__unlinked {
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-viewer__chip {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  min-width: 0;
  padding: 2px 4px 2px 10px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  background: var(--color-surface-2);
  font-size: 12.5px;
  line-height: 20px;
}
.fam-viewer__chip-text {
  color: var(--color-text-strong);
  text-decoration: none;
}
a.fam-viewer__chip-text:hover {
  color: var(--color-brand);
}
.fam-viewer__chip-x {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 20px;
  height: 20px;
  margin-left: 2px;
  border: 0;
  border-radius: 50%;
  background: none;
  color: var(--color-text-muted);
  cursor: pointer;
}
.fam-viewer__chip-x:hover:not(:disabled) {
  background: var(--color-surface-inset);
  color: var(--color-text-strong);
}
</style>
