<script setup lang="ts" generic="Key extends string">
import { computed, onMounted, ref } from 'vue'
import { OptionsOutline } from '@vicons/ionicons5'
import {
  ToggleField,
  FormStack,
  InlineNotice,
  Loading,
  Modal,
  ModalFooter,
  Card,
  Button,
  useRequestGate,
  Icon,
  CardHeader,
  CardContent,
} from '@inator/ui-kit/v2'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { useAuthStore } from '../stores/auth'
import { useArchiveImportStore } from '../stores/archiveImport'

/** A Settings card over a popup of the archive's switches (Misaka 20820): the card has the
 * title, the intro, one button and how many are on; the switches save at once in the popup.
 * Owners and editors switch them, viewers read them, and everyone reads them while an import
 * or undo runs (Misaka 20484). */

const props = defineProps<{
  title: string
  intro: string
  /** What the button opens: «Edit <what>», for someone who cannot change them «Show <what>». */
  what: string
  /** What the count counts: «7 of 9 checks on». A card with one switch shows its state instead. */
  unit: string
  /** `needs`: a switch that means nothing while that other one is off, and waits for it. */
  switches: readonly { key: Key; label: string; on: string; off: string; needs?: Key }[]
  read: (signal: AbortSignal) => Promise<Record<Key, boolean>>
  write: (key: Key, on: boolean) => Promise<Record<Key, boolean>>
}>()

const auth = useAuthStore()
const archive = useArchiveImportStore()
const state = ref<Record<Key, boolean> | null>(null)
const open = ref(false)
const loading = ref(false)
const loadFailure = ref('')
const failure = ref('')
const saving = ref<Key | null>(null)
const canChange = computed(() => auth.canWrite && !archive.active)

const loadGate = useRequestGate({ abortable: true })
async function load() {
  const request = loadGate.start()
  loading.value = true
  loadFailure.value = ''
  try {
    const answer = await props.read(request.signal)
    if (request.isCurrent()) state.value = answer as typeof state.value
  } catch (error) {
    if (request.isCurrent())
      loadFailure.value = requestFailureMessage(error, `The ${props.what} could not be loaded`)
  } finally {
    if (request.isCurrent()) loading.value = false
  }
}
onMounted(load)

function retry() {
  // Retry takes a refusal with it: it has been read by now.
  failure.value = ''
  void load()
}

function closePopup() {
  open.value = false
  // Read in the popup, a refusal goes with it; one that comes later still shows on the card.
  failure.value = ''
}

function openPopup() {
  open.value = true
  failure.value = ''
  // The popup shows the switches as they are now, not as Settings found them; a save on its
  // way answers with them itself, and a read begun now could answer after it, older.
  if (!saving.value) void load()
}

async function toggle(key: Key, on: boolean) {
  if (!canChange.value || saving.value) return
  // A read still on its way may predate this change: the save's answer is the newer one.
  loadGate.invalidate()
  loading.value = false
  saving.value = key as typeof saving.value
  failure.value = ''
  try {
    state.value = (await props.write(key, on)) as typeof state.value
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The switch could not be saved')
    // The read this save cancelled may have had news the refusal does not bring.
    void load()
  } finally {
    saving.value = null
  }
}

// Offline the save and the read after it fail in one sentence: it is said once, with its Retry.
const refusal = computed(() => (failure.value === loadFailure.value ? '' : failure.value))
const isOn = (key: Key) => (state.value as Record<Key, boolean> | null)?.[key] ?? false
// ui-kit#232: native Toggle retains a click's checked state when an async save is refused.
// Keep the DOM on the confirmed value; a successful response updates modelValue normally.
function keepConfirmed(event: Event, key: Key) {
  const input = event.target
  if (input instanceof HTMLInputElement) input.checked = isOn(key)
}

// One switch says its own state («Patronymics on»); a count only reads well for several.
const summary = computed(() => {
  if (!state.value) return ''
  const [only, ...rest] = props.switches
  if (only && !rest.length) return `${only.label} ${isOn(only.key) ? 'on' : 'off'}`
  return `${props.switches.filter((item) => isOn(item.key)).length} of ${props.switches.length} ${props.unit} on`
})
</script>

<template>
  <Card>
    <CardHeader :title="title" />
    <CardContent>
      <p class="fam-switches__intro">{{ intro }}</p>
      <InlineNotice v-if="loadFailure && !open" tone="error" class="fam-switches__notice">
        {{ loadFailure }}
        <template #actions>
          <Button size="small" :disabled="loading" @click="retry">Retry</Button>
        </template>
      </InlineNotice>
      <!-- The popup can close while a save is on its way: a refusal still has to be seen. -->
      <InlineNotice v-if="refusal && !open" tone="error" class="fam-switches__notice">
        {{ refusal }}
      </InlineNotice>
      <div class="fam-switches__open">
        <Button @click="openPopup">
          <template #icon
            ><Icon><component :is="OptionsOutline" /></Icon></template
          >
          {{ canChange ? 'Edit' : 'Show' }} {{ what }}
        </Button>
        <span v-if="summary" class="fam-switches__count">{{ summary }}</span>
      </div>
    </CardContent></Card
  >

  <Modal
    :show="open"
    :title="title"
    size="medium"
    @update:show="(value: boolean) => !value && closePopup()"
  >
    <p v-if="!auth.canWrite" class="fam-switches__intro">
      Only owners and editors can change them.
    </p>
    <InlineNotice v-if="refusal" tone="error" class="fam-switches__notice">
      {{ refusal }}
    </InlineNotice>
    <InlineNotice v-if="loadFailure" tone="error" class="fam-switches__notice">
      {{ loadFailure }}
      <template #actions>
        <Button size="small" :disabled="loading" @click="retry">Retry</Button>
      </template>
    </InlineNotice>
    <Loading v-else-if="!state" :label="`Loading the ${what}…`" />
    <template v-else>
      <FormStack class="fam-switches__list">
        <ToggleField
          v-for="item in switches"
          :key="item.key"
          :model-value="isOn(item.key)"
          :label="item.label"
          :on-description="item.on"
          :off-description="item.off"
          :disabled="!canChange || saving !== null || (!!item.needs && !isOn(item.needs))"
          @update:model-value="toggle(item.key, $event)"
          @change="keepConfirmed($event, item.key)"
        />
      </FormStack>
    </template>
    <template #footer>
      <ModalFooter>
        <Button @click="closePopup">Close</Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-switches__intro {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
.fam-switches__notice {
  margin-top: 12px;
}
.fam-switches__open {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-top: 14px;
}
.fam-switches__count {
  color: var(--color-text-muted);
  font-size: 13px;
}
.fam-switches__list {
  margin-top: 14px;
}
</style>
