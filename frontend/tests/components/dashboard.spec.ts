// The first page is the Dashboard, as in the other inator apps, and it keeps to the archive's
// overview: importing and searching live on People.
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

import App from '../../src/App.vue'
import { setTokensFromResponse, type User } from '../../src/api/client'
import { useAuthStore } from '../../src/stores/auth'
import DashboardView from '../../src/views/dashboard/DashboardView.vue'
import { summary } from '../support/proofFixtures'
import { failOnce, requestsTo, tryAgain } from '../support/loadRetry'

const urlOf = (input: unknown) =>
  new URL(String(input instanceof Request ? input.url : input), 'https://family.example.test')

const zoriana = summary({ id: 'p-zoriana', display_name: 'Zoriana Testenko', living: true })
const board = (people: number) => ({
  today: '2026-10-21',
  totals: {
    people,
    families: 0,
    events: people,
    living: people,
    generations: people ? 1 : 0,
    sources: 0,
    first_birth_year: people ? firstBirth : null,
    last_birth_year: people ? 2017 : null,
  },
  research: {
    missing_parents: 0,
    with_conflicts: 0,
    without_birth_date: 0,
    without_parents: people,
    without_sources: people,
    unsourced_events: 0,
    unsourced_names: 0,
    unsourced_facts: 0,
    unsourced_people: 0,
    photo: photos,
    ...checks,
  },
  home: null,
  coverage: [],
  recent: people ? [{ person: zoriana, updated_at: '2026-10-20T10:00:00Z' }] : [],
})
let people = 1
/** The first birth year (the last is 2017). */
let firstBirth = 2017
/** Living people with a Photo gap. */
let photos = 0
/** The other research counts, over the zeros. */
let checks: Record<string, number> = {}

const member = {
  id: '019f0000-0000-7000-8000-00000000000a',
  username: 'tester',
  email: null,
  avatar_url: null,
  locale: 'en',
  is_admin: false,
  workspaces: [{ id: 'w1', kind: 'personal', name: 'Personal', role: 'owner' }],
  default_workspace_id: 'w1',
} as unknown as User

let wrapper: ReturnType<typeof mount> | null = null
beforeEach(() => {
  people = 1
  photos = 0
  checks = {}
  firstBirth = 2017
  document.body.innerHTML = ''
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => {
    const path = urlOf(input).pathname
    if (path === '/api/dashboard') return Response.json(board(people))
    if (path === '/api/me/tree-settings') return Response.json({})
    if (path === '/api/auth/me') return Response.json(member)
    if (path === '/api/version') return new Response(null, { status: 404 })
    return Response.json({ items: [], total: 0, has_more: false, next_cursor: null, off_types: [] })
  })
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
  useAuthStore().applyUser(member)
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function mountDashboard() {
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
  return router
}

const text = () => document.body.textContent?.replace(/\s+/g, ' ') ?? ''
const named = (label: string) =>
  [...document.body.querySelectorAll('button, a, [role="button"]')].filter(
    (el) =>
      el.textContent?.trim() === label ||
      el.getAttribute('aria-label') === label ||
      el.getAttribute('title') === label,
  )

describe('the Dashboard', () => {
  // Audit 2026-10-22 (C-P2-2): a failed load showed its message and nothing to do about it.
  it('offers «Try again» when the dashboard could not be loaded, and shows it after', async () => {
    failOnce(mocks.fetcher, '/dashboard')
    await mountDashboard()
    await tryAgain()
    expect(requestsTo(mocks.fetcher, '/dashboard')).toBe(2)
  })

  it('is called Dashboard in the main menu and the window title', async () => {
    const { router } = await import('../../src/router')
    await router.push('/')
    wrapper = mount(App, { attachTo: document.body, global: { plugins: [router] } })
    await flushPromises()

    const menu = [...document.body.querySelectorAll('nav a, nav button')].map((item) =>
      item.textContent?.trim(),
    )
    expect(menu).toContain('Dashboard')
    expect(menu).not.toContain('Home')
    expect(document.title).toBe('Dashboard - Familyinator3000')
  })

  // The diagram and the Upcoming card came in after the rest and pushed it down.
  it.each(['/api/tree', '/api/upcoming'])(
    'waits for %s, so nothing moves once it is drawn',
    async (late) => {
      let answer = () => {}
      const rest = mocks.fetcher.getMockImplementation()!
      mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
        const path = urlOf(input).pathname
        if (path === '/api/me/home-person') return Response.json({ person: zoriana })
        if (path === '/api/dashboard')
          return Response.json({
            ...board(1),
            home: { person: zoriana, parents: 0, partners: 0, children: 0 },
          })
        if (path === late) await new Promise<void>((resolve) => (answer = resolve))
        return rest(input, init)
      })
      await mountDashboard()
      expect(text()).not.toContain('Recently edited')

      answer()
      await flushPromises()
      expect(text()).toContain('Recently edited')
    },
  )

  it('has no Import GEDCOM and no search: both live on People', async () => {
    await mountDashboard()
    expect(text()).toContain('Recently edited')
    expect(named('Import GEDCOM')).toEqual([])
    expect(text()).not.toContain('Import GEDCOM')
    expect(
      [...document.body.querySelectorAll('[role="search"], input')].filter(
        (element) =>
          !element.closest('dialog:not([open])') &&
          // Nobody is the home person yet: the card finds the reader by name.
          element.getAttribute('aria-label') !== 'Search for yourself',
      ),
    ).toEqual([])
  })

  // A profile opens in a new tab from any list (Cmd/Ctrl+click, a middle click).
  it('makes a recently edited person a link to their profile', async () => {
    const router = await mountDashboard()
    const links = [...document.body.querySelectorAll<HTMLAnchorElement>('a.ik-row__main')].filter(
      (link) => link.textContent?.includes(zoriana.display_name),
    )
    expect(links.map((link) => link.getAttribute('href'))).toEqual([`/people/${zoriana.id}`])
    links[0]!.click()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe(`/people/${zoriana.id}`)
  })

  it('an empty archive offers Add person and points to the import on People', async () => {
    people = 0
    const router = await mountDashboard()
    expect(text()).toContain('No people yet')
    expect(named('Add person')).not.toEqual([])
    expect(named('Import GEDCOM')).toEqual([])

    const link = [...document.body.querySelectorAll('a')].find((a) =>
      a.textContent?.includes('Import it on People'),
    )!
    link.click()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/people?import=1')
  })

  // The count covers the dead without a photo too, so it does not say "living".
  it('counts one person without a photo in the research to-do', async () => {
    photos = 1
    await mountDashboard()
    expect(text()).toContain('1 person without a photo or a recent one')
  })

  it('counts the people who need a photo in the research to-do', async () => {
    photos = 2
    await mountDashboard()
    expect(text()).toContain('2 people without a photo or a recent one')
  })

  // Checks with nothing to do (0) are hidden, and the whole block when none has anything.
  it('lists only the research checks with something to do', async () => {
    checks = { missing_parents: 2, unsourced_facts: 3, unsourced_people: 1 }
    await mountDashboard()
    expect(text()).toContain('Research to-do')
    expect(text()).toContain('2 people missing a parent')
    expect(text()).toContain('3 facts without a source · in 1 person')
    expect(text()).not.toContain('with conflicting records')
    expect(text()).not.toContain('without a birth date')
    expect(text()).not.toContain('without a photo')
  })

  // A count that leads nowhere leaves the reader to open people one by one.
  it('opens each research check as the list of people it counts', async () => {
    photos = 1
    checks = {
      missing_parents: 1,
      with_conflicts: 1,
      possible_duplicates: 2,
      unsourced_facts: 1,
      unsourced_people: 1,
      without_birth_date: 1,
      without_death: 1,
      names_to_add: 1,
      sex_unknown: 1,
    }
    await mountDashboard()
    const card = [...document.body.querySelectorAll('.ik-card')].find((one) =>
      one.textContent?.includes('Research to-do'),
    )!
    const links = [...card.querySelectorAll('a')].map((link) => link.getAttribute('href'))
    expect(links).toEqual([
      '/people?missing_parents=true',
      '/people?conflicts=true',
      '/people?research=duplicates',
      '/people?unsourced=true',
      '/people?research=birth',
      '/people?research=death',
      '/people?research=photo',
      '/people?research=names',
      '/people?research=sex',
    ])
  })

  it('leaves the research card out when every check is at 0', async () => {
    await mountDashboard()
    expect(text()).toContain('Archive')
    expect(text()).not.toContain('Research to-do')
  })

  // The span is the Archive header's; the Years card no longer repeats it.
  it("names the archive's birth span once, in the Archive header", async () => {
    firstBirth = 1908
    await mountDashboard()
    expect(text()).toContain(' · 1908–2017')
    expect(text().split('1908–2017')).toHaveLength(2)
    const years = [...document.body.querySelectorAll('.ik-metric')].find((card) =>
      card.textContent?.includes('Years'),
    )!
    expect(years.textContent?.replace(/\s+/g, '')).toBe('Years109')
  })

  it('says «1 generation» in the singular', async () => {
    firstBirth = 1908
    await mountDashboard()
    expect(text()).toContain('1 generation · 1908–2017')
    expect(text()).not.toContain('1 generations')
  })
})

describe('«Who here is you?» on the Dashboard', () => {
  const hanna = summary({ id: 'p-hanna', display_name: 'Hanna Testenko', living: true })
  let failing = false
  beforeEach(() => {
    failing = false
    const rest = mocks.fetcher.getMockImplementation()!
    mocks.fetcher.mockImplementation(async (input: unknown, init?: RequestInit) => {
      const url = urlOf(input)
      if (url.pathname !== '/api/people') return rest(input, init)
      if (failing) return Response.json({ detail: 'down' }, { status: 503 })
      const q = url.searchParams.get('q')
      const items = q === null ? [zoriana] : q === 'Hanna' ? [hanna] : []
      return Response.json({ items, total: items.length, has_more: false, next_cursor: null })
    })
  })
  const card = () =>
    [...document.body.querySelectorAll<HTMLElement>('.ik-card')].find((one) =>
      one.textContent?.includes('Choose your home person'),
    )!
  async function type(text: string) {
    const box = card().querySelector<HTMLInputElement>('input')!
    box.value = text
    box.dispatchEvent(new Event('input'))
    await flushPromises()
  }

  it('finds anyone living by name, not only the last edited, and sets them', async () => {
    await mountDashboard()
    await vi.waitFor(() => expect(card().textContent).toContain('Zoriana Testenko'))

    await type('Hanna')
    await vi.waitFor(() => expect(card().textContent).toContain('Hanna Testenko'))
    expect(card().textContent).not.toContain('Zoriana Testenko')
    const asked = mocks.fetcher.mock.calls
      .map(([input]) => urlOf(input))
      .filter((url) => url.pathname === '/api/people')
    // Nobody who has died is offered as «you».
    expect(asked.every((url) => url.searchParams.get('living') === 'true')).toBe(true)

    ;[...card().querySelectorAll('button')]
      .find((button) => button.textContent?.trim() === 'This is me')!
      .click()
    await flushPromises()
    const [, set] = mocks.fetcher.mock.calls.find(
      ([input, init]) => urlOf(input).pathname === '/api/me/home-person' && init?.method === 'PUT',
    )!
    expect(JSON.parse(String(set.body))).toEqual({ person_id: 'p-hanna' })
  })

  it('says nobody is found only once the server has said so, and a failure as a failure', async () => {
    await mountDashboard()
    await type('Nobody')
    expect(card().textContent).not.toContain('Nobody living by that name')
    await vi.waitFor(() => expect(card().textContent).toContain('Nobody living by that name'))

    failing = true
    await type('Hanna')
    await vi.waitFor(() => expect(card().textContent).toContain('Try again'))
    expect(card().textContent).not.toContain('Nobody living by that name')

    failing = false
    ;[...card().querySelectorAll('button')]
      .find((button) => button.textContent?.trim() === 'Try again')!
      .click()
    await vi.waitFor(() => expect(card().textContent).toContain('Hanna Testenko'))
  })
})
