import { describe, expect, it } from 'vitest'
import type { Person, ResearchItem } from '../../src/api/contracts'
import { missingParentsOf, suggestionsFor } from '../../src/lib/suggestions'
import { dateOf, personEvent } from '../support/proofFixtures'

// Which suggestions a record has is the server's rule (backend
// tests/test_research_suggestions.py); the page and the tree's panel put each one in words
// with its action, as these say.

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
    missing_parents: { family_id: null, missing: 0, father: false, mother: false },
    suggestions: [],
    ...fields,
  } as Person
}
const item = (kind: ResearchItem['kind'], fields: Partial<ResearchItem> = {}): ResearchItem => ({
  key: kind.replace('_', '-'),
  kind,
  ...fields,
})

describe('research suggestions', () => {
  it('has nothing to say when the server lists nothing', () => {
    expect(suggestionsFor(person())).toEqual([])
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
      missing_parents: { family_id: null, missing: 2, father: true, mother: true },
      suggestions: [
        item('birth', { event_id: null }),
        item('death'),
        item('parents'),
        item('surname', { name: null, dismissable: true }),
      ],
    })
    const items = suggestionsFor(paraskeviia)
    expect(items.map((entry) => [entry.title, entry.action])).toEqual([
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
    const [entry] = suggestionsFor(
      person({
        missing_parents: { family_id: 'f', missing: 1, father: false, mother: true },
        suggestions: [item('parents')],
      }),
    )
    expect(entry).toMatchObject({ title: 'Add mother', action: { kind: 'parents', sex: 'female' } })
  })

  it('sends a conflict to the competing records', () => {
    const mykola = person({
      conflicts: ['birth'],
      events: [birthEvent('b1', 1921), birthEvent('b2', 1923)],
      suggestions: [item('conflict', { key: 'conflict-birth', event_type: 'birth' })],
    })
    const [entry] = suggestionsFor(mykola)
    expect(entry).toMatchObject({
      key: 'conflict-birth',
      title: 'Choose the preferred record',
      action: { kind: 'claims' },
    })
    expect(entry!.text).toContain('1921 or 1923')
  })
})

describe('source suggestions', () => {
  const hanna = { id: 'f1', partner_id: 'h', partner_name: 'Hanna Shevchuk' }
  const source = (event: ReturnType<typeof personEvent>) =>
    item('source', { key: `source-${event.id}`, event_id: event.id, event_type: event.type })

  it.each([
    ['birth', 'Find a source for the birth'],
    ['marriage', 'Find a source for the marriage'],
    ['death', 'Find a source for the death'],
  ] as const)('a %s without a source opens its sheet', (type, title) => {
    const event = personEvent({
      type,
      date: dateOf(1947),
      ...(type === 'marriage' && { family: hanna }),
    })
    const items = suggestionsFor(person({ events: [event], suggestions: [source(event)] }))
    expect(items).toEqual([
      expect.objectContaining({ title, action: { kind: 'source', eventId: event.id } }),
    ])
  })

  it('names what is recorded, the partner for a marriage', () => {
    const marriage = personEvent({
      type: 'marriage',
      family: hanna,
      date: dateOf(1947, '12 Oct 1947'),
      place_text: 'Lubny',
    })
    const [entry] = suggestionsFor(person({ events: [marriage], suggestions: [source(marriage)] }))
    expect(entry!.text).toBe(
      'The marriage with Hanna Shevchuk (12 Oct 1947, Lubny) has no source yet: cite a record, a certificate, a letter or an interview.',
    )
  })

  it('keeps the server’s order', () => {
    const death = personEvent({ type: 'death', date: dateOf(1998) })
    const marriage = personEvent({ type: 'marriage', family: hanna, date: dateOf(1947) })
    const items = suggestionsFor(
      person({
        events: [death, marriage],
        suggestions: [source(marriage), source(death), item('parents')],
        missing_parents: { family_id: null, missing: 1, father: true, mother: false },
      }),
    )
    expect(items.map((entry) => entry.title)).toEqual([
      'Find a source for the marriage',
      'Find a source for the death',
      'Add father',
    ])
  })
})

// The rest of the Dashboard's "without a source" (#43).
describe('names and other events without a source', () => {
  it('asks for a source for the names, in the edit sheet', () => {
    const items = suggestionsFor(person({ suggestions: [item('names_source', { count: 2 })] }))
    expect(items).toEqual([
      expect.objectContaining({
        key: 'names-source',
        title: 'Find sources for 2 names',
        button: 'Edit names',
        action: { kind: 'edit' },
      }),
    ])
  })

  it('sends the other events to the timeline', () => {
    const items = suggestionsFor(person({ suggestions: [item('events_source', { count: 2 })] }))
    expect(items.map((entry) => [entry.key, entry.title, entry.action])).toEqual([
      ['events-source', 'Find sources for 2 more events', { kind: 'timeline' }],
    ])
    const [one] = suggestionsFor(person({ suggestions: [item('events_source', { count: 1 })] }))
    expect(one!.title).toBe('Find a source for one more event')
  })
})

describe('a birth recorded as a phrase alone', () => {
  it('asks for the date in that birth', () => {
    const items = suggestionsFor(person({ suggestions: [item('birth', { event_id: 'b1' })] }))
    expect(items).toEqual([
      expect.objectContaining({
        key: 'birth',
        action: { kind: 'event', type: 'birth', eventId: 'b1' },
      }),
    ])
  })
})

// The tree's research mode counts a parent gap from the server's `missing_parents`; the page and
// the panel's "Add parents" must agree with it, whatever the filled parents' relations say.
describe('the missing parents, as the server counts them', () => {
  const adoptiveMother = {
    family_id: 'f',
    kind: 'married',
    citations: [],
    parents: [{ person: { id: 'iryna', sex: 'female' }, relation: 'adopted' }],
  }
  const missing = (slots: { missing: number; father: boolean; mother: boolean }) =>
    missingParentsOf({
      relatives: { step_parents: [], parents: [adoptiveMother], families: [], siblings: [] },
      missing_parents: { family_id: 'f', ...slots },
    } as never)

  it('offers the slot the server counts empty beside an adoptive parent, and no more', () => {
    expect(missing({ missing: 1, father: true, mother: false })).toEqual({
      father: true,
      mother: false,
    })
  })

  it('offers nothing when the server counts no parent missing', () => {
    expect(missing({ missing: 0, father: false, mother: false })).toEqual({
      father: false,
      mother: false,
    })
  })

  it('asks for a photo by the server’s Photo gap, each with its action', () => {
    const photo = (gap: NonNullable<Person['photo']>) =>
      suggestionsFor(person({ suggestions: [item('photo', { photo: gap })] })).map((entry) => [
        entry.title,
        entry.button,
        entry.action,
      ])
    expect(photo('none')).toEqual([['Add a photo', 'Add photo', { kind: 'photos', upload: true }]])
    expect(photo('old')).toEqual([
      ['Add a recent photo', 'Add photo', { kind: 'photos', upload: true }],
    ])
    expect(photo('undated')).toEqual([
      ['Date a photo or add a recent one', 'Show photos', { kind: 'photos', upload: false }],
    ])
  })
})

describe('name suggestions from the father', () => {
  it('offers the patronymic and the surname the name forms give, opening the edit with them', () => {
    const items = suggestionsFor(
      person({
        suggestions: [
          item('patronymic', { name: 'Олександрович', dismissable: true }),
          item('surname', { name: 'Гаврилюк', dismissable: true }),
        ],
      }),
    )
    expect(items).toMatchObject([
      {
        title: 'Add patronymic: Олександрович',
        action: { kind: 'edit', prefill: { patronymic: 'Олександрович' } },
      },
      {
        title: 'Add surname: Гаврилюк',
        action: { kind: 'edit', prefill: { surname: 'Гаврилюк' } },
      },
    ])
  })

  it('asks for an unknown surname when the name forms have nothing to offer', () => {
    const items = suggestionsFor(person({ suggestions: [item('surname', { name: null })] }))
    expect(items.map((entry) => entry.title)).toEqual(['Add the surname'])
    expect(items[0]!.action).toEqual({ kind: 'edit' })
  })

  it('asks for an unknown sex with one tap each way, and never sets it', () => {
    const [ask] = suggestionsFor(person({ suggestions: [item('sex', { sex_hint: null })] }))
    expect(ask).toMatchObject({
      key: 'sex',
      title: 'Set sex',
      text: 'Sex unknown. Relation names (son or daughter) and name forms go by it.',
      button: 'Male',
      action: { kind: 'sex', sex: 'male' },
      second: { button: 'Female', action: { kind: 'sex', sex: 'female' } },
    })
  })

  it('offers what the patronymic tells first, and says so', () => {
    const ask = (hint: ResearchItem['sex_hint']) =>
      suggestionsFor(person({ suggestions: [item('sex', { sex_hint: hint })] }))[0]!
    const female = ask({ sex: 'female', patronymic: 'Тарасівна' })
    expect(female.text).toBe('Female · from the patronymic Тарасівна.')
    expect([female.button, female.second?.button]).toEqual(['Female', 'Male'])
    expect(female.action).toEqual({ kind: 'sex', sex: 'female' })
    const male = ask({ sex: 'male', patronymic: 'Тарасович' })
    expect(male.text).toBe('Male · from the patronymic Тарасович.')
    expect([male.button, male.second?.button]).toEqual(['Male', 'Female'])
  })
})

// Misaka 19468: a suggestion that can be true and still not apply has a second answer that
// hides it; a gap has none.
describe('answers that hide a suggestion', () => {
  it('says Keep unknown for the sex, Not needed for the names, Not a duplicate for a twin', () => {
    const twin = { id: 'o', display_name: 'Olena', birth_year: null, reason: 'parents' } as const
    const items = suggestionsFor(
      person({
        conflicts: ['birth'],
        suggestions: [
          item('conflict', { event_type: 'birth' }),
          item('duplicate', { duplicate: twin }),
          item('names_source', { count: 1 }),
          item('birth'),
          item('death'),
          item('parents'),
          item('photo', { photo: 'none' }),
          item('sex', { dismissable: true }),
          item('patronymic', { name: 'Петрович', dismissable: true }),
          item('surname', { name: null, dismissable: true }),
        ],
      }),
    )
    expect(items.map((entry) => [entry.kind, entry.dismiss ?? null])).toEqual([
      ['conflict', null],
      ['duplicate', 'Not a duplicate'],
      ['names_source', null],
      ['birth', null],
      ['death', null],
      ['parents', null],
      ['photo', null],
      ['sex', 'Keep unknown'],
      ['patronymic', 'Not needed'],
      ['surname', 'Not needed'],
    ])
  })
})
