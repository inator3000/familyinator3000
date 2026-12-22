<script setup lang="ts">
import {
  TextInput,
  Button,
  Field,
  Select,
  FormStack,
  InlineNotice,
  Row,
  ModalFooter,
  Modal,
  SearchInput,
  SegmentedPicker,
  ToggleField,
  useRequestGate,
  requestFailureMessage,
  useAsyncAction,
} from '@inator3000/ui-kit/v2'
import { computed, ref, shallowRef, useId, watch } from 'vue'
import { api } from '../api/client'
import type {
  ChildRelation,
  NameHint,
  NameSuggestions,
  PartnerFamily,
  Person,
  PersonInput,
  PersonSummary,
  PlaceRef,
  RelativeKind,
  Sex,
} from '../api/contracts'
import { errorAt, type FamilyRule, familyRule, familyWarningText } from '../lib/errors'
import { draftSnapshot } from '../lib/draft'
import { predictLiving } from '../lib/living'
import { useTypedDate } from '../lib/typedDate'
import { familyDates, givenName, patronymicSexText, SEX_OPTIONS, shortName } from '../lib/people'
import { placeProblems } from '../lib/places'
import GoesByChips from './GoesByChips.vue'
import LivingControl from './LivingControl.vue'
import NameChips from './NameChips.vue'
import PlacePicker from './PlacePicker.vue'
import Portrait from './Portrait.vue'
import { useArchiveImportStore } from '../stores/archiveImport'
import { useNameSettingsStore } from '../stores/nameSettings'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

export interface AddTarget {
  /** Whose relative; none adds a person on their own. */
  anchor: { id: string; name: string } | null
  relation: RelativeKind | null
  sex?: Sex | null
  /** A new child of this family (Edit family): the anchor is one of its partners. */
  family?: { id: string; parents: string } | null
}

/** The child's other parent: one of the anchor's families, or a new family. */
const ALONE = 'new-without-partner'
const SOMEONE = 'someone-else'

const props = defineProps<{ target: AddTarget }>()
const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{
  saved: [person: PersonSummary]
  /** "Open the existing family" after a duplicate pair: the page opens the family editor. */
  openFamily: [familyId: string]
}>()

const relation = ref<RelativeKind>('child')
// Saved, but the server warns (a partner of their own ancestor): the sheet stays to say so.
const warned = ref<string[]>([])
const who = ref<'new' | 'existing'>('new')
const given = ref('')
/** Goes by: a word of the given names short forms use («Woodrow»); '' is all of them. */
const callName = ref('')
const patronymic = ref('')
const surname = ref('')
const suffix = ref('')
// Settings → Names: with «Patronymics» off the form asks for no patronymic (no field, no
// chips, no sex read off one) and has the Suffix by the birth surname instead.
const nameSettings = useNameSettingsStore()
/** Ids for the name fields' what-goes-here lines under their inputs. */
const helpId = useId()
void nameSettings.ensure()
const sex = ref<Sex>('unknown')
/** Sex was read off a picked patronymic chip, which says so: that chip's sex and value. */
const sexFrom = ref<{ sex: 'male' | 'female'; patronymic: string } | null>(null)
/** A place typed into a picker and not picked yet. */
const placesTyped = ref({ birth: false, death: false })
/** The user chose Sex themselves: chips leave it alone from then on. */
const sexChosen = ref(false)
const birthDate = ref('')
const birthPlace = ref<PlaceRef | null>(null)
const deathDate = ref('')
const deathPlace = ref<PlaceRef | null>(null)
/** A new place is being added in a place picker: the save waits for it. */
const placesPending = ref({ birth: false, death: false })
const placePending = computed(() => placesPending.value.birth || placesPending.value.death)
/** Remounts the place pickers per opening. */
const formKey = ref(0)
const override = ref<boolean | null>(null)
/** The anchor's full record: their families and what a new relative's Auto reads. */
const anchorRecord = shallowRef<Person | null>(null)
const childRelation = ref<ChildRelation>('birth')
/** A family id, ALONE (a new family alone) or SOMEONE; empty until the families are in. */
const otherParent = ref<string>('')
/** The anchor's families are in (or could not be loaded): the field can be used. */
const familiesLoaded = ref(false)
const otherQuery = ref('')
const otherResults = ref<PersonSummary[]>([])
const otherPicked = ref<PersonSummary | null>(null)
const thisIsMe = ref(false)
/** What the form says by itself: the first person of an empty archive is you. */
const thisIsMeByDefault = ref(false)
const offerMe = ref(false)
const families = ref<PartnerFamily[]>([])
const query = ref('')
const results = ref<PersonSummary[]>([])
const picked = ref<PersonSummary | null>(null)
const failure = ref('')
const errors = ref<Record<string, string>>({})
const rule = ref<FamilyRule | null>(null)
const touched = ref(false)

const anchor = computed(() => props.target.anchor)
const relationOptions: { label: string; value: RelativeKind }[] = [
  { label: 'Parent', value: 'parent' },
  // The panel's quick-add says "Spouse" too ("Partner" reads like "Parent"); the record keeps `partner`.
  { label: 'Spouse', value: 'partner' },
  { label: 'Child', value: 'child' },
  { label: 'Sibling', value: 'sibling' },
]
const whoOptions = [
  { label: 'New person', value: 'new' as const },
  { label: 'Existing person', value: 'existing' as const },
]
const childRelationOptions: { label: string; value: ChildRelation }[] = [
  { label: 'Birth', value: 'birth' },
  { label: 'Adopted', value: 'adopted' },
  { label: 'Foster', value: 'foster' },
]
const presetFamily = computed(() => (anchor.value ? (props.target.family ?? null) : null))
const title = computed(() => {
  if (presetFamily.value) return 'Add a new child'
  if (!anchor.value) return 'New person'
  return `Add ${relationOptions.find((option) => option.value === relation.value)!.label.toLowerCase()}`
})
const subtitle = computed(() => {
  if (presetFamily.value) return `Child of ${presetFamily.value.parents}`
  return anchor.value ? `Relative of ${anchor.value.name}` : ''
})
const showsChildRelation = computed(() => !!anchor.value && relation.value !== 'partner')
const partnerFamilies = computed(() => families.value.filter((family) => family.partner))
const aloneFamilies = computed(() => families.value.filter((family) => !family.partner))
/** A partner-less family by its children, so that two of them (a birth child's, an adopted
 * child's) can be told apart. */
function aloneLabel(family: PartnerFamily): string {
  const children = family.children.map((child) =>
    child.relation === 'birth'
      ? givenName(child.person)
      : `${givenName(child.person)} (${child.relation})`,
  )
  return `Without a partner · ${children.length ? children.join(', ') : 'no children yet'}`
}
const otherParentOptions = computed(() => [
  ...partnerFamilies.value.map((family) => {
    const dates = familyDates(family)
    return {
      value: family.family_id,
      label: `With ${shortName(family.partner!)}${dates ? ` · ${dates}` : ''}`,
    }
  }),
  ...aloneFamilies.value.map((family) => ({ value: family.family_id, label: aloneLabel(family) })),
  {
    value: ALONE,
    label: aloneFamilies.value.length ? 'Without a partner, a new family' : 'Without a partner',
  },
  { value: SOMEONE, label: 'Someone else…' },
])
/** A child of an anchor says who the other parent is, unless Edit family already did. */
const asksOtherParent = computed(
  () => !!anchor.value && !presetFamily.value && relation.value === 'child',
)
const otherParentSummary = computed(() => {
  if (otherParent.value === ALONE) return `A new family of ${anchor.value?.name} alone.`
  if (otherParent.value === SOMEONE)
    return otherPicked.value
      ? `A new couple: ${anchor.value?.name} and ${shortName(otherPicked.value)}, with the child.`
      : ''
  return ''
})
const nameError = computed(() =>
  touched.value && who.value === 'new' && !given.value.trim() && !surname.value.trim()
    ? 'A given name or a surname'
    : '',
)

/** Where a new child goes by default: the latest ongoing couple, else the partner-less
 * family of the anchor's birth children (an adoptive one is never the default), else a new
 * family alone. */
function defaultOtherParent(): string {
  const couple = latestFamily(partnerFamilies.value)
  if (couple) return couple.family_id
  const births = aloneFamilies.value.filter((family) =>
    family.children.some((child) => child.relation === 'birth'),
  )
  return births.length === 1 ? births[0]!.family_id : ALONE
}

/** The latest ongoing couple: by marriage date when every one has it, else the last added. */
function latestFamily(list: PartnerFamily[]): PartnerFamily | null {
  const ongoing = list.filter((family) => !family.ended)
  const pool = ongoing.length ? ongoing : list
  if (!pool.length) return null
  const dated = pool.every((family) => family.marriage?.date?.sort_key != null)
  if (!dated) return pool[pool.length - 1]!
  return pool.reduce((best, family) =>
    family.marriage!.date!.sort_key! >= best.marriage!.date!.sort_key! ? family : best,
  )
}

function reset() {
  warned.value = []
  relation.value = props.target.relation ?? 'child'
  who.value = 'new'
  given.value = ''
  callName.value = ''
  patronymic.value = ''
  surname.value = ''
  suffix.value = ''
  sex.value = props.target.sex ?? 'unknown'
  sexFrom.value = null
  sexChosen.value = false
  birthDate.value = ''
  birthPlace.value = null
  deathDate.value = ''
  deathPlace.value = null
  placesPending.value = { birth: false, death: false }
  placesTyped.value = { birth: false, death: false }
  override.value = null
  anchorRecord.value = null
  childRelation.value = 'birth'
  otherParent.value = ''
  familiesLoaded.value = false
  otherQuery.value = ''
  otherResults.value = []
  otherPicked.value = null
  thisIsMe.value = false
  thisIsMeByDefault.value = false
  offerMe.value = false
  families.value = []
  query.value = ''
  results.value = []
  picked.value = null
  failure.value = ''
  errors.value = {}
  rule.value = null
  touched.value = false
  opened.value = snapshot()
}

// What the user can change, as the form opened: closing asks before throwing a change
// away (the kit's Modal `dirty`). What the form fills in by itself once its answers
// are in (the other parent, «this is me») is not a change of theirs. A person search
// counts only through the choice that shows it, and a choice only while it shows: gone,
// nothing is left on the sheet to lose. Saved with a warning, the sheet only says so.
function snapshot() {
  const family = otherParent.value
  return draftSnapshot([
    relation.value,
    who.value,
    given.value,
    callName.value,
    patronymic.value,
    surname.value,
    suffix.value,
    sex.value,
    birthDate.value,
    birthPlace.value?.id ?? null,
    deathDate.value,
    deathPlace.value?.id ?? null,
    override.value,
    showsChildRelation.value ? childRelation.value : 'birth',
    asksOtherParent.value && family && familiesLoaded.value && family !== defaultOtherParent()
      ? family
      : null,
    thisIsMe.value === thisIsMeByDefault.value,
  ])
}
const opened = ref('')
const dirty = computed(
  () =>
    !warned.value.length &&
    (placesTyped.value.birth || placesTyped.value.death || snapshot() !== opened.value),
)

// A reopened form or a newer search wins over answers still on their way.
const contextGate = useRequestGate({ abortable: true, invalidateOn: show })
const searchGate = useRequestGate({ abortable: true, invalidateOn: show })
const otherSearchGate = useRequestGate({ abortable: true, invalidateOn: show })

async function loadContext() {
  const request = contextGate.start()
  await Promise.all([loadMe(request), loadAnchor(request)])
}

async function loadMe(request: ReturnType<typeof contextGate.start>) {
  try {
    const [home, any] = await Promise.all([
      api.homePerson({ signal: request.signal }),
      api.people({ limit: 1 }, { signal: request.signal }),
    ])
    if (!request.isCurrent()) return
    offerMe.value = !home.person
    thisIsMe.value = !home.person && any.total === 0
    thisIsMeByDefault.value = thisIsMe.value
  } catch {
    // Without the answer the toggle stays hidden; adding still works.
  }
}

async function loadAnchor(request: ReturnType<typeof contextGate.start>) {
  if (!anchor.value) return
  try {
    const person = await api.person(anchor.value.id, { signal: request.signal })
    if (!request.isCurrent()) return
    anchorRecord.value = person
    families.value = person.relatives.families
    // A choice made meanwhile stays.
    if (!otherParent.value) otherParent.value = defaultOtherParent()
  } catch {
    // Without them the server picks the only family, or asks for one.
  } finally {
    if (request.isCurrent()) familiesLoaded.value = true
  }
}

// Each opening is a new form: an answer for an earlier one must not close or fill it.
let opening = 0
watch(show, (open) => {
  if (!open) return
  formKey.value = ++opening
  reset()
  void loadContext()
})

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
        results.value = page.items.filter((item) => item.id !== anchor.value?.id)
    } catch {
      if (request.isCurrent()) results.value = []
    }
  }, 200)
})

let otherTimer: ReturnType<typeof setTimeout> | undefined
watch(otherQuery, (text) => {
  clearTimeout(otherTimer)
  if (!text.trim()) {
    otherResults.value = []
    return
  }
  otherTimer = setTimeout(async () => {
    const request = otherSearchGate.start()
    try {
      const page = await api.people({ q: text.trim(), limit: 8 }, { signal: request.signal })
      if (!request.isCurrent()) return
      // The anchor's partners are options of their own; the child is not their own parent.
      const taken = new Set([
        anchor.value?.id,
        picked.value?.id,
        ...partnerFamilies.value.map((family) => family.partner!.id),
      ])
      otherResults.value = page.items.filter((item) => !taken.has(item.id))
    } catch {
      if (request.isCurrent()) otherResults.value = []
    }
  }, 200)
})

// -- name suggestions -----------------------------------------------------------
// Chips from the archive's name forms (Settings → Name forms): a child's from its father
// (else its surname from its mother), a father's from the child, a sibling's from the
// shared father. A tap fills the field; nothing is filled in alone.
const hints = ref<NameSuggestions | null>(null)
const hintsGate = useRequestGate({ abortable: true, invalidateOn: show })
const hintsQuery = computed(() => {
  if (!anchor.value || who.value !== 'new' || relation.value === 'partner') return null
  if (relation.value !== 'child') return { relation: relation.value }
  if (presetFamily.value) return { relation: 'child' as const, family_id: presetFamily.value.id }
  if (!familiesLoaded.value) return null
  if (otherParent.value === SOMEONE) {
    return otherPicked.value
      ? { relation: 'child' as const, other_parent_id: otherPicked.value.id }
      : { relation: 'child' as const }
  }
  if (otherParent.value && otherParent.value !== ALONE)
    return { relation: 'child' as const, family_id: otherParent.value }
  return { relation: 'child' as const }
})
watch(
  // Each opening asks again, for its own anchor.
  () => JSON.stringify([formKey.value, anchor.value?.id, hintsQuery.value]),
  async () => {
    const query = hintsQuery.value
    hints.value = null
    if (!query || !anchor.value) return
    const request = hintsGate.start()
    try {
      const answer = await api.nameSuggestions(anchor.value.id, query, { signal: request.signal })
      if (request.isCurrent()) hints.value = answer
    } catch {
      // No chips: the form works without them.
    }
  },
)
/** The sexes a chip may be for: the chosen one, both while none is chosen. A parent's
 * chips are a father's: a mother's birth surname is never guessed. */
const hintSexes = computed<string[]>(() => {
  if (relation.value === 'parent') return sex.value === 'male' ? ['male'] : []
  if (sex.value === 'unknown') return ['male', 'female']
  return [sex.value]
})
const SOURCE: Record<NameHint['source'], string> = {
  father: 'from father',
  mother: 'from mother',
  child: 'from child',
  sibling: 'from sibling',
}
function chipsFor(field: 'given' | 'patronymic' | 'surname') {
  // A sex read off a patronymic chip keeps the other sex's patronymic on offer, to switch.
  const sexes = field === 'patronymic' && sexFrom.value ? ['male', 'female'] : hintSexes.value
  const found = (hints.value?.[field] ?? []).filter((hint) => !hint.sex || sexes.includes(hint.sex))
  const values = [...new Set(found.map((hint) => hint.value))]
  const source = found[0]?.source
  let label = source ? SOURCE[source] : ''
  if (field === 'given' && source === 'child') label = 'from child’s patronymic'
  return { values, source: label }
}
const givenChips = computed(() => chipsFor('given'))
const patronymicChips = computed(() => chipsFor('patronymic'))
const surnameChips = computed(() => chipsFor('surname'))

/** A patronymic chip for one sex sets an Unknown Sex to it, and a sex it set follows the
 * next chip; never once the user has chosen Sex, nor for a parent (a father's chips only). */
function pickPatronymic(value: string) {
  const sexes = new Set(
    (hints.value?.patronymic ?? []).filter((hint) => hint.value === value).map((hint) => hint.sex),
  )
  const [only] = sexes
  const free = !sexChosen.value && relation.value !== 'parent'
  if (free && (sex.value === 'unknown' || sexFrom.value) && sexes.size === 1 && only) {
    sex.value = only
    sexFrom.value = { sex: only, patronymic: value }
  }
  patronymic.value = value
}
// The patronymic a sex came from is cleared or typed over: the sex goes back to Unknown.
watch(patronymic, (value) => {
  if (sexFrom.value && value.trim() !== sexFrom.value.patronymic) {
    sexFrom.value = null
    sex.value = 'unknown'
  }
})
function chooseSex(value: Sex) {
  sex.value = value
  sexChosen.value = true
  sexFrom.value = null
}
const sexNote = computed(() =>
  sexFrom.value && nameSettings.patronymics
    ? patronymicSexText(sexFrom.value.sex, sexFrom.value.patronymic)
    : '',
)

// Both dates as the server reads them: under each field, and in what Auto will say.
const typed = (text: string) => (text.trim() ? { text: text.trim() } : null)
const {
  reading: birthRead,
  error: birthError,
  pending: birthPending,
} = useTypedDate(computed(() => typed(birthDate.value)))
const { reading: deathRead, error: deathError } = useTypedDate(
  computed(() => typed(deathDate.value)),
)

// What Auto will say: a typed death or birth first, else what the anchor passes on.
const predicted = computed<string>((said) => {
  // Nothing new to say while a birth is being typed.
  if (birthPending.value && said !== undefined) return said
  return predictLiving({
    birth: birthRead.value,
    deathDate: deathDate.value,
    deathPlace: deathPlace.value?.name ?? '',
    relation: anchor.value ? relation.value : null,
    anchor: anchorRecord.value
      ? {
          display_name: anchorRecord.value.display_name,
          birth: anchorRecord.value.birth,
          oldest_line: anchorRecord.value.oldest_line ?? null,
        }
      : null,
  })
})
// A rule answer goes on the control it names: the picked person, the family, else the form.
const personRule = computed(() =>
  rule.value && who.value === 'existing' && rule.value.path.startsWith('person_id')
    ? rule.value
    : null,
)
const familyRuleText = computed(() =>
  rule.value &&
  asksOtherParent.value &&
  (rule.value.path === 'family_id' || rule.value.path === 'other_parent_id')
    ? rule.value.message
    : null,
)
const otherRule = computed(() =>
  rule.value && !personRule.value && !familyRuleText.value ? rule.value : null,
)
function openExisting(familyId: string) {
  show.value = false
  emit('openFamily', familyId)
}

function dateIn(text: string) {
  return text.trim() ? { text: text.trim() } : null
}

function personInput(): PersonInput {
  const vital = (date: string, place: PlaceRef | null) =>
    date.trim() || place ? { date: dateIn(date), place_id: place?.id ?? null } : null
  return {
    names: [
      {
        type: 'birth',
        given: given.value.trim() || null,
        call_name: callName.value.trim() || null,
        patronymic: (nameSettings.patronymics && patronymic.value.trim()) || null,
        surname: surname.value.trim() || null,
        suffix: (!nameSettings.patronymics && suffix.value.trim()) || null,
      },
    ],
    sex: sex.value,
    living_override: override.value,
    birth: vital(birthDate.value, birthPlace.value),
    death: vital(deathDate.value, deathPlace.value),
  }
}

/** Where a new child goes: the preset family, a chosen one, alone, or a new couple. */
function childFamily() {
  if (relation.value !== 'child') return {}
  if (presetFamily.value) return { family_id: presetFamily.value.id }
  if (otherParent.value === ALONE) return { without_partner: true }
  if (otherParent.value === SOMEONE) return { other_parent_id: otherPicked.value!.id }
  return otherParent.value ? { family_id: otherParent.value } : {}
}

// One save at a time: Enter and the button share the request in flight.
const { pending: saving, run: save } = useAsyncAction(submit)
const busy = computed(() => saving.value || placePending.value)

async function submit() {
  if (placePending.value) return
  const mine = opening
  touched.value = true
  failure.value = ''
  errors.value = {}
  rule.value = null
  if (nameError.value) return
  if (who.value === 'existing' && !picked.value) {
    failure.value = 'Choose who to link.'
    return
  }
  if (asksOtherParent.value && otherParent.value === SOMEONE && !otherPicked.value) {
    errors.value = { other_parent_id: 'Choose the other parent' }
    return
  }
  try {
    let saved: PersonSummary
    if (anchor.value) {
      const answer = await api.addRelative(anchor.value.id, {
        relation: relation.value,
        child_relation: showsChildRelation.value ? childRelation.value : 'birth',
        ...childFamily(),
        ...(who.value === 'existing' ? { person_id: picked.value!.id } : { person: personInput() }),
      })
      saved = answer.person
      warned.value = answer.family.warnings.map(familyWarningText)
    } else {
      saved = await api.createPerson(personInput())
    }
    if (thisIsMe.value && offerMe.value) {
      try {
        await api.setHomePerson(saved.id)
      } catch {
        // The person is saved; the home person can be set from their page.
      }
    }
    emit('saved', saved)
    if (mine === opening && !warned.value.length) show.value = false
  } catch (error) {
    if (mine !== opening) return
    // Graph rules (a cycle, a third birth parent, a pair that already has a family) in words.
    const broken = familyRule(error)
    if (broken) {
      rule.value = broken
      return
    }
    const found = placeProblems(error)
    errors.value = found
    const placed =
      errorAt(found, 'birth') ||
      errorAt(found, 'death') ||
      errorAt(found, 'names') ||
      errorAt(found, 'living_override') ||
      (asksOtherParent.value && (errorAt(found, 'family_id') || errorAt(found, 'other_parent_id')))
    if (!placed) failure.value = requestFailureMessage(error, 'The person could not be saved')
  }
}
</script>

<template>
  <Modal
    v-model:show="show"
    :title="title"
    :subtitle="subtitle"
    size="compact"
    :busy="busy"
    :dirty="dirty"
  >
    <FormStack v-if="warned.length">
      <InlineNotice v-for="text in warned" :key="text" tone="warning">{{ text }}</InlineNotice>
    </FormStack>
    <form v-else class="fam-add" @submit.prevent="save">
      <FormStack>
        <Field v-if="anchor && !presetFamily" group label="Relation">
          <SegmentedPicker
            v-model="relation"
            :options="relationOptions"
            aria-label="Relation"
            size="small"
          />
        </Field>
        <Field v-if="anchor && !presetFamily" group label="Who">
          <SegmentedPicker
            v-model="who"
            :options="whoOptions"
            aria-label="New or existing person"
            size="small"
          />
        </Field>

        <Field
          v-if="asksOtherParent"
          group
          label="Other parent"
          :error="
            errorAt(errors, 'family_id') ||
            errorAt(errors, 'other_parent_id') ||
            (familyRuleText ?? '')
          "
        >
          <Select
            :model-value="otherParent || null"
            :options="otherParentOptions"
            :disabled="!familiesLoaded"
            :placeholder="familiesLoaded ? 'The families could not be loaded' : 'Loading the families…'"
            aria-label="Other parent"
            @update:model-value="(value) => (otherParent = String(value ?? ''))"
          />
          <template v-if="otherParent === SOMEONE">
            <SearchInput
              v-model="otherQuery"
              class="fam-add__other-search"
              placeholder="Search the other parent by name"
              aria-label="Search the other parent"
            />
            <div v-if="otherResults.length" class="fam-add__results">
              <Row
                v-for="item in otherResults"
                :key="item.id"
                :class="{ 'fam-add__picked': otherPicked?.id === item.id }"
                @activate="otherPicked = item"
              >
                <template #leading
                  ><Portrait :id="item.id" :url="item.portrait_url" :size="28" /></template
                >
                <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
                <span class="fam-row-sub fam-ellipsis">{{ item.lifespan }}</span>
              </Row>
            </div>
            <p v-else-if="otherQuery.trim()" class="fam-add__empty">Nobody by that name yet.</p>
          </template>
          <p v-if="otherParentSummary" class="fam-add__empty">{{ otherParentSummary }}</p>
        </Field>

        <template v-if="who === 'new'">
          <div :class="{ 'fam-add__grid': nameSettings.patronymics }">
            <div>
              <Field
                label="Given names"
                :error="nameError || errorAt(errors, 'given') || errorAt(errors, 'call_name')"
              >
                <TextInput
                  v-model="given"
                  placeholder="e.g. Mykola"
                  maxlength="120"
                  :aria-describedby="`${helpId}-given`"
                />
                <span :id="`${helpId}-given`" class="fam-add__help">First and middle</span>
              </Field>
              <GoesByChips v-model="callName" :given="given" :disabled="saving" />
              <NameChips
                field="Given name"
                :values="givenChips.values"
                :source="givenChips.source"
                :current="given"
                @pick="(value) => (given = value)"
              />
            </div>
            <div v-if="nameSettings.patronymics">
              <Field label="Patronymic" optional>
                <TextInput
                  v-model="patronymic"
                  placeholder="e.g. Petrovych"
                  maxlength="120"
                  :aria-describedby="`${helpId}-patronymic`"
                />
                <span :id="`${helpId}-patronymic`" class="fam-add__help"
                  >From the father’s name; a middle name goes in Given names</span
                >
              </Field>
              <NameChips
                field="Patronymic"
                :values="patronymicChips.values"
                :source="patronymicChips.source"
                :current="patronymic"
                @pick="pickPatronymic"
              />
            </div>
          </div>
          <div :class="{ 'fam-add__grid': !nameSettings.patronymics }">
            <div>
              <Field label="Birth surname" optional>
                <TextInput
                  v-model="surname"
                  placeholder="e.g. Kovalenko"
                  maxlength="120"
                  :aria-describedby="`${helpId}-surname`"
                />
                <span :id="`${helpId}-surname`" class="fam-add__help"
                  >The surname at birth; married names come later</span
                >
              </Field>
              <NameChips
                field="Birth surname"
                :values="surnameChips.values"
                :source="surnameChips.source"
                :current="surname"
                @pick="(value) => (surname = value)"
              />
            </div>
            <Field
              v-if="!nameSettings.patronymics"
              label="Suffix"
              optional
              :error="errorAt(errors, 'suffix')"
            >
              <TextInput v-model="suffix" placeholder="e.g. Jr." maxlength="100" />
            </Field>
          </div>
          <Field group label="Sex">
            <SegmentedPicker
              :model-value="sex"
              :options="SEX_OPTIONS"
              aria-label="Sex"
              size="small"
              fit="content"
              @update:model-value="chooseSex"
            />
            <p v-if="sexNote" class="fam-add__empty">{{ sexNote }}</p>
          </Field>
          <Field label="Born" optional :error="errorAt(errors, 'birth', 'date') || birthError">
            <TextInput
              v-model="birthDate"
              placeholder="14 May 1921, abt. 1890"
              maxlength="120"
              aria-label="Born"
            />
            <p v-if="birthRead" class="fam-add__read" aria-live="polite">
              Reads as <strong>{{ birthRead.display }}</strong>
            </p>
          </Field>
          <PlacePicker
            :key="`birth-${formKey}`"
            v-model="birthPlace"
            label="Birth place"
            :error="errorAt(errors, 'birth', 'place_id')"
            :disabled="saving"
            @pending="(value: boolean) => (placesPending.birth = value)"
            @typing="(value: boolean) => (placesTyped.birth = value)"
          />
          <Field label="Died" optional :error="errorAt(errors, 'death', 'date') || deathError">
            <TextInput
              v-model="deathDate"
              placeholder="bef. 1920, 1941–1945"
              maxlength="120"
              aria-label="Died"
            />
            <p v-if="deathRead" class="fam-add__read" aria-live="polite">
              Reads as <strong>{{ deathRead.display }}</strong>
            </p>
          </Field>
          <PlacePicker
            :key="`death-${formKey}`"
            v-model="deathPlace"
            label="Death place"
            :error="errorAt(errors, 'death', 'place_id')"
            :disabled="saving"
            @pending="(value: boolean) => (placesPending.death = value)"
            @typing="(value: boolean) => (placesTyped.death = value)"
          />
          <LivingControl
            v-model="override"
            :records="predicted"
            :error="errorAt(errors, 'living_override')"
          />
        </template>

        <Field
          v-else
          group
          label="Person"
          :error="errorAt(errors, 'person_id') || (personRule ? personRule.message : '')"
        >
          <SearchInput
            v-model="query"
            placeholder="Search by name, any script"
            aria-label="Search people"
          />
          <div v-if="results.length" class="fam-add__results">
            <Row
              v-for="item in results"
              :key="item.id"
              :class="{ 'fam-add__picked': picked?.id === item.id }"
              @activate="picked = item"
            >
              <template #leading
                ><Portrait :id="item.id" :url="item.portrait_url" :size="28" /></template
              >
              <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
              <span class="fam-row-sub fam-ellipsis">{{ item.lifespan }}</span>
            </Row>
          </div>
          <p v-else-if="query.trim()" class="fam-add__empty">Nobody by that name yet.</p>
        </Field>

        <Field
          v-if="showsChildRelation"
          group
          label="Child relation"
          hint="How the child belongs to the family"
        >
          <SegmentedPicker
            v-model="childRelation"
            :options="childRelationOptions"
            aria-label="Child relation"
            size="small"
          />
          <p v-if="relation === 'parent'" class="fam-add__empty">
            A step-parent is a parent's partner: add them on that parent's page.
          </p>
        </Field>

        <ToggleField
          v-if="offerMe && who === 'new'"
          v-model="thisIsMe"
          label="This is me"
          description="The tree opens on your home person"
        />
        <InlineNotice v-if="failure || otherRule" tone="error">{{
          failure || otherRule?.message
        }}</InlineNotice>
        <div v-if="rule?.existingFamilyId">
          <Button variant="soft" size="small" @click="openExisting(rule.existingFamilyId)"
            >Open the existing family</Button
          >
        </div>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <Button variant="soft" :disabled="busy" @click="requestClose">
          {{ warned.length ? 'Close' : 'Cancel' }}
        </Button>
        <Button
          variant="primary"
          v-if="!warned.length"
          :loading="saving"
          :disabled="archive.active || placePending"
          @click="save"
          >Save</Button
        >
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
/* Paired name fields keep their labels to one line and their what-goes-here under the input,
   so both inputs start at the same height. */
.fam-add__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  align-items: start;
  gap: 12px;
}
.fam-add__help {
  color: var(--color-text-muted);
  font-size: 11px;
  font-weight: 400;
  line-height: 1.4;
}
.fam-add__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-add__other-search {
  margin-top: 8px;
}
.fam-add__picked {
  background: var(--color-brand-soft);
}
.fam-add__read {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.fam-add__read strong {
  font-weight: 600;
  color: var(--color-text-strong);
}
.fam-add__empty {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
</style>
