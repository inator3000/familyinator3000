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

import { connectAccountPreferences, disconnectAccountPreferences } from '@inator3000/ui-kit/v2'
import { setTokensFromResponse } from '../../src/api/client'
import DashboardView from '../../src/views/dashboard/DashboardView.vue'
import { summary } from '../support/proofFixtures'
import { upcomingPage } from '../support/upcomingFixtures'
import { signInAs } from '../support/signIn'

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
  recent: [],
}
// The server counts from its today (the browser's zone): the birthday is today there.
const upcoming = {
  today: '2026-10-21',
  days: 14,
  items: [
    {
      kind: 'birthday',
      event_id: 'e-birth',
      date: '21 Oct 2017',
      on: '2026-10-21',
      in_days: 0,
      place: null as unknown,
      place_text: null,
      years: 9,
      people: [zoriana],
    },
  ],
}
const upcomingCalls = () =>
  mocks.fetcher.mock.calls.filter(([input]) => urlOf(input).pathname === '/api/upcoming')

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
    if (urlOf(input).pathname === '/api/upcoming')
      return Response.json(upcomingPage(upcoming.today, upcoming.items, urlOf(input).searchParams))
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
  })
  setActivePinia(createPinia())
  signInAs('owner')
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

const upcomingCard = () =>
  [...document.body.querySelectorAll('.ik-card__header')].find((header) =>
    header.textContent?.includes('Upcoming'),
  )!.parentElement!

describe('the floating Add person button', () => {
  // Scrolled on a phone it shrinks to its icon alone; without one it was an empty square.
  it('carries the same "+" icon as People, Places and Photos', async () => {
    const media = window.matchMedia('(max-width: 767px)')
    vi.spyOn(window, 'matchMedia').mockReturnValue({
      ...media,
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    await mountHome()
    const fab = document.body.querySelector<HTMLElement>('.ik-page-action--floating')
    expect(fab?.getAttribute('aria-label')).toBe('Add person')
    expect(fab?.querySelector('svg')).not.toBeNull()
  })
  it('stays behind the Add person drawer, where the browser returns the focus', async () => {
    const media = window.matchMedia('(max-width: 767px)')
    vi.spyOn(window, 'matchMedia').mockReturnValue({
      ...media,
      matches: true,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
    await mountHome()
    const fab = document.body.querySelector<HTMLElement>('.ik-page-action--floating')
    fab!.click()
    await flushPromises()
    expect(document.body.querySelector('dialog[open]')).not.toBeNull()
    expect(fab!.isConnected).toBe(true)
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

  it('names the zone chosen in Settings → Preferences over the browser’s', async () => {
    const resolved = Intl.DateTimeFormat.prototype.resolvedOptions
    vi.spyOn(Intl.DateTimeFormat.prototype, 'resolvedOptions').mockImplementation(function (
      this: Intl.DateTimeFormat,
    ) {
      return { ...resolved.call(this), timeZone: 'Europe/Kyiv' }
    })
    // As /auth/me brings it for a signed-in account.
    await connectAccountPreferences({
      preferences: {
        date_format: 'auto',
        clock: 'auto',
        week_start: 'auto',
        time_zone: 'America/New_York',
        detected_time_zone: 'Europe/Kyiv',
        detected_locale: 'en-US',
      },
      save: async (patch) => ({
        date_format: 'auto',
        clock: 'auto',
        week_start: 'auto',
        time_zone: 'America/New_York',
        detected_time_zone: 'Europe/Kyiv',
        detected_locale: 'en-US',
        ...patch,
      }),
    })
    try {
      await mountHome()
      const [, init] = dashboardCalls()[0]!
      expect(new Headers(init.headers).get('X-Timezone')).toBe('America/New_York')
    } finally {
      disconnectAccountPreferences()
    }
  })

  it('Upcoming says Today for the day the server counted from, not the browser’s', async () => {
    // A viewer west of UTC, whose browser says 19 October: the server's today is the 21st,
    // and its weekday must not slip back a day on the way to the row.
    const zone = process.env.TZ
    process.env.TZ = 'America/New_York'
    const [item] = upcoming.items
    try {
      vi.setSystemTime(new Date('2026-10-19T12:00:00Z'))
      await mountHome()
      expect(upcomingCard().textContent).toContain('turns 9')
      expect(upcomingCard().textContent).toContain('Today')
      item!.in_days = 2
      item!.on = '2026-10-23'
      wrapper!.unmount()
      await mountHome()
      expect(upcomingCard().textContent).toContain('Fri 23 Oct')
    } finally {
      item!.in_days = 0
      item!.on = '2026-10-21'
      if (zone === undefined) delete process.env.TZ
      else process.env.TZ = zone
    }
  })

  it('names the settlement of a birth in a street, not the street', async () => {
    const [day] = upcoming.items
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
      const row = upcomingCard().textContent!
      expect(row).toContain('21 Oct 2017 · Зелена Долина')
      expect(row).not.toContain('Садова')
    } finally {
      day!.place = null
    }
  })

  it('names a married woman by her display name, not her birth surname', async () => {
    const [day] = upcoming.items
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
      expect(document.body.textContent).toContain('Hanna Kovalenko turns 9')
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
    expect(upcomingCalls()).toHaveLength(2) // the dates ahead move with the day
  })
})
