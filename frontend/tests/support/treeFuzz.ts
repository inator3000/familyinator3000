/**
 * Random tree windows for the layout fuzz, built the way the API builds them: a random
 * archive that obeys the API's graph rules (no cycle, at most two birth parents, a child is
 * never a partner of its own family, one family per pair), then a port of the backend's
 * `FamilyGraph.window()` (every tree mode) and of the `/api/tree` answer around a random focus.
 */
import type {
  PlacedNode,
  Segment,
  TreeInput,
  TreeLayout,
  TreeLayoutOptions,
} from '../../src/lib/treeLayout'

type Relation = 'birth' | 'adopted' | 'step' | 'foster' | 'unknown'

const TREE_MODES = ['direct', 'direct_siblings', 'blood', 'all'] as const
type TreeMode = (typeof TREE_MODES)[number]

interface ArchivePerson {
  id: string
  given: string
  sex: 'male' | 'female' | 'unknown'
}

interface ArchiveChild {
  person_id: string
  relation1: Relation
  relation2: Relation
}

interface ArchiveFamily {
  id: string
  partner1_id: string | null
  partner2_id: string | null
  /** In birth order: the position is the index (as `POST /api/families` stores it). */
  children: ArchiveChild[]
  marriage: string | null
  divorce: string | null
}

/** Families in creation order, as the API orders them. */
interface Archive {
  people: ArchivePerson[]
  families: ArchiveFamily[]
}

interface FuzzWindow {
  seed: number
  focus: string
  up: number
  down: number
  mode: TreeMode
  archive: Archive
  tree: TreeInput & { people: (TreeInput['people'][number] & { given: string })[] }
}

/** mulberry32: small, fast and the same everywhere. */
function random(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let t = state
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const partnersOf = (family: ArchiveFamily) =>
  [family.partner1_id, family.partner2_id].filter((id): id is string => id !== null)

// ---------------------------------------------------------------------------
// The API's graph rules on a whole archive.

function breaksRules(families: ArchiveFamily[]): boolean {
  const pairs = new Set<string>()
  const parents = new Map<string, Set<string>>()
  const birth = new Map<string, Set<string>>()
  for (const family of families) {
    const partners = partnersOf(family)
    if (!partners.length && !family.children.length) return true
    if (partners.length === 2) {
      if (partners[0] === partners[1]) return true
      const key = [...partners].sort().join(':')
      if (pairs.has(key)) return true
      pairs.add(key)
    }
    const kids = new Set<string>()
    for (const child of family.children) {
      if (kids.has(child.person_id) || partners.includes(child.person_id)) return true
      kids.add(child.person_id)
      for (const [slot, partner] of [
        [1, family.partner1_id],
        [2, family.partner2_id],
      ] as const) {
        if (!partner) continue
        const of = parents.get(child.person_id) ?? new Set()
        of.add(partner)
        parents.set(child.person_id, of)
        if ((slot === 1 ? child.relation1 : child.relation2) === 'birth') {
          const b = birth.get(child.person_id) ?? new Set()
          b.add(partner)
          birth.set(child.person_id, b)
          if (b.size > 2) return true
        }
      }
    }
  }
  // Nobody is their own ancestor, whatever the relations.
  const state = new Map<string, 1 | 2>()
  const cyclic = (id: string): boolean => {
    const s = state.get(id)
    if (s === 1) return true
    if (s === 2) return false
    state.set(id, 1)
    for (const parent of parents.get(id) ?? []) if (cyclic(parent)) return true
    state.set(id, 2)
    return false
  }
  for (const id of parents.keys()) if (cyclic(id)) return true
  return false
}

// ---------------------------------------------------------------------------
// The archive generator: remarriages, step / adopted / foster links, children in several
// families, partners of siblings and cousins, single parents and parentless siblings.

class ArchiveBuilder {
  people: ArchivePerson[] = []
  families: ArchiveFamily[] = []
  private readonly level = new Map<string, number>()
  private readonly rng: () => number

  constructor(rng: () => number) {
    this.rng = rng
  }

  private chance(p: number) {
    return this.rng() < p
  }

  private int(lo: number, hi: number) {
    return lo + Math.floor(this.rng() * (hi - lo + 1))
  }

  private pick<T>(list: T[]): T | undefined {
    return list.length ? list[Math.floor(this.rng() * list.length)] : undefined
  }

  private relation(birthBias = 0.6): Relation {
    if (this.chance(birthBias)) return 'birth'
    return this.pick(['adopted', 'step', 'foster', 'unknown'] as Relation[])!
  }

  person(level: number): string {
    const n = this.people.length + 1
    const id = `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
    const sex = this.rng() < 0.45 ? 'male' : this.rng() < 0.85 ? 'female' : 'unknown'
    this.people.push({ id, given: `P${n}`, sex })
    this.level.set(id, level)
    return id
  }

  private levelOf(id: string) {
    return this.level.get(id)!
  }

  private childFamilies(id: string) {
    return this.families.filter((f) => f.children.some((c) => c.person_id === id))
  }

  private near(level: number, spread: number, except: string[]) {
    return this.people
      .map((p) => p.id)
      .filter((id) => !except.includes(id) && Math.abs(this.levelOf(id) - level) <= spread)
  }

  private year(level: number) {
    return 1950 + level * 27 + this.int(-6, 6)
  }

  private dates(level: number) {
    if (!this.chance(0.55)) return { marriage: null, divorce: null }
    const year = this.year(level) + 22
    const marriage = this.chance(0.7) ? String(year) : `${this.int(1, 28)} May ${year}`
    return { marriage, divorce: this.chance(0.2) ? String(year + this.int(2, 15)) : null }
  }

  private family(
    p1: string | null,
    p2: string | null,
    children: ArchiveChild[],
    level: number,
  ): ArchiveFamily {
    const [a, b] = this.chance(0.5) ? [p1, p2] : [p2, p1]
    return {
      id: `f-${String(this.families.length + 1).padStart(3, '0')}`,
      partner1_id: a,
      partner2_id: b,
      children,
      ...this.dates(level),
    }
  }

  /** Parents for someone: a birth family, or (when there is one) an adoptive / step / foster one. */
  private parents() {
    const x = this.pick(this.people)!.id
    const level = this.levelOf(x) - 1
    const own = this.childFamilies(x)
    const newOrNear = () =>
      this.chance(0.2)
        ? (this.pick(this.near(level, 0, [x])) ?? this.person(level))
        : this.person(level)
    if (!own.length) {
      const count = this.chance(0.7) ? 2 : this.chance(0.65) ? 1 : 0
      const partners = Array.from({ length: count }, newOrNear)
      const birthLike = this.chance(0.85)
      const rel = (): Relation => (birthLike ? 'birth' : this.relation(0.3))
      const children: ArchiveChild[] = [{ person_id: x, relation1: rel(), relation2: rel() }]
      for (let k = this.int(0, 2); k > 0; k--) {
        children.push({ person_id: this.person(level + 1), relation1: rel(), relation2: rel() })
      }
      if (this.chance(0.2)) {
        const orphan = this.pick(
          this.near(level + 1, 0, [x, ...partners]).filter((id) => !this.childFamilies(id).length),
        )
        if (orphan)
          children.splice(this.int(0, children.length), 0, {
            person_id: orphan,
            relation1: rel(),
            relation2: rel(),
          })
      }
      if (this.chance(0.4)) children.reverse()
      this.families.push(this.family(partners[0] ?? null, partners[1] ?? null, children, level))
      return
    }
    // A second family for a child: a step-parent beside a birth parent, or adopters.
    const birthParents = own.flatMap((f) => {
      const link = f.children.find((c) => c.person_id === x)!
      return [
        ...(f.partner1_id && link.relation1 === 'birth' ? [f.partner1_id] : []),
        ...(f.partner2_id && link.relation2 === 'birth' ? [f.partner2_id] : []),
      ]
    })
    const known = this.chance(0.6) ? this.pick(birthParents) : undefined
    const other = this.chance(0.75) ? newOrNear() : null
    const kind = this.pick(['adopted', 'step', 'foster', 'unknown'] as Relation[])!
    const knownRel: Relation = this.chance(0.7) ? 'birth' : kind
    const p1 = known ?? (this.chance(0.8) ? newOrNear() : null)
    const children: ArchiveChild[] = [
      { person_id: x, relation1: known ? knownRel : kind, relation2: kind },
    ]
    for (let k = this.chance(0.4) ? this.int(1, 2) : 0; k > 0; k--) {
      children.push({ person_id: this.person(level + 1), relation1: 'birth', relation2: 'birth' })
    }
    if (this.chance(0.5)) children.reverse()
    const family = this.family(p1, other, [], level)
    // Keep each child's relations aligned with the slots after the random partner swap.
    family.children = children.map((c) =>
      family.partner1_id === p1 ? c : { ...c, relation1: c.relation2, relation2: c.relation1 },
    )
    this.families.push(family)
  }

  /** A partner family: a new partner, or someone of about the same generation (a sibling's
   * partner, a cousin, a widow remarrying), with new children and sometimes step-children. */
  private partners() {
    const x = this.pick(this.people)!.id
    const level = this.levelOf(x)
    const partner = this.chance(0.35)
      ? (this.pick(this.near(level, 1, [x])) ?? this.person(level))
      : this.chance(0.9)
        ? this.person(level)
        : null
    const children: ArchiveChild[] = []
    for (let k = this.int(0, 4); k > 0; k--) {
      children.push({
        person_id: this.person(level + 1),
        relation1: this.chance(0.9) ? 'birth' : this.relation(0.4),
        relation2: this.chance(0.9) ? 'birth' : this.relation(0.4),
      })
    }
    // Children of an earlier family listed here: birth to x, step to the new partner.
    if (this.chance(0.3)) {
      const earlier = this.families.filter((f) => partnersOf(f).includes(x))
      for (const f of earlier) {
        for (const c of f.children) {
          if (this.chance(0.6))
            children.push({
              person_id: c.person_id,
              relation1: 'birth',
              relation2: this.chance(0.8) ? 'step' : this.relation(0.2),
            })
        }
      }
    }
    if (this.chance(0.15)) {
      const adoptee = this.pick(this.near(level + 1, 0, [x, ...(partner ? [partner] : [])]))
      if (adoptee) children.push({ person_id: adoptee, relation1: 'adopted', relation2: 'adopted' })
    }
    const family = this.family(x, partner, [], level)
    family.children = children.map((c) =>
      family.partner1_id === x ? c : { ...c, relation1: c.relation2, relation2: c.relation1 },
    )
    this.families.push(family)
  }

  /** An existing person joins an existing family as a child of some relation. */
  private link() {
    const family = this.pick(this.families)
    if (!family) return
    const partners = partnersOf(family)
    const level = partners.length
      ? this.levelOf(partners[0]!) + 1
      : this.levelOf(family.children[0]!.person_id)
    const child = this.pick(this.near(level, this.chance(0.9) ? 0 : 1, partners))
    if (!child || family.children.some((c) => c.person_id === child)) return
    const at = this.int(0, family.children.length)
    family.children.splice(at, 0, {
      person_id: child,
      relation1: this.relation(0.25),
      relation2: this.relation(0.25),
    })
  }

  /** A new brother or sister in an existing family. */
  private sibling() {
    const family = this.pick(this.families)
    if (!family) return
    const partners = partnersOf(family)
    const level = partners.length
      ? this.levelOf(partners[0]!) + 1
      : this.levelOf(family.children[0]?.person_id ?? '')
    if (Number.isNaN(level)) return
    family.children.splice(this.int(0, family.children.length), 0, {
      person_id: this.person(level),
      relation1: this.chance(0.85) ? 'birth' : this.relation(0.3),
      relation2: this.chance(0.85) ? 'birth' : this.relation(0.3),
    })
  }

  build(steps: number): Archive {
    this.person(0)
    for (let i = 0; i < steps; i++) {
      const before = { people: this.people.length, families: structuredClone(this.families) }
      const r = this.rng()
      if (r < 0.3) this.parents()
      else if (r < 0.65) this.partners()
      else if (r < 0.8) this.link()
      else this.sibling()
      if (breaksRules(this.families)) {
        for (const p of this.people.splice(before.people)) this.level.delete(p.id)
        this.families = before.families
      }
    }
    return { people: this.people, families: this.families }
  }
}

// ---------------------------------------------------------------------------
// backend/app/domain/graph.py `FamilyGraph.window()` + application/tree/queries.py `tree()`.

function windowOf(
  archive: Archive,
  focus: string,
  up: number,
  down: number,
  mode: TreeMode,
  cap = 600,
): TreeInput & {
  total: number
  people: (TreeInput['people'][number] & { given: string })[]
} {
  const families = archive.families
  const childOf = new Map<string, ArchiveFamily[]>()
  const partnerIn = new Map<string, ArchiveFamily[]>()
  for (const family of families) {
    for (const c of family.children)
      childOf.set(c.person_id, [...(childOf.get(c.person_id) ?? []), family])
    for (const p of partnersOf(family)) partnerIn.set(p, [...(partnerIn.get(p) ?? []), family])
  }
  const childFamilies = (id: string) => childOf.get(id) ?? []
  const partnerFamilies = (id: string) => partnerIn.get(id) ?? []
  const other = (family: ArchiveFamily, id: string) =>
    family.partner1_id === id
      ? family.partner2_id
      : family.partner2_id === id
        ? family.partner1_id
        : null
  const partnerIds = (id: string) => [
    ...new Set(partnerFamilies(id).flatMap((f) => (other(f, id) ? [other(f, id)!] : []))),
  ]
  const parentIds = (id: string) => new Set(childFamilies(id).flatMap(partnersOf))
  const childrenIds = (id: string) => [
    ...new Set(partnerFamilies(id).flatMap((f) => f.children.map((c) => c.person_id))),
  ]
  const walk = (start: string, step: (id: string) => Iterable<string>) => {
    const seen = new Set<string>()
    const queue = [start]
    while (queue.length) {
      for (const next of step(queue.shift()!)) {
        if (!seen.has(next)) {
          seen.add(next)
          queue.push(next)
        }
      }
    }
    return seen
  }
  const birthFamily = (id: string) =>
    childFamilies(id).find((f) => {
      const link = f.children.find((c) => c.person_id === id)!
      return link.relation1 === 'birth' || link.relation2 === 'birth'
    }) ?? null

  const slotOf = (family: ArchiveFamily, id: string) =>
    family.partner1_id === id ? 1 : family.partner2_id === id ? 2 : null
  const relationTo = (link: ArchiveChild, slot: number | null) =>
    (slot ?? 1) === 1 ? link.relation1 : link.relation2
  const birthParents = (id: string) =>
    childFamilies(id).flatMap((f) => {
      const link = f.children.find((c) => c.person_id === id)!
      return partnersOf(f).filter((p) => relationTo(link, slotOf(f, p)) === 'birth')
    })

  let generation = new Map<string, number>([[focus, 0]])
  let included = new Map<string, ArchiveFamily>()
  let total = 0
  const place = (id: string, level: number) => {
    if (!generation.has(id)) generation.set(id, level)
  }
  const include = (family: ArchiveFamily, level: number) => {
    if (!included.has(family.id)) included.set(family.id, family)
    for (const p of partnersOf(family)) place(p, level)
  }

  if (mode !== 'all') {
    const descend = (start: string, level: number, birthOnly: boolean) => {
      const queue: [string, number][] = [[start, level]]
      const seen = new Set([start])
      while (queue.length) {
        const [id, at] = queue.shift()!
        for (const family of partnerFamilies(id)) {
          const slot = slotOf(family, id)
          const children = family.children
            .filter((c) => !birthOnly || relationTo(c, slot) === 'birth')
            .map((c) => c.person_id)
          if (!children.length && id !== focus) continue
          include(family, at)
          if (at >= down) continue
          for (const child of children) {
            place(child, at + 1)
            if (!seen.has(child)) {
              seen.add(child)
              queue.push([child, at + 1])
            }
          }
        }
      }
    }
    for (const family of partnerFamilies(focus)) include(family, 0)
    const line: [string, number][] = []
    const queue: [string, number][] = [[focus, 0]]
    const seen = new Set([focus])
    while (queue.length) {
      const [id, level] = queue.shift()!
      line.push([id, level])
      if (level <= -up) continue
      for (const family of childFamilies(id)) {
        include(family, level - 1)
        for (const parent of partnersOf(family)) {
          if (!seen.has(parent)) {
            seen.add(parent)
            queue.push([parent, level - 1])
          }
        }
      }
    }
    descend(focus, 0, false)
    if (mode !== 'direct') {
      for (const [id, level] of line) {
        if (level <= -up) continue
        const own = childFamilies(id)
        for (const family of own) for (const c of family.children) place(c.person_id, level)
        const ownIds = new Set(own.map((f) => f.id))
        for (const parent of [...new Set(birthParents(id))].sort()) {
          for (const family of partnerFamilies(parent)) {
            if (ownIds.has(family.id)) continue
            const slot = slotOf(family, parent)
            const half = family.children.filter((c) => relationTo(c, slot) === 'birth')
            if (!half.length) continue
            include(family, level - 1)
            for (const c of half) place(c.person_id, level)
          }
        }
      }
    }
    if (mode === 'blood') for (const [id, level] of line) if (id !== focus) descend(id, level, true)
    total = generation.size
  } else {
    const queue = [focus]
    const reach = (id: string, level: number) => {
      if (generation.has(id)) return
      generation.set(id, level)
      queue.push(id)
    }
    while (queue.length) {
      const id = queue.shift()!
      const level = generation.get(id)!
      for (const family of partnerFamilies(id)) {
        if (!included.has(family.id)) included.set(family.id, family)
        for (const p of partnersOf(family)) reach(p, level)
        if (level < down) for (const c of family.children) reach(c.person_id, level + 1)
      }
      if (level > -up) {
        for (const family of childFamilies(id)) {
          if (!included.has(family.id)) included.set(family.id, family)
          for (const p of partnersOf(family)) reach(p, level - 1)
          for (const c of family.children) reach(c.person_id, level)
        }
      }
    }
    total = generation.size
    if (total > cap) {
      const kept = new Set([...generation.keys()].slice(0, cap))
      const nodes = [...included.values()].filter((f) => partnersOf(f).every((p) => kept.has(p)))
      const connected = new Set([focus])
      for (let changed = true; changed; ) {
        changed = false
        for (const family of nodes) {
          const members = [
            ...partnersOf(family),
            ...family.children.map((c) => c.person_id).filter((id) => kept.has(id)),
          ]
          if (members.some((m) => connected.has(m)) && members.some((m) => !connected.has(m))) {
            for (const m of members) connected.add(m)
            changed = true
          }
        }
      }
      generation = new Map([...generation].filter(([id]) => connected.has(id)))
      included = new Map(
        nodes
          .filter(
            (f) =>
              partnersOf(f).every((p) => connected.has(p)) &&
              (partnersOf(f).length > 0 || f.children.some((c) => connected.has(c.person_id))),
          )
          .map((f) => [f.id, f]),
      )
    }
  }

  // `direct`: the focus, its partners and their ancestors inside the window.
  const direct = new Set<string>([focus, ...partnerIds(focus).filter((id) => generation.has(id))])
  for (const queue = [...direct]; queue.length; ) {
    for (const parent of parentIds(queue.shift()!)) {
      if (generation.has(parent) && !direct.has(parent)) {
        direct.add(parent)
        queue.push(parent)
      }
    }
  }

  const byId = new Map(archive.people.map((p) => [p.id, p]))
  const inWindow = new Set(generation.keys())
  const moreUp: TreeInput['more_up'] = []
  const moreDown: TreeInput['more_down'] = []
  const missing: TreeInput['missing_parents'] = []
  for (const id of generation.keys()) {
    const hiddenUp = [...walk(id, parentIds)].filter((p) => !inWindow.has(p))
    if (hiddenUp.length && [...parentIds(id)].some((p) => !inWindow.has(p))) {
      moreUp.push({ person_id: id, hidden: hiddenUp.length })
    }
    const hiddenDown = [...walk(id, childrenIds)].filter((p) => !inWindow.has(p))
    if (hiddenDown.length && childrenIds(id).some((p) => !inWindow.has(p))) {
      moreDown.push({ person_id: id, hidden: hiddenDown.length })
    }
    const family = birthFamily(id)
    const lacking = family ? 2 - partnersOf(family).length : 2
    if (lacking) {
      missing.push({
        person_id: id,
        family_id: family?.id ?? null,
        missing: lacking,
        direct: direct.has(id),
      })
    }
  }
  return {
    focus_id: focus,
    total,
    people: [...generation].map(([id, level]) => ({
      id,
      given: byId.get(id)!.given,
      sex: byId.get(id)!.sex,
      generation: level,
    })),
    families: [...included.values()].map((family) => ({
      id: family.id,
      partner1_id: family.partner1_id,
      partner2_id: family.partner2_id,
      children: family.children
        .map((c, position) => ({ ...c, position }))
        .filter((c) => inWindow.has(c.person_id)),
      marriage: family.marriage,
      divorce: family.divorce,
      ended: family.divorce !== null,
    })),
    missing_parents: missing,
    more_up: moreUp,
    more_down: moreDown,
  }
}

/** Window `seed`: a fresh archive of 6–45 steps, a random focus, `up` 0–4, `down` 0–3 and
 * one of the four tree modes. */
export function fuzzWindow(seed: number): FuzzWindow {
  const rng = random(seed * 2654435761)
  const archive = new ArchiveBuilder(rng).build(6 + Math.floor(rng() * 40))
  const linked = archive.people.filter((p) =>
    archive.families.some(
      (f) => partnersOf(f).includes(p.id) || f.children.some((c) => c.person_id === p.id),
    ),
  )
  const focus = (linked.length ? linked : archive.people)[Math.floor(rng() * (linked.length || 1))]!
    .id
  const up = rng() < 0.4 ? 3 : Math.floor(rng() * 5)
  const down = rng() < 0.4 ? 2 : Math.floor(rng() * 4)
  // The mode comes from the seed, so the archives, focuses and bounds stay those of PR4.
  const mode = TREE_MODES[seed % TREE_MODES.length]!
  return { seed, focus, up, down, mode, archive, tree: windowOf(archive, focus, up, down, mode) }
}

// ---------------------------------------------------------------------------
// The layout invariants, as a list of violations ("class: detail").

const centre = (node: PlacedNode) => node.x + node.w / 2

function segmentsOf(layout: TreeLayout): Segment[] {
  return layout.connectors.flatMap((c) => [
    ...(c.join ? [c.join] : []),
    ...(c.stem ? [c.stem] : []),
    ...(c.bar ? [c.bar] : []),
    ...c.drops.map((d) => d.segment),
    ...c.links.flatMap((l) => l.segments),
  ])
}

export function layoutViolations(
  tree: TreeInput,
  layout: TreeLayout,
  o: TreeLayoutOptions,
): string[] {
  const found: string[] = []
  const fail = (kind: string, detail: string) => found.push(`${kind}: ${detail}`)
  const rowTop = (row: number) => row * (o.nodeH + o.gapY)
  // Newer generations on top: generation g in row -g, children above their parents.
  const flipped = layout.newerOnTop
  const rowOf = (generation: number) => (flipped ? -generation : generation)
  const visible = layout.nodes
  const near = (a: number, b: number) => Math.abs(a - b) < 0.005

  // No two boxes overlap, with at least the couple gap between neighbours in a row.
  const byRow = new Map<number, PlacedNode[]>()
  for (const node of visible) byRow.set(node.row, [...(byRow.get(node.row) ?? []), node])
  for (const row of byRow.values()) {
    const sorted = [...row].sort((a, b) => a.x - b.x)
    for (let i = 1; i < sorted.length; i++) {
      const gap = sorted[i]!.x - (sorted[i - 1]!.x + sorted[i - 1]!.w)
      if (gap < o.gapX - 0.01)
        fail('overlap', `${sorted[i - 1]!.key} / ${sorted[i]!.key} gap ${gap}`)
    }
  }

  // Every person once, in its generation row.
  const drawn = visible.filter((n) => n.kind === 'person').map((n) => n.personId!)
  const expected = tree.people.map((p) => p.id)
  if ([...drawn].sort().join() !== [...expected].sort().join()) {
    fail('every person once', `${drawn.length} drawn for ${expected.length}`)
  }
  for (const person of tree.people) {
    const node = layout.personNode.get(person.id)
    if (!node) continue
    if (node.row !== person.generation || node.y !== rowTop(rowOf(person.generation))) {
      fail('generation rows', `${node.key} in row ${node.row}, generation ${person.generation}`)
    }
    if (node.w !== o.nodeW || node.h !== o.nodeH) fail('node size', node.key)
  }

  const byKey = new Map(visible.map((n) => [n.key, n]))
  for (const connector of layout.connectors) {
    // Every child hangs from its family's bar (or straight below the stem), in the next row
    // (above it when newer generations are on top).
    for (const drop of connector.drops) {
      const child = byKey.get(drop.key)
      if (!child) {
        fail('children under their bar', `${connector.familyId}: no node ${drop.key}`)
        continue
      }
      const barY = drop.segment.y1
      const edge = flipped ? child.y + child.h : child.y
      const ok =
        near(drop.segment.x1, centre(child)) &&
        drop.segment.y2 === edge &&
        (flipped ? barY > edge : barY < edge) &&
        (connector.bar
          ? connector.bar.y1 === barY &&
            centre(child) >= connector.bar.x1 - 0.01 &&
            centre(child) <= connector.bar.x2 + 0.01
          : !!connector.stem && near(connector.stem.x1, centre(child)))
      if (!ok) fail('children under their bar', `${connector.familyId} → ${drop.key}`)
    }
    // Partners of a family are neighbours: nothing sits between them.
    if (connector.join) {
      const { x1, x2, y1 } = connector.join
      const between = visible.filter(
        (n) => n.y < y1 && n.y + n.h > y1 && n.x + n.w > x1 + 0.01 && n.x < x2 - 0.01,
      )
      if (between.length) fail('partners adjacent', `${connector.familyId}: ${between[0]!.key}`)
    }
  }

  // Connectors are orthogonal and never run through a node.
  for (const s of segmentsOf(layout)) {
    if (!(s.x1 === s.x2 || s.y1 === s.y2)) fail('orthogonal', JSON.stringify(s))
    const [lx, hx] = [Math.min(s.x1, s.x2), Math.max(s.x1, s.x2)]
    const [ly, hy] = [Math.min(s.y1, s.y2), Math.max(s.y1, s.y2)]
    for (const n of visible) {
      if (lx < n.x + n.w - 0.5 && hx > n.x + 0.5 && ly < n.y + n.h - 0.5 && hy > n.y + 0.5) {
        fail('connector through a node', `${JSON.stringify(s)} through ${n.key}`)
      }
    }
  }

  // Bars in one gap never overlap each other.
  const bars = layout.connectors.flatMap((c) => (c.bar ? [{ id: c.familyId, bar: c.bar }] : []))
  for (let i = 0; i < bars.length; i++) {
    for (let j = i + 1; j < bars.length; j++) {
      const a = bars[i]!.bar
      const b = bars[j]!.bar
      if (a.y1 !== b.y1) continue
      if (Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1) >= 0) {
        fail('overlapping bars', `${bars[i]!.id} / ${bars[j]!.id}`)
      }
    }
  }

  // Bars stay inside their gap: between the parents' row and the children's.
  for (const { id, bar } of bars) {
    const row = Math.floor(bar.y1 / (o.nodeH + o.gapY))
    if (bar.y1 <= rowTop(row) + o.nodeH || bar.y1 >= rowTop(row + 1)) fail('bar inside its gap', id)
  }

  // A ghost slot stands for missing parents: above its person, below when flipped.
  for (const ghost of visible.filter((n) => n.kind === 'ghost')) {
    const child = ghost.personId ? layout.personNode.get(ghost.personId) : undefined
    if (child && child.row !== ghost.row + 1)
      fail('ghost beside the parents', `${ghost.key} row ${ghost.row}`)
    if (child && (flipped ? ghost.y < child.y : ghost.y > child.y))
      fail('ghost on the parents side', ghost.key)
  }

  for (const crossing of ghostCrossings(layout)) fail('ghost line crosses a bar', crossing)
  return found
}

/** The line of a ghost slot (the stem of a ghost standing for both parents, or the stem
 * between a single parent and the ghost of the other) crossing another family's children
 * bar, in any gap. */
export function ghostCrossings(layout: TreeLayout): string[] {
  const ghosts = layout.nodes.filter((n) => n.kind === 'ghost')
  const touchesGhost = (join: Segment) =>
    ghosts.some(
      (g) =>
        join.y1 > g.y &&
        join.y1 < g.y + g.h &&
        (Math.abs(join.x1 - (g.x + g.w)) < 0.01 || Math.abs(join.x2 - g.x) < 0.01),
    )
  const hangsFromGhost = (stem: Segment) =>
    ghosts.some(
      (g) =>
        Math.abs(stem.y1 - (layout.newerOnTop ? g.y : g.y + g.h)) < 0.01 &&
        stem.x1 > g.x &&
        stem.x1 < g.x + g.w,
    )
  const ghostFamilies = new Set(
    layout.connectors
      .filter(
        (c) => (c.join && touchesGhost(c.join)) || (!c.join && c.stem && hangsFromGhost(c.stem)),
      )
      .map((c) => c.familyId),
  )
  return barCrossings(layout)
    .filter((c) => ghostFamilies.has(c.line))
    .map((c) => `${c.line} crosses the bar of ${c.bar}`)
}

/** Solid vertical connectors (a family's stem or a drop to a child) crossing the solid
 * children bar of another family: `line` crosses the bar of `bar` at height `y`. */
function barCrossings(layout: TreeLayout): { line: string; bar: string; y: number }[] {
  const found: { line: string; bar: string; y: number }[] = []
  const verticals = layout.connectors.flatMap((c) =>
    [...(c.stem && !c.stem.dashed ? [c.stem] : []), ...c.drops.map((d) => d.segment)].map(
      (segment) => ({ id: c.familyId, segment }),
    ),
  )
  for (const c of layout.connectors) {
    const bar = c.bar
    if (!bar) continue
    for (const { id, segment } of verticals) {
      if (id === c.familyId) continue
      const [ly, hy] = [Math.min(segment.y1, segment.y2), Math.max(segment.y1, segment.y2)]
      if (
        segment.x1 > bar.x1 + 0.5 &&
        segment.x1 < bar.x2 - 0.5 &&
        bar.y1 > ly + 0.5 &&
        bar.y1 < hy - 0.5
      ) {
        found.push({ line: id, bar: c.familyId, y: bar.y1 })
      }
    }
  }
  return found
}
