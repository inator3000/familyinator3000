<script setup lang="ts">
import { Icon, icons } from '@inator3000/ui-kit/v2'
import { computed, ref } from 'vue'
import type { MediaKind } from '../api/contracts'
import type { MediaTileItem, UploadTarget } from '../lib/media'
import { useAuthStore } from '../stores/auth'
import MediaTile from './MediaTile.vue'
import MediaViewer from './MediaViewer.vue'
import UploadDrawer from './UploadDrawer.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

// A row of a source's scans or an event's photos, in their order, with an
// "Add" tile that uploads straight onto the target.
const props = withDefaults(
  defineProps<{
    media: MediaTileItem[]
    target: UploadTarget
    /** "Metric book · S1" — what the upload drawer says the files are of. */
    of: string
    kind?: MediaKind
    addLabel?: string
  }>(),
  { kind: 'scan', addLabel: 'Add scans' },
)
const emit = defineEmits<{ changed: [] }>()

const auth = useAuthStore()
const open = ref<number | null>(null)
const uploading = ref(false)
const ids = computed(() => props.media.map((item) => item.id))
let uploaded = false
// A file that lands while the drawer is open refreshes once it closes; one
// that lands after (the queue goes on) refreshes at once.
function onUploaded() {
  if (uploading.value) uploaded = true
  else emit('changed')
}

function closed(value: boolean) {
  uploading.value = value
  if (!value && uploaded) {
    uploaded = false
    emit('changed')
  }
}
</script>

<template>
  <div class="fam-strip">
    <div v-for="(item, index) in media" :key="item.id" class="fam-strip__item">
      <div class="fam-strip__frame">
        <MediaTile :item="item" @open="open = index" />
      </div>
      <span class="fam-strip__title fam-ellipsis" :title="item.title">{{ item.title }}</span>
    </div>
    <p v-if="!media.length && !auth.canWrite" class="fam-strip__none">None yet</p>
    <button
      v-if="auth.canWrite"
      type="button"
      class="fam-strip__add"
      :disabled="archive.active"
      @click="uploading = true"
    >
      <Icon aria-hidden="true" :size="18"><icons.add /></Icon>
      <span>{{ addLabel }}</span>
    </button>
    <MediaViewer
      v-model:index="open"
      :ids="ids"
      :media="media"
      @changed="emit('changed')"
      @deleted="emit('changed')"
    />
    <UploadDrawer
      :show="uploading"
      :target="target"
      :subtitle="`Of ${of}`"
      :kind="kind"
      @update:show="closed"
      @uploaded="onUploaded"
    />
  </div>
</template>

<style scoped>
.fam-strip {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
  gap: 10px;
}
.fam-strip__item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.fam-strip__frame {
  aspect-ratio: 3 / 4;
}
.fam-strip__title {
  font-size: 12px;
  color: var(--color-text-muted);
}
.fam-strip__none {
  grid-column: 1 / -1;
  margin: 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.fam-strip__add {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  aspect-ratio: 3 / 4;
  padding: 8px;
  border: 1px dashed var(--color-border-strong, var(--color-border));
  border-radius: 10px;
  background: none;
  color: var(--color-text-muted);
  font-size: 12.5px;
  text-align: center;
  cursor: pointer;
}
.fam-strip__add:hover {
  border-color: var(--color-brand);
  color: var(--color-brand);
}
</style>
