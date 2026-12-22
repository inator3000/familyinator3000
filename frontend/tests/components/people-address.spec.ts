import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import PeopleView from '../../src/views/people/PeopleView.vue'
import { summary } from '../support/proofFixtures'
import { signInAs } from '../support/signIn'

function listRequests(): URL[] {
  return mocks.fetcher.mock.calls
    .map(
      ([input]) =>
        new URL(
          String(input instanceof Request ? input.url : input),
          'https://family.example.test',
        ),
    )
    .filter((url) => url.pathname === '/api/people')
}

describe('People and the address', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async () =>
      Response.json({ items: [], total: 0, has_more: false, next_cursor: null }),
    )
    setActivePinia(createPinia())
    signInAs('owner')
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('keeps the phone Add person action behind its dialog, where the browser returns the focus', async () => {
    const media = window.matchMedia('(max-width: 767px)')
    vi.spyOn(window, 'matchMedia').mockReturnValue({
      ...media,
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    const none = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown) =>
      new URL(String(input instanceof Request ? input.url : input), 'https://family.test')
        .pathname === '/api/people'
        ? Response.json({ items: [summary()], total: 1, has_more: false, next_cursor: null })
        : none(input),
    )
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/people', component: PeopleView }],
    })
    await router.push('/people')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    const action = document.body.querySelector<HTMLButtonElement>('.ik-page-action--floating')
    expect(action?.getAttribute('aria-label')).toBe('Add person')
    action!.click()
    await flushPromises()
    expect(document.body.querySelector('dialog[open]')).not.toBeNull()
    expect(action!.isConnected).toBe(true)
  })

  it('follows the address when it changes under the page (Home link, then the menu)', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/people', component: PeopleView }],
    })
    await router.push('/people?missing_parents=true')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    expect(listRequests().at(-1)?.searchParams.get('missing_parents')).toBe('true')

    await router.push('/people')
    await flushPromises()

    expect(router.currentRoute.value.fullPath).toBe('/people')
    expect(listRequests().at(-1)?.searchParams.has('missing_parents')).toBe(false)
  })
  it('leaves the next page’s address alone when it is left in the middle of a search', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/people', component: PeopleView },
        { path: '/tree', component: { template: '<p>tree</p>' } },
      ],
    })
    await router.push('/people')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    const box = document.body.querySelector<HTMLInputElement>('input[aria-label="Search people"]')!
    box.value = 'Ivan'
    box.dispatchEvent(new Event('input'))
    await router.push('/tree')
    await new Promise((resolve) => setTimeout(resolve, 300))
    expect(router.currentRoute.value.fullPath).toBe('/tree')
  })

  it('lists the people of a to-do row of the Dashboard, and says so in its filters', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/people', component: PeopleView }],
    })
    await router.push('/people?research=duplicates')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    expect(listRequests().at(-1)?.searchParams.get('research')).toBe('duplicates')
    expect(document.body.textContent).toContain('Nobody matches')

    // An unknown value from an old link is no filter.
    await router.push('/people?research=everything')
    await flushPromises()
    expect(listRequests().at(-1)?.searchParams.has('research')).toBe(false)
  })
})
