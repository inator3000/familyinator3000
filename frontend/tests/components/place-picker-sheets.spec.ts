import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The family editor inside says what it did in a message (the app's provider).
vi.mock('naive-ui', async (original) => ({
  ...(await original<typeof import('naive-ui')>()),
  useMessage: () => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }),
}))

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { Person, PersonEvent } from '../../src/api/contracts'
import AddPersonDrawer from '../../src/components/AddPersonDrawer.vue'
import EventDrawer from '../../src/components/EventDrawer.vue'
import PersonView from '../../src/views/people/PersonView.vue'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import { buttonNamed, typeInto } from '../support/citations'
import {
  debounce,
  groupNamed,
  LUBNY,
  LUBNY_ID,
  placePage,
  POLTAVA_OBLAST,
  requestOf,
  SOROCHYNTSI,
  sorochyntsiAt,
} from '../support/placePickerFixtures'
import { dateOf, personEvent, personRecord, summary } from '../support/proofFixtures'

let wrapper: ReturnType<typeof mount> | null = null
let record: Person
let saveReply: () => Response

const sent = (method: string, path: string) =>
  mocks.fetcher.mock.calls
    .map(([input, init]) => requestOf(input, init))
    .filter((request) => request.method === method && new URL(request.url).pathname === path)

beforeEach(() => {
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  saveReply = () => Response.json({}, { status: 200 })
  mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
    const request = requestOf(input, init)
    const { pathname } = new URL(request.url)
    if (pathname === '/api/places') return placePage([LUBNY])
    if (pathname === '/api/tree') return Response.json({ ...mykolaTree, focus_id: record.id })
    if (pathname === '/api/me/home-person') return Response.json({ person: null })
    if (request.method === 'GET' && pathname === `/api/people/${record?.id}`)
      return Response.json(record)
    if (request.method === 'GET' && pathname === '/api/people')
      return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
    if (request.method !== 'GET') return saveReply()
    return Response.json({ detail: 'not here' }, { status: 404 })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function pickLubny(search = 'Search place') {
  await typeInto(search, 'Lubny')
  await debounce()
  document.body.querySelector<HTMLButtonElement>('.fam-place-pick__results button')!.click()
  await flushPromises()
}

describe('event sheet place', () => {
  const residence = personEvent({
    type: 'residence',
    date: dateOf(1921),
    place: sorochyntsiAt(),
    place_text: 's. Sorochintsy',
    participants: [
      {
        person_id: personRecord().id,
        family_id: null,
        role: 'principal',
        position: 0,
        display_name: 'Mykola Petrovych Kovalenko',
        preferred: true,
      },
    ],
  })
  const PATH = `/api/events/${residence.id}`

  async function open(request: { type?: 'residence'; eventId?: string }) {
    record = personRecord({ events: [residence] })
    saveReply = () => Response.json(residence)
    // A second opening reuses the sheet, as the person page does.
    const sheet = (wrapper ??= mount(EventDrawer, {
      attachTo: document.body,
      props: { person: record },
    })) as ReturnType<typeof mount<typeof EventDrawer>>
    sheet.vm.open(request)
    await flushPromises()
  }
  const save = async () => {
    buttonNamed('Save event').click()
    await flushPromises()
  }

  it('sends the picked place of a new event, with the wording apart', async () => {
    await open({ type: 'residence' })
    await pickLubny()
    await typeInto('Place as written in the record', 'm. Lubny')
    await save()

    expect(await sent('POST', '/api/events')[0]!.json()).toMatchObject({
      place_id: LUBNY_ID,
      place_text: 'm. Lubny',
    })
  })

  it('leaves place_id out of an edit that kept the place', async () => {
    await open({ eventId: residence.id })
    expect(groupNamed('Place').textContent).toContain(
      'then: Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
    )
    await typeInto('Place as written in the record', 's. Sorochintsy, Myrgorod uyezd')
    await save()

    const body = await sent('PATCH', PATH)[0]!.json()
    expect(body).toMatchObject({ place_text: 's. Sorochintsy, Myrgorod uyezd' })
    expect(body).not.toHaveProperty('place_id')
  })

  it('clears the place with null and changes it with the new id', async () => {
    await open({ eventId: residence.id })
    buttonNamed('Clear', groupNamed('Place')).click()
    await flushPromises()
    await save()
    expect(await sent('PATCH', PATH)[0]!.json()).toMatchObject({ place_id: null })

    await open({ eventId: residence.id })
    buttonNamed('Change', groupNamed('Place')).click()
    await flushPromises()
    await pickLubny()
    await save()
    expect(await sent('PATCH', PATH)[1]!.json()).toMatchObject({ place_id: LUBNY_ID })
  })

  it('puts a place that is gone on the picker', async () => {
    await open({ type: 'residence' })
    await pickLubny()
    saveReply = () =>
      Response.json(
        {
          detail: {
            code: 'place.not_found',
            message: 'Place not found',
            params: { path: 'place_id' },
          },
        },
        { status: 404 },
      )
    await save()

    expect(groupNamed('Place').textContent).toContain('That place is no longer in the archive')
    expect(document.body.querySelector('.inator-inline-notice')).toBeNull()
  })
})

describe('quick add', () => {
  it('sends the birth place picked as birth.place_id', async () => {
    record = personRecord()
    saveReply = () => Response.json(summary(), { status: 201 })
    wrapper = mount(AddPersonDrawer, {
      attachTo: document.body,
      props: { target: { anchor: null, relation: null }, show: false },
    })
    await wrapper.setProps({ show: true })
    await flushPromises()
    await typeInto('e.g. Mykola', 'Mykola')
    await typeInto('Born', '1921')
    await pickLubny('Search birth place')
    buttonNamed('Save').click()
    await flushPromises()

    const body = await sent('POST', '/api/people')[0]!.json()
    expect(body.birth).toEqual({ date: { text: '1921' }, place_id: LUBNY_ID })
    expect(body.death).toBeNull()
  })
})

describe('places on the person page', () => {
  async function openPage(person: Person) {
    record = person
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/people/:id', component: PersonView },
        { path: '/:p(.*)*', component: { template: '<div />' } },
      ],
    })
    await router.push(`/people/${person.id}`)
    wrapper = mount({ template: '<router-view />' }, { global: { plugins: [router] } })
    await flushPromises()
  }
  const placesLine = () => wrapper!.element.querySelector('.person-head__places')

  it('lists the person’s places in order, in full by today’s names, each linked to its page', async () => {
    const places = [SOROCHYNTSI, LUBNY, POLTAVA_OBLAST].map(({ id, type, name, full_name }) => ({
      id,
      type,
      name,
      full_name,
    }))
    await openPage(personRecord({ places }))

    const links = [...placesLine()!.querySelectorAll('a')]
    expect(links.map((link) => link.textContent)).toEqual([
      'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
      'Lubny, Lubny raion, Poltava oblast',
      'Poltava oblast',
    ])
    expect(links.map((link) => link.getAttribute('href'))).toEqual(
      places.map((place) => `/places/${place.id}`),
    )
    expect(placesLine()!.querySelectorAll('[aria-hidden="true"]')).toHaveLength(2)
  })

  it('hides the line when no event has a place', async () => {
    await openPage(personRecord({ places: [] }))
    expect(placesLine()).toBeNull()
  })

  it('names the birthplace in the header with every place it lay in then', async () => {
    const birth = { event_id: 'e', date: dateOf(1921, '14 May 1921'), place: sorochyntsiAt() }
    await openPage(personRecord({ birth: { ...birth, place_text: null } }))

    const life = wrapper!.element.querySelector('.person-head__life')!
    expect(life.textContent!.replace(/\s+/g, ' ').trim()).toBe(
      'b. 14 May 1921, Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
    )
  })

  it('shows "now: …" under an event’s place only when today’s name differs', async () => {
    const renamed = personEvent({ type: 'birth', date: dateOf(1921), place: sorochyntsiAt() })
    const same = personEvent({
      type: 'residence',
      date: dateOf(1950),
      place: sorochyntsiAt({ name_then: sorochyntsiAt().name_now }),
    })
    await openPage(personRecord({ events: [renamed, same] as PersonEvent[] }))

    const lines = [...wrapper!.element.querySelectorAll('.timeline__place')]
    expect(lines.map((line) => line.querySelector('a')?.textContent)).toEqual([
      'Velyki Sorochyntsi, Myrhorod uyezd, Poltava gubernia',
      'Velyki Sorochyntsi, Myrhorod raion, Poltava oblast',
    ])
    expect(lines[0]!.querySelector('a')!.getAttribute('href')).toBe(`/places/${SOROCHYNTSI.id}`)
    expect(lines.map((line) => line.querySelector('.fam-place-lines__now')?.textContent)).toEqual([
      'now: … Myrhorod raion, Poltava oblast',
      undefined,
    ])
  })
})
