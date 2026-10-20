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
}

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
}

type Relation = 'birth' | 'adopted' | 'step' | 'foster' | 'unknown'

interface TreeInputPerson {
  id: string
  generation: number
  sex?: string
}

export interface TreeInputFamily {
  id: string
  partner1_id: string | null
  partner2_id: string | null
  children: { person_id: string; position: number; relation1: Relation; relation2: Relation }[]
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
}

interface FamilyConnector {
  familyId: string
  /** The couple line between the partners. */
  join: Segment | null
  stem: Segment | null
  bar: Segment | null
  drops: { key: string; segment: Segment }[]
  /** A child drawn under another family (adoptive, step): a dashed path to it. */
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
  const result: number[] = []
  for (const pool of pools) {
    for (let k = 0; k < pool.count; k++) result.push(pool.sum / pool.count + prefix[result.length]!)
  }
  // Bounded shapes move outward; their neighbours follow so the order and gaps hold.
  for (let i = result.length - 1; i >= 0; i--) {
    let t = Math.min(result[i]!, bounds[i]?.hi ?? Number.POSITIVE_INFINITY)
    if (i < result.length - 1) t = Math.min(t, result[i + 1]! - separation[i]!)
    result[i] = t
  }
  for (let i = 0; i < result.length; i++) {
    let t = Math.max(result[i]!, bounds[i]?.lo ?? Number.NEGATIVE_INFINITY)
    if (i > 0) t = Math.max(t, result[i - 1]! + separation[i - 1]!)
    result[i] = t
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
}

type Side = 'left' | 'right' | 'both'

type UpSpec = { family: TreeInputFamily | null; dashed: boolean }

const yearOf = (text: string | null): number => {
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

  /** The person's node if it is free and belongs in this row, else a reference node. */
  private claim(
    id: string,
    row: number,
    line: 'up' | 'down' | 'side',
  ): { key: string; real: boolean } {
    if (!this.drawn.has(id) && this.gen(id) === row) {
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
      draw = { familyId, parents, children: [], dashed: [] }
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
      const claimed = this.claim(partner, row, line === 'down' ? 'down' : 'side')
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
      const claimed = this.claim(partner, chain.row, partnerLine)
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
    const joins = [...chain.joins].sort((a, b) => this.stemX(shape, a) - this.stemX(shape, b))
    for (const join of joins) {
      const family = this.families.get(join.familyId)!
      const units = [...family.children]
        .sort((a, b) => a.position - b.position)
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
    }
    if (groups.length) {
      const order = groups.map((_, i) => i)
      const positions = placeInOrder(
        order.map((i) => groups[i]!),
        order.map((i) => desired[i]!),
        this.o.unitGap,
      )
      order.forEach((i, k) => shape.absorb(groups[i]!, positions[k]!))
    }
    return shape
  }

  /** Who in `chain` gets a frame above, and on which side their siblings go. */
  private upPlan(chain: Chain) {
    const members = chain.slots.filter((key) => this.meta.get(key)!.kind === 'person')
    const plan = members
      .map((key) => {
        const id = this.meta.get(key)!.personId!
        const families = (this.childFamilies.get(id) ?? []).filter(
          (f) => this.upCache.has(f.id) || !this.owned.has(f.id),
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
        return { key, id, specs, at: chain.slots.indexOf(key) }
      })
      .filter((entry) => entry.specs.length)
    // What a sibling bar passing over a member costs: nothing when it hangs from the same
    // family, leaving out its ghost (it has nothing else above it), crossing its parents'
    // line, or crossing where either line is a ghost slot's.
    const ghostly = (entry: (typeof plan)[number]) =>
      entry.specs.some((spec) => {
        const gap = this.missing.get(entry.id)
        return spec.family && gap?.direct && gap.family_id === spec.family.id
      })
    const weight = (other: (typeof plan)[number], entry: (typeof plan)[number]) => {
      const mine = new Set(entry.specs.map((spec) => spec.family?.id))
      if (other.specs.every((spec) => spec.family && mine.has(spec.family.id))) return 0
      if (other.specs.every((spec) => !spec.family)) return 1
      return ghostly(other) || ghostly(entry) ? 4 : 2
    }
    const sideOf = (index: number): Side => {
      if (chain.slots.length === 1) return 'both'
      const entry = plan[index]!
      const fallback: Side =
        plan.length === 1
          ? entry.at <= (chain.slots.length - 1) / 2
            ? 'left'
            : 'right'
          : index === plan.length - 1
            ? 'right'
            : 'left'
      if (plan.length === 1) return fallback
      // Siblings go out past the other members on their side: the side that costs less.
      const cost = (side: 'left' | 'right') =>
        plan
          .filter((other) => (side === 'left' ? other.at < entry.at : other.at > entry.at))
          .reduce((sum, other) => sum + weight(other, entry), 0)
      const [left, right] = [cost('left'), cost('right')]
      return left === right ? fallback : left < right ? 'left' : 'right'
    }
    const sides = plan.map((_, i) => sideOf(i))
    // Inner members first, so the outer ones' siblings land further out.
    const leftOrder = plan
      .map((_, i) => i)
      .filter((i) => sides[i] !== 'right')
      .reverse()
    const rightOrder = plan.map((_, i) => i).filter((i) => sides[i] === 'right')
    return { plan, sides, leftOrder, rightOrder }
  }

  /** The ancestor lines claim their people first, so a person reached again through a
   * sibling's family is the reference, not the ancestor. */
  claimLines(chain: Chain) {
    const { plan, sides, leftOrder, rightOrder } = this.upPlan(chain)
    for (const i of [...leftOrder, ...rightOrder]) {
      const entry = plan[i]!
      for (const spec of entry.specs) {
        if (!spec.family || this.owned.has(spec.family.id)) continue
        const up = this.upChain(spec.family, entry.id, chain.row - 1, sides[i]!)
        this.upCache.set(spec.family.id, up)
        this.claimLines(up)
      }
    }
  }

  /** Parents' frames above every person of `chain` who has them, and the siblings those
   * families bring into the chain's row, packed beside `core`. */
  attachUp(core: Shape, chain: Chain, top = true) {
    const { plan, sides, leftOrder, rightOrder } = this.upPlan(chain)
    if (!plan.length) return
    type Extra = { shape: Shape; key: string; join: Join }
    type Group = { side: 'left' | 'right'; units: Extra[]; packed: Shape; offsets: number[] }
    const frames = new Map<number, { shape: Shape; desired: number; side: Side }[]>()
    const groups: Group[] = []
    // The core with every sibling group at its nearest place, to centre the frames on.
    const scratch = new Shape()
    scratch.absorb(core, 0)
    const row = chain.row
    // Members a sibling bar passes over on its way out: their ghost would be crossed.
    const passed = new Set<number>()
    const ghostOnly = (i: number) => plan[i]!.specs.every((spec) => !spec.family)
    const order = [...leftOrder, ...rightOrder]
    for (const i of [...order.filter((i) => !ghostOnly(i)), ...order.filter(ghostOnly)]) {
      const entry = plan[i]!
      const side = sides[i]!
      const list: { shape: Shape; desired: number; side: Side }[] = []
      if (ghostOnly(i) && passed.has(entry.at)) {
        this.ghostless.add(entry.id)
        continue
      }
      for (const spec of entry.specs) {
        if (!spec.family) {
          const g = this.ghost(entry.id, null, this.missing.get(entry.id)!.missing)
          const ghostChain: Chain = { row: row - 1, slots: [g], joins: [] }
          const familyId = `ghost:${entry.id}`
          ghostChain.joins.push({ familyId, left: g, right: null })
          this.draw(familyId, [g]).children.push(entry.key)
          const shape = this.chainShape(ghostChain)
          list.push({
            shape,
            desired: this.centreOf(core, entry.key) - this.centreOf(shape, g),
            side,
          })
          continue
        }
        const family = spec.family
        // Another frame drew this family already (a parent's second marriage).
        if (this.owned.has(family.id) && !this.upCache.has(family.id)) continue
        const up = this.upCache.get(family.id) ?? this.upChain(family, entry.id, row - 1, side)
        this.upCache.delete(family.id)
        const frame = this.chainShape(up)
        const draw = this.draws.get(family.id)!
        if (spec.dashed) draw.dashed.push(entry.id)
        // Siblings and half-siblings in the member's row, in stem order.
        const joins = [...up.joins].sort((a, b) => this.stemX(frame, a) - this.stemX(frame, b))
        const mainAt = joins.findIndex((j) => j.familyId === family.id)
        const left: Extra[] = []
        const right: Extra[] = []
        joins.forEach((join, j) => {
          const fam = this.families.get(join.familyId)!
          const kids = [...fam.children].sort((a, b) => a.position - b.position)
          const viaAt = fam === family ? kids.findIndex((c) => c.person_id === entry.id) : -1
          kids.forEach((child, k) => {
            if (fam === family && child.person_id === entry.id) {
              if (!spec.dashed) draw.children.push(entry.key)
              return
            }
            const unit = this.childUnit(child.person_id, fam, row, 'side', top)
            if (!unit) return
            // An adoptive or step family's own children stay on its side, outside the primary one.
            const goesLeft =
              side === 'left' ||
              (side === 'both' && !spec.dashed && (j < mainAt || (j === mainAt && k < viaAt)))
            ;(goesLeft ? left : right).push({ ...unit, join })
          })
        })
        // The family's own children (the member unless dashed, and siblings at their nearest place).
        const drops: number[] = spec.dashed ? [] : [this.centreOf(core, entry.key)]
        for (const [groupSide, units] of [
          ['left', left],
          ['right', right],
        ] as const) {
          if (!units.length) continue
          const packed = packRow(
            units.map((unit) => unit.shape),
            this.o.unitGap,
          )
          const at =
            groupSide === 'left'
              ? -(offsetRightOf(packed.shape, scratch, this.o.unitGap) ?? 0)
              : (offsetRightOf(scratch, packed.shape, this.o.unitGap) ?? 0)
          scratch.absorb(packed.shape, at)
          groups.push({ side: groupSide, units, packed: packed.shape, offsets: packed.offsets })
          for (let k = 0; k < chain.slots.length; k++) {
            if (groupSide === 'left' ? k < entry.at : k > entry.at) passed.add(k)
          }
          units.forEach((unit, k) => {
            if (unit.join.familyId === family.id) {
              drops.push(at + packed.offsets[k]! + this.centreOf(unit.shape, unit.key))
            }
          })
        }
        if (!drops.length) drops.push(this.centreOf(core, entry.key))
        this.attachUp(frame, up, false)
        const main = up.joins.find((j) => j.familyId === family.id)!
        const middle = (Math.min(...drops) + Math.max(...drops)) / 2
        list.push({ shape: frame, desired: middle - this.stemX(frame, main), side })
      }
      // Secondary families sit outside the primary one.
      frames.set(i, side === 'left' ? list.reverse() : list)
    }
    const ordered = plan.flatMap((_, i) => frames.get(i) ?? [])
    // A frame reaching into the core's rows (an ancestor's sibling with a family of their
    // own in the window) stays clear of it, on its member's side.
    const coreRows = core.contour()
    const bounds = ordered.map((frame) => {
      let lo: number | undefined
      let hi: number | undefined
      for (const [frameRow, [l, r]] of frame.shape.contour()) {
        const span = coreRows.get(frameRow)
        if (!span) continue
        lo = Math.max(lo ?? Number.NEGATIVE_INFINITY, span[1] + this.o.unitGap - l)
        hi = Math.min(hi ?? Number.POSITIVE_INFINITY, span[0] - this.o.unitGap - r)
      }
      if (lo === undefined || hi === undefined) return {}
      if (frame.side === 'left') return { hi }
      if (frame.side === 'right') return { lo }
      return frame.desired - hi < lo - frame.desired ? { hi } : { lo }
    })
    const positions = placeInOrder(
      ordered.map((f) => f.shape),
      ordered.map((f) => f.desired),
      this.o.unitGap,
      bounds,
    )
    ordered.forEach((frame, k) => core.absorb(frame.shape, positions[k]!))
    // Siblings beside the core, as far out as their own parents' stems ask for.
    const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length
    for (const group of groups) {
      const drops = group.units.map(
        (unit, k) => this.centreOf(unit.shape, unit.key) + group.offsets[k]!,
      )
      const stems = group.units.map((unit) => this.stemX(core, unit.join))
      const desired = mean(stems) - mean(drops)
      if (group.side === 'left') {
        const limit = -(offsetRightOf(group.packed, core, this.o.unitGap) ?? 0)
        core.absorb(group.packed, Math.min(limit, desired))
      } else {
        const limit = offsetRightOf(core, group.packed, this.o.unitGap) ?? 0
        core.absorb(group.packed, Math.max(limit, desired))
      }
    }
  }

  /** People the walk did not reach (odd generations, pedigree loops) at the end of their row. */
  placeOrphans(core: Shape) {
    for (const person of this.tree.people) {
      if (this.drawn.has(person.id)) continue
      const claimed = this.claim(person.id, person.generation, 'side')
      const chain = this.downChain(person.id, claimed.key, person.generation, 'side')
      const shape = this.downShape(chain, 'side')
      this.attachUp(shape, chain)
      core.absorb(shape, offsetRightOf(core, shape, this.o.unitGap) ?? 0)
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
  key?: string
  childX?: number
  childTop?: number
  stemX: number
}

/** What a family's lines occupy in one gap, for stacking the lanes. */
interface LaneShape {
  x1: number
  x2: number
  /** The solid children bar. */
  bar: [number, number] | null
  /** The stem, when it is solid (the family draws children here). */
  stem: number | null
  /** The solid drops to the children. */
  drops: number[]
}

function laneShape(group: PendingBar[], [x1, x2]: [number, number]): LaneShape {
  const solid = group.find((bar) => bar.kind === 'bar')
  return {
    x1,
    x2,
    bar: solid && solid.x2 - solid.x1 > 0.01 ? [solid.x1, solid.x2] : null,
    stem: solid ? solid.stemX : null,
    drops: solid ? solid.connector.drops.map((drop) => drop.segment.x1) : [],
  }
}

const under = (x: number, bar: [number, number] | null) =>
  !!bar && x > bar[0] + 0.5 && x < bar[1] - 0.5

/** Lines crossed when `upper`'s bar runs above `lower`'s: `lower`'s stem comes down through
 * `upper`'s bar, `upper`'s drops go down through `lower`'s. */
function laneCost(upper: LaneShape, lower: LaneShape): number {
  const stem = lower.stem !== null && under(lower.stem, upper.bar) ? 1 : 0
  return stem + upper.drops.filter((x) => under(x, lower.bar)).length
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
    layout.claimLines(chain)
    layout.attachUp(core, chain)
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
    if (!children.length && !dashed.length) {
      if (connector.join) connectors.push(connector)
      continue
    }
    if (children.length) {
      const xs = [stemX, ...children.map((c) => c.x + c.w / 2)]
      pending.push({ connector, x1: Math.min(...xs), x2: Math.max(...xs), row, kind: 'bar', stemX })
      for (const child of children) {
        connector.drops.push({
          key: child.key,
          segment: { x1: child.x + child.w / 2, y1: 0, x2: child.x + child.w / 2, y2: child.y },
        })
      }
    }
    for (const child of dashed) {
      const toward = stemX < child.x + child.w / 2 ? -1 : 1
      const childX = child.x + child.w / 2 + toward * Math.min(14, child.w / 4)
      pending.push({
        connector,
        x1: Math.min(stemX, childX),
        x2: Math.max(stemX, childX),
        row,
        kind: 'link',
        key: child.key,
        childX,
        childTop: child.y,
        stemX,
      })
    }
    connector.stem = { x1: stemX, y1: stemTop, x2: stemX, y2: stemTop, dashed: !children.length }
    connectors.push(connector)
  }

  // Lanes per gap: a family's bar and its dashed links share one lane; families whose lines
  // overlap get different lanes, stacked in the order that crosses fewest lines (a family
  // whose stem stands under another's bar goes above it, a family whose children sit under
  // another's bar goes below it). Many lanes squeeze between the marriage labels and the
  // children's row, so a bar never leaves its gap.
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
  const laneStep = Math.max(5, Math.round(o.gapY / 9))
  for (const [row, groups] of byRow) {
    const span = (group: PendingBar[]) => [
      Math.min(...group.map((bar) => bar.x1)),
      Math.max(...group.map((bar) => bar.x2)),
    ]
    groups.sort((a, b) => span(a)[0]! - span(b)[0]! || span(a)[1]! - span(b)[1]!)
    const lanes = stackLanes(
      groups.map((group) => laneShape(group, span(group) as [number, number])),
    )
    const mid = rowTop(row) + o.nodeH + o.gapY / 2
    const lowest = rowTop(row + 1) - laneStep
    const highest = Math.min(mid, rowTop(row) + o.nodeH + Math.round(o.gapY * 0.36))
    const count = Math.max(0, ...lanes) + 1
    const laneY = (lane: number) =>
      mid + (count - 1) * laneStep <= lowest
        ? mid + lane * laneStep
        : highest + (lane * (lowest - highest)) / (count - 1)
    const flat = groups.flatMap((group, g) => group.map((bar) => ({ bar, lane: lanes[g]! })))
    for (const { bar, lane } of flat) {
      const y = laneY(lane)
      const c = bar.connector
      if (bar.kind === 'bar') {
        c.bar = bar.x2 - bar.x1 > 0.01 ? { x1: bar.x1, y1: y, x2: bar.x2, y2: y } : null
        for (const drop of c.drops) drop.segment.y1 = y
        if (c.stem) c.stem.y2 = Math.max(c.stem.y2, y)
      } else {
        c.links.push({
          key: bar.key!,
          segments: [
            { x1: bar.stemX, y1: y, x2: bar.childX!, y2: y, dashed: true },
            { x1: bar.childX!, y1: y, x2: bar.childX!, y2: bar.childTop!, dashed: true },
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
