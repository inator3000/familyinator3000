import { describe, expect, it } from 'vitest'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  marriageText,
  type PlacedNode,
  type Segment,
  type TreeInput,
  type TreeLayout,
  type TreeLayoutOptions,
} from '../../src/lib/treeLayout'
import adopted from '../fixtures/stress-adopted.json'
import aunt from '../fixtures/stress-aunt-with-children.json'
import cousins from '../fixtures/stress-cousin-marriage.json'
import parentless from '../fixtures/stress-parentless-siblings.json'
import pedigree from '../fixtures/stress-pedigree-6.json'
import remarried from '../fixtures/stress-remarried-mother.json'
import singleParent from '../fixtures/stress-single-parent.json'
import threeMarriages from '../fixtures/stress-three-marriages.json'
import andrii from '../fixtures/kovalenko-andrii-3-2.json'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'
import paraskeviia from '../fixtures/kovalenko-paraskeviia-1-1.json'
import petro from '../fixtures/kovalenko-petro-2-1.json'

const fixtures: Record<string, TreeInput> = {
  mykola: mykola as TreeInput,
  andrii: andrii as TreeInput,
  paraskeviia: paraskeviia as TreeInput,
  petro: petro as TreeInput,
  threeMarriages: threeMarriages as TreeInput,
  pedigree: pedigree as TreeInput,
  cousins: cousins as TreeInput,
  singleParent: singleParent as TreeInput,
  parentless: parentless as TreeInput,
  adopted: adopted as TreeInput,
  aunt: aunt as TreeInput,
  remarried: remarried as TreeInput,
  auntFamily: withAuntsFamily(aunt as TreeInput),
}

function nameOf(tree: TreeInput, given: string) {
  const person = (tree.people as { id: string; given?: string | null }[]).find(
    (p) => p.given === given,
  )
  if (!person) throw new Error(`no ${given}`)
  return person.id
}

const centre = (node: PlacedNode) => node.x + node.w / 2

function segmentsOf(layout: TreeLayout): Segment[] {
  return layout.connectors.flatMap((c) => [
    ...(c.join ? [c.join] : []),
    ...(c.stem ? [c.stem] : []),
    ...(c.bar ? [c.bar] : []),
    ...c.drops.map((d) => d.segment),
    ...c.links.flatMap((l) => l.segments),
  ])
}

function expectInvariants(tree: TreeInput, layout: TreeLayout, o: TreeLayoutOptions) {
  const rowTop = (row: number) => row * (o.nodeH + o.gapY)
  const visible = layout.nodes

  // No two boxes overlap, with at least the couple gap between neighbours in a row.
  const byRow = new Map<number, PlacedNode[]>()
  for (const node of visible) byRow.set(node.row, [...(byRow.get(node.row) ?? []), node])
  for (const row of byRow.values()) {
    const sorted = [...row].sort((a, b) => a.x - b.x)
    for (let i = 1; i < sorted.length; i++) {
      const gap = sorted[i]!.x - (sorted[i - 1]!.x + sorted[i - 1]!.w)
      expect(gap, `${sorted[i - 1]!.key} / ${sorted[i]!.key}`).toBeGreaterThanOrEqual(o.gapX - 0.01)
    }
  }

  // Every person once, in its generation row.
  const people = visible.filter((n) => n.kind === 'person')
  expect(people.map((n) => n.personId).sort()).toEqual(tree.people.map((p) => p.id).sort())
  for (const person of tree.people) {
    const node = layout.personNode.get(person.id)!
    expect(node.row).toBe(person.generation)
    expect(node.y).toBe(rowTop(person.generation))
    expect([node.w, node.h]).toEqual([o.nodeW, o.nodeH])
  }

  for (const connector of layout.connectors) {
    // Every child hangs from its family's bar (or straight below the stem), in the next row.
    for (const drop of connector.drops) {
      const child = visible.find((n) => n.key === drop.key)!
      expect(drop.segment.x1).toBeCloseTo(centre(child))
      expect(drop.segment.y2).toBe(child.y)
      const barY = drop.segment.y1
      expect(barY).toBeLessThan(child.y)
      if (connector.bar) {
        expect(connector.bar.y1).toBe(barY)
        expect(centre(child)).toBeGreaterThanOrEqual(connector.bar.x1 - 0.01)
        expect(centre(child)).toBeLessThanOrEqual(connector.bar.x2 + 0.01)
      } else {
        expect(connector.stem!.x1).toBeCloseTo(centre(child))
      }
    }
    // Partners of a family are neighbours: nothing sits between them.
    if (connector.join) {
      const { x1, x2, y1 } = connector.join
      const between = visible.filter(
        (n) => n.y < y1 && n.y + n.h > y1 && n.x + n.w > x1 + 0.01 && n.x < x2 - 0.01,
      )
      expect(between, connector.familyId).toEqual([])
    }
  }

  // Connectors are orthogonal and never run through a node.
  for (const s of segmentsOf(layout)) {
    expect(s.x1 === s.x2 || s.y1 === s.y2, JSON.stringify(s)).toBe(true)
    const [lx, hx] = [Math.min(s.x1, s.x2), Math.max(s.x1, s.x2)]
    const [ly, hy] = [Math.min(s.y1, s.y2), Math.max(s.y1, s.y2)]
    for (const n of visible) {
      const crosses =
        lx < n.x + n.w - 0.5 && hx > n.x + 0.5 && ly < n.y + n.h - 0.5 && hy > n.y + 0.5
      expect(crosses, `${JSON.stringify(s)} through ${n.key}`).toBe(false)
    }
  }

  // Bars in one gap never overlap each other.
  const bars = layout.connectors.flatMap((c) => (c.bar ? [c.bar] : []))
  for (let i = 0; i < bars.length; i++) {
    for (let j = i + 1; j < bars.length; j++) {
      const a = bars[i]!
      const b = bars[j]!
      if (a.y1 !== b.y1) continue
      expect(Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1), 'overlapping bars').toBeLessThan(0)
    }
  }
}

describe('tree layout', () => {
  for (const [name, tree] of Object.entries(fixtures)) {
    for (const [mode, options] of [
      ['desktop', DESKTOP_LAYOUT],
      ['compact', COMPACT_LAYOUT],
    ] as const) {
      it(`keeps the invariants: ${name} (${mode})`, () => {
        expectInvariants(tree, layoutTree(tree, options), options)
      })
    }
  }

  it('gives the same layout for the same input', () => {
    for (const tree of Object.values(fixtures)) {
      const once = layoutTree(tree)
      const again = layoutTree(structuredClone(tree))
      expect(again.nodes).toEqual(once.nodes)
      expect(again.connectors).toEqual(once.connectors)
    }
  })

  it('draws the Kovalenko window like the family reads', () => {
    const tree = fixtures.mykola!
    const layout = layoutTree(tree)
    const at = (given: string) => layout.personNode.get(nameOf(tree, given))!
    // Ancestors above, descendants below.
    expect(at('Mykola').row).toBe(0)
    expect(at('Hryhorii').row).toBe(-2)
    expect(at('Andrii').row).toBe(2)
    // Mykola's mother's other family sits on his outer side, Lidiia left of the main line.
    expect(centre(at('Stepan'))).toBeLessThan(centre(at('Kateryna')))
    expect(centre(at('Kateryna'))).toBeLessThan(centre(at('Petro')))
    expect(centre(at('Lidiia'))).toBeLessThan(centre(at('Mykola')))
    // Hanna's parents above Hanna, right of Mykola's.
    expect(centre(at('Ivan'))).toBeGreaterThan(centre(at('Petro')))
    // Several partners on both sides in date order: Liudmyla – Petro – Natalia.
    const petroM = layout.personNode.get(
      (tree.people as { id: string; given: string; generation: number }[]).find(
        (p) => p.given === 'Petro' && p.generation === 1,
      )!.id,
    )!
    expect(centre(at('Liudmyla'))).toBeLessThan(centre(petroM))
    expect(centre(at('Natalia'))).toBeGreaterThan(centre(petroM))
    expect(centre(at('Iryna'))).toBeLessThan(centre(at('Andrii')))
    // Ghost slots above the four great-grandparent lines and Hanna's parents.
    const ghosts = layout.nodes.filter((n) => n.kind === 'ghost')
    expect(ghosts.map((g) => g.personId).sort()).toEqual(
      tree.missing_parents
        .filter((m) => m.direct)
        .map((m) => m.person_id)
        .sort(),
    )
    expect(layout.labels.map((l) => l.text).sort()).toEqual(['1936', '1947', '1972 ÷ 1980', '1989'])
    expect(layout.labels.find((l) => l.text === '1972 ÷ 1980')!.ended).toBe(true)
  })

  it('keeps a third marriage beside the second with a reference node', () => {
    const tree = fixtures.threeMarriages!
    const layout = layoutTree(tree)
    const taras = nameOf(tree, 'Taras')
    const refs = layout.nodes.filter((n) => n.kind === 'ref')
    expect(refs.map((r) => r.personId)).toEqual([taras])
    const wives = ['Oksana', 'Maryna', 'Daryna'].map((g) =>
      centre(layout.personNode.get(nameOf(tree, g))!),
    )
    expect(wives[0]).toBeLessThan(centre(layout.personNode.get(taras)!))
    expect(wives[1]).toBeGreaterThan(centre(layout.personNode.get(taras)!))
    expect(wives[2]).toBeGreaterThan(wives[1]!)
  })

  it('draws an adopted child once, under the birth family, with a dashed link to the other', () => {
    const tree = fixtures.adopted!
    const layout = layoutTree(tree)
    const child = layout.personNode.get(nameOf(tree, 'Kostiantyn'))!
    const birth = tree.families.find((f) =>
      f.children.some((c) => c.relation1 === 'birth' && c.person_id === child.personId),
    )!
    const adoptive = tree.families.find((f) => f !== birth)!
    const byFamily = new Map(layout.connectors.map((c) => [c.familyId, c]))
    expect(byFamily.get(birth.id)!.drops.map((d) => d.key)).toEqual([child.key])
    const link = byFamily.get(adoptive.id)!.links
    expect(link.map((l) => l.key)).toEqual([child.key])
    expect(link[0]!.segments.every((s) => s.dashed)).toBe(true)
    expect(link[0]!.segments.at(-1)!.y2).toBe(child.y)
  })

  it('draws a remarried mother listed on the child without references', () => {
    const tree = fixtures.remarried!
    const layout = layoutTree(tree)
    expect(layout.nodes.filter((n) => n.kind === 'ref')).toEqual([])
    const child = layout.personNode.get(nameOf(tree, 'Danylo'))!
    const links = layout.connectors.flatMap((c) => c.links.filter((l) => l.key === child.key))
    expect(links).toHaveLength(1)
  })

  it('keeps hidden descendants of an aunt off the focus row', () => {
    const tree = fixtures.aunt!
    const layout = layoutTree(tree)
    const raisa = nameOf(tree, 'Raisa')
    expect(layout.nodes.some((n) => n.kind === 'pill' && n.personId === raisa)).toBe(false)
    expect(layout.downMarked.has(raisa)).toBe(true)
  })

  it('draws a person reached twice once, with a reference in the second place', () => {
    const tree = fixtures.cousins!
    const layout = layoutTree(tree)
    expect(layout.nodes.filter((n) => n.kind === 'ref').length).toBeGreaterThan(0)
    for (const ref of layout.nodes.filter((n) => n.kind === 'ref')) {
      expect(layout.personNode.has(ref.personId!)).toBe(true)
    }
  })

  it('puts a ghost beside a single parent and above a family without parents', () => {
    const single = layoutTree(fixtures.singleParent!)
    const ghost = single.nodes.find((n) => n.kind === 'ghost')!
    expect(ghost.missing).toBe(1)
    expect(ghost.slot).toBe('father')
    const mother = single.personNode.get(nameOf(fixtures.singleParent!, 'Larysa'))!
    expect(ghost.row).toBe(mother.row)
    expect(ghost.x + ghost.w).toBeLessThan(mother.x)

    const siblings = layoutTree(fixtures.parentless!)
    const both = siblings.nodes.find((n) => n.kind === 'ghost')!
    expect(both.missing).toBe(2)
    const connector = siblings.connectors.find((c) => c.drops.length === 3)!
    expect(connector.stem!.x1).toBeCloseTo(centre(both))
  })

  it('lays out a full six-generation pedigree without crossings', () => {
    const tree = fixtures.pedigree!
    const layout = layoutTree(tree)
    // Every couple sits above its child's line: parents' stems are ordered like their children.
    for (const row of [-1, -2, -3, -4]) {
      const children = layout.nodes
        .filter((n) => n.kind === 'person' && n.row === row)
        .sort((a, b) => a.x - b.x)
      const stems = children.map((child) => {
        const connector = layout.connectors.find((c) => c.drops.some((d) => d.key === child.key))!
        return connector.stem!.x1
      })
      expect([...stems].sort((a, b) => a - b)).toEqual(stems)
    }
    expect(layout.nodes.filter((n) => n.kind === 'ghost').length).toBe(32)
  })

  it('lays out 300 people in under 50 ms', () => {
    const tree = synthetic(300)
    expect(tree.people.length).toBe(300)
    layoutTree(tree)
    const started = performance.now()
    const layout = layoutTree(tree)
    expect(performance.now() - started).toBeLessThan(50)
    expect(layout.personNode.size).toBe(300)
  })

  it('reads marriage labels as years', () => {
    expect(marriageText({ marriage: '12 Oct 1947', divorce: null })).toBe('1947')
    expect(marriageText({ marriage: 'bef. 1921', divorce: null })).toBe('bef. 1921')
    expect(marriageText({ marriage: '1972', divorce: 'May 1980' })).toBe('1972 ÷ 1980')
    expect(marriageText({ marriage: null, divorce: null })).toBe('')
  })
})

/** The aunt's own family in the window too: six cousins in the focus's row, under the aunt. */
function withAuntsFamily(tree: TreeInput): TreeInput {
  const raisa = nameOf(tree, 'Raisa')
  const uncle = '00000000-0000-4000-8000-00000000c050'
  const cousins = [1, 2, 3, 4, 5, 6].map((n) => `00000000-0000-4000-8000-00000000c05${n}`)
  return {
    ...tree,
    people: [
      ...tree.people,
      { id: uncle, generation: -1 },
      ...cousins.map((id) => ({ id, generation: 0 })),
    ],
    families: [
      ...tree.families,
      {
        id: 'aunts-family',
        partner1_id: uncle,
        partner2_id: raisa,
        children: cousins.map((person_id, position) => ({
          person_id,
          position,
          relation1: 'birth' as const,
          relation2: 'birth' as const,
        })),
        marriage: null,
        divorce: null,
        ended: false,
      },
    ],
    more_down: [],
  }
}

/** A pedigree of six generations above the focus and a descendant tree below, `size` people. */
function synthetic(size: number): TreeInput {
  const people: TreeInput['people'] = []
  const families: TreeInput['families'] = []
  let n = 0
  const person = (generation: number) => {
    const id = `00000000-0000-4000-8000-${String(n++).padStart(12, '0')}`
    people.push({ id, generation })
    return id
  }
  const family = (p1: string | null, p2: string | null, kids: string[]) => {
    families.push({
      id: `f-${families.length}`,
      partner1_id: p1,
      partner2_id: p2,
      children: kids.map((person_id, position) => ({
        person_id,
        position,
        relation1: 'birth',
        relation2: 'birth',
      })),
      marriage: null,
      divorce: null,
      ended: false,
    })
  }
  const focus = person(0)
  let level = [focus]
  for (let g = -1; g >= -6; g--) {
    const next: string[] = []
    for (const child of level) {
      const a = person(g)
      const b = person(g)
      family(a, b, [child])
      next.push(a, b)
    }
    level = next
  }
  let parents = [focus]
  let g = 0
  while (n < size) {
    g++
    const next: string[] = []
    for (const parent of parents) {
      if (n >= size) break
      const partner = person(g - 1)
      const kids: string[] = []
      for (let k = 0; k < 3 && n < size; k++) kids.push(person(g))
      family(parent, partner, kids)
      next.push(...kids)
    }
    parents = next
  }
  return { focus_id: focus, people, families, missing_parents: [], more_up: [], more_down: [] }
}
