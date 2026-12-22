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
  /** The birth date's sort key, or null for a person without one (about one in five). */
  born: number | null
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

/** A birth date for person `n` of archive level `level`, taken from `n` alone so the archives
 * (drawn from the seed's stream) stay the same: about 27 years a generation, a few years
 * apart, one person in five undated. */
function birthKey(n: number, level: number): number | null {
  const h = Math.imul(n ^ 0x9e3779b9, 0x85ebca6b) >>> 0
  if (h % 5 === 0) return null
  const year = 1950 + level * 27 + ((h >>> 3) % 15) - 7
  return year * 400 + ((h >>> 8) % 365)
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
    this.people.push({ id, given: `P${n}`, sex, born: birthKey(n, level) })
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
      birth: byId.get(id)!.born === null ? null : { date: { sort_key: byId.get(id)!.born } },
      generation: level,
    })),
    families: [...included.values()].map((family) => ({
      id: family.id,
      partner1_id: family.partner1_id,
      partner2_id: family.partner2_id,
      children: family.children
        .map((c, position) => ({ ...c, position }))
        .filter((c) => inWindow.has(c.person_id)),
      kind: kindOf(family.id),
      marriage: family.marriage,
      divorce: family.divorce,
      ended: family.divorce !== null,
    })),
    missing_parents: missing,
    more_up: moreUp,
    more_down: moreDown,
  }
}

/** The family's kind, from its id alone so the archives stay the same from run to run: three in five
 * married, one partners, one unknown (a marriage date then makes it a married couple's line). */
function kindOf(id: string): 'married' | 'partners' | 'unknown' {
  let sum = 0
  for (const char of id) sum = (sum * 31 + char.charCodeAt(0)) % 9973
  return (['married', 'married', 'married', 'partners', 'unknown'] as const)[sum % 5]!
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
  // The mode comes from the seed, so the archives, focuses and bounds stay the same from run to run.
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
  // Newer generations on top: generation g in row -g, children above their parents.
  const flipped = layout.newerOnTop
  const rowOf = (generation: number) => (flipped ? -generation : generation)
  const visible = layout.nodes
  const near = (a: number, b: number) => Math.abs(a - b) < 0.005
  // Rows of cards (pills are shorter): one top per row, in row order down the screen
  // (mirrored when flipped), at least a card and a gap apart; a crowded gap may be taller.
  const tops = new Map<number, number>()
  for (const node of visible.filter((n) => n.h === o.nodeH)) {
    const top = tops.get(node.row)
    if (top === undefined) tops.set(node.row, node.y)
    else if (top !== node.y) fail('generation rows', `${node.key} off its row's top`)
  }
  const rows = [...tops].sort((a, b) => a[0] - b[0])
  for (let i = 1; i < rows.length; i++) {
    const [[upper, a], [lower, b]] = [rows[i - 1]!, rows[i]!]
    const apart = flipped ? a - b : b - a
    if (apart < (o.nodeH + o.gapY) * (lower - upper) - 0.005)
      fail('generation rows', `rows ${upper} and ${lower} ${apart} apart`)
  }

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
    if (node.row !== person.generation) {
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

  // A gap is no taller than its drawn lanes need: the highest lane under the
  // marriage labels (0.36 of the gap), lanes a bridge, 2 px of strokes and the air apart, and
  // the lowest one a bridge and the air above the next row.
  const air = o.gapY / 14
  const room =
    o.gapY - Math.round(o.gapY * 0.36) - Math.max(5, Math.round(o.gapY / 9), o.jump + 1 + air)
  const laneYs = layout.connectors.flatMap((c) => [
    ...(c.bar ? [c.bar.y1] : []),
    ...c.links.map((l) => l.segments[0]!.y1),
  ])
  for (let i = 1; i < rows.length; i++) {
    const [[upper, a], [lower, b]] = [rows[i - 1]!, rows[i]!]
    if (lower !== upper + 1) continue
    const [from, to] = [Math.min(a, b) + o.nodeH, Math.max(a, b)]
    const n = new Set(laneYs.filter((y) => y > from && y < to)).size
    const need = Math.max(0, Math.ceil((n - 1) * (o.jump + 2 + air) - room - 1e-6))
    if (to - from > o.gapY + need + 0.005)
      fail('gap no taller than its lanes', `rows ${upper} and ${lower}: ${n} lanes, ${to - from}`)
  }

  // Bars stay inside a gap, clear of every row of cards (the parents' row may hold none: the
  // room kept for ancestors).
  for (const { id, bar } of bars) {
    if (rows.some(([, y]) => bar.y1 >= y && bar.y1 <= y + o.nodeH)) fail('bar inside its gap', id)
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
  for (const key of unconnectedCards(tree, layout)) fail('joined to the focus by lines', key)
  found.push(...lineStyleViolations(tree, layout))
  found.push(...familyRunViolations(tree, layout, o))
  return found
}

/** The children of one family in birth order: dated ones by date in the places the dated
 * children hold, undated ones where the family lists them. */
function birthOrder(tree: TreeInput, familyId: string): string[] {
  const family = tree.families.find((f) => f.id === familyId)!
  const born = new Map(tree.people.map((p) => [p.id, p.birth?.date?.sort_key ?? null]))
  const listed = [...family.children].sort((a, b) => a.position - b.position)
  const key = (id: string) => born.get(id) ?? null
  const dated = listed
    .filter((c) => key(c.person_id) !== null)
    .sort((a, b) => key(a.person_id)! - key(b.person_id)! || a.position - b.position)
  let next = 0
  return listed.map((c) => (key(c.person_id) === null ? c : dated[next++]!).person_id)
}

/**
 * The families of the focus's blood (its birth ancestors and everyone descending from them by
 * birth), whose children all stand in their generation's row:
 *
 * - siblings together: the children of one family form one run in their row, with only
 *   their own partners (anyone joined to them by a couple line) inside it; an ancestor two
 *   or more generations up may stand apart from its brothers and sisters, at the run's end
 *   (an inner grandparent's run reaches round its partner's relatives);
 * - birth order: the run is in birth order, the focus at its own place; ancestors stand at
 *   the inner end, next to their partner;
 * - stem over the run: a couple's stem stands over its children's run (their blocks), or
 *   another couple of its row stands over that run and presses it aside; either way nothing
 *   stands between the stem and the run;
 * - sides: the father's relatives and the mother's never interleave in any row (unless the
 *   parents are related to each other).
 */
function familyRunViolations(tree: TreeInput, layout: TreeLayout, o: TreeLayoutOptions): string[] {
  const found: string[] = []
  const fail = (kind: string, detail: string) => found.push(`${kind}: ${detail}`)
  const focus = tree.focus_id
  if (!focus || !layout.personNode.has(focus)) return found
  const people = new Map(tree.people.map((p) => [p.id, p]))
  const childOf = new Map<string, TreeInput['families']>()
  const partnerIn = new Map<string, TreeInput['families']>()
  for (const f of tree.families) {
    for (const c of f.children) childOf.set(c.person_id, [...(childOf.get(c.person_id) ?? []), f])
    for (const p of [f.partner1_id, f.partner2_id]) {
      if (p && people.has(p)) partnerIn.set(p, [...(partnerIn.get(p) ?? []), f])
    }
  }
  const walk = (start: string[], step: (id: string) => string[]) => {
    const seen = new Set<string>()
    const queue = [...start]
    for (const id of queue) {
      if (seen.has(id)) continue
      seen.add(id)
      queue.push(...step(id))
    }
    return seen
  }
  const parentsOf = (id: string) =>
    (childOf.get(id) ?? []).flatMap((f) =>
      [f.partner1_id, f.partner2_id].filter((p): p is string => !!p && people.has(p)),
    )
  const childrenOf = (id: string) =>
    (partnerIn.get(id) ?? []).flatMap((f) =>
      f.children.map((c) => c.person_id).filter((c) => people.has(c)),
    )
  const pedigree = walk([focus], parentsOf)
  // Blood: birth ancestors and everyone descending from them by birth.
  const birthLinks = tree.families.flatMap((f) =>
    f.children.flatMap((c) =>
      (
        [
          [f.partner1_id, c.relation1],
          [f.partner2_id, c.relation2],
        ] as const
      )
        .filter(([p, relation]) => p && people.has(p) && relation === 'birth')
        .map(([p]) => ({ parent: p!, child: c.person_id })),
    ),
  )
  const blood = walk(
    [...walk([focus], (id) => birthLinks.filter((l) => l.child === id).map((l) => l.parent))],
    (id) => birthLinks.filter((l) => l.parent === id).map((l) => l.child),
  )
  const tangled = tangledPeople(tree)

  const nodes = layout.nodes.filter((n) => n.kind !== 'pill')
  const byKey = new Map(nodes.map((n) => [n.key, n]))
  const rows = new Map<number, PlacedNode[]>()
  for (const n of nodes) rows.set(n.row, [...(rows.get(n.row) ?? []), n])
  for (const row of rows.values()) row.sort((a, b) => a.x - b.x)
  // Couple chains: nodes joined by couple lines, as components.
  const component = new Map<string, string>()
  const find = (key: string): string => {
    const up = component.get(key) ?? key
    if (up === key) return key
    const root = find(up)
    component.set(key, root)
    return root
  }
  for (const c of layout.connectors) {
    if (!c.join) continue
    const row = nodes.filter((n) => n.y < c.join!.y1 && n.y + n.h > c.join!.y1)
    const left = row.find((n) => Math.abs(n.x + n.w - c.join!.x1) < 0.01)
    const right = row.find((n) => Math.abs(n.x - c.join!.x2) < 0.01)
    if (left && right) component.set(find(left.key), find(right.key))
  }
  const familyById = new Map(tree.families.map((f) => [f.id, f]))
  /** The nodes a family's lines leave from: the couple, or the single parent above the stem. */
  const parentNodes = (c: TreeLayout['connectors'][number]): PlacedNode[] => {
    if (c.join) {
      const { x1, x2, y1 } = c.join
      return nodes.filter(
        (n) =>
          n.y < y1 &&
          n.y + n.h > y1 &&
          (Math.abs(n.x + n.w - x1) < 0.01 || Math.abs(n.x - x2) < 0.01),
      )
    }
    if (!c.stem) return []
    const { x1, y1 } = c.stem
    return nodes.filter(
      (n) =>
        n.x < x1 &&
        n.x + n.w > x1 &&
        (Math.abs(n.y + n.h - y1) < 0.01 || Math.abs(n.y - y1) < 0.01),
    )
  }
  // Ancestors two or more generations up, and a family's children who are both on the line
  // (a parent and a step-parent who are siblings), stand by their partners.
  const relaxedIn = (kids: PlacedNode[]) => {
    const line = kids.filter(
      (n) => n.kind === 'person' && n.personId !== focus && pedigree.has(n.personId!),
    )
    return (n: PlacedNode) =>
      line.includes(n) && (line.length > 1 || people.get(n.personId!)!.generation <= -2)
  }

  for (const c of layout.connectors) {
    const family = familyById.get(c.familyId)
    if (!family || !c.drops.length) continue
    const kids = c.drops
      .map((d) => byKey.get(d.key))
      .filter((n): n is PlacedNode => !!n && (n.kind === 'person' || n.kind === 'ref'))
    if (!kids.length || !kids.some((n) => blood.has(n.personId!))) continue
    // A child in several families (adopted, step, foster) hangs under one of them, with
    // dashed links to the others: those families' runs are drawn around it as they can.
    if (family.children.some((child) => (childOf.get(child.person_id) ?? []).length > 1)) continue
    const members = [
      family.partner1_id,
      family.partner2_id,
      ...family.children.map((c) => c.person_id),
    ]
    if (members.some((id) => id && tangled.has(id))) continue
    // ... and runs of people married into one.
    const tangledChains = new Set(
      nodes.filter((n) => n.personId && tangled.has(n.personId)).map((n) => find(n.key)),
    )
    if (kids.some((n) => tangledChains.has(find(n.key)))) continue
    // Pedigree loops and odd generations (a child drawn as a reference a row away from its
    // generation) are drawn as references wherever they fall; the runs are about the rest.
    // A node's row is its generation in both orientations (only the heights are mirrored).
    const generation = kids[0]!.row
    if (kids.some((n) => people.get(n.personId!)!.generation !== generation)) continue
    const row = rows.get(kids[0]!.row)!
    // A run holds the children's blocks: everyone joined to them by couple lines, and their
    // further marriages beside them (a reference node with the next partner).
    const runOf = (ids: Set<string>) => {
      // Partners' further marriages too: a reference of a partner with their next partner.
      const comps = new Set<string>()
      for (let grew = true; grew; ) {
        grew = false
        for (const n of row) {
          if (!n.personId || !ids.has(n.personId) || comps.has(find(n.key))) continue
          comps.add(find(n.key))
          grew = true
          for (const m of row) if (find(m.key) === find(n.key) && m.personId) ids.add(m.personId)
        }
      }
      return comps
    }
    const own = runOf(new Set(kids.map((n) => n.personId!)))
    const inRun = (n: PlacedNode) => own.has(find(n.key))
    const name = `${family.id} in row ${kids[0]!.row}`

    // Siblings together.
    const relaxed = relaxedIn(kids)
    const core = kids.filter((n) => !relaxed(n))
    if (core.length) {
      const [from, to] = [Math.min(...core.map((n) => n.x)), Math.max(...core.map((n) => n.x))]
      const strangers = row.filter((n) => n.x > from && n.x < to && !inRun(n))
      if (strangers.length) fail('siblings together', `${name}: ${strangers[0]!.key}`)
      for (const n of kids.filter(relaxed)) {
        if (n.x > from && n.x < to) fail('siblings together', `${name}: ancestor ${n.key} inside`)
      }
    }

    // Birth order, the focus at its own place, ancestors at an end.
    const drawnOrder = [...kids]
      .sort((a, b) => a.x - b.x)
      .map((n) => n.personId!)
      .filter((id) => id === focus || !pedigree.has(id))
    const expected = birthOrder(tree, family.id).filter((id) => drawnOrder.includes(id))
    if (drawnOrder.join() !== expected.join()) fail('birth order', name)

    // The stem over the run (a run of references only is drawn in full elsewhere).
    if (!c.stem || kids.every((n) => n.kind === 'ref')) continue
    const s = c.stem.x1
    const block = row.filter(inRun)
    const [left, right] = [
      Math.min(...block.map((n) => n.x)),
      Math.max(...block.map((n) => n.x + n.w)),
    ]
    if (s >= left - 0.5 && s <= right + 0.5) continue
    // The other families of the parents' couple chains (a parent's other marriages, their
    // partners' others, wherever a parent is drawn) hang from the same people: their runs may
    // stand between.
    // (closed over references: a parent's marriage drawn further along is the same person).
    const parentIds = new Set(parentNodes(c).map((n) => n.personId))
    const chain = new Set<string>()
    for (let grew = true; grew; ) {
      grew = false
      for (const n of nodes) {
        if (!n.personId || !parentIds.has(n.personId) || chain.has(find(n.key))) continue
        chain.add(find(n.key))
        grew = true
        for (const m of nodes) if (find(m.key) === find(n.key)) parentIds.add(m.personId)
      }
    }
    const halfRuns = runOf(
      new Set(
        layout.connectors
          .filter((other) => other !== c && parentNodes(other).some((n) => chain.has(find(n.key))))
          .flatMap((other) => other.drops.map((d) => byKey.get(d.key)?.personId))
          .filter((id): id is string => !!id),
      ),
    )
    const between = row.filter(
      (n) =>
        !inRun(n) &&
        !halfRuns.has(find(n.key)) &&
        n.x + n.w > Math.min(s, left) + 0.5 &&
        n.x < Math.max(s, right) - 0.5 &&
        (s < left ? n.x < left : n.x + n.w > right),
    )
    if (between.length) fail('nothing between stem and run', `${name}: ${between[0]!.key}`)
    // Pressed aside "where the row allows": another couple of the parents' row stands over
    // the run (between this couple and the far end of its children)...
    const parentsRow = rows.get(kids[0]!.row - 1) ?? []
    const couple = new Set(parentNodes(c).map((n) => find(n.key)))
    const coupleNodes = parentsRow.filter((n) => couple.has(find(n.key)))
    const [cl, cr] = [
      Math.min(...coupleNodes.map((n) => n.x)),
      Math.max(...coupleNodes.map((n) => n.x + n.w)),
    ]
    const [from, to] = s < left ? [Math.max(cr, left), right] : [left, Math.min(cl, right)]
    const taken = parentsRow.some(
      (n) => !couple.has(find(n.key)) && n.x < to - 0.5 && n.x + n.w > from + 0.5,
    )
    // ... or the runs of the couple chain's other families stand between (a parent's
    // children with another partner, pressing this run aside).
    const pressed = row.some(
      (n) =>
        halfRuns.has(find(n.key)) &&
        !inRun(n) &&
        (s < left
          ? n.x + n.w <= left + 0.5 && n.x + n.w > s - o.unitGap - 1
          : n.x >= right - 0.5 && n.x < s + o.unitGap + 1),
    )
    // ... or the couple's own chain (a parent's other marriages) reaches over the run ...
    const over = cr > left + 0.5 && cl < right - 0.5
    // ... or the run's family block (the run and everything hanging below it) is pressed
    // aside in some row by the block next to it.
    let blocked = false
    if (!taken && !pressed && !over) {
      const block = new Set(row.filter(inRun).map((n) => n.key))
      for (let grew = true; grew; ) {
        grew = false
        for (const other of layout.connectors) {
          if (!parentNodes(other).some((n) => block.has(n.key))) continue
          for (const d of other.drops) {
            const n = byKey.get(d.key)
            if (!n) continue
            for (const m of nodes) {
              if (m.row === n.row && find(m.key) === find(n.key) && !block.has(m.key)) {
                block.add(m.key)
                grew = true
              }
            }
          }
        }
      }
      const byRow = new Map<number, PlacedNode[]>()
      for (const key of block) {
        const n = byKey.get(key)!
        byRow.set(n.row, [...(byRow.get(n.row) ?? []), n])
      }
      blocked = [...byRow].some(([r, list]) => {
        const edge =
          s < left ? Math.min(...list.map((n) => n.x)) : Math.max(...list.map((n) => n.x + n.w))
        // "+N" pills take their place in a row too.
        return layout.nodes
          .filter((n) => n.row === r)
          .some(
            (n) =>
              !block.has(n.key) &&
              (s < left
                ? n.x + n.w <= edge + 0.5 && edge - (n.x + n.w) <= o.unitGap + 1
                : n.x >= edge - 0.5 && n.x - edge <= o.unitGap + 1),
          )
      })
    }
    // ... or the couple's block (the couple and everyone above it) is pressed toward the run
    // in some row by the block next to it: room for its own ancestors.
    let raised = false
    if (!taken && !pressed && !over && !blocked) {
      const block = new Set(coupleNodes.map((n) => n.key))
      for (let grew = true; grew; ) {
        grew = false
        for (const other of layout.connectors) {
          if (!other.drops.some((d) => block.has(d.key))) continue
          for (const n of parentNodes(other)) {
            for (const m of nodes) {
              if (m.row === n.row && find(m.key) === find(n.key) && !block.has(m.key)) {
                block.add(m.key)
                grew = true
              }
            }
          }
        }
      }
      for (const g of layout.nodes.filter((n) => n.kind === 'ghost' || n.kind === 'pill')) {
        const child = g.personId ? layout.personNode.get(g.personId) : undefined
        if (child && block.has(child.key)) block.add(g.key)
      }
      const byRow = new Map<number, PlacedNode[]>()
      for (const n of layout.nodes)
        if (block.has(n.key)) byRow.set(n.row, [...(byRow.get(n.row) ?? []), n])
      raised = [...byRow].some(([r, list]) => {
        const toward = s < left
        const edge = toward
          ? Math.max(...list.map((n) => n.x + n.w))
          : Math.min(...list.map((n) => n.x))
        return layout.nodes.some(
          (n) =>
            n.row === r &&
            !block.has(n.key) &&
            (toward
              ? n.x >= edge - 0.5 && n.x - edge <= o.unitGap + 1
              : n.x + n.w <= edge + 0.5 && edge - (n.x + n.w) <= o.unitGap + 1),
        )
      })
    }
    if (!taken && !pressed && !over && !blocked && !raised) {
      fail('stem over the run', `${name}: stem ${s} run ${left}–${right}`)
    }
  }

  // The father's relatives and the mother's on their own sides.
  const parents = (childOf.get(focus) ?? []).find((f) =>
    layout.connectors.some(
      (c) =>
        c.familyId === f.id && c.drops.some((d) => d.key === layout.personNode.get(focus)!.key),
    ),
  )
  const [a, b] = [parents?.partner1_id, parents?.partner2_id]
  const related = (x: string, y: string) => {
    const up = walk([x], parentsOf)
    return [...walk([y], parentsOf)].some((p) => up.has(p))
  }
  // The sides of a line with adoptive or step parents somewhere are drawn as they can be.
  const several = [...pedigree].some((id) => (childOf.get(id) ?? []).length > 1 || tangled.has(id))
  if (
    a &&
    b &&
    layout.personNode.has(a) &&
    layout.personNode.has(b) &&
    !related(a, b) &&
    !several
  ) {
    const line = (id: string) => {
      const others = walk(
        [...walk([id], parentsOf)].filter((p) => p !== id),
        childrenOf,
      )
      return new Set([...others, id].filter((p) => !walk([a, b], childrenOf).has(p) || p === id))
    }
    const [sideA, sideB] = [line(a), line(b)]
    // Adoptive and step parents (and theirs) stand by the couple they belong to, wherever.
    const own = new Set([...walk([a], parentsOf), ...walk([b], parentsOf)])
    for (const id of pedigree) {
      if (own.has(id)) continue
      sideA.delete(id)
      sideB.delete(id)
    }
    for (const id of [...sideA]) {
      if (!sideB.has(id)) continue
      sideA.delete(id)
      sideB.delete(id)
    }
    // A marriage joining the two sides (someone with a partner on each, or a couple of one
    // from each) puts its families where the marriage is: the sides are not apart then.
    const partnersOf = (id: string) =>
      (partnerIn.get(id) ?? []).flatMap((f) =>
        [f.partner1_id, f.partner2_id].filter((p): p is string => !!p && p !== id),
      )
    const bridged = [...people.keys()].some((id) => {
      const mates = [id, ...partnersOf(id)]
      return mates.some((m) => sideA.has(m)) && mates.some((m) => sideB.has(m))
    })
    // Someone married into the other side stands beside their partner.
    for (const [mine, theirs] of [
      [sideA, sideB],
      [sideB, sideA],
    ] as const) {
      const across = new Set(
        nodes.filter((n) => n.personId && theirs.has(n.personId)).map((n) => find(n.key)),
      )
      for (const n of nodes) {
        if (n.personId && mine.has(n.personId) && across.has(find(n.key))) mine.delete(n.personId)
      }
    }
    const aLeft = layout.personNode.get(a)!.x < layout.personNode.get(b)!.x
    for (const [row, list] of bridged ? [] : rows) {
      const xs = (set: Set<string>) =>
        list.filter((n) => n.kind === 'person' && set.has(n.personId!)).map((n) => n.x)
      const [xa, xb] = [xs(sideA), xs(sideB)]
      if (!xa.length || !xb.length) continue
      const ok = aLeft ? Math.max(...xa) < Math.min(...xb) : Math.max(...xb) < Math.min(...xa)
      if (!ok) fail('sides', `row ${row}: ${parents!.id}`)
    }
  }
  return found
}

/** Pedigree loops: a couple who are related (one the other's ancestor, or sharing an ancestor
 * or a family as children), a couple across generations, or a child a generation away from its
 * parents' next. Their people are drawn once, with references wherever else they belong, so
 * runs and sides around them are drawn as they can be. */
function tangledPeople(tree: TreeInput): Set<string> {
  const people = new Map(tree.people.map((p) => [p.id, p]))
  const childOf = new Map<string, TreeInput['families']>()
  for (const f of tree.families) {
    for (const c of f.children) childOf.set(c.person_id, [...(childOf.get(c.person_id) ?? []), f])
  }
  const parentsOf = (id: string) =>
    (childOf.get(id) ?? []).flatMap((f) =>
      [f.partner1_id, f.partner2_id].filter((p): p is string => !!p && people.has(p)),
    )
  const tangled = new Set<string>()
  for (const f of tree.families) {
    const [p, q] = [f.partner1_id, f.partner2_id]
    if (!p || !q || !people.has(p) || !people.has(q)) continue
    const up = (id: string) => {
      const found = new Set<string>()
      const queue = [id]
      for (const x of queue) {
        if (found.has(x)) continue
        found.add(x)
        queue.push(...parentsOf(x))
      }
      for (const x of [...found]) for (const g of childOf.get(x) ?? []) found.add(`family:${g.id}`)
      return found
    }
    const [a, b] = [up(p), up(q)]
    const related = a.has(q) || b.has(p) || [...a].some((x) => x !== p && b.has(x))
    if (related || people.get(p)!.generation !== people.get(q)!.generation) {
      tangled.add(p)
      tangled.add(q)
    }
  }
  // Odd generations: a child reached a generation away from its parents' next one (or, with
  // no parent in the window, from its brothers' and sisters').
  for (const f of tree.families) {
    const parents = [f.partner1_id, f.partner2_id].filter((p): p is string => !!p && people.has(p))
    const kids = f.children.filter((c) => people.has(c.person_id))
    if (!parents.length && new Set(kids.map((c) => people.get(c.person_id)!.generation)).size > 1) {
      for (const c of kids) tangled.add(c.person_id)
    }
    for (const c of f.children) {
      const child = people.get(c.person_id)
      if (!child || parents.every((p) => people.get(p)!.generation === child.generation - 1))
        continue
      tangled.add(c.person_id)
      for (const p of parents) tangled.add(p)
    }
  }
  return tangled
}

/** The cards not joined to the focus by lines: couple lines, a family's lines from its
 * parents to each child's card (drops, and links to a child drawn elsewhere). A reference
 * card is its person (it stands beside a partner, as a further marriage or a cousin married
 * into the other side), except a reference hanging as a child: then its family's lines do
 * not reach the person's own card, which only a pedigree loop may leave so (the child or a
 * parent in a loop, the family drawn a row off). A group holding someone of a loop may stand
 * apart. */
export function unconnectedCards(tree: TreeInput, layout: TreeLayout): string[] {
  const focus = tree.focus_id
  const focusNode = focus ? layout.personNode.get(focus) : undefined
  if (!focusNode) return []
  const tangled = tangledPeople(tree)
  const nodes = layout.nodes.filter(
    (n) => n.kind === 'person' || n.kind === 'ref' || n.kind === 'ghost',
  )
  const byKey = new Map(nodes.map((n) => [n.key, n]))
  const up = new Map<string, string>()
  const find = (key: string): string => {
    const next = up.get(key) ?? key
    if (next === key) return key
    const root = find(next)
    up.set(key, root)
    return root
  }
  const union = (a: string, b: string) => up.set(find(a), find(b))
  const families = new Map(tree.families.map((f) => [f.id, f]))
  /** Child references, and whether their family is in a pedigree loop. */
  const childRefs = new Map<string, boolean>()
  for (const c of layout.connectors) {
    const parents: PlacedNode[] = []
    if (c.join) {
      const { x1, x2, y1 } = c.join
      parents.push(
        ...nodes.filter(
          (n) =>
            n.y < y1 &&
            n.y + n.h > y1 &&
            (Math.abs(n.x + n.w - x1) < 0.01 || Math.abs(n.x - x2) < 0.01),
        ),
      )
    } else if (c.stem) {
      const { x1, y1 } = c.stem
      parents.push(
        ...nodes.filter(
          (n) =>
            n.x < x1 &&
            n.x + n.w > x1 &&
            (Math.abs(n.y + n.h - y1) < 0.01 || Math.abs(n.y - y1) < 0.01),
        ),
      )
    }
    const children = [...c.drops, ...c.links].map((d) => d.key).filter((key) => byKey.has(key))
    const family = families.get(c.familyId)
    const looped = [family?.partner1_id, family?.partner2_id].some((p) => !!p && tangled.has(p))
    for (const key of children) if (byKey.get(key)!.kind === 'ref') childRefs.set(key, looped)
    const members = [...parents.map((n) => n.key), ...children]
    for (const key of members.slice(1)) union(members[0]!, key)
  }
  for (const n of nodes) {
    if (n.kind !== 'ref' || !n.personId) continue
    const own = layout.personNode.get(n.personId)
    if (own && ((childRefs.get(n.key) ?? true) || tangled.has(n.personId))) union(n.key, own.key)
  }
  // A group around a pedigree loop may stand apart: its people are drawn where they fall.
  const looped = new Set(
    nodes.filter((n) => n.personId && tangled.has(n.personId)).map((n) => find(n.key)),
  )
  const home = find(focusNode.key)
  return nodes
    .filter((n) => n.kind !== 'ghost' && find(n.key) !== home && !looped.has(find(n.key)))
    .map((n) => n.key)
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

// ---------------------------------------------------------------------------
// Koseki line styles.

/** A married couple's line is double unless the marriage ended (dashed then); partners' and
 * unknown ones without a marriage date are single. A child's drop is single when a partner of
 * the family is their parent by birth or of unknown relation, double when none is and one
 * adopted or fosters them (quiet when fostered only), and a quiet single line for a step link
 * only (with no partner known, either relation counts). A dashed or plain
 * link to a child drawn elsewhere has the drop's style on its last (vertical) part. */
function lineStyleViolations(tree: TreeInput, layout: TreeLayout): string[] {
  const found: string[] = []
  const families = new Map(tree.families.map((f) => [f.id, f]))
  const byKey = new Map(layout.nodes.map((n) => [n.key, n]))
  for (const c of layout.connectors) {
    const family = families.get(c.familyId)
    if (!family) continue
    if (c.join) {
      const married =
        !family.ended &&
        (family.kind === 'married' || (family.kind !== 'partners' && !!family.marriage))
      if (!!c.join.double !== married) found.push(`marriage line: ${c.familyId}`)
      if (!!c.join.dashed !== family.ended) found.push(`ended marriage dashed: ${c.familyId}`)
    }
    const relationsOf = (personId: string | null) => {
      const link = family.children.find((child) => child.person_id === personId)
      if (!link) return null
      const relations: string[] = []
      if (family.partner1_id) relations.push(link.relation1)
      if (family.partner2_id) relations.push(link.relation2)
      if (!relations.length) relations.push(link.relation1, link.relation2)
      return relations
    }
    const styleOf = (personId: string | null) => {
      const relations = relationsOf(personId)
      if (!relations) return null
      if (relations.some((r) => r === 'birth' || r === 'unknown')) return 'birth'
      return relations.some((r) => r === 'adopted' || r === 'foster') ? 'adopted' : 'step'
    }
    const check = (what: string, personId: string | null, line: Segment) => {
      const style = styleOf(personId)
      if (!style) return
      if (!!line.double !== (style === 'adopted'))
        found.push(`${what} style: ${c.familyId} → ${personId} (${style})`)
      // (A family with no partner known draws every line as a blood line, as before.)
      if (style === 'step' && !line.quiet && (family.partner1_id || family.partner2_id))
        found.push(`${what} step line not quiet: ${c.familyId} → ${personId}`)
      // Fostering makes no one a descendant (no family side), so a foster-only line is quiet.
      const fosterOnly = style === 'adopted' && !relationsOf(personId)!.includes('adopted')
      if (fosterOnly && !line.quiet && (family.partner1_id || family.partner2_id))
        found.push(`${what} foster line not quiet: ${c.familyId} → ${personId}`)
    }
    for (const drop of c.drops) {
      const node = byKey.get(drop.key)
      if (node && node.kind !== 'pill') check('drop', node.personId, drop.segment)
    }
    for (const link of c.links) {
      const node = byKey.get(link.key)
      const [lane, down] = link.segments
      if (!node || !lane || !down) continue
      check('link', node.personId, down)
      if (lane.double) found.push(`link lane double: ${c.familyId} → ${node.personId}`)
    }
  }
  return found
}

// ---------------------------------------------------------------------------
// Family sides, spelled out person by person (`familySides` walks the graph instead).

/** Each person's family sides by the definition in `treeSides.ts`, in its order. */
export function definedSides(tree: TreeInput): Map<string, string[]> {
  const focus = tree.focus_id!
  const people = new Map(tree.people.map((p) => [p.id, p]))
  const index = new Map(tree.families.map((f, i) => [f.id, i]))
  const year = (f: TreeInput['families'][number]) =>
    Number(f.marriage?.match(/\d{3,4}/)?.[0] ?? Number.POSITIVE_INFINITY)
  const ofFamily = (f: TreeInput['families'][number], id: string, relations: string[]) => {
    const link = f.children.find((c) => c.person_id === id)
    if (!link) return []
    const out: string[] = []
    if (f.partner1_id && people.has(f.partner1_id) && relations.includes(link.relation1))
      out.push(f.partner1_id)
    if (f.partner2_id && people.has(f.partner2_id) && relations.includes(link.relation2))
      out.push(f.partner2_id)
    return out
  }
  const DESCENT = ['birth', 'unknown', 'adopted']
  const parentsOf = (id: string) => tree.families.flatMap((f) => ofFamily(f, id, DESCENT))
  const above = new Map<string, Set<string>>()
  /** `x` and the people `x` descends from. */
  const lineOf = (x: string): Set<string> => {
    let found = above.get(x)
    if (!found) {
      found = new Set([x, ...parentsOf(x).flatMap((p) => [...lineOf(p)])])
      above.set(x, found)
    }
    return found
  }
  /** `a` is `x` or one of the people `x` descends from. */
  const descends = (x: string, a: string): boolean => lineOf(x).has(a)
  const own = (id: string) => {
    const candidates = tree.families
      .filter((f) => ofFamily(f, id, DESCENT).length)
      .map((f) => ({
        f,
        parents: ofFamily(f, id, DESCENT),
        rank: ofFamily(f, id, ['birth', 'unknown']).length * 3 + ofFamily(f, id, DESCENT).length,
      }))
      .sort(
        (a, b) =>
          b.rank - a.rank || year(a.f) - year(b.f) || index.get(a.f.id)! - index.get(b.f.id)!,
      )
    return candidates[0] ?? null
  }
  const fatherMother = (id: string): [string | null, string | null] => {
    const o = own(id)
    if (!o) return [null, null]
    const sex = (p: string) => people.get(p)!.sex
    const males = o.parents.filter((p) => sex(p) === 'male')
    const females = o.parents.filter((p) => sex(p) === 'female')
    if (o.parents.length === 2) {
      if (males.length === 1) return [males[0]!, o.parents.find((p) => p !== males[0])!]
      if (females.length === 1) return [o.parents.find((p) => p !== females[0])!, females[0]!]
      return [o.parents[0]!, o.parents[1]!]
    }
    const p = o.parents[0]!
    if (sex(p) === 'male') return [p, null]
    if (sex(p) === 'female') return [null, p]
    return p === o.f.partner1_id ? [p, null] : [null, p]
  }
  const group = (id: string) => {
    const o = own(id)
    const roots = [id]
    if (o)
      for (const c of o.f.children)
        if (
          people.has(c.person_id) &&
          ofFamily(o.f, c.person_id, DESCENT).length === o.parents.length &&
          o.parents.every((p) => ofFamily(o.f, c.person_id, DESCENT).includes(p))
        )
          roots.push(c.person_id)
    return (x: string) => roots.some((r) => descends(x, r))
  }
  const inCore = group(focus)
  const partnerFamilies = tree.families
    .filter(
      (f) =>
        (f.partner1_id === focus || f.partner2_id === focus) && f.partner1_id !== f.partner2_id,
    )
    .filter((f) => {
      const other = f.partner1_id === focus ? f.partner2_id : f.partner1_id
      return !!other && people.has(other)
    })
    .sort((a, b) => year(a) - year(b) || index.get(a.id)! - index.get(b.id)!)
  const chosen = partnerFamilies.find((f) => !f.ended) ?? partnerFamilies[0]
  const partner = chosen
    ? chosen.partner1_id === focus
      ? chosen.partner2_id
      : chosen.partner1_id
    : null
  const inPartnerCore = partner ? group(partner) : () => false
  const [father, mother] = fatherMother(focus)
  const [pFather, pMother] = partner ? fatherMother(partner) : [null, null]
  const onSide = (parent: string | null, x: string) =>
    !!parent && [...lineOf(parent)].some((a) => descends(x, a))
  const byDescent = (x: string) =>
    [
      ['paternal', onSide(father, x) && !inCore(x)],
      ['maternal', onSide(mother, x) && !inCore(x)],
      ['partner-paternal', onSide(pFather, x) && !inCore(x) && !inPartnerCore(x)],
      ['partner-maternal', onSide(pMother, x) && !inCore(x) && !inPartnerCore(x)],
    ]
      .filter(([, on]) => on)
      .map(([side]) => side as string)
  const result = new Map<string, string[]>()
  for (const x of people.keys()) {
    const sides = byDescent(x)
    if (!sides.length && !inCore(x)) {
      const partners = tree.families
        .filter((f) => f.partner1_id === x || f.partner2_id === x)
        .map((f) => (f.partner1_id === x ? f.partner2_id : f.partner1_id))
        .filter((p): p is string => !!p && p !== x && people.has(p))
      const married = new Set(partners.flatMap(byDescent))
      const order = ['paternal', 'maternal', 'partner-paternal', 'partner-maternal']
      sides.push(...order.filter((side) => married.has(side)))
    }
    if (sides.length) result.set(x, sides)
  }
  return result
}
