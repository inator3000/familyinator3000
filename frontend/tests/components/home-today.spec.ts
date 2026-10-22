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
import DashboardView from '../../src/views/dashboard/DashboardView.vue'
import { summary } from '../support/proofFixtures'

const urlOf = (input: unknown) =>
  new URL(String(input instanceof Request ? input.url : input), 'https://family.example.test')
const dashboardCalls = () =>
  mocks.fetcher.mock.calls.filter(([input]) => urlOf(input).pathname === '/api/dashboard')

// 21:30 UTC on 20 October: already 21 October in Kyiv, where the server counted.
const NOW = new Date('2026-10-20T21:30:00Z')
const zoriana = summary({ id: 'p-zoriana', display_name: 'Zoriana Testenko', living: true })
const board = {
  today: '2026-10-21',
  totals: {
    people: 1,
    families: 0,
    events: 1,
    living: 1,
    generations: 1,
    sources: 0,
    first_birth_year: 2017,
    last_birth_year: 2017,
  },
  research: {
    missing_parents: 0,
    with_conflicts: 0,
    without_birth_date: 0,
    without_parents: 1,
    without_sources: 1,
    unsourced_events: 1,
    unsourced_names: 1,
    unsourced_facts: 2,
    unsourced_people: 1,
  },
  home: null,
  coverage: [],
  on_this_day: [
    {
      kind: 'birthday',
      event_id: 'e-birth',
      date: '21 Oct 2017',
      place: null,
      place_text: null,
      years: 9,
      people: [zoriana],
    },
  ],
  recent: [],
}

let wrapper: ReturnType<typeof mount> | null = null
let visibility: DocumentVisibilityState = 'visible'
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: NOW })
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility)
  visibility = 'visible'
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => {
    if (urlOf(input).pathname === '/api/dashboard') return Response.json(board)
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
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

const onThisDay = () =>
  [...document.body.querySelectorAll('.inator-section-header')].find((header) =>
    header.textContent?.includes('On this day'),
  )!

describe('the floating Add person button', () => {
  // Scrolled on a phone it shrinks to its icon alone; without one it was an empty square (Misaka 18591).
  it('carries the same "+" icon as People, Places and Photos', async () => {
    await mountHome()
    const fab = document.body.querySelector<HTMLElement>('.ak-floating-action')
    expect(fab?.getAttribute('aria-label')).toBe('Add person')
    expect(fab?.querySelector('svg')).not.toBeNull()
  })
})

describe('today on the dashboard', () => {
  it('the client names the browser’s zone on every request', async () => {
    const resolved = Intl.DateTimeFormat.prototype.resolvedOptions
    vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions').mockImplementation(function (
      this: Intl.DateTimeFormat,
    ) {
      return { ...resolved.call(this), timeZone: 'Europe/Kyiv' }
    })
    await mountHome()
    const [, init] = dashboardCalls()[0]!
    expect(new Headers(init.headers).get('X-Timezone')).toBe('Europe/Kyiv')
  })

  it('On this day is headed with the day the server matched, not the browser’s', async () => {
    // A viewer west of UTC, whose browser says 19 October: the list is for the 21st, and
    // the day must not slip back a day on the way to the header.
    const zone = process.env.TZ
    process.env.TZ = 'America/New_York'
    try {
      vi.setSystemTime(new Date('2026-10-19T12:00:00Z'))
      await mountHome()
      expect(onThisDay().textContent).toContain('21 October')
      expect(onThisDay().textContent).not.toMatch(/(19|20) October/)
      expect(document.body.textContent).toContain('turns 9 today')
    } finally {
      if (zone === undefined) delete process.env.TZ
      else process.env.TZ = zone
    }
  })

  it('names the settlement of a birth in a street, not the street (Misaka 19138)', async () => {
    const [day] = board.on_this_day
    day!.place = {
      id: 'pl-street',
      type: 'building',
      name: 'вул. Садова, 12',
      name_today: 'вул. Садова, 12',
      name_then: 'вул. Садова, 12, Зелена Долина, Лубенський р-н',
      name_now: 'вул. Садова, 12, Зелена Долина, Лубенський р-н',
      settlement: 'Зелена Долина',
    } as never
    try {
      await mountHome()
      const row = onThisDay().parentElement!.textContent!
      expect(row).toContain('21 Oct 2017 · Зелена Долина')
      expect(row).not.toContain('Садова')
    } finally {
      day!.place = null
    }
  })

  it('names a married woman by her display name, not her birth surname', async () => {
    const [day] = board.on_this_day
    const saved = day!.people
    day!.people = [
      summary({
        id: 'p-hanna',
        display_name: 'Hanna Kovalenko',
        given: 'Hanna',
        surname: 'Kovalenko',
        birth_surname: 'Shevchuk',
        sex: 'female',
      }),
    ]
    try {
      await mountHome()
      expect(document.body.textContent).toContain('Hanna Kovalenko turns 9 today')
      expect(document.body.textContent).not.toContain('Shevchuk')
    } finally {
      day!.people = saved
    }
  })

  it('asks again when the page is looked at on a later day', async () => {
    await mountHome()
    expect(dashboardCalls()).toHaveLength(1)

    visibility = 'hidden'
    document.dispatchEvent(new Event('visibilitychange'))
    visibility = 'visible'
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(dashboardCalls()).toHaveLength(1) // the same day: nothing new to ask

    vi.setSystemTime(new Date(NOW.getTime() + 24 * 3600 * 1000))
    visibility = 'hidden'
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(dashboardCalls()).toHaveLength(1) // hidden: wait until it is seen
    visibility = 'visible'
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(dashboardCalls()).toHaveLength(2)
  })
})
