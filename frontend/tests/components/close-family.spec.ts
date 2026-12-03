import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'

// The real API client runs; only the network under it is replaced: a member's Close family
// kept by this fake server, as the real one keeps it.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { PersonSummary } from '../../src/api/contracts'
import CloseFamilyToggle from '../../src/components/CloseFamilyToggle.vue'
import PeopleView from '../../src/views/people/PeopleView.vue'
import { summary } from '../support/proofFixtures'

const olena = summary({ display_name: 'Olena Kovalenko', given: 'Olena', surname: 'Kovalenko' })
const petro = summary({ display_name: 'Petro Kovalenko', given: 'Petro', surname: 'Kovalenko' })
const hanna = summary({ display_name: 'Hanna Kovalenko', given: 'Hanna', surname: 'Kovalenko' })
const everyone = [olena, petro, hanna]

let home: PersonSummary | null = olena
let close = new Set<string>()
const RELATION: Record<string, string> = { [petro.id]: 'father', [hanna.id]: 'mother' }

const urlOf = (input: unknown) =>
  new URL(String(input instanceof Request ? input.url : input), 'https://family.example.test')
const calls = () =>
  mocks.fetcher.mock.calls.map(([input, init]) => ({
    url: urlOf(input),
    method: (input instanceof Request ? input.method : init?.method) ?? 'GET',
  }))
const bodies: unknown[] = []

function family() {
  const items = everyone.filter((person) => close.has(person.id))
  return { items, total: items.length }
}

beforeEach(() => {
  document.body.innerHTML = ''
  home = olena
  close = new Set()
  bodies.length = 0
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(urlOf(input), init)
    const url = urlOf(input)
    if (url.pathname === '/api/me/home-person') return Response.json({ person: home })
    if (url.pathname === '/api/me/close-family/suggestions') {
      const items = home
        ? [petro, hanna]
            .filter((person) => !close.has(person.id))
            .map((person) => ({ person, relation: RELATION[person.id] }))
        : []
      return Response.json({ home, items })
    }
    if (url.pathname === '/api/me/close-family' && request.method === 'POST') {
      const body = (await request.json()) as { person_ids: string[] }
      bodies.push(body)
      for (const id of body.person_ids) close.add(id)
      return Response.json(family())
    }
    if (url.pathname.startsWith('/api/me/close-family/') && request.method === 'DELETE') {
      close.delete(url.pathname.split('/').at(-1)!)
      return Response.json(family())
    }
    if (url.pathname === '/api/me/close-family') return Response.json(family())
    if (url.pathname === '/api/people') {
      const only = url.searchParams.get('close')
      const items = everyone
        .filter((person) => only !== 'true' || close.has(person.id))
        .map((person) => ({ ...person, city: null, close: close.has(person.id) }))
      return Response.json({ items, total: items.length, has_more: false, next_cursor: null })
    }
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})

let wrapper: ReturnType<typeof mount> | null = null
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function openPeople(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/people', component: PeopleView },
      { path: '/people/:id', component: { template: '<p>person</p>' } },
    ],
  })
  await router.push(path)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
  return router
}

const button = (name: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(
    (one) =>
      one.getAttribute('aria-label') === name ||
      one.textContent?.replace(/\s+/g, ' ').trim() === name,
  )
const peopleAsked = () =>
  calls()
    .filter((call) => call.url.pathname === '/api/people')
    .map((call) => call.url.searchParams.get('close'))
const hearts = () =>
  [...document.body.querySelectorAll('[role="img"][aria-label="In close family"]')].map(
    (heart) => heart.closest('a')?.querySelector('.fam-person-row__display')?.textContent,
  )

describe('People: the Close family filter', () => {
  it('narrows the list to the member’s close family, kept in the address, with a heart on its rows', async () => {
    close = new Set([petro.id])
    const router = await openPeople('/people')
    expect(hearts()).toEqual(['Petro Kovalenko'])
    const filter = button('Close family')!
    expect(filter.getAttribute('aria-pressed')).toBe('false')

    filter.click()
    await flushPromises()

    expect(peopleAsked().at(-1)).toBe('true')
    expect(router.currentRoute.value.query.close).toBe('true')
    expect(button('Close family')!.getAttribute('aria-pressed')).toBe('true')
    expect(document.body.querySelectorAll('.fam-person-row__display')).toHaveLength(1)
  })

  it('offers the Home person’s family when the list is empty, adding only the people left ticked', async () => {
    await openPeople('/people?close=true')
    expect(document.body.textContent).toContain('No close family yet')
    expect(calls().some((call) => call.method === 'POST')).toBe(false)

    button('Suggest from Home person')!.click()
    await flushPromises()

    const boxes = [
      ...document.body.querySelectorAll<HTMLInputElement>('dialog[open] input[type="checkbox"]'),
    ]
    expect(boxes).toHaveLength(2)
    expect(boxes.every((box) => box.checked)).toBe(true)
    expect(document.body.textContent).toContain('father')
    // Nothing is added by opening the suggestion.
    expect(bodies).toEqual([])

    boxes[0]!.click() // Petro, the father, stays out
    await flushPromises()
    button('Add 1 person')!.click()
    await flushPromises()

    expect(bodies).toEqual([{ person_ids: [hanna.id] }])
    expect(hearts()).toEqual(['Hanna Kovalenko'])

    // Asked again, it offers only who is still out.
    button('Suggest from Home person')!.click()
    await flushPromises()
    const left = document.body.querySelectorAll('dialog[open] input[type="checkbox"]')
    expect(left).toHaveLength(1)
  })

  it('keeps the suggestion off without a Home person, and says why', async () => {
    home = null
    await openPeople('/people?close=true')

    expect(button('Suggest from Home person')!.disabled).toBe(true)
    expect(document.body.textContent).toContain('Set as home person')
  })

  it('reaches the same suggestion from the page once the list has people', async () => {
    close = new Set([hanna.id])
    await openPeople('/people?close=true')
    expect(document.body.textContent).not.toContain('No close family yet')

    button('Suggest from Home person')!.click()
    await flushPromises()

    // Only those not in it yet.
    const boxes = document.body.querySelectorAll('dialog[open] input[type="checkbox"]')
    expect(boxes).toHaveLength(1)
    expect(document.body.querySelector('dialog[open]')!.textContent).toContain('Petro Kovalenko')
  })
})

describe('the heart on a person’s page', () => {
  it('adds the person to the close family and takes them out again, saying which it is', async () => {
    const shown = ref<boolean | null>(false)
    wrapper = mount(
      defineComponent({
        setup: () => () =>
          h(CloseFamilyToggle, {
            personId: petro.id,
            modelValue: shown.value,
            'onUpdate:modelValue': (value: boolean | null) => (shown.value = value),
          }),
      }),
      { attachTo: document.body },
    )
    const heart = () => document.body.querySelector<HTMLButtonElement>('button')!
    expect(heart().getAttribute('aria-pressed')).toBe('false')
    expect(heart().getAttribute('aria-label')).toBe('Add to close family')

    heart().click()
    await flushPromises()
    expect(bodies).toEqual([{ person_ids: [petro.id] }])
    expect(heart().getAttribute('aria-pressed')).toBe('true')
    expect(heart().getAttribute('aria-label')).toBe('In close family')

    heart().click()
    await flushPromises()
    expect(calls().at(-1)).toMatchObject({ method: 'DELETE' })
    expect(close.has(petro.id)).toBe(false)
    expect(heart().getAttribute('aria-pressed')).toBe('false')
  })
})
