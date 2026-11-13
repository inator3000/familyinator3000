import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { defineComponent, h, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { PlaceAt, PlaceRef } from '../../src/api/contracts'
import PlacePicker from '../../src/components/PlacePicker.vue'
import { placeRefOf } from '../../src/lib/places'
import { buttonNamed, control, typeInto } from '../support/citations'
import {
  debounce,
  deferred,
  groupNamed,
  LUBNY,
  NEW_PLACE_ID,
  POLTAVA_OBLAST,
  POLTAVA_OBLAST_ID,
  placePage,
  requestOf,
  SOROCHYNTSI,
  sorochyntsiAt,
} from '../support/placePickerFixtures'

const SEARCH = 'Search place'
let searchReply: (q: string) => Response | Promise<Response>
let createReply: () => Response | Promise<Response>
let wrapper: ReturnType<typeof mount> | null = null
const picked = ref<PlaceRef | null>(null)

function mountPicker(initial: PlaceRef | null = null, at: PlaceAt | null = null) {
  picked.value = initial
  const Host = defineComponent({
    setup: () => () =>
      h(PlacePicker, {
        modelValue: picked.value,
        at,
        'onUpdate:modelValue': (value: PlaceRef | null) => (picked.value = value),
      }),
  })
  wrapper = mount(Host, { attachTo: document.body })
}

const sent = (method: string) =>
  mocks.fetcher.mock.calls
    .map(([input, init]) => requestOf(input, init))
    .filter((request) => request.method === method)
const rows = () =>
  [...document.body.querySelectorAll('.fam-place-pick__results button')].map((row) =>
    [...row.querySelectorAll('.fam-row-title, .fam-row-sub')]
      .map((line) => line.textContent?.trim())
      .join(' | '),
  )

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  searchReply = () => placePage([])
  createReply = () => Response.json({ ...LUBNY, id: NEW_PLACE_ID }, { status: 201 })
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const request = requestOf(input, init)
    const url = new URL(request.url)
    if (url.pathname === '/api/places' && request.method === 'GET')
      return searchReply(url.searchParams.get('q') ?? '')
    if (url.pathname === '/api/places' && request.method === 'POST') return createReply()
    return Response.json({ detail: 'not here' }, { status: 404 })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

describe('place picker', () => {
  it('lists places by today’s name with where they lie and their other names', async () => {
    searchReply = () => placePage([SOROCHYNTSI])
    mountPicker()
    await typeInto(SEARCH, 'Sorochintsy')
    await debounce()

    expect(sent('GET').map((request) => new URL(request.url).searchParams.get('q'))).toEqual([
      'Sorochintsy',
    ])
    expect(rows()).toEqual([
      'Velyki Sorochyntsi | Myrhorod raion, Poltava oblast | also Sorochintsy, Великі Сорочинці',
    ])
    const resultType = document.querySelector('.fam-place-pick__results [aria-label="Settlement"]')!
    expect.soft(resultType.closest('[aria-hidden="true"]')).toBeNull()
    document.body.querySelector<HTMLButtonElement>('.fam-place-pick__results button')!.click()
    await flushPromises()
    expect(picked.value).toEqual({
      id: SOROCHYNTSI.id,
      type: 'settlement',
      name: 'Velyki Sorochyntsi',
      full_name: 'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
    })

    const pickedType = document.querySelector('.fam-place-pick__picked [aria-label="Settlement"]')!
    expect.soft(pickedType.closest('[aria-hidden="true"]')).toBeNull()

    buttonNamed('Clear', groupNamed('Place')).click()
    await flushPromises()
    expect(picked.value).toBeNull()
  })

  it('never lets a late answer for an older query replace the newer one', async () => {
    const older = deferred<Response>()
    searchReply = (q) => (q === 'Soro' ? older.promise : placePage([LUBNY]))
    mountPicker()
    await typeInto(SEARCH, 'Soro')
    await debounce()
    await typeInto(SEARCH, 'Lubny')
    await debounce()
    expect(rows()).toEqual(['Lubny | Lubny raion, Poltava oblast'])

    older.resolve(placePage([SOROCHYNTSI]))
    await flushPromises()
    expect(rows()).toEqual(['Lubny | Lubny raion, Poltava oblast'])
  })

  describe('a new place inline', () => {
    async function startNew(query: string) {
      mountPicker()
      await typeInto(SEARCH, query)
      await debounce()
      buttonNamed('New place').click()
      await flushPromises()
    }

    it('adds it once, inside the place picked for it, and picks it', async () => {
      const reply = deferred<Response>()
      createReply = () => reply.promise
      searchReply = () => placePage([POLTAVA_OBLAST])
      await startNew('Lubny')
      expect(control('New place name').value).toBe('Lubny')
      await typeInto('Search inside which place', 'Poltava')
      await debounce()
      document.body.querySelector<HTMLButtonElement>('.fam-place-pick__results button')!.click()
      await flushPromises()

      buttonNamed('Add place').click()
      buttonNamed('Add place').click()
      control('New place name').dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }),
      )
      await flushPromises()
      expect(sent('POST')).toHaveLength(1)
      expect(await sent('POST')[0]!.json()).toEqual({
        type: 'settlement',
        names: [{ name: 'Lubny' }],
        parents: [{ parent_id: POLTAVA_OBLAST_ID }],
      })

      reply.resolve(Response.json({ ...LUBNY, id: NEW_PLACE_ID }, { status: 201 }))
      await flushPromises()
      expect(picked.value).toEqual({
        id: NEW_PLACE_ID,
        type: 'settlement',
        name: 'Lubny',
        full_name: 'Lubny, Lubny raion, Poltava oblast',
      })
      expect(document.body.querySelector('[aria-label="New place name"]')).toBeNull()
    })

    it('puts a 422 on the field it names and picks nothing', async () => {
      createReply = () =>
        Response.json(
          {
            detail: [
              {
                loc: ['body', 'names', 0, 'name'],
                msg: 'String should have at most 300 characters',
              },
            ],
          },
          { status: 422 },
        )
      await startNew('Lubny')
      buttonNamed('Add place').click()
      await flushPromises()

      const name = control('New place name').closest('.ik-field')!
      expect(name.textContent).toContain('String should have at most 300 characters')
      expect(groupNamed('Inside which place').textContent).not.toContain('String should')
      expect(picked.value).toBeNull()
    })

    it('puts a gone parent on "inside which place"', async () => {
      createReply = () =>
        Response.json(
          {
            detail: {
              code: 'place.not_found',
              message: 'Place not found',
              params: { path: 'parents[0].parent_id' },
            },
          },
          { status: 404 },
        )
      searchReply = () => placePage([POLTAVA_OBLAST])
      await startNew('Lubny')
      await typeInto('Search inside which place', 'Poltava')
      await debounce()
      document.body.querySelector<HTMLButtonElement>('.fam-place-pick__results button')!.click()
      await flushPromises()
      buttonNamed('Add place').click()
      await flushPromises()

      expect(groupNamed('Inside which place').textContent).toContain(
        'That place is no longer in the archive',
      )
      expect(picked.value).toBeNull()
    })
  })

  describe('"then: …"', () => {
    const thenLine = () =>
      [...document.body.querySelectorAll('.fam-place-pick__picked .fam-row-sub')]
        .map((line) => line.textContent?.trim())
        .find((line) => line?.startsWith('then:'))

    it('shows the record’s reading when it differs from today’s', () => {
      const at = sorochyntsiAt()
      mountPicker(placeRefOf(at), at)
      expect(thenLine()).toBe('then: Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia')
    })

    it('leaves it out when the names are the same, or another place is picked', () => {
      const same = sorochyntsiAt({ name_then: sorochyntsiAt().name_now })
      mountPicker(placeRefOf(same), same)
      expect(thenLine()).toBeUndefined()
      wrapper!.unmount()

      mountPicker({ ...LUBNY }, sorochyntsiAt())
      expect(thenLine()).toBeUndefined()
    })
  })
})
