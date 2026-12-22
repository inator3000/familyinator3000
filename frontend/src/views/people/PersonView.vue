<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  Button,
  ActionMenu,
  CardAction,
  firstQueryValue,
  InlineNotice,
  Row,
  Modal,
  ModalFooter,
  Card,
  CardContent,
  CardRows,
  Icon,
  PageShell,
  CardHeader,
  ToneChip,
  requestFailureMessage,
  Eyebrow,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { api } from '../../api/client'
import type {
  Name,
  PartnerFamily,
  Person,
  PersonSummary,
  RelativeKind,
  Sex,
} from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import EditPersonDrawer from '../../components/EditPersonDrawer.vue'
import FamilyEventLinks from '../../components/FamilyEventLinks.vue'
import CloseFamilyToggle from '../../components/CloseFamilyToggle.vue'
import PersonEvents from '../../components/PersonEvents.vue'
import RecordPageState from '../../components/RecordPageState.vue'
import PersonPhotos from '../../components/PersonPhotos.vue'
import FamilyEditorDrawer from '../../components/FamilyEditorDrawer.vue'
import PersonMergeDialog from '../../components/PersonMergeDialog.vue'
import Portrait from '../../components/Portrait.vue'
import ProofChip from '../../components/ProofChip.vue'
import ResearchSuggestions from '../../components/ResearchSuggestions.vue'
import ProofMark from '../../components/ProofMark.vue'
import SourceBadge from '../../components/SourceBadge.vue'
import FamilyDiagram from '../../components/FamilyDiagram.vue'
import {
  count,
  childLabel,
  claimsOf,
  conflictTexts,
  givenName,
  headingName,
  otherNameLabel,
  parentLabel,
  parentsHeading,
  partnerLabel,
  shortName,
  siblingLabel,
  stepchildLabel,
  stepParentLabel,
  vitalText,
} from '../../lib/people'
import { placePath } from '../../lib/places'
import { citedSources, proofCounts } from '../../lib/proof'
import { PROOF_LABELS, sourceKindIcon, sourceKindLabel } from '../../lib/sources'
import {
  answerDismiss,
  missingParentsOf,
  type Suggestion,
  suggestionsFor,
} from '../../lib/suggestions'
import { useFamilyDiagram } from '../../lib/familyDiagram'
import { useAuthStore } from '../../stores/auth'
import { useTreeSettingsStore } from '../../stores/treeSettings'
import { useIsMobile, useOneColumn } from '../../lib/viewport'
import { useRecordPage } from '../../lib/recordPage'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

const route = useRoute()
const router = useRouter()
// The family diagram is drawn the way up the member's tree is.
const treeSettings = useTreeSettingsStore()
// A viewer reads: the Relatives card offers no "+", pencils or "Add father".
const auth = useAuthStore()
const isMobile = useIsMobile()
/** Below 900 px only the eyebrow and the name stand beside the portrait; the rest of the header
 * runs the card's full width under them. */
const stacked = useOneColumn()

/** The family diagram: the family card's window, on every width. */
const {
  tree,
  failure: familyFailure,
  retrying: familyRetrying,
  retry: retryFamily,
  fetch: fetchFamily,
  use: showFamily,
} = useFamilyDiagram()
const homeId = ref<string | null>(null)
/** An action on the page that the server refused; the record itself is there. */
const actionFailure = ref('')
/** In the member's own Close family; null while unknown (the heart waits). */
const inClose = ref<boolean | null>(null)
const {
  id,
  record: person,
  loading,
  failure,
  notFound,
  load,
} = useRecordPage<Person>({
  load: async (personId, request) => {
    const [record, family, home, close] = await Promise.all([
      api.person(personId, request),
      fetchFamily(personId, request),
      api.homePerson(),
      // The heart is the member's own list: its failure leaves the heart waiting, not the page.
      api.closeFamily().catch(() => null),
      treeSettings.ensure(),
    ])
    return {
      record,
      show: () => {
        inClose.value = close ? close.items.some((one) => one.id === record.id) : null
        showFamily(family)
        homeId.value = home.person?.id ?? null
      },
    }
  },
  failure: 'This person could not be loaded',
  title: (record) => record.display_name,
  path: (personId) => `/people/${personId}`,
  cleared: () => {
    inClose.value = null
    actionFailure.value = ''
  },
})
const adding = ref(false)
const editing = ref(false)
/** A research suggestion's value for the edit sheet; gone once the sheet closes. */
const editPrefill = ref<{ patronymic?: string; surname?: string } | null>(null)
watch(editing, (open) => {
  if (!open) editPrefill.value = null
})
const target = ref<AddTarget>({ anchor: null, relation: null })
const confirming = ref(false)
const deleteFailure = ref('')
const homeBusy = ref(false)
const events = ref<InstanceType<typeof PersonEvents> | null>(null)
const photos = ref<InstanceType<typeof PersonPhotos> | null>(null)
const editingFamily = ref(false)
const editedFamily = ref<string | null>(null)
const p = computed(() => person.value)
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
const missingParents = computed(() =>
  p.value ? missingParentsOf(p.value) : { father: false, mother: false },
)
// Next steps to take, so a viewer has none.
const suggestions = computed(() => (p.value && auth.canWrite ? suggestionsFor(p.value) : []))
const proof = computed(() =>
  p.value ? proofCounts(p.value) : { confirmed: 0, unconfirmed: 0, conflicting: 0 },
)
/** The first name is the display name (the heading); the rest are listed under it. */
const primaryName = computed(() => p.value?.names[0] ?? null)
const otherNames = computed(() => p.value?.names.slice(1) ?? [])
// The name wraps between its words (and after the hyphen of a double surname), never inside one.
// Its last word and its proof mark wrap together, so the mark never sits alone on a line.
const titleParts = computed(() => {
  const name = headingName(primaryName.value, p.value?.display_name ?? '')
  const words = name.split(/(?<=[\s-])/)
  const cut = p.value?.surname ? name.length - (words.at(-1)?.length ?? 0) : name.length
  return {
    head: name.slice(0, cut),
    tail: name.slice(cut),
    /** The longest word, by which the heading's size gives way on a narrow card. */
    longest: Math.max(...words.map((word) => word.trim().length), 1),
  }
})
/** A name cited many times has more marks than one line holds: those may wrap. */
const marksFit = (name: Name | null) =>
  !name || Number(name.proof === 'unconfirmed') + citedSources(name.citations).length < 3
const familySummary = computed(() => {
  if (!p.value) return ''
  const r = p.value.relatives
  const parents = r.parents.reduce((n, family) => n + family.parents.length, 0)
  const partners = r.families.filter((family) => family.partner).length
  const children = r.families.reduce((n, family) => n + family.children.length, 0)
  const halves = r.siblings.filter((s) => s.kind === 'half').length
  const siblings = r.siblings.length - halves
  const parts = [parents ? count(parents, 'parent', 'parents') : 'Parents unknown']
  if (partners) parts.push(count(partners, 'partner', 'partners'))
  if (children) parts.push(count(children, 'child', 'children'))
  if (siblings) parts.push(count(siblings, 'sibling', 'siblings'))
  if (halves) parts.push(count(halves, 'half-sibling', 'half-siblings'))
  return parts.join(' · ')
})
/** The Relatives card's Parents section: the parents, the missing ones to add, step-parents. */
const parentsShown = computed(() => {
  const r = p.value?.relatives
  if (!r) return false
  const ghosts = auth.canWrite && (missingParents.value.father || missingParents.value.mother)
  return Boolean(r.parents.length || r.step_parents.length || ghosts)
})
/** A family's section on the Relatives card is headed by the partner's role («Wife»). */
function familyHeading(family: PartnerFamily): string {
  if (family.partner) return partnerLabel(family.partner.sex, family.kind)
  return family.children.length ? 'Children' : 'Family'
}

// -- actions ------------------------------------------------------------------

function openAdd(relation: RelativeKind, sex: Sex | null = null) {
  if (!p.value || !auth.canWrite || archive.active) return
  target.value = { anchor: { id: p.value.id, name: p.value.display_name }, relation, sex }
  adding.value = true
}
function follow(suggestion: Suggestion) {
  const action = suggestion.action
  if (action.kind === 'event')
    events.value?.openEvent(action.eventId ? { eventId: action.eventId } : { type: action.type })
  else if (action.kind === 'source') events.value?.openEvent({ eventId: action.eventId })
  else if (action.kind === 'parents') openAdd('parent', action.sex)
  else if (action.kind === 'edit') {
    editPrefill.value = action.prefill ?? null
    editing.value = true
  } else if (action.kind === 'timeline')
    document.getElementById('person-events')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  else if (action.kind === 'photos') {
    document.getElementById('person-photos')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    if (action.upload) photos.value?.upload()
  } else if (action.kind === 'duplicate') {
    mergeInto.value = action.personId
    merging.value = true
  } else if (action.kind === 'sex') void setSex(action.sex)
  else {
    // The competing records sit on the timeline with their "Make preferred".
    const card = document.getElementById('person-events')
    card?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    card
      ?.querySelector<HTMLButtonElement>('.timeline__claim-actions button')
      ?.focus({ preventScroll: true })
  }
}
// The tree's research panel sends a suggestion whose action lives here (`?suggest=<key>`):
// once the record is shown it is followed, and the address drops it. One that saves (Set sex)
// waits for a tap: a link never writes, so the address only brings its card into view.
watch(suggestions, async (items) => {
  const key = firstQueryValue(route.query.suggest)
  if (!key || loading.value) return
  const { suggest: _suggest, ...rest } = route.query
  void router.replace({ query: rest })
  const item = items.find((suggestion) => suggestion.key === key)
  if (!item) return
  await nextTick()
  if (item.action.kind === 'sex')
    document
      .getElementById('person-suggestions')
      ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  else follow(item)
})
function addRelative() {
  openAdd(missingParents.value.father || missingParents.value.mother ? 'parent' : 'child')
}
async function setHome() {
  const record = p.value
  if (!record) return
  homeBusy.value = true
  try {
    const answer = await api.setHomePerson(record.id)
    homeId.value = answer.person?.id ?? null
  } catch (error) {
    if (id.value === record.id)
      actionFailure.value = requestFailureMessage(error, 'The home person could not be set')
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
  const [they, their, them] =
    record.sex === 'male'
      ? ['he', 'his', 'him']
      : record.sex === 'female'
        ? ['she', 'her', 'her']
        : ['they', 'their', 'them']
  const parts = [`${count(own, 'event', 'events')} only ${they} took part in`, `${their} names`]
  if (links) parts.push(`${their} place in ${count(links, 'family', 'families')}`)
  return `${parts.join(', ')} go with ${them}. Relatives stay in the tree; a family left with nobody in it goes too.`
})
const { pending: deleting, run: remove } = useAsyncAction(async () => {
  if (!p.value) return
  deleteFailure.value = ''
  try {
    await api.deletePerson(p.value.id)
    confirming.value = false
    void router.push('/people')
  } catch (error) {
    deleteFailure.value = requestFailureMessage(error, 'The person could not be deleted')
  }
})
/** The header's «…»: on a desktop the rare actions, on a phone every action (the header has
 * no buttons there). A viewer gets what a viewer may do: open the tree and set
 * their own home person. */
const menu = computed(() => {
  const items: { label: string; key: string; disabled?: boolean }[] = []
  const locked = archive.active
  if (isMobile.value) items.push({ label: 'Open in tree', key: 'tree' })
  if (isMobile.value && auth.canWrite) items.push({ label: 'Edit', key: 'edit', disabled: locked })
  if (p.value && homeId.value !== p.value.id)
    items.push({ label: 'Set as home person', key: 'home' })
  if (auth.canWrite)
    items.push(
      { label: 'Merge into another person…', key: 'merge', disabled: locked },
      { label: 'Delete person', key: 'delete', disabled: locked },
    )
  return items
})
const merging = ref(false)
/** A possible duplicate's comparison opens with that person picked. */
const mergeInto = ref<string | null>(null)
function onMenu(key: string | number) {
  if (key === 'tree' && p.value) void router.push({ path: '/tree', query: { focus: p.value.id } })
  else if (key === 'edit') editing.value = true
  else if (key === 'home') void setHome()
  else if (key === 'delete') confirming.value = true
  else if (key === 'merge') {
    mergeInto.value = null
    merging.value = true
  }
}
/** "Set sex": one tap saves it (the person update); the answer is the record without it. */
const { run: setSex } = useAsyncAction(async (sex: 'male' | 'female') => {
  const record = p.value
  if (!record) return
  actionFailure.value = ''
  try {
    edited(await api.updatePerson(record.id, { sex }))
  } catch (error) {
    if (id.value === record.id)
      actionFailure.value = requestFailureMessage(error, 'The sex could not be saved')
  }
})
/** "Not a duplicate", "Not needed", "Keep unknown": the answer is the record without that
 * suggestion. */
async function dismiss(suggestion: Suggestion) {
  const record = p.value
  if (!record) return
  actionFailure.value = ''
  try {
    const answer = await answerDismiss(record.id, suggestion)
    // The page may show someone else by now.
    if (id.value === record.id) person.value = answer
  } catch (error) {
    if (id.value === record.id)
      actionFailure.value = requestFailureMessage(error, 'The answer could not be saved')
  }
}
function merged(survivor: string) {
  if (survivor === id.value) void load()
  else void router.push(`/people/${survivor}`)
}
function saved(added: PersonSummary) {
  void added
  void load()
}
function edited(record: Person) {
  // The answer is the saved record; the tree and the relatives refetch around it.
  if (record.id === id.value) person.value = record
  void load()
}

function editFamily(familyId: string) {
  editedFamily.value = familyId
  editingFamily.value = true
}
function miniAddParents(request: { childId: string; sex: 'male' | 'female' | null }) {
  if (request.childId === id.value) openAdd('parent', request.sex)
}
</script>

<template>
  <PageShell>
    <RecordPageState
      :shown="!!p"
      :loading="loading"
      :failure="failure"
      :not-found="notFound"
      gone="This person may have been deleted."
      list="/people"
      list-label="All people"
      @retry="load"
    >
      <template v-if="p">
        <Card
          class="person-head"
          :class="{ 'person-head--stacked': stacked, 'person-head--phone': isMobile }"
          ><CardContent padding="even">
            <div class="person-head__row">
              <Portrait
                :id="p.id"
                :url="p.portrait_url"
                :size="isMobile ? 72 : 96"
                shape="rounded"
              />
              <div class="person-head__copy">
                <div class="person-head__lead">
                  <Eyebrow>
                    Person<template v-if="p.birth_surname !== 'unknown'">
                      · {{ p.birth_surname }} family</template
                    >
                  </Eyebrow>
                  <h1 class="person-head__name" :style="{ '--longest': titleParts.longest }">
                    {{ titleParts.head
                    }}<span :class="{ 'person-head__glue': marksFit(primaryName) }"
                      >{{ titleParts.tail
                      }}<span v-if="!p.surname" class="person-head__unknown">
                        · surname unknown</span
                      ><span
                        v-if="
                    primaryName &&
                    (primaryName.proof === 'unconfirmed' || primaryName.citations.length)
                  "
                        class="person-head__proof"
                      >
                        <ProofMark
                          v-if="primaryName.proof === 'unconfirmed'"
                          state="unconfirmed"
                          :label="`Name: ${PROOF_LABELS.unconfirmed.toLowerCase()}`"
                        />
                        <SourceBadge
                          v-for="source in citedSources(primaryName.citations)"
                          :key="source.id"
                          :source="source"
                        />
                      </span></span
                    >
                  </h1>
                </div>
                <!-- Below 900 px: only the eyebrow and the name beside the portrait; this runs the card's
                 full width under them. -->
                <div class="person-head__more">
                  <div v-for="name in otherNames" :key="name.id" class="person-head__other">
                    {{ name.display }}
                    <span :class="{ 'person-head__glue': marksFit(name) }"
                      ><span class="person-head__type"
                        >· {{ otherNameLabel(name, p.display_script) }}</span
                      ><span
                        v-if="name.proof === 'unconfirmed' || name.citations.length"
                        class="person-head__proof"
                      >
                        <ProofMark
                          v-if="name.proof === 'unconfirmed'"
                          state="unconfirmed"
                          :label="`Name: ${PROOF_LABELS.unconfirmed.toLowerCase()}`"
                        />
                        <SourceBadge
                          v-for="source in citedSources(name.citations)"
                          :key="source.id"
                          :source="source"
                        />
                      </span></span
                    >
                  </div>
                  <div class="person-head__life">
                    <div v-if="vitalText(p.birth) || birthAlso.length">
                      b. {{ vitalText(p.birth) || 'no date' }}
                      <ToneChip
                        v-for="year in birthAlso"
                        :key="String(year)"
                        class="person-head__or"
                        compact
                        color="var(--fam-conflict)"
                        >or {{ year }}</ToneChip
                      >
                    </div>
                    <div v-if="p.death">
                      {{
                        vitalText(p.death) ? `d. ${vitalText(p.death)}` : 'Died, no date recorded'
                      }}
                    </div>
                    <div
                      v-if="!vitalText(p.birth) && !birthAlso.length && !p.death"
                      class="person-head__dim"
                      >No dates recorded</div
                    >
                  </div>
                  <p v-if="p.places.length" class="person-head__places">
                    <span class="person-head__places-label">Places</span>
                    <template v-for="(place, index) in p.places" :key="place.id">
                      <!-- The arrow stays at the end of its line; the next place starts one. -->
                      <template v-if="index"
                        >&nbsp;<span class="person-head__arrow" aria-hidden="true">→</span>
                        {{ ' ' }}</template
                      >
                      <RouterLink class="fam-quiet-link" :to="placePath(place.id)">{{
                        place.full_name
                      }}</RouterLink>
                    </template>
                  </p>
                  <div class="fam-chip-row person-head__chips">
                    <ToneChip v-if="homeId === p.id" compact tone="brand">
                      <template #leading
                        ><Icon aria-hidden="true"><component :is="icons.home" /></Icon></template
                      >Home person
                    </ToneChip>
                    <ToneChip v-if="p.living" compact dot color="var(--fam-living)"
                      >Living</ToneChip
                    >
                    <ToneChip
                      v-for="text in conflicts"
                      :key="text"
                      compact
                      color="var(--fam-conflict)"
                    >
                      <template #leading
                        ><Icon aria-hidden="true"><component :is="icons.alert" /></Icon></template
                      >
                      {{ text }}
                    </ToneChip>
                    <ProofChip
                      v-if="proof.confirmed"
                      state="confirmed"
                      :label="count(proof.confirmed, 'fact confirmed', 'facts confirmed')"
                    />
                    <ProofChip
                      v-if="proof.unconfirmed"
                      state="unconfirmed"
                      :label="count(proof.unconfirmed, 'without a source', 'without a source')"
                    />
                    <ToneChip v-if="p.approx" compact>Dates approximate</ToneChip>
                    <ToneChip v-if="ageChip" compact>{{ ageChip }}</ToneChip>
                    <ToneChip v-if="p.occupation" compact>{{ p.occupation }}</ToneChip>
                  </div>
                </div>
              </div>
              <!-- A desktop: the two everyday actions as icons, the rest in «…». A phone: only «…»,
               in the card's top-right corner. -->
              <div v-if="isMobile" class="person-head__corner">
                <CloseFamilyToggle v-model="inClose" :person-id="p.id" />
                <ActionMenu
                  variant="quiet"
                  :options="menu"
                  aria-label="More actions"
                  :disabled="homeBusy"
                  @select="onMenu"
                />
              </div>
              <div v-else class="person-head__actions">
                <CloseFamilyToggle v-model="inClose" :person-id="p.id" />
                <Button
                  variant="quiet"
                  icon-only
                  aria-label="Open in tree"
                  title="Open in tree"
                  :to="{ path: '/tree', query: { focus: p.id } }"
                  ><template #icon
                    ><Icon><component :is="icons.tree" /></Icon></template
                  ></Button
                >
                <Button
                  variant="quiet"
                  icon-only
                  v-if="auth.canWrite"
                  aria-label="Edit"
                  title="Edit"
                  :disabled="archive.active"
                  @click="editing = true"
                  ><template #icon
                    ><Icon><component :is="icons.edit" /></Icon></template
                  ></Button
                >
                <ActionMenu
                  variant="quiet"
                  v-if="menu.length"
                  :options="menu"
                  aria-label="More actions"
                  :disabled="homeBusy"
                  @select="onMenu"
                />
              </div>
            </div>
            <div v-if="tree || familyFailure" class="person-mini">
              <FamilyDiagram
                :tree="tree"
                :person-id="p.id"
                :self-link="false"
                :failure="familyFailure"
                :retrying="familyRetrying"
                @retry="retryFamily"
                @add-parents="miniAddParents"
              >
                <template #line>
                  <div class="person-mini__foot">{{ familySummary }}</div>
                </template>
              </FamilyDiagram>
            </div>
          </CardContent></Card
        >

        <InlineNotice v-if="actionFailure" tone="error">{{ actionFailure }}</InlineNotice>

        <div class="fam-grid fam-grid--wide">
          <div class="fam-stack">
            <PersonEvents ref="events" :person="p" :refresh="load" />
            <Card v-if="suggestions.length" id="person-suggestions">
              <ResearchSuggestions
                card
                :suggestions="suggestions"
                :compact="isMobile"
                @follow="follow"
                :locked="archive.active"
                @dismiss="dismiss"
              />
            </Card>
            <Card v-if="p.biography"
              ><CardHeader title="Biography" />
              <CardContent>
                <p class="person-bio">{{ p.biography }}</p>
              </CardContent></Card
            >
          </div>

          <div class="fam-stack">
            <Card
              ><CardHeader title="Relatives">
                <template v-if="auth.canWrite" #actions>
                  <CardAction label="Add relative" :disabled="archive.active" @click="addRelative"
                    ><Icon><component :is="icons.add" /></Icon></CardAction
                  >
                </template>
              </CardHeader>
              <!-- Sections: the parents, one per family of this person (its partner, marriage and
                 children), then the brothers and sisters. A section's editor is the pencil at the
                 end of its header row, one column for all; person rows carry none. -->
              <div class="person-rel">
                <CardRows v-if="parentsShown" class="person-rel__section">
                  <div v-if="!p.relatives.parents.length" class="person-rel__head">
                    <Eyebrow>Parents</Eyebrow>
                  </div>
                  <template v-for="family in p.relatives.parents" :key="family.family_id">
                    <div class="person-rel__head">
                      <Eyebrow>{{ parentsHeading(family.parents) }}</Eyebrow>
                      <span v-if="family.citations.length" class="person-rel__evidence">
                        Evidence
                        <SourceBadge
                          v-for="source in citedSources(family.citations)"
                          :key="source.id"
                          :source="source"
                        />
                      </span>
                      <CardAction
                        v-if="auth.canWrite"
                        label="Edit parents' family"
                        :disabled="archive.active"
                        @click="editFamily(family.family_id)"
                        ><Icon><component :is="icons.edit" /></Icon></CardAction
                      >
                    </div>
                    <Row
                      v-for="parent in family.parents"
                      :key="`${family.family_id}-${parent.person.id}`"
                      :to="`/people/${parent.person.id}`"
                    >
                      <template #leading
                        ><Portrait
                          :id="parent.person.id"
                          :url="parent.person.portrait_url"
                          :size="32"
                        /></template
                      >
                      <span class="fam-row-title person-rel__name">{{
                        shortName(parent.person)
                      }}</span>
                      <span class="fam-row-sub fam-ellipsis">
                        {{ parentLabel(parent.person.sex, parent.relation) }}
                        ·
                        <span class="fam-years">{{ parent.person.lifespan }}</span>
                      </span>
                      <template v-if="parent.person.living" #trailing
                        ><span class="fam-living-dot" role="img" aria-label="Living" /></template
                      >
                    </Row>
                  </template>
                  <div
                    v-if="auth.canWrite && (missingParents.father || missingParents.mother)"
                    class="person-ghosts"
                  >
                    <button
                      v-if="missingParents.father"
                      type="button"
                      class="person-ghost"
                      :disabled="archive.active"
                      @click="openAdd('parent', 'male')"
                    >
                      <Icon aria-hidden="true" :size="14"><component :is="icons.add" /></Icon>Add
                      father
                    </button>
                    <button
                      v-if="missingParents.mother"
                      type="button"
                      class="person-ghost"
                      :disabled="archive.active"
                      @click="openAdd('parent', 'female')"
                    >
                      <Icon aria-hidden="true" :size="14"><component :is="icons.add" /></Icon>Add
                      mother
                    </button>
                  </div>
                  <Row
                    v-for="step in p.relatives.step_parents"
                    :key="`step-${step.family_id}-${step.person.id}`"
                    :to="`/people/${step.person.id}`"
                  >
                    <template #leading
                      ><Portrait
                        :id="step.person.id"
                        :url="step.person.portrait_url"
                        :size="32"
                      /></template
                    >
                    <span class="fam-row-title person-rel__name">{{ shortName(step.person) }}</span>
                    <span class="fam-row-sub fam-ellipsis">
                      {{ stepParentLabel(step) }}
                      · <span class="fam-years">{{ step.person.lifespan }}</span>
                    </span>
                    <template v-if="step.person.living" #trailing
                      ><span class="fam-living-dot" role="img" aria-label="Living" /></template
                    >
                  </Row>
                </CardRows>

                <CardRows
                  v-for="family in p.relatives.families"
                  :key="family.family_id"
                  class="person-rel__section"
                >
                  <div class="person-rel__head">
                    <Eyebrow>{{ familyHeading(family) }}</Eyebrow>
                    <CardAction
                      v-if="auth.canWrite"
                      :label="
                      family.partner
                        ? `Edit family with ${shortName(family.partner)}`
                        : 'Edit family'
                    "
                      :disabled="archive.active"
                      @click="editFamily(family.family_id)"
                      ><Icon><component :is="icons.edit" /></Icon></CardAction
                    >
                  </div>
                  <template v-if="family.partner">
                    <Row :to="`/people/${family.partner.id}`">
                      <template #leading
                        ><Portrait
                          :id="family.partner.id"
                          :url="family.partner.portrait_url"
                          :size="32"
                        /></template
                      >
                      <span class="fam-row-title person-rel__name">{{
                        shortName(family.partner)
                      }}</span>
                      <span class="fam-row-sub fam-ellipsis">
                        {{ partnerLabel(family.partner.sex, family.kind) }}
                        ·
                        <span class="fam-years">{{ family.partner.lifespan }}</span>
                      </span>
                      <template v-if="family.partner.living" #trailing
                        ><span class="fam-living-dot" role="img" aria-label="Living" /></template
                      >
                    </Row>
                    <FamilyEventLinks
                      :family="family"
                      @open="(request) => events?.openEvent(request)"
                    />
                  </template>
                  <Row
                    v-for="child in family.children"
                    :key="`${family.family_id}-${child.person.id}`"
                    :indent="family.partner ? 1 : 0"
                    :to="`/people/${child.person.id}`"
                  >
                    <template #leading
                      ><Portrait
                        :id="child.person.id"
                        :url="child.person.portrait_url"
                        :size="28"
                      /></template
                    >
                    <span class="fam-row-title person-rel__name">{{
                      shortName(child.person)
                    }}</span>
                    <span class="fam-row-sub fam-ellipsis">
                      {{ childLabel(child.person.sex, child.relation) }}
                      ·
                      <span class="fam-years">{{ child.person.lifespan }}</span>
                    </span>
                    <template v-if="child.person.living" #trailing
                      ><span class="fam-living-dot" role="img" aria-label="Living" /></template
                    >
                  </Row>
                  <template v-if="family.partner">
                    <Row
                      v-for="child in family.stepchildren"
                      :key="`${family.family_id}-step-${child.person.id}`"
                      :indent="1"
                      :to="`/people/${child.person.id}`"
                    >
                      <template #leading
                        ><Portrait
                          :id="child.person.id"
                          :url="child.person.portrait_url"
                          :size="28"
                        /></template
                      >
                      <span class="fam-row-title person-rel__name">{{
                        shortName(child.person)
                      }}</span>
                      <span class="fam-row-sub fam-ellipsis">
                        {{ stepchildLabel(child, family.partner) }}
                        · <span class="fam-years">{{ child.person.lifespan }}</span>
                      </span>
                      <template v-if="child.person.living" #trailing
                        ><span class="fam-living-dot" role="img" aria-label="Living" /></template
                      >
                    </Row>
                  </template>
                </CardRows>

                <CardRows v-if="p.relatives.siblings.length" class="person-rel__section">
                  <div class="person-rel__head">
                    <Eyebrow>Brothers and sisters</Eyebrow>
                  </div>
                  <Row
                    v-for="sibling in p.relatives.siblings"
                    :key="`s-${sibling.family_id}-${sibling.person.id}`"
                    :to="`/people/${sibling.person.id}`"
                  >
                    <template #leading
                      ><Portrait
                        :id="sibling.person.id"
                        :url="sibling.person.portrait_url"
                        :size="32"
                      /></template
                    >
                    <span class="fam-row-title person-rel__name">{{
                      shortName(sibling.person)
                    }}</span>
                    <span class="fam-row-sub fam-ellipsis">
                      {{ siblingLabel(sibling) }}
                      · <span class="fam-years">{{ sibling.person.lifespan }}</span>
                    </span>
                    <template v-if="sibling.person.living" #trailing
                      ><span class="fam-living-dot" role="img" aria-label="Living" /></template
                    >
                  </Row>
                </CardRows>
                <CardContent
                  v-if="
                  !p.relatives.parents.length &&
                  !p.relatives.families.length &&
                  !p.relatives.siblings.length
                "
                  ><p class="person-note">
                    <template v-if="auth.canWrite"
                      >No relatives yet: add {{ givenName(p) }}'s parents, partner or
                      children.</template
                    >
                    <template v-else>No relatives recorded yet.</template>
                  </p></CardContent
                >
              </div>
            </Card>

            <PersonPhotos ref="photos" :person="p" @changed="load" />

            <Card
              ><CardHeader
                title="Sources"
                :hint="p.sources.length ? String(p.sources.length) : ''"
              />
              <CardRows v-if="p.sources.length" class="person-sources">
                <Row
                  v-for="item in p.sources"
                  :key="item.source.id"
                  :aria-label="`${item.source.label}: ${item.source.title}`"
                  :to="`/sources/${item.source.id}`"
                >
                  <template #leading><SourceBadge :source="item.source" :link="false" /></template>
                  <span class="fam-row-title person-sources__title">{{ item.source.title }}</span>
                  <span v-if="item.supports.length" class="fam-row-sub person-sources__supports">{{
                    item.supports.join(', ')
                  }}</span>
                  <template #trailing>
                    <Icon
                      :size="16"
                      class="person-sources__kind"
                      :label="sourceKindLabel(item.source.kind)"
                      ><component :is="sourceKindIcon(item.source.kind)" /></Icon
                    >
                  </template>
                </Row>
              </CardRows>
              <CardContent v-else>
                <p class="person-note">No sources yet.</p>
                <p v-if="auth.canWrite" class="person-sources__hint">
                  Cite a metric book, a certificate, a letter or an interview from an event's Edit.
                </p>
              </CardContent>
            </Card>
          </div>
        </div>
      </template>
    </RecordPageState>

    <EditPersonDrawer
      v-model:show="editing"
      :person="p"
      :prefill="editPrefill"
      @newer="(record) => (person = record)"
      @saved="edited"
    />
    <AddPersonDrawer
      v-model:show="adding"
      :target="target"
      @saved="saved"
      @open-family="editFamily"
    />
    <FamilyEditorDrawer
      v-model:show="editingFamily"
      v-model:family-id="editedFamily"
      @changed="load"
    />
    <PersonMergeDialog
      v-if="p"
      v-model:show="merging"
      :person="p"
      :into="mergeInto"
      @merged="merged"
    />
    <Modal
      :show="confirming"
      :title="`Delete ${p?.display_name ?? 'person'}?`"
      size="compact"
      :busy="deleting"
      @update:show="(value: boolean) => (confirming = value)"
    >
      <p class="person-confirm">{{ deleteText }}</p>
      <InlineNotice v-if="deleteFailure" tone="error">{{ deleteFailure }}</InlineNotice>
      <template #footer>
        <ModalFooter>
          <Button :disabled="deleting" @click="confirming = false">Cancel</Button>
          <Button tone="danger" :loading="deleting" :disabled="archive.active" @click="remove">
            <template #icon
              ><Icon aria-hidden="true"><component :is="icons.delete" /></Icon></template
            >Delete
          </Button>
        </ModalFooter>
      </template>
    </Modal>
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
.person-head__glue {
  white-space: nowrap;
}
.person-head__proof {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-left: 8px;
  vertical-align: 3px;
  font-size: 13px;
  font-weight: 400;
}
.person-head__name {
  margin: 3px 0 0;
  font-size: 22px;
  font-weight: 700;
  line-height: 1.2;
  overflow-wrap: break-word;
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
  overflow-wrap: break-word;
}
.person-head__other .person-head__proof {
  margin-left: 6px;
  vertical-align: 1px;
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
/* Runs as text: a place in full wraps inside itself, not onto a line of its own. */
.person-head__places {
  margin: 6px 0 0;
  font-size: 13.5px;
  line-height: 1.5;
  overflow-wrap: break-word;
}
.person-head__places-label {
  margin-right: 8px;
  color: var(--color-text-muted);
}
.person-head__arrow {
  margin: 0 2px;
  color: var(--color-text-dim);
}
.person-head__or {
  margin-left: 6px;
  vertical-align: 1px;
}
.person-head__chips {
  margin-top: 10px;
}
.person-head__actions {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
  align-items: center;
}
/* Below 900 px: the actions stand in the card's top-right corner. The eyebrow and the name flow
   around them beside the portrait, so the name has the full width from its second line on, and
   the rest of the header runs the card's full width under both. */
.person-head--stacked {
  --person-corner: 170px;
  position: relative;
}
.person-head--phone {
  --person-corner: 72px;
}
.person-head__corner,
.person-head--stacked .person-head__actions {
  position: absolute;
  top: 8px;
  right: 8px;
  display: flex;
  gap: 4px;
}
.person-head--stacked .person-head__row {
  display: grid;
  grid-template-areas:
    'media lead'
    'more more';
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0 14px;
  align-items: center;
}
.person-head--stacked .person-head__row > :first-child {
  grid-area: media;
}
.person-head--stacked .person-head__copy {
  display: contents;
}
.person-head--stacked .person-head__lead {
  grid-area: lead;
  container-type: inline-size;
}
.person-head--stacked .person-head__lead::before {
  content: '';
  float: right;
  width: var(--person-corner);
  height: 26px;
}
/* A name's longest word sets the size where it would not fit: 0.64em is a wide bold letter. */
.person-head--stacked .person-head__name {
  font-size: clamp(14px, calc(100cqi / (var(--longest) * 0.64)), 22px);
}
.person-head--phone .person-head__name {
  font-size: clamp(14px, calc(100cqi / (var(--longest) * 0.64)), 19px);
}
.person-head--stacked .person-head__more {
  grid-area: more;
  margin-top: 16px;
}
.person-head--stacked .person-head__more > :first-child {
  margin-top: 0;
}
.person-mini {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--color-divider);
}
.person-mini__foot {
  font-size: 12px;
  color: var(--color-text-dim);
}
.person-note {
  margin: 0;
  font-size: 13px;
  color: var(--color-text-muted);
}
.person-bio {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.55;
  white-space: pre-line;
}
/* --person-rel-pencil is CardAction's rendered width (ui-kit's tiny icon-only button). */
.person-rel {
  --person-rel-pencil: 28px;
  margin: 0;
}
.person-rel__section + .person-rel__section {
  margin-top: 10px;
}
/* A section's header: its eyebrow, then (on the parents) the evidence, then its pencil at the
   row's end, 6 px in as the rows' text is, so every pencil sits in one column under the card's
   "+". A header with no pencil keeps the pencil's height, so all sections start alike. */
.person-rel__head {
  display: flex;
  align-items: center;
  gap: 4px 8px;
  min-height: var(--person-rel-pencil);
  padding: 0 var(--ik-card-inset);
}
.person-rel__head > .ik-eyebrow {
  flex: 1 1 auto;
  min-width: 0;
  overflow-wrap: anywhere;
}
/* Long names wrap by words rather than end in "…". */
.person-rel__name {
  display: block;
  overflow-wrap: anywhere;
}
.person-rel__evidence {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--color-text-muted);
}
.person-sources__title {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  overflow-wrap: anywhere;
}
.person-sources__supports {
  display: -webkit-box;
  overflow: hidden;
  color: var(--color-text-muted);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}
.person-sources__kind {
  color: var(--color-text-dim);
}
.person-sources__hint {
  margin: 4px 0 2px;
  font-size: 12.5px;
  color: var(--color-text-dim);
}
.person-ghosts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin: 8px var(--ik-card-inset);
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
  border: 1px dashed var(--color-border-strong);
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
</style>
