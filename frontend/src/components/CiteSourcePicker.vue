<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { NIcon } from 'naive-ui'
import { AddOutline } from '@vicons/ionicons5'
import { FormField, InteractiveRow, SearchInput, SoftButton, useRequestGate } from '@inator/ui-kit'
import { api } from '../api/client'
import type { SourceSummary } from '../api/contracts'
import { type CitedSource, sourceWhere } from '../lib/citations'
import { emptySourceDraft } from '../lib/sources'
import SourceBadge from './SourceBadge.vue'

/**
 * "Cite a source": the sources cited last until something is typed, then the archive's
 * search (title, author, call number, archive); or a new source made with the citation.
 */
defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{ pick: [source: CitedSource]; cancel: [] }>()

const query = ref('')
const results = ref<SourceSummary[]>([])
const searched = ref(false)
const gate = useRequestGate({ abortable: true })

async function search(text: string) {
  const request = gate.start()
  try {
    const page = await api.sources(
      text ? { q: text, limit: 8 } : { sort: 'recently_cited', limit: 5 },
      { signal: request.signal },
    )
    if (!request.isCurrent()) return
    results.value = page.items
    searched.value = Boolean(text)
  } catch {
    if (request.isCurrent()) results.value = []
  }
}

let timer: ReturnType<typeof setTimeout> | undefined
watch(query, (text) => {
  clearTimeout(timer)
  gate.invalidate()
  timer = setTimeout(() => void search(text.trim()), 200)
})
onMounted(() => void search(''))

function pick(source: SourceSummary) {
  emit('pick', { mode: 'existing', ref: source })
}
function create() {
  emit('pick', { mode: 'new', draft: { ...emptySourceDraft(), title: query.value.trim() } })
}
</script>

<template>
  <FormField surface group label="Cite a source" class="fam-cite-pick">
    <SearchInput
      v-model="query"
      placeholder="Title, author, call number, archive"
      aria-label="Search sources"
      :disabled="disabled"
    />
    <p v-if="!query.trim() && results.length" class="fam-cite-pick__muted">Cited lately</p>
    <div v-if="results.length" class="fam-cite-pick__results">
      <InteractiveRow
        v-for="(item, index) in results"
        :key="item.id"
        :last="index === results.length - 1"
        :disabled="disabled"
        @activate="pick(item)"
      >
        <template #leading><SourceBadge :label="item.label" /></template>
        <span class="fam-row-title fam-cite-pick__title">{{ item.title }}</span>
        <span v-if="sourceWhere(item)" class="fam-row-sub fam-ellipsis">{{
          sourceWhere(item)
        }}</span>
      </InteractiveRow>
    </div>
    <p v-else-if="searched && query.trim()" class="fam-cite-pick__muted">
      No source matches; add it as a new one.
    </p>
    <div class="fam-cite-pick__actions">
      <SoftButton size="small" :disabled="disabled" @click="create">
        <template #icon><n-icon aria-hidden="true" :component="AddOutline" /></template>New source
      </SoftButton>
      <SoftButton size="small" variant="quiet" :disabled="disabled" @click="emit('cancel')"
        >Cancel</SoftButton
      >
    </div>
  </FormField>
</template>

<style scoped>
.fam-cite-pick__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-cite-pick__title {
  display: -webkit-box;
  overflow: hidden;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}
.fam-cite-pick__muted {
  margin: 8px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-cite-pick__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
</style>
