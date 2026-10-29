<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { NIcon } from 'naive-ui'
import { AddOutline, ImagesOutline } from '@vicons/ionicons5'
import { CardAction, InlineNotice, PageCard, SectionHeader } from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { MediaSummary } from '../api/contracts'
import { useAuthStore } from '../stores/auth'
import MediaGallery from './MediaGallery.vue'
import MediaViewer from './MediaViewer.vue'
import UploadDrawer from './UploadDrawer.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

// A place's Photos & scans: the media taken or made there or at a place inside
// it (a village shows its houses' photos, as its events and sources include
// theirs), oldest first. "+" uploads with this place already set; an existing
// photo comes here by its place in the media edit popup.
const props = defineProps<{ place: { id: string; name: string } }>()

const auth = useAuthStore()
/** Four squares under the cover; with more, the last one "+N" opens the viewer there. Not a
 *  link to Photos as on a person's card: its place filter is exact, and this card also counts
 *  the places inside. */
const STRIP = { size: 4 }
/** One page: the viewer steps through all of them, the card shows five. */
const LIMIT = 200
const media = shallowRef<MediaSummary[]>([])
const total = ref(0)
const failure = ref('')
const open = ref<number | null>(null)
const uploading = ref(false)
const ids = computed(() => media.value.map((item) => item.id))
let generation = 0
let uploaded = false

async function load() {
  const mine = ++generation
  failure.value = ''
  try {
    const page = await api.media({ place_id: props.place.id, place_inside: true, limit: LIMIT })
    if (mine !== generation) return
    media.value = page.items
    total.value = page.total
  } catch (error) {
    if (mine !== generation) return
    failure.value = requestFailureMessage(error, 'The photos could not be loaded')
  }
}
watch(
  () => props.place.id,
  () => {
    media.value = []
    total.value = 0
    open.value = null
    void load()
  },
  { immediate: true },
)

// A file that lands while the drawer is open refreshes once it closes; one
// that lands after (the queue goes on) refreshes at once.
function onUploaded() {
  if (uploading.value) uploaded = true
  else void load()
}

function uploadClosed(value: boolean) {
  uploading.value = value
  if (!value && uploaded) {
    uploaded = false
    void load()
  }
}
</script>

<template>
  <PageCard>
    <SectionHeader
      class="fam-head-inline"
      title="Photos & scans"
      :hint="total ? String(total) : ''"
      size="sm"
    >
      <template v-if="auth.canWrite" #actions>
        <CardAction
          label="Add photos"
          :icon="AddOutline"
          :disabled="archive.active"
          @click="uploading = true"
        />
      </template>
    </SectionHeader>
    <InlineNotice v-if="failure" tone="error" class="place-photos__failure">{{
      failure
    }}</InlineNotice>
    <MediaGallery v-else-if="media.length" :media="media" :strip="STRIP" @open="open = $event" />
    <p v-else-if="!auth.canWrite" class="place-photos__none">No photos yet</p>
    <button
      v-else
      type="button"
      class="place-photos__none"
      :disabled="archive.active"
      @click="uploading = true"
    >
      <n-icon aria-hidden="true" :size="18"><ImagesOutline /></n-icon>
      <span>No photos yet · <span class="place-photos__add">Add</span></span>
    </button>

    <MediaViewer v-model:index="open" :ids="ids" :media="media" @changed="load" @deleted="load" />
    <UploadDrawer
      :show="uploading"
      :place-id="place.id"
      :subtitle="`At ${place.name}`"
      @update:show="uploadClosed"
      @uploaded="onUploaded"
    />
  </PageCard>
</template>

<style scoped>
.place-photos__failure {
  margin-top: 12px;
}
.place-photos__none {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  margin: 12px 0 0;
  padding: 4px 0;
  border: 0;
  background: none;
  color: var(--color-text-muted);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}
p.place-photos__none {
  cursor: default;
}
.place-photos__add {
  color: var(--color-brand);
}
</style>
