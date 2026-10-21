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
import type { MediaRef } from '../../src/api/contracts'
import PersonPhotos from '../../src/components/PersonPhotos.vue'

const PERSON = '01a1556d-2276-7528-824d-ed9b3df1de3e'

function photo(n: number): MediaRef {
  const id = `m${n}`
  return {
    id,
    kind: 'photo',
    title: `Photo ${n}`,
    date: null,
    place: null,
    content_type: 'image/jpeg',
    width: 800,
    height: 600,
    thumbnail_url: `/api/media/${id}/thumbnail`,
    preview_url: `/api/media/${id}/preview`,
    file_url: `/api/media/${id}/file`,
    link_id: `link-${id}`,
    position: n,
    region: null,
  } as MediaRef
}

let wrapper: ReturnType<typeof mount> | null = null
let router: ReturnType<typeof createRouter>

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async () => new Response(new Blob(['x'])))
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function photosCard(count: number) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }],
  })
  await router.push(`/person/${PERSON}`)
  wrapper = mount(PersonPhotos, {
    props: {
      person: {
        id: PERSON,
        display_name: 'Mykola Kovalenko',
        media: Array.from({ length: count }, (_, n) => photo(n + 1)),
        portrait: null,
      },
    },
    attachTo: document.body,
    global: { plugins: [router] },
  })
  await flushPromises()
}

const toPhotos = () => document.body.querySelectorAll<HTMLAnchorElement>('a[href^="/photos"]')
const photoTiles = () => document.body.querySelectorAll('button[aria-label^="Open Photo"]')

describe('the person’s Photos & scans card', () => {
  it.each([2, 5])('with %i photos, all of them show and nothing links on', async (count) => {
    await photosCard(count)
    expect(photoTiles()).toHaveLength(count)
    expect(toPhotos()).toHaveLength(0)
    expect(document.body.textContent).not.toMatch(/All \d+ photos|\+\d/)
  })

  it.each([
    [6, 2],
    [7, 3],
  ])(
    'with %i photos, the last square is a "+%i" tile to Photos for this person',
    async (count, more) => {
      await photosCard(count)
      // The cover and three squares open the viewer; the fourth square counts the rest.
      expect(photoTiles()).toHaveLength(4)
      const [tile, ...others] = toPhotos()
      expect(others).toHaveLength(0)
      expect(tile!.textContent?.trim()).toBe(`+${more}`)
      expect(tile!.getAttribute('aria-label')).toBe(`+${more} more: all ${count} photos`)
      // A square of the strip like the others, not a link under it.
      const square = photoTiles()[1]!
      expect(tile!.parentElement!.parentElement).toBe(square.parentElement!.parentElement)
      expect(tile!.parentElement!.className).toBe(square.parentElement!.className)

      tile!.click()
      await flushPromises()
      expect(router.currentRoute.value.path).toBe('/photos')
      expect(router.currentRoute.value.query).toEqual({ person: PERSON })
    },
  )
})
