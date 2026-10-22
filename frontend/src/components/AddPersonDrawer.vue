<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { NInput } from 'naive-ui'
import {
  ActionButton,
  FormField,
  FormStack,
  InlineNotice,
  InteractiveRow,
  ModalFooter,
  ModalCard,
  SearchInput,
  SegmentedPicker,
  SoftButton,
  ToggleField,
  useAsyncAction,
  useRequestGate,
} from '@inator/ui-kit'
import { requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type {
  ChildRelation,
  PartnerFamily,
  Person,
  PersonInput,
  PersonSummary,
  PlaceRef,
  RelativeKind,
  Sex,
} from '../api/contracts'
import { errorAt, type FamilyRule, familyRule } from '../lib/errors'
import { predictLiving } from '../lib/living'
import { familyDates, SEX_OPTIONS, shortName } from '../lib/people'
import { placeProblems } from '../lib/places'
import LivingControl from './LivingControl.vue'
import PlacePicker from './PlacePicker.vue'
import Portrait from './Portrait.vue'

export interface AddTarget {
  /** Whose relative; none adds a person on their own. */
  anchor: { id: string; name: string } | null
  relation: RelativeKind | null
  sex?: Sex | null
}

const props = defineProps<{ target: AddTarget }>()
const show = defineModel<boolean>('show', { required: true })
const emit = defineEmits<{
  saved: [person: PersonSummary]
  /** "Open the existing family" after a duplicate pair: the page opens the family editor. */
  openFamily: [familyId: string]
}>()

const relation = ref<RelativeKind>('child')
const who = ref<'new' | 'existing'>('new')
const given = ref('')
const patronymic = ref('')
const surname = ref('')
const sex = ref<Sex>('unknown')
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
const familyId = ref<string>('')
const thisIsMe = ref(false)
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
const title = computed(() => {
  if (!anchor.value) return 'New person'
  return `Add ${relationOptions.find((option) => option.value === relation.value)!.label.toLowerCase()}`
})
const subtitle = computed(() => (anchor.value ? `Relative of ${anchor.value.name}` : ''))
const showsChildRelation = computed(() => !!anchor.value && relation.value !== 'partner')
const familyOptions = computed(() =>
  families.value.map((family) => ({
    value: family.family_id,
    label: family.partner ? `With ${shortName(family.partner)}` : 'Without a partner',
    hint: familyDates(family),
  })),
)
const asksFamily = computed(() => relation.value === 'child' && families.value.length > 1)
const nameError = computed(() =>
  touched.value && who.value === 'new' && !given.value.trim() && !surname.value.trim()
    ? 'A given name or a surname'
    : '',
)
const relationText = computed(() => {
  if (relation.value === 'child' && families.value.length === 1) {
    const partner = families.value[0]!.partner
    return partner ? `Child of ${anchor.value?.name} and ${shortName(partner)}` : ''
  }
  return ''
})

function reset() {
  relation.value = props.target.relation ?? 'child'
  who.value = 'new'
  given.value = ''
  patronymic.value = ''
  surname.value = ''
  sex.value = props.target.sex ?? 'unknown'
  birthDate.value = ''
  birthPlace.value = null
  deathDate.value = ''
  deathPlace.value = null
  placesPending.value = { birth: false, death: false }
  override.value = null
  anchorRecord.value = null
  childRelation.value = 'birth'
  familyId.value = ''
  thisIsMe.value = false
  offerMe.value = false
  families.value = []
  query.value = ''
  results.value = []
  picked.value = null
  failure.value = ''
  errors.value = {}
  rule.value = null
  touched.value = false
}

// A reopened form or a newer search wins over answers still on their way.
const contextGate = useRequestGate({ abortable: true, invalidateOn: show })
const searchGate = useRequestGate({ abortable: true, invalidateOn: show })

async function loadContext() {
  const request = contextGate.start()
  try {
    const [home, any] = await Promise.all([
      api.homePerson({ signal: request.signal }),
      api.people({ limit: 1 }, { signal: request.signal }),
    ])
    if (!request.isCurrent()) return
    offerMe.value = !home.person
    thisIsMe.value = !home.person && any.total === 0
  } catch {
    // Without the answer the toggle stays hidden; adding still works.
  }
  if (anchor.value && request.isCurrent()) {
    try {
      const person = await api.person(anchor.value.id, { signal: request.signal })
      if (!request.isCurrent()) return
      anchorRecord.value = person
      families.value = person.relatives.families
      if (families.value.length) familyId.value = families.value[0]!.family_id
    } catch {
      // A child of a person with several families then gets the server's question.
    }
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

// What Auto will say: a typed death or birth first, else what the anchor passes on.
const predicted = computed(() =>
  predictLiving({
    birth: birthDate.value,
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
  }),
)
// A rule answer goes on the control it names: the picked person, the family, else the form.
const personRule = computed(() =>
  rule.value && who.value === 'existing' && rule.value.path.startsWith('person_id')
    ? rule.value
    : null,
)
const familyRuleText = computed(() =>
  rule.value && asksFamily.value && rule.value.path === 'family_id' ? rule.value.message : null,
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
        patronymic: patronymic.value.trim() || null,
        surname: surname.value.trim() || null,
      },
    ],
    sex: sex.value,
    living_override: override.value,
    birth: vital(birthDate.value, birthPlace.value),
    death: vital(deathDate.value, deathPlace.value),
  }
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
  try {
    let saved: PersonSummary
    if (anchor.value) {
      const answer = await api.addRelative(anchor.value.id, {
        relation: relation.value,
        child_relation: showsChildRelation.value ? childRelation.value : 'birth',
        family_id: relation.value === 'child' && familyId.value ? familyId.value : null,
        ...(who.value === 'existing' ? { person_id: picked.value!.id } : { person: personInput() }),
      })
      saved = answer.person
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
    if (mine === opening) show.value = false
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
      errorAt(found, 'family_id')
    if (!placed) failure.value = requestFailureMessage(error, 'The person could not be saved')
  }
}
</script>

<template>
  <ModalCard v-model:show="show" :title="title" :subtitle="subtitle" size="compact" :busy="busy">
    <form class="fam-add" @submit.prevent="save">
      <FormStack>
        <FormField v-if="anchor" group label="Relation">
          <SegmentedPicker
            v-model="relation"
            :options="relationOptions"
            aria-label="Relation"
            size="small"
          />
        </FormField>
        <FormField v-if="anchor" group label="Who">
          <SegmentedPicker
            v-model="who"
            :options="whoOptions"
            aria-label="New or existing person"
            size="small"
          />
        </FormField>

        <template v-if="who === 'new'">
          <div class="fam-add__grid">
            <FormField label="Given name" :error="nameError || errorAt(errors, 'given')">
              <n-input v-model:value="given" placeholder="e.g. Mykola" maxlength="120" />
            </FormField>
            <FormField label="Patronymic" optional>
              <n-input v-model:value="patronymic" placeholder="e.g. Petrovych" maxlength="120" />
            </FormField>
          </div>
          <FormField
            label="Birth surname"
            optional
            hint="The surname at birth; married names come later"
          >
            <n-input v-model:value="surname" placeholder="e.g. Kovalenko" maxlength="120" />
          </FormField>
          <FormField group label="Sex">
            <SegmentedPicker
              v-model="sex"
              :options="SEX_OPTIONS"
              aria-label="Sex"
              size="small"
              fit="content"
            />
          </FormField>
          <FormField label="Born" optional :error="errorAt(errors, 'birth', 'date')">
            <n-input
              v-model:value="birthDate"
              placeholder="14 May 1921, abt. 1890"
              maxlength="120"
              :input-props="{ 'aria-label': 'Born' }"
            />
          </FormField>
          <PlacePicker
            :key="`birth-${formKey}`"
            v-model="birthPlace"
            label="Birth place"
            :error="errorAt(errors, 'birth', 'place_id')"
            :disabled="saving"
            @pending="(value: boolean) => (placesPending.birth = value)"
          />
          <FormField label="Died" optional :error="errorAt(errors, 'death', 'date')">
            <n-input
              v-model:value="deathDate"
              placeholder="bef. 1920, 1941–1945"
              maxlength="120"
              :input-props="{ 'aria-label': 'Died' }"
            />
          </FormField>
          <PlacePicker
            :key="`death-${formKey}`"
            v-model="deathPlace"
            label="Death place"
            :error="errorAt(errors, 'death', 'place_id')"
            :disabled="saving"
            @pending="(value: boolean) => (placesPending.death = value)"
          />
          <LivingControl
            v-model="override"
            :records="predicted"
            :error="errorAt(errors, 'living_override')"
          />
        </template>

        <FormField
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
            <InteractiveRow
              v-for="(item, index) in results"
              :key="item.id"
              :last="index === results.length - 1"
              :class="{ 'fam-add__picked': picked?.id === item.id }"
              @activate="picked = item"
            >
              <template #leading
                ><Portrait :id="item.id" :url="item.portrait_url" :size="28" /></template
              >
              <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
              <span class="fam-row-sub fam-ellipsis">{{ item.lifespan }}</span>
            </InteractiveRow>
          </div>
          <p v-else-if="query.trim()" class="fam-add__empty">Nobody by that name yet.</p>
        </FormField>

        <FormField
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
        </FormField>
        <FormField
          v-if="asksFamily"
          group
          label="Family"
          :error="errorAt(errors, 'family_id') || (familyRuleText ?? '')"
        >
          <SegmentedPicker
            v-model="familyId"
            :options="familyOptions"
            aria-label="Which family"
            size="small"
            fit="content"
          />
        </FormField>
        <p v-else-if="relationText" class="fam-add__empty">{{ relationText }}</p>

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
          <SoftButton size="small" @click="openExisting(rule.existingFamilyId)"
            >Open the existing family</SoftButton
          >
        </div>
      </FormStack>
      <button type="submit" hidden />
    </form>
    <template #footer>
      <ModalFooter>
        <SoftButton :disabled="busy" @click="show = false">Cancel</SoftButton>
        <ActionButton :loading="saving" :disabled="placePending" @click="save">Save</ActionButton>
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
.fam-add__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
}
.fam-add__results {
  margin-top: 8px;
  border: 1px solid var(--color-border);
  border-radius: 10px;
  overflow: hidden;
}
.fam-add__picked {
  background: var(--color-brand-soft);
}
.fam-add__empty {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
</style>
