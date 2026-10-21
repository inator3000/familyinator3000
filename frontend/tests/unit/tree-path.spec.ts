import { describe, expect, it } from 'vitest'
import type { Tree, TreePathLink } from '../../src/api/contracts'
import { cardKin } from '../../src/lib/treeCards'
import { emphasisSegments } from '../../src/lib/treeEmphasis'
import { layoutTree } from '../../src/lib/treeLayout'
import {
  coupleLinks,
  type PathPerson,
  type PathStep,
  pathSentence,
  pathSteps,
  pathTop,
  turnCouples,
} from '../../src/lib/treePath'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// The path between two people in words (the chain's steps, the sentence, the top person), the
// card's relation line, and the wires an emphasised path lights.

const PEOPLE: Record<string, Omit<PathPerson, 'id' | 'full'>> = {
  ivan: { name: 'Ivan', sex: 'male' },
  mykola: { name: 'Mykola', sex: 'male' },
  stepan: { name: 'Stepan', sex: 'male' },
  hryhorii: { name: 'Hryhorii', sex: 'male' },
  ostap: { name: 'Ostap', sex: 'male' },
  vasyl: { name: 'Vasyl', sex: 'male' },
  roman: { name: 'Roman', sex: 'male' },
  petro: { name: 'Petro', sex: 'male' },
  olena: { name: 'Olena', sex: 'female' },
  taras: { name: 'Taras', sex: 'male' },
  kateryna: { name: 'Kateryna', sex: 'female' },
  andrii: { name: 'Andrii', sex: 'male' },
  bohdan: { name: 'Bohdan', sex: 'male' },
  sasha: { name: 'Sasha', sex: 'unknown' },
}
const person = (id: string): PathPerson => ({ id, full: `${PEOPLE[id]!.name} K.`, ...PEOPLE[id]! })
/** A chain from its people and the kinds of its links. */
function chain(ids: string[], kinds: TreePathLink['kind'][], family = (i: number) => `f${i}`) {
  return {
    people: ids,
    links: kinds.map((kind, i) => ({
      from_id: ids[i]!,
      to_id: ids[i + 1]!,
      kind,
      family_id: family(i),
    })),
  }
}
/** The chain as the panel reads it: a couple's step names both. */
const read = (steps: PathStep[]) =>
  steps
    .map((step) => {
      const who = [step, ...(step.partners ?? [])].map((p) => p.name).join(' & ')
      return step.role ? `${who} (${step.role})` : who
    })
    .join(' → ')

describe('the steps of a path', () => {
  it('names the climb from the first person, then each step from the one before', () => {
    const second = chain(
      ['ivan', 'mykola', 'stepan', 'hryhorii', 'ostap', 'roman', 'petro'],
      ['parent', 'parent', 'parent', 'child', 'child', 'child'],
    )
    expect(read(pathSteps(second, person))).toBe(
      'Ivan → Mykola (father) → Stepan (grandfather) → Hryhorii (great-grandfather) → ' +
        'Ostap (his son) → Roman (his son) → Petro (his son)',
    )
  })

  it('spells two greats out and turns three into an ordinal, down the line as well', () => {
    const up = chain(
      ['ivan', 'mykola', 'stepan', 'hryhorii', 'vasyl', 'roman'],
      ['parent', 'parent', 'parent', 'parent', 'parent'],
    )
    expect(pathSteps(up, person).map((step) => step.role)).toEqual([
      '',
      'father',
      'grandfather',
      'great-grandfather',
      'great-great-grandfather',
      '3rd great-grandfather',
    ])
    const down = chain(['olena', 'kateryna', 'sasha'], ['child', 'child'])
    expect(read(pathSteps(down, person))).toBe('Olena → Kateryna (daughter) → Sasha (grandchild)')
  })

  it('reads an in-law and a step-parent through the marriage', () => {
    const inLaw = chain(['ivan', 'kateryna', 'andrii', 'bohdan'], ['partner', 'parent', 'child'])
    expect(read(pathSteps(inLaw, person))).toBe(
      'Ivan → Kateryna (wife) → Andrii (her father) → Bohdan (his son)',
    )
    const step = chain(['ivan', 'olena', 'taras'], ['parent', 'partner'], () => 'together')
    expect(read(pathSteps(step, person))).toBe('Ivan → Olena (mother) → Taras (her husband)')
    // Unmarried partners are partners, and someone of unknown sex is "their".
    expect(read(pathSteps(step, person, new Set(['together'])))).toBe(
      'Ivan → Olena (mother) → Taras (her partner)',
    )
    const theirs = chain(['ivan', 'sasha', 'petro'], ['child', 'child'])
    expect(read(pathSteps(chain(['sasha', 'petro'], ['child']), person))).toBe(
      'Sasha → Petro (son)',
    )
    expect(read(pathSteps(theirs, person))).toBe('Ivan → Sasha (child) → Petro (grandson)')
    const turn = chain(['ivan', 'sasha', 'petro'], ['parent', 'child'])
    expect(read(pathSteps(turn, person))).toBe('Ivan → Sasha (parent) → Petro (their son)')
    // Through you, the next step is yours.
    const you = (id: string) =>
      id === 'ivan' ? { ...person(id), name: 'You', you: true } : person(id)
    const through = chain(['kateryna', 'mykola', 'ivan', 'petro'], ['parent', 'child', 'child'])
    expect(read(pathSteps(through, you))).toBe(
      'Kateryna → Mykola (father) → You (his son) → Petro (your son)',
    )
  })

  it('names a couple the chain turns at as one step, in the plural, and the next as theirs', () => {
    const cousins = chain(
      ['ivan', 'mykola', 'stepan', 'ostap', 'roman'],
      ['parent', 'parent', 'child', 'child'],
    )
    const couples = new Map([['stepan', ['kateryna']]])
    const steps = pathSteps(cousins, person, new Set(), couples)
    expect(read(steps)).toBe(
      'Ivan → Mykola (father) → Stepan & Kateryna (grandparents) → Ostap (their son) → Roman (his son)',
    )
    expect(steps[2]!.partners).toEqual([{ id: 'kateryna', name: 'Kateryna', full: 'Kateryna K.' }])
    // The greats rule holds for the couple too.
    const far = chain(
      ['ivan', 'mykola', 'stepan', 'hryhorii', 'vasyl', 'ostap', 'roman'],
      ['parent', 'parent', 'parent', 'parent', 'parent', 'child'],
    )
    const top = (at: string) => pathSteps(far, person, new Set(), new Map([[at, ['olena']]]))
    expect(top('hryhorii')[3]!.role).toBe('great-grandparents')
    expect(top('ostap')[5]!.role).toBe('3rd great-grandparents')
    expect(top('ostap')[6]!.role).toBe('their son')
    // Siblings below their parents, and an in-law whose side turns at a couple.
    const siblings = chain(['ivan', 'petro', 'taras'], ['parent', 'child'])
    expect(read(pathSteps(siblings, person, new Set(), new Map([['petro', ['olena']]])))).toBe(
      'Ivan → Petro & Olena (parents) → Taras (their son)',
    )
    const inLaw = chain(['ivan', 'kateryna', 'andrii', 'bohdan'], ['partner', 'parent', 'child'])
    expect(read(pathSteps(inLaw, person, new Set(), new Map([['andrii', ['olena']]])))).toBe(
      'Ivan → Kateryna (wife) → Andrii & Olena (her parents) → Bohdan (their son)',
    )
  })

  it('gives each turn partner the turn of the couple they make, when that can be told', () => {
    const cousins = chain(
      ['ivan', 'mykola', 'stepan', 'ostap', 'roman'],
      ['parent', 'parent', 'child', 'child'],
    )
    // One turn: its partner, whatever the drawn families.
    expect(turnCouples({ ...cousins, turn_partners: ['kateryna'] })).toEqual(
      new Map([['stepan', ['kateryna']]]),
    )
    expect(turnCouples({ ...cousins, turn_partners: [] })).toEqual(new Map())
    // Two turns (a relative by marriage): the drawn families tell whose partner is whose.
    const twice = {
      ...chain(
        ['ivan', 'petro', 'taras', 'olena', 'andrii', 'bohdan'],
        ['parent', 'child', 'partner', 'parent', 'child'],
      ),
      turn_partners: ['kateryna', 'sasha'],
    }
    const families = [
      { partner1_id: 'andrii', partner2_id: 'sasha' },
      { partner1_id: 'petro', partner2_id: 'kateryna' },
    ]
    expect(turnCouples(twice, families)).toEqual(
      new Map([
        ['petro', ['kateryna']],
        ['andrii', ['sasha']],
      ]),
    )
    // Not drawn: the chain leaves them out rather than guess.
    expect(turnCouples(twice, [])).toEqual(new Map())
  })

  it('puts a refocus on the common ancestor, or on the first person of a descent', () => {
    const second = chain(
      ['ivan', 'mykola', 'stepan', 'hryhorii', 'ostap', 'roman'],
      ['parent', 'parent', 'parent', 'child', 'child'],
    )
    expect(pathTop(second)).toBe('hryhorii')
    expect(pathTop(chain(['olena', 'kateryna', 'sasha'], ['child', 'child']))).toBe('olena')
    // Through a marriage the top is the highest generation on either side.
    expect(
      pathTop(chain(['ivan', 'kateryna', 'andrii', 'bohdan'], ['partner', 'parent', 'child'])),
    ).toBe('andrii')
  })
})

describe('the path’s sentence', () => {
  const kinship = { name: 'second cousin once removed', coefficient: '1/64', blood: true }
  const found = { people: ['a', 'b'], kinship }

  it('names the relation from you or from the first person, with the distance', () => {
    expect(pathSentence(found, { to: 'Petro', from: 'Ivan', fromHome: true })).toBe(
      'Petro is your second cousin once removed · 1/64',
    )
    expect(pathSentence(found, { to: 'Petro', from: 'Ivan', fromHome: false })).toBe(
      'Petro is Ivan’s second cousin once removed · 1/64',
    )
    expect(pathSentence(found, { to: 'Andrii', from: 'Ivan', fromHome: false, toHome: true })).toBe(
      'You are Ivan’s second cousin once removed · 1/64',
    )
  })

  it('leaves the distance out for an in-law and says when there is no chain', () => {
    const inLaw = {
      people: ['a', 'b'],
      kinship: { name: 'brother-in-law', coefficient: null, blood: false },
    }
    expect(pathSentence(inLaw, { to: 'Bohdan', from: 'Ivan', fromHome: true })).toBe(
      'Bohdan is your brother-in-law',
    )
    expect(
      pathSentence({ people: [], kinship: null }, { to: 'Ostap', from: 'Ivan', fromHome: true }),
    ).toBe('Not related through recorded links')
  })
})

describe('the card’s relation line', () => {
  const uncle = { kinship: { name: 'great-uncle', coefficient: '1/8' } }
  const inLaw = { kinship: { name: 'sister-in-law', coefficient: null } }

  it('shows the relation, the distance or both, as switched on', () => {
    expect(cardKin(uncle, ['relation', 'distance'])).toBe('great-uncle · 1/8')
    expect(cardKin(uncle, ['relation'])).toBe('great-uncle')
    expect(cardKin(uncle, ['distance', 'age'])).toBe('1/8')
    expect(cardKin(uncle, ['patronymic', 'city'])).toBe('')
    expect(cardKin(inLaw, ['relation', 'distance'])).toBe('sister-in-law')
    expect(cardKin(inLaw, ['distance'])).toBe('')
    // The Home person, no Home person, or no connection.
    expect(cardKin({ kinship: null }, ['relation', 'distance'])).toBe('')
  })
})

describe('the lit wires of a path', () => {
  const tree = mykola as unknown as Tree
  const id = (given: string, generation: number) =>
    tree.people.find((p) => p.given === given && p.generation === generation)!.id
  /** The family a child was born into. */
  const family = (child: string) =>
    tree.families.find((f) => f.children.some((c) => c.person_id === child))!.id
  const layout = layoutTree(tree)
  const node = (personId: string) => layout.personNode.get(personId)!

  type Point = [number, number]
  /** Whether the segments form one connected line touching both cards' edges. */
  function joins(segments: ReturnType<typeof emphasisSegments>, a: string, b: string) {
    const ends = segments.flatMap((s): Point[] => [
      [s.x1, s.y1],
      [s.x2, s.y2],
    ])
    const onEdge = ([x, y]: Point, personId: string) => {
      const n = node(personId)
      const within =
        x >= n.x - 0.5 && x <= n.x + n.w + 0.5 && y >= n.y - 0.5 && y <= n.y + n.h + 0.5
      const edge =
        Math.abs(x - n.x) < 0.5 ||
        Math.abs(x - n.x - n.w) < 0.5 ||
        Math.abs(y - n.y) < 0.5 ||
        Math.abs(y - n.y - n.h) < 0.5
      return within && edge
    }
    const touches = (s: (typeof segments)[number], [x, y]: Point) =>
      x >= Math.min(s.x1, s.x2) - 0.5 &&
      x <= Math.max(s.x1, s.x2) + 0.5 &&
      y >= Math.min(s.y1, s.y2) - 0.5 &&
      y <= Math.max(s.y1, s.y2) + 0.5
    // Grow one group from the first segment through shared points.
    const reached = new Set([0])
    for (let grown = true; grown; ) {
      grown = false
      segments.forEach((s, i) => {
        if (reached.has(i)) return
        const near = [...reached].some((j) => {
          const t = segments[j]!
          return (
            touches(t, [s.x1, s.y1]) ||
            touches(t, [s.x2, s.y2]) ||
            touches(s, [t.x1, t.y1]) ||
            touches(s, [t.x2, t.y2])
          )
        })
        if (near) {
          reached.add(i)
          grown = true
        }
      })
    }
    return (
      reached.size === segments.length &&
      ends.some((p) => onEdge(p, a)) &&
      ends.some((p) => onEdge(p, b))
    )
  }

  it('runs a parent–child link from the parent along the family’s lines to the child', () => {
    const [son, father] = [id('Petro', 1), id('Mykola', 0)]
    const segments = emphasisSegments(layout, [
      { from_id: son, to_id: father, kind: 'parent', family_id: family(son) },
    ])
    expect(segments.length).toBeGreaterThanOrEqual(3)
    expect(joins(segments, son, father)).toBe(true)
    // Only the father's half of the couple's line: nothing reaches his wife's card.
    const mother = node(id('Hanna', 0))
    const inside = (x: number, y: number) =>
      x >= mother.x - 0.5 &&
      x <= mother.x + mother.w + 0.5 &&
      y >= mother.y - 0.5 &&
      y <= mother.y + mother.h + 0.5
    expect(segments.some((s) => inside(s.x1, s.y1) || inside(s.x2, s.y2))).toBe(false)
    // The same link read the other way lights the same wires.
    const back = emphasisSegments(layout, [
      { from_id: father, to_id: son, kind: 'child', family_id: family(son) },
    ])
    expect(back).toEqual(segments)
  })

  it('lights the couple’s line for a partner link, and nothing for a family not drawn', () => {
    const [mykolaId, hanna] = [id('Mykola', 0), id('Hanna', 0)]
    const couple = tree.families.find((f) => f.partner1_id === mykolaId && f.partner2_id === hanna)!
    const segments = emphasisSegments(layout, [
      { from_id: mykolaId, to_id: hanna, kind: 'partner', family_id: couple.id },
    ])
    expect(segments).toHaveLength(1)
    expect(joins(segments, mykolaId, hanna)).toBe(true)
    expect(
      emphasisSegments(layout, [
        { from_id: mykolaId, to_id: hanna, kind: 'partner', family_id: 'not-drawn' },
      ]),
    ).toEqual([])
  })

  it('lights the couple a path turns at as one stop: both halves of their line', () => {
    const [petro, mykolaId, hanna, olha] = [
      id('Petro', 1),
      id('Mykola', 0),
      id('Hanna', 0),
      id('Olha', 1),
    ]
    const path = {
      people: [petro, mykolaId, olha],
      links: [
        { from_id: petro, to_id: mykolaId, kind: 'parent' as const, family_id: family(petro) },
        { from_id: mykolaId, to_id: olha, kind: 'child' as const, family_id: family(olha) },
      ],
      turn_partners: [hanna],
    }
    const reaches = (segments: ReturnType<typeof emphasisSegments>, personId: string) => {
      const n = node(personId)
      return segments.some((s) =>
        [
          [s.x1, s.y1],
          [s.x2, s.y2],
        ].some(
          ([x, y]) =>
            x! >= n.x - 0.5 && x! <= n.x + n.w + 0.5 && y! >= n.y - 0.5 && y! <= n.y + n.h + 0.5,
        ),
      )
    }
    expect(reaches(emphasisSegments(layout, path.links), hanna)).toBe(false)
    const segments = emphasisSegments(layout, [...path.links, ...coupleLinks(path)])
    expect(reaches(segments, hanna)).toBe(true)
    expect(joins(segments, petro, olha)).toBe(true)
    expect(joins(segments, hanna, mykolaId)).toBe(true)
    // A half relative's chain has no partner and no extra wire.
    expect(coupleLinks({ ...path, turn_partners: [] })).toEqual([])
  })

  it('chains the links of a longer path into one line, newer generations on top too', () => {
    const ids = [id('Andrii', 2), id('Petro', 1), id('Mykola', 0), id('Petro', -1)]
    const links = [
      { from_id: ids[0]!, to_id: ids[1]!, kind: 'parent' as const, family_id: family(ids[0]!) },
      { from_id: ids[1]!, to_id: ids[2]!, kind: 'parent' as const, family_id: family(ids[1]!) },
      { from_id: ids[2]!, to_id: ids[3]!, kind: 'parent' as const, family_id: family(ids[2]!) },
    ]
    for (const newerOnTop of [false, true]) {
      const placed = layoutTree(tree, undefined, { newerOnTop })
      const segments = emphasisSegments(placed, links)
      const at = (personId: string) => placed.personNode.get(personId)!
      expect(segments.length).toBeGreaterThanOrEqual(9)
      // Every card on the way is touched.
      for (const personId of ids) {
        const n = at(personId)
        expect(
          segments.some((s) =>
            [
              [s.x1, s.y1],
              [s.x2, s.y2],
            ].some(
              ([x, y]) =>
                x! >= n.x - 0.5 &&
                x! <= n.x + n.w + 0.5 &&
                y! >= n.y - 0.5 &&
                y! <= n.y + n.h + 0.5,
            ),
          ),
        ).toBe(true)
      }
    }
  })
})
