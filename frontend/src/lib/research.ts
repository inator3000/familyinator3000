/**
 * The research gaps of a person, as the Dashboard's research block counts them (backend
 * `application/tree/queries.py`): the tree's research mode counts and filters by these, and
 * the person page's suggestions read the birth rule from here too.
 */
import type { PersonSummary, Tree, TreePerson } from '../api/contracts'

export type GapKind = 'no-parents' | 'one-parent' | 'no-birth' | 'unsourced' | 'conflict' | 'photo'

/** The legend's order and words; `phrase` reads in a card's list where the label alone would
 * not. */
export const GAP_KINDS: readonly { kind: GapKind; label: string; phrase?: string }[] = [
  { kind: 'no-parents', label: 'No parents' },
  { kind: 'one-parent', label: 'One parent missing' },
  { kind: 'no-birth', label: 'No birth date' },
  { kind: 'unsourced', label: 'Unsourced' },
  { kind: 'conflict', label: 'Conflicts' },
  { kind: 'photo', label: 'Photo', phrase: 'Needs a photo' },
]

/** A dated preferred birth: a phrase alone ("in the war") is no date. */
export function hasBirthDate(person: Pick<PersonSummary, 'birth'>): boolean {
  return !!person.birth?.date?.start
}

/** A name or an own event without a citation (the Dashboard's "without a source"). */
function isUnsourced(person: Pick<PersonSummary, 'unsourced_events' | 'unsourced_names'>): boolean {
  return person.unsourced_events > 0 || person.unsourced_names > 0
}

/** One person's gaps. `missing`: how many parents their birth family lacks (0–2). `photo`: the
 * server's Photo gap (no photo, unless they lived before photography; for the living also only
 * old or only undated ones). */
export function gapsOf(
  person: Pick<TreePerson, 'birth' | 'unsourced_events' | 'unsourced_names' | 'conflict' | 'photo'>,
  missing: number,
): GapKind[] {
  const gaps: GapKind[] = []
  if (missing >= 2) gaps.push('no-parents')
  else if (missing === 1) gaps.push('one-parent')
  if (!hasBirthDate(person)) gaps.push('no-birth')
  if (isUnsourced(person)) gaps.push('unsourced')
  if (person.conflict) gaps.push('conflict')
  if (person.photo) gaps.push('photo')
  return gaps
}

/** The gaps of everyone the tree draws, by person id (an empty list: complete). */
export function treeGaps(tree: Pick<Tree, 'people' | 'missing_parents'>): Map<string, GapKind[]> {
  const missing = new Map(tree.missing_parents.map((entry) => [entry.person_id, entry.missing]))
  return new Map(
    tree.people.map((person) => [person.id, gapsOf(person, missing.get(person.id) ?? 0)]),
  )
}

/** How many of the drawn people have each gap. */
export function gapCounts(gaps: ReadonlyMap<string, readonly GapKind[]>): Record<GapKind, number> {
  const counts: Record<GapKind, number> = {
    'no-parents': 0,
    'one-parent': 0,
    'no-birth': 0,
    unsourced: 0,
    conflict: 0,
    photo: 0,
  }
  for (const list of gaps.values()) for (const kind of list) counts[kind]++
  return counts
}

/** "One parent missing, no birth date" for a card's label. */
export function gapText(gaps: readonly GapKind[]): string {
  const text = GAP_KINDS.filter((entry) => gaps.includes(entry.kind))
    .map((entry) => (entry.phrase ?? entry.label).toLowerCase())
    .join(', ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}
