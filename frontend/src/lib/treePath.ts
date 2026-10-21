/**
 * The path between two people (`GET /api/tree/path`) in words: the sentence that names how they
 * are related, the chain of people from one to the other with each step named, and the person
 * a refocus puts on top of it. The server names the relationship; the steps are named here from
 * the links alone, so people outside the drawn tree get theirs too.
 */
import type { Kinship, TreePath, TreePathLink } from '../api/contracts'

type Sex = 'male' | 'female' | 'other' | 'unknown'

export interface PathPerson {
  id: string
  /** The name the chain shows: the given name, or "You". */
  name: string
  /** The given name with the surname. */
  full: string
  sex: Sex
  /** The member's Home person, who reads as "You". */
  you?: boolean
}

export interface PathStep {
  id: string
  name: string
  full: string
  /** How this person is related to the one before ("his son"), or to the first one while the
   * chain only climbs or only descends ("grandfather"); '' for the first person. */
  role: string
}

const WORDS: Record<string, [string, string, string]> = {
  parent: ['father', 'mother', 'parent'],
  child: ['son', 'daughter', 'child'],
  spouse: ['husband', 'wife', 'spouse'],
  partner: ['partner', 'partner', 'partner'],
  grandparent: ['grandfather', 'grandmother', 'grandparent'],
  grandchild: ['grandson', 'granddaughter', 'grandchild'],
}
const word = (role: string, sex: Sex) => {
  const [male, female, other] = WORDS[role]!
  return sex === 'male' ? male : sex === 'female' ? female : other
}
const pronoun = ({ sex, you }: PathPerson) =>
  you ? 'your' : sex === 'male' ? 'his' : sex === 'female' ? 'her' : 'their'

const SUFFIX: Record<number, string> = { 1: 'st', 2: 'nd', 3: 'rd' }
function ordinal(n: number): string {
  if (n % 100 >= 11 && n % 100 <= 13) return `${n}th`
  return `${n}${SUFFIX[n % 10] ?? 'th'}`
}
/** Up to two greats are spelled out, from three on an ordinal (the app's rule). */
function greats(count: number): string {
  if (count <= 0) return ''
  return count <= 2 ? 'great-'.repeat(count) : `${ordinal(count)} great-`
}
/** `generations` up (parent) or down (child) from the first person. */
function lineWord(kind: 'parent' | 'child', generations: number, sex: Sex): string {
  if (generations === 1) return word(kind, sex)
  return greats(generations - 2) + word(kind === 'parent' ? 'grandparent' : 'grandchild', sex)
}

/**
 * The chain, each person with their step. While the chain only climbs (or only descends) from
 * the first person, a step is named from them: "Mykola (father) → Stepan (grandfather)". From
 * the first turn on, each step is named from the person before: "→ Zakhar (his son)". A partner
 * step is a husband or wife; `partners` are the families recorded as unmarried partners.
 */
export function pathSteps(
  path: Pick<TreePath, 'people' | 'links'>,
  person: (id: string) => PathPerson,
  partners: ReadonlySet<string> = new Set(),
): PathStep[] {
  const steps: PathStep[] = []
  const first = path.links[0]?.kind
  let straight = first === 'parent' || first === 'child'
  path.people.forEach((id, index) => {
    const who = person(id)
    const link = index ? path.links[index - 1] : undefined
    if (!link) {
      steps.push({ id, name: who.name, full: who.full, role: '' })
      return
    }
    straight = straight && link.kind === first
    let role: string
    if (straight) role = lineWord(link.kind as 'parent' | 'child', index, who.sex)
    else {
      const what =
        link.kind === 'partner'
          ? word(partners.has(link.family_id) ? 'partner' : 'spouse', who.sex)
          : word(link.kind, who.sex)
      role = index === 1 ? what : `${pronoun(person(path.people[index - 1]!))} ${what}`
    }
    steps.push({ id, name: who.name, full: who.full, role })
  })
  return steps
}

/** The person a refocus puts the whole chain under: the highest generation on it (the common
 * ancestor of two blood relatives), the first of them on a tie. */
export function pathTop(path: Pick<TreePath, 'people' | 'links'>): string | null {
  let best = path.people[0] ?? null
  let level = 0
  let top = 0
  path.links.forEach((link: TreePathLink, index) => {
    level += link.kind === 'parent' ? 1 : link.kind === 'child' ? -1 : 0
    if (level > top) {
      top = level
      best = path.people[index + 1] ?? best
    }
  })
  return best
}

/** "great-uncle · 1/8"; the coefficient is left out when it is 0. */
export function kinText(kinship: Kinship): string {
  return kinship.coefficient ? `${kinship.name} · ${kinship.coefficient}` : kinship.name
}

/** "Zakhar is your second cousin once removed · 1/32" (from the member's Home person) or
 * "Zakhar is Matvii's …"; "Not related through recorded links" without a chain. */
export function pathSentence(
  path: Pick<TreePath, 'people' | 'kinship'>,
  names: { to: string; from: string; fromHome: boolean; toHome?: boolean },
): string {
  if (!path.people.length) return 'Not related through recorded links'
  const [who, is] = names.toHome ? ['You', 'are'] : [names.to, 'is']
  if (!path.kinship) return `${who} and ${names.from} are related through recorded links`
  const whose = names.fromHome ? 'your' : `${names.from}’s`
  return `${who} ${is} ${whose} ${kinText(path.kinship)}`
}
