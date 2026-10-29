import type {
  EventType,
  Lifespan,
  TimelineOrder,
  TimelinePage,
  TimelinePeople,
  TimelineScope,
} from '../api/contracts'
import { FAMILY_TYPES, PERSON_TYPES } from './events'

/** One event of the family timeline. */
export type TimelineEvent = TimelinePage['items'][number]

export const SCOPES: { value: TimelineScope; label: string }[] = [
  { value: 'self', label: 'Only them' },
  { value: 'ancestors', label: 'Ancestors' },
  { value: 'descendants', label: 'Descendants' },
  { value: 'everyone', label: 'Everyone' },
]
export const DEFAULT_SCOPE: TimelineScope = 'ancestors'

/** The events list's direction, remembered on this device; newest first unless changed. */
export const ORDERS: { value: TimelineOrder; label: string }[] = [
  { value: 'newest', label: 'Newest first' },
  { value: 'oldest', label: 'Oldest first' },
]
export const ORDER_KEY = 'familyinator.timeline.order'
export const DEFAULT_ORDER: TimelineOrder = 'newest'

/** The event types the list can be narrowed to, people's then families'. */
export const TIMELINE_TYPES: { value: EventType; label: string }[] = [
  ...PERSON_TYPES,
  ...FAMILY_TYPES,
  { value: 'custom', label: 'Other events' },
]

/** "Ancestors of Mykola Kovalenko": what the chart and the list are showing. */
export function scopeText(scope: TimelineScope, name: string): string {
  if (scope === 'self') return name
  if (scope === 'ancestors') return `Ancestors of ${name}`
  if (scope === 'descendants') return `Descendants of ${name}`
  return `Everyone, by generation from ${name}`
}

/** 1 parents, 2 grandparents, … of the focus; -1 children; 0 the focus' own generation. */
export function generationLabel(generation: number | null, focusName: string): string {
  if (generation === null) return 'Not connected'
  if (generation === 0) return focusName || 'Focus'
  const up = generation > 0
  const steps = Math.abs(generation)
  const base = up ? ['Parents', 'Grandparents'] : ['Children', 'Grandchildren']
  if (steps <= 2) return base[steps - 1]!
  const tail = up ? 'grandparents' : 'grandchildren'
  return steps === 3 ? `Great-${tail}` : `${steps - 2}× great-${tail}`
}

export interface GenerationGroup {
  generation: number | null
  people: Lifespan[]
}

/** Oldest generation first, the not-connected last; the server's order inside a group. */
export function groupByGeneration(people: readonly Lifespan[]): GenerationGroup[] {
  const groups = new Map<number | null, Lifespan[]>()
  for (const person of people) {
    const list = groups.get(person.generation) ?? []
    list.push(person)
    groups.set(person.generation, list)
  }
  const rank = (generation: number | null) =>
    generation === null ? Number.NEGATIVE_INFINITY : generation
  return [...groups.entries()]
    .sort(([a], [b]) => rank(b) - rank(a))
    .map(([generation, list]) => ({ generation, people: list }))
}

/**
 * How one end of a bar reads: an exact year, an approximate one (faded), claims that
 * conflict (hatched), open past today (the living) or not known (a short faded stub).
 */
type EndState = 'exact' | 'approx' | 'conflict' | 'open' | 'unknown'

export interface BarShape {
  from: number
  to: number
  start: EndState
  end: EndState
}

/** Years a bar runs when one end is not known: a short stub, faded towards the gap. */
const STUB_YEARS = 12
/** Years before the earliest start on the axis, and past today for the living tails. */
const MARGIN_YEARS = 5
const TAIL_YEARS = 6
const MIN_SPAN = 60

function endState(end: Lifespan['start']): EndState {
  if (!end) return 'unknown'
  if (end.conflict) return 'conflict'
  return end.approx ? 'approx' : 'exact'
}

/** The bar of one person, or null with no year at all (the row says "no dates"). */
export function barShape(lifespan: Lifespan, today: number): BarShape | null {
  const { start, end } = lifespan
  const living = lifespan.person.living && !end
  if (!start && !end) return null
  const from = start ? start.year : end!.year - STUB_YEARS
  let to: number
  if (end) to = end.year
  else if (living) to = today
  else to = Math.min(from + STUB_YEARS, Math.max(today, from))
  return {
    from,
    to: Math.max(to, from),
    start: endState(start),
    end: end ? endState(end) : living ? 'open' : 'unknown',
  }
}

export interface Axis {
  /** First year on the axis (a decade), the current year, the last year drawn (past today). */
  from: number
  today: number
  to: number
  ticks: number[]
}

/** What the server says of the whole scope's years (the chart comes a page at a time). */
export type AxisBounds = Pick<TimelinePeople, 'first_birth' | 'first_death_unborn'>

/** From the earliest year anyone's bar starts (a birth, or a stub before a death without
 *  one), less a margin, to today; decade ticks. */
export function chartAxis(bounds: AxisBounds, today: number): Axis {
  let earliest = today
  if (bounds.first_birth !== null) earliest = Math.min(earliest, bounds.first_birth)
  if (bounds.first_death_unborn !== null)
    earliest = Math.min(earliest, bounds.first_death_unborn - STUB_YEARS)
  let from = Math.floor((earliest - MARGIN_YEARS) / 10) * 10
  if (today - from < MIN_SPAN) from = Math.floor((today - MIN_SPAN) / 10) * 10
  const ticks: number[] = []
  // The last decade tick keeps clear of the "today" label.
  for (let year = from; year <= today - 4; year += 10) ticks.push(year)
  return { from, today, to: today + TAIL_YEARS, ticks }
}

/** Half a tick label ("1920" at the axis' size), the "today" label, and the room kept before it. */
const TICK_HALF_PX = 14
const TODAY_LABEL_PX = 36
const TODAY_GAP_PX = 32

/**
 * The decades that get a label at this scale: a label sits centred on its decade, so one
 * that would stick out of the axis' start or come within ~32 px of "today" is left out
 * (its grid line stays).
 */
export function labelledTicks(axis: Axis, pxPerYear: number): number[] {
  const todayPx = (axis.today - axis.from) * pxPerYear
  return axis.ticks.filter((tick) => {
    const px = (tick - axis.from) * pxPerYear
    return px - TICK_HALF_PX >= 0 && px + TICK_HALF_PX + TODAY_GAP_PX <= todayPx - TODAY_LABEL_PX
  })
}

/** Where a year sits on the axis, in per cent of the chart's width. */
export function axisPercent(axis: Axis, year: number): number {
  return ((year - axis.from) / (axis.to - axis.from)) * 100
}

export interface DecadeGroup {
  key: string
  label: string
  events: TimelineEvent[]
}

/**
 * "1920s" groups in the list's own order; events without a dated year last as "No date". The
 * decade is the one of the year the server files the event under ("bef. 1960" in 1959), so a
 * group never takes an event the list put elsewhere, in either direction.
 */
export function decadeGroups(events: readonly TimelineEvent[]): DecadeGroup[] {
  const groups = new Map<string, DecadeGroup>()
  for (const event of events) {
    const year = event.list_year
    const decade = typeof year === 'number' ? Math.floor(year / 10) * 10 : null
    const key = decade === null ? 'none' : String(decade)
    let group = groups.get(key)
    if (!group) {
      group = { key, label: decade === null ? 'No date' : `${decade}s`, events: [] }
      groups.set(key, group)
    }
    group.events.push(event)
  }
  const list = [...groups.values()]
  return [...list.filter((group) => group.key !== 'none'), ...list.filter((g) => g.key === 'none')]
}

/** An event's people: principals first, then the others in their recorded order. */
export function eventPeople(event: TimelineEvent): TimelineEvent['participants'] {
  return [...event.participants].sort(
    (a, b) =>
      Number(a.role !== 'principal') - Number(b.role !== 'principal') || a.position - b.position,
  )
}
