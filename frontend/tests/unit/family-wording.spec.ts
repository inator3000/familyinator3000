import { describe, expect, it } from 'vitest'
import { ApiError } from '@inator/ui-kit/api'
import type { Person, Sibling } from '../../src/api/contracts'
import { errorAt, familyRule, fieldErrors } from '../../src/lib/errors'
import {
  conflictTexts,
  familyChoices,
  lifeLine,
  parentLabel,
  parentsHeading,
  siblingLabel,
} from '../../src/lib/people'
import type { TreeInput } from '../../src/lib/treeLayout'
import { familyScope } from '../../src/lib/treeScope'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

const given = (tree: TreeInput) =>
  (tree.people as unknown as { given: string; generation: number }[])
    .map((p) => `${p.given}${p.generation}`)
    .sort()

describe('the family card window', () => {
  it('keeps parents with their other families, partners, children and siblings', () => {
    const scoped = familyScope(mykola as TreeInput)
    expect(given(scoped)).toEqual(
      [
        'Hanna0',
        'Ivan1',
        'Kateryna-1',
        'Lidiia0',
        'Mykola0',
        'Olha1',
        'Petro-1',
        'Petro1',
        'Stepan-1',
      ].sort(),
    )
    // Grandparents, Hanna's parents and the children's partners stay in the tree.
    const ids = new Set(scoped.people.map((p) => p.id))
    for (const family of scoped.families) {
      for (const id of [family.partner1_id, family.partner2_id])
        if (id) expect(ids.has(id)).toBe(true)
      for (const child of family.children) expect(ids.has(child.person_id)).toBe(true)
    }
    expect(scoped.missing_parents.every((m) => m.person_id === scoped.focus_id)).toBe(true)
  })
})

function claim(id: string, year: number, display: string, preferred: boolean) {
  return {
    id,
    type: 'birth',
    role: 'principal',
    preferred,
    family: null,
    place_text: null,
    date: { display, start: { year, month: null, day: null } },
  }
}

describe('family wording', () => {
  it('names competing claims with the preferred one first', () => {
    const person = {
      conflicts: ['birth'],
      events: [claim('b', 1923, '1923', false), claim('a', 1921, '14 May 1921', true)],
    } as unknown as Person
    expect(conflictTexts(person)).toEqual(['Birth year 1921 or 1923'])
  })

  it('marks adoptive parents and names the shared parent of a half-sibling', () => {
    expect(parentLabel('female', 'adopted')).toBe('Adoptive mother')
    expect(parentLabel('male', 'birth')).toBe('Father')
    const half = {
      kind: 'half',
      person: { sex: 'female' },
      through: [{ given: 'Kateryna', display_name: 'Kateryna Bondar' }],
    } as unknown as Sibling
    expect(siblingLabel(half)).toBe('Half-sister · via Kateryna')
  })

  // The person page's Relatives card heads each parents' family (Misaka 19357).
  it('heads a parents’ family «Adoptive parents» only when every parent in it is adoptive', () => {
    expect(parentsHeading([{ relation: 'adopted' }, { relation: 'adopted' }])).toBe(
      'Adoptive parents',
    )
    expect(parentsHeading([{ relation: 'foster' }])).toBe('Foster parents')
    expect(parentsHeading([{ relation: 'adopted' }, { relation: 'birth' }])).toBe('Parents')
    expect(parentsHeading([{ relation: 'birth' }, { relation: 'birth' }])).toBe('Parents')
  })

  it('reads a lifespan line with places, and a living person without a death', () => {
    const vital = (display: string, place: string | null) => ({
      event_id: 'e',
      date: { display },
      place_text: place,
    })
    expect(
      lifeLine({
        birth: vital('14 May 1921', 'Velyki Sorochyntsi'),
        death: vital('3 Feb 1998', 'Poltava'),
        living: false,
      } as never),
    ).toBe('14 May 1921, Velyki Sorochyntsi – 3 Feb 1998, Poltava')
    expect(lifeLine({ birth: vital('1952', null), death: null, living: true } as never)).toBe(
      'b. 1952',
    )
  })

  it('reads a linked place by the settlement it lay in, as named on the day', () => {
    const born = {
      event_id: 'e',
      date: { display: '12 Dec 1997' },
      place: {
        id: 'p',
        type: 'building',
        name: 'vul. Lenina 31',
        name_today: 'vul. Tsentralna 31',
        name_then: 'vul. Lenina 31, Novosilky, Cherniakhiv raion',
        name_now: 'vul. Tsentralna 31, Novosilky, Zhytomyr raion',
        settlement: 'Novosilky',
      },
      place_text: null,
    }
    expect(lifeLine({ birth: born, death: null, living: true } as never)).toBe(
      'b. 12 Dec 1997, Novosilky',
    )
  })

  it('puts a 422 date message on the field it names', () => {
    const response = new Response(null, { status: 422 })
    const error = new ApiError(
      response,
      'invalid',
      {
        detail: [
          {
            loc: ['body', 'person', 'birth', 'date'],
            msg: "Value error, start.month: Unknown month 'Mai'",
          },
        ],
      },
      'POST',
    )
    const errors = fieldErrors(error)
    expect(errorAt(errors, 'birth', 'date')).toBe("Unknown month 'Mai'")
    expect(errorAt(errors, 'death', 'date')).toBe('')
  })
})

describe('family rules and choices', () => {
  const refused = (status: number, code: string, params: Record<string, string>) =>
    new ApiError(
      new Response(null, { status }),
      'refused',
      { detail: { code, message: 'server words', params } },
      'POST',
    )

  it('words each graph rule and keeps the existing family of a duplicate pair', () => {
    expect(familyRule(refused(422, 'family.cycle', { path: 'person_id' }))).toEqual({
      code: 'family.cycle',
      message: 'That would make someone their own ancestor.',
      path: 'person_id',
      existingFamilyId: null,
    })
    expect(
      familyRule(refused(409, 'family.duplicate_pair', { family_id: 'f2', path: 'partner2_id' })),
    ).toMatchObject({ existingFamilyId: 'f2', path: 'partner2_id' })
    expect(familyRule(refused(422, 'event.custom_type', { path: 'custom_type' }))).toBeNull()
    expect(familyRule(new Error('offline'))).toBeNull()
  })

  it('lists parents’ families before the person’s own in the edit menu', () => {
    const person = (given: string) => ({ given, birth_surname: 'Kovalenko', display_name: given })
    const record = {
      relatives: {
        parents: [
          { family_id: 'p', parents: [{ person: person('Petro') }, { person: person('Hanna') }] },
          { family_id: 'none', parents: [] },
        ],
        families: [
          { family_id: 'a', partner: person('Liudmyla') },
          { family_id: 'b', partner: null },
        ],
        siblings: [],
        step_parents: [],
      },
    } as unknown as Person
    expect(familyChoices(record)).toEqual([
      { familyId: 'p', label: 'Parents: Petro & Hanna' },
      { familyId: 'none', label: 'Parents not recorded' },
      { familyId: 'a', label: 'With Liudmyla Kovalenko' },
      { familyId: 'b', label: 'Children, no partner recorded' },
    ])
  })
})
