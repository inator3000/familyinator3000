/**
 * The tree's research mode, from the server's research suggestions (each drawn person's
 * `suggestions`, the kinds of the person page's list): a card counts its person's
 * suggestions, and the legend's chips count and filter people by groups of them.
 */
import type { SuggestionGroup, SuggestionKind, Tree, TreePerson } from '../api/contracts'
import { count } from './people'

export type GapKind =
  | 'no-parents'
  | 'one-parent'
  | 'no-birth'
  | 'no-death'
  | 'unsourced'
  | 'conflict'
  | 'duplicate'
  | 'photo'
  | 'names'
  | 'sex'

/** The legend's chips, in order, and the suggestions each one groups (the parents' two chips
 * part by how many the birth family lacks). */
export const GAP_KINDS: readonly { kind: GapKind; label: string; of: readonly SuggestionKind[] }[] =
  [
    { kind: 'no-parents', label: 'No parents', of: ['parents'] },
    { kind: 'one-parent', label: 'One parent missing', of: ['parents'] },
    { kind: 'no-birth', label: 'No birth date', of: ['birth'] },
    { kind: 'no-death', label: 'No death date', of: ['death'] },
    { kind: 'unsourced', label: 'Unsourced', of: ['source', 'events_source', 'names_source'] },
    { kind: 'conflict', label: 'Conflicts', of: ['conflict'] },
    { kind: 'duplicate', label: 'Duplicates', of: ['duplicate'] },
    { kind: 'photo', label: 'Photo', of: ['photo'] },
    { kind: 'names', label: 'Names', of: ['patronymic', 'surname'] },
    { kind: 'sex', label: 'Sex unknown', of: ['sex'] },
  ]

/** Settings' switches, one per group of the legend's chips (the parents' two chips are one
 * switch), in the legend's order; a note per state, which ToggleField starts with «On:» / «Off:»
 * (Misaka 19338). The notes say what the app suggests to the user, never that the people in the
 * tree are «asked» for something (19853). */
export const SUGGESTION_SWITCHES: readonly {
  group: SuggestionGroup
  label: string
  on: string
  off: string
}[] = [
  {
    group: 'parents',
    label: 'Missing parents',
    on: 'suggests adding a missing father or mother.',
    off: 'no suggestions to add parents.',
  },
  {
    group: 'birth',
    label: 'Birth date',
    on: 'suggests a birth date for people without one.',
    off: 'no birth-date suggestions.',
  },
  {
    group: 'death',
    label: 'Death date',
    on: 'suggests adding a death for people who have died with none recorded.',
    off: 'no death-date suggestions.',
  },
  {
    group: 'sources',
    label: 'Sources',
    on: 'suggests a source for facts and names without one.',
    off: 'no source suggestions.',
  },
  {
    group: 'conflicts',
    label: 'Conflicts',
    on: 'points out competing records and asks which one is preferred.',
    off: 'competing records are not pointed out.',
  },
  {
    group: 'duplicates',
    label: 'Duplicates',
    on: 'points out people who may be the same person.',
    off: 'possible duplicates are not pointed out.',
  },
  {
    group: 'photo',
    label: 'Photo',
    on: 'suggests a photo for people without one, or without a recent one.',
    off: 'no photo suggestions.',
  },
  {
    group: 'names',
    label: 'Names',
    on: 'suggests a missing patronymic or surname from the name forms.',
    off: 'no patronymic or surname suggestions.',
  },
  {
    group: 'sex',
    label: 'Sex',
    on: 'points out people whose sex is unknown.',
    off: 'unknown sex is not pointed out.',
  },
]

/** One person's chips. `missing`: how many parents their birth family lacks (0–2). */
export function gapsOf(kinds: readonly SuggestionKind[], missing: number): GapKind[] {
  return GAP_KINDS.filter(
    (entry) =>
      entry.of.some((kind) => kinds.includes(kind)) &&
      (entry.kind === 'no-parents' ? missing >= 2 : entry.kind !== 'one-parent' || missing < 2),
  ).map((entry) => entry.kind)
}

/** Everyone the tree draws, by person id: their suggestions' kinds (one per suggestion) and
 * the chips those make. */
export interface TreeResearch {
  suggestions: Map<string, readonly SuggestionKind[]>
  gaps: Map<string, GapKind[]>
}

export function treeResearch(
  tree: Pick<Tree, 'missing_parents'> & { people: Pick<TreePerson, 'id' | 'suggestions'>[] },
): TreeResearch {
  const missing = new Map(tree.missing_parents.map((entry) => [entry.person_id, entry.missing]))
  const suggestions = new Map(tree.people.map((person) => [person.id, person.suggestions ?? []]))
  const gaps = new Map(
    [...suggestions].map(([id, kinds]) => [id, gapsOf(kinds, missing.get(id) ?? 0)]),
  )
  return { suggestions, gaps }
}

/** How many of the drawn people have each chip. */
export function gapCounts(gaps: ReadonlyMap<string, readonly GapKind[]>): Record<GapKind, number> {
  const counts = Object.fromEntries(GAP_KINDS.map((entry) => [entry.kind, 0])) as Record<
    GapKind,
    number
  >
  for (const list of gaps.values()) for (const kind of list) counts[kind]++
  return counts
}

/** A suggestion in short words for a card's list; the sources' three kinds read as one. */
const SHORT: Record<SuggestionKind, [one: string, many: string]> = {
  conflict: ['choose the preferred record', 'choose the preferred records'],
  duplicate: ['possible duplicate', 'possible duplicates'],
  source: ['find a source', 'find sources'],
  events_source: ['find a source', 'find sources'],
  names_source: ['find a source', 'find sources'],
  birth: ['add birth', 'add birth'],
  death: ['add death', 'add death'],
  parents: ['add parents', 'add parents'],
  photo: ['add a photo', 'add a photo'],
  sex: ['set sex', 'set sex'],
  patronymic: ['add patronymic', 'add patronymic'],
  surname: ['add surname', 'add surname'],
}

/** The card's suggestions in short words, in their order, alike ones once with how many:
 * ["choose the preferred record", "find sources (3)", "add birth"]. `missing` (0–2) reads
 * "add parents" for one missing as "add a parent". */
export function suggestionWords(kinds: readonly SuggestionKind[], missing = 2): string[] {
  const groups = new Map<string, { kind: SuggestionKind; n: number }>()
  for (const kind of kinds) {
    const key = SHORT[kind][0]
    const group = groups.get(key)
    if (group) group.n++
    else groups.set(key, { kind, n: 1 })
  }
  return [...groups.values()].map(({ kind, n }) => {
    if (kind === 'parents' && missing === 1) return 'add a parent'
    return n > 1 ? `${SHORT[kind][1]} (${n})` : SHORT[kind][0]
  })
}

/** "3 research suggestions: find sources (2), add birth" for a card's label. */
export function suggestionText(kinds: readonly SuggestionKind[], missing = 2): string {
  if (!kinds.length) return ''
  const words = suggestionWords(kinds, missing).join(', ')
  return `${count(kinds.length, 'research suggestion', 'research suggestions')}: ${words}`
}
