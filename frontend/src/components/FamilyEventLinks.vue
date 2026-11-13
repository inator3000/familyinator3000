<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { AddOutline, HeartDislikeOutline, HeartOutline } from '@vicons/ionicons5'
import { Icon, CardAction } from '@inator/ui-kit/v2'
import type { PartnerFamily } from '../api/contracts'
import { eventPath } from '../lib/events'
import { placeFull } from '../lib/places'
import { useAuthStore } from '../stores/auth'
import DateText from './DateText.vue'
import type { EventRequest } from './EventDrawer.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

/**
 * A partner row's marriage and divorce as quiet lines, the way the Events card writes a record
 * (an icon, the date, the place). "Married 1947" is a link to the event's page, where it is
 * edited; a "+" adds the marriage when none is recorded (Misaka 19357).
 */
const props = defineProps<{ family: PartnerFamily }>()
const emit = defineEmits<{ open: [request: EventRequest] }>()
const auth = useAuthStore()

const lines = computed(() =>
  (
    [
      ['marriage', 'Married', HeartOutline, props.family.marriage],
      ['divorce', 'Divorced', HeartDislikeOutline, props.family.divorce],
    ] as const
  ).flatMap(([type, verb, icon, record]) => {
    if (!record) return []
    const date = record.date?.display ?? 'date unknown'
    const place = placeFull(record.place, record.place_text)
    return [{ type, verb, icon, date, place, eventId: record.event_id }]
  }),
)
</script>

<template>
  <div class="fam-family-events">
    <div v-for="line in lines" :key="line.type" class="fam-family-events__line">
      <Icon aria-hidden="true" class="fam-family-events__icon" :size="13"
        ><component :is="line.icon" /></Icon
      >
      <span class="fam-family-events__text" :title="line.place || undefined">
        <RouterLink class="fam-quiet-link fam-family-events__when" :to="eventPath(line.eventId)"
          >{{ line.verb }} <DateText :text="line.date" /></RouterLink
        >
        <!-- The leading space keeps the DOM text "1947 · Velyki"; a copy gives two lines (flex items). -->
        <span v-if="line.place" class="fam-family-events__place fam-ellipsis"
          >&#32;· {{ line.place }}</span
        >
      </span>
    </div>
    <div v-if="!family.marriage" class="fam-family-events__line">
      <Icon aria-hidden="true" class="fam-family-events__icon" :size="13"
        ><component :is="HeartOutline" /></Icon
      >
      <span class="fam-family-events__text fam-family-events__text--none"
        >No marriage recorded</span
      >
      <CardAction
        v-if="auth.canWrite"
        label="Add marriage"
        :disabled="archive.active"
        @click="emit('open', { familyId: family.family_id, type: 'marriage' })"
        ><Icon><component :is="AddOutline" /></Icon></CardAction
      >
    </div>
  </div>
</template>

<style scoped>
/* Under the partner's name, where the row's text starts (its padding and 32 px portrait), and
   as far from the partner's last line as from the first child's name (16 / 16 px of text gap). */
.fam-family-events {
  display: flex;
  flex-direction: column;
  margin: -1px var(--ik-card-inset) -1px calc(var(--ik-card-inset) + 32px + 12px);
}
/* Top-aligned, so a line that wraps keeps its icon and "+" by its first line: the text and the
   icon sit where centring on the 29 px "+" puts them on one line. */
.fam-family-events__line {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  min-width: 0;
  font-size: 12px;
  color: var(--color-text-muted);
}
.fam-family-events__icon {
  flex: 0 0 auto;
  margin-top: 8px;
}
/* The date is never cut: it wraps at a space if it must. The place takes what is left on its
   line and ends in "…"; with less than 8em left it starts a line of its own. The text takes the
   line's width (no pencil follows it now), so a short place stays beside the date. */
.fam-family-events__text {
  display: flex;
  flex: 1 1 auto;
  flex-wrap: wrap;
  column-gap: 0.3em;
  min-width: 0;
  padding-top: 5px;
  font-variant-numeric: tabular-nums;
}
.fam-family-events__when {
  text-wrap: balance;
}
.fam-family-events__place {
  flex: 1 1 8em;
}
/* The "+" after it lines up at the row's end, in the column of the card's pencils. */
.fam-family-events__text--none {
  color: var(--color-text-dim);
}
</style>
