<script lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'

// One profile on the page: the row showing it, and the row whose profile the keyboard holds.
const shownRow = shallowRef<symbol | null>(null)
let heldRow: symbol | null = null
</script>

<script setup lang="ts">
import { Row, ToneChip, useAnchoredPopover, useMediaQuery, Icon } from '@inator/ui-kit/v2'
// One upcoming date. A wedding anniversary also opens a mini profile of the couple, where the
// pointer can hover (Misaka 20820: «бо по імені важко зрозуміти»): on hovering the row, and on
// keyboard focus. It is teleported (a popover on the top layer), not nested in the row's link, so Tab is walked by hand:
// row → the profile's names → the next row.
import { RouterLink } from 'vue-router'
import { CalendarOutline, FlowerOutline, GiftOutline, HeartOutline } from '@vicons/ionicons5'
import type { Upcoming } from '../api/contracts'
import { placeSettlement } from '../lib/places'
import { upcomingText, whenText } from '../lib/upcoming'
import Portrait from './Portrait.vue'

/** `when`: the row says when it comes round itself (no day group above it). */
const props = defineProps<{ item: Upcoming; when?: boolean }>()

const ICONS = {
  birthday: GiftOutline,
  birth: CalendarOutline,
  anniversary: HeartOutline,
  death: FlowerOutline,
}
const sub = computed(() =>
  [props.item.date, placeSettlement(props.item.place, props.item.place_text)]
    .filter(Boolean)
    .join(' · '),
)

const OPEN_DELAY_MS = 250
const CLOSE_DELAY_MS = 150
const canHover = useMediaQuery('(hover: hover)')
const hasProfile = computed(() => props.item.kind === 'anniversary' && canHover.value)
const row = Symbol('upcoming row')
const open = computed(() => shownRow.value === row)
const profile = ref<HTMLElement | null>(null)
const rowComponent = ref<{ $el: HTMLElement } | null>(null)
// Under the row's start, as naive's bottom-start was; a press outside the row and the profile closes it.
const anchored = useAnchoredPopover({
  anchor: () => rowComponent.value?.$el,
  popover: profile,
  align: 'start',
  gap: 6,
  inside: () => [rowComponent.value?.$el],
  onDismiss: () => {
    release()
    settle(false, 0)
  },
})
let rowLink: HTMLElement | null = null
let timer: ReturnType<typeof setTimeout> | undefined

function settle(next: boolean, delay = next ? OPEN_DELAY_MS : CLOSE_DELAY_MS) {
  clearTimeout(timer)
  if (!hasProfile.value) return
  if (delay) timer = setTimeout(() => show(next), delay)
  else show(next)
}
function show(next: boolean) {
  if (!next) {
    if (open.value) shownRow.value = null
  } else if (!heldRow || heldRow === row) {
    // A pointer opens nothing over a profile the keyboard holds on another row.
    shownRow.value = row
  }
}
function release() {
  if (heldRow === row) heldRow = null
}
function stay() {
  clearTimeout(timer)
}
function pointerEnters(event: MouseEvent) {
  rowLink = (event.currentTarget as HTMLElement).querySelector('a')
  settle(true)
}
// A profile the keyboard opened stays until Escape or a blur; one the pointer opened follows it.
function pointerLeaves() {
  if (heldRow !== row) settle(false)
}
function focusEntersRow(event: FocusEvent) {
  const target = event.target as HTMLElement
  if (!hasProfile.value || !target.matches(':focus-visible')) return
  rowLink = target
  heldRow = row
  settle(true, 0)
}
function focusEntersProfile(event: FocusEvent) {
  stay()
  // A mouse press on a name (Ctrl+click, to keep the page) holds nothing.
  if ((event.target as HTMLElement).matches(':focus-visible')) heldRow = row
}
function focusLeaves(event: FocusEvent) {
  // Another tab or window: the focus comes back here, so the name it is on must still be there.
  if (!document.hasFocus()) return
  const to = event.relatedTarget as Node | null
  if (to && (to === rowLink || profile.value?.contains(to))) return
  release()
  settle(false)
}
function links(): HTMLElement[] {
  return [...(profile.value?.querySelectorAll<HTMLElement>('a') ?? [])]
}
function tabFromRow(event: KeyboardEvent) {
  if (event.shiftKey || !open.value) return
  const [first] = links()
  if (!first) return
  event.preventDefault()
  first.focus()
}
function tabInProfile(event: KeyboardEvent) {
  const found = links()
  const backOut = event.shiftKey && event.target === found[0]
  const forwardOut = !event.shiftKey && event.target === found[found.length - 1]
  if (!backOut && !forwardOut) return
  if (backOut) {
    // Back: the row itself.
    event.preventDefault()
    rowLink?.focus()
    return
  }
  // Forward: what follows the row in the page. The profile is at the end of the body, so the
  // browser's own Tab from here would find nothing but its names again (Rei #275 r3); with
  // nothing after the row, the profile closes and the browser's Tab leaves the page.
  const next = rowLink ? focusableAfter(rowLink) : null
  // Taken only once the focus is really there: a selector cannot know every way to be unreachable.
  // Closed at once either way: left standing, it would take the next Tab back into its names.
  next?.focus()
  if (next && document.activeElement === next) event.preventDefault()
  release()
  settle(false, 0)
}
const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
/** The first element after `from` in the page a Tab can reach, the profile left out. */
function focusableAfter(from: HTMLElement): HTMLElement | null {
  for (const element of document.querySelectorAll<HTMLElement>(FOCUSABLE)) {
    if (!(from.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING)) continue
    if (from.contains(element) || profile.value?.contains(element)) continue
    if (element.closest('[inert], [hidden]')) continue
    if (typeof element.checkVisibility === 'function' && !element.checkVisibility()) continue
    return element
  }
  return null
}
// Dismissed without moving the pointer or the focus.
function escape(event: KeyboardEvent) {
  if (event.key !== 'Escape') return
  if (profile.value?.contains(document.activeElement)) rowLink?.focus()
  release()
  settle(false, 0)
}
watch(
  open,
  (now) => {
    if (now) anchored.show()
    else anchored.hide()
  },
  { flush: 'post' },
)
watch(open, (now) => {
  if (now) {
    document.addEventListener('keydown', escape)
    return
  }
  document.removeEventListener('keydown', escape)
  // A mouse press left the focus on a name: back on the row, so Tab keeps its place.
  if (profile.value?.contains(document.activeElement)) {
    rowLink?.focus({ preventScroll: true })
    // The row may show a focus ring and take the hold: this close still stands.
    release()
    settle(false, 0)
  }
})
onBeforeUnmount(() => {
  clearTimeout(timer)
  release()
  show(false)
  document.removeEventListener('keydown', escape)
})
</script>

<template>
  <Row
    ref="rowComponent"
    :to="`/people/${item.people[0]!.id}`"
    @mouseenter="pointerEnters"
    @mouseleave="pointerLeaves"
    @focusin="focusEntersRow"
    @focusout="focusLeaves"
    @keydown.tab="tabFromRow"
  >
    <template #leading>
      <span class="upcoming-icon" :class="`is-${item.kind}`">
        <Icon aria-hidden="true" :size="16"><component :is="ICONS[item.kind]" /></Icon>
      </span>
    </template>
    <span class="fam-row-title">{{ upcomingText(item) }}</span>
    <span class="fam-row-sub fam-ellipsis">{{ sub }}</span>
    <template v-if="when" #trailing>
      <ToneChip v-if="item.in_days === 0 && !item.month_only" tone="brand" compact>Today</ToneChip>
      <span v-else class="upcoming-when">{{ whenText(item) }}</span>
    </template>
  </Row>
  <!-- At the end of the body, out of the rows' Tab order: the browser's Tab from the row goes on to
       the next row (Rei #275: as a sibling, it went into the names again). -->
  <Teleport to="body">
    <div
      v-if="open"
      ref="profile"
      popover="manual"
      class="upcoming-profile"
      role="region"
      :aria-label="upcomingText(item)"
      @mouseenter="stay"
      @mouseleave="pointerLeaves"
      @focusin="focusEntersProfile"
      @focusout="focusLeaves"
      @keydown.tab="tabInProfile"
    >
      <div v-for="person in item.people" :key="person.id" class="upcoming-profile__person">
        <Portrait :id="person.id" :url="person.portrait_url" :size="44" />
        <div class="upcoming-profile__who">
          <RouterLink class="upcoming-profile__name" :to="`/people/${person.id}`">{{
            person.display_name
          }}</RouterLink>
          <span v-if="person.lifespan" class="fam-row-sub">{{ person.lifespan }}</span>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.upcoming-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: var(--color-brand);
  background: var(--color-brand-soft);
  border-radius: 50%;
}
/* The dead's dates: quieter than the living's. */
.upcoming-icon.is-death,
.upcoming-icon.is-birth {
  color: var(--color-text-muted);
  background: var(--color-surface-inset);
}
.upcoming-when {
  color: var(--color-text-muted);
  font-size: 12.5px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.upcoming-profile {
  /* The popover's own box: no UA inset or margin, placed by useAnchoredPopover. */
  margin: 0;
  inset: auto;
  color: inherit;
  display: grid;
  gap: 12px;
  width: 300px;
  max-width: calc(100vw - 24px);
  padding: 12px;
  background: var(--color-surface-2);
  border: 1px solid var(--color-border);
  border-radius: 10px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.5);
}
.upcoming-profile__person {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
}
.upcoming-profile__who {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.upcoming-profile__name {
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.3;
  color: var(--color-text-strong);
  text-decoration: underline;
  text-underline-offset: 2px;
  text-decoration-color: var(--color-border);
}
.upcoming-profile__name:hover,
.upcoming-profile__name:focus-visible {
  color: var(--color-brand);
  text-decoration-color: currentColor;
}
</style>
