<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { NSelect } from 'naive-ui'
import { useRequestGate } from '@inator/ui-kit'
import { api } from '../../api/client'

/**
 * The timeline's place filter: search places by any name of any era (GET /places?q=) and
 * pick one; the list then holds the events there and at the places inside it. A place named
 * by the address is looked up once for its name.
 */
const props = defineProps<{ modelValue: string | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: string | null] }>()

type Option = { value: string; label: string }
const options = ref<Option[]>([])
const searching = ref(false)
const search = useRequestGate()
const lookup = useRequestGate()
let timer: ReturnType<typeof setTimeout> | undefined

function keepSelected(next: Option[]): Option[] {
  const selected = options.value.find((option) => option.value === props.modelValue)
  return selected && !next.some((option) => option.value === selected.value)
    ? [selected, ...next]
    : next
}

async function find(text: string) {
  const request = search.start()
  searching.value = true
  try {
    const page = await api.places({ q: text || undefined, sort: 'people', limit: 12 })
    if (!request.isCurrent()) return
    options.value = keepSelected(
      page.items.map((place) => ({ value: place.id, label: place.full_name })),
    )
  } catch {
    // The field keeps its last answers; the list's own request reports failures.
  } finally {
    if (request.isCurrent()) searching.value = false
  }
}

function onSearch(text: string) {
  clearTimeout(timer)
  timer = setTimeout(() => void find(text.trim()), 200)
}

// The address can name a place this field has not listed yet: fetch its name.
watch(
  () => props.modelValue,
  async (id) => {
    if (!id || options.value.some((option) => option.value === id)) return
    const request = lookup.start()
    try {
      const place = await api.place(id)
      if (!request.isCurrent()) return
      options.value = [{ value: place.id, label: place.full_name }, ...options.value]
    } catch {
      // An unknown place reads as its id; the list says it was not found.
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => clearTimeout(timer))
</script>

<template>
  <n-select
    :value="modelValue"
    :options="options"
    :loading="searching"
    filterable
    remote
    clearable
    placeholder="Any place"
    :input-props="{ 'aria-label': 'Search places' }"
    @search="onSearch"
    @focus="options.length <= 1 && find('')"
    @update:value="(value: string | null) => emit('update:modelValue', value ?? null)"
  />
</template>
