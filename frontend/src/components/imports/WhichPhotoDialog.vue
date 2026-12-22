<script setup lang="ts">
// «Whose photo is this?»: a photo whose name fits missing files with different
// paths, large, with every path it may be and who those were shown with. The
// member ticks one or several, says none, or skips to the next one: nothing is
// attached until then.
import {
  Button,
  Checkbox,
  Icon,
  InlineNotice,
  Loading,
  Modal,
  ModalFooter,
  TextInput,
  apiErrorCode,
  icons,
  requestFailureMessage,
  useAsyncAction,
  useAuthedImage,
} from '@inator3000/ui-kit/v2'
import { computed, ref, watch } from 'vue'
import { api } from '../../api/client'
import type { MissingChoice, UndecidedMedia } from '../../api/contracts'
import { targetText } from '../../lib/imports'
import { images } from '../../lib/media'
import { count } from '../../lib/people'

const props = defineProps<{ media: UndecidedMedia | null }>()
const show = defineModel<boolean>('show', { required: true })
// The parent reads both lists again; `attached` is how many missing files it was.
const emit = defineEmits<{ decided: [attached: number] }>()

// More paths than this get a search field: names like 1.jpg repeat in every folder.
const SEARCH_FROM = 9

// Photos put off in this visit: asked again the next time the dialog opens.
const skipped = ref<string[]>([])
const picked = ref<Record<string, boolean>>({})
const query = ref('')
const failure = ref('')

const waiting = computed(() =>
  (props.media?.photos ?? []).filter((photo) => !skipped.value.includes(photo.id)),
)
const photo = computed(() => waiting.value[0] ?? null)
const left = computed(() => (props.media?.total ?? 0) - skipped.value.length)
const name = computed(() => {
  const asked = photo.value?.name
  return asked ? props.media?.names.find((row) => row.name === asked) : undefined
})
const choices = computed(() => name.value?.choices ?? [])
const more = computed(() => (name.value?.total ?? 0) - choices.value.length)
const chosen = computed(() => choices.value.filter((choice) => picked.value[choice.entry_id]))
const src = useAuthedImage(images, () => (show.value ? (photo.value?.preview_url ?? null) : null))

const found = computed(() => {
  const words = query.value.toLocaleLowerCase().split(/\s+/).filter(Boolean)
  return choices.value.filter((choice) => {
    const text = `${who(choice)} ${about(choice)}`.toLocaleLowerCase()
    // A ticked one stays in sight.
    return picked.value[choice.entry_id] || words.every((word) => text.includes(word))
  })
})

function who(choice: MissingChoice): string {
  const shown = choice.targets.slice(0, 3).map(targetText)
  if (choice.targets.length > 3) shown.push(count(choice.targets.length - 3, 'more', 'more'))
  return shown.join(', ') || 'Nobody who is still in the archive'
}

function about(choice: MissingChoice): string {
  return choice.title ? `${choice.title} · ${choice.path}` : choice.path
}

watch(
  () => photo.value?.id,
  () => {
    picked.value = {}
    query.value = ''
    failure.value = ''
  },
)
watch(show, (open) => {
  if (!open) return
  skipped.value = []
  picked.value = {}
  query.value = ''
  failure.value = ''
})

function skip() {
  if (!photo.value) return
  skipped.value = [...skipped.value, photo.value.id]
  if (!waiting.value.length) show.value = false
}

const { pending: deciding, run: decide } = useAsyncAction(async (entries: string[]) => {
  const current = photo.value
  if (!current) return
  failure.value = ''
  try {
    const answer = await api.chooseUndecidedMedia(current.id, entries)
    emit('decided', answer.attached)
  } catch (error) {
    if (apiErrorCode(error)?.startsWith('missing_media.')) {
      // Someone placed the photo or one of these files meanwhile: ask with what is left.
      failure.value = 'Something changed meanwhile. Check the list and choose again.'
      picked.value = {}
      emit('decided', 0)
    } else {
      failure.value = requestFailureMessage(error, 'The photo could not be attached')
    }
  }
})
</script>

<template>
  <Modal
    v-model:show="show"
    title="Whose photo is this?"
    :subtitle="photo?.file_name"
    size="wide"
    :busy="deciding"
  >
    <Loading v-if="!photo" label="Loading photos…" />
    <div v-else class="which">
      <div class="which__photo">
        <img v-if="src" :src="src" :alt="`The uploaded photo ${photo.file_name}`">
        <Icon v-else aria-hidden="true" :size="40"
          ><component :is="photo.preview_url ? icons.photos : icons.document" /></Icon
        >
      </div>
      <div class="which__ask">
        <div v-if="left > 1" class="which__count">
          <span>{{ count(left, 'photo', 'photos') }} to go</span>
          <Button variant="soft" size="small" :disabled="deciding" @click="skip">Skip</Button>
        </div>
        <p class="which__lead">
          Several missing files have this name. Tick each one that is this photo.
        </p>
        <TextInput
          v-if="choices.length >= SEARCH_FROM"
          v-model="query"
          type="search"
          aria-label="Find a person, event or folder"
          placeholder="Person, event or folder"
        />
        <div class="which__list" role="group" aria-label="Missing files it may be">
          <div v-for="choice in found" :key="choice.entry_id" class="which__choice">
            <Checkbox
              v-model="picked[choice.entry_id]"
              :description="about(choice)"
              :disabled="deciding"
              >{{
                who(choice)
              }}</Checkbox
            >
          </div>
          <p v-if="!found.length" class="fam-row-sub">Nothing here matches.</p>
        </div>
        <p v-if="more > 0" class="fam-row-sub">
          and {{ count(more, 'more path', 'more paths') }}: upload the photo from its entry in the
          list instead
        </p>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </div>
    </div>
    <template #footer>
      <ModalFooter>
        <Button
          variant="soft"
          title="It stays in Photos, linked to nobody"
          :disabled="!photo || deciding"
          @click="decide([])"
          >None of these</Button
        >
        <Button
          variant="primary"
          :loading="deciding"
          :disabled="!chosen.length"
          @click="decide(chosen.map((choice) => choice.entry_id))"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="icons.photos" /></Icon></template
          >{{ chosen.length > 1 ? `Attach to ${chosen.length}` : 'Attach' }}
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.which {
  display: grid;
  gap: 16px;
}
.which__photo {
  display: grid;
  place-items: center;
  min-height: 160px;
  border-radius: 10px;
  overflow: hidden;
  background: var(--color-surface-inset);
  color: var(--color-text-dim);
}
.which__photo img {
  display: block;
  max-width: 100%;
  max-height: 38dvh;
  object-fit: contain;
}
.which__ask {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.which__count {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  color: var(--color-text-muted);
}
.which__lead {
  margin: 0;
  font-size: 13px;
  line-height: 1.45;
  color: var(--color-text-muted);
}
.which__list {
  display: flex;
  flex-direction: column;
}
/* A grid, so that the checkbox fills the row and the tap may fall anywhere on it. */
.which__choice {
  display: grid;
  padding: 10px 0;
  border-top: 1px solid var(--color-divider);
  overflow-wrap: anywhere;
}
.which__choice:first-child {
  border-top: 0;
}
@media (min-width: 768px) {
  .which {
    grid-template-columns: minmax(0, 5fr) minmax(0, 6fr);
    align-items: start;
  }
  .which__photo {
    position: sticky;
    top: 0;
  }
  .which__photo img {
    max-height: 56dvh;
  }
}
</style>
