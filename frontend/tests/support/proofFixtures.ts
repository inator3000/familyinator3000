// Payload builders for the proof states: sources, citations, events, names and a whole person
// record with every field the person page reads, so specs only spell out what they test.
import type { Name, Person, PersonEvent, PersonSummary } from '../../src/api/contracts'
import type { components } from '../../src/api/generated/openapi'

type SourceRef = components['schemas']['SourceRefOut']
type Citation = components['schemas']['CitationOut']
type SourceKind = components['schemas']['SourceKind']
type PersonSource = components['schemas']['PersonSourceOut']

const STAMP = '2026-10-19T00:00:00Z'
let serial = 0
const nextId = (prefix: string) => `${prefix}-0000-7000-8000-${String(++serial).padStart(12, '0')}`

export function sourceRef(number: number, title: string, kind: SourceKind = 'other'): SourceRef {
  return {
    id: `01a1556d-5000-7000-8000-${String(number).padStart(12, '0')}`,
    number,
    label: `S${number}`,
    title,
    kind,
    call_number: null,
    repository: null,
  }
}

export function citation(source: SourceRef, fields: Partial<Citation> = {}): Citation {
  return {
    id: nextId('01a1556d-c170'),
    source,
    page: null,
    quality: null,
    excerpt: null,
    note: null,
    target: {
      kind: 'event',
      event_id: null,
      person_name_id: null,
      family_id: null,
      child_id: null,
      person_id: null,
    },
    created_at: STAMP,
    updated_at: STAMP,
    ...fields,
  }
}

export function dateOf(year: number, display = String(year)) {
  return {
    qualifier: 'exact' as const,
    calendar: 'gregorian' as const,
    start: { year, month: null, day: null },
    end: null,
    phrase: null,
    display,
    gedcom: display,
    earliest: `${year}-01-01`,
    latest: `${year}-12-31`,
    sort_key: year * 10000,
  }
}

/** An event of the person, preferred and without a source unless told otherwise. */
export function personEvent(
  fields: Partial<PersonEvent> & { type: PersonEvent['type'] },
): PersonEvent {
  const label = fields.type.charAt(0).toUpperCase() + fields.type.slice(1)
  return {
    id: nextId('01a1556d-e000'),
    custom_type: null,
    label,
    date: null,
    place: null,
    place_text: null,
    description: null,
    note: null,
    participants: [],
    role: 'principal',
    preferred: true,
    family: null,
    proof: fields.citations?.length ? 'confirmed' : 'unconfirmed',
    citations: [],
    media: [],
    created_at: STAMP,
    updated_at: STAMP,
    ...fields,
  } as PersonEvent
}

export function personName(fields: Partial<Name> = {}): Name {
  return {
    id: nextId('01a1556d-a000'),
    position: 0,
    type: 'birth',
    script: 'latin',
    display: 'Mykola Petrovych Kovalenko',
    given: 'Mykola',
    patronymic: 'Petrovych',
    surname: 'Kovalenko',
    prefix: null,
    suffix: null,
    nickname: null,
    note: null,
    proof: fields.citations?.length ? 'confirmed' : 'unconfirmed',
    citations: [],
    ...fields,
  } as Name
}

export function personSource(source: SourceRef, supports: string[]): PersonSource {
  return { source, supports, citations: supports.length }
}

export function summary(fields: Partial<PersonSummary> = {}): PersonSummary {
  return {
    id: nextId('01a1556d-b000'),
    display_name: 'Petro Kovalenko',
    given: 'Petro',
    patronymic: null,
    surname: 'Kovalenko',
    birth_surname: 'Kovalenko',
    other_names: [],
    sex: 'male',
    living: false,
    lifespan: 'abt. 1890 – 1933',
    birth: null,
    death: null,
    approx: true,
    conflict: false,
    conflicts: [],
    occupation: null,
    age: null,
    age_at_death: null,
    sourced: false,
    unsourced_events: 0,
    unsourced_names: 0,
    portrait_url: null,
    updated_at: STAMP,
    ...fields,
  } as PersonSummary
}

/** Mykola as the person page gets him, with nothing recorded beyond what `fields` add. */
export function personRecord(fields: Partial<Person> = {}): Person {
  const names = fields.names ?? [personName()]
  return {
    id: '01a1556d-2276-7528-824d-ed9b3df1de3e',
    display_name: 'Mykola Petrovych Kovalenko',
    given: 'Mykola',
    patronymic: 'Petrovych',
    surname: 'Kovalenko',
    birth_surname: 'Kovalenko',
    other_names: names.slice(1).map(({ type, script, display }) => ({ type, script, display })),
    display_script: names[0]?.script ?? null,
    names,
    sex: 'male',
    living: false,
    living_override: null,
    living_derived: {
      living: false,
      reason: 'death',
      year: null,
      date: null,
      relative: null,
      relation: null,
      generations: null,
    },
    oldest_line: null,
    lifespan: '1921 – 1998',
    birth: null,
    death: null,
    approx: false,
    conflict: false,
    conflicts: [],
    occupation: null,
    age: null,
    age_at_death: null,
    biography: null,
    events: [],
    relatives: { step_parents: [], parents: [], families: [], siblings: [] },
    missing_parents: { family_id: null, missing: 2, father: true, mother: true },
    citations: [],
    sources: [],
    places: [],
    media: [],
    portrait: null,
    portrait_url: null,
    sourced: false,
    unsourced_events: 0,
    unsourced_names: 0,
    created_at: STAMP,
    updated_at: STAMP,
    ...fields,
  } as Person
}
