import { describe, expect, it } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import { gapCounts, gapsOf, treeGaps } from '../../src/lib/research'
import archive from '../fixtures/research-hrytsenko.json'

// The tree's research mode counts what the Dashboard's research block counts (#43). The
// fixture is one scratch archive: its /api/tree answer with every person in the window and its
// /api/dashboard research block, so both must agree person for person.
describe('research gaps on the tree', () => {
  const tree = archive.tree as unknown as Tree
  const research = archive.research

  it('holds the whole archive, so the two counts are of the same people', () => {
    expect(tree.people).toHaveLength(tree.total)
  })

  it('counts each gap as the Dashboard does', () => {
    const counts = gapCounts(treeGaps(tree))
    expect(counts['no-parents'] + counts['one-parent']).toBe(research.missing_parents)
    expect(counts['no-birth']).toBe(research.without_birth_date)
    expect(counts.unsourced).toBe(research.unsourced_people)
    expect(counts.conflict).toBe(research.with_conflicts)
  })

  it('splits the missing parents into none and one', () => {
    const counts = gapCounts(treeGaps(tree))
    const byMissing = (n: number) => tree.missing_parents.filter((e) => e.missing === n).length
    expect([counts['no-parents'], counts['one-parent']]).toEqual([byMissing(2), byMissing(1)])
    expect(counts['one-parent']).toBeGreaterThan(0)
  })

  it('takes a birth recorded as a phrase alone for no birth date', () => {
    const khrystyna = tree.people.find((p) => p.given === 'Khrystyna')!
    expect(khrystyna.birth?.date?.phrase).toBe('before the war')
    expect(gapsOf(khrystyna, 0)).toContain('no-birth')
  })

  it('leaves the complete records without gaps', () => {
    const given = new Map(tree.people.map((p) => [p.id, p.given]))
    const complete = [...treeGaps(tree)]
      .filter(([, gaps]) => !gaps.length)
      .map(([id]) => given.get(id))
    expect(complete.sort()).toEqual(['Daryna', 'Mykhailo', 'Mykola', 'Petro', 'Sofiia'])
  })
})
