import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it } from 'vitest'
import ProofChip from '../../src/components/ProofChip.vue'
import ProofLegend from '../../src/components/ProofLegend.vue'
import SourceBadge from '../../src/components/SourceBadge.vue'
import { sourceRef } from '../support/proofFixtures'

const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }],
})

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

/** The mark's shape: an icon (check or "!") or a drawn ring / dot, never only a colour. */
function shape(mark: Element): string {
  const state = [...mark.classList].find((name) => name.startsWith('fam-mark--'))
  return `${state}:${mark.querySelector('svg') ? 'icon' : 'drawn'}`
}

describe('proof chips', () => {
  it.each([
    ['confirmed', 'Confirmed', 'fam-mark--confirmed:icon'],
    ['unconfirmed', 'No source', 'fam-mark--unconfirmed:drawn'],
    ['conflicting', 'Conflict', 'fam-mark--conflicting:icon'],
  ] as const)('%s reads "%s" with its own mark', (state, text, mark) => {
    wrapper = mount(ProofChip, { props: { state } })
    expect(wrapper.text()).toBe(text)
    expect(shape(wrapper.get('.fam-mark').element)).toBe(mark)
  })

  it('takes a label for counts', () => {
    wrapper = mount(ProofChip, { props: { state: 'confirmed', label: '11 facts confirmed' } })
    expect(wrapper.text()).toBe('11 facts confirmed')
  })
})

describe('the legend', () => {
  it('lists the four states with four different marks', () => {
    wrapper = mount(ProofLegend)
    const items = wrapper.findAll('li')
    expect(items.map((item) => item.text())).toEqual([
      'Confirmed',
      'No source',
      'Conflict',
      'Living',
    ])
    // Two icons (a check, a "!") and two drawn marks (a ring, a dot): no two alike.
    const shapes = items.map((item) => {
      const mark = item.get('.fam-mark').element
      return mark.querySelector('svg')?.innerHTML ?? mark.className
    })
    expect(new Set(shapes).size).toBe(4)
    expect(shapes.filter((value) => value.startsWith('fam-mark'))).toHaveLength(2)
  })
})

describe('source badges', () => {
  const s1 = sourceRef(1, 'Metric book, Transfiguration Church')

  it('opens the source and names it for screen readers', () => {
    wrapper = mount(SourceBadge, { props: { source: s1 }, global: { plugins: [router] } })
    const link = wrapper.get('a')
    expect(link.text()).toBe('S1')
    expect(link.attributes('href')).toBe(`/sources/${s1.id}`)
    expect(link.attributes('aria-label')).toBe('Source S1: Metric book, Transfiguration Church')
  })

  it('stays a plain pill inside a row that is a link itself', () => {
    wrapper = mount(SourceBadge, {
      props: { source: s1, link: false },
      global: { plugins: [router] },
    })
    expect(wrapper.find('a').exists()).toBe(false)
    expect(wrapper.text()).toBe('S1')
  })

  it('is an empty dash without a source', () => {
    wrapper = mount(SourceBadge, { global: { plugins: [router] } })
    expect(wrapper.text()).toBe('—')
    expect(wrapper.attributes('aria-label')).toBe('No source')
  })
})
