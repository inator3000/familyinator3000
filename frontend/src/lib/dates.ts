import type { DateQualifier, DateRead, DateValue } from '../api/contracts'

/** What the date input holds: the qualifier, the typed part(s), the calendar, a kept phrase. */
export interface DateDraft {
  qualifier: DateQualifier
  julian: boolean
  start: string
  end: string
  phrase: string
}

/** The qualifiers the picker offers for a new date. */
export const QUALIFIER_OPTIONS: { label: string; value: DateQualifier }[] = [
  { label: 'Exact', value: 'exact' },
  { label: 'About', value: 'about' },
  { label: 'Before', value: 'before' },
  { label: 'After', value: 'after' },
  { label: 'Between', value: 'between' },
  { label: 'From–to', value: 'from_to' },
]

/** Qualifiers only existing data has; the picker shows one while it is the date's own. */
export const KEPT_QUALIFIERS: Partial<Record<DateQualifier, string>> = {
  calculated: 'Calculated',
  estimated: 'Estimated',
  from: 'From',
  to: 'To',
}

const PREFIX: Partial<Record<DateQualifier, string>> = {
  about: 'ABT',
  calculated: 'CAL',
  estimated: 'EST',
  before: 'BEF',
  after: 'AFT',
  from: 'FROM',
  to: 'TO',
}
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function isRanged(qualifier: DateQualifier): boolean {
  return qualifier === 'between' || qualifier === 'from_to'
}

/** {year 1921, month 5, day 14} → "14 May 1921"; "May 1921"; "1921". */
export function partText(
  part: { year: number; month: number | null; day: number | null } | null,
): string {
  if (!part) return ''
  const pieces: string[] = []
  if (part.day !== null) pieces.push(String(part.day))
  if (part.month !== null) pieces.push(MONTHS[part.month - 1] ?? String(part.month))
  pieces.push(String(part.year))
  return pieces.join(' ')
}

function emptyDraft(): DateDraft {
  return { qualifier: 'exact', julian: false, start: '', end: '', phrase: '' }
}

/** A stored date as the input shows it, so saving it unchanged sends the same date. */
export function draftFromDate(date: DateRead | null | undefined): DateDraft {
  if (!date) return emptyDraft()
  return {
    qualifier: date.qualifier,
    julian: date.calendar === 'julian',
    start: partText(date.start),
    end: partText(date.end),
    phrase: date.phrase ?? '',
  }
}

/**
 * The text the API parses (`ABT 14 May 1921`, `BET @#DJULIAN@ 1880 AND @#DJULIAN@ 1885`)
 * plus a kept phrase; null when nothing is typed.
 */
export function composeDate(draft: DateDraft): DateValue | null {
  const tidy = (text: string) => text.trim().replace(/\s+/g, ' ')
  const part = (text: string) => (draft.julian ? `@#DJULIAN@ ${tidy(text)}` : tidy(text)).trim()
  const start = tidy(draft.start)
  const phrase = draft.phrase.trim()
  if (!start) return phrase ? { phrase } : null
  let text: string
  if (draft.qualifier === 'between') text = `BET ${part(start)} AND ${part(draft.end)}`
  else if (draft.qualifier === 'from_to') text = `FROM ${part(start)} TO ${part(draft.end)}`
  else if (draft.qualifier === 'exact') text = part(start)
  else text = `${PREFIX[draft.qualifier]} ${part(start)}`
  return phrase ? { text: text.trim(), phrase } : { text: text.trim() }
}

/** The date as the input would send it untouched; compare to skip unchanged dates. */
export function dateKey(value: DateValue | null): string {
  return value ? JSON.stringify([value.text ?? null, value.phrase ?? null]) : ''
}

/** The browser's calendar date, "2026-10-21". */
export function localDay(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/** "2026-10-21" → "21 October": the day as given, whatever the browser's zone. */
export function dayAndMonth(day: string): string {
  const [year, month, date] = day.split('-').map(Number)
  return new Date(Date.UTC(year!, month! - 1, date!)).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'long',
    timeZone: 'UTC',
  })
}

// One date of a display text: its qualifier (or the "and" of a range), day, month and year,
// after the "b." / "d." / "m." / "div." a lifespan or a family line puts before it.
const ONE_DATE =
  /(?:(?:b|d|m|div)\. )?(?:(?:abt|calc|est|bef|aft|bet)\. |(?:from|to|and) )?(?:\d{1,2} )?(?:[A-Z][a-z]{2} )?\d{1,4}\b/g

/**
 * The server's date text with each date held together by no-break spaces, so a narrow column
 * wraps it only between dates: "bet. 3 May 1950" / "and 4 Jun 1952", "3 May 1910–" /
 * "4 Jun 1912", "abt. 21 Feb 1894" / "O.S.". It reads the same; phrases pass through.
 */
export function unbrokenDate(display: string): string {
  return display.replace(ONE_DATE, (date) => date.replaceAll(' ', '\u00a0'))
}
