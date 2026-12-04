<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
import { ChevronDownOutline } from '@vicons/ionicons5'
import { Icon, Row, SearchInput, Eyebrow, useAnchoredPopover } from '@inator/ui-kit/v2'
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
const root = useTemplateRef<HTMLElement>('root')
const trigger = useTemplateRef<HTMLButtonElement>('trigger')
const panel = useTemplateRef<HTMLElement>('panel')
// The kit's anchored popover on the top layer, under the button's start; a press outside closes it.
const anchored = useAnchoredPopover({
  anchor: () => trigger.value,
  popover: panel,
  align: 'start',
  gap: 6,
  inside: () => [root.value],
  onDismiss: () => (open.value = false),
})
// Escape closes it with the focus back on the button, as every popover of the kit.
function onEscape(event: KeyboardEvent) {
  if (event.key !== 'Escape' || !open.value) return
  event.stopPropagation()
  open.value = false
  trigger.value?.focus()
}
watch(
  open,
  (value) => {
    if (value) anchored.show()
    else anchored.hide()
  },
  { flush: 'post' },
)
// The list arrives after the panel opens: placed again, so the room it is given fits it.
watch([items, heading], () => open.value && anchored.place(), { flush: 'post' })
onBeforeUnmount(() => anchored.hide())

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
  <span ref="root" class="fam-picker-root">
    <button
      ref="trigger"
      type="button"
      class="fam-picker inator-glass"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click="open = !open"
      :aria-label="focus ? `Focus: ${focus.name}. Find on tree` : 'Find on tree'"
    >
      <Portrait v-if="focus" :id="focus.id" :url="focus.portrait_url" :size="20" />
      <span class="fam-picker__name">{{
        focus ? (compact ? focus.short : focus.name) : 'Choose'
      }}</span>
      <Icon aria-hidden="true" v-if="!compact" :size="14"
        ><component :is="ChevronDownOutline" /></Icon
      >
    </button>
    <div
      v-if="open"
      ref="panel"
      class="fam-picker__panel"
      role="dialog"
      aria-label="Find on tree"
      popover="manual"
      @keydown="onEscape"
    >
      <SearchInput
        v-model="query"
        class="fam-picker__search"
        placeholder="Search any script"
        aria-label="Find on tree"
      />
      <Eyebrow class="fam-picker__heading">{{ heading }}</Eyebrow>
      <div class="fam-picker__list">
        <Row v-for="item in items" :key="item.id" @activate="pick(item.id)">
          <template #leading
            ><Portrait :id="item.id" :url="item.portrait_url" :size="26" /></template
          >
          <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
          <span class="fam-row-sub fam-ellipsis">{{ subline(item) }}</span>
        </Row>
      </div>
    </div>
  </span>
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
.fam-picker-root {
  display: inline-flex;
  min-width: 0;
}
.fam-picker__panel {
  margin: 0;
  inset: auto;
  color: inherit;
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
