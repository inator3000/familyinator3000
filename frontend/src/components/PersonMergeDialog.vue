<script setup lang="ts">
import {
  Icon,
  Field,
  FormStack,
  InlineNotice,
  Row,
  Loading,
  Modal,
  ModalFooter,
  SearchInput,
  Button,
  ToneChip,
  useRequestGate,
  requestFailureMessage,
  Eyebrow,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { computed, ref, shallowRef, watch } from 'vue'
import { api } from '../api/client'
import type {
  ChildRelation,
  MergeRelationConflict,
  Person,
  PersonMerge,
  PersonSummary,
} from '../api/contracts'
import { conflictTexts, count, SEX_OPTIONS, shortName, vitalText } from '../lib/people'
import { useIsMobile } from '../lib/viewport'
import Portrait from './Portrait.vue'
import RelationChoice from './RelationChoice.vue'
import { useArchiveImportStore } from '../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

/**
 * Merge one person into another: pick the other person, compare the
 * two side by side, read the full preview (what moves, every conflict it creates), confirm.
 * The person page's own person goes into the picked one unless "Keep … instead" swaps them.
 * `into` opens the comparison with that person straight away (a duplicate suggestion).
 */
const props = withDefaults(defineProps<{ show: boolean; person: Person; into?: string | null }>(), {
  into: null,
})
const emit = defineEmits<{ 'update:show': [value: boolean]; merged: [id: string] }>()

const isMobile = useIsMobile()
const query = ref('')
const results = ref<PersonSummary[]>([])
const searchGate = useRequestGate({ abortable: true })
const other = shallowRef<Person | null>(null)
/** Which of the two stays: the picked person (the default) or the page's own. */
const keepPicked = ref(true)
const preview = shallowRef<PersonMerge | null>(null)
// The answers where two claims disagree on a child, by `relationKey`.
const relationChoices = ref<Record<string, ChildRelation>>({})
const relationKey = (row: MergeRelationConflict) =>
  `${row.family_id} ${row.child_id} ${row.parent_id}`
// One child and parent in two families: the other parent tells the rows apart, or, with
// none or the same name in both, the family's number.
function familyAside(row: MergeRelationConflict) {
  const same = (preview.value?.relation_conflicts ?? []).filter(
    (other) => other.child_id === row.child_id && other.parent_id === row.parent_id,
  )
  if (same.length < 2) return null
  const name = row.co_parent_name
  return name && same.filter((other) => other.co_parent_name === name).length === 1
    ? `with ${name}`
    : `in family ${same.indexOf(row) + 1} of ${same.length}`
}
const previewGate = useRequestGate({ abortable: true })
const loadingPreview = ref(false)
const refused = ref('')
const failure = ref('')
let opening = 0

const source = computed(() => (keepPicked.value ? props.person : other.value))
const target = computed(() => (keepPicked.value ? other.value : props.person))

function close() {
  emit('update:show', false)
}

watch(
  () => props.show,
  (open) => {
    if (!open) return
    opening++
    query.value = ''
    results.value = []
    other.value = null
    keepPicked.value = true
    preview.value = null
    refused.value = ''
    failure.value = ''
    if (props.into) void pick(props.into)
    else void search('')
  },
  { immediate: true },
)

async function search(text: string) {
  const request = searchGate.start()
  try {
    // One more than shown, so leaving the person out still leaves a full list.
    const page = await api.people(text ? { q: text, limit: 9 } : { sort: 'updated', limit: 9 }, {
      signal: request.signal,
    })
    if (request.isCurrent())
      results.value = page.items.filter((item) => item.id !== props.person.id).slice(0, 8)
  } catch {
    if (request.isCurrent()) results.value = []
  }
}
let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(query, (text) => {
  clearTimeout(searchTimer)
  searchGate.invalidate()
  searchTimer = setTimeout(() => void search(text.trim()), 200)
})

async function pick(id: string) {
  const mine = opening
  failure.value = ''
  try {
    const record = await api.person(id)
    if (mine !== opening) return
    other.value = record
    await loadPreview()
  } catch (error) {
    if (mine === opening)
      failure.value = requestFailureMessage(error, 'This person could not be loaded')
  }
}

async function loadPreview() {
  const from = source.value
  const into = target.value
  if (!from || !into) return
  const request = previewGate.start()
  loadingPreview.value = true
  preview.value = null
  relationChoices.value = {}
  refused.value = ''
  try {
    const answer = await api.previewPersonMerge(from.id, into.id, { signal: request.signal })
    if (request.isCurrent()) preview.value = answer
  } catch (error) {
    if (request.isCurrent())
      refused.value = requestFailureMessage(error, 'The merge could not be checked')
  } finally {
    if (request.isCurrent()) loadingPreview.value = false
  }
}

function swap() {
  keepPicked.value = !keepPicked.value
  void loadPreview()
}
function back() {
  previewGate.invalidate()
  other.value = null
  preview.value = null
  refused.value = ''
  loadingPreview.value = false
  keepPicked.value = true
}

const { pending, run: merge } = useAsyncAction(async () => {
  const from = source.value
  const into = target.value
  if (!from || !into || !preview.value) return
  const mine = opening
  failure.value = ''
  try {
    const relations = preview.value.relation_conflicts.map((row) => ({
      family_id: row.family_id,
      child_id: row.child_id,
      parent_id: row.parent_id,
      relation: relationChoices.value[relationKey(row)] ?? row.chosen,
    }))
    await api.mergePerson(from.id, into.id, relations)
    if (mine !== opening) return
    emit('merged', into.id)
    close()
  } catch (error) {
    if (mine === opening)
      failure.value = requestFailureMessage(error, 'The people could not be merged')
  }
})

/** What the texts below call each of the two: the name; where the names are the same, with
 * the years; where those are the same too, by what happens to the record. */
const called = computed(() => {
  const from = source.value
  const into = target.value
  if (!from || !into) return { from: '', into: '' }
  const names = { from: shortName(from), into: shortName(into) }
  if (names.from !== names.into) return names
  if (from.lifespan && into.lifespan && from.lifespan !== into.lifespan)
    return {
      from: `${names.from} (${from.lifespan})`,
      into: `${names.into} (${into.lifespan})`,
    }
  return { from: 'the record that goes', into: 'the record that stays' }
})
const sentence = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

// -- the comparison --------------------------------------------------------------

type Row = { label: string; values: [string[], string[]] }

function facts(record: Person) {
  const r = record.relatives
  const parents = r.parents.flatMap((family) => family.parents.map((p) => p.person.display_name))
  const partners = r.families
    .map((family) => family.partner?.display_name)
    .filter((name): name is string => !!name)
  const children = r.families.flatMap((family) => family.children.map((c) => shortName(c.person)))
  return {
    names: record.names.map((name) => name.display),
    born: record.birth ? [vitalText(record.birth)] : [],
    died: record.death ? [vitalText(record.death)] : [],
    parents,
    partners,
    children,
    photos: record.media.length
      ? [count(record.media.length, 'photo or scan', 'photos and scans')]
      : [],
  }
}

const pair = computed(() => {
  const from = source.value
  const into = target.value
  return from && into ? ([from, into] as const) : null
})
const rows = computed<Row[]>(() => {
  if (!pair.value) return []
  const [a, b] = pair.value.map(facts) as [ReturnType<typeof facts>, ReturnType<typeof facts>]
  const labels: [keyof typeof a, string][] = [
    ['names', 'Names'],
    ['born', 'Born'],
    ['died', 'Died'],
    ['parents', 'Parents'],
    ['partners', 'Partners'],
    ['children', 'Children'],
    ['photos', 'Photos'],
  ]
  return labels
    .filter(([key]) => a[key].length || b[key].length)
    .map(([key, label]) => ({ label, values: [a[key], b[key]] }))
})

// -- the preview -----------------------------------------------------------------

/** What moves, as sentences: "3 events move; 1 identical event is kept once…". */
const moves = computed(() => {
  const answer = preview.value
  const from = source.value
  const into = target.value
  if (!answer || !from || !into) return []
  const m = answer.moves
  const them = called.value.into
  const lines: string[] = []
  if (m.names)
    lines.push(`${count(m.names, 'name becomes', 'names become')} another name of ${them}`)
  if (m.names_same)
    lines.push(`${count(m.names_same, 'name', 'names')} ${them} already has: kept once`)
  if (m.events) lines.push(`${count(m.events, 'event moves', 'events move')} to ${them}`)
  if (m.events_same)
    lines.push(
      `${count(m.events_same, 'event', 'events')} ${them} already has (type, date, place and description): kept once, with the sources of both`,
    )
  if (m.families) lines.push(`${count(m.families, 'family passes', 'families pass')} to ${them}`)
  if (m.families_joined)
    lines.push(
      `${count(m.families_joined, 'family', 'families')} of a couple ${them} already has: they become one, children and events joined`,
    )
  if (m.parents)
    lines.push(
      `${sentence(them)} becomes the child in ${count(m.parents, "parents' family", "parents' families")}`,
    )
  if (m.citations)
    lines.push(count(m.citations, 'citation of the person moves', 'citations of the person move'))
  if (m.media) lines.push(`${count(m.media, 'photo or scan moves', 'photos and scans move')}`)
  if (m.missing_media)
    lines.push(
      `${count(m.missing_media, 'missing file', 'missing files')} of an import will attach to ${them} when uploaded`,
    )
  if (m.portrait === 'taken') lines.push(`${sentence(them)} takes the portrait (they have none)`)
  if (m.biography === 'joined') lines.push(`The biography is added after the one of ${them}`)
  if (m.biography === 'taken') lines.push(`The biography moves to ${them}`)
  if (m.home)
    lines.push(`${sentence(them)} becomes the Home person of ${count(m.home, 'member', 'members')}`)
  if (!lines.length) lines.push('Nothing moves but the record itself')
  return lines
})
const KIND_TEXT: Record<string, string> = { married: 'Married', partners: 'Partners' }
const sexText = (value: string) =>
  SEX_OPTIONS.find((option) => option.value === value)?.label ?? value
/** What the merged record says otherwise and only one of the two can stay. */
const dropped = computed(() => {
  const lines = (preview.value?.dropped ?? []).map(({ field, kept, other, about }) => {
    if (field === 'sex') return `Sex: ${sexText(kept)} stays, ${sexText(other)} is dropped`
    if (field === 'living') return `Living: ${sentence(kept)} stays, ${sentence(other)} is dropped`
    if (field === 'call_name')
      return `Goes by, for ${about ?? 'the same name'}: ${kept} stays, ${other} is dropped`
    return `Family with ${about ?? 'the same partner'}: ${KIND_TEXT[kept] ?? kept} stays, ${KIND_TEXT[other] ?? other} is dropped`
  })
  if (preview.value?.moves.portrait === 'kept' && source.value?.portrait_url)
    lines.push(
      `Portrait: the one of ${called.value.into} stays; the other is dropped, its photo moves`,
    )
  return lines
})
const conflicts = computed(() => (preview.value ? conflictTexts(preview.value.person) : []))
const title = computed(() =>
  other.value ? 'Merge two people' : `Merge ${shortName(props.person)} into another person`,
)
</script>

<template>
  <Modal
    :show="show"
    :title="title"
    :size="other ? 'wide' : 'compact'"
    :busy="pending"
    @update:show="(value: boolean) => emit('update:show', value)"
  >
    <div class="person-merge">
      <template v-if="!other">
        <Field group label="The person they are a duplicate of">
          <SearchInput
            v-model="query"
            placeholder="Search by name, any script"
            aria-label="Search the person to merge into"
          />
          <div v-if="results.length" class="person-merge__results">
            <Row
              v-for="item in results"
              :key="item.id"
              :aria-label="`${item.display_name}, ${item.lifespan}`"
              @activate="pick(item.id)"
            >
              <template #leading
                ><Portrait :id="item.id" :url="item.portrait_url" :size="28" /></template
              >
              <span class="fam-row-title fam-ellipsis">{{ item.display_name }}</span>
              <span class="fam-row-sub fam-ellipsis">{{ item.lifespan }}</span>
            </Row>
          </div>
          <p v-else-if="query.trim()" class="person-merge__empty">Nobody by that name.</p>
        </Field>
        <p class="person-merge__lead">
          Pick the record that describes the same person. You compare the two and see everything the
          merge does before anything changes.
        </p>
      </template>

      <template v-else-if="pair">
        <div class="person-merge__compare" :class="{ 'person-merge__compare--stacked': isMobile }">
          <section
            v-for="(record, side) in pair"
            :key="record.id"
            class="person-merge__side"
            :aria-label="side === 0 ? 'Merged and deleted' : 'Stays'"
          >
            <header class="person-merge__who">
              <Portrait :id="record.id" :url="record.portrait_url" :size="44" shape="rounded" />
              <div class="person-merge__who-copy">
                <Eyebrow>{{ side === 0 ? 'Merged, then deleted' : 'Stays' }}</Eyebrow>
                <div class="person-merge__name">{{ record.display_name }}</div>
                <div class="fam-row-sub">{{ record.lifespan }}</div>
              </div>
            </header>
            <dl class="person-merge__facts">
              <template v-for="row in rows" :key="row.label">
                <dt>{{ row.label }}</dt>
                <dd>
                  <template v-if="row.values[side]!.length">
                    <span
                      v-for="(value, index) in row.values[side]"
                      :key="index"
                      class="person-merge__value"
                      >{{
                        value
                      }}</span
                    >
                  </template>
                  <span v-else class="person-merge__none">—</span>
                </dd>
              </template>
            </dl>
          </section>
        </div>
        <div class="person-merge__swap">
          <Button variant="soft" size="small" :disabled="pending" @click="swap">
            <template #icon
              ><Icon aria-hidden="true"><component :is="icons.transactions" /></Icon></template
            >Keep
            {{ called.from === 'the record that goes' ? 'the other one' : called.from }}
            instead
          </Button>
          <Button size="small" variant="quiet" :disabled="pending" @click="back"
            >Pick another person</Button
          >
        </div>

        <section class="person-merge__preview" aria-label="What the merge does">
          <Eyebrow>What the merge does</Eyebrow>
          <Loading v-if="loadingPreview" label="Checking the merge…" />
          <InlineNotice v-else-if="refused" tone="error">{{ refused }}</InlineNotice>
          <template v-else-if="preview">
            <ul class="person-merge__moves">
              <li v-for="line in moves" :key="line">{{ line }}</li>
            </ul>
            <InlineNotice v-if="dropped.length" tone="warning">
              <div v-for="line in dropped" :key="line">{{ line }}</div>
            </InlineNotice>
            <div v-if="conflicts.length" class="person-merge__conflicts">
              <span>Competing records, shown as a conflict on the page:</span>
              <span class="fam-chip-row">
                <ToneChip v-for="text in conflicts" :key="text" compact color="var(--fam-conflict)">
                  <template #leading
                    ><Icon aria-hidden="true"><component :is="icons.alert" /></Icon></template
                  >{{ text }}
                </ToneChip>
              </span>
            </div>
            <div v-if="preview.relation_conflicts.length" class="person-merge__disagree">
              <span v-if="preview.relation_conflicts.some((row) => row.child_id !== target!.id)">
                Two families of one couple become one and say different things about how a child
                belongs to a parent. The answer in the family of {{ called.into }} is chosen.
              </span>
              <span v-if="preview.relation_conflicts.some((row) => row.child_id === target!.id)">
                {{ sentence(called.from) }}
                and {{ called.into }} are both children of one family and the two records say
                different things about how they belong to a parent. The answer of the person who
                stays is preselected.
              </span>
              <FormStack>
                <RelationChoice
                  v-for="row in preview.relation_conflicts"
                  :key="relationKey(row)"
                  :child="row.child_name"
                  :parent="row.parent_name"
                  :aside="familyAside(row)"
                  :claims="[row.kept, row.other]"
                  :disabled="pending"
                  :model-value="relationChoices[relationKey(row)] ?? row.chosen"
                  @update:model-value="
                    (value: ChildRelation) =>
                      (relationChoices = { ...relationChoices, [relationKey(row)]: value })
                  "
                />
              </FormStack>
            </div>
            <InlineNotice
              v-for="warning in preview.warnings"
              :key="warning.family_id"
              tone="warning"
            >
              After the merge: {{ warning.message }}, and the two are partners. The merge is allowed
              all the same.
            </InlineNotice>
            <InlineNotice tone="warning">
              A merge cannot be undone. {{ sentence(called.from) }} is deleted; links to it open
              {{ called.into }}.
            </InlineNotice>
          </template>
        </section>
      </template>
      <Loading v-else-if="!failure" label="Loading…" />
      <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
    </div>
    <template #footer>
      <ModalFooter>
        <Button variant="soft" :disabled="pending" @click="close">Cancel</Button>
        <Button
          variant="soft"
          v-if="other"
          tone="danger"
          :loading="pending"
          :disabled="archive.active || !preview || loadingPreview"
          @click="merge"
        >
          <template #icon
            ><Icon aria-hidden="true"><component :is="icons.merge" /></Icon></template
          >Merge
        </Button>
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.person-merge {
  display: grid;
  gap: 14px;
  min-width: 0;
}
.person-merge__results {
  margin-top: 6px;
}
.person-merge__empty,
.person-merge__lead {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 13px;
}
.person-merge__compare {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
}
.person-merge__compare--stacked {
  grid-template-columns: minmax(0, 1fr);
}
.person-merge__side {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--color-border);
  border-radius: 12px;
}
.person-merge__side:last-child {
  border-color: var(--color-brand);
}
.person-merge__who {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}
.person-merge__who-copy {
  min-width: 0;
}
.person-merge__name {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.person-merge__facts {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  gap: 6px 10px;
  margin: 0;
  font-size: 13px;
}
.person-merge__facts dt {
  color: var(--color-text-muted);
}
.person-merge__facts dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}
.person-merge__value {
  display: block;
}
.person-merge__none {
  color: var(--color-text-muted);
}
.person-merge__swap {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.person-merge__preview {
  display: grid;
  gap: 10px;
}
.person-merge__moves {
  margin: 0;
  padding-left: 18px;
  font-size: 14px;
  line-height: 1.5;
}
.person-merge__conflicts,
.person-merge__disagree {
  display: grid;
  gap: 6px;
  font-size: 13px;
}
.person-merge__disagree {
  gap: 10px;
}
</style>
