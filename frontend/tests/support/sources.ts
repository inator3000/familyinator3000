import type { SourceRecord } from '../../src/api/contracts'

export const DAPO = '01a1556d-0000-7000-8000-0000000000d1'
const CDIAK = '01a1556d-0000-7000-8000-0000000000d2'
export const S1 = '01a1556d-0000-7000-8000-000000000051'
export const MYKOLA = '01a1556d-2276-7528-824d-ed9b3df1de3e'
const HANNA = '01a1556d-0000-7000-8000-0000000000a1'

export const repositories = [
  {
    id: CDIAK,
    name: 'Central State Historical Archive of Ukraine, Kyiv',
    short_name: 'TsDIAK',
    address: null,
    url: null,
    note: null,
    sources: 0,
    created_at: '2026-10-19T00:00:00Z',
    updated_at: '2026-10-19T00:00:00Z',
  },
  {
    id: DAPO,
    name: 'State Archive of Poltava Oblast',
    short_name: 'DAPO',
    address: null,
    url: null,
    note: null,
    sources: 3,
    created_at: '2026-10-19T00:00:00Z',
    updated_at: '2026-10-19T00:00:00Z',
  },
]

const ref = {
  id: S1,
  number: 1,
  label: 'S1',
  title: 'Metric book, Transfiguration Church, Velyki Sorochyntsi, 1921',
  kind: 'church_record' as const,
  call_number: 'f. 1011, op. 1, spr. 2133',
  repository: { id: DAPO, name: 'State Archive of Poltava Oblast', short_name: 'DAPO' },
}

let citationNumber = 0
function citation(page: string | null, excerpt: string | null = null) {
  citationNumber += 1
  return {
    id: `01a1556d-0000-7000-8000-${String(citationNumber).padStart(12, '0')}`,
    source: ref,
    page,
    quality: 'primary' as const,
    excerpt,
    note: null,
    target: {
      kind: 'event' as const,
      event_id: null,
      person_name_id: null,
      family_id: null,
      child_id: null,
      person_id: null,
    },
    created_at: '2026-10-19T00:00:00Z',
    updated_at: '2026-10-19T00:00:00Z',
  }
}

/** S1 as ``GET /sources/{id}`` gives it: Mykola's birth, baptism and name, and a marriage under both partners. */
export function sourceS1(overrides: Partial<SourceRecord> = {}): SourceRecord {
  citationNumber = 0
  const marriage = citation('ark. 12')
  return {
    ...ref,
    author: 'Transfiguration Church clergy',
    date: {
      qualifier: 'exact',
      calendar: 'gregorian',
      start: { year: 1921, month: null, day: null },
      end: null,
      phrase: null,
      display: '1921',
      gedcom: '1921',
      earliest: '1921-01-01',
      latest: '1921-12-31',
      sort_key: 1,
    },
    place_text: 'Velyki Sorochyntsi',
    url: null,
    note: 'Births, marriages and deaths for 1921.',
    citations: 4,
    people: 2,
    last_cited_at: '2026-10-19T00:00:00Z',
    created_at: '2026-10-19T00:00:00Z',
    updated_at: '2026-10-19T00:00:00Z',
    media: [],
    shows: [
      {
        person_id: HANNA,
        display_name: 'Hanna Shevchuk',
        lifespan: '1926–2009',
        facts: [{ citation: marriage, label: 'Family · Mykola Kovalenko & Hanna Shevchuk' }],
      },
      {
        person_id: MYKOLA,
        display_name: 'Mykola Kovalenko',
        lifespan: '1921–1994',
        facts: [
          {
            citation: citation('ark. 45', 'Born 14 May, baptised 16 May: Nikolai, son of Petr'),
            label: 'Birth · 14 May 1921',
          },
          { citation: citation('ark. 45'), label: 'Baptism · 16 May 1921' },
          {
            citation: citation('ark. 45'),
            label: 'Name · Николай Петровичъ Коваленко',
          },
          { citation: marriage, label: 'Family · Mykola Kovalenko & Hanna Shevchuk' },
        ],
      },
    ],
    ...overrides,
  } as SourceRecord
}

export function path(input: unknown): string {
  const url = input instanceof Request ? input.url : String(input)
  return new URL(url, 'https://family.example.test').pathname.replace(/^\/api/, '')
}

/** Every request the client sent, rebuilt so tests can read method, query and body. */
export function requests(calls: unknown[][]): Request[] {
  return calls.map(
    ([input, init]) =>
      new Request(
        new URL(
          String(input instanceof Request ? input.url : input),
          'https://family.example.test',
        ),
        init as RequestInit,
      ),
  )
}
