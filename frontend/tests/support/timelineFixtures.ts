import type { Lifespan, PersonSummary, TimelinePeople } from '../../src/api/contracts'
import type { TimelineEvent } from '../../src/lib/timeline'
import { dateOf, summary } from './proofFixtures'

type End = { year: number; approx?: boolean; conflict?: boolean } | null

let serial = 0
const nextId = () => `01a1566f-7000-7000-8000-${String(++serial).padStart(12, '0')}`

/** One row of GET /timeline/people. */
export function lifespan(
  given: string,
  generation: number | null,
  start: End,
  end: End,
  fields: Partial<PersonSummary> = {},
): Lifespan {
  const years = `${start?.year ?? '?'}–${end?.year ?? ''}`
  return {
    person: summary({
      id: nextId(),
      given,
      display_name: `${given} Kovalenko`,
      birth_surname: 'Kovalenko',
      lifespan: years,
      ...fields,
    }),
    generation,
    start: start && { approx: false, conflict: false, ...start },
    end: end && { approx: false, conflict: false, ...end },
  }
}

/** One item of GET /timeline, dated in `year` unless null. */
export function timelineEvent(
  year: number | null,
  fields: Partial<TimelineEvent> = {},
): TimelineEvent {
  return {
    id: nextId(),
    type: 'birth',
    custom_type: null,
    label: 'Birth',
    date: year === null ? null : dateOf(year),
    place: null,
    place_text: null,
    description: null,
    note: null,
    participants: [],
    proof: 'unconfirmed',
    citations: [],
    media: [],
    created_at: '2026-10-19T00:00:00Z',
    updated_at: '2026-10-19T00:00:00Z',
    list_year: year,
    ...fields,
  } as TimelineEvent
}

/** GET /timeline/people over `people` (the whole scope, in the server's order), a page of
 *  them when the query asks (`limit`, `cursor`), with what the server says of all of them. */
export function lifespanPage(
  focus: PersonSummary | null,
  people: Lifespan[],
  query: URLSearchParams = new URLSearchParams(),
): TimelinePeople {
  const start = Number(query.get('cursor') ?? 0)
  const end = start + Number(query.get('limit') ?? people.length)
  const counts = new Map<number | null, number>()
  for (const row of people) counts.set(row.generation, (counts.get(row.generation) ?? 0) + 1)
  const births = people.flatMap((row) => (row.start ? [row.start.year] : []))
  const unborn = people.flatMap((row) => (!row.start && row.end ? [row.end.year] : []))
  return {
    focus,
    people: people.slice(start, end),
    has_more: end < people.length,
    next_cursor: end < people.length ? String(end) : null,
    total: people.length,
    generations: [...counts].map(([generation, count]) => ({ generation, count })),
    first_birth: births.length ? Math.min(...births) : null,
    first_death_unborn: unborn.length ? Math.min(...unborn) : null,
  }
}
