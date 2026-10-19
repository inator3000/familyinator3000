<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NIcon } from 'naive-ui'
import {
  AddOutline,
  AlertCircle,
  GitNetworkOutline,
  HomeOutline,
  LocationOutline,
  LockClosed,
  PersonAddOutline,
  TrashOutline,
} from '@vicons/ionicons5'
import {
  ActionButton,
  ActionMenu,
  EmptyState,
  InlineNotice,
  InteractiveRow,
  LoadingState,
  ModalCard,
  PageCard,
  PageShell,
  SectionHeader,
  SoftButton,
  useMediaQuery,
} from '@inator/ui-kit'
import { isNotFoundFailure, requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type {
  Person,
  PersonEvent,
  PersonSummary,
  RelativeKind,
  Sex,
  Tree,
} from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import Portrait from '../../components/Portrait.vue'
import TreeCanvas from '../../components/TreeCanvas.vue'
import {
  childLabel,
  claimsOf,
  conflictTexts,
  familyDates,
  givenName,
  otherNameLabel,
  parentLabel,
  partnerLabel,
  shortName,
  siblingLabel,
  vitalText,
} from '../../lib/people'
import { familyScope } from '../../lib/treeScope'

const route = useRoute()
const router = useRouter()
const isMobile = useMediaQuery('(max-width: 767px)')

const id = computed(() => String(route.params.id ?? ''))
const person = shallowRef<Person | null>(null)
const tree = shallowRef<Tree | null>(null)
const homeId = ref<string | null>(null)
const loading = ref(true)
const failure = ref('')
const notFound = ref(false)
const adding = ref(false)
const target = ref<AddTarget>({ anchor: null, relation: null })
const confirming = ref(false)
const deleting = ref(false)
const deleteFailure = ref('')
const homeBusy = ref(false)
let generation = 0

async function load() {
  const mine = ++generation
  loading.value = true
  failure.value = ''
  notFound.value = false
  try {
    const [record, window, home] = await Promise.all([
      api.person(id.value),
      api.tree({ focus: id.value, up: 1, down: 1 }),
      api.homePerson(),
    ])
    if (mine !== generation) return
    person.value = record
    tree.value = familyScope(window)
    homeId.value = home.person?.id ?? null
  } catch (error) {
    if (mine !== generation) return
    if (isNotFoundFailure(error)) notFound.value = true
    else failure.value = requestFailureMessage(error, 'This person could not be loaded')
  } finally {
    if (mine === generation) loading.value = false
  }
}
watch(id, load, { immediate: true })

const p = computed(() => person.value)
const pronoun = computed(() => {
  const sex = p.value?.sex
  return sex === 'male' ? 'him' : sex === 'female' ? 'her' : 'them'
})
const conflicts = computed(() => (p.value ? conflictTexts(p.value) : []))
const ageChip = computed(() => {
  if (!p.value) return ''
  if (p.value.age_at_death !== null) return `Died at ${p.value.age_at_death}`
  if (p.value.living && p.value.age !== null) return `Age ${p.value.age}`
  return ''
})
const birthAlso = computed(() => {
  if (!p.value?.conflicts.includes('birth')) return []
  return claimsOf(p.value.events, 'birth')
    .filter((claim) => !claim.preferred)
    .map((claim) => claim.date?.start?.year ?? claim.date?.display)
    .filter(Boolean)
})
const missingParents = computed(() => {
  if (!p.value) return { father: false, mother: false }
  const birth = p.value.relatives.parents.find((family) =>
    family.parents.every((parent) => parent.relation === 'birth'),
  )
  const parents = birth?.parents ?? []
  if (parents.length >= 2) return { father: false, mother: false }
  const has = (sex: Sex) => parents.some((parent) => parent.person.sex === sex)
  const unknownSex = parents.some(
    (parent) => parent.person.sex !== 'male' && parent.person.sex !== 'female',
  )
  return {
    father: !has('male') && !(unknownSex && has('female')),
    mother: !has('female') && !(unknownSex && has('male')),
  }
})
const familySummary = computed(() => {
  if (!p.value) return ''
  const r = p.value.relatives
  const parts: string[] = []
  const parentCount = r.parents.reduce((n, family) => n + family.parents.length, 0)
  if (parentCount) parts.push(parentCount === 1 ? 'one parent' : 'parents')
  else parts.push('parents unknown')
  const partners = r.families.filter((family) => family.partner).length
  if (partners) parts.push(partners === 1 ? 'partner' : `${partners} partners`)
  const children = r.families.reduce((n, family) => n + family.children.length, 0)
  if (children) parts.push(children === 1 ? 'one child' : `${children} children`)
  const halves = r.siblings.filter((s) => s.kind === 'half').length
  const siblings = r.siblings.length - halves
  if (siblings) parts.push(siblings === 1 ? 'a sibling' : `${siblings} siblings`)
  if (halves) parts.push(halves === 1 ? 'a half-sibling' : `${halves} half-siblings`)
  return parts
    .map((part, i) => (i ? part : part.charAt(0).toUpperCase() + part.slice(1)))
    .join(' · ')
})

// -- events -------------------------------------------------------------------

interface TimelineItem {
  event: PersonEvent
  others: { name: string; role: string }[]
  also: PersonEvent[]
}
const timeline = computed<TimelineItem[]>(() => {
  if (!p.value) return []
  const record = p.value
  const competing = new Set(record.conflicts)
  const items: TimelineItem[] = []
  for (const event of record.events) {
    if (
      competing.has(event.type) &&
      !event.family &&
      event.role === 'principal' &&
      !event.preferred
    )
      continue
    const also =
      competing.has(event.type) && event.preferred && !event.family
        ? claimsOf(record.events, event.type).filter((claim) => claim.id !== event.id)
        : []
    const others = event.family
      ? event.family.partner_name
        ? [{ name: event.family.partner_name, role: 'with' }]
        : []
      : event.participants
          .filter((participant) => participant.person_id !== record.id)
          .map((participant) => ({ name: participant.display_name, role: participant.role }))
    items.push({ event, others, also })
  }
  const key = (item: TimelineItem) => item.event.date?.sort_key ?? Number.MAX_SAFE_INTEGER
  return items.sort((a, b) => key(a) - key(b))
})
const ROLE: Record<string, string> = {
  witness: 'witness',
  godparent: 'godparent',
  officiant: 'officiant',
  informant: 'informant',
  other: 'also',
  principal: 'with',
}
function othersText(item: TimelineItem): string {
  return item.others.map((other) => `${ROLE[other.role] ?? other.role} ${other.name}`).join(' · ')
}

// -- actions ------------------------------------------------------------------

function openAdd(relation: RelativeKind, sex: Sex | null = null) {
  if (!p.value) return
  target.value = { anchor: { id: p.value.id, name: p.value.display_name }, relation, sex }
  adding.value = true
}
function addRelative() {
  openAdd(missingParents.value.father || missingParents.value.mother ? 'parent' : 'child')
}
async function setHome() {
  if (!p.value) return
  homeBusy.value = true
  try {
    const answer = await api.setHomePerson(p.value.id)
    homeId.value = answer.person?.id ?? null
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The home person could not be set')
  } finally {
    homeBusy.value = false
  }
}
const deleteText = computed(() => {
  if (!p.value) return ''
  const record = p.value
  const own = record.events.filter(
    (event) =>
      !event.family &&
      event.participants
        .filter((x) => x.role === 'principal')
        .every((x) => x.person_id === record.id),
  ).length
  const links = record.relatives.parents.length + record.relatives.families.length
  const parts = []
  parts.push(
    `${own} ${own === 1 ? 'event' : 'events'} only ${pronoun.value === 'them' ? 'they' : pronoun.value === 'him' ? 'he' : 'she'} took part in`,
  )
  parts.push(
    `${pronoun.value === 'them' ? 'their' : pronoun.value === 'him' ? 'his' : 'her'} names`,
  )
  if (links)
    parts.push(
      `${pronoun.value === 'them' ? 'their' : pronoun.value === 'him' ? 'his' : 'her'} place in ${links} ${links === 1 ? 'family' : 'families'}`,
    )
  return `${parts.join(', ')} go with ${pronoun.value}. Relatives stay in the tree; a family left with nobody in it goes too.`
})
async function remove() {
  if (!p.value) return
  deleting.value = true
  deleteFailure.value = ''
  try {
    await api.deletePerson(p.value.id)
    confirming.value = false
    void router.push('/people')
  } catch (error) {
    deleteFailure.value = requestFailureMessage(error, 'The person could not be deleted')
  } finally {
    deleting.value = false
  }
}
const menu = [{ label: 'Delete person', key: 'delete' }]
function onMenu(key: string | number) {
  if (key === 'delete') confirming.value = true
}
function saved(added: PersonSummary) {
  void added
  void load()
}
function openPerson(personId: string) {
  if (personId !== id.value) void router.push(`/person/${personId}`)
}
function onMiniExpand(request: { personId: string }) {
  void router.push({ path: '/tree', query: { focus: request.personId } })
}
function miniAddParents(request: { childId: string; sex: 'male' | 'female' | null }) {
  if (request.childId === id.value) openAdd('parent', request.sex)
}
</script>

<template>
  <PageShell :padding-bottom="48">
    <LoadingState v-if="loading && !p" label="Loading…" />
    <PageCard v-else-if="notFound">
      <EmptyState title="Not in the archive" description="This person may have been deleted.">
        <template #actions><ActionButton to="/people">All people</ActionButton></template>
      </EmptyState>
    </PageCard>
    <InlineNotice v-else-if="failure && !p" tone="error">{{ failure }}</InlineNotice>

    <template v-else-if="p">
      <PageCard class="person-head">
        <div class="person-head__row">
          <Portrait :id="p.id" :size="isMobile ? 72 : 96" shape="rounded" />
          <div class="person-head__copy">
            <div class="person-head__eyebrow">
              Person<template v-if="p.birth_surname !== 'unknown'">
                · {{ p.birth_surname }} family</template
              >
            </div>
            <h1 class="person-head__name">
              {{ p.display_name
              }}<span v-if="!p.surname" class="person-head__unknown"> · surname unknown</span>
            </h1>
            <div v-for="name in p.other_names" :key="name.display" class="person-head__other">
              {{ name.display }} <span class="person-head__type">· {{ otherNameLabel(name) }}</span>
            </div>
            <div class="person-head__life">
              <div v-if="p.birth">
                b. {{ vitalText(p.birth) }}
                <span v-for="year in birthAlso" :key="String(year)" class="person-head__or"
                  >or {{ year }}</span
                >
              </div>
              <div v-if="p.death">d. {{ vitalText(p.death) }}</div>
              <div v-if="!p.birth && !p.death" class="person-head__dim">No dates recorded</div>
            </div>
            <div class="fam-chip-row person-head__chips">
              <span v-if="homeId === p.id" class="fam-chip fam-chip--brand">
                <n-icon :component="HomeOutline" />Home person
              </span>
              <span v-if="p.living" class="fam-chip fam-chip--living"
                ><n-icon :component="LockClosed" />Living</span
              >
              <span v-for="text in conflicts" :key="text" class="fam-chip fam-chip--conflict">
                <n-icon :component="AlertCircle" />{{ text }}
              </span>
              <span v-if="p.approx" class="fam-chip">Dates approximate</span>
              <span v-if="ageChip" class="fam-chip">{{ ageChip }}</span>
              <span v-if="p.occupation" class="fam-chip">{{ p.occupation }}</span>
            </div>
          </div>
          <div class="person-head__actions">
            <SoftButton size="small" :to="{ path: '/tree', query: { focus: p.id } }">
              <template #icon><n-icon :component="GitNetworkOutline" /></template>Open in tree
            </SoftButton>
            <ActionButton size="small" @click="addRelative">
              <template #icon><n-icon :component="PersonAddOutline" /></template>Add relative
            </ActionButton>
            <SoftButton v-if="homeId !== p.id" size="small" :loading="homeBusy" @click="setHome">
              <template #icon><n-icon :component="HomeOutline" /></template>Set as home person
            </SoftButton>
            <ActionMenu :options="menu" aria-label="More actions" @select="onMenu" />
          </div>
        </div>
        <div v-if="tree" class="person-mini">
          <TreeCanvas
            :tree="tree"
            mode="mini"
            :compact="isMobile"
            :selected="p.id"
            @select="openPerson"
            @refocus="openPerson"
            @add-parents="miniAddParents"
            @expand="onMiniExpand"
          />
          <div class="person-mini__foot">
            <span class="person-mini__legend">{{ familySummary }}</span>
          </div>
        </div>
      </PageCard>

      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>

      <div class="fam-grid fam-grid--wide">
        <div class="fam-stack">
          <PageCard>
            <SectionHeader title="Events" :hint="String(timeline.length)" size="sm" />
            <p v-if="!timeline.length" class="person-note">No events recorded yet.</p>
            <ol v-else class="timeline">
              <li
                v-for="item in timeline"
                :key="item.event.id"
                class="timeline__item"
                :class="{ 'timeline__item--conflict': item.also.length }"
              >
                <div class="timeline__date">{{ item.event.date?.display ?? 'no date' }}</div>
                <div class="timeline__dot" aria-hidden="true" />
                <div class="timeline__body">
                  <div class="timeline__head">
                    <span class="timeline__type">{{ item.event.label }}</span>
                    <span v-if="item.others.length" class="timeline__people fam-ellipsis">{{
                      othersText(item)
                    }}</span>
                  </div>
                  <div v-if="item.event.place_text" class="timeline__place">
                    <n-icon :component="LocationOutline" size="12" />{{ item.event.place_text }}
                  </div>
                  <div v-if="item.event.description" class="timeline__text">{{
                    item.event.description
                  }}</div>
                  <div v-for="claim in item.also" :key="claim.id" class="timeline__also">
                    <n-icon :component="AlertCircle" size="13" />
                    also recorded: <b>{{ claim.date?.display ?? 'no date' }}</b>
                    <template v-if="claim.place_text">, {{ claim.place_text }}</template>
                    <template v-if="claim.note"> · {{ claim.note }}</template>
                  </div>
                </div>
              </li>
            </ol>
          </PageCard>
          <PageCard v-if="p.biography">
            <SectionHeader title="Biography" size="sm" />
            <p class="person-bio">{{ p.biography }}</p>
          </PageCard>
        </div>

        <div class="fam-stack">
          <PageCard>
            <SectionHeader title="Relatives" size="sm">
              <template #actions>
                <SoftButton size="tiny" @click="addRelative">
                  <template #icon><n-icon :component="AddOutline" /></template>Add
                </SoftButton>
              </template>
            </SectionHeader>
            <div class="fam-rows person-rel">
              <template v-for="family in p.relatives.parents" :key="family.family_id">
                <InteractiveRow
                  v-for="parent in family.parents"
                  :key="`${family.family_id}-${parent.person.id}`"
                  @activate="openPerson(parent.person.id)"
                >
                  <template #leading><Portrait :id="parent.person.id" :size="32" /></template>
                  <span class="fam-row-title fam-ellipsis">{{ shortName(parent.person) }}</span>
                  <span class="fam-row-sub fam-ellipsis">
                    {{ parentLabel(parent.person.sex, parent.relation) }}
                    ·
                    <span class="fam-years">{{ parent.person.lifespan }}</span>
                  </span>
                  <template v-if="parent.person.living" #trailing
                    ><n-icon class="person-lock" :component="LockClosed" /></template
                  >
                </InteractiveRow>
              </template>
              <div v-if="missingParents.father || missingParents.mother" class="person-ghosts">
                <button
                  v-if="missingParents.father"
                  type="button"
                  class="person-ghost"
                  @click="openAdd('parent', 'male')"
                >
                  <n-icon :component="AddOutline" size="14" />Add father
                </button>
                <button
                  v-if="missingParents.mother"
                  type="button"
                  class="person-ghost"
                  @click="openAdd('parent', 'female')"
                >
                  <n-icon :component="AddOutline" size="14" />Add mother
                </button>
              </div>

              <template v-for="family in p.relatives.families" :key="family.family_id">
                <InteractiveRow v-if="family.partner" @activate="openPerson(family.partner.id)">
                  <template #leading><Portrait :id="family.partner.id" :size="32" /></template>
                  <span class="fam-row-title fam-ellipsis">{{ shortName(family.partner) }}</span>
                  <span class="fam-row-sub fam-ellipsis">
                    {{ partnerLabel(family.partner.sex, family.kind) }}
                    <template v-if="familyDates(family)"> · {{ familyDates(family) }}</template>
                    ·
                    <span class="fam-years">{{ family.partner.lifespan }}</span>
                  </span>
                  <template v-if="family.partner.living" #trailing
                    ><n-icon class="person-lock" :component="LockClosed" /></template
                  >
                </InteractiveRow>
                <div v-else-if="family.children.length" class="person-rel__group">Children</div>
                <InteractiveRow
                  v-for="child in family.children"
                  :key="`${family.family_id}-${child.person.id}`"
                  :indent="family.partner ? 1 : 0"
                  @activate="openPerson(child.person.id)"
                >
                  <template #leading><Portrait :id="child.person.id" :size="28" /></template>
                  <span class="fam-row-title fam-ellipsis">{{ shortName(child.person) }}</span>
                  <span class="fam-row-sub fam-ellipsis">
                    {{ childLabel(child.person.sex, child.relation) }}
                    ·
                    <span class="fam-years">{{ child.person.lifespan }}</span>
                  </span>
                  <template v-if="child.person.living" #trailing
                    ><n-icon class="person-lock" :component="LockClosed" /></template
                  >
                </InteractiveRow>
              </template>

              <InteractiveRow
                v-for="sibling in p.relatives.siblings"
                :key="`s-${sibling.family_id}-${sibling.person.id}`"
                @activate="openPerson(sibling.person.id)"
              >
                <template #leading><Portrait :id="sibling.person.id" :size="32" /></template>
                <span class="fam-row-title fam-ellipsis">{{ shortName(sibling.person) }}</span>
                <span class="fam-row-sub fam-ellipsis">
                  {{ siblingLabel(sibling) }}
                  · <span class="fam-years">{{ sibling.person.lifespan }}</span>
                </span>
                <template v-if="sibling.person.living" #trailing
                  ><n-icon class="person-lock" :component="LockClosed" /></template
                >
              </InteractiveRow>
              <p
                v-if="!p.relatives.parents.length && !p.relatives.families.length && !p.relatives.siblings.length"
                class="person-note"
              >
                No relatives yet: add {{ givenName(p) }}'s parents, partner or children.
              </p>
            </div>
          </PageCard>
        </div>
      </div>
    </template>

    <AddPersonDrawer v-model:show="adding" :target="target" @saved="saved" />
    <ModalCard
      :show="confirming"
      :title="`Delete ${p?.display_name ?? 'person'}?`"
      size="compact"
      :busy="deleting"
      @update:show="(value: boolean) => (confirming = value)"
    >
      <p class="person-confirm">{{ deleteText }}</p>
      <InlineNotice v-if="deleteFailure" tone="error">{{ deleteFailure }}</InlineNotice>
      <template #footer>
        <div class="person-confirm__foot">
          <SoftButton size="medium" @click="confirming = false">Cancel</SoftButton>
          <SoftButton size="medium" tone="danger" :loading="deleting" @click="remove">
            <template #icon><n-icon :component="TrashOutline" /></template>Delete
          </SoftButton>
        </div>
      </template>
    </ModalCard>
  </PageShell>
</template>

<style scoped>
.person-head__row {
  display: flex;
  gap: 18px;
  align-items: flex-start;
}
.person-head__copy {
  flex: 1 1 auto;
  min-width: 0;
}
.person-head__eyebrow {
  font-size: 11px;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--color-text-dim);
}
.person-head__name {
  margin: 3px 0 0;
  font-size: 22px;
  font-weight: 700;
  line-height: 1.2;
  overflow-wrap: anywhere;
}
.person-head__unknown {
  font-size: 15px;
  font-weight: 400;
  color: var(--color-text-muted);
  white-space: nowrap;
}
.person-head__other {
  margin-top: 2px;
  font-size: 13.5px;
  color: var(--color-text-muted);
  overflow-wrap: anywhere;
}
.person-head__type,
.person-head__dim {
  color: var(--color-text-dim);
}
.person-head__life {
  margin-top: 8px;
  font-size: 13.5px;
  line-height: 1.5;
}
.person-head__or {
  display: inline-flex;
  margin: 0 2px 0 6px;
  padding: 0 6px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 18px;
  color: var(--fam-conflict);
  background: var(--fam-conflict-soft);
  border: 1px solid var(--fam-conflict-ring);
  border-radius: 5px;
  vertical-align: 1px;
}
.person-head__chips {
  margin-top: 10px;
}
.person-head__actions {
  display: flex;
  flex: 0 0 auto;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
  max-width: 46%;
}
.person-mini {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--color-divider);
}
.person-mini__foot {
  margin-top: 8px;
  font-size: 12px;
  color: var(--color-text-dim);
}
.person-note {
  margin: 10px 0 2px;
  font-size: 13px;
  color: var(--color-text-muted);
}
.person-bio {
  margin: 10px 0 0;
  font-size: 13.5px;
  line-height: 1.55;
  white-space: pre-line;
}
.person-rel {
  margin: 6px -6px 0;
}
.person-rel__group {
  margin: 8px 6px 2px;
  font-size: 11px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--color-text-dim);
}
.person-lock {
  color: var(--fam-living);
}
.person-ghosts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin: 8px 6px;
}
.person-ghost {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 34px;
  font: inherit;
  font-size: 12.5px;
  color: var(--color-text-muted);
  background: transparent;
  border: 1px dashed #46465a;
  border-radius: 9px;
  cursor: pointer;
}
.person-ghost:hover,
.person-ghost:focus-visible {
  color: var(--color-text-strong);
  border-color: var(--color-brand);
  background: var(--color-brand-soft);
}
.person-confirm {
  margin: 0 0 12px;
  font-size: 13.5px;
  line-height: 1.5;
}
.person-confirm__foot {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.timeline {
  margin: 12px 0 0;
  padding: 0;
  list-style: none;
}
.timeline__item {
  position: relative;
  display: grid;
  grid-template-columns: 92px 16px minmax(0, 1fr);
  gap: 0 8px;
  padding-bottom: 16px;
}
.timeline__item:last-child {
  padding-bottom: 0;
}
.timeline__item::before {
  content: '';
  position: absolute;
  left: calc(92px + 8px + 7px);
  top: 14px;
  bottom: -2px;
  width: 2px;
  background: var(--color-divider);
}
.timeline__item:last-child::before {
  display: none;
}
.timeline__date {
  padding-top: 2px;
  overflow: hidden;
  font-size: 12px;
  color: var(--color-text-muted);
  white-space: nowrap;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}
.timeline__dot {
  position: relative;
  z-index: 1;
  width: 10px;
  height: 10px;
  margin: 5px 3px;
  border-radius: 50%;
  background: var(--color-brand);
}
.timeline__item--conflict .timeline__dot {
  background: var(--fam-conflict);
}
.timeline__body {
  min-width: 0;
}
.timeline__head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}
.timeline__type {
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
}
.timeline__people {
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.timeline__place {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 2px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.timeline__text {
  margin-top: 3px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.timeline__also {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  width: fit-content;
  margin-top: 6px;
  padding: 2px 8px;
  font-size: 12px;
  color: #e8c7bb;
  background: var(--fam-conflict-soft);
  border: 1px solid var(--fam-conflict-ring);
  border-radius: 6px;
}
.timeline__also b {
  color: var(--fam-conflict);
}

@media (max-width: 767px) {
  .person-head__row {
    flex-wrap: wrap;
    gap: 14px;
  }
  .person-head__copy {
    flex-basis: calc(100% - 90px);
  }
  .person-head__name {
    font-size: 19px;
  }
  .person-head__actions {
    justify-content: flex-start;
    max-width: none;
    width: 100%;
  }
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
  .timeline__head {
    flex-wrap: wrap;
  }
}
</style>
