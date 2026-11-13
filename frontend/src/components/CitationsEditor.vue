<script setup lang="ts">
import { Icon, Button } from '@inator/ui-kit/v2'
import { ref, watch } from 'vue'
import { AddOutline } from '@vicons/ionicons5'
import {
  type CitationDraft,
  type CitationProblems,
  type CitedSource,
  citationSummary,
  newCitationDraft,
} from '../lib/citations'
import CitationFields from './CitationFields.vue'
import CitationRow from './CitationRow.vue'
import CiteSourcePicker from './CiteSourcePicker.vue'

/**
 * A fact's whole citation list, saved with the sheet around it: rows in order, each opens
 * its page, quality, text and note; "Cite a source" adds one (existing or new). Build the
 * request with `citationItems`, and send it only when `citationsChanged`.
 */
const props = defineProps<{
  /** Messages by draft key (see `citationProblems`). */
  problems?: CitationProblems
  disabled?: boolean
  /** The add button's words ("Cite a source"). */
  addLabel?: string
}>()
const drafts = defineModel<CitationDraft[]>({ required: true })

const expanded = ref(new Set<number>())
const picking = ref(false)

function toggle(key: number) {
  const next = new Set(expanded.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  expanded.value = next
}

function add(source: CitedSource) {
  const draft = newCitationDraft(source)
  drafts.value = [...drafts.value, draft]
  expanded.value = new Set([...expanded.value, draft.key])
  picking.value = false
}

function remove(key: number) {
  drafts.value = drafts.value.filter((draft) => draft.key !== key)
}

function update(next: CitationDraft) {
  drafts.value = drafts.value.map((draft) => (draft.key === next.key ? next : draft))
}

// A field's message from the server opens its row, so the message is seen.
watch(
  () => props.problems,
  (problems) => {
    const keys = Object.entries(problems ?? {})
      .filter(([, own]) => Object.keys(own).some((path) => path !== ''))
      .map(([key]) => Number(key))
    if (keys.length) expanded.value = new Set([...expanded.value, ...keys])
  },
)

const rowError = (key: number) => props.problems?.[key]?.[''] ?? ''
</script>

<template>
  <div class="fam-cites">
    <ol v-if="drafts.length" class="fam-cites__list">
      <li v-for="draft in drafts" :key="draft.key">
        <CitationRow
          v-bind="citationSummary(draft)"
          expandable
          :expanded="expanded.has(draft.key)"
          :disabled="disabled"
          :error="rowError(draft.key)"
          @toggle="toggle(draft.key)"
          @remove="remove(draft.key)"
        >
          <CitationFields
            :model-value="draft"
            :problems="problems?.[draft.key]"
            :disabled="disabled"
            @update:model-value="update"
          />
        </CitationRow>
      </li>
    </ol>
    <CiteSourcePicker v-if="picking" :disabled="disabled" @pick="add" @cancel="picking = false" />
    <div v-else>
      <Button variant="soft" size="small" :disabled="disabled" @click="picking = true">
        <template #icon
          ><Icon aria-hidden="true"><component :is="AddOutline" /></Icon></template
        >
        {{ addLabel ?? 'Cite a source' }}
      </Button>
    </div>
  </div>
</template>

<style scoped>
.fam-cites {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}
.fam-cites__list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}
</style>
