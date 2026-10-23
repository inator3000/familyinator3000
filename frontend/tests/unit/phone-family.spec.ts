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

  /** Mykola's parents' family changed by `change`. */
  const withParents = (change: (family: Tree['families'][number]) => Tree['families'][number]) => ({
    ...tree,
    families: tree.families.map((family) =>
      family.children.some((child) => child.person_id === tree.focus_id) ? change(family) : family,
    ),
  })

  it('puts the father on the left when the mother is the first partner', () => {
    const family = phoneFamily(
      withParents((f) => ({ ...f, partner1_id: f.partner2_id, partner2_id: f.partner1_id })),
    )!
    expect(family.parents.map((parent) => given(parent.person))).toEqual(['Petro', 'Kateryna'])
    expect(family.parents[0].parents.map(given)).toEqual(['Hryhorii', 'Paraskeviia'])
  })

  it('keeps a missing father’s slot on the left, whichever partner the mother is', () => {
    for (const change of [
      (f: Tree['families'][number]) => ({ ...f, partner1_id: null }),
      (f: Tree['families'][number]) => ({ ...f, partner1_id: f.partner2_id, partner2_id: null }),
    ]) {
      const family = phoneFamily(withParents(change))!
      expect(family.parents.map((parent) => given(parent.person))).toEqual([null, 'Kateryna'])
      expect(family.parents[1].parents.map(given)).toEqual(['Fedir', 'Mariia'])
    }
  })

  it('takes the earlier of two couples with as many birth links', () => {
    const stepan = tree.people.find((person) => person.given === 'Stepan')!
    const kateryna = tree.people.find((person) => person.given === 'Kateryna')!
    const step = {
      ...tree.families[0]!,
      id: 'step-family',
      partner1_id: stepan.id,
      partner2_id: kateryna.id,
      children: [{ person_id: tree.focus_id!, position: 0, relation1: 'step', relation2: 'birth' }],
    }
    const adoptive = withParents((f) => ({
      ...f,
      children: f.children.map((child) =>
        child.person_id === tree.focus_id ? { ...child, relation1: 'adopted' } : child,
      ),
    }))
    const first = phoneFamily({ ...adoptive, families: [step, ...adoptive.families] } as Tree)!
    expect(first.parents.map((parent) => given(parent.person))).toEqual(['Stepan', 'Kateryna'])
    const second = phoneFamily({ ...adoptive, families: [...adoptive.families, step] } as Tree)!
    expect(second.parents.map((parent) => given(parent.person))).toEqual(['Petro', 'Kateryna'])
  })

  it('takes the birth couple over a mother and stepfather listed first', () => {
    const stepan = tree.people.find((person) => person.given === 'Stepan')!
    const kateryna = tree.people.find((person) => person.given === 'Kateryna')!
    const step = {
      ...tree.families[0]!,
      id: 'step-family',
      partner1_id: stepan.id,
      partner2_id: kateryna.id,
      children: [{ person_id: tree.focus_id!, position: 0, relation1: 'step', relation2: 'birth' }],
    }
    const family = phoneFamily({ ...tree, families: [step, ...tree.families] } as Tree)!
    expect(family.parents.map((parent) => given(parent.person))).toEqual(['Petro', 'Kateryna'])
  })
})
