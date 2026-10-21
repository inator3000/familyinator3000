<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { NIcon } from 'naive-ui'
import {
  ChevronBackOutline,
  ChevronForwardOutline,
  CloseOutline,
  CreateOutline,
  DocumentTextOutline,
  DownloadOutline,
  LinkOutline,
  PersonCircleOutline,
  TrashOutline,
} from '@vicons/ionicons5'
import {
  InlineNotice,
  LoadingState,
  ModalCard,
  SoftButton,
  useAuthedImage,
  useOwnedObjectUrl,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { downloadBlob } from '@inator/ui-kit/runtime'
import { api } from '../api/client'
import type { MediaLink, MediaRecord } from '../api/contracts'
import { eventPath } from '../lib/events'
import { deleteConsequences, images, KIND_LABELS } from '../lib/media'
import { useIsMobile } from '../lib/viewport'
import { useAuthStore } from '../stores/auth'
import MediaEditDrawer from './MediaEditDrawer.vue'
import MediaLinkDrawer from './MediaLinkDrawer.vue'
import ZoomImage from './ZoomImage.vue'

// One media item at a time out of ``ids`` (the gallery's or a card's order):
// the picture (zoom and pan; the original once zoomed in), its title, date,
// place, description and what it is linked to, and what can be done with it.
const index = defineModel<number | null>('index', { required: true })
const props = withDefaults(
  defineProps<{
    ids: string[]
    /** On a person's page: offer "Set as portrait" for them. */
    portraitFor?: { id: string; name: string } | null
  }>(),
  { portraitFor: null },
)
const emit = defineEmits<{
  changed: [media: MediaRecord]
  deleted: [id: string]
  portrait: [media: MediaRecord]
}>()

const isMobile = useIsMobile()
// A viewer of the workspace reads; owners and editors change.
const auth = useAuthStore()
const record = shallowRef<MediaRecord | null>(null)
const loading = ref(false)
const failure = ref('')
const busy = ref(false)
const confirmDelete = ref(false)
const editing = ref(false)
const linking = ref(false)
const zoomed = ref(false)
let ticket = 0

const id = computed(() => (index.value === null ? null : (props.ids[index.value] ?? null)))
const show = computed({
  get: () => index.value !== null,
  set: (value) => {
    if (!value) index.value = null
  },
})

watch(
  id,
  async (next) => {
    const mine = ++ticket
    confirmDelete.value = false
    failure.value = ''
    zoomed.value = false
    if (!next) return
    if (record.value?.id !== next) record.value = null
    loading.value = true
    try {
      const loaded = await api.mediaItem(next)
      if (mine === ticket) record.value = loaded
    } catch (error) {
      if (mine === ticket) failure.value = requestFailureMessage(error, 'This could not be loaded')
    } finally {
      if (mine === ticket) loading.value = false
    }
  },
  { immediate: true },
)

const image = computed(() => !!record.value?.preview_url)
const preview = useAuthedImage(images, () => record.value?.preview_url)
// Up to 25 MB: only once zoomed in, never in the image cache.
const original = useOwnedObjectUrl(images, () =>
  zoomed.value && image.value ? record.value?.file_url : null,
)
const shown = computed(() => original.value || preview.value)

const subtitle = computed(() => {
  const media = record.value
  if (!media) return ''
  return [KIND_LABELS[media.kind], media.date?.display, media.place?.name]
    .filter(Boolean)
    .join(' · ')
})
const placeNow = computed(() => {
  const place = record.value?.place
  return place && place.name_now && place.name_now !== place.name_then ? place.name_now : ''
})

function step(delta: number) {
  if (index.value === null || props.ids.length < 2) return
  index.value = (index.value + delta + props.ids.length) % props.ids.length
}

function onKey(event: KeyboardEvent) {
  if (!show.value || editing.value || linking.value) return
  const target = event.target as HTMLElement | null
  // A zoomed picture keeps the arrows for panning (it stops them there).
  if (target?.closest('input, textarea')) return
  if (event.key === 'ArrowLeft') step(-1)
  if (event.key === 'ArrowRight') step(1)
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))

function chipTo(link: MediaLink): string | null {
  if (link.target.kind === 'person') return `/person/${link.target.id}`
  if (link.target.kind === 'source') return `/sources/${link.target.id}`
  if (link.target.kind === 'event') return eventPath(link.target.id)
  return null
}

function updated(media: MediaRecord) {
  record.value = media
  emit('changed', media)
}

async function unlink(link: MediaLink) {
  const media = record.value
  if (!media || busy.value) return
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

async function remove() {
  const media = record.value
  if (!media) return
  if (!confirmDelete.value) {
    confirmDelete.value = true
    return
  }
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

async function download() {
  const media = record.value
  if (!media) return
  try {
    downloadBlob(await images.blob(media.file_url), media.file_name)
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The file could not be downloaded')
  }
}

const isPortrait = computed(
  () => !!props.portraitFor && !!record.value?.portraits.includes(props.portraitFor.id),
)

async function removePortrait() {
  const media = record.value
  if (!media || !props.portraitFor || busy.value) return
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

const canPortrait = computed(
  () =>
    !!props.portraitFor &&
    image.value &&
    !!record.value?.links.some(
      (link) => link.target.kind === 'person' && link.target.id === props.portraitFor?.id,
    ),
)
</script>

<template>
  <ModalCard
    v-model:show="show"
    :title="record?.title ?? ''"
    :subtitle="subtitle"
    size="wide"
    :busy="busy"
    class="fam-viewer-card"
  >
    <div class="fam-viewer" :class="{ 'fam-viewer--mobile': isMobile }">
      <div class="fam-viewer__stage">
        <LoadingState v-if="loading && !record" size="compact" />
        <template v-else-if="record">
          <ZoomImage
            v-if="image && shown"
            :key="record.id"
            :src="shown"
            :alt="record.title"
            @zoomed="(scale: number) => (zoomed = zoomed || scale > 1.4)"
          />
          <div v-else-if="!image" class="fam-viewer__doc">
            <n-icon :size="40"><DocumentTextOutline /></n-icon>
            <span>{{ record.content_type === 'application/pdf' ? 'PDF' : 'Text document' }}</span>
            <SoftButton size="small" @click="download">
              <template #icon><n-icon :component="DownloadOutline" /></template>Download
            </SoftButton>
          </div>
        </template>
        <template v-if="ids.length > 1">
          <button
            type="button"
            class="fam-viewer__nav fam-viewer__nav--prev"
            aria-label="Previous"
            @click="step(-1)"
          >
            <n-icon :size="20"><ChevronBackOutline /></n-icon>
          </button>
          <button
            type="button"
            class="fam-viewer__nav fam-viewer__nav--next"
            aria-label="Next"
            @click="step(1)"
          >
            <n-icon :size="20"><ChevronForwardOutline /></n-icon>
          </button>
        </template>
      </div>

      <div v-if="record" class="fam-viewer__about">
        <p v-if="placeNow" class="fam-viewer__place">now {{ placeNow }}</p>
        <p v-if="record.description" class="fam-viewer__description">{{ record.description }}</p>
        <div class="fam-viewer__links" aria-label="Linked to">
          <span v-if="!record.links.length" class="fam-viewer__unlinked">Not linked yet</span>
          <span v-for="link in record.links" :key="link.id" class="fam-viewer__chip">
            <RouterLink
              v-if="chipTo(link)"
              :to="chipTo(link)!"
              class="fam-viewer__chip-text fam-ellipsis"
              @click="index = null"
              >{{
                link.target.label
              }}</RouterLink
            >
            <span
              v-else
              class="fam-viewer__chip-text fam-ellipsis"
              :title="link.target.detail ?? ''"
              >{{ link.target.label
              }}<template v-if="link.target.detail"> · {{ link.target.detail }}</template></span
            >
            <button
              v-if="auth.canWrite"
              type="button"
              class="fam-viewer__chip-x"
              :aria-label="`Unlink ${link.target.label}`"
              :disabled="busy"
              @click="unlink(link)"
            >
              <n-icon :size="12"><CloseOutline /></n-icon>
            </button>
          </span>
        </div>
        <p v-if="confirmDelete" class="fam-viewer__confirm">{{ deleteConsequences(record) }}</p>
      </div>
      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    </div>
    <!-- No action (a viewer, a document without a preview): no footer bar. -->
    <template v-if="auth.canWrite || (image && !isMobile)" #footer>
      <div class="fam-viewer__actions">
        <template v-if="auth.canWrite">
          <SoftButton size="small" :disabled="!record || busy" @click="editing = true">
            <template #icon><n-icon :component="CreateOutline" /></template>Edit
          </SoftButton>
          <SoftButton size="small" :disabled="!record || busy" @click="linking = true">
            <template #icon><n-icon :component="LinkOutline" /></template>Link to…
          </SoftButton>
          <SoftButton
            v-if="canPortrait"
            size="small"
            :disabled="busy"
            @click="emit('portrait', record!)"
          >
            <template #icon><n-icon :component="PersonCircleOutline" /></template>
            {{ isPortrait ? 'Change portrait' : 'Set as portrait' }}
          </SoftButton>
          <SoftButton
            v-if="isPortrait"
            size="small"
            variant="quiet"
            :disabled="busy"
            @click="removePortrait"
            >Remove portrait</SoftButton
          >
        </template>
        <SoftButton
          v-if="image && !isMobile"
          size="small"
          variant="quiet"
          :disabled="!record"
          @click="download"
        >
          <template #icon><n-icon :component="DownloadOutline" /></template>Download
        </SoftButton>
        <span class="fam-viewer__spacer" />
        <SoftButton
          v-if="auth.canWrite"
          size="small"
          tone="danger"
          :loading="busy"
          :disabled="!record"
          @click="remove"
        >
          <template #icon><n-icon :component="TrashOutline" /></template>
          {{ confirmDelete ? 'Delete for good' : 'Delete' }}
        </SoftButton>
      </div>
    </template>
  </ModalCard>
  <MediaEditDrawer v-model:show="editing" :media="record" @saved="updated" />
  <MediaLinkDrawer v-model:show="linking" :media="record" @linked="updated" />
</template>

<style scoped>
.fam-viewer {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 4px;
}
.fam-viewer__stage {
  position: relative;
  height: min(62vh, 640px);
  border-radius: 10px;
  background: var(--color-surface-inset);
}
.fam-viewer--mobile .fam-viewer__stage {
  height: 56dvh;
}
.fam-viewer__doc {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--color-text-muted);
}
.fam-viewer__nav {
  position: absolute;
  top: 50%;
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  margin-top: -18px;
  border: 1px solid var(--color-border);
  border-radius: 50%;
  background: color-mix(in srgb, var(--color-surface-1) 85%, transparent);
  color: var(--color-text-strong);
  cursor: pointer;
}
.fam-viewer__nav--prev {
  left: 10px;
}
.fam-viewer__nav--next {
  right: 10px;
}
.fam-viewer__about {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.fam-viewer__place,
.fam-viewer__description,
.fam-viewer__confirm {
  margin: 0;
  font-size: 13px;
  line-height: 1.45;
  color: var(--color-text);
}
.fam-viewer__place {
  color: var(--color-text-muted);
}
.fam-viewer__description {
  white-space: pre-line;
}
.fam-viewer__confirm {
  color: var(--color-danger, #ff8fa1);
}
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
.fam-viewer__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  width: 100%;
}
.fam-viewer__spacer {
  flex: 1;
}
</style>
