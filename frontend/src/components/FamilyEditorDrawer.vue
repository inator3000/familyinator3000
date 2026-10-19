<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { NIcon } from 'naive-ui'
import {
  ArrowDownOutline,
  ArrowUpOutline,
  CloseOutline,
  PersonAddOutline,
  TrashOutline,
} from '@vicons/ionicons5'
import {
  ActionButton,
  FormField,
  FormStack,
  InlineNotice,
  InteractiveRow,
  LoadingState,
  ModalCard,
  ModalFooter,
  ResponsiveDrawer,
  SearchInput,
  SegmentedPicker,
  SelectChip,
  SoftButton,
  useAsyncAction,
  useRequestGate,
} from '@inator/ui-kit'
import { isNotFoundFailure, requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../api/client'
import type {
  ChildRelation,
  Family,
  FamilyKind,
  FamilyMember,
  PersonSummary,
} from '../api/contracts'
import { familyRule } from '../lib/errors'
import { count, familyDates, givenName, shortName } from '../lib/people'
import Portrait from './Portrait.vue'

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
const query = ref('')
const results = ref<PersonSummary[]>([])
const problem = ref<{ key: string; message: string; existingFamilyId: string | null } | null>(null)
const busyKey = ref('')
const confirming = ref(false)

const kindOptions: { label: string; value: FamilyKind }[] = [
  { label: 'Married', value: 'married' },
  { label: 'Partners', value: 'partners' },
  { label: 'Unknown', value: 'unknown' },
]
const relationOptions: { label: string; value: ChildRelation }[] = [
  { label: 'Birth', value: 'birth' },
  { label: 'Adopted', value: 'adopted' },
  { label: 'Step', value: 'step' },
  { label: 'Foster', value: 'foster' },
  { label: 'Unknown', value: 'unknown' },
]
const linkRelationOptions = relationOptions.slice(0, 4)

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

function reset() {
  family.value = null
  loadFailure.value = ''
  linking.value = null
  linkRelation.value = 'birth'
  query.value = ''
  results.value = []
  problem.value = null
  busyKey.value = ''
  confirming.value = false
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
    } catch (error) {
      if (mine !== opening) return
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
  const field: Relation = target === 'partner1' ? 'relation1' : 'relation2'
  const others = children.value.filter((child) => child[field] !== relation)
  void run('link', async (id) => {
    // The children's relation to the slot first, so a step partner never counts as a
    // third birth parent on the way in.
    for (const child of others) await api.updateChild(id, child.person.id, { [field]: relation })
    return api.updateFamily(
      id,
      target === 'partner1' ? { partner1_id: person.id } : { partner2_id: person.id },
    )
  })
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
  <ResponsiveDrawer
    v-model="show"
    title="Edit family"
    :subtitle="subtitle"
    :width="540"
    height-preset="viewport"
    :closable="!pending"
    :mask-closable="!pending"
    :swipe-to-close="!pending"
    :close-on-esc="!pending"
  >
    <LoadingState v-if="loading && !family" label="Loading the family…" />
    <InlineNotice v-else-if="loadFailure" tone="error">{{ loadFailure }}</InlineNotice>

    <FormStack v-else-if="family">
      <FormField group label="Relationship" :error="problemAt('kind')?.message">
        <SegmentedPicker
          :model-value="family.kind"
          :options="kindOptions"
          :disabled="pending"
          aria-label="Relationship"
          size="small"
          @update:model-value="setKind"
        />
      </FormField>

      <FormField group label="Partners">
        <div v-for="entry in slots" :key="entry.slot" class="fam-family__slot">
          <div v-if="entry.person" class="fam-family__member">
            <Portrait :id="entry.person.id" :size="32" />
            <div class="fam-family__names">
              <span class="fam-row-title fam-ellipsis">{{ shortName(entry.person) }}</span>
              <span class="fam-row-sub fam-ellipsis fam-years">{{ entry.person.lifespan }}</span>
            </div>
            <SoftButton
              v-if="canRemove"
              size="tiny"
              variant="quiet"
              icon-only
              :disabled="pending"
              :loading="busyKey === entry.slot"
              :aria-label="`Remove ${shortName(entry.person)} from the family`"
              @click="removePartner(entry.slot)"
            >
              <template #icon><n-icon :component="CloseOutline" /></template>
            </SoftButton>
          </div>
          <SoftButton
            v-else-if="linking !== entry.slot"
            size="small"
            :disabled="pending"
            @click="openLink(entry.slot)"
          >
            <template #icon><n-icon :component="PersonAddOutline" /></template>Link a partner
          </SoftButton>
          <p v-if="problemAt(entry.slot)" class="fam-family__error" role="alert">
            {{ problemAt(entry.slot)!.message }}
          </p>
        </div>
      </FormField>

      <section v-if="linking" class="fam-family__link" :aria-label="linkTitle">
        <FormField
          v-if="linking === 'child' || children.length"
          group
          :label="linking === 'child' ? 'Child relation' : 'Their relation to the children'"
          :hint="
            linking === 'child'
              ? 'To both partners; each can be changed after'
              : 'For every child here; each can be changed after'
          "
        >
          <SegmentedPicker
            v-model="linkRelation"
            :options="linkRelationOptions"
            :disabled="pending"
            aria-label="Relation"
            size="small"
          />
        </FormField>
        <FormField group :label="linkTitle">
          <SearchInput
            v-model="query"
            placeholder="Search by name, any script"
            aria-label="Search people"
          />
          <div v-if="problemAt('link')" class="fam-family__problem">
            <p class="fam-family__error" role="alert">{{ problemAt('link')!.message }}</p>
            <SoftButton
              v-if="problemAt('link')!.existingFamilyId"
              size="tiny"
              @click="openExisting(problemAt('link')!.existingFamilyId!)"
              >Open the existing family</SoftButton
            >
          </div>
          <div v-if="results.length" class="fam-family__results">
            <InteractiveRow
              v-for="(item, index) in results"
              :key="item.id"
              :last="index === results.length - 1"
              :disabled="pending"
              @activate="pick(item)"
            >
              <template #leading><Portrait :id="item.id" :size="28" /></template>
              <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
              <span class="fam-row-sub fam-ellipsis">{{ item.lifespan }}</span>
            </InteractiveRow>
          </div>
          <p v-else-if="query.trim()" class="fam-family__note">Nobody by that name yet.</p>
        </FormField>
        <div>
          <SoftButton size="small" :disabled="pending" @click="closeLink">Cancel</SoftButton>
        </div>
      </section>

      <FormField group label="Children" hint="In birth order">
        <p v-if="!children.length" class="fam-family__note">No children in this family.</p>
        <ol v-else class="fam-family__children">
          <li v-for="(child, index) in children" :key="child.person.id" class="fam-family__child">
            <div class="fam-family__member">
              <Portrait :id="child.person.id" :size="28" />
              <div class="fam-family__names">
                <span class="fam-row-title fam-ellipsis">{{ shortName(child.person) }}</span>
                <span class="fam-row-sub fam-ellipsis fam-years">{{ child.person.lifespan }}</span>
              </div>
              <div class="fam-family__tools">
                <SoftButton
                  size="tiny"
                  variant="quiet"
                  icon-only
                  :disabled="pending || index === 0"
                  :aria-label="`Move ${shortName(child.person)} up`"
                  @click="move(child, index, -1)"
                >
                  <template #icon><n-icon :component="ArrowUpOutline" /></template>
                </SoftButton>
                <SoftButton
                  size="tiny"
                  variant="quiet"
                  icon-only
                  :disabled="pending || index === children.length - 1"
                  :aria-label="`Move ${shortName(child.person)} down`"
                  @click="move(child, index, 1)"
                >
                  <template #icon><n-icon :component="ArrowDownOutline" /></template>
                </SoftButton>
                <SoftButton
                  v-if="canRemove"
                  size="tiny"
                  variant="quiet"
                  icon-only
                  :disabled="pending"
                  :loading="busyKey === `child:${child.person.id}`"
                  :aria-label="`Remove ${shortName(child.person)} from the family`"
                  @click="removeChild(child)"
                >
                  <template #icon><n-icon :component="CloseOutline" /></template>
                </SoftButton>
              </div>
            </div>
            <div v-if="filledSlots.length" class="fam-family__relations">
              <span v-for="entry in filledSlots" :key="entry.slot" class="fam-family__relation">
                <span class="fam-family__to fam-ellipsis">to {{ givenName(entry.person!) }}</span>
                <SelectChip
                  :model-value="child[entry.relation]"
                  :options="relationOptions"
                  :disabled="pending"
                  :aria-label="`${shortName(child.person)} to ${shortName(entry.person!)}`"
                  @update:model-value="(value) => setRelation(child, entry.relation, value)"
                />
              </span>
            </div>
            <p v-if="problemAt(`child:${child.person.id}`)" class="fam-family__error" role="alert">
              {{ problemAt(`child:${child.person.id}`)!.message }}
            </p>
          </li>
        </ol>
        <div v-if="linking !== 'child'" class="fam-family__add">
          <SoftButton size="small" :disabled="pending" @click="openLink('child')">
            <template #icon><n-icon :component="PersonAddOutline" /></template>Link a child
          </SoftButton>
        </div>
      </FormField>
    </FormStack>

    <template v-if="family" #footer>
      <ModalFooter>
        <SoftButton tone="danger" :disabled="pending" @click="confirming = true">
          <template #icon><n-icon :component="TrashOutline" /></template>Delete family
        </SoftButton>
        <ActionButton :disabled="pending" @click="show = false">Done</ActionButton>
      </ModalFooter>
    </template>
  </ResponsiveDrawer>

  <ModalCard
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
        <SoftButton :disabled="deleting" @click="confirming = false">Cancel</SoftButton>
        <SoftButton tone="danger" :loading="deleting" @click="deleteFamily">
          <template #icon><n-icon :component="TrashOutline" /></template>Delete
        </SoftButton>
      </ModalFooter>
    </template>
  </ModalCard>
</template>

<style scoped>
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
.fam-family__confirm {
  margin: 0 0 10px;
  font-size: 13.5px;
  line-height: 1.5;
}
</style>
