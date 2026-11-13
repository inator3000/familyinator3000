<script setup lang="ts">
import {
  Icon,
  useToast,
  Button,
  Field,
  FormStack,
  InlineNotice,
  Row,
  Loading,
  Modal,
  ModalFooter,
  SearchInput,
  SegmentedPicker,
  SelectChip,
  useRequestGate,
  isNotFoundFailure,
  requestFailureMessage,
} from '@inator/ui-kit/v2'
import { computed, ref, shallowRef, watch } from 'vue'
import {
  AddOutline,
  ArrowDownOutline,
  ArrowUpOutline,
  ChevronDownOutline,
  ChevronForwardOutline,
  CloseOutline,
  PersonAddOutline,
  TrashOutline,
} from '@vicons/ionicons5'
import { useAsyncAction } from '@inator/ui-kit'
import { api } from '../api/client'
import type {
  ChildRelation,
  Citation,
  Family,
  FamilyKind,
  FamilyMember,
  PersonSummary,
} from '../api/contracts'
import {
  type CitationDraft,
  type CitationProblems,
  type CitedSource,
  citationDrafts,
  citationItem,
  citationSummary,
  draftProblems,
  mergeProblems,
  newCitationDraft,
  pathProblems,
  singleCitationProblems,
} from '../lib/citations'
import { familyRule, familyWarningText } from '../lib/errors'
import { count, familyDates, givenName, shortName } from '../lib/people'
import AddPersonDrawer, { type AddTarget } from './AddPersonDrawer.vue'
import CitationFields from './CitationFields.vue'
import CitationRow from './CitationRow.vue'
import CiteSourcePicker from './CiteSourcePicker.vue'
import Portrait from './Portrait.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs (Misaka 20484).
const archive = useArchiveImportStore()

/** What a change did, so the page, panel or tree behind the editor can refetch. */
interface FamilyChange {
  familyId: string
  /** The family is gone (deleted, or its last member removed). */
  deleted: boolean
}

type Slot = 'partner1' | 'partner2'
type Relation = 'relation1' | 'relation2'

const show = defineModel<boolean>('show', { required: true })
/** The family being edited; "Open the existing family" switches it. */
const familyId = defineModel<string | null>('familyId', { required: true })
const emit = defineEmits<{ changed: [change: FamilyChange] }>()

const family = shallowRef<Family | null>(null)
const loading = ref(false)
const loadFailure = ref('')
const linking = ref<Slot | 'child' | null>(null)
const linkRelation = ref<ChildRelation>('birth')
/** Linking a partner into a family with children: are those children theirs too? */
const theirsToo = ref<'yes' | 'no'>('yes')
const message = useToast()
const query = ref('')
const results = ref<PersonSummary[]>([])
const problem = ref<{ key: string; message: string; existingFamilyId: string | null } | null>(null)
const busyKey = ref('')
const confirming = ref(false)
/** Children whose evidence is open; the child being given new evidence and its form. */
const evidenceOpen = ref(new Set<string>())
const evidenceFor = ref<string | null>(null)
const evidenceDraft = ref<CitationDraft | null>(null)
const evidenceProblems = ref<CitationProblems>({})
const evidenceTouched = ref(false)
const unciting = ref<{ child: FamilyMember; citation: Citation } | null>(null)
/** The add form for a new child of this family, over the editor. */
const addingChild = ref(false)

const kindOptions: { label: string; value: FamilyKind }[] = [
  { label: 'Married', value: 'married' },
  { label: 'Partners', value: 'partners' },
  { label: 'Unknown', value: 'unknown' },
]
const relationOptions: { label: string; value: ChildRelation }[] = [
  { label: 'Birth', value: 'birth' },
  { label: 'Adopted', value: 'adopted' },
  { label: 'Foster', value: 'foster' },
  { label: 'Unknown', value: 'unknown' },
]
const linkRelationOptions = relationOptions.slice(0, 3)
const theirsTooOptions: { label: string; value: 'yes' | 'no' }[] = [
  { label: 'Yes', value: 'yes' },
  { label: 'No — a separate couple', value: 'no' },
]

const slots = computed(() => {
  const record = family.value
  if (!record) return []
  return (['partner1', 'partner2'] as const).map((slot) => ({
    slot,
    relation: (slot === 'partner1' ? 'relation1' : 'relation2') as Relation,
    person: record[slot],
  }))
})
const filledSlots = computed(() => slots.value.filter((entry) => entry.person))
const children = computed(() =>
  [...(family.value?.children ?? [])].sort((a, b) => a.position - b.position),
)
const memberCount = computed(() => filledSlots.value.length + children.value.length)
/** The last member goes only with the family: Delete family says what that takes. */
const canRemove = computed(() => memberCount.value > 1)
const memberIds = computed(
  () =>
    new Set([
      ...filledSlots.value.map((entry) => entry.person!.id),
      ...children.value.map((child) => child.person.id),
    ]),
)
const subtitle = computed(() => {
  const record = family.value
  if (!record) return ''
  // Given names keep it on one line on a phone; the body lists the full names.
  const names = filledSlots.value.map((entry) => givenName(entry.person!)).join(' & ')
  const dates = familyDates(record)
  return [names || 'Partners not recorded', dates].filter(Boolean).join(' · ')
})
const linkTitle = computed(() =>
  linking.value === 'child' ? 'Link a child' : linking.value ? 'Link a partner' : '',
)
/** The partner already in the family when a partner is being linked into the other slot. */
const otherPartner = computed(() => {
  const record = family.value
  if (!record || !linking.value || linking.value === 'child') return null
  return linking.value === 'partner1' ? record.partner2 : record.partner1
})
/** A new child is added through a partner of the family: both partners are its parents. */
const newChildTarget = computed<AddTarget | null>(() => {
  const record = family.value
  const first = filledSlots.value[0]?.person
  if (!record || !first) return null
  return {
    anchor: { id: first.id, name: shortName(first) },
    relation: 'child',
    family: {
      id: record.id,
      parents: filledSlots.value.map((entry) => shortName(entry.person!)).join(' and '),
    },
  }
})
// The editor saves each change as it is made: what can be lost is a link search typed
// in, or new evidence not added yet (the kit's Modal `dirty`).
const dirty = computed(() => !!query.value.trim() || !!evidenceDraft.value)
/** Only a family with children and a partner already in it asks whose children they are. */
const asksTheirsToo = computed(() => !!otherPartner.value && children.value.length > 0)

function reset() {
  family.value = null
  loadFailure.value = ''
  linking.value = null
  linkRelation.value = 'birth'
  theirsToo.value = 'yes'
  query.value = ''
  results.value = []
  problem.value = null
  busyKey.value = ''
  confirming.value = false
  addingChild.value = false
  evidenceOpen.value = new Set()
  closeEvidence()
  unciting.value = null
}

// Each opening (and each switch to another family) is a new editor: an answer for an
// earlier one must not fill, close or blame this one.
const loadGate = useRequestGate({ abortable: true, invalidateOn: [show, familyId] })
const searchGate = useRequestGate({ abortable: true, invalidateOn: [show, familyId, linking] })
let opening = 0

async function load() {
  const id = familyId.value
  if (!id) return
  const request = loadGate.start()
  loading.value = true
  loadFailure.value = ''
  try {
    const record = await api.family(id, { signal: request.signal })
    if (request.isCurrent()) family.value = record
  } catch (error) {
    if (!request.isCurrent()) return
    loadFailure.value = isNotFoundFailure(error)
      ? 'This family is no longer in the archive.'
      : requestFailureMessage(error, 'The family could not be loaded')
  } finally {
    if (request.isCurrent()) loading.value = false
  }
}

watch(
  [show, familyId],
  ([open]) => {
    if (!open) return
    opening++
    reset()
    void load()
  },
  { immediate: true },
)

let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(query, (text) => {
  clearTimeout(searchTimer)
  if (!text.trim()) {
    results.value = []
    return
  }
  searchTimer = setTimeout(async () => {
    const request = searchGate.start()
    try {
      const page = await api.people({ q: text.trim(), limit: 8 }, { signal: request.signal })
      if (request.isCurrent())
        results.value = page.items.filter((item) => !memberIds.value.has(item.id))
    } catch {
      if (request.isCurrent()) results.value = []
    }
  }, 200)
})

// -- changes ------------------------------------------------------------------
// Each change is its own request, one at a time for the whole editor: every control
// is disabled while one runs, and a second click shares the request in flight.

type Answer = Family | 'deleted'
const { pending, run } = useAsyncAction(
  async (key: string, job: (id: string) => Promise<Answer>) => {
    const id = familyId.value
    if (!id || !family.value) return
    const mine = opening
    busyKey.value = key
    problem.value = null
    try {
      const answer = await job(id)
      // The archive changed whichever editor is showing now.
      emit('changed', { familyId: id, deleted: answer === 'deleted' })
      if (mine !== opening) return
      if (answer === 'deleted') {
        confirming.value = false
        show.value = false
        return
      }
      family.value = answer
      if (key === 'link') closeLink()
      if (key.startsWith('evidence-add:')) closeEvidence()
      if (key.startsWith('evidence-remove:')) unciting.value = null
    } catch (error) {
      if (mine !== opening) return
      const draft = evidenceDraft.value
      if (key.startsWith('evidence-add:') && draft) {
        evidenceProblems.value = singleCitationProblems(pathProblems(error), draft.key)
        // A message on a field of the form is enough.
        const own = evidenceProblems.value[draft.key] ?? {}
        if (Object.keys(own).some((path) => path !== '')) return
      }
      const rule = familyRule(error)
      problem.value = {
        key,
        message: rule?.message ?? requestFailureMessage(error, 'The change could not be saved'),
        existingFamilyId: rule?.existingFamilyId ?? null,
      }
    } finally {
      if (mine === opening) busyKey.value = ''
    }
  },
)

function problemAt(key: string) {
  return problem.value?.key === key ? problem.value : null
}

/** "Unknown" with a Marriage event reads "Married" on the tree, the relation names and
 *  the person page (`shown_kind` on the server); the stored kind says otherwise. */
const shownMarried = computed(
  () =>
    family.value?.kind === 'unknown' &&
    family.value.events.some((event) => event.type === 'marriage'),
)

function setKind(kind: FamilyKind) {
  if (kind === family.value?.kind) return
  void run('kind', (id) => api.updateFamily(id, { kind }))
}

function removePartner(slot: Slot) {
  void run(slot, (id) =>
    api.updateFamily(id, slot === 'partner1' ? { partner1_id: null } : { partner2_id: null }),
  )
}

function openLink(target: Slot | 'child') {
  linking.value = target
  linkRelation.value = 'birth'
  theirsToo.value = 'yes'
  query.value = ''
  results.value = []
  problem.value = null
}
function closeLink() {
  linking.value = null
  query.value = ''
  results.value = []
}

function pick(person: PersonSummary) {
  const target = linking.value
  if (!target) return
  const relation = linkRelation.value
  if (target === 'child') {
    void run('link', (id) =>
      api.addChild(id, { person_id: person.id, relation1: relation, relation2: relation }),
    )
    return
  }
  const other = otherPartner.value
  if (asksTheirsToo.value && theirsToo.value === 'no' && other) {
    // A couple of their own: a new family of the two, this one stays as it is.
    void run('link', async () => {
      const added = await api.addRelative(other.id, { relation: 'partner', person_id: person.id })
      message.success(
        `${shortName(other)} and ${shortName(person)} are a couple in a new family; this family is unchanged.`,
      )
      for (const warning of added.family.warnings) message.warning(familyWarningText(warning))
      return family.value!
    })
    return
  }
  // One command: the partner and every child's relation to them (theirs too: birth,
  // each can be changed after), refused whole.
  void run('link', (id) =>
    api.updateFamily(
      id,
      target === 'partner1'
        ? { partner1_id: person.id, children_relation: 'birth' }
        : { partner2_id: person.id, children_relation: 'birth' },
    ),
  )
}

function childAdded() {
  const id = familyId.value
  if (!id) return
  emit('changed', { familyId: id, deleted: false })
  void load()
}

function setRelation(child: FamilyMember, field: Relation, relation: ChildRelation) {
  if (child[field] === relation) return
  void run(`child:${child.person.id}`, (id) =>
    api.updateChild(id, child.person.id, { [field]: relation }),
  )
}

function move(child: FamilyMember, index: number, by: -1 | 1) {
  void run(`child:${child.person.id}`, (id) =>
    api.updateChild(id, child.person.id, { position: index + by }),
  )
}

function removeChild(child: FamilyMember) {
  void run(`child:${child.person.id}`, async (id) => {
    const answer = await api.removeChild(id, child.person.id)
    if (answer.family_deleted) return 'deleted'
    const record = family.value!
    return {
      ...record,
      children: children.value
        .filter((item) => item.person.id !== child.person.id)
        .map((item, position) => ({ ...item, position })),
    }
  })
}

const deleting = computed(() => pending.value && busyKey.value === 'delete')
function deleteFamily() {
  void run('delete', async (id) => {
    await api.deleteFamily(id)
    return 'deleted' as const
  })
}

// -- evidence for a child's link ---------------------------------------------------
// Applied at once like the other controls: one request, then the family reloads.

function toggleEvidence(childId: string) {
  const next = new Set(evidenceOpen.value)
  if (next.has(childId)) next.delete(childId)
  else next.add(childId)
  evidenceOpen.value = next
  if (evidenceFor.value === childId && !next.has(childId)) closeEvidence()
}

function startEvidence(childId: string) {
  evidenceFor.value = childId
  evidenceDraft.value = null
  evidenceProblems.value = {}
  evidenceTouched.value = false
  if (problem.value?.key.startsWith('evidence-')) problem.value = null
}
function closeEvidence() {
  evidenceFor.value = null
  evidenceDraft.value = null
  evidenceProblems.value = {}
  evidenceTouched.value = false
}
function pickEvidenceSource(source: CitedSource) {
  evidenceDraft.value = newCitationDraft(source)
}

const shownEvidenceProblems = computed(() => {
  const draft = evidenceDraft.value
  if (!draft || !evidenceTouched.value) return evidenceProblems.value
  return mergeProblems(draftProblems([draft]), evidenceProblems.value)
})

function addEvidence(child: FamilyMember) {
  const draft = evidenceDraft.value
  if (!draft) return
  evidenceTouched.value = true
  if (Object.keys(draftProblems([draft])).length) return
  void run(`evidence-add:${child.person.id}`, async (id) => {
    await api.createCitation({ ...citationItem(draft), family_id: id, child_id: child.person.id })
    return api.family(id)
  })
}

function removeEvidence() {
  const target = unciting.value
  if (!target) return
  void run(`evidence-remove:${target.child.person.id}`, async (id) => {
    await api.deleteCitation(target.citation.id)
    return api.family(id)
  })
}

const evidenceRows = (child: FamilyMember) =>
  citationDrafts(child.citations).map((draft, index) => ({
    citation: child.citations[index]!,
    ...citationSummary(draft),
  }))
const evidenceProblem = (childId: string) =>
  problemAt(`evidence-add:${childId}`) ?? problemAt(`evidence-remove:${childId}`)
const uncitingBusy = computed(() => pending.value && busyKey.value.startsWith('evidence-remove:'))
const uncitingText = computed(() => {
  const target = unciting.value
  if (!target) return ''
  const where = [target.citation.source.label, target.citation.page].filter(Boolean).join(', ')
  return `${where} no longer shows ${shortName(target.child.person)} as a child of this family. The page, quality and text of the record go with it; the source stays.`
})

function openExisting(id: string) {
  familyId.value = id
}

const deleteText = computed(() => {
  const record = family.value
  if (!record) return { events: '', people: '' }
  const events = record.events.map((event) =>
    event.date?.display ? `${event.label} · ${event.date.display}` : event.label,
  )
  const partners = filledSlots.value.map((entry) => givenName(entry.person!))
  const kids = children.value.length
  const who = [
    partners.join(' and '),
    kids ? `${partners.length ? 'their ' : ''}${count(kids, 'child', 'children')}` : '',
  ]
    .filter(Boolean)
    .join(' and ')
  return {
    events: events.length
      ? `Its ${events.length === 1 ? 'event goes' : 'events go'} with it: ${events.join(', ')}.`
      : 'It has no events of its own.',
    people: `${who ? `${who.charAt(0).toUpperCase()}${who.slice(1)}` : 'Everyone'} stay${
      memberCount.value === 1 && !kids ? 's' : ''
    } in the archive; only the links of this family go.`,
  }
})
</script>

<template>
  <Modal
    v-model:show="show"
    title="Edit family"
    :subtitle="subtitle"
    size="compact"
    :busy="pending"
    :dirty="dirty"
  >
    <Loading v-if="loading && !family" label="Loading the family…" />
    <InlineNotice v-else-if="loadFailure" tone="error">{{ loadFailure }}</InlineNotice>

    <FormStack v-else-if="family">
      <Field group label="Relationship" :error="problemAt('kind')?.message">
        <SegmentedPicker
          :model-value="family.kind"
          :options="kindOptions"
          :disabled="archive.active || pending"
          aria-label="Relationship"
          size="small"
          @update:model-value="setKind"
        />
        <InlineNotice v-if="shownMarried" class="fam-family__shown" tone="info">
          Shown as married: there is a Marriage event.
          <template #actions>
            <Button
              variant="soft"
              size="small"
              :disabled="archive.active || pending"
              :loading="busyKey === 'kind'"
              @click="setKind('married')"
              >Set to Married</Button
            >
          </template>
        </InlineNotice>
      </Field>

      <Field group label="Partners">
        <div v-for="entry in slots" :key="entry.slot" class="fam-family__slot">
          <div v-if="entry.person" class="fam-family__member">
            <Portrait :id="entry.person.id" :url="entry.person.portrait_url" :size="32" />
            <div class="fam-family__names">
              <span class="fam-row-title fam-ellipsis">{{ shortName(entry.person) }}</span>
              <span class="fam-row-sub fam-ellipsis fam-years">{{ entry.person.lifespan }}</span>
            </div>
            <Button
              v-if="canRemove"
              size="small"
              variant="quiet"
              icon-only
              :disabled="archive.active || pending"
              :loading="busyKey === entry.slot"
              :aria-label="`Remove ${shortName(entry.person)} from the family`"
              @click="removePartner(entry.slot)"
            >
              <template #icon
                ><Icon aria-hidden="true"><component :is="CloseOutline" /></Icon></template
              >
            </Button>
          </div>
          <Button
            variant="soft"
            v-else-if="linking !== entry.slot"
            size="small"
            :disabled="archive.active || pending"
            @click="openLink(entry.slot)"
          >
            <template #icon
              ><Icon aria-hidden="true"><component :is="PersonAddOutline" /></Icon></template
            >Link a partner
          </Button>
          <p v-if="problemAt(entry.slot)" class="fam-family__error" role="alert">
            {{ problemAt(entry.slot)!.message }}
          </p>
        </div>
        <InlineNotice v-for="warning in family.warnings" :key="warning.family_id" tone="warning">
          {{ familyWarningText(warning) }}
        </InlineNotice>
      </Field>

      <section v-if="linking" class="fam-family__link" :aria-label="linkTitle">
        <Field
          v-if="linking === 'child'"
          group
          label="Child relation"
          hint="To both partners; each can be changed after"
        >
          <SegmentedPicker
            v-model="linkRelation"
            :options="linkRelationOptions"
            :disabled="archive.active || pending"
            aria-label="Relation"
            size="small"
          />
        </Field>
        <Field v-else-if="asksTheirsToo" group label="Are these children theirs too?">
          <SegmentedPicker
            v-model="theirsToo"
            :options="theirsTooOptions"
            :disabled="archive.active || pending"
            aria-label="Are these children theirs too?"
            size="small"
            fit="content"
          />
          <p class="fam-family__note">
            {{
              theirsToo === 'yes'
                ? 'They become a parent of every child here; each child’s relation can be changed after, e.g. to Adopted.'
                : `They and ${shortName(otherPartner!)} become a couple in a new family; this family and its children stay as they are.`
            }}
          </p>
        </Field>
        <Field group :label="linkTitle">
          <SearchInput
            v-model="query"
            placeholder="Search by name, any script"
            aria-label="Search people"
          />
          <div v-if="problemAt('link')" class="fam-family__problem">
            <p class="fam-family__error" role="alert">{{ problemAt('link')!.message }}</p>
            <Button
              variant="soft"
              v-if="problemAt('link')!.existingFamilyId"
              size="small"
              @click="openExisting(problemAt('link')!.existingFamilyId!)"
              >Open the existing family</Button
            >
          </div>
          <div v-if="results.length" class="fam-family__results">
            <Row
              v-for="item in results"
              :key="item.id"
              :disabled="archive.active || pending"
              @activate="pick(item)"
            >
              <template #leading
                ><Portrait :id="item.id" :url="item.portrait_url" :size="28" /></template
              >
              <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
              <span class="fam-row-sub fam-ellipsis">{{ item.lifespan }}</span>
            </Row>
          </div>
          <p v-else-if="query.trim()" class="fam-family__note">Nobody by that name yet.</p>
        </Field>
        <div>
          <Button variant="soft" size="small" :disabled="pending" @click="closeLink">Cancel</Button>
        </div>
      </section>

      <Field group label="Children" hint="In birth order">
        <p v-if="!children.length" class="fam-family__note">No children in this family.</p>
        <ol v-else class="fam-family__children">
          <li v-for="(child, index) in children" :key="child.person.id" class="fam-family__child">
            <div class="fam-family__member">
              <Portrait :id="child.person.id" :url="child.person.portrait_url" :size="28" />
              <div class="fam-family__names">
                <span class="fam-row-title fam-ellipsis">{{ shortName(child.person) }}</span>
                <span class="fam-row-sub fam-ellipsis fam-years">{{ child.person.lifespan }}</span>
              </div>
              <div class="fam-family__tools">
                <Button
                  size="small"
                  variant="quiet"
                  icon-only
                  :disabled="archive.active || pending || index === 0"
                  :aria-label="`Move ${shortName(child.person)} up`"
                  @click="move(child, index, -1)"
                >
                  <template #icon
                    ><Icon aria-hidden="true"><component :is="ArrowUpOutline" /></Icon></template
                  >
                </Button>
                <Button
                  size="small"
                  variant="quiet"
                  icon-only
                  :disabled="archive.active || pending || index === children.length - 1"
                  :aria-label="`Move ${shortName(child.person)} down`"
                  @click="move(child, index, 1)"
                >
                  <template #icon
                    ><Icon aria-hidden="true"><component :is="ArrowDownOutline" /></Icon></template
                  >
                </Button>
                <Button
                  v-if="canRemove"
                  size="small"
                  variant="quiet"
                  icon-only
                  :disabled="archive.active || pending"
                  :loading="busyKey === `child:${child.person.id}`"
                  :aria-label="`Remove ${shortName(child.person)} from the family`"
                  @click="removeChild(child)"
                >
                  <template #icon
                    ><Icon aria-hidden="true"><component :is="CloseOutline" /></Icon></template
                  >
                </Button>
              </div>
            </div>
            <div v-if="filledSlots.length" class="fam-family__relations">
              <span v-for="entry in filledSlots" :key="entry.slot" class="fam-family__relation">
                <span class="fam-family__to fam-ellipsis">to {{ givenName(entry.person!) }}</span>
                <SelectChip
                  :model-value="child[entry.relation]"
                  :options="relationOptions"
                  :disabled="archive.active || pending"
                  :aria-label="`${shortName(child.person)} to ${shortName(entry.person!)}`"
                  @update:model-value="(value) => setRelation(child, entry.relation, value)"
                />
              </span>
            </div>
            <p v-if="problemAt(`child:${child.person.id}`)" class="fam-family__error" role="alert">
              {{ problemAt(`child:${child.person.id}`)!.message }}
            </p>
            <div class="fam-family__evidence">
              <Button
                size="small"
                variant="quiet"
                :aria-expanded="evidenceOpen.has(child.person.id)"
                :aria-controls="`fam-evidence-${child.person.id}`"
                @click="toggleEvidence(child.person.id)"
              >
                <template #icon
                  ><Icon aria-hidden="true"
                    ><component
                      :is="
                      evidenceOpen.has(child.person.id) ? ChevronDownOutline : ChevronForwardOutline
                    "
                    /></Icon
                  ></template
                >
                Evidence{{ child.citations.length ? ` · ${child.citations.length}` : '' }}
              </Button>
              <div
                v-if="evidenceOpen.has(child.person.id)"
                :id="`fam-evidence-${child.person.id}`"
                class="fam-family__evidence-body"
              >
                <p v-if="!child.citations.length" class="fam-family__note">
                  No record shows this link yet.
                </p>
                <CitationRow
                  v-for="row in evidenceRows(child)"
                  :key="row.citation.id"
                  :label="row.label"
                  :title="row.title"
                  :meta="row.meta"
                  :disabled="archive.active || pending"
                  @remove="unciting = { child, citation: row.citation }"
                />
                <template v-if="evidenceFor === child.person.id">
                  <CiteSourcePicker
                    v-if="!evidenceDraft"
                    :disabled="archive.active || pending"
                    @pick="pickEvidenceSource"
                    @cancel="closeEvidence"
                  />
                  <section
                    v-else
                    class="fam-family__evidence-form"
                    :aria-label="`New evidence for ${shortName(child.person)}`"
                  >
                    <CitationRow
                      v-bind="citationSummary(evidenceDraft)"
                      expanded
                      :disabled="archive.active || pending"
                      @remove="evidenceDraft = null"
                    >
                      <CitationFields
                        v-model="evidenceDraft"
                        :problems="shownEvidenceProblems[evidenceDraft.key]"
                        :disabled="archive.active || pending"
                      />
                    </CitationRow>
                    <div class="fam-family__evidence-actions">
                      <Button variant="soft" size="small" :disabled="pending" @click="closeEvidence"
                        >Cancel</Button
                      >
                      <Button
                        variant="primary"
                        size="small"
                        :loading="busyKey === `evidence-add:${child.person.id}`"
                        :disabled="archive.active || pending"
                        @click="addEvidence(child)"
                        >Add evidence</Button
                      >
                    </div>
                  </section>
                </template>
                <div v-else>
                  <Button
                    variant="soft"
                    size="small"
                    :disabled="archive.active || pending"
                    @click="startEvidence(child.person.id)"
                  >
                    <template #icon
                      ><Icon aria-hidden="true"><component :is="AddOutline" /></Icon></template
                    >Add evidence
                  </Button>
                </div>
                <p v-if="evidenceProblem(child.person.id)" class="fam-family__error" role="alert">
                  {{ evidenceProblem(child.person.id)!.message }}
                </p>
              </div>
            </div>
          </li>
        </ol>
        <div v-if="linking !== 'child'" class="fam-family__add">
          <Button
            variant="soft"
            size="small"
            :disabled="archive.active || pending"
            @click="openLink('child')"
          >
            <template #icon
              ><Icon aria-hidden="true"><component :is="PersonAddOutline" /></Icon></template
            >Link a child
          </Button>
          <Button
            variant="soft"
            v-if="newChildTarget"
            size="small"
            :disabled="archive.active || pending"
            @click="addingChild = true"
          >
            <template #icon
              ><Icon aria-hidden="true"><component :is="AddOutline" /></Icon></template
            >Add a new child
          </Button>
        </div>
      </Field>
    </FormStack>

    <template v-if="family" #footer="{ requestClose }">
      <ModalFooter>
        <Button
          variant="soft"
          tone="danger"
          :disabled="archive.active || pending"
          @click="confirming = true"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="TrashOutline" /></Icon></template
          >Delete family
        </Button>
        <Button variant="primary" :disabled="pending" @click="requestClose">Done</Button>
      </ModalFooter>
    </template>
  </Modal>

  <AddPersonDrawer
    v-if="newChildTarget"
    v-model:show="addingChild"
    :target="newChildTarget"
    @saved="childAdded"
  />

  <Modal
    :show="Boolean(unciting)"
    title="Remove this evidence?"
    :subtitle="unciting?.citation.source.title"
    size="compact"
    :busy="uncitingBusy"
    @update:show="(value: boolean) => !value && (unciting = null)"
  >
    <p class="fam-family__confirm">{{ uncitingText }}</p>
    <InlineNotice v-if="unciting && evidenceProblem(unciting.child.person.id)" tone="error">{{
      evidenceProblem(unciting.child.person.id)!.message
    }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <Button variant="soft" :disabled="uncitingBusy" @click="unciting = null">Cancel</Button>
        <Button variant="soft" tone="danger" :loading="uncitingBusy" @click="removeEvidence">
          <template #icon
            ><Icon aria-hidden="true"><component :is="TrashOutline" /></Icon></template
          >Remove
        </Button>
      </ModalFooter>
    </template>
  </Modal>

  <Modal
    :show="confirming"
    title="Delete this family?"
    :subtitle="subtitle"
    size="compact"
    :busy="deleting"
    @update:show="(value: boolean) => (confirming = value)"
  >
    <p class="fam-family__confirm">{{ deleteText.events }}</p>
    <p class="fam-family__confirm">{{ deleteText.people }}</p>
    <InlineNotice v-if="problemAt('delete')" tone="error">{{
      problemAt('delete')!.message
    }}</InlineNotice>
    <template #footer>
      <ModalFooter>
        <Button variant="soft" :disabled="deleting" @click="confirming = false">Cancel</Button>
        <Button variant="soft" tone="danger" :loading="deleting" @click="deleteFamily">
          <template #icon
            ><Icon aria-hidden="true"><component :is="TrashOutline" /></Icon></template
          >Delete
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-family__shown {
  margin-top: 8px;
}
.fam-family__slot + .fam-family__slot {
  margin-top: 8px;
}
.fam-family__member {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
}
.fam-family__names {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
}
.fam-family__tools {
  display: flex;
  flex: 0 0 auto;
  gap: 2px;
}
.fam-family__children {
  margin: 0;
  padding: 0;
  list-style: none;
}
.fam-family__child {
  padding: 8px 0;
  border-bottom: 1px solid var(--color-divider);
}
.fam-family__child:first-child {
  padding-top: 0;
}
.fam-family__relations {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin: 6px 0 0 38px;
}
.fam-family__relation {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
  max-width: 100%;
}
.fam-family__to {
  font-size: 12px;
  color: var(--color-text-muted);
}
.fam-family__link {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
}
.fam-family__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-family__add {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}
.fam-family__note {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-family__problem {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
  align-items: center;
}
.fam-family__problem .fam-family__error {
  margin: 0;
}
.fam-family__error {
  margin: 6px 0 0;
  font-size: var(--inator-font-label);
  color: var(--color-error);
}
.fam-family__evidence {
  margin: 4px 0 0 32px;
}
.fam-family__evidence-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 4px 0 4px 6px;
}
.fam-family__evidence-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.fam-family__evidence-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.fam-family__confirm {
  margin: 0 0 10px;
  font-size: 13.5px;
  line-height: 1.5;
}
</style>
