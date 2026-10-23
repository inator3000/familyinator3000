import { describe, expect, it } from 'vitest'
import type { Person } from '../../src/api/contracts'
import { missingParentsOf, suggestionsFor } from '../../src/lib/suggestions'
import { citation, dateOf, personEvent, sourceRef } from '../support/proofFixtures'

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

describe('source suggestions', () => {
  const s1 = sourceRef(1, 'Metric book, Transfiguration Church')
  const hanna = { id: 'f1', partner_id: 'h', partner_name: 'Hanna Shevchuk' }
  const cases: [string, Parameters<typeof personEvent>[0], string | null][] = [
    ['an unconfirmed birth', { type: 'birth', date: dateOf(1921) }, 'Find a source for the birth'],
    [
      'an unconfirmed marriage of a family',
      { type: 'marriage', family: hanna, date: dateOf(1947, '12 Oct 1947') },
      'Find a source for the marriage',
    ],
    ['an unconfirmed death', { type: 'death', date: dateOf(1998) }, 'Find a source for the death'],
    ['a confirmed birth', { type: 'birth', citations: [citation(s1)] }, null],
    ['a conflicting birth', { type: 'birth', proof: 'conflicting' }, null],
    ['an unconfirmed birth that is not preferred', { type: 'birth', preferred: false }, null],
    ['a birth the person only witnessed', { type: 'birth', role: 'witness' }, null],
    ['an unconfirmed residence', { type: 'residence' }, null],
  ]
  it.each(cases)('%s', (_, fields, title) => {
    const event = personEvent(fields)
    const items = suggestionsFor(person({ events: [event] }), known)
    const found = items.filter((item) => item.action.kind === 'source')
    if (title === null) {
      expect(found).toEqual([])
      return
    }
    expect(found).toEqual([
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
    const [item] = suggestionsFor(person({ events: [marriage] }), known)
    expect(item!.text).toBe(
      'The marriage with Hanna Shevchuk (12 Oct 1947, Lubny) has no source yet: cite a record, a certificate, a letter or an interview.',
    )
  })

  it('comes after the conflict and before the missing facts: birth, marriage, death', () => {
    const death = personEvent({ type: 'death', date: dateOf(1998) })
    const marriage = personEvent({ type: 'marriage', family: hanna, date: dateOf(1947) })
    const births = [
      personEvent({ id: 'b1', type: 'birth', date: dateOf(1921), proof: 'conflicting' }),
      personEvent({ id: 'b2', type: 'birth', date: dateOf(1923), preferred: false }),
    ]
    const items = suggestionsFor(
      person({ conflicts: ['birth'], events: [death, marriage, ...births], surname: null }),
      { father: true, mother: false },
    )
    expect(items.map((item) => item.title)).toEqual([
      'Choose the preferred record',
      'Find a source for the marriage',
      'Find a source for the death',
      'Add father',
      'Add the surname',
    ])
  })
  it("lists two marriages of one year in the server's order: the exact date before the approximate", () => {
    const olena = { id: 'f2', partner_id: 'o', partner_name: 'Olena Bondar' }
    // The server's order (19263): «5 Mar 1990» ahead of «abt. 1990», though the approximate
    // one's day (1 Jan) comes first.
    const exact = personEvent({
      type: 'marriage',
      family: olena,
      date: { ...dateOf(1990, '5 Mar 1990'), sort_key: 7265520 },
    })
    const approximate = personEvent({
      type: 'marriage',
      family: hanna,
      date: { ...dateOf(1990, 'abt. 1990'), qualifier: 'about', sort_key: 7264880 },
    })
    const items = suggestionsFor(person({ events: [exact, approximate] }), known)
    expect(items.map((item) => item.action)).toEqual([
      { kind: 'source', eventId: exact.id },
      { kind: 'source', eventId: approximate.id },
    ])
  })
})

// The rest of the Dashboard's "without a source" (#43): the tree's research mode counts a
// person with an uncited name or event as unsourced, and its panel lists these suggestions.
describe('names and other events without a source', () => {
  it('asks for a source for the names, in the edit sheet', () => {
    const items = suggestionsFor(person({ unsourced_names: 2, unsourced_events: 0 }), known)
    expect(items).toEqual([
      expect.objectContaining({
        key: 'names-source',
        title: 'Find sources for 2 names',
        button: 'Edit names',
        action: { kind: 'edit' },
      }),
    ])
  })

  it('sends the events beyond the birth, marriages and death to the timeline', () => {
    const birth = personEvent({ type: 'birth', date: dateOf(1921) })
    const items = suggestionsFor(
      person({ events: [birth], unsourced_events: 3, unsourced_names: 0 }),
      known,
    )
    expect(items.map((item) => [item.key, item.title, item.action])).toEqual([
      [`source-${birth.id}`, 'Find a source for the birth', { kind: 'source', eventId: birth.id }],
      ['events-source', 'Find sources for 2 more events', { kind: 'timeline' }],
    ])
  })

  it('has nothing to add when every fact is cited', () => {
    expect(suggestionsFor(person({ unsourced_names: 0, unsourced_events: 0 }), known)).toEqual([])
  })
})

describe('a birth recorded as a phrase alone', () => {
  it('asks for the date in that birth, as the Dashboard counts it undated', () => {
    const phrase = {
      ...date(1921),
      start: null,
      phrase: 'before the war',
      display: '(before the war)',
    }
    const items = suggestionsFor(
      person({ birth: { event_id: 'b1', date: phrase, place: null, place_text: null } } as never),
      known,
    )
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

  it('asks the living for a photo by the server’s Photo gap, each with its action', () => {
    const photo = (gap: Person['photo']) =>
      suggestionsFor(person({ photo: gap }), known)
        .filter((item) => item.key === 'photo')
        .map((item) => [item.title, item.button, item.action])
    expect(photo(null)).toEqual([])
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
        surname: null,
        patronymic: null,
        name_suggestions: { patronymic: 'Олександрович', surname: 'Гаврилюк' },
      }),
      known,
    )
    const patronymic = items.find((item) => item.key === 'patronymic')
    const surname = items.find((item) => item.key === 'surname')
    expect(patronymic).toMatchObject({
      title: 'Add patronymic: Олександрович',
      action: { kind: 'edit', prefill: { patronymic: 'Олександрович' } },
    })
    expect(surname).toMatchObject({
      title: 'Add surname: Гаврилюк',
      action: { kind: 'edit', prefill: { surname: 'Гаврилюк' } },
    })
    // One surname suggestion, the one with a value.
    expect(items.filter((item) => item.key === 'surname')).toHaveLength(1)
  })

  it('keeps asking for an unknown surname when the name forms have nothing to offer', () => {
    const items = suggestionsFor(
      person({ surname: null, name_suggestions: { patronymic: null, surname: null } }),
      known,
    )
    expect(items.map((item) => item.title)).toEqual(['Add the surname'])
    expect(items[0]!.action).toEqual({ kind: 'edit' })
  })

  it('asks for an unknown sex with one tap each way, and never sets it', () => {
    const [ask] = suggestionsFor(person({ sex: 'unknown', sex_hint: null }), known)
    expect(ask).toMatchObject({
      key: 'sex',
      title: 'Set sex',
      button: 'Male',
      action: { kind: 'sex', sex: 'male' },
      second: { button: 'Female', action: { kind: 'sex', sex: 'female' } },
    })
    // A known sex, or "other", is not asked for.
    for (const sex of ['male', 'female', 'other'] as const)
      expect(suggestionsFor(person({ sex }), known).map((item) => item.key)).not.toContain('sex')
  })

  it('offers what the patronymic tells first, and says so', () => {
    const female = suggestionsFor(
      person({ sex: 'unknown', sex_hint: { sex: 'female', patronymic: 'Тарасівна' } }),
      known,
    ).find((item) => item.key === 'sex')
    expect(female?.text).toBe('Female · from the patronymic Тарасівна.')
    expect([female?.button, female?.second?.button]).toEqual(['Female', 'Male'])
    expect(female?.action).toEqual({ kind: 'sex', sex: 'female' })
    const male = suggestionsFor(
      person({ sex: 'unknown', sex_hint: { sex: 'male', patronymic: 'Тарасович' } }),
      known,
    ).find((item) => item.key === 'sex')
    expect(male?.text).toBe('Male · from the patronymic Тарасович.')
    expect([male?.button, male?.second?.button]).toEqual(['Male', 'Female'])
  })
})
