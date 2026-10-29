<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { NIcon, NPopover } from 'naive-ui'
import { ChevronDownOutline } from '@vicons/ionicons5'
import { Eyebrow, InteractiveRow, SearchInput } from '@inator/ui-kit'
import { api } from '../api/client'
import type { PersonSummary } from '../api/contracts'
import Portrait from './Portrait.vue'

const props = defineProps<{
  /** The person in the middle of the tree. */
  focus: { id: string; name: string; short: string; portrait_url?: string | null } | null
  compact?: boolean
  /** Whether the tree draws this person now: then a pick finds them on it. */
  drawn?: (personId: string) => boolean
}>()
const emit = defineEmits<{
  /** A person the tree draws: select and show them where they are. */
  find: [personId: string]
  /** A person the tree does not draw: the tree refocuses on them. */
  pick: [personId: string]
}>()
const onView = (id: string) => props.drawn?.(id) ?? false
/** "1950–2019", and "not on this view" for someone a pick refocuses on. */
const subline = (item: PersonSummary) =>
  [item.lifespan, !props.drawn || onView(item.id) ? '' : 'not on this view']
    .filter(Boolean)
    .join(' · ')

const open = ref(false)
const query = ref('')
const items = ref<PersonSummary[]>([])
const heading = ref('Recently edited')
let timer: ReturnType<typeof setTimeout> | undefined
let generation = 0

async function load() {
  const text = query.value.trim()
  const mine = ++generation
  try {
    const page = await api.people(text ? { q: text, limit: 8 } : { sort: 'updated', limit: 6 })
    if (mine !== generation) return
    items.value = page.items
    heading.value = text
      ? page.items.length
        ? 'People'
        : 'Nobody by that name'
      : 'Recently edited'
  } catch {
    if (mine === generation) items.value = []
  }
}

watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(load, 200)
})
watch(open, async (value) => {
  if (!value) return
  query.value = ''
  void load()
  await nextTick()
  document.querySelector<HTMLInputElement>('.fam-picker__search input')?.focus()
})

function pick(id: string) {
  open.value = false
  if (onView(id)) emit('find', id)
  else if (id !== props.focus?.id) emit('pick', id)
}
</script>

<template>
  <n-popover v-model:show="open" trigger="click" placement="bottom-start" :show-arrow="false" raw>
    <template #trigger>
      <button
        type="button"
        class="fam-picker inator-glass"
        :aria-label="focus ? `Focus: ${focus.name}. Find on tree` : 'Find on tree'"
      >
        <Portrait v-if="focus" :id="focus.id" :url="focus.portrait_url" :size="20" />
        <span class="fam-picker__name">{{
          focus ? (compact ? focus.short : focus.name) : 'Choose'
        }}</span>
        <n-icon aria-hidden="true" v-if="!compact" :component="ChevronDownOutline" size="14" />
      </button>
    </template>
    <div class="fam-picker__panel">
      <SearchInput
        v-model="query"
        class="fam-picker__search"
        placeholder="Search any script"
        aria-label="Find on tree"
      />
      <Eyebrow class="fam-picker__heading">{{ heading }}</Eyebrow>
      <div class="fam-picker__list">
        <InteractiveRow
          v-for="(item, index) in items"
          :key="item.id"
          :last="index === items.length - 1"
          @activate="pick(item.id)"
        >
          <template #leading
            ><Portrait :id="item.id" :url="item.portrait_url" :size="26" /></template
          >
          <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
          <span class="fam-row-sub fam-ellipsis">{{ subline(item) }}</span>
        </InteractiveRow>
      </div>
    </div>
  </n-popover>
</template>

<style scoped>
.fam-picker {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  max-width: 220px;
  height: 36px;
  padding: 0 10px 0 8px;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  color: var(--color-text-strong);
  border-radius: var(--inator-page-card-radius);
  cursor: pointer;
}
.fam-picker__name {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-picker__panel {
  width: min(340px, calc(100vw - 24px));
  padding: 10px;
  background: var(--color-surface-1);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.5);
}
.fam-picker__heading {
  margin: 10px 4px 4px;
}
.fam-picker__list {
  max-height: 320px;
  overflow-y: auto;
}
</style>
