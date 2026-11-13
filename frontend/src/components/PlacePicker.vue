<script setup lang="ts">
import {
  TextInput,
  Icon,
  Field,
  Select,
  Row,
  SearchInput,
  Button,
  useRequestGate,
  requestFailureMessage,
} from '@inator/ui-kit/v2'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { AddOutline } from '@vicons/ionicons5'
import { useAsyncAction } from '@inator/ui-kit'
import { api } from '../api/client'
import type { PlaceAt, PlaceRef, PlaceSummary, PlaceType } from '../api/contracts'
import { errorAt } from '../lib/errors'
import {
  PLACE_TYPES,
  placeProblems,
  placeThen,
  placeTypeIcon,
  placeTypeLabel,
  placeWithin,
} from '../lib/places'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

/**
 * Where a record happened: search the workspace's places by any name of any era, pick one,
 * clear it, or add a new one inline (name, type, the place it lies in) and pick that.
 */
const props = withDefaults(
  defineProps<{
    modelValue: PlaceRef | null
    label?: string
    hint?: string
    /** The record's saved place as of its date: "then: …" while that place stays picked. */
    at?: PlaceAt | null
    error?: string
    disabled?: boolean
    /** Offer "New place" (the inline form's own "inside" search does not). */
    creatable?: boolean
  }>(),
  { label: 'Place', hint: '', at: null, error: '', disabled: false, creatable: true },
)
const emit = defineEmits<{
  'update:modelValue': [place: PlaceRef | null]
  /** True while a new place is being saved: the form around waits for it. */
  pending: [pending: boolean]
  /** A search or a new place is typed in and not picked: the form around would lose it. */
  typing: [typing: boolean]
}>()

const lower = computed(() => props.label.toLowerCase())
const mode = ref<'search' | 'create' | null>(props.modelValue ? null : 'search')
watch(
  () => props.modelValue,
  (value) => {
    if (value && mode.value === 'search') mode.value = null
    if (!value && mode.value === null) mode.value = 'search'
  },
)

// -- search --------------------------------------------------------------------

const query = ref('')
const results = ref<PlaceSummary[]>([])
const searched = ref(false)
// A newer query (or a closed sheet) wins over answers still on their way.
const gate = useRequestGate({ abortable: true })

async function search(text: string) {
  const request = gate.start()
  try {
    const page = await api.places({ q: text, limit: 8 }, { signal: request.signal })
    if (!request.isCurrent()) return
    results.value = page.items
    searched.value = true
  } catch {
    if (request.isCurrent()) results.value = []
  }
}

let timer: ReturnType<typeof setTimeout> | undefined
watch(query, (text) => {
  clearTimeout(timer)
  gate.invalidate()
  searched.value = false
  if (!text.trim()) {
    results.value = []
    return
  }
  timer = setTimeout(() => void search(text.trim()), 200)
})

function otherNames(item: PlaceSummary): string {
  const names = item.other_names.filter((name) => name !== item.name)
  return names.length ? `also ${names.join(', ')}` : ''
}

function pick(item: PlaceRef) {
  emit('update:modelValue', {
    id: item.id,
    type: item.type,
    name: item.name,
    full_name: item.full_name,
  })
  mode.value = null
  query.value = ''
}
function clear() {
  emit('update:modelValue', null)
  mode.value = 'search'
}
function change() {
  query.value = ''
  mode.value = 'search'
}

const then = computed(() => placeThen(props.modelValue, props.at))

// -- new place -------------------------------------------------------------------

const newName = ref('')
const newType = ref<PlaceType>('settlement')
const parent = ref<PlaceRef | null>(null)
const problems = ref<Record<string, string>>({})
const failure = ref('')

function startCreate() {
  newName.value = query.value.trim()
  newType.value = 'settlement'
  parent.value = null
  problems.value = {}
  failure.value = ''
  mode.value = 'create'
}
function cancelCreate() {
  mode.value = props.modelValue ? null : 'search'
}

const typeOptions = PLACE_TYPES.map((type) => ({ value: type.value, label: type.label }))

// Gone with the component: an answer for a closed or reopened sheet picks nothing.
const createGate = useRequestGate()
const { pending: creating, run: create } = useAsyncAction(async () => {
  // The button and Enter in the name field share this gate.
  if (archive.active) return
  problems.value = {}
  failure.value = ''
  const name = newName.value.trim()
  if (!name) {
    problems.value = { 'names.0.name': 'Name the place' }
    return
  }
  const request = createGate.start()
  try {
    const place = await api.createPlace({
      type: newType.value,
      names: [{ name }],
      parents: parent.value ? [{ parent_id: parent.value.id }] : [],
    })
    if (!request.isCurrent()) return
    pick(place)
  } catch (error) {
    if (!request.isCurrent()) return
    problems.value = placeProblems(error)
    const placed = ['names', 'type', 'parents'].some((part) => errorAt(problems.value, part))
    if (!placed) failure.value = requestFailureMessage(error, 'The place could not be added')
  }
})
watch(creating, (value) => emit('pending', value))

const typing = computed(() =>
  mode.value === 'create'
    ? !!newName.value.trim() || !!parent.value
    : mode.value === 'search' && !!query.value.trim(),
)
watch(typing, (value) => emit('typing', value))
// Gone with the fields around it: what it held is gone too.
onBeforeUnmount(() => emit('typing', false))

const busy = computed(() => props.disabled || creating.value)
</script>

<template>
  <Field group :label="label" optional :hint="hint" :error="error">
    <div v-if="modelValue && mode !== 'search'" class="fam-place-pick__picked">
      <Icon class="fam-place-pick__icon" :size="16" :aria-label="placeTypeLabel(modelValue.type)"
        ><component :is="placeTypeIcon(modelValue.type)" /></Icon
      >
      <span class="fam-place-pick__text">
        <span class="fam-row-title fam-place-pick__name">{{ modelValue.name }}</span>
        <span v-if="placeWithin(modelValue)" class="fam-row-sub fam-place-pick__wrap">{{
          placeWithin(modelValue)
        }}</span>
        <span v-if="then" class="fam-row-sub fam-place-pick__wrap">then: {{ then }}</span>
      </span>
      <span v-if="mode === null" class="fam-place-pick__actions">
        <Button
          variant="soft"
          size="small"
          :disabled="busy"
          :aria-label="`Change ${lower}`"
          @click="change"
          >Change</Button
        >
        <Button size="small" variant="quiet" :disabled="busy" @click="clear">Clear</Button>
      </span>
    </div>

    <template v-if="mode === 'search'">
      <!-- Enter in the search box is not the sheet's Save. -->
      <div @keydown.enter.prevent>
        <SearchInput
          v-model="query"
          placeholder="Any name, any era: Lubny, Сорочинці"
          :aria-label="`Search ${lower}`"
          :disabled="busy"
        />
      </div>
      <div v-if="results.length" class="fam-place-pick__results">
        <Row v-for="item in results" :key="item.id" :disabled="busy" @activate="pick(item)">
          <template #leading>
            <Icon class="fam-place-pick__icon" :size="16" :aria-label="placeTypeLabel(item.type)"
              ><component :is="placeTypeIcon(item.type)" /></Icon
            >
          </template>
          <span class="fam-row-title fam-place-pick__name">{{ item.name }}</span>
          <span v-if="placeWithin(item)" class="fam-row-sub fam-ellipsis">{{
            placeWithin(item)
          }}</span>
          <span v-if="otherNames(item)" class="fam-row-sub fam-place-pick__dim fam-ellipsis">{{
            otherNames(item)
          }}</span>
        </Row>
      </div>
      <p v-else-if="searched && query.trim()" class="fam-place-pick__muted">
        No place by that name yet{{ creatable ? '; add it as a new one.' : '.' }}
      </p>
      <div v-if="creatable || modelValue" class="fam-place-pick__row">
        <Button
          variant="soft"
          v-if="creatable"
          size="small"
          :disabled="archive.active || busy"
          @click="startCreate"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="AddOutline" /></Icon></template
          >New place
        </Button>
        <Button v-if="modelValue" size="small" variant="quiet" :disabled="busy" @click="mode = null"
          >Keep {{ modelValue.name }}</Button
        >
      </div>
    </template>

    <div v-else-if="mode === 'create'" class="fam-place-pick__new">
      <Field label="Name" :error="errorAt(problems, 'names')">
        <TextInput
          v-model="newName"
          :disabled="busy"
          placeholder="Lubny"
          maxlength="300"
          aria-label="New place name"
          @keydown.enter.prevent="create"
        />
      </Field>
      <Field label="Type" :error="errorAt(problems, 'type')">
        <Select
          :model-value="newType"
          :options="typeOptions"
          :disabled="busy"
          aria-label="New place type"
          @update:model-value="(value) => (newType = (value ?? 'settlement') as PlaceType)"
        />
      </Field>
      <PlacePicker
        v-model="parent"
        label="Inside which place"
        hint="the district, region or country it lies in"
        :creatable="false"
        :disabled="busy"
        :error="errorAt(problems, 'parents')"
      />
      <p v-if="failure" class="fam-place-pick__error" role="alert">{{ failure }}</p>
      <div class="fam-place-pick__row">
        <Button
          variant="soft"
          size="small"
          :loading="creating"
          :disabled="archive.active"
          @click="create"
          >Add place</Button
        >
        <Button size="small" variant="quiet" :disabled="busy" @click="cancelCreate">Cancel</Button>
      </div>
    </div>
  </Field>
</template>

<style scoped>
.fam-place-pick__picked {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}
.fam-place-pick__icon {
  flex: 0 0 auto;
  margin-top: 1px;
  color: var(--color-text-muted);
}
.fam-place-pick__text {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
}
.fam-place-pick__name,
.fam-place-pick__wrap {
  overflow-wrap: anywhere;
}
.fam-place-pick__actions {
  display: inline-flex;
  flex: 0 0 auto;
  gap: 4px;
}
.fam-place-pick__results {
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-place-pick__dim {
  color: var(--color-text-dim);
}
.fam-place-pick__muted {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-place-pick__error {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-danger);
}
.fam-place-pick__row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.fam-place-pick__new {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
}
</style>
