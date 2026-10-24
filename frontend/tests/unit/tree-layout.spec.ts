import { describe, expect, it } from 'vitest'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  MINI_DESKTOP_LAYOUT,
  MINI_LAYOUT,
  marriageText,
  type PlacedNode,
  type TreeInput,
  type TreeLayout,
  type TreeLayoutOptions,
} from '../../src/lib/treeLayout'
import crowdedGaps from '../fixtures/fuzz-crowded-gaps.json'
import fosterPartner from '../fixtures/fuzz-foster-partner.json'
import twoPartnersSiblings from '../fixtures/fuzz-two-partners-siblings.json'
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
import lysenkoIhorAll from '../fixtures/lysenko-ihor-all-3-2.json'
import lysenkoAll from '../fixtures/lysenko-taras-all-3-2.json'
import lysenkoBlood from '../fixtures/lysenko-taras-blood-3-2.json'
import lysenkoSiblings from '../fixtures/lysenko-taras-direct_siblings-3-2.json'
import petro from '../fixtures/kovalenko-petro-2-1.json'
import { fuzzWindow, ghostCrossings, layoutViolations, unconnectedCards } from '../support/treeFuzz'
import { lineCrossings, wirePaths } from '../../src/lib/treeLines'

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
  crowdedGaps: crowdedGaps as TreeInput,
  twoPartnersSiblings: twoPartnersSiblings as TreeInput,
  fosterPartner: fosterPartner as TreeInput,
  lysenkoSiblings: lysenkoSiblings as TreeInput,
  lysenkoBlood: lysenkoBlood as TreeInput,
  lysenkoAll: lysenkoAll as TreeInput,
  lysenkoIhorAll: lysenkoIhorAll as TreeInput,
}

function nameOf(tree: TreeInput, given: string) {
  const person = (tree.people as { id: string; given?: string | null }[]).find(
    (p) => p.given === given,
  )
  if (!person) throw new Error(`no ${given}`)
  return person.id
}

const centre = (node: PlacedNode) => node.x + node.w / 2

function expectInvariants(tree: TreeInput, layout: TreeLayout, o: TreeLayoutOptions) {
  expect(layoutViolations(tree, layout, o)).toEqual([])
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
      it(`keeps the invariants newer generations on top: ${name} (${mode})`, () => {
        expectInvariants(tree, layoutTree(tree, options, { newerOnTop: true }), options)
      })
    }
  }

  it('draws newer generations on top as the classic layout upside down', () => {
    for (const [name, tree] of Object.entries(fixtures)) {
      for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
        const classic = layoutTree(tree, options)
        const flipped = layoutTree(tree, options, { newerOnTop: true })
        expect(flipped.newerOnTop, name).toBe(true)
        // The same boxes in the same places across; only up and down are swapped.
        const across = (layout: TreeLayout) =>
          layout.nodes.map(({ key, kind, personId, row, x, w, h }) => ({
            key,
            kind,
            personId,
            row,
            x,
            w,
            h,
          }))
        expect(across(flipped), name).toEqual(across(classic))
        const before = new Map(classic.nodes.map((n) => [n.key, n]))
        const [first, ...rest] = flipped.nodes
        for (const node of rest) {
          const a = before.get(first!.key)!
          const b = before.get(node.key)!
          // What was d below is now d above (bottom edges for top edges).
          expect(first!.y + first!.h - (node.y + node.h), `${name} ${node.key}`).toBeCloseTo(
            b.y - a.y,
            6,
          )
        }
        expect(flipped.bounds.maxY - flipped.bounds.minY).toBeCloseTo(
          classic.bounds.maxY - classic.bounds.minY,
          6,
        )
        expect(flipped.bounds.minX).toBe(classic.bounds.minX)
        // Every family keeps its lines, at the same x.
        const xs = (layout: TreeLayout) =>
          layout.connectors.map((c) => ({
            id: c.familyId,
            join: c.join && [c.join.x1, c.join.x2],
            bar: c.bar && [c.bar.x1, c.bar.x2],
            drops: c.drops.map((d) => [d.key, d.segment.x1]),
            links: c.links.map((l) => l.segments.length),
          }))
        expect(xs(flipped), name).toEqual(xs(classic))
        expect(flipped.labels.map(({ text, x }) => [text, x])).toEqual(
          classic.labels.map(({ text, x }) => [text, x]),
        )
      }
    }
  })

  it('puts descendants, "+N" pills and marriage labels above and ghost slots below, newer on top', () => {
    const tree = fixtures.mykola!
    const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop: true })
    const focus = layout.personNode.get(tree.focus_id!)!
    for (const person of tree.people) {
      const node = layout.personNode.get(person.id)!
      if (person.generation > 0) expect(node.y + node.h).toBeLessThan(focus.y)
      if (person.generation < 0) expect(node.y).toBeGreaterThan(focus.y + focus.h)
    }
    const ghosts = layout.nodes.filter((n) => n.kind === 'ghost')
    expect(ghosts.length).toBeGreaterThan(0)
    for (const ghost of ghosts) {
      const child = layout.personNode.get(ghost.personId!)!
      expect(ghost.y).toBeGreaterThan(child.y + child.h)
    }
    // A couple's label sits on its stem, just above the couple.
    for (const label of layout.labels) {
      expect(label.above).toBe(true)
      const c = layout.connectors.find((item) => item.familyId === label.familyId)!
      const couple = layout.nodes.filter(
        (n) =>
          Math.abs(n.y + n.h / 2 - c.join!.y1) < 0.01 &&
          (n.x + n.w === c.join!.x1 || n.x === c.join!.x2),
      )
      expect(couple).toHaveLength(2)
      expect(label.y).toBeLessThanOrEqual(couple[0]!.y)
      expect(label.y).toBeGreaterThan(couple[0]!.y - DESKTOP_LAYOUT.gapY / 2)
      if (c.stem) expect(Math.min(c.stem.y1, c.stem.y2)).toBeLessThan(label.y)
    }
    const andrii = nameOf(tree, 'Andrii')
    const withPill = {
      ...tree,
      more_down: [{ person_id: andrii, hidden: 1 }],
    }
    const pilled = layoutTree(withPill, DESKTOP_LAYOUT, { newerOnTop: true })
    const pill = pilled.nodes.find((n) => n.kind === 'pill')!
    const owner = pilled.personNode.get(andrii)!
    expect(pill.y + pill.h).toBeLessThan(owner.y)
  })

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
    const elder = (given: string) =>
      layout.personNode.get(
        (tree.people as { id: string; given: string; generation: number }[]).find(
          (p) => p.given === given && p.generation === -1,
        )!.id,
      )!
    expect(centre(at('Stepan'))).toBeLessThan(centre(at('Kateryna')))
    expect(centre(at('Kateryna'))).toBeLessThan(centre(elder('Petro')))
    expect(centre(at('Lidiia'))).toBeLessThan(centre(at('Mykola')))
    // Hanna's parents above Hanna, right of Mykola's.
    expect(centre(elder('Ivan'))).toBeGreaterThan(centre(elder('Petro')))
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

  it("keeps the siblings bar off a partner's ghost: Petro's younger siblings pass Natalia, whose ghost is left out", () => {
    const tree = fixtures.petro!
    const layout = layoutTree(tree)
    const at = (given: string) => centre(layout.personNode.get(nameOf(tree, given))!)
    // Partners in date order; Olha and Ivan were born after Petro, so they stand after his block.
    expect(at('Liudmyla')).toBeLessThan(at('Petro'))
    expect(at('Natalia')).toBeGreaterThan(at('Petro'))
    expect(at('Olha')).toBeGreaterThan(at('Natalia'))
    expect(at('Ivan')).toBeGreaterThan(at('Olha'))
    expect([...layout.ghostless]).toEqual([nameOf(tree, 'Natalia')])
    const ghosts = layout.nodes.filter((n) => n.kind === 'ghost').map((n) => n.personId)
    expect(ghosts).toContain(nameOf(tree, 'Liudmyla'))
    expect(ghosts).not.toContain(nameOf(tree, 'Natalia'))
    expect(ghostCrossings(layout)).toEqual([])
  })

  it('keeps every line of a crowded gap inside it (fuzz window 1063: children in three families)', () => {
    for (const o of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      const layout = layoutTree(fixtures.crowdedGaps!, o)
      const lanes = new Map<number, Set<number>>()
      for (const c of layout.connectors) {
        for (const y of [...(c.bar ? [c.bar.y1] : []), ...c.links.map((l) => l.segments[0]!.y1)]) {
          const gap = Math.floor(y / (o.nodeH + o.gapY))
          lanes.set(gap, (lanes.get(gap) ?? new Set()).add(y))
        }
      }
      // More lanes than fit at the normal spacing: the gap grows (see the lanes' tests below).
      expect(Math.max(...[...lanes.values()].map((ys) => ys.size))).toBeGreaterThan(4)
      expectInvariants(fixtures.crowdedGaps!, layout, o)
    }
  })

  it('keeps ghost lines clear with two partners and siblings in several families (fuzz window 5535)', () => {
    const tree = fixtures.twoPartnersSiblings!
    for (const o of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
      const layout = layoutTree(tree, o)
      expect(ghostCrossings(layout)).toEqual([])
      // Every ghost the window asks for is drawn or listed as left out.
      const drawn = layout.nodes.filter((n) => n.kind === 'ghost').map((n) => n.personId!)
      for (const m of tree.missing_parents.filter((m) => m.direct)) {
        expect(drawn.includes(m.person_id) || layout.ghostless.has(m.person_id), m.person_id).toBe(
          true,
        )
      }
    }
  })

  it('draws a partner who is a foster child of other parents once, beside the focus (fuzz window 3805)', () => {
    const tree = fixtures.fosterPartner!
    const layout = layoutTree(tree)
    const focus = layout.personNode.get(tree.focus_id!)!
    const partners = tree.families
      .filter((f) => f.partner1_id === tree.focus_id || f.partner2_id === tree.focus_id)
      .map((f) => (f.partner1_id === tree.focus_id ? f.partner2_id : f.partner1_id)!)
    const row = layout.nodes.filter((n) => n.row === 0).sort((a, b) => a.x - b.x)
    const next = row[row.indexOf(focus) - 1]!
    expect(partners).toContain(next.personId)
    expect(next.kind).toBe('person')
    expect(ghostCrossings(layout)).toEqual([])
  })

  // A wide fictional family: Taras between an older brother and a younger sister; the
  // father's and the mother's brothers and sisters with partners, children and grandchildren;
  // an aunt married twice; a cousin of each side married to each other; the grandmother's
  // sister's line; in All, Taras's partner's parents and sister.
  const lysenko = { lysenkoSiblings, lysenkoBlood, lysenkoAll } as Record<string, TreeInput>
  const each = (check: (tree: TreeInput, layout: TreeLayout, name: string) => void) => {
    for (const [name, tree] of Object.entries(lysenko)) {
      for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
        for (const newerOnTop of [false, true]) {
          check(
            tree,
            layoutTree(tree, options, { newerOnTop }),
            `${name} ${options.nodeW} ${newerOnTop}`,
          )
        }
      }
    }
  }

  it('keeps Taras among his brother and sister in birth order, his parents over them', () => {
    each((tree, layout, name) => {
      const at = (given: string) => layout.personNode.get(nameOf(tree, given))!
      const row = layout.nodes.filter((n) => n.row === 0).sort((a, b) => a.x - b.x)
      const order = row.map((n) =>
        n.personId
          ? (tree.people as { id: string; given: string }[]).find((p) => p.id === n.personId)?.given
          : n.kind,
      )
      const [dmytro, taras, zoriana] = ['Dmytro', 'Taras', 'Zoriana'].map((g) => order.indexOf(g))
      expect(dmytro, name).toBeLessThan(taras)
      expect(taras, name).toBeLessThan(zoriana)
      // Between them only their own partners.
      const own = ['Dmytro', 'Yana', 'Taras', 'Khrystyna', 'Zoriana'].filter((g) =>
        order.includes(g),
      )
      expect(order.slice(dmytro, zoriana + 1), name).toEqual(own)
      // The parents' stem stands over the three of them.
      const parents = layout.connectors.find((c) => c.drops.some((d) => d.key === at('Taras').key))!
      expect(parents.stem!.x1, name).toBeGreaterThan(at('Dmytro').x)
      expect(parents.stem!.x1, name).toBeLessThan(at('Zoriana').x + at('Zoriana').w)
    })
  })

  it("keeps the father's brothers and sisters on his side and the mother's on hers, each in birth order", () => {
    each((tree, layout, name) => {
      const x = (given: string) => layout.personNode.get(nameOf(tree, given))!.x
      const father = ['Zakhar', 'Uliana', 'Lev', 'Ihor']
      const mother = ['Olena', 'Kost', 'Motria', 'Yaroslav', 'Liliia']
      for (const line of [father, mother]) {
        for (let i = 1; i < line.length; i++)
          expect(x(line[i - 1]!), `${name} ${line[i]}`).toBeLessThan(x(line[i]!))
      }
      // Their children (Taras's cousins) on the same sides.
      const cousins = (givens: string[]) => givens.map(x)
      if (!name.startsWith('lysenkoSiblings')) {
        expect(
          Math.max(...cousins(['Orest', 'Myron', 'Larysa', 'Kateryna', 'Ilko', 'Marta'])),
          name,
        ).toBeLessThan(x('Dmytro'))
        expect(
          Math.min(...cousins(['Oleh', 'Halyna', 'Olha', 'Ilarion', 'Yarema'])),
          name,
        ).toBeGreaterThan(x('Zoriana'))
      }
    })
  })

  it('stands every couple of the wide family over its own children', () => {
    each((_tree, layout, name) => {
      const byKey = new Map(layout.nodes.map((n) => [n.key, n]))
      for (const c of layout.connectors) {
        if (!c.stem || !c.drops.length) continue
        const kids = c.drops.map((d) => byKey.get(d.key)!)
        const from = Math.min(...kids.map((n) => n.x))
        const to = Math.max(...kids.map((n) => n.x + n.w))
        expect(c.stem.x1, `${name} ${c.familyId}`).toBeGreaterThanOrEqual(from)
        expect(c.stem.x1, `${name} ${c.familyId}`).toBeLessThanOrEqual(to)
      }
    })
  })

  it('keeps an aunt married twice between her husbands, each marriage over its own children', () => {
    each((tree, layout, name) => {
      if (name.startsWith('lysenkoSiblings')) return
      const at = (given: string) => layout.personNode.get(nameOf(tree, given))!
      expect(at('Petro').x, name).toBeLessThan(at('Uliana').x)
      expect(at('Uliana').x, name).toBeLessThan(at('Yurii').x)
      expect(at('Larysa').x, name).toBeLessThan(at('Kateryna').x)
      const first = layout.connectors.find((c) => c.drops.some((d) => d.key === at('Myron').key))!
      const second = layout.connectors.find((c) =>
        c.drops.some((d) => d.key === at('Kateryna').key),
      )!
      expect(first.stem!.x1, name).toBeLessThan(second.stem!.x1)
    })
  })

  it("draws a cousin married to a cousin of the mother's side among his own family, with a reference beside his wife", () => {
    each((tree, layout, name) => {
      if (name.startsWith('lysenkoSiblings')) return
      const yosyp = nameOf(tree, 'Yosyp')
      const ref = layout.nodes.find((n) => n.kind === 'ref' && n.personId === yosyp)!
      const yuliia = layout.personNode.get(nameOf(tree, 'Yuliia'))!
      expect(Math.abs(ref.x + ref.w - yuliia.x), name).toBeLessThanOrEqual(DESKTOP_LAYOUT.gapX)
      // The real node stands with his sister Olha on the mother's side.
      expect(layout.personNode.get(yosyp)!.x, name).toBeGreaterThan(
        layout.personNode.get(nameOf(tree, 'Zoriana'))!.x,
      )
    })
  })

  it("gives a partner's parents who would land among the focus's relatives a group of their own, with a line to her own card", () => {
    for (const newerOnTop of [false, true]) {
      const tree = lysenkoAll as TreeInput
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const at = (given: string) => layout.personNode.get(nameOf(tree, given))!
      const khrystyna = nameOf(tree, 'Khrystyna')
      // She stands beside Taras; her parents and sister stand past the mother's relatives.
      expect(at('Khrystyna').x).toBe(at('Taras').x + DESKTOP_LAYOUT.nodeW + DESKTOP_LAYOUT.gapX)
      expect(layout.nodes.some((n) => n.kind === 'ref' && n.personId === khrystyna)).toBe(false)
      expect(at('Inna').x).toBeGreaterThan(at('Yarema').x)
      expect(at('Kuzma').x).toBeGreaterThan(at('Liliia').x)
      // Her parents' line runs from their couple to her card: not a blood line of Taras.
      const parents = layout.connectors.find((c) => c.drops.some((d) => d.key === at('Inna').key))!
      const link = parents.links.find((l) => l.key === at('Khrystyna').key)!
      const end = link.segments[link.segments.length - 1]!
      expect(end.y2).toBe(newerOnTop ? at('Khrystyna').y + at('Khrystyna').h : at('Khrystyna').y)
      expect(Math.abs(end.x2 - (at('Khrystyna').x + DESKTOP_LAYOUT.nodeW / 2))).toBeLessThan(
        DESKTOP_LAYOUT.nodeW / 2,
      )
      expect(link.segments.every((s) => s.quiet && !s.dashed)).toBe(true)
    }
  })

  // In All the in-laws come with their families: the sister's husband with his parents and
  // brother, the brother's wife's parents, a cousin's husband with his mother, the partner's
  // parents; from Ihor (their father) the same people are his children's partners' parents.
  const inLawParents: Record<string, string[]> = {
    Vitalii: ['Arsen', 'Lesia'],
    Yana: ['Borys', 'Tamara'],
    Hlib: ['Valentyna'],
    Khrystyna: ['Kuzma', 'Nina'],
  }
  const allWindows = { lysenkoAll, lysenkoIhorAll } as Record<string, TreeInput>
  const segmentsOf = (c: TreeLayout['connectors'][number]) => [
    ...(c.join ? [c.join] : []),
    ...(c.stem ? [c.stem] : []),
    ...(c.bar ? [c.bar] : []),
    ...c.drops.map((d) => d.segment),
    ...c.links.flatMap((l) => l.segments),
  ]

  it("draws each in-law's parents in All with a line from their couple to the in-law's own card", () => {
    for (const [name, tree] of Object.entries(allWindows)) {
      for (const options of [DESKTOP_LAYOUT, COMPACT_LAYOUT]) {
        for (const newerOnTop of [false, true]) {
          const layout = layoutTree(tree, options, { newerOnTop })
          const at = (given: string) => layout.personNode.get(nameOf(tree, given))!
          const label = `${name} ${options.nodeW} ${newerOnTop}`
          expect(unconnectedCards(tree, layout), label).toEqual([])
          for (const [inLaw, parents] of Object.entries(inLawParents)) {
            const card = at(inLaw)
            expect(
              layout.nodes.filter((n) => n.kind === 'ref' && n.personId === card.personId),
              `${label} ${inLaw}`,
            ).toEqual([])
            const family = tree.families.find((f) =>
              f.children.some((c) => c.person_id === card.personId),
            )!
            const c = layout.connectors.find((item) => item.familyId === family.id)!
            // The parents a generation away from the in-law, a couple when there are two.
            for (const parent of parents)
              expect(at(parent).row, `${label} ${parent}`).toBe(card.row - 1)
            expect(!!c.join, `${label} ${inLaw}`).toBe(parents.length === 2)
            // Their line leaves the couple's stem and ends on the in-law's card.
            const link = c.links.find((l) => l.key === card.key)!
            expect(link.segments[0]!.x1, `${label} ${inLaw}`).toBe(c.stem!.x1)
            const end = link.segments.at(-1)!
            expect(end.y2, `${label} ${inLaw}`).toBe(newerOnTop ? card.y + card.h : card.y)
            expect(end.x2, `${label} ${inLaw}`).toBeGreaterThan(card.x)
            expect(end.x2, `${label} ${inLaw}`).toBeLessThan(card.x + card.w)
            // Not a blood line: dotted, not the dashes of a child drawn under another family.
            expect(
              link.segments.every((s) => s.quiet && !s.dashed),
              `${label} ${inLaw}`,
            ).toBe(true)
          }
          // The husband's brother hangs from their bar.
          const hrytsenko = layout.connectors.find((c) =>
            c.links.some((l) => l.key === at('Vitalii').key),
          )!
          expect(
            hrytsenko.drops.map((d) => d.key),
            label,
          ).toEqual([at('Yevhen').key])
          // Each family stands at the end of the drawing nearer its in-law: the cousin's
          // husband's mother on the father's side, the sister's husband's parents on the mother's.
          expect(at('Valentyna').x, label).toBeLessThan(at('Hlib').x)
          expect(at('Arsen').x, label).toBeGreaterThan(at('Vitalii').x)
          // The in-laws' lines take the lanes that cross the fewest lines: 21 crossings in each
          // window (24 and 26 where they would ignore the lane order).
          const plain = layout.connectors.flatMap((c) =>
            c.links.filter((l) => !l.segments[0]!.dashed).map((l) => l.segments[0]!),
          )
          const crossings = lineCrossings(layout).filter((x) => plain.includes(x.horizontal))
          expect(crossings.length, label).toBeLessThanOrEqual(21)
        }
      }
    }
  })

  it("draws the in-laws' families quietly and every blood line of the focus as before", () => {
    const windows = { lysenkoSiblings, lysenkoBlood, lysenkoAll } as Record<string, TreeInput>
    for (const [name, tree] of Object.entries(windows)) {
      for (const newerOnTop of [false, true]) {
        const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
        const ids = new Set(
          Object.keys(inLawParents).map((given) => {
            const person = (tree.people as { id: string; given?: string }[]).find(
              (p) => p.given === given,
            )
            return person?.id
          }),
        )
        const expected = tree.families
          .filter((f) => f.children.some((c) => ids.has(c.person_id)))
          .map((f) => f.id)
          .sort()
        // ... and the "Add parents" slots above the partner's parents.
        const ghosts = ['Kuzma', 'Nina']
          .filter((given) => (tree.people as { given?: string }[]).some((p) => p.given === given))
          .map((given) => `ghost:${nameOf(tree, given)}`)
        const quiet = layout.connectors.filter((c) => segmentsOf(c).some((s) => s.quiet))
        expect(quiet.map((c) => c.familyId).sort(), `${name} ${newerOnTop}`).toEqual(
          [...expected, ...ghosts].sort(),
        )
        for (const c of quiet)
          expect(
            segmentsOf(c).every((s) => s.quiet),
            name,
          ).toBe(true)
      }
    }
  })

  it("draws his wife's family quietly from Ihor, his parents' and his children's as blood lines", () => {
    const tree = lysenkoIhorAll as TreeInput
    const layout = layoutTree(tree)
    const familyOf = (given: string) => {
      const id = nameOf(tree, given)
      return layout.connectors.find((c) =>
        tree.families.some(
          (f) => f.id === c.familyId && f.children.some((child) => child.person_id === id),
        ),
      )!
    }
    // Olena's parents with her brothers and sisters, and the children's partners' parents.
    for (const given of ['Olena', 'Kost', 'Vitalii', 'Yana', 'Khrystyna']) {
      expect(
        segmentsOf(familyOf(given)).every((s) => s.quiet),
        given,
      ).toBe(true)
    }
    // Ihor's parents over him, his and Olena's children, a grandchild.
    for (const given of ['Ihor', 'Taras', 'Mark', 'Dana']) {
      expect(
        segmentsOf(familyOf(given)).some((s) => s.quiet),
        given,
      ).toBe(false)
    }
  })

  it('draws step links quietly, an adoptive one double (quiet from a non-relative), birth links and links of unknown relation as single blood lines', () => {
    // Taras with his parents (his father's link of unknown relation), his father's parents,
    // brother and nephew; his mother's second husband with a son of his own (Taras's
    // step-brother) and a son with her (Taras's half-brother), each with hidden descendants;
    // Taras's adopted son (with a son of his own), a birth son and a son of unknown relation;
    // his partner's later husband, Lev's step-father; an adoptive mother with her parents.
    const person = (id: string, generation: number) => ({ id, generation, given: id })
    const child = (person_id: string, relation1: string, relation2: string, position: number) =>
      ({
        person_id,
        relation1,
        relation2,
        position,
      }) as TreeInput['families'][number]['children'][number]
    const family = (
      id: string,
      partner1_id: string,
      partner2_id: string | null,
      children: TreeInput['families'][number]['children'],
    ) => ({ id, partner1_id, partner2_id, children, marriage: null, divorce: null, ended: false })
    const tree: TreeInput = {
      focus_id: 'Taras',
      people: [
        person('Yurii', -2),
        person('Zoia', -2),
        person('Hanna', -1),
        person('Maksym', 0),
        person('Hnat', -2),
        person('Odarka', -2),
        person('Pavlo', -1),
        person('Nina', -1),
        person('Kyrylo', 0),
        person('Taras', 0),
        person('Ivan', -1),
        person('Olena', -1),
        person('Petro', -1),
        person('Stepan', 0),
        person('Roman', 0),
        person('Daryna', 0),
        person('Ostap', 1),
        person('Iryna', 1),
        person('Yarko', 2),
        person('Lev', 1),
        person('Marko', 1),
      ],
      families: [
        family('grandparents', 'Hnat', 'Odarka', [
          child('Ivan', 'birth', 'birth', 0),
          child('Pavlo', 'birth', 'birth', 1),
        ]),
        family('uncle', 'Pavlo', 'Nina', [child('Kyrylo', 'birth', 'birth', 0)]),
        family('parents', 'Ivan', 'Olena', [child('Taras', 'unknown', 'birth', 0)]),
        family('second', 'Petro', 'Olena', [
          child('Stepan', 'birth', 'step', 0),
          child('Roman', 'birth', 'birth', 1),
        ]),
        family('own', 'Taras', 'Daryna', [
          child('Ostap', 'adopted', 'adopted', 0),
          child('Lev', 'birth', 'birth', 1),
          child('Marko', 'unknown', 'unknown', 2),
        ]),
        family('adopted', 'Ostap', 'Iryna', [child('Yarko', 'birth', 'birth', 0)]),
        family('later', 'Maksym', 'Daryna', [child('Lev', 'step', 'birth', 0)]),
        family('hannas', 'Yurii', 'Zoia', [child('Hanna', 'birth', 'birth', 0)]),
        family('adoptive', 'Hanna', null, [child('Taras', 'adopted', 'adopted', 0)]),
      ],
      missing_parents: [],
      more_up: [],
      more_down: [
        { person_id: 'Stepan', hidden: 2 },
        { person_id: 'Roman', hidden: 1 },
      ],
    }
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const byFamily = new Map(layout.connectors.map((c) => [c.familyId, c]))
      const drop = (familyId: string, key: string) =>
        byFamily.get(familyId)!.drops.find((d) => d.key === key)!.segment
      const card = (given: string) => layout.personNode.get(given)!.key
      // Step: quiet, as is a pill under a step-brother and the line from the adopted son to his
      // own son (neither of them is Taras's blood relative). The adopted son hangs from Taras,
      // a blood relative: a double line, not a quiet one.
      expect(drop('second', card('Stepan')).quiet).toBe(true)
      expect(drop('second', card('Stepan')).double).toBeFalsy()
      expect(drop('own', card('Ostap')).quiet).toBeFalsy()
      expect(drop('own', card('Ostap')).double).toBe(true)
      expect(drop('adopted', card('Yarko')).quiet).toBe(true)
      expect(drop('pill:Stepan', 'pill:Stepan').quiet).toBe(true)
      // Lev by birth of Daryna, who is not Taras's blood relative: her later family's line to
      // him is quiet. So are the adoptive mother's line to Taras and her parents' line to her.
      const link = (familyId: string, key: string) =>
        byFamily.get(familyId)!.links.find((l) => l.key === key)!.segments
      expect(link('later', card('Lev')).every((x) => x.quiet)).toBe(true)
      expect(byFamily.get('later')!.stem!.quiet).toBe(true)
      expect(link('adoptive', card('Taras')).every((x) => x.quiet && x.dashed)).toBe(true)
      // Her adoption is double too: the drop into his card, not the lane to it.
      expect(link('adoptive', card('Taras')).map((x) => !!x.double)).toEqual([false, true])
      expect(drop('hannas', card('Hanna')).quiet).toBe(true)
      // Birth and unknown links, through the father's link of unknown relation to his parents,
      // brother and nephew; a pill under the half-brother.
      for (const [familyId, given] of [
        ['second', 'Roman'],
        ['own', 'Lev'],
        ['own', 'Marko'],
        ['parents', 'Taras'],
        ['grandparents', 'Ivan'],
        ['grandparents', 'Pavlo'],
        ['uncle', 'Kyrylo'],
      ] as const) {
        expect(drop(familyId, card(given)).quiet, given).toBeFalsy()
        expect(drop(familyId, card(given)).double, given).toBeFalsy()
      }
      expect(drop('pill:Roman', 'pill:Roman').quiet).toBeFalsy()
      // The couples and the stems with a blood line stay; the adopted son's couple is quiet.
      for (const id of ['grandparents', 'uncle', 'parents', 'second', 'own']) {
        expect(byFamily.get(id)!.join!.quiet, id).toBeFalsy()
        expect(byFamily.get(id)!.stem!.quiet, id).toBeFalsy()
      }
      expect(byFamily.get('adopted')!.join!.quiet).toBe(true)
    }
  })

  it('grows the birth family of a child drawn as a dashed link beside the family it hangs from', () => {
    // Daryna and Taras adopted Ostap, drawn under his birth parents Bohdan and Vira (who have no
    // other place here). Taras's brother Roman's family stands on the right, so the near end is
    // the left one, beside Daryna.
    const person = (id: string, generation: number) => ({ id, generation, given: id })
    const child = (person_id: string, relation: string, position: number) =>
      ({
        person_id,
        relation1: relation,
        relation2: relation,
        position,
      }) as TreeInput['families'][number]['children'][number]
    const family = (
      id: string,
      partner1_id: string,
      partner2_id: string,
      children: TreeInput['families'][number]['children'],
    ) => ({ id, partner1_id, partner2_id, children, marriage: null, divorce: null, ended: false })
    const tree: TreeInput = {
      focus_id: 'Taras',
      people: [
        person('Bohdan', 0),
        person('Vira', 0),
        person('Ostap', 1),
        person('Ivan', -1),
        person('Olena', -1),
        person('Taras', 0),
        person('Daryna', 0),
        person('Lev', 1),
        person('Roman', 0),
        person('Alla', 0),
        person('Kyrylo', 1),
        person('Marta', 1),
      ],
      families: [
        family('birth', 'Bohdan', 'Vira', [child('Ostap', 'birth', 0)]),
        family('parents', 'Ivan', 'Olena', [
          child('Taras', 'birth', 0),
          child('Roman', 'birth', 1),
        ]),
        family('own', 'Daryna', 'Taras', [child('Lev', 'birth', 0), child('Ostap', 'adopted', 1)]),
        family('roman', 'Roman', 'Alla', [child('Kyrylo', 'birth', 0), child('Marta', 'birth', 1)]),
      ],
      missing_parents: [],
      more_up: [],
      more_down: [],
    }
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const at = (given: string) => layout.personNode.get(given)!
      expect(unconnectedCards(tree, layout)).toEqual([])
      expect(at('Vira').x + at('Vira').w).toBeLessThan(at('Daryna').x)
      const byFamily = new Map(layout.connectors.map((c) => [c.familyId, c]))
      expect(byFamily.get('birth')!.drops.map((d) => d.key)).toEqual([at('Ostap').key])
      expect(byFamily.get('own')!.links.map((l) => l.key)).toEqual([at('Ostap').key])
      expect(layout.nodes.filter((n) => n.kind === 'ref')).toEqual([])
    }
  })

  it("grows an in-law's family with no parent in the window from her sister", () => {
    // Taras's brother Roman married Alla; her family is known only by her sister Sofiia.
    const person = (id: string, generation: number) => ({ id, generation, given: id })
    const birth = (person_id: string, position: number) =>
      ({
        person_id,
        relation1: 'birth',
        relation2: 'birth',
        position,
      }) as TreeInput['families'][number]['children'][number]
    const family = (
      id: string,
      partner1_id: string | null,
      partner2_id: string | null,
      children: TreeInput['families'][number]['children'],
    ) => ({ id, partner1_id, partner2_id, children, marriage: null, divorce: null, ended: false })
    const tree: TreeInput = {
      focus_id: 'Taras',
      people: [
        person('Ivan', -1),
        person('Olena', -1),
        person('Taras', 0),
        person('Roman', 0),
        person('Alla', 0),
        person('Sofiia', 0),
      ],
      families: [
        family('parents', 'Ivan', 'Olena', [birth('Taras', 0), birth('Roman', 1)]),
        family('roman', 'Roman', 'Alla', []),
        family('sisters', null, null, [birth('Alla', 0), birth('Sofiia', 1)]),
      ],
      missing_parents: [],
      more_up: [],
      more_down: [],
    }
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(tree, DESKTOP_LAYOUT, { newerOnTop })
      const alla = layout.personNode.get('Alla')!
      expect(unconnectedCards(tree, layout)).toEqual([])
      expect(layout.nodes.filter((n) => n.kind === 'ref')).toEqual([])
      const sisters = layout.connectors.find((c) => c.familyId === 'sisters')!
      expect(sisters.drops.map((d) => d.key)).toEqual([layout.personNode.get('Sofiia')!.key])
      expect(sisters.links.map((l) => l.key)).toEqual([alla.key])
      expect(sisters.links[0]!.segments.every((x) => x.quiet && !x.dashed)).toBe(true)
    }
  })

  it('joins a family hanging on an orphan group to its member by a line (fuzz window 199)', () => {
    // f-015's child 35 stands in a group placed at the end of its row; its parents' family
    // grows beside that group, its line on 35's own card.
    const { tree } = fuzzWindow(199)
    const layout = layoutTree(tree, DESKTOP_LAYOUT)
    const member = '00000000-0000-4000-8000-000000000035'
    const c = layout.connectors.find((item) => item.familyId === 'f-015')!
    expect(c.links.map((l) => l.key)).toContain(layout.personNode.get(member)!.key)
    expect(layout.nodes.filter((n) => n.kind === 'ref' && n.personId === member)).toEqual([])
  })

  it("never presses a couple aside over another family in its children's row (fuzz windows 108, 1130)", () => {
    // Pressed left (108: f-017 beside the focus's partner's reference) or right (1130: f-001),
    // a couple's line stops at the card next to its child's run instead of running over it.
    for (const [seed, familyId, pressed] of [
      [108, 'f-017', 'left'],
      [1130, 'f-001', 'right'],
    ] as const) {
      const { tree } = fuzzWindow(seed)
      const layout = layoutTree(tree, DESKTOP_LAYOUT)
      const c = layout.connectors.find((item) => item.familyId === familyId)!
      const kids = c.drops.map((d) => layout.nodes.find((n) => n.key === d.key)!)
      const row = layout.nodes.filter((n) => n.row === kids[0]!.row).sort((a, b) => a.x - b.x)
      // The run with the partners and gaps of a couple beside it, and the nearest cards past it.
      let [from, to] = [Math.min(...kids.map((n) => n.x)), Math.max(...kids.map((n) => n.x + n.w))]
      for (const n of row) if (n.x >= to && n.x - to <= DESKTOP_LAYOUT.gapX + 0.5) to = n.x + n.w
      for (const n of [...row].reverse()) {
        if (n.x + n.w <= from && from - (n.x + n.w) <= DESKTOP_LAYOUT.gapX + 0.5) from = n.x
      }
      const before = row.filter((n) => n.x + n.w <= from).map((n) => n.x + n.w)
      const after = row.filter((n) => n.x >= to).map((n) => n.x)
      const stem = c.stem!.x1
      // The side it is pressed toward has a card to stop at.
      expect((pressed === 'left' ? before : after).length, `${seed}`).toBeGreaterThan(0)
      if (before.length) expect(stem, `${seed}`).toBeGreaterThanOrEqual(Math.max(...before))
      if (after.length) expect(stem, `${seed}`).toBeLessThanOrEqual(Math.min(...after))
    }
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

describe('parallel lanes between generations (Misaka 19474: a bridge nearly touched the lane above)', () => {
  const LAYOUTS = [
    ['desktop', DESKTOP_LAYOUT],
    ['phone', COMPACT_LAYOUT],
    ['family card', MINI_DESKTOP_LAYOUT],
    ['phone family card', MINI_LAYOUT],
  ] as const
  // 4 px of clear air at zoom 1 on the desktop tree, proportionally less on smaller layouts;
  // strokes up to 2 px wide (the quiet lines' dots).
  const airOf = (o: TreeLayoutOptions) => (4 * o.gapY) / DESKTOP_LAYOUT.gapY
  const stepOf = (o: TreeLayoutOptions) => o.jump + 2 + airOf(o)

  /** The rows of cards, top down, and each gap's lanes (bars and links) between them. */
  function gaps(layout: TreeLayout) {
    const tops = [
      ...new Set(layout.nodes.filter((n) => n.h === layout.options.nodeH).map((n) => n.y)),
    ].sort((a, b) => a - b)
    const lanes = new Map<number, Set<number>>()
    for (const c of layout.connectors) {
      for (const y of [...(c.bar ? [c.bar.y1] : []), ...c.links.map((l) => l.segments[0]!.y1)]) {
        const above = tops.filter((top) => top < y).length - 1
        lanes.set(above, (lanes.get(above) ?? new Set()).add(y))
      }
    }
    return [...lanes].map(([i, ys]) => ({
      top: tops[i]!,
      next: tops[i + 1],
      ys: [...ys].sort((a, b) => a - b),
    }))
  }

  it('keeps adjacent lanes a bridge and its air apart, in every fixture, layout and orientation', () => {
    let multi = 0
    for (const [name, tree] of Object.entries(fixtures)) {
      for (const [mode, o] of LAYOUTS) {
        for (const newerOnTop of [false, true]) {
          for (const { ys } of gaps(layoutTree(tree, o, { newerOnTop }))) {
            if (ys.length > 1) multi++
            for (let i = 1; i < ys.length; i++)
              expect(ys[i]! - ys[i - 1]!, `${name} ${mode}`).toBeGreaterThanOrEqual(
                stepOf(o) - 1e-6,
              )
          }
        }
      }
    }
    expect(multi).toBeGreaterThan(20)
  })

  it('keeps every bridge clear of the lane above it, on the drawn path', () => {
    let checked = 0
    for (const [name, tree] of Object.entries(fixtures)) {
      for (const [mode, o] of LAYOUTS) {
        for (const newerOnTop of [false, true]) {
          const layout = layoutTree(tree, o, { newerOnTop })
          const paths = Object.values(wirePaths(layout, o.jump, o.bridge)).join('')
          // A bridge is two arcs: up to its top at the crossing, then down to the line.
          const arcs = [...paths.matchAll(/A([\d.-]+) ([\d.-]+) 0 0 1 ([\d.-]+) ([\d.-]+)/g)].map(
            (m) => m.slice(1).map(Number) as [number, number, number, number],
          )
          const lanes = layout.connectors.flatMap((c) => [
            ...(c.bar ? [c.bar] : []),
            ...c.links.map((l) => l.segments[0]!),
          ])
          for (let i = 0; i + 1 < arcs.length; i += 2) {
            const [rx, , x0, top] = arcs[i]!
            const [, , x1, base] = arcs[i + 1]!
            for (const lane of lanes) {
              const [l, r] = [Math.min(lane.x1, lane.x2), Math.max(lane.x1, lane.x2)]
              // The lanes above it in its gap.
              if (lane.y1 >= base - 0.5 || lane.y1 < base - o.gapY || l >= x1 || r <= x0 - rx)
                continue
              checked++
              expect(top - 1 - (lane.y1 + 1), `${name} ${mode}`).toBeGreaterThanOrEqual(
                airOf(o) - 1e-6,
              )
            }
          }
        }
      }
    }
    expect(checked).toBeGreaterThan(100)
  })

  it('grows a gap with more lanes than fit, rather than squeezing them (fuzz window 1063)', () => {
    for (const [, o] of LAYOUTS) {
      const pitch = o.nodeH + o.gapY
      const layout = layoutTree(fixtures.crowdedGaps!, o)
      const crowded = gaps(layout).sort((a, b) => b.ys.length - a.ys.length)[0]!
      expect(crowded.ys.length).toBeGreaterThan(4)
      // The children's row moves down; the lanes keep their step and stay inside the gap.
      expect(crowded.next! - crowded.top).toBeGreaterThan(pitch)
      expect(crowded.ys[crowded.ys.length - 1]!).toBeLessThan(crowded.next!)
      // The marriage labels keep their room above the highest lane, as before.
      expect(crowded.ys[0]!).toBeGreaterThanOrEqual(
        crowded.top + o.nodeH + Math.round(o.gapY * 0.36),
      )
    }
  })

  it('leaves a gap with one lane as it was: the lane in its middle, the gap no taller', () => {
    let single = 0
    for (const [name, tree] of Object.entries(fixtures)) {
      for (const [mode, o] of LAYOUTS) {
        for (const { top, next, ys } of gaps(layoutTree(tree, o))) {
          if (ys.length !== 1) continue
          single++
          expect(ys[0], `${name} ${mode}`).toBe(top + o.nodeH + o.gapY / 2)
          if (next !== undefined) expect(next - top, `${name} ${mode}`).toBe(o.nodeH + o.gapY)
        }
      }
    }
    expect(single).toBeGreaterThan(100)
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
