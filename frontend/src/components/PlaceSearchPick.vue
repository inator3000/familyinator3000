<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { NIcon } from 'naive-ui'
import { FormField, InteractiveRow, SearchInput, useRequestGate } from '@inator/ui-kit'
import { api } from '../api/client'
import type { PlaceSummary } from '../api/contracts'
import { placeJurisdiction, placeTypeIcon, placeTypeLabel } from '../lib/places'

/**
 * Search the archive's places (any name of any era, any script) and pick one. The first
 * places by name show until something is typed; ``exclude`` keeps ids out (the place
 * itself).
 */
const props = withDefaults(
  defineProps<{
    label: string
    /** The search input's accessible name. */
    searchLabel?: string
    exclude?: string[]
    disabled?: boolean
    error?: string
    hint?: string
  }>(),
  { searchLabel: 'Search places', exclude: () => [], disabled: false, error: '', hint: '' },
)
const emit = defineEmits<{ pick: [place: PlaceSummary] }>()

const query = ref('')
const found = ref<PlaceSummary[]>([])
const searched = ref(false)
const gate = useRequestGate({ abortable: true })

const results = computed(() => found.value.filter((item) => !props.exclude.includes(item.id)))

async function search(text: string) {
  const request = gate.start()
  try {
    // One more than shown, so excluding the place itself still leaves a full list.
    const page = await api.places(
      { q: text || undefined, limit: 8 + props.exclude.length },
      { signal: request.signal },
    )
    if (!request.isCurrent()) return
    found.value = page.items
    searched.value = Boolean(text)
  } catch {
    if (request.isCurrent()) found.value = []
  }
}

let timer: ReturnType<typeof setTimeout> | undefined
watch(query, (text) => {
  clearTimeout(timer)
  gate.invalidate()
  timer = setTimeout(() => void search(text.trim()), 200)
})
onMounted(() => void search(''))

function sub(place: PlaceSummary): string {
  const also = place.other_names.length ? `also ${place.other_names.join(', ')}` : ''
  return [placeJurisdiction(place), also].filter(Boolean).join(' · ')
}
</script>

<template>
  <FormField surface group :label="label" :hint="hint" :error="error">
    <SearchInput
      v-model="query"
      placeholder="Any name, any era: Poltava, Полтава"
      :aria-label="searchLabel"
      :disabled="disabled"
    />
    <div v-if="results.length" class="fam-place-pick__results">
      <InteractiveRow
        v-for="(item, index) in results.slice(0, 8)"
        :key="item.id"
        :last="index === Math.min(results.length, 8) - 1"
        :disabled="disabled"
        :aria-label="`${item.full_name}, ${placeTypeLabel(item.type)}`"
        @activate="emit('pick', item)"
      >
        <template #leading>
          <n-icon
            class="fam-place-pick__icon"
            :component="placeTypeIcon(item.type)"
            size="16"
            aria-hidden="true"
          />
        </template>
        <span class="fam-row-title">{{ item.name }}</span>
        <span v-if="sub(item)" class="fam-row-sub fam-ellipsis">{{ sub(item) }}</span>
      </InteractiveRow>
    </div>
    <p v-else-if="searched && query.trim()" class="fam-place-pick__muted">No place matches.</p>
  </FormField>
</template>

<style scoped>
.fam-place-pick__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-place-pick__icon {
  color: var(--color-brand);
}
.fam-place-pick__muted {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
</style>
