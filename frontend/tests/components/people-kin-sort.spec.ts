import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher, home: null as null | { id: string } }
})

import { setTokensFromResponse } from '../../src/api/client'
import PeopleView from '../../src/views/people/PeopleView.vue'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'

const url = (input: unknown) =>
  new URL(String(input instanceof Request ? input.url : input), 'https://family.example.test')

const listSorts = () =>
  mocks.fetcher.mock.calls
    .map(([input]) => url(input))
    .filter((request) => request.pathname === '/api/people')
    .map((request) => request.searchParams.get('sort'))

const chipLabels = () =>
  Array.from(document.querySelectorAll('button[aria-label^="Sort people"]')).map((button) =>
    button.getAttribute('aria-label'),
  )

describe('People sorted by closeness to the Home person', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      url(input).pathname === '/api/me/home-person'
        ? Response.json({ person: mocks.home })
        : Response.json({ items: [], total: 0, has_more: false, next_cursor: null }),
    )
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open(path: string) {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/people', component: PeopleView }],
    })
    await router.push(path)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    return router
  }

  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  it('offers «Try again» when the list could not be loaded, and loads it again', async () => {
    failOnce(mocks.fetcher, '/people')
    await open('/people')
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/people')).toBe(2)
  })

  it('asks for the Home person again on «Try again» when that failed too, keeping the closeness sort', async () => {
    mocks.home = { id: 'home-person' }
    failOnce(mocks.fetcher, '/me/home-person')
    failOnce(mocks.fetcher, '/people')
    await open('/people?sort=kin')
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/me/home-person')).toBe(2)
    expect(listSorts().at(-1)).toBe('kin')
    expect(chipLabels()).toContain('Sort people: Closest to you')
  })

  it('shows «Try again» busy while it asks for the Home person again, and asks once', async () => {
    mocks.home = { id: 'home-person' }
    const reply = mocks.fetcher.getMockImplementation()!
    let answerHome: (() => void) | undefined
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      // The first ask fails (below); the next hangs until the test answers it.
      if (url(input).pathname === '/api/me/home-person') {
        await new Promise<void>((resolve) => {
          answerHome = resolve
        })
      }
      return reply(input, init)
    })
    failOnce(mocks.fetcher, '/me/home-person')
    failOnce(mocks.fetcher, '/people')
    await open('/people?sort=kin')
    const retry = () =>
      [...document.body.querySelectorAll('button')].find(
        (button) => button.textContent?.trim() === 'Try again',
      )!
    retry().click()
    await flushPromises()
    expect(retry().getAttribute('aria-busy')).toBe('true')
    retry().click()
    await flushPromises()
    expect(requestsTo(mocks.fetcher, '/me/home-person')).toBe(2)
    answerHome!()
    await flushPromises()
    expect(listSorts().at(-1)).toBe('kin')
  })

  it('lists the closest people first by default when the member has a Home person', async () => {
    mocks.home = { id: 'home-person' }
    const router = await open('/people')

    expect(listSorts()).toEqual(['kin'])
    expect(chipLabels()).toContain('Sort people: Closest to you')
    expect(router.currentRoute.value.fullPath).toBe('/people')

    // Name is no longer the default, so the address keeps it.
    await router.push('/people?sort=name')
    await flushPromises()
    expect(listSorts().at(-1)).toBe('name')
    expect(chipLabels()).toContain('Sort people: Name')

    await router.push('/people')
    await flushPromises()
    expect(listSorts().at(-1)).toBe('kin')
  })

  it('keeps Name as the default without a Home person', async () => {
    mocks.home = null
    // An address from a member who has one.
    await open('/people?sort=kin')

    expect(listSorts()).toEqual(['name'])
    expect(chipLabels()).toContain('Sort people: Name')
    expect(chipLabels()).not.toContain('Sort people: Closest to you')
  })
})
