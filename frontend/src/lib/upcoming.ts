// Upcoming dates (Misaka 19771): birthdays, wedding and death anniversaries ahead.
import type { Upcoming, UpcomingPage } from '../api/contracts'
import { displaySurname, shortGiven, shortName } from './people'

/** The Dashboard card's ranges; the choice is kept on this device. */
export const CARD_RANGES = [
  { label: 'Next 7 days', value: '7' },
  { label: 'Next 14 days', value: '14' },
  { label: 'Next 30 days', value: '30' },
] as const
export const CARD_RANGE_KEY = 'familyinator.upcoming.days'
export const DEFAULT_CARD_RANGE = '14'
/** Whose dates: everyone's, or only the member's own Close family. */
export const UPCOMING_WHO = [
  { label: 'Everyone', value: 'all' },
  { label: 'Close family', value: 'close' },
] as const
export type UpcomingWho = (typeof UPCOMING_WHO)[number]['value']
export const CARD_WHO_KEY = 'familyinator.upcoming.who'
/** Rows the card shows before «See all N». */
export const CARD_ROWS = 6

type UpcomingPerson = Upcoming['people'][number]

/** «46», or «abt. 46» for an approximate date. */
function count(item: Upcoming): string {
  return item.approx ? `${item.approx} ${item.years}` : String(item.years)
}
function years(item: Upcoming): string {
  return `${count(item)} ${item.years === 1 ? 'year' : 'years'}`
}

/** «Mykola and Liudmyla Hrytsenko» with one surname, «Mykola Hrytsenko and Liudmyla Koval»
 *  with two (Misaka 20820: by the given names alone it is hard to tell who). */
function couple(first: UpcomingPerson, second: UpcomingPerson | undefined): string {
  if (!second) return shortName(first)
  const surname = displaySurname(first)
  const firstGiven = shortGiven(first)
  const secondGiven = shortGiven(second)
  return firstGiven && secondGiven && surname && surname === displaySurname(second)
    ? `${firstGiven} and ${secondGiven} ${surname}`
    : `${shortName(first)} and ${shortName(second)}`
}

/** «Sofiia Hrytsenko turns 39», «Stepan … would be 100» (or «Stepan …’s birthday» with
 *  Ages of the dead off), «Hnat … died 65 years ago», «Mykola and Liudmyla Hrytsenko: 46
 *  years married» (both living, still married), else «… married 99 years ago»; an approximate
 *  date says «abt.» / «est.» / «calc.» before the number. */
export function upcomingText(item: Upcoming): string {
  const [first, second] = item.people
  if (!first) return ''
  if (item.kind === 'anniversary') {
    const pair = couple(first, second)
    return !item.ended && item.people.every((person) => person.living)
      ? `${pair}: ${years(item)} married`
      : `${pair} married ${years(item)} ago`
  }
  if (item.kind === 'birthday') return `${shortName(first)} turns ${count(item)}`
  if (item.kind === 'birth')
    return item.years === null
      ? `${shortName(first)}’s birthday`
      : `${shortName(first)} would be ${count(item)}`
  return `${shortName(first)} died ${years(item)} ago`
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const FULL_MONTHS = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
]

/** «Today», «Tomorrow», else «Wed 28 Oct»: the day the date comes round; a month-only
 *  date's month: «This month», «November». */
export function whenText(item: Pick<Upcoming, 'on' | 'in_days' | 'month_only'>): string {
  const [y, m, d] = item.on.split('-').map(Number) as [number, number, number]
  if (item.month_only) return item.in_days === 0 ? 'This month' : FULL_MONTHS[m - 1]!
  if (item.in_days === 0) return 'Today'
  if (item.in_days === 1) return 'Tomorrow'
  // A calendar date, not an instant: its weekday is the same in every zone.
  const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay()
  return `${WEEKDAYS[weekday]} ${d} ${MONTHS[m - 1]}`
}

/** The Timeline's Upcoming ranges (`/timeline?upcoming=<days>`): a week to a year. */
export const TIMELINE_RANGES: readonly { label: string; value: string }[] = [
  ...CARD_RANGES,
  { label: 'Next 3 months', value: '92' },
  { label: 'Next year', value: '366' },
]
export const TIMELINE_RANGE_VALUES: readonly string[] = TIMELINE_RANGES.map((range) => range.value)

/** The event types that come round (the server narrows the list to those asked for). */
export const UPCOMING_TYPES = ['birth', 'marriage', 'death'] as const

/** Whether the archive's switches leave nothing to come round (Settings → Upcoming dates). */
export function everyKindOff(page: Pick<UpcomingPage, 'off_types'>): boolean {
  return page.off_types.length === UPCOMING_TYPES.length
}

const NOUNS: Record<(typeof UPCOMING_TYPES)[number], string> = {
  birth: 'birthdays',
  marriage: 'wedding anniversaries',
  death: 'death anniversaries',
}

/** What the list can hold under the switches: «birthdays or anniversaries» with all on,
 *  «birthdays or death anniversaries» with the weddings off. */
export function upcomingNouns(page: Pick<UpcomingPage, 'off_types'>): string {
  if (!page.off_types.length) return 'birthdays or anniversaries'
  return UPCOMING_TYPES.filter((type) => !page.off_types.includes(type))
    .map((type) => NOUNS[type])
    .join(' or ')
}

const TYPE_WORDS: Record<(typeof UPCOMING_TYPES)[number], string> = {
  birth: 'births',
  marriage: 'marriages',
  death: 'deaths',
}

/** The Event types filter when nothing is chosen: «Births, marriages and deaths», less what
 *  the switches leave out («Births and deaths»). */
export function upcomingTypesText(offTypes: readonly string[]): string {
  const words = UPCOMING_TYPES.filter((type) => !offTypes.includes(type)).map(
    (type) => TYPE_WORDS[type],
  )
  const last = words.pop() ?? ''
  const text = words.length ? `${words.join(', ')} and ${last}` : last
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** A day group's title: «Today», «Tomorrow», «Wed 28 Oct», with the year once it is not
 *  this one; the month-only dates' «This month, day unknown», «January 2027, day unknown». */
export function dayTitle(
  item: Pick<Upcoming, 'on' | 'in_days' | 'month_only'>,
  today: string,
): string {
  const when = whenText(item)
  // «Tomorrow» needs no year; a month this year has none either.
  const later = item.month_only ? item.in_days > 0 : item.in_days > 1
  const year = later && item.on.slice(0, 4) !== today.slice(0, 4)
  const title = year ? `${when} ${item.on.slice(0, 4)}` : when
  return item.month_only ? `${title}, day unknown` : title
}
