<script setup lang="ts">
import MediaStrip from '../../components/MediaStrip.vue'
import SourceBadge from '../../components/SourceBadge.vue'
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ActionMenu,
  Button,
  Card,
  CardContent,
  CardHeader,
  EmptyState,
  Icon,
  InlineNotice,
  Loading,
  Modal,
  ModalFooter,
  PageShell,
  Eyebrow,
  LoadFailure,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { isApiError, isNotFoundFailure, requestFailureMessage } from '@inator3000/ui-kit/api'
import { api } from '../../api/client'
import type { SourceRecord } from '../../api/contracts'
import PlaceLines from '../../components/PlaceLines.vue'
import SourceDrawer from '../../components/SourceDrawer.vue'
import { eventPath } from '../../lib/events'
import { count } from '../../lib/people'
import { isWebLink, qualityLabel, sourceKindIcon, sourceKindLabel } from '../../lib/sources'
import { useIsMobile } from '../../lib/viewport'
import { useAuthStore } from '../../stores/auth'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()
// A viewer reads: no page offers what the server would refuse.
const auth = useAuthStore()

const route = useRoute()
const router = useRouter()
const isMobile = useIsMobile()

const id = computed(() => String(route.params.id ?? ''))
const source = shallowRef<SourceRecord | null>(null)
const loading = ref(true)
const failure = ref('')
const notFound = ref(false)
const editing = ref(false)
const confirming = ref(false)
const deleteFailure = ref('')
let generation = 0

async function load() {
  const mine = ++generation
  loading.value = true
  failure.value = ''
  notFound.value = false
  try {
    const record = await api.source(id.value)
    if (mine !== generation) return
    source.value = record
  } catch (error) {
    if (mine !== generation) return
    if (isNotFoundFailure(error)) notFound.value = true
    else failure.value = requestFailureMessage(error, 'This source could not be loaded')
  } finally {
    if (mine === generation) loading.value = false
  }
}
watch(
  id,
  () => {
    source.value = null
    void load()
  },
  { immediate: true },
)

const s = computed(() => source.value)
const repository = computed(() => {
  const repo = s.value?.repository
  if (!repo) return ''
  return repo.short_name ? `${repo.name} · ${repo.short_name}` : repo.name
})
const details = computed(() => {
  const record = s.value
  if (!record) return []
  return [
    { label: 'Author', value: record.author },
    { label: 'Repository', value: repository.value },
    { label: 'Call number', value: record.call_number },
    { label: 'Date', value: record.date?.display },
  ].filter((row): row is { label: string; value: string } => !!row.value)
})
const summary = computed(() => {
  const record = s.value
  if (!record?.citations) return 'Not cited yet'
  return `${count(record.citations, 'citation', 'citations')} · ${count(record.people, 'person', 'people')}`
})

/** Each citation once (a family's shows under both partners), with everyone it is about. */
const going = computed(() => {
  const byCitation = new Map<string, { people: string[]; label: string }>()
  for (const person of s.value?.shows ?? []) {
    for (const fact of person.facts) {
      const entry = byCitation.get(fact.citation.id)
      if (entry) entry.people.push(person.display_name)
      else byCitation.set(fact.citation.id, { people: [person.display_name], label: fact.label })
    }
  }
  return [...byCitation.values()].map((entry) => `${entry.people.join(', ')} — ${entry.label}`)
})
const deleteText = computed(() => {
  const record = s.value
  if (!record) return ''
  if (!record.citations) return `${record.label} goes. Nothing cites it.`
  const citations = count(record.citations, 'citation', 'citations')
  return `${record.label} and its ${citations} go:`
})

function isCited(error: unknown): boolean {
  if (!isApiError(error) || error.status !== 409) return false
  const detail = (error.body as { detail?: { code?: string } } | null)?.detail
  return detail?.code === 'source.cited'
}

const { pending: deleting, run: remove } = useAsyncAction(async () => {
  const record = s.value
  if (!record) return
  deleteFailure.value = ''
  try {
    await api.deleteSource(record.id, record.citations)
    confirming.value = false
    void router.push('/sources')
  } catch (error) {
    if (isCited(error)) {
      // Cited or uncited since the page loaded: show what would go now and ask again.
      deleteFailure.value =
        'Its citations changed meanwhile. The list is updated; delete again to confirm.'
      await load()
    } else {
      deleteFailure.value = requestFailureMessage(error, 'The source could not be deleted')
    }
  }
})

/** The header's actions, as on a place's page; on a phone they sit in "...". */
const menu = [
  { label: 'Edit', key: 'edit' },
  { label: 'Delete', key: 'delete' },
]
function onMenu(key: string | number) {
  if (key === 'edit') editing.value = true
  else if (key === 'delete') confirming.value = true
}

function saved(record: SourceRecord) {
  source.value = record
}
</script>

<template>
  <PageShell :padding-bottom="48">
    <Loading v-if="loading && !s" label="Loading…" />
    <Card v-else-if="notFound">
      <EmptyState title="Not in the archive" description="This source may have been deleted.">
        <template #actions><Button variant="primary" to="/sources">All sources</Button></template>
      </EmptyState>
    </Card>
    <LoadFailure v-else-if="failure && !s" :message="failure" :retrying="loading" @retry="load" />

    <div v-else-if="s" class="fam-stack">
      <Card
        ><CardContent padding="even">
          <div class="source-head" :class="{ 'source-head--phone': isMobile }">
            <span class="source-head__icon" aria-hidden="true">
              <Icon :size="22"><component :is="sourceKindIcon(s.kind)" /></Icon>
            </span>
            <div class="source-head__copy">
              <div class="source-head__lead">
                <Eyebrow>Source · {{ sourceKindLabel(s.kind) }}</Eyebrow>
                <h1 class="source-head__title">
                  <SourceBadge class="source-head__label" :source="s" :link="false" />
                  {{ s.title }}
                </h1>
              </div>
              <!-- A phone: only the eyebrow and the title beside the icon; this runs the card's
                 full width under them. -->
              <div class="source-head__more">
                <div class="source-head__summary">{{ summary }}</div>
              </div>
            </div>
            <div v-if="auth.canWrite" class="source-head__actions">
              <ActionMenu
                v-if="isMobile"
                variant="quiet"
                :options="menu"
                aria-label="Source actions"
                :disabled="archive.active"
                @select="onMenu"
              />
              <template v-else>
                <Button
                  variant="quiet"
                  icon-only
                  size="medium"
                  aria-label="Edit"
                  title="Edit"
                  :disabled="archive.active"
                  @click="editing = true"
                  ><template #icon
                    ><Icon><component :is="icons.edit" /></Icon></template
                  ></Button
                >
                <Button
                  variant="quiet"
                  icon-only
                  size="medium"
                  tone="danger"
                  aria-label="Delete"
                  title="Delete"
                  :disabled="archive.active"
                  @click="confirming = true"
                  ><template #icon
                    ><Icon><component :is="icons.delete" /></Icon></template
                  ></Button
                >
              </template>
            </div>
          </div>
          <dl
            v-if="details.length || s.place || s.place_text || s.url"
            class="source-head__details"
          >
            <template v-for="row in details" :key="row.label">
              <dt>{{ row.label }}</dt>
              <dd>{{ row.value }}</dd>
            </template>
            <template v-if="s.place || s.place_text">
              <dt>Place</dt>
              <dd><PlaceLines :place="s.place" :text="s.place_text" /></dd>
            </template>
            <template v-if="s.url">
              <dt>Link</dt>
              <dd>
                <a
                  v-if="isWebLink(s.url)"
                  class="source-head__link"
                  :href="s.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  >{{ s.url }}<Icon :size="13"><component :is="icons.external" /></Icon></a
                >
                <template v-else>{{ s.url }}</template>
              </dd>
            </template>
          </dl>
        </CardContent></Card
      >

      <Card>
        <CardHeader title="Scans" :hint="s.media.length ? String(s.media.length) : ''" />
        <CardContent
          ><MediaStrip
            :media="s.media"
            :target="{ source_id: s.id }"
            :of="`${s.label} · ${s.title}`"
            @changed="load"
          /></CardContent
        >
      </Card>

      <Card>
        <CardHeader title="What this source shows" :aside="summary" />
        <CardContent class="source-shows">
          <p v-if="!s.shows.length" class="source-muted">
            Nothing cites it yet.<template v-if="auth.canWrite">
              Cite it from an event, a name or a family.</template
            >
          </p>
          <section v-for="person in s.shows" :key="person.person_id" class="source-person">
            <h2 class="source-person__name">
              <router-link :to="`/people/${person.person_id}`">{{
                person.display_name
              }}</router-link>
              <span class="fam-years source-person__life">{{ person.lifespan }}</span>
            </h2>
            <ul class="source-facts">
              <li v-for="fact in person.facts" :key="fact.citation.id" class="source-fact">
                <div class="source-fact__label">
                  <router-link
                    v-if="fact.citation.target.event_id"
                    class="fam-quiet-link"
                    :to="eventPath(fact.citation.target.event_id)"
                    >{{
                      fact.label
                    }}</router-link
                  >
                  <template v-else>{{ fact.label }}</template>
                </div>
                <div
                  v-if="fact.citation.page || fact.citation.quality"
                  class="fam-row-sub source-fact__meta"
                >
                  {{
                    [fact.citation.page, qualityLabel(fact.citation.quality)].filter(Boolean).join(' · ')
                  }}
                </div>
                <blockquote v-if="fact.citation.excerpt" class="source-fact__excerpt">{{
                  fact.citation.excerpt
                }}</blockquote>
                <p v-if="fact.citation.note" class="source-fact__note">{{ fact.citation.note }}</p>
              </li>
            </ul>
          </section></CardContent
        >
      </Card>

      <Card v-if="s.note">
        <CardHeader title="Note" />
        <CardContent><p class="source-note">{{ s.note }}</p></CardContent>
      </Card>
    </div>

    <SourceDrawer v-if="s" v-model:show="editing" :source="s" @saved="saved" />
    <Modal
      :show="confirming"
      :title="s ? `Delete ${s.label}?` : 'Delete source?'"
      size="compact"
      :busy="deleting"
      @update:show="(value: boolean) => (confirming = value)"
    >
      <p class="source-confirm">{{ deleteText }}</p>
      <ul v-if="going.length" class="source-confirm__list">
        <li v-for="line in going" :key="line">{{ line }}</li>
      </ul>
      <p class="source-confirm">The facts and people stay; its repository stays.</p>
      <InlineNotice v-if="deleteFailure" tone="error">{{ deleteFailure }}</InlineNotice>
      <template #footer>
        <ModalFooter>
          <Button :disabled="deleting" @click="confirming = false">Cancel</Button>
          <Button tone="danger" :loading="deleting" :disabled="archive.active" @click="remove">
            <template #icon
              ><Icon><component :is="icons.delete" /></Icon></template
            >Delete
          </Button>
        </ModalFooter>
      </template>
    </Modal>
  </PageShell>
</template>

<style scoped>
.source-shows > :first-child,
.source-shows > .source-person:first-child {
  margin-top: 0;
}
.source-head {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}
.source-head__icon {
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
.source-head__copy {
  flex: 1 1 auto;
  min-width: 0;
}
.source-head__title {
  margin: 4px 0 0;
  font-size: 20px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--color-text-strong);
  overflow-wrap: anywhere;
}
.source-head__label {
  margin-right: 6px;
  vertical-align: 3px;
}
.source-head__summary {
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.source-head__details {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 6px 16px;
  margin: 16px 0 0;
  font-size: 13.5px;
}
.source-head__details dt {
  color: var(--color-text-muted);
}
.source-head__details dd {
  margin: 0;
  color: var(--color-text);
  overflow-wrap: anywhere;
}
.source-head__link {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  color: var(--color-brand);
  text-decoration: none;
  overflow-wrap: anywhere;
}
.source-head__link:hover,
.source-head__link:focus-visible {
  text-decoration: underline;
}
/* A phone: the icon, the eyebrow and the title in a row beside the actions; the rest of the
   header under them at the card's full width. */
.source-head--phone {
  display: grid;
  grid-template-areas:
    'media lead actions'
    'more more more';
  grid-template-columns: auto minmax(0, 1fr) auto;
  column-gap: 14px;
}
.source-head--phone .source-head__icon {
  grid-area: media;
}
.source-head--phone .source-head__copy {
  display: contents;
}
.source-head--phone .source-head__lead {
  grid-area: lead;
}
.source-head--phone .source-head__more {
  grid-area: more;
  margin-top: 10px;
}
.source-head--phone .source-head__more > :first-child {
  margin-top: 0;
}
.source-head--phone .source-head__actions {
  grid-area: actions;
}
.source-head__actions {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
  align-items: center;
}
.source-muted {
  margin: 8px 0 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.source-person {
  padding: 12px 0;
  border-top: 1px solid var(--color-divider);
}
.source-person:first-of-type {
  margin-top: 8px;
}
.source-person__name {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  align-items: baseline;
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
}
.source-person__name a {
  color: var(--color-text-strong);
  text-decoration: none;
}
.source-person__name a:hover,
.source-person__name a:focus-visible {
  color: var(--color-brand);
  text-decoration: underline;
}
.source-person__life {
  font-size: 12.5px;
  font-weight: 400;
}
.source-facts {
  display: grid;
  gap: 10px;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}
.source-fact__label {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--color-text-strong);
}
.source-fact__excerpt {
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
.source-fact__note,
.source-note {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  color: var(--color-text);
}
.source-note {
  margin-top: 8px;
}
.source-confirm {
  margin: 0 0 12px;
  font-size: 13.5px;
  line-height: 1.5;
}
.source-confirm__list {
  margin: 0 0 12px;
  padding-left: 18px;
  font-size: 13px;
  line-height: 1.5;
}
</style>
