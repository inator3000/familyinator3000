<script setup lang="ts">
import { Icon, Button } from '@inator/ui-kit/v2'
import { computed } from 'vue'
import { ChevronDownOutline, ChevronForwardOutline, CloseOutline } from '@vicons/ionicons5'
import SourceBadge from './SourceBadge.vue'

/**
 * One citation in a list: the source's badge ("S1"), its title and the page · quality,
 * Remove on the right. With `expandable` the row opens its fields (the default slot).
 */
const props = defineProps<{
  label: string
  title: string
  meta: string
  expandable?: boolean
  expanded?: boolean
  disabled?: boolean
  removing?: boolean
  error?: string
}>()
const emit = defineEmits<{ toggle: []; remove: [] }>()

const isNew = computed(() => props.label === 'New')
const name = computed(() => (isNew.value ? props.title : `${props.label} ${props.title}`))
</script>

<template>
  <div class="fam-cite" :class="{ 'fam-cite--open': expanded }">
    <div class="fam-cite__head">
      <component
        :is="expandable ? 'button' : 'div'"
        :type="expandable ? 'button' : undefined"
        class="fam-cite__main"
        :aria-expanded="expandable ? expanded : undefined"
        :aria-label="expandable ? `${expanded ? 'Close' : 'Edit'} the citation of ${name}` : undefined"
        @click="expandable && emit('toggle')"
      >
        <SourceBadge :label="label" :dashed="isNew" />
        <span class="fam-cite__copy">
          <span class="fam-cite__title">{{ title }}</span>
          <span v-if="meta" class="fam-row-sub fam-ellipsis">{{ meta }}</span>
        </span>
        <Icon aria-hidden="true" v-if="expandable" class="fam-cite__chevron" :size="14"
          ><component :is="expanded ? ChevronDownOutline : ChevronForwardOutline" /></Icon
        >
      </component>
      <Button
        size="small"
        variant="quiet"
        icon-only
        :disabled="disabled"
        :loading="removing"
        :aria-label="`Remove the citation of ${name}`"
        @click="emit('remove')"
      >
        <template #icon
          ><Icon aria-hidden="true"><component :is="CloseOutline" /></Icon></template
        >
      </Button>
    </div>
    <p v-if="error" class="fam-cite__error" role="alert">{{ error }}</p>
    <div v-if="expanded && $slots.default" class="fam-cite__body"><slot /></div>
  </div>
</template>

<style scoped>
/* Inside an edit form, like the kit's FormSection: an outline on the modal, no slab of its own. */
.fam-cite {
  border: 1px solid var(--color-border);
  border-radius: 10px;
  background: transparent;
}
.fam-cite__head {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0 6px 0 0;
  min-width: 0;
}
.fam-cite__main {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 9px 4px 9px 10px;
  font: inherit;
  color: inherit;
  text-align: left;
  background: transparent;
  border: 0;
  border-radius: 10px;
}
button.fam-cite__main {
  cursor: pointer;
}
button.fam-cite__main:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: -2px;
}
.fam-cite__copy {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
}
.fam-cite__title {
  display: -webkit-box;
  overflow: hidden;
  font-size: 13px;
  line-height: 1.35;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}
.fam-cite__chevron {
  flex: 0 0 auto;
  color: var(--color-text-muted);
}
.fam-cite__error {
  margin: 0;
  padding: 0 12px 10px;
  font-size: var(--inator-font-label);
  color: var(--color-error);
}
.fam-cite__body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 4px 12px 12px;
  border-top: 1px solid var(--color-divider);
  padding-top: 12px;
}
</style>
