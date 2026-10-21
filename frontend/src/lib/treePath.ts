/**
 * The path between two people (`GET /api/tree/path`) in words: the sentence that names how they
 * are related, the chain of people from one to the other with each step named, and the person
 * a refocus puts on top of it. The server names the relationship; the steps are named here from
 * the links alone, so people outside the drawn tree get theirs too. Where the chain turns at a
 * couple above full siblings, both partners make one step ("Zakhar & Solomiia (grandparents)").
 */
import type { Kinship, Tree, TreePath, TreePathLink } from '../api/contracts'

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
   * chain only climbs or only descends ("grandfather"); '' for the first person. A couple's
   * step reads in the plural ("grandparents", "her parents"). */
  role: string
  /** The other partner(s) of a couple the chain turns at, named in this step too. */
  partners?: { id: string; name: string; full: string }[]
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

type Partners = Pick<Tree['families'][number], 'partner1_id' | 'partner2_id'>

/** The turns of a chain: a parent link, then a child link, `x → p → y`. */
function turns(path: Pick<TreePath, 'people' | 'links'>) {
  return path.links.flatMap((up, index) => {
    const down = path.links[index + 1]
    return up.kind === 'parent' && down?.kind === 'child' ? [{ up, down }] : []
  })
}

/**
 * The links that join each turn partner to the chain on the canvas, so the couple reads as one
 * stop: from the partner down to the next child, and from the child before up to the partner,
 * through the families the chain turns in. A partner who is not on such a family's line adds no
 * wire there.
 */
export function coupleLinks(
  path: Pick<TreePath, 'people' | 'links' | 'turn_partners'>,
): TreePathLink[] {
  return turns(path).flatMap(({ up, down }) =>
    path.turn_partners.flatMap((partner) => [
      { from_id: up.from_id, to_id: partner, kind: 'parent' as const, family_id: up.family_id },
      { from_id: partner, to_id: down.to_id, kind: 'child' as const, family_id: down.family_id },
    ]),
  )
}

/**
 * Which step each of the path's turn partners joins: the person the chain turns at (a parent
 * link, then a child link) with whom they make the couple, by the drawn families. With a single
 * turn, every turn partner is that turn's. A partner whose turn cannot be told stays out of the
 * chain (the canvas still lights them).
 */
export function turnCouples(
  path: Pick<TreePath, 'people' | 'links' | 'turn_partners'>,
  families: readonly Partners[] = [],
): Map<string, string[]> {
  const at = turns(path).map(({ up }) => up.to_id)
  const couples = new Map<string, string[]>()
  for (const partner of path.turn_partners) {
    const turn =
      at.find((id) =>
        families.some((f) => {
          const pair = [f.partner1_id, f.partner2_id]
          return pair.includes(id) && pair.includes(partner)
        }),
      ) ?? (at.length === 1 ? at[0] : undefined)
    if (turn) couples.set(turn, [...(couples.get(turn) ?? []), partner])
  }
  return couples
}

/**
 * The chain, each person with their step. While the chain only climbs (or only descends) from
 * the first person, a step is named from them: "Mykola (father) → Stepan (grandfather)". From
 * the first turn on, each step is named from the person before: "→ Zakhar (his son)". A partner
 * step is a husband or wife; `partners` are the families recorded as unmarried partners.
 * `couples` (from `turnCouples`) puts a turn partner into the step of the person they make the
 * couple with: "Zakhar & Solomiia (grandparents) → Khrystyna (their daughter)".
 */
export function pathSteps(
  path: Pick<TreePath, 'people' | 'links'>,
  person: (id: string) => PathPerson,
  partners: ReadonlySet<string> = new Set(),
  couples: ReadonlyMap<string, readonly string[]> = new Map(),
): PathStep[] {
  const steps: PathStep[] = []
  const first = path.links[0]?.kind
  let straight = first === 'parent' || first === 'child'
  path.people.forEach((id, index) => {
    const who = person(id)
    const link = index ? path.links[index - 1] : undefined
    const others = (couples.get(id) ?? []).map(person)
    const couple = others.length > 0
    // A couple is named in the plural, as someone of no particular sex.
    const sex = couple ? 'other' : who.sex
    const plural = couple ? 's' : ''
    let role = ''
    if (link) {
      straight = straight && link.kind === first
      if (straight) role = lineWord(link.kind as 'parent' | 'child', index, sex) + plural
      else {
        const what =
          link.kind === 'partner'
            ? word(partners.has(link.family_id) ? 'partner' : 'spouse', sex)
            : word(link.kind, sex)
        const before = path.people[index - 1]!
        const whose = couples.get(before)?.length ? 'their' : pronoun(person(before))
        role = index === 1 ? what + plural : `${whose} ${what}${plural}`
      }
    }
    const step: PathStep = { id, name: who.name, full: who.full, role }
    if (couple) step.partners = others.map(({ id, name, full }) => ({ id, name, full }))
    steps.push(step)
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
