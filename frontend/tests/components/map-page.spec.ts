import { flushPromises, mount } from '@vue/test-utils'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

const kitCss = readFileSync(
  createRequire(import.meta.url).resolve('@inator/ui-kit/style/core.css'),
  'utf8',
)

// The real API client and the real Leaflet run; only the network under them is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { MapData } from '../../src/api/contracts'
import MapView from '../../src/views/map/MapView.vue'
import { sorochyntsi, SOROCHYNTSI } from '../support/placesUi'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'
import { path } from '../support/sources'

const KYIV = '01a1566f-0000-7000-8000-0000000000f1'
const TORONTO = '01a1566f-0000-7000-8000-0000000000f2'
const PHOTO_AT_PLACE = '01a1566f-0000-7000-8000-0000000000b1'
const PHOTO_GPS_ONLY = '01a1566f-0000-7000-8000-0000000000b2'

function mapData(overrides: Partial<MapData> = {}): MapData {
  const pin = (id: string, name: string, latitude: number, longitude: number, people: number) => ({
    id,
    type: 'settlement' as const,
    name,
    full_name: name,
    latitude,
    longitude,
    events: people + 1,
    people,
    photos: 0,
  })
  return {
    tiles: {
      url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      attribution: '© OpenStreetMap contributors',
    },
    places: [
      pin(KYIV, 'Kyiv', 50.45, 30.52, 4),
      pin(SOROCHYNTSI, 'Velyki Sorochyntsi', 49.99, 33.94, 7),
      pin(TORONTO, 'Toronto', 43.65, -79.38, 2),
    ],
    photos: [
      {
        id: PHOTO_AT_PLACE,
        title: 'At the church',
        thumbnail_url: `/api/media/${PHOTO_AT_PLACE}/thumbnail`,
        latitude: 49.99,
        longitude: 33.94,
        source: 'place',
        place_id: SOROCHYNTSI,
      },
      {
        id: PHOTO_GPS_ONLY,
        title: 'Somewhere on the road',
        thumbnail_url: `/api/media/${PHOTO_GPS_ONLY}/thumbnail`,
        latitude: 50.1,
        longitude: 32.5,
        source: 'gps',
        place_id: null,
      },
    ],
    without_coordinates: 4,
    ...overrides,
  }
}

// happy-dom lays nothing out: give the map a computer's surface so Leaflet can place markers.
beforeAll(() => {
  for (const [key, value] of [
    ['clientWidth', 1000],
    ['clientHeight', 700],
  ] as const)
    Object.defineProperty(HTMLElement.prototype, key, {
      configurable: true,
      get() {
        return this.classList?.contains('leaflet-container') ? value : 0
      },
    })
})

describe('the Map page', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let data = mapData()

  beforeEach(() => {
    document.body.innerHTML = ''
    localStorage.clear()
    data = mapData()
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const route = path(input)
      if (route === '/map/places') return Response.json(data)
      if (route === `/places/${SOROCHYNTSI}`) return Response.json(sorochyntsi())
      if (route === '/media')
        return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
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

  async function visit() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/map', component: MapView },
        { path: '/places', component: { template: '<p>places</p>' } },
        { path: '/places/:id', component: { template: '<p>place page</p>' } },
      ],
    })
    await router.push('/map')
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  const pins = () =>
    [...document.body.querySelectorAll('.fam-map-pin')].map((pin) => ({
      name: pin.querySelector('.fam-map-pin__name')?.textContent,
      people: pin.querySelector('.fam-map-pin__dot')?.textContent,
    }))
  const photos = () => document.body.querySelectorAll('.fam-map-photo')
  const text = () => document.body.textContent ?? ''

  it('shows a pin per place with its people count, the totals and the places without coordinates', async () => {
    await visit()
    // The opening view is where most places are: Toronto, far away, waits for Fit.
    expect(pins()).toEqual(
      expect.arrayContaining([
        { name: 'Kyiv', people: '4' },
        { name: 'Velyki Sorochyntsi', people: '7' },
      ]),
    )
    expect(text()).toContain('3 places')
    // «Тільки нотатка і фільтр»: the note opens Places filtered to them.
    const note = [...document.body.querySelectorAll('a')].find((link) =>
      link.textContent?.includes('4 places have no coordinates'),
    )
    expect(note?.getAttribute('href')).toBe('/places?coordinates=without')
    // The credit is always on the map, with a way to report a mistake in it.
    const credit = document.body.querySelector('.leaflet-control-attribution')!
    expect(credit.textContent).toContain('© OpenStreetMap contributors')
    expect(
      credit.querySelector('a[href="https://www.openstreetmap.org/fixthemap"]')?.textContent,
    ).toBe('Report a map issue')
    expect(credit.querySelector('a[href="https://www.openstreetmap.org/copyright"]')).not.toBeNull()
  })

  // Audit 2 C-P3-2: a screen reader's «main» and heading jumps reach the map and its controls.
  it('is the page’s one main landmark, headed «Map», holding the map’s controls', async () => {
    await visit()
    const main = document.body.querySelectorAll('main, [role="main"]')
    expect(main).toHaveLength(1)
    const headings = [...document.body.querySelectorAll('h1')]
    expect(headings.map((h) => h.textContent?.trim())).toEqual(['Map'])
    expect(main[0]!.contains(headings[0]!)).toBe(true)
    expect(main[0]!.querySelector('[aria-label="Show photos on the map"]')).not.toBeNull()
  })

  // Audit 2 C-P3-4: an icon beside words that say the same is decoration, no unnamed image.
  it('reads its controls without unnamed images', async () => {
    localStorage.setItem('familyinator.map.photos', 'on')
    await visit()
    const unnamed = [...document.body.querySelectorAll('[role="img"], img:not([alt])')].filter(
      (el) => !el.closest('[aria-hidden="true"]') && !el.getAttribute('aria-label'),
    )
    expect(unnamed.map((el) => el.outerHTML.slice(0, 60))).toEqual([])
  })

  it('opens the place’s sheet from its pin, with «Open place»', async () => {
    await visit()
    const pin = [...document.body.querySelectorAll('.fam-map-pin')].find((el) =>
      el.textContent?.includes('Velyki Sorochyntsi'),
    )!
    pin.closest('.leaflet-marker-icon')!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    const dialog = document.body.querySelector('[role="dialog"]')!
    expect(dialog.textContent).toContain('Velyki Sorochyntsi')
    expect(dialog.textContent).toContain('Mykola Kovalenko')
    const open = [...dialog.querySelectorAll('a')].find(
      (a) => a.textContent?.trim() === 'Open place',
    )
    expect(open?.getAttribute('href')).toBe(`/places/${SOROCHYNTSI}`)
  })

  it('keeps the map live behind the place’s panel and closes the panel on a press on the map', async () => {
    await visit()
    const pin = [...document.body.querySelectorAll('.fam-map-pin')].find((el) =>
      el.textContent?.includes('Velyki Sorochyntsi'),
    )!
    pin.closest('.leaflet-marker-icon')!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    const panel = document.body.querySelector('[role="dialog"]')!
    expect(panel.textContent).toContain('Velyki Sorochyntsi')
    expect(panel.getAttribute('aria-modal')).not.toBe('true')
    document.body
      .querySelector('.leaflet-container')!
      .dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }))
    await flushPromises()
    await new Promise((done) => setTimeout(done, 20))
    await flushPromises()
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
  })

  it('keeps the photos layer off until it is switched on, and remembers it on the device', async () => {
    await visit()
    expect(photos()).toHaveLength(0)
    document.body.querySelector<HTMLElement>('[aria-label="Show photos on the map"]')!.click()
    await flushPromises()
    expect(photos().length).toBeGreaterThan(0)
    expect(text()).toContain('3 places · 2 photos')
    // A photo whose position is its own GPS carries the green dot.
    expect(document.body.querySelectorAll('.fam-map-photo.is-gps').length).toBeGreaterThan(0)

    wrapper!.unmount()
    wrapper = null
    await visit()
    expect(photos().length).toBeGreaterThan(0)
  })

  it('opens a photo’s place, and a photo without one in the viewer', async () => {
    localStorage.setItem('familyinator.map.photos', 'on')
    data = mapData({ places: [mapData().places[1]!] })
    await visit()
    const marker = (title: string) =>
      document.body.querySelector(`.leaflet-marker-icon[title="${title}"]`)!
    marker('At the church').dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    expect(document.body.querySelector('[role="dialog"]')?.textContent).toContain(
      'Velyki Sorochyntsi',
    )
    document.body.querySelector<HTMLElement>('[aria-label="Close the place"]')!.click()
    await flushPromises()

    marker('Somewhere on the road').dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    expect(requestsTo(mocks.fetcher, `/media/${PHOTO_GPS_ONLY}`)).toBeGreaterThan(0)
  })

  it('says when the map tiles do not load, and the places still work', async () => {
    await visit()
    expect(text()).not.toContain('Map tiles did not load')
    const tiles = [...document.body.querySelectorAll('img.leaflet-tile')]
    expect(tiles.length).toBeGreaterThan(0)
    for (const tile of tiles) tile.dispatchEvent(new Event('error'))
    await flushPromises()
    expect(text()).toContain('Map tiles did not load — offline or blocked; places still work.')
    expect(pins().length).toBeGreaterThan(0)
  })

  it('offers «Try again» when the map could not be loaded', async () => {
    failOnce(mocks.fetcher, '/map/places')
    await visit()
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/map/places')).toBe(2)
    expect(pins().length).toBeGreaterThan(0)
  })

  // Audit 2 C-P2-4: a photo with GPS far from Ukraine, and no place with coordinates.
  const winnipeg = {
    id: '01a1566f-0000-7000-8000-0000000000b3',
    title: 'By the river',
    thumbnail_url: '/api/media/01a1566f-0000-7000-8000-0000000000b3/thumbnail',
    latitude: 49.9,
    longitude: -97.1333,
    source: 'gps' as const,
    place_id: null,
  }
  const inView = (title: string) =>
    !!document.body.querySelector(`.leaflet-marker-icon[title="${title}"]`)
  const switchOn = () =>
    document.body
      .querySelector('[aria-label="Show photos on the map"]')
      ?.getAttribute('aria-checked') === 'true'

  it('opens on the photos, their layer on, when only photos have coordinates (Misaka 20484)', async () => {
    data = mapData({ places: [], photos: [winnipeg], without_coordinates: 3 })
    await visit()
    expect(switchOn()).toBe(true)
    expect(text()).toContain('0 places · 1 photo')
    expect(inView('By the river')).toBe(true)
  })

  it('keeps the photos layer off when the user turned it off, even with only photos', async () => {
    localStorage.setItem('familyinator.map.photos', 'off')
    data = mapData({ places: [], photos: [winnipeg], without_coordinates: 3 })
    await visit()
    expect(switchOn()).toBe(false)
    expect(photos()).toHaveLength(0)
  })

  // Misaka 20820: an icon, so square, as every icon button is.
  it('draws Fit as a square icon button', async () => {
    await visit()
    const fit = document.body.querySelector<HTMLButtonElement>('[aria-label^="Fit all"]')!
    expect(fit.tagName).toBe('BUTTON')
    expect(fit.querySelector('svg')).not.toBeNull()
    expect(fit.textContent?.trim()).toBe('')
    const style = document.createElement('style')
    style.textContent = kitCss
    document.head.append(style)
    try {
      // The page-level Fit control keeps its visible frame, including on touch.
      expect(getComputedStyle(fit).borderTopWidth).toBe('1px')
      expect(getComputedStyle(fit).borderTopColor).not.toMatch(
        /^(?:transparent|#0000|rgba\(0, 0, 0, 0\))$/,
      )
    } finally {
      style.remove()
    }
  })

  it('fits the photos too while they are shown', async () => {
    localStorage.setItem('familyinator.map.photos', 'on')
    data = mapData({ places: mapData().places.slice(0, 2), photos: [winnipeg] })
    await visit()
    // The opening view is where most points are: the two places in Ukraine.
    expect(inView('Kyiv')).toBe(true)
    expect(inView('By the river')).toBe(false)
    document.body.querySelector<HTMLElement>('[aria-label^="Fit all"]')!.click()
    await flushPromises()
    expect(inView('By the river')).toBe(true)
    expect(document.body.querySelectorAll('.fam-map-pin, .fam-map-cluster').length).toBeGreaterThan(
      0,
    )
  })

  it('leaves the photos layer off in an archive whose places have coordinates', async () => {
    await visit()
    expect(switchOn()).toBe(false)
    expect(photos()).toHaveLength(0)
  })

  it('says how places get on the map when none has coordinates', async () => {
    data = mapData({ places: [], photos: [], without_coordinates: 6 })
    await visit()
    expect(text()).toContain('No places on the map yet')
    expect(document.body.querySelector('.leaflet-container')).toBeNull()
  })
})
