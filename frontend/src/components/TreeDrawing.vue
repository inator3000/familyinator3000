<script setup lang="ts">
import { Icon } from '@inator/ui-kit/v2'
import { computed } from 'vue'
import { AddOutline, AlertCircle, ArrowDownOutline, ArrowUpOutline } from '@vicons/ionicons5'
import type { SuggestionKind, Tree, TreePerson } from '../api/contracts'
import { localDay } from '../lib/dates'
import { count, givenName, nodeSurname, nodeYears, surnameUnknown } from '../lib/people'
import { suggestionText, suggestionWords } from '../lib/research'
import {
  type CardField,
  type CardLine,
  type CardLook,
  type CardMetrics,
  cardAge,
  cardKin,
} from '../lib/treeCards'
import type { PlacedNode, TreeLayout } from '../lib/treeLayout'
import { emphasisSegments, segmentPath, type TreeEmphasis } from '../lib/treeEmphasis'
import { wireBox, wirePaths } from '../lib/treeLines'
import { type FamilySide, familySides } from '../lib/treeSides'
import Portrait from './Portrait.vue'
import ProofMark from './ProofMark.vue'

// The drawn tree, shared by the tree page's canvas (TreeCanvas) and the family diagram
// (MiniDiagram): the wires, the cards, the "+N" pills and badges, the marriage years. The host
// lays the tree out and moves the drawing (pan and zoom, or a sideways swipe) by its transform.
const props = withDefaults(
  defineProps<{
    tree: Tree
    layout: TreeLayout
    /** canvas: the tree page's cards and controls; mini: the family diagram's plain cards. */
    mode: 'canvas' | 'mini'
    /** Phone sizes. */
    compact?: boolean
    selected?: string | null
    /** A stripe on each card in its family side's colour (the user's tree setting). */
    sides?: boolean
    /** The tree page's cards (the user's tree settings) and their sizes; null keeps the plain
     * card. */
    look?: CardLook | null
    metrics?: CardMetrics | null
    /** The years' rows, and the cards whose years are cut even on two (the canvas measures them). */
    yearsLines?: 1 | 2
    cutYears?: ReadonlySet<string>
    /** Lit people (every other card dims) and the links drawn over the wires between them. */
    emphasis?: TreeEmphasis | null
    /** Research mode: the kinds of each drawn person's research suggestions (one per
     * suggestion); a card with any shows how many. */
    suggestions?: ReadonlyMap<string, readonly SuggestionKind[]> | null
    /** The card the search's find pulses on. */
    pulsing?: string | null
    /** Where the host puts the drawing (a CSS transform), and whether it moves there smoothly. */
    transform: string
    animate?: boolean
  }>(),
  {
    compact: false,
    selected: null,
    sides: false,
    look: null,
    metrics: null,
    yearsLines: 1,
    cutYears: () => new Set<string>(),
    emphasis: null,
    suggestions: null,
    pulsing: null,
    animate: false,
  },
)

const emit = defineEmits<{
  select: [personId: string]
  refocus: [personId: string]
  addParents: [request: { childId: string; sex: 'male' | 'female' | null }]
  expand: [request: { personId: string; direction: 'up' | 'down'; extend: boolean }]
  /** Shift+click (or Shift+Enter) on a card: the path from the selected person to this one. */
  pathTo: [personId: string]
  /** A click on a card that stands for someone drawn elsewhere in the tree. */
  openRef: [personId: string]
}>()

const tiny = computed(() => props.mode === 'mini' && props.compact)
const onTop = computed(() => props.look?.style === 'top')
const shows = (field: CardField) => !!props.look?.fields.includes(field)
const today = localDay()
/** The patronymic's own line, when the given name is its own too. */
function patronymic(p: TreePerson): string {
  return shows('patronymic') && p.given ? (p.patronymic ?? '') : ''
}
/** "1911–1985 (74)", "b. 1972 (54)", "c.1890–<1933 (~43)": the years, with the age when it is on
 * and known; on two rows they may break only after the dash and before the age. */
function years(p: TreePerson): string {
  const age = shows('age') ? cardAge(p, today) : ''
  let text = nodeYears(p.lifespan)
  if (props.yearsLines === 2) text = text.replaceAll(' ', '\u00a0').replace('–', '–\u200b')
  return age ? `${text} (${age})` : text
}
/** The lifespan as the server writes it, for a card whose years are cut. */
function fullYears(p: TreePerson): string | undefined {
  if (!props.cutYears.has(p.id)) return undefined
  const age = shows('age') ? cardAge(p, today) : ''
  return age ? `${p.lifespan} (${age})` : p.lifespan
}

function city(p: TreePerson): string {
  return shows('city') ? (p.city?.name ?? '') : ''
}
const showsKin = computed(() => shows('relation') || shows('distance'))
/** "great-uncle · 1/8": the relation to the Home person and the distance, as switched on. */
function kin(p: TreePerson): string {
  return props.look ? cardKin(p, props.look.fields) : ''
}
/** The member's Home person carries a "You" chip on the tree page, whoever is the focus. */
const isHome = (node: PlacedNode) =>
  props.mode === 'canvas' && !!node.personId && node.personId === props.tree.home_id
const people = computed(() => new Map(props.tree.people.map((person) => [person.id, person])))
const sideMap = computed(() => (props.sides ? familySides(props.tree).sides : null))
/** The card's stripe: one colour per side, split along the edge for several. */
function stripe(node: PlacedNode): { background: string } | null {
  const sides = node.personId ? sideMap.value?.get(node.personId) : undefined
  if (!sides?.length) return null
  const colour = (side: FamilySide) => `var(--fam-side-${side})`
  if (sides.length === 1) return { background: colour(sides[0]!) }
  const step = 100 / sides.length
  const stops = sides.map((side, i) => `${colour(side)} ${i * step}% ${(i + 1) * step}%`)
  return { background: `linear-gradient(${stops.join(', ')})` }
}
function sidesLabel(node: PlacedNode): string {
  const sides = node.personId ? sideMap.value?.get(node.personId) : undefined
  return sides?.length ? sides.map((side) => SIDE_WORDS[side]).join(' and ') : ''
}
const SIDE_WORDS: Record<FamilySide, string> = {
  paternal: 'father’s side',
  maternal: 'mother’s side',
  'partner-paternal': 'partner’s father’s side',
  'partner-maternal': 'partner’s mother’s side',
}
const moreUp = computed(
  () => new Map(props.tree.more_up.map((entry) => [entry.person_id, entry.hidden])),
)
const person = (id: string | null): TreePerson | undefined =>
  id ? people.value.get(id) : undefined

// -- connectors ---------------------------------------------------------------

/** Dimmed under an emphasis: everyone outside its lit set. */
const dim = (personId: string | null) => !!props.emphasis && !props.emphasis.lit.has(personId ?? '')
const dimGhost = (personId: string | null) =>
  !!props.emphasis && !props.emphasis.ghosts?.has(personId ?? '')
/** Research mode's suggestions of a card's person (none outside it). */
const suggestionsOf = (personId: string | null): readonly SuggestionKind[] =>
  (props.mode === 'canvas' && personId && props.suggestions?.get(personId)) || []
/** How many parents the person's birth family lacks (the words for "add parents"). */
const missingOf = computed(
  () => new Map(props.tree.missing_parents.map((entry) => [entry.person_id, entry.missing])),
)
/** The badge's hover: the card's suggestions in short words, one a line. */
function suggestionTitle(personId: string | null): string {
  const list = suggestionsOf(personId)
  const words = suggestionWords(list, missingOf.value.get(personId ?? '') ?? 2)
  return [
    `${count(list.length, 'research suggestion', 'research suggestions')}:`,
    ...words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)),
  ].join('\n')
}
const litWires = computed(() =>
  props.emphasis?.links ? segmentPath(emphasisSegments(props.layout, props.emphasis.links)) : '',
)

// Lines that only cross hop over each other; junctions stay plain.
const wires = computed(() =>
  wirePaths(props.layout, props.layout.options.jump, props.layout.options.bridge),
)
const box = computed(() => wireBox(props.layout))

/** A card's click: a shift+click asks for the path to this person instead (from the selected
 * one, or, with nothing selected, from where the page says). */
function onCard(event: MouseEvent | KeyboardEvent, personId: string) {
  // On a Mac, Ctrl+click is the context menu: it is left alone.
  const newTab = /Mac|iPhone|iPad|iPod/.test(navigator.platform) ? event.metaKey : event.ctrlKey
  if (event instanceof MouseEvent && newTab) {
    event.preventDefault()
    openTab(personId)
    return
  }
  if (props.mode === 'canvas' && event.shiftKey && props.selected !== personId) {
    event.preventDefault()
    emit('pathTo', personId)
    return
  }
  if (event instanceof MouseEvent) emit('select', personId)
}
/** A middle click on a card opens their profile in a new tab, as on a link. */
function onCardAux(event: MouseEvent, personId: string) {
  if (event.button !== 1) return
  event.preventDefault()
  openTab(personId)
}
/** Cmd+click (Mac) / Ctrl+click or a middle click on a card, on the tree, the Dashboard and the
 * person page alike: their profile in a new tab. */
function openTab(personId: string) {
  window.open(`/people/${personId}`, '_blank', 'noopener')
}

// -- nodes --------------------------------------------------------------------

/** A badge's anchor: the node's right corner on the side its hidden relatives are drawn. */
function edgeOf(node: PlacedNode, side: 'top' | 'bottom') {
  return {
    left: `${node.x + node.w - 6}px`,
    top: `${side === 'top' ? node.y : node.y + node.h}px`,
  }
}
function place(node: PlacedNode) {
  return { left: `${node.x}px`, top: `${node.y}px`, width: `${node.w}px`, height: `${node.h}px` }
}
function nodeLabel(node: PlacedNode) {
  const p = person(node.personId)
  if (!p) return ''
  const marks = [
    isHome(node) ? 'you' : '',
    p.living ? 'living' : '',
    p.sourced === false ? 'no source' : '',
    sidesLabel(node),
    researchLabel(node),
  ]
  const age = shows('age') ? cardAge(p, today) : ''
  const lines = [
    `${p.display_name}, ${p.lifespan}`,
    age ? `age ${age.replace('~', 'about ')}` : '',
    city(p),
    kin(p),
  ]
  return [...lines, ...marks].filter(Boolean).join(', ')
}
/** "3 research suggestions: find sources (2), add birth". */
function researchLabel(node: PlacedNode): string {
  return suggestionText(suggestionsOf(node.personId), missingOf.value.get(node.personId ?? '') ?? 2)
}
/** Marks at the node's corner: no source (hollow ring), conflict, living. */
function glyphCount(node: PlacedNode): number {
  const p = person(node.personId)
  if (!p) return 0
  return Number(p.sourced === false) + Number(p.conflict) + Number(p.living)
}
/** Room at the end of the bottom lines for the marks in the corner (photo left only: on top
 * they sit in the upper corner). */
function glyphRoom(node: PlacedNode, line: CardLine): string {
  const marks = glyphCount(node)
  const beside = props.metrics ? props.metrics.besideMarks.includes(line) : line === 'years'
  return marks && beside ? `fam-node__years--glyphs-${marks}` : ''
}
function ghostLines(node: PlacedNode): { label: string; sex: 'male' | 'female' | null }[] {
  if (node.missing === 1) {
    if (node.slot === 'father') return [{ label: 'Add father', sex: 'male' }]
    if (node.slot === 'mother') return [{ label: 'Add mother', sex: 'female' }]
    return [{ label: 'Add parent', sex: null }]
  }
  if (props.compact) return [{ label: 'Parents', sex: null }]
  return [
    { label: 'Add father', sex: 'male' },
    { label: 'Add mother', sex: 'female' },
  ]
}
/** Where the person's own node is, seen from a reference to them. */
function refHint(node: PlacedNode) {
  const real = node.personId ? props.layout.personNode.get(node.personId) : undefined
  if (!real) return 'elsewhere'
  if (real.y < node.y) return 'see above'
  if (real.y > node.y) return 'see below'
  return real.x < node.x ? 'see left' : 'see right'
}
function selectRef(node: PlacedNode) {
  if (node.personId) emit('openRef', node.personId)
}
// The family cards are previews: hidden ancestors are the tree's business.
/** Research mode: a drawn person with a parent missing whom the layout has no ghost slot over
 * (a sibling's or a descendant's partner, a cousin of a lone parent) gets a small "add" pill
 * on the card's edge towards the parents instead. */
const addPills = computed(() => {
  if (props.mode !== 'canvas' || !props.suggestions) return []
  const ghosted = new Set(
    props.layout.nodes.filter((node) => node.kind === 'ghost').map((node) => node.personId),
  )
  const families = new Map(props.tree.families.map((family) => [family.id, family]))
  const pills: { node: PlacedNode; label: string; sex: 'male' | 'female' | null }[] = []
  for (const gap of props.tree.missing_parents) {
    const node = props.layout.personNode.get(gap.person_id)
    if (!node || ghosted.has(gap.person_id)) continue
    const family = gap.family_id ? families.get(gap.family_id) : undefined
    const known = person(family?.partner1_id ?? family?.partner2_id ?? null)?.sex
    if (gap.missing >= 2) {
      pills.push({ node, label: props.compact ? 'Parents' : 'Add parents', sex: null })
    } else if (known === 'male') pills.push({ node, label: 'Add mother', sex: 'female' })
    else if (known === 'female') pills.push({ node, label: 'Add father', sex: 'male' })
    // The known parent is not drawn (or of unknown sex): one parent, either.
    else pills.push({ node, label: 'Add parent', sex: null })
  }
  return pills
})
function pillPlace(node: PlacedNode) {
  return {
    left: `${node.x + node.w / 2}px`,
    top: `${props.layout.newerOnTop ? node.y + node.h : node.y}px`,
  }
}
const badges = computed(() =>
  props.mode === 'mini'
    ? []
    : props.layout.nodes
        .filter(
          (node) => node.kind === 'person' && node.personId && moreUp.value.has(node.personId),
        )
        .map((node) => ({ node, hidden: moreUp.value.get(node.personId!)! })),
)
const moreDown = computed(
  () => new Map(props.tree.more_down.map((entry) => [entry.person_id, entry.hidden])),
)
// Hidden descendants where a pill has no room (an ancestor's sibling): a badge on the node.
const downBadges = computed(() =>
  props.mode === 'mini'
    ? []
    : [...props.layout.downMarked].map((id) => ({
        node: props.layout.personNode.get(id)!,
        hidden: moreDown.value.get(id) ?? 0,
      })),
)

// Growing the window only helps on the focus's own lines at its edge; anywhere else
// the relatives come into view by refocusing on that person. A window of all generations
// (null) has no edge.
function expandDown(node: PlacedNode) {
  const owner = node.personId ? props.layout.personNode.get(node.personId) : undefined
  const edge = props.tree.down
  const extend = edge !== null && !!owner && owner.line === 'down' && owner.row === edge
  emit('expand', { personId: node.personId!, direction: 'down', extend })
}
function expandUp(node: PlacedNode) {
  const onLine = node.line === 'up' || (node.row === 0 && node.line === 'down')
  const edge = props.tree.up
  emit('expand', {
    personId: node.personId!,
    direction: 'up',
    extend: edge !== null && onLine && node.row === -edge,
  })
}
</script>

<template>
  <div
    class="fam-tree__layer"
    :class="{
      'fam-tree__layer--animate': animate,
      'fam-tree__layer--emphasis': emphasis,
      'fam-tree__layer--emphasis-links': litWires,
    }"
    :style="{ transform }"
  >
    <svg
      class="fam-tree__wires"
      :style="{ left: `${box.x}px`, top: `${box.y}px`, width: `${box.w}px`, height: `${box.h}px` }"
      :viewBox="`${box.x} ${box.y} ${box.w} ${box.h}`"
      aria-hidden="true"
    >
      <path :d="wires.solid" />
      <path :d="wires.dashed" stroke-dasharray="4 3" />
      <!-- Not a blood line of the focus (in-laws' families, step and adoptive links). -->
      <path
        class="fam-tree__wire--quiet"
        :d="wires.quiet"
        stroke-dasharray="0 4"
        stroke-linecap="round"
      />
      <!-- Dash and dot: an ended marriage or a child drawn elsewhere, not by blood. -->
      <path
        class="fam-tree__wire--quiet"
        :d="wires.quietDashed"
        stroke-dasharray="2 4 0 4"
        stroke-linecap="round"
      />
    </svg>
    <!-- The emphasised links (a path between two people), over the dimmed wires. -->
    <svg
      v-if="litWires"
      class="fam-tree__wires fam-tree__wires--lit"
      :style="{ left: `${box.x}px`, top: `${box.y}px`, width: `${box.w}px`, height: `${box.h}px` }"
      :viewBox="`${box.x} ${box.y} ${box.w} ${box.h}`"
      aria-hidden="true"
    >
      <path :d="litWires" stroke-linecap="round" stroke-linejoin="round" />
    </svg>

    <span
      v-for="label in layout.labels"
      :key="`m-${label.familyId}`"
      class="fam-tree__marriage fam-couple-years"
      :class="{
        'fam-couple-years--ended': label.ended,
        'fam-couple-years--small': compact,
        'fam-tree__marriage--above': label.above,
      }"
      :style="{ left: `${label.x}px`, top: `${label.y}px` }"
      >{{
        label.text
      }}</span
    >

    <template v-for="node in layout.nodes" :key="node.key">
      <button
        v-if="node.kind === 'person'"
        type="button"
        class="fam-node"
        :class="{
          'fam-node--focus': node.personId === tree.focus_id,
          'fam-node--selected': node.personId === selected,
          'fam-node--pulse': node.personId === pulsing,
          'fam-node--living': person(node.personId)?.living,
          'fam-node--top': onTop,
          'fam-node--dim': dim(node.personId),
        }"
        :style="place(node)"
        :aria-label="nodeLabel(node)"
        :title="suggestionsOf(node.personId).length ? suggestionTitle(node.personId) : undefined"
        :aria-pressed="node.personId === selected"
        :data-person="node.personId"
        @click="onCard($event, node.personId!)"
        @mousedown.middle.prevent
        @auxclick="onCardAux($event, node.personId!)"
        @keydown.enter.shift="onCard($event, node.personId!)"
        @dblclick="emit('refocus', node.personId!)"
      >
        <span v-if="stripe(node)" class="fam-node__side" aria-hidden="true"
          ><span class="fam-node__stripe" :style="stripe(node)!" /></span
        >
        <span v-if="isHome(node)" class="fam-node__you" aria-hidden="true">You</span>
        <span
          v-if="suggestionsOf(node.personId).length"
          class="fam-node__gaps"
          :class="{
            'fam-node__gaps--top': layout.newerOnTop,
            'fam-node__gaps--after-you': layout.newerOnTop && isHome(node),
          }"
          :title="suggestionTitle(node.personId)"
          aria-hidden="true"
          >{{
            suggestionsOf(node.personId).length
          }}</span
        >
        <Portrait
          :id="node.personId!"
          :url="person(node.personId)?.portrait_url"
          :size="tiny ? 16 : (metrics?.portrait ?? (compact ? 24 : 28))"
        />
        <span class="fam-node__text" :style="metrics ? { height: `${metrics.text}px` } : undefined">
          <span class="fam-node__given">{{ givenName(person(node.personId)!) }}</span>
          <span v-if="patronymic(person(node.personId)!)" class="fam-node__patronymic">{{
            patronymic(person(node.personId)!)
          }}</span>
          <span
            class="fam-node__surname"
            :class="{ 'fam-node__surname--unknown': surnameUnknown(person(node.personId)!) }"
            >{{
              nodeSurname(person(node.personId)!)
            }}</span
          >
          <!-- Kept empty for the Home person and anyone unrelated: the years stay in place. -->
          <span
            v-if="showsKin"
            class="fam-node__kin"
            :class="glyphRoom(node, 'kin')"
            :title="kin(person(node.personId)!) || undefined"
            >{{
              kin(person(node.personId)!)
            }}</span
          >
          <span
            class="fam-node__years"
            :class="[glyphRoom(node, 'years'), { 'fam-node__years--wrap': yearsLines === 2 }]"
            :data-person="node.personId"
            :title="fullYears(person(node.personId)!)"
            >{{
              years(person(node.personId)!)
            }}</span
          >
          <span
            v-if="city(person(node.personId)!)"
            class="fam-node__city"
            :class="glyphRoom(node, 'city')"
            :title="city(person(node.personId)!)"
            >{{
              city(person(node.personId)!)
            }}</span
          >
        </span>
        <!-- One row, so the ring, the "!" and the living dot never overlap. -->
        <span v-if="glyphCount(node)" class="fam-node__glyphs" aria-hidden="true">
          <ProofMark
            v-if="person(node.personId)?.sourced === false"
            state="unconfirmed"
            :size="tiny ? 10 : 11"
          />
          <Icon
            aria-hidden="true"
            v-if="person(node.personId)?.conflict"
            class="fam-glyph--conflict"
            ><component :is="AlertCircle" /></Icon
          >
          <span v-if="person(node.personId)?.living" class="fam-living-dot fam-glyph--living" />
        </span>
      </button>

      <button
        v-else-if="node.kind === 'ref'"
        type="button"
        class="fam-node fam-node--ref"
        :class="{ 'fam-node--dim': dim(node.personId) }"
        :style="place(node)"
        :aria-label="`${person(node.personId)?.display_name}: shown elsewhere in the tree`"
        @click="selectRef(node)"
      >
        <span class="fam-node__ref-mark" aria-hidden="true">↗</span>
        <span class="fam-node__text">
          <span class="fam-node__given">{{ givenName(person(node.personId)!) }}</span>
          <span class="fam-node__years">{{ refHint(node) }}</span>
        </span>
      </button>

      <div
        v-else-if="node.kind === 'ghost'"
        class="fam-node fam-node--ghost"
        :class="{ 'fam-node--dim': dimGhost(node.personId) }"
        :style="place(node)"
      >
        <button
          v-for="line in ghostLines(node)"
          :key="line.label"
          type="button"
          class="fam-node__add"
          :aria-label="`${line.label === 'Parents' ? 'Add parents' : line.label} of ${person(node.personId)?.display_name}`"
          @click="emit('addParents', { childId: node.personId!, sex: line.sex })"
        >
          <Icon aria-hidden="true"><component :is="AddOutline" /></Icon>{{ line.label }}
        </button>
      </div>

      <button
        v-else-if="node.kind === 'pill'"
        type="button"
        class="fam-pill"
        :class="{ 'fam-node--dim': emphasis }"
        :style="place(node)"
        :aria-label="`Show ${node.hidden} more descendants of ${person(node.personId)?.display_name}`"
        @click="expandDown(node)"
      >
        +{{ node.hidden }}
      </button>
    </template>

    <button
      v-for="badge in badges"
      :key="`up-${badge.node.key}`"
      type="button"
      class="fam-badge"
      :style="edgeOf(badge.node, layout.newerOnTop ? 'bottom' : 'top')"
      :aria-label="`Show ${badge.hidden} more ancestors of ${person(badge.node.personId)?.display_name}`"
      @click="expandUp(badge.node)"
    >
      <Icon aria-hidden="true"
        ><component :is="layout.newerOnTop ? ArrowDownOutline : ArrowUpOutline" /></Icon
      >
      {{ badge.hidden }}
    </button>
    <button
      v-for="badge in downBadges"
      :key="`down-${badge.node.key}`"
      type="button"
      class="fam-badge fam-badge--down"
      :style="edgeOf(badge.node, layout.newerOnTop ? 'top' : 'bottom')"
      :aria-label="`Show ${badge.hidden} more descendants of ${person(badge.node.personId)?.display_name}`"
      @click="expandDown(badge.node)"
    >
      <Icon aria-hidden="true"
        ><component :is="layout.newerOnTop ? ArrowUpOutline : ArrowDownOutline" /></Icon
      >
      {{ badge.hidden }}
    </button>
    <button
      v-for="pill in addPills"
      :key="`add-${pill.node.key}`"
      type="button"
      class="fam-add-pill"
      :class="{ 'fam-node--dim': dimGhost(pill.node.personId) }"
      :style="pillPlace(pill.node)"
      :aria-label="`${pill.label === 'Parents' ? 'Add parents' : pill.label} of ${person(pill.node.personId)?.display_name}`"
      @click="emit('addParents', { childId: pill.node.personId!, sex: pill.sex })"
    >
      <Icon aria-hidden="true"><component :is="AddOutline" /></Icon>{{ pill.label }}
    </button>
  </div>
</template>

<style scoped>
.fam-tree__layer {
  position: absolute;
  left: 0;
  top: 0;
  width: 0;
  height: 0;
  transform-origin: 0 0;
}
.fam-tree__layer--animate {
  transition: transform 0.24s ease-out;
}
.fam-tree__wires {
  position: absolute;
  overflow: visible;
  pointer-events: none;
  fill: none;
  stroke: var(--fam-wire);
  stroke-width: 1.5;
}
/* Non-blood lines: the same neutral wire, told apart by their dots alone (no accent hue). */
.fam-tree__wire--quiet {
  stroke-width: 2;
}
/* An emphasis: every card outside it, and the other wires, fade to about a third. */
.fam-node--dim,
.fam-tree__layer--emphasis .fam-badge,
.fam-tree__layer--emphasis .fam-tree__marriage,
.fam-tree__layer--emphasis-links .fam-tree__wires:not(.fam-tree__wires--lit) {
  opacity: 0.35;
}
.fam-node--dim {
  box-shadow: none;
}
.fam-tree__wires--lit {
  stroke: var(--color-brand);
  stroke-width: 3.5;
}

.fam-node {
  position: absolute;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0 8px 0 9px;
  font: inherit;
  text-align: left;
  color: var(--color-text-strong);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 9px;
  box-shadow: 0 1px 0 rgba(0, 0, 0, 0.35);
  cursor: pointer;
}
.fam-node:hover {
  border-color: color-mix(in srgb, var(--color-text-strong) 32%, transparent);
}
.fam-node:focus-visible {
  outline: 2px solid var(--color-brand);
  outline-offset: 2px;
}
/* The family side: a thin stripe on the card's left edge, inside its border. */
.fam-node__side {
  position: absolute;
  inset: 0;
  overflow: hidden;
  border-radius: 8px;
  pointer-events: none;
}
.fam-node__stripe {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 4px;
}
.fam-tree--compact .fam-node__stripe,
.fam-tree--tiny .fam-node__stripe {
  width: 3px;
}
.fam-node--living {
  background: color-mix(in srgb, var(--fam-living) 3%, var(--color-surface-2));
}
.fam-node--focus {
  border-color: color-mix(in srgb, var(--color-brand) 55%, transparent);
  background: color-mix(in srgb, var(--color-brand) 9%, var(--color-surface-2));
}
.fam-node--selected {
  border-color: var(--color-brand);
  box-shadow:
    0 0 0 3px color-mix(in srgb, var(--color-brand) 32%, transparent),
    0 6px 18px rgba(0, 0, 0, 0.5);
}
.fam-node--pulse {
  animation: fam-node-pulse 0.75s ease-out 2;
}
@keyframes fam-node-pulse {
  from {
    box-shadow:
      0 0 0 3px color-mix(in srgb, var(--color-brand) 32%, transparent),
      0 0 0 3px color-mix(in srgb, var(--color-brand) 70%, transparent),
      0 6px 18px rgba(0, 0, 0, 0.5);
  }
  to {
    box-shadow:
      0 0 0 3px color-mix(in srgb, var(--color-brand) 32%, transparent),
      0 0 0 16px color-mix(in srgb, var(--color-brand) 0%, transparent),
      0 6px 18px rgba(0, 0, 0, 0.5);
  }
}
@media (prefers-reduced-motion: reduce) {
  .fam-node--pulse {
    animation: none;
  }
}
.fam-node__text {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
  line-height: 1.22;
}
.fam-node__given,
.fam-node__surname,
.fam-node__years {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-node__given {
  font-size: 12.5px;
  font-weight: 600;
}
/* The surname in the name's colour and weight 500 on every card (the tree, the person page's
   mini-diagram, the dashboard); the "unknown" placeholder stays muted and regular, so it does not
   read as a real surname. lib/treeExport draws both the same way. */
.fam-node__surname {
  font-size: 11.5px;
  font-weight: 500;
}
.fam-node__surname--unknown {
  color: var(--color-text-muted);
  font-weight: 400;
}
.fam-node__years {
  margin-top: 1px;
  font-size: 10px;
  color: var(--color-text-dim);
  font-variant-numeric: tabular-nums;
}
.fam-node__years--glyphs-1 {
  padding-right: 16px;
}
.fam-node__years--glyphs-2 {
  padding-right: 28px;
}
.fam-node__years--glyphs-3 {
  padding-right: 40px;
}
.fam-node__glyphs {
  position: absolute;
  right: 6px;
  bottom: 6px;
  display: flex;
  gap: 3px;
  font-size: 12px;
}
.fam-glyph--conflict {
  color: var(--fam-conflict);
}
.fam-glyph--living {
  align-self: center;
  width: 7px;
  height: 7px;
}

/* The tree page's cards: line heights the layout's card height counts on (lib/treeCards). */
.fam-tree--canvas .fam-node__text {
  line-height: 15px;
}
.fam-tree--canvas .fam-node__patronymic,
.fam-tree--canvas .fam-node__surname {
  line-height: 14px;
}
.fam-tree--canvas .fam-node__years {
  line-height: 12px;
}
/* Two rows, broken only after the dash or before the age (cardMetrics counts the second); a
   third would be cut with an ellipsis, and the card's tooltip then has the lifespan. */
.fam-tree--canvas .fam-node__years--wrap {
  display: -webkit-box;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
}
/* For a moment while fitYears measures: the years on one row, as they would be without the
   second. */
.fam-tree--measure-years .fam-node__years--wrap {
  display: block;
  white-space: nowrap;
}
/* The name's gap before the facts (NAME_GAP). */
.fam-tree--canvas .fam-node__surname {
  margin-bottom: 4px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__surname {
  margin-bottom: 3px;
}
.fam-tree--canvas .fam-node__city,
.fam-tree--canvas .fam-node__kin {
  line-height: 13px;
}
.fam-tree--canvas .fam-node__kin {
  min-height: 13px;
}
.fam-node__patronymic,
.fam-node__city,
.fam-node__kin {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.fam-node__patronymic {
  font-size: 11.5px;
  font-weight: 500;
}
.fam-node__city,
.fam-node__kin {
  font-size: 10px;
  color: var(--color-text-muted);
}
/* Photo on top: the portrait centred over centred lines; the marks move to the top corner. */
.fam-node--top {
  flex-direction: column;
  justify-content: flex-start;
  gap: 5px;
  padding: 9px 8px;
  text-align: center;
}
.fam-node--top .fam-node__text {
  flex: 0 0 auto;
  align-items: center;
  width: 100%;
}
.fam-node--top .fam-node__text > span {
  max-width: 100%;
}
/* Over the phone's corner rule too. */
.fam-node.fam-node--top .fam-node__glyphs {
  top: 6px;
  bottom: auto;
}
.fam-tree--compact .fam-node.fam-node--top .fam-node__glyphs {
  top: 5px;
}
/* "You": the member's Home person, on the card's top edge left of the wires. */
.fam-node__you {
  position: absolute;
  left: 10px;
  top: 0;
  transform: translateY(-58%);
  padding: 0 6px;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 15px;
  letter-spacing: 0.02em;
  color: var(--color-brand-fg);
  background: var(--color-brand);
  border-radius: 999px;
  pointer-events: none;
}
/* Research mode's gap count: on the children's edge at the left (the parents' edge takes the
   "add parents" pill), clear of the marks' corner and of the wires, past the "You" chip when
   they share the top edge; in the accent colour (the "You" chip is the brand's). */
.fam-node__gaps {
  position: absolute;
  left: 10px;
  bottom: 0;
  transform: translateY(58%);
  min-width: 15px;
  box-sizing: border-box;
  padding: 0 5px;
  font-size: 9.5px;
  font-weight: 700;
  line-height: 15px;
  text-align: center;
  font-variant-numeric: tabular-nums;
  color: var(--color-brand-fg);
  background: var(--color-accent);
  border-radius: 999px;
  /* No pointer-events: none here: its hover lists the suggestions (so does the card's, where
     no line has a hover of its own). */
}
.fam-node__gaps--top {
  top: 0;
  bottom: auto;
  transform: translateY(-58%);
}
.fam-node__gaps--after-you {
  left: 46px;
}

.fam-node--ref {
  gap: 6px;
  border-style: dashed;
  background: transparent;
  color: var(--color-text-muted);
}
.fam-node__ref-mark {
  font-size: 15px;
  color: var(--color-brand);
}

.fam-node--ghost {
  flex-direction: column;
  align-items: stretch;
  justify-content: center;
  gap: 2px;
  padding: 4px 6px;
  background: transparent;
  border: 1px dashed var(--color-border-strong);
  box-shadow: none;
  cursor: default;
}
.fam-node__add {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 22px;
  padding: 0 4px;
  border: 0;
  border-radius: 6px;
  font: inherit;
  font-size: 11.5px;
  color: var(--color-text-muted);
  background: transparent;
  cursor: pointer;
  white-space: nowrap;
}
.fam-node__add:hover,
.fam-node__add:focus-visible {
  color: var(--color-text-strong);
  background: var(--color-brand-soft);
}
/* Research mode's stand-in for a ghost slot: a dashed pill across the card's edge. */
.fam-add-pill {
  position: absolute;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 18px;
  padding: 0 7px 0 5px;
  transform: translate(-50%, -50%);
  font: inherit;
  font-size: 10.5px;
  color: var(--color-text-muted);
  white-space: nowrap;
  background: var(--color-surface-1);
  border: 1px dashed var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-add-pill:hover,
.fam-add-pill:focus-visible {
  color: var(--color-text-strong);
  border-color: var(--color-brand);
}

.fam-pill {
  position: absolute;
  box-sizing: border-box;
  margin: 0;
  padding: 0;
  font: inherit;
  font-size: 11px;
  font-weight: 600;
  color: var(--color-text-muted);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-pill:hover {
  color: var(--color-text-strong);
  border-color: color-mix(in srgb, var(--color-text-strong) 32%, transparent);
}
.fam-badge {
  position: absolute;
  display: inline-flex;
  align-items: center;
  gap: 1px;
  height: 18px;
  padding: 0 6px 0 4px;
  transform: translate(-100%, -50%);
  font: inherit;
  font-size: 10px;
  font-weight: 600;
  color: var(--color-text-muted);
  background: var(--color-surface-1);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  cursor: pointer;
}
.fam-badge--down {
  transform: translate(-100%, -50%);
}
/* A finger-sized hit area (WCAG 2.5.8: 24 px) around the small "+N" pills and badges, without
   changing how they are drawn. */
.fam-pill::before,
.fam-add-pill::before,
.fam-badge::before {
  position: absolute;
  inset: -4px -2px;
  content: '';
}
.fam-badge:hover {
  color: var(--color-text-strong);
  border-color: var(--color-brand);
}

.fam-tree__marriage {
  position: absolute;
  transform: translateX(-50%);
  white-space: nowrap;
  pointer-events: none;
}
.fam-tree__marriage--above {
  transform: translate(-50%, -100%);
}

.fam-tree--compact .fam-node {
  gap: 6px;
  padding: 0 6px 0 7px;
  border-radius: 8px;
}
.fam-tree--compact .fam-node__given {
  font-size: 11.5px;
}
.fam-tree--compact .fam-node__surname {
  font-size: 10.5px;
}
.fam-tree--compact .fam-node__years {
  font-size: 9.5px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__text {
  line-height: 14px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__patronymic,
.fam-tree--canvas.fam-tree--compact .fam-node__surname {
  line-height: 13px;
}
.fam-tree--compact .fam-node__patronymic {
  font-size: 10.5px;
}
.fam-tree--compact .fam-node__city,
.fam-tree--compact .fam-node__kin {
  font-size: 9.5px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__city,
.fam-tree--canvas.fam-tree--compact .fam-node__kin {
  line-height: 12px;
}
.fam-tree--canvas.fam-tree--compact .fam-node__kin {
  min-height: 12px;
}
.fam-tree--compact .fam-node--top {
  gap: 4px;
  padding: 7px 6px;
}
.fam-tree--compact .fam-node__you {
  left: 8px;
  font-size: 9px;
  line-height: 14px;
  padding: 0 5px;
}
.fam-tree--compact .fam-node__years--glyphs-1 {
  padding-right: 14px;
}
.fam-tree--compact .fam-node__years--glyphs-2 {
  padding-right: 25px;
}
.fam-tree--compact .fam-node__years--glyphs-3 {
  padding-right: 36px;
}
.fam-tree--compact .fam-node__glyphs {
  right: 5px;
  bottom: 5px;
  font-size: 11px;
}
.fam-tree--tiny .fam-node {
  gap: 5px;
  padding: 0 5px 0 6px;
  border-radius: 7px;
}
.fam-tree--tiny .fam-node__given {
  font-size: 10.5px;
}
.fam-tree--tiny .fam-node__surname {
  font-size: 9.5px;
}
.fam-tree--tiny .fam-node__years {
  font-size: 9px;
}
.fam-tree--tiny .fam-node__years--glyphs-1 {
  padding-right: 12px;
}
.fam-tree--tiny .fam-node__years--glyphs-2 {
  padding-right: 22px;
}
.fam-tree--tiny .fam-node__years--glyphs-3 {
  padding-right: 32px;
}
.fam-tree--tiny .fam-node__glyphs {
  right: 4px;
  bottom: 4px;
  font-size: 10px;
}
.fam-tree--tiny .fam-node__add {
  font-size: 10px;
  min-height: 18px;
}
.fam-tree--tiny .fam-tree__marriage {
  font-size: 9px;
  line-height: 12px;
  padding: 0 5px;
}
</style>
