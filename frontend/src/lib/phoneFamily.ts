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

/** The couple `id` is a child of (by birth first, then any), father first; null when none. */
function parentsOf(tree: TreeLike, people: Map<string, TreePerson>, id: string): [Slot, Slot] {
  const families = tree.families.filter((family) =>
    family.children.some((child) => child.person_id === id),
  )
  const family =
    families.find((candidate) =>
      candidate.children.some(
        (child) =>
          child.person_id === id && (child.relation1 === 'birth' || child.relation2 === 'birth'),
      ),
    ) ?? families[0]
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
