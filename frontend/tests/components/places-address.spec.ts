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

import { FilterToolbar, SelectChip, Select } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import PlacesView from '../../src/views/places/PlacesView.vue'
import { placeRows, SOROCHYNTSI } from '../support/placesUi'
import { path, requests } from '../support/sources'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'
import { signInAs } from '../support/signIn'

const listRequests = () =>
  requests(mocks.fetcher.mock.calls)
    .filter((request) => path(request.url) === '/places')
    .map((request) => new URL(request.url))

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

describe('Places and the address', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>
  let rows = placeRows

  beforeEach(() => {
    document.body.innerHTML = ''
    rows = placeRows
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async () =>
      Response.json({ items: rows, total: rows.length, has_more: false, next_cursor: null }),
    )
    setActivePinia(createPinia())
    signInAs('owner')
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/places', component: PlacesView },
        { path: '/places/:id', component: { template: '<p>place page</p>' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function visit(address: string) {
    await router.push(address)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  // Audit 2 C-P3-4: a row's type is only its icon, so the icon is a named image; the other
  // icons beside words are silent.
  it('names each place’s type for a screen reader and leaves no unnamed image', async () => {
    await visit('/places')
    const images = [...document.body.querySelectorAll('[role="img"]')].filter(
      (el) => !el.closest('[aria-hidden="true"]'),
    )
    expect(images.length).toBeGreaterThan(0)
    expect(images.filter((el) => !el.getAttribute('aria-label'))).toEqual([])
    expect(images.map((el) => el.getAttribute('aria-label'))).toContain('Settlement')
  })

  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  it('offers «Try again» when the list could not be loaded, and loads it again', async () => {
    failOnce(mocks.fetcher, '/places')
    await visit('/places')
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/places')).toBe(2)
  })

  it('keeps the phone Add place action behind its dialog, where the browser returns the focus', async () => {
    const media = window.matchMedia('(max-width: 767px)')
    vi.spyOn(window, 'matchMedia').mockReturnValue({
      ...media,
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    await visit('/places')
    const action = document.body.querySelector<HTMLButtonElement>('.ik-page-action--floating')
    expect(action?.getAttribute('aria-label')).toBe('Add place')
    action!.click()
    await flushPromises()
    expect(document.body.querySelector('dialog[open]')).not.toBeNull()
    expect(action!.isConnected).toBe(true)
  })

  it('searches, filters and sorts by what the address says', async () => {
    await visit('/places?q=Sorochyntsi&type=parish&sort=people')

    const sentQuery = listRequests().at(-1)!.searchParams
    expect(sentQuery.get('q')).toBe('Sorochyntsi')
    expect(sentQuery.get('type')).toBe('parish')
    expect(sentQuery.get('sort')).toBe('people')
  })

  it('follows the address when it changes under the page (back, the menu)', async () => {
    // The Map's note opens Places without coordinates; «Places» in the menu then lists them all.
    await visit('/places?type=cemetery&sort=people&coordinates=without')
    expect(listRequests().at(-1)?.searchParams.get('type')).toBe('cemetery')
    expect(listRequests().at(-1)?.searchParams.get('coordinates')).toBe('without')

    await router.push('/places')
    await flushPromises()

    const sentQuery = listRequests().at(-1)!.searchParams
    expect(sentQuery.has('type')).toBe(false)
    expect(sentQuery.has('coordinates')).toBe(false)
    expect(sentQuery.get('sort')).toBe('name')
  })

  it('writes the type, the sort and the search back into the address', async () => {
    await visit('/places')
    wrapper!.findComponent(SelectChip).vm.$emit('update:modelValue', 'people')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ sort: 'people' })

    wrapper!.findComponent(FilterToolbar).vm.$emit('update:showFilters', true)
    await flushPromises()
    wrapper!.findComponent(Select).vm.$emit('update:modelValue', 'settlement')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ type: 'settlement', sort: 'people' })

    const search = document.body.querySelector<HTMLInputElement>(
      'input[aria-label="Search places"]',
    )
    search!.value = 'Сорочинці'
    search!.dispatchEvent(new Event('input'))
    await wait(300)
    await flushPromises()

    expect(router.currentRoute.value.query).toEqual({
      q: 'Сорочинці',
      type: 'settlement',
      sort: 'people',
    })
    expect(listRequests().at(-1)!.searchParams.get('q')).toBe('Сорочинці')
  })

  // Only a note and a filter: the Map's «N places have no coordinates» opens this.
  it('lists the places without coordinates the Map links to, and clears it with the other filters', async () => {
    await visit('/places?coordinates=without')
    expect(listRequests().at(-1)!.searchParams.get('coordinates')).toBe('without')
    expect(wrapper!.findComponent(FilterToolbar).props('activeCount')).toBe(1)
    expect(document.body.textContent).toContain('matches')

    wrapper!.findComponent(FilterToolbar).vm.$emit('reset')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
    expect(listRequests().at(-1)!.searchParams.has('coordinates')).toBe(false)
  })

  it('writes the coordinates filter into the address', async () => {
    await visit('/places')
    wrapper!.findComponent(FilterToolbar).vm.$emit('update:showFilters', true)
    await flushPromises()
    const [, byCoordinates] = wrapper!.findAllComponents(Select)
    byCoordinates!.vm.$emit('update:modelValue', 'with')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ coordinates: 'with' })
    expect(listRequests().at(-1)!.searchParams.get('coordinates')).toBe('with')
  })

  it('shows today’s name, where it lies, its other names and its people, and opens it', async () => {
    await visit('/places')
    const row = document.body.querySelector<HTMLElement>('[aria-label^="Velyki Sorochyntsi,"]')
    expect(row?.textContent).toContain('Myrhorod raion, Poltava oblast')
    expect(row?.textContent).toContain('also Sorochintsy')
    expect(row?.textContent).toContain('3 people')
    // A link: Cmd/Ctrl+click or a middle click opens it in a new tab.
    expect(row?.getAttribute('href')).toBe(`/places/${SOROCHYNTSI}`)
    row!.click()
    await flushPromises()

    expect(router.currentRoute.value.path).toBe(`/places/${SOROCHYNTSI}`)
  })

  it('tells an empty archive from a search that found nothing', async () => {
    rows = []
    await visit('/places')
    expect(document.body.textContent).toContain('No places yet')

    await router.push('/places?q=Atlantis')
    await flushPromises()
    expect(document.body.textContent).toContain('No places match')
  })
})
