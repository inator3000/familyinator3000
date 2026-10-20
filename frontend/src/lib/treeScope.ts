import type { TreeInput } from './treeLayout'

/** The `/api/tree` window the family card is cut from, whatever the member's tree view shows:
 * the person's families and the parents with every family of each parent. Siblings' own
 * families stay outside it, so a sibling's "+N" counts their children. */
export const FAMILY_SCOPE_WINDOW = { up: 1, down: 1, mode: 'family' } as const

/**
 * The family card's window: the person, their partners and children, their parents
 * with the parents' other families (half-siblings) and their siblings. Grandparents,
 * the partners' parents and the children's partners stay in the full tree.
 */
export function familyScope<T extends TreeInput>(tree: T): T {
  const focus = tree.focus_id
  if (!focus) return tree
  const partnerOf = (family: T['families'][number], id: string) =>
    family.partner1_id === id || family.partner2_id === id
  const childOf = (family: T['families'][number], id: string) =>
    family.children.some((child) => child.person_id === id)
  const parents = new Set<string>()
  for (const family of tree.families) {
    if (!childOf(family, focus)) continue
    for (const id of [family.partner1_id, family.partner2_id]) if (id) parents.add(id)
  }
  const kept = tree.families.filter(
    (family) =>
      partnerOf(family, focus) ||
      childOf(family, focus) ||
      [...parents].some((parent) => partnerOf(family, parent)),
  )
  const people = new Set<string>([focus])
  for (const family of kept) {
    for (const id of [family.partner1_id, family.partner2_id]) if (id) people.add(id)
    for (const child of family.children) people.add(child.person_id)
  }
  const inScope = (id: string) => people.has(id)
  return {
    ...tree,
    people: tree.people.filter((person) => inScope(person.id)),
    families: kept.map((family) => ({
      ...family,
      children: family.children.filter((child) => inScope(child.person_id)),
    })),
    missing_parents: tree.missing_parents.filter((entry) => entry.person_id === focus),
    more_up: tree.more_up.filter((entry) => parents.has(entry.person_id)),
    more_down: tree.more_down.filter(
      (entry) => inScope(entry.person_id) && !parents.has(entry.person_id),
    ),
  }
}
