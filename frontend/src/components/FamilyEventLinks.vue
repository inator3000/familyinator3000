<script setup lang="ts">
import { computed } from 'vue'
import { NIcon } from 'naive-ui'
import { AddOutline, CreateOutline, HeartDislikeOutline, HeartOutline } from '@vicons/ionicons5'
import { CardAction } from '@inator/ui-kit'
import type { PartnerFamily } from '../api/contracts'
import { placeFull } from '../lib/places'
import DateText from './DateText.vue'
import type { EventRequest } from './EventDrawer.vue'

/**
 * A partner row's marriage and divorce as quiet lines, the way the Events card writes a record
 * (an icon, the date, the place), each with a pencil that opens the family event; a "+" adds
 * the marriage when none is recorded.
 */
const props = defineProps<{ family: PartnerFamily }>()
const emit = defineEmits<{ open: [request: EventRequest] }>()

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

function edit(eventId: string) {
  emit('open', { familyId: props.family.family_id, eventId })
}
</script>

<template>
  <div class="fam-family-events">
    <div v-for="line in lines" :key="line.type" class="fam-family-events__line">
      <n-icon class="fam-family-events__icon" :component="line.icon" size="13" />
      <span class="fam-family-events__text" :title="line.place || undefined">
        <span class="fam-family-events__when">{{ line.verb }} <DateText :text="line.date" /></span>
        <!-- The leading space keeps the DOM text "1947 · Velyki"; a copy gives two lines (flex items). -->
        <span v-if="line.place" class="fam-family-events__place fam-ellipsis"
          >&#32;· {{ line.place }}</span
        >
      </span>
      <CardAction
        :label="`Edit the ${line.type}, ${line.date}`"
        :icon="CreateOutline"
        @click="edit(line.eventId)"
      />
    </div>
    <div v-if="!family.marriage" class="fam-family-events__line">
      <n-icon class="fam-family-events__icon" :component="HeartOutline" size="13" />
      <span class="fam-family-events__text fam-family-events__text--none"
        >No marriage recorded</span
      >
      <CardAction
        label="Add marriage"
        :icon="AddOutline"
        @click="emit('open', { familyId: family.family_id, type: 'marriage' })"
      />
    </div>
  </div>
</template>

<style scoped>
/* Under the partner's name, where the row's text starts (its padding and 32 px portrait), and
   as far from the partner's last line as from the first child's name (16 / 16 px of text gap). */
.fam-family-events {
  display: flex;
  flex-direction: column;
  margin: -1px 6px -1px calc(6px + 32px + 12px);
}
/* Top-aligned, so a line that wraps keeps its icon and pencil by its first line: the text and
   the icon sit where centring on the 29 px pencil puts them on one line. */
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
   line and ends in "…"; with less than 8em left it starts a line of its own. */
.fam-family-events__text {
  display: flex;
  flex: 0 1 auto;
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
/* The pencil and the "+" line up at the row's end, as the Events card's pencils do. */
.fam-family-events__line > :last-child {
  margin-left: auto;
}
.fam-family-events__text--none {
  color: var(--color-text-dim);
}
</style>
