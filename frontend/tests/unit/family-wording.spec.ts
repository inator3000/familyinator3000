import { describe, expect, it } from 'vitest'
import { ApiError } from '@inator/ui-kit/api'
import type { Person, Sibling } from '../../src/api/contracts'
import { errorAt, fieldErrors } from '../../src/lib/errors'
import { conflictTexts, lifeLine, parentLabel, siblingLabel } from '../../src/lib/people'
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
