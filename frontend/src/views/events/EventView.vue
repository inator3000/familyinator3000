<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  Button,
  CardAction,
  EmptyState,
  InlineNotice,
  Loading,
  Card,
  CardContent,
  CardHeader,
  Icon,
  PageShell,
  Eyebrow,
  LoadFailure,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { isNotFoundFailure, requestFailureMessage } from '@inator3000/ui-kit/api'
import { api } from '../../api/client'
import type { EventPage, Person } from '../../api/contracts'
import EventDrawer from '../../components/EventDrawer.vue'
import MediaGallery from '../../components/MediaGallery.vue'
import MediaViewer from '../../components/MediaViewer.vue'
import PlaceLines from '../../components/PlaceLines.vue'
import ProofChip from '../../components/ProofChip.vue'
import SourceBadge from '../../components/SourceBadge.vue'
import UploadDrawer from '../../components/UploadDrawer.vue'
import { roleLabel } from '../../lib/events'
import { qualityLabel } from '../../lib/sources'
import { useIsMobile } from '../../lib/viewport'
import { useAuthStore } from '../../stores/auth'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

// One event to read: its date and place, who took part, what it says, the sources that show
// it and its photos and scans in the gallery's viewer. The pencil opens the event form of a
// person in it (the form edits an event of a person's timeline); "+" adds photos to it.
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const isMobile = useIsMobile()

const id = computed(() => String(route.params.id ?? ''))
const event = shallowRef<EventPage | null>(null)
const loading = ref(true)
const failure = ref('')
const notFound = ref(false)
/** The person whose event form edits it, loaded when the pencil is pressed. */
const editor = shallowRef<Person | null>(null)
let generation = 0

async function load() {
  const mine = ++generation
  loading.value = true
  failure.value = ''
  notFound.value = false
  try {
    const record = await api.event(id.value)
    if (mine !== generation) return
    event.value = record
  } catch (error) {
    if (mine !== generation) return
    if (isNotFoundFailure(error)) notFound.value = true
    else failure.value = requestFailureMessage(error, 'This event could not be loaded')
  } finally {
    if (mine === generation) loading.value = false
  }
}
watch(
  id,
  () => {
    event.value = null
    editor.value = null
    void load()
  },
  { immediate: true },
)

const e = computed(() => event.value)

interface Someone {
  key: string
  id: string | null
  name: string
  lifespan: string
  role: string
}

/** Everyone in it, in the participants' order: a family as its partners. */
const people = computed<Someone[]>(() => {
  const record = e.value
  if (!record) return []
  const partners = new Map(record.families.map((family) => [family.id, family.partners]))
  return record.participants.flatMap((participant): Someone[] => {
    const role = participant.role === 'principal' ? '' : roleLabel(participant.role)
    if (participant.family_id) {
      const found = partners.get(participant.family_id) ?? []
      if (!found.length)
        return [
          {
            key: participant.family_id,
            id: null,
            name: participant.display_name,
            lifespan: '',
            role,
          },
        ]
      return found.map((partner) => ({
        key: `${participant.family_id}:${partner.id}`,
        id: partner.id,
        name: partner.display_name,
        lifespan: partner.lifespan,
        role: role || 'Partner',
      }))
    }
    return [
      {
        key: participant.person_id ?? String(participant.position),
        id: participant.person_id,
        name: participant.display_name,
        lifespan: '',
        role,
      },
    ]
  })
})
/** Who it is about, under the title: "Mykola Kovalenko & Hanna Shevchuk". */
const about = computed(() =>
  people.value.filter((someone) => someone.role === '' || someone.role === 'Partner'),
)

// -- photos -----------------------------------------------------------------------

const media = computed(() => e.value?.media ?? [])
const ids = computed(() => media.value.map((item) => item.id))
const open = ref<number | null>(null)
const uploading = ref(false)
let uploaded = false
const uploadOf = computed(() => {
  const record = e.value
  if (!record) return ''
  return [record.label, record.date?.display].filter(Boolean).join(', ')
})

// A file that lands while the drawer is open refreshes once it closes; one
// that lands after (the queue goes on) refreshes at once.
function onUploaded() {
  if (uploading.value) uploaded = true
  else void load()
}
function uploadClosed(value: boolean) {
  uploading.value = value
  if (!value && uploaded) {
    uploaded = false
    void load()
  }
}

// -- editing ----------------------------------------------------------------------

/**
 * The person whose form edits it: the first person it is about, else a partner of its
 * family, else anyone in it. The form finds the event among that person's events.
 */
const anchorId = computed(() => {
  const record = e.value
  if (!record) return null
  const principal = record.participants.find((p) => p.role === 'principal' && p.person_id)
  if (principal?.person_id) return principal.person_id
  const partner = record.families.flatMap((family) => family.partners)[0]
  if (partner) return partner.id
  return record.participants.find((p) => p.person_id)?.person_id ?? null
})
const drawer = ref<InstanceType<typeof EventDrawer> | null>(null)
const editFailure = ref('')

const { pending: opening, run: edit } = useAsyncAction(async () => {
  const record = e.value
  const anchor = anchorId.value
  if (!record || !anchor) return
  editFailure.value = ''
  try {
    editor.value = await api.person(anchor)
  } catch (error) {
    editFailure.value = requestFailureMessage(error, 'The event form could not be opened')
    return
  }
  await nextTick()
  drawer.value?.open({ eventId: record.id })
})

function saved() {
  void load()
}
function deleted() {
  const anchor = anchorId.value
  void router.replace(anchor ? `/people/${anchor}` : '/timeline')
}
</script>

<template>
  <PageShell :padding-bottom="96">
    <Loading v-if="loading && !e" label="Loading…" />
    <Card v-else-if="notFound">
      <EmptyState title="Not in the archive" description="This event may have been deleted.">
        <template #actions><Button variant="primary" to="/timeline">Timeline</Button></template>
      </EmptyState>
    </Card>
    <LoadFailure v-else-if="failure && !e" :message="failure" :retrying="loading" @retry="load" />

    <div v-else-if="e" class="fam-stack">
      <Card
        ><CardContent padding="even">
          <div class="event-head" :class="{ 'event-head--phone': isMobile }">
            <span class="event-head__icon" aria-hidden="true">
              <Icon :size="22"><component :is="icons.date" /></Icon>
            </span>
            <div class="event-head__copy">
              <div class="event-head__lead">
                <Eyebrow>Event</Eyebrow>
                <h1 class="event-head__title">{{ e.label }}</h1>
              </div>
              <!-- A phone: only the eyebrow and the title beside the icon; this runs the card's
                 full width under them. -->
              <div v-if="about.length || e.description" class="event-head__more">
                <div v-if="about.length" class="event-head__about">
                  <template v-for="(someone, index) in about" :key="someone.key">
                    <span v-if="index" aria-hidden="true"> & </span>
                    <router-link
                      v-if="someone.id"
                      class="fam-quiet-link"
                      :to="`/people/${someone.id}`"
                      >{{
                        someone.name
                      }}</router-link
                    >
                    <span v-else>{{ someone.name }}</span>
                  </template>
                </div>
                <div v-if="e.description" class="event-head__summary">{{ e.description }}</div>
              </div>
            </div>
            <div v-if="auth.canWrite && anchorId" class="event-head__actions">
              <Button
                variant="quiet"
                title="Edit"
                size="medium"
                icon-only
                aria-label="Edit"
                :loading="opening"
                :disabled="archive.active"
                @click="edit"
              >
                <template #icon
                  ><Icon><component :is="icons.edit" /></Icon></template
                >
              </Button>
            </div>
          </div>
          <dl class="event-head__details">
            <dt>Date</dt>
            <dd>{{ e.date?.display ?? 'Not known' }}</dd>
            <template v-if="e.place || e.place_text">
              <dt>Place</dt>
              <dd><PlaceLines :place="e.place" :text="e.place_text" /></dd>
            </template>
            <dt>Proof</dt>
            <dd><ProofChip :state="e.proof" /></dd>
          </dl>
          <InlineNotice v-if="editFailure" tone="error" class="event-head__notice">{{
            editFailure
          }}</InlineNotice>
        </CardContent></Card
      >

      <Card>
        <CardHeader title="Photos & scans" :hint="media.length ? String(media.length) : ''">
          <template v-if="auth.canWrite" #actions>
            <CardAction
              label="Add photos"
              :icon="icons.add"
              :disabled="archive.active"
              @click="uploading = true"
            />
          </template>
        </CardHeader><CardContent>
          <MediaGallery v-if="media.length" :media="media" @open="open = $event" />
          <p v-else-if="!auth.canWrite" class="event-none">No photos yet</p>
          <button
            v-else
            type="button"
            class="event-none"
            :disabled="archive.active"
            @click="uploading = true"
          >
            <Icon :size="18"><icons.photos /></Icon>
            <span>No photos yet · <span class="event-none__add">Add</span></span>
          </button>
        </CardContent></Card
      >

      <Card>
        <CardHeader title="People" :hint="String(people.length)" />
        <CardContent>
          <p v-if="!people.length" class="event-muted">Nobody is named in it.</p>
          <ul v-else class="event-people">
            <li v-for="someone in people" :key="someone.key" class="event-person">
              <span class="event-person__name">
                <router-link v-if="someone.id" :to="`/people/${someone.id}`">{{
                  someone.name
                }}</router-link>
                <span v-else>{{ someone.name }}</span>
                <span v-if="someone.lifespan" class="fam-years event-person__life">{{
                  someone.lifespan
                }}</span>
              </span>
              <span v-if="someone.role" class="event-person__role">{{ someone.role }}</span>
            </li>
          </ul>
        </CardContent></Card
      >

      <Card>
        <CardHeader title="Sources" :hint="e.citations.length ? String(e.citations.length) : ''" />
        <CardContent>
          <p v-if="!e.citations.length" class="event-muted">
            No source cites it yet.<template v-if="auth.canWrite">
              Cite one in the event form.</template
            >
          </p>
          <ul v-else class="event-cites">
            <li v-for="citation in e.citations" :key="citation.id" class="event-cite">
              <div class="event-cite__source">
                <SourceBadge :source="citation.source" :link="false" />
                <router-link class="event-cite__title" :to="`/sources/${citation.source.id}`">{{
                  citation.source.title
                }}</router-link>
              </div>
              <div v-if="citation.page || citation.quality" class="fam-row-sub event-cite__meta">
                {{ [citation.page, qualityLabel(citation.quality)].filter(Boolean).join(' · ') }}
              </div>
              <blockquote v-if="citation.excerpt" class="event-cite__excerpt">{{
                citation.excerpt
              }}</blockquote>
              <p v-if="citation.note" class="event-text">{{ citation.note }}</p>
            </li>
          </ul>
        </CardContent></Card
      >

      <Card v-if="e.note">
        <CardHeader title="Note" />
        <CardContent>
          <p class="event-text event-note">{{ e.note }}</p>
        </CardContent></Card
      >
    </div>

    <MediaViewer v-model:index="open" :ids="ids" :media="media" @changed="load" @deleted="load" />
    <UploadDrawer
      v-if="e"
      :show="uploading"
      :target="{ event_id: e.id }"
      :subtitle="`Of ${uploadOf}`"
      @update:show="uploadClosed"
      @uploaded="onUploaded"
    />
    <EventDrawer v-if="editor" ref="drawer" :person="editor" @saved="saved" @deleted="deleted" />
  </PageShell>
</template>

<style scoped>
.event-head {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}
.event-head__icon {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  color: var(--color-brand);
  background: var(--color-brand-soft);
  border-radius: 12px;
}
.event-head__copy {
  flex: 1 1 auto;
  min-width: 0;
}
.event-head__title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.event-head__about {
  margin-top: 2px;
  font-size: 14px;
  color: var(--color-text);
  overflow-wrap: anywhere;
}
.event-head__summary {
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--color-text-muted);
  overflow-wrap: anywhere;
}
/* A phone: the icon, the eyebrow and the title in a row beside the actions; the rest of the
   header under them at the card's full width. */
.event-head--phone {
  display: grid;
  grid-template-areas:
    'media lead actions'
    'more more more';
  grid-template-columns: auto minmax(0, 1fr) auto;
  column-gap: 14px;
}
.event-head--phone .event-head__icon {
  grid-area: media;
}
.event-head--phone .event-head__copy {
  display: contents;
}
.event-head--phone .event-head__lead {
  grid-area: lead;
}
.event-head--phone .event-head__more {
  grid-area: more;
  margin-top: 10px;
}
.event-head--phone .event-head__more > :first-child {
  margin-top: 0;
}
.event-head--phone .event-head__actions {
  grid-area: actions;
}
.event-head__actions {
  display: flex;
  flex: 0 0 auto;
  gap: 6px;
}
.event-head__details {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 6px 16px;
  align-items: baseline;
  margin: 16px 0 0;
  font-size: 13.5px;
}
.event-head__details dt {
  color: var(--color-text-muted);
}
.event-head__details dd {
  margin: 0;
  color: var(--color-text);
  overflow-wrap: anywhere;
}
.event-head__notice {
  margin-top: 12px;
}
.event-muted {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.event-none {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  margin: 12px 0 0;
  padding: 4px 0;
  border: 0;
  background: none;
  color: var(--color-text-muted);
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}
p.event-none {
  cursor: default;
}
.event-none__add {
  color: var(--color-brand);
}
.event-people,
.event-cites {
  display: grid;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}
.event-person {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: baseline;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid var(--color-divider);
}
.event-person:first-child {
  border-top: 0;
}
.event-person__name {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 8px;
  min-width: 0;
  font-size: 14px;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.event-person__name a,
.event-cite__title {
  color: var(--color-text-strong);
  text-decoration: none;
}
.event-person__name a:focus-visible,
.event-cite__title:focus-visible {
  color: var(--color-brand);
  text-decoration: underline;
}
@media (hover: hover) {
  .event-person__name a:hover,
  .event-cite__title:hover {
    color: var(--color-brand);
    text-decoration: underline;
  }
}
.event-person__life {
  font-size: 12.5px;
  font-weight: 400;
}
.event-person__role {
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.event-cites {
  gap: 0;
}
.event-cite {
  padding: 10px 0;
  border-top: 1px solid var(--color-divider);
}
.event-cite:first-child {
  border-top: 0;
}
.event-cite__source {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  font-size: 13.5px;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.event-cite__meta {
  margin-top: 2px;
}
.event-cite__excerpt {
  margin: 6px 0 0;
  padding: 6px 10px;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  color: var(--color-text);
  background: var(--color-surface-inset);
  border-left: 3px solid var(--color-border-strong);
  border-radius: 0 6px 6px 0;
}
.event-text {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  color: var(--color-text);
}
.event-note {
  margin-top: 8px;
}
</style>
