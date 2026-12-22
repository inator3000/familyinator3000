<script setup lang="ts">
import {
  Button,
  Icon,
  icons,
  TextInput,
  Field,
  ComboBox,
  SegmentedPicker,
  requestFailureMessage,
} from '@inator3000/ui-kit/v2'
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../api/client'
import type { Repository } from '../api/contracts'
import RepositoryDialog from './RepositoryDialog.vue'
import { problemAt, type RepositoryChoice } from '../lib/sources'

/**
 * Where a source is kept: nowhere, an archive already in the workspace, or a new one
 * made with the source (``repository_id`` or ``repository`` in the source's body).
 */
const props = withDefaults(
  defineProps<{
    modelValue: RepositoryChoice
    /** Messages keyed like the source's body: `repository_id`, `repository.name`, … */
    problems?: Record<string, string>
    disabled?: boolean
  }>(),
  { problems: () => ({}), disabled: false },
)
const emit = defineEmits<{
  'update:modelValue': [value: RepositoryChoice]
  /** A repository was corrected or deleted: it is so for all its sources. */
  changed: []
}>()

type Mode = RepositoryChoice['mode']
const MODES: { value: Mode; label: string }[] = [
  { value: 'none', label: 'None' },
  { value: 'existing', label: 'Existing' },
  { value: 'new', label: 'New repository' },
]

const repositories = ref<Repository[]>([])
const loading = ref(false)
const loadFailure = ref('')

onMounted(async () => {
  loading.value = true
  try {
    repositories.value = (await api.repositories()).items
  } catch (error) {
    loadFailure.value = requestFailureMessage(error, 'Repositories could not be loaded')
  } finally {
    loading.value = false
  }
})

const options = computed(() =>
  repositories.value.map((item) => ({
    value: item.id,
    label: item.short_name ? `${item.name} · ${item.short_name}` : item.name,
  })),
)

// Two inputs can change before the parent's value comes back (autofill): build on the
// last value sent, not on the prop.
let latest = props.modelValue
watch(
  () => props.modelValue,
  (value) => (latest = value),
)
// Switching back keeps what was typed or picked in the other mode.
let lastId = props.modelValue.mode === 'existing' ? props.modelValue.id : ''
let lastNew = props.modelValue.mode === 'new' ? props.modelValue : null

function send(value: RepositoryChoice) {
  latest = value
  emit('update:modelValue', value)
}

function setMode(mode: Mode) {
  const current = latest
  if (mode === current.mode) return
  if (current.mode === 'existing') lastId = current.id
  if (current.mode === 'new') lastNew = current
  if (mode === 'none') send({ mode: 'none' })
  else if (mode === 'existing') send({ mode: 'existing', id: lastId })
  else send(lastNew ?? { mode: 'new', name: '', short_name: '' })
}

function pick(id: string | number | (string | number)[] | null) {
  if (Array.isArray(id)) return
  send({ mode: 'existing', id: id ? String(id) : '' })
}

function setNew(field: 'name' | 'short_name', value: string) {
  if (latest.mode !== 'new') return
  send({ ...latest, [field]: value })
}

// The one picked, corrected or deleted in its own dialog.
const editing = ref(false)
const picked = computed(() => {
  const id = props.modelValue.mode === 'existing' ? props.modelValue.id : ''
  return id ? (repositories.value.find((item) => item.id === id) ?? null) : null
})
function saved(repository: Repository) {
  repositories.value = repositories.value
    .map((item) => (item.id === repository.id ? repository : item))
    .sort((one, other) => one.name.localeCompare(other.name))
  emit('changed')
}
function deleted(id: string) {
  repositories.value = repositories.value.filter((item) => item.id !== id)
  if (lastId === id) lastId = ''
  send({ mode: 'none' })
  emit('changed')
}

const pickError = computed(() => problemAt(props.problems, 'repository_id'))
</script>

<template>
  <Field group label="Repository" optional hint="the archive or library that keeps it">
    <SegmentedPicker
      :model-value="modelValue.mode"
      :options="MODES"
      aria-label="Repository"
      size="small"
      fit="content"
      :disabled="disabled"
      @update:model-value="setMode"
    />
    <template v-if="modelValue.mode === 'existing'">
      <div class="fam-repo__pick">
        <ComboBox
          class="fam-repo__box"
          :model-value="modelValue.id || null"
          :options="options"
          :loading="loading"
          :disabled="disabled"
          filterable
          placeholder="Choose a repository"
          aria-label="Choose a repository"
          @update:model-value="pick"
        />
        <Button
          v-if="picked"
          variant="quiet"
          icon-only
          aria-label="Edit repository"
          title="Edit repository"
          :disabled="disabled"
          @click="editing = true"
          ><template #icon
            ><Icon aria-hidden="true"><component :is="icons.edit" /></Icon></template
          ></Button
        >
      </div>
      <p v-if="loadFailure" class="fam-repo__error" role="alert">{{ loadFailure }}</p>
      <p v-else-if="pickError" class="fam-repo__error" role="alert">{{ pickError }}</p>
      <p v-else-if="!loading && !repositories.length" class="fam-repo__muted">
        No repositories yet: add a new one.
      </p>
    </template>
    <div v-else-if="modelValue.mode === 'new'" class="fam-repo__new">
      <Field label="Name" :error="problemAt(problems, 'repository.name')">
        <TextInput
          :model-value="modelValue.name"
          :disabled="disabled"
          placeholder="State Archive of Poltava Oblast"
          maxlength="300"
          aria-label="Repository name"
          @update:model-value="(value: string) => setNew('name', value)"
        />
      </Field>
      <Field label="Short name" optional :error="problemAt(problems, 'repository.short_name')">
        <TextInput
          :model-value="modelValue.short_name"
          :disabled="disabled"
          placeholder="DAPO"
          maxlength="50"
          aria-label="Repository short name"
          @update:model-value="(value: string) => setNew('short_name', value)"
        />
      </Field>
    </div>
    <RepositoryDialog
      v-if="picked"
      v-model:show="editing"
      :repository="picked"
      @saved="saved"
      @newer="saved"
      @deleted="deleted"
    />
  </Field>
</template>

<style scoped>
/* Short name's column fits «Short name optional» and the kit's «50 / 50» counter on one
   caption line, so Name and Short name share a top. */
.fam-repo__new {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(12.5rem, 1fr);
  align-items: start;
  gap: 12px;
}
@media (max-width: 480px) {
  .fam-repo__new {
    grid-template-columns: minmax(0, 1fr);
  }
}
.fam-repo__pick {
  display: flex;
  align-items: center;
  gap: 6px;
}
.fam-repo__box {
  flex: 1 1 auto;
  min-width: 0;
}
.fam-repo__muted {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-repo__error {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-danger);
}
</style>
