<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NInput } from 'naive-ui'
import { FormField, FormSelect, SegmentedPicker } from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type { Repository } from '../api/contracts'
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
const emit = defineEmits<{ 'update:modelValue': [value: RepositoryChoice] }>()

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

function pick(id: string | number | null) {
  send({ mode: 'existing', id: id ? String(id) : '' })
}

function setNew(field: 'name' | 'short_name', value: string) {
  if (latest.mode !== 'new') return
  send({ ...latest, [field]: value })
}

const pickError = computed(() => problemAt(props.problems, 'repository_id'))
</script>

<template>
  <FormField surface group label="Repository" optional hint="the archive or library that keeps it">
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
      <FormSelect
        :value="modelValue.id || null"
        :options="options"
        :loading="loading"
        :disabled="disabled"
        filterable
        placeholder="Choose a repository"
        aria-label="Choose a repository"
        @update:value="pick"
      />
      <p v-if="loadFailure" class="fam-repo__error" role="alert">{{ loadFailure }}</p>
      <p v-else-if="pickError" class="fam-repo__error" role="alert">{{ pickError }}</p>
      <p v-else-if="!loading && !repositories.length" class="fam-repo__muted">
        No repositories yet: add a new one.
      </p>
    </template>
    <div v-else-if="modelValue.mode === 'new'" class="fam-repo__new">
      <FormField surface label="Name" :error="problemAt(problems, 'repository.name')">
        <n-input
          :value="modelValue.name"
          :disabled="disabled"
          placeholder="State Archive of Poltava Oblast"
          maxlength="300"
          :input-props="{ 'aria-label': 'Repository name' }"
          @update:value="(value: string) => setNew('name', value)"
        />
      </FormField>
      <FormField
        surface
        label="Short name"
        optional
        :error="problemAt(problems, 'repository.short_name')"
      >
        <n-input
          :value="modelValue.short_name"
          :disabled="disabled"
          placeholder="DAPO"
          maxlength="50"
          :input-props="{ 'aria-label': 'Repository short name' }"
          @update:value="(value: string) => setNew('short_name', value)"
        />
      </FormField>
    </div>
  </FormField>
</template>

<style scoped>
.fam-repo__new {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: 12px;
}
@media (max-width: 480px) {
  .fam-repo__new {
    grid-template-columns: minmax(0, 1fr);
  }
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
