import type { DateRead, PlaceRecord, PlaceSummary } from '../../src/api/contracts'

export const SOROCHYNTSI = '01a1566f-0000-7000-8000-0000000000c1'
export const MYRHOROD_UYEZD = '01a1566f-0000-7000-8000-0000000000c2'
export const MYRHOROD_RAION = '01a1566f-0000-7000-8000-0000000000c3'
const CHURCH = '01a1566f-0000-7000-8000-0000000000c4'
export const POLTAVA = '01a1566f-0000-7000-8000-0000000000c5'
export const MYKOLA_ID = '01a1566f-0000-7000-8000-0000000000a1'
const S1_ID = '01a1566f-0000-7000-8000-000000000051'

const STAMP = '2026-10-19T00:00:00Z'

type Part = { year: number; month: number | null; day: number | null }
const year = (value: number): Part => ({ year: value, month: null, day: null })

/** A stored range as the API reads it back: TO 1919, FROM 1923, FROM 1919 TO 1925, 1921. */
export function range(
  qualifier: 'to' | 'from' | 'from_to' | 'exact' | 'about',
  start: number,
  end: number | null = null,
): DateRead {
  const prefix = { to: 'to ', from: 'from ', from_to: '', exact: '', about: 'abt. ' }[qualifier]
  const display = qualifier === 'from_to' ? `${start}–${end}` : `${prefix}${start}`
  const gedcom = {
    to: `TO ${start}`,
    from: `FROM ${start}`,
    from_to: `FROM ${start} TO ${end}`,
    exact: `${start}`,
    about: `ABT ${start}`,
  }[qualifier]
  return {
    qualifier,
    calendar: 'gregorian',
    start: year(start),
    end: end === null ? null : year(end),
    phrase: null,
    display,
    gedcom,
    earliest: null,
    latest: null,
    sort_key: start,
  } as DateRead
}

const ref = (id: string, name: string, full: string, type = 'settlement') => ({
  id,
  type,
  name,
  full_name: full,
})

function person(id: string, name: string, lifespan: string) {
  return {
    id,
    display_name: name,
    given: name.split(' ')[0],
    patronymic: null,
    surname: name.split(' ').at(-1),
    birth_surname: name.split(' ').at(-1),
    other_names: [],
    sex: 'male',
    lifespan,
    living: false,
    approx: false,
    age: null,
    age_at_death: null,
    birth: null,
    death: null,
    occupation: null,
    conflict: false,
    conflicts: [],
    sourced: true,
    unsourced_events: 0,
    unsourced_names: 0,
    portrait_url: null,
    updated_at: STAMP,
  }
}

/** Velyki Sorochyntsi as `GET /places/{id}` gives it: Sorochintsy until 1919, in Myrhorod
 * uyezd until 1923 then Myrhorod raion, the church inside, Mykola born here, S1 made here. */
export function sorochyntsi(overrides: Partial<PlaceRecord> = {}): PlaceRecord {
  const record = {
    ...ref(SOROCHYNTSI, 'Velyki Sorochyntsi', 'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast'),
    other_names: ['Sorochintsy'],
    events: 4,
    people: 1,
    children: 1,
    latitude: 49.9833,
    longitude: 33.6167,
    note: 'Gogol was born here.',
    names: [
      { name: 'Sorochintsy', lang: 'ru', position: 0, valid: range('to', 1919), current: false },
      {
        name: 'Velyki Sorochyntsi',
        lang: 'uk',
        position: 1,
        valid: range('from', 1919),
        current: true,
      },
    ],
    parents: [
      {
        parent: ref(MYRHOROD_UYEZD, 'Myrhorod uyezd', 'Myrhorod uyezd, Poltava oblast', 'district'),
        position: 0,
        valid: range('to', 1923),
        current: false,
        name_then: 'Myrhorod uyezd, Poltava gubernia',
      },
      {
        parent: ref(MYRHOROD_RAION, 'Myrhorod raion', 'Myrhorod raion, Poltava oblast', 'district'),
        position: 1,
        valid: range('from', 1923),
        current: true,
        name_then: 'Myrhorod raion, Poltava oblast',
      },
    ],
    child_places: [
      {
        place: ref(
          CHURCH,
          'Transfiguration Church',
          'Transfiguration Church, Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
          'building',
        ),
        valid: null,
        current: true,
      },
    ],
    people_here: [
      {
        person: person(MYKOLA_ID, 'Mykola Kovalenko', '1921–1994'),
        events: [
          {
            id: '01a1566f-0000-7000-8000-0000000000e1',
            type: 'birth',
            custom_type: null,
            label: 'Birth',
            date: { ...range('exact', 1921), display: '14 May 1921' },
            place: {
              id: SOROCHYNTSI,
              type: 'settlement',
              name: 'Velyki Sorochyntsi',
              name_today: 'Velyki Sorochyntsi',
              name_then: 'Velyki Sorochyntsi, Myrhorod raion, Poltava gubernia',
              name_now: 'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
            },
            place_text: 'Bolshiye Sorochintsy',
            description: null,
            note: null,
            participants: [],
            proof: 'confirmed',
            citations: [],
            media: [],
            role: 'principal',
            created_at: STAMP,
            updated_at: STAMP,
          },
        ],
      },
    ],
    born_here: [person(MYKOLA_ID, 'Mykola Kovalenko', '1921–1994')],
    married_here: [],
    died_here: [],
    events_cursor: null,
    people_cursor: null,
    born_cursor: null,
    married_cursor: null,
    died_cursor: null,
    sources: [
      {
        id: S1_ID,
        number: 1,
        label: 'S1',
        title: 'Metric book, Transfiguration Church, 1921',
        kind: 'church_record',
        call_number: null,
        repository: null,
      },
    ],
    created_at: STAMP,
    updated_at: STAMP,
    ...overrides,
  } as PlaceRecord
  // By date: the same events each once, with whom they are about (the server's order).
  return {
    ...record,
    events_here:
      overrides.events_here ??
      record.people_here.flatMap(({ person, events }) =>
        events.map(({ role: _role, ...event }) => ({
          ...event,
          people: [{ id: person.id, display_name: person.display_name }],
        })),
      ),
  }
}

/** A list row as `GET /places` gives it. */
function placeSummary(
  id: string,
  name: string,
  full: string,
  overrides: Partial<PlaceSummary> = {},
): PlaceSummary {
  return {
    ...ref(id, name, full),
    other_names: [],
    events: 0,
    people: 0,
    children: 0,
    ...overrides,
  } as PlaceSummary
}

/** The archive's places as a search answers them. */
export const placeRows = [
  placeSummary(
    SOROCHYNTSI,
    'Velyki Sorochyntsi',
    'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
    {
      other_names: ['Sorochintsy'],
      events: 4,
      people: 3,
      children: 1,
    },
  ),
  placeSummary(MYRHOROD_RAION, 'Myrhorod raion', 'Myrhorod raion, Poltava oblast', {
    type: 'district',
  }),
  placeSummary(POLTAVA, 'Poltava', 'Poltava, Poltava oblast', { events: 9, people: 5 }),
]
