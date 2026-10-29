<script setup lang="ts">
import { NIcon } from 'naive-ui'
import { SearchOutline } from '@vicons/ionicons5'
import { InteractiveRow, SectionHeader, SoftButton } from '@inator/ui-kit'
import type { Suggestion } from '../lib/suggestions'

/** A person's Research suggestions, each with its action button: the person page's card and
 * the tree's panel in research mode. The page decides what each action opens. */
withDefaults(
  defineProps<{
    suggestions: Suggestion[]
    /** Phones: no leading icon. */
    compact?: boolean
    /** Read-only while an import or undo runs (Misaka 20484): its answers are off. */
    locked?: boolean
  }>(),
  { compact: false, locked: false },
)
const emit = defineEmits<{ follow: [suggestion: Suggestion]; dismiss: [suggestion: Suggestion] }>()
</script>

<template>
  <div class="fam-suggest">
    <SectionHeader
      class="fam-head-inline"
      title="Research suggestions"
      hint="next steps"
      size="sm"
    />
    <div class="fam-rows fam-suggest__rows">
      <!-- A row is no control of its own: Tab goes straight to its buttons (audit 2 C-P2-1). -->
      <InteractiveRow
        v-for="(item, index) in suggestions"
        :key="item.key"
        :interactive="false"
        :hoverable="false"
        :last="index === suggestions.length - 1"
      >
        <template v-if="!compact" #leading
          ><n-icon
            aria-hidden="true"
            :component="SearchOutline"
            size="18"
            class="fam-suggest__icon"
          /></template
        >
        <div class="fam-row-title">{{ item.title }}</div>
        <div class="fam-row-sub">{{ item.text }}</div>
        <template #trailing>
          <span class="fam-suggest__actions">
            <SoftButton size="tiny" :disabled="locked" @click="emit('follow', item)">{{
              item.button
            }}</SoftButton>
            <SoftButton
              v-if="item.second"
              size="tiny"
              :disabled="locked"
              @click="emit('follow', { ...item, action: item.second.action })"
              >{{
                item.second.button
              }}</SoftButton
            >
            <SoftButton
              v-if="item.dismiss"
              size="tiny"
              variant="quiet"
              :disabled="locked"
              @click="emit('dismiss', item)"
              >{{
                item.dismiss
              }}</SoftButton
            >
          </span>
        </template>
      </InteractiveRow>
    </div>
  </div>
</template>

<style scoped>
.fam-suggest__rows {
  margin: 6px -6px 0;
}
/* A second answer ("Not a duplicate", "Male" under "Female") stands under the first: side by
   side they would squeeze the text in the tree's panel. */
.fam-suggest__actions {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 2px;
}
.fam-suggest__icon {
  color: var(--color-text-muted);
}
</style>
