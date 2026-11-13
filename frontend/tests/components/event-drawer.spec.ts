import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  globalThis.URL.createObjectURL = (blob) => `blob:${(blob as Blob).type}`
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import type { Person } from '../../src/api/contracts'
import { Modal as ModalCard } from '@inator/ui-kit/v2'
import EventDrawer from '../../src/components/EventDrawer.vue'
import {
  buttonNamed,
  citationOut,
  control,
  S1,
  S1_ID,
  S4,
  S4_ID,
  settle,
  sourcePage,
  summaryOf,
  typeInto,
} from '../support/citations'
import { pressOutside } from '../support/modal'

const MYKOLA = '01a1556d-2276-7528-824d-ed9b3df1de3e'
const HANNA = '01a1556d-0000-7000-8000-0000000000a1'
const LIUDMYLA = '01a1556d-0000-7000-8000-0000000000a2'
const HANNA_FAMILY = '01a1556d-0000-7000-8000-00000000000a'
const OTHER_FAMILY = '01a1556d-0000-7000-8000-00000000000b'
const RESIDENCE = '01a1556d-0000-7000-8000-0000000000e1'

const summary = (id: string, given: string, surname: string) => ({
  id,
  display_name: `${given} ${surname}`,
  given,
  patronymic: null,
  surname,
  birth_surname: surname,
  other_names: [],
  sex: 'female',
  living: false,
  lifespan: '1926–2009',
  birth: null,
  death: null,
  approx: false,
  conflict: false,
  conflicts: [],
  occupation: null,
  age: null,
  age_at_death: null,
  updated_at: '2026-10-19T00:00:00Z',
})
const family = (id: string, partner: ReturnType<typeof summary>) => ({
  family_id: id,
  kind: 'married',
  partner,
  marriage: null,
  divorce: null,
  ended: false,
  children: [],
})
const residence = {
  id: RESIDENCE,
  type: 'residence',
  custom_type: null,
  label: 'Residence',
  date: {
    qualifier: 'about',
    calendar: 'gregorian',
    start: { year: 1946, month: null, day: null },
    end: null,
    phrase: null,
    display: 'abt. 1946',
    gedcom: 'ABT 1946',
    earliest: '1941-01-01',
    latest: '1951-12-31',
    sort_key: 1,
  },
  place_text: 'Lubny',
  description: null,
  note: null,
  media: [],
  participants: [
    {
      person_id: MYKOLA,
      family_id: null,
      role: 'principal',
      position: 0,
      display_name: 'Mykola Kovalenko',
      preferred: true,
    },
    {
      person_id: HANNA,
      family_id: null,
      role: 'principal',
      position: 1,
      display_name: 'Hanna Shevchuk',
      preferred: true,
    },
  ],
  created_at: '2026-10-19T00:00:00Z',
  updated_at: '2026-10-19T00:00:00Z',
  role: 'principal',
  preferred: true,
  family: null,
}
const person = {
  ...summary(MYKOLA, 'Mykola', 'Kovalenko'),
  sex: 'male',
  names: [],
  living_override: null,
  biography: null,
  events: [residence],
  relatives: {
    parents: [],
    siblings: [],
    step_parents: [],
    families: [
      family(HANNA_FAMILY, summary(HANNA, 'Hanna', 'Shevchuk')),
      family(OTHER_FAMILY, summary(LIUDMYLA, 'Liudmyla', 'Sydorenko')),
    ],
  },
  created_at: '2026-10-19T00:00:00Z',
} as unknown as Person

const saved = { ...residence, id: '01a1556d-0000-7000-8000-0000000000e9' }
let eventReply: () => Response | Promise<Response>

function path(input: unknown): string {
  const url = input instanceof Request ? input.url : String(input)
  return new URL(url, 'https://family.example.test').pathname.replace(/^\/api/, '')
}

function sent(method: string, route: string): Request[] {
  return mocks.fetcher.mock.calls
    .map(
      ([input, init]) =>
        new Request(
          new URL(
            String(input instanceof Request ? input.url : input),
            'https://family.example.test',
          ),
          init,
        ),
    )
    .filter((request) => request.method === method && path(request.url) === route)
}

function button(label: string): HTMLButtonElement {
  const found = [...document.body.querySelectorAll('button')].find(
    (b) => b.textContent?.trim() === label,
  )
  if (!found) throw new Error(`no ${label} button`)
  return found
}

function field(placeholder: string): HTMLInputElement {
  const input = document.body.querySelector<HTMLInputElement>(`input[placeholder="${placeholder}"]`)
  if (!input) throw new Error(`no ${placeholder} field`)
  return input
}

async function type(placeholder: string, value: string) {
  const input = field(placeholder)
  input.value = value
  input.dispatchEvent(new Event('input'))
  await flushPromises()
}

function fieldset(legend: string): HTMLFieldSetElement {
  const found = [...document.body.querySelectorAll('fieldset')].find((set) =>
    set.querySelector('legend')?.textContent?.trim().startsWith(legend),
  )
  if (!found) throw new Error(`no ${legend} group`)
  return found
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
const DATE = '14 May 1921, 07.07.2012, May 1921, 1921'
const SEARCH = 'Search by name, any script'
const AS_WRITTEN = 's. Sorochintsy, Myrgorod uyezd'

describe('Event sheet', () => {
  let wrapper: ReturnType<typeof mount<typeof EventDrawer>> | null = null

  beforeEach(() => {
    document.body.innerHTML = ''
    mocks.fetcher.mockReset()
    eventReply = () => Response.json(saved, { status: 201 })
    mocks.fetcher.mockImplementation(async (input: unknown) => {
      const route = path(input)
      if (route === '/people')
        return Response.json({
          items: [summary(HANNA, 'Hanna', 'Shevchuk')],
          total: 1,
          has_more: false,
          next_cursor: null,
        })
      if (route === '/dates/preview') return Response.json({ display: 'abt. 1946' })
      if (route === '/sources') return sourcePage([summaryOf(S4)])
      if (route.startsWith('/events')) return eventReply()
      return Response.json({})
    })
    setActivePinia(createPinia())
    setTokensFromResponse({ access_token: 'this-tab-access-token' })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
  })

  const sheetOpen = () => wrapper!.findComponent(ModalCard).props('show')

  async function open(request: Parameters<InstanceType<typeof EventDrawer>['open']>[0]) {
    wrapper ??= mount(EventDrawer, { attachTo: document.body, props: { person } })
    wrapper.vm.open(request)
    await flushPromises()
  }

  it('saves a shared residence with both principals', async () => {
    await open({ type: 'residence' })
    button('About').click()
    await type(DATE, '1946')
    await type(AS_WRITTEN, 'Lubny')
    button('Add principal').click()
    await flushPromises()
    await type(SEARCH, 'Hanna')
    await wait(250)
    await flushPromises()
    document.body.querySelector<HTMLButtonElement>('.fam-event__results button')!.click()
    await flushPromises()
    button('Save event').click()
    await flushPromises()

    const [request, ...more] = sent('POST', '/events')
    expect(more).toEqual([])
    expect(await request!.json()).toEqual({
      type: 'residence',
      custom_type: null,
      date: { text: 'ABT 1946' },
      place_id: null,
      place_text: 'Lubny',
      description: null,
      note: null,
      participants: [
        { person_id: MYKOLA, role: 'principal' },
        { person_id: HANNA, role: 'principal' },
      ],
      citations: [],
    })
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })

  it("shows each person's portrait in Edit birth, the silhouette without one (Misaka 18634)", async () => {
    const birth = {
      ...residence,
      id: '01a1556d-0000-7000-8000-0000000000e2',
      type: 'birth',
      label: 'Birth',
      participants: [
        { ...residence.participants[0], portrait_url: '/api/portraits/MYKOLA' },
        {
          ...residence.participants[1],
          role: 'godparent',
          portrait_url: '/api/portraits/HANNA',
        },
        {
          person_id: LIUDMYLA,
          family_id: null,
          role: 'witness',
          position: 2,
          display_name: 'Liudmyla Sydorenko',
          preferred: false,
          portrait_url: null,
        },
      ],
    }
    const withBirth = { ...person, events: [birth] } as unknown as Person
    const fetcher = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const route = path(input)
      if (route.startsWith('/portraits/'))
        return new Response(new Blob(['x'], { type: `image/${route.slice(11).toLowerCase()}` }))
      return fetcher(input, init)
    })
    wrapper = mount(EventDrawer, { attachTo: document.body, props: { person: withBirth } })
    wrapper.vm.open({ eventId: birth.id })
    await flushPromises()

    const pictures = (legend: string) =>
      [...fieldset(legend).querySelectorAll('.fam-event__chip')].map((chip) => [
        chip.textContent?.replace(/\s+/g, ' ').trim(),
        chip.querySelector('img')?.getAttribute('src') ?? 'silhouette',
      ])
    expect(pictures('People')).toEqual([['Mykola Kovalenko', 'blob:image/mykola']])
    expect(pictures('Others')).toEqual([
      ['Godparent Hanna Shevchuk', 'blob:image/hanna'],
      ['Witness Liudmyla Sydorenko', 'silhouette'],
    ])
  })

  describe('sources', () => {
    const CITED = '01a1556d-0000-7000-8000-0000000c0001'
    const cited = {
      ...residence,
      citations: [citationOut(CITED, S1, { page: 'ark. 45', quality: 'primary' })],
    }
    async function openCited() {
      wrapper = mount(EventDrawer, {
        attachTo: document.body,
        props: { person: { ...person, events: [cited] } as unknown as Person },
      })
      wrapper.vm.open({ eventId: RESIDENCE })
      await flushPromises()
    }
    async function citeNewSource(title: string) {
      buttonNamed('Cite a source').click()
      await flushPromises()
      buttonNamed('New source').click()
      await flushPromises()
      await typeInto('Source title', title)
    }

    it('sends a new event’s citations with it', async () => {
      await open({ type: 'residence' })
      buttonNamed('Cite a source').click()
      await flushPromises()
      await typeInto('Search sources', 'letter')
      await settle()
      document.body.querySelector<HTMLButtonElement>('.fam-cite-pick__results button')!.click()
      await flushPromises()
      await typeInto('Page', 'p. 2')
      button('Save event').click()
      await flushPromises()

      expect((await sent('POST', '/events')[0]!.json()).citations).toEqual([
        { source_id: S4_ID, page: 'p. 2', quality: null, excerpt: null, note: null },
      ])
    })

    it('leaves the citations out of an edit that did not touch them', async () => {
      eventReply = () => Response.json(cited)
      await openCited()
      await type(AS_WRITTEN, 'Lubny, Poltava oblast')
      button('Save event').click()
      await flushPromises()

      const body = await sent('PATCH', `/events/${RESIDENCE}`)[0]!.json()
      expect(body).toMatchObject({ place_text: 'Lubny, Poltava oblast' })
      expect(body).not.toHaveProperty('citations')
    })

    it('sends the whole list when one was edited, keeping the citation’s id', async () => {
      eventReply = () => Response.json(cited)
      await openCited()
      buttonNamed(`Edit the citation of S1 ${S1.title}`).click()
      await flushPromises()
      await typeInto('Page', 'ark. 46')
      button('Save event').click()
      await flushPromises()

      expect((await sent('PATCH', `/events/${RESIDENCE}`)[0]!.json()).citations).toEqual([
        {
          id: CITED,
          source_id: S1_ID,
          page: 'ark. 46',
          quality: 'primary',
          excerpt: null,
          note: null,
        },
      ])
    })

    it('sends an empty list when the last citation is removed', async () => {
      eventReply = () => Response.json(cited)
      await openCited()
      buttonNamed(`Remove the citation of S1 ${S1.title}`).click()
      await flushPromises()
      button('Save event').click()
      await flushPromises()

      expect((await sent('PATCH', `/events/${RESIDENCE}`)[0]!.json()).citations).toEqual([])
    })

    it('shows the server’s message for a new source’s title on that field', async () => {
      eventReply = () =>
        Response.json(
          {
            detail: [
              {
                loc: ['body', 'citations', 0, 'source', 'title'],
                msg: 'String should have at most 500 characters',
              },
            ],
          },
          { status: 422 },
        )
      await open({ type: 'birth' })
      await citeNewSource('Metric book')
      button('Save event').click()
      await flushPromises()

      const titleField = control('Source title').closest('.ik-field')!
      expect(titleField.textContent).toContain('String should have at most 500 characters')
      expect(document.body.textContent).not.toContain('The event could not be saved')
      expect(sheetOpen()).toBe(true)
    })

    it('says on its row that a cited source is gone', async () => {
      eventReply = () =>
        Response.json(
          {
            detail: {
              code: 'source.not_found',
              message: 'Source not found',
              params: { path: 'citations[0].source_id' },
            },
          },
          { status: 404 },
        )
      await openCited()
      buttonNamed(`Edit the citation of S1 ${S1.title}`).click()
      await flushPromises()
      await typeInto('Page', 'ark. 46')
      button('Save event').click()
      await flushPromises()

      const row = document.body.querySelector('.fam-cites__list > li')!
      expect(row.textContent).toContain('This source is no longer in the archive.')
      expect(document.body.textContent).not.toContain('The event could not be saved')
    })

    it('asks for a new source’s title before sending', async () => {
      await open({ type: 'birth' })
      await citeNewSource('  ')
      button('Save event').click()
      await flushPromises()

      expect(sent('POST', '/events')).toEqual([])
      expect(control('Source title').closest('.ik-field')!.textContent).toContain(
        'Give the source a title',
      )
    })
  })

  it('sends the chosen family as the one principal of a marriage', async () => {
    await open({ type: 'marriage' })
    button('With Liudmyla Sydorenko').click()
    await flushPromises()
    await type(DATE, '12 Oct 1947')
    button('Save event').click()
    await flushPromises()

    const body = await sent('POST', '/events')[0]!.json()
    expect(body).toMatchObject({
      type: 'marriage',
      date: { text: '12 Oct 1947' },
      participants: [{ family_id: OTHER_FAMILY, role: 'principal' }],
    })
  })

  it('edits an event without resending its unchanged date', async () => {
    eventReply = () => Response.json(residence)
    await open({ eventId: RESIDENCE })
    expect(field(DATE).value).toBe('1946')
    expect(button('About').getAttribute('aria-checked')).toBe('true')
    await type(AS_WRITTEN, 'Lubny, Poltava oblast')
    button('Save event').click()
    await flushPromises()

    const body = await sent('PATCH', `/events/${RESIDENCE}`)[0]!.json()
    expect(body).not.toHaveProperty('date')
    expect(body).toMatchObject({
      place_text: 'Lubny, Poltava oblast',
      participants: [
        { person_id: MYKOLA, role: 'principal' },
        { person_id: HANNA, role: 'principal' },
      ],
    })
  })

  it('deletes after a confirmation that names the event', async () => {
    eventReply = () => Response.json({ ok: true })
    await open({ eventId: RESIDENCE })
    button('Delete').click()
    await flushPromises()
    expect(document.body.textContent).toContain('Delete residence, abt. 1946?')
    const buttons = [...document.body.querySelectorAll('button')].filter(
      (b) => b.textContent?.trim() === 'Delete',
    )
    buttons.at(-1)!.click()
    buttons.at(-1)!.click()
    await flushPromises()

    expect(sent('DELETE', `/events/${RESIDENCE}`)).toHaveLength(1)
    expect(wrapper!.emitted('deleted')).toEqual([[RESIDENCE]])
  })

  it('shows the server’s date message on the date field and keeps the sheet open', async () => {
    eventReply = () =>
      Response.json(
        {
          detail: [{ loc: ['body', 'date'], msg: "Value error, start.month: Unknown month 'Mai'" }],
        },
        { status: 422 },
      )
    await open({ type: 'birth' })
    await type(DATE, '14 Mai 1921')
    button('Save event').click()
    await flushPromises()

    expect(fieldset('Date').textContent).toContain("Unknown month 'Mai'")
    expect(wrapper!.emitted('saved')).toBeUndefined()
    expect(sheetOpen()).toBe(true)
  })

  it('sends one request when the form is submitted twice while saving', async () => {
    let answer: (response: Response) => void = () => {}
    eventReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open({ type: 'birth' })
    await type(DATE, '1921')
    const form = document.body.querySelector('form')!
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    form.dispatchEvent(new Event('submit', { cancelable: true }))
    button('Save event').click()
    await flushPromises()
    answer(Response.json(saved, { status: 201 }))
    await flushPromises()

    expect(sent('POST', '/events')).toHaveLength(1)
    expect(wrapper!.emitted('saved')).toHaveLength(1)
  })

  it('cannot be dismissed while saving', async () => {
    let answer: (response: Response) => void = () => {}
    eventReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open({ type: 'birth' })
    button('Save event').click()
    await flushPromises()

    expect(
      document.querySelector<HTMLButtonElement>('dialog[open] button[aria-label="Close"]')
        ?.disabled,
    ).toBe(true)
    expect(button('Cancel').disabled).toBe(true)
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', bubbles: true }),
    )
    pressOutside()
    await flushPromises()
    expect(sheetOpen()).toBe(true)
    answer(Response.json(saved, { status: 201 }))
    await flushPromises()
  })

  it('leaves a sheet reopened during a save alone when the earlier answer lands', async () => {
    let answer: (response: Response) => void = () => {}
    eventReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open({ type: 'birth' })
    await type(AS_WRITTEN, 'Poltava')
    button('Save event').click()
    await flushPromises()
    await open({ type: 'death' })
    await type(AS_WRITTEN, 'Lubny')
    answer(
      Response.json(
        { detail: [{ loc: ['body', 'place_text'], msg: 'Too long' }] },
        { status: 422 },
      ),
    )
    await flushPromises()

    expect(document.body.textContent).not.toContain('Too long')
    expect(field(AS_WRITTEN).value).toBe('Lubny')
    expect(sheetOpen()).toBe(true)
  })

  it('opens blank after an earlier opening was typed into', async () => {
    await open({ type: 'birth' })
    await type(DATE, '1921')
    await type(AS_WRITTEN, 'Poltava')
    await open({ type: 'death' })
    button('Save event').click()
    await flushPromises()

    expect(field(DATE).value).toBe('')
    expect(await sent('POST', '/events')[0]!.json()).toMatchObject({
      type: 'death',
      date: null,
      place_text: null,
    })
  })

  it('does not close a reopened sheet when the earlier save succeeds', async () => {
    let answer: (response: Response) => void = () => {}
    eventReply = () => new Promise<Response>((resolve) => (answer = resolve))
    await open({ type: 'birth' })
    button('Save event').click()
    await flushPromises()
    await open({ type: 'death' })
    await type(AS_WRITTEN, 'Lubny')
    answer(Response.json(saved, { status: 201 }))
    await flushPromises()

    expect(wrapper!.emitted('saved')).toHaveLength(1)
    expect(sheetOpen()).toBe(true)
    expect(field(AS_WRITTEN).value).toBe('Lubny')
  })
})
