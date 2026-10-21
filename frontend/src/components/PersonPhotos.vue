<script setup lang="ts">
import { computed, ref } from 'vue'
import { NIcon, NTooltip } from 'naive-ui'
import { AddOutline, ImagesOutline } from '@vicons/ionicons5'
import { PageCard, SectionHeader, SoftButton } from '@inator/ui-kit'
import type { Box, MediaRecord, MediaRef, PortraitRecord } from '../api/contracts'
import { useAuthStore } from '../stores/auth'
import CropEditor from './CropEditor.vue'
import MediaGallery from './MediaGallery.vue'
import MediaViewer from './MediaViewer.vue'
import UploadDrawer from './UploadDrawer.vue'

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
  <PageCard>
    <SectionHeader
      class="fam-head-inline"
      title="Photos & scans"
      :hint="media.length ? String(media.length) : ''"
      size="sm"
    >
      <template v-if="auth.canWrite" #actions>
        <n-tooltip trigger="hover">
          <template #trigger>
            <SoftButton size="tiny" icon-only aria-label="Add photos" @click="uploading = true">
              <template #icon><n-icon :component="AddOutline" /></template>
            </SoftButton>
          </template>
          Add photos
        </n-tooltip>
      </template>
    </SectionHeader>
    <MediaGallery v-if="media.length" :media="media" :strip="STRIP" @open="open = $event">
      <SoftButton
        v-if="media.length > 1"
        class="fam-photos__all"
        size="tiny"
        :to="{ path: '/photos', query: { person: person.id } }"
        >All {{ media.length }} photos</SoftButton
      >
    </MediaGallery>
    <p v-else-if="!auth.canWrite" class="fam-photos__none">No photos yet</p>
    <button v-else type="button" class="fam-photos__none" @click="uploading = true">
      <n-icon :size="18"><ImagesOutline /></n-icon>
      <span>No photos yet · <span class="fam-photos__add">Add</span></span>
    </button>

    <MediaViewer
      v-model:index="open"
      :ids="ids"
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
  </PageCard>
</template>

<style scoped>
.fam-photos__all {
  align-self: flex-start;
}
.fam-photos__none {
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
.fam-photos__add {
  color: var(--color-brand);
}
</style>
