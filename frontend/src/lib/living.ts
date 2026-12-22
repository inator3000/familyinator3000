import type { DateRead, LivingDerived, OldestLine, Vital } from '../api/contracts'

/** The backend's living rule (`domain/people.py`): 110 years, 15 more per generation. */
const LIVING_MAX_YEARS = 110
const YEARS_PER_GENERATION = 15
const MAX_GENERATIONS = 7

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

function lastDay(year: number, month: number): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate()
}

/** The same day ``years`` earlier; 29 February becomes the 28th (the backend's `years_before`). */
function cutoff(today: Date, years: number): string {
  const year = today.getFullYear() - years
  const month = today.getMonth() + 1
  return ISO(year, month, Math.min(today.getDate(), lastDay(year, month)))
}

export interface Prediction {
  /** What the server reads the typed birth date as (`useTypedDate`); null: none, or no date. */
  birth: DateRead | null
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
  const own = input.birth
  if (own?.latest && own.start) {
    return own.latest < cutoff(today, LIVING_MAX_YEARS)
      ? `Deceased — born ${own.start.year}, over 110 years ago`
      : `Living — born ${own.start.year}`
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
