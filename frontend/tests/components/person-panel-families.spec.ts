import { flushPromises, mount } from '@vue/test-utils'
import { ActionMenu } from '@inator/ui-kit/v2'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

// The family editor inside says what it did in a message (the app's provider).
vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

import type { Person, TreePerson } from '../../src/api/contracts'
import PersonPanel from '../../src/components/PersonPanel.vue'
import tree from '../fixtures/kovalenko-mykola-3-2.json'

// "Open profile" is a link: the panel needs a router.
const router = () =>
  createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:rest(.*)*', component: { render: () => null } }],
  })

const mykola = tree.people[0] as unknown as TreePerson
const relative = (given: string) => ({
  id: `${given}-id`,
  given,
  birth_surname: 'Kovalenko',
  display_name: `${given} Kovalenko`,
  sex: 'female',
  lifespan: '1926–2009',
  living: false,
})

function detail(families: { family_id: string; partner: ReturnType<typeof relative> }[]) {
  return {
    id: mykola.id,
    conflicts: [],
    events: [],
    relatives: {
      parents: [
        {
          family_id: 'parents',
          kind: 'married',
          parents: [{ person: relative('Petro'), relation: 'birth' }],
        },
      ],
      families: families.map((family) => ({
        ...family,
        kind: 'married',
        marriage: null,
        divorce: null,
        ended: false,
        children: [],
        stepchildren: [],
      })),
      siblings: [],
      step_parents: [],
    },
  } as unknown as Person
}

describe('The tree panel opens the family editor', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  function mountPanel(record: Person | null) {
    wrapper = mount(PersonPanel, {
      attachTo: document.body,
      props: { person: mykola, detail: record, mobile: false, isFocus: true, editable: true },
      global: { plugins: [router()] },
    })
  }

  it('offers each of the person’s families, parents’ first, and names the one chosen', async () => {
    mountPanel(detail([{ family_id: 'hanna', partner: relative('Hanna') }]))
    const menu = wrapper!.findComponent(ActionMenu)
    expect(menu.props('options')).toEqual([
      { key: 'parents', label: 'Parents: Petro' },
      { key: 'hanna', label: 'With Hanna Kovalenko' },
    ])
    menu.vm.$emit('select', 'hanna', {})
    await flushPromises()
    expect(wrapper!.emitted('editFamily')).toEqual([['hanna']])
  })

  // Rei #274 r1: the phone's action sheet and a screen reader name the choice, not "Actions".
  it('names its menu by the choice it offers', async () => {
    mountPanel(detail([{ family_id: 'hanna', partner: relative('Hanna') }]))
    const trigger = wrapper!.findAll('button').find((b) => b.text().includes('Edit family…'))!
    await trigger.trigger('click')
    await flushPromises()
    const menu = document.body.querySelector('[role="menu"]')
    expect(menu?.getAttribute('aria-label')).toBe('Edit which family')
  })

  it('has no family action until the person’s record has loaded', () => {
    mountPanel(null)
    expect(wrapper!.text()).not.toContain('Edit family')
  })

  it('opens the only family straight away', async () => {
    mountPanel(detail([]))
    const edit = wrapper!.findAll('button').find((b) => b.text() === 'Edit family')!
    await edit.trigger('click')
    expect(wrapper!.emitted('editFamily')).toEqual([['parents']])
  })
})

describe('The tree panel’s birth and death', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  // Linked places as the server names them on each day: in full, and by their settlement.
  const at = (full: string, settlement: string) => ({
    id: full,
    type: 'building',
    name: full.split(', ')[0],
    name_today: full.split(', ')[0],
    name_then: full,
    name_now: full,
    settlement,
  })

  it('gives the death a line of its own on a phone, each place by its settlement', () => {
    const person = {
      ...mykola,
      birth: {
        ...mykola.birth,
        place: at(
          'vul. Shevchenka 4, Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
          'Velyki Sorochyntsi',
        ),
      },
      death: {
        ...mykola.death,
        place: at('Hospital 2, Poltava, Poltava raion, Poltava oblast', 'Poltava'),
      },
    } as TreePerson
    wrapper = mount(PersonPanel, {
      props: { person, detail: null, mobile: true, isFocus: true },
      global: { plugins: [router()] },
    })
    expect(wrapper.findAll('.fam-panel__vital').map((line) => line.text())).toEqual([
      'b. 14 May 1921, Velyki Sorochyntsi',
      'd. 3 Feb 1998, Poltava',
    ])
  })
})

describe('The tree panel outside research mode', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('is for looking on a phone too: open and the relatives, no pencil and no quick-add', () => {
    for (const editable of [false, true]) {
      wrapper = mount(PersonPanel, {
        attachTo: document.body,
        props: {
          person: mykola,
          detail: detail([]),
          mobile: true,
          expanded: true,
          isFocus: true,
          editable,
        },
        global: { plugins: [router()] },
      })
      // Open profile is a link; the rest are buttons.
      const labels = wrapper.findAll('button, a').map((b) => b.attributes('aria-label') ?? b.text())
      expect(labels).toContain('Open profile')
      expect(labels.some((label) => label.startsWith('Edit '))).toBe(editable)
      expect(labels.filter((label) => label.startsWith('Add '))).toHaveLength(editable ? 4 : 0)
      expect(labels.includes('Edit family')).toBe(editable)
      wrapper.unmount()
      wrapper = null
    }
  })
})
