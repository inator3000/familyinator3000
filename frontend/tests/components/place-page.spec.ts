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

import { ModalCard } from '@inator/ui-kit'
import { setTokensFromResponse } from '../../src/api/client'
import type { PlaceRecord } from '../../src/api/contracts'
import PlaceView from '../../src/views/places/PlaceView.vue'
import {
  MYKOLA_ID,
  MYRHOROD_UYEZD,
  POLTAVA,
  placeRows,
  SOROCHYNTSI,
  sorochyntsi,
} from '../support/placesUi'
import { path, requests } from '../support/sources'

let record: PlaceRecord
let deleteReply: () => Response | Promise<Response>
let mergeReply: () => Response | Promise<Response>

const sent = (method: string, route: string) =>
  requests(mocks.fetcher.mock.calls).filter(
    (request) => request.method === method && path(request.url) === route,
  )

// A button by its name: its text, or the aria-label of an icon-only one.
function buttons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) => (b.getAttribute('aria-label') ?? b.textContent?.replace(/\s+/g, ' ').trim()) === label,
  )
}

const modalText = () =>
  [...document.body.querySelectorAll('.n-modal-container, .n-modal')]
    .map((modal) => modal.textContent ?? '')
    .join(' ')

const unused = () =>
  sorochyntsi({ events: 0, people: 0, children: 0, child_places: [], people_here: [], sources: [] })

const poltava = () =>
  sorochyntsi({ id: POLTAVA, name: 'Poltava', full_name: 'Poltava, Poltava oblast' })

describe('Place page', () => {
  let wrapper: ReturnType<typeof mount> | null = null
  let router: ReturnType<typeof createRouter>

  beforeEach(() => {
    document.body.innerHTML = ''
    record = sorochyntsi()
    deleteReply = () => Response.json({ ok: true })
    mergeReply = () =>
      Response.json({
        ...poltava(),
        moved_names: 2,
        moved_events: 4,
        moved_sources: 1,
        moved_children: 1,
      })
    mocks.fetcher.mockReset()
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const route = path(input)
      const method = init?.method ?? 'GET'
      if (route === '/places')
        return Response.json({ items: placeRows, total: 3, has_more: false, next_cursor: null })
      if (route.endsWith('/merge')) return mergeReply()
      if (method === 'DELETE') return deleteReply()
      if (route === `/places/${POLTAVA}`) return Response.json(poltava())
      return Response.json(record)
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/places', component: { template: '<p>all places</p>' } },
        { path: '/places/:id', component: PlaceView },
        { path: '/person/:id', component: { template: '<p>person</p>' } },
        { path: '/sources/:id', component: { template: '<p>source</p>' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  async function visit() {
    await router.push(`/places/${SOROCHYNTSI}`)
    wrapper = mount(
      { template: '<router-view />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
  }

  const modal = (title: string) =>
    wrapper!.findAllComponents(ModalCard).find((card) => card.props('title').startsWith(title))!

  it('shows its names and jurisdictions over time and where it lies today', async () => {
    await visit()
    const text = document.body.textContent ?? ''
    expect(text).toContain('Myrhorod raion, Poltava oblast')
    expect(text).toContain('49.98° N, 33.62° E')
    expect(text).toContain('until 1919')
    expect(text).toContain('from 1919')
    expect(text).toContain('In Myrhorod uyezd until 1923 → Myrhorod raion')
    const uyezd = document.body.querySelector(`a[href="/places/${MYRHOROD_UYEZD}"]`)
    expect(uyezd?.textContent).toBe('Myrhorod uyezd, Poltava gubernia')
  })

  it('groups the events here by person with the place then and now', async () => {
    await visit()
    const mykola = [...document.body.querySelectorAll('section')].find((section) =>
      section.querySelector('h2')?.textContent?.includes('Mykola Kovalenko'),
    )!
    expect(mykola.querySelector('a')?.getAttribute('href')).toBe(`/person/${MYKOLA_ID}`)
    expect(mykola.textContent).toContain('14 May 1921')
    expect(mykola.textContent).toContain('Velyki Sorochyntsi, Myrhorod raion, Poltava gubernia')
    expect(mykola.textContent).toContain('now: … Poltava oblast')
    expect(document.body.textContent).toContain('Born here')
  })

  it("links each event here to the event's page", async () => {
    await visit()
    const birth = [...document.body.querySelectorAll('.place-event a')].find(
      (link) => link.textContent?.trim() === 'Birth',
    )
    expect(birth?.getAttribute('href')).toBe('/events/01a1566f-0000-7000-8000-0000000000e1')
  })

  // The header card's buttons: the icon-only ones carry no text, only their name.
  const headerButtons = () =>
    [...document.body.querySelectorAll('.place-head button')].map((b) => ({
      name: b.getAttribute('aria-label'),
      text: b.textContent?.trim(),
    }))

  it('puts Edit, Merge and Delete at the top of the header as named icon buttons on a desktop', async () => {
    record = unused()
    await visit()
    expect(headerButtons()).toEqual([
      { name: 'Edit', text: '' },
      { name: 'Merge into another place', text: '' },
      { name: 'Delete', text: '' },
    ])
    buttons('Merge into another place')[0]!.click()
    await flushPromises()
    expect(modal('Merge').props('show')).toBe(true)
  })

  it('gathers the actions into "..." on a phone, where each still opens its dialog', async () => {
    const happy = (window as unknown as { happyDOM: { setViewport: (size: object) => void } })
      .happyDOM
    happy.setViewport({ width: 390, height: 844 })
    try {
      record = unused()
      await visit()
      expect(headerButtons()).toEqual([{ name: 'Place actions', text: '' }])
      const menu = () => buttons('Place actions')[0]!

      menu().click()
      await flushPromises()
      buttons('Merge into another place')[0]!.click()
      await flushPromises()
      expect(modal('Merge').props('show')).toBe(true)
      buttons('Cancel').at(-1)!.click()
      await flushPromises()

      menu().click()
      await flushPromises()
      buttons('Delete')[0]!.click()
      await flushPromises()
      expect(modal('Delete').props('show')).toBe(true)
      expect(modalText()).toContain('Velyki Sorochyntsi goes with its 2 names and 2 jurisdictions.')
    } finally {
      happy.setViewport({ width: 1024, height: 768 })
    }
  })

  it('offers delete only when nothing uses the place', async () => {
    await visit()
    expect(buttons('Delete')).toHaveLength(0)
  })

  it('deletes an unused place and goes to the list', async () => {
    record = unused()
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()
    expect(modalText()).toContain('Velyki Sorochyntsi goes with its 2 names and 2 jurisdictions.')

    buttons('Delete').at(-1)!.click()
    await flushPromises()
    expect(sent('DELETE', `/places/${SOROCHYNTSI}`)).toHaveLength(1)
    expect(router.currentRoute.value.path).toBe('/places')
  })

  it('names what uses it when the server refuses the delete, and offers the merge', async () => {
    record = unused()
    deleteReply = () =>
      Response.json(
        {
          detail: {
            code: 'place.in_use',
            message: 'Events, sources or other places use this place',
            params: { events: '2', sources: '1', children: '0' },
          },
        },
        { status: 409 },
      )
    await visit()
    buttons('Delete')[0]!.click()
    await flushPromises()
    buttons('Delete').at(-1)!.click()
    await flushPromises()

    expect(modal('Delete').props('show')).toBe(true)
    expect(modalText()).toContain(
      'Velyki Sorochyntsi is in use: 2 events and 1 source. Merge it into another place instead.',
    )
    expect(router.currentRoute.value.path).toBe(`/places/${SOROCHYNTSI}`)
    buttons('Merge into another place').at(-1)!.click()
    await flushPromises()
    expect(modal('Delete').props('show')).toBe(false)
    expect(modal('Merge').props('show')).toBe(true)
  })

  it('merges into a picked place (never itself), naming what moves, once', async () => {
    let answer: (response: Response) => void = () => {}
    mergeReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await visit()
    buttons('Merge into another place')[0]!.click()
    await flushPromises()

    const offered = [
      ...document.body.querySelectorAll('.n-modal [aria-label$=", Settlement"]'),
    ].map((item) => item.getAttribute('aria-label'))
    expect(offered).toContain('Poltava, Poltava oblast, Settlement')
    expect(offered.some((label) => label?.startsWith('Velyki Sorochyntsi'))).toBe(false)

    document.body
      .querySelector<HTMLElement>('.n-modal [aria-label="Poltava, Poltava oblast, Settlement"]')!
      .click()
    await flushPromises()
    expect(modalText()).toContain(
      '2 names, 4 events, 1 source and 1 place inside move to Poltava; this place is deleted.',
    )

    buttons('Merge').at(-1)!.click()
    buttons('Merge').at(-1)!.click()
    await flushPromises()
    expect(buttons('Cancel').at(-1)!.disabled).toBe(true)
    answer(
      Response.json({
        ...poltava(),
        moved_names: 2,
        moved_events: 4,
        moved_sources: 1,
        moved_children: 1,
      }),
    )
    await flushPromises()

    const merges = sent('POST', `/places/${SOROCHYNTSI}/merge`)
    expect(merges).toHaveLength(1)
    expect(await merges[0]!.json()).toEqual({ into: POLTAVA })
    expect(router.currentRoute.value.path).toBe(`/places/${POLTAVA}`)
  })

  it('shows a refused merge on the picked place', async () => {
    mergeReply = () =>
      Response.json(
        {
          detail: {
            code: 'place.cycle',
            message: 'A place cannot lie inside itself',
            params: { path: 'into' },
          },
        },
        { status: 422 },
      )
    await visit()
    buttons('Merge into another place')[0]!.click()
    await flushPromises()
    document.body
      .querySelector<HTMLElement>('.n-modal [aria-label="Poltava, Poltava oblast, Settlement"]')!
      .click()
    await flushPromises()
    buttons('Merge').at(-1)!.click()
    await flushPromises()

    const field = [...document.body.querySelectorAll('.n-modal fieldset')].find((item) =>
      item.textContent?.includes('The place that stays'),
    )
    expect(field?.textContent).toContain('A place cannot lie inside itself')
    expect(modal('Merge').props('show')).toBe(true)
    expect(router.currentRoute.value.path).toBe(`/places/${SOROCHYNTSI}`)
  })
})
