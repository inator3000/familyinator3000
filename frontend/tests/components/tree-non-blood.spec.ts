import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import type { Tree } from '../../src/api/contracts'
import ProofLegend from '../../src/components/ProofLegend.vue'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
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
})
