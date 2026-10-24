/**
 * Automatic layout of a `/api/tree` window: node rectangles, couple joins, family
 * stems with their children bars, ghost slots, "+N" pills and the canvas bounds.
 *
 * One row per generation. The focus's block (the focus with its partners) is the
 * core; descendants hang below it as a tidy tree, and every person of a block who
 * has parents in the window gets a pedigree frame above, packed so ancestor lines
 * never cross. Each person is drawn once: a second place gets a reference node.
 * Pure: the same input gives the same layout. With `newerOnTop` the rows are mirrored
 * afterwards (descendants above), so both orientations share one layout.
 */

export interface TreeLayoutOptions {
  nodeW: number
  nodeH: number
  /** Between two partners joined by a couple line. */
  gapX: number
  /** Between separate units in one row. */
  unitGap: number
  /** Between rows; marriage labels and children bars live here. */
  gapY: number
  refW: number
  pillW: number
  pillH: number
  /** The height of the hop (bridge) a line makes over another it crosses, and the base of a
   * double line's strand spacing (`doubleOffset` in treeLines). */
  jump: number
  /** How far a bridge reaches either side of the line it jumps: wide enough that a clear gap
   * shows between the arc and that line. */
  bridge: number
}

export const DESKTOP_LAYOUT: TreeLayoutOptions = {
  nodeW: 140,
  nodeH: 60,
  gapX: 20,
  unitGap: 28,
  gapY: 56,
  refW: 104,
  pillW: 46,
  pillH: 22,
  jump: 5,
  bridge: 8,
}

export const COMPACT_LAYOUT: TreeLayoutOptions = {
  nodeW: 116,
  nodeH: 52,
  gapX: 18,
  unitGap: 22,
  gapY: 44,
  refW: 92,
  pillW: 40,
  pillH: 20,
  jump: 4,
  bridge: 6.5,
}

/** The family card's diagram on a desktop (the person page, the dashboard): the tree's card,
 * 2 px wider so that a 13-letter surname reads whole in ui-kit's Inter next to the photo
 * («Гайворонський» 86.8 px at 11.5 px; the column is 87 px). */
export const MINI_DESKTOP_LAYOUT: TreeLayoutOptions = { ...DESKTOP_LAYOUT, nodeW: 142 }

/** The family card's diagram on a phone: small enough that three generations fit 390 px. */
export const MINI_LAYOUT: TreeLayoutOptions = {
  nodeW: 94,
  nodeH: 46,
  gapX: 8,
  unitGap: 10,
  gapY: 34,
  refW: 76,
  pillW: 34,
  pillH: 18,
  jump: 3,
  bridge: 5,
}

/** The widest wire: the quiet lines' dots are 2 px (the others 1.5). */
export const WIRE_WIDTH = 2

/** Clear air between a bridge's top and the line above it (Misaka 19474): 4 px on the desktop
 * tree at zoom 1, proportionally less on a phone and in the family card. */
export const bridgeAir = (o: TreeLayoutOptions) => o.gapY / 14

/** The least step between two parallel lanes of a gap: a bridge `jump` high on the lower one
 * keeps `bridgeAir` under the upper one, stroke widths included. */
const laneStep = (o: TreeLayoutOptions) => o.jump + WIRE_WIDTH + bridgeAir(o)

type Relation = 'birth' | 'adopted' | 'foster' | 'unknown'

interface TreeInputPerson {
  id: string
  generation: number
  sex?: string
  /** Brothers and sisters stand in birth order (`sort_key`); undated ones where the family lists them. */
  birth?: { date: { sort_key: number | null } | null } | null
}

export interface TreeInputFamily {
  id: string
  partner1_id: string | null
  partner2_id: string | null
  children: { person_id: string; position: number; relation1: Relation; relation2: Relation }[]
  /** A married couple's line is double (koseki style); partners' and unknown ones single. */
  kind?: 'married' | 'partners' | 'unknown'
  marriage: string | null
  divorce: string | null
  ended: boolean
}

export interface TreeInput {
  focus_id: string | null
  people: TreeInputPerson[]
  families: TreeInputFamily[]
  missing_parents: {
    person_id: string
    family_id: string | null
    missing: number
    direct: boolean
  }[]
  more_up: { person_id: string; hidden: number }[]
  more_down: { person_id: string; hidden: number }[]
}

type NodeKind = 'person' | 'ref' | 'ghost' | 'pill'

export interface PlacedNode {
  key: string
  kind: NodeKind
  /** person / ref: who; ghost: the child whose parents are missing; pill: whose relatives are hidden. */
  personId: string | null
  row: number
  x: number
  y: number
  w: number
  h: number
  /** ghost: the family to complete, if it exists, and how many parents are missing. */
  familyId?: string | null
  missing?: number
  /** ghost of one parent: the slot it stands for. */
  slot?: 'father' | 'mother' | 'parent'
  /** pill: how many relatives are hidden. */
  hidden?: number
  /** person: on the focus's ancestor line (extending `up` reveals more) or descendant line. */
  line?: 'up' | 'down' | 'side'
}

export interface Segment {
  x1: number
  y1: number
  x2: number
  y2: number
  dashed?: boolean
  /** Not a blood line of the focus: a line to someone who is not a blood relative's child by
   * birth (an in-law's parents to the in-law and their brothers and sisters; a link
   * of unknown relation counts as birth; an adopted child's line is a family line when a
   * partner who adopted them is a blood relative, a foster child's stays quiet), or a couple line between two people neither
   * of whom is the focus's blood relative. */
  quiet?: boolean
  /** Koseki style: a married couple's line (not ended), and the drop to an adopted or foster
   * child (no parent there by birth), are drawn as two parallel lines. The segment is their
   * centre line. */
  double?: boolean
}

interface FamilyConnector {
  familyId: string
  /** The couple line between the partners. */
  join: Segment | null
  stem: Segment | null
  bar: Segment | null
  drops: { key: string; segment: Segment }[]
  /** A child drawn elsewhere: a dashed path to a child drawn under another family (adoptive,
   * foster), a plain one to someone drawn beside their partner (an in-law whose parents stand
   * apart). */
  links: { key: string; segments: Segment[] }[]
}

interface MarriageLabel {
  familyId: string
  x: number
  /** The label's top edge, or its bottom edge when `above` (newer generations on top: the
   * stem leaves the couple upwards). */
  y: number
  above: boolean
  text: string
  ended: boolean
}

export interface TreeLayout {
  nodes: PlacedNode[]
  connectors: FamilyConnector[]
  labels: MarriageLabel[]
  bounds: { minX: number; minY: number; maxX: number; maxY: number }
  /** The drawn node of each person. */
  personNode: Map<string, PlacedNode>
  /** People with hidden descendants and no "+N" pill: their node carries a badge. */
  downMarked: Set<string>
  /** People with missing parents whose ghost slot is left out because its line would cross
   * another family's children bar (a sibling bar passing over them). */
  ghostless: Set<string>
  /** Descendants above, ancestors below: the classic layout with its rows mirrored. */
  newerOnTop: boolean
  options: TreeLayoutOptions
}

// ---------------------------------------------------------------------------
// Shapes: rigid groups of boxes with a per-row contour.

interface Box {
  key: string
  row: number
  x: number
  w: number
}

class Shape {
  boxes: Box[] = []
  private index = new Map<string, Box>()
  private rows: Map<number, [number, number]> | null = null

  add(box: Box) {
    this.boxes.push(box)
    this.index.set(box.key, box)
    this.rows = null
  }

  absorb(other: Shape, dx: number) {
    for (const box of other.boxes) this.add({ ...box, x: box.x + dx })
  }

  get(key: string): Box | undefined {
    return this.index.get(key)
  }

  drop(gone: (box: Box) => boolean) {
    const kept = this.boxes.filter((box) => !gone(box))
    if (kept.length === this.boxes.length) return
    this.boxes = kept
    this.index = new Map(kept.map((box) => [box.key, box]))
    this.rows = null
  }

  contour(): Map<number, [number, number]> {
    if (!this.rows) {
      const rows = new Map<number, [number, number]>()
      for (const box of this.boxes) {
        const span = rows.get(box.row)
        if (!span) rows.set(box.row, [box.x, box.x + box.w])
        else {
          span[0] = Math.min(span[0], box.x)
          span[1] = Math.max(span[1], box.x + box.w)
        }
      }
      this.rows = rows
    }
    return this.rows
  }
}

/** The smallest offset that puts `right` to the right of `left` with `gap` in every shared row. */
function offsetRightOf(left: Shape, right: Shape, gap: number): number | null {
  const a = left.contour()
  let best: number | null = null
  for (const [row, [l]] of right.contour()) {
    const span = a.get(row)
    if (!span) continue
    const need = span[1] + gap - l
    best = best === null ? need : Math.max(best, need)
  }
  return best
}

/** Positions that keep the order and the gaps and stay as close as possible to `desired`
 * (least squares), then inside the optional per-shape bounds. */
function placeInOrder(
  shapes: Shape[],
  desired: number[],
  gap: number,
  bounds: { lo?: number; hi?: number }[] = [],
): number[] {
  const separation: number[] = []
  const acc = new Shape()
  let previous = 0
  shapes.forEach((shape, i) => {
    if (i === 0) {
      acc.absorb(shape, 0)
      return
    }
    const need = offsetRightOf(acc, shape, gap)
    const position = Math.max(need ?? previous, previous)
    separation.push(position - previous)
    acc.absorb(shape, position)
    previous = position
  })
  // u_i = t_i - S_i must be non-decreasing: pool adjacent violators.
  const prefix: number[] = [0]
  for (const s of separation) prefix.push(prefix[prefix.length - 1]! + s)
  const pools: { sum: number; count: number }[] = []
  desired.forEach((d, i) => {
    pools.push({ sum: d - prefix[i]!, count: 1 })
    while (pools.length > 1) {
      const last = pools[pools.length - 1]!
      const before = pools[pools.length - 2]!
      if (before.sum / before.count <= last.sum / last.count) break
      before.sum += last.sum
      before.count += last.count
      pools.pop()
    }
  })
  const u: number[] = []
  for (const pool of pools) {
    for (let k = 0; k < pool.count; k++) u.push(pool.sum / pool.count)
  }
  // The bounds, as bounds on u: every shape after a bounded one is pushed at least as far, every
  // one before it at most as far. Where they cannot all hold, the lower one wins.
  const n = u.length
  const lower: number[] = []
  const upper: number[] = new Array<number>(n)
  for (let i = 0; i < n; i++) {
    const lo = (bounds[i]?.lo ?? Number.NEGATIVE_INFINITY) - prefix[i]!
    lower.push(Math.max(lo, i ? lower[i - 1]! : Number.NEGATIVE_INFINITY))
  }
  for (let i = n - 1; i >= 0; i--) {
    const hi = (bounds[i]?.hi ?? Number.POSITIVE_INFINITY) - prefix[i]!
    upper[i] = Math.min(hi, i < n - 1 ? upper[i + 1]! : Number.POSITIVE_INFINITY)
  }
  const result: number[] = []
  let floor = Number.NEGATIVE_INFINITY
  for (let i = 0; i < n; i++) {
    floor = Math.max(Math.min(u[i]!, upper[i]!), lower[i]!, floor)
    result.push(floor + prefix[i]!)
  }
  return result
}

/** Left-packed sequence of shapes. */
function packRow(shapes: Shape[], gap: number): { shape: Shape; offsets: number[] } {
  const shape = new Shape()
  const offsets: number[] = []
  let previous = 0
  shapes.forEach((part, i) => {
    const need = i === 0 ? 0 : offsetRightOf(shape, part, gap)
    const position = i === 0 ? 0 : Math.max(need ?? previous, previous)
    shape.absorb(part, position)
    offsets.push(position)
    previous = position
  })
  return { shape, offsets }
}

// ---------------------------------------------------------------------------

interface NodeMeta {
  kind: NodeKind
  personId: string | null
  w: number
  familyId?: string | null
  missing?: number
  slot?: 'father' | 'mother' | 'parent'
  hidden?: number
}

interface Join {
  familyId: string
  left: string | null
  right: string | null
}

interface Chain {
  row: number
  slots: string[]
  joins: Join[]
}

interface FamilyDraw {
  familyId: string
  /** Box keys of the drawn partners (or the ghost), left to right. */
  parents: string[]
  children: string[]
  dashed: string[]
  /** Children drawn beside their partners elsewhere, reached by a plain line. */
  linked: string[]
}

type Side = 'left' | 'right' | 'both'

type UpSpec = { family: TreeInputFamily | null; dashed: boolean }

type Dir = 'left' | 'right'

/** A brother or sister with their block and descendants, hanging from `join`'s family. */
type Unit = { shape: Shape; key: string; join: Join }

interface Siblings {
  before: Unit[]
  after: Unit[]
  /** Children of the couple's other families, left and right of the main one. */
  outerLeft: Unit[]
  outerRight: Unit[]
}

/** A person with parents to draw above. */
interface Entry {
  key: string
  id: string
  specs: UpSpec[]
  /** The slot in its chain. */
  at: number
}

interface Job extends Entry {
  /** Where the person's brothers and sisters go. */
  side: Side
  /** The side passed to the parents' couple (which partner stands outside). */
  frameSide: Side
  /** Runs reaching below their row, placed out past everything on their side. */
  deep: { side: Dir; units: Unit[] }[]
  /** The parents' couples, per family. */
  ups: Map<string, Chain>
}

/** A couple (or a ghost slot) to place above its children's run. */
interface Frame {
  unit: Shape
  chain: Chain
  familyId: string
  side: Side
  /** The couple's members with parents of their own: the next level. */
  next: Job[]
  /** The person the frame was drawn for. */
  anchor: string
  /** An adoptive or foster couple (or a ghost beside one): outside the primary one. */
  secondary: boolean
}

/** The first year in a date text; no year sorts last ("earlier marriage first"). */
export const yearOf = (text: string | null): number => {
  const match = text?.match(/\d{3,4}/)
  return match ? Number(match[0]) : Number.POSITIVE_INFINITY
}

/** "12 Oct 1947" → "1947", "abt. Oct 1890" → "abt. 1890"; qualifiers and ranges stay. */
function shortDate(display: string): string {
  return display.replace(/(?:\b\d{1,2} )?\b[A-Z][a-z]{2} (\d{3,4})\b/g, '$1')
}

export function marriageText(family: Pick<TreeInputFamily, 'marriage' | 'divorce'>): string {
  const married = family.marriage ? shortDate(family.marriage) : ''
  const divorced = family.divorce ? shortDate(family.divorce) : ''
  if (married && divorced) return `${married} ÷ ${divorced}`
  if (divorced) return `÷ ${divorced}`
  return married
}

/** A couple drawn with the double line: married (or of unknown kind with a marriage date)
 * and not ended. An ended marriage keeps its dashed line; partners' line is single. */
function marriedLine(family: Pick<TreeInputFamily, 'kind' | 'marriage' | 'ended'>): boolean {
  if (family.ended) return false
  return family.kind === 'married' || (family.kind !== 'partners' && !!family.marriage)
}

/** How a child hangs from a family: `birth` when a partner there is their parent by birth or
 * of unknown relation (one drop line), `adopted` when none is but one adopted or fosters
 * them (a double line), `other` for any other word (a non-blood line). */
function childLine(
  family: Pick<TreeInputFamily, 'partner1_id' | 'partner2_id'>,
  child: Pick<TreeInputFamily['children'][number], 'relation1' | 'relation2'>,
): 'birth' | 'adopted' | 'other' {
  const relations = (
    [
      [family.partner1_id, child.relation1],
      [family.partner2_id, child.relation2],
    ] as const
  )
    .filter(([id]) => id)
    .map(([, relation]) => relation)
  // A family with no partner known: whatever either relation says.
  if (!relations.length) relations.push(child.relation1, child.relation2)
  if (relations.some((r) => r === 'birth' || r === 'unknown')) return 'birth'
  if (relations.some((r) => r === 'adopted' || r === 'foster')) return 'adopted'
  return 'other'
}

class Layout {
  private readonly people = new Map<string, TreeInputPerson>()
  private readonly families = new Map<string, TreeInputFamily>()
  private readonly familyIndex = new Map<string, number>()
  private readonly partnerFamilies = new Map<string, TreeInputFamily[]>()
  private readonly childFamilies = new Map<string, TreeInputFamily[]>()
  private readonly primary = new Map<string, string>()
  private readonly missing = new Map<string, TreeInput['missing_parents'][number]>()
  private readonly moreDown = new Map<string, number>()

  private readonly drawn = new Map<string, string>()
  private readonly owned = new Set<string>()
  readonly meta = new Map<string, NodeMeta>()
  readonly draws = new Map<string, FamilyDraw>()
  readonly line = new Map<string, 'up' | 'down' | 'side'>()
  readonly pilled = new Set<string>()
  readonly ghostless = new Set<string>()
  private readonly upCache = new Map<string, Chain>()
  private readonly births = new Map<string, TreeInputFamily['children']>()
  private readonly reaches = new Map<Chain, Shape>()
  /** The focus and its ancestors. */
  private pedigree = new Set<string>()
  /** The pedigree and everyone descending from it. */
  private readonly blood = new Set<string>()
  /** The focus's blood relatives: its birth ancestors and everyone descending from them by
   * birth (a link of unknown relation counts as birth: only adoptive and foster links say
   * otherwise). Lines between them are drawn as usual, the others quieter. */
  readonly kin = new Set<string>()
  /** Growing a family that hangs on someone drawn elsewhere: a child already drawn gets a
   * line to its own card instead of a reference. */
  private linking = false
  private seq = 0

  readonly tree: TreeInput
  readonly o: TreeLayoutOptions

  /** People whose ghost slot is not drawn. */
  private readonly unghosted: Set<string>
  /** Families drawn from a ghost slot, with the people the ghosts stand for (`finish`). */
  readonly ghostFamilies = new Map<string, string[]>()

  constructor(tree: TreeInput, o: TreeLayoutOptions, unghosted = new Set<string>()) {
    this.tree = tree
    this.o = o
    this.unghosted = unghosted
    for (const id of unghosted) this.ghostless.add(id)
    for (const person of tree.people) this.people.set(person.id, person)
    tree.families.forEach((family, index) => {
      this.families.set(family.id, family)
      this.familyIndex.set(family.id, index)
      for (const partner of [family.partner1_id, family.partner2_id]) {
        if (partner && this.people.has(partner)) push(this.partnerFamilies, partner, family)
      }
      for (const child of family.children) {
        if (this.people.has(child.person_id)) push(this.childFamilies, child.person_id, family)
      }
    })
    for (const list of this.partnerFamilies.values()) list.sort((a, b) => this.familyOrder(a, b))
    for (const [childId, list] of this.childFamilies) {
      const rank = (family: TreeInputFamily) => {
        const link = family.children.find((child) => child.person_id === childId)!
        const births = [link.relation1, link.relation2].filter((r) => r === 'birth').length
        return -births
      }
      const best = [...list].sort((a, b) => rank(a) - rank(b) || this.familyOrder(a, b))[0]!
      this.primary.set(childId, best.id)
    }
    for (const entry of tree.missing_parents) this.missing.set(entry.person_id, entry)
    for (const entry of tree.more_down) this.moreDown.set(entry.person_id, entry.hidden)
    if (tree.focus_id && this.people.has(tree.focus_id)) {
      this.pedigree = this.ancestorsOf(tree.focus_id)
      const queue = [...this.pedigree]
      for (const id of queue) {
        if (this.blood.has(id)) continue
        this.blood.add(id)
        for (const family of this.partnerFamilies.get(id) ?? []) {
          for (const child of family.children) {
            if (this.people.has(child.person_id)) queue.push(child.person_id)
          }
        }
      }
      // Up by birth from the focus, then down by birth from each of them.
      const ancestors = new Set<string>()
      const up = [tree.focus_id]
      for (const id of up) {
        if (ancestors.has(id)) continue
        ancestors.add(id)
        for (const family of this.childFamilies.get(id) ?? []) {
          const link = family.children.find((child) => child.person_id === id)!
          up.push(...this.birthParentsOf(family, link))
        }
      }
      const down = [...ancestors]
      for (const id of down) {
        if (this.kin.has(id)) continue
        this.kin.add(id)
        for (const family of this.partnerFamilies.get(id) ?? []) {
          for (const child of family.children) {
            if (this.people.has(child.person_id) && this.birthParentsOf(family, child).includes(id))
              down.push(child.person_id)
          }
        }
      }
    }
  }

  /** The partners of `family` who are `child`'s parents by birth, or of an unknown relation. */
  birthParentsOf(family: TreeInputFamily, child: TreeInputFamily['children'][number]): string[] {
    return (
      [
        [family.partner1_id, child.relation1],
        [family.partner2_id, child.relation2],
      ] as const
    )
      .filter(
        ([partner, relation]) =>
          partner && this.people.has(partner) && (relation === 'birth' || relation === 'unknown'),
      )
      .map(([partner]) => partner!)
  }

  /** `id` and everyone above them through any parent link. */
  private ancestorsOf(id: string): Set<string> {
    const found = new Set<string>()
    const queue = [id]
    for (const next of queue) {
      if (found.has(next)) continue
      found.add(next)
      for (const family of this.childFamilies.get(next) ?? []) {
        for (const partner of [family.partner1_id, family.partner2_id]) {
          if (partner && this.people.has(partner)) queue.push(partner)
        }
      }
    }
    return found
  }

  /** A family's children in birth order: the dated ones by birth date, in the places the
   * dated children hold; undated ones stay where the family lists them. */
  private birthOrder(family: TreeInputFamily): TreeInputFamily['children'] {
    let ordered = this.births.get(family.id)
    if (!ordered) {
      const listed = [...family.children].sort((a, b) => a.position - b.position)
      const born = (child: (typeof listed)[number]) =>
        this.people.get(child.person_id)?.birth?.date?.sort_key ?? null
      const dated = listed
        .filter((child) => born(child) !== null)
        .sort((a, b) => born(a)! - born(b)! || a.position - b.position)
      let next = 0
      ordered = listed.map((child) => (born(child) === null ? child : dated[next++]!))
      this.births.set(family.id, ordered)
    }
    return ordered
  }

  private familyOrder(a: TreeInputFamily, b: TreeInputFamily): number {
    return (
      yearOf(a.marriage) - yearOf(b.marriage) ||
      this.familyIndex.get(a.id)! - this.familyIndex.get(b.id)!
    )
  }

  private gen(id: string): number {
    return this.people.get(id)!.generation
  }

  // -- claims ----------------------------------------------------------------

  /** The person's node if it is free and belongs in this row, else a reference node. A
   * relative reached as someone's partner beside the focus's line (a cousin married to a
   * cousin of the other side) is drawn among their own brothers and sisters: a reference here. */
  private claim(
    id: string,
    row: number,
    line: 'up' | 'down' | 'side',
    partner = false,
  ): { key: string; real: boolean } {
    const home =
      partner &&
      line === 'side' &&
      this.blood.has(id) &&
      !this.pedigree.has(id) &&
      this.primary.has(id)
    if (!this.drawn.has(id) && this.gen(id) === row && !home) {
      const key = `p:${id}`
      this.drawn.set(id, key)
      this.meta.set(key, { kind: 'person', personId: id, w: this.o.nodeW })
      this.line.set(id, line)
      return { key, real: true }
    }
    return { key: this.ref(id), real: false }
  }

  private ref(id: string): string {
    const key = `r:${this.seq++}:${id}`
    this.meta.set(key, { kind: 'ref', personId: id, w: this.o.refW })
    return key
  }

  private ghost(
    personId: string,
    familyId: string | null,
    missing: number,
    slot?: NodeMeta['slot'],
  ): string {
    const key = `g:${this.seq++}:${personId}`
    // A little narrower than a node, so two ghosts above a couple sit straight above it.
    const w = this.o.nodeW - (this.o.unitGap - this.o.gapX)
    this.meta.set(key, { kind: 'ghost', personId, w, familyId, missing, slot })
    return key
  }

  private draw(familyId: string, parents: string[]): FamilyDraw {
    let draw = this.draws.get(familyId)
    if (!draw) {
      draw = { familyId, parents, children: [], dashed: [], linked: [] }
      this.draws.set(familyId, draw)
    }
    return draw
  }

  private freeCouples(id: string, except?: string): TreeInputFamily[] {
    return (this.partnerFamilies.get(id) ?? []).filter(
      (family) => family.id !== except && !this.owned.has(family.id),
    )
  }

  private other(family: TreeInputFamily, id: string): string | null {
    const other = family.partner1_id === id ? family.partner2_id : family.partner1_id
    return other && this.people.has(other) ? other : null
  }

  // -- chains ----------------------------------------------------------------

  /** A person with their partners: one partner beside them in slot order, two in date order
   * (first left), a third and later ones as reference units on the right. */
  private downChain(id: string, key: string, row: number, line: 'up' | 'down' | 'side'): Chain {
    const chain: Chain = { row, slots: [key], joins: [] }
    const families = this.freeCouples(id)
    for (const family of families) this.owned.add(family.id)
    const couples = families.filter((family) => this.other(family, id))
    for (const family of families.filter((f) => !this.other(f, id))) {
      chain.joins.push({ familyId: family.id, left: key, right: null })
      this.draw(family.id, [key])
    }
    couples.forEach((family, i) => {
      const partner = this.other(family, id)!
      const claimed = this.claim(partner, row, line === 'down' ? 'down' : 'side', true)
      const leftOfMe = couples.length === 1 ? family.partner2_id === id : i === 0
      if (i < 2 && leftOfMe) {
        chain.slots.unshift(claimed.key)
        chain.joins.push({ familyId: family.id, left: claimed.key, right: key })
        this.draw(family.id, [claimed.key, key])
        if (claimed.real) this.extend(chain, partner, claimed.key, 'left', line)
      } else if (i < 2) {
        chain.slots.push(claimed.key)
        chain.joins.push({ familyId: family.id, left: key, right: claimed.key })
        this.draw(family.id, [key, claimed.key])
        if (claimed.real) this.extend(chain, partner, claimed.key, 'right', line)
      } else {
        const me = this.ref(id)
        chain.slots.push(me, claimed.key)
        chain.joins.push({ familyId: family.id, left: me, right: claimed.key })
        this.draw(family.id, [me, claimed.key])
        if (claimed.real) this.extend(chain, partner, claimed.key, 'right', line)
      }
    })
    return chain
  }

  /** A chain end's other families continue the chain outward. */
  private extend(
    chain: Chain,
    id: string,
    key: string,
    side: 'left' | 'right',
    line: 'up' | 'down' | 'side',
  ) {
    const families = this.freeCouples(id)
    for (const family of families) this.owned.add(family.id)
    for (const family of families.filter((f) => !this.other(f, id))) {
      chain.joins.push({ familyId: family.id, left: key, right: null })
      this.draw(family.id, [key])
    }
    const couples = families.filter((family) => this.other(family, id))
    const partnerLine = line === 'down' ? 'down' : 'side'
    couples.forEach((family, i) => {
      const partner = this.other(family, id)!
      const claimed = this.claim(partner, chain.row, partnerLine, true)
      const anchor = i === 0 ? key : this.ref(id)
      if (side === 'left') {
        if (i > 0) chain.slots.unshift(anchor)
        chain.slots.unshift(claimed.key)
        chain.joins.push({ familyId: family.id, left: claimed.key, right: anchor })
        this.draw(family.id, [claimed.key, anchor])
      } else {
        if (i > 0) chain.slots.push(anchor)
        chain.slots.push(claimed.key)
        chain.joins.push({ familyId: family.id, left: anchor, right: claimed.key })
        this.draw(family.id, [anchor, claimed.key])
      }
      if (claimed.real) this.extend(chain, partner, claimed.key, side, partnerLine)
    })
  }

  /** The parents' block above `member`: partner1 left unless that would put a parent's
   * other family (with children here) on the inner side. */
  private upChain(family: TreeInputFamily, member: string, row: number, side: Side): Chain {
    this.owned.add(family.id)
    const chain: Chain = { row, slots: [], joins: [] }
    const p1 = family.partner1_id && this.people.has(family.partner1_id) ? family.partner1_id : null
    const p2 = family.partner2_id && this.people.has(family.partner2_id) ? family.partner2_id : null
    const gap = this.missing.get(member)
    const ghostHere =
      !!gap && gap.direct && gap.family_id === family.id && !this.unghosted.has(member)
    if (p1 && p2) {
      const others = (id: string) =>
        this.freeCouples(id, family.id).some((f) =>
          f.children.some((c) => this.people.has(c.person_id)),
        )
      let [left, right] = [p1, p2]
      if (
        (side === 'left' && others(p2) && !others(p1)) ||
        (side === 'right' && others(p1) && !others(p2))
      ) {
        ;[left, right] = [p2, p1]
      }
      const l = this.claim(left, row, 'up')
      const r = this.claim(right, row, 'up')
      chain.slots.push(l.key, r.key)
      chain.joins.push({ familyId: family.id, left: l.key, right: r.key })
      this.draw(family.id, [l.key, r.key])
      if (l.real) this.extend(chain, left, l.key, 'left', 'side')
      if (r.real) this.extend(chain, right, r.key, 'right', 'side')
      return chain
    }
    const only = p1 ?? p2
    if (only) {
      const claimed = this.claim(only, row, 'up')
      if (ghostHere) {
        const sex = this.slotOf(only)
        const g = this.ghost(member, family.id, 1, sex)
        // The ghost takes the missing partner's place, unless the parent's other families
        // would then land on the inner side (as a couple is mirrored).
        const others = this.freeCouples(only, family.id).some((f) =>
          f.children.some((c) => this.people.has(c.person_id)),
        )
        const ghostLeft = others && side !== 'both' ? side === 'right' : !!p2
        if (ghostLeft) {
          chain.slots.push(g, claimed.key)
          chain.joins.push({ familyId: family.id, left: g, right: claimed.key })
          this.draw(family.id, [g, claimed.key])
          if (claimed.real) this.extend(chain, only, claimed.key, 'right', 'side')
        } else {
          chain.slots.push(claimed.key, g)
          chain.joins.push({ familyId: family.id, left: claimed.key, right: g })
          this.draw(family.id, [claimed.key, g])
          if (claimed.real) this.extend(chain, only, claimed.key, 'left', 'side')
        }
      } else {
        chain.slots.push(claimed.key)
        chain.joins.push({ familyId: family.id, left: claimed.key, right: null })
        this.draw(family.id, [claimed.key])
        if (claimed.real)
          this.extend(chain, only, claimed.key, side === 'left' ? 'left' : 'right', 'side')
      }
      return chain
    }
    // Nobody known: the ghost stands for both parents, or an invisible anchor holds the bar.
    let key: string
    if (ghostHere) key = this.ghost(member, family.id, gap!.missing)
    else {
      key = `a:${this.seq++}`
      this.meta.set(key, { kind: 'pill', personId: null, w: 0 })
    }
    chain.slots.push(key)
    chain.joins.push({ familyId: family.id, left: key, right: null })
    this.draw(family.id, [key])
    return chain
  }

  /** The other parent's slot, from the known parent's sex. */
  private slotOf(knownParent: string): NodeMeta['slot'] {
    const sex = this.people.get(knownParent)?.sex
    return sex === 'male' ? 'mother' : sex === 'female' ? 'father' : 'parent'
  }

  // -- shapes ----------------------------------------------------------------

  private chainShape(chain: Chain): Shape {
    const shape = new Shape()
    const joined = new Set(
      chain.joins.filter((j) => j.left && j.right).map((j) => `${j.left}|${j.right}`),
    )
    let x = 0
    chain.slots.forEach((key, i) => {
      const w = this.meta.get(key)!.w
      shape.add({ key, row: chain.row, x, w })
      const next = chain.slots[i + 1]
      x += w + (next && joined.has(`${key}|${next}`) ? this.o.gapX : this.o.unitGap)
    })
    return shape
  }

  private stemX(shape: Shape, join: Join): number {
    const left = join.left ? shape.get(join.left) : undefined
    const right = join.right ? shape.get(join.right) : undefined
    if (left && right) return (left.x + left.w + right.x) / 2
    const only = (left ?? right)!
    return only.x + only.w / 2
  }

  private centreOf(shape: Shape, key: string): number {
    const box = shape.get(key)!
    return box.x + box.w / 2
  }

  /** One child under `family` in `row`: its own block and descendants, a reference, or
   * nothing when it is drawn under its primary family (a dashed link instead). */
  private childUnit(
    childId: string,
    family: TreeInputFamily,
    row: number,
    line: 'down' | 'side',
    pills = true,
  ): { shape: Shape; key: string } | null {
    const draw = this.draws.get(family.id)!
    if (this.primary.get(childId) !== family.id) {
      draw.dashed.push(childId)
      return null
    }
    if (this.linking && this.drawn.has(childId) && this.gen(childId) === row) {
      draw.linked.push(childId)
      return null
    }
    const claimed = this.claim(childId, row, line)
    draw.children.push(claimed.key)
    if (!claimed.real) {
      const shape = new Shape()
      shape.add({ key: claimed.key, row, x: 0, w: this.o.refW })
      return { shape, key: claimed.key }
    }
    return {
      shape: this.downShape(this.downChain(childId, claimed.key, row, line), line, pills),
      key: claimed.key,
    }
  }

  private pill(personId: string, row: number): { shape: Shape; key: string } {
    const key = `pill:${personId}`
    this.pilled.add(personId)
    this.meta.set(key, {
      kind: 'pill',
      personId,
      w: this.o.pillW,
      hidden: this.moreDown.get(personId),
    })
    const shape = new Shape()
    shape.add({ key, row, x: 0, w: this.o.pillW })
    return { shape, key }
  }

  /** A block and its descendants: each family's children centred under its stem. Without
   * `pills` hidden descendants are left to a badge on the node (`downMarked`): a subtree
   * hanging from an ancestor's sibling is not packed against the rows below it. */
  downShape(chain: Chain, line: 'down' | 'side', pills = true): Shape {
    const shape = this.chainShape(chain)
    const groups: Shape[] = []
    const desired: number[] = []
    const stems: number[] = []
    const joins = [...chain.joins].sort((a, b) => this.stemX(shape, a) - this.stemX(shape, b))
    for (const join of joins) {
      const family = this.families.get(join.familyId)!
      const units = this.birthOrder(family)
        .map((child) => this.childUnit(child.person_id, family, chain.row + 1, line, pills))
        .filter((unit): unit is { shape: Shape; key: string } => unit !== null)
      if (!units.length && pills) {
        // One pill per couple, counting the partner with more hidden descendants.
        const partners = [join.left, join.right]
          .filter((key): key is string => !!key?.startsWith('p:'))
          .map((key) => this.meta.get(key)!.personId!)
        const hiddenOwner = partners
          .filter((id) => this.moreDown.has(id) && !this.pilled.has(id))
          .sort((a, b) => this.moreDown.get(b)! - this.moreDown.get(a)!)[0]
        if (hiddenOwner) {
          for (const id of partners) if (this.moreDown.has(id)) this.pilled.add(id)
          const pill = this.pill(hiddenOwner, chain.row + 1)
          this.draws.get(family.id)!.children.push(pill.key)
          units.push(pill)
        }
      }
      if (!units.length) continue
      const packed = packRow(
        units.map((unit) => unit.shape),
        this.o.unitGap,
      )
      const first = this.centreOf(units[0]!.shape, units[0]!.key) + packed.offsets[0]!
      const lastUnit = units[units.length - 1]!
      const last = this.centreOf(lastUnit.shape, lastUnit.key) + packed.offsets[units.length - 1]!
      groups.push(packed.shape)
      desired.push(this.stemX(shape, join) - (first + last) / 2)
      stems.push(this.stemX(shape, join))
    }
    // Hidden descendants of someone without a family in the window: a pill under them.
    for (const key of chain.slots) {
      const id = this.meta.get(key)!.personId
      if (
        !pills ||
        !id ||
        this.meta.get(key)!.kind !== 'person' ||
        !this.moreDown.has(id) ||
        this.pilled.has(id)
      )
        continue
      const pill = this.pill(id, chain.row + 1)
      this.draw(`pill:${id}`, [key]).children.push(pill.key)
      groups.push(pill.shape)
      desired.push(this.centreOf(shape, key) - this.o.pillW / 2)
      stems.push(this.centreOf(shape, key))
    }
    if (groups.length) {
      // Each family's children stay under its stem where the row allows.
      const bounds = groups.map((group, i) => {
        const [left, right] = group.contour().get(chain.row + 1)!
        return { lo: stems[i]! - right, hi: stems[i]! - left }
      })
      const positions = placeInOrder(groups, desired, this.o.unitGap, bounds)
      groups.forEach((group, k) => shape.absorb(group, positions[k]!))
    }
    return shape
  }

  // -- ancestors and their relatives ---------------------------------------------
  //
  // Above a row, level by level: every person of the row with parents in the window gets
  // their brothers and sisters as one run beside them (in birth order around a root, all on
  // their side further up), then their parents' couple centred over that run. A run that
  // reaches below its row (with partners' children, nephews, cousins) goes out past
  // everything drawn so far on its side, so a family's children are never split by another
  // family's; a run of one row stays in the couple's frame, next to its member. The father's
  // relatives stay on his side, the mother's on hers. A partner of the root whose own family
  // would land among the root's relatives gets it as a separate group further out, under a
  // reference node.

  /** The people of `chain` with parents to draw: their parents' families (the primary one
   * first, then adoptive / foster ones, drawn dashed) or a ghost slot for both parents. */
  private entries(chain: Chain, rootKey?: string): Entry[] {
    const entries: Entry[] = []
    chain.slots.forEach((key, at) => {
      const meta = this.meta.get(key)!
      if (meta.kind !== 'person' && key !== rootKey) return
      const id = meta.personId!
      // A couple claimed for this row (or nobody's yet); a pedigree loop may have claimed it a
      // generation further up, where its own member draws it.
      const families = (this.childFamilies.get(id) ?? []).filter((f) =>
        this.upCache.has(f.id)
          ? this.upCache.get(f.id)!.row === chain.row - 1
          : !this.owned.has(f.id),
      )
      const primary = families.find((f) => f.id === this.primary.get(id))
      const specs: UpSpec[] = []
      if (primary) specs.push({ family: primary, dashed: false })
      for (const f of families) if (f !== primary) specs.push({ family: f, dashed: true })
      // A ghost for both parents only above someone with no parents in the window at all.
      const gap = this.missing.get(id)
      if (gap?.direct && gap.family_id === null && !this.unghosted.has(id)) {
        specs.push({ family: null, dashed: false })
      }
      if (specs.length) entries.push({ key, id, specs, at })
    })
    return entries
  }

  /** Where each entry's relatives go. Beside the root: the root's on both sides, a partner's
   * on the partner's side. Under the root's parents: each partner's on their own side, the
   * partner at the inner end of their run. Further up: the side the line went to. */
  private sidesOf(
    chain: Chain,
    entries: Entry[],
    parent: Side,
    main: string | null,
    rootKey?: string,
  ): Side[] {
    if (rootKey !== undefined) {
      const rootAt = chain.slots.indexOf(rootKey)
      return entries.map((e) => (e.key === rootKey ? 'both' : e.at < rootAt ? 'left' : 'right'))
    }
    if (parent !== 'both') return entries.map(() => parent)
    const join = chain.joins.find((j) => j.familyId === main)
    const leftAt = join?.left ? chain.slots.indexOf(join.left) : 0
    return entries.map((e) => (e.at <= leftAt ? 'left' : 'right'))
  }

  /** The side passed to the root's parents' couple: away from the root's partners, so a
   * parent's other family does not land between them. */
  private rootFrameSide(chain: Chain, rootKey: string): Side {
    const rootAt = chain.slots.indexOf(rootKey)
    const partners = chain.slots
      .map((key, at) => ({ kind: this.meta.get(key)!.kind, at }))
      .filter((slot, at) => at !== rootAt && (slot.kind === 'person' || slot.kind === 'ref'))
    if (!partners.length) return 'both'
    // Partners on both sides: the parent with another family stands on the left, as before.
    return partners.every((p) => p.at < rootAt) ? 'right' : 'left'
  }

  /** The ancestor lines claim their people first, so a person reached again through a
   * sibling's family is the reference, not the ancestor. */
  claimLines(chain: Chain, rootKey: string) {
    const root = this.meta.get(rootKey)!.personId!
    this.claimFrom(chain, 'both', null, this.ancestorsOf(root), rootKey)
  }

  private claimFrom(
    chain: Chain,
    parent: Side,
    main: string | null,
    line: Set<string>,
    rootKey?: string,
  ) {
    const entries = this.entries(chain, rootKey)
    const sides = this.sidesOf(chain, entries, parent, main, rootKey)
    // Inner members first, so the outer ones' lines are claimed after them.
    const order = entries.map((_, i) => i)
    const left = order.filter((i) => sides[i] !== 'right').reverse()
    for (const i of [...left, ...order.filter((i) => sides[i] === 'right')]) {
      const entry = entries[i]!
      const side = sides[i]!
      const frameSide = entry.key === rootKey ? this.rootFrameSide(chain, rootKey) : side
      for (const spec of entry.specs) {
        if (!spec.family || this.owned.has(spec.family.id)) continue
        const up = this.upChain(spec.family, entry.id, chain.row - 1, frameSide)
        this.upCache.set(spec.family.id, up)
        const above: Side = spec.dashed && side === 'both' ? 'right' : side
        this.claimFrom(up, above, spec.family.id, line)
      }
    }
  }

  /** The brothers and sisters of `job` in its parents' families: the main family's before
   * and after it in birth order, and the other families of the couple (half-siblings) on
   * their side of it, each as a unit with its partners and descendants. */
  private siblings(job: Job, family: TreeInputFamily, up: Chain, top: boolean): Siblings {
    const row = up.row + 1
    const frame = this.chainShape(up)
    const joins = [...up.joins].sort((a, b) => this.stemX(frame, a) - this.stemX(frame, b))
    const mainAt = joins.findIndex((j) => j.familyId === family.id)
    const found: Siblings = { before: [], after: [], outerLeft: [], outerRight: [] }
    joins.forEach((join, j) => {
      const fam = this.families.get(join.familyId)
      if (!fam) return
      const kids = this.birthOrder(fam)
      const via = fam === family ? kids.findIndex((c) => c.person_id === job.id) : -1
      kids.forEach((child, k) => {
        if (fam === family && child.person_id === job.id) return
        const unit = this.childUnit(child.person_id, fam, row, 'side', top)
        if (!unit) return
        const list =
          j < mainAt
            ? found.outerLeft
            : j > mainAt
              ? found.outerRight
              : k < via
                ? found.before
                : found.after
        list.push({ ...unit, join })
      })
    })
    return found
  }

  private spread(found: Siblings, side: Side): { left: Unit[]; right: Unit[] } {
    if (side === 'both') {
      return {
        left: [...found.outerLeft, ...found.before],
        right: [...found.after, ...found.outerRight],
      }
    }
    const own = [...found.before, ...found.after]
    if (side === 'left')
      return { left: [...found.outerLeft, ...found.outerRight, ...own], right: [] }
    return { left: [], right: [...own, ...found.outerLeft, ...found.outerRight] }
  }

  /** The job's parents' couples (taken over from `claimLines`) and its brothers and sisters,
   * still unplaced. */
  private runOf(job: Job, top: boolean): { main: Siblings | null; dashed: Unit[][] } {
    let main: Siblings | null = null
    const dashed: Unit[][] = []
    for (const spec of job.specs) {
      const family = spec.family
      if (!family) continue
      const row = this.gen(job.id) - 1
      let up = this.upCache.get(family.id)
      if (up && up.row === row) this.upCache.delete(family.id)
      else if (up) up = undefined
      else if (!this.owned.has(family.id)) up = this.upChain(family, job.id, row, job.frameSide)
      // Another frame drew this family already (a parent's second marriage).
      if (!up) continue
      job.ups.set(family.id, up)
      const found = this.siblings(job, family, up, top)
      if (spec.dashed) {
        const all = [...found.outerLeft, ...found.before, ...found.after, ...found.outerRight]
        if (all.length) dashed.push(all)
      } else main = found
    }
    return { main, dashed }
  }

  /** Units packed side by side, then out past everything `into` holds on `side`. */
  private packBeyond(into: Shape, units: Unit[], side: Dir) {
    if (!units.length) return
    const packed = packRow(
      units.map((unit) => unit.shape),
      this.o.unitGap,
    )
    const at =
      side === 'left'
        ? -(offsetRightOf(packed.shape, into, this.o.unitGap) ?? 0)
        : (offsetRightOf(into, packed.shape, this.o.unitGap) ?? 0)
    into.absorb(packed.shape, at)
  }

  /** Whether a partner of the root can have their family right above them: nothing of the
   * root's own relatives goes to that side. */
  private clear(root: Job, run: { left: Unit[]; right: Unit[] }, side: Dir) {
    if (run[side].length) return false
    if (side === 'right' && root.specs.some((s) => s.dashed)) return false
    const spec = root.specs.find((s) => s.family && !s.dashed)
    const up = spec?.family ? root.ups.get(spec.family.id) : undefined
    if (!up) return true
    const entries = this.entries(up)
    const sides = this.sidesOf(up, entries, 'both', spec!.family!.id)
    return entries.every(
      (e, i) => (sides[i] !== side && sides[i] !== 'both') || !this.collateral(e.id),
    )
  }

  /** Whether `id` or anyone above them has brothers or sisters (or half-siblings) here with
   * children of their own: runs reaching below their row, which go out past everything on
   * their side. (One-row runs stay in their couple's frame.) */
  private collateral(id: string, seen = new Set<string>()): boolean {
    if (seen.has(id)) return false
    seen.add(id)
    const parenting = (other: string) =>
      other !== id &&
      this.people.has(other) &&
      (this.partnerFamilies.get(other) ?? []).some((f) =>
        f.children.some((c) => this.people.has(c.person_id)),
      )
    for (const family of this.childFamilies.get(id) ?? []) {
      if (family.children.some((c) => parenting(c.person_id))) return true
      for (const parent of [family.partner1_id, family.partner2_id]) {
        if (!parent || !this.people.has(parent)) continue
        const others = (this.partnerFamilies.get(parent) ?? []).filter((f) => f !== family)
        if (others.some((f) => f.children.some((c) => parenting(c.person_id)))) return true
        if (this.collateral(parent, seen)) return true
      }
    }
    return false
  }

  /** The relatives above `chain`'s root (the focus, an orphan, a partner's reference) and of
   * its partners, grown into `shape`. */
  ascend(shape: Shape, chain: Chain, rootKey: string, top: boolean) {
    const line = this.ancestorsOf(this.meta.get(rootKey)!.personId!)
    const entries = this.entries(chain, rootKey)
    const sides = this.sidesOf(chain, entries, 'both', null, rootKey)
    const deferred: { id: string; side: Dir }[] = []
    const jobs: Job[] = []
    const job = (entry: Entry, side: Side, frameSide = side): Job => ({
      ...entry,
      side,
      frameSide,
      deep: [],
      ups: new Map(),
    })
    // The root's brothers and sisters beside it, in birth order.
    const rootEntry = entries.find((e) => e.key === rootKey)
    let rootRun = { left: [] as Unit[], right: [] as Unit[] }
    const root = rootEntry ? job(rootEntry, 'both', this.rootFrameSide(chain, rootKey)) : null
    if (root) {
      jobs.push(root)
      const { main, dashed } = this.runOf(root, top)
      if (main) rootRun = this.spread(main, 'both')
      this.packBeyond(shape, rootRun.left, 'left')
      this.packBeyond(shape, rootRun.right, 'right')
      for (const units of dashed) this.packBeyond(shape, units, 'right')
    }
    entries.forEach((entry, i) => {
      if (entry === rootEntry) return
      const side = sides[i] as Dir
      const real = entry.specs.some((s) => s.family)
      if (root && !this.clear(root, rootRun, side)) {
        // A ghost slot there would stand among the root's relatives: left out.
        if (real) deferred.push({ id: entry.id, side })
        else this.ghostless.add(entry.id)
        return
      }
      const partner = job(entry, side)
      jobs.push(partner)
      const { main, dashed } = this.runOf(partner, top)
      if (main) this.packBeyond(shape, this.spread(main, side)[side], side)
      for (const units of dashed) this.packBeyond(shape, units, side)
    })

    let level = jobs
    while (level.length) {
      const frames = level.flatMap((j) => this.frames(j, line, deferred))
      const later = this.placeFrames(shape, frames)
      // Nearest couples' members first (each frame lists its own in order), so an inner
      // member's run goes round its partner's.
      const next: Job[] = []
      const byNearest = [
        ...frames.filter((f) => f.side === 'both'),
        ...frames.filter((f) => f.side === 'left').reverse(),
        ...frames.filter((f) => f.side === 'right'),
      ]
      for (const frame of byNearest) next.push(...frame.next)
      for (const j of next)
        for (const group of j.deep) this.packBeyond(shape, group.units, group.side)
      this.placeAside(shape, later)
      level = next
    }

    // Partners' families that would have split the root's relatives, further out on their side,
    // grown on a placeholder of no width where the partner stands among their brothers and
    // sisters; the family's line goes to the partner's own card.
    for (const { id, side } of deferred) {
      const ref = this.ref(id)
      this.meta.get(ref)!.w = 0
      const row = this.gen(id)
      const cluster = new Shape()
      cluster.add({ key: ref, row, x: 0, w: 0 })
      const refChain: Chain = { row, slots: [ref], joins: [] }
      if (!this.entries(refChain, ref).some((e) => e.specs.some((s) => s.family))) {
        this.meta.delete(ref)
        continue
      }
      this.ascend(cluster, refChain, ref, false)
      for (const draw of this.draws.values()) {
        const at = draw.children.indexOf(ref)
        if (at < 0) continue
        draw.children.splice(at, 1)
        draw.linked.push(id)
      }
      cluster.drop((box) => box.key === ref)
      this.meta.delete(ref)
      const at =
        side === 'left'
          ? -(offsetRightOf(cluster, shape, this.o.unitGap) ?? 0)
          : (offsetRightOf(shape, cluster, this.o.unitGap) ?? 0)
      shape.absorb(cluster, at)
    }
  }

  /** The couples above `up`, all the way up, as they would stand over their members (in
   * `up`'s own coordinates): the room a frame keeps free above it for its ancestors. */
  private reach(up: Chain): Shape {
    let found = this.reaches.get(up)
    if (found) return found
    found = new Shape()
    this.reaches.set(up, found)
    const base = this.chainShape(up)
    const groups: { shape: Shape; desired: number }[] = []
    const counted = new Set<string>()
    const ghostW = this.o.nodeW - (this.o.unitGap - this.o.gapX)
    for (const entry of this.entries(up)) {
      const centre = this.centreOf(base, entry.key)
      for (const spec of entry.specs) {
        const shape = new Shape()
        if (!spec.family) {
          shape.add({ key: 'g', row: up.row - 1, x: 0, w: ghostW })
          groups.push({ shape, desired: centre - ghostW / 2 })
          continue
        }
        const chain = this.upCache.get(spec.family.id)
        if (!chain || chain.row !== up.row - 1 || counted.has(spec.family.id)) continue
        counted.add(spec.family.id)
        const frame = this.chainShape(chain)
        shape.absorb(frame, 0)
        shape.absorb(this.reach(chain), 0)
        const main = chain.joins.find((j) => j.familyId === spec.family!.id)
        groups.push({ shape, desired: centre - (main ? this.stemX(frame, main) : 0) })
      }
    }
    groups.sort((a, b) => a.desired - b.desired)
    const positions = placeInOrder(
      groups.map((g) => g.shape),
      groups.map((g) => g.desired),
      this.o.unitGap,
    )
    groups.forEach((g, k) => found!.absorb(g.shape, positions[k]!))
    return found
  }

  /** The couples above `job` (its parents' frame, adoptive or foster parents' frames, or a
   * ghost slot), each with its members' one-row runs beside them; the members are the next
   * level's jobs. */
  private frames(job: Job, line: Set<string>, deferred: { id: string; side: Dir }[]): Frame[] {
    const frames: Frame[] = []
    const row = this.gen(job.id) - 1
    for (const spec of job.specs) {
      const side: Side = spec.dashed && job.side === 'both' ? 'right' : job.side
      if (!spec.family) {
        const g = this.ghost(job.id, null, this.missing.get(job.id)!.missing)
        const familyId = `ghost:${job.id}`
        const ghostChain: Chain = { row, slots: [g], joins: [{ familyId, left: g, right: null }] }
        this.draw(familyId, [g]).children.push(job.key)
        frames.push({
          unit: this.chainShape(ghostChain),
          chain: ghostChain,
          familyId,
          side,
          next: [],
          anchor: job.key,
          secondary: job.specs.some((other) => other.family && !other.dashed),
        })
        continue
      }
      const up = job.ups.get(spec.family.id)
      if (!up) continue
      const draw = this.draws.get(spec.family.id)!
      if (spec.dashed) draw.dashed.push(job.id)
      else draw.children.push(job.key)
      const unit = this.chainShape(up)
      const reach = this.reach(up)
      const entries = this.entries(up)
      const sides = this.sidesOf(up, entries, side, spec.family.id)
      const next: Job[] = []
      // The couple's own partners first (their runs stand next to them), outer one first;
      // then the partners' other partners, outermost first.
      const main = up.joins.find((j) => j.familyId === spec.family!.id)!
      const mainAt = [main.left, main.right].map((key) => (key ? up.slots.indexOf(key) : -1))
      const middle = (Math.min(...mainAt.filter((a) => a >= 0)) + Math.max(...mainAt)) / 2
      const outer = (at: number) =>
        side === 'left' ? at : side === 'right' ? -at : -Math.abs(at - middle)
      const order = entries
        .map((entry, i) => ({ entry, i, own: mainAt.includes(entry.at) }))
        .sort(
          (a, b) =>
            Number(b.own) - Number(a.own) ||
            (a.own
              ? outer(a.entry.at) - outer(b.entry.at)
              : Math.abs(b.entry.at - middle) - Math.abs(a.entry.at - middle)),
        )
      for (const { entry, i } of order) {
        const memberSide = sides[i]!
        if (!line.has(entry.id) && entry.specs.some((s) => s.family)) {
          deferred.push({ id: entry.id, side: memberSide === 'left' ? 'left' : 'right' })
          continue
        }
        const member: Job = {
          ...entry,
          side: memberSide,
          frameSide: memberSide,
          deep: [],
          ups: new Map(),
        }
        next.push(member)
        const { main: found, dashed } = this.runOf(member, false)
        const outward: Dir = memberSide === 'left' ? 'left' : 'right'
        // Adoptive and foster siblings further out than the member's own.
        const later = () => {
          for (const units of dashed) member.deep.push({ side: outward, units })
        }
        if (!found) {
          later()
          continue
        }
        const all = [...found.outerLeft, ...found.before, ...found.after, ...found.outerRight]
        const flat = all.every((u) => u.shape.contour().size === 1)
        const natural: Side =
          memberSide === 'both'
            ? 'both'
            : entry.at === 0
              ? 'left'
              : entry.at === up.slots.length - 1
                ? 'right'
                : memberSide
        const run = this.spread(found, flat ? natural : memberSide)
        for (const groupSide of ['left', 'right'] as const) {
          if (!run[groupSide].length) continue
          if (flat) this.packBeyond(unit, run[groupSide], groupSide)
          else member.deep.push({ side: groupSide, units: run[groupSide] })
        }
        later()
      }
      // Room for the couples above, kept free (nobody sees it) until they take it.
      for (const box of reach.boxes) unit.add({ ...box, key: `y:${this.seq++}` })
      frames.push({
        unit,
        chain: up,
        familyId: spec.family.id,
        side,
        next,
        anchor: job.key,
        secondary: spec.dashed,
      })
    }
    return frames
  }

  /** One level's couples in their row: centred over their children's runs where the row
   * allows, the father's side before the mother's, in the order of their runs. */
  private placeFrames(shape: Shape, frames: Frame[]): Frame[] {
    // The room kept for this level's couples: they take it now.
    shape.drop((box) => box.key.startsWith('y:'))
    if (!frames.length) return []
    const rank = { left: 0, both: 1, right: 2 } as const
    const planned = frames.map((frame) => {
      const draw = this.draws.get(frame.familyId)!
      let boxes = draw.children.map((key) => shape.get(key)).filter((box): box is Box => !!box)
      if (!boxes.length) boxes = [shape.get(frame.anchor)!]
      const xs = boxes.map((box) => box.x + box.w / 2)
      const main = frame.chain.joins.find((j) => j.familyId === frame.familyId)!
      const stem = this.stemX(frame.unit, main)
      const middle = (Math.min(...xs) + Math.max(...xs)) / 2
      const left = Math.min(...boxes.map((b) => b.x))
      const right = Math.max(...boxes.map((b) => b.x + b.w))
      // The stem may be pressed aside, but never over anyone else in the children's row:
      // only as far as the run's own partners and the gaps beside it reach.
      const row = shape.boxes
        .filter((b) => b.row === frame.chain.row + 1 && !/^[xy]:/.test(b.key))
        .sort((a, b) => a.x - b.x)
      let [from, to] = [left, right]
      for (const b of row) if (b.x >= to && b.x - to <= this.o.gapX + 0.5) to = b.x + b.w
      for (const b of [...row].reverse()) {
        if (b.x + b.w <= from && from - (b.x + b.w) <= this.o.gapX + 0.5) from = b.x
      }
      const lo = Math.max(...row.filter((b) => b.x + b.w <= from).map((b) => b.x + b.w), -Infinity)
      const hi = Math.min(...row.filter((b) => b.x >= to).map((b) => b.x), Infinity)
      return { frame, stem, middle, left, right, lo, hi }
    })
    planned.sort((a, b) => rank[a.frame.side] - rank[b.frame.side] || a.middle - b.middle)
    const primary = planned.filter((p) => !p.frame.secondary)
    const positions = placeInOrder(
      primary.map((p) => p.frame.unit),
      primary.map((p) => p.middle - p.stem),
      this.o.unitGap,
      primary.map((p) => ({ lo: p.lo - p.stem, hi: p.hi - p.stem })),
    )
    const placed = new Map(primary.map((p, k) => [p, positions[k]!]))
    // Adoptive and foster couples outside the primary ones, on their member's side; a
    // ghost slot beside them waits until the runs of its row are in place.
    const later: Frame[] = []
    for (const p of planned.filter((p) => p.frame.secondary)) {
      if (!p.frame.next.length && p.frame.familyId.startsWith('ghost:')) {
        later.push(p.frame)
        continue
      }
      const row = new Shape()
      for (const [q, x] of placed) row.absorb(q.frame.unit, x)
      placed.set(p, this.aside(shape, row, p.frame, p.middle - p.stem))
    }
    planned.forEach((p) => {
      if (!placed.has(p)) return
      const at = placed.get(p)!
      shape.absorb(p.frame.unit, at)
      // Nothing else may come between a couple pressed aside and its children's run.
      const stem = at + p.stem
      const row = p.frame.chain.row + 1
      const [from, to] = stem < p.left ? [stem, p.left] : stem > p.right ? [p.right, stem] : [0, 0]
      if (to - from > 0.5) shape.add({ key: `x:${this.seq++}`, row, x: from, w: to - from })
    })
    frames.splice(0, frames.length, ...planned.map((p) => p.frame))
    return later
  }

  /** Where an adoptive or foster couple (or a ghost beside one) goes: past `row` (the
   * couples already in its row) and past the children's row up to its own families' runs, so
   * its lines never pass over another family's children; as near `desired` as that allows. */
  private aside(shape: Shape, row: Shape, frame: Frame, desired: number): number {
    const right = frame.side !== 'left'
    const own = new Set(
      frame.chain.joins.flatMap((j) => this.draws.get(j.familyId)?.children ?? []),
    )
    const below = new Shape()
    for (const box of shape.boxes) {
      if (box.row === frame.chain.row + 1 && !own.has(box.key) && !/^[xy]:/.test(box.key)) {
        below.add({ ...box, row: frame.chain.row })
      }
    }
    const limits = [row, below]
      .map((other) =>
        right
          ? offsetRightOf(other, frame.unit, this.o.unitGap)
          : offsetRightOf(frame.unit, other, this.o.unitGap),
      )
      .filter((limit): limit is number => limit !== null)
    if (!limits.length) return desired
    return right ? Math.max(desired, ...limits) : Math.min(desired, ...limits.map((l) => -l))
  }

  /** Ghost slots of adoptive lines, once their row's runs are in place. */
  private placeAside(shape: Shape, frames: Frame[]) {
    for (const frame of frames) {
      const draw = this.draws.get(frame.familyId)!
      const box = shape.get(draw.children[0] ?? frame.anchor)!
      const main = frame.chain.joins[0]!
      const desired = box.x + box.w / 2 - this.stemX(frame.unit, main)
      const row = new Shape()
      for (const b of shape.boxes) {
        if (b.row === frame.chain.row && !/^[xy]:/.test(b.key)) row.add(b)
      }
      shape.absorb(frame.unit, this.aside(shape, row, frame, desired))
    }
  }

  /** The families the walk left out that hang on someone drawn: an in-law's parents with their
   * brothers and sisters (and their own relatives), or the family of a child drawn only as a
   * dashed link. Each grows as a group of its own, out past everything on the side nearer the
   * person it hangs on, and its line goes to that person's own card. */
  placeLoose(core: Shape) {
    for (let next = this.loose(); next; next = this.loose()) {
      const row = this.gen(next.id)
      this.linking = true
      const claimed = this.claim(next.id, row, 'side')
      const chain = this.downChain(next.id, claimed.key, row, 'side')
      const shape = this.downShape(chain, 'side')
      this.claimLines(chain, claimed.key)
      this.ascend(shape, chain, claimed.key, true)
      this.linking = false
      const target = core.get(next.target)!
      const own = shape.get(claimed.key)!
      const gap = this.o.unitGap
      const want = target.x + target.w / 2 - (own.x + own.w / 2)
      const left = offsetRightOf(shape, core, gap)
      const right = offsetRightOf(core, shape, gap)
      const at =
        left === null || right === null
          ? want
          : Math.abs(-left - want) < Math.abs(right - want)
            ? -left
            : right
      core.absorb(shape, at)
    }
  }

  /** The next family left out that hangs on someone drawn: who to grow it from, and the card it
   * hangs on. */
  private loose(): { id: string; target: string } | null {
    for (const [id, key] of this.drawn) {
      for (const family of this.childFamilies.get(id) ?? []) {
        if (this.owned.has(family.id)) continue
        const partners = [family.partner1_id, family.partner2_id].filter(
          (p): p is string => !!p && this.people.has(p),
        )
        // With no parent in the window, from a brother or sister not drawn yet.
        const from = partners.length
          ? partners.find((p) => !this.drawn.has(p))
          : family.children.find(
              (c) => this.people.has(c.person_id) && !this.drawn.has(c.person_id),
            )?.person_id
        if (from) return { id: from, target: key }
      }
    }
    // A child drawn only as a dashed link from a family drawn here.
    for (const draw of this.draws.values()) {
      const child = draw.dashed.find((id) => !this.drawn.has(id))
      if (child && draw.parents.length) return { id: child, target: draw.parents[0]! }
    }
    return null
  }

  /** People nobody reaches (odd generations, pedigree loops) at the end of their row; the
   * families hanging on them go beside them. */
  placeOrphans(core: Shape) {
    for (const person of this.tree.people) {
      if (this.drawn.has(person.id)) continue
      const claimed = this.claim(person.id, person.generation, 'side')
      const chain = this.downChain(person.id, claimed.key, person.generation, 'side')
      const shape = this.downShape(chain, 'side')
      this.claimLines(chain, claimed.key)
      this.ascend(shape, chain, claimed.key, true)
      core.absorb(shape, offsetRightOf(core, shape, this.o.unitGap) ?? 0)
      this.placeLoose(core)
    }
  }

  start(focus: string): { core: Shape; chain: Chain } {
    const key = `p:${focus}`
    this.drawn.set(focus, key)
    this.meta.set(key, { kind: 'person', personId: focus, w: this.o.nodeW })
    this.line.set(focus, 'down')
    const chain = this.downChain(focus, key, this.gen(focus), 'down')
    for (const slot of chain.slots) {
      const id = this.meta.get(slot)!.personId
      if (id && this.meta.get(slot)!.kind === 'person') this.line.set(id, 'down')
    }
    const core = this.downShape(chain, 'down')
    return { core, chain }
  }
}

function push<K, V>(map: Map<K, V[]>, key: K, value: V) {
  const list = map.get(key)
  if (list) list.push(value)
  else map.set(key, [value])
}

/** A family's horizontal line (its bar, or a dashed link to a child drawn elsewhere) waiting
 * for its lane in the gap below the parents' row. */
interface PendingBar {
  connector: FamilyConnector
  x1: number
  x2: number
  row: number
  kind: 'bar' | 'link'
  /** link: a dashed path to a child drawn under another family, else a plain one. */
  dashed?: boolean
  quiet?: boolean
  /** link: to an adopted or foster child, its drop to the child is double. */
  double?: boolean
  key?: string
  childX?: number
  childTop?: number
  stemX: number
}

/** What a family's lines occupy in one gap, for stacking the lanes. */
interface LaneShape {
  x1: number
  x2: number
  /** The solid lines along the lane: the children bar, and plain lines to children drawn
   * beside their partners elsewhere. */
  bars: [number, number][]
  /** The stem, when it is solid (the family draws children here). */
  stem: number | null
  /** The solid lines down to the children. */
  drops: number[]
}

function laneShape(group: PendingBar[], [x1, x2]: [number, number]): LaneShape {
  const solid = group.find((bar) => bar.kind === 'bar')
  const plain = group.filter((bar) => bar.kind === 'link' && !bar.dashed)
  return {
    x1,
    x2,
    bars: [...(solid ? [solid] : []), ...plain]
      .filter((bar) => bar.x2 - bar.x1 > 0.01)
      .map((bar) => [bar.x1, bar.x2]),
    stem: solid || plain.length ? group[0]!.stemX : null,
    drops: [
      ...(solid ? solid.connector.drops.map((drop) => drop.segment.x1) : []),
      ...plain.map((bar) => bar.childX!),
    ],
  }
}

const under = (x: number, bars: [number, number][]) =>
  bars.some((bar) => x > bar[0] + 0.5 && x < bar[1] - 0.5)

/** Lines crossed when `upper`'s lines run above `lower`'s: `lower`'s stem comes down through
 * `upper`'s bar, `upper`'s drops go down through `lower`'s. */
function laneCost(upper: LaneShape, lower: LaneShape): number {
  const stem = lower.stem !== null && under(lower.stem, upper.bars) ? 1 : 0
  return stem + upper.drops.filter((x) => under(x, lower.bars)).length
}

/** Lane indices (0 = highest) for the families of one gap, in left-to-right order: families
 * whose lines overlap are stacked in the cheaper order, the rest left one above; a cycle of
 * preferences is broken at the leftmost family. */
function stackLanes(shapes: LaneShape[]): number[] {
  const n = shapes.length
  const overlaps = (a: LaneShape, b: LaneShape) => !(a.x2 < b.x1 - 6 || b.x2 < a.x1 - 6)
  const above: boolean[][] = shapes.map(() => new Array<boolean>(n).fill(false))
  const indegree = new Array<number>(n).fill(0)
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (!overlaps(shapes[i]!, shapes[j]!)) continue
      const iAbove = laneCost(shapes[i]!, shapes[j]!)
      const jAbove = laneCost(shapes[j]!, shapes[i]!)
      if (iAbove === jAbove) continue
      const [a, b] = iAbove < jAbove ? [i, j] : [j, i]
      above[a]![b] = true
      indegree[b]!++
    }
  }
  const order: number[] = []
  const done = new Array<boolean>(n).fill(false)
  while (order.length < n) {
    let next = indegree.findIndex((d, i) => !done[i] && d === 0)
    if (next < 0) next = done.indexOf(false)
    done[next] = true
    order.push(next)
    for (let j = 0; j < n; j++) if (above[next]![j] && !done[j]) indegree[j]!--
  }
  // In that order, each family takes the highest lane below the families it must run under
  // that no overlapping family holds yet.
  const lanes = new Array<number>(n).fill(0)
  order.forEach((i, k) => {
    const earlier = order.slice(0, k).filter((j) => overlaps(shapes[i]!, shapes[j]!))
    let lane = Math.max(0, ...earlier.filter((j) => above[j]![i]).map((j) => lanes[j]! + 1))
    while (earlier.some((j) => lanes[j] === lane)) lane++
    lanes[i] = lane
  })
  return lanes
}

function emptyLayout(options: TreeLayoutOptions): TreeLayout {
  return {
    nodes: [],
    connectors: [],
    labels: [],
    bounds: { minX: 0, minY: 0, maxX: 0, maxY: 0 },
    personNode: new Map(),
    downMarked: new Set(),
    ghostless: new Set(),
    newerOnTop: false,
    options,
  }
}

export function layoutTree(
  tree: TreeInput,
  options: TreeLayoutOptions = DESKTOP_LAYOUT,
  { newerOnTop = false }: { newerOnTop?: boolean } = {},
): TreeLayout {
  const classic = layoutClassic(tree, options)
  return newerOnTop ? mirrorRows(classic) : classic
}

/** Newer generations on top: every height mirrored about the focus row, so generation g is
 * drawn where -g was. Boxes keep their size and order in a row, so every invariant of the
 * classic layout holds with "above" and "below" swapped: bars stay in their gaps, children
 * hang from them (upwards), ghost slots sit below their person and "+N" pills above. */
function mirrorRows(layout: TreeLayout): TreeLayout {
  const flip = (y: number) => layout.options.nodeH - y
  const segment = (s: Segment): Segment => ({ ...s, y1: flip(s.y1), y2: flip(s.y2) })
  const nodes = layout.nodes.map((node) => ({ ...node, y: flip(node.y) - node.h }))
  const byKey = new Map(nodes.map((node) => [node.key, node]))
  const personNode = new Map(
    [...layout.personNode].map(([id, node]) => [id, byKey.get(node.key) ?? node]),
  )
  return {
    ...layout,
    nodes,
    personNode,
    connectors: layout.connectors.map((c) => ({
      ...c,
      join: c.join && segment(c.join),
      stem: c.stem && segment(c.stem),
      bar: c.bar && segment(c.bar),
      drops: c.drops.map((drop) => ({ key: drop.key, segment: segment(drop.segment) })),
      links: c.links.map((link) => ({ key: link.key, segments: link.segments.map(segment) })),
    })),
    labels: layout.labels.map((label) => ({ ...label, y: flip(label.y), above: true })),
    bounds: { ...layout.bounds, minY: flip(layout.bounds.maxY), maxY: flip(layout.bounds.minY) },
    newerOnTop: true,
  }
}

function layoutClassic(tree: TreeInput, options: TreeLayoutOptions): TreeLayout {
  const focus = tree.focus_id
  if (!focus || !tree.people.some((person) => person.id === focus)) return emptyLayout(options)
  // A ghost slot whose line would cross another family's children bar is left out, and the
  // window laid out again (rare: people in several families on both sides of a block).
  const unghosted = new Set<string>()
  for (let attempt = 0; ; attempt++) {
    const layout = new Layout(tree, options, unghosted)
    const { core, chain } = layout.start(focus)
    layout.claimLines(chain, `p:${focus}`)
    layout.ascend(core, chain, `p:${focus}`, true)
    layout.placeLoose(core)
    layout.placeOrphans(core)
    const result = finish(layout, core, tree, options)
    const crossed = crossedGhosts(result, layout.ghostFamilies)
    if (!crossed.length || attempt === 3) return result
    for (const id of crossed) unghosted.add(id)
  }
}

/** The people whose ghost slot's line (a ghost standing for both parents, or the stem between
 * a single parent and the ghost of the other) crosses another family's solid children bar. */
function crossedGhosts(layout: TreeLayout, ghostFamilies: Map<string, string[]>): string[] {
  const crossed = new Set<string>()
  const bars = layout.connectors.filter((c) => c.bar)
  for (const c of layout.connectors) {
    const people = ghostFamilies.get(c.familyId)
    if (!people) continue
    const lines = [...(c.stem && !c.stem.dashed ? [c.stem] : []), ...c.drops.map((d) => d.segment)]
    const crosses = bars.some(
      (other) =>
        other !== c &&
        lines.some((line) => {
          const bar = other.bar!
          const [top, bottom] = [Math.min(line.y1, line.y2), Math.max(line.y1, line.y2)]
          return (
            line.x1 > bar.x1 + 0.5 &&
            line.x1 < bar.x2 - 0.5 &&
            bar.y1 > top + 0.5 &&
            bar.y1 < bottom - 0.5
          )
        }),
    )
    if (crosses) for (const id of people) crossed.add(id)
  }
  return [...crossed]
}

// ---------------------------------------------------------------------------
// Coordinates and connectors.

function finish(layout: Layout, core: Shape, tree: TreeInput, o: TreeLayoutOptions): TreeLayout {
  const rowTop = (row: number) => row * (o.nodeH + o.gapY)
  const nodes: PlacedNode[] = []
  const byKey = new Map<string, PlacedNode>()
  const personNode = new Map<string, PlacedNode>()
  for (const box of core.boxes) {
    // Boxes nobody sees: the way between a couple pressed aside and its children's run, and
    // room kept for ancestors.
    if (/^[xy]:/.test(box.key)) continue
    const meta = layout.meta.get(box.key)!
    if (box.key.startsWith('a:')) {
      byKey.set(box.key, {
        key: box.key,
        kind: 'pill',
        personId: null,
        row: box.row,
        x: box.x,
        y: rowTop(box.row),
        w: 0,
        h: o.nodeH,
      })
      continue
    }
    const pill = meta.kind === 'pill'
    const node: PlacedNode = {
      key: box.key,
      kind: meta.kind,
      personId: meta.personId,
      row: box.row,
      x: box.x,
      y: rowTop(box.row),
      w: box.w,
      h: pill ? o.pillH : o.nodeH,
    }
    if (meta.kind === 'ghost') {
      node.familyId = meta.familyId ?? null
      node.missing = meta.missing
      if (meta.slot) node.slot = meta.slot
    }
    if (pill) node.hidden = meta.hidden
    if (meta.kind === 'person' && meta.personId) {
      node.line = layout.line.get(meta.personId) ?? 'side'
      personNode.set(meta.personId, node)
    }
    nodes.push(node)
    byKey.set(box.key, node)
  }

  const families = new Map(tree.families.map((family) => [family.id, family]))
  const personIds = new Set(tree.people.map((person) => person.id))
  const connectors: FamilyConnector[] = []
  const labels: MarriageLabel[] = []
  // Bars of one gap share lanes so two families' bars never overlap.
  const pending: PendingBar[] = []

  for (const draw of layout.draws.values()) {
    const parents = draw.parents.map((key) => byKey.get(key)).filter((n): n is PlacedNode => !!n)
    if (!parents.length) continue
    const ghosts = parents.filter((p) => p.kind === 'ghost').map((p) => p.personId!)
    if (ghosts.length) layout.ghostFamilies.set(draw.familyId, ghosts)
    const family = families.get(draw.familyId)
    const row = parents[0]!.row
    const top = rowTop(row)
    // Blood lines: to a child by birth of a partner who is the focus's blood relative (or, with
    // no partner known, to a blood relative).
    const partners = family
      ? [family.partner1_id, family.partner2_id].filter(
          (id): id is string => !!id && personIds.has(id),
        )
      : []
    const blood = (childId: string | null) => {
      if (!childId || !layout.kin.has(childId)) return false
      const link = family?.children.find((child) => child.person_id === childId)
      if (!family || !link || !partners.length) return true
      return layout.birthParentsOf(family, link).some((id) => layout.kin.has(id))
    }
    const connector: FamilyConnector = {
      familyId: draw.familyId,
      join: null,
      stem: null,
      bar: null,
      drops: [],
      links: [],
    }
    let stemX: number
    let stemTop: number
    if (parents.length === 2) {
      const [l, r] = parents as [PlacedNode, PlacedNode]
      const y = top + o.nodeH / 2
      connector.join = { x1: l.x + l.w, y1: y, x2: r.x, y2: y, dashed: !!family?.ended }
      if (family && marriedLine(family)) connector.join.double = true
      if (partners.length && !partners.some((id) => layout.kin.has(id))) connector.join.quiet = true
      stemX = (l.x + l.w + r.x) / 2
      stemTop = y
      const text = family ? marriageText(family) : ''
      if (text)
        labels.push({
          familyId: draw.familyId,
          x: stemX,
          y: top + o.nodeH + (o.gapY < 50 ? 3 : 4),
          above: false,
          text,
          ended: !!family?.ended,
        })
    } else {
      const p = parents[0]!
      stemX = p.x + p.w / 2
      stemTop = p.w === 0 ? top + o.nodeH : top + (p.kind === 'pill' ? o.pillH : o.nodeH)
    }
    const children = draw.children
      .map((key) => byKey.get(key))
      .filter((n): n is PlacedNode => !!n && n.row === row + 1)
    const dashed = draw.dashed
      .map((id) => personNode.get(id))
      .filter((n): n is PlacedNode => !!n && n.row === row + 1)
    const linked = draw.linked
      .map((id) => personNode.get(id))
      .filter((n): n is PlacedNode => !!n && n.row === row + 1)
    // An adopted child's line is a family line when a partner who adopted them is the focus's
    // blood relative. Fostering makes no one a descendant (as for the family sides), so a
    // foster child's double line stays quiet. A "+N" pill hangs from its owner.
    const linkOf = (node: PlacedNode) =>
      node.kind === 'pill'
        ? undefined
        : family?.children.find((child) => child.person_id === node.personId)
    const adopted = (node: PlacedNode) => {
      const link = linkOf(node)
      return !!family && !!link && childLine(family, link) === 'adopted'
    }
    const lineOf = (node: PlacedNode) => {
      if (node.kind === 'pill') return layout.kin.has(node.personId ?? '')
      const link = linkOf(node)
      if (!family || !link || !adopted(node)) return blood(node.personId)
      return (
        [
          [family.partner1_id, link.relation1],
          [family.partner2_id, link.relation2],
        ] as const
      ).some(([id, relation]) => !!id && relation === 'adopted' && layout.kin.has(id))
    }
    const anyBlood = [...children, ...dashed, ...linked].some(lineOf)
    if (!children.length && !dashed.length && !linked.length) {
      if (connector.join) connectors.push(connector)
      continue
    }
    if (children.length) {
      const xs = [stemX, ...children.map((c) => c.x + c.w / 2)]
      pending.push({
        connector,
        x1: Math.min(...xs),
        x2: Math.max(...xs),
        row,
        kind: 'bar',
        quiet: !children.some(lineOf),
        stemX,
      })
      for (const child of children) {
        const segment: Segment = {
          x1: child.x + child.w / 2,
          y1: 0,
          x2: child.x + child.w / 2,
          y2: child.y,
        }
        if (!lineOf(child)) segment.quiet = true
        if (adopted(child)) segment.double = true
        connector.drops.push({ key: child.key, segment })
      }
    }
    for (const [list, isDashed] of [
      [dashed, true],
      [linked, false],
    ] as const) {
      for (const child of list) {
        const toward = stemX < child.x + child.w / 2 ? -1 : 1
        const childX = child.x + child.w / 2 + toward * Math.min(14, child.w / 4)
        pending.push({
          connector,
          x1: Math.min(stemX, childX),
          x2: Math.max(stemX, childX),
          row,
          kind: 'link',
          dashed: isDashed,
          quiet: !lineOf(child),
          double: adopted(child),
          key: child.key,
          childX,
          childTop: child.y,
          stemX,
        })
      }
    }
    // The stem is solid when a line leaves it for a child drawn here or beside a partner.
    connector.stem = {
      x1: stemX,
      y1: stemTop,
      x2: stemX,
      y2: stemTop,
      dashed: !children.length && !linked.length,
    }
    if (!anyBlood) connector.stem.quiet = true
    connectors.push(connector)
  }

  // Lanes per gap: a family's bar and its dashed links share one lane; families whose lines
  // overlap get different lanes, stacked in the order that crosses fewest lines (a family
  // whose stem stands under another's bar goes above it, a family whose children sit under
  // another's bar goes below it). Lanes keep `laneStep` apart (Misaka 19474: a bridge nearly
  // touched the lane above), from the middle of the gap down; more lanes spread between the
  // marriage labels and the children's row, and where even that is too tight the gap grows:
  // the rows beyond it move away from the focus row, so a bar never leaves its gap.
  const byRow = new Map<number, PendingBar[][]>()
  const perFamily = new Map<FamilyConnector, PendingBar[]>()
  for (const bar of pending) {
    const list = perFamily.get(bar.connector)
    if (list) list.push(bar)
    else {
      perFamily.set(bar.connector, [bar])
      push(byRow, bar.row, perFamily.get(bar.connector)!)
    }
  }
  // Within a gap, from its parents' row: the middle, the highest lane (just under the marriage
  // labels) and the lowest, far enough above the children's row that a bridge on it keeps its
  // air under their cards too when newer generations are on top (the rows mirrored).
  const step = laneStep(o)
  const mid = o.nodeH + o.gapY / 2
  const highest = Math.min(mid, o.nodeH + Math.round(o.gapY * 0.36))
  const lowest =
    o.nodeH + o.gapY - Math.max(5, Math.round(o.gapY / 9), o.jump + WIRE_WIDTH / 2 + bridgeAir(o))
  const gaps = [...byRow].map(([row, groups]) => {
    const span = (group: PendingBar[]) => [
      Math.min(...group.map((bar) => bar.x1)),
      Math.max(...group.map((bar) => bar.x2)),
    ]
    groups.sort((a, b) => span(a)[0]! - span(b)[0]! || span(a)[1]! - span(b)[1]!)
    // A family whose one child stands straight under its stem draws no line across the gap:
    // it takes no lane (-1), and its stem meets the drop below every drawn lane.
    const drawn = (group: PendingBar[]) => group.some((bar) => bar.x2 - bar.x1 > 0.01)
    const stacked = stackLanes(
      groups.filter(drawn).map((group) => laneShape(group, span(group) as [number, number])),
    )
    let next = 0
    const lanes = groups.map((group) => (drawn(group) ? stacked[next++]! : -1))
    const count = Math.max(0, ...lanes) + 1
    const spread = count > 1 ? (lowest - highest) / (count - 1) : 0
    // Whole pixels, so that cards keep sharp edges.
    const grow = Math.ceil(Math.max(0, highest + (count - 1) * step - lowest) - 1e-6)
    const drawnY = (lane: number) =>
      mid + (count - 1) * step <= lowest
        ? mid + lane * step
        : highest + lane * Math.max(step, spread)
    const laneY = (lane: number) =>
      lane >= 0
        ? drawnY(lane)
        : stacked.length
          ? (drawnY(count - 1) + o.nodeH + o.gapY + grow) / 2
          : mid
    return { row, groups, lanes, laneY, grow }
  })
  const grown = gaps.filter((gap) => gap.grow > 0)
  // How far a row moves: by every grown gap between it and the focus row (row 0).
  const shift = (row: number) =>
    grown.reduce(
      (sum, gap) =>
        sum +
        (gap.row >= 0 && gap.row < row ? gap.grow : gap.row < 0 && gap.row >= row ? -gap.grow : 0),
      0,
    )
  if (grown.length) {
    // So far every height lies in its row's band, from the row's top to the next row's.
    const band = (y: number) => y + shift(Math.floor(y / (o.nodeH + o.gapY)))
    for (const node of nodes) node.y += shift(node.row)
    for (const c of connectors) {
      for (const s of [c.join, c.stem]) if (s) [s.y1, s.y2] = [band(s.y1), band(s.y2)]
      for (const drop of c.drops) drop.segment.y2 = band(drop.segment.y2)
    }
    for (const label of labels) label.y = band(label.y)
    for (const bar of pending) if (bar.childTop !== undefined) bar.childTop = band(bar.childTop)
  }
  for (const { row, groups, lanes, laneY } of gaps) {
    const flat = groups.flatMap((group, g) => group.map((bar) => ({ bar, lane: lanes[g]! })))
    for (const { bar, lane } of flat) {
      const y = rowTop(row) + shift(row) + laneY(lane)
      const c = bar.connector
      if (bar.kind === 'bar') {
        c.bar = bar.x2 - bar.x1 > 0.01 ? { x1: bar.x1, y1: y, x2: bar.x2, y2: y } : null
        if (c.bar && bar.quiet) c.bar.quiet = true
        for (const drop of c.drops) drop.segment.y1 = y
        if (c.stem) c.stem.y2 = Math.max(c.stem.y2, y)
      } else {
        const style = { dashed: !!bar.dashed, ...(bar.quiet ? { quiet: true } : {}) }
        c.links.push({
          key: bar.key!,
          segments: [
            { x1: bar.stemX, y1: y, x2: bar.childX!, y2: y, ...style },
            {
              x1: bar.childX!,
              y1: y,
              x2: bar.childX!,
              y2: bar.childTop!,
              ...style,
              ...(bar.double ? { double: true } : {}),
            },
          ],
        })
        if (c.stem) c.stem.y2 = Math.max(c.stem.y2, y)
      }
    }
  }

  let minX = Number.POSITIVE_INFINITY
  let minY = Number.POSITIVE_INFINITY
  let maxX = Number.NEGATIVE_INFINITY
  let maxY = Number.NEGATIVE_INFINITY
  for (const node of nodes) {
    minX = Math.min(minX, node.x)
    minY = Math.min(minY, node.y)
    maxX = Math.max(maxX, node.x + node.w)
    maxY = Math.max(maxY, node.y + node.h)
  }
  for (const label of labels) {
    const half = label.text.length * 3.4 + 8
    minX = Math.min(minX, label.x - half)
    maxX = Math.max(maxX, label.x + half)
  }
  const downMarked = new Set(
    tree.more_down
      .map((entry) => entry.person_id)
      .filter((id) => personNode.has(id) && !layout.pilled.has(id)),
  )
  return {
    nodes,
    connectors,
    labels,
    bounds: { minX, minY, maxX, maxY },
    personNode,
    downMarked,
    ghostless: layout.ghostless,
    newerOnTop: false,
    options: o,
  }
}
