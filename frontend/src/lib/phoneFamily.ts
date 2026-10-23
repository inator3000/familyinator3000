/**
 * The family diagram on a phone (Misaka 19176): only the person, their parents, grandparents
 * and children, each a card large enough to read; a tap opens the full tree on them.
 */
import type { Tree, TreePerson } from '../api/contracts'

/** The window the phone's diagram asks `GET /api/tree` for: two generations up, one down. */
export const PHONE_FAMILY_WINDOW = { up: 2, down: 1, mode: 'direct' } as const

type Slot = TreePerson | null

interface PhoneParent {
  person: Slot
  /** Their father and mother (either may be missing). */
  parents: [Slot, Slot]
}

export interface PhoneFamily {
  person: TreePerson
  /** Father and mother, in that order; both slots kept so the grandparents stand above them. */
  parents: [PhoneParent, PhoneParent]
  children: TreePerson[]
}

type TreeLike = Pick<Tree, 'people' | 'families' | 'focus_id'>

/** The couple `id` is a child of, father first: the one with the most birth links to them
 * (both parents by birth before a mother and a stepfather), the earlier on a tie. */
function parentsOf(tree: TreeLike, people: Map<string, TreePerson>, id: string): [Slot, Slot] {
  const births = (family: TreeLike['families'][number]) => {
    const child = family.children.find((entry) => entry.person_id === id)
    return child ? Number(child.relation1 === 'birth') + Number(child.relation2 === 'birth') : -1
  }
  let family: TreeLike['families'][number] | undefined
  for (const candidate of tree.families)
    if (births(candidate) >= 0 && (!family || births(candidate) > births(family)))
      family = candidate
  if (!family) return [null, null]
  const pair = [family.partner1_id, family.partner2_id].map((pid) =>
    pid ? (people.get(pid) ?? null) : null,
  ) as [Slot, Slot]
  // Father on the left, as the tree draws them.
  return pair[0]?.sex === 'female' || pair[1]?.sex === 'male' ? [pair[1], pair[0]] : pair
}

export function phoneFamily(tree: TreeLike): PhoneFamily | null {
  const people = new Map(tree.people.map((person) => [person.id, person]))
  const person = tree.focus_id ? people.get(tree.focus_id) : undefined
  if (!person) return null
  const [father, mother] = parentsOf(tree, people, person.id)
  const parent = (slot: Slot): PhoneParent => ({
    person: slot,
    parents: slot ? parentsOf(tree, people, slot.id) : [null, null],
  })
  const children: TreePerson[] = []
  for (const family of tree.families) {
    if (family.partner1_id !== person.id && family.partner2_id !== person.id) continue
    for (const child of [...family.children].sort((a, b) => a.position - b.position)) {
      const found = people.get(child.person_id)
      if (found && !children.includes(found)) children.push(found)
    }
  }
  return { person, parents: [parent(father), parent(mother)], children }
}
