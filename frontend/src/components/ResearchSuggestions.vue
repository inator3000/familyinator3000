<script setup lang="ts">
import { Row, SectionHeader, Button, Icon } from '@inator/ui-kit/v2'
import { SearchOutline } from '@vicons/ionicons5'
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
      <Row v-for="item in suggestions" :key="item.key" :interactive="false">
        <template v-if="!compact" #leading
          ><Icon aria-hidden="true" :size="18" class="fam-suggest__icon"
            ><component :is="SearchOutline" /></Icon
          ></template
        >
        <div class="fam-row-title">{{ item.title }}</div>
        <div class="fam-row-sub">{{ item.text }}</div>
        <template #trailing>
          <span class="fam-suggest__actions">
            <Button variant="soft" size="small" :disabled="locked" @click="emit('follow', item)">{{
              item.button
            }}</Button>
            <Button
              variant="soft"
              v-if="item.second"
              size="small"
              :disabled="locked"
              @click="emit('follow', { ...item, action: item.second.action })"
              >{{
                item.second.button
              }}</Button
            >
            <Button
              v-if="item.dismiss"
              size="small"
              variant="quiet"
              :disabled="locked"
              @click="emit('dismiss', item)"
              >{{
                item.dismiss
              }}</Button
            >
          </span>
        </template>
      </Row>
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
