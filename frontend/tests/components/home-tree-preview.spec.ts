import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The person page's family editor says what it did in a message (the app's provider).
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
import DashboardView from '../../src/views/dashboard/DashboardView.vue'
import PersonView from '../../src/views/people/PersonView.vue'
import { failOnce, tryAgain } from '../support/loadRetry'
import mykolaTree from '../fixtures/kovalenko-mykola-3-2.json'
import { personRecord, summary } from '../support/proofFixtures'

let familySides = true
const dashboard = {
  today: '2026-10-21',
  totals: {
    people: mykolaTree.people.length,
    families: mykolaTree.families.length,
    events: 0,
    living: 0,
    generations: 3,
    sources: 0,
    first_birth_year: null,
    last_birth_year: null,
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
  home: {
    person: summary({ id: mykolaTree.focus_id, given: 'Mykola' }),
    parents: 2,
    partners: 1,
    children: 0,
  },
  coverage: [],
  on_this_day: [],
  recent: [],
}

function respond(input: unknown): Response {
  const url = new URL(
    String(input instanceof Request ? input.url : input),
    'https://family.example.test',
  )
  if (url.pathname === '/api/dashboard') return Response.json(dashboard)
  if (url.pathname === '/api/tree')
    return Response.json({ ...mykolaTree, mode: 'family', total: mykolaTree.people.length })
  if (url.pathname === '/api/me/tree-settings')
    return Response.json({ mode: 'all', newer_on_top: true, family_sides: familySides })
  if (url.pathname === '/api/me/home-person') return Response.json({ person: null })
  if (url.pathname === `/api/people/${mykolaTree.focus_id}`)
    return Response.json(personRecord({ id: mykolaTree.focus_id }))
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null })
}

let wrapper: ReturnType<typeof mount> | null = null
beforeEach(() => {
  document.body.innerHTML = ''
  // The phone's Family / Tree choice is remembered on the device: every case starts on Family.
  localStorage.clear()
  mocks.fetcher.mockReset()
  mocks.fetcher.mockImplementation(async (input: unknown) => respond(input))
  setActivePinia(createPinia())
  setTokensFromResponse({ access_token: 'this-tab-access-token' })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
})

async function openHome(path = '/') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: DashboardView },
      { path: '/people/:id', component: PersonView },
      { path: '/:p(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  wrapper = mount(
    { template: '<router-view />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
}

const stripeOf = (given: string) =>
  [...document.body.querySelectorAll<HTMLElement>('.home-tree button.fam-node')]
    .find((node) => node.getAttribute('aria-label')?.startsWith(given))!
    .querySelector<HTMLElement>('.fam-node__stripe')?.style.background ?? null

describe('the tree preview on the dashboard', () => {
  it('has no Family / Tree switch: the computer always draws the mini tree', async () => {
    await openHome()
    expect(document.body.querySelector('.home-tree .fam-tree')).not.toBeNull()
    expect(document.body.querySelector('[role="radiogroup"]')).toBeNull()
    expect(document.body.querySelector('.home-tree [aria-label="Open in tree"]')).toBeNull()
  })

  it('leaves opening the tree to the main menu: the home card has no tree button', async () => {
    await openHome()
    const card = document.body.querySelector('.home-person')!
    expect(card.textContent).toContain('Home person')
    expect(card.querySelector('a[href^="/tree"], button[aria-label="Open tree"]')).toBeNull()
    expect(card.textContent).not.toContain('Open tree')
  })

  it('opens a person in a new tab on Cmd/Ctrl+click or a middle click, as a link would', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    await openHome()
    const card = [
      ...document.body.querySelectorAll<HTMLElement>('.home-tree button.fam-node'),
    ].find((node) => node.getAttribute('aria-label')?.startsWith('Kateryna'))!
    const id = mykolaTree.people.find((person) => person.given === 'Kateryna')!.id
    card.dispatchEvent(
      new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: true, metaKey: true }),
    )
    card.dispatchEvent(new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 }))
    await flushPromises()
    expect(open.mock.calls).toEqual([
      [`/people/${id}`, '_blank', 'noopener'],
      [`/people/${id}`, '_blank', 'noopener'],
    ])
    // The dashboard itself stays.
    expect(document.body.querySelector('.home-person')).not.toBeNull()
    open.mockRestore()
  })

  it('marks the family sides of the home person, unless the member turned them off', async () => {
    await openHome()
    expect(stripeOf('Kateryna')).toBe('var(--fam-side-maternal)')
    expect(stripeOf('Mykola')).toBeNull()
    wrapper?.unmount()
    document.body.innerHTML = ''
    setActivePinia(createPinia())
    familySides = false
    await openHome()
    expect(document.body.querySelectorAll('.home-tree .fam-node')).not.toHaveLength(0)
    expect(document.body.querySelectorAll('.home-tree .fam-node__stripe')).toHaveLength(0)
    familySides = true
  })
})

describe('the tree preview on a phone (up to 600 px)', () => {
  beforeEach(() => {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: /max-width/.test(query),
      media: query,
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    }))
  })
  afterEach(() => vi.unstubAllGlobals())

  const treeRequests = () =>
    mocks.fetcher.mock.calls
      .map(([input]) => new URL(String(input instanceof Request ? input.url : input), 'https://x'))
      .filter((url) => url.pathname === '/api/tree')
  const cards = (scope = '.home-tree') => [
    ...document.body.querySelectorAll<HTMLElement>(`${scope} .fam-phone-card`),
  ]
  const picked = (scope = '.home-tree') =>
    document.body
      .querySelector(`${scope} [role="radiogroup"] [aria-checked="true"]`)
      ?.textContent?.trim()
  const pick = async (label: string) => {
    ;[...document.body.querySelectorAll<HTMLButtonElement>('.home-tree [role="radio"]')]
      .find((button) => button.textContent?.trim() === label)!
      .click()
    await flushPromises()
  }
  const reopen = async (path = '/') => {
    wrapper!.unmount()
    document.body.innerHTML = ''
    mocks.fetcher.mockClear()
    setActivePinia(createPinia())
    await openHome(path)
  }

  it('shows the home person’s parents, grandparents and children, each a link to their page', async () => {
    await openHome()
    expect(Object.fromEntries(treeRequests()[0]!.searchParams)).toMatchObject({
      up: '2',
      down: '1',
      mode: 'direct',
    })
    expect(cards()).toHaveLength(10)
    const kateryna = mykolaTree.people.find((person) => person.given === 'Kateryna')!
    const card = cards().find((card) => card.textContent?.includes('Kateryna'))!
    expect(card.getAttribute('href')).toBe(`/people/${kateryna.id}`)
    expect(card.getAttribute('aria-label')).not.toMatch(/tree/i)
    // The home person's own card opens their page too.
    const self = document.body.querySelector('.home-tree .fam-phone-card[aria-current="true"]')!
    expect(self.getAttribute('href')).toBe(`/people/${mykolaTree.focus_id}`)
    expect(document.body.querySelector('.home-tree .fam-tree')).toBeNull()
  })

  it('keeps the full tree one tap away, centred on the home person', async () => {
    await openHome()
    const expand = document.body.querySelector('.home-tree a[aria-label="Open in tree"]')
    expect(expand?.getAttribute('href')).toBe(`/tree?focus=${mykolaTree.focus_id}`)
  })

  // Misaka 19570: «Зроби ще на dashboard так само».
  it('switches to the family’s mini tree as the person page does, and keeps it after a reload', async () => {
    await openHome()
    expect(picked()).toBe('Family')
    await pick('Tree')
    expect(document.body.querySelector('.home-tree .fam-tree')).not.toBeNull()
    expect(cards()).toHaveLength(0)
    expect(
      [...document.body.querySelectorAll('.home-tree button.fam-node')].some((node) =>
        node.getAttribute('aria-label')?.startsWith('Hanna'),
      ),
    ).toBe(true)
    expect(Object.fromEntries(treeRequests().at(-1)!.searchParams)).toMatchObject({
      focus: mykolaTree.focus_id,
      mode: 'family',
    })

    await reopen()
    expect(picked()).toBe('Tree')
    expect(treeRequests().map((url) => url.searchParams.get('mode'))).toEqual(['family'])
    expect(document.body.querySelector('.home-tree .fam-tree')).not.toBeNull()
  })

  it('shares the choice with the person page, either way', async () => {
    await openHome()
    await pick('Tree')
    await reopen(`/people/${mykolaTree.focus_id}`)
    expect(picked('.person-mini')).toBe('Tree')
    expect(document.body.querySelector('.person-mini .fam-tree')).not.toBeNull()

    ;[...document.body.querySelectorAll<HTMLButtonElement>('.person-mini [role="radio"]')]
      .find((button) => button.textContent?.trim() === 'Family')!
      .click()
    await flushPromises()
    await reopen()
    expect(picked()).toBe('Family')
    expect(cards()).toHaveLength(10)
  })

  it('says so when the tree could not be loaded after the tap, and loads it from «Try again»', async () => {
    await openHome()
    failOnce(mocks.fetcher, '/tree')
    await pick('Tree')
    // The cards stay, under the failure, until the tree arrives.
    expect(document.body.querySelector('.home-tree [role="alert"]')).not.toBeNull()
    expect(cards()).not.toHaveLength(0)
    await tryAgain()
    expect(cards()).toHaveLength(0)
    expect(document.body.querySelector('.home-tree .fam-tree')).not.toBeNull()
  })
})
