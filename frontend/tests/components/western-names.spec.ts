import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Western names (Misaka 12-05, topic 2080): Goes by chips under Given names, and Settings →
// Names' «Patronymics» switch in the Add and Edit forms and the tree's card fields. The real
// API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { Person } from '../../src/api/contracts'
import AddPersonDrawer from '../../src/components/AddPersonDrawer.vue'
import EditPersonDrawer from '../../src/components/EditPersonDrawer.vue'
import TreeViewFields from '../../src/components/TreeViewFields.vue'
import { personRecord } from '../support/proofFixtures'

const WOODROW = '01a1556d-0000-7000-8000-0000000000d1'
const NAME = '01a1556d-0000-7000-8000-0000000000d2'

let patronymics = true

function nameOf(fields: Record<string, string | null>) {
  return {
    id: NAME,
    position: 0,
    type: 'birth',
    given: null,
    call_name: null,
    patronymic: null,
    surname: null,
    prefix: null,
    suffix: null,
    nickname: null,
    note: null,
    script: 'latin',
    display: '',
    citations: [],
    proof: 'unconfirmed',
    ...fields,
  }
}

function personWith(fields: Record<string, string | null>): Person {
  return personRecord({
    id: WOODROW,
    names: [nameOf(fields)],
  } as Partial<Person>)
}

function sent(method: string): Promise<Record<string, unknown>[]> {
  return Promise.all(
    mocks.fetcher.mock.calls
      .filter(([, init]) => (init as RequestInit | undefined)?.method === method)
      .map(([input, init]) => new Request(new URL(String(input), 'https://x.test'), init).json()),
  )
}

function button(label: string): HTMLButtonElement {
  const found = [...document.body.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label || b.getAttribute('aria-label') === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

function goesBy(): string[] {
  const group = document.body.querySelector('[role="group"][aria-label="Goes by"]')
  return group ? [...group.querySelectorAll('button')].map((b) => b.textContent!.trim()) : []
}

function pressed(): string[] {
  return [
    ...document.body.querySelectorAll('[aria-label="Goes by"] button[aria-pressed="true"]'),
  ].map((b) => b.textContent!.trim())
}

function labels(): string[] {
  return [...document.body.querySelectorAll('label, .ik-field__label, legend')].map(
    (node) => node.textContent?.trim() ?? '',
  )
}

function has(label: string): boolean {
  return labels().some((text) => text.startsWith(label))
}

async function type(placeholder: string, value: string) {
  const input = document.body.querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)
  if (!input) throw new Error(`no ${placeholder} field`)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

function field(placeholder: string): HTMLInputElement | null {
  return document.body.querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)
}

describe('Western names', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    patronymics = true
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input), 'https://x.test')
      if (url.pathname === '/api/name-settings') return Response.json({ patronymics })
      if (init?.method === 'PATCH') return Response.json(personWith({ given: 'Thomas Woodrow' }))
      if (init?.method === 'POST')
        return Response.json(personWith({ given: 'Thomas Woodrow' }), { status: 201 })
      return Response.json({})
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function edit(person: Person) {
    wrapper?.unmount()
    wrapper = mount(EditPersonDrawer, { attachTo: document.body, props: { show: false, person } })
    await flushPromises()
    await wrapper.setProps({ show: true })
    await flushPromises()
  }

  async function add() {
    wrapper = mount(AddPersonDrawer, {
      attachTo: document.body,
      props: { show: false, target: { anchor: null, relation: null } },
    })
    await flushPromises()
    await wrapper.setProps({ show: true })
    await flushPromises()
  }

  it('offers a Goes by chip per word only for two or more given names', async () => {
    await edit(personWith({ given: 'Hanna', surname: 'Kovalenko' }))
    expect(has('Given names')).toBe(true)
    expect(goesBy()).toEqual([])

    await type('e.g. Hanna', 'Thomas Woodrow')
    expect(goesBy()).toEqual(['Thomas', 'Woodrow'])
  })

  it('sets Goes by with a tap, clears it with a second, and drops it with its word', async () => {
    await edit(personWith({ given: 'Thomas Woodrow', surname: 'Wilson' }))
    button('Woodrow').click()
    await flushPromises()
    expect(pressed()).toEqual(['Woodrow'])
    button('Woodrow').click()
    await flushPromises()
    expect(pressed()).toEqual([])

    button('Woodrow').click()
    await flushPromises()
    button('Save').click()
    await flushPromises()
    expect((await sent('PATCH')).at(-1)).toMatchObject({
      names: [{ given: 'Thomas Woodrow', call_name: 'Woodrow' }],
    })

    await edit(personWith({ given: 'Thomas Woodrow', call_name: 'Woodrow', surname: 'Wilson' }))
    expect(pressed()).toEqual(['Woodrow'])
    // Down to one word, Woodrow gone: no chips, and the Goes by goes with it.
    await type('e.g. Hanna', 'Thomas')
    expect(goesBy()).toEqual([])
    button('Save').click()
    await flushPromises()
    expect((await sent('PATCH')).at(-1)).toMatchObject({
      names: [{ given: 'Thomas', call_name: null }],
    })
  })

  it('with Patronymics on, Edit asks for a patronymic and keeps Suffix under More', async () => {
    await edit(personWith({ given: 'Hanna', surname: 'Kovalenko' }))
    expect(field('e.g. Ivanivna')).not.toBeNull()
    expect(field('e.g. Jr.')).toBeNull()
    expect(button('More: prefix, suffix, nickname, note')).toBeTruthy()
  })

  it('with Patronymics off, Edit has no Patronymic unless the name has one, and Suffix by the surname', async () => {
    patronymics = false
    await edit(personWith({ given: 'John Fitzgerald', surname: 'Kennedy' }))
    expect(field('e.g. Ivanivna')).toBeNull()
    expect(field('e.g. Jr.')).not.toBeNull()
    expect(button('More: prefix, nickname, note')).toBeTruthy()
    await type('e.g. Jr.', 'Jr.')
    button('Save').click()
    await flushPromises()
    expect((await sent('PATCH')).at(-1)).toMatchObject({
      names: [{ given: 'John Fitzgerald', surname: 'Kennedy', suffix: 'Jr.', patronymic: null }],
    })

    await edit(personWith({ given: 'Hanna', patronymic: 'Ivanivna', surname: 'Kovalenko' }))
    expect(field('e.g. Ivanivna')?.value).toBe('Ivanivna')
  })

  it('with Patronymics off, Edit shows a research suggestion’s patronymic in its field', async () => {
    patronymics = false
    wrapper = mount(EditPersonDrawer, {
      attachTo: document.body,
      props: {
        show: false,
        person: personWith({ given: 'Hanna', surname: 'Kovalenko' }),
        prefill: { patronymic: 'Тарасівна' },
      },
    })
    await flushPromises()
    await wrapper.setProps({ show: true })
    await flushPromises()
    expect(field('e.g. Ivanivna')?.value).toBe('Тарасівна')
  })

  it('with Patronymics off, Add has no Patronymic and puts Suffix by the birth surname', async () => {
    patronymics = false
    await add()
    expect(field('e.g. Petrovych')).toBeNull()
    await type('e.g. Mykola', 'Thomas Woodrow')
    button('Woodrow').click()
    await flushPromises()
    await type('e.g. Kovalenko', 'Wilson')
    await type('e.g. Jr.', 'Jr.')
    button('Save').click()
    await flushPromises()
    expect((await sent('POST')).at(-1)).toMatchObject({
      names: [{ given: 'Thomas Woodrow', call_name: 'Woodrow', surname: 'Wilson', suffix: 'Jr.' }],
    })
  })

  it('with Patronymics on, Add asks for a patronymic and has no Suffix', async () => {
    await add()
    expect(field('e.g. Petrovych')).not.toBeNull()
    expect(field('e.g. Jr.')).toBeNull()
  })

  it('takes the Patronymic card line off the tree settings while Patronymics is off', async () => {
    const toggles = () =>
      [...document.body.querySelectorAll('label, .ik-toggle-field')].map((n) => n.textContent ?? '')
    wrapper = mount(TreeViewFields, { attachTo: document.body })
    await flushPromises()
    expect(toggles().some((text) => text.includes('Patronymic'))).toBe(true)
    wrapper.unmount()

    patronymics = false
    setActivePinia(createPinia())
    wrapper = mount(TreeViewFields, { attachTo: document.body })
    await flushPromises()
    expect(toggles().some((text) => text.includes('Patronymic'))).toBe(false)
  })
})
