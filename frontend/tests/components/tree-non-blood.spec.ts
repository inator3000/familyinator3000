import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import ProofLegend from '../../src/components/ProofLegend.vue'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import { DESKTOP_LAYOUT } from '../../src/lib/treeLayout'
import { doubleOffset } from '../../src/lib/treeLines'
import lysenkoAll from '../fixtures/lysenko-taras-all-3-2.json'
import lysenkoBlood from '../fixtures/lysenko-taras-blood-3-2.json'

// Lines that are not blood lines of the focus (an in-law's family, step and adoptive links) are
// dotted in a quieter colour, both ways up, and the tree's legend names them.
let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

const quietPaths = () => wrapper!.findAll('.fam-tree__wire--quiet').map((path) => path.attributes())

describe('non-blood lines', () => {
  it.each([false, true])('dots the in-laws’ families in All (newer on top: %s)', (newerOnTop) => {
    wrapper = mount(TreeCanvas, { props: { tree: lysenkoAll as unknown as Tree, newerOnTop } })
    const [plain, dashed] = quietPaths()
    expect(plain!.d).toMatch(/^M/)
    expect(plain!['stroke-dasharray']).toBe('0 4')
    expect(plain!['stroke-linecap']).toBe('round')
    expect(dashed!.d ?? '').toBe('')
  })

  it('draws none in Blood', () => {
    wrapper = mount(TreeCanvas, { props: { tree: lysenkoBlood as unknown as Tree } })
    expect(quietPaths().map((path) => path.d ?? '')).toEqual(['', ''])
  })

  it('has a legend entry on the tree', () => {
    wrapper = mount(ProofLegend, { props: { lines: true } })
    const last = wrapper.findAll('li').at(-1)!
    expect(last.text()).toBe('Non-blood')
    expect(last.find('path').attributes('stroke-dasharray')).toBe('0 4')
    wrapper.unmount()
    wrapper = mount(ProofLegend)
    expect(wrapper.text()).not.toContain('Non-blood')
  })

  it('names the koseki lines in the legend: marriage, divorce, both year labels, then birth child, adopted / foster, non-blood', () => {
    wrapper = mount(ProofLegend, { props: { lines: true } })
    const items = (label: string) =>
      wrapper
        .find(`[aria-label="${label}"]`)
        .findAll('li')
        .map((li) => li.text())
    // Misaka 19348: a marriage's own label sample before the divorced one, and the lines to
    // children on a row of their own, after the couple's.
    expect(items('Couple lines')).toEqual([
      'Marriage',
      'Couple divorced / ended',
      '1980 Married 1980',
      '1980 ÷ 1985 Married 1980, divorced 1985',
    ])
    expect(items('Child lines')).toEqual(['Birth child', 'Adopted / foster', 'Non-blood'])
    // The samples are the tree's own labels: a marriage's plain, an ended couple's dashed.
    const samples = wrapper.findAll('.fam-couple-years')
    expect(samples.map((s) => [s.text(), s.classes('fam-couple-years--ended')])).toEqual([
      ['1980', false],
      ['1980 ÷ 1985', true],
    ])
    // Two strands for a marriage and an adoption, one for a divorce and a birth child.
    const strokes = wrapper
      .findAll('[aria-label$="lines"] path')
      .map((path) => (path.attributes('d')!.match(/[VH]/g) ?? []).length)
    expect(strokes.slice(0, 4)).toEqual([2, 1, 1, 3])
  })

  it("draws the samples at the phone tree's label size when asked", () => {
    for (const smallLabels of [false, true]) {
      wrapper = mount(ProofLegend, { props: { lines: true, smallLabels } })
      const samples = wrapper.findAll('.fam-couple-years')
      expect(samples).toHaveLength(2)
      expect(samples.map((s) => s.classes('fam-couple-years--small'))).toEqual([
        smallLabels,
        smallLabels,
      ])
      wrapper.unmount()
    }
  })

  it('starts the lines to children on a row of their own, below the couple lines', () => {
    wrapper = mount(ProofLegend, { props: { lines: true } })
    // Each list of the legend starts a row (the groups stand in a column on both widths; the
    // rows are measured in a browser on the PR's boards).
    const lists = wrapper.findAll('ul')
    const couple = lists.findIndex((ul) => ul.text().includes('Married 1980'))
    const child = lists.findIndex((ul) => ul.text().includes('Birth child'))
    expect(child).toBeGreaterThan(couple)
    expect(lists[child]!.text()).not.toContain('Marriage')
  })

  it('draws a married couple with two strands on the canvas', () => {
    wrapper = mount(TreeCanvas, { props: { tree: lysenkoBlood as unknown as Tree } })
    const solid = wrapper.find('.fam-tree__wires path').attributes('d')!
    // The married couples' lines between their cards: each twice, two offsets apart.
    const lines = [...solid.matchAll(/M([\d.-]+) ([\d.-]+)H([\d.-]+)/g)].map((m) => ({
      x1: Number(m[1]),
      y: Number(m[2]),
      x2: Number(m[3]),
    }))
    const pairs = lines.filter((a) =>
      lines.some(
        (b) =>
          b.x1 === a.x1 &&
          b.x2 === a.x2 &&
          Math.abs(b.y - a.y - 2 * doubleOffset(DESKTOP_LAYOUT.jump)) < 0.01,
      ),
    )
    expect(pairs.length).toBeGreaterThan(0)
  })
})
