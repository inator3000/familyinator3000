import type { LivingDerived, OldestLine, Vital } from '../api/contracts'

/** The backend's living rule (`domain/people.py`): 110 years, 15 more per generation. */
const LIVING_MAX_YEARS = 110
const YEARS_PER_GENERATION = 15
const MAX_GENERATIONS = 7
const APPROXIMATION_YEARS = 5

export type LivingChoice = 'auto' | 'living' | 'deceased'

export function choiceOf(override: boolean | null): LivingChoice {
  return override === null ? 'auto' : override ? 'living' : 'deceased'
}

export function overrideOf(choice: LivingChoice): boolean | null {
  return choice === 'auto' ? null : choice === 'living'
}

/** "child", "grandchild", "great-grandchild", "2× great-grandchild", … */
function descendantWord(generations: number): string {
  if (generations <= 1) return 'child'
  if (generations === 2) return 'grandchild'
  if (generations === 3) return 'great-grandchild'
  return `${generations - 2}× great-grandchild`
}

function born(when: string | number | null): string {
  return when === null ? '' : ` born ${when}`
}

/** What the records say, as the edit form's Auto states it. */
export function livingText(derived: LivingDerived | null | undefined): string {
  if (!derived) return ''
  const state = derived.living ? 'Living' : 'Deceased'
  const name = derived.relative?.display_name ?? ''
  // The date as recorded ("abt. 1890"); the year is the latest one it can mean, for the math.
  const when = derived.date ?? derived.year
  switch (derived.reason) {
    case 'death_recorded':
      return when === null ? 'Deceased — death recorded' : `Deceased — death recorded, ${when}`
    case 'born_recently':
      return when === null ? 'Living — birth recorded' : `Living — born ${when}`
    case 'born_over_110':
      return when === null
        ? 'Deceased — born over 110 years ago'
        : `Deceased — born ${when}, over 110 years ago`
    case 'descendant_born':
      return `${state} — ${[descendantWord(derived.generations ?? 1), name].filter(Boolean).join(' ')}${born(when)}`
    case 'relative_born':
      return `${state} — ${[derived.relation ?? 'relative', name].filter(Boolean).join(' ')}${born(when)}`
    default:
      return derived.living ? 'Counts as living — no dates yet' : 'Deceased'
  }
}

/** The line under Living / Deceased: the hand-set value with what Auto would say. */
export function overrideText(records: string): string {
  if (!records) return 'Set by hand.'
  return `Set by hand; the records say: ${records.charAt(0).toLowerCase()}${records.slice(1)}`
}

// -- prediction for a person not saved yet -------------------------------------

const ISO = (year: number, month: number, day: number) =>
  `${String(year).padStart(4, '0')}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`

const MONTHS = [
  'january',
  'february',
  'march',
  'april',
  'may',
  'june',
  'july',
  'august',
  'september',
  'october',
  'november',
  'december',
]

function lastDay(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate()
}

interface Part {
  year: number
  month: number | null
  day: number | null
}

function parsePart(tokens: string[]): Part | null {
  const parts = tokens.filter(
    (token) => !/^(@#D?(JULIAN|GREGORIAN)@|JULIAN|GREGORIAN)$/i.test(token),
  )
  const last = parts.at(-1)
  if (!last || !/^\d{1,4}$/.test(last) || parts.length > 3) return null
  let month: number | null = null
  if (parts.length >= 2) {
    const word = parts.at(-2)!.toLowerCase().replace(/\.$/, '')
    const index = MONTHS.findIndex(
      (name) => name === word || (word.length >= 3 && name.startsWith(word)),
    )
    if (index < 0) return null
    month = index + 1
  }
  const day = parts.length === 3 && /^\d{1,2}$/.test(parts[0]!) ? Number(parts[0]) : null
  return { year: Number(last), month, day }
}

function latestOf(part: Part, shiftYears = 0): string {
  const year = part.year + shiftYears
  const month = part.month ?? 12
  return ISO(year, month, part.day ?? lastDay(year, month))
}

function dayBefore(part: Part): string {
  const first = new Date(Date.UTC(part.year, (part.month ?? 1) - 1, part.day ?? 1))
  first.setUTCDate(first.getUTCDate() - 1)
  return first.toISOString().slice(0, 10)
}

/**
 * A typed date ("14 May 1921", "abt. 1890", "bef. 1920", "1941–1945",
 * "BET 1880 AND 1885") as the year it names and the last day it can mean, the way
 * the backend's parser bounds it. `latest` is null for an open end ("aft. 1900").
 * Null when the text is not a date the prediction can read.
 */
function typedDate(text: string): { year: number; latest: string | null } | null {
  let source = text.trim().replace(/\s+/g, ' ')
  if (!source || source.startsWith('(')) return null
  source = source
    .replace(/^INT /i, '')
    .replace(/\s*\(.*\)$/, '')
    .replace(/ O\.?S\.?$/i, '')
  const tokens = source.replace(/\s*[–—]\s*/g, ' – ').split(' ')
  const head = tokens[0]!.toUpperCase().replace(/\.$/, '')
  const rest = tokens.slice(1)
  const split = (word: string) => {
    const index = rest.findIndex((token) => token.toUpperCase() === word)
    return index < 0 ? null : [rest.slice(0, index), rest.slice(index + 1)]
  }
  const pair = (first: string[], second: string[]) => {
    const start = parsePart(first)
    const end = parsePart(second)
    return start && end ? { year: start.year, latest: latestOf(end) } : null
  }
  if (['ABT', 'ABOUT', 'CAL', 'CALC', 'EST'].includes(head)) {
    const part = parsePart(rest)
    return part ? { year: part.year, latest: latestOf(part, APPROXIMATION_YEARS) } : null
  }
  if (['BEF', 'BEFORE'].includes(head)) {
    const part = parsePart(rest)
    return part ? { year: part.year, latest: dayBefore(part) } : null
  }
  if (['AFT', 'AFTER'].includes(head)) {
    const part = parsePart(rest)
    return part ? { year: part.year, latest: null } : null
  }
  if (['BET', 'BETWEEN'].includes(head)) {
    const halves = split('AND')
    return halves ? pair(halves[0]!, halves[1]!) : null
  }
  if (head === 'FROM') {
    const halves = split('TO')
    if (halves) return pair(halves[0]!, halves[1]!)
    const part = parsePart(rest)
    return part ? { year: part.year, latest: null } : null
  }
  if (head === 'TO') {
    const part = parsePart(rest)
    return part ? { year: part.year, latest: latestOf(part) } : null
  }
  const dash = tokens.indexOf('–')
  const hyphen = /^(.*\d)\s*-\s*(\d.*)$/.exec(source)
  if (dash >= 0) return pair(tokens.slice(0, dash), tokens.slice(dash + 1))
  if (hyphen) return pair(hyphen[1]!.split(' '), hyphen[2]!.split(' '))
  const part = parsePart(tokens)
  return part ? { year: part.year, latest: latestOf(part) } : null
}

/** The same day ``years`` earlier; 29 February becomes the 28th (the backend's `years_before`). */
function cutoff(today: Date, years: number): string {
  const year = today.getFullYear() - years
  const month = today.getMonth() + 1
  return ISO(year, month, Math.min(today.getDate(), lastDay(year, month)))
}

export interface Prediction {
  birth: string
  deathDate: string
  deathPlace: string
  /** How the new person joins `anchor`; null for a person on their own. */
  relation: 'parent' | 'partner' | 'child' | 'sibling' | null
  anchor: {
    display_name: string
    birth: Vital | null
    oldest_line: OldestLine | null
  } | null
}

/** What Auto will say once the new person is saved: the backend's rule on what the form holds. */
export function predictLiving(input: Prediction, today = new Date()): string {
  if (input.deathDate.trim()) return 'Deceased — death date given'
  if (input.deathPlace.trim()) return 'Deceased — death place given'
  const own = typedDate(input.birth)
  if (own?.latest) {
    return own.latest < cutoff(today, LIVING_MAX_YEARS)
      ? `Deceased — born ${own.year}, over 110 years ago`
      : `Living — born ${own.year}`
  }
  const anchor = input.anchor
  if (anchor && input.relation === 'parent' && anchor.oldest_line) {
    const line = anchor.oldest_line
    const generations = line.generations + 1
    const limit = LIVING_MAX_YEARS - YEARS_PER_GENERATION * generations
    // By the day, like the backend: the latest birth day before the cutoff.
    if (generations <= MAX_GENERATIONS && line.latest < cutoff(today, limit))
      return `Deceased — ${descendantWord(generations)} ${line.person.display_name} born ${line.date}`
  }
  if (anchor && (input.relation === 'partner' || input.relation === 'sibling')) {
    const date = anchor.birth?.date
    if (date?.latest && date.start && date.latest < cutoff(today, LIVING_MAX_YEARS))
      return `Deceased — ${input.relation} ${anchor.display_name} born ${date.start.year}`
  }
  return 'Counts as living — no dates yet'
}
