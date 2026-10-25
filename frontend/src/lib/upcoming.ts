// Upcoming dates (Misaka 19771): birthdays, wedding and death anniversaries ahead.
import type { Upcoming } from '../api/contracts'
import { givenName, shortName } from './people'

/** The Dashboard card's ranges; the choice is kept on this device. */
export const CARD_RANGES = [
  { label: 'Next 7 days', value: '7' },
  { label: 'Next 14 days', value: '14' },
  { label: 'Next 30 days', value: '30' },
] as const
export const CARD_RANGE_KEY = 'familyinator.upcoming.days'
export const DEFAULT_CARD_RANGE = '14'
/** Rows the card shows before «See all N». */
export const CARD_ROWS = 6

function years(n: number): string {
  return n === 1 ? '1 year' : `${n} years`
}

/** «Sofiia Hrytsenko turns 39», «Stepan … would be 100», «Hnat … died 65 years ago»,
 *  «Mykola and Liudmyla: 46 years married» (both living, still married), else «… married
 *  99 years ago». */
export function upcomingText(item: Upcoming): string {
  const [first, second] = item.people
  if (!first) return ''
  if (item.kind === 'anniversary') {
    const pair = second ? `${givenName(first)} and ${givenName(second)}` : givenName(first)
    return !item.ended && item.people.every((person) => person.living)
      ? `${pair}: ${years(item.years)} married`
      : `${pair} married ${years(item.years)} ago`
  }
  if (item.kind === 'birthday') return `${shortName(first)} turns ${item.years}`
  if (item.kind === 'birth') return `${shortName(first)} would be ${item.years}`
  return `${shortName(first)} died ${years(item.years)} ago`
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** «Today», «Tomorrow», else «Wed 28 Oct»: the day the date comes round. */
export function whenText(item: Pick<Upcoming, 'on' | 'in_days'>): string {
  if (item.in_days === 0) return 'Today'
  if (item.in_days === 1) return 'Tomorrow'
  const [y, m, d] = item.on.split('-').map(Number) as [number, number, number]
  // A calendar date, not an instant: its weekday is the same in every zone.
  const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay()
  return `${WEEKDAYS[weekday]} ${d} ${MONTHS[m - 1]}`
}
