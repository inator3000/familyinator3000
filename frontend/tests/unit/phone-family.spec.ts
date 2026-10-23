import { describe, expect, it } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import { phoneFamily } from '../../src/lib/phoneFamily'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// The phone's family diagram (Misaka 19176): the person, parents, grandparents and children.
const tree = mykola as unknown as Tree
const given = (person: { given: string | null } | null) => person?.given ?? null

describe('the family on a phone', () => {
  it('keeps parents, grandparents and children, father’s side first', () => {
    const family = phoneFamily(tree)!
    expect(given(family.person)).toBe('Mykola')
    expect(family.parents.map((parent) => given(parent.person))).toEqual(['Petro', 'Kateryna'])
    expect(family.parents.map((parent) => parent.parents.map(given))).toEqual([
      ['Hryhorii', 'Paraskeviia'],
      ['Fedir', 'Mariia'],
    ])
    expect(family.children.map(given)).toEqual(['Petro', 'Olha', 'Ivan'])
  })

  it('leaves out partners, siblings and everyone further out', () => {
    const family = phoneFamily(tree)!
    const shown = [
      family.person,
      ...family.parents.flatMap((parent) => [parent.person, ...parent.parents]),
      ...family.children,
    ].map(given)
    for (const name of ['Hanna', 'Stepan', 'Lidiia', 'Oleksandra', 'Natalia', 'Andrii'])
      expect(shown).not.toContain(name)
  })

  it('keeps an empty slot for a missing parent, so the other side stays on its side', () => {
    const motherless = {
      ...tree,
      families: tree.families.map((family) =>
        family.children.some((child) => child.person_id === tree.focus_id)
          ? { ...family, partner2_id: null }
          : family,
      ),
    }
    const family = phoneFamily(motherless)!
    expect(family.parents.map((parent) => given(parent.person))).toEqual(['Petro', null])
    expect(family.parents[1].parents).toEqual([null, null])
  })
})
