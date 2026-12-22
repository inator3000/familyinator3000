import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  globalThis.URL.createObjectURL = () => 'blob:picture'
  globalThis.URL.revokeObjectURL = () => {}
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { Person } from '../../src/api/contracts'
import PersonEvents from '../../src/components/PersonEvents.vue'
import { signInAs } from '../support/signIn'

const MYKOLA = '01a1556d-2276-7528-824d-ed9b3df1de3e'
const FAMILY = '01a1556d-0000-7000-8000-00000000000a'
const BIRTH_1921 = '01a1556d-0000-7000-8000-0000000000b1'
const BIRTH_1923 = '01a1556d-0000-7000-8000-0000000000b2'
const MARRIAGE_A = '01a1556d-0000-7000-8000-0000000000c1'
const MARRIAGE_B = '01a1556d-0000-7000-8000-0000000000c2'
const BAPTISM = '01a1556d-0000-7000-8000-0000000000d1'
const WEDDING = '01a1556d-0000-7000-8000-00000000aa01'
const RING = '01a1556d-0000-7000-8000-00000000aa02'
const LICENCE = '01a1556d-0000-7000-8000-00000000aa03'

const picture = (id: string, title: string) => ({
  id,
  kind: 'photo',
  title,
  date: null,
  place: null,
  content_type: 'image/jpeg',
  width: 2400,
  height: 1600,
  thumbnail_url: `/api/media/${id}/thumbnail`,
  preview_url: `/api/media/${id}/preview`,
  file_url: `/api/media/${id}/file`,
  link_id: `link-${id}`,
  position: 0,
  region: null,
})

const event = (
  id: string,
  type: string,
  year: number,
  preferred: boolean,
  family: { id: string; partner_id: string; partner_name: string } | null = null,
  media: unknown[] = [],
) => ({
  id,
  type,
  custom_type: null,
  label: type === 'birth' ? 'Birth' : 'Marriage',
  date: {
    qualifier: 'exact',
    calendar: 'gregorian',
    start: { year, month: null, day: null },
    end: null,
    phrase: null,
    display: String(year),
    gedcom: String(year),
    earliest: `${year}-01-01`,
    latest: `${year}-12-31`,
    sort_key: year,
  },
  place_text: null,
  description: null,
  note: type === 'birth' && year === 1923 ? 'Military card' : null,
  participants: [],
  created_at: '2026-10-19T00:00:00Z',
  updated_at: '2026-10-19T00:00:00Z',
  role: 'principal',
  preferred,
  family,
  // Every record here is one of two competing ones.
  proof: 'conflicting',
  citations: [],
  media,
})

const hanna = { id: FAMILY, partner_id: 'h', partner_name: 'Hanna Shevchuk' }
const person = {
  id: MYKOLA,
  display_name: 'Mykola Kovalenko',
  conflicts: ['birth'],
  events: [
    event(BIRTH_1921, 'birth', 1921, true, null, [picture(RING, 'Birth record')]),
    event(BIRTH_1923, 'birth', 1923, false),
    event(MARRIAGE_A, 'marriage', 1947, true, hanna, [
      picture(WEDDING, 'Wedding, Lubny, 1947'),
      picture(RING, 'The rings'),
      picture(LICENCE, 'Marriage record'),
    ]),
    event(MARRIAGE_B, 'marriage', 1948, false, hanna),
  ],
  relatives: { parents: [], step_parents: [], siblings: [], families: [] },
} as unknown as Person

function sent(): Request[] {
  return mocks.fetcher.mock.calls
    .map(
      ([input, init]) => new Request(new URL(String(input), 'https://family.example.test'), init),
    )
    .filter((request) => request.method === 'POST')
}

function buttons(label: string): HTMLButtonElement[] {
  return [...document.body.querySelectorAll('button')].filter(
    (b) => b.textContent?.trim() === label,
  )
}

describe('Person timeline', () => {
  let wrapper: ReturnType<typeof mount<typeof PersonEvents>> | null = null
  let answer: (response: Response) => void = () => {}
  const refresh = vi.fn(async () => {})

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    refresh.mockClear()
    mocks.fetcher.mockImplementation(() => new Promise<Response>((resolve) => (answer = resolve)))
    setActivePinia(createPinia())
    signInAs('owner')
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:any(.*)*', component: { template: '<p />' } }],
    })
    wrapper = mount(PersonEvents, {
      attachTo: document.body,
      props: { person, refresh },
      global: { plugins: [router] },
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  it('shows competing birth records together with one way to switch', () => {
    const text = document.body.textContent ?? ''
    expect(text).toContain('Preferred of 2 records')
    expect(text).toContain('1923 · Military card')
    expect(buttons('Make preferred')).toHaveLength(2)
  })

  it('makes a record preferred once, then reloads the person', async () => {
    const [birth] = buttons('Make preferred')
    birth!.click()
    birth!.click()
    await flushPromises()
    expect(refresh).not.toHaveBeenCalled()
    answer(Response.json({}))
    await flushPromises()

    const requests = sent()
    expect(requests).toHaveLength(1)
    expect(new URL(requests[0]!.url).pathname).toBe(`/api/events/${BIRTH_1923}/preferred`)
    expect(await requests[0]!.json()).toEqual({ person_id: MYKOLA })
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it('names the family when a family record becomes preferred', async () => {
    buttons('Make preferred')[1]!.click()
    await flushPromises()
    answer(Response.json({}))
    await flushPromises()

    const [request] = sent()
    expect(new URL(request!.url).pathname).toBe(`/api/events/${MARRIAGE_B}/preferred`)
    expect(await request!.json()).toEqual({ family_id: FAMILY })
  })

  const rows = () => [...document.body.querySelectorAll<HTMLElement>('.timeline__item')]
  const row = (title: string) =>
    rows().find((item) => item.querySelector('.timeline__type')?.textContent?.trim() === title)!

  it("links each event's title to its page", () => {
    const titles = rows().map((item) => item.querySelector('a.timeline__type'))
    expect(titles.map((link) => link?.getAttribute('href'))).toEqual([
      `/events/${BIRTH_1921}`,
      `/events/${MARRIAGE_A}`,
    ])
  })

  it('links the person the event is with to their page', () => {
    const people = row('Marriage').querySelector('.timeline__people')!
    expect(people.textContent?.replace(/\s+/g, ' ').trim()).toBe('with Hanna Shevchuk')
    const link = people.querySelector('a')
    expect([link?.textContent?.trim(), link?.getAttribute('href')]).toEqual([
      'Hanna Shevchuk',
      '/people/h',
    ])
  })

  it('links the other participants by role, and leaves one without a person as text', async () => {
    const participant = (person_id: string | null, display_name: string, role: string) => ({
      person_id,
      display_name,
      role,
    })
    const baptism = {
      ...event(BAPTISM, 'baptism', 1921, true),
      label: 'Baptism',
      proof: 'unconfirmed',
      participants: [
        participant(MYKOLA, 'Mykola Kovalenko', 'principal'),
        participant('olena', 'Olena Bondar', 'godparent'),
        participant(null, 'Ivan Hrytsenko', 'witness'),
      ],
    }
    await wrapper!.setProps({
      person: { ...person, events: [...person.events, baptism] } as Person,
    })
    const people = row('Baptism').querySelector('.timeline__people')!
    expect(people.textContent?.replace(/\s+/g, ' ').trim()).toBe(
      'godparent Olena Bondar · witness Ivan Hrytsenko',
    )
    expect(
      [...people.querySelectorAll('a')].map((link) => [
        link.textContent?.trim(),
        link.getAttribute('href'),
      ]),
    ).toEqual([['Olena Bondar', '/people/olena']])
  })

  it('shows one thumbnail for an event with photos, counting the rest', () => {
    const marriage = row('Marriage')
    expect(marriage.querySelectorAll('.timeline__thumb button')).toHaveLength(1)
    expect(marriage.querySelector('.timeline__thumb')?.textContent?.trim()).toBe('+2')
    const birth = row('Birth')
    expect(birth.querySelectorAll('.timeline__thumb button')).toHaveLength(1)
    expect(birth.querySelector('.timeline__thumb')?.textContent?.trim()).toBe('')
  })

  it('shows no thumbnail for an event without photos', async () => {
    await wrapper!.setProps({
      person: { ...person, events: [event(BIRTH_1923, 'birth', 1923, true)] } as Person,
    })
    expect(rows()).toHaveLength(1)
    expect(document.body.querySelector('.timeline__thumb')).toBeNull()
  })

  it("opens the viewer on the event's first photo and steps through its photos", async () => {
    const opened: string[] = []
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const at = new URL(String(input), 'https://family.example.test').pathname
      const found = /^\/api\/media\/([^/]+)$/.exec(at)
      if (!found) return new Response(new Blob(['x']))
      opened.push(found[1]!)
      const item = person.events[2]!.media.find((media) => media.id === found[1])!
      return Response.json({
        ...item,
        links: [],
        created_at: '2026-10-19T00:00:00Z',
        description: null,
        file_name: 'x.jpg',
        size_bytes: 1,
        uploaded_by: null,
        portraits: [],
        updated_at: '2026-10-19T00:00:00Z',
      })
    })
    row('Marriage').querySelector<HTMLButtonElement>('.timeline__thumb button')!.click()
    await flushPromises()

    expect(opened[0]).toBe(WEDDING)
    expect(document.body.textContent).toContain('Wedding, Lubny, 1947')
    document.body
      .querySelector('dialog[open]')!
      .dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    await flushPromises()
    // The next one was loaded ahead, once.
    expect(opened.filter((id) => id === RING)).toEqual([RING])
    expect(document.body.textContent).toContain('The rings')
  })
})

describe('Person timeline order', () => {
  // «abt. 1997 · Baptism» stood above «12 Dec 1997 · Birth». The server
  // orders a person's events in a life's frame; the page keeps that order.
  it("keeps the server's order instead of re-sorting by day", () => {
    const dated = (id: string, type: string, label: string, sortKey: number, display: string) => ({
      ...event(id, type, 1997, true),
      label,
      proof: 'unconfirmed',
      date: { ...event(id, type, 1997, true).date, display, sort_key: sortKey },
    })
    const record = {
      ...person,
      conflicts: [],
      events: [
        dated(BIRTH_1921, 'birth', 'Birth', 7292350, '12 Dec 1997'),
        dated(BAPTISM, 'baptism', 'Baptism', 7289380, 'abt. 1997'),
      ],
    } as unknown as Person
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:any(.*)*', component: { template: '<p />' } }],
    })
    const mounted = mount(PersonEvents, {
      props: { person: record, refresh: vi.fn(async () => {}) },
      global: { plugins: [createPinia(), router] },
    })
    const titles = mounted.findAll('.timeline__type').map((title) => title.text())
    mounted.unmount()
    expect(titles).toEqual(['Birth', 'Baptism'])
  })
})
