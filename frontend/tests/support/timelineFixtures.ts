import type { Lifespan, PersonSummary } from '../../src/api/contracts'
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
