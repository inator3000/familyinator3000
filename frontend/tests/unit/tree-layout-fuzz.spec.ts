import { describe, expect, it } from 'vitest'
import {
  COMPACT_LAYOUT,
  DESKTOP_LAYOUT,
  layoutTree,
  type TreeInput,
} from '../../src/lib/treeLayout'
import { familySides } from '../../src/lib/treeSides'
import { definedSides, fuzzWindow, layoutViolations } from '../support/treeFuzz'

// Random archives that obey the API's graph rules, cut into windows the way the backend's
// `FamilyGraph.window()` does in its four tree modes; every window is laid out in both
// sizes and both orientations (ancestors on top, newer generations on top).
const WINDOWS = 6000
const BLOCK = 1500
// A block of layouts takes ~2.4 s here and ~5.4 s on a busy CI runner, past vitest's 5 s
// default; this limit only has to catch a hang.
const BLOCK_TIMEOUT = 30_000
const MODES = [
  ['desktop', DESKTOP_LAYOUT],
  ['compact', COMPACT_LAYOUT],
] as const
const ORIENTATIONS = [
  ['classic', false],
  ['newer on top', true],
] as const

function failures(from: number, to: number): string[] {
  const found: string[] = []
  for (let seed = from; seed <= to && found.length < 20; seed++) {
    const { tree } = fuzzWindow(seed)
    for (const [mode, options] of MODES) {
      for (const [orientation, newerOnTop] of ORIENTATIONS) {
        const layout = layoutTree(tree, options, { newerOnTop })
        for (const violation of layoutViolations(tree, layout, options)) {
          found.push(`window ${seed} (${mode}, ${orientation}) ${violation}`)
        }
      }
    }
  }
  return found.slice(0, 20)
}

describe(`tree layout on ${WINDOWS} seeded random windows, desktop and compact, both ways up`, () => {
  for (let from = 1; from <= WINDOWS; from += BLOCK) {
    const to = from + BLOCK - 1
    it(
      `windows ${from}–${to}: no overlap, generation rows, every person once, children under their bar, partners adjacent, orthogonal connectors through no node, no overlapping bars, every bar inside its gap, ghost slots on the parents' side, and no ghost slot's line (a ghost for both parents, or the stem between a single parent and the other's ghost) crossing another family's children bar`,
      () => {
        expect(failures(from, to)).toEqual([])
      },
      BLOCK_TIMEOUT,
    )
  }

  for (let from = 1; from <= WINDOWS; from += BLOCK) {
    const to = from + BLOCK - 1
    it(
      `windows ${from}–${to}: every person on the family sides of the definition (the focus's and the partner's father's and mother's sides, married-in people, several sides)`,
      () => {
        const wrong: string[] = []
        for (let seed = from; seed <= to && wrong.length < 20; seed++) {
          const { tree } = fuzzWindow(seed)
          const { sides } = familySides(tree)
          const expected = definedSides(tree)
          for (const person of tree.people) {
            const got = (sides.get(person.id) ?? []).join()
            const want = (expected.get(person.id) ?? []).join()
            if (got !== want) wrong.push(`window ${seed} ${person.id}: ${got} for ${want}`)
          }
        }
        expect(wrong).toEqual([])
      },
      BLOCK_TIMEOUT,
    )
  }

  it('reaches every family side and people on several', () => {
    const seen = { paternal: 0, maternal: 0, partnerPaternal: 0, partnerMaternal: 0, several: 0 }
    for (let seed = 1; seed <= WINDOWS; seed += 3) {
      const all = [...familySides(fuzzWindow(seed).tree).sides.values()]
      if (all.some((s) => s.includes('paternal'))) seen.paternal++
      if (all.some((s) => s.includes('maternal'))) seen.maternal++
      if (all.some((s) => s.includes('partner-paternal'))) seen.partnerPaternal++
      if (all.some((s) => s.includes('partner-maternal'))) seen.partnerMaternal++
      if (all.some((s) => s.length > 1)) seen.several++
    }
    for (const [shape, count] of Object.entries(seen)) {
      expect(count, shape).toBeGreaterThan(20)
    }
  })

  it('lays out a window the same way twice', () => {
    for (let seed = 1; seed <= 300; seed++) {
      const { tree } = fuzzWindow(seed)
      const once = layoutTree(tree)
      const again = layoutTree(structuredClone(tree))
      expect(again.nodes).toEqual(once.nodes)
      expect(again.connectors).toEqual(once.connectors)
    }
  })

  it('reaches the shapes the PR3 fuzz broke on', () => {
    const seen = {
      childInThreeFamilies: 0,
      partnerWithOtherParents: 0,
      twoPartnersAndSiblings: 0,
      ghostForBoth: 0,
      ghostBesideOne: 0,
      hiddenUp: 0,
      hiddenDown: 0,
    }
    for (let seed = 1; seed <= WINDOWS; seed += 3) {
      const tree: TreeInput = fuzzWindow(seed).tree
      const focus = tree.focus_id!
      const links = tree.families.flatMap((f) => f.children)
      const familiesOf = (id: string) => links.filter((c) => c.person_id === id)
      const partners = tree.families
        .filter((f) => f.partner1_id === focus || f.partner2_id === focus)
        .map((f) => (f.partner1_id === focus ? f.partner2_id : f.partner1_id))
        .filter((id): id is string => !!id)
      const mixed = (id: string) =>
        familiesOf(id).some((c) => c.relation1 !== 'birth' || c.relation2 !== 'birth')
      if (tree.people.some((p) => familiesOf(p.id).length >= 3 && mixed(p.id))) {
        seen.childInThreeFamilies++
      }
      if (partners.some((p) => familiesOf(p).length && mixed(p))) seen.partnerWithOtherParents++
      const siblings = tree.families.some(
        (f) => f.children.length > 1 && f.children.some((c) => c.person_id === focus),
      )
      if (partners.length >= 2 && siblings) seen.twoPartnersAndSiblings++
      if (tree.missing_parents.some((m) => m.direct && m.missing === 2)) seen.ghostForBoth++
      if (tree.missing_parents.some((m) => m.direct && m.missing === 1)) seen.ghostBesideOne++
      if (tree.more_up.length) seen.hiddenUp++
      if (tree.more_down.length) seen.hiddenDown++
    }
    for (const [shape, count] of Object.entries(seen)) {
      expect(count, shape).toBeGreaterThan(20)
    }
  })
})
