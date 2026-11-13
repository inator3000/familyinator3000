import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it } from 'vitest'
import type { Tree, TreePerson } from '../../src/api/contracts'
import PersonPanel from '../../src/components/PersonPanel.vue'
import PersonRow from '../../src/components/PersonRow.vue'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import mykola from '../fixtures/kovalenko-mykola-3-2.json'

// "Living" reads as a neutral marker: a dot and the word, never a lock (which would say
// "editing blocked").
const tree = mykola as unknown as Tree
const olha = tree.people.find((person) => person.given === 'Olha') as TreePerson
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }],
})

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

function chip(root: Element, text: string): Element {
  const found = [...root.querySelectorAll('.inator-tone-chip, .ik-chip')].find(
    (element) => element.textContent?.trim() === text,
  )
  if (!found) throw new Error(`no ${text} chip`)
  return found
}

describe('the living marker', () => {
  it('is a dot and the word on a person row, with no icon', () => {
    wrapper = mount(PersonRow, { props: { person: olha }, global: { plugins: [router] } })
    const living = chip(wrapper.element, 'Living')
    expect(living.querySelector('.inator-tone-chip__dot, .ik-chip__dot')).not.toBeNull()
    expect(living.querySelector('svg')).toBeNull()
    // The phone form keeps a dot that names itself.
    const dot = wrapper.find('[role="img"][aria-label="Living"]')
    expect(dot.exists()).toBe(true)
    expect(dot.element.querySelector('svg')).toBeNull()
  })

  it('is a dot and the word in the tree panel', async () => {
    wrapper = mount(PersonPanel, {
      props: { person: olha, detail: null, mobile: false, isFocus: false },
      global: { plugins: [router] },
    })
    const living = chip(wrapper.element, 'Living')
    expect(living.querySelector('.inator-tone-chip__dot, .ik-chip__dot')).not.toBeNull()
    expect(living.querySelector('svg')).toBeNull()
  })

  it('is a dot on a living tree node, and the node says so', () => {
    wrapper = mount(TreeCanvas, { props: { tree, selected: null }, attachTo: document.body })
    const node = wrapper.find(`button[aria-label^="${olha.display_name},"]`)
    expect(node.attributes('aria-label')).toMatch(/, living$/)
    const glyphs = node.find('.fam-node__glyphs')
    expect(glyphs.find('.fam-living-dot').exists()).toBe(true)
    expect(glyphs.element.querySelector('svg')).toBeNull()
    const dead = wrapper.find(`button[aria-label^="Hanna"]`)
    expect(dead.find('.fam-living-dot').exists()).toBe(false)
  })
})
