import { describe, expect, it } from 'vitest'
import type { Person } from '../../src/api/contracts'
import { suggestionsFor } from '../../src/lib/suggestions'

const date = (year: number) => ({
  qualifier: 'exact' as const,
  calendar: 'gregorian' as const,
  start: { year, month: null, day: null },
  end: null,
  phrase: null,
  display: String(year),
  gedcom: String(year),
  earliest: `${year}-01-01`,
  latest: `${year}-12-31`,
  sort_key: year * 10000,
})
const birthEvent = (id: string, year: number) =>
  ({
    id,
    type: 'birth',
    custom_type: null,
    label: 'Birth',
    date: date(year),
    place_text: null,
    description: null,
    note: null,
    participants: [],
    role: 'principal',
    preferred: id === 'b1',
    family: null,
  }) as unknown as Person['events'][number]

function person(fields: Partial<Person> = {}): Person {
  return {
    surname: 'Kovalenko',
    living: true,
    living_override: null,
    living_derived: {
      living: true,
      reason: 'no_dates',
      year: null,
      date: null,
      relative: null,
      relation: null,
      generations: null,
    },
    birth: { event_id: 'b1', date: date(1921), place_text: null },
    death: null,
    conflicts: [],
    events: [],
    ...fields,
  } as Person
}
const known = { father: false, mother: false }

describe('research suggestions', () => {
  it('has nothing to say about a complete record', () => {
    expect(suggestionsFor(person(), known)).toEqual([])
  })

  it('turns a sparse ancestor into actions: birth, death, parents, surname', () => {
    const paraskeviia = person({
      surname: null,
      living: false,
      birth: null,
      living_derived: {
        living: false,
        reason: 'descendant_born',
        year: 1890,
        date: 'abt. 1890',
        relative: { id: 'p', display_name: 'Petro Kovalenko' },
        relation: null,
        generations: 1,
      },
    })
    const items = suggestionsFor(paraskeviia, { father: true, mother: true })
    expect(items.map((item) => [item.title, item.action])).toEqual([
      ['Add birth', { kind: 'event', type: 'birth' }],
      ['Add death', { kind: 'event', type: 'death' }],
      ['Add parents', { kind: 'parents', sex: null }],
      ['Add the surname', { kind: 'edit' }],
    ])
    expect(items[1]!.text).toBe(
      'Deceased — child Petro Kovalenko born abt. 1890, but no death is recorded.',
    )
  })

  it('asks for the missing parent by sex when one is known', () => {
    const [item] = suggestionsFor(person(), { father: false, mother: true })
    expect(item).toMatchObject({ title: 'Add mother', action: { kind: 'parents', sex: 'female' } })
  })

  it('sends a conflict to the competing records first', () => {
    const mykola = person({
      conflicts: ['birth'],
      events: [birthEvent('b1', 1921), birthEvent('b2', 1923)],
    })
    const [item] = suggestionsFor(mykola, known)
    expect(item).toMatchObject({ title: 'Choose the preferred record', action: { kind: 'claims' } })
    expect(item!.text).toContain('1921 or 1923')
  })

  it('does not ask for a death of the living', () => {
    expect(suggestionsFor(person({ birth: null }), known).map((item) => item.key)).toEqual([
      'birth',
    ])
  })
})
