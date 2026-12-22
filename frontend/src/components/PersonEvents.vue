<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  Icon,
  CardContent,
  CardAction,
  InlineNotice,
  Card,
  CardHeader,
  Button,
  ToneChip,
  requestFailureMessage,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { api } from '../api/client'
import type { Person, PersonEvent } from '../api/contracts'
import { competingClaims, eventPath } from '../lib/events'
import { count } from '../lib/people'
import { placeShort } from '../lib/places'
import { citedSources, claimComparison, isOwnFact } from '../lib/proof'
import { PROOF_LABELS } from '../lib/sources'
import DateText from './DateText.vue'
import EventDrawer, { type EventRequest } from './EventDrawer.vue'
import MediaTile from './MediaTile.vue'
import MediaViewer from './MediaViewer.vue'
import PlaceLines from './PlaceLines.vue'
import ProofChip from './ProofChip.vue'
import ProofMark from './ProofMark.vue'
import SourceBadge from './SourceBadge.vue'
import { useAuthStore } from '../stores/auth'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()
// A viewer reads: no page offers what the server would refuse.
const auth = useAuthStore()

/**
 * The person's timeline with its editing: "+" (add event), a pencil on every row, and competing
 * claims side by side with "Make preferred". `refresh` reloads the person (header, lifespan,
 * diagram follow); `openEvent` opens the event sheet from elsewhere on the page.
 */
const props = defineProps<{ person: Person; refresh: () => Promise<unknown> }>()

const drawer = ref<InstanceType<typeof EventDrawer> | null>(null)
const failure = ref('')

interface TimelineItem {
  event: PersonEvent
  others: { name: string; role: string; id: string | null }[]
  claims: PersonEvent[]
}

const competing = computed(() => competingClaims(props.person.events, props.person.conflicts))
const timeline = computed<TimelineItem[]>(() => {
  const record = props.person
  const shownWithPreferred = new Set([...competing.value.values()].flat().map((claim) => claim.id))
  const items: TimelineItem[] = []
  for (const event of record.events) {
    if (shownWithPreferred.has(event.id)) continue
    const others = event.family
      ? event.family.partner_name
        ? [{ name: event.family.partner_name, role: 'with', id: event.family.partner_id }]
        : []
      : event.participants
          .filter((participant) => participant.person_id !== record.id)
          .map((participant) => ({
            name: participant.display_name,
            role: participant.role,
            id: participant.person_id,
          }))
    items.push({ event, others, claims: competing.value.get(event.id) ?? [] })
  }
  // In the server's order: a life's frame within each year (birth first, death last).
  return items
})
// Only the person's own facts count as "without a source"; a godparent's part does not.
const unsourcedOwn = (event: PersonEvent) => event.proof === 'unconfirmed' && isOwnFact(event)
const hint = computed(() => {
  const unsourced = timeline.value.filter((item) => unsourcedOwn(item.event)).length
  const shown = String(timeline.value.length)
  return unsourced ? `${shown} · ${count(unsourced, 'unsourced', 'unsourced')}` : shown
})
const ROLE: Record<string, string> = {
  witness: 'witness',
  godparent: 'godparent',
  officiant: 'officiant',
  informant: 'informant',
  other: 'also',
  principal: 'with',
}
function roleWord(role: string): string {
  return ROLE[role] ?? role
}
function claimText(claim: PersonEvent): string {
  return [
    claim.date?.display ?? 'no date',
    placeShort(claim.place, claim.place_text),
    claim.description,
    claim.note,
  ]
    .filter(Boolean)
    .join(' · ')
}

function openEvent(request: EventRequest = {}) {
  failure.value = ''
  drawer.value?.open(request)
}
defineExpose({ openEvent })

// One switch at a time; it ends once the person is reloaded, so the rows are current.
const { pending: switching, run: makePreferred } = useAsyncAction(async (claim: PersonEvent) => {
  failure.value = ''
  try {
    await api.setPreferredEvent(
      claim.id,
      claim.family ? { family_id: claim.family.id } : { person_id: props.person.id },
    )
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The record could not be made preferred')
    return
  }
  await props.refresh()
})

function changed() {
  void props.refresh()
}

// The row's thumbnail opens the viewer on the event's own photos and scans.
const viewing = ref<PersonEvent['media']>([])
const viewingIds = computed(() => viewing.value.map((item) => item.id))
const viewerAt = ref<number | null>(null)
function viewMedia(event: PersonEvent) {
  viewing.value = event.media
  viewerAt.value = 0
}
function thumbLabel(event: PersonEvent): string {
  const [first] = event.media
  const of = `${event.label.toLowerCase()}${event.date ? `, ${event.date.display}` : ''}`
  return event.media.length > 1
    ? `${first!.title}, 1 of ${event.media.length} of the ${of}`
    : `${first!.title} of the ${of}`
}
</script>

<template>
  <Card id="person-events">
    <CardHeader title="Events" :hint="hint">
      <template v-if="auth.canWrite" #actions>
        <CardAction label="Add event" :disabled="archive.active" @click="openEvent()"
          ><Icon><component :is="icons.add" /></Icon></CardAction
        >
      </template>
    </CardHeader><CardContent>
      <InlineNotice v-if="failure" tone="error" class="timeline__notice">{{
        failure
      }}</InlineNotice>
      <p v-if="!timeline.length" class="timeline__empty">No events recorded yet.</p>
      <ol v-else class="timeline">
        <li
          v-for="item in timeline"
          :key="item.event.id"
          class="timeline__item"
          :class="`timeline__item--${item.event.proof}`"
        >
          <div class="timeline__date">
            <DateText v-if="item.event.date" :text="item.event.date.display" />
            <template v-else>no date</template>
          </div>
          <div class="timeline__dot">
            <ProofMark :state="item.event.proof" :label="PROOF_LABELS[item.event.proof]" />
          </div>
          <div class="timeline__body">
            <div class="timeline__head">
              <span class="timeline__title">
                <router-link class="timeline__type fam-quiet-link" :to="eventPath(item.event.id)">{{
                  item.event.label
                }}</router-link>
                <span v-if="item.others.length" class="timeline__people fam-ellipsis">
                  <template v-for="(other, index) in item.others" :key="index"
                    ><template v-if="index"> · </template>{{ roleWord(other.role) }}
                    <router-link
                      v-if="other.id"
                      class="fam-quiet-link"
                      :to="`/people/${other.id}`"
                      >{{
                        other.name
                      }}</router-link
                    ><template v-else>{{ other.name }}</template></template
                  >
                </span>
              </span>
              <span class="timeline__actions">
                <SourceBadge
                  v-for="source in citedSources(item.event.citations)"
                  :key="source.id"
                  :source="source"
                />
                <CardAction
                  v-if="auth.canWrite"
                  :label="`Edit ${item.event.label.toLowerCase()}`"
                  class="timeline__edit"
                  :disabled="archive.active"
                  @click="openEvent({ eventId: item.event.id })"
                  ><Icon><component :is="icons.edit" /></Icon></CardAction
                >
              </span>
            </div>
            <div v-if="item.event.media.length" class="timeline__thumb">
              <MediaTile
                :item="item.event.media[0]!"
                :label="thumbLabel(item.event)"
                @open="viewMedia(item.event)"
              />
              <span v-if="item.event.media.length > 1" class="timeline__more" aria-hidden="true"
                >+{{ item.event.media.length - 1 }}</span
              >
            </div>
            <div v-if="item.event.place || item.event.place_text" class="timeline__place">
              <Icon aria-hidden="true" class="timeline__pin" :size="12"
                ><component :is="icons.places" /></Icon
              >
              <PlaceLines :place="item.event.place" :text="item.event.place_text" />
            </div>
            <div v-if="item.event.description" class="timeline__text">{{
              item.event.description
            }}</div>
            <div v-if="unsourcedOwn(item.event)" class="timeline__note">
              <ProofChip state="unconfirmed" />
            </div>
            <div v-if="item.claims.length" class="timeline__claims">
              <div class="timeline__compare">
                <ToneChip compact color="var(--fam-conflict)">
                  <template #leading
                    ><Icon aria-hidden="true"><component :is="icons.alert" /></Icon></template
                  >
                  Preferred of {{ item.claims.length + 1 }} records
                </ToneChip>
                <span class="timeline__versus">
                  <template
                    v-for="(side, index) in claimComparison([item.event, ...item.claims])"
                    :key="side.id"
                  >
                    <span v-if="index" class="timeline__vs">vs</span>
                    <span class="timeline__side">
                      {{ side.text }}
                      <SourceBadge
                        v-for="source in side.sources"
                        :key="source.id"
                        :source="source"
                      />
                      <SourceBadge v-if="!side.sources.length" />
                    </span>
                  </template>
                </span>
              </div>
              <div v-for="claim in item.claims" :key="claim.id" class="timeline__claim">
                <span class="timeline__claim-text">
                  <span class="timeline__claim-label">Also recorded</span>
                  {{ claimText(claim) }}
                </span>
                <span v-if="auth.canWrite" class="timeline__claim-actions">
                  <Button size="small" :loading="switching" @click="makePreferred(claim)"
                    >Make preferred</Button
                  >
                  <CardAction
                    :label="`Edit the ${claim.date?.display ?? 'undated'} record`"
                    :disabled="archive.active || switching"
                    @click="openEvent({ eventId: claim.id })"
                    ><Icon><component :is="icons.edit" /></Icon></CardAction
                  >
                </span>
              </div>
            </div>
          </div>
        </li>
      </ol>
    </CardContent><MediaViewer
      v-model:index="viewerAt"
      :ids="viewingIds"
      :media="viewing"
      @changed="changed"
      @deleted="changed"
    />
    <EventDrawer
      ref="drawer"
      :person="person"
      @saved="changed"
      @newer="changed"
      @deleted="changed"
    />
  </Card>
</template>

<style scoped>
.timeline__notice {
  margin-top: 0;
}
.timeline__empty {
  margin: 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.timeline {
  margin: 0;
  padding: 0;
  list-style: none;
}
/* The date column holds the widest single date whole: «calc. 28 May 2010» and «from 28 May 2010»
   measure 103.3 px in Inter 12 px with tabular figures (Chromium), «abt. 24 May 2010» 98.3 px,
   so 108 px leaves room for rendering differences. Longer texts (a range, «abt. 21 Feb 1894 O.S.»,
   a phrase) wrap at a space onto more lines, balanced, and the row grows; nothing is cut. */
.timeline__item {
  --timeline-date: 108px;
  position: relative;
  display: grid;
  grid-template-columns: var(--timeline-date) 16px minmax(0, 1fr);
  gap: 0 8px;
  padding-bottom: 16px;
}
.timeline__item:last-child {
  padding-bottom: 0;
}
.timeline__item::before {
  content: '';
  position: absolute;
  left: calc(var(--timeline-date) + 8px + 7px);
  top: 14px;
  bottom: -2px;
  width: 2px;
  /* The kit's line that still shows on the card it sits on: --color-divider is about
     1.02:1 on the card and cannot be seen; this is about 1.66:1. */
  background: var(--color-border-strong);
}
.timeline__item:last-child::before {
  display: none;
}
.timeline__date {
  padding-top: 2px;
  font-size: 12px;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
  text-wrap: balance;
}
.timeline__dot {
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
.timeline__dot > * {
  border-radius: 999px;
  background: var(--inator-page-card-background, var(--color-surface-1));
  box-shadow: 0 0 0 2px var(--inator-page-card-background, var(--color-surface-1));
}
/* Holds the thumbnail's float, so the next row starts under it. */
.timeline__body {
  display: flow-root;
  min-width: 0;
}
/* One small picture of the event's own photos under the row's pencil; "+2" counts the rest.
   The place and the description wrap round it, so the title keeps the row's width. */
.timeline__thumb {
  position: relative;
  float: right;
  width: 40px;
  height: 40px;
  margin: 6px 0 4px 10px;
}
.timeline__thumb :deep(.fam-tile) {
  border-radius: 8px;
}
.timeline__more {
  position: absolute;
  right: -4px;
  bottom: -4px;
  min-width: 18px;
  padding: 1px 4px;
  border-radius: 999px;
  background: var(--color-surface-0);
  box-shadow: 0 0 0 1px var(--color-border);
  color: var(--color-text-strong);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 14px;
  text-align: center;
  pointer-events: none;
}
.timeline__head {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
}
/* The title and its people wrap inside their column; the badges and the pencil stay on the first line. */
.timeline__title {
  display: flex;
  flex: 1 1 auto;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 8px;
  min-width: 0;
  padding-top: 2px;
}
.timeline__type {
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
}
.timeline__people {
  max-width: 100%;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.timeline__actions {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
}
.timeline__edit {
  margin-left: 4px;
}
.timeline__note {
  display: flex;
  margin-top: 5px;
}
.timeline__compare {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}
.timeline__versus {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  font-size: 12.5px;
  color: var(--color-text);
}
.timeline__side {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.timeline__vs {
  color: var(--color-text-dim);
}
.timeline__place {
  display: flex;
  align-items: flex-start;
  gap: 4px;
  min-width: 0;
  margin-top: 2px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.timeline__pin {
  flex: 0 0 auto;
  margin-top: 3px;
}
.timeline__text {
  margin-top: 3px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.timeline__claims {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  margin-top: 8px;
}
.timeline__claim {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
  width: 100%;
  padding: 8px 10px;
  border: 1px dashed var(--fam-conflict);
  border-radius: 10px;
}
.timeline__claim-text {
  min-width: 0;
  font-size: 12.5px;
  color: var(--color-text);
  overflow-wrap: anywhere;
}
.timeline__claim-label {
  margin-right: 4px;
  color: var(--color-text-muted);
}
.timeline__claim-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 6px;
}

@media (max-width: 767px) {
  .timeline__item {
    grid-template-columns: 16px minmax(0, 1fr);
  }
  .timeline__item::before {
    left: 7px;
  }
  .timeline__date {
    grid-column: 2;
    order: -1;
    margin-bottom: 1px;
  }
  .timeline__dot {
    grid-row: 1 / span 2;
  }
  .timeline__body {
    grid-column: 2;
  }
}
</style>
