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
