<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  isNotFoundFailure,
  requestFailureMessage,
  Button,
  Icon,
  CardContent,
  useToast,
  EmptyState,
  firstQueryValue,
  FloatingPanel,
  InlineNotice,
  Row,
  Loading,
  ModalFooter,
  Card,
  useStoredChoice,
  LoadFailure,
  icons,
} from '@inator3000/ui-kit/v2'
import { formatCount } from '@inator3000/ui-kit/runtime'
import { api } from '../../api/client'
import type { Person, PersonSummary, RelativeKind, Tree, TreePath } from '../../api/contracts'
import AddPersonDrawer, { type AddTarget } from '../../components/AddPersonDrawer.vue'
import EditPersonDrawer from '../../components/EditPersonDrawer.vue'
import EventDrawer from '../../components/EventDrawer.vue'
import FamilyEditorDrawer from '../../components/FamilyEditorDrawer.vue'
import FocusPicker from '../../components/FocusPicker.vue'
import PersonPanel from '../../components/PersonPanel.vue'
import ProofLegend from '../../components/ProofLegend.vue'
import ResearchSuggestions from '../../components/ResearchSuggestions.vue'
import TreeCanvas from '../../components/TreeCanvas.vue'
import TreeExportDialog from '../../components/TreeExportDialog.vue'
import TreePathChain from '../../components/TreePathChain.vue'
import TreeResearchLegend from '../../components/TreeResearchLegend.vue'
import TreeViewFields from '../../components/TreeViewFields.vue'
import { givenName, labelCase, shortName } from '../../lib/people'
import { gapCounts, type GapKind, treeResearch } from '../../lib/research'
import { answerDismiss, type Suggestion, suggestionsFor } from '../../lib/suggestions'
import type { TreeEmphasis } from '../../lib/treeEmphasis'
import {
  coupleLinks,
  kinText,
  type PathPerson,
  pathSentence,
  pathSteps,
  pathTop,
  type RelationLanguage,
  turnCouples,
} from '../../lib/treePath'
import { FAMILY_SIDES, type FamilySide, familySides } from '../../lib/treeSides'
import { useIsMobile, useNarrowPhone } from '../../lib/viewport'
import { useAuthStore } from '../../stores/auth'
import { MAX_GENERATIONS, useTreeSettingsStore } from '../../stores/treeSettings'
import { useNameSettingsStore } from '../../stores/nameSettings'
import { shownCardFields } from '../../lib/treeCards'
import { useArchiveImportStore } from '../../stores/archiveImport'

// Read-only while an import or undo runs.
const archive = useArchiveImportStore()

const route = useRoute()
const router = useRouter()
const isMobile = useIsMobile()
const narrowPhone = useNarrowPhone()
const auth = useAuthStore()
const settings = useTreeSettingsStore()
const nameSettings = useNameSettingsStore()
void nameSettings.ensure()
const message = useToast()
/** The View window over the tree (desktop) or its sheet (phone). */
const viewOpen = ref(false)
/** The window centres on the tree page and stays inside it. */
const page = ref<HTMLElement | null>(null)
/**
 * The desktop View button, named to the window as its trigger: a press on it
 * is not a press outside also where a click does not focus it (Safari,
 * Firefox on macOS), so its click closes the open window.
 */
const viewButtonEl = ref<HTMLElement | null>(null)
/** The export dialog, opened from its toolbar button (#44). */
const exporting = ref(false)
function openExport() {
  viewOpen.value = false
  exporting.value = true
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const focusParam = computed(() => {
  const value = firstQueryValue(route.query.focus)
  return value && UUID.test(value) ? value : null
})

const tree = shallowRef<Tree | null>(null)
/** The language the shown tree's relation names came in. */
const treeLanguage = ref<RelationLanguage | null>(null)
const loading = ref(true)
const failure = ref('')
const missingFocus = ref(false)
/** The selected card, whose panel is open; null once the desktop panel is closed (its ×, Esc). */
const selected = ref<string | null>(null)
const detail = shallowRef<Person | null>(null)
const expanded = ref(false)
/** Phones keep the legend closed until its corner button opens it. */
const legendOpen = ref(false)
/** The corner legend from the tablet up: its × closes it, the corner's Legend button brings it
 * back, and this device remembers which. */
const desktopLegend = useStoredChoice('familyinator.tree.legend', ['open', 'closed'], 'open')
/** Research & edit shows a closed desktop legend for its counts until the mode ends, without
 * changing the stored choice; × and the Legend button end it too. */
const researchLegend = ref(false)
const desktopLegendShown = computed(() => desktopLegend.value === 'open' || researchLegend.value)
function setDesktopLegend(open: boolean) {
  researchLegend.value = false
  desktopLegend.value = open ? 'open' : 'closed'
}
const canvas = ref<InstanceType<typeof TreeCanvas> | null>(null)
const panel = ref<InstanceType<typeof PersonPanel> | null>(null)
/** Phone: how far the sheet's top edge sits above the canvas's bottom edge. */
const sheetRise = ref(0)
const adding = ref(false)
const editing = ref(false)
/** A research suggestion's value for the edit sheet; gone once the sheet closes. */
const editPrefill = ref<{ patronymic?: string; surname?: string } | null>(null)
watch(editing, (open) => {
  if (!open) editPrefill.value = null
})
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
/** Whom the tree counts relations from: the person in the centre, as the server says. */
const anchorId = computed(() => tree.value?.anchor_id ?? null)
const anchorPerson = computed(() => (anchorId.value ? people.value.get(anchorId.value) : undefined))
/** The centre is someone other than the Home person (or there is none): relations are theirs. */
const awayFromHome = computed(() => !!anchorId.value && anchorId.value !== tree.value?.home_id)
const empty = computed(() => !!tree.value && !tree.value.focus_id)

async function load() {
  const mine = ++generation
  const before = selected.value
  loading.value = true
  failure.value = ''
  missingFocus.value = false
  try {
    // The member's view decides who is in the window; it is loaded once per archive.
    await settings.ensure()
    if (mine !== generation) return
    const { ancestors, descendants } = settings
    // "All" generations is the request without a bound, which the server reads from the
    // saved settings: the saves made so far land first.
    if (ancestors === null || descendants === null) await settings.settled()
    if (mine !== generation) return
    const language = settings.relationLanguage
    const answer = await api.tree({
      focus: focusParam.value,
      up: ancestors ?? undefined,
      down: descendants ?? undefined,
      mode: settings.mode,
      relation_language: language,
    })
    if (mine !== generation) return
    const moved = answer.focus_id !== tree.value?.focus_id
    // A save far from the focus leaves the view where the member works.
    canvas.value?.keepInPlace(selected.value)
    tree.value = answer
    treeLanguage.value = language
    const ids = new Set(answer.people.map((p) => p.id))
    if (pendingReveal && ids.has(pendingReveal)) selected.value = pendingReveal
    // A closed panel stays closed while the same tree reloads (a setting, a save); a new focus
    // opens it on that person. A selection the window no longer draws falls back to the focus.
    else if (selected.value ? !ids.has(selected.value) : moved) selected.value = answer.focus_id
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

watch([focusParam, () => settings.mode, () => settings.ancestors, () => settings.descendants], load)
// Each request names the language it wants, so an answer is always in the one it was asked in.
// Every switch asks again for the tree and a shown path, without waiting for the save; an answer
// still loading in the language before is dropped by the generation counters.
watch(
  () => settings.relationLanguage,
  () => {
    void load()
    const shown = path.value
    if (shown && !shown.failed) void showPath(shown.from, shown.to, !!shown.answer)
  },
)
onMounted(() => {
  // The generations moved into the view settings: an old link's up / down are dropped.
  if ('up' in route.query || 'down' in route.query) go({})
  // What the controls show is what the server answers from: read the settings afresh.
  void settings.refresh()
  void load()
})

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

/** The address keeps the focus only; the rest of the view is the member's settings. */
function go(query: { focus?: string | null }) {
  const { up: _up, down: _down, ...rest } = route.query
  const next = {
    query: {
      ...rest,
      focus:
        query.focus === undefined ? (focusParam.value ?? undefined) : (query.focus ?? undefined),
    },
  }
  void (query.focus === undefined ? router.replace(next) : router.push(next))
}

function refocus(id: string) {
  if (id === tree.value?.focus_id) {
    canvas.value?.centreOn(id)
    return
  }
  selected.value = id
  go({ focus: id })
}

/** The search's pick, when the window draws that person: they are selected and their card is
 * found where it is (a pan only when it is off-screen, and a pulse). The focus and the address
 * stay. A person the window does not draw is a refocus. */
async function find(id: string) {
  selected.value = id
  // The panel (desktop) or the sheet (phone) opens first: the card is brought clear of it.
  await nextTick()
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  await nextTick()
  if (selected.value !== id) return
  canvas.value?.reveal(id)
  canvas.value?.pulse(id)
}

/** "+N" at the edge of a limited window raises that limit by one generation and saves it;
 * anywhere else (and past the most generations, or where the window was cut to fit) it
 * refocuses on that person. */
async function onExpand(request: { personId: string; direction: 'up' | 'down'; extend: boolean }) {
  const key = request.direction === 'up' ? 'ancestors' : 'descendants'
  const limit = settings[key]
  const reached = request.direction === 'up' ? tree.value?.up : tree.value?.down
  if (!request.extend || limit === null || limit >= MAX_GENERATIONS || reached !== limit)
    return refocus(request.personId)
  if (!(await settings.update({ [key]: limit + 1 })))
    message.error('Couldn’t save the tree view. Try again.')
}

function openAdd(next: AddTarget) {
  if (archive.active) return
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

// -- the path between two people ------------------------------------------------

/** The path drawn on the tree: from the person in the centre (the panel's relation line) or
 * between two cards (shift+click on the desktop). It stays through refocuses until it is
 * cleared. */
const path = shallowRef<{
  from: string
  to: string
  answer: TreePath | null
  failed: boolean
  /** The language of the answer's relation words. */
  language: RelationLanguage
} | null>(null)
/** People of the chain whom the tree does not draw: their names come from their records. */
const away = shallowRef(new Map<string, PathPerson>())
let pathGeneration = 0

/** `rename`: the same path again in another relation language, shown as it is until then. */
async function showPath(from: string, to: string, rename = false) {
  const mine = ++pathGeneration
  const language = settings.relationLanguage
  if (!rename) path.value = { from, to, answer: null, failed: false, language }
  try {
    const answer = await api.treePath({ from, to, relation_language: language })
    if (mine !== pathGeneration) return
    path.value = { from, to, answer, failed: false, language }
    void loadAway(mine)
    if (!rename) void framePath()
  } catch {
    if (mine === pathGeneration) path.value = { from, to, answer: null, failed: true, language }
  }
}
function clearPath() {
  pathGeneration++
  path.value = null
}
/** Everyone the path lights: its chain and the partners it turns at. */
function pathPeople(answer: TreePath | null | undefined): string[] {
  return answer ? [...answer.people, ...answer.turn_partners] : []
}
async function loadAway(mine: number) {
  const ids = pathPeople(path.value?.answer).filter(
    (id) => !people.value.has(id) && !away.value.has(id),
  )
  const found = await Promise.all(ids.map((id) => api.person(id).catch(() => null)))
  if (mine !== pathGeneration) return
  const next = new Map(away.value)
  for (const person of found)
    if (person)
      next.set(person.id, {
        id: person.id,
        name: givenName(person),
        full: shortName(person),
        sex: person.sex,
      })
  away.value = next
}
// A refocus draws other people: the ones now missing get their names.
watch(tree, () => {
  if (path.value?.answer) void loadAway(pathGeneration)
})

function pathPerson(id: string): PathPerson {
  const drawn = people.value.get(id)
  const known = drawn
    ? { id, name: givenName(drawn), full: shortName(drawn), sex: drawn.sex }
    : (away.value.get(id) ?? { id, name: '…', full: '…', sex: 'unknown' as const })
  return id === tree.value?.home_id ? { ...known, name: 'You', you: true } : known
}
const pathChain = computed(() => {
  const answer = path.value?.answer
  if (!answer) return null
  const partners = new Set(
    (tree.value?.families ?? []).filter((f) => f.kind === 'partners').map((f) => f.id),
  )
  const couples = turnCouples(answer, tree.value?.families)
  return pathSteps(answer, pathPerson, partners, couples, path.value?.language).map((step) => ({
    ...step,
    drawn: people.value.has(step.id),
    partners: step.partners?.map((partner) => ({
      ...partner,
      drawn: people.value.has(partner.id),
    })),
  }))
})
const pathMissing = computed(
  () =>
    pathChain.value
      ?.flatMap((step) => [step, ...(step.partners ?? [])])
      .filter((step) => !step.drawn).length ?? 0,
)
const pathTopId = computed(() => (path.value?.answer ? pathTop(path.value.answer) : null))
const pathTitle = computed(() =>
  !path.value || path.value.from === tree.value?.home_id
    ? 'Path from you'
    : `Path from ${pathPerson(path.value.from).name}`,
)
/** "Petro is your second cousin once removed · 1/32", "Petro is Ivan's …". */
const pathBanner = computed(() => {
  const current = path.value
  if (!current) return ''
  if (current.failed) return 'The path could not be loaded.'
  if (!current.answer) return 'Finding the path…'
  const [toPerson, fromPerson] = [pathPerson(current.to), pathPerson(current.from)]
  // Two people of one given name go by their full names.
  const same = toPerson.name === fromPerson.name
  const [to, from] = same ? [toPerson.full, fromPerson.full] : [toPerson.name, fromPerson.name]
  return pathSentence(
    current.answer,
    {
      to,
      from,
      fromHome: current.from === tree.value?.home_id,
      toHome: current.to === tree.value?.home_id,
    },
    current.language,
  )
})
const pathEmphasis = computed<TreeEmphasis | null>(() => {
  const answer = path.value?.answer
  if (!answer || !path.value) return null
  if (!answer.people.length) return { lit: new Set([path.value.from, path.value.to]) }
  return { lit: new Set(pathPeople(answer)), links: [...answer.links, ...coupleLinks(answer)] }
})
/** A drawn path takes over the cards' light while it is shown; research mode lights the rest
 * of the time. */
const emphasis = computed<TreeEmphasis | null>(() => pathEmphasis.value ?? researchEmphasis.value)

/** The panel's line, from the tree data, counted from the person in the centre: "Your
 * great-uncle · 1/8" while that is the Home person, "Tetiana’s brother · 1/2" otherwise. A
 * Ukrainian name stands alone, "Двоюрідний дід · 1/8" (an English "Your" or a name before it
 * would read half in each, and names are not declined). */
const kinshipLine = computed(() => {
  const kinship = selectedPerson.value?.kinship
  if (!kinship) return ''
  if (treeLanguage.value === 'uk') return labelCase(kinText(kinship))
  const anchor = anchorPerson.value
  return awayFromHome.value && anchor
    ? `${givenName(anchor)}’s ${kinText(kinship)}`
    : `Your ${kinText(kinship)}`
})
const anchorPathShown = computed(
  () =>
    !!path.value &&
    path.value.from === anchorId.value &&
    path.value.to === selectedPerson.value?.id,
)
/** "Show path": from the person the panel's line counts from to the selected one. */
function toggleAnchorPath() {
  const anchor = anchorId.value
  const person = selectedPerson.value
  if (!anchor || !person) return
  if (anchorPathShown.value) clearPath()
  else void showPath(anchor, person.id)
}
/** "Relations from Tetiana": the banner over the tree while the centre is not the Home person. */
const anchorBanner = computed(() => {
  const anchor = anchorPerson.value
  if (!awayFromHome.value || !anchor) return null
  return { name: givenName(anchor), full: shortName(anchor) }
})
function backToYou() {
  const home = tree.value?.home_id
  if (home) refocus(home)
}
/** Shift+click: the path from the selected card to this one, which becomes the selection. With
 * the panel closed nothing is selected: the path is from the Home person (else the focus). */
function pathTo(id: string) {
  const from = selected.value ?? tree.value?.home_id ?? tree.value?.focus_id
  if (isMobile.value || !from || from === id) {
    selected.value = id
    return
  }
  selected.value = id
  void showPath(from, id)
}
/** Bring the drawn part of the path into the canvas's free part, once the panel has taken its
 * new height (its observer reports it before the next frame). */
async function framePath() {
  await nextTick()
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  await nextTick()
  const ids = pathPeople(path.value?.answer)
  if (ids.length) canvas.value?.frame(ids)
}
/** Refocus on the chain's top person (their common ancestor), so that the window may hold it. */
function showPathOnTree() {
  if (!pathTopId.value) return
  framePending = true
  refocus(pathTopId.value)
}
/** "Show on tree" frames the path once the new window is drawn. */
let framePending = false
watch(tree, () => {
  if (!framePending) return
  framePending = false
  void framePath()
})
function selectOnPath(id: string) {
  selected.value = id
  canvas.value?.centreOn(id)
}
// -- research mode (#43) ---------------------------------------------------------

/** Research mode: complete cards dim, the others count their gaps. A mode, not a setting: a
 * reload starts without it. */
const research = ref(false)
/** The legend's chip in force: only that gap lights; null: every gap. */
const gapFilter = ref<GapKind | null>(null)
function toggleResearch() {
  research.value = !research.value
  gapFilter.value = null
  // Phones keep the legend behind a button: the counts are what the mode is for. A closed
  // desktop legend shows for the mode too, and closes again after it.
  // The override is set on both widths (the desktop legend's own v-if leaves phones out), so a
  // mode that starts or ends on a phone and goes on at desktop width keeps it right.
  if (isMobile.value) legendOpen.value = research.value
  researchLegend.value = research.value && desktopLegend.value === 'closed'
}
/** Each drawn person's research suggestions (the card's count) and the legend's chips they
 * make; null outside research mode. */
const found = computed(() => (research.value && tree.value ? treeResearch(tree.value) : null))
const gaps = computed(() => found.value?.gaps ?? null)
const counts = computed(() => (gaps.value ? gapCounts(gaps.value) : null))
const PARENT_GAPS: readonly GapKind[] = ['no-parents', 'one-parent']
/** The research groups Settings turned off: the server leaves their suggestions out. */
const suggestionsOff = computed(() => tree.value?.suggestions_off ?? [])
const researchEmphasis = computed<TreeEmphasis | null>(() => {
  if (!gaps.value) return null
  const kind = gapFilter.value
  const lit = new Set<string>()
  const ghosts = new Set<string>()
  for (const [id, list] of gaps.value) {
    if (kind ? !list.includes(kind) : !list.length) continue
    lit.add(id)
    if (!kind || PARENT_GAPS.includes(kind)) ghosts.add(id)
  }
  return { lit, ghosts }
})
/** Research mode is the tree's working mode: the panel's edit and add actions and the canvas's
 * "add parents" ghosts show in it only, and never to a viewer. Outside it the tree is for
 * looking. */
const editable = computed(() => research.value && auth.canWrite)
/** A viewer sees what is missing and edits nothing. */
const researchName = computed(() => (auth.canWrite ? 'Research & edit' : 'Research'))
/** In research mode everyone drawn with a parent missing gets the "add parents" ghost, not
 * only the focus's own lines; outside it (or for a viewer) nobody does. */
const canvasTree = computed(() => {
  const answer = tree.value
  if (!answer) return answer
  if (!editable.value) return { ...answer, missing_parents: [] }
  return {
    ...answer,
    missing_parents: answer.missing_parents.map((entry) => ({ ...entry, direct: true })),
  }
})
/** The panel's suggestions, from the full record: the person page's own list. */
const suggestions = computed<Suggestion[] | null>(() => {
  const record = detail.value
  if (!editable.value || !record || record.id !== selected.value) return null
  return suggestionsFor(record)
})
const eventDrawer = ref<InstanceType<typeof EventDrawer> | null>(null)
/** The suggestion's action, as on the person page. The competing records and the other
 * events are on its timeline, so "Choose" and "Show events" open the person page there. */
function follow(suggestion: Suggestion) {
  const record = detail.value
  if (!record) return
  const action = suggestion.action
  if (action.kind === 'event')
    eventDrawer.value?.open(action.eventId ? { eventId: action.eventId } : { type: action.type })
  else if (action.kind === 'source') eventDrawer.value?.open({ eventId: action.eventId })
  else if (action.kind === 'parents')
    openAdd({
      anchor: { id: record.id, name: record.display_name },
      relation: 'parent',
      sex: action.sex,
    })
  else if (action.kind === 'edit') {
    editPrefill.value = action.prefill ?? null
    editing.value = true
  } else if (action.kind === 'sex') void setSex(record, action.sex)
  else void router.push({ path: `/people/${record.id}`, query: { suggest: suggestion.key } })
}

/** "Not a duplicate", "Not needed" or "Keep unknown" from the panel: the answer is the record
 * without that suggestion, and the tree refetches for the card's count; a failure says so above
 * the suggestions, which stay. */
const dismissFailure = ref('')
watch(selected, () => (dismissFailure.value = ''))
/** "Set sex" from the panel: one tap saves it; the card and the panel refetch as after an edit.
 * A failure says so above the suggestions, which stay. */
let settingSex = false
async function setSex(record: Person, sex: 'male' | 'female') {
  if (settingSex) return
  settingSex = true
  dismissFailure.value = ''
  try {
    edited(await api.updatePerson(record.id, { sex }))
  } catch (error) {
    if (selected.value === record.id)
      dismissFailure.value = requestFailureMessage(error, 'The sex could not be saved')
  } finally {
    settingSex = false
  }
}
async function dismiss(suggestion: Suggestion) {
  const record = detail.value
  if (!record) return
  dismissFailure.value = ''
  try {
    edited(await answerDismiss(record.id, suggestion))
  } catch (error) {
    if (selected.value === record.id)
      dismissFailure.value = requestFailureMessage(error, 'The answer could not be saved')
  }
}

/** The desktop panel's ×: the panel goes, and so does the selection ring. The tree takes the
 * freed width; a click on any card opens the panel again. */
function closePanel() {
  const id = selected.value
  selected.value = null
  // The keyboard stays on the tree: on the card that was selected.
  if (id) void nextTick(() => canvas.value?.focusCard(id))
}

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Escape') return
  // Esc closes an open window, sheet or menu first: this listener runs before theirs, so it goes
  // by their open state (an open menu, the panel's "Edit family…", by where the key was pressed).
  // Then it clears a drawn path, then it closes the desktop panel.
  const target = event.target instanceof Element ? event.target : null
  if (
    viewOpen.value ||
    exporting.value ||
    target?.closest('.ik-action-menu--open') ||
    adding.value ||
    editing.value ||
    editingFamily.value ||
    eventDrawer.value?.isOpen
  )
    return
  // Not from a field or a popover (the focus picker's search): Esc there is theirs.
  if (target?.closest('input, textarea, select, [contenteditable], .fam-picker__panel')) return
  if (path.value) return clearPath()
  if (!isMobile.value && selectedPerson.value) closePanel()
}
// In the capture phase, so the open state is read before the window's own Esc closes it.
onMounted(() => window.addEventListener('keydown', onKeydown, true))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown, true))

// The canvas leaves room for the docked panel (desktop) or the card's peek (phone). The
// sheet is measured by its edges, so its padding, border and a bottom safe area all count.
let observer: ResizeObserver | null = null
watch(panel, (component) => {
  observer?.disconnect()
  sheetRise.value = 0
  const element = component?.$el as HTMLElement | undefined
  if (!element) return
  observer = new ResizeObserver(measureSheet)
  observer.observe(element, { box: 'border-box' })
})
onBeforeUnmount(() => observer?.disconnect())
function measureSheet() {
  const element = panel.value?.$el as HTMLElement | undefined
  const host = canvas.value?.$el as HTMLElement | undefined
  if (!element || !host) return
  const rise = host.getBoundingClientRect().bottom - element.getBoundingClientRect().top
  sheetRise.value = Math.max(0, rise)
}
const coverRight = computed(() => (isMobile.value || !selectedPerson.value ? 0 : 328 + 24))
/** The phone's floating tab bar stands over the canvas's foot (the canvas runs on under it):
 * its reach, `--ik-app-tabs-height` (the safe area while the bar is away), measured off the
 * probe `.tree-foot`; nothing on a desktop. */
const foot = ref<HTMLElement | null>(null)
const footInset = useBoxHeight(() => foot.value)
// The card moves with the bar (it hides while the keyboard is up) without changing its size,
// which its observer would not see: measure its rise again.
watch(footInset, measureSheet, { flush: 'post' })
const coverBottom = computed(() =>
  isMobile.value && selectedPerson.value && !expanded.value
    ? sheetRise.value + 4
    : (isMobile.value ? 24 : 48) + footInset.value,
)
// The toolbar wraps onto a second line when the panel leaves it little room.
const toolbar = ref<HTMLElement | null>(null)
const toolbarHeight = ref(36)
let toolbarObserver: ResizeObserver | null = null
watch(toolbar, (element) => {
  toolbarObserver?.disconnect()
  if (!element) return
  toolbarObserver = new ResizeObserver(([entry]) => {
    if (entry) toolbarHeight.value = entry.contentRect.height
  })
  toolbarObserver.observe(element)
})
onBeforeUnmount(() => toolbarObserver?.disconnect())
// The bottom-left corner: the legend or its button, which the minimap, the labels and fitting
// keep clear of.
const legend = ref<HTMLElement | null>(null)
const legendSize = ref({ w: 0, h: 0 })
let legendObserver: ResizeObserver | null = null
watch(legend, (element) => {
  legendObserver?.disconnect()
  if (!element) {
    legendSize.value = { w: 0, h: 0 }
    return
  }
  legendObserver = new ResizeObserver(() => {
    const rect = element.getBoundingClientRect()
    legendSize.value = { w: rect.width, h: rect.height }
  })
  legendObserver.observe(element)
})
onBeforeUnmount(() => legendObserver?.disconnect())
/** Phone: an opened person card fills the canvas, so the corner stays out until it comes down. */
const cornerFree = computed(() => !(isMobile.value && selectedPerson.value && expanded.value))
const legendShown = computed(() => (isMobile.value ? legendOpen.value : desktopLegendShown.value))
const legendButtonShown = computed(() => !legendShown.value && cornerFree.value)
const cornerEdge = computed(() => (isMobile.value ? 10 : 12))
/** The corner's bottom, from the canvas's bottom edge: on a phone it stands on the person card
 * (which stands over the tab bar), else over the tab bar. */
const cornerBottom = computed(() =>
  isMobile.value && selectedPerson.value ? sheetRise.value + 8 : cornerEdge.value + footInset.value,
)
const coverBottomLeft = computed(() =>
  legendSize.value.w
    ? {
        w: cornerEdge.value + legendSize.value.w,
        h: cornerBottom.value + legendSize.value.h,
      }
    : { w: 0, h: 0 },
)
function setLegend(open: boolean) {
  if (isMobile.value) legendOpen.value = open
  else setDesktopLegend(open)
  // The button and the × replace each other: the keyboard's place goes across with them.
  void nextTick(() => {
    const target = open ? legend.value?.querySelector('.tree-legend__close') : legend.value
    ;(target as HTMLElement | null | undefined)?.focus()
  })
}
const toolbarBottom = computed(() => (isMobile.value ? 10 : 12) + toolbarHeight.value)
/** An element's border-box height, kept current: the padding and border count, or what sits
 * under it overlaps by them. */
function useBoxHeight(source: () => HTMLElement | null | undefined) {
  const height = ref(0)
  let observer: ResizeObserver | null = null
  watch(source, (element) => {
    observer?.disconnect()
    height.value = 0
    if (!element) return
    observer = new ResizeObserver(() => {
      height.value = element.getBoundingClientRect().height
    })
    observer.observe(element)
  })
  onBeforeUnmount(() => observer?.disconnect())
  return height
}
// The cap notice, the "Relations from" banner and the path's banner sit under the toolbar,
// one under the other, each measured (the notice wraps to two lines on a phone).
const cappedNotice = ref<{ $el: HTMLElement } | null>(null)
const cappedHeight = useBoxHeight(() => cappedNotice.value?.$el)
const anchorBannerEl = ref<HTMLElement | null>(null)
const anchorBannerHeight = useBoxHeight(() => anchorBannerEl.value)
const banner = ref<HTMLElement | null>(null)
const bannerHeight = useBoxHeight(() => banner.value)
const cappedRoom = computed(() => (capped.value ? cappedHeight.value + 8 : 0))
const anchorBannerTop = computed(() => toolbarBottom.value + 8 + cappedRoom.value)
const anchorRoom = computed(() => (anchorBanner.value ? anchorBannerHeight.value + 8 : 0))
const bannerTop = computed(() => anchorBannerTop.value + anchorRoom.value)
const coverTop = computed(
  () =>
    toolbarBottom.value +
    (isMobile.value ? 10 : 12) +
    cappedRoom.value +
    anchorRoom.value +
    (path.value ? bannerHeight.value + 8 : 0),
)

const legendRoom = computed(() => `calc(100% - ${cornerBottom.value + coverTop.value}px)`)

const zoom = computed(() => canvas.value?.zoomPercent ?? 100)
/** A window stops at a cap; the answer says how many it left out. */
const capped = computed(() =>
  tree.value && tree.value.total > tree.value.people.length
    ? `Showing ${formatCount(tree.value.people.length)} of ${formatCount(tree.value.total)} relatives — fewer generations show everyone.`
    : '',
)
/** The family sides drawn on this tree, for the legend; the partner's by their name. */
const sideEntries = computed(() => {
  if (!settings.familySides || !tree.value) return []
  const { partnerId, sides } = familySides(tree.value)
  const shown = new Set([...sides.values()].flat())
  const partner = tree.value.people.find((person) => person.id === partnerId)
  const theirs = partner ? `${givenName(partner)}’s` : 'Partner’s'
  const labels: Record<FamilySide, string> = {
    paternal: 'Father’s side',
    maternal: 'Mother’s side',
    'partner-paternal': `${theirs} father’s side`,
    'partner-maternal': `${theirs} mother’s side`,
  }
  return FAMILY_SIDES.filter((side) => shown.has(side)).map((side) => ({
    side,
    label: labels[side],
  }))
})
const cards = computed(() => ({
  fields: shownCardFields(settings.cardFields, nameSettings.patronymics),
  avatar: settings.avatarSize,
  style: settings.cardStyle,
}))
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
  <main
    ref="page"
    class="tree-page"
    :class="{ 'tree-page--mobile': isMobile, 'tree-page--panel': !isMobile && selectedPerson }"
  >
    <!-- The page's heading for screen readers; the canvas shows who the tree is of. -->
    <h1 class="sr-only">{{ focusPerson ? `Tree of ${shortName(focusPerson)}` : 'Tree' }}</h1>
    <!-- How far the phone's tab bar reaches up over the canvas, measured for the room the
         tree leaves (the bar's height is the kit's, so it is read, not copied). -->
    <div ref="foot" class="tree-foot" aria-hidden="true" />
    <template v-if="tree && !empty">
      <TreeCanvas
        ref="canvas"
        :tree="canvasTree!"
        :compact="isMobile"
        :selected="selected"
        :cover-right="coverRight"
        :cover-bottom="coverBottom"
        :cover-sheet="isMobile && selectedPerson ? sheetRise : 0"
        :cover-top="coverTop"
        :cover-bottom-left="coverBottomLeft"
        :newer-on-top="settings.newerOnTop"
        :sides="settings.familySides"
        :cards="cards"
        :minimap="settings.minimap"
        :generation-labels="settings.generationLabels"
        :home-id="tree.home_id"
        :emphasis="emphasis"
        :suggestions="found?.suggestions ?? null"
        @select="selected = $event"
        @refocus="refocus"
        @add-parents="addParents"
        @expand="onExpand"
        @path-to="pathTo"
        @blank="path && clearPath()"
      />

      <div ref="toolbar" class="tree-toolbar" role="toolbar" aria-label="Tree view">
        <FocusPicker
          :focus="focusLabel"
          :compact="isMobile"
          :drawn="(id) => people.has(id)"
          @find="find"
          @pick="refocus"
        />
        <button
          v-if="!isMobile"
          ref="viewButtonEl"
          type="button"
          class="tree-tool tree-tool--button inator-glass"
          aria-haspopup="dialog"
          :aria-expanded="viewOpen"
          @click="viewOpen = !viewOpen"
        >
          <Icon aria-hidden="true" :size="16"><component :is="icons.options" /></Icon>View
        </button>
        <button
          v-if="!isMobile"
          title="Export image"
          type="button"
          class="tree-tool tree-tool--icon inator-glass"
          aria-label="Export image"
          @click="openExport"
        >
          <Icon aria-hidden="true" :size="16"><component :is="icons.download" /></Icon>
        </button>
        <div v-if="!isMobile" class="tree-tool tree-tool--group inator-glass">
          <button
            type="button"
            class="tree-step"
            aria-label="Zoom out"
            @click="canvas?.zoomBy(1 / 1.2)"
          >
            <Icon aria-hidden="true" :size="14"><component :is="icons.minus" /></Icon>
          </button>
          <span class="tree-step__value tree-step__value--wide">{{ zoom }}%</span>
          <button type="button" class="tree-step" aria-label="Zoom in" @click="canvas?.zoomBy(1.2)">
            <Icon aria-hidden="true" :size="14"><component :is="icons.add" /></Icon>
          </button>
        </div>
        <button
          title="Fit the whole tree"
          type="button"
          class="tree-tool tree-tool--icon inator-glass"
          aria-label="Fit the whole tree"
          @click="canvas?.fit()"
        >
          <Icon aria-hidden="true" :size="16"><component :is="icons.maximize" /></Icon>
        </button>
        <button
          title="Centre on the focus"
          type="button"
          class="tree-tool tree-tool--icon inator-glass"
          aria-label="Centre on the focus"
          @click="canvas?.centreOn(tree?.focus_id)"
        >
          <Icon aria-hidden="true" :size="16"><component :is="icons.locate" /></Icon>
        </button>
        <!-- Phones: View, Export and Research & edit in the top-right corner;
         under 375 px Export moves into the View sheet. -->
        <template v-if="isMobile">
          <button
            type="button"
            class="tree-tool tree-tool--icon tree-tool--corner inator-glass"
            aria-label="Tree view"
            aria-haspopup="dialog"
            :aria-expanded="viewOpen"
            @click="viewOpen = true"
          >
            <Icon aria-hidden="true" :size="16"><component :is="icons.options" /></Icon>
          </button>
          <button
            v-if="!narrowPhone"
            type="button"
            class="tree-tool tree-tool--icon inator-glass"
            aria-label="Export image"
            @click="openExport"
          >
            <Icon aria-hidden="true" :size="16"><component :is="icons.download" /></Icon>
          </button>
        </template>
        <button
          :title="research ? `Leave ${researchName.toLowerCase()}` : researchName"
          type="button"
          class="tree-tool tree-tool--icon tree-tool--toggle inator-glass"
          :aria-label="researchName"
          :aria-pressed="research"
          @click="toggleResearch"
        >
          <Icon aria-hidden="true" :size="16"><component :is="icons.telescope" /></Icon>
        </button>
      </div>
      <InlineNotice
        v-if="capped"
        ref="cappedNotice"
        class="tree-capped"
        tone="info"
        :style="{ top: `${toolbarBottom + 8}px` }"
        >{{
          capped
        }}</InlineNotice
      >
      <div
        v-if="anchorBanner"
        ref="anchorBannerEl"
        class="tree-path-banner tree-anchor-banner inator-glass"
        :style="{ top: `${anchorBannerTop}px` }"
      >
        <span class="tree-path-banner__text" :title="`Relations from ${anchorBanner.full}`"
          >Relations from {{ anchorBanner.name }}</span
        >
        <template v-if="tree.home_id">
          <span class="tree-anchor-banner__dot" aria-hidden="true">·</span>
          <button type="button" class="tree-anchor-banner__back" @click="backToYou">
            Back to you
          </button>
        </template>
      </div>
      <div
        v-if="path"
        ref="banner"
        class="tree-path-banner inator-glass"
        role="status"
        :style="{ top: `${bannerTop}px` }"
      >
        <span class="tree-path-banner__text">{{ pathBanner }}</span>
        <button
          type="button"
          class="tree-step tree-path-banner__close"
          aria-label="Clear the path"
          @click="clearPath"
        >
          <Icon aria-hidden="true" :size="16"><component :is="icons.close" /></Icon>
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
        :kinship="kinshipLine"
        :path-shown="anchorPathShown"
        :editable="editable"
        :locked="archive.active"
        :newer-on-top="settings.newerOnTop"
        :relation-language="treeLanguage ?? settings.relationLanguage"
        @path="toggleAnchorPath"
        @centre="refocus(selectedPerson.id)"
        @add="addRelative"
        @edit="editing = true"
        @select="selectRelative"
        @edit-family="editFamily"
        @close="closePanel"
      >
        <template v-if="path" #path>
          <TreePathChain
            :title="pathTitle"
            :steps="pathChain"
            :failed="path.failed"
            :current="selectedPerson.id"
            :missing="pathMissing"
            :can-refocus="!!pathTopId && pathTopId !== tree.focus_id"
            :hint="isMobile ? '' : 'Shift+click a card for the path from the selected one.'"
            @select="selectOnPath"
            @show-on-tree="showPathOnTree"
          />
        </template>
        <template v-if="editable" #research>
          <InlineNotice v-if="dismissFailure" tone="error">{{ dismissFailure }}</InlineNotice>
          <ResearchSuggestions
            v-if="suggestions?.length"
            :suggestions="suggestions"
            compact
            @follow="follow"
            :locked="archive.active"
            @dismiss="dismiss"
          />
          <p v-else-if="suggestions" class="tree-research-note">
            No research suggestions: this record has what the checks look for{{
              suggestionsOff.length ? ' (some checks are off in Settings)' : ''
            }}.
          </p>
          <p v-else-if="detailFailed" class="tree-research-note">
            The suggestions could not be loaded.
          </p>
          <p v-else class="tree-research-note">Loading suggestions…</p>
        </template>
      </PersonPanel>
      <!-- The bottom-left corner holds the legend, or the button that opens it. -->
      <button
        v-if="legendButtonShown"
        title="Show the legend"
        ref="legend"
        type="button"
        class="tree-tool tree-tool--icon tree-legend-open inator-glass"
        :style="isMobile ? { bottom: `${cornerBottom}px` } : undefined"
        aria-label="Legend"
        aria-expanded="false"
        aria-controls="tree-legend"
        @click="setLegend(true)"
      >
        <Icon aria-hidden="true" :size="16"><component :is="icons.info" /></Icon>
      </button>
      <div
        v-else-if="!isMobile && desktopLegendShown"
        id="tree-legend"
        ref="legend"
        class="tree-legend tree-legend--closable inator-glass"
      >
        <TreeResearchLegend
          v-if="counts"
          :counts="counts"
          :active="gapFilter"
          :off="suggestionsOff"
          @pick="gapFilter = $event"
        />
        <ProofLegend v-else compact lines :sides="sideEntries" />
        <button
          type="button"
          class="tree-step tree-legend__close"
          aria-label="Close the legend"
          @click="setLegend(false)"
        >
          <Icon aria-hidden="true" :size="14"><component :is="icons.close" /></Icon>
        </button>
      </div>
      <!-- Above the person card; a tall one scrolls rather than run under the toolbar, the capped
       notice or the path's banner. -->
      <div
        v-else-if="isMobile && legendOpen && cornerFree"
        ref="legend"
        class="tree-legend tree-legend--mobile"
        :style="{ bottom: `${cornerBottom}px`, maxHeight: legendRoom }"
      >
        <div id="tree-legend" class="tree-legend__card inator-glass">
          <TreeResearchLegend
            v-if="counts"
            compact
            :counts="counts"
            :active="gapFilter"
            :off="suggestionsOff"
            @pick="gapFilter = $event"
          />
          <ProofLegend v-else compact lines small-labels :sides="sideEntries" />
          <button
            type="button"
            class="tree-step tree-legend__close"
            aria-label="Close the legend"
            @click="setLegend(false)"
          >
            <Icon aria-hidden="true" :size="14"><component :is="icons.close" /></Icon>
          </button>
        </div>
      </div>
      <LoadFailure
        v-if="failure"
        class="tree-notice"
        :message="failure"
        :retrying="loading"
        @retry="load"
      />
    </template>

    <div v-else class="tree-page__state">
      <Card class="tree-page__state-card"
        ><CardContent padding="even">
          <Loading v-if="loading && !tree && !missingFocus && !failure" label="Loading the tree…" />
          <LoadFailure v-else-if="failure" :message="failure" :retrying="loading" @retry="load" />
          <EmptyState
            v-else-if="missingFocus"
            class="tree-page__state-bare"
            title="This person is not in the archive"
            description="They may have been deleted. The tree can open on your home person instead."
          >
            <template #actions
              ><Button variant="primary" @click="go({ focus: null })"
                >Open the tree</Button
              ></template
            >
          </EmptyState>
          <EmptyState
            v-else-if="empty"
            class="tree-page__state-bare"
            title="No people yet"
            :description="
              auth.canWrite
                ? 'Start with yourself or the oldest relative you know; the tree grows from there.'
                : 'Nobody has been added to this archive.'
            "
          >
            <template v-if="auth.canWrite" #actions>
              <Button
                variant="primary"
                :disabled="archive.active"
                @click="openAdd({ anchor: null, relation: null })"
                >Add person</Button
              >
            </template>
          </EmptyState>
        </CardContent></Card
      >
    </div>

    <FloatingPanel
      v-model:show="viewOpen"
      title="Tree view"
      subtitle="Changes apply at once and stay as your view of this archive."
      :surface="page"
      :width="680"
      :trigger="viewButtonEl"
      light-dismiss
    >
      <div v-if="isMobile && narrowPhone" class="tree-view-export fam-group-frame">
        <Row @activate="openExport">
          <template #leading
            ><Icon aria-hidden="true" :size="18"><component :is="icons.download" /></Icon></template
          >
          <span class="tree-view-export__text">
            <span class="fam-row-title">Export image</span>
            <span class="fam-row-sub">The drawn tree as an SVG or a PNG</span>
          </span>
        </Row>
      </div>
      <TreeViewFields :has-home="!!tree?.home_id" />
      <template v-if="isMobile" #footer>
        <ModalFooter><Button variant="primary" @click="viewOpen = false">Done</Button></ModalFooter>
      </template>
    </FloatingPanel>
    <TreeExportDialog
      v-if="tree && !empty"
      v-model:show="exporting"
      :tree="tree"
      :look="cards"
      :compact="isMobile"
      :newer-on-top="settings.newerOnTop"
      :sides="settings.familySides"
    />
    <!-- Research suggestions' event and source sheets; the tree and the record refetch after. -->
    <EventDrawer
      v-if="detail"
      ref="eventDrawer"
      :person="detail"
      @saved="load"
      @newer="load"
      @deleted="load"
    />
    <EditPersonDrawer
      v-model:show="editing"
      :person="detail?.id === selected ? detail : null"
      :prefill="editPrefill"
      @saved="edited"
      @newer="(record) => (detail = record)"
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
  </main>
</template>

<style scoped>
.tree-page {
  /* The floating chrome is kit glass, see-through at 55 % over the tree. */
  --inator-glass-mix: 55%;
  --inator-glass-filter: blur(20px) saturate(160%);
  /* How far the phone's floating tab bar reaches up from the canvas's foot (the kit's
     AppScaffold publishes it; the safe area while the bar is away, nothing on a desktop):
     every overlay anchored to the bottom stands this much higher. */
  --tree-foot: var(--ik-app-tabs-height, env(safe-area-inset-bottom, 0px));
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
  flex-wrap: wrap;
  row-gap: 8px;
}
/* The docked panel's room, while it is open. */
.tree-page--panel .tree-toolbar {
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
  border-radius: var(--inator-page-card-radius);
  white-space: nowrap;
}
.tree-tool--icon {
  justify-content: center;
  width: 36px;
  padding: 0;
  cursor: pointer;
}
.tree-tool--button {
  cursor: pointer;
}
/* A mode's toggle while it is on: the brand's tint over the glass. */
.tree-tool--toggle[aria-pressed='true'] {
  color: var(--color-brand);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--color-brand) 70%, transparent);
  background: color-mix(in srgb, var(--color-brand) 18%, transparent);
}
.tree-research-note {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.tree-capped {
  position: absolute;
  left: 12px;
  z-index: 3;
  max-width: min(520px, calc(100% - 24px));
}
.tree-page--mobile .tree-capped {
  left: 10px;
  max-width: calc(100% - 20px);
}
.tree-path-banner {
  position: absolute;
  left: 12px;
  z-index: 3;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: min(560px, calc(100% - 24px));
  min-height: 36px;
  padding: 6px 6px 6px 14px;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--color-text-strong);
  border: 1px solid color-mix(in srgb, var(--color-brand) 55%, transparent);
  border-radius: var(--inator-page-card-radius);
}
.tree-page--panel .tree-path-banner {
  max-width: min(560px, calc(100% - 328px - 48px));
}
.tree-page--mobile .tree-path-banner {
  left: 10px;
  max-width: calc(100% - 20px);
  padding-left: 12px;
  font-size: 12.5px;
}
.tree-path-banner__text {
  flex: 1 1 auto;
  min-width: 0;
}
.tree-anchor-banner {
  gap: 6px;
  padding-right: 8px;
  font-weight: 500;
  border-color: var(--color-border);
}
.tree-anchor-banner__dot {
  flex: 0 0 auto;
  color: var(--color-text-muted);
}
.tree-anchor-banner__back {
  flex: 0 0 auto;
  min-height: 28px;
  padding: 0 6px;
  font: inherit;
  font-weight: 600;
  color: var(--color-brand);
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 6px;
}
.tree-anchor-banner__back:hover {
  text-decoration: underline;
}
.tree-anchor-banner__back:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: 1px;
}
.tree-path-banner__close {
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
}
.tree-tool--group {
  gap: 2px;
  padding: 0 6px;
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
.tree-step:hover {
  color: var(--color-text-strong);
  background: var(--color-surface-2);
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
  right: 10px;
  top: 10px;
  gap: 6px;
  max-width: none;
  /* The row spans the width; its empty stretch before the corner still pans the tree. */
  pointer-events: none;
}
.tree-page--mobile .tree-toolbar > * {
  pointer-events: auto;
}
/* The picker gives up its width first, so the corner buttons stay whole. */
.tree-page--mobile .tree-toolbar :deep(.fam-picker-root) {
  flex: 0 1 auto;
}
.tree-tool--corner {
  margin-left: auto;
}
/* The tab bar's reach, measured (TreeView's footInset); never seen. */
.tree-foot {
  position: absolute;
  left: 0;
  bottom: 0;
  width: 0;
  height: var(--tree-foot);
  visibility: hidden;
  pointer-events: none;
}
.tree-notice {
  position: absolute;
  left: 12px;
  bottom: calc(56px + var(--tree-foot));
  z-index: 3;
}
.tree-legend {
  position: absolute;
  left: 12px;
  bottom: calc(12px + var(--tree-foot));
  z-index: 2;
  padding: 7px 12px;
  border-radius: var(--inator-page-card-radius);
}
.tree-legend--closable {
  padding-right: 34px;
}
.tree-legend-open {
  position: absolute;
  left: 12px;
  bottom: calc(12px + var(--tree-foot));
  z-index: 2;
}
.tree-page--mobile .tree-legend-open {
  left: 10px;
}
.tree-legend__close {
  position: absolute;
  top: 5px;
  right: 5px;
}
.tree-legend--mobile {
  left: 10px;
  max-width: calc(100% - 20px);
  padding: 0;
  overflow-y: auto;
}
/* On narrow phones the export is a row of the View sheet, framed like the groups under it. */
.tree-view-export {
  margin-bottom: 14px;
  overflow: hidden;
}
.tree-view-export__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.tree-legend__card {
  position: relative;
  padding: 8px 34px 8px 10px;
  border-radius: var(--inator-page-card-radius);
}
/* Two columns, the same in every group of the legend. */
.tree-legend__card :deep(.fam-legend) {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
</style>
