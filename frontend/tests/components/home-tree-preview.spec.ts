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
  return Response.json({ items: [], total: 0, has_more: false, next_cursor: null, off_types: [] })
}

let wrapper: ReturnType<typeof mount> | null = null
beforeEach(() => {
  document.body.innerHTML = ''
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
    expect(
      [...document.body.querySelectorAll('[role="radiogroup"]')].filter(
        (element) => !element.closest('dialog:not([open])'),
      ),
    ).toEqual([])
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

describe('the tree preview on a phone (390 px)', () => {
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

  // Misaka 19673: «мб просто зробити зону зі скролом для mini tree … Тоді не треба цей костиль з family».
  it('draws the family’s mini tree from the one window a computer asks for, with no Family / Tree switch', async () => {
    await openHome()
    expect(treeRequests().map((url) => Object.fromEntries(url.searchParams))).toEqual([
      { focus: mykolaTree.focus_id, up: '1', down: '1', mode: 'family' },
    ])
    expect(document.body.querySelector('.home-tree .fam-tree')).not.toBeNull()
    expect(
      [...document.body.querySelectorAll('[role="radiogroup"]')].filter(
        (element) => !element.closest('dialog:not([open])'),
      ),
    ).toEqual([])
    expect(
      [...document.body.querySelectorAll('.home-tree button.fam-node')].some((node) =>
        node.getAttribute('aria-label')?.startsWith('Hanna'),
      ),
    ).toBe(true)
  })

  it('keeps the full tree one tap away at the end of the counts line, centred on the home person', async () => {
    await openHome()
    const expand = document.body.querySelector('.home-tree a[aria-label="Open in tree"]')!
    expect(expand.getAttribute('href')).toBe(`/tree?focus=${mykolaTree.focus_id}`)
    // Under the diagram, on the counts' own line.
    const diagram = document.body.querySelector('.home-tree .fam-tree')!
    expect(diagram.compareDocumentPosition(expand) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const line =
      document.body.querySelector('.home-tree .home-counts')!.parentElement!.parentElement!
    expect(line.contains(expand)).toBe(true)
    expect(line.textContent).toContain('2 parents')
  })

  it('says so on the home card when the tree could not be loaded, and loads it from «Try again»', async () => {
    failOnce(mocks.fetcher, '/tree')
    await openHome()
    // The dashboard itself stands; only the diagram is missing.
    expect(document.body.querySelector('.home-person')?.textContent).toContain('Home person')
    expect(document.body.querySelector('.home-tree [role="alert"]')).not.toBeNull()
    expect(document.body.querySelector('.home-tree .fam-tree')).toBeNull()
    await tryAgain()
    expect(document.body.querySelector('.home-tree .fam-tree')).not.toBeNull()
  })
})
