<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import {
  Button,
  Field,
  FormStack,
  InlineNotice,
  Row,
  Loading,
  Modal,
  ModalFooter,
  Card,
  SearchInput,
  SectionHeader,
  SegmentedPicker,
  useRequestGate,
  Icon,
  CardHeader,
  CardContent,
  TextInput,
  useAsyncAction,
  icons,
} from '@inator3000/ui-kit/v2'
import { apiErrorCode, requestFailureMessage } from '@inator3000/ui-kit/api'
import { api } from '../api/client'
import type { NameForms, NameTry, PatronymicRule, SurnameRule } from '../api/contracts'
import { draftSnapshot } from '../lib/draft'
import { fieldPart, RecordGone, useEditConflict } from '../lib/editConflict'
import { errorAt, fieldErrors } from '../lib/errors'
import { useAuthStore } from '../stores/auth'
import { useArchiveImportStore } from '../stores/archiveImport'
import EditConflictNotice from './EditConflictNotice.vue'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

/** Settings → Name forms: the rules the add form and the research list suggest patronymics
 * and surnames by. Every rule is the archive's data; nothing is filled in by them. Settings
 * shows how many there are; the rules, «Try a name» and the rule forms live in a popup. */

type Kind = 'exact' | 'ending'
interface Draft {
  type: 'patronymic' | 'surname'
  id: string | null
  kind: Kind
  name: string
  son: string
  daughter: string
  masculine: string
  feminine: string
}

const auth = useAuthStore()
const rules = ref<NameForms | null>(null)
const loading = ref(false)
const loadFailure = ref('')
const query = ref('')
const trying = ref('')
const tried = ref<NameTry | null>(null)
const editorOpen = ref(false)
const draft = ref<Draft | null>(null)
const problems = ref<Record<string, string>>({})
const failure = ref('')
/** The rule form as it opened: changed and not saved, closing asks first. */
const opened = ref('')
const dirty = computed(
  () => !!draft.value && (conflict.holds || draftSnapshot(draft.value) !== opened.value),
)
/** The rule the form was filled from; null for a new one. */
const base = shallowRef<PatronymicRule | SurnameRule | null>(null)

const kindOptions: { label: string; value: Kind }[] = [
  { label: 'Father’s name', value: 'exact' },
  { label: 'Ends with', value: 'ending' },
]

const loadGate = useRequestGate({ abortable: true })
async function load() {
  const request = loadGate.start()
  loading.value = true
  loadFailure.value = ''
  try {
    const answer = await api.nameForms({ signal: request.signal })
    if (request.isCurrent()) rules.value = answer
  } catch (error) {
    if (request.isCurrent())
      loadFailure.value = requestFailureMessage(error, 'The name forms could not be loaded')
  } finally {
    if (request.isCurrent()) loading.value = false
  }
}
onMounted(load)

function openEditor() {
  editorOpen.value = true
  // The popup shows the rules as they are now, not as Settings found them.
  if (!loading.value) void load()
}
function closeEditor() {
  editorOpen.value = false
  query.value = ''
  trying.value = ''
}

function count(total: number, one: string, many: string) {
  return `${total} ${total === 1 ? one : many}`
}
const summary = computed(() =>
  rules.value
    ? `${count(rules.value.patronymics?.length ?? 0, 'patronymic rule', 'patronymic rules')} · ${count(
        rules.value.surnames?.length ?? 0,
        'surname rule',
        'surname rules',
      )}`
    : '',
)

const needle = computed(() => query.value.trim().toLocaleLowerCase())
function matches(...parts: string[]) {
  return !needle.value || parts.some((part) => part.toLocaleLowerCase().includes(needle.value))
}
const patronymics = computed(() =>
  (rules.value?.patronymics ?? []).filter((rule) => matches(rule.name, rule.son, rule.daughter)),
)
const surnames = computed(() =>
  (rules.value?.surnames ?? []).filter((rule) => matches(rule.masculine, rule.feminine)),
)

function patronymicTitle(rule: Pick<PatronymicRule, 'kind' | 'name'>) {
  if (rule.kind === 'exact') return rule.name
  return rule.name ? `Ends with -${rule.name}` : 'Any other name'
}
function patronymicText(rule: PatronymicRule) {
  return rule.kind === 'exact'
    ? `${rule.son} · ${rule.daughter}`
    : `-${rule.son} · -${rule.daughter}`
}

// -- Try a name ---------------------------------------------------------------
const tryGate = useRequestGate({ abortable: true, invalidateOn: rules })
let tryTimer: ReturnType<typeof setTimeout> | undefined
function runTry() {
  clearTimeout(tryTimer)
  const text = trying.value.trim()
  if (!text) {
    tried.value = null
    return
  }
  tryTimer = setTimeout(async () => {
    const request = tryGate.start()
    try {
      const answer = await api.tryName(text, { signal: request.signal })
      if (request.isCurrent()) tried.value = answer
    } catch {
      if (request.isCurrent()) tried.value = null
    }
  }, 250)
}
watch(trying, runTry)
// A changed rule shows at once in what the box says.
watch(rules, runTry)

function ruleName(id: string | null | undefined) {
  const rule = rules.value?.patronymics.find((item) => item.id === id)
  return rule ? patronymicTitle(rule).replace('Ends with', 'ends with') : ''
}
function surnameRuleName(id: string | null | undefined) {
  const rule = rules.value?.surnames.find((item) => item.id === id)
  return rule ? `-${rule.masculine} ↔ -${rule.feminine}` : ''
}
const tryLines = computed(() => {
  const answer = tried.value
  if (!answer) return []
  const lines: { label: string; value: string; why: string }[] = []
  lines.push({
    label: 'As a father’s name',
    value: answer.patronymic
      ? `${answer.patronymic.son} / ${answer.patronymic.daughter}`
      : 'no patronymic',
    why: answer.patronymic ? `by ${ruleName(answer.patronymic.rule_id)}` : 'no rule fits',
  })
  lines.push({
    label: 'As a man’s surname',
    value: `${answer.surname.masculine} / ${answer.surname.feminine}`,
    why: answer.surname.rule_id
      ? `by ${surnameRuleName(answer.surname.rule_id)}`
      : 'no rule fits: the same for both',
  })
  lines.push({
    label: 'As a woman’s surname',
    value: answer.masculine.given ?? (answer.masculine.candidates.join(' or ') || '—'),
    why: answer.masculine.given
      ? 'the man’s form'
      : 'ambiguous: no chip until the archive has a man with one of them',
  })
  lines.push({
    label: 'As a patronymic',
    value: answer.father.given ?? (answer.father.candidates.join(' or ') || '—'),
    why: answer.father.given
      ? 'the father’s name'
      : answer.father.candidates.length
        ? 'ambiguous: no chip until the archive has a man with one of them'
        : 'no rule gives it',
  })
  return lines
})

// -- the popup form -----------------------------------------------------------
function openPatronymic(rule?: PatronymicRule) {
  if (!auth.canWrite) return
  fillPatronymic(rule)
  conflict.reset()
}
function fillPatronymic(rule?: PatronymicRule) {
  base.value = rule ?? null
  problems.value = {}
  failure.value = ''
  draft.value = {
    type: 'patronymic',
    id: rule?.id ?? null,
    kind: (rule?.kind as Kind | undefined) ?? 'exact',
    name: rule?.name ?? '',
    son: rule?.son ?? '',
    daughter: rule?.daughter ?? '',
    masculine: '',
    feminine: '',
  }
  opened.value = draftSnapshot(draft.value)
}
function openSurname(rule?: SurnameRule) {
  if (!auth.canWrite) return
  fillSurname(rule)
  conflict.reset()
}
function fillSurname(rule?: SurnameRule) {
  base.value = rule ?? null
  problems.value = {}
  failure.value = ''
  draft.value = {
    type: 'surname',
    id: rule?.id ?? null,
    kind: 'ending',
    name: '',
    son: '',
    daughter: '',
    masculine: rule?.masculine ?? '',
    feminine: rule?.feminine ?? '',
  }
  opened.value = draftSnapshot(draft.value)
}

// -- someone else saved first ----------------------------------------------------
/** One field of the draft, as a ref of its own. */
function field<K extends keyof Draft>(key: K) {
  return computed({
    get: () => draft.value![key],
    set: (value: Draft[K]) => {
      draft.value![key] = value
    },
  })
}
const conflict = useEditConflict<PatronymicRule | SurnameRule>({
  load: async () => {
    const id = draft.value!.id
    const answer = await api.nameForms()
    rules.value = answer
    const rule = [...answer.patronymics, ...answer.surnames].find((item) => item.id === id)
    if (!rule) throw new RecordGone()
    return rule
  },
  typed: () => {
    const rule = base.value!
    if ('masculine' in rule)
      return [
        ...fieldPart('masculine', 'Masculine ending', field('masculine'), rule.masculine),
        ...fieldPart('feminine', 'Feminine ending', field('feminine'), rule.feminine),
      ]
    return [
      ...fieldPart(
        'kind',
        'Matches',
        field('kind'),
        rule.kind as Kind,
        (value) => kindOptions.find((option) => option.value === value)!.label,
      ),
      ...fieldPart('name', 'Father’s name or ending', field('name'), rule.name),
      ...fieldPart('son', 'Son’s form', field('son'), rule.son),
      ...fieldPart('daughter', 'Daughter’s form', field('daughter'), rule.daughter),
    ]
  },
  fill: (rule) => ('masculine' in rule ? fillSurname(rule) : fillPatronymic(rule)),
})

const formTitle = computed(() => {
  const open = draft.value
  if (!open) return ''
  const what = open.type === 'patronymic' ? 'patronymic rule' : 'surname rule'
  return open.id ? `Edit ${what}` : `New ${what}`
})
const formSubtitle = computed(() =>
  draft.value?.type === 'patronymic'
    ? 'A child’s patronymic from the father’s given name'
    : 'A surname’s feminine ending for a masculine one',
)

function required(open: Draft): Record<string, string> {
  const missing: Record<string, string> = {}
  const need = (field: keyof Draft, text: string) => {
    if (!String(open[field]).trim()) missing[field] = text
  }
  if (open.type === 'patronymic') {
    if (open.kind === 'exact') need('name', 'The father’s given name')
    need('son', 'The son’s form')
    need('daughter', 'The daughter’s form')
  } else {
    need('masculine', 'The masculine ending')
    need('feminine', 'The feminine ending')
  }
  return missing
}

/** What the form changed of the rule, and the version it goes by. */
function changesOf<T extends Record<string, string>>(body: T) {
  const rule = base.value as Record<string, unknown> | null
  const changed = Object.entries(body).filter(([key, value]) => value !== rule?.[key])
  return { ...(Object.fromEntries(changed) as Partial<T>), seen_version: base.value?.version }
}

const { pending: saving, run: save } = useAsyncAction(async () => {
  const open = draft.value
  if (!open) return
  failure.value = ''
  problems.value = required(open)
  if (Object.keys(problems.value).length) return
  if (open.id && !dirty.value) {
    draft.value = null
    return
  }
  try {
    if (open.type === 'patronymic') {
      const body = { kind: open.kind, name: open.name, son: open.son, daughter: open.daughter }
      if (open.id) await api.updatePatronymicRule(open.id, changesOf(body))
      else await api.createPatronymicRule(body)
    } else {
      const body = { masculine: open.masculine, feminine: open.feminine }
      if (open.id) await api.updateSurnameRule(open.id, changesOf(body))
      else await api.createSurnameRule(body)
    }
    draft.value = null
    await load()
  } catch (error) {
    if (conflict.refused(error)) return
    const found = fieldErrors(error)
    problems.value = Object.fromEntries(
      ['name', 'son', 'daughter', 'masculine', 'feminine']
        .map((field) => [field, errorAt(found, field)] as const)
        .filter(([, text]) => text),
    )
    if (apiErrorCode(error) === 'name_form.duplicate') {
      const field = open.type === 'patronymic' ? 'name' : 'masculine'
      problems.value = { ...problems.value, [field]: 'There is a rule for this already' }
    } else if (!Object.keys(problems.value).length) {
      failure.value = requestFailureMessage(error, 'The rule could not be saved')
    }
  }
})

const { pending: deleting, run: remove } = useAsyncAction(async () => {
  const open = draft.value
  if (!open?.id) return
  failure.value = ''
  try {
    if (open.type === 'patronymic') await api.deletePatronymicRule(open.id)
    else await api.deleteSurnameRule(open.id)
    draft.value = null
    await load()
  } catch (error) {
    failure.value = requestFailureMessage(error, 'The rule could not be deleted')
  }
})
const busy = computed(() => saving.value || deleting.value)
</script>

<template>
  <Card>
    <CardHeader title="Name forms" />
    <CardContent>
      <p class="fam-names__intro">
        How the add form and the research list suggest a patronymic or a surname. Nothing is filled
        in until you tap a suggestion.
      </p>
      <InlineNotice v-if="loadFailure && !editorOpen" tone="error" class="fam-names__notice">
        {{ loadFailure }}
        <template #actions>
          <Button size="small" @click="load">Retry</Button>
        </template>
      </InlineNotice>
      <div class="fam-names__open">
        <Button :disabled="archive.active" @click="openEditor">
          <template #icon
            ><Icon><component :is="icons.options" /></Icon></template
          >
          {{ auth.canWrite ? 'Edit name forms' : 'Show name forms' }}
        </Button>
        <span v-if="summary" class="fam-names__count">{{ summary }}</span>
      </div>
    </CardContent></Card
  >

  <Modal
    :show="editorOpen"
    title="Name forms"
    size="medium"
    @update:show="(value: boolean) => !value && closeEditor()"
  >
    <Loading v-if="loading && !rules" label="Loading the name forms…" />
    <InlineNotice v-else-if="loadFailure" tone="error">
      {{ loadFailure }}
      <template #actions>
        <Button size="small" @click="load">Retry</Button>
      </template>
    </InlineNotice>
    <template v-else-if="rules">
      <FormStack>
        <Field label="Try a name" hint="What the rules make of it, before you rely on them">
          <TextInput
            v-model="trying"
            placeholder="e.g. Микола, Ковальська, Петрович"
            maxlength="60"
            aria-label="Try a name"
          />
        </Field>
      </FormStack>
      <dl v-if="tryLines.length" class="fam-names__tried" aria-live="polite">
        <div v-for="line in tryLines" :key="line.label" class="fam-names__line">
          <dt>{{ line.label }}</dt>
          <dd>
            <span class="fam-names__value">{{ line.value }}</span>
            <span class="fam-names__why">{{ line.why }}</span>
          </dd>
        </div>
      </dl>

      <SearchInput
        v-model="query"
        class="fam-names__search"
        placeholder="Search the rules"
        aria-label="Search the rules"
      />

      <section class="fam-names__list" aria-label="Patronymics">
        <SectionHeader title="Patronymics" size="sm">
          <template v-if="auth.canWrite" #actions>
            <Button size="small" :disabled="archive.active" @click="openPatronymic()">
              <template #icon
                ><Icon><component :is="icons.add" /></Icon></template
              >Add
            </Button>
          </template>
        </SectionHeader>
        <p v-if="!patronymics.length" class="fam-names__empty">No rule matches.</p>
        <div v-else class="fam-rows fam-names__rows">
          <Row
            v-for="rule in patronymics"
            :key="rule.id"
            :interactive="auth.canWrite"
            @activate="openPatronymic(rule)"
          >
            <span class="fam-row-title fam-ellipsis">{{ patronymicTitle(rule) }}</span>
            <span class="fam-row-sub fam-ellipsis">{{ patronymicText(rule) }}</span>
          </Row>
        </div>
      </section>

      <section class="fam-names__list" aria-label="Surnames">
        <SectionHeader title="Surnames" size="sm">
          <template v-if="auth.canWrite" #actions>
            <Button size="small" :disabled="archive.active" @click="openSurname()">
              <template #icon
                ><Icon><component :is="icons.add" /></Icon></template
              >Add
            </Button>
          </template>
        </SectionHeader>
        <p v-if="!surnames.length" class="fam-names__empty">No rule matches.</p>
        <div v-else class="fam-rows fam-names__rows">
          <Row
            v-for="rule in surnames"
            :key="rule.id"
            :interactive="auth.canWrite"
            @activate="openSurname(rule)"
          >
            <span class="fam-row-title fam-ellipsis"
              >-{{ rule.masculine }}
              ↔ -{{ rule.feminine }}</span
            >
          </Row>
        </div>
        <p class="fam-names__empty">A surname no rule fits stays the same for both (Гаврилюк).</p>
      </section>
    </template>
    <template #footer>
      <ModalFooter>
        <Button @click="closeEditor">Close</Button>
      </ModalFooter>
    </template>
  </Modal>

  <Modal
    :show="Boolean(draft)"
    :title="formTitle"
    :subtitle="formSubtitle"
    size="compact"
    :busy="busy"
    :dirty="dirty"
    @update:show="(value: boolean) => !value && (draft = null)"
  >
    <form v-if="draft" @submit.prevent="save">
      <FormStack>
        <EditConflictNotice :conflict="conflict" :disabled="busy" />
        <template v-if="draft.type === 'patronymic'">
          <Field group label="Matches">
            <SegmentedPicker
              v-model="draft.kind"
              :options="kindOptions"
              aria-label="Exact name or ending"
              size="small"
            />
          </Field>
          <Field
            :label="draft.kind === 'exact' ? 'Father’s given name' : 'Ending'"
            :optional="draft.kind === 'ending'"
            :hint="draft.kind === 'ending' ? 'Empty: any name no other rule fits' : ''"
            :error="problems.name"
          >
            <TextInput
              v-model="draft.name"
              :placeholder="draft.kind === 'exact' ? 'e.g. Микола' : 'e.g. ій'"
              maxlength="60"
              :aria-label="draft.kind === 'exact' ? 'Father’s given name' : 'Ending'"
            />
          </Field>
          <Field
            :label="draft.kind === 'exact' ? 'Son’s patronymic' : 'Son’s ending'"
            :error="problems.son"
          >
            <TextInput
              v-model="draft.son"
              :placeholder="draft.kind === 'exact' ? 'e.g. Миколайович' : 'e.g. ійович'"
              maxlength="60"
              :aria-label="'Son’s form'"
            />
          </Field>
          <Field
            :label="draft.kind === 'exact' ? 'Daughter’s patronymic' : 'Daughter’s ending'"
            :error="problems.daughter"
          >
            <TextInput
              v-model="draft.daughter"
              :placeholder="draft.kind === 'exact' ? 'e.g. Миколаївна' : 'e.g. іївна'"
              maxlength="60"
              :aria-label="'Daughter’s form'"
            />
          </Field>
        </template>
        <template v-else>
          <Field label="Masculine ending" :error="problems.masculine">
            <TextInput
              v-model="draft.masculine"
              placeholder="e.g. ський"
              maxlength="60"
              :aria-label="'Masculine ending'"
            />
          </Field>
          <Field label="Feminine ending" :error="problems.feminine">
            <TextInput
              v-model="draft.feminine"
              placeholder="e.g. ська"
              maxlength="60"
              :aria-label="'Feminine ending'"
            />
          </Field>
        </template>
        <InlineNotice v-if="failure" tone="error">{{ failure }}</InlineNotice>
      </FormStack>
      <button type="submit" hidden :disabled="archive.active" />
    </form>
    <template #footer="{ requestClose }">
      <ModalFooter>
        <Button
          v-if="draft?.id"
          tone="danger"
          :loading="deleting"
          :disabled="archive.active || busy"
          @click="remove"
        >
          <template #icon
            ><Icon><component :is="icons.delete" /></Icon></template
          >Delete
        </Button>
        <Button :disabled="busy" @click="requestClose">Cancel</Button>
        <Button variant="primary" :loading="saving" :disabled="archive.active || busy" @click="save"
          >Save</Button
        >
      </ModalFooter>
    </template>
  </Modal>
</template>

<style scoped>
.fam-names__intro {
  margin: 0;
  color: var(--color-text-muted);
  font-size: 13px;
  line-height: 1.5;
}
.fam-names__notice {
  margin-top: 12px;
}
.fam-names__open {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-top: 14px;
}
.fam-names__count {
  color: var(--color-text-muted);
  font-size: 13px;
}
.fam-names__tried {
  display: grid;
  gap: 6px;
  margin: 10px 0 0;
}
.fam-names__line {
  display: grid;
  grid-template-columns: minmax(0, 11em) minmax(0, 1fr);
  gap: 2px 12px;
  font-size: 13px;
}
.fam-names__line dt {
  color: var(--color-text-muted);
}
.fam-names__line dd {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  margin: 0;
  min-width: 0;
}
.fam-names__value {
  font-weight: 600;
  overflow-wrap: anywhere;
}
.fam-names__why {
  color: var(--color-text-muted);
  font-size: 12px;
}
.fam-names__search {
  margin-top: 16px;
}
.fam-names__list {
  margin-top: 14px;
}
.fam-names__rows {
  margin-top: 6px;
}
.fam-names__empty {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
@media (max-width: 600px) {
  .fam-names__line {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
