import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it } from 'vitest'
import type { Person, PersonSummary, Tree, TreePerson } from '../../src/api/contracts'
import PersonPanel from '../../src/components/PersonPanel.vue'
import PersonRow from '../../src/components/PersonRow.vue'
import MiniDiagram from '../../src/components/MiniDiagram.vue'
import TreeCanvas from '../../src/components/TreeCanvas.vue'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'

// The panel's "Open profile" is a link: it needs a router.
const panelRouter = () =>
  createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:rest(.*)*', component: { render: () => null } }],
  })

// Hanna (fictional) was born Shevchuk and took Kovalenko when she married; the married
// name is listed first, so it is her display name. Every place that prints her name
// shows Kovalenko; the birth surname is only a quiet "née" where there is room.
const HANNA_ID = '01a1556d-227e-72fb-bcc8-02c8c201cda2'
const people = mykolaTree.people.map((person) =>
  person.id === HANNA_ID
    ? {
        ...person,
        display_name: 'Hanna Ivanivna Kovalenko',
        given: 'Hanna',
        surname: 'Kovalenko',
        birth_surname: 'Shevchuk',
        sex: 'female',
        other_names: [{ type: 'birth', script: 'latin', display: 'Hanna Ivanivna Shevchuk' }],
      }
    : person,
)
const tree = { ...mykolaTree, people, mode: 'family', total: people.length } as unknown as Tree
const hanna = people.find((person) => person.id === HANNA_ID) as unknown as TreePerson
const mykola = people.find((person) => person.id === mykolaTree.focus_id) as unknown as TreePerson

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('a married woman whose married name is listed first', () => {
  it.each([
    ['the big tree', TreeCanvas, {}],
    ['a mini tree', MiniDiagram, {}],
    ['a compact mini tree', MiniDiagram, { compact: true }],
  ])('is shown by her married surname in %s', (_, component, extra) => {
    wrapper = mount(component, { props: { tree, ...extra } })
    const node = wrapper
      .findAll('button.fam-node')
      .find((button) => button.attributes('aria-label')?.startsWith('Hanna'))!
    expect(node.find('.fam-node__given').text()).toBe('Hanna')
    expect(node.find('.fam-node__surname').text()).toBe('Kovalenko')
    expect(node.text()).not.toContain('Shevchuk')
  })

  it('the tree’s person panel names her, with the birth surname as "née"', () => {
    wrapper = mount(PersonPanel, {
      props: { person: hanna, detail: null, mobile: false, isFocus: false },
      global: { plugins: [panelRouter()] },
    })
    expect(wrapper.find('.fam-panel__name').text()).toBe('Hanna Ivanivna Kovalenko')
    expect(wrapper.text()).toContain('née Shevchuk')
  })

  it('the panel of her husband lists her by the married name', () => {
    const detail = {
      id: mykola.id,
      conflicts: [],
      events: [],
      relatives: {
        parents: [],
        families: [
          {
            family_id: 'f-hanna',
            kind: 'married',
            partner: hanna,
            marriage: null,
            divorce: null,
            ended: false,
            children: [],
            stepchildren: [],
          },
        ],
        siblings: [],
        step_parents: [],
      },
    } as unknown as Person
    wrapper = mount(PersonPanel, {
      props: { person: mykola, detail, mobile: false, isFocus: true },
      global: { plugins: [panelRouter()] },
    })
    const titles = wrapper.findAll('.fam-row-title').map((title) => title.text())
    expect(titles).toContain('Hanna Kovalenko')
    expect(titles.join(' ')).not.toContain('Shevchuk')
  })

  it('her People row shows the display name and a quiet "née"', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }],
    })
    wrapper = mount(PersonRow, {
      props: { person: hanna as unknown as PersonSummary },
      global: { plugins: [router] },
    })
    expect(wrapper.find('.fam-person-row__display').text()).toBe('Hanna Ivanivna Kovalenko')
    expect(wrapper.find('.fam-person-row__born').text()).toBe('née Shevchuk')
  })

  it('a woman known by her birth name gets no "née"', async () => {
    const olha = people.find((person) => person.given === 'Olha') as unknown as TreePerson
    wrapper = mount(PersonPanel, {
      props: { person: olha, detail: null, mobile: false, isFocus: false },
      global: { plugins: [panelRouter()] },
    })
    expect(wrapper.text()).not.toContain('née')
  })
})

// Nina (fictional) is written in Cyrillic throughout: her married name first, her birth
// name second. The birth name is in the same script, so it is her birth name, not "the same
// name in another script" (Misaka 18618); Mykola's Cyrillic birth name under a Latin display
// name still is.
describe('another script is another script than the display name’s', () => {
  const nina = {
    ...hanna,
    display_name: 'Ніна Степанівна Гаврилюк',
    given: 'Ніна',
    surname: 'Гаврилюк',
    birth_surname: 'Левчук',
    display_script: 'cyrillic',
    other_names: [{ type: 'birth', script: 'cyrillic', display: 'Ніна Степанівна Левчук' }],
  } as unknown as TreePerson
  const mykolaLatin = { ...mykola, display_script: 'latin' } as unknown as TreePerson
  const router = () =>
    createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }],
    })

  it('the panel shows no other-script line for a birth name in the same script', () => {
    wrapper = mount(PersonPanel, {
      props: { person: nina, detail: null, mobile: false, isFocus: false },
      global: { plugins: [panelRouter()] },
    })
    // Only the quiet "née" line: the birth name itself is not repeated as another script.
    expect(wrapper.findAll('.fam-panel__other').map((line) => line.text())).toEqual([
      'née Левчук',
    ])
  })

  it('the panel still shows a birth name written in another script', () => {
    wrapper = mount(PersonPanel, {
      props: { person: mykolaLatin, detail: null, mobile: false, isFocus: false },
      global: { plugins: [panelRouter()] },
    })
    // Only his Cyrillic birth name: "Николай Петровичъ Коваленко" is an "other" name, not his
    // birth name in another script.
    expect(wrapper.findAll('.fam-panel__other').map((line) => line.text())).toEqual([
      'Микола Петрович Коваленко',
    ])
  })

  it('a People row shows no other-script name for a birth name in the same script', () => {
    wrapper = mount(PersonRow, {
      props: { person: nina as unknown as PersonSummary },
      global: { plugins: [router()] },
    })
    expect(wrapper.find('.fam-person-row__script').exists()).toBe(false)
  })
})
