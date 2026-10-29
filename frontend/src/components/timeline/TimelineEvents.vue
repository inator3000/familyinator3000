<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { NIcon } from 'naive-ui'
import { LocationOutline } from '@vicons/ionicons5'
import { Eyebrow } from '@inator/ui-kit'
import { eventPath, roleLabel } from '../../lib/events'
import { placeLines, placePath } from '../../lib/places'
import { citedSources } from '../../lib/proof'
import { PROOF_LABELS } from '../../lib/sources'
import { decadeGroups, eventPeople, type TimelineEvent } from '../../lib/timeline'
import DateText from '../DateText.vue'
import ProofMark from '../ProofMark.vue'
import SourceBadge from '../SourceBadge.vue'

/** The family's events in date order, grouped by decade; undated ones last as "No date". */
const props = defineProps<{ events: readonly TimelineEvent[] }>()

const groups = computed(() =>
  decadeGroups(props.events).map((group) => ({
    ...group,
    rows: group.events.map((event) => ({
      event,
      people: eventPeople(event),
      place: placeLines(event.place, event.place_text),
      sources: citedSources(event.citations),
    })),
  })),
)

const role = (value: TimelineEvent['participants'][number]['role']) =>
  value === 'principal' ? '' : roleLabel(value).toLowerCase()
</script>

<template>
  <div class="tl-events">
    <section v-for="group in groups" :key="group.key" class="tl-decade" :data-decade="group.key">
      <Eyebrow as="h3" class="tl-decade__label">{{ group.label }}</Eyebrow>
      <ol class="tl-decade__events">
        <li
          v-for="{ event, people, place, sources } in group.rows"
          :key="event.id"
          class="tl-event"
          :class="`tl-event--${event.proof}`"
        >
          <div class="tl-event__date">
            <DateText v-if="event.date" :text="event.date.display" />
            <template v-else>no date</template>
          </div>
          <div class="tl-event__dot">
            <ProofMark :state="event.proof" :label="PROOF_LABELS[event.proof]" />
          </div>
          <div class="tl-event__body">
            <div class="tl-event__head">
              <span class="tl-event__title">
                <RouterLink class="tl-event__type fam-quiet-link" :to="eventPath(event.id)">{{
                  event.label
                }}</RouterLink>
                <span class="tl-event__people">
                  <template v-for="(person, index) in people" :key="index">
                    <span v-if="index" class="tl-event__sep" aria-hidden="true">·</span>
                    <span class="tl-event__person">
                      <span v-if="role(person.role)" class="tl-event__role">{{
                        `${role(person.role)} `
                      }}</span>
                      <RouterLink
                        v-if="person.person_id"
                        class="tl-event__link"
                        :to="`/people/${person.person_id}`"
                        >{{
                          person.display_name
                        }}</RouterLink
                      >
                      <span v-else>{{ person.display_name }}</span>
                    </span>
                  </template>
                </span>
              </span>
              <span v-if="sources.length" class="tl-event__badges">
                <SourceBadge v-for="source in sources" :key="source.id" :source="source" />
              </span>
            </div>
            <div v-if="place" class="tl-event__place">
              <n-icon
                aria-hidden="true"
                :component="LocationOutline"
                size="13"
                class="tl-event__pin"
              />
              <span class="tl-event__place-lines">
                <RouterLink
                  v-if="event.place"
                  class="fam-quiet-link"
                  :to="placePath(event.place.id)"
                  >{{
                    place.main
                  }}</RouterLink
                >
                <span v-else>{{ place.main }}</span>
                <span v-if="place.now" class="tl-event__now">now: {{ place.now }}</span>
              </span>
            </div>
          </div>
        </li>
      </ol>
    </section>
  </div>
</template>

<style scoped>
.tl-events {
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.tl-decade__label {
  margin: 0 0 10px;
}
.tl-decade__events {
  margin: 0;
  padding: 0;
  list-style: none;
}
/* The date column of the person's Events card (PersonEvents.vue): 108 px holds the widest single
   date whole; a longer text wraps at a space, balanced, and the row grows. */
.tl-event {
  --tl-date: 108px;
  position: relative;
  display: grid;
  grid-template-columns: var(--tl-date) 16px minmax(0, 1fr);
  gap: 0 8px;
  padding-bottom: 14px;
}
.tl-event:last-child {
  padding-bottom: 0;
}
.tl-event::before {
  content: '';
  position: absolute;
  left: calc(var(--tl-date) + 8px + 7px);
  top: 14px;
  bottom: -2px;
  width: 2px;
  /* The kit's line that still shows on the card it sits on: --color-divider is about
     1.02:1 on the card and cannot be seen; this is about 1.66:1 (Misaka 19088). */
  background: var(--color-border-strong);
}
.tl-event:last-child::before {
  display: none;
}
.tl-event__date {
  padding-top: 2px;
  font-size: 12px;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
  text-wrap: balance;
}
.tl-event__dot {
  position: relative;
  z-index: 1;
  display: flex;
  justify-content: center;
  align-items: center;
  width: 16px;
  height: 16px;
  margin-top: 1px;
}
/* The card's background behind the mark cuts the line, so the ring reads hollow. */
.tl-event__dot > * {
  border-radius: 999px;
  background: var(--inator-page-card-background, var(--color-surface-1));
  box-shadow: 0 0 0 2px var(--inator-page-card-background, var(--color-surface-1));
}
.tl-event__body {
  min-width: 0;
}
.tl-event__head {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
}
.tl-event__title {
  display: flex;
  flex: 1 1 auto;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 8px;
  min-width: 0;
  padding-top: 2px;
}
.tl-event__type {
  font-size: 14px;
  font-weight: 600;
  color: var(--color-text-strong);
  white-space: nowrap;
}
.tl-event__people {
  min-width: 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
  overflow-wrap: break-word;
}
.tl-event__sep {
  margin: 0 5px;
  color: var(--color-text-dim);
}
.tl-event__role {
  white-space: pre;
  color: var(--color-text-dim);
}
.tl-event__link {
  color: var(--color-text);
  text-decoration: none;
}
/* A tapped link keeps :hover on a phone; the hover look waits for a device that really hovers. */
@media (hover: hover) {
  .tl-event__link:hover {
    color: var(--color-brand);
    text-decoration: underline;
  }
}
.tl-event__link:focus-visible {
  color: var(--color-brand);
  text-decoration: underline;
}
.tl-event__badges {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
}
.tl-event__place {
  display: flex;
  align-items: flex-start;
  gap: 4px;
  margin-top: 3px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.tl-event__pin {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--color-text-dim);
}
.tl-event__place-lines {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow-wrap: break-word;
}
/* Phones: no date column; the date is a small muted line above the title, beside nothing. */
@media (max-width: 767px) {
  .tl-event {
    grid-template-columns: 16px minmax(0, 1fr);
    grid-template-areas:
      '. date'
      'dot body';
  }
  .tl-event::before {
    left: 7px;
    top: 30px;
  }
  .tl-event__date {
    grid-area: date;
    padding-top: 0;
    font-size: 11.5px;
    line-height: 16px;
  }
  .tl-event__dot {
    grid-area: dot;
  }
  .tl-event__body {
    grid-area: body;
  }
}
.tl-event__now {
  font-size: 12px;
  color: var(--color-text-dim);
}
</style>
