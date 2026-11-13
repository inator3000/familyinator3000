<script setup lang="ts">
import { computed, ref } from 'vue'
import { AddOutline, ImagesOutline } from '@vicons/ionicons5'
import { Icon, CardContent, CardAction, Card, CardHeader } from '@inator/ui-kit/v2'
import type { Box, MediaRecord, MediaRef, PortraitRecord } from '../api/contracts'
import { useAuthStore } from '../stores/auth'
import CropEditor from './CropEditor.vue'
import MediaGallery from './MediaGallery.vue'
import MediaViewer from './MediaViewer.vue'
import UploadDrawer from './UploadDrawer.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

// A person's photos and scans (mockup A's tiles): the first, whole, over a
// blurred copy of itself, the next ones as a strip under it; the header's "+"
// uploads straight onto the person, and the viewer sets their portrait.
const props = defineProps<{
  person: {
    id: string
    display_name: string
    media: MediaRef[]
    portrait: { media_id: string; crop: Box } | null
  }
}>()
const emit = defineEmits<{ changed: [] }>()

const auth = useAuthStore()
const STRIP = 4
const media = computed(() => props.person.media)
const ids = computed(() => media.value.map((item) => item.id))
const open = ref<number | null>(null)
const uploading = ref(false)
const cropping = ref(false)
const cropMedia = ref<MediaRecord | null>(null)
const who = computed(() => ({ id: props.person.id, name: props.person.display_name }))
let uploaded = false

/** The research suggestion's "Add photo" (a viewer only sees the photos). */
defineExpose({ upload: () => (uploading.value = auth.canWrite) })

function portrait(record: MediaRecord) {
  cropMedia.value = record
  open.value = null
  cropping.value = true
}

function portraitSaved(_portrait: PortraitRecord) {
  emit('changed')
}

// A file that lands while the drawer is open refreshes once it closes; one
// that lands after (the queue goes on) refreshes at once.
function onUploaded() {
  if (uploading.value) uploaded = true
  else emit('changed')
}

function uploadClosed(value: boolean) {
  uploading.value = value
  if (!value && uploaded) {
    uploaded = false
    emit('changed')
  }
}
</script>

<template>
  <Card id="person-photos">
    <CardHeader
      class="fam-head-inline"
      title="Photos & scans"
      :hint="media.length ? String(media.length) : ''"
    >
      <template v-if="auth.canWrite" #actions>
        <CardAction label="Add photos" :disabled="archive.active" @click="uploading = true"
          ><Icon><component :is="AddOutline" /></Icon></CardAction
        >
      </template>
    </CardHeader><CardContent>
      <MediaGallery
        v-if="media.length"
        :media="media"
        :strip="{ size: STRIP, more: { path: '/photos', query: { person: person.id } } }"
        @open="open = $event"
      />
      <p v-else-if="!auth.canWrite" class="fam-photos__none">No photos yet</p>
      <button
        v-else
        type="button"
        class="fam-photos__none"
        :disabled="archive.active"
        @click="uploading = true"
      >
        <Icon aria-hidden="true" :size="18"><ImagesOutline /></Icon>
        <span>No photos yet · <span class="fam-photos__add">Add</span></span>
      </button>
    </CardContent><MediaViewer
      v-model:index="open"
      :ids="ids"
      :media="media"
      :portrait-for="who"
      @changed="emit('changed')"
      @deleted="emit('changed')"
      @portrait="portrait"
    />
    <UploadDrawer
      :show="uploading"
      :target="{ person_id: person.id }"
      :subtitle="`Of ${person.display_name}`"
      @update:show="uploadClosed"
      @uploaded="onUploaded"
    />
    <CropEditor
      v-model:show="cropping"
      :media="cropMedia"
      :person="who"
      :start="person.portrait?.media_id === cropMedia?.id ? person.portrait?.crop : null"
      @saved="portraitSaved"
    />
  </Card>
</template>

<style scoped>
.fam-photos__none {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  margin: 0;
  padding: 4px 0;
  border: 0;
  background: none;
  color: var(--color-text-muted);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}
.fam-photos__add {
  color: var(--color-brand);
}
</style>
