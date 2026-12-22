<script setup lang="ts">
import { ref, toRef, watch } from 'vue'
import { ComboBox, useRequestGate } from '@inator3000/ui-kit/v2'
import { api } from '../../api/client'
import type { PlaceSummary } from '../../api/contracts'
import { useComboSearch } from '../../lib/comboSearch'

/**
 * The timeline's place filter: search places by any name of any era (GET /places?q=) and
 * pick one; the list then holds the events there and at the places inside it. A place named
 * by the address is looked up once for its name.
 */
const props = defineProps<{ modelValue: string | null }>()
const emit = defineEmits<{ 'update:modelValue': [value: string | null] }>()

// Nothing is asked until the field is opened.
const opened = ref(false)
const { query, options, loading, emptyText, keep } = useComboSearch({
  search: (q, signal) => api.places({ q, sort: 'people', limit: 12 }, { signal }),
  option: (place: PlaceSummary) => ({ value: place.id, label: place.full_name }),
  chosen: toRef(props, 'modelValue'),
  active: opened,
})
const lookup = useRequestGate()

function choose(value: string | string[] | null) {
  const id = Array.isArray(value) ? (value[0] ?? null) : value
  keep(options.value.find((option) => option.value === id))
  emit('update:modelValue', id)
}

// The address can name a place this field has not listed yet: fetch its name.
watch(
  () => props.modelValue,
  async (id) => {
    if (!id || options.value.some((option) => option.value === id)) return
    const request = lookup.start()
    try {
      const place = await api.place(id)
      if (request.isCurrent()) keep({ value: place.id, label: place.full_name })
    } catch {
      // An unknown place reads as its id; the list says it was not found.
    }
  },
  { immediate: true },
)
</script>

<template>
  <ComboBox
    :model-value="modelValue"
    :options="options"
    :loading="loading"
    :empty-text="emptyText"
    :filterable="false"
    clearable
    placeholder="Any place"
    aria-label="Search places"
    @focusin="opened = true"
    @search="(text) => (query = text)"
    @update:model-value="choose"
  />
</template>
