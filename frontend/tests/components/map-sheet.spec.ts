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
import MapPlaceSheet from '../../src/components/MapPlaceSheet.vue'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'
import { sorochyntsi, SOROCHYNTSI } from '../support/placesUi'
import { path } from '../support/sources'

const PHOTO = '01a1566f-0000-7000-8000-0000000000b1'

// Audit 2 C-P3-1: the sheet a pin opens recovers from a failed load, and its photos fail alone.
describe('the map’s place sheet', () => {
  let wrapper: ReturnType<typeof mount> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const route = path(input)
      if (route === `/places/${SOROCHYNTSI}`) return Response.json(sorochyntsi())
      if (route === '/media')
        return Response.json({
          items: [
            {
              id: PHOTO,
              kind: 'photo',
              title: 'At the church',
              thumbnail_url: `/api/media/${PHOTO}/thumbnail`,
            },
          ],
          total: 1,
          has_more: false,
          next_cursor: null,
        })
      if (route.startsWith('/media/')) return new Response(new Blob(['x'], { type: 'image/webp' }))
      return new Response('{}', { status: 404 })
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function open() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:any(.*)', component: { template: '<p />' } }],
    })
    await router.push('/map')
    wrapper = mount(MapPlaceSheet, {
      props: { placeId: SOROCHYNTSI },
      global: { plugins: [router] },
      attachTo: document.body,
    })
    await flushPromises()
  }
  const text = () => document.body.textContent ?? ''

  it('offers «Try again» when the place could not be loaded', async () => {
    failOnce(mocks.fetcher, `/places/${SOROCHYNTSI}`)
    await open()
    await tryAgain()
    expect(requestsTo(mocks.fetcher, `/places/${SOROCHYNTSI}`)).toBe(2)
    expect(text()).toContain('Mykola Kovalenko')
  })

  // The place brings its first 50 rows; the counts are the place's own.
  it('counts every event and person of a large place, not only those it brought', async () => {
    const reply = mocks.fetcher.getMockImplementation()!
    const [group] = sorochyntsi().people_here
    const rows = <T extends object>(row: T) => Array.from({ length: 50 }, (_, n) => ({ row, n }))
    mocks.fetcher.mockImplementation((input: unknown, init?: RequestInit) => {
      if (path(input) !== `/places/${SOROCHYNTSI}`) return reply(input, init)
      return Promise.resolve(
        Response.json(
          sorochyntsi({
            events: 120,
            people: 80,
            events_here: rows(group!.events[0]!).map(({ row, n }) => ({
              ...row,
              id: `e-${n}`,
              people: [],
            })),
            people_here: rows(group!.person).map(({ row, n }) => ({
              person: { ...row, id: `p-${n}` },
              events: [],
            })),
          }),
        ),
      )
    })
    await open()
    expect(text()).toContain('120 events · 80 people')
    expect(text()).toContain('and 117 more')
    expect(text()).toContain('+74')
  })

  it('shows the pin pressed last when an earlier pin’s place and photos answer late', async () => {
    const HADIACH = '01a1566f-0000-7000-8000-0000000000f9'
    const reply = mocks.fetcher.getMockImplementation()!
    const held: (() => void)[] = []
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = new URL(String(input instanceof Request ? input.url : input), 'https://f.test')
      if (path(input) === `/places/${HADIACH}`)
        return Response.json(
          sorochyntsi({
            id: HADIACH,
            name: 'Hadiach',
            full_name: 'Hadiach',
            events: 0,
            people: 0,
            people_here: [],
            events_here: [],
          }),
        )
      if (path(input) === '/media' && url.searchParams.get('place_id') === HADIACH)
        return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
      // The first pin's answers wait until the second pin has its own.
      const answer = await reply(input, init)
      await new Promise<void>((resolve) => held.push(resolve))
      return answer
    })
    await open()
    await wrapper!.setProps({ placeId: HADIACH })
    await flushPromises()
    // Hadiach: no events, nobody there, no photos.
    expect(text()).toContain('settlement · 0 events · 0 people')
    for (const release of held) release()
    await flushPromises()
    expect(text()).toContain('settlement · 0 events · 0 people')
    expect(text()).not.toContain('Mykola Kovalenko')
    expect(text()).not.toContain('Photos')
  })

  it('shows the place when only its photos failed, with «Try again» for the photos', async () => {
    failOnce(mocks.fetcher, '/media')
    await open()
    expect(text()).toContain('Mykola Kovalenko')
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/media')).toBe(2)
    expect(text()).toContain('Photos')
    expect(text()).toContain('Mykola Kovalenko')
  })
})
