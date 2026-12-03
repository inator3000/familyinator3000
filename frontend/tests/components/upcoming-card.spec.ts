import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SelectChip } from '@inator/ui-kit/v2'

// The real API client runs; only the network under it is replaced.
const mocks = vi.hoisted(() => {
  const fetcher = vi.fn()
  globalThis.fetch = (...args) => fetcher(...args)
  return { fetcher }
})

import { setTokensFromResponse } from '../../src/api/client'
import DashboardView from '../../src/views/dashboard/DashboardView.vue'
import { summary } from '../support/proofFixtures'
import { failOnce, tryAgain } from '../support/loadRetry'
import type { UpcomingPage } from '../../src/api/contracts'
import { upcomingPage } from '../support/upcomingFixtures'

const urlOf = (input: unknown) =>
  new URL(String(input instanceof Request ? input.url : input), 'https://family.example.test')
const askedDays = () =>
  mocks.fetcher.mock.calls
    .map(([input]) => urlOf(input))
    .filter((url) => url.pathname === '/api/upcoming')
    .map((url) => url.searchParams.get('days'))

const board = {
  today: '2026-10-25',
  totals: {
    people: 9,
    families: 2,
    events: 9,
    living: 4,
    generations: 3,
    sources: 0,
    first_birth_year: 1900,
    last_birth_year: 1987,
  },
  research: {
    missing_parents: 0,
    with_conflicts: 0,
    without_birth_date: 0,
    without_parents: 0,
    without_sources: 0,
    unsourced_events: 0,
    unsourced_names: 0,
    unsourced_facts: 0,
    unsourced_people: 0,
  },
  home: null,
  coverage: [],
  recent: [],
}

const sofiia = summary({
  display_name: 'Sofiia Hrytsenko',
  given: 'Sofiia',
  surname: 'Hrytsenko',
  living: true,
})
const stepan = summary({
  display_name: 'Stepan Hrytsenko',
  given: 'Stepan',
  surname: 'Hrytsenko',
  living: false,
})
const hnat = summary({
  display_name: 'Hnat Hrytsenko',
  given: 'Hnat',
  surname: 'Hrytsenko',
  living: false,
})
const mykola = summary({
  display_name: 'Mykola Hrytsenko',
  given: 'Mykola',
  surname: 'Hrytsenko',
  living: true,
})
const liudmyla = summary({
  display_name: 'Liudmyla Hrytsenko',
  given: 'Liudmyla',
  surname: 'Hrytsenko',
  living: true,
})
const musii = summary({
  display_name: 'Musii Hrytsenko',
  given: 'Musii',
  surname: 'Hrytsenko',
  living: false,
})
const oryna = summary({
  display_name: 'Oryna Hrytsenko',
  given: 'Oryna',
  surname: 'Hrytsenko',
  living: true,
})

let id = 0
function item(
  kind: string,
  people: unknown[],
  years: number,
  inDays: number,
  on: string,
  ended = false,
) {
  id += 1
  return {
    kind,
    event_id: `e-${id}`,
    date: '1 Jan 1900',
    on,
    in_days: inDays,
    place: null,
    place_text: null,
    years,
    people,
    ended,
    approx: null as string | null,
    month_only: false,
  }
}
const ITEMS = [
  item('birthday', [sofiia], 39, 0, '2026-10-25'),
  item('birth', [stepan], 100, 1, '2026-10-26'),
  item('death', [hnat], 65, 3, '2026-10-28'),
  item('anniversary', [mykola, liudmyla], 46, 4, '2026-10-29'),
  item('anniversary', [musii, oryna], 99, 5, '2026-10-30'),
  item('anniversary', [mykola, liudmyla], 1, 6, '2026-10-31'),
  item('death', [stepan], 1, 9, '2026-11-03'),
  item('birthday', [oryna], 70, 12, '2026-11-06'),
]
let items = ITEMS
let offTypes: UpcomingPage['off_types'] = []

let wrapper: ReturnType<typeof mount> | null = null
beforeEach(() => {
  localStorage.clear()
  items = ITEMS
  offTypes = []
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => {
    const url = urlOf(input)
    if (url.pathname === '/api/dashboard') return Response.json(board)
    if (url.pathname === '/api/upcoming')
      return Response.json(upcomingPage('2026-10-25', items, url.searchParams, offTypes))
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  document.body.innerHTML = ''
  vi.restoreAllMocks()
})

async function mountHome() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: DashboardView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push('/')
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

const card = () =>
  [...document.body.querySelectorAll('.ik-card__header')].find((header) =>
    header.textContent?.includes('Upcoming'),
  )!.parentElement!
const rowTexts = () =>
  [...card().querySelectorAll('.fam-row-title')].map((title) => title.textContent!.trim())

describe('the Upcoming card (Misaka 19771)', () => {
  it('asks for the next 14 days unless this device chose another range', async () => {
    await mountHome()
    expect(askedDays()).toEqual(['14'])

    wrapper!
      .findAllComponents(SelectChip)
      .find((chip) => chip.props('ariaLabel') === 'How far ahead')!
      .vm.$emit('update:modelValue', '7')
    await flushPromises()
    expect(askedDays()).toEqual(['14', '7'])

    // The choice outlives the page.
    wrapper!.unmount()
    mocks.fetcher.mockClear()
    await mountHome()
    expect(askedDays()).toEqual(['7'])
  })

  it('asks for the close family’s dates only once this device chose so, and keeps it', async () => {
    await mountHome()
    const asked = () =>
      mocks.fetcher.mock.calls
        .map(([input]) => urlOf(input))
        .filter((url) => url.pathname === '/api/upcoming')
        .map((url) => url.searchParams.get('close'))
    expect(asked()).toEqual([null])

    wrapper!
      .findAllComponents(SelectChip)
      .find((chip) => chip.props('ariaLabel') === 'Whose dates')!
      .vm.$emit('update:modelValue', 'close')
    await flushPromises()
    expect(asked()).toEqual([null, 'true'])

    wrapper!.unmount()
    mocks.fetcher.mockClear()
    await mountHome()
    expect(asked()).toEqual(['true'])
  })

  it('says the close family has no dates, then links to it as a sentence of its own', async () => {
    items = []
    localStorage.clear()
    await mountHome()
    wrapper!
      .findAllComponents(SelectChip)
      .find((chip) => chip.props('ariaLabel') === 'Whose dates')!
      .vm.$emit('update:modelValue', 'close')
    await flushPromises()
    const note = card().querySelector('.home-note')!
    expect(note.textContent!.replace(/\s+/g, ' ').trim()).toMatch(
      /in your close family in the next 14 days\. Your close family$/,
    )
    expect(note.querySelector('a')!.getAttribute('href')).toBe('/people?close=true')
  })

  it('names births, weddings and deaths in his words, with when they come round', async () => {
    await mountHome()
    expect(rowTexts()).toEqual([
      'Sofiia Hrytsenko turns 39',
      'Stepan Hrytsenko would be 100',
      'Hnat Hrytsenko died 65 years ago',
      'Mykola and Liudmyla Hrytsenko: 46 years married',
      // A partner is dead: the marriage is counted back, not as years married.
      'Musii and Oryna Hrytsenko married 99 years ago',
      'Mykola and Liudmyla Hrytsenko: 1 year married',
    ])
    const text = card().textContent!
    expect(text).toContain('Today')
    expect(text).toContain('Tomorrow')
    expect(text).toContain('Wed 28 Oct')
  })

  it('shows six rows, then See all N opens the Timeline on the same range (Misaka 19816)', async () => {
    localStorage.setItem('familyinator.upcoming.days', '30')
    await mountHome()
    expect(rowTexts()).toHaveLength(6)
    const seeAll = [...card().querySelectorAll('a')].find((link) =>
      link.textContent?.includes('See all'),
    )!
    expect(seeAll.textContent!.trim()).toBe('See all 8')
    // The card asks for its six rows only; the server counts the rest (audit 2 C-P2-3).
    const asked = mocks.fetcher.mock.calls
      .map(([input]) => urlOf(input))
      .filter((url) => url.pathname === '/api/upcoming')
    expect(asked.map((url) => url.searchParams.get('limit'))).toEqual(['6'])
    const target = new URL(seeAll.getAttribute('href')!, 'https://family.example.test')
    expect(target.pathname).toBe('/timeline')
    expect(Object.fromEntries(target.searchParams)).toEqual({ scope: 'everyone', upcoming: '30' })
  })

  it('words an ended marriage as one in the past, though both partners live', async () => {
    // Rei r1 on #128: divorced since, so not «12 years married».
    items = [item('anniversary', [sofiia, mykola], 12, 7, '2026-11-01', true)]
    await mountHome()
    expect(rowTexts()).toEqual(['Sofiia and Mykola Hrytsenko married 12 years ago'])
  })

  it('offers «Try again» when the dates could not be loaded, and loads them again', async () => {
    // Rei r1 nit on #128: the card loads on its own, so it fails on its own.
    failOnce(mocks.fetcher, '/upcoming')
    await mountHome()
    expect(rowTexts()).toEqual([])
    await tryAgain()
    expect(rowTexts()).toHaveLength(6)
  })

  it('says abt. / est. / calc., leaves the dead’s age out, names a month without a day', async () => {
    // Settings → Upcoming dates (PR 3): the server marks what the switches let in.
    items = [
      { ...item('birthday', [sofiia], 39, 0, '2026-10-25'), approx: 'abt.' },
      { ...item('birth', [stepan], 100, 1, '2026-10-26'), years: null },
      { ...item('death', [hnat], 65, 3, '2026-10-28'), approx: 'est.' },
      { ...item('anniversary', [musii, oryna], 99, 5, '2026-10-30'), approx: 'calc.' },
      { ...item('birthday', [oryna], 70, 0, '2026-10-01'), month_only: true },
      { ...item('birthday', [mykola], 71, 7, '2026-11-01'), month_only: true },
    ] as never
    await mountHome()
    expect(rowTexts()).toEqual([
      'Sofiia Hrytsenko turns abt. 39',
      'Stepan Hrytsenko’s birthday',
      'Hnat Hrytsenko died est. 65 years ago',
      'Musii and Oryna Hrytsenko married calc. 99 years ago',
      'Oryna Hrytsenko turns 70',
      'Mykola Hrytsenko turns 71',
    ])
    const trailing = [...card().querySelectorAll('.upcoming-when, .ik-chip')].map((el) =>
      el.textContent!.trim(),
    )
    expect(trailing).toEqual([
      'Today',
      'Tomorrow',
      'Wed 28 Oct',
      'Fri 30 Oct',
      'This month',
      'November',
    ])
  })

  // Misaka 20820: «можливість вимкнути народження/весілля/смерті».
  it('has no card with every kind off', async () => {
    items = []
    offTypes = ['birth', 'marriage', 'death']
    await mountHome()
    expect(document.body.textContent).not.toContain('Upcoming')
    expect(document.body.textContent).not.toContain('in the next 14 days')
  })

  it('waits for the first answer before it shows the card', async () => {
    let answer: (response: Response) => void = () => {}
    const server = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation((input: unknown) =>
      urlOf(input).pathname === '/api/upcoming'
        ? new Promise((resolve) => {
            answer = resolve
          })
        : server(input),
    )
    await mountHome()
    expect(document.body.textContent).not.toContain('Upcoming')
    answer(Response.json(upcomingPage('2026-10-25', items, new URLSearchParams(), offTypes)))
    await flushPromises()
    expect(card().textContent).toContain('Upcoming')
  })

  it('keeps the card through a retry after a failure', async () => {
    const server = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation((input: unknown) =>
      urlOf(input).pathname === '/api/upcoming'
        ? Promise.resolve(Response.json({ detail: 'Not now' }, { status: 409 }))
        : server(input),
    )
    await mountHome()
    expect(card().textContent).toContain('Not now')

    let answer: (response: Response) => void = () => {}
    mocks.fetcher.mockImplementation((input: unknown) =>
      urlOf(input).pathname === '/api/upcoming'
        ? new Promise((resolve) => {
            answer = resolve
          })
        : server(input),
    )
    ;[...card().querySelectorAll<HTMLElement>('button')]
      .find((button) => button.textContent?.includes('Try again'))!
      .click()
    await flushPromises()
    expect(card().textContent).toContain('Upcoming')
    answer(Response.json(upcomingPage('2026-10-25', items, new URLSearchParams(), offTypes)))
    await flushPromises()
    expect(card().textContent).not.toContain('Not now')
  })

  it('says only what the switches leave when nothing comes round', async () => {
    items = []
    offTypes = ['marriage']
    await mountHome()
    expect(card().textContent).toContain('No birthdays or death anniversaries in the next 14 days.')
  })

  it('says so when nothing comes round in the range', async () => {
    items = []
    await mountHome()
    expect(card().textContent).toContain('No birthdays or anniversaries in the next 14 days.')
    expect(card().textContent).not.toContain('See all')
  })
})
