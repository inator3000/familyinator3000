<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NIcon } from 'naive-ui'
import {
  AddOutline,
  ChevronDownOutline,
  ChevronUpOutline,
  ExpandOutline,
  InformationCircleOutline,
  LocateOutline,
  RemoveOutline,
} from '@vicons/ionicons5'
import {
  ActionButton,
  EmptyState,
  firstQueryValue,
  InlineNotice,
  LoadingState,
  PageCard,
} from '@inator/ui-kit'
import { isNotFoundFailure, requestFailureMessage } from '@inator/ui-kit/api'
import { api } from '../../api/client'
import type { Person, PersonSummary, RelativeKind, Tree } from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import EditPersonDrawer from '../../components/EditPersonDrawer.vue'
import FamilyEditorDrawer from '../../components/FamilyEditorDrawer.vue'
import FocusPicker from '../../components/FocusPicker.vue'
import PersonPanel from '../../components/PersonPanel.vue'
import ProofLegend from '../../components/ProofLegend.vue'
import TreeCanvas from '../../components/TreeCanvas.vue'
import { givenName, shortName } from '../../lib/people'
import { useIsMobile } from '../../lib/viewport'

const route = useRoute()
const router = useRouter()
const isMobile = useIsMobile()

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const MAX = 8
const steps = (value: string | null | undefined, fallback: number) => {
  const n = Number(value)
  return value !== null &&
    value !== undefined &&
    value !== '' &&
    Number.isInteger(n) &&
    n >= 0 &&
    n <= MAX
    ? n
    : fallback
}
const focusParam = computed(() => {
  const value = firstQueryValue(route.query.focus)
  return value && UUID.test(value) ? value : null
})
const up = computed(() => steps(firstQueryValue(route.query.up), 3))
const down = computed(() => steps(firstQueryValue(route.query.down), 2))

const tree = shallowRef<Tree | null>(null)
const loading = ref(true)
const failure = ref('')
const missingFocus = ref(false)
const selected = ref<string | null>(null)
const detail = shallowRef<Person | null>(null)
const expanded = ref(false)
/** Phones keep the legend behind a button; from the tablet up it sits in the corner. */
const legendOpen = ref(false)
const canvas = ref<InstanceType<typeof TreeCanvas> | null>(null)
const panel = ref<InstanceType<typeof PersonPanel> | null>(null)
const panelHeight = ref(0)
const adding = ref(false)
const editing = ref(false)
const target = ref<AddTarget>({ anchor: null, relation: null })
const editingFamily = ref(false)
const editedFamily = ref<string | null>(null)
let pendingReveal: string | null = null
let generation = 0

const people = computed(() => new Map((tree.value?.people ?? []).map((p) => [p.id, p])))
const focusPerson = computed(() =>
  tree.value?.focus_id ? people.value.get(tree.value.focus_id) : undefined,
)
const selectedPerson = computed(() =>
  selected.value ? people.value.get(selected.value) : undefined,
)
const empty = computed(() => !!tree.value && !tree.value.focus_id)

async function load() {
  const mine = ++generation
  const before = selected.value
  loading.value = true
  failure.value = ''
  missingFocus.value = false
  try {
    const answer = await api.tree({ focus: focusParam.value, up: up.value, down: down.value })
    if (mine !== generation) return
    tree.value = answer
    const ids = new Set(answer.people.map((p) => p.id))
    if (pendingReveal && ids.has(pendingReveal)) selected.value = pendingReveal
    else if (!selected.value || !ids.has(selected.value)) selected.value = answer.focus_id
    // The same person stays selected after a refetch (a save): their relatives changed.
    if (selected.value === before) void loadDetail(selected.value)
    if (pendingReveal) {
      const id = pendingReveal
      pendingReveal = null
      await nextTick()
      canvas.value?.reveal(id)
    }
  } catch (error) {
    if (mine !== generation) return
    if (isNotFoundFailure(error) && focusParam.value) missingFocus.value = true
    else failure.value = requestFailureMessage(error, 'The tree could not be loaded')
  } finally {
    if (mine === generation) loading.value = false
  }
}

watch([focusParam, up, down], load)
onMounted(load)

// The panel's full record: relatives and the competing claims.
let detailGeneration = 0
const detailFailed = ref(false)
async function loadDetail(id: string | null) {
  const mine = ++detailGeneration
  detailFailed.value = false
  if (!id) return
  try {
    const person = await api.person(id)
    if (mine === detailGeneration) detail.value = person
  } catch {
    // The panel keeps what the tree knows and says the rest did not load.
    if (mine === detailGeneration) detailFailed.value = true
  }
}
watch(selected, loadDetail)

function go(query: { focus?: string | null; up?: number; down?: number }) {
  void router.push({
    query: {
      ...route.query,
      focus:
        query.focus === undefined ? (focusParam.value ?? undefined) : (query.focus ?? undefined),
      up: String(query.up ?? up.value),
      down: String(query.down ?? down.value),
    },
  })
}

function refocus(id: string) {
  if (id === tree.value?.focus_id) {
    canvas.value?.centreOn(id)
    return
  }
  selected.value = id
  go({ focus: id })
}

function onExpand(request: { personId: string; direction: 'up' | 'down'; extend: boolean }) {
  if (request.extend && request.direction === 'down' && down.value < MAX)
    go({ down: down.value + 1 })
  else if (request.extend && request.direction === 'up' && up.value < MAX) go({ up: up.value + 1 })
  else refocus(request.personId)
}

function openAdd(next: AddTarget) {
  target.value = next
  adding.value = true
}

function addRelative(relation: RelativeKind) {
  const person = selectedPerson.value
  if (!person) return
  openAdd({ anchor: { id: person.id, name: person.display_name }, relation })
}

function addParents(request: { childId: string; sex: 'male' | 'female' | null }) {
  const child = people.value.get(request.childId)
  if (!child) return
  selected.value = child.id
  openAdd({
    anchor: { id: child.id, name: child.display_name },
    relation: 'parent',
    sex: request.sex,
  })
}

function saved(person: PersonSummary) {
  pendingReveal = person.id
  detail.value = null
  if (empty.value) go({ focus: person.id })
  else void load()
}

function edited(person: Person) {
  // Names, dates and living show on nodes and in the panel: both refetch.
  if (detail.value?.id === person.id) detail.value = person
  void load()
}

function editFamily(familyId: string) {
  editedFamily.value = familyId
  editingFamily.value = true
}

function selectRelative(id: string) {
  if (!people.value.has(id)) return refocus(id)
  selected.value = id
  canvas.value?.centreOn(id)
}

function openProfile() {
  if (selected.value) void router.push(`/person/${selected.value}`)
}

// The canvas leaves room for the docked panel (desktop) or the card's peek (phone).
let observer: ResizeObserver | null = null
watch(panel, (component) => {
  observer?.disconnect()
  const element = component?.$el as HTMLElement | undefined
  if (!element) return
  observer = new ResizeObserver(([entry]) => {
    if (entry) panelHeight.value = entry.contentRect.height
  })
  observer.observe(element)
})
onBeforeUnmount(() => observer?.disconnect())
const coverRight = computed(() => (isMobile.value || !selectedPerson.value ? 0 : 328 + 24))
const coverBottom = computed(() =>
  isMobile.value && selectedPerson.value && !expanded.value
    ? panelHeight.value + 34
    : isMobile.value
      ? 24
      : 48,
)
const coverTop = computed(() => (isMobile.value ? 56 : 60))

const zoom = computed(() => canvas.value?.zoomPercent ?? 100)
const focusLabel = computed(() =>
  focusPerson.value
    ? {
        id: focusPerson.value.id,
        name: shortName(focusPerson.value),
        short: givenName(focusPerson.value),
        portrait_url: focusPerson.value.portrait_url,
      }
    : null,
)
</script>

<template>
  <div class="tree-page" :class="{ 'tree-page--mobile': isMobile }">
    <template v-if="tree && !empty">
      <TreeCanvas
        ref="canvas"
        :tree="tree"
        :compact="isMobile"
        :selected="selected"
        :cover-right="coverRight"
        :cover-bottom="coverBottom"
        :cover-top="coverTop"
        @select="selected = $event"
        @refocus="refocus"
        @add-parents="addParents"
        @expand="onExpand"
      />

      <div class="tree-toolbar" role="toolbar" aria-label="Tree view">
        <FocusPicker :focus="focusLabel" :compact="isMobile" @pick="refocus" />
        <div class="tree-tool tree-tool--group">
          <n-icon
            :component="ChevronUpOutline"
            size="13"
            class="tree-tool__dim"
            aria-hidden="true"
          />
          <button
            type="button"
            class="tree-step"
            aria-label="Fewer generations of ancestors"
            :disabled="up <= 0"
            @click="go({ up: up - 1 })"
          >
            <n-icon :component="RemoveOutline" size="14" />
          </button>
          <span class="tree-step__value" :aria-label="`${up} generations of ancestors`">{{
            up
          }}</span>
          <button
            type="button"
            class="tree-step"
            aria-label="More generations of ancestors"
            :disabled="up >= 8"
            @click="go({ up: up + 1 })"
          >
            <n-icon :component="AddOutline" size="14" />
          </button>
          <span class="tree-tool__sep" />
          <n-icon
            :component="ChevronDownOutline"
            size="13"
            class="tree-tool__dim"
            aria-hidden="true"
          />
          <button
            type="button"
            class="tree-step"
            aria-label="Fewer generations of descendants"
            :disabled="down <= 0"
            @click="go({ down: down - 1 })"
          >
            <n-icon :component="RemoveOutline" size="14" />
          </button>
          <span class="tree-step__value" :aria-label="`${down} generations of descendants`">{{
            down
          }}</span>
          <button
            type="button"
            class="tree-step"
            aria-label="More generations of descendants"
            :disabled="down >= 8"
            @click="go({ down: down + 1 })"
          >
            <n-icon :component="AddOutline" size="14" />
          </button>
        </div>
        <div v-if="!isMobile" class="tree-tool tree-tool--group">
          <button
            type="button"
            class="tree-step"
            aria-label="Zoom out"
            @click="canvas?.zoomBy(1 / 1.2)"
          >
            <n-icon :component="RemoveOutline" size="14" />
          </button>
          <span class="tree-step__value tree-step__value--wide">{{ zoom }}%</span>
          <button type="button" class="tree-step" aria-label="Zoom in" @click="canvas?.zoomBy(1.2)">
            <n-icon :component="AddOutline" size="14" />
          </button>
        </div>
        <button
          type="button"
          class="tree-tool tree-tool--icon"
          aria-label="Fit the whole tree"
          @click="canvas?.fit()"
        >
          <n-icon :component="ExpandOutline" size="16" />
        </button>
        <button
          type="button"
          class="tree-tool tree-tool--icon"
          aria-label="Centre on the focus"
          @click="canvas?.centreOn(tree?.focus_id)"
        >
          <n-icon :component="LocateOutline" size="16" />
        </button>
      </div>

      <PersonPanel
        v-if="selectedPerson"
        ref="panel"
        v-model:expanded="expanded"
        :person="selectedPerson"
        :detail="detail"
        :mobile="isMobile"
        :is-focus="selectedPerson.id === tree.focus_id"
        @open="openProfile"
        @centre="refocus(selectedPerson.id)"
        @add="addRelative"
        @edit="editing = true"
        @select="selectRelative"
        @edit-family="editFamily"
      />
      <div v-if="!isMobile" class="tree-legend">
        <ProofLegend compact />
      </div>
      <div v-else class="tree-legend tree-legend--mobile">
        <button
          type="button"
          class="tree-tool tree-tool--icon tree-legend__toggle"
          aria-label="Legend"
          :aria-expanded="legendOpen"
          aria-controls="tree-legend"
          @click="legendOpen = !legendOpen"
        >
          <n-icon :component="InformationCircleOutline" size="16" />
        </button>
        <div v-if="legendOpen" id="tree-legend" class="tree-legend__card">
          <ProofLegend compact />
        </div>
      </div>
      <InlineNotice v-if="failure" class="tree-notice" tone="error">{{ failure }}</InlineNotice>
    </template>

    <div v-else class="tree-page__state">
      <PageCard class="tree-page__state-card">
        <LoadingState
          v-if="loading && !tree && !missingFocus && !failure"
          label="Loading the tree…"
        />
        <InlineNotice v-else-if="failure" tone="error">{{ failure }}</InlineNotice>
        <EmptyState
          v-else-if="missingFocus"
          class="tree-page__state-bare"
          title="This person is not in the archive"
          description="They may have been deleted. The tree can open on your home person instead."
        >
          <template #actions
            ><ActionButton @click="go({ focus: null })">Open the tree</ActionButton></template
          >
        </EmptyState>
        <EmptyState
          v-else-if="empty"
          class="tree-page__state-bare"
          title="No people yet"
          description="Start with yourself or the oldest relative you know; the tree grows from there."
        >
          <template #actions>
            <ActionButton @click="openAdd({ anchor: null, relation: null })"
              >Add person</ActionButton
            >
          </template>
        </EmptyState>
      </PageCard>
    </div>

    <AddPersonDrawer v-model:show="adding" :target="target" @saved="saved" />
    <EditPersonDrawer
      v-model:show="editing"
      :person="detail?.id === selected ? detail : null"
      @saved="edited"
    />
    <AddPersonDrawer
      v-model:show="adding"
      :target="target"
      @saved="saved"
      @open-family="editFamily"
    />
    <!-- After a change the tree and the panel's record refetch, like after an add. -->
    <FamilyEditorDrawer
      v-model:show="editingFamily"
      v-model:family-id="editedFamily"
      @changed="load"
    />
  </div>
</template>

<style scoped>
.tree-page {
  position: relative;
  height: 100%;
  min-height: 480px;
  overflow: hidden;
  background: var(--color-surface-0);
}
.tree-page__state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 24px;
}
.tree-page__state-card {
  --inator-page-card-padding: 28px;
  width: min(390px, calc(100% - 40px));
  text-align: center;
}
/* The card already supplies the surface; the empty states lay out bare
   inside it (the failure InlineNotice keeps its own danger-toned frame). */
.tree-page__state-card :deep(.tree-page__state-bare) {
  width: auto;
  min-height: 0;
  padding: 0;
  border: none;
  background: none;
}
.tree-toolbar {
  position: absolute;
  left: 12px;
  top: 12px;
  z-index: 3;
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: 8px;
  max-width: calc(100% - 24px);
}
.tree-page:not(.tree-page--mobile) .tree-toolbar {
  max-width: calc(100% - 328px - 48px);
}
.tree-tool {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 10px;
  font: inherit;
  font-size: 13px;
  color: var(--color-text-strong);
  background: var(--color-surface-1);
  border: 1px solid var(--color-border);
  border-radius: 10px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
  white-space: nowrap;
}
.tree-tool--icon {
  justify-content: center;
  width: 36px;
  padding: 0;
  cursor: pointer;
}
.tree-tool--icon:hover {
  border-color: var(--color-border-strong);
}
.tree-tool--group {
  gap: 2px;
  padding: 0 6px;
}
.tree-tool__dim {
  color: var(--color-text-dim);
}
.tree-tool__sep {
  width: 1px;
  height: 16px;
  margin: 0 6px;
  background: var(--color-border);
}
.tree-step {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  color: var(--color-text-muted);
  background: transparent;
  border: 0;
  border-radius: 6px;
  cursor: pointer;
}
.tree-step:hover:not(:disabled) {
  color: var(--color-text-strong);
  background: var(--color-surface-2);
}
.tree-step:disabled {
  opacity: 0.35;
  cursor: default;
}
.tree-step__value {
  min-width: 14px;
  font-size: 13px;
  font-weight: 600;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
.tree-step__value--wide {
  min-width: 40px;
}
.tree-page--mobile .tree-toolbar {
  left: 10px;
  top: 10px;
  gap: 6px;
  max-width: calc(100% - 20px);
}
.tree-page--mobile .tree-toolbar :deep(.fam-picker) {
  flex: 1 1 auto;
}
.tree-page--mobile .tree-tool--group {
  padding: 0 3px;
}
.tree-page--mobile .tree-tool__sep {
  margin: 0 2px;
}
.tree-page--mobile .tree-step {
  width: 20px;
}
.tree-notice {
  position: absolute;
  left: 12px;
  bottom: 56px;
  z-index: 3;
}
.tree-page--mobile .tree-notice {
  bottom: 12px;
}
.tree-legend {
  position: absolute;
  left: 12px;
  bottom: 12px;
  z-index: 2;
  padding: 7px 12px;
  background: var(--color-surface-1);
  border: 1px solid var(--color-border);
  border-radius: 10px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
}
.tree-legend--mobile {
  left: auto;
  right: 10px;
  bottom: auto;
  top: 54px;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  padding: 0;
  background: none;
  border: 0;
  box-shadow: none;
}
.tree-legend__toggle {
  width: 32px;
  height: 32px;
  color: var(--color-text-muted);
}
.tree-legend__card {
  padding: 8px 10px;
  background: var(--color-surface-1);
  border: 1px solid var(--color-border);
  border-radius: 10px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
}
.tree-legend__card :deep(.fam-legend) {
  display: grid;
  grid-template-columns: repeat(2, auto);
}
</style>
