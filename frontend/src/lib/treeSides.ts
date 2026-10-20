/**
 * Family sides of a `/api/tree` window, seen from its focus: the father's side, the mother's
 * side, and the partner's father's and mother's sides (koseki style: 私の父系, 私の母系,
 * 妻の父系, 妻の母系). The tree marks each card with a stripe in its side's colour.
 *
 * - **Descent** follows birth, unknown and adoptive links (an adopted child belongs to the
 *   family that adopted them); step and foster links do not make anyone a descendant.
 * - **The parents** are the partners of the person's own family: the one where they are a
 *   child by birth (or of unknown relation) to the most partners, else adopted; ties go to
 *   the earlier marriage, then the order the API lists the families in. The father is the
 *   male partner, the mother the female one; two of the same sex or of no known sex go in
 *   partner order (the first one's side is the "father's"), and a single parent of no known
 *   sex by their place in the family. So the focus (or partner) adopted with the birth
 *   parents recorded takes the birth parents' sides, and the adoptive family is on none:
 *   each of the two people whose sides are coloured has one father and one mother. Further
 *   up, nobody is chosen, so an adopted father's birth and adoptive families are both on
 *   the father's side (he descends from both).
 * - **A side** is the parent, the parent's ancestors and everyone descending from any of
 *   them, except the person's own sibling group: the person, the brothers and sisters with
 *   the same parents (the same set, in the same family) and all their descendants. A
 *   half-brother takes the side of the parent he shares, also when the person's other
 *   parent is not recorded.
 * - **The partner** whose sides are coloured is the focus's first partner (earlier marriage
 *   first) in a family that has not ended, else the first partner at all. Their own sibling
 *   group stays out of the partner's sides, as the focus's does out of the focus's.
 * - **The focus's sibling group is always neutral** (the focus, full brothers and sisters,
 *   all their descendants).
 * - **Married in**: someone on no side by descent takes the sides of each partner of theirs
 *   who is on one (an aunt's husband, a father's second wife). An in-law of the focus's own
 *   sibling group (a sister's husband) stays neutral, and so do the in-law's relatives.
 * - **Pedigree collapse**: a person on several sides (the child of a paternal cousin and a
 *   maternal one) gets all of them, in the order of `FAMILY_SIDES`.
 */
import { type TreeInput, type TreeInputFamily, yearOf } from './treeLayout'

export type FamilySide = 'paternal' | 'maternal' | 'partner-paternal' | 'partner-maternal'

export const FAMILY_SIDES: readonly FamilySide[] = [
  'paternal',
  'maternal',
  'partner-paternal',
  'partner-maternal',
]

export interface FamilySides {
  /** The partner whose father's and mother's sides are coloured, if any. */
  partnerId: string | null
  /** Each person on a side, with their sides in `FAMILY_SIDES` order; the rest are neutral. */
  sides: Map<string, FamilySide[]>
}

type Child = TreeInputFamily['children'][number]

const BY_BIRTH = new Set(['birth', 'unknown'])
const DESCENT = new Set(['birth', 'unknown', 'adopted'])

export function familySides(tree: TreeInput): FamilySides {
  const empty: FamilySides = { partnerId: null, sides: new Map() }
  const focus = tree.focus_id
  const people = new Map(tree.people.map((person) => [person.id, person]))
  if (!focus || !people.has(focus)) return empty
  const order = new Map(tree.families.map((family, index) => [family.id, index]))
  const byDate = (a: TreeInputFamily, b: TreeInputFamily) =>
    yearOf(a.marriage) - yearOf(b.marriage) || order.get(a.id)! - order.get(b.id)!
  const asChild = new Map<string, TreeInputFamily[]>()
  const asPartner = new Map<string, TreeInputFamily[]>()
  for (const family of tree.families) {
    for (const child of family.children) {
      if (people.has(child.person_id))
        asChild.set(child.person_id, [...(asChild.get(child.person_id) ?? []), family])
    }
    for (const id of [family.partner1_id, family.partner2_id]) {
      if (id && people.has(id)) asPartner.set(id, [...(asPartner.get(id) ?? []), family])
    }
  }
  const linkOf = (family: TreeInputFamily, id: string) =>
    family.children.find((child) => child.person_id === id)!
  /** The partners `child` descends from in `family`, with the relations that say so. */
  const parentsBy = (family: TreeInputFamily, child: Child, relations: Set<string>) =>
    (
      [
        [family.partner1_id, child.relation1],
        [family.partner2_id, child.relation2],
      ] as const
    )
      .filter(([id, relation]) => id && people.has(id) && relations.has(relation))
      .map(([id]) => id!)

  /** The person's own family and the parents they descend from in it. */
  function ownFamily(id: string): { family: TreeInputFamily; parents: string[] } | null {
    let best: { family: TreeInputFamily; parents: string[]; rank: number } | null = null
    for (const family of [...(asChild.get(id) ?? [])].sort(byDate)) {
      const link = linkOf(family, id)
      const born = parentsBy(family, link, BY_BIRTH).length
      const parents = parentsBy(family, link, DESCENT)
      const rank = born * 3 + parents.length
      if (parents.length && (!best || rank > best.rank)) best = { family, parents, rank }
    }
    return best && { family: best.family, parents: best.parents }
  }

  function fatherAndMother(id: string): { father: string | null; mother: string | null } {
    const own = ownFamily(id)
    if (!own) return { father: null, mother: null }
    const { family, parents } = own
    const sex = (id: string) => people.get(id)!.sex
    if (parents.length === 2) {
      const [first, second] = parents as [string, string]
      // One man, or one woman: by sex. Two of the same sex or unknown: in partner order.
      const male = parents.filter((p) => sex(p) === 'male')
      const female = parents.filter((p) => sex(p) === 'female')
      if (male.length === 1) return { father: male[0]!, mother: male[0] === first ? second : first }
      if (female.length === 1)
        return { father: female[0] === first ? second : first, mother: female[0]! }
      return { father: first, mother: second }
    }
    const [only] = parents as [string]
    const fatherly = sex(only) === 'male' || (sex(only) !== 'female' && only === family.partner1_id)
    return fatherly ? { father: only, mother: null } : { father: null, mother: only }
  }

  const upCache = new Map<string, Set<string>>()
  /** `id` and everyone they descend from. */
  function ancestorsOf(id: string): Set<string> {
    let found = upCache.get(id)
    if (found) return found
    found = new Set<string>()
    const queue = [id]
    for (const next of queue) {
      if (found.has(next)) continue
      found.add(next)
      for (const family of asChild.get(next) ?? []) {
        queue.push(...parentsBy(family, linkOf(family, next), DESCENT))
      }
    }
    upCache.set(id, found)
    return found
  }

  /** `from` and everyone descending from any of them. */
  function descendantsOf(from: Iterable<string>): Set<string> {
    const found = new Set<string>()
    const queue = [...from]
    for (const next of queue) {
      if (found.has(next)) continue
      found.add(next)
      for (const family of asPartner.get(next) ?? []) {
        for (const child of family.children) {
          if (people.has(child.person_id) && parentsBy(family, child, DESCENT).includes(next))
            queue.push(child.person_id)
        }
      }
    }
    return found
  }

  /** The person, their brothers and sisters with the same parents, and their descendants. */
  function siblingGroup(id: string): Set<string> {
    const own = ownFamily(id)
    if (!own) return descendantsOf([id])
    const full = own.family.children
      .filter((child) => people.has(child.person_id))
      .filter((child) => {
        // The same parents: a half-brother whose other parent is a step-parent of `id` is not
        // one, even when `id`'s other parent is not recorded.
        const parents = parentsBy(own.family, child, DESCENT)
        return (
          parents.length === own.parents.length && own.parents.every((p) => parents.includes(p))
        )
      })
      .map((child) => child.person_id)
    return descendantsOf([id, ...full])
  }

  const sideOf = (parent: string | null, except: Set<string>): Set<string> => {
    if (!parent) return new Set()
    const members = descendantsOf(ancestorsOf(parent))
    for (const id of except) members.delete(id)
    return members
  }

  const core = siblingGroup(focus)
  const partnerFamilies = [...(asPartner.get(focus) ?? [])]
    .filter((family) => {
      const other = family.partner1_id === focus ? family.partner2_id : family.partner1_id
      return !!other && other !== focus && people.has(other)
    })
    .sort(byDate)
  const chosen = partnerFamilies.find((family) => !family.ended) ?? partnerFamilies[0]
  const partnerId = chosen
    ? chosen.partner1_id === focus
      ? chosen.partner2_id
      : chosen.partner1_id
    : null

  const mine = fatherAndMother(focus)
  const theirs = partnerId ? fatherAndMother(partnerId) : { father: null, mother: null }
  const partnerCore = partnerId ? siblingGroup(partnerId) : new Set<string>()
  const blood: Record<FamilySide, Set<string>> = {
    paternal: sideOf(mine.father, core),
    maternal: sideOf(mine.mother, core),
    'partner-paternal': sideOf(theirs.father, new Set([...core, ...partnerCore])),
    'partner-maternal': sideOf(theirs.mother, new Set([...core, ...partnerCore])),
  }

  const sides = new Map<string, FamilySide[]>()
  const byDescent = (id: string) => FAMILY_SIDES.filter((side) => blood[side].has(id))
  for (const id of people.keys()) {
    const own = byDescent(id)
    if (own.length) {
      sides.set(id, own)
      continue
    }
    if (core.has(id)) continue
    const married = new Set<FamilySide>()
    for (const family of asPartner.get(id) ?? []) {
      const other = family.partner1_id === id ? family.partner2_id : family.partner1_id
      if (other && other !== id && people.has(other))
        for (const side of byDescent(other)) married.add(side)
    }
    if (married.size)
      sides.set(
        id,
        FAMILY_SIDES.filter((side) => married.has(side)),
      )
  }
  return { partnerId, sides }
}
