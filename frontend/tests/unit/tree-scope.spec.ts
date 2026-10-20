import { describe, expect, it } from 'vitest'
import { layoutTree, MINI_LAYOUT, type TreeInput } from '../../src/lib/treeLayout'
import { familyScope } from '../../src/lib/treeScope'

const person = (id: string, generation: number) => ({ id, generation })
const family = (id: string, partner1: string, partner2: string, children: string[]) => ({
  id,
  partner1_id: partner1,
  partner2_id: partner2,
  children: children.map((person_id, position) => ({
    person_id,
    position,
    relation1: 'birth' as const,
    relation2: 'birth' as const,
  })),
  marriage: null,
  divorce: null,
  ended: false,
})

// What `GET /api/tree?mode=family` answers for the focus F: parents P1 + P2 with F and
// F's sister S; S's husband and son are outside the window, so S has a hidden descendant.
const card: TreeInput = {
  focus_id: 'F',
  people: [person('F', 0), person('S', 0), person('P1', -1), person('P2', -1)],
  families: [family('parents', 'P1', 'P2', ['F', 'S'])],
  missing_parents: [],
  more_up: [],
  more_down: [{ person_id: 'S', hidden: 1 }],
}

describe('the family card', () => {
  it('draws a sibling with children as the sibling with a "+N"', () => {
    const scoped = familyScope(card)
    expect(scoped.more_down).toEqual([{ person_id: 'S', hidden: 1 }])
    for (const newerOnTop of [false, true]) {
      const layout = layoutTree(scoped, MINI_LAYOUT, { newerOnTop })
      const pill = layout.nodes.find((node) => node.kind === 'pill')
      expect(pill?.personId).toBe('S')
      expect(pill?.hidden).toBe(1)
    }
  })

  it('leaves out a sibling’s own family when a wider window brings it', () => {
    const wider: TreeInput = {
      ...card,
      people: [...card.people, person('W', 0), person('C', 1)],
      families: [...card.families, family('sister', 'S', 'W', ['C'])],
      more_down: [],
    }
    const scoped = familyScope(wider)
    expect(scoped.people.map((p) => p.id).sort()).toEqual(['F', 'P1', 'P2', 'S'])
    expect(scoped.families.map((f) => f.id)).toEqual(['parents'])
  })
})
