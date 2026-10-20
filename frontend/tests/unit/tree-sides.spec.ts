import { describe, expect, it } from 'vitest'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  type TreeInput,
  type TreeLayout,
} from '../../src/lib/treeLayout'
import { familySides } from '../../src/lib/treeSides'
import lysenkoAll from '../fixtures/lysenko-taras-all-3-2.json'
import { child, danylo, family, person } from '../support/danyloTree'

const SIDES: Record<string, string[]> = {
  paternal: ['Ivan', 'Hanna', 'Bohdan', 'Lesia', 'Marko', 'Taras', 'Zlata', 'Yurii'],
  maternal: ['Petro', 'Nina', 'Orysia', 'Andrii', 'Olha', 'Kira', 'Dana'],
  'partner-paternal': ['Hryhorii', 'Paraska', 'Stepan', 'Vasyl'],
  'partner-maternal': ['Yevheniia'],
}
const NEUTRAL = [
  'Danylo',
  'Sofiia',
  'Ira',
  'Hlib',
  'Ostap',
  'Vira',
  'Kyrylo',
  'Alla',
  'Mariia',
  'Kateryna',
  'Roma',
]

describe('family sides', () => {
  const { partnerId, sides } = familySides(danylo)

  it("puts each relative on the father's or the mother's side, with the people married into it", () => {
    for (const [side, people] of Object.entries(SIDES).slice(0, 2)) {
      for (const id of people) expect(sides.get(id), id).toEqual([side])
    }
  })

  it("puts the partner's relatives on her father's and mother's sides", () => {
    for (const [side, people] of Object.entries(SIDES).slice(2)) {
      for (const id of people) expect(sides.get(id), id).toEqual([side])
    }
  })

  it('keeps the focus, the full sister, the descendants and the in-laws of that group neutral', () => {
    // Also the partner, her sister and the first wife; and the father's step-son, who is
    // nobody's child by descent here.
    for (const id of NEUTRAL) expect(sides.get(id), id).toBeUndefined()
    expect(sides.size).toBe(Object.values(SIDES).flat().length + 1)
  })

  it('gives a child of a paternal and a maternal cousin both sides', () => {
    expect(sides.get('Lev')).toEqual(['paternal', 'maternal'])
  })

  it('colours the sides of the partner of the marriage that has not ended', () => {
    expect(partnerId).toBe('Mariia')
    // With both marriages ended, the first one.
    const both = structuredClone(danylo)
    both.families.find((f) => f.id === 'own')!.ended = true
    expect(familySides(both).partnerId).toBe('Alla')
    // No partner: no partner's sides.
    const single = {
      ...danylo,
      families: danylo.families.filter((f) => f.id !== 'own' && f.id !== 'first'),
    }
    const { partnerId: none, sides: theirs } = familySides(single)
    expect(none).toBeNull()
    expect([...theirs.values()].flat()).not.toContain('partner-paternal')
  })

  it('reads the parents by sex, else in partner order', () => {
    const swapped = structuredClone(danylo)
    const parents = swapped.families.find((f) => f.id === 'parents')!
    ;[parents.partner1_id, parents.partner2_id] = ['Orysia', 'Bohdan']
    expect(familySides(swapped).sides.get('Ivan')).toEqual(['paternal'])
    // Two mothers: the first partner's side is the "father's".
    for (const p of swapped.people) if (p.id === 'Bohdan') p.sex = 'female'
    expect(familySides(swapped).sides.get('Petro')).toEqual(['paternal'])
    expect(familySides(swapped).sides.get('Ivan')).toEqual(['maternal'])
    // One parent of unknown sex in the second slot: the mother's side.
    const lone = structuredClone(danylo)
    const own = lone.families.find((f) => f.id === 'parents')!
    own.partner1_id = null
    for (const p of lone.people) if (p.id === 'Orysia') p.sex = 'unknown'
    expect(familySides(lone).sides.get('Petro')).toEqual(['maternal'])
    expect(familySides(lone).sides.get('Ivan')).toBeUndefined()
  })

  it("gives a half-brother his mother's side when the focus's father is not recorded", () => {
    // Nazar's father is unknown; his mother Oksana married Ruslan, who raised Nazar (step);
    // their son Hnat shares only Oksana with Nazar. Recording the father must not change it.
    const people = [
      person('Oksana', -1, 'female'),
      person('Ruslan', -1, 'male'),
      person('Nazar', 0, 'male'),
      person('Hnat', 0, 'male'),
    ]
    const steps = family('ruslans', 'Ruslan', 'Oksana', [
      child('Nazar', 0, 'step', 'birth'),
      child('Hnat', 1),
    ])
    const base = { focus_id: 'Nazar', missing_parents: [], more_up: [], more_down: [] }
    const without = familySides({ ...base, people, families: [steps] }).sides
    expect(without.get('Hnat')).toEqual(['maternal'])
    expect(without.get('Ruslan')).toEqual(['maternal'])
    const withFather = familySides({
      ...base,
      people: [...people, person('Borys', -1, 'male')],
      families: [family('first', 'Borys', 'Oksana', [child('Nazar', 0)], { ended: true }), steps],
    }).sides
    expect(withFather.get('Hnat')).toEqual(['maternal'])
    expect(withFather.get('Borys')).toEqual(['paternal'])
  })

  it('takes the sides of the fictional wide family from Taras', () => {
    const tree = lysenkoAll as unknown as TreeInput & { people: { id: string; given: string }[] }
    const { sides: wide } = familySides(tree)
    const of = (given: string) => wide.get(tree.people.find((p) => p.given === given)!.id)
    expect(of('Taras')).toBeUndefined()
    expect(of('Ihor')).toEqual(['paternal'])
    expect(of('Olena')).toEqual(['maternal'])
    expect(of('Khrystyna')).toBeUndefined()
    // Her parents, and the sister's husband (in-law of the neutral group) with his family.
    expect(of('Vitalii')).toBeUndefined()
    expect(of('Arsen')).toBeUndefined()
  })
})

describe('koseki lines', () => {
  const connectors = (layout: TreeLayout) => new Map(layout.connectors.map((c) => [c.familyId, c]))

  it('joins a married couple with a double line, partners and an ended marriage single', () => {
    for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      for (const newerOnTop of [false, true]) {
        const byId = connectors(layoutTree(danylo, options, { newerOnTop }))
        // Married; of unknown kind with a marriage date; partners; ended (dashed).
        expect(byId.get('own')!.join!.double).toBe(true)
        expect(byId.get('ivans')!.join!.double).toBe(true)
        expect(byId.get('andriis')!.join!.double).toBe(true)
        expect(byId.get('hlibs')!.join!.double).toBeFalsy()
        expect(byId.get('lesias')!.join!.double).toBeFalsy()
        expect(byId.get('parents')!.join!).toMatchObject({ dashed: true })
        expect(byId.get('parents')!.join!.double).toBeFalsy()
      }
    }
  })

  it("drops a birth child on a single line, an adopted one on a double line, a step-child's on the non-blood line", () => {
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(danylo, DESKTOP_LAYOUT, { newerOnTop })
      const byId = connectors(layout)
      const drop = (familyId: string, id: string) =>
        byId.get(familyId)!.drops.find((d) => d.key === layout.personNode.get(id)!.key)!.segment
      expect(drop('andriis', 'Dana')).toMatchObject({ double: true })
      expect(drop('andriis', 'Dana').quiet).toBeFalsy()
      expect(drop('andriis', 'Kira').double).toBeFalsy()
      expect(drop('second', 'Yurii').double).toBeFalsy()
      // Kyrylo is Zlata's son by birth: a single line, quiet as before (she is no blood
      // relative of Danylo's).
      expect(drop('second', 'Kyrylo').double).toBeFalsy()
      expect(drop('parents', 'Danylo').double).toBeFalsy()
    }
  })

  it("draws a foster child's line double and quiet, a step-only child's dotted", () => {
    const tree = structuredClone(danylo)
    const andriis = tree.families.find((f) => f.id === 'andriis')!
    andriis.children[1] = child('Dana', 1, 'foster', 'step')
    const kira = andriis.children[0]!
    kira.relation1 = 'step'
    kira.relation2 = 'step'
    const layout = layoutTree(tree)
    const byId = connectors(layout)
    const drop = (id: string) =>
      byId.get('andriis')!.drops.find((d) => d.key === layout.personNode.get(id)!.key)!.segment
    expect(drop('Dana')).toMatchObject({ double: true })
    // Fostering makes no one a descendant: no side, and a quiet line, even from a blood uncle.
    expect(drop('Dana').quiet).toBe(true)
    expect(familySides(tree).sides.get('Dana')).toBeUndefined()
    expect(drop('Kira')).toMatchObject({ quiet: true })
    expect(drop('Kira').double).toBeFalsy()
  })
})
