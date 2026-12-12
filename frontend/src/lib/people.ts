import { formatCount } from '@inator3000/ui-kit/runtime'
import type {
  ChildRelation,
  OtherName,
  Person,
  PersonEvent,
  PersonSummary,
  Sex,
  Sibling,
  StepChild,
  StepParent,
  TreeSettings,
  Vital,
} from '../api/contracts'
import { placeContrast, placeFull, placeKeys, placeSettlement } from './places'

/** What every person-shaped answer shares (summaries, tree people, the person page). */
export type PersonLike = Pick<
  PersonSummary,
  | 'id'
  | 'display_name'
  | 'given'
  | 'surname'
  | 'birth_surname'
  | 'sex'
  | 'living'
  | 'lifespan'
  | 'conflict'
  | 'approx'
  | 'other_names'
  | 'display_script'
  | 'birth'
  | 'death'
>

export const SEX_OPTIONS: { label: string; value: Sex }[] = [
  { label: 'Male', value: 'male' },
  { label: 'Female', value: 'female' },
  { label: 'Other', value: 'other' },
  { label: 'Unknown', value: 'unknown' },
]

/** Why a sex was read off a patronymic: «Female · from the patronymic Петрівна.» */
export function patronymicSexText(sex: 'male' | 'female', patronymic: string): string {
  return `${sex === 'female' ? 'Female' : 'Male'} · from the patronymic ${patronymic}.`
}

/** A person's Goes by, where the answer has one (an older answer may not). */
type GoesBy = { call_name?: string | null }

/** The given name short forms use: the Goes by name when set («Woodrow»), else every given
 *  name («Thomas Woodrow»); full names keep them all. */
export function shortGiven(person: Pick<PersonLike, 'given'> & GoesBy): string | null {
  return person.call_name || person.given
}

/** The first name a node shows; a person known only by surname shows that. */
export function givenName(person: Pick<PersonLike, 'given' | 'display_name'> & GoesBy): string {
  return shortGiven(person) || person.display_name || 'Unnamed'
}

type NameShown = { given: string | null; patronymic: string | null; surname: string | null }
type NameWithAffixes = NameShown & { suffix: string | null; nickname: string | null }

/** The person page's heading: the display name with the nickname in quotes after the given
 *  names, John Fitzgerald “Jack” Kennedy Jr.; without a nickname the display name as it is. */
export function headingName(name: NameWithAffixes | null, display: string): string {
  const nickname = name?.nickname?.trim()
  if (!name || !nickname) return display
  const parts = [name.given, `“${nickname}”`, name.patronymic, name.surname, name.suffix]
  return parts.filter(Boolean).join(' ')
}

function nameWords(text: string): string[] {
  return text.split(/\s+/).filter(Boolean)
}

/** Whether a Goes by is one word or a run of consecutive words of the given names, as the
 *  server holds it: whitespace aside, written exactly as there. */
export function callNameFits(given: string, callName: string): boolean {
  const words = nameWords(callName)
  const pool = nameWords(given)
  if (!words.length) return false
  return pool.some((_word, start) => words.every((word, offset) => pool[start + offset] === word))
}

/** The Goes by chips under Given names: one per word once there are two or more words, and a
 *  run of words already chosen (an import's «Mary Ann») as its own. */
export function goesByChoices(given: string, callName: string): string[] {
  const words = nameWords(given)
  if (words.length < 2) return []
  const choices = [...new Set(words)]
  const chosen = nameWords(callName).join(' ')
  if (chosen && !choices.includes(chosen) && callNameFits(given, chosen)) choices.push(chosen)
  return choices
}

type NameParts = Pick<PersonLike, 'surname' | 'birth_surname'>

function knownBirthSurname(person: Pick<PersonLike, 'birth_surname'>): string {
  return person.birth_surname && person.birth_surname !== 'unknown' ? person.birth_surname : ''
}

/** The surname of the display name (the first-listed one, so a married name
 *  listed first wins), else the birth surname; '' when neither is recorded. */
export function displaySurname(person: NameParts): string {
  return person.surname || knownBirthSurname(person)
}

/** The surname line of a tree node: "unknown" when none was recorded. */
export function nodeSurname(person: NameParts): string {
  return displaySurname(person) || 'unknown'
}

/** Whether the node's surname line is the "unknown" placeholder, drawn muted. */
export function surnameUnknown(person: NameParts): boolean {
  return !displaySurname(person)
}

/** "née Bondar" ("born Bondar" for anyone not recorded as a woman) when the
 *  birth surname differs from the one the person is shown by; else ''. */
export function bornAs(person: NameParts & Pick<PersonLike, 'sex'>): string {
  const birth = knownBirthSurname(person)
  if (!birth || birth === displaySurname(person)) return ''
  return `${person.sex === 'female' ? 'née' : 'born'} ${birth}`
}

/** Given name (the Goes by one when set) with the display name's surname: the short form
 *  rows and chips use. */
export function shortName(
  person: Pick<PersonLike, 'given' | 'surname' | 'birth_surname' | 'display_name'> & GoesBy,
): string {
  return (
    [shortGiven(person), displaySurname(person)].filter(Boolean).join(' ') || person.display_name
  )
}

/**
 * The lifespan as tree cards show it, years only and as short as they read: about, estimated
 * and calculated (the server's "abt.", "est.", "calc.") all become "c.", before and after "<"
 * and ">", and a range within one century keeps the end's last two digits: "abt. 1938–bef.
 * 2008" → "c.1938–<2008", "1886/1888–1952/1954" → "1886/88–1952/54".
 */
export function nodeYears(lifespan: string): string {
  return lifespan
    .replace(/\b(?:abt|est|calc)\. /g, 'c.')
    .replace(/\bbef\. /g, '<')
    .replace(/\baft\. /g, '>')
    .replace(/\b(\d\d)(\d\d)\/\1(\d\d)\b/g, '$1$2/$3')
}

const NAME_TYPE: Record<string, string> = {
  birth: 'birth name',
  married: 'married name',
  also_known_as: 'also known as',
  religious: 'religious name',
  other: 'other name',
}

/** "Микола Петрович Коваленко" with what it is: "other script" when it is a birth name written
 * in another script than the display name, else its type ("birth name", "married name"). */
export function otherNameLabel(name: OtherName, displayScript: string | null): string {
  if (isOtherScript(name, displayScript)) return 'other script'
  return NAME_TYPE[name.type] ?? name.type
}

function isOtherScript(name: Pick<OtherName, 'type' | 'script'>, displayScript: string | null) {
  // A missing script (an answer without the field) shows no other-script name rather than all.
  return name.type === 'birth' && displayScript != null && name.script !== displayScript
}

/** The birth names written in another script than the display name (Mykola → Микола). */
export function otherScriptNames<T extends Pick<OtherName, 'type' | 'script'>>(person: {
  other_names: T[]
  display_script: string | null
}): T[] {
  return person.other_names.filter((name) => isOtherScript(name, person.display_script))
}

/** "14 May 1921, Velyki Sorochyntsi, Myrhorod uyezd": the place in full, as named then. */
export function vitalText(vital: Vital | null | undefined): string {
  if (!vital) return ''
  return [vital.date?.display, placeFull(vital.place, vital.place_text)].filter(Boolean).join(', ')
}

/** "14 May 1921, Velyki Sorochyntsi": the date and the settlement, for a one-line list. */
function vitalShort(vital: Vital | null | undefined): string {
  if (!vital) return ''
  return [vital.date?.display, placeSettlement(vital.place, vital.place_text)]
    .filter(Boolean)
    .join(', ')
}

/** "14 May 1921, Velyki Sorochyntsi – 3 Feb 1998, Poltava", "b. 1952", "abt. 1865 – ?". */
export function lifeLine(person: Pick<PersonLike, 'birth' | 'death' | 'living'>): string {
  const born = vitalShort(person.birth)
  const died = vitalShort(person.death)
  if (born && died) return `${born} – ${died}`
  if (died) return `d. ${died}`
  if (born) return person.living ? `b. ${born}` : `${born} – ?`
  return person.living ? 'Living, no dates' : 'No dates recorded'
}

/** Birth and death on lines of their own ("b. 14 May 1921, …", "d. 3 Feb 1998, …"), so that
 * cutting a long place short on one never hides the other. */
export function vitalLines(person: Pick<PersonLike, 'birth' | 'death' | 'living'>): string[] {
  const born = vitalShort(person.birth)
  const died = vitalShort(person.death)
  const lines = [born && `b. ${born}`, died && `d. ${died}`].filter(Boolean)
  if (lines.length) return lines
  return [person.living ? 'Living, no dates' : 'No dates recorded']
}

const EVENT_NOUN: Record<string, string> = {
  birth: 'Birth',
  baptism: 'Baptism',
  death: 'Death',
  burial: 'Burial',
  cremation: 'Cremation',
}

/** Competing claims of each conflicting fact: preferred first ("Birth year 1921 or 1923"). */
export function conflictTexts(person: Pick<Person, 'conflicts' | 'events'>): string[] {
  return person.conflicts.map((type) => {
    const claims = claimsOf(person.events, type)
    const noun = EVENT_NOUN[type] ?? type
    const years = claims.map((claim) => claim.date?.start?.year)
    const dates = claims.map((claim) => claim.date?.display).filter((d): d is string => !!d)
    if (years.every((year) => year !== undefined) && new Set(years).size === years.length) {
      return `${noun} year ${years.join(' or ')}`
    }
    if (dates.length > 1) return `${noun} ${[...new Set(dates)].join(' or ')}`
    const byKey = new Map<string, string>()
    const shown = placeContrast(claims)
    for (const [index, key] of placeKeys(claims).entries()) {
      if (key && !byKey.has(key)) byKey.set(key, shown[index]!)
    }
    const places = [...byKey.values()]
    return places.length > 1 ? `${noun} place ${places.join(' or ')}` : `${noun}: competing records`
  })
}

/** The person's own claims of one event type, the preferred one first. */
export function claimsOf(events: PersonEvent[], type: string): PersonEvent[] {
  return events
    .filter((event) => event.type === type && event.role === 'principal' && !event.family)
    .sort((a, b) => Number(b.preferred) - Number(a.preferred))
}

/** Short tree-node form of a conflict, for the summary only types are known. */
export function conflictHint(conflicts: string[]): string {
  if (!conflicts.length) return ''
  return `Conflicting ${conflicts.map((type) => (EVENT_NOUN[type] ?? type).toLowerCase()).join(' and ')} records`
}

const KIND_MARK: Partial<Record<ChildRelation, string>> = {
  adopted: 'adoptive',
  foster: 'foster',
}

export function parentLabel(sex: Sex, relation: ChildRelation): string {
  const base = sex === 'male' ? 'Father' : sex === 'female' ? 'Mother' : 'Parent'
  const mark = KIND_MARK[relation]
  return mark ? `${labelCase(mark)} ${base.toLowerCase()}` : base
}

/** A parents' family's heading on the person page: "Adoptive parents" when every parent in it
 *  is one, else "Parents". */
export function parentsHeading(parents: readonly { relation: ChildRelation }[]): string {
  const marks = new Set(parents.map((parent) => KIND_MARK[parent.relation] ?? ''))
  const [mark] = marks
  return marks.size === 1 && mark ? `${labelCase(mark)} parents` : 'Parents'
}

export function childLabel(sex: Sex, relation: ChildRelation): string {
  const base = sex === 'male' ? 'Son' : sex === 'female' ? 'Daughter' : 'Child'
  const mark = relation === 'adopted' ? 'adopted' : KIND_MARK[relation]
  return mark ? `${labelCase(mark)} ${base.toLowerCase()}` : base
}

/** A partner's role: Husband / Wife / Spouse in a marriage, Partner otherwise. It also heads the
 *  family's section on the Relatives card, as «Parents» heads the parents'. */
export function partnerLabel(sex: Sex, kind: string): string {
  if (kind !== 'married') return 'Partner'
  return sex === 'male' ? 'Husband' : sex === 'female' ? 'Wife' : 'Spouse'
}

export function siblingLabel(sibling: Sibling): string {
  const sex = sibling.person.sex
  const base = sex === 'male' ? 'brother' : sex === 'female' ? 'sister' : 'sibling'
  if (sibling.kind === 'full') return labelCase(base)
  if (sibling.kind === 'half') {
    const via = viaParents(sibling)
    return via ? `Half-${base} · ${via}` : `Half-${base}`
  }
  return `${labelCase(sibling.kind === 'adoptive' ? 'adoptive' : 'step')} ${base}`
}

/** "Stepmother · Petro's wife": a parent's partner who is not the person's parent. */
export function stepParentLabel(step: StepParent): string {
  const sex = step.person.sex
  const base = sex === 'male' ? 'Stepfather' : sex === 'female' ? 'Stepmother' : 'Step-parent'
  const partner = partnerLabel(sex, step.kind).toLowerCase()
  return `${base} · ${givenName(step.parent)}'s ${step.ended ? `ex-${partner}` : partner}`
}

/** "Stepson · Petro's son": a partner's child who is not the person's own. */
export function stepchildLabel(child: StepChild, partner: PersonSummary): string {
  const sex = child.person.sex
  const base = sex === 'male' ? 'Stepson' : sex === 'female' ? 'Stepdaughter' : 'Stepchild'
  const of = sex === 'male' ? 'son' : sex === 'female' ? 'daughter' : 'child'
  return `${base} · ${givenName(partner)}'s ${of}`
}

/** "m. 1947", "m. 1972 · div. 1980", "partners" for a family line. */
export function familyDates(family: {
  kind: string
  marriage: { date: { display: string } | null } | null
  divorce: { date: { display: string } | null } | null
  ended: boolean
}): string {
  const parts: string[] = []
  const married = family.marriage?.date?.display
  const divorced = family.divorce?.date?.display
  if (married) parts.push(`m. ${married}`)
  else if (family.kind === 'married') parts.push('married')
  else if (family.kind === 'partners') parts.push('partners')
  if (divorced) parts.push(`div. ${divorced}`)
  else if (family.ended) parts.push('ended')
  return parts.join(' · ')
}

/** A relation word where it starts a label (a Relatives row, the panel's kin line, the path's
 * answer) takes a capital in either language: "Мачуха · дружина батька", as "Stepmother ·
 * Petro's wife". Inside running text the words stay as written. */
export function labelCase(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export interface RelativeLine {
  person: PersonSummary
  role: string
  /** A partner's family line ("m. 1947"). */
  detail: string
}

/** A half-sibling's shared parent(s) by given name: "via Petro & Oksana". */
function viaParents(sibling: Sibling): string {
  if (sibling.kind !== 'half') return ''
  const via = sibling.through.map((parent) => givenName(parent)).join(' & ')
  return via ? `via ${via}` : ''
}

/**
 * Everyone the person page and the tree panel list, in reading order. With `language` 'uk'
 * (the tree's Relation names) each relation is the server's Ukrainian name, the words the
 * tree's cards use, with a capital as the English labels have ("Мачуха · дружина батька",
 * "Єдинокровна сестра · via Petro"); names and the family's dates stay as they are.
 */
export function relativeLines(
  person: Pick<Person, 'relatives'>,
  language: TreeSettings['relation_language'] = 'en',
): RelativeLine[] {
  const uk = language === 'uk'
  const lines: RelativeLine[] = []
  for (const family of person.relatives.parents) {
    for (const parent of family.parents) {
      lines.push({
        person: parent.person,
        role: uk ? labelCase(parent.role_uk) : parentLabel(parent.person.sex, parent.relation),
        detail: '',
      })
    }
  }
  for (const step of person.relatives.step_parents) {
    lines.push({
      person: step.person,
      role: uk ? labelCase(`${step.role_uk} · ${step.link_uk}`) : stepParentLabel(step),
      detail: '',
    })
  }
  for (const family of person.relatives.families) {
    if (family.partner) {
      lines.push({
        person: family.partner,
        role:
          uk && family.partner_role_uk
            ? labelCase(family.partner_role_uk)
            : partnerLabel(family.partner.sex, family.kind),
        detail: familyDates(family),
      })
    }
    for (const child of family.children) {
      lines.push({
        person: child.person,
        role: uk ? labelCase(child.role_uk) : childLabel(child.person.sex, child.relation),
        detail: '',
      })
    }
    const partner = family.partner
    for (const child of partner ? family.stepchildren : []) {
      lines.push({
        person: child.person,
        role: uk
          ? labelCase(`${child.role_uk} · ${child.link_uk}`)
          : stepchildLabel(child, partner!),
        detail: '',
      })
    }
  }
  for (const sibling of person.relatives.siblings) {
    const via = viaParents(sibling)
    lines.push({
      person: sibling.person,
      role: uk
        ? labelCase([sibling.role_uk, via].filter(Boolean).join(' · '))
        : siblingLabel(sibling),
      detail: '',
    })
  }
  return lines
}

export interface FamilyChoice {
  familyId: string
  label: string
}

/** The person's families as an "Edit family" menu names them: parents' first, then their own. */
export function familyChoices(person: Pick<Person, 'relatives'>): FamilyChoice[] {
  const parents = person.relatives.parents.map((family) => ({
    familyId: family.family_id,
    label: family.parents.length
      ? `Parents: ${family.parents.map((parent) => givenName(parent.person)).join(' & ')}`
      : 'Parents not recorded',
  }))
  const own = person.relatives.families.map((family) => ({
    familyId: family.family_id,
    label: family.partner ? `With ${shortName(family.partner)}` : 'Children, no partner recorded',
  }))
  return [...parents, ...own]
}

/** "1 person", "20 people": English words, the reader's digit grouping. */
export function count(n: number, one: string, many: string): string {
  return formatCount(n, { unit: [one, many], copyLocale: 'en' })
}
