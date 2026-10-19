<script setup lang="ts">
import { computed } from 'vue'
import { NInput } from 'naive-ui'
import { FormField, FormSelect, type FormSelectValue } from '@inator/ui-kit'
import type { CitationDraft } from '../lib/citations'
import { CITATION_QUALITIES, type CitationQuality, problemsUnder } from '../lib/sources'
import SourceFields from './SourceFields.vue'

/**
 * One citation's own fields: page, quality, the text of the record and a note — with the
 * new source's fields first when the citation makes one. Shared by the whole-list editor
 * and the family editor's evidence form.
 */
const props = defineProps<{
  /** Messages by path inside the citation (`page`, `source.title`, …). */
  problems?: Record<string, string>
  disabled?: boolean
}>()
const draft = defineModel<CitationDraft>({ required: true })

const NOT_ASSESSED = 'not_assessed'
const qualityOptions = [
  ...CITATION_QUALITIES.map((item) => ({ label: item.label, value: item.value })),
  { label: 'Not assessed', value: NOT_ASSESSED },
]
const quality = computed<FormSelectValue>(() => draft.value.quality ?? NOT_ASSESSED)
const qualityHint = computed(
  () =>
    CITATION_QUALITIES.find((item) => item.value === draft.value.quality)?.hint ??
    'How far the record can be trusted: not assessed yet',
)

function setQuality(value: FormSelectValue) {
  draft.value.quality = value === NOT_ASSESSED ? null : (value as CitationQuality)
}

const ownSource = computed(() => problemsUnder(props.problems ?? {}, 'source'))
const at = (path: string) => props.problems?.[path] ?? ''
</script>

<template>
  <div v-if="draft.source.mode === 'new'" class="fam-cite-fields__source">
    <SourceFields v-model="draft.source.draft" compact :problems="ownSource" :disabled="disabled" />
  </div>
  <div class="fam-cite-fields__grid">
    <FormField surface label="Page" optional :error="at('page')">
      <n-input
        v-model:value="draft.page"
        placeholder="ark. 45, p. 2"
        maxlength="500"
        :disabled="disabled"
        :input-props="{ 'aria-label': 'Page' }"
      />
    </FormField>
    <FormField surface group label="Quality" :error="at('quality')">
      <FormSelect
        :value="quality"
        :options="qualityOptions"
        :disabled="disabled"
        aria-label="Quality"
        @update:value="setQuality"
      />
    </FormField>
  </div>
  <p class="fam-cite-fields__hint">{{ qualityHint }}</p>
  <FormField surface label="Text of the record" optional :error="at('excerpt')">
    <n-input
      v-model:value="draft.excerpt"
      type="textarea"
      placeholder="What the record says, as written"
      :autosize="{ minRows: 2, maxRows: 10 }"
      maxlength="20000"
      :disabled="disabled"
      :input-props="{ 'aria-label': 'Text of the record' }"
    />
  </FormField>
  <FormField surface label="Note" optional :error="at('note')">
    <n-input
      v-model:value="draft.note"
      type="textarea"
      placeholder="What you make of it"
      :autosize="{ minRows: 1, maxRows: 6 }"
      maxlength="20000"
      :disabled="disabled"
      :input-props="{ 'aria-label': 'Citation note' }"
    />
  </FormField>
</template>

<style scoped>
.fam-cite-fields__source {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--color-divider);
}
.fam-cite-fields__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
}
.fam-cite-fields__hint {
  margin: -6px 0 0;
  font-size: 12px;
  color: var(--color-text-muted);
}
</style>
